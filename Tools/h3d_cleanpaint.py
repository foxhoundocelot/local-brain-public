# h3d_cleanpaint.py - Blender paint pass that cleans up a painted game model WITHOUT Tripo (Dec 8, blender-paint chat).
# Takes a model that already has a UV texture (the cluster's projected paint, e.g. <name>_game.glb) and the concept
# picture (<name>_cut.png), and repaints it the way a texture artist would:
#   1. palette: the concept picture's main colours (k-means, white background left out)
#   2. every triangle is read from the texture and given its nearest palette colour
#   3. smears are fixed on the mesh, not in the picture: small same-colour patches (the blue blotch on a side, red
#      streaks on a grey table) are merged into the colour around them, walking the triangle neighbours
#   4. small detail that really is in the art (eyes, cheeks, outlines, bolts) is kept: a patch survives when it is
#      high-contrast against its neighbours and seen squarely from the front picture
#   5. the new colours are baked back onto the same UVs (Cycles CPU, no GPU), with a light ambient-occlusion pass so
#      creases read like a hand-painted toy; the original texture keeps a little of its grain (keep=0.15)
# CPU only: safe to run while the P40 is busy.
#   blender.exe -b --factory-startup --python h3d_cleanpaint.py -- in.glb cut.png out.glb [k=16] [size=2048]
#       [minpatch=0.004] [keep=0.15] [ao=0.35] [front=-y] [views=1]
# views=1: the input was baked from pictures of every side (h3d_texbake with back/left/right, or h3d_mvbake): high-contrast
#          detail is kept on all sides (spots on a back), only low-contrast smears are merged.
# writes out.glb (texture inside), out.fbx and out_albedo.png. Shape, UVs, skeleton and weights are untouched.
import bpy, bmesh, sys, os, numpy as np

argv = sys.argv[sys.argv.index('--') + 1:]
INP, REF, OUT = argv[0], argv[1], argv[2]
OPT = dict(a.split('=', 1) for a in argv[3:] if '=' in a)
K = int(OPT.get('k', 16)); SIZE = int(OPT.get('size', 2048))
MINPATCH = float(OPT.get('minpatch', 0.004)); KEEP = float(OPT.get('keep', 0.15)); AO = float(OPT.get('ao', 0.35))
FRONT = OPT.get('front', '-y')
VIEWS = OPT.get('views', '0') == '1'   # 1 = the texture was baked from real pictures of every side: trust them all, not only the front
rng = np.random.default_rng(1)

def log(*a): print('[cleanpaint]', *a, flush=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=INP)
meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
if not meshes: sys.exit('no mesh in ' + INP)
ob = max(meshes, key=lambda o: len(o.data.polygons))
me = ob.data
if not me.uv_layers: sys.exit('model has no UV map')
uvname = me.uv_layers.active.name

# ---- the current texture (base colour image of the first material) ----
def base_image(mat):
    if not mat or not mat.use_nodes: return None
    for n in mat.node_tree.nodes:
        if n.type == 'BSDF_PRINCIPLED':
            l = n.inputs['Base Color'].links
            if l and l[0].from_node.type == 'TEX_IMAGE': return l[0].from_node.image
    for n in mat.node_tree.nodes:
        if n.type == 'TEX_IMAGE': return n.image
    return None
mat = me.materials[0] if me.materials else None
img = base_image(mat)
if img is None: sys.exit('model has no base colour texture')
W, H = img.size
tex = np.array(img.pixels[:], dtype=np.float32).reshape(H, W, img.channels)[:, :, :3]
log('mesh', ob.name, len(me.polygons), 'faces; texture', W, 'x', H)

# ---- palette from the concept picture ----
ref = bpy.data.images.load(REF)
rw, rh = ref.size
rp = np.array(ref.pixels[:], dtype=np.float32).reshape(rh, rw, ref.channels)
rgb = rp[:, :, :3].reshape(-1, 3)
if ref.channels == 4: m = rp[:, :, 3].reshape(-1) > 0.5
else: m = rgb.min(1) < 0.93           # white background left out
px = rgb[m]; px = px[rng.choice(len(px), min(len(px), 60000), replace=False)]
def kmeans(x, k, it=25):
    c = x[rng.choice(len(x), k, replace=False)]
    for _ in range(it):
        lab = ((x[:, None] - c[None]) ** 2).sum(2).argmin(1)
        for j in range(k):
            s = x[lab == j]
            if len(s): c[j] = s.mean(0)
    return c, np.bincount(lab, minlength=k)
pal, cnt = kmeans(px, K)
# the model's own main colours join in, so a part that is small in the picture (a grey table seen edge-on) still has its colour
tp_ = tex.reshape(-1, 3); tp_ = tp_[rng.choice(len(tp_), 60000, replace=False)]; tp_ = tp_[(tp_.max(1) - tp_.min(1) > 0.02) | (tp_.min(1) < 0.9)]
tpal, tcnt = kmeans(tp_, 8)
pal = np.concatenate([pal, tpal]); cnt = np.concatenate([cnt, tcnt * len(px) / max(len(tp_), 1)])
keep_i = [i for i in np.argsort(-cnt) if cnt[i] > len(px) * 0.002]
merged = []
for i in keep_i:
    if all(np.linalg.norm(pal[i] - pal[j]) > 0.09 for j in merged): merged.append(i)
pal = pal[merged]
log('palette', len(pal), 'colours:', ' '.join('%02x%02x%02x' % tuple(int(v * 255) for v in c) for c in pal))

# ---- per triangle: colour read from the texture ----
me.calc_loop_triangles()
T = len(me.loop_triangles)
tl = np.zeros(T * 3, np.int32); me.loop_triangles.foreach_get('loops', tl); tl = tl.reshape(T, 3)
tv = np.zeros(T * 3, np.int32); me.loop_triangles.foreach_get('vertices', tv); tv = tv.reshape(T, 3)
tp = np.zeros(T, np.int32); me.loop_triangles.foreach_get('polygon_index', tp)
uv = np.zeros(len(me.loops) * 2, np.float32); me.uv_layers[uvname].data.foreach_get('uv', uv); uv = uv.reshape(-1, 2)
co = np.zeros(len(me.vertices) * 3, np.float32); me.vertices.foreach_get('co', co); co = co.reshape(-1, 3)
co = co @ np.array(ob.matrix_world.to_3x3()).T
tuv = uv[tl]                                            # T,3,2
P = co[tv]                                              # T,3,3
nrm = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]); area = np.linalg.norm(nrm, axis=1) / 2
nrm = nrm / np.maximum(area[:, None] * 2, 1e-12)
bary = np.array([[1/3,1/3,1/3],[.6,.2,.2],[.2,.6,.2],[.2,.2,.6],[.45,.45,.1],[.1,.45,.45],[.45,.1,.45]], np.float32)
suv = np.einsum('sk,tkd->tsd', bary, tuv)              # T,S,2
x = np.clip((suv[..., 0] % 1.0) * W, 0, W - 1).astype(int); y = np.clip((suv[..., 1] % 1.0) * H, 0, H - 1).astype(int)
samp = tex[y, x]                                        # T,S,3
col = samp.mean(1)
d = ((col[:, None] - pal[None]) ** 2).sum(2)
lab = d.argmin(1)
lab0 = lab.copy()
tstd = samp.std(1).mean(1)

# ---- triangle neighbours (shared edge, by position so UV seams don't cut the walk) ----
key = np.round(co, 5)
_, vid = np.unique(key, axis=0, return_inverse=True); vid = vid.reshape(-1)
tvw = vid[tv]
edges = np.concatenate([np.sort(tvw[:, [0, 1]], 1), np.sort(tvw[:, [1, 2]], 1), np.sort(tvw[:, [2, 0]], 1)])
eid = edges[:, 0].astype(np.int64) * (vid.max() + 1) + edges[:, 1]
tri = np.tile(np.arange(T), 3)
o = np.argsort(eid, kind='stable'); eid, tri = eid[o], tri[o]
same = np.nonzero(eid[1:] == eid[:-1])[0]
A = np.concatenate([tri[same], tri[same + 1]]); B = np.concatenate([tri[same + 1], tri[same]])
order = np.argsort(A, kind='stable'); A, B = A[order], B[order]
start = np.searchsorted(A, np.arange(T + 1))
total = area.sum()
fvec = {'-y': (0, -1, 0), 'y': (0, 1, 0), 'x': (1, 0, 0), '-x': (-1, 0, 0)}[FRONT]
facing = nrm @ np.array(fvec, np.float32)

def patches(lab):
    comp = -np.ones(T, np.int64); n = 0
    for s in range(T):
        if comp[s] >= 0: continue
        stack = [s]; comp[s] = n
        while stack:
            t = stack.pop()
            for u in B[start[t]:start[t + 1]]:
                if comp[u] < 0 and lab[u] == lab[t]: comp[u] = n; stack.append(u)
        n += 1
    return comp, n

for rnd in range(4):
    comp, n = patches(lab)
    carea = np.bincount(comp, weights=area, minlength=n) / total
    small = np.nonzero(carea < MINPATCH)[0]
    changed = 0
    # biggest-first neighbour vote for each small patch
    members = np.argsort(comp, kind='stable'); cst = np.searchsorted(comp[members], np.arange(n + 1))
    for c in small:
        ts = members[cst[c]:cst[c + 1]]
        nb = np.concatenate([B[start[t]:start[t + 1]] for t in ts]); nb = nb[comp[nb] != c]
        if not len(nb): continue
        votes = np.bincount(lab[nb], weights=area[nb], minlength=len(pal)); new = votes.argmax()
        here = lab[ts[0]]
        contrast = np.linalg.norm(pal[here] - pal[new])
        seen = 1.0 if VIEWS else (area[ts] * facing[ts]).sum() / area[ts].sum()
        # real art detail: strong contrast, faces the front picture, not a sliver
        if contrast > 0.3 and seen > 0.5 and carea[c] > MINPATCH * 0.01: continue
        if seen > 0.5 and tstd[ts].mean() > 0.1: continue   # sub-triangle detail (eyes) lives in the texels
        lab[ts] = new; changed += len(ts)
    log('round', rnd + 1, ':', n, 'patches,', len(small), 'small,', changed, 'triangles recoloured')
    if not changed: break

# ---- only the recoloured triangles get flat paint; the rest keep their texels, snapped toward the palette ----
fix = (lab != lab0).astype(np.float32)
log(int(fix.sum()), 'of', T, 'triangles repainted flat')
srgb2lin = lambda c: np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
lin2srgb = lambda c: np.where(c <= 0.0031308, c * 12.92, 1.055 * np.clip(c, 0, None) ** (1 / 2.4) - 0.055)
def corner_attr(name, rgb):
    lc = np.ones((len(me.loops), 4), np.float32); lc[tl.reshape(-1), :3] = np.repeat(rgb, 3, axis=0)
    ca = me.color_attributes.new(name, 'FLOAT_COLOR', 'CORNER'); ca.data.foreach_set('color', lc.reshape(-1))
corner_attr('cp_col', srgb2lin(pal[lab])); corner_attr('cp_fix', np.repeat(fix[:, None], 3, 1))
prot = np.ones(T, np.float32) if VIEWS else (facing > 0.45).astype(np.float32)
corner_attr('cp_prot', np.repeat(prot[:, None], 3, 1))

scn = bpy.context.scene; scn.render.engine = 'CYCLES'; scn.cycles.device = 'CPU'; scn.cycles.samples = 1
nt = mat.node_tree; N = nt.nodes
src = next(n for n in N if n.type == 'TEX_IMAGE' and n.image == img)
attr = N.new('ShaderNodeVertexColor')
emit = N.new('ShaderNodeEmission')
mout = next(n for n in N if n.type == 'OUTPUT_MATERIAL')
old_surf = mout.inputs['Surface'].links[0].from_socket if mout.inputs['Surface'].links else None
target = N.new('ShaderNodeTexImage')
for n in N: n.select = False
target.select = True; N.active = target
bpy.ops.object.select_all(action='DESELECT'); ob.select_set(True); bpy.context.view_layer.objects.active = ob
bk = scn.render.bake; bk.margin = 8; bk.use_clear = True
nt.links.new(emit.outputs[0], mout.inputs['Surface'])
def bake(kind, sock=None, samples=1):
    im = bpy.data.images.new('cp_' + kind, SIZE, SIZE, alpha=False, float_buffer=True); target.image = im
    if sock is not None: nt.links.new(sock, emit.inputs['Color'])
    scn.cycles.samples = samples
    log('baking', kind); bpy.ops.object.bake(type='AO' if kind == 'ao' else 'EMIT', uv_layer=uvname)
    return np.array(im.pixels[:], np.float32).reshape(SIZE, SIZE, 4)[:, :, :3]
orig = bake('orig', src.outputs['Color'])
attr.layer_name = 'cp_col'; flat = bake('flat', attr.outputs['Color'])
a2 = N.new('ShaderNodeVertexColor'); a2.layer_name = 'cp_fix'; fixm = bake('fix', a2.outputs['Color'])[:, :, :1]
a3 = N.new('ShaderNodeVertexColor'); a3.layer_name = 'cp_prot'; protm = bake('prot', a3.outputs['Color'])[:, :, :1]
ao = bake('ao', samples=64)[:, :, :1] if AO > 0 else np.ones((SIZE, SIZE, 1), np.float32)
o = lin2srgb(orig)                                     # work in picture (sRGB) colours, like the palette
dd = ((o[:, :, None, :] - pal[None, None]) ** 2).sum(3)
near = pal[dd.argmin(2)]; dist = np.sqrt(dd.min(2))[:, :, None]
snap = np.clip(1 - dist / 0.18, 0, 1) * 0.6            # close colours pulled 60% onto the palette, far ones left alone
o = o * (1 - snap) + near * snap
f = lin2srgb(flat) * (1 - KEEP) + lin2srgb(orig) * KEEP
# stray colour inside a patch (a smear smaller than a triangle) away from the front picture: painted over too
fl = lin2srgb(flat)
far = np.clip((np.linalg.norm(o - fl, axis=2, keepdims=True) - 0.12) / 0.12, 0, 1) * (1 - protm)
fixm = np.maximum(fixm, far)
res = o * (1 - fixm) + f * fixm
res *= (1 - AO) + AO * np.clip(ao, 0, 1) ** 0.7
out_img = bpy.data.images.new('cp_albedo', SIZE, SIZE, alpha=False)
px4 = np.ones((SIZE, SIZE, 4), np.float32); px4[:, :, :3] = np.clip(res, 0, 1)
out_img.pixels.foreach_set(px4.reshape(-1))
# ---- hook the new texture up as the base colour and save ----
if old_surf: nt.links.new(old_surf, mout.inputs['Surface'])
src.image = out_img
for n in (attr, a2, a3, emit, target): N.remove(n)
for nm in ('cp_col', 'cp_fix', 'cp_prot'): me.color_attributes.remove(me.color_attributes[nm])
base = os.path.splitext(OUT)[0]
out_img.filepath_raw = base + '_albedo.png'; out_img.file_format = 'PNG'; out_img.save()
out_img.pack()
bpy.ops.export_scene.gltf(filepath=OUT, export_format='GLB')
bpy.ops.export_scene.fbx(filepath=base + '.fbx', path_mode='COPY', embed_textures=True)
log('done', OUT)

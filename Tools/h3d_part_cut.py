# h3d_part_cut.py - cuts creator parts out of a rigged creature (Nov 23, creator chat). Free parts from models we already paid
# Tripo for: legs, tails, the head, and small head bones (ears / horns / jaw when the rig has them).
#   blender -b --factory-startup --python h3d_part_cut.py -- <model.fbx|.glb> <out dir> [donor name]
# For every part: <out>\<donor>_<part>.glb (the mesh, its own UVs + texture, root joint at the origin, root->tip along +Y,
# the cut hole capped) and one <out>\<donor>_parts.json with each part's joints (same space), category, faces and size.
# Parts are found from the rig: a "branch" is a bone subtree that starts where the skeleton forks.
#   leg  = a branch whose tip reaches the bottom 15 % of the model     tail = a small branch at the fork nearest the root
#   head = the spine's far end past the last fork                      head_extra = small branches at the head fork
# A mirrored twin (same shape on the other side) is kept once (the +X one). Vertices go to the part whose bones carry most
# of their weight; a face goes with the part when at least 2 of its corners do.
import os, sys, json, math, bpy, bmesh
import numpy as np
from mathutils import Vector, Matrix

argv = sys.argv[sys.argv.index("--") + 1:]
src, out_dir = os.path.abspath(argv[0]), os.path.abspath(argv[1])      # absolute: Blender resolves relative image paths from elsewhere
donor = argv[2] if len(argv) > 2 else os.path.splitext(os.path.basename(src))[0]
os.makedirs(out_dir, exist_ok=True)
def say(m): print("h3d_part_cut: " + m, flush=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
if src.lower().endswith(".fbx"): bpy.ops.import_scene.fbx(filepath=src, automatic_bone_orientation=False)
else: bpy.ops.import_scene.gltf(filepath=src)
arms = [o for o in bpy.context.scene.objects if o.type == 'ARMATURE']
meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
if not arms or not meshes: raise SystemExit("h3d_part_cut: needs a rigged model (found %d armatures, %d meshes)" % (len(arms), len(meshes)))
arm = max(arms, key=lambda a: len(a.data.bones))
mesh = max(meshes, key=lambda m: len(m.data.vertices))
say("%s: armature %s (%d bones), mesh %s (%d verts, %d faces)" % (donor, arm.name, len(arm.data.bones), mesh.name, len(mesh.data.vertices), len(mesh.data.polygons)))

# ---- picture: if the material has no image, use <name>_basecolor.* next to the model
img_path = None
for ext in ('.jpg', '.png', '.jpeg'):
    p = os.path.splitext(src)[0] + '_basecolor' + ext
    if os.path.isfile(p): img_path = p
def ensure_texture(obj):
    has = any(n.type == 'TEX_IMAGE' and n.image and n.image.size[0] > 0 for m in obj.data.materials if m and m.use_nodes for n in m.node_tree.nodes)
    if has or not img_path: return
    mat = bpy.data.materials.new(donor + "_mat"); mat.use_nodes = True
    nt = mat.node_tree; bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    tex = nt.nodes.new('ShaderNodeTexImage'); tex.image = bpy.data.images.load(img_path)
    nt.links.new(tex.outputs['Color'], bsdf.inputs['Base Color'])
    obj.data.materials.clear(); obj.data.materials.append(mat)
ensure_texture(mesh)

# ---- Nov 23 (code chat): each part's GLB carries only the piece of the donor texture its UVs use (was the whole 2K picture,
# ~1.3 MB in every part). UVs are remapped to the piece; the piece is capped at 1024 px and saved as JPEG. Anything odd
# (no UVs, UVs outside 0..1 = tiling, several materials, the piece is nearly the whole picture) keeps the old behaviour.
_SRC_PX = {}
def crop_texture(ob, pid, cap=1024, pad=8):
    try:
        me = ob.data; uvl = me.uv_layers.active
        mats = [m for m in me.materials if m]
        if not uvl or len(set(m.name for m in mats)) != 1 or not mats[0].use_nodes: return False
        mat = mats[0]
        tex = next((n for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image and n.image.size[0] > 0), None)
        if not tex: return False
        img = tex.image; W, H = img.size
        uv = np.empty(len(uvl.data) * 2, dtype=np.float32); uvl.data.foreach_get('uv', uv); uv = uv.reshape(-1, 2)
        if len(uv) == 0 or uv.min() < -0.001 or uv.max() > 1.001: return False
        x0 = max(0, int(uv[:, 0].min() * W) - pad); x1 = min(W, int(math.ceil(uv[:, 0].max() * W)) + pad)
        y0 = max(0, int(uv[:, 1].min() * H) - pad); y1 = min(H, int(math.ceil(uv[:, 1].max() * H)) + pad)
        cw, ch = x1 - x0, y1 - y0
        if cw < 4 or ch < 4: return False
        if cw * ch > 0.8 * W * H:          # the part's colours are spread over the whole picture (Tripo scatters islands): keep it
            x0, y0, x1, y1, cw, ch = 0, 0, W, H, W, H; cap = min(cap * 2, 2048)      # whole, at half size (2048), as JPEG
        if img.name not in _SRC_PX:
            px = np.empty(W * H * 4, dtype=np.float32); img.pixels.foreach_get(px); _SRC_PX[img.name] = px.reshape(H, W, 4)
        crop = np.ascontiguousarray(_SRC_PX[img.name][y0:y1, x0:x1, :])
        new = bpy.data.images.new('%s_%s_tex' % (donor, pid), cw, ch, alpha=False)
        new.pixels.foreach_set(crop.ravel())
        if max(cw, ch) > cap:
            k = cap / float(max(cw, ch)); new.scale(max(4, int(cw * k)), max(4, int(ch * k)))
        new.file_format = 'JPEG'
        m2 = mat.copy()
        for n in m2.node_tree.nodes:
            if n.type == 'TEX_IMAGE' and n.image == img: n.image = new
        for i, m in enumerate(me.materials):
            if m: me.materials[i] = m2
        uv[:, 0] = (uv[:, 0] * W - x0) / cw; uv[:, 1] = (uv[:, 1] * H - y0) / ch
        uvl.data.foreach_set('uv', uv.ravel())
        say("  %s: texture piece %dx%d of %dx%d (saved as %dx%d JPEG)" % (pid, cw, ch, W, H, new.size[0], new.size[1]))
        return True
    except Exception as e:
        say("  %s: texture kept whole (%s)" % (pid, e)); return False

# ---- bones in world space
MW = arm.matrix_world
B = {}
for b in arm.data.bones:
    B[b.name] = {'head': MW @ b.head_local, 'tail': MW @ b.tail_local, 'parent': b.parent.name if b.parent else None,
                 'kids': [c.name for c in b.children]}
for n, b in B.items(): say("  bone %-28s parent %-24s head (%.2f %.2f %.2f)" % (n, b['parent'], *b['head']))

# ---- vertices (world space, deformed rest pose) + dominant bone per vertex
mw = mesh.matrix_world
V = np.array([(mw @ v.co)[:] for v in mesh.data.vertices])
lo, hi = V.min(0), V.max(0); H = hi[2] - lo[2]
gname = {g.index: g.name for g in mesh.vertex_groups}
W = {}                                                    # vertex -> {bone: weight}
for v in mesh.data.vertices:
    d = {}
    for ge in v.groups:
        n = gname.get(ge.group)
        if n in B and ge.weight > 0: d[n] = d.get(n, 0) + ge.weight
    W[v.index] = d

def subtree(n):
    out = [n]
    for k in B[n]['kids']: out += subtree(k)
    return out
def tip_of(names):
    pts = [B[n]['tail'] for n in names] + [B[n]['head'] for n in names]
    return pts
roots = [n for n, b in B.items() if b['parent'] is None]
root = max(roots, key=lambda r: len(subtree(r)))
def ancestors(n):
    out = []
    while B[n]['parent']: n = B[n]['parent']; out.append(n)
    return out
# leaf chains: from each leaf walk up while the parent has only this one child -> the chain hangs off a fork
leaves = [n for n in B if not B[n]['kids'] and n != root]
chains = []
for lf in leaves:
    c = [lf]
    while B[c[-1]]['parent'] and len(B[B[c[-1]]['parent']]['kids']) == 1 and B[c[-1]]['parent'] != root: c.append(B[c[-1]]['parent'])
    c.reverse()
    chains.append({'bones': c, 'fork': B[c[0]]['parent'] or c[0]})
def ctip(c): return B[c['bones'][-1]]['tail']
low_z = lo[2] + 0.15 * H
def own_minz(bones):
    bs = set(bones); zs = [V[vi][2] for vi, d in W.items() if d and sum(d.get(n, 0) for n in bs) / sum(d.values()) >= 0.5]
    return min(zs) if zs else 1e9
for c in chains:
    c['leg'] = min(min(B[n]['head'][2], B[n]['tail'][2]) for n in c['bones']) <= low_z or own_minz(c['bones']) <= low_z
# the head fork: the deepest fork with 2+ non-leg chains on it, in the top half of the model
fork_kids = {}
for c in chains:
    if not c['leg']: fork_kids.setdefault(c['fork'], []).append(c)
cand = [f for f, cs in fork_kids.items() if len(cs) >= 2 and B[f]['head'][2] > lo[2] + 0.5 * H]
head_fork = max(cand, key=lambda f: (len(ancestors(f)), B[f]['head'][2])) if cand else None
# the head = the head fork + its single-child ancestors (the neck) up to the previous fork
head_bones = []
if head_fork:
    head_bones = [head_fork]; n = head_fork
    while B[n]['parent'] and len(B[B[n]['parent']]['kids']) == 1 and B[n]['parent'] != root: n = B[n]['parent']; head_bones.insert(0, n)
hub = B[root]['head'] if not head_fork else B[head_bones[0]]['head']
body_c = Vector(((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2))
head_dir = (B[head_fork]['head'] - body_c) if head_fork else Vector((0, -1, 0))
head_dir.z = 0
if head_dir.length < 1e-4: head_dir = Vector((0, -1, 0))
head_dir.normalize()
parts = []
for c in chains:
    if c['leg']: cat = 'leg'
    elif head_fork and c['fork'] == head_fork: cat = 'head_extra'
    elif (ctip(c) - body_c).dot(head_dir) < -0.15 * H: cat = 'tail'
    else: cat = 'other'
    c['cat'] = cat; parts.append(c)
if head_bones: parts.append({'cat': 'head', 'bones': head_bones, 'fork': head_bones[0]})
say("head fork: %s, facing (%.2f %.2f)" % (head_fork, head_dir.x, head_dir.y))

# ---- mirror twins: keep the +X one (match by category + mirrored tip position)
def tip(p): return B[p['bones'][-1]]['tail']
def centre(p):                                       # centre of the mesh this part owns (falls back to the bone tip)
    bs = set(p['bones']); pts = [V[vi] for vi, d in W.items() if d and sum(d.get(n, 0) for n in bs) / sum(d.values()) >= 0.5]
    return Vector(np.mean(pts, 0)) if pts else tip(p)
for p in parts: p['c'] = centre(p)
keep = []
for p in parts:
    t = p['c']; twin = None
    for q in keep:
        if q['cat'] != p['cat']: continue
        tq = q['c']
        if abs(t[0] + tq[0]) < 0.1 * H and abs(t[1] - tq[1]) < 0.1 * H and abs(t[2] - tq[2]) < 0.1 * H and abs(t[0]) > 0.02 * H: twin = q
    if twin is None: keep.append(p)
    elif t[0] > twin['c'][0]: keep[keep.index(twin)] = p
parts = keep
legs = sorted([p for p in parts if p['cat'] == 'leg'], key=lambda p: (p['c'] - body_c).dot(head_dir))
for k, p in enumerate(legs): p['id'] = ('leg_back', 'leg_front')[k] if len(legs) == 2 else 'leg_%d' % (k + 1)
cnt = {}
for p in parts:
    if 'id' in p: continue
    cnt[p['cat']] = cnt.get(p['cat'], 0) + 1
    p['id'] = p['cat'] if sum(1 for q in parts if q['cat'] == p['cat']) == 1 else '%s_%d' % (p['cat'], cnt[p['cat']])
say("parts: " + "; ".join('%s [%s]' % (p['id'], ' > '.join(p['bones'])) for p in parts))

# ---- vertex -> part (the part whose bones carry most of its weight)
owner = np.full(len(V), -1)
for vi, d in W.items():
    best, bw = -1, 0.0
    for k, p in enumerate(parts):
        w = sum(d.get(n, 0) for n in p['bones'])
        if w > bw: best, bw = k, w
    tot = sum(d.values())
    if best >= 0 and tot > 0 and bw / tot >= 0.5: owner[vi] = best

# ---- cut, cap, orient, export
info = {'donor': donor, 'source': os.path.basename(src), 'height_m': round(float(H), 3), 'parts': []}
depsgraph = bpy.context.evaluated_depsgraph_get()
for k, p in enumerate(parts):
    faces = [f.index for f in mesh.data.polygons if sum(1 for vi in f.vertices if owner[vi] == k) >= 2]
    if len(faces) < 30: say("  %s: only %d faces - skipped" % (p['id'], len(faces))); continue
    # joints: the head of each bone in the chain + the last tip
    chain = list(p['bones'])
    joints = [B[n]['head'].copy() for n in chain] + [B[chain[-1]]['tail'].copy()]
    if p['cat'] == 'head': joints = [B[chain[0]]['head'].copy(), B[chain[-1]]['tail'].copy()]
    rootp = joints[0]; axis = (joints[-1] - rootp); clen = sum((joints[i + 1] - joints[i]).length for i in range(len(joints) - 1))
    if axis.length < 1e-5: axis = Vector((0, 0, -1))
    adir = axis.normalized()
    ob = mesh.copy(); ob.data = mesh.data.copy(); ob.name = donor + "_" + p['id']
    bpy.context.scene.collection.objects.link(ob)
    for mo in list(ob.modifiers): ob.modifiers.remove(mo)
    ob.parent = None; ob.matrix_world = Matrix.Identity(4)
    bm = bmesh.new(); bm.from_mesh(ob.data); bmesh.ops.transform(bm, matrix=mw, verts=bm.verts)   # world space from here on
    bm.faces.ensure_lookup_table()
    def radial(co):
        d = co - rootp; return (d - adir * d.dot(adir)).length
    def keep_piece_with(bm, target):
        seen, pieces = set(), []
        for f in bm.faces:
            if f in seen: continue
            stack, piece = [f], []; seen.add(f)
            while stack:
                g = stack.pop(); piece.append(g)
                for e in g.edges:
                    for h in e.link_faces:
                        if h not in seen: seen.add(h); stack.append(h)
            pieces.append(piece)
        if len(pieces) > 1:
            if target is not None:
                best = min(pieces, key=lambda pc: min((v.co - target).length for f in pc for v in f.verts))
            else: best = max(pieces, key=len)
            bmesh.ops.delete(bm, geom=[f for pc in pieces if pc is not best for f in pc], context='FACES')
        loose = [v for v in bm.verts if not v.link_faces]
        if loose: bmesh.ops.delete(bm, geom=loose, context='VERTS')
    if p['cat'] in ('leg', 'tail'):
        # GEOMETRIC cut (clean caps): a flat slice 20 % down the limb, a cylinder around the limb, the piece holding the tip
        own = [Vector(V[vi]) for vi in range(len(V)) if owner[vi] == k]
        mid = [radial(v) for v in own if 0.2 * clen <= (v - rootp).dot(adir) <= 1.05 * clen]
        rmax = 1.6 * float(np.percentile(mid, 95)) if len(mid) > 10 else 0.25 * H
        t = 0.2 * clen
        bmesh.ops.bisect_plane(bm, geom=list(bm.verts) + list(bm.edges) + list(bm.faces), plane_co=rootp + adir * t, plane_no=adir, clear_inner=True)
        far = [f for f in bm.faces if any(radial(v.co) > rmax for v in f.verts)]
        if far: bmesh.ops.delete(bm, geom=far, context='FACES')
        keep_piece_with(bm, joints[-1])
    else:
        keepf = set(faces)
        for _ in range(2):                                # grow the region 2 rings so the plane has room to cut cleanly
            grow = set()
            for fi in keepf:
                for v in bm.faces[fi].verts:
                    for f in v.link_faces: grow.add(f.index)
            keepf |= grow
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.index not in keepf], context='FACES')
        loose = [v for v in bm.verts if not v.link_faces]
        if loose: bmesh.ops.delete(bm, geom=loose, context='VERTS')
        rim = [(v.co - rootp).dot(adir) for v in bm.verts if v.is_boundary]
        t = float(np.percentile(rim, 90)) if rim else 0.0
        t = max(0.0, min(t, 0.4 * clen)) + 0.005 * H
        bmesh.ops.bisect_plane(bm, geom=list(bm.verts) + list(bm.edges) + list(bm.faces), plane_co=rootp + adir * t, plane_no=adir, clear_inner=True)
        keep_piece_with(bm, None)
    if len(bm.faces) < 30: bm.free(); bpy.data.objects.remove(ob, do_unlink=True); say("  %s: nothing left after the cut - skipped" % p['id']); continue
    edges = [e for e in bm.edges if e.is_boundary]
    if edges: bmesh.ops.holes_fill(bm, edges=edges, sides=0)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(ob.data); bm.free()
    joints[0] = rootp + adir * t                          # the part starts at the cut
    rootp = joints[0]
    for g in list(ob.vertex_groups): ob.vertex_groups.remove(g)
    rot = axis.normalized().rotation_difference(Vector((0, 1, 0))).to_matrix().to_4x4()
    T = rot @ Matrix.Translation(-rootp)
    ob.data.transform(T)
    J = [list(map(lambda x: round(x, 4), (T @ j)[:])) for j in joints]
    nf = len(ob.data.polygons)
    if nf > 15000:
        mod = ob.modifiers.new('dec', 'DECIMATE'); mod.ratio = 15000.0 / nf
        bpy.context.view_layer.objects.active = ob; bpy.ops.object.modifier_apply(modifier=mod.name); nf = len(ob.data.polygons)
    cropped = crop_texture(ob, p['id'])
    for o in bpy.context.scene.objects: o.select_set(o == ob)
    bpy.context.view_layer.objects.active = ob
    fn = '%s_%s.glb' % (donor, p['id'])
    kw = dict(filepath=os.path.join(out_dir, fn), use_selection=True, export_format='GLB', export_apply=True,
              export_yup=True, export_skins=False, export_animations=False)
    try: bpy.ops.export_scene.gltf(**dict(kw, export_image_format='JPEG', export_jpeg_quality=90) if cropped else kw)
    except TypeError: bpy.ops.export_scene.gltf(**kw)                  # an older exporter without those options
    vv = np.array([v.co[:] for v in ob.data.vertices])
    size = (vv.max(0) - vv.min(0)).tolist()
    info['parts'].append({'id': p['id'], 'cat': p['cat'], 'file': fn, 'faces': nf, 'joints_zup': J, 'size_m': [round(x, 3) for x in size],
                          'bones': chain})
    say("  %s: %d faces, %d joints, size %.2f x %.2f x %.2f m -> %s" % (p['id'], nf, len(J), size[0], size[1], size[2], fn))
    bpy.data.objects.remove(ob, do_unlink=True)
with open(os.path.join(out_dir, donor + '_parts.json'), 'w') as f: json.dump(info, f, indent=1)
say("%s: %d parts written to %s" % (donor, len(info['parts']), out_dir))

# h3d_mvbake.py (Nov 20, Claude) - step 3 of MV painting: the 6 views MV-Adapter drew (view_0..5.png, made over the model's own
# position/normal maps by h3d_mvmaps.py + mvpaint_run.py) are painted back onto the model's texture.
# Replaces h3d_pbr's front/back projection + colour spreading: every part of the surface that any of the 6 cameras sees gets
# the colour of the view that looks at it most squarely (soft blend between views, no stretching), because the views were drawn
# for exactly these cameras and this shape. A texel counts as seen by a view only when that view's position map shows the same
# surface point there (so nothing behind a handle or inside a bowl gets the outside's paint). Texels no view sees keep the
# engine's colour.
#   blender -b --factory-startup --python h3d_mvbake.py -- model.glb mv_dir out.glb [sharp=6] [preview_dir]
# model.glb: the textured model (the same file h3d_mvmaps.py was given); mv_dir: control.npy, norm.json, view_0..5.png.
# Writes out.glb, out.fbx (Unity, front -Y like the rest of the pipeline) and <out>_albedo.png.
import bpy, json, math, os, sys
import numpy as np
from mathutils import Vector
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from h3d_mvmaps import cams, load

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
src, mvd, dst = os.path.abspath(argv[0]), os.path.abspath(argv[1]), os.path.abspath(argv[2])
SHARP = float(argv[3]) if len(argv) > 3 else 6.0
PREV = os.path.abspath(argv[4]) if len(argv) > 4 else None
nrm = json.load(open(os.path.join(mvd, 'norm.json'))); res = nrm['res']; HALF = nrm['half']
centre = np.array(nrm['centre'], np.float32); scale = float(nrm['scale'])
ctl = np.load(os.path.join(mvd, 'control.npy')).astype(np.float32)
def read_png(path):
    """RGB 0-1 of a PNG, top row first (Blender's own loader: the Dell's Blender has no PIL). Byte images give their stored
    sRGB values, the same space the model's base colour pixels are in."""
    im = bpy.data.images.load(path, check_existing=False)
    if tuple(im.size) != (res, res): im.scale(res, res)
    a = np.empty(res * res * 4, np.float32); im.pixels.foreach_get(a); bpy.data.images.remove(im)
    return a.reshape(res, res, 4)[::-1, :, :3].copy()

obj = load(src); me = obj.data
views = [read_png(os.path.join(mvd, 'view_%d.png' % i)) for i in range(len(ctl))]

# Nov 22: v2 test profile (the other AI's paint advice). On for the asset names in Tools\mvpaint\mv_v2.json
# ({"names": [...], "all": false, "ao": true}); everything else bakes exactly as v1. v2 = colour-match the views to the CONCEPT
# (ref_in.png) instead of the drawn front view, report the chroma kept vs the concept, and fill unseen texels in 3D
# (nearest painted surface points with a matching normal, darkened a little by baked AO) instead of growing across the UV map.
import re as _re
V2CFG = {}
try: V2CFG = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'mv_v2.json')))
except Exception: pass
_m = _re.match(r'^(.*)_\d{6}$', os.path.basename(mvd.rstrip('\\/'))); ASSET = _m.group(1) if _m else os.path.basename(mvd)
V2 = bool(V2CFG.get('all')) or ASSET in (V2CFG.get('names') or []) or os.environ.get('MV_V2') == '1'
REF = os.path.join(mvd, 'ref_in.png')
if V2 and not os.path.isfile(REF):
    print('h3d_mvbake: v2 asked but no ref_in.png - baking as v1'); V2 = False
if V2: print('h3d_mvbake: v2 profile for %s' % ASSET)


# Nov 20 b: colour-match the side and back views to the front before painting (MV-Adapter drew the back a little browner/darker).
# Reinhard transfer in CIELAB on the object's own pixels, stats from midtones only (eyes, outlines and highlights don't count),
# with caps so a creature whose back really is another colour isn't dragged to the front's colours.
def _lab(rgb):
    c = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    M = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]], np.float32)
    xyz = c @ M.T / np.array([0.95047, 1.0, 1.08883], np.float32)
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)
def _rgb(lab):
    fy = (lab[..., 0] + 16) / 116; fx = fy + lab[..., 1] / 500; fz = fy - lab[..., 2] / 200
    f = np.stack([fx, fy, fz], -1); xyz = np.where(f > 0.206893, f ** 3, (f - 16 / 116) / 7.787) * np.array([0.95047, 1.0, 1.08883], np.float32)
    Mi = np.array([[3.2406, -1.5372, -0.4986], [-0.9689, 1.8758, 0.0415], [0.0557, -0.2040, 1.0570]], np.float32)
    c = np.clip(xyz @ Mi.T, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)
def _fg(i):
    bg = np.all(np.abs(ctl[i, ..., 3:] - 0.5) < 1e-3, axis=-1); fg = ~bg
    for _ in range(3): fg = fg & np.roll(fg, 1, 0) & np.roll(fg, -1, 0) & np.roll(fg, 1, 1) & np.roll(fg, -1, 1)
    return fg
MATCH = os.environ.get('MV_COLOUR_MATCH', '1') != '0'
def _chroma(lab, m): return float(np.sqrt(lab[m][:, 1] ** 2 + lab[m][:, 2] ** 2).mean()) if m.sum() else 0.0
if V2 and V2CFG.get('match', 'front') == 'concept' and len(views) >= 4:   # Nov 22: off by default - matching a whole view to the concept's
    # average drags parts the concept barely shows toward the parts it shows a lot (the campfire's black bowl went brown from the fire)
    R = read_png(REF); Rb = np.all(np.abs(R - 127 / 255) < 2.5 / 255, axis=-1); rf = ~Rb
    for _ in range(3): rf = rf & np.roll(rf, 1, 0) & np.roll(rf, -1, 0) & np.roll(rf, 1, 1) & np.roll(rf, -1, 1)
    LR = _lab(R); mr = rf & (LR[..., 0] > 15) & (LR[..., 0] < 92)
    L0 = _lab(views[0]); m0 = _fg(0) & (L0[..., 0] > 15) & (L0[..., 0] < 92)
    cR, c0 = _chroma(LR, mr), _chroma(L0, m0)
    print('h3d_mvbake: v2 chroma concept %.1f, drawn front %.1f (kept %.2f)' % (cR, c0, c0 / max(cR, 1e-3)))
    if MATCH and mr.sum() > 500:
        muR = LR[mr].mean(0); sdR = LR[mr].std(0) + 1e-3
        amt = np.array([0.55, 0.9, 0.9], np.float32)                   # L only half way (no clipping), colour nearly all the way
        for i in (0, 1, 2, 3):                                         # front, sides, back; top/bottom are too different
            Li = _lab(views[i]); fi = _fg(i); mi = fi & (Li[..., 0] > 15) & (Li[..., 0] < 92)
            if mi.sum() < 500: continue
            mu = Li[mi].mean(0); sd = Li[mi].std(0) + 1e-3
            ratio = 1 + (np.clip(sdR / sd, 0.75, 1.35) - 1) * amt
            shift = np.clip((muR - mu) * amt, [-12, -15, -15], [12, 15, 15])
            out = Li.copy(); out[fi] = (Li[fi] - mu) * ratio + mu + shift
            views[i] = np.where(fi[..., None], _rgb(out), views[i]).astype(np.float32)
            print('h3d_mvbake: v2 view %d colour-matched to the concept (L %+.1f, a %+.1f, b %+.1f)' % (i, shift[0], shift[1], shift[2]))
        L0 = _lab(views[0]); print('h3d_mvbake: v2 chroma after the match: front %.1f (kept %.2f)' % (_chroma(L0, m0), _chroma(L0, m0) / max(cR, 1e-3)))
elif MATCH and len(views) >= 4:
    L0 = _lab(views[0]); f0 = _fg(0); m0 = f0 & (L0[..., 0] > 20) & (L0[..., 0] < 88)
    if m0.sum() > 500:
        mu0 = L0[m0].mean(0); sd0 = L0[m0].std(0) + 1e-3
        for i in (1, 2, 3):                                            # sides and back; top/bottom are too different to match
            Li = _lab(views[i]); fi = _fg(i); mi = fi & (Li[..., 0] > 20) & (Li[..., 0] < 88)
            if mi.sum() < 500: continue
            mu = Li[mi].mean(0); sd = Li[mi].std(0) + 1e-3
            ratio = np.clip(sd0 / sd, 0.85, 1.18)
            shift = np.clip(mu0 - mu, [-10, -8, -8], [10, 8, 8])
            out = Li.copy(); out[fi] = (Li[fi] - mu) * ratio + mu + shift
            views[i] = np.where(fi[..., None], _rgb(out), views[i]).astype(np.float32)
            print('h3d_mvbake: view %d colour-matched to the front (L %+.1f, a %+.1f, b %+.1f)' % (i, shift[0], shift[1], shift[2]))
base = None
for m in me.materials:
    if not (m and m.use_nodes): continue
    b = next((n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if b and b.inputs['Base Color'].is_linked and b.inputs['Base Color'].links[0].from_node.type == 'TEX_IMAGE':
        base = b.inputs['Base Color'].links[0].from_node.image; break
CREATED = base is None


def _uv_overlap(N=1024):
    """share of the used UV area that two or more triangles claim (stacked / mirrored UVs: one texel, two places on the model)"""
    if not me.uv_layers: return 0.0
    me.calc_loop_triangles(); uvl = me.uv_layers.active.data
    uv = np.empty(len(uvl) * 2, np.float32); uvl.foreach_get('uv', uv); uv = uv.reshape(-1, 2) * N
    lt = np.empty(len(me.loop_triangles) * 3, np.int64); me.loop_triangles.foreach_get('loops', lt); tri = uv[lt.reshape(-1, 3)]
    cnt = np.zeros((N, N), np.uint8)
    for a, b, c in tri:
        x0, x1 = int(max(0, np.floor(min(a[0], b[0], c[0])))), int(min(N - 1, np.ceil(max(a[0], b[0], c[0]))))
        y0, y1 = int(max(0, np.floor(min(a[1], b[1], c[1])))), int(min(N - 1, np.ceil(max(a[1], b[1], c[1]))))
        if x1 < x0 or y1 < y0: continue
        xs, ys = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(d) < 1e-9: continue
        l1 = ((b[1] - c[1]) * (xs - c[0]) + (c[0] - b[0]) * (ys - c[1])) / d; l2 = ((c[1] - a[1]) * (xs - c[0]) + (a[0] - c[0]) * (ys - c[1])) / d
        ins = (l1 > 0) & (l2 > 0) & (l1 + l2 < 1)
        cnt[y0:y1 + 1, x0:x1 + 1] += ins.astype(np.uint8)
    used = (cnt > 0).sum()
    return float((cnt > 1).sum()) / max(int(used), 1)


# Nov 22: the TripoSG props' _textured / _game come with UVs where most of the map is used twice (46% on the care station),
# so whatever is painted on one place shows up as shards somewhere else. Such a model gets fresh UVs and a new texture;
# its old normal / mask maps don't fit the new UVs any more, so they are unhooked here (and the install moves the files away).
# Nov 27 (KC chat request 4): checked on every bake, v1 too (was v2 only; the campfire kept 54% stacked UVs from a v1 bake),
# and from 2% stacked (was 15%): Pixal3D and smart-UV models measure 0%. MV_REUV=0 switches it off, MV_REUV_AT sets the share.
UVS_CHANGED = False
REUV_AT = float(os.environ.get('MV_REUV_AT') or 0.02)
if me.uv_layers and os.environ.get('MV_REUV', '1') != '0':   # a texture-less model's own UVs are checked too
    _ov = _uv_overlap()
    print('h3d_mvbake: UV check - %.1f%% of the used map is used twice (re-UV above %.0f%%)' % (100 * _ov, 100 * REUV_AT))
    if _ov > REUV_AT:
        bpy.ops.object.select_all(action='DESELECT'); obj.select_set(True); bpy.context.view_layer.objects.active = obj
        for uvl in list(me.uv_layers): me.uv_layers.remove(uvl)
        bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.004); bpy.ops.object.mode_set(mode='OBJECT')
        for m in me.materials:
            if not (m and m.use_nodes): continue
            nt = m.node_tree
            for n in list(nt.nodes):
                if n.type == 'TEX_IMAGE' or n.type == 'NORMAL_MAP': nt.nodes.remove(n)
        base = None
        print('h3d_mvbake: new UVs - the old ones were %d%% used twice (old normal/mask maps dropped)' % (100 * _ov))
        CREATED = True; UVS_CHANGED = True
if base is None:
    # Nov 20: a Hunyuan-made model has no texture (vertex colours only): give it UVs and a fresh 2048 texture to paint into
    bpy.ops.object.select_all(action='DESELECT'); obj.select_set(True); bpy.context.view_layer.objects.active = obj
    if not me.uv_layers:
        bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.004); bpy.ops.object.mode_set(mode='OBJECT')
    base = bpy.data.images.new('lb_base', 2048, 2048, alpha=True); base.generated_color = (0.5, 0.5, 0.5, 1.0)
    if not me.materials: me.materials.append(bpy.data.materials.new('lb_mat'))
    for i, m in enumerate(me.materials):
        if m is None: m = bpy.data.materials.new('lb_mat%d' % i); me.materials[i] = m
        m.use_nodes = True; nt = m.node_tree
        b = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if b is None:
            b = nt.nodes.new('ShaderNodeBsdfPrincipled'); out = next((n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL'), None) or nt.nodes.new('ShaderNodeOutputMaterial')
            nt.links.new(b.outputs[0], out.inputs[0])
        t = nt.nodes.new('ShaderNodeTexImage'); t.image = base; nt.links.new(t.outputs['Color'], b.inputs['Base Color'])
    print('h3d_mvbake: the model had no texture - made UVs and a 2048 texture for it')
    UVS_CHANGED = True    # a new texture: whatever normal / mask / ORM maps lie next to the old file don't belong to it
if UVS_CHANGED: print('h3d_mvbake: UVS CHANGED')   # the one tag 89v mv_install looks for (moves the stale maps to old\)
W, H = base.size
T0 = np.empty(W * H * 4, np.float32); base.pixels.foreach_get(T0); T0 = T0.reshape(H, W, 4)


def bake_float(kind, samples=1):
    """position or (shape) normal of the surface at every texel of the base colour map (world = object space here)"""
    img = bpy.data.images.new('lb_' + kind, W, H, alpha=True, float_buffer=True); img.generated_color = (0, 0, 0, 0)
    added, cut = [], []
    for m in me.materials:
        if not (m and m.use_nodes): continue
        nt = m.node_tree; n = nt.nodes.new('ShaderNodeTexImage'); n.image = img; nt.nodes.active = n; added.append((nt, n))
        if kind == 'NORMAL':
            b = next((x for x in nt.nodes if x.type == 'BSDF_PRINCIPLED'), None)
            if b and b.inputs['Normal'].is_linked:
                l = b.inputs['Normal'].links[0]; cut.append((nt, l.from_socket, l.to_socket)); nt.links.remove(l)
    sc = bpy.context.scene; sc.render.engine = 'CYCLES'; sc.cycles.samples = samples; sc.cycles.device = 'CPU'
    bpy.ops.object.select_all(action='DESELECT'); obj.select_set(True); bpy.context.view_layer.objects.active = obj
    if kind == 'AO': bpy.ops.object.bake(type='AO', use_clear=False, margin=0)
    else: bpy.ops.object.bake(type=kind, normal_space='OBJECT', use_clear=False, margin=0)
    for nt, a, b in cut: nt.links.new(a, b)
    for nt, n in added: nt.nodes.remove(n)
    A = np.empty(W * H * 4, np.float32); img.pixels.foreach_get(A); bpy.data.images.remove(img)
    return A.reshape(H, W, 4)

Pos = bake_float('POSITION'); Nb = bake_float('NORMAL')
valid = Pos[..., 3] > 0.5
P = (Pos[..., :3] - centre) * scale                                  # the same normalised space as the control maps
Nn = Nb[..., :3] * 2.0 - 1.0; Nn /= np.maximum(np.linalg.norm(Nn, axis=-1, keepdims=True), 1e-6)


# Nov 22: the views are drawn for Queue\State\<name>\clean.glb, but the build can turn the model before it goes into the asset
# folder (the care station's _textured is clean.glb turned 90 degrees: x and y swapped), so the install bake found only 10% of
# the surface and refused (every TripoSG prop's install failed this way). When the model doesn't line up as it is, try the 24
# right-angle turns of it (each normalised on its own box like h3d_mvmaps does) and use the one the views see best.
def _seen_share(Ps):
    hit = np.zeros(len(Ps), bool)
    for i, m in enumerate(cams()):
        r = np.array(m.col[0][:3]); u = np.array(m.col[1][:3]); cp = np.array(m.col[3][:3]); q = Ps - cp
        col = np.rint(((q @ r) + HALF) / (2 * HALF) * res - 0.5).astype(int); row = np.rint((HALF - (q @ u)) / (2 * HALF) * res - 0.5).astype(int)
        ok = (col >= 0) & (col < res) & (row >= 0) & (row < res); cc = np.clip(col, 0, res - 1); rr = np.clip(row, 0, res - 1)
        bg = np.all(np.abs(ctl[i, rr, cc, 3:] - 0.5) < 1e-3, axis=-1)
        hit |= ok & ~bg & (np.linalg.norm(ctl[i, rr, cc, :3] - 0.5 - Ps, axis=-1) < 0.015)
    return float(hit.mean()) if len(Ps) else 0.0
_vi = np.flatnonzero(valid.ravel())
if len(_vi):
    _smp = np.random.default_rng(3).choice(_vi, min(len(_vi), 20000), replace=False)
    _base = _seen_share(P.reshape(-1, 3)[_smp])
    if _base < 0.3 and os.environ.get('MV_ALIGN', '1') != '0':
        _v = np.empty(len(me.vertices) * 3); me.vertices.foreach_get('co', _v); _v = _v.reshape(-1, 3)
        _c = (_v.min(0) + _v.max(0)) / 2; _s = 0.5 / float(np.abs(_v - _c).max())
        import itertools
        _rots = []
        for perm in itertools.permutations(range(3)):
            for sg in itertools.product((1, -1), repeat=3):
                R = np.zeros((3, 3)); R[range(3), perm] = sg
                if np.linalg.det(R) > 0: _rots.append(R)
        Ploc = (Pos[..., :3] - _c) * _s
        best_R, best_sh = None, _base
        for R in _rots:
            sh = _seen_share((Ploc.reshape(-1, 3)[_smp]) @ R.T)
            if sh > best_sh * 1.5 and sh > (best_sh + 0.05): best_R, best_sh = R, sh
        if best_R is not None:
            P = (Ploc @ best_R.T).astype(np.float32); Nn = (Nn @ best_R.T).astype(np.float32)
            print('h3d_mvbake: the model is turned against the views - lined it up (seen %d%% -> %d%%, turn %s)' % (100 * _base, 100 * best_sh, best_R.astype(int).tolist()))
        else:
            print('h3d_mvbake: the model does not line up with the views (%d%% seen) and no right-angle turn fixes it' % (100 * _base))
# Nov 22: how close (share of the model's size) a texel must be to the surface a view shows to count as seen. The installed
# _textured/_game meshes are lighter than clean.glb the views were drawn on, so their curved parts sit further from it.
TOL = float(os.environ.get('MV_TOL') or (0.03 if V2 else 0.015))
BOTTOM = os.environ.get('MV_BOTTOM', '0') == '1'     # set MV_BOTTOM=1 to paint from the bottom view again
acc = np.zeros((H, W, 3), np.float32); wsum = np.zeros((H, W), np.float32); best = np.zeros((H, W), np.float32)
for i, m in enumerate(cams()):
    r = np.array(m.col[0][:3]); u = np.array(m.col[1][:3]); look = -np.array(m.col[2][:3]); cp = np.array(m.col[3][:3])
    if float(look[2]) > 0.9 and not BOTTOM:     # Nov 20 c: the bottom view is mostly made up (a pale glow under the campfire bowl):
        print('h3d_mvbake: view %d (from below) skipped - undersides are filled from the painted sides' % i); continue
    q = P - cp; x = q @ r; y = q @ u
    col = (x + HALF) / (2 * HALF) * res - 0.5; row = (HALF - y) / (2 * HALF) * res - 0.5
    inside = valid & (col >= 0) & (col < res - 1) & (row >= 0) & (row < res - 1)
    ci = np.clip(col, 0, res - 1.001); ri = np.clip(row, 0, res - 1.001); c0 = ci.astype(int); r0 = ri.astype(int)
    # seen: the view's position map shows this very point (within 1.5% of the model's size) and it is not the background
    pm = ctl[i, ..., :3] - 0.5; bg = np.all(np.abs(ctl[i, ..., 3:] - 0.5) < 1e-3, axis=-1)
    fg = ~bg
    for _ in range(2): fg = fg & np.roll(fg, 1, 0) & np.roll(fg, -1, 0) & np.roll(fg, 1, 1) & np.roll(fg, -1, 1)   # off the silhouette edge
    rn = np.clip(np.rint(row).astype(int), 0, res - 1); cn = np.clip(np.rint(col).astype(int), 0, res - 1)
    seen = inside & fg[rn, cn] & (np.linalg.norm(pm[rn, cn] - P, axis=-1) < TOL)
    facing = np.clip(-(Nn @ look), 0, 1)
    if abs(float(look[2])) > 0.9:          # Nov 20 b: the top/bottom views paint only top/bottom surfaces (no ghost face on the body)
        seen = seen & (np.abs(Nn[..., 2]) >= 0.7)
    w = np.where(seen, facing ** SHARP, 0).astype(np.float32)
    fx = (ci - c0)[..., None]; fy = (ri - r0)[..., None]; V = views[i]
    c = V[r0, c0] * (1 - fx) * (1 - fy) + V[r0, c0 + 1] * fx * (1 - fy) + V[r0 + 1, c0] * (1 - fx) * fy + V[r0 + 1, c0 + 1] * fx * fy
    acc += c * w[..., None]; wsum += w; best = np.maximum(best, w)
    print('h3d_mvbake: view %d sees %d%% of the surface' % (i, 100 * float((w > 0.05).sum()) / max(int(valid.sum()), 1)))
painted = wsum > 1e-4
lin = acc / np.maximum(wsum, 1e-6)[..., None]          # sRGB values like the base colour's own pixels (no conversion)
k = np.clip(best / 0.05, 0, 1)[..., None]                                            # fade in at grazing angles
if V2: k = np.ones_like(k)   # Nov 22: v2 never mixes the old texture in (on the props it is the engine's own messy paint:
                              # grey/teal shards showed through at grazing angles); what the views miss is filled in 3D below
T = T0.copy(); T[..., :3] = np.where(painted[..., None], T0[..., :3] * (1 - k) + lin * k, T0[..., :3])
FILL = os.environ.get('MV_FILL_UNSEEN', '1') != '0'
if CREATED or FILL:
    # Nov 20 b: fill the texels no view sees from the nearest painted ones. The engine's own colours there (or the grey
    # placeholder of a texture-less Hunyuan model) showed as grey speckled patches (Gargo's arms, the buddy care station's nooks).
    if CREATED: T[..., :3] = np.where(painted[..., None], lin, T[..., :3])   # no grey placeholder blended in at grazing angles
    have = painted & valid; need = valid & ~have
    if V2 and need.any() and have.sum() > 100:
        import time as _t; _t0 = _t.time()
        from mathutils.kdtree import KDTree
        src_i = np.flatnonzero(have.ravel())
        if len(src_i) > 250000: src_i = np.random.default_rng(1).choice(src_i, 250000, replace=False)
        Pf = P.reshape(-1, 3); Nf = Nn.reshape(-1, 3); Tf = T[..., :3].reshape(-1, 3)
        kd = KDTree(len(src_i))
        for j, ii in enumerate(src_i): kd.insert(Pf[ii].tolist(), j)
        kd.balance()
        need_i = np.flatnonzero(need.ravel())
        q = np.rint(Pf[need_i] / 0.004).astype(np.int64)            # ~250 cells across the model, plus which way it faces
        sg = (Nf[need_i] > 0).astype(np.int64) @ np.array([1, 2, 4])
        key = ((q[:, 0] & 0xFFFF) << 40) | ((q[:, 1] & 0xFFFF) << 24) | ((q[:, 2] & 0xFFFF) << 8) | sg
        uk, first, inv = np.unique(key, return_index=True, return_inverse=True)
        scol = Tf[src_i]; snrm = Nf[src_i]; ucol = np.zeros((len(uk), 3), np.float32)
        for u, f0 in enumerate(first):
            ii = need_i[f0]; hits = kd.find_n(Pf[ii].tolist(), 12)
            js = np.array([h[1] for h in hits]); ds = np.array([h[2] for h in hits], np.float32)
            dots = np.clip(snrm[js] @ Nf[ii], 0, 1)
            w = dots ** 2 / (ds + 0.004)
            if w.sum() < 1e-6: w = 1 / (ds + 0.004)            # nothing faces the same way: plain nearest
            ucol[u] = (scol[js] * w[:, None]).sum(0) / w.sum()
        fill = ucol[inv.ravel()]
        if V2CFG.get('ao', True):
            try:
                wd = bpy.data.worlds.new('lb_ao'); bpy.context.scene.world = wd
                v = np.empty(len(me.vertices) * 3); me.vertices.foreach_get('co', v); v = v.reshape(-1, 3)
                wd.light_settings.distance = float(np.linalg.norm(v.max(0) - v.min(0))) * 0.15
                AO = bake_float('AO', 16)[..., 0].reshape(-1)
                fill = fill * np.clip(AO[need_i], 0.7, 1.0)[:, None]
                print('h3d_mvbake: v2 AO baked (distance %.3f)' % wd.light_settings.distance)
            except Exception as e: print('h3d_mvbake: v2 no AO (%s)' % e)
        Tf[need_i] = fill; T[..., :3] = Tf.reshape(H, W, 3)
        have |= need; need[:] = False
        print('h3d_mvbake: v2 filled %d unseen texels in 3D from %d painted (%d lookups, %.0f s)' % (len(need_i), len(src_i), len(uk), _t.time() - _t0))
    for _ in range(64):
        if not need.any(): break
        grow = need & (np.roll(have, 1, 0) | np.roll(have, -1, 0) | np.roll(have, 1, 1) | np.roll(have, -1, 1))
        if not grow.any(): break
        sm = np.zeros((H, W, 3), np.float32); cnt = np.zeros((H, W), np.float32)
        for ax, sh in ((0, 1), (0, -1), (1, 1), (1, -1)):
            f = np.roll(have, sh, ax); sm += np.roll(T[..., :3], sh, ax) * f[..., None]; cnt += f
        T[grow, :3] = sm[grow] / np.maximum(cnt[grow], 1)[:, None]; have |= grow; need &= ~grow
    print('h3d_mvbake: filled the unseen texels from their painted neighbours (%d left)' % int(need.sum()))
# pad the paint past the UV island edges (texture filtering reads a few texels outside them: light seam lines otherwise)
filled = valid.copy()
for _ in range(16):
    grow = ~filled & (np.roll(filled, 1, 0) | np.roll(filled, -1, 0) | np.roll(filled, 1, 1) | np.roll(filled, -1, 1))
    if not grow.any(): break
    sm = np.zeros((H, W, 3), np.float32); cnt = np.zeros((H, W), np.float32)
    for ax, sh in ((0, 1), (0, -1), (1, 1), (1, -1)):
        f = np.roll(filled, sh, ax); sm += np.roll(T[..., :3], sh, ax) * f[..., None]; cnt += f
    T[grow, :3] = sm[grow] / np.maximum(cnt[grow], 1)[:, None]; filled |= grow
share = float((painted & valid).sum()) / max(int(valid.sum()), 1)
print('h3d_mvbake: %d%% of the surface painted from the views, the rest keeps the engine colours' % (100 * share))

# write the new base colour, swap it in, export like h3d_pbr (glb + fbx, front -Y, textures inside)
stem = os.path.splitext(dst)[0]; alb = stem + '_albedo.png'
img = bpy.data.images.new(os.path.basename(stem) + '_albedo', W, H, alpha=True); img.pixels.foreach_set(T.ravel())
img.filepath_raw = alb; img.file_format = 'PNG'; img.save()
new = bpy.data.images.load(alb, check_existing=False); new.colorspace_settings.name = 'sRGB'
for m in me.materials:
    if m and m.use_nodes:
        for n in m.node_tree.nodes:
            if n.type == 'TEX_IMAGE' and n.image is base: n.image = new
bpy.ops.object.select_all(action='DESELECT'); obj.select_set(True)
bpy.ops.export_scene.gltf(filepath=dst, export_format='GLB', use_selection=True)
bpy.ops.export_scene.fbx(filepath=stem + '.fbx', use_selection=True, add_leaf_bones=False, bake_anim=False,
                         axis_forward='-Z', axis_up='Y', path_mode='COPY', embed_textures=True)
print('h3d_mvbake: saved %s' % dst)

if PREV:   # 4 quick renders (Eevee) to look at: front, right, back, left
    os.makedirs(PREV, exist_ok=True); sc = bpy.context.scene
    # Nov 20: CPU only (Cycles, few samples). Eevee ran on the Dell's display card (1660 Super on a riser) and blue-screened it (0x116)
    sc.render.engine = 'CYCLES'; sc.cycles.device = 'CPU'; sc.cycles.samples = 12
    sc.render.resolution_x = sc.render.resolution_y = 512; sc.render.film_transparent = False
    wd = bpy.data.worlds.new('w'); sc.world = wd; wd.use_nodes = True; wd.node_tree.nodes['Background'].inputs[0].default_value = (0.9, 0.9, 0.92, 1)
    wd.node_tree.nodes['Background'].inputs[1].default_value = 1.0
    sc.view_settings.view_transform = 'Standard'
    bpy.ops.object.light_add(type='SUN', rotation=(math.radians(45), 0, math.radians(20))); bpy.context.active_object.data.energy = 2.5
    cam = bpy.data.objects.new('pc', bpy.data.cameras.new('pc')); sc.collection.objects.link(cam); sc.camera = cam
    cam.data.type = 'ORTHO'
    v = np.empty(len(me.vertices) * 3); me.vertices.foreach_get('co', v); v = v.reshape(-1, 3)
    ctr = Vector(((v.min(0) + v.max(0)) / 2).tolist()); span = float((v.max(0) - v.min(0)).max()); cam.data.ortho_scale = span * 1.15
    for j, az in enumerate((0, 90, 180, 270)):
        a = math.radians(az); d = Vector((math.sin(a), -math.cos(a), 0.12)).normalized()
        cam.location = ctr + d * span * 3; cam.rotation_euler = (ctr - cam.location).to_track_quat('-Z', 'Y').to_euler()
        sc.render.filepath = os.path.join(PREV, 'mv_%d.png' % j); bpy.ops.render.render(write_still=True)

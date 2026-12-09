# h3d_texmesh.py (v3 Nov 15: people are labelled by position, not normals - no face smear / blotches) - game mesh with a real TEXTURE (not vertex colours): the front picture is projected onto the
# front of the model and the back picture (back.png next to it, if present) onto the back, packed side by side
# into one texture. Keeps fine detail (faces, eyes, prints) that vertex colours blur. For smooth/organic assets
# and characters. Output .glb has the texture embedded.
#
#   blender.exe -b --factory-startup --python h3d_texmesh.py -- in_clean.glb front.png out.glb [faces=50000] [back.png]
# Pictures called back.png, left.png and right.png next to the front picture are used automatically
# (left.png = seen from the character's left side, so the character faces picture-left).
import os, sys, bpy, bmesh
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from h3d_project import load_picture, fit_view, _bbox, _box_blur, known_front

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if len(argv) < 3:
    print("usage: ... -- in.glb front.png out.glb [faces] [back.png | prop]"); sys.exit(1)
src, front, dst = argv[0], argv[1], argv[2]
target = int(argv[3]) if len(argv) > 3 else 50000
# "prop" as the last word = an object, not a character: hidden sides get plain colour bands instead of a soft copy
# of the front, and surfaces the picture only saw at a glancing angle (a worktop, say) are treated as hidden too
is_prop = 'prop' in argv[4:]
is_creature = 'creature' in argv[4:]          # Nov 15: Run-Queue passes it for buddies / creatures
back = argv[4] if len(argv) > 4 and argv[4] not in ('prop', 'creature') else os.path.join(os.path.dirname(os.path.abspath(front)), 'back.png')
if not os.path.isfile(back): back = None

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
bpy.ops.object.select_all(action='DESELECT')
for o in meshes: o.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
if len(meshes) > 1: bpy.ops.object.join()
obj = bpy.context.view_layer.objects.active
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
# close the small holes Hunyuan leaves in the surface (they show as dark specks) and make the faces point outward
bpy.ops.object.mode_set(mode='EDIT')
bpy.ops.mesh.select_all(action='SELECT')
bpy.ops.mesh.remove_doubles(threshold=1e-5)
bpy.ops.mesh.select_all(action='SELECT')
bpy.ops.mesh.fill_holes(sides=24)   # the small ones now; the big ones are closed after the mesh is simplified (below)
bpy.ops.mesh.select_all(action='SELECT')
bpy.ops.mesh.quads_convert_to_tris()
bpy.ops.mesh.normals_make_consistent(inside=False)
bpy.ops.object.mode_set(mode='OBJECT')
_bm = bmesh.new(); _bm.from_mesh(obj.data)
if _bm.calc_volume(signed=True) < 0:            # the whole surface came out inside-out: turn it round
    bmesh.ops.reverse_faces(_bm, faces=_bm.faces); _bm.to_mesh(obj.data); obj.data.update()
    print("h3d_texmesh: faces were inside-out - flipped")
_bm.free()
before = len(obj.data.polygons)
if before > target:
    m = obj.modifiers.new("dec", 'DECIMATE'); m.ratio = target / before
    bpy.ops.object.modifier_apply(modifier=m.name)
# close the openings that are left (they show as see-through gaps in Unity, which hides back faces). Only the open
# edges are selected and the caps are split into well-shaped triangles - capping with everything selected and plain
# triangles made Blender's automatic skin weights fail on the whole mesh.
bpy.ops.object.mode_set(mode='EDIT')
bpy.ops.mesh.select_all(action='DESELECT')
bpy.ops.mesh.select_non_manifold(extend=False, use_wire=False, use_boundary=True, use_multi_face=False, use_non_contiguous=False, use_verts=False)
bpy.ops.mesh.fill_holes(sides=0)
bpy.ops.mesh.quads_convert_to_tris(quad_method='BEAUTY', ngon_method='BEAUTY')
bpy.ops.mesh.select_all(action='SELECT')
bpy.ops.mesh.normals_make_consistent(inside=False)
bpy.ops.object.mode_set(mode='OBJECT')
me = obj.data
print("h3d_texmesh: faces %d -> %d" % (before, len(me.polygons)))

V = np.array([v.co[:] for v in me.vertices])
frgb, fmask = load_picture(front)
# a prop with only one picture: the picture AI often draws it from a corner, so the camera angle is fitted too
_pd = os.path.dirname(os.path.abspath(front))
_alone = not back and not any(os.path.isfile(os.path.join(_pd, n)) for n in ('left.png', 'right.png'))
# a prop with a front and a back picture (no sides) may still be drawn from a corner: the back picture is then the
# view from the opposite corner, so the camera fit is still wanted
_pair = bool(back) and is_prop and not any(os.path.isfile(os.path.join(_pd, n)) for n in ('left.png', 'right.png'))
_known = known_front(src)      # Nov 22 (audit K2): TripoSG / Pixal3D / TRELLIS.2 already face -Y: the front is not guessed
to_front, report = fit_view(V, fmask, free=_alone or _pair, fixed=_known)
_wide = _alone and is_prop
axis, flip, hmin, hmax, zmin, zmax = to_front.view
print("h3d_texmesh:", report)

# atlas tiles: front | back on the top row, left | right on the bottom row (when side pictures exist)
depth = 1 - axis
front_sign = (-1 if not flip else 1) if axis == 0 else (1 if not flip else -1)   # glTF front = Blender -Y
left_sign = 1 if not flip else -1          # the character's left along the width axis (picture-right = their left)
pdir = os.path.dirname(os.path.abspath(front))
def find(name, given=None):
    p = given or os.path.join(pdir, name)
    return p if os.path.isfile(p) else None
left, right = find('left.png'), find('right.png')
if left and not right: right = None
four = bool(left or right)

def fit_tile(img, W=1024, H=1024):
    """picture (HxWx3) -> square tile, plus its mask bbox scaled into tile pixels"""
    h, w = img.shape[:2]
    ys = (np.arange(H) * h / H).astype(int); xs = (np.arange(W) * w / W).astype(int)
    return img[np.ix_(ys, xs)], (W / w, H / h)

is_char = not is_prop and not is_creature
def inward_fill(rgb, mask):
    """Nov 15: for people. Outside the outline, take the colour of the nearest body pixel TOWARD THE MIDDLE on the same
    row (so the gap between a hanging hand and the thigh gets trouser colour, not skin). Rows with nothing toward the
    middle keep the old fill."""
    core = mask.copy()
    for _ in range(4):
        core = core & np.roll(core, 1, 0) & np.roll(core, -1, 0) & np.roll(core, 1, 1) & np.roll(core, -1, 1)
    xs = np.nonzero(mask.any(0))[0]
    if not len(xs): return rgb
    xc = int((xs.min() + xs.max()) / 2)
    out = rgb.copy(); W = rgb.shape[1]; idx = np.arange(W)
    for y in np.nonzero(core.any(1))[0]:
        c = core[y]
        # nearest core pixel at or to the right (for the left half) / at or to the left (for the right half)
        nxt = np.where(c, idx, W); nxt = np.minimum.accumulate(nxt[::-1])[::-1]
        prv = np.where(c, idx, -1); prv = np.maximum.accumulate(prv)
        L = (~c) & (idx < xc) & (nxt <= xc); R = (~c) & (idx >= xc) & (prv >= xc)
        out[y, L] = rgb[y, nxt[L]]; out[y, R] = rgb[y, prv[R]]
    return out
if is_char:
    frgb = inward_fill(frgb, fmask)
tiles = {}      # label -> (tile image, function points -> (u, v) inside the tile, 0-1, v down)
ft, (sx, sy) = fit_tile(frgb)
def uv_front(p):
    px, py = to_front(p); return px / frgb.shape[1], py / frgb.shape[0]
tiles[0] = (ft, uv_front)

def boxed(img_path, ufun, inward=False):
    rgb, mask = load_picture(img_path)
    if inward: rgb = inward_fill(rgb, mask)
    x0, x1, y0, y1 = _bbox(mask)
    def f(p):
        u = ufun(p); v = (zmax - p[:, 2]) / max(zmax - zmin, 1e-9)
        return (x0 + u * (x1 - x0)) / rgb.shape[1], (y0 + v * (y1 - y0)) / rgb.shape[0]
    return fit_tile(rgb)[0], f

def u_width(p):
    u = (p[:, axis] - hmin) / max(hmax - hmin, 1e-9)
    return 1 - u if flip else u
s_all = V[:, depth] * front_sign; smin, smax = s_all.min(), s_all.max()
def u_depth(p):                              # 0 at the front of the model, 1 at the back
    return (smax - p[:, depth] * front_sign) / max(smax - smin, 1e-9)

cam_free = getattr(to_front, 'free', None)
def cam_axes(az, el, opposite=False):
    a, e = np.radians(az), np.radians(el)
    if opposite:      # camera half way round the object, same height: its right is our left, its up leans the other way
        return np.array([np.sin(a), -np.cos(a), 0.0]), np.array([np.sin(e) * np.cos(a), np.sin(e) * np.sin(a), np.cos(e)])
    return np.array([-np.sin(a), np.cos(a), 0.0]), np.array([-np.sin(e) * np.cos(a), -np.sin(e) * np.sin(a), np.cos(e)])
def boxed_cam(img_path, r, u):
    # the picture is an orthographic view along -(r x u): place the model's outline seen that way onto the picture's outline
    rgb, mask = load_picture(img_path)
    x0, x1, y0, y1 = _bbox(mask)
    X, Y = V @ r, V @ u
    xmin, xw, ymax, yh = X.min(), max(np.ptp(X), 1e-9), Y.max(), max(np.ptp(Y), 1e-9)
    def f(p):
        uu = (p @ r - xmin) / xw; vv = (ymax - p @ u) / yh
        return (x0 + uu * (x1 - x0)) / rgb.shape[1], (y0 + vv * (y1 - y0)) / rgb.shape[0]
    return fit_tile(rgb)[0], f
if back and cam_free:
    tiles[1] = boxed_cam(back, *cam_axes(cam_free[0], cam_free[1], opposite=True))
    print("h3d_texmesh: back picture placed as the view from the opposite corner")
elif back: tiles[1] = boxed(back, lambda p: 1 - u_width(p), inward=is_char)
def make_soft(_wide):
    # no picture of the back: use a heavily blurred copy of the front, so the back of the head gets the
    # hair/clothes colours without a second face printed on it
    fx0, fx1, fy0, fy1 = _bbox(fmask)
    # Only the object's own pixels are blurred (the white background used to bleed in as pale streaks). A prop with a
    # single picture gets a much wider blur: its hidden sides become broad areas of the object's colours instead
    # of a smeared, melted-looking copy of the front.
    _m = fmask.astype(np.float64)[:, :, None]
    _size = max(fx1 - fx0, fy1 - fy0)
    def _blur1(img, r, axis):
        if r < 1: return img
        c = np.cumsum(np.pad(img, [(r + 1, r) if a == axis else (0, 0) for a in range(3)], mode='edge'), axis=axis)
        return (np.take(c, np.arange(2 * r + 1, c.shape[axis]), axis=axis) - np.take(c, np.arange(0, c.shape[axis] - 2 * r - 1), axis=axis)) / (2 * r + 1)
    # Nov 15: small dark details (eyes, mouth, outlines) survived the light blur as a ghost face on the back (easel,
    # desk; creatures and props only). First swap anything clearly darker than its wider surroundings for the surroundings' colour; big dark
    # areas (hair, a black jacket) are as dark as their surroundings and stay.
    _src = frgb
    if not _wide and (is_creature or is_prop):     # not for people: their dark hair would count as a 'detail'
        _r = max(4, int(0.08 * _size)); _n, _d = frgb * _m, _m
        _n, _d = _blur1(_blur1(_n, _r, 1), _r, 0), _blur1(_blur1(_d, _r, 1), _r, 0)
        _wider = np.where(_d > 0.004, _n / np.maximum(_d, 0.004), frgb)
        _lum = lambda a: a[..., 0] * 0.2126 + a[..., 1] * 0.7152 + a[..., 2] * 0.0722
        _dark = (_lum(frgb) < _lum(_wider) - 0.12)[..., None]
        _src = np.where(_dark, _wider, frgb)
    # props: blur far sideways but little up and down, so every height keeps its own colour (worktop, body, base)
    _rx, _ry = (int(0.45 * _size), max(2, int(0.012 * _size))) if _wide else (max(3, int(0.045 * _size)),) * 2
    _num, _den = _src * _m, _m
    for _ in range(2 if _wide else 1):
        _num, _den = _blur1(_blur1(_num, _rx, 1), _ry, 0), _blur1(_blur1(_den, _rx, 1), _ry, 0)
    _mean = (_src * _m).sum(axis=(0, 1)) / max(_m.sum(), 1.0)
    _soft = np.where(_den > 0.004, _num / np.maximum(_den, 0.004), _mean)
    return _soft
if not back: tiles[1] = (fit_tile(make_soft(_wide))[0], uv_front)
# a prop with a real back picture still has surfaces neither picture shows well (a worktop, the end panels of a
# shelf): they get the plain colour bands, in the spare tile, instead of shards of whichever picture is nearer
_bands = bool(back) and is_prop and not (left or right)
if _bands:
    tiles[2] = (fit_tile(make_soft(True))[0], uv_front); four = True
if left:  tiles[2] = boxed(left, u_depth)                    # seen from the character's left: front is picture-left
if right: tiles[3] = boxed(right, lambda p: 1 - u_depth(p))

# which picture each face uses: by the way it points, then smoothed so no stray faces are left speckled
N = np.array([p.normal[:] for p in me.polygons])
nd = N[:, depth] * front_sign; nw = N[:, axis] * left_sign
label = np.where(nd >= 0, 0, 1 if 1 in tiles else 0)
if cam_free and back:
    # corner view with a picture from the opposite corner: each face takes whichever camera it points towards more
    r_, u_ = cam_axes(cam_free[0], cam_free[1]); rb, ub = cam_axes(cam_free[0], cam_free[1], opposite=True)
    to_cam = np.cross(r_, u_)
    label = np.where(N @ to_cam >= N @ np.cross(rb, ub), 0, 1)
    # inner surfaces near the front (inside a screen hood, under a worktop lip) point backwards but are only ever
    # seen from the front: keep them on the front picture
    _s = np.array([q.center[:] for q in me.polygons]) @ to_cam
    label = np.where(_s > _s.max() - 0.3 * np.ptp(_s), 0, label)
elif cam_free:
    # three-quarter picture: a face takes the picture when it points towards that camera, wherever it sits
    a, e = np.radians(cam_free[0]), np.radians(cam_free[1])
    r_ = np.array([-np.sin(a), np.cos(a), 0.0]); u_ = np.array([-np.sin(e) * np.cos(a), -np.sin(e) * np.sin(a), np.cos(e)])
    to_cam = np.cross(r_, u_)                 # right x up points at the camera (anything else would mirror the picture)
    label = np.where(N @ to_cam > (0.33 if _wide else 0.12), 0, 1)
elif _wide:
    to_cam = np.zeros(3); to_cam[depth] = front_sign
    label = np.where(N @ to_cam > 0.33, 0, 1)
elif not back:
    # with no real back picture, also go by position: anything in the rear 40% of the model's depth is "back"
    # (stops a face showing through on the back of the head where the hair shell points the wrong way)
    fc = np.array([p.center[:] for p in me.polygons])[:, depth] * front_sign
    label = np.where(fc < smin + 0.4 * (smax - smin), 1, label)
if _bands:
    if cam_free: _fb, _bb = to_cam, np.cross(rb, ub)
    else: _fb = np.zeros(3); _fb[depth] = front_sign; _bb = -_fb
    label = np.where(np.maximum(N @ _fb, N @ _bb) < 0.35, 2, label)
SIDE = 1.25                                   # sides only where the face clearly points sideways
if 2 in tiles and not _bands: label = np.where(nw > SIDE * np.abs(nd), 2, label)
if 3 in tiles: label = np.where(-nw > SIDE * np.abs(nd), 3, label)
if is_char and (2 in tiles or 3 in tiles):
    # Nov 15: in a side picture the hanging arm and hand are drawn over the thigh and hip, so below the shoulders the
    # side pictures painted skin streaks down the trousers. People use them only for the head and neck (ears, hair).
    _zc = np.array([q.center[:] for q in me.polygons])[:, 2]
    _low = _zc < zmax - 0.19 * (zmax - zmin)
    label = np.where(_low & (label >= 2), np.where(nd >= 0, 0, 1 if 1 in tiles else 0), label)
    # ...and not the front of the face either: the sides of the eye bulges, nose and cheeks point sideways too, and
    # the side pictures only show hair and ear there (patchy scraps round the eyes). Side pictures = sides and back of the head.
    _sc = np.array([q.center[:] for q in me.polygons])[:, depth] * front_sign
    _hv = V[V[:, 2] >= zmax - 0.19 * (zmax - zmin)][:, depth] * front_sign
    if len(_hv):
        _front_face = (~_low) & (_sc > _hv.max() - 0.38 * np.ptp(_hv))
        label = np.where(_front_face & (label >= 2), 0, label)
if is_char and not cam_free:
    # v3 (Nov 15): for people, WHERE a face sits decides front/back and left/right, not which way it points.
    # Hunyuan's character meshes carry patches whose normals point inward (and inner shells), so going by the normal put
    # the back picture onto bits of the face and swapped left/right pictures on the head (npc_contractor: moustache and
    # eye smeared round the cheek, blotches down the shirt). Now:
    #   front half of the body at that height -> front picture, rear half -> back picture (one clean seam down the side)
    #   head + neck surfaces that are clearly sideways (by the size of the normal, not its sign) -> side picture of the
    #   side they sit on, except the face itself (the front ~third of the head), which always keeps the front picture
    _c = np.array([q.center[:] for q in me.polygons]); _z = _c[:, 2]
    _s = _c[:, depth] * front_sign; _w = _c[:, axis] * left_sign
    NB = 48
    _bin = lambda zz: np.clip(((zz - zmin) / max(zmax - zmin, 1e-9) * NB).astype(int), 0, NB - 1)
    _vb = _bin(V[:, 2]); _vs = V[:, depth] * front_sign; _vw = V[:, axis] * left_sign
    _mids, _midw = np.full(NB, (smin + smax) / 2), np.full(NB, np.nan)
    for b in range(NB):
        m = _vb == b
        if m.any(): _mids[b] = (_vs[m].min() + _vs[m].max()) / 2; _midw[b] = (_vw[m].min() + _vw[m].max()) / 2
    _midw = np.where(np.isnan(_midw), np.nanmean(_midw), _midw)
    _fb = _bin(_z)
    label = np.where(_s >= _mids[_fb], 0, 1 if 1 in tiles else 0)
    if 2 in tiles or 3 in tiles:
        _head = _z >= zmax - 0.19 * (zmax - zmin)
        _hv = V[V[:, 2] >= zmax - 0.19 * (zmax - zmin)][:, depth] * front_sign
        _face = _head & (_s > _hv.max() - 0.33 * np.ptp(_hv))
        _sideways = np.abs(nw) > SIDE * np.abs(nd)
        _on_left = _w >= _midw[_fb]
        _side = _head & _sideways & ~_face
        if 2 in tiles: label = np.where(_side & _on_left, 2, label)
        if 3 in tiles: label = np.where(_side & ~_on_left, 3, label)
bm = bmesh.new(); bm.from_mesh(me); bm.faces.ensure_lookup_table()
pairs = np.array([(e.link_faces[0].index, e.link_faces[1].index) for e in bm.edges if len(e.link_faces) == 2])
bm.free()
if len(pairs):
    for _ in range(4):
        votes = np.zeros((len(label), 4), np.int32)
        np.add.at(votes, (pairs[:, 0], label[pairs[:, 1]]), 1)
        np.add.at(votes, (pairs[:, 1], label[pairs[:, 0]]), 1)
        own = votes[np.arange(len(label)), label]
        best = votes.argmax(1)
        label = np.where(votes.max(1) > own, best, label)     # switch only when outvoted by the neighbours

T = 1024
if four:
    atlas = np.ones((2 * T, 2 * T, 3), np.float32)
    origin = {0: (0, 0), 1: (T, 0), 2: (0, T), 3: (T, T)}; AW, AH = 2 * T, 2 * T
else:
    atlas = np.ones((T, 2 * T, 3), np.float32)
    origin = {0: (0, 0), 1: (T, 0)}; AW, AH = 2 * T, T
for k in origin:
    img = tiles[k][0] if k in tiles else tiles[0][0]
    ox, oy = origin[k]; atlas[oy:oy + T, ox:ox + T] = img

uv_layer = me.uv_layers.new(name="UVMap")
me.uv_layers.active = uv_layer
loops_v = np.array([l.vertex_index for l in me.loops])
P = V[loops_v]
loop_face = np.empty(len(me.loops), int)
for p in me.polygons: loop_face[p.loop_start:p.loop_start + p.loop_total] = p.index
lab = label[loop_face]
U = np.zeros(len(P)); Vv = np.zeros(len(P))
for k, (img, f) in tiles.items():
    sel = lab == k
    if not sel.any(): continue
    u, v = f(P[sel]); ox, oy = origin[k]
    pad = 2.0 / T
    U[sel] = (ox + np.clip(u, pad, 1 - pad) * T) / AW
    Vv[sel] = 1 - (oy + np.clip(v, pad, 1 - pad) * T) / AH
print("h3d_texmesh: faces per picture - front %d, back %d, left %d, right %d" % tuple((label == k).sum() for k in range(4)))
uv_layer.data.foreach_set("uv", np.stack([U, Vv], 1).astype(np.float32).ravel())

# texture image
img = bpy.data.images.new("albedo", atlas.shape[1], atlas.shape[0], alpha=True)
px = np.concatenate([atlas[::-1], np.ones(atlas.shape[:2] + (1,), np.float32)], axis=2)
img.pixels.foreach_set(px.astype(np.float32).ravel())
dst = os.path.abspath(dst)
tex_path = os.path.splitext(dst)[0] + "_albedo.png"
img.filepath_raw = tex_path; img.file_format = 'PNG'; img.save()

for c in list(me.color_attributes): me.color_attributes.remove(c)
me.materials.clear()
mat = bpy.data.materials.new("textured"); mat.use_nodes = True
nt = mat.node_tree; bsdf = nt.nodes.get("Principled BSDF")
tn = nt.nodes.new("ShaderNodeTexImage"); tn.image = img
nt.links.new(tn.outputs["Color"], bsdf.inputs["Base Color"])
bsdf.inputs["Roughness"].default_value = 0.8
me.materials.append(mat)
for p in me.polygons: p.use_smooth = True

# turn the model so the side shown in the picture faces forward (Blender -Y, which is "forward" for the character rig
# and comes out as the object's forward in Unity). Hunyuan does not always put the front on the same side.
import math
if cam_free: _f = to_cam.copy()
else: _f = np.zeros(3); _f[depth] = front_sign
_f[2] = 0
_ax = int(np.argmax(np.abs(_f[:2]))); _fv = np.zeros(2); _fv[_ax] = np.sign(_f[_ax])
_turn = math.atan2(-1.0, 0.0) - math.atan2(_fv[1], _fv[0])
_turn = (_turn + math.pi) % (2 * math.pi) - math.pi
if _known: _turn = 0.0      # Nov 22: never turn a known-front model - _game, clean.glb, voxels and the paint maps are not turned either
if abs(_turn) > 1e-3:
    obj.rotation_mode = 'XYZ'; obj.rotation_euler = (0.0, 0.0, _turn)      # (the glTF importer leaves objects in quaternion mode)
    bpy.ops.object.select_all(action='DESELECT'); obj.select_set(True); bpy.context.view_layer.objects.active = obj
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)
    print("h3d_texmesh: turned %d degrees so the pictured side faces forward" % round(math.degrees(_turn)))

bpy.ops.object.select_all(action='DESELECT'); obj.select_set(True)
bpy.ops.export_scene.gltf(filepath=dst, export_format='GLB', use_selection=True)
print("h3d_texmesh: saved", dst, "and", tex_path)
# Unity does not read .glb, so a .fbx goes next to it (texture inside, named .png so Unity recognises it)
try:
    img.name = os.path.basename(tex_path)
    bpy.ops.export_scene.fbx(filepath=os.path.splitext(dst)[0] + ".fbx", use_selection=True, add_leaf_bones=False, bake_anim=False,
                             axis_forward='-Z', axis_up='Y', path_mode='COPY', embed_textures=True)
    print("h3d_texmesh: saved", os.path.splitext(dst)[0] + ".fbx")
except Exception as e:
    print("h3d_texmesh: FBX export failed:", e)
    raise      # Nov 22 (audit S7): a missing .fbx must fail the step - Unity reads the .fbx, not the .glb

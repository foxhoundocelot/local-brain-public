# h3d_rig_limbs.py - a skeleton WITH LIMBS and three animations for creatures that are not people (Battle Buddies,
# animals, living objects). Successor to h3d_rig_creature.py (which only had a spine, so creatures just bounced).
#
#   blender.exe -b --factory-startup --python h3d_rig_limbs.py -- in_textured.glb out_basename [height_m] [preview_prefix]
#
# Writes out_basename.glb / .fbx with the skeleton, skin weights and three looping clips:
#   Idle (2 s)  - body bounce + limbs sway gently
#   Walk (1 s)  - legs step left/right in turn, arms swing the other way, body bobs (in place: the game moves it)
#   Happy (1 s) - a hop with arms up
# With a preview_prefix it also renders still frames of the clips (preview_prefix_<clip>_<n>.png) for checking.
#
# How limbs are found: the model is looked at from the front (or from the side if it is longer than wide). Thin
# parts that stick out of the main body are limbs. A "morphological opening" (shrink then grow the silhouette by
# about an eighth of the body's width) wipes out anything thinner than that and leaves the body; what's left over
# is limbs. Each limb gets a 2-bone chain from where it meets the body to its far end and is named by where it is:
#   Leg_L/R (reaches the bottom), Arm_L/R (sticks out sideways), Top (antenna, handle, ear), Tail (long creatures).
# Separate big blobs that hang off a limb (Sticky-Icky's heads on their stems) ride on that limb's last bone.
# Creatures with no limbs at all (a stapler) get a Jaw: the top-front part opens and closes.
# Nov 15: creatures WITHOUT ARMS no longer get limbs here at all (exit 3 -> spine-only rig, they float or bounce).
# v2 (Nov 15): limb vertices are checked in 3D (nearer the limb than the spine) and all weights are smoothed over the
# surface with texture seams welded, which fixes the spikes, tears and folds at shoulders, hips and fins. Floor slabs
# baked into the mesh are cut off first, and a quality gate plays every clip and rejects a rig that still tears or folds
# (exit 3 -> Run-Queue falls back to the spine-only rig).
import os, sys, math, bpy
import numpy as np
from mathutils import Vector, Quaternion, Matrix

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if len(argv) < 2:
    print("usage: blender -b --factory-startup --python h3d_rig_limbs.py -- in.glb out_basename [height_m] [preview_prefix]"); sys.exit(1)
src, dst = argv[0], argv[1]
preview = argv[3] if len(argv) > 3 else ''

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
if not meshes: print("h3d_rig_limbs: no mesh in", src); sys.exit(1)
for o in bpy.context.scene.objects: o.select_set(False)
for o in meshes: o.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
if len(meshes) > 1: bpy.ops.object.join()
body = bpy.context.view_layer.objects.active
body.parent = None
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
for o in list(bpy.context.scene.objects):
    if o.type != 'MESH': bpy.data.objects.remove(o, do_unlink=True)
body.name = "Body"

# v2 (Nov 15): some models come out of the 3D step standing on a thin "floor slab" (part of the picture's ground baked into
# the mesh: Grumpy Orange, Fox Scout, Anteater, Grubmaw). The rig then mistakes the slab for fins or a tail and drags it
# around. Cut it off first: faces near the ground that spread well beyond the creature's own footprint go.
def remove_floor_slab(ob):
    """v3: a floor sheet baked into the mesh. Bottom faces (lowest 6% of the height) stay only where real body sits just
    above them (vertices between 6% and 20% of the height, on a 2D grid widened by two cells). Everything else in the
    bottom band goes: a wide slab around the feet AND a thin sheet under a long body (anteater, grubmaw)."""
    import bmesh as _bm
    P = np.array([v.co[:] for v in ob.data.vertices]); lo_, hi_ = P.min(0), P.max(0); h_ = hi_[2] - lo_[2]
    if h_ <= 0: return 0
    # only when there IS a slab: the bottom band spreads well past the body above it (same test as v2)
    band = P[:, 2] < lo_[2] + 0.06 * h_
    up = (P[:, 2] > lo_[2] + 0.15 * h_) & (P[:, 2] < lo_[2] + 0.6 * h_)
    if band.sum() < 20 or up.sum() < 20: return 0
    fp = P[up][:, :2].max(0) - P[up][:, :2].min(0)
    if ((P[band][:, :2].max(0) - P[band][:, :2].min(0)) < fp * 1.45).all(): return 0
    z = P[:, 2] - lo_[2]
    above = P[(z > 0.06 * h_) & (z < 0.20 * h_)][:, :2]
    if len(above) < 20: return 0
    o = P[:, :2].min(0); span = float(max(np.ptp(P[:, 0]), np.ptp(P[:, 1]))); cell = max(span / 60.0, 1e-5)
    G = np.zeros((int(np.ptp(P[:, 0]) / cell) + 8, int(np.ptp(P[:, 1]) / cell) + 8), bool)
    ij = ((above - o) / cell).astype(int) + 4; G[ij[:, 0], ij[:, 1]] = True
    for _ in range(2):                                   # widen by two cells (no SciPy inside Blender)
        g = G.copy(); g[1:] |= G[:-1]; g[:-1] |= G[1:]; g[:, 1:] |= G[:, :-1]; g[:, :-1] |= G[:, 1:]; G = g
    bm = _bm.new(); bm.from_mesh(ob.data)
    dead = []; area_dead = 0.0; area_all = 0.0
    for f in bm.faces:
        area_all += f.calc_area()
        if max(v.co.z for v in f.verts) < lo_[2] + 0.06 * h_:
            c = f.calc_center_median(); i = int((c.x - o[0]) / cell) + 4; j = int((c.y - o[1]) / cell) + 4
            if not (0 <= i < G.shape[0] and 0 <= j < G.shape[1] and G[i, j]): dead.append(f); area_dead += f.calc_area()
            elif max(v.co.z for v in f.verts) < lo_[2] + 0.012 * h_ and abs(f.normal.z) > 0.9:     # the sheet itself, right at floor level
                dead.append(f); area_dead += f.calc_area()
    if not dead or area_dead < 0.002 * area_all:          # a few stray faces: not a floor, leave the mesh alone
        bm.free(); return 0
    _bm.ops.delete(bm, geom=dead, context='FACES')
    loose = [v for v in bm.verts if not v.link_faces]; _bm.ops.delete(bm, geom=loose, context='VERTS')
    bm.verts.ensure_lookup_table()
    seen = set(); parts = []
    for v in bm.verts:
        if v.index in seen: continue
        stack = [v]; comp = []; seen.add(v.index)
        while stack:
            x = stack.pop(); comp.append(x)
            for e in x.link_edges:
                y = e.other_vert(x)
                if y.index not in seen: seen.add(y.index); stack.append(y)
        parts.append(comp)
    if len(parts) > 1:
        big = max(len(c) for c in parts)
        for c in parts:
            if len(c) < big and max(x.co.z for x in c) < lo_[2] + 0.08 * h_:
                _bm.ops.delete(bm, geom=c, context='VERTS')
    bm.to_mesh(ob.data); bm.free(); ob.data.update()
    print("floor slab removed: %d faces (%.1f%% of the surface)" % (len(dead), 100 * area_dead / max(area_all, 1e-9)))
    return len(dead)
remove_floor_slab(body)

V = np.array([v.co[:] for v in body.data.vertices])
lo, hi = V.min(0), V.max(0); size = hi - lo; H = size[2]
cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
long = max(size[0], size[1]) > 1.4 * H
side_view = size[1] > size[0] * 1.15                     # longer front-to-back than wide: look from the side
U = 1 if side_view else 0                                 # the horizontal axis of the picture we look at
D = 1 - U                                                 # the depth axis

# ------------------------------------------------------------------ silhouette and limbs (numpy only, no scipy)
N = 96
span = max(size[U], H) * 1.04
px = span / N
ou, oz = (lo[U] + hi[U]) / 2 - span / 2, lo[2] - span * 0.02
gi = np.clip(((V[:, U] - ou) / px).astype(int), 0, N - 1)
gj = np.clip(((V[:, 2] - oz) / px).astype(int), 0, N - 1)
occ = np.zeros((N, N), bool); occ[gj, gi] = True
# the vertices alone are too sparse (a few thousand), so paint the triangles in as well: points spread over each face
body.data.calc_loop_triangles()
tri = np.array([t.vertices[:] for t in body.data.loop_triangles], int)
if len(tri):
    A, B, C = V[tri[:, 0]], V[tri[:, 1]], V[tri[:, 2]]
    ext = np.maximum(np.abs(B - A)[:, [U, 2]].max(1), np.abs(C - A)[:, [U, 2]].max(1))
    steps = np.clip(np.ceil(ext / (px * 0.7)).astype(int), 1, 24)
    for s in np.unique(steps):
        sel = steps == s; a_, b_, c_ = A[sel], B[sel], C[sel]
        for i in range(s + 1):
            for j in range(s + 1 - i):
                u_, v_ = i / s, j / s; q = a_ + u_ * (b_ - a_) + v_ * (c_ - a_)
                occ[np.clip(((q[:, 2] - oz) / px).astype(int), 0, N - 1), np.clip(((q[:, U] - ou) / px).astype(int), 0, N - 1)] = True

def shift(a, dj, di):
    out = np.zeros_like(a)
    sj0, sj1 = max(0, dj), N + min(0, dj); si0, si1 = max(0, di), N + min(0, di)
    out[sj0:sj1, si0:si1] = a[sj0 - dj:sj1 - dj, si0 - di:si1 - di]
    return out
def dilate(a, r):
    out = a.copy()
    for dj in range(-r, r + 1):
        for di in range(-r, r + 1):
            if dj * dj + di * di <= r * r: out |= shift(a, dj, di)
    return out
def erode(a, r): return ~dilate(~a, r)
def label(a):
    lab = np.zeros(a.shape, int); n = 0
    for j, i in zip(*np.nonzero(a)):
        if lab[j, i]: continue
        n += 1; stack = [(j, i)]; lab[j, i] = n
        while stack:
            y, x = stack.pop()
            for yy, xx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1), (y + 1, x + 1), (y - 1, x - 1), (y + 1, x - 1), (y - 1, x + 1)):
                if 0 <= yy < N and 0 <= xx < N and a[yy, xx] and not lab[yy, xx]: lab[yy, xx] = n; stack.append((yy, xx))
    return lab, n

occ = erode(dilate(occ, 2), 2)                            # close pin-holes between vertices
filled = occ.copy()                                       # fill holes (anything not reachable from the border)
outside = np.zeros_like(occ); outside[0, :] |= ~occ[0, :]; outside[-1, :] |= ~occ[-1, :]; outside[:, 0] |= ~occ[:, 0]; outside[:, -1] |= ~occ[:, -1]
for _ in range(N * 2):
    grown = dilate(outside, 1) & ~occ
    if (grown == outside).all(): break
    outside = grown
filled = ~outside
width_px = max(1, int((size[U]) / px))
r = max(2, int(round(width_px * 0.13)))
core = dilate(erode(filled, r), r) & filled
clab, cn = label(core)
if cn == 0: core = filled; clab, cn = label(core)
areas = [(clab == k).sum() for k in range(1, cn + 1)]
lows = [np.nonzero(clab == k)[0].min() for k in range(1, cn + 1)]
ground = int((0.12 * H + (lo[2] - oz)) / px)
# the main body: the biggest blob, but a blob standing on the ground (a flower pot) wins if it is at least a quarter as big
cand = [k for k in range(cn) if lows[k] <= ground and areas[k] >= 0.25 * max(areas)]
main = 1 + (max(cand, key=lambda k: areas[k]) if cand else int(np.argmax(areas)))
main_core = clab == main
# Parts that stick out but are fat, or lie flat against the body (Gamma Game's arms, stubby feet), survive the
# shrink-and-grow. So also compare each row and column with the body's usual outline: whatever reaches past it is a limb.
rows = np.nonzero(main_core.any(1))[0]; cols = np.nonzero(main_core.any(0))[0]
prot = np.zeros_like(filled)
if len(rows) > 8 and len(cols) > 8:
    band = rows[int(len(rows) * 0.12):int(len(rows) * 0.9) + 1]
    lefts = np.array([np.nonzero(filled[j])[0].min() for j in band]); rights = np.array([np.nonzero(filled[j])[0].max() for j in band])
    L_edge, R_edge = np.percentile(lefts, 70), np.percentile(rights, 30)
    m2 = max(2, int(width_px * 0.04))
    if not side_view:                                    # arms: past the usual left/right edge
        ii = np.arange(N)[None, :]
        prot |= filled & ((ii < L_edge - m2) | (ii > R_edge + m2)) & (np.arange(N)[:, None] > rows.min() + 0.1 * len(rows))
    bottoms = np.array([np.nonzero(filled[:, i])[0].min() for i in cols])
    B_edge = np.percentile(bottoms, 60)                  # feet: below the usual bottom edge
    prot |= filled & (np.arange(N)[:, None] < B_edge - m2)
    tops = np.array([np.nonzero(filled[:, i])[0].max() for i in cols])
    T_edge = np.percentile(tops, 50)                     # antennae, handles, ears: above the usual top edge
    if not side_view: prot |= filled & (np.arange(N)[:, None] > T_edge + m2 * 2)
others = core & ~main_core                                # other big blobs (heads on stems) are never limbs themselves
limb_mask = ((filled & ~dilate(main_core, 1)) | prot) & ~others
reach_min = max(2, int(width_px * 0.08))
llab, ln = label(limb_mask)
min_area = max(6, int(filled.sum() * 0.006))

def pix_to_world(j, i, depth):
    p = [0.0, 0.0, 0.0]; p[U] = ou + (i + 0.5) * px; p[2] = oz + (j + 0.5) * px; p[D] = depth
    return Vector(p)

centre_i = (cx if U == 0 else cy - ou) if False else ((cx if U == 0 else cy) - ou) / px
limbs = []
mj, mi = np.nonzero(main_core)
for k in range(1, ln + 1):
    m = llab == k; area = int(m.sum())
    if area < min_area: continue
    js, is_ = np.nonzero(m)
    # where it meets the body: the limb pixel nearest the main body
    dmin = None
    for j, i in zip(js, is_):
        d = ((mj - j) ** 2 + (mi - i) ** 2).min()
        if dmin is None or d < dmin: dmin, aj, ai = d, j, i
    far = np.argmax((js - aj) ** 2 + (is_ - ai) ** 2); tj, ti = js[far], is_[far]
    length = math.hypot(tj - aj, ti - ai) * px
    if length < 0.05 * H: continue
    if len(rows) > 8 and len(cols) > 8 and not long:      # must really stick out, not just be a bulge of the body
        reaches = [(L_edge - is_.min(), np.ptp(js)), (is_.max() - R_edge, np.ptp(js)), (B_edge - js.min(), np.ptp(is_)), (js.max() - T_edge, np.ptp(is_))]
        reach, along_edge = max(reaches, key=lambda t: t[0])
        thin = not (dilate(erode(m, 2), 2)).any()          # thin parts found by the shrink-and-grow always count
        # a real limb sticks out a fair way for its size; a long low strip along the outline is just a bulge of the body
        if os.environ.get('RIG_DEBUG'): print('  limb candidate area %d reach %.1f along %.1f thin %s min %d' % (area, reach, along_edge, thin, reach_min))
        if not (thin and length >= 0.1 * H) and (reach < reach_min or (not thin and reach < 0.25 * along_edge)): continue
    vin = m[gj, gi]                                       # vertices of this limb
    depth = float(np.median(V[vin, D])) if vin.any() else (cy if D == 1 else cx)
    side = 'L' if (is_.mean() * px + ou) > (cx if U == 0 else cy) else 'R'      # Blender +X is the creature's left when it faces -Y
    if U == 1: side = 'L' if depth > cx else 'R'
    hlow = js.min() * px + oz - lo[2]; hmid = js.mean() * px + oz - lo[2]
    if long: kind = 'Leg' if (tj < aj and abs(tj - aj) > abs(ti - ai)) else ('Tail' if abs(ti - ai) > abs(tj - aj) else 'Fin')
    elif hlow < 0.12 * H and hmid < 0.45 * H: kind = 'Leg'
    elif hmid > 0.72 * H or js.min() > T_edge: kind = 'Top'
    else: kind = 'Arm'
    limbs.append({'kind': kind, 'side': side, 'mask': m, 'vin': vin, 'a': (aj, ai), 't': (tj, ti), 'depth': depth, 'len': length, 'area': area})

# a single wide "leg" under the middle (a row of tufts or two feet that touch) becomes a left and a right leg
mid_i = ((cx if U == 0 else cy) - ou) / px
split = []
for l in limbs:
    if l['kind'] == 'Leg' and not side_view:
        js, is_ = np.nonzero(l['mask']); left = is_ >= mid_i
        if left.sum() > 0.3 * len(is_) and (~left).sum() > 0.3 * len(is_):
            for keep, sd in ((left, 'L'), (~left, 'R')):
                m = np.zeros_like(l['mask']); m[js[keep], is_[keep]] = True
                jj, ii = js[keep], is_[keep]; top = np.argmax(jj); bot = np.argmin(jj)
                split.append(dict(l, side=sd, mask=m, vin=m[gj, gi], a=(jj[top], ii[top]), t=(jj[bot], ii[bot]), area=int(keep.sum())))
            continue
    split.append(l)
limbs = split
# name them; at most 8 limbs (largest first)
limbs.sort(key=lambda l: -l['area']); limbs = limbs[:8]
names = {}
for l in limbs:
    base = l['kind'] + ('' if l['kind'] in ('Top', 'Fin', 'Tail') else '_' + l['side'])
    n = names.get(base, 0); names[base] = n + 1
    l['name'] = base if n == 0 else '%s%d' % (base, n + 1)

# Nov 15 (the owner's rule): a creature without arms gets only a spine and floats or bounces to move.
# The picture-based limb finder is not reliable about arms (it called an otter's arms legs and an orange's arms fins), so
# the lists in C:\LocalAI\Queue decide first: rig_spine.txt (one name per line) = spine only, rig_limbs.txt = keep the
# limb rig. Anything not listed: spine only when the finder sees neither arms nor legs. Spine only = exit code 3, and
# Run-Queue then uses h3d_rig_creature.py (spine + idle bounce) instead.
def _names(fn):
    try:
        with open(os.path.join(os.environ.get('RIG_LISTS', r'C:\LocalAI\Queue'), fn), encoding='utf-8') as fh:
            return set(l.split('#')[0].strip().lower() for l in fh if l.split('#')[0].strip())
    except OSError: return set()
_me = os.path.basename(dst).lower()
for _suf in ('_rigged', '_game', '_textured'):
    if _me.endswith(_suf): _me = _me[:-len(_suf)]
_kinds = set(l['kind'] for l in limbs)
if _me in (_names('rig_spine.txt') | _names('rig_snake.txt')) or (_me not in _names('rig_limbs.txt') and not ({'Arm', 'Leg'} & _kinds)):   # Dec 3: rig_snake.txt = snake rig (h3d_rig_creature.py hands it on)
    print("h3d_rig_limbs: %s has no arms (%s) - spine-only rig instead" % (_me, ', '.join(l['name'] for l in limbs) or 'no limbs'))
    sys.exit(3)

# secondary blobs (heads on stems): ride on the tip of the limb that touches them
extra = []
for k in range(1, cn + 1):
    if k == main: continue
    blob = clab == k
    best = None
    for l in limbs:
        touch = (dilate(l['mask'], 2) & blob).sum()
        if touch and (best is None or touch > best[0]): best = (touch, l)
    if best: extra.append((blob, best[1]))

# ------------------------------------------------------------------ the skeleton
def slice_centre(f):
    z = lo[2] + f * H
    b = V[np.abs(V[:, 2] - z) < 0.04 * H]
    if len(b) < 6: return Vector((cx, cy, z))
    return Vector(((b[:, 0].min() + b[:, 0].max()) / 2, (b[:, 1].min() + b[:, 1].max()) / 2, z))
p = {f: slice_centre(f) for f in (0.08, 0.5, 0.72, 1.0)}
bones = [("Root", Vector((cx, cy, lo[2])), Vector((cx, cy, lo[2] + 0.08 * H)), None),
         ("Body", p[0.08], p[0.5], "Root"),
         ("Spine", p[0.5], p[0.72], "Body"),
         ("Head", p[0.72], p[1.0] + Vector((0, 0, 0.001)), "Spine")]
spine_pts = [("Body", p[0.08], p[0.5]), ("Spine", p[0.5], p[0.72]), ("Head", p[0.72], p[1.0])]
def nearest_spine(pt):
    best = None
    for n, a_, b_ in spine_pts:
        ab = b_ - a_; t = max(0, min(1, (pt - a_).dot(ab) / max(ab.dot(ab), 1e-12)))
        d = (pt - (a_ + t * ab)).length
        if best is None or d < best[0]: best = (d, n)
    return best[1]
for l in limbs:
    a_ = pix_to_world(*l['a'], l['depth']); t_ = pix_to_world(*l['t'], l['depth'])
    m_ = a_ + (t_ - a_) * 0.5
    par = 'Body' if l['kind'] == 'Leg' else nearest_spine(a_)
    l['bones'] = [(l['name'] + '_1', a_, m_), (l['name'] + '_2', m_, t_)]
    bones += [(l['name'] + '_1', a_, m_, par), (l['name'] + '_2', m_, t_, l['name'] + '_1')]
jaw = None
if not limbs:            # a living object with nothing sticking out: the top-front part becomes a jaw
    front = lo[1]                                         # the creature faces -Y
    hinge = Vector((cx, front + 0.75 * size[1], lo[2] + 0.55 * H))
    tip = Vector((cx, front + 0.02 * size[1], lo[2] + 0.70 * H))
    bones.append(("Jaw", hinge, tip, "Spine")); jaw = (hinge, tip)

arm = bpy.data.armatures.new("CreatureRig"); rig = bpy.data.objects.new("Rig", arm)
bpy.context.scene.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
for o in bpy.context.scene.objects: o.select_set(False)
rig.select_set(True)
bpy.ops.object.mode_set(mode='EDIT')
eb = {}
for name, h, t, parent in bones:
    b = arm.edit_bones.new(name); b.head, b.tail = h, t
    if (t - h).length < 1e-4: b.tail = h + Vector((0, 0, 0.02 * H))
    if parent:
        b.parent = eb[parent]
        b.use_connect = (eb[parent].tail - h).length < 1e-4
    eb[name] = b
bpy.ops.object.mode_set(mode='OBJECT')

# ------------------------------------------------------------------ skin weights
groups = {n: body.vertex_groups.new(name=n) for n, _, _, _ in bones if n != "Root"}
def seg_d(pt, a_, b_):
    ab = b_ - a_; t = np.clip(((pt - a_) @ ab) / max(ab @ ab, 1e-12), 0, 1)
    return np.linalg.norm(pt - (a_ + np.outer(t, ab) if pt.ndim == 2 else a_ + t * ab), axis=-1), t
assigned = np.zeros(len(V), bool)
W = {n: np.zeros(len(V)) for n in groups}
for l in limbs:
    idx = np.nonzero(l['vin'] & ~assigned)[0]
    (n1, a1, b1), (n2, a2, b2) = [(n, np.array(h[:]), np.array(t[:])) for n, h, t in l['bones']]
    d1, _ = seg_d(V[idx], a1, b1); d2, _ = seg_d(V[idx], a2, b2)
    # v2 (Nov 15): the silhouette only says which vertices LOOK like they're on the limb from the front; body surface
    # in front of or behind the limb looks the same. Keep a vertex only if it is really nearer this limb than the spine.
    dsp = np.min(np.stack([seg_d(V[idx], np.array(sa[:]), np.array(sb[:]))[0] for _, sa, sb in spine_pts], 1), 1)
    keep = np.minimum(d1, d2) < 0.85 * dsp
    # a hanging arm owns nothing above its shoulder, a leg nothing above its hip (a mushroom's brim, a hat, a big head
    # overhanging the arms would otherwise be dragged down when the arm swings up)
    if l['kind'] in ('Arm', 'Leg') and b2[2] <= a1[2] + 0.05 * H:
        keep &= V[idx, 2] < a1[2] + (0.06 if l['kind'] == 'Arm' else 0.03) * H
    idx, d1, d2 = idx[keep], d1[keep], d2[keep]
    # along the limb from the body (0) to the tip (1)
    ab = b2 - a1; s = np.clip(((V[idx] - a1) @ ab) / max(ab @ ab, 1e-12), 0, 1)
    w2 = np.clip((s - 0.38) / 0.24, 0, 1)                 # soft knee/elbow
    wbody = np.clip((0.12 - s) / 0.12, 0, 1)              # soft shoulder/hip into the body
    par = 'Body' if l['kind'] == 'Leg' else nearest_spine(Vector(a1))
    W[n2][idx] += (1 - wbody) * w2; W[n1][idx] += (1 - wbody) * (1 - w2); W[par][idx] += wbody
    assigned[idx] = True
for blob, l in extra:                                     # heads on stems follow the stem's tip
    idx = np.nonzero(blob[gj, gi] & ~assigned)[0]
    W[l['bones'][1][0]][idx] += 1.0; assigned[idx] = True
rest = np.nonzero(~assigned)[0]
segs = [(n, np.array(h[:]), np.array(t[:])) for n, h, t, _ in bones if n in ('Body', 'Spine', 'Head')]
dd = np.stack([seg_d(V[rest], a_, b_)[0] for _, a_, b_ in segs], 1)
ww = 1 / (dd + 0.06 * H) ** 3; ww /= ww.sum(1, keepdims=True)
for k, (n, _, _) in enumerate(segs): W[n][rest] += ww[:, k]
if jaw:                                                   # the top-front part of a limbless object opens like a jaw
    hz, tipy = jaw[0].z, jaw[0].y
    m = (V[:, 2] > hz - 0.02 * H) & (V[:, 1] < tipy)
    f = np.clip((V[:, 2] - (hz - 0.02 * H)) / (0.08 * H), 0, 1) * m
    for n in ('Body', 'Spine', 'Head'): W[n] *= (1 - f)
    W['Jaw'] = W.get('Jaw', np.zeros(len(V))) + f
# v2 (Nov 15): smooth the weights over the mesh surface. Sudden jumps between neighbouring vertices (a fin vertex on the
# limb, the next one on the body) are what stretched triangles into spikes and folded them over. Vertices that share a
# position (texture seams) are welded first so the two sides of a seam always move together (no tearing).
def smooth_weights(W, iters=int(os.environ.get('RIG_SMOOTH', 35)), lam=0.5):
    if not W: return W
    pos = np.round(V / max(H, 1e-6), 5)
    _, inv = np.unique(pos, axis=0, return_inverse=True); inv = inv.ravel(); nU = inv.max() + 1
    cnt = np.bincount(inv, minlength=nU).astype(float)
    ed = np.array([e.vertices[:] for e in body.data.edges], int)
    if len(ed) == 0: return W
    E2 = inv[ed]; E2 = E2[E2[:, 0] != E2[:, 1]]; E2 = np.unique(np.sort(E2, 1), axis=0)
    deg = np.bincount(E2[:, 0], minlength=nU) + np.bincount(E2[:, 1], minlength=nU); has = deg > 0
    out = {}
    for n, w in W.items():
        u = np.bincount(inv, weights=w, minlength=nU) / cnt
        for _ in range(iters):
            nb = np.bincount(E2[:, 0], weights=u[E2[:, 1]], minlength=nU) + np.bincount(E2[:, 1], weights=u[E2[:, 0]], minlength=nU)
            u = np.where(has, (1 - lam) * u + lam * nb / np.maximum(deg, 1), u)
        out[n] = u[inv]
    return out
W = smooth_weights(W)
# smoothing spreads a little limb weight back up past the shoulder/hip: clear it again so brims, hats and big heads
# above hanging arms stay put (Shroomkin's cap was still pulled in at the top of the hop)
for l in limbs:
    if l['kind'] not in ('Arm', 'Leg'): continue
    (n1, a1_, _), (n2, _, b2_) = [(n, np.array(h[:]), np.array(t[:])) for n, h, t in l['bones']]
    if b2_[2] > a1_[2] + 0.05 * H: continue
    top = a1_[2] + (0.06 if l['kind'] == 'Arm' else 0.03) * H
    fade = np.clip((V[:, 2] - top) / (0.04 * H) + 1, 0, 1)        # 1 well above the shoulder, 0 at/below it
    par = 'Body' if l['kind'] == 'Leg' else nearest_spine(Vector(a1_))
    for n in (n1, n2):
        moved = W[n] * fade; W[n] = W[n] - moved; W[par] = W[par] + moved
tot = sum(W.values()); tot[tot == 0] = 1
for n, w in W.items():
    w = w / tot; nz = np.nonzero(w > 0.02)[0]
    for i in nz: groups[n].add([int(i)], float(w[i]), 'REPLACE')
body.parent = rig
mod = body.modifiers.new("Armature", 'ARMATURE'); mod.object = rig

# ------------------------------------------------------------------ animations
scene = bpy.context.scene; scene.render.fps = 24
pb = rig.pose.bones
for b in pb: b.rotation_mode = 'QUATERNION'
rig.animation_data_create()
X, Yw, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))
def local_axis(bone, world_axis):
    return (rig.data.bones[bone].matrix_local.to_3x3().inverted() @ world_axis).normalized()
def rot(bone, world_axis, deg):
    return Quaternion(local_axis(bone, world_axis), math.radians(deg))
AMP = [1.0]                      # v3: swing size; the quality gate retries smaller swings before giving up on the limbs
def key(frame, bone, deg_by_axis=(), loc=None, scl=None):
    b = pb[bone]; q = Quaternion()
    for axis, deg in deg_by_axis: q = rot(bone, axis, deg * AMP[0]) @ q
    b.rotation_quaternion = q; b.keyframe_insert("rotation_quaternion", frame=frame)
    if loc is not None: b.location = loc; b.keyframe_insert("location", frame=frame)
    if scl is not None: b.scale = scl; b.keyframe_insert("scale", frame=frame)
limb_by_kind = lambda k: [l for l in limbs if l['kind'] == k]
sgn = lambda l: (1 if l['side'] == 'L' else -1) * l.get('gain', 1.0)
for blob, l in extra: l['gain'] = 0.25                    # a stem with a head on it sways, it doesn't fling
def new_action(name):
    act = bpy.data.actions.new(name); act.use_fake_user = True
    rig.animation_data.action = act
    return act
actions = []
def build_clips():
    global act
    for tr in list(rig.animation_data.nla_tracks): rig.animation_data.nla_tracks.remove(tr)
    for x in actions: bpy.data.actions.remove(x)
    actions.clear()
    up_local = lambda bone: local_axis(bone, Z)

    # Idle: 2 s
    act = new_action("Idle"); actions.append(act)
    for f, s, nod in ((1, 0.0, 0), (13, 1.0, 1), (25, 0.0, 0), (37, -0.6, -1), (49, 0.0, 0)):
        key(f, "Body", scl=(1 + 0.035 * s, 1 - 0.05 * s, 1 + 0.035 * s), loc=(0, 0, 0))
        key(f, "Spine", [(X, 2.5 * nod)]); key(f, "Head", [(X, 4 * nod), (Z, 1.5 * nod)])
        for l in limbs:
            n1, n2 = l['bones'][0][0], l['bones'][1][0]
            if l['kind'] == 'Arm':   key(f, n1, [(Yw, -6 * nod * sgn(l))]); key(f, n2, [(Yw, -8 * nod * sgn(l))])
            elif l['kind'] == 'Leg': key(f, n1, [(X, 2 * nod * sgn(l))]); key(f, n2, [(X, -2 * nod * sgn(l))])
            else:                    key(f, n1, [(X, 6 * nod * l.get('gain', 1))]); key(f, n2, [(X, 10 * nod * l.get('gain', 1))])
        if jaw: key(f, "Jaw", [(X, -4 * max(0, nod))])
    # Walk: 1 s, legs and arms opposite, body bob (in place)
    act = new_action("Walk"); actions.append(act)
    for f, ph in ((1, 0), (7, 1), (13, 0), (19, -1), (25, 0)):
        bob = abs(ph)
        key(f, "Root", loc=(0, 0, 0.0), scl=(1, 1, 1))
        key(f, "Body", [(Yw, 4 * ph)], loc=(0, 0.04 * H * bob, 0), scl=(1, 1, 1))
        key(f, "Head", [(Yw, -3 * ph)])
        for l in limbs:
            n1, n2 = l['bones'][0][0], l['bones'][1][0]; s_ = sgn(l)
            if l['kind'] == 'Leg':   key(f, n1, [(X, 22 * ph * s_)]); key(f, n2, [(X, -10 * abs(ph) * (1 if ph * s_ > 0 else 0))])
            elif l['kind'] == 'Arm': key(f, n1, [(X, -18 * ph * s_)]); key(f, n2, [(X, -8 * ph * s_)])
            elif l['kind'] == 'Fin': key(f, n1, [(Yw, 15 * ph)]); key(f, n2, [(Yw, 20 * ph)])
            else:                    key(f, n1, [(X, 8 * ph * l.get('gain', 1))]); key(f, n2, [(X, 12 * ph * l.get('gain', 1))])
        if jaw: key(f, "Jaw", [(X, -6 * bob)])
    # Happy: 1 s hop with arms up
    act = new_action("Happy"); actions.append(act)
    for f, hop, sq in ((1, 0, 0), (5, 0, -1), (10, 1, 0.5), (16, 0.2, 0), (20, 0, -0.6), (25, 0, 0)):
        key(f, "Root", loc=(0, 0.18 * H * hop, 0))                 # Root points up: its own Y is world up
        key(f, "Body", scl=(1 - 0.06 * sq, 1 + 0.08 * sq, 1 - 0.06 * sq))
        for l in limbs:
            n1, n2 = l['bones'][0][0], l['bones'][1][0]
            if l['kind'] == 'Arm':   key(f, n1, [(Yw, -32 * hop * sgn(l))]); key(f, n2, [(Yw, -14 * hop * sgn(l))])   # v2: was 45/20, folded the armpits
            elif l['kind'] == 'Leg': key(f, n1, [(X, 10 * hop)]); key(f, n2, [(X, -20 * hop)])
            else:                    key(f, n1, [(X, 15 * hop * l.get('gain', 1))]); key(f, n2, [(X, 15 * hop * l.get('gain', 1))])
        if jaw: key(f, "Jaw", [(X, -14 * hop)])
    for a in actions:
        fcs = a.fcurves if hasattr(a, "fcurves") else [fc for lay in a.layers for st in lay.strips for cb in st.channelbags for fc in cb.fcurves]
        for fc in fcs:
            for kp in fc.keyframe_points: kp.interpolation = 'BEZIER'
    # put each clip on its own NLA track so both exporters write all three
    for a in actions:
        tr = rig.animation_data.nla_tracks.new(); tr.name = a.name
        st = tr.strips.new(a.name, 1, a); st.name = a.name
    rig.animation_data.action = actions[0]
    for b in pb: b.location = (0, 0, 0); b.rotation_quaternion = (1, 0, 0, 0); b.scale = (1, 1, 1)
    scene.frame_start, scene.frame_end = 1, 49; scene.frame_set(1)

build_clips()

# ------------------------------------------------------------------ v2 quality gate (Nov 15)
# Play every clip and measure the mesh: edges stretched past 1.35x or squashed under 0.7x, and triangles that turn over
# (folds). If the limb rig is over the limit it is rejected (exit 3) and Run-Queue uses the spine-only rig instead:
# a creature that only bobs is better than one that tears on screen. Limits: RIG_GATE_STRETCH / RIG_GATE_FOLD (percent).
def _gate():
    lim_s = float(os.environ.get('RIG_GATE_STRETCH', 1.5)); lim_f = float(os.environ.get('RIG_GATE_FOLD', 0.8))
    tri_ = np.array([t.vertices[:] for t in body.data.loop_triangles], int)
    ed = np.array([e.vertices[:] for e in body.data.edges], int)
    def snap():
        ev = body.evaluated_get(bpy.context.evaluated_depsgraph_get()); m = ev.to_mesh()
        P = np.array([v.co[:] for v in m.vertices]); ev.to_mesh_clear(); return P
    def nrm(P):
        n = np.cross(P[tri_[:, 1]] - P[tri_[:, 0]], P[tri_[:, 2]] - P[tri_[:, 0]]); return n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-12)
    for tr in rig.animation_data.nla_tracks: tr.mute = True
    rig.animation_data.action = None; scene.frame_set(1)
    for b in pb: b.location = (0, 0, 0); b.rotation_quaternion = (1, 0, 0, 0); b.scale = (1, 1, 1)
    bpy.context.view_layer.update()
    R = snap(); L0 = np.linalg.norm(R[ed[:, 0]] - R[ed[:, 1]], axis=1) + 1e-9; N0 = nrm(R)
    worst = (0.0, 0.0, '')
    for a in actions:
        rig.animation_data.action = a
        for f in range(1, 50, 2):
            scene.frame_set(f); P = snap()
            st = np.linalg.norm(P[ed[:, 0]] - P[ed[:, 1]], axis=1) / L0
            bs = float(np.mean((st > 1.35) | (st < 0.7)) * 100); bf = float(np.mean((nrm(P) * N0).sum(1) < 0) * 100)
            if bs / lim_s + bf / lim_f > worst[0] / lim_s + worst[1] / lim_f: worst = (bs, bf, '%s f%d' % (a.name, f))
    for tr in rig.animation_data.nla_tracks: tr.mute = False
    rig.animation_data.action = actions[0]; scene.frame_set(1)
    print("h3d_rig_limbs: quality check - worst %.2f%% stretched, %.2f%% folded (%s); limits %.1f%% / %.1f%%" % (worst[0], worst[1], worst[2], lim_s, lim_f))
    return worst[0] <= lim_s and worst[1] <= lim_f
if not os.environ.get('RIG_NO_GATE'):
    _ok = _gate()
    for _amp in (0.5, 0.25):          # v3: smaller swings first - a creature that waves gently beats one that only bobs
        if _ok: break
        AMP[0] = _amp; build_clips()
        print("h3d_rig_limbs: retrying with %d%% swings" % (_amp * 100)); _ok = _gate()
    if not _ok:
        print("h3d_rig_limbs: the limb rig deforms too much - rejected, spine-only rig instead")
        sys.exit(3)

# ------------------------------------------------------------------ previews (optional)
if preview:
    import math as _m
    lo_, hi_ = Vector(lo), Vector(hi); c = (lo_ + hi_) / 2; span_ = max(size) * 1.5
    cam = bpy.data.cameras.new('c'); cam.type = 'ORTHO'; cam.ortho_scale = span_
    co = bpy.data.objects.new('c', cam); scene.collection.objects.link(co); scene.camera = co
    d = Vector((0.55, -1.0, 0.35)).normalized(); co.location = c + d * span_ * 3; co.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
    sun = bpy.data.lights.new('s', 'SUN'); sun.energy = 3; so = bpy.data.objects.new('s', sun); scene.collection.objects.link(so)
    so.rotation_euler = (-(d + Vector((0, 0, 0.8))).normalized()).to_track_quat('-Z', 'Y').to_euler()
    w = bpy.data.worlds.new('w'); scene.world = w; w.use_nodes = True; w.node_tree.nodes['Background'].inputs[0].default_value = (1, 1, 1, 1)
    scene.render.engine = 'BLENDER_WORKBENCH'; scene.display.shading.light = 'STUDIO'; scene.display.shading.color_type = 'TEXTURE'
    scene.render.resolution_x = scene.render.resolution_y = 360
    scene.display.shading.background_type = 'VIEWPORT'; scene.display.shading.background_color = (1, 1, 1); scene.view_settings.view_transform = 'Standard'
    for a, frames in ((actions[0], (1, 13, 37)), (actions[1], (1, 7, 19)), (actions[2], (1, 10, 20))):
        rig.animation_data.action = a
        for tr in rig.animation_data.nla_tracks: tr.mute = True
        for k, fr in enumerate(frames):
            scene.frame_set(fr); scene.render.filepath = '%s_%s_%d.png' % (preview, a.name, k)
            bpy.ops.render.render(write_still=True)
    for tr in rig.animation_data.nla_tracks: tr.mute = False
    rig.animation_data.action = actions[0]; scene.frame_set(1)

# ------------------------------------------------------------------ export
os.makedirs(os.path.dirname(os.path.abspath(dst)) or '.', exist_ok=True)
for o in bpy.context.scene.objects: o.select_set(o.type in ('MESH', 'ARMATURE'))
try:
    bpy.ops.export_scene.gltf(filepath=dst + ".glb", export_format='GLB', export_animations=True, export_animation_mode='NLA_TRACKS', use_selection=True)
except TypeError:
    bpy.ops.export_scene.gltf(filepath=dst + ".glb", export_format='GLB', use_selection=True)
for img in bpy.data.images:
    if img.type != 'IMAGE' or not img.size[0]: continue
    base = os.path.splitext(os.path.basename(img.name))[0] or 'texture'
    path = os.path.join(os.path.dirname(os.path.abspath(dst)), base + '.png')
    try: img.file_format = 'PNG'; img.filepath_raw = path; img.save(); img.name = base + '.png'
    except Exception as e: print("h3d_rig_limbs: could not write texture %s: %s" % (path, e))
try:
    bpy.ops.export_scene.fbx(filepath=dst + ".fbx", use_selection=True, add_leaf_bones=False, armature_nodetype='NULL',
                             bake_anim=True, bake_anim_use_all_actions=False, bake_anim_use_nla_strips=True,
                             axis_forward='-Z', axis_up='Y', path_mode='COPY', embed_textures=True)
except Exception as e:
    print("h3d_rig_limbs: FBX export failed:", e)
    raise      # Nov 22 (audit S7): a missing .fbx must fail the step - Unity reads the .fbx, not the .glb
summary = ', '.join('%s (%s)' % (l['name'], l['kind'].lower()) for l in limbs) or ('a jaw' if jaw else 'none')
print("h3d_rig_limbs: %d bones, limbs: %s; extra parts on stems: %d; clips Idle 2 s, Walk 1 s, Happy 1 s; saved %s.glb / .fbx"
      % (len(bones), summary, len(extra), dst))

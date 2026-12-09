# h3d_rig.py - gives a standing character mesh (from h3d_gamemesh.py) a humanoid skeleton and skin weights,
# so it can be animated - e.g. with Unity's Humanoid rig (bone names match what Unity auto-detects).
#
# Run with Blender (no window):
#   blender.exe -b --factory-startup --python h3d_rig.py -- in_game.glb out_rigged (writes .glb and .fbx)
# Assumes the model stands on the ground facing -Y (how Hunyuan models import), arms slightly out (A-pose).
# Joint heights default to stylised proportions (big head) and are refined from the mesh's own shape.
import os, sys, bpy, bmesh
import numpy as np
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if len(argv) < 2:
    print("usage: blender -b --factory-startup --python h3d_rig.py -- in.glb out_basename"); sys.exit(1)
src, dst = argv[0], argv[1]

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
bpy.ops.object.select_all(action='DESELECT')
for o in meshes: o.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
if len(meshes) > 1: bpy.ops.object.join()
body = bpy.context.view_layer.objects.active
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
body.name = "Body"

# v2 (Nov 15): a floor slab baked under the feet (hero_male) - same cutter as the creature rigs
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
if remove_floor_slab(body):
    # second, tighter pass: spikes of the sheet still hanging off the shoe edges at floor level. Keep a floor-level face
    # (lowest 1.5%) only if its centre is inside the shoe's own outline (the shoe sides between 1.5% and 6%).
    import bmesh as _bm
    _P = np.array([v.co[:] for v in body.data.vertices]); _lo = _P.min(0); _h = _P[:, 2].max() - _lo[2]
    _side = _P[(_P[:, 2] > _lo[2] + 0.015 * _h) & (_P[:, 2] < _lo[2] + 0.06 * _h)][:, :2]
    if len(_side) > 20:
        _cell = max(float(max(np.ptp(_P[:, 0]), np.ptp(_P[:, 1]))) / 80.0, 1e-5); _o = _P[:, :2].min(0)
        _G = np.zeros((int(np.ptp(_P[:, 0]) / _cell) + 6, int(np.ptp(_P[:, 1]) / _cell) + 6), bool)
        _ij = ((_side - _o) / _cell).astype(int) + 3; _G[_ij[:, 0], _ij[:, 1]] = True
        _g = _G.copy(); _g[1:] |= _G[:-1]; _g[:-1] |= _G[1:]; _g[:, 1:] |= _G[:, :-1]; _g[:, :-1] |= _G[:, 1:]; _G = _g
        _bmx = _bm.new(); _bmx.from_mesh(body.data); _dead = []
        for _f in _bmx.faces:
            if max(v.co.z for v in _f.verts) < _lo[2] + 0.015 * _h:
                _c = _f.calc_center_median(); _i = int((_c.x - _o[0]) / _cell) + 3; _j = int((_c.y - _o[1]) / _cell) + 3
                if not (0 <= _i < _G.shape[0] and 0 <= _j < _G.shape[1] and _G[_i, _j]): _dead.append(_f)
        if _dead:
            _bm.ops.delete(_bmx, geom=_dead, context='FACES')
            _bm.ops.delete(_bmx, geom=[v for v in _bmx.verts if not v.link_faces], context='VERTS')
            _bmx.to_mesh(body.data); body.data.update(); print("floor slab: %d scraps round the feet removed" % len(_dead))
        _bmx.free()


V = np.array([v.co[:] for v in body.data.vertices])
z0, z1 = V[:, 2].min(), V[:, 2].max(); H = z1 - z0
cx = (V[:, 0].min() + V[:, 0].max()) / 2

def band(f, half=0.02):
    """vertices in a thin horizontal slice at height fraction f"""
    z = z0 + f * H
    return V[np.abs(V[:, 2] - z) < half * H]

def centre(pts, fallback):
    return Vector(pts.mean(0)) if len(pts) > 5 else Vector(fallback)

# --- proportions (fractions of height), stylised big-head character; refined below ---
F = dict(head_top=1.0, chin=0.79, neck=0.74, shoulder=0.70, chest=0.58, spine=0.45, hips=0.37,
         elbow=0.51, wrist=0.34, hand_end=0.27, knee=0.18, ankle=0.065)

# chin/neck: the narrowest slice between the shoulders and the head
widths = []
for f in np.linspace(0.70, 0.86, 17):
    b = band(f, 0.008)
    if len(b) > 10: widths.append((np.ptp(b[:, 0]), f))
if widths:
    F["neck"] = min(widths)[1]; F["chin"] = F["neck"] + 0.04

def side_cluster(f, side, min_off):
    """centre of the vertices in a slice on one side of the body beyond min_off (for arms/legs)"""
    b = band(f)
    sel = b[(b[:, 0] - cx) * side > min_off * H]
    return sel

def mid(f):
    b = band(f)
    return Vector((cx, b[:, 1].mean() if len(b) else 0, z0 + f * H))

joints = {}
joints["Hips"] = (mid(F["hips"]), mid(F["spine"]))
joints["Spine"] = (mid(F["spine"]), mid(F["chest"]))
joints["Chest"] = (mid(F["chest"]), mid(F["neck"] - 0.02))
joints["Neck"] = (mid(F["neck"] - 0.02), mid(F["chin"]))
joints["Head"] = (mid(F["chin"]), Vector((cx, mid(F["chin"]).y, z1)))
for side, name in ((1, "Left"), (-1, "Right")):        # character's left = +X when facing -Y
    # arms: the parts of the slice clearly outside the torso
    def arm(f, off):
        pts = side_cluster(f, side, off)
        if len(pts) < 5: return Vector((cx + side * (off + 0.04) * H, mid(f).y, z0 + f * H))
        far = pts[(pts[:, 0] - cx) * side > np.percentile((pts[:, 0] - cx) * side, 40)]
        c = far.mean(0); return Vector((c[0], c[1], z0 + f * H))
    sh = Vector((cx + side * 0.11 * H, mid(F["shoulder"]).y, z0 + F["shoulder"] * H))
    el = arm(F["elbow"], 0.10); wr = arm(F["wrist"], 0.11); he = arm(F["hand_end"], 0.11)
    clav0 = mid(F["shoulder"] + 0.01) + Vector((side * 0.02 * H, 0, 0))
    # T-pose (arms straight out): the hand tip is far out to the side and high up. Then the arm joints lie
    # along the arm itself - shoulder -> tip - not down beside the hips as in an A-pose.
    sx = (V[:, 0] - cx) * side
    tip_pts = V[sx > np.percentile(sx, 99.5)]
    tip = tip_pts.mean(0)
    def _solid(t):           # is there arm (mesh) all along the straight line shoulder -> tip?
        p = np.array(sh) + t * (tip - np.array(sh))
        return ((np.linalg.norm(V - p, axis=1) < 0.04 * H) & (sx > 0.08 * H)).sum() > 5
    if (tip[0] - cx) * side > 0.25 * H and tip[2] <= z0 + 0.55 * H and abs(he.x - tip[0]) > 0.12 * H \
            and all(_solid(t) for t in (0.25, 0.4, 0.55, 0.7, 0.85)) \
            and np.linalg.norm(tip - np.array(el)) > 0.10 * H:          # the widest point is not just a puffy sleeve at the elbow
        # v2 (Nov 15): arms held out at an angle (wide A-pose) and the usual hand spot misses the real hand by a lot. The fixed elbow / wrist heights would land on the hips
        # (npc_manager: hand bones beside the hips, mesh hands far out), so follow the arm from the shoulder to the tip.
        def along3(t):
            p = np.array(sh) + t * (tip - np.array(sh))
            sl = V[(np.linalg.norm(V - p, axis=1) < 0.05 * H) & (sx > 0.08 * H)]
            c = sl.mean(0) if len(sl) > 5 else p
            return Vector((c[0], c[1], c[2]))
        el = along3(0.5); wr = along3(0.86); he = Vector((tip[0], tip[1], tip[2]))
        if side == 1: print("h3d_rig: arms held out - arm joints laid along the arms")
    elif (tip[0] - cx) * side > 0.30 * H and tip[2] > z0 + 0.55 * H:
        tpose = True
        def along(t):
            """centre of the arm's cross-section a fraction t of the way from the body to the hand tip"""
            x = sh.x + t * (tip[0] - sh.x)
            sl = V[(np.abs(V[:, 0] - x) < 0.015 * H) & (np.abs(V[:, 2] - tip[2]) < 0.10 * H)]
            c = sl.mean(0) if len(sl) > 5 else np.array([x, tip[1], tip[2]])
            return Vector((x, c[1], c[2]))
        # the shoulder sits where the torso ends: half the torso's width just below the arms
        below = V[np.abs(V[:, 2] - (tip[2] - 0.10 * H)) < 0.015 * H]
        half = np.percentile(np.abs(below[:, 0] - cx), 95) if len(below) > 20 else 0.11 * H
        sh = Vector((cx + side * min(max(half * 0.85, 0.07 * H), 0.16 * H), tip[1], tip[2]))
        sh = along(0.0); el = along(0.47); wr = along(0.86); he = Vector((tip[0], tip[1], tip[2]))
        clav0 = Vector((cx + side * 0.02 * H, sh.y, sh.z))
        if side == 1: print("h3d_rig: T-pose detected - arm joints laid along the arms")
    joints[name + "Shoulder"] = (clav0, sh)
    joints[name + "UpperArm"] = (sh, el)
    joints[name + "LowerArm"] = (el, wr)
    joints[name + "Hand"] = (wr, he)
    # legs: the slice cluster on this side of the centre line
    def leg(f):
        pts = side_cluster(f, side, 0.005)
        c = pts.mean(0) if len(pts) > 5 else (cx + side * 0.055 * H, 0, 0)
        return Vector((c[0], c[1], z0 + f * H))
    hp = leg(F["hips"] - 0.04); kn = leg(F["knee"]); an = leg(F["ankle"])
    hp.x = kn.x if abs(kn.x - cx) > 0.02 * H else cx + side * 0.055 * H
    feet = V[(V[:, 2] < z0 + 0.04 * H) & ((V[:, 0] - cx) * side > 0)]
    toe = Vector((an.x, feet[:, 1].min() if len(feet) else an.y - 0.08 * H, z0 + 0.02 * H))
    joints[name + "UpperLeg"] = (hp, kn)
    joints[name + "LowerLeg"] = (kn, an)
    joints[name + "Foot"] = (an, toe)
    joints[name + "Toes"] = (toe, toe + Vector((0, -0.04 * H, 0)))

parents = {"Spine": "Hips", "Chest": "Spine", "Neck": "Chest", "Head": "Neck"}
for n in ("Left", "Right"):
    parents.update({n + "Shoulder": "Chest", n + "UpperArm": n + "Shoulder", n + "LowerArm": n + "UpperArm",
                    n + "Hand": n + "LowerArm", n + "UpperLeg": "Hips", n + "LowerLeg": n + "UpperLeg",
                    n + "Foot": n + "LowerLeg", n + "Toes": n + "Foot"})

arm_data = bpy.data.armatures.new("Armature")
rig = bpy.data.objects.new("Armature", arm_data)
bpy.context.scene.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode='EDIT')
for name, (h, t) in joints.items():
    b = arm_data.edit_bones.new(name); b.head = h; b.tail = t
    if (t - h).length < 1e-4: b.tail = h + Vector((0, 0, 0.02 * H))
for name, par in parents.items():
    arm_data.edit_bones[name].parent = arm_data.edit_bones[par]
bpy.ops.object.mode_set(mode='OBJECT')

# --- skin weights: Blender's automatic (bone heat) weights, with a distance-based fallback ---
# The weights are worked out on a welded copy of the mesh and then copied across. A textured mesh is split along its
# texture seams, and on a split mesh the automatic weights can fail for every vertex; the welded copy is one skin.
from mathutils import kdtree
proxy = body.copy(); proxy.data = body.data.copy(); bpy.context.collection.objects.link(proxy)
_bm = bmesh.new(); _bm.from_mesh(proxy.data); bmesh.ops.remove_doubles(_bm, verts=_bm.verts, dist=1e-6 * max(H, 1e-3)); _bm.to_mesh(proxy.data); _bm.free()
for g in list(proxy.vertex_groups): proxy.vertex_groups.remove(g)
bpy.ops.object.select_all(action='DESELECT')
proxy.select_set(True); rig.select_set(True); bpy.context.view_layer.objects.active = rig
try:
    bpy.ops.object.parent_set(type='ARMATURE_AUTO')
except Exception as e:
    print("h3d_rig: automatic weights failed:", e)
pv = proxy.data.vertices
have = [v for v in pv if len(v.groups) > 0]
print("h3d_rig: automatic weights covered %d of %d vertices" % (len(have), len(pv)))
weighted = 0
if len(have) >= 0.95 * len(pv):
    if len(have) < len(pv): print("h3d_rig: %d stray vertices given their neighbour's weights" % (len(pv) - len(have)))
    kd = kdtree.KDTree(len(have))
    for i, v in enumerate(have): kd.insert(v.co, i)
    kd.balance()
    for g in list(body.vertex_groups): body.vertex_groups.remove(g)
    gname = {g.index: g.name for g in proxy.vertex_groups}
    groups = {}
    for v in body.data.vertices:                      # each vertex takes the weights of the nearest weighted vertex of the copy
        src = have[kd.find(v.co)[1]]
        for g in src.groups:
            n = gname[g.group]
            if n not in groups: groups[n] = body.vertex_groups.new(name=n)
            groups[n].add([v.index], g.weight, 'REPLACE')
    body.parent = rig
    mod = body.modifiers.new("Armature", 'ARMATURE'); mod.object = rig
    weighted = len(body.data.vertices)
bpy.data.objects.remove(proxy, do_unlink=True)
if weighted < 0.95 * len(body.data.vertices):
    # fallback: each vertex follows its nearest bones (by distance to the bone segment), left/right kept apart
    print("h3d_rig: using distance-based weights instead")
    body.parent = None
    for g in list(body.vertex_groups): body.vertex_groups.remove(g)
    segs = {n: (np.array(h[:]), np.array(t[:])) for n, (h, t) in joints.items()}
    names = list(segs)
    groups = {n: body.vertex_groups.new(name=n) for n in names}
    for v in body.data.vertices:
        p = np.array(v.co[:]); d = []
        for n in names:
            a, b = segs[n]; ab = b - a; t = np.clip(np.dot(p - a, ab) / max(np.dot(ab, ab), 1e-12), 0, 1)
            dist = np.linalg.norm(p - (a + t * ab))
            if n.startswith("Left") and p[0] < cx - 0.02 * H: dist *= 5      # don't let the left side pull the right
            if n.startswith("Right") and p[0] > cx + 0.02 * H: dist *= 5
            d.append(dist)
        d = np.array(d); idx = np.argsort(d)[:3]
        w = 1 / (d[idx] + 0.01 * H) ** 4; w /= w.sum()
        for i, wi in zip(idx, w):
            if wi > 0.02: groups[names[i]].add([v.index], float(wi), 'REPLACE')
    body.parent = rig
    mod = body.modifiers.new("Armature", 'ARMATURE'); mod.object = rig

# --- export ---
bpy.ops.object.select_all(action='SELECT')
try:
    bpy.ops.export_scene.gltf(filepath=dst + ".glb", export_format='GLB', export_vertex_color='ACTIVE')
except TypeError:
    bpy.ops.export_scene.gltf(filepath=dst + ".glb", export_format='GLB')
# Unity only recognises an embedded texture by its file extension. A picture that came in inside a .glb has no file
# name at all, so it is written next to the output as a .png first (found by the Unity check, Nov 10).
for img in bpy.data.images:
    if img.type != 'IMAGE' or not img.size[0]: continue
    base = os.path.splitext(os.path.basename(img.name))[0] or 'texture'
    path = os.path.join(os.path.dirname(os.path.abspath(dst)), base + '.png')
    try:
        img.file_format = 'PNG'
        img.filepath_raw = path; img.save(); img.name = base + '.png'
    except Exception as e:
        print("h3d_rig: could not write texture %s: %s" % (path, e))
try:
    bpy.ops.export_scene.fbx(filepath=dst + ".fbx", use_selection=False, add_leaf_bones=False,
                             armature_nodetype='NULL', bake_anim=False, axis_forward='-Z', axis_up='Y',
                             path_mode='COPY', embed_textures=True)
except Exception as e:
    print("h3d_rig: FBX export failed:", e)
    raise      # Nov 22 (audit S7): a missing .fbx must fail the step - Unity reads the .fbx, not the .glb
print("h3d_rig: %d bones, saved %s.glb / .fbx" % (len(joints), dst))
for n in ("Hips", "Neck", "Head", "LeftUpperArm", "LeftLowerArm", "LeftHand", "LeftUpperLeg", "LeftLowerLeg", "LeftFoot"):
    h, t = joints[n]; print("  %-13s head z %.2f  x %+.2f  y %+.2f" % (n, h.z, h.x - cx, h.y))

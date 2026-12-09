# h3d_rig_creature.py - a simple skeleton and an idle animation for creatures that are not people (Battle Buddies,
# animals, living objects), so they move in Unity straight away. Unity imports it as a Generic rig.
#
# Run with Blender (no window):
#   blender.exe -b --factory-startup --python h3d_rig_creature.py -- in_textured.glb out_basename [height_m]
# writes out_basename.glb and out_basename.fbx, each with the skeleton, skin weights and one looping clip "Idle".
#
# Upright creatures (taller than long): Root - Body - Spine - Head up the middle; Idle = a soft squash-and-bounce
# with a little head nod. Long creatures (a fish, a snake: much longer than tall): Root - Body - Front and Back along
# the long side; Idle = a slow sway with the back half (tail) swinging more. Skin weights come from each vertex's
# distance to the bones, blended over the nearest three, which suits round, chunky shapes.
import os, sys, math, bpy
import numpy as np
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if len(argv) < 2:
    print("usage: blender -b --factory-startup --python h3d_rig_creature.py -- in.glb out_basename [height_m]"); sys.exit(1)
src, dst = argv[0], argv[1]

# Dec 3 (snake-rig chat): names in Queue\rig_snake.txt (one per line) get the snake skeleton instead (h3d_rig_snake.py:
# a 20-bone spine that can slither and coil). Both the queue build and the 6-view paint's re-rig call this script.
def _snake_names():
    try:
        with open(os.path.join(os.environ.get('RIG_LISTS', r'C:\LocalAI\Queue'), 'rig_snake.txt'), encoding='utf-8') as fh:
            return set(l.split('#')[0].strip().lower() for l in fh if l.split('#')[0].strip())
    except OSError: return set()
_me = os.path.basename(dst).lower()
for _suf in ('_rigged', '_game', '_textured'):
    if _me.endswith(_suf): _me = _me[:-len(_suf)]
if _me in _snake_names():
    import runpy
    print("h3d_rig_creature: %s is in rig_snake.txt - snake rig (h3d_rig_snake.py)" % _me)
    runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'h3d_rig_snake.py'), run_name='__main__')
    sys.exit(0)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
if not meshes: print("h3d_rig_creature: no mesh in", src); sys.exit(1)
for o in bpy.context.scene.objects: o.select_set(False)
for o in meshes: o.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
if len(meshes) > 1: bpy.ops.object.join()
body = bpy.context.view_layer.objects.active
body.parent = None
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
for o in list(bpy.context.scene.objects):          # empties left over from the import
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
lo, hi = V.min(0), V.max(0); size = hi - lo
H = size[2]; cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
long_axis = 0 if size[0] >= size[1] else 1
long = max(size[0], size[1]) > 1.4 * H

def slice_centre(f):
    """middle of the vertices in a thin slice at height fraction f (follows a creature that leans or has a big belly)"""
    z = lo[2] + f * H
    b = V[np.abs(V[:, 2] - z) < 0.04 * H]
    if len(b) < 6: return Vector((cx, cy, z))
    return Vector(((b[:, 0].min() + b[:, 0].max()) / 2, (b[:, 1].min() + b[:, 1].max()) / 2, z))

if not long:
    p = {f: slice_centre(f) for f in (0.08, 0.5, 0.72, 1.0)}
    bones = [("Root", Vector((cx, cy, lo[2])), Vector((cx, cy, lo[2] + 0.08 * H)), None),
             ("Body", p[0.08], p[0.5], "Root"),
             ("Spine", p[0.5], p[0.72], "Body"),
             ("Head", p[0.72], p[1.0] + Vector((0, 0, 0.001)), "Spine")]
else:
    a = long_axis; mid_z = lo[2] + 0.5 * H
    def along(t):
        q = [cx, cy, mid_z]; q[a] = lo[a] + t * size[a]
        sel = V[np.abs(V[:, a] - q[a]) < 0.05 * size[a]]
        if len(sel) > 6: q[2] = (sel[:, 2].min() + sel[:, 2].max()) / 2; q[1 - a] = (sel[:, 1 - a].min() + sel[:, 1 - a].max()) / 2
        return Vector(q)
    bones = [("Root", Vector((cx, cy, lo[2])), Vector((cx, cy, lo[2] + 0.1 * H)), None),
             ("Body", along(0.5), along(0.62), "Root"),
             ("Front", along(0.62), along(1.0), "Body"),
             ("Back", along(0.5), along(0.0), "Body")]

# --- the skeleton ---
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

# --- skin weights: distance to each bone, blended over the nearest three; the Root bone only holds the very bottom ---
segs = [(n, np.array(h[:]), np.array(t[:])) for n, h, t, _ in bones if n != "Root"]
groups = {n: body.vertex_groups.new(name=n) for n, _, _ in segs}
for v in body.data.vertices:
    p = np.array(v.co[:]); d = []
    for n, a_, b_ in segs:
        ab = b_ - a_; t = np.clip(np.dot(p - a_, ab) / max(np.dot(ab, ab), 1e-12), 0, 1)
        d.append(np.linalg.norm(p - (a_ + t * ab)))
    d = np.array(d); idx = np.argsort(d)[:3]
    w = 1 / (d[idx] + 0.06 * H) ** 3; w /= w.sum()
    for i, wi in zip(idx, w):
        if wi > 0.02: groups[segs[i][0]].add([v.index], float(wi), 'REPLACE')
# v2 (Nov 15): weld texture seams and smooth the weights over the surface (same as h3d_rig_limbs v2), so the two sides
# of a seam never pull apart and the bands between Body, Spine and Head blend instead of creasing.
def _smooth(iters=8, lam=0.5):
    names = [g.name for g in body.vertex_groups]
    Wm = np.zeros((len(body.data.vertices), len(names)))
    for v in body.data.vertices:
        for ge in v.groups: Wm[v.index, ge.group] = ge.weight
    pos = np.round(V / max(H, 1e-6), 5); _, inv = np.unique(pos, axis=0, return_inverse=True); inv = inv.ravel(); nU = inv.max() + 1
    cnt = np.bincount(inv, minlength=nU).astype(float)
    ed = np.array([e.vertices[:] for e in body.data.edges], int)
    E2 = inv[ed]; E2 = E2[E2[:, 0] != E2[:, 1]]; E2 = np.unique(np.sort(E2, 1), axis=0)
    deg = np.bincount(E2[:, 0], minlength=nU) + np.bincount(E2[:, 1], minlength=nU); has = deg > 0
    for k in range(len(names)):
        u = np.bincount(inv, weights=Wm[:, k], minlength=nU) / cnt
        for _ in range(iters):
            nb = np.bincount(E2[:, 0], weights=u[E2[:, 1]], minlength=nU) + np.bincount(E2[:, 1], weights=u[E2[:, 0]], minlength=nU)
            u = np.where(has, (1 - lam) * u + lam * nb / np.maximum(deg, 1), u)
        Wm[:, k] = u[inv]
    Wm /= np.maximum(Wm.sum(1, keepdims=True), 1e-9)
    for k, n in enumerate(names):
        g = body.vertex_groups[n]; g.remove(list(range(len(body.data.vertices))))
        nz = np.nonzero(Wm[:, k] > 0.02)[0]
        for i in nz: g.add([int(i)], float(Wm[i, k]), 'REPLACE')
_smooth()
body.parent = rig
mod = body.modifiers.new("Armature", 'ARMATURE'); mod.object = rig

# --- the Idle clip: 2 seconds, loops cleanly (first frame = last frame) ---
scene = bpy.context.scene; scene.render.fps = 24; scene.frame_start, scene.frame_end = 1, 49
rig.animation_data_create(); act = bpy.data.actions.new("Idle"); rig.animation_data.action = act
pb = rig.pose.bones
for b in pb: b.rotation_mode = 'XYZ'
def key(frame, bone, loc=None, rot=None, scl=None):
    b = pb[bone]
    if loc is not None: b.location = loc; b.keyframe_insert("location", frame=frame)
    if rot is not None: b.rotation_euler = [math.radians(r) for r in rot]; b.keyframe_insert("rotation_euler", frame=frame)
    if scl is not None: b.scale = scl; b.keyframe_insert("scale", frame=frame)
if not long:
    # bones point up, so a bone's own Y is "up": squash = shorter along Y, wider along X and Z
    for f, sq, nod in ((1, 0.0, 0), (13, 1.0, 1), (25, 0.0, 0), (37, -0.6, -1), (49, 0.0, 0)):
        key(f, "Body", scl=(1 + 0.035 * sq, 1 - 0.05 * sq, 1 + 0.035 * sq), loc=(0, 0, 0))
        key(f, "Spine", rot=(2.5 * nod, 0, 0))
        key(f, "Head", rot=(4 * nod, 0, 1.5 * nod))
else:
    for f, s in ((1, 0), (13, 1), (25, 0), (37, -1), (49, 0)):
        key(f, "Body", rot=(0, 0, 3 * s))
        key(f, "Front", rot=(0, 0, -4 * s))
        key(f, "Back", rot=(0, 0, 12 * s))
for fc in (act.fcurves if hasattr(act, "fcurves") else []):
    for kp in fc.keyframe_points: kp.interpolation = 'BEZIER'
pb_names = [b.name for b in pb]
for b in pb: b.location = (0, 0, 0); b.rotation_euler = (0, 0, 0); b.scale = (1, 1, 1)
scene.frame_set(1)

# --- export ---
os.makedirs(os.path.dirname(os.path.abspath(dst)) or '.', exist_ok=True)
for o in bpy.context.scene.objects: o.select_set(True)
try:
    bpy.ops.export_scene.gltf(filepath=dst + ".glb", export_format='GLB', export_animations=True)
except TypeError:
    bpy.ops.export_scene.gltf(filepath=dst + ".glb", export_format='GLB')
# Unity only recognises an embedded texture by its file extension (see h3d_rig.py), so pictures go out as .png first
for img in bpy.data.images:
    if img.type != 'IMAGE' or not img.size[0]: continue
    base = os.path.splitext(os.path.basename(img.name))[0] or 'texture'
    path = os.path.join(os.path.dirname(os.path.abspath(dst)), base + '.png')
    try:
        img.file_format = 'PNG'; img.filepath_raw = path; img.save(); img.name = base + '.png'
    except Exception as e:
        print("h3d_rig_creature: could not write texture %s: %s" % (path, e))
try:
    bpy.ops.export_scene.fbx(filepath=dst + ".fbx", use_selection=False, add_leaf_bones=False, armature_nodetype='NULL',
                             bake_anim=True, bake_anim_use_all_actions=False, bake_anim_use_nla_strips=False,
                             axis_forward='-Z', axis_up='Y', path_mode='COPY', embed_textures=True)
except Exception as e:
    print("h3d_rig_creature: FBX export failed:", e)
    raise      # Nov 22 (audit S7): a missing .fbx must fail the step - Unity reads the .fbx, not the .glb
print("h3d_rig_creature: %s creature, %d bones (%s), %d vertices, idle clip 2 s, saved %s.glb / .fbx"
      % ("long" if long else "upright", len(bones), ", ".join(pb_names), len(V), dst))

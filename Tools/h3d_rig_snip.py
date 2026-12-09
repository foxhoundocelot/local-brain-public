# rig_snip.py - hand-made rig for Snip (a living pair of scissors). Each half (one handle + the opposite blade) is a
# rigid bone pivoting at the screw, so nothing bends or stretches: Idle = slow snip + bob, Walk = waddle with the
# halves swinging, Happy = snip-snip hop. Same clip names, NLA tracks and export settings as h3d_rig_limbs.py.
#   blender -b --factory-startup --python rig_snip.py -- snip_textured.glb out_basename
import os, sys, math, bpy
import numpy as np
from mathutils import Vector, Quaternion

argv = sys.argv[sys.argv.index("--") + 1:]
src, dst = argv[0], argv[1]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
for o in bpy.context.scene.objects: o.select_set(o in meshes)
bpy.context.view_layer.objects.active = meshes[0]
if len(meshes) > 1: bpy.ops.object.join()
body = bpy.context.view_layer.objects.active; body.parent = None
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
for o in list(bpy.context.scene.objects):
    if o.type != 'MESH': bpy.data.objects.remove(o, do_unlink=True)
body.name = "Body"
V = np.array([v.co[:] for v in body.data.vertices]); lo, hi = V.min(0), V.max(0); H = hi[2] - lo[2]
thin = int(np.argmin(hi - lo)); assert thin in (0, 1), "expected the scissors to be flat front-to-back"
ax = 1 - thin                                     # the in-plane horizontal axis (X normally)
N = Vector((0, 0, 0)); N[thin] = 1.0              # the plane's normal: halves rotate about this

# ---- pivot: where the two halves cross = the narrowest point between 25% and 75% of the height
z = V[:, 2]; best = None
for t in np.linspace(0.25, 0.75, 41):
    zc = lo[2] + t * H; sl = V[np.abs(z - zc) < 0.015 * H]
    if len(sl) < 10: continue
    w = np.ptp(sl[:, ax])
    if best is None or w < best[0]: best = (w, zc, float(np.median(sl[:, ax])))
_, pz, px = best
P2 = np.array([px, pz])
xy = np.stack([V[:, ax], V[:, 2]], 1) - P2
far = np.linalg.norm(xy, axis=1) > 0.15 * H
def cen(m): return xy[m & far].mean(0)
HL, HR = cen((xy[:, 1] > 0) & (xy[:, 0] < 0)), cen((xy[:, 1] > 0) & (xy[:, 0] > 0))
BL, BR = cen((xy[:, 1] < 0) & (xy[:, 0] < 0)), cen((xy[:, 1] < 0) & (xy[:, 0] > 0))
def straight(a, b): a = a / np.linalg.norm(a); b = b / np.linalg.norm(b); return float(np.dot(a, -b))   # 1 = a straight line through the pivot
pairs = [(HL, BR, HR, BL), (HL, BL, HR, BR)]
hA, bA, hB, bB = max(pairs, key=lambda p: straight(p[0], p[1]) + straight(p[2], p[3]))
dA = (hA - bA) / np.linalg.norm(hA - bA); dB = (hB - bB) / np.linalg.norm(hB - bB)       # unit directions, handle-ward
print("snip: pivot at %.0f%% height, halves %.0f deg apart" % ((pz - lo[2]) / H * 100, math.degrees(math.acos(abs(float(np.dot(dA, dB)))))))

# ---- rigid weights: each vertex to the half whose centre line it is nearer; a small disc round the screw stays on Body
def perp(d): return np.abs(xy[:, 0] * d[1] - xy[:, 1] * d[0])
toA = perp(dA) < perp(dB)
core = np.linalg.norm(xy, axis=1) < 0.06 * H
print("snip: half A %d, half B %d, centre %d vertices" % ((toA & ~core).sum(), (~toA & ~core).sum(), core.sum()))

# ---- skeleton: Root (floor) - Body (at the screw, up) - HalfA / HalfB (from the screw towards each handle)
arm = bpy.data.armatures.new("CreatureRig"); rig = bpy.data.objects.new("Rig", arm)
bpy.context.scene.collection.objects.link(rig); bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode='EDIT')
def p3(a, z_):
    v = Vector((0, 0, 0)); v[ax] = a; v[thin] = float((lo[thin] + hi[thin]) / 2); v[2] = z_; return v
piv = p3(px, pz)
def eb(name, h, t, parent=None):
    b = arm.edit_bones.new(name); b.head, b.tail = h, t
    if parent: b.parent = arm.edit_bones[parent]
    return b
eb("Root", p3(px, lo[2]), p3(px, lo[2] + 0.1 * H))
eb("Body", piv, piv + Vector((0, 0, 0.12 * H)), "Root")
for nm, d in (("HalfA", dA), ("HalfB", dB)):
    t = Vector((0, 0, 0)); t[ax] = float(d[0]); t[2] = float(d[1])
    eb(nm, piv, piv + t * 0.3 * H, "Body")
bpy.ops.object.mode_set(mode='OBJECT')
# soft seams: where the two halves meet the weights blend over a band, and round the screw Body takes over gently,
# so the triangles that join the halves (it's one surface) stretch a little instead of tearing
band = 0.035 * H
wA = np.clip(0.5 + (perp(dB) - perp(dA)) / (2 * band), 0, 1); wB = 1 - wA
r = np.linalg.norm(xy, axis=1); wC = np.clip(1 - (r - 0.04 * H) / (0.08 * H), 0, 1)
wA *= 1 - wC; wB *= 1 - wC
for nm, w in (("HalfA", wA), ("HalfB", wB), ("Body", wC)):
    g = body.vertex_groups.new(name=nm)
    for i in np.nonzero(w > 0.01)[0]: g.add([int(i)], float(w[i]), 'REPLACE')
body.vertex_groups.new(name="Root")
body.parent = rig
mod = body.modifiers.new("Armature", 'ARMATURE'); mod.object = rig

# ---- clips
scene = bpy.context.scene; scene.render.fps = 24
rig.animation_data_create(); pb = rig.pose.bones
for b in pb: b.rotation_mode = 'QUATERNION'
def rot(bone, axis_world, deg):
    a = (arm.bones[bone].matrix_local.to_3x3().inverted() @ axis_world).normalized()
    return Quaternion(a, math.radians(deg))
def key(f, bone, deg=0.0, axis=N, loc=None, scl=None):
    b = pb[bone]; b.rotation_quaternion = rot(bone, axis, deg); b.keyframe_insert("rotation_quaternion", frame=f)
    if loc is not None: b.location = loc; b.keyframe_insert("location", frame=f)
    if scl is not None: b.scale = scl; b.keyframe_insert("scale", frame=f)
actions = []
def new_action(name):
    a = bpy.data.actions.new(name); a.use_fake_user = True; rig.animation_data.action = a; actions.append(a); return a
up = Vector((0, 0, 1))
# Idle 2 s: a slow snip (open a little, close) and a soft bob
new_action("Idle")
for f, s in ((1, 0), (13, 1), (25, 0), (37, 0.6), (49, 0)):
    key(f, "Root", 0, loc=(0, 0.01 * H * s, 0))
    key(f, "Body", 2 * s, scl=(1, 1, 1))
    key(f, "HalfA", 6 * s); key(f, "HalfB", -6 * s)
# Walk 1 s: waddle side to side on the blade tips, halves swinging with each step, small bob
new_action("Walk")
for f, ph in ((1, 0), (7, 1), (13, 0), (19, -1), (25, 0)):
    key(f, "Root", 0, loc=(0, 0.03 * H * abs(ph), 0))
    key(f, "Body", 7 * ph, scl=(1, 1, 1))
    key(f, "HalfA", 5 * ph); key(f, "HalfB", 5 * ph)
# Happy 1 s: snip-snip and a hop
new_action("Happy")
for f, hop, op in ((1, 0, 0), (5, 0, 1), (9, 0.6, 0), (13, 1, 1), (17, 0.4, 0), (21, 0, 0.6), (25, 0, 0)):
    key(f, "Root", 0, loc=(0, 0.15 * H * hop, 0))
    key(f, "Body", 0, scl=(1, 1, 1))
    key(f, "HalfA", 10 * op); key(f, "HalfB", -10 * op)
for a in actions:
    fcs = a.fcurves if hasattr(a, "fcurves") else [fc for lay in a.layers for st in lay.strips for cb in st.channelbags for fc in cb.fcurves]
    for fc in fcs:
        for kp in fc.keyframe_points: kp.interpolation = 'BEZIER'
for a in actions:
    tr = rig.animation_data.nla_tracks.new(); tr.name = a.name
    st = tr.strips.new(a.name, 1, a); st.name = a.name
rig.animation_data.action = actions[0]
for b in pb: b.location = (0, 0, 0); b.rotation_quaternion = (1, 0, 0, 0); b.scale = (1, 1, 1)
scene.frame_start, scene.frame_end = 1, 49; scene.frame_set(1)

# ---- export (same as h3d_rig_limbs.py)
os.makedirs(os.path.dirname(os.path.abspath(dst)) or '.', exist_ok=True)
for o in bpy.context.scene.objects: o.select_set(o.type in ('MESH', 'ARMATURE'))
bpy.ops.export_scene.gltf(filepath=dst + ".glb", export_format='GLB', export_animations=True, export_animation_mode='NLA_TRACKS', use_selection=True)
for img in bpy.data.images:
    if img.type != 'IMAGE' or not img.size[0]: continue
    base = os.path.splitext(os.path.basename(img.name))[0] or 'texture'
    path = os.path.join(os.path.dirname(os.path.abspath(dst)), base + '.png')
    try: img.file_format = 'PNG'; img.filepath_raw = path; img.save(); img.name = base + '.png'
    except Exception as e: print("rig_snip: could not write texture %s: %s" % (path, e))
bpy.ops.export_scene.fbx(filepath=dst + ".fbx", use_selection=True, add_leaf_bones=False, armature_nodetype='NULL',
                         bake_anim=True, bake_anim_use_all_actions=False, bake_anim_use_nla_strips=True,
                         axis_forward='-Z', axis_up='Y', path_mode='COPY', embed_textures=True)
print("rig_snip: saved %s.glb / .fbx (Root, Body, HalfA, HalfB; Idle, Walk, Happy)" % dst)

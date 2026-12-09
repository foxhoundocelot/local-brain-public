# h3d_rig_snake.py (Dec 3, snake-rig chat) - a snake skeleton for long, limbless creatures (Bytewyrm), so they can
# SLITHER and COIL in Unity. The stock long-creature rig (h3d_rig_creature.py) has only Root - Body - Front - Back, which
# can sway but not bend like a snake. Unity imports it as a Generic rig.
#
# Run with Blender (no window):
#   blender.exe -b --factory-startup --python h3d_rig_snake.py -- in_textured.glb out_basename [height_m]
# writes out_basename.glb and out_basename.fbx: skeleton, skin weights and four clips:
#   Idle       2 s loop  - slow side-to-side breathing sway
#   Slither    1 s loop  - a wave runs from neck to tail (in place: move the object forward in Unity, ~0.6 body lengths/s)
#   Coil       1.5 s     - straight to curled up (plays once, ends coiled)
#   CoiledIdle 2 s loop  - the curled pose, breathing
# The model must lie stretched out along its longest side, belly down, the head raised at one end (as bytewyrm_v5).
# Which end is the head: the end that is higher and wider; SNAKE_HEAD=low / high (end along the long axis) overrides it.
# Skeleton: Root (on the ground under the neck) -> Head (neck to snout) and Root -> Spine_01 ... Spine_20 (neck to tail
# tip, a connected chain). Every spine bone's own Z axis points up, so its Z rotation = bending left / right.
# h3d_rig_creature.py runs this script instead of its own rig for names listed in Queue\rig_snake.txt (one per line),
# and h3d_rig_limbs.py treats those names as spine-only, so the queue build and the 6-view paint's re-rig both use it.
import os, sys, math, bpy
import numpy as np
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if len(argv) < 2:
    print("usage: blender -b --factory-startup --python h3d_rig_snake.py -- in.glb out_basename [height_m]"); sys.exit(1)
src, dst = argv[0], argv[1]
N = int(os.environ.get('SNAKE_BONES', '20'))         # spine bones from the neck to the tail tip
HEAD_SHARE = 0.10                                     # the head bone = the first 10% of the body's length

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
if not meshes: print("h3d_rig_snake: no mesh in", src); sys.exit(1)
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

V = np.array([v.co[:] for v in body.data.vertices])
lo, hi = V.min(0), V.max(0); size = hi - lo; H = max(size[2], 1e-6)
a = 0 if size[0] >= size[1] else 1; b = 1 - a; L = size[a]
if L < 1.4 * H: print("h3d_rig_snake: WARNING the model is not much longer than tall (%.2f x %.2f m) - is it stretched out?" % (L, H))

# --- centreline: the middle of thin slices across the long side (10-90% percentiles, so spines and fins don't pull it) ---
K = 64; edges = np.linspace(lo[a], hi[a], K + 1); C = []; ends = {'low': [], 'high': []}
for k in range(K):
    s = V[(V[:, a] >= edges[k]) & (V[:, a] <= edges[k + 1])]
    if len(s) < 5: continue
    q = [0.0, 0.0, 0.0]; q[a] = (edges[k] + edges[k + 1]) / 2
    q[b] = (np.percentile(s[:, b], 10) + np.percentile(s[:, b], 90)) / 2
    q[2] = (np.percentile(s[:, 2], 10) + np.percentile(s[:, 2], 90)) / 2
    C.append(q)
    if k < 0.12 * K: ends['low'].append(s)
    if k >= 0.88 * K: ends['high'].append(s)
C = np.array(C)
def end_score(lst):
    s = np.concatenate(lst); return (np.percentile(s[:, 2], 95) - lo[2]) / H + (np.percentile(s[:, b], 95) - np.percentile(s[:, b], 5)) / max(size[b], 1e-6)
sc = {k: end_score(v) for k, v in ends.items() if v}
head_end = os.environ.get('SNAKE_HEAD', '').lower() or max(sc, key=sc.get)
if head_end == 'high': C = C[::-1]
print("h3d_rig_snake: head at the %s end of the %s axis (scores %s)" % (head_end, 'xy'[a], ', '.join('%s %.2f' % kv for kv in sorted(sc.items()))))
for k in (1, 2):                                       # light smoothing across the slices
    C[1:-1, b] = (C[:-2, b] + C[1:-1, b] + C[2:, b]) / 3; C[1:-1, 2] = (C[:-2, 2] + C[1:-1, 2] + C[2:, 2]) / 3
tip = C[0].copy(); tip[a] = lo[a] if head_end == 'low' else hi[a]
tail = C[-1].copy(); tail[a] = hi[a] if head_end == 'low' else lo[a]
C = np.vstack([tip, C, tail])
seg = np.linalg.norm(np.diff(C, axis=0), axis=1); s_cum = np.concatenate([[0], np.cumsum(seg)]); S = s_cum[-1]
def at(f):
    x = f * S; i = int(np.clip(np.searchsorted(s_cum, x) - 1, 0, len(seg) - 1)); t = (x - s_cum[i]) / max(seg[i], 1e-9)
    return Vector(C[i] + t * (C[i + 1] - C[i]))
P = [at(HEAD_SHARE + (1 - HEAD_SHARE) * i / N) for i in range(N + 1)]
neck = P[0]; snout = at(0.0)
fwd = Vector((0, 0, 0)); fwd[a] = -1.0 if head_end == 'low' else 1.0     # from the head toward the tail

# --- the skeleton ---
arm = bpy.data.armatures.new("SnakeRig"); rig = bpy.data.objects.new("Rig", arm)
bpy.context.scene.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
for o in bpy.context.scene.objects: o.select_set(False)
rig.select_set(True)
bpy.ops.object.mode_set(mode='EDIT')
up = Vector((0, 0, 1))
def roll_up(bn):
    d = (bn.tail - bn.head).normalized()
    bn.align_roll(up if abs(d.z) < 0.8 else -fwd)       # a near-vertical neck piece: Z toward the snout side
r = arm.edit_bones.new("Root"); r.head = Vector((neck.x, neck.y, lo[2])); r.tail = r.head + Vector((0, 0, 0.1 * H))
hb = arm.edit_bones.new("Head"); hb.head, hb.tail = neck, snout; hb.parent = r; roll_up(hb)
prev = r; names = ["Head"]
for i in range(N):
    e = arm.edit_bones.new("Spine_%02d" % (i + 1)); e.head, e.tail = P[i], P[i + 1]
    if (e.tail - e.head).length < 1e-4: e.tail = e.head + fwd * 0.01
    e.parent = prev; e.use_connect = prev is not r; roll_up(e); prev = e; names.append(e.name)
bpy.ops.object.mode_set(mode='OBJECT')
bones = [(n, np.array(arm.bones[n].head_local[:]), np.array(arm.bones[n].tail_local[:])) for n in names]

# --- skin weights: distance to each bone, blended over the nearest three, then smoothed over the surface ---
groups = {n: body.vertex_groups.new(name=n) for n in names}
A = np.array([h for _, h, _ in bones]); B = np.array([t for _, _, t in bones]); AB = B - A
D = np.zeros((len(V), len(bones)))
for j in range(len(bones)):
    t = np.clip(((V - A[j]) @ AB[j]) / max(AB[j] @ AB[j], 1e-12), 0, 1)
    D[:, j] = np.linalg.norm(V - (A[j] + t[:, None] * AB[j]), axis=1)
idx = np.argsort(D, axis=1)[:, :3]; dd = np.take_along_axis(D, idx, 1)
W = 1 / (dd + 0.25 * S / N) ** 3; W /= W.sum(1, keepdims=True)
Wm = np.zeros_like(D); np.put_along_axis(Wm, idx, W, 1)
pos = np.round(V / H, 5); _, inv = np.unique(pos, axis=0, return_inverse=True); inv = inv.ravel(); nU = inv.max() + 1
cnt = np.bincount(inv, minlength=nU).astype(float)
ed = np.array([e.vertices[:] for e in body.data.edges], int)
E2 = inv[ed]; E2 = E2[E2[:, 0] != E2[:, 1]]; E2 = np.unique(np.sort(E2, 1), axis=0)
deg = np.bincount(E2[:, 0], minlength=nU) + np.bincount(E2[:, 1], minlength=nU); has = deg > 0
for k in range(len(names)):                            # weld texture seams + smooth (as h3d_rig_creature v2)
    u = np.bincount(inv, weights=Wm[:, k], minlength=nU) / cnt
    for _ in range(8):
        nb = np.bincount(E2[:, 0], weights=u[E2[:, 1]], minlength=nU) + np.bincount(E2[:, 1], weights=u[E2[:, 0]], minlength=nU)
        u = np.where(has, 0.5 * u + 0.5 * nb / np.maximum(deg, 1), u)
    Wm[:, k] = u[inv]
Wm /= np.maximum(Wm.sum(1, keepdims=True), 1e-9)
for k, n in enumerate(names):
    nz = np.nonzero(Wm[:, k] > 0.02)[0]
    for i in nz: groups[n].add([int(i)], float(Wm[i, k]), 'REPLACE')
body.parent = rig
mod = body.modifiers.new("Armature", 'ARMATURE'); mod.object = rig

# --- clips ---
scene = bpy.context.scene; scene.render.fps = 24
rig.animation_data_create(); pb = rig.pose.bones
for p_ in pb: p_.rotation_mode = 'XYZ'
actions = []
def new_action(name):
    act = bpy.data.actions.new(name); act.use_fake_user = True; rig.animation_data.action = act; actions.append(act); return act
def key(frame, bone, rx=0.0, rz=0.0):
    p_ = pb[bone]; p_.rotation_euler = (math.radians(rx), 0.0, math.radians(rz)); p_.keyframe_insert("rotation_euler", frame=frame)
def ramp(i):                                           # the neck pieces bend less
    return min(1.0, 0.35 + 0.22 * i)
COIL = [0.0, 0.0] + [330.0 / (N - 2) * (0.6 + 0.8 * (i - 2) / max(N - 3, 1)) for i in range(2, N)]
COIL = [c * 330.0 / max(sum(COIL), 1e-6) for c in COIL]          # 330 degrees in all, tighter toward the tail
SLITHER_DEG = float(os.environ.get('SNAKE_WAVE', '13')) * 20.0 / N   # bend per bone (Dec 3: 7 was too faint to see)
LAM = N / 2.0                                          # two whole waves along the body: head and tail stay lined up

new_action("Idle")                                     # 2 s
for f in range(1, 50, 4):
    ph = 2 * math.pi * (f - 1) / 48
    for i in range(N): key(f, "Spine_%02d" % (i + 1), rz=2.5 * ramp(i) * math.sin(ph - 0.35 * i))
    key(f, "Head", rx=-2.0 * math.sin(ph), rz=3.0 * math.sin(ph + 0.6))
new_action("Slither")                                  # 1 s, the wave runs head -> tail
for f in range(1, 26, 2):
    ph = 2 * math.pi * (f - 1) / 24
    for i in range(N): key(f, "Spine_%02d" % (i + 1), rz=SLITHER_DEG * ramp(i) * math.sin(ph - 2 * math.pi * i / LAM))
    key(f, "Head", rz=-4.0 * math.sin(ph))
new_action("Coil")                                     # 1.5 s, eases in, ends coiled
for f in range(1, 38, 3):
    e = (f - 1) / 36.0; e = e * e * (3 - 2 * e)
    for i in range(N): key(f, "Spine_%02d" % (i + 1), rz=COIL[i] * e)
    key(f, "Head", rz=-15.0 * e)
new_action("CoiledIdle")                               # 2 s
for f in range(1, 50, 4):
    ph = 2 * math.pi * (f - 1) / 48
    for i in range(N): key(f, "Spine_%02d" % (i + 1), rz=COIL[i] * (1 + 0.03 * math.sin(ph - 0.3 * i)))
    key(f, "Head", rx=-3.0 * math.sin(ph), rz=-15.0 + 4.0 * math.sin(ph + 0.8))
for act in actions:
    fcs = act.fcurves if hasattr(act, "fcurves") else [fc for lay in act.layers for st in lay.strips for cb in st.channelbags for fc in cb.fcurves]
    for fc in fcs:
        for kp in fc.keyframe_points: kp.interpolation = 'BEZIER'
for act in actions:                                    # each clip on its own NLA track so both exporters write all four
    tr = rig.animation_data.nla_tracks.new(); tr.name = act.name
    st = tr.strips.new(act.name, 1, act); st.name = act.name
rig.animation_data.action = None
for p_ in pb: p_.rotation_euler = (0, 0, 0)
scene.frame_start, scene.frame_end = 1, 49; scene.frame_set(1)

# --- optional check pictures (SNAKE_PREVIEW=<folder>): top view of each clip at a few frames ---
pv = os.environ.get('SNAKE_PREVIEW', '')
if pv:
    os.makedirs(pv, exist_ok=True)
    cam_d = bpy.data.cameras.new("C"); cam_d.type = 'ORTHO'; cam_d.ortho_scale = 1.25 * max(L, size[b]) + 0.2
    cam = bpy.data.objects.new("C", cam_d); scene.collection.objects.link(cam); scene.camera = cam
    mid = (lo + hi) / 2
    scene.render.engine = 'BLENDER_WORKBENCH'; scene.render.resolution_x = scene.render.resolution_y = 420
    try: scene.display.shading.color_type = 'TEXTURE'
    except Exception: pass
    for tr in rig.animation_data.nla_tracks: tr.mute = True
    for act, frames in zip(actions, ((1, 13, 25, 37), (1, 7, 13, 19), (1, 13, 25, 37), (1, 25, 37, 49))):
        rig.animation_data.action = act
        for view in ('top', 'side'):
            if view == 'top': cam.location = (mid[0], mid[1], hi[2] + 3); cam.rotation_euler = (0, 0, 0)
            else:
                cam.location = (mid[0], mid[1] - 3, mid[2]) if a == 0 else (mid[0] + 3, mid[1], mid[2])
                cam.rotation_euler = (math.radians(90), 0, 0) if a == 0 else (math.radians(90), 0, math.radians(90))
            for f in frames:
                scene.frame_set(f); scene.render.filepath = os.path.join(pv, '%s_%s_%02d.png' % (act.name, view, f))
                bpy.ops.render.render(write_still=True)
    for tr in rig.animation_data.nla_tracks: tr.mute = False
    rig.animation_data.action = None; scene.frame_set(1)
    bpy.data.objects.remove(cam, do_unlink=True)

# --- export ---
os.makedirs(os.path.dirname(os.path.abspath(dst)) or '.', exist_ok=True)
for o in bpy.context.scene.objects: o.select_set(o.type in ('MESH', 'ARMATURE'))
try:
    bpy.ops.export_scene.gltf(filepath=dst + ".glb", export_format='GLB', export_animations=True, export_animation_mode='NLA_TRACKS', use_selection=True)
except TypeError:
    bpy.ops.export_scene.gltf(filepath=dst + ".glb", export_format='GLB', use_selection=True)
for img in bpy.data.images:                            # Unity knows an embedded texture by its extension (see h3d_rig.py)
    if img.type != 'IMAGE' or not img.size[0]: continue
    base = os.path.splitext(os.path.basename(img.name))[0] or 'texture'
    path = os.path.join(os.path.dirname(os.path.abspath(dst)), base + '.png')
    try: img.file_format = 'PNG'; img.filepath_raw = path; img.save(); img.name = base + '.png'
    except Exception as e: print("h3d_rig_snake: could not write texture %s: %s" % (path, e))
try:
    bpy.ops.export_scene.fbx(filepath=dst + ".fbx", use_selection=True, add_leaf_bones=False, armature_nodetype='NULL',
                             bake_anim=True, bake_anim_use_all_actions=False, bake_anim_use_nla_strips=True,
                             axis_forward='-Z', axis_up='Y', path_mode='COPY', embed_textures=True)
except Exception as e:
    print("h3d_rig_snake: FBX export failed:", e)
    raise                                              # Unity reads the .fbx: no .fbx = the step failed
print("h3d_rig_snake: %d spine bones + Head + Root, body %.2f m along the centreline, %d vertices, clips Idle 2 s, Slither 1 s, Coil 1.5 s, CoiledIdle 2 s; saved %s.glb / .fbx"
      % (N, S, len(V), dst))

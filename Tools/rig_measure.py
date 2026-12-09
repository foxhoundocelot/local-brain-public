# measure.py - pose a rigged creature through its clips and measure stretching/folding; render the worst frame.
import bpy, sys, numpy as np, os, math
from mathutils import Vector
src = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else sys.argv[1]
out = sys.argv[-1]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
rig = [o for o in bpy.data.objects if o.type == 'ARMATURE'][0]
me = max([o for o in bpy.data.objects if o.type == 'MESH'], key=lambda o: len(o.data.vertices))
sc = bpy.context.scene; dg = bpy.context.evaluated_depsgraph_get()
tri = [p.vertices[:] for p in me.data.polygons]
def snap():
    ev = me.evaluated_get(bpy.context.evaluated_depsgraph_get()); m = ev.to_mesh()
    P = np.array([v.co[:] for v in m.vertices]); ev.to_mesh_clear(); return P
acts = [a for a in bpy.data.actions]
rig.animation_data_create()
for tr in list(rig.animation_data.nla_tracks): rig.animation_data.nla_tracks.remove(tr)
rig.animation_data.action = None
for b in rig.pose.bones: b.location=(0,0,0); b.rotation_quaternion=(1,0,0,0); b.rotation_euler=(0,0,0); b.scale=(1,1,1)
bpy.context.view_layer.update()
R = snap()
E = set()
for f in tri:
    for i in range(len(f)): a, b = f[i], f[(i + 1) % len(f)]; E.add((min(a, b), max(a, b)))
E = np.array(sorted(E))
L0 = np.linalg.norm(R[E[:, 0]] - R[E[:, 1]], axis=1) + 1e-9
F = np.array([f[:3] for f in tri])
def normals(P):
    n = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]]); return n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-12)
N0 = normals(R)
H = R[:, 2].max() - R[:, 2].min()
worst = (0, None, None, None)
report = []
for a in acts:
    rig.animation_data.action = a
    fr = [int(k.co[0]) for fc in (a.fcurves if hasattr(a,'fcurves') and len(a.fcurves) else [c for l in a.layers for s in l.strips for cb in s.channelbags for c in cb.fcurves]) for k in fc.keyframe_points]
    for f in sorted(set(fr)):
        sc.frame_set(f); P = snap()
        L = np.linalg.norm(P[E[:, 0]] - P[E[:, 1]], axis=1)
        st = L / L0
        bad_st = np.mean((st > 1.35) | (st < 0.7)) * 100
        flip = np.mean((normals(P) * N0).sum(1) < 0.0) * 100   # faces turned over vs rest = folding
        score = bad_st + 3 * flip
        report.append((a.name, f, round(bad_st, 2), round(flip, 2), round(float(st.max()), 2)))
        if score > worst[0]: worst = (score, a, f, (bad_st, flip))
for r in report: print('  %-6s f%-3d stretched %5.2f%%  folded %5.2f%%  max stretch x%.2f' % r)
print('WORST', worst[1].name if worst[1] else None, worst[2], worst[3])
# render the worst frame
if worst[1]:
    rig.animation_data.action = worst[1]; sc.frame_set(worst[2])
sc.render.engine = 'BLENDER_WORKBENCH'; sc.display.shading.light = 'STUDIO'; sc.display.shading.color_type = 'TEXTURE'
sc.render.resolution_x = sc.render.resolution_y = 420
w = bpy.data.worlds.new('w'); sc.world = w; w.color = (0.9, 0.9, 0.92)
cam = bpy.data.objects.new('c', bpy.data.cameras.new('c')); sc.collection.objects.link(cam); sc.camera = cam
c = Vector((R[:,0].mean(), R[:,1].mean(), R[:,2].min()+H*0.5)); span = max(np.ptp(R,0))
d = Vector((0.6, -1, 0.35)).normalized(); cam.location = c + d * span * 2.6
cam.rotation_euler = (c - cam.location).to_track_quat('-Z', 'Y').to_euler(); cam.data.lens = 50
sc.render.filepath = out; bpy.ops.render.render(write_still=True)

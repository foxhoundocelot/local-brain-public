# h3d_render.py - preview pictures of a .glb (textured or vertex-coloured), optionally in a test pose.
#   blender.exe -b --factory-startup --python h3d_render.py -- in.glb out_prefix az1,az2,... [pose|down]
# Writes out_prefix_<az>.png per view (az -90 = front, 90 = back). 'pose' bends an A-pose character,
# 'down' lowers a T-pose character's arms. CPU render, a few seconds per view.
import sys, bpy, math
sys.argv = [sys.argv[0]] + (sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
from mathutils import Vector
src, out, azs = sys.argv[1], sys.argv[2], [float(a) for a in sys.argv[3].split(',')]
pose = len(sys.argv) > 4
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
sc = bpy.context.scene
if pose:
    rig=[o for o in sc.objects if o.type=='ARMATURE'][0]; pb=rig.pose.bones
    def rot(n, axis, deg):
        b=pb[n]; b.rotation_mode='XYZ'; e=list(b.rotation_euler); e['XYZ'.index(axis)]=math.radians(deg); b.rotation_euler=e
    rot('LeftUpperArm','X',-100); rot('RightLowerArm','X',-90)
    rot('RightUpperLeg','X',-45); rot('RightLowerLeg','X',80); rot('Head','Y',35)
    if sys.argv[4] == 'down':          # T-pose model: bring both arms down to the sides (world-space turn about the front-back axis)
        from mathutils import Matrix
        for n in list(pb.keys()): pb[n].rotation_euler = (0, 0, 0)
        bpy.context.view_layer.update()
        for n, deg in (('LeftUpperArm', 72), ('RightUpperArm', -72)):
            b = pb[n]; M = rig.matrix_world @ b.matrix; h = M.to_translation()
            R = Matrix.Translation(h) @ Matrix.Rotation(math.radians(deg), 4, 'Y') @ Matrix.Translation(-h)
            b.matrix = rig.matrix_world.inverted() @ R @ M
            bpy.context.view_layer.update()
        rot('RightUpperLeg','X',-40); rot('RightLowerLeg','X',70); rot('Head','Y',30)
    bpy.context.view_layer.update()
# v2 (Nov 15): the glTF importer adds bone-display shapes (an Icosphere, 2 m wide) to rigged models. They are not part of
# the model: hide them and leave them out of the framing, or rigged creatures come out tiny in a corner of the picture.
_shapes = {pb.custom_shape for a in sc.objects if a.type == 'ARMATURE' for pb in a.pose.bones if pb.custom_shape}
for o in sc.objects:
    if o.type == 'MESH' and (o in _shapes or any(c.name == 'glTF_not_exported' for c in o.users_collection)):
        o.hide_render = True; o.hide_set(True)
dg = bpy.context.evaluated_depsgraph_get()
pts=[]
for o in sc.objects:
    if o.type=='MESH' and not o.hide_render:
        e=o.evaluated_get(dg); m=e.to_mesh()
        pts += [e.matrix_world @ v.co for i, v in enumerate(m.vertices) if i % 7 == 0]
mn=Vector((min(p.x for p in pts),min(p.y for p in pts),min(p.z for p in pts))); mx=Vector((max(p.x for p in pts),max(p.y for p in pts),max(p.z for p in pts)))
c=(mn+mx)/2; size=max((mx-mn).z,(mx-mn).x,(mx-mn).y)*1.12
w=bpy.data.worlds.new('w'); sc.world=w; w.use_nodes=True; w.node_tree.nodes['Background'].inputs[0].default_value=(1,1,1,1); w.node_tree.nodes['Background'].inputs[1].default_value=1.0
sun=bpy.data.lights.new('s','SUN'); sun.energy=2.0; so=bpy.data.objects.new('s',sun); sc.collection.objects.link(so)
cam=bpy.data.cameras.new('c'); cam.type='ORTHO'; cam.ortho_scale=size; co=bpy.data.objects.new('c',cam); sc.collection.objects.link(co); sc.camera=co
sc.render.engine='CYCLES'; sc.cycles.samples=24; sc.cycles.device='CPU'; sc.cycles.use_denoising=False
sc.render.resolution_x=560; sc.render.resolution_y=640; sc.render.film_transparent=False
sc.view_settings.view_transform='Standard'
for az in azs:
    a=math.radians(az); d=Vector((math.cos(a),math.sin(a),0.12)).normalized()
    co.location=c+d*size*3; co.rotation_euler=(-d).to_track_quat('-Z','Y').to_euler()
    so.rotation_euler=(-(d+Vector((0.3*-math.sin(a),0.3*math.cos(a),0.6))).normalized()).to_track_quat('-Z','Y').to_euler()
    sc.render.filepath='%s_%d.png'%(out,int(az)); bpy.ops.render.render(write_still=True)

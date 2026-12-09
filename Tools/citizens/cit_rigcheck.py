# cit_rigcheck.py - poses a rigged citizen (arms down, one leg forward, head turned) and renders front + side PNGs,
# so skin weights can be checked. blender -b --factory-startup --python cit_rigcheck.py -- rigged.glb out_prefix
import sys, math, bpy
from mathutils import Vector
a = sys.argv[sys.argv.index("--") + 1:]
src, out = a[0], a[1]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
arm = next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)
mesh = [o for o in bpy.context.scene.objects if o.type == 'MESH']
print("bones:", [b.name for b in arm.data.bones] if arm else None)
def rot(name, axis, deg):
    for b in arm.pose.bones:
        if b.name.lower() == name.lower():
            b.rotation_mode = 'XYZ'; r = list(b.rotation_euler); r['XYZ'.index(axis)] += math.radians(deg); b.rotation_euler = r; return True
    print("no bone", name); return False
def render(tag, loc, rot_e):
    cam = bpy.data.objects.get('Cam')
    if not cam:
        cam = bpy.data.objects.new('Cam', bpy.data.cameras.new('Cam')); bpy.context.scene.collection.objects.link(cam)
        cam.data.type = 'ORTHO'; cam.data.ortho_scale = 2.2
    cam.location = loc; cam.rotation_euler = rot_e; bpy.context.scene.camera = cam
    bpy.context.scene.render.filepath = out + "_" + tag + ".png"
    bpy.ops.render.render(write_still=True)
sc = bpy.context.scene
sc.render.engine = 'BLENDER_WORKBENCH'; sc.display.shading.color_type = 'TEXTURE'; sc.display.shading.light = 'STUDIO'
sc.render.resolution_x = 600; sc.render.resolution_y = 800
sc.world = bpy.data.worlds.new('W'); sc.world.color = (1, 1, 1)
lo = min((o.matrix_world @ Vector(c)).z for o in mesh for c in o.bound_box); hi = max((o.matrix_world @ Vector(c)).z for o in mesh for c in o.bound_box)
mz = (lo + hi) / 2; d = 5
render("rest_front", (0, -d, mz), (math.radians(90), 0, 0))
if arm:
    names = [b.name for b in arm.pose.bones]
    print("pose bones:", names)
    rot('LeftUpperArm', 'Y', -45); rot('RightUpperArm', 'Y', 45)
    rot('LeftLowerArm', 'X', 40)
    rot('RightUpperLeg', 'X', -35); rot('RightLowerLeg', 'X', 40)
    rot('Head', 'Z', 30)
    bpy.context.view_layer.update()
render("pose_front", (0, -d, mz), (math.radians(90), 0, 0))
render("pose_side", (d, 0, mz), (math.radians(90), 0, math.radians(90)))
print("RIGCHECK DONE")

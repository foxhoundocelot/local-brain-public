# h3d_viewrender.py (Dec 8, blender-paint chat) - fixed-camera flat-texture renders of a painted model on white (front, back, left, right, top), for the clean-up pass.
# The 5 names match h3d_texbake.py's pictures (front/back/left/right/top), so renders can be baked straight back.
#   blender.exe -b --factory-startup --python h3d_viewrender.py -- model.glb out_dir [res=1024]
import bpy, sys, math, mathutils
a = sys.argv[sys.argv.index('--') + 1:]; src, outdir = a[0], a[1]; res = int(a[2]) if len(a) > 2 else 1024
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
obs = [o for o in bpy.context.scene.objects if o.type == 'MESH']
mn = mathutils.Vector((1e9,)*3); mx = -mn
for o in obs:
    for c in o.bound_box:
        w = o.matrix_world @ mathutils.Vector(c); mn = mathutils.Vector(map(min, mn, w)); mx = mathutils.Vector(map(max, mx, w))
ctr = (mn + mx) / 2; size = max(mx - mn)
sc = bpy.context.scene; sc.render.engine = 'BLENDER_WORKBENCH'
sc.display.shading.light = 'FLAT'; sc.display.shading.color_type = 'TEXTURE'
sc.view_settings.view_transform = 'Standard'
sc.render.resolution_x = sc.render.resolution_y = res; sc.render.film_transparent = False
sc.world = bpy.data.worlds.new('w'); sc.world.color = (1, 1, 1)
sc.display.shading.background_type = 'WORLD'
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); sc.collection.objects.link(cam); sc.camera = cam
cam.data.type = 'ORTHO'; cam.data.ortho_scale = size * 1.1
d = 3 * size
for name, loc, up in (('front', (0, -d, 0), (0, 0, 1)), ('back', (0, d, 0), (0, 0, 1)), ('left', (d, 0, 0), (0, 0, 1)),
                      ('right', (-d, 0, 0), (0, 0, 1)), ('top', (0, 0, d), (0, 1, 0))):
    cam.location = ctr + mathutils.Vector(loc)
    fwd = (ctr - cam.location).normalized(); upv = mathutils.Vector(up)
    rgt = fwd.cross(upv).normalized(); upv = rgt.cross(fwd)
    cam.rotation_euler = mathutils.Matrix((rgt, upv, -fwd)).transposed().to_euler()
    sc.render.filepath = outdir + '/' + name + '.png'; bpy.ops.render.render(write_still=True)

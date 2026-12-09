# h3d_sideref.py - plain grey "clay" pictures of a 3D shape seen exactly from its sides (or front/back), for the views
# model to paint. Because the picture is a render of the real shape, the painted view always lines up with the model.
#   blender.exe -b --factory-startup --python h3d_sideref.py -- in.glb out_prefix left,right [size=1024] [front.png]
# Writes out_prefix_<key>.png. left = seen from the creature's left (it faces picture-left), right = from its right,
# front / back as named. Straight-on camera (no tilt), white background. CPU render, well under a minute per view.
# v2 (Nov 17, Claude - playtest chat): with the job's front picture (cut.png) as the 5th argument, the sides are found the
# same way h3d_texmesh finds them (h3d_project.fit_view: the model outline matched to the picture's outline), so each clay
# view is exactly the direction texmesh will project that picture from. Without it the old fixed directions are used
# (front = Blender -Y), which is what fit_view finds for most models. Also writes out_prefix_view.txt saying which it used.
import sys, os, bpy, math
sys.argv = [sys.argv[0]] + (sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
from mathutils import Vector
src, out, keys = sys.argv[1], sys.argv[2], [k for k in sys.argv[3].split(',') if k]
size_px = int(sys.argv[4]) if len(sys.argv) > 4 else 1024
front_pic = sys.argv[5] if len(sys.argv) > 5 and os.path.isfile(sys.argv[5]) else None
AZ = {'left': 0.0, 'right': 180.0, 'front': -90.0, 'back': 90.0}      # camera position round the model (the front faces -Y in Blender)
bad = [k for k in keys if k not in AZ]
if bad or not keys: raise SystemExit('h3d_sideref: unknown view(s) %s - use left, right, front, back' % ','.join(bad))
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
sc = bpy.context.scene
meshes = [o for o in sc.objects if o.type == 'MESH']
if not meshes: raise SystemExit('h3d_sideref: no mesh in %s' % src)
clay = bpy.data.materials.new('clay'); clay.use_nodes = True
b = clay.node_tree.nodes.get('Principled BSDF')
b.inputs['Base Color'].default_value = (0.45, 0.45, 0.45, 1); b.inputs['Roughness'].default_value = 0.9
pts = []; allv = []
for o in meshes:
    o.data.materials.clear(); o.data.materials.append(clay)
    for p in o.data.polygons: p.use_smooth = True
    wv = [o.matrix_world @ v.co for v in o.data.vertices]
    allv += wv; pts += wv[::5]
mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
c = (mn + mx) / 2; span = max(mx.x - mn.x, mx.y - mn.y, mx.z - mn.z) * 1.15

# which way each view looks: the fixed directions, or the ones h3d_texmesh will use for this model (v2)
DIRS = {k: Vector((math.cos(math.radians(a)), math.sin(math.radians(a)), 0.0)) for k, a in AZ.items()}
how = 'fixed directions (front = Blender -Y)'
if front_pic:
    try:
        import numpy as np
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from h3d_project import load_picture, fit_view
        _V = np.array([v[:] for v in allv])
        _f, _rep = fit_view(_V, load_picture(front_pic)[1])
        axis, flip = _f.view[0], _f.view[1]
        depth = 1 - axis
        front_sign = (-1 if not flip else 1) if axis == 0 else (1 if not flip else -1)    # same as h3d_texmesh
        left_sign = 1 if not flip else -1
        ld_, fd_ = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]
        ld_[axis] = float(left_sign); fd_[depth] = float(front_sign)
        L, F = Vector(ld_), Vector(fd_)
        DIRS = {'left': L, 'right': -L, 'front': F, 'back': -F}
        how = 'h3d_texmesh sides: %s (axis %s%s)' % (_rep, 'XY'[axis], ', mirrored' if flip else '')
    except Exception as e:
        how = 'fixed directions (the outline fit failed: %s)' % str(e)[:200]
print('h3d_sideref: ' + how)
with open(out + '_view.txt', 'w', encoding='utf-8') as fh: fh.write(how + '\n')

w = bpy.data.worlds.new('w'); sc.world = w; w.use_nodes = True
w.node_tree.nodes['Background'].inputs[0].default_value = (1, 1, 1, 1); w.node_tree.nodes['Background'].inputs[1].default_value = 1.0
sun = bpy.data.lights.new('s', 'SUN'); sun.energy = 2.5; sun.angle = math.radians(25)
so = bpy.data.objects.new('s', sun); sc.collection.objects.link(so)
cam = bpy.data.cameras.new('c'); cam.type = 'ORTHO'; cam.ortho_scale = span
co = bpy.data.objects.new('c', cam); sc.collection.objects.link(co); sc.camera = co
sc.render.engine = 'CYCLES'; sc.cycles.samples = 48; sc.cycles.device = 'CPU'; sc.cycles.use_denoising = False
sc.render.resolution_x = size_px; sc.render.resolution_y = size_px; sc.render.resolution_percentage = 100
sc.render.film_transparent = False; sc.view_settings.view_transform = 'Standard'
sc.render.image_settings.file_format = 'PNG'
Z = Vector((0.0, 0.0, 1.0))
for k in keys:
    d = DIRS[k].normalized()
    co.location = c + d * span * 3; co.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
    ld = (d + 0.35 * Z.cross(d) + 0.7 * Z).normalized()      # light from the camera side, a little above and to one side
    so.rotation_euler = (-ld).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = '%s_%s.png' % (out, k); bpy.ops.render.render(write_still=True)
    print('h3d_sideref: %s view saved as %s_%s.png (%d px)' % (k, out, k, size_px))

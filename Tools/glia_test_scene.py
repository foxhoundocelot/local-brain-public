# glia_test_scene.py - builds the Glia render-farm test scene inside Blender and saves it (Glia Phase 2, Nov 27 2026).
# blender -b --factory-startup --python glia_test_scene.py -- <out.blend>
# Same scene on every PC (no file to ship): a floor, a spinning monkey, an orbiting torus, a cube, a sun, a camera.
# 48 frames at 24 fps, 640x360, Cycles 32 samples, no denoiser (fast, same on CPU / GPU / ARM). Seconds per frame per PC = the test.
import math
import sys
import bpy

out = sys.argv[sys.argv.index('--') + 1]
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.frame_start, sc.frame_end = 1, 48
sc.render.fps = 24
sc.render.engine = 'CYCLES'
sc.cycles.samples = 32
try: sc.cycles.use_denoising = False
except AttributeError: pass
sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 640, 360, 100


def material(name, rgb, rough=0.4, metal=0.0):
    m = bpy.data.materials.new(name)
    try: m.use_nodes = True
    except AttributeError: pass
    m.diffuse_color = (rgb[0], rgb[1], rgb[2], 1.0)
    nt = getattr(m, 'node_tree', None)
    if nt:
        b = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if b:
            b.inputs['Base Color'].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
            b.inputs['Roughness'].default_value = rough
            b.inputs['Metallic'].default_value = metal
    return m


def put(obj, mat):
    obj.data.materials.append(mat)
    return obj


world = bpy.data.worlds.new('GliaWorld')
sc.world = world
try: world.use_nodes = True
except AttributeError: pass
world.color = (0.05, 0.06, 0.09)
if getattr(world, 'node_tree', None):
    bg = next((n for n in world.node_tree.nodes if n.type == 'BACKGROUND'), None)
    if bg: bg.inputs['Color'].default_value = (0.05, 0.06, 0.09, 1.0); bg.inputs['Strength'].default_value = 0.6

bpy.ops.mesh.primitive_plane_add(size=20, location=(0, 0, 0))
put(bpy.context.active_object, material('Floor', (0.35, 0.35, 0.38), 0.8))

bpy.ops.mesh.primitive_monkey_add(location=(0, 0, 1.2))
monkey = put(bpy.context.active_object, material('Monkey', (0.9, 0.45, 0.1), 0.35))
bpy.ops.object.shade_smooth()
mod = monkey.modifiers.new('sub', 'SUBSURF'); mod.levels = 1; mod.render_levels = 2

bpy.ops.mesh.primitive_torus_add(location=(2.5, 0, 0.8))
torus = put(bpy.context.active_object, material('Torus', (0.2, 0.5, 0.95), 0.15, 0.8))
bpy.ops.object.shade_smooth()

bpy.ops.mesh.primitive_cube_add(size=1.0, location=(-2.2, 1.0, 0.5))
cube = put(bpy.context.active_object, material('Cube', (0.3, 0.85, 0.4), 0.5))

for f in range(1, 50, 4):
    a = (f - 1) / 48.0 * 2 * math.pi
    monkey.rotation_euler = (0, 0, a); monkey.keyframe_insert('rotation_euler', frame=f)
    torus.location = (2.5 * math.cos(a), 2.5 * math.sin(a), 0.8 + 0.3 * math.sin(2 * a)); torus.keyframe_insert('location', frame=f)
    torus.rotation_euler = (a, a * 0.5, 0); torus.keyframe_insert('rotation_euler', frame=f)
    cube.rotation_euler = (0, 0, -a); cube.keyframe_insert('rotation_euler', frame=f)

bpy.ops.object.light_add(type='SUN', location=(4, -4, 8))
sun = bpy.context.active_object
sun.data.energy = 4.0
sun.rotation_euler = (math.radians(45), 0, math.radians(35))

bpy.ops.object.camera_add(location=(0, -8, 4.2))
cam = bpy.context.active_object
cam.rotation_euler = (math.radians(66), 0, 0)
sc.camera = cam

bpy.ops.wm.save_as_mainfile(filepath=out)
print('GLIA: test scene saved to %s' % out, flush=True)

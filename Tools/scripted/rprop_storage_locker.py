# rprop_storage_locker.py (Nov 20, Claude) - SCRIPTED prop (hard-surface track): the base camp storage locker from its concept
# picture (Queue\State\base_storage_locker\cut.png): a dark charcoal cabinet, two tall yellow doors with dark vertical handles,
# three small yellow drawers along the bottom, a short dark plinth. Image-to-3D made it a soft, too-deep box with the doors
# ghosted onto the back (review 3/10); built from boxes it has square corners, the right depth and a plain back.
# Pipeline conventions (same as rprop_pallet_stack.py): front faces Blender -Y, bottom centre at (0,0,0), real size in metres,
# ONE material with <name>_albedo.png (flat cartoon colours, a little ambient occlusion baked in), <name>_game.glb + .fbx.
#   blender -b --factory-startup --python rprop_storage_locker.py -- <out_dir> [height_m=1.8] [preview=1]
import bpy, math, os, sys
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = os.path.abspath(argv[0] if argv else "out")
H = float(argv[1]) if len(argv) > 1 else 1.8
PREVIEW = (argv[2] != "0") if len(argv) > 2 else True
NAME = "rprop_storage_locker_v3"
os.makedirs(OUT, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)

s = H / 1.8                                  # everything below is drawn for 1.8 m and scaled
Wd, D = 0.92 * s, 0.50 * s                   # width, depth (the concept is a slim upright cabinet)
# linear colours (the albedo PNG ends up as the sRGB of these)
YELLOW = (0.90, 0.52, 0.03); YELLOW_D = (0.80, 0.42, 0.02)
CHAR = (0.030, 0.034, 0.045); CHAR_L = (0.050, 0.055, 0.068); HANDLE = (0.012, 0.012, 0.016)

parts = []
def box(cx, cy, z0, sx, sy, sz, tone, bev=0.012):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(cx, cy, z0 + sz / 2))
    o = bpy.context.active_object; o.scale = (sx, sy, sz); bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    b = o.modifiers.new("b", 'BEVEL'); b.width = bev * s; b.segments = 3; bpy.ops.object.modifier_apply(modifier=b.name)
    col = o.data.color_attributes.new("tone", 'FLOAT_COLOR', 'POINT')
    for d in col.data: d.color = (*tone, 1.0)
    parts.append(o); return o

FRONT = -D / 2
PL = 0.06 * s                                                    # plinth
box(0, 0.01 * s, 0, Wd - 0.06 * s, D - 0.06 * s, PL, HANDLE, 0.006)
box(0, 0, PL, Wd, D, H - PL, CHAR, 0.03)                         # the cabinet body (rounded toy edges)
box(0, 0, H - 0.035 * s, Wd + 0.03 * s, D + 0.03 * s, 0.035 * s, CHAR_L, 0.012)   # top lip

# three drawers along the bottom
dz0, dh = PL + 0.045 * s, 0.15 * s
gap = 0.025 * s; dw = (Wd - 0.10 * s - 2 * gap) / 3
for i in range(3):
    x = -Wd / 2 + 0.05 * s + dw / 2 + i * (dw + gap)
    box(x, FRONT - 0.008 * s, dz0, dw, 0.03 * s, dh, YELLOW, 0.012)
    box(x, FRONT - 0.032 * s, dz0 + dh * 0.62, dw * 0.42, 0.022 * s, 0.022 * s, HANDLE, 0.008)   # little pull bar

# two tall doors with a thin dark gap between them
door_z0 = dz0 + dh + 0.06 * s; door_h = H - 0.10 * s - door_z0
mid_gap = 0.02 * s; door_w = (Wd - 0.10 * s - mid_gap) / 2
for side in (-1, 1):
    x = side * (mid_gap / 2 + door_w / 2)
    box(x, FRONT - 0.010 * s, door_z0, door_w, 0.035 * s, door_h, YELLOW, 0.018)
    box(x, FRONT - 0.030 * s, door_z0 + 0.06 * s, door_w - 0.10 * s, 0.006 * s, door_h - 0.12 * s, YELLOW_D, 0.004)  # pressed panel
    hx = side * (mid_gap / 2 + 0.06 * s)
    box(hx, FRONT - 0.050 * s, door_z0 + door_h * 0.42, 0.035 * s, 0.035 * s, 0.24 * s, HANDLE, 0.014)          # vertical handle

# one mesh, smooth shading on the rounded edges
bpy.ops.object.select_all(action='DESELECT')
for o in parts: o.select_set(True)
bpy.context.view_layer.objects.active = parts[0]; bpy.ops.object.join()
obj = bpy.context.active_object; obj.name = NAME
bpy.ops.object.shade_smooth_by_angle(angle=math.radians(35))
bb = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
mn = Vector((min(v.x for v in bb), min(v.y for v in bb), min(v.z for v in bb))); mx = Vector((max(v.x for v in bb), max(v.y for v in bb), max(v.z for v in bb)))
obj.location -= Vector(((mn.x + mx.x) / 2, (mn.y + mx.y) / 2, mn.z)); bpy.ops.object.transform_apply(location=True)

bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT')
bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.004)
bpy.ops.object.mode_set(mode='OBJECT')

mat = bpy.data.materials.new(NAME); mat.use_nodes = True; nt = mat.node_tree; N = nt.nodes; Lk = nt.links
bsdf = N["Principled BSDF"]; bsdf.inputs["Roughness"].default_value = 0.8
attr = N.new("ShaderNodeAttribute"); attr.attribute_name = "tone"; Lk.new(attr.outputs["Color"], bsdf.inputs["Base Color"])
obj.data.materials.clear(); obj.data.materials.append(mat)

sc = bpy.context.scene; sc.render.engine = 'CYCLES'; sc.cycles.device = 'CPU'; sc.cycles.samples = 16
RES = 1024
def bake(kind, img_name, **kw):
    img = bpy.data.images.new(img_name, RES, RES); tn = N.new("ShaderNodeTexImage"); tn.image = img; N.active = tn
    bpy.ops.object.select_all(action='DESELECT'); obj.select_set(True); bpy.context.view_layer.objects.active = obj
    bpy.ops.object.bake(type=kind, margin=6, **kw)
    N.remove(tn); return img
col = bake('DIFFUSE', 'col', pass_filter={'COLOR'})
ao = bake('AO', 'ao')
import numpy as np
C = np.empty(RES * RES * 4, np.float32); col.pixels.foreach_get(C); C = C.reshape(-1, 4)
A = np.empty(RES * RES * 4, np.float32); ao.pixels.foreach_get(A); A = A.reshape(-1, 4)
C[:, :3] = np.clip(C[:, :3] * (1.0 - 0.28 * (1.0 - A[:, :1])), 0, 1)
alb = bpy.data.images.new(NAME + "_albedo", RES, RES); alb.pixels.foreach_set(C.ravel())
alb.filepath_raw = os.path.join(OUT, NAME + "_albedo.png"); alb.file_format = 'PNG'; alb.save()
for n in list(N):
    if n.type not in ('BSDF_PRINCIPLED', 'OUTPUT_MATERIAL'): N.remove(n)
tex = N.new("ShaderNodeTexImage"); tex.image = alb; Lk.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
obj.data.color_attributes.remove(obj.data.color_attributes["tone"])

bpy.ops.object.select_all(action='DESELECT'); obj.select_set(True)
bpy.ops.export_scene.gltf(filepath=os.path.join(OUT, NAME + "_game.glb"), export_format='GLB', use_selection=True)
bpy.ops.export_scene.fbx(filepath=os.path.join(OUT, NAME + "_game.fbx"), use_selection=True, add_leaf_bones=False, bake_anim=False,
                         axis_forward='-Z', axis_up='Y', path_mode='COPY', embed_textures=True)
d = obj.dimensions
print("scripted: %s %.2f x %.2f x %.2f m, %d faces" % (NAME, d.x, d.y, d.z, len(obj.data.polygons)))

if PREVIEW:   # check renders on the CPU (Cycles, few samples) - no GPU use on the Dell
    sc.cycles.samples = 12; sc.render.resolution_x = sc.render.resolution_y = 384
    w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True; w.node_tree.nodes["Background"].inputs[0].default_value = (0.55, 0.57, 0.62, 1)
    sc.view_settings.view_transform = 'Standard'
    bpy.ops.object.light_add(type='SUN', rotation=(math.radians(50), 0, math.radians(30))); bpy.context.active_object.data.energy = 3.0
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam
    r = max(d) * 2.2; ctr = Vector((0, 0, d.z * 0.5))
    for i, (az, el) in enumerate(((0, 8), (40, 18), (90, 8), (180, 10))):
        a, e = math.radians(az), math.radians(el)
        cam.location = ctr + Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e))) * r
        cam.rotation_euler = (ctr - cam.location).to_track_quat('-Z', 'Y').to_euler()
        sc.render.filepath = os.path.join(OUT, "preview_%d.png" % i); bpy.ops.render.render(write_still=True)

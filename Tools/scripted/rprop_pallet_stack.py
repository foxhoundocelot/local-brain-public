# rprop_pallet_stack.py (Nov 20, Claude) - SCRIPTED prop (hard-surface track): a stack of wooden pallets, built from real
# boards and blocks instead of an image-to-3D shape (Pixal3D melted the gaps into a lumpy blob, twice).
# Pipeline conventions: front faces Blender -Y, bottom centre at (0,0,0), real size in metres, ONE material with
# <name>_albedo.png (warm cartoon wood, ambient occlusion baked in), saved as <name>_game.glb + <name>_game.fbx.
#   blender -b --factory-startup --python rprop_pallet_stack.py -- <out_dir> [height_m=0.9] [seed=7] [preview=1]
import bpy, bmesh, math, os, random, sys
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = os.path.abspath(argv[0] if argv else "out")
HEIGHT = float(argv[1]) if len(argv) > 1 else 0.9
SEED = int(argv[2]) if len(argv) > 2 else 7
PREVIEW = (argv[3] != "0") if len(argv) > 3 else True
NAME = "rprop_pallet_stack_v3"
os.makedirs(OUT, exist_ok=True)
rnd = random.Random(SEED)
bpy.ops.wm.read_factory_settings(use_empty=True)

# --- one EUR-style pallet: 1.2 x 0.8 m, 0.144 m tall (top deck, 3 stringer boards, 9 blocks, bottom deck)
L, W = 1.20, 0.80
TOP_T, STR_T, BLK_H, BOT_T = 0.022, 0.022, 0.078, 0.022
PAL_H = TOP_T + STR_T + BLK_H + BOT_T
TONES = [(0.72, 0.42, 0.18), (0.64, 0.36, 0.15), (0.78, 0.50, 0.24), (0.58, 0.32, 0.13), (0.70, 0.46, 0.22)]   # warm cartoon wood (linear)

parts = []
def box(cx, cy, z0, sx, sy, sz, tone, tilt=0.0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(cx, cy, z0 + sz / 2))
    o = bpy.context.active_object; o.scale = (sx, sy, sz)
    o.rotation_euler = (0, 0, tilt)
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    # tone per board, stored as a colour attribute (kept when everything is joined)
    me = o.data; col = me.color_attributes.new("tone", 'FLOAT_COLOR', 'POINT')
    for d in col.data: d.color = (*tone, 1.0)
    parts.append(o); return o

def pallet(z, ox, oy, rot):
    def place(x, y): c, s = math.cos(rot), math.sin(rot); return ox + x * c - y * s, oy + x * s + y * c
    t = lambda: tuple(max(0, min(1, v + rnd.uniform(-0.03, 0.03))) for v in rnd.choice(TONES))
    # bottom deck: 3 boards along the length
    for y in (-W / 2 + 0.05, 0.0, W / 2 - 0.05):
        x, yy = place(0, y); box(x, yy, z, L, 0.10, BOT_T, t(), rot)
    # 9 blocks
    for x in (-L / 2 + 0.07, 0.0, L / 2 - 0.07):
        for y in (-W / 2 + 0.05, 0.0, W / 2 - 0.05):
            px, py = place(x, y); box(px, py, z + BOT_T, 0.145, 0.10, BLK_H, t(), rot)
    # 3 stringer boards across the blocks
    for x in (-L / 2 + 0.07, 0.0, L / 2 - 0.07):
        px, py = place(x, 0); box(px, py, z + BOT_T + BLK_H, 0.145, W, STR_T, t(), rot)
    # top deck: 7 boards, gaps between them
    n = 7; bw = 0.10; gap = (W - n * bw) / (n - 1)
    for i in range(n):
        y = -W / 2 + bw / 2 + i * (bw + gap)
        px, py = place(0, y); box(px, py, z + BOT_T + BLK_H + STR_T, L, bw, TOP_T, t(), rot)

count = max(1, round(HEIGHT / PAL_H))
for k in range(count):
    # stacked by hand: each pallet a little off square, never tipped
    ox, oy, rot = (0, 0, 0) if k == 0 else (rnd.uniform(-0.025, 0.025), rnd.uniform(-0.02, 0.02), math.radians(rnd.uniform(-3, 3)))
    pallet(k * PAL_H, ox, oy, rot)

# one mesh, soft toy edges
bpy.ops.object.select_all(action='DESELECT')
for o in parts: o.select_set(True)
bpy.context.view_layer.objects.active = parts[0]; bpy.ops.object.join()
obj = bpy.context.active_object; obj.name = NAME
bev = obj.modifiers.new("bevel", 'BEVEL'); bev.width = 0.004; bev.segments = 2; bev.limit_method = 'ANGLE'
bpy.ops.object.modifier_apply(modifier=bev.name)
bpy.ops.object.shade_smooth_by_angle(angle=math.radians(35))
# stand it on the ground, bottom centre at 0,0,0 (bounding box)
bb = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
mn = Vector((min(v.x for v in bb), min(v.y for v in bb), min(v.z for v in bb))); mx = Vector((max(v.x for v in bb), max(v.y for v in bb), max(v.z for v in bb)))
obj.location -= Vector(((mn.x + mx.x) / 2, (mn.y + mx.y) / 2, mn.z)); bpy.ops.object.transform_apply(location=True)

# UVs
bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT')
bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.004)
bpy.ops.object.mode_set(mode='OBJECT')

# material: per-board tone x subtle grain (bake source), then the albedo image the game uses
mat = bpy.data.materials.new(NAME); mat.use_nodes = True; nt = mat.node_tree; N = nt.nodes; Lk = nt.links
bsdf = N["Principled BSDF"]; bsdf.inputs["Roughness"].default_value = 0.85
attr = N.new("ShaderNodeAttribute"); attr.attribute_name = "tone"
wave = N.new("ShaderNodeTexWave"); wave.wave_type = 'BANDS'; wave.bands_direction = 'X'
wave.inputs["Scale"].default_value = 9.0; wave.inputs["Distortion"].default_value = 6.0; wave.inputs["Detail"].default_value = 1.5
ramp = N.new("ShaderNodeValToRGB"); ramp.color_ramp.elements[0].color = (0.78, 0.74, 0.70, 1); ramp.color_ramp.elements[1].color = (1, 1, 1, 1)
mul = N.new("ShaderNodeMix"); mul.data_type = 'RGBA'; mul.blend_type = 'MULTIPLY'; mul.inputs["Factor"].default_value = 1.0
Lk.new(wave.outputs["Fac"], ramp.inputs["Fac"]); Lk.new(attr.outputs["Color"], mul.inputs[6]); Lk.new(ramp.outputs["Color"], mul.inputs[7])
Lk.new(mul.outputs[2], bsdf.inputs["Base Color"])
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
aof = 1.0 - 0.32 * (1.0 - A[:, :1])                       # subtle AO: keeps cartoon depth without going muddy
C[:, :3] = np.clip(C[:, :3] * aof, 0, 1)
alb = bpy.data.images.new(NAME + "_albedo", RES, RES); alb.pixels.foreach_set(C.ravel())
alb.filepath_raw = os.path.join(OUT, NAME + "_albedo.png"); alb.file_format = 'PNG'; alb.save()

# the game material: just the albedo image (what Unity's loader wires up anyway)
for n in list(N):
    if n.type not in ('BSDF_PRINCIPLED', 'OUTPUT_MATERIAL'): N.remove(n)
tex = N.new("ShaderNodeTexImage"); tex.image = alb; Lk.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
obj.data.color_attributes.remove(obj.data.color_attributes["tone"])

bpy.ops.object.select_all(action='DESELECT'); obj.select_set(True)
bpy.ops.export_scene.gltf(filepath=os.path.join(OUT, NAME + "_game.glb"), export_format='GLB', use_selection=True)
bpy.ops.export_scene.fbx(filepath=os.path.join(OUT, NAME + "_game.fbx"), use_selection=True, add_leaf_bones=False, bake_anim=False,
                         axis_forward='-Z', axis_up='Y', path_mode='COPY', embed_textures=True)
d = obj.dimensions
print("scripted: %s %d pallets, %.2f x %.2f x %.2f m, %d faces" % (NAME, count, d.x, d.y, d.z, len(obj.data.polygons)))

if PREVIEW:   # quick check renders (Eevee, 512 px): front, 3/4, side, top-3/4
    sc.render.engine = 'BLENDER_EEVEE'; sc.render.resolution_x = sc.render.resolution_y = 512
    w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True; w.node_tree.nodes["Background"].inputs[0].default_value = (0.35, 0.37, 0.42, 1)
    bpy.ops.object.light_add(type='SUN', rotation=(math.radians(50), 0, math.radians(30))); bpy.context.active_object.data.energy = 2.2
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam
    r = max(d) * 1.9; ctr = Vector((0, 0, d.z * 0.45))
    for i, (az, el) in enumerate(((0, 8), (40, 22), (90, 8), (215, 35))):
        a, e = math.radians(az), math.radians(el)
        cam.location = ctr + Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e))) * r
        cam.rotation_euler = (ctr - cam.location).to_track_quat('-Z', 'Y').to_euler()
        sc.render.filepath = os.path.join(OUT, "preview_%d.png" % i); bpy.ops.render.render(write_still=True)

# h3d_gamemesh.py - turns a cleaned Hunyuan model (from h3d_clean.py) into a game-ready 3D model:
# fewer faces (default 30,000) and coloured from the picture it was made from (vertex colours,
# which Unity, Godot and Blender all read - no texture files needed).
#
# Run with Blender (no window):
#   blender.exe -b --factory-startup --python h3d_gamemesh.py -- in.glb picture.png out.glb [faces]
#   picture = the white-background cut-out the model was made from (h3d_cut_*.png)
import os, sys, bpy
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from h3d_project import colours_for, known_front

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if len(argv) < 3:
    print("usage: blender -b --factory-startup --python h3d_gamemesh.py -- in.glb picture.png out.glb [faces]")
    sys.exit(1)
src, picture, dst = argv[0], argv[1], argv[2]
target = int(argv[3]) if len(argv) > 3 else 30000

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
if not meshes:
    print("h3d_gamemesh: no mesh in", src); sys.exit(1)
bpy.ops.object.select_all(action='DESELECT')
for o in meshes: o.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
if len(meshes) > 1: bpy.ops.object.join()
obj = bpy.context.view_layer.objects.active
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

before = len(obj.data.polygons)
if before > target:
    mod = obj.modifiers.new("decimate", 'DECIMATE')
    mod.ratio = target / before
    bpy.ops.object.modifier_apply(modifier=mod.name)
me = obj.data
print("h3d_gamemesh: faces %d -> %d" % (before, len(me.polygons)))

# one colour per vertex, from the picture (averaged over a small patch so it isn't noisy)
co = np.empty(len(me.vertices) * 3, np.float32); me.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
height = co[:, 2].max() - co[:, 2].min()
nrm = np.empty(len(me.vertices) * 3, np.float32); me.vertices.foreach_get("normal", nrm); nrm = nrm.reshape(-1, 3)
cols, report = colours_for(co, picture, cell=height / 200, normals=nrm, fixed=known_front(src))      # Nov 22: front from the engine, not the outline
print("h3d_gamemesh:", report)
for a in list(me.color_attributes): me.color_attributes.remove(a)
attr = me.color_attributes.new("Col", 'BYTE_COLOR', 'POINT')
attr.data.foreach_set("color_srgb", np.hstack([np.clip(cols, 0, 1), np.ones((len(cols), 1))]).astype(np.float32).ravel())
me.color_attributes.active_color = attr
for p in me.polygons: p.use_smooth = True

me.materials.clear()
mat = bpy.data.materials.new("gamemesh"); mat.use_nodes = True
nt = mat.node_tree; bsdf = nt.nodes.get("Principled BSDF")
if bsdf:
    ca = nt.nodes.new("ShaderNodeVertexColor"); ca.layer_name = "Col"
    nt.links.new(ca.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.85
me.materials.append(mat)

bpy.ops.object.select_all(action='DESELECT'); obj.select_set(True)
try:
    bpy.ops.export_scene.gltf(filepath=dst, export_format='GLB', use_selection=True, export_vertex_color='ACTIVE')
except TypeError:
    bpy.ops.export_scene.gltf(filepath=dst, export_format='GLB', use_selection=True)
print("h3d_gamemesh: saved", dst)

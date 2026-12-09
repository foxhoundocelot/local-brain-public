# Copied Dec 8 2026 from another chat's voxel tools (twin_sample.py) into the Voxel twin plug-in, unchanged below.
# twin_sample.py - Blender (no window): cut a painted buddy .glb into a coloured cube grid, N cubes tall.
#   blender -b --factory-startup --python twin_sample.py -- in.glb out.json N [front.png]
# Writes {"size":[w,h,d], "vox":[[x,y,z,r,g,b],...]}  (y up, z = 0 is the front)
import bpy, bmesh, sys, json, math
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.interpolate import poly_3d_calc

src, dst, N = sys.argv[sys.argv.index('--') + 1:][:3]; N = int(N)
extra = sys.argv[sys.argv.index('--') + 4:]; texfile = extra[1] if len(extra) > 1 else None
bpy.ops.wm.read_factory_settings(use_empty=True)
if src.lower().endswith('.fbx'):
    try: bpy.ops.import_scene.fbx(filepath=src)
    except Exception: bpy.ops.wm.fbx_import(filepath=src)
else: bpy.ops.import_scene.gltf(filepath=src)
meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
if texfile:   # library .fbx files keep their paint in a picture beside them
    mat = bpy.data.materials.new('paint'); mat.use_nodes = True; nt = mat.node_tree
    tex = nt.nodes.new('ShaderNodeTexImage'); tex.image = bpy.data.images.load(texfile)
    nt.links.new(tex.outputs['Color'], [n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'][0].inputs['Base Color'])
    for o in meshes:
        o.data.materials.clear(); o.data.materials.append(mat)
tris = []; uvs = []; imgs = []; cache = {}; drop = []
def pixels(mat):
    if mat is None or not mat.use_nodes: return None
    for n in mat.node_tree.nodes:
        if n.type == 'BSDF_PRINCIPLED':
            l = n.inputs['Base Color'].links
            if l and l[0].from_node.type == 'TEX_IMAGE' and l[0].from_node.image:
                im = l[0].from_node.image
                if im.name not in cache:
                    cache[im.name] = np.array(im.pixels[:], dtype=np.float32).reshape(im.size[1], im.size[0], im.channels)
                return cache[im.name]
            c = n.inputs['Base Color'].default_value; return (c[0], c[1], c[2])
    return None
def painted(o): return any(not isinstance(pixels(s.material), (tuple, type(None))) for s in o.material_slots)
if any(painted(o) for o in meshes):
    drop = [o for o in meshes if not painted(o)]; meshes = [o for o in meshes if painted(o)]
for o in drop: bpy.data.objects.remove(o)
for o in meshes:
    me = o.data; bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.triangulate(bm, faces=bm.faces)
    uvl = bm.loops.layers.uv.active; M = o.matrix_world
    for f in bm.faces:
        tris.append([M @ l.vert.co for l in f.loops])
        uvs.append([tuple(l[uvl].uv) if uvl else (0, 0) for l in f.loops])
        imgs.append(pixels(o.material_slots[f.material_index].material if o.material_slots else None))
    bm.free()
verts = [v for t in tris for v in t]
bvh = BVHTree.FromPolygons(verts, [(3 * i, 3 * i + 1, 3 * i + 2) for i in range(len(tris))])
mn = Vector((min(v.x for v in verts), min(v.y for v in verts), min(v.z for v in verts)))
mx = Vector((max(v.x for v in verts), max(v.y for v in verts), max(v.z for v in verts)))
p = (mx.z - mn.z) / N
W, D = math.ceil((mx.x - mn.x) / p), math.ceil((mx.y - mn.y) / p)
def srgb(c): return [int(255 * (12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055)) for v in c]
out = []
for ix in range(W):
    for iy in range(D):
        for iz in range(N):
            c = Vector((mn.x + (ix + .5) * p, mn.y + (iy + .5) * p, mn.z + (iz + .5) * p))
            loc, nor, idx, dist = bvh.find_nearest(c)
            if loc is None: continue
            inside = (c - loc).dot(nor) < 0
            if not (dist < p * 0.55 or (inside and dist < p * 6)): continue
            im = imgs[idx]
            if im is None: col = (0.5, 0.5, 0.5)
            elif isinstance(im, tuple): col = [v / 255 for v in srgb(im)]
            else:
                w = poly_3d_calc(tris[idx], loc); u = sum(w[k] * uvs[idx][k][0] for k in range(3)); v = sum(w[k] * uvs[idx][k][1] for k in range(3))
                col = im[int((v % 1) * (im.shape[0] - 1)), int((u % 1) * (im.shape[1] - 1))][:3]
            out.append([ix, iz, iy] + [int(255 * max(0, min(1, v))) for v in col])
json.dump({'size': [W, N, D], 'vox': out, 'height_units': mx.z - mn.z}, open(dst, 'w'))
print('twin_sample:', src, 'grid', W, N, D, 'cubes', len(out), 'tris', len(tris))
if extra:  # a plain front picture of the smooth original, for the before/after sheet
    sc = bpy.context.scene; sc.render.engine = 'BLENDER_WORKBENCH'; sc.display.shading.color_type = 'TEXTURE'; sc.display.shading.light = 'FLAT'
    sc.render.resolution_x = sc.render.resolution_y = 400; sc.render.film_transparent = True
    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); sc.collection.objects.link(cam); sc.camera = cam
    ctr = (mn + mx) / 2; span = max(mx.x - mn.x, mx.z - mn.z, mx.y - mn.y) * 1.25
    cam.data.type = 'ORTHO'; cam.data.ortho_scale = span
    cam.location = ctr + Vector((span * 0.9, -span * 2, span * 0.9));
    d = ctr - cam.location; cam.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = extra[0]; bpy.ops.render.render(write_still=True)

# h3d_mvmaps.py (Nov 20, Claude) - step 1 of MV painting: the 6 position + normal maps MV-Adapter (ig2mv) is conditioned on,
# rendered with Blender exactly the way MV-Adapter's own nvdiffrast code does it (scripts/inference_ig2mv_sdxl.py):
#   the model centred on its box and scaled so its largest coordinate is 0.5; 6 orthographic cameras, distance 1.8,
#   view box +-0.55; elevations 0,0,0,0,+89.99,-89.99; azimuths -90,0,90,180,90,90 (Z up: view 0 looks at the FRONT from -Y,
#   which is the pipeline's forward); position encoded pos+0.5, normal n/2+0.5, background 0.5 in both.
# Blender's world axes ARE MV-Adapter's "std" axes (x, y, z-up), so no axis swaps.
#   blender -b --factory-startup --python h3d_mvmaps.py -- model.glb out_dir [res=768]
# Writes out_dir/control.npy (6, res, res, 6 float16: xyz pos, xyz normal), out_dir/norm.json (centre, scale) and
# out_dir/pos_<i>.png / nrm_<i>.png for checking.
import bpy, json, math, os, sys
import numpy as np
from mathutils import Matrix, Vector

ELEV = [0, 0, 0, 0, 89.99, -89.99]; AZIM = [x - 90 for x in [0, 90, 180, 270, 180, 180]]; DIST = 1.8; HALF = 0.55


def cams():
    """c2w (Blender camera matrix: columns right, up, -lookat, position) for the 6 views, as MV-Adapter's get_c2w"""
    m = []
    for el, az in zip(ELEV, AZIM):
        e, a = math.radians(el), math.radians(az)
        p = Vector((DIST * math.cos(e) * math.cos(a), DIST * math.cos(e) * math.sin(a), DIST * math.sin(e)))
        look = (-p).normalized(); right = look.cross(Vector((0, 0, 1))).normalized(); up = right.cross(look).normalized()
        m.append(Matrix(((right.x, up.x, -look.x, p.x), (right.y, up.y, -look.y, p.y), (right.z, up.z, -look.z, p.z), (0, 0, 0, 1))))
    return m


def load(path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=path)
    obs = [o for o in bpy.context.scene.objects if o.type == 'MESH']
    bpy.ops.object.select_all(action='DESELECT')
    for o in obs: o.select_set(True)
    bpy.context.view_layer.objects.active = obs[0]
    if len(obs) > 1: bpy.ops.object.join()
    o = bpy.context.active_object
    bpy.ops.object.parent_clear(type='CLEAR_KEEP_TRANSFORM'); bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    for x in [x for x in bpy.context.scene.objects if x is not o]: bpy.data.objects.remove(x, do_unlink=True)
    return o


def normalise(o):
    v = np.empty(len(o.data.vertices) * 3); o.data.vertices.foreach_get('co', v); v = v.reshape(-1, 3)
    c = (v.min(0) + v.max(0)) / 2; s = 0.5 / float(np.abs(v - c).max())
    o.data.transform(Matrix.Translation(Vector(-c))); o.data.transform(Matrix.Scale(s, 4))
    return c.tolist(), s


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    src, out = os.path.abspath(argv[0]), os.path.abspath(argv[1]); res = int(argv[2]) if len(argv) > 2 else 768
    os.makedirs(out, exist_ok=True)
    obj = load(src); centre, scale = normalise(obj)
    sc = bpy.context.scene; sc.render.engine = 'CYCLES'; sc.cycles.device = 'CPU'; sc.cycles.samples = 1
    sc.cycles.use_denoising = False; sc.render.filter_size = 0.01; sc.render.film_transparent = True
    sc.render.resolution_x = sc.render.resolution_y = res; sc.render.resolution_percentage = 100
    sc.view_settings.view_transform = 'Standard'
    sc.render.image_settings.file_format = 'OPEN_EXR'; sc.render.image_settings.color_depth = '32'
    mat = bpy.data.materials.new('lb_mv'); mat.use_nodes = True; N = mat.node_tree.nodes; L = mat.node_tree.links
    for n in list(N): N.remove(n)
    geo = N.new('ShaderNodeNewGeometry'); em = N.new('ShaderNodeEmission'); outn = N.new('ShaderNodeOutputMaterial')
    L.new(em.outputs[0], outn.inputs['Surface'])
    obj.data.materials.clear(); obj.data.materials.append(mat)
    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); sc.collection.objects.link(cam); sc.camera = cam
    cam.data.type = 'ORTHO'; cam.data.ortho_scale = 2 * HALF; cam.data.clip_start = 0.1; cam.data.clip_end = 100
    ctl = np.zeros((6, res, res, 6), np.float32)
    for i, m in enumerate(cams()):
        cam.matrix_world = m
        for k, sock in ((0, 'Position'), (1, 'Normal')):
            for l in list(em.inputs['Color'].links): L.remove(l)
            L.new(geo.outputs[sock], em.inputs['Color'])
            f = os.path.join(out, '_tmp.exr'); sc.render.filepath = f; bpy.ops.render.render(write_still=True)
            img = bpy.data.images.load(f); px = np.empty(res * res * 4, np.float32); img.pixels.foreach_get(px)
            bpy.data.images.remove(img); px = px.reshape(res, res, 4)[::-1]          # Blender rows are bottom-up
            a = px[..., 3:4] > 0.5
            enc = np.where(a, np.clip(px[..., :3] + 0.5 if k == 0 else px[..., :3] / 2 + 0.5, 0, 1), 0.5)
            ctl[i, ..., 3 * k:3 * k + 3] = enc
    os.remove(os.path.join(out, '_tmp.exr'))
    np.save(os.path.join(out, 'control.npy'), ctl.astype(np.float16))
    json.dump({'centre': centre, 'scale': scale, 'res': res, 'elev': ELEV, 'azim': AZIM, 'dist': DIST, 'half': HALF},
              open(os.path.join(out, 'norm.json'), 'w'))
    try:
        from PIL import Image
        for i in range(6):
            Image.fromarray((ctl[i, ..., :3] * 255).astype(np.uint8)).save(os.path.join(out, 'pos_%d.png' % i))
            Image.fromarray((ctl[i, ..., 3:] * 255).astype(np.uint8)).save(os.path.join(out, 'nrm_%d.png' % i))
    except ImportError: pass
    print('h3d_mvmaps: 6 views at %d px, centre %s scale %.4f' % (res, [round(x, 3) for x in centre], scale))

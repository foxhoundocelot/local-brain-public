# mesh-lod.py - Blender headless LOD maker for the Glia plugin runner mesh-lod.ps1 (glia-transcode, Dec 8).
#   blender -b --factory-startup --python-exit-code 2 --python mesh-lod.py -- <model .glb/.fbx/.obj> <out folder> <ratios e.g. 0.5,0.25,0.1>
# For each ratio: a clean scene, the model imported, a Decimate (collapse) modifier on every mesh, saved as <name>_LOD<n>_<pct>.glb
# with the modifiers applied. LOD0 = the full model as .glb. lods.json lists the triangles of each. Exit 2 on any error.
import bpy, json, os, sys


def args():
    a = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    if len(a) < 3: raise SystemExit('usage: -- <model> <out folder> <ratios>')
    src, out = os.path.abspath(a[0]), os.path.abspath(a[1])
    ratios = []
    for r in a[2].split(','):
        v = float(r)
        if not 0.0 < v < 1.0: raise SystemExit('a ratio must be between 0 and 1: %s' % r)
        ratios.append(v)
    return src, out, ratios[:6]


def clean():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def load(src):
    ext = os.path.splitext(src)[1].lower()
    if ext in ('.glb', '.gltf'): bpy.ops.import_scene.gltf(filepath=src)
    elif ext == '.fbx': bpy.ops.import_scene.fbx(filepath=src)
    elif ext == '.obj':
        if hasattr(bpy.ops.wm, 'obj_import'): bpy.ops.wm.obj_import(filepath=src)
        else: bpy.ops.import_scene.obj(filepath=src)
    else: raise SystemExit('not a model this can read: %s' % ext)
    meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
    if not meshes: raise SystemExit('no meshes in %s' % os.path.basename(src))
    return meshes


def tris(meshes):
    dg = bpy.context.evaluated_depsgraph_get()
    n = 0
    for o in meshes:
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        try:
            me.calc_loop_triangles(); n += len(me.loop_triangles)
        finally: ev.to_mesh_clear()
    return n


def save(path):
    bpy.ops.export_scene.gltf(filepath=path, export_format='GLB', export_apply=True)


def main():
    src, out, ratios = args()
    os.makedirs(out, exist_ok=True)
    name = ''.join(c if c.isalnum() or c in '_-' else '_' for c in os.path.splitext(os.path.basename(src))[0])[:60] or 'model'
    report = {'model': os.path.basename(src), 'lods': []}
    clean(); meshes = load(src)
    full = tris(meshes)
    p = os.path.join(out, '%s_LOD0.glb' % name); save(p)
    report['lods'].append({'file': os.path.basename(p), 'ratio': 1.0, 'triangles': full})
    print('LOD: LOD0 %d triangles' % full)
    for i, r in enumerate(ratios, 1):
        clean(); meshes = load(src)
        for o in meshes:
            m = o.modifiers.new('LOD', 'DECIMATE'); m.decimate_type = 'COLLAPSE'; m.ratio = r
        n = tris(meshes)
        p = os.path.join(out, '%s_LOD%d_%d.glb' % (name, i, round(r * 100))); save(p)
        report['lods'].append({'file': os.path.basename(p), 'ratio': r, 'triangles': n})
        print('LOD: LOD%d (%d %%) %d triangles' % (i, round(r * 100), n))
    with open(os.path.join(out, 'lods.json'), 'w', encoding='utf-8') as f: json.dump(report, f, indent=1)


try:
    main()
except SystemExit as e:
    if e.code not in (None, 0): print('LOD ERROR: %s' % e.code); sys.exit(2)
except Exception as e:
    print('LOD ERROR: %s' % e); sys.exit(2)

# b_uv_overlap.py - Blender side of t_paint_fixes.py (Nov 27). Runs h3d_mvbake.py's own _uv_overlap() (copied out of the file
# with ast, so the test measures the real code) on a made cube and on real asset .glb files given after "--".
#   blender -b --factory-startup --python b_uv_overlap.py -- <mvpaint dir> <out.json> [file.glb ...]
import ast, bpy, json, math, os, sys
import numpy as np
argv = sys.argv[sys.argv.index('--') + 1:]
mvdir, out, files = argv[0], argv[1], argv[2:]
sys.path.insert(0, mvdir)
src = open(os.path.join(mvdir, 'h3d_mvbake.py'), encoding='utf-8').read()
fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == '_uv_overlap')
code = ast.get_source_segment(src, fn)
G = {'np': np}
exec(code, G)
res = {}

def measure(o):
    G['me'] = o.data
    return G['_uv_overlap']()

def smart(o):
    bpy.ops.object.select_all(action='DESELECT'); o.select_set(True); bpy.context.view_layer.objects.active = o
    for u in list(o.data.uv_layers): o.data.uv_layers.remove(u)
    bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.004); bpy.ops.object.mode_set(mode='OBJECT')

# made cube: every face on the same full square = stacked UVs
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add(); c = bpy.context.active_object
for u in list(c.data.uv_layers): c.data.uv_layers.remove(u)
uv = c.data.uv_layers.new(); c.data.uv_layers.active = uv
for poly in c.data.polygons:
    for k, li in enumerate(poly.loop_indices): uv.data[li].uv = [(0, 0), (1, 0), (1, 1), (0, 1)][k % 4]
res['cube_stacked'] = measure(c)
smart(c); res['cube_smart'] = measure(c)

from h3d_mvmaps import load
for f in files:
    try:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        o = load(f); res[f] = measure(o) if o.data.uv_layers else None
    except Exception as e:
        res[f] = 'error: %s' % e
json.dump(res, open(out, 'w'), indent=1)
print('B_UV_DONE', len(res))

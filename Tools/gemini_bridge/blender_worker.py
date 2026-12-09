# blender_worker.py - runs INSIDE a headless Blender (no window, CPU only) for the Blender bridge (blender_bridge.py).
#   blender -b --factory-startup --python blender_worker.py -- --port 8199 --work <folder> --assets <Assets folder>
# Listens on 127.0.0.1 only. One JSON request per line, one JSON answer per line. Only the fixed commands below exist:
# there is no "run this code" command, and every name or number from outside is checked or clamped here.
# Files: reads asset .glb files (import makes a copy in the scene, the file is never changed); writes only inside --work.
import json, math, os, re, socket, sys, time

import bpy
import bmesh
from mathutils import Vector

NAME_RE = re.compile(r'^[A-Za-z0-9 _.-]{1,60}$')
FILE_RE = re.compile(r'^[A-Za-z0-9_-]{1,60}$')
PRIMS = ('cube', 'sphere', 'cylinder', 'cone', 'torus', 'plane', 'monkey')
MAX_FACES = 600_000
VIEWS = {'front': (0, -1, 0.25), 'back': (0, 1, 0.25), 'left': (-1, 0, 0.25), 'right': (1, 0, 0.25),
         'top': (0, -0.01, 1), 'three_quarter': (0.8, -1, 0.6)}


def arg(name, default=None):
    a = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:]
    return a[a.index(name) + 1] if name in a and a.index(name) + 1 < len(a) else default


WORK = os.path.abspath(arg('--work', os.path.join(os.getcwd(), 'gemini-blender')))
ASSETS = os.path.abspath(arg('--assets', os.path.join(os.getcwd(), 'Assets')))
for d in ('', 'renders', 'out'): os.makedirs(os.path.join(WORK, d), exist_ok=True)


class Bad(Exception): pass


def num(v, lo, hi, default):
    try: v = float(v)
    except (TypeError, ValueError): return default
    if v != v: return default
    return max(lo, min(hi, v))


def vec3(v, lo=-1000, hi=1000):
    if v is None: return None
    if not isinstance(v, (list, tuple)) or len(v) != 3: raise Bad('give three numbers [x, y, z]')
    return [num(x, lo, hi, 0.0) for x in v]


def color(c):
    c = str(c or '').strip().lstrip('#')
    if not re.match(r'^[0-9a-fA-F]{6}$', c): raise Bad('colour must be a hex like #c83c3c')
    return [int(c[i:i + 2], 16) / 255.0 for i in (0, 2, 4)] + [1.0]


def obj(name):
    if not isinstance(name, str) or not NAME_RE.match(name): raise Bad('bad object name')
    o = bpy.data.objects.get(name)
    if o is None: raise Bad('no object called %s (use bl_scene to see the names)' % name)
    return o


def mesh(name):
    o = obj(name)
    if o.type != 'MESH': raise Bad('%s is not a mesh' % name)
    return o


def faces_total():
    return sum(len(o.data.polygons) for o in bpy.data.objects if o.type == 'MESH')


def describe(o):
    d = {'name': o.name, 'type': o.type, 'location': [round(x, 3) for x in o.location],
         'rotation_deg': [round(math.degrees(x), 1) for x in o.rotation_euler], 'scale': [round(x, 3) for x in o.scale],
         'size_m': [round(x, 3) for x in o.dimensions]}
    if o.type == 'MESH':
        d.update(verts=len(o.data.vertices), faces=len(o.data.polygons), modifiers=[m.type.lower() for m in o.modifiers])
        m = o.active_material
        if m: d['material'] = m.name
    return d


def material_for(o):
    m = o.active_material
    if m is None or m.users > 1:
        m = (m.copy() if m else bpy.data.materials.new(o.name + '_mat'))
        if o.data.materials: o.data.materials[0] = m
        else: o.data.materials.append(m)
    if bpy.app.version < (5, 0, 0) and not m.use_nodes: m.use_nodes = True
    bsdf = next((n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if bsdf is None: bsdf = m.node_tree.nodes.new('ShaderNodeBsdfPrincipled')
    return m, bsdf


# ----------------------------------------------------------------------------- commands
def c_scene(p):
    obs = [describe(o) for o in bpy.data.objects if o.type in ('MESH', 'EMPTY', 'CURVE')][:300]
    return {'objects': obs, 'count': len(obs), 'faces_total': faces_total(), 'file': bpy.data.filepath and os.path.basename(bpy.data.filepath)}


def c_new(p):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    return {'message': 'Empty scene.'}


def c_import_asset(p):
    name = str(p.get('asset') or '')
    if not FILE_RE.match(name): raise Bad('asset name: letters, numbers, _ and - only (e.g. sticky_icky)')
    hits = []
    if os.path.isdir(ASSETS):
        for s in os.listdir(ASSETS):
            d = os.path.join(ASSETS, s, name)
            if os.path.isdir(d): hits += [os.path.join(d, f) for f in os.listdir(d) if f.lower().endswith('.glb')]
    hits = [h for h in hits if '_voxels' not in h.lower()]
    if not hits: raise Bad('no .glb for asset %s under Assets' % name)
    pref = ('_textured', '_game', '_rigged', '')
    hits.sort(key=lambda h: next(i for i, s in enumerate(pref) if s in os.path.basename(h).lower()))
    if os.path.getsize(hits[0]) > 300 * 1024 * 1024: raise Bad('that file is too big')
    before = set(bpy.data.objects.keys())
    bpy.ops.import_scene.gltf(filepath=hits[0])
    new = [n for n in bpy.data.objects.keys() if n not in before]
    if faces_total() > MAX_FACES * 2: raise Bad('imported, but the scene is now very heavy')
    return {'imported': os.path.basename(hits[0]), 'objects': new}


def c_add(p):
    kind = str(p.get('shape') or 'cube').lower()
    if kind not in PRIMS: raise Bad('shape is one of %s' % ', '.join(PRIMS))
    if len(bpy.data.objects) >= 500: raise Bad('500 objects is the limit')
    if p.get('name') and not NAME_RE.match(str(p['name'])): raise Bad('bad name')
    if p.get('color'): color(p['color'])
    loc = vec3(p.get('location')) or [0, 0, 0]
    size = num(p.get('size'), 0.01, 100, 1.0)
    add = {'cube': bpy.ops.mesh.primitive_cube_add, 'sphere': bpy.ops.mesh.primitive_uv_sphere_add,
           'cylinder': bpy.ops.mesh.primitive_cylinder_add, 'cone': bpy.ops.mesh.primitive_cone_add,
           'torus': bpy.ops.mesh.primitive_torus_add, 'plane': bpy.ops.mesh.primitive_plane_add,
           'monkey': bpy.ops.mesh.primitive_monkey_add}[kind]
    if kind == 'torus': add(location=loc, major_radius=size / 2, minor_radius=size / 8)
    elif kind in ('cube', 'plane', 'monkey'): add(location=loc, size=size)
    elif kind == 'cone': add(location=loc, radius1=size / 2, depth=size)
    elif kind == 'cylinder': add(location=loc, radius=size / 2, depth=size)
    else: add(location=loc, radius=size / 2)
    o = bpy.context.active_object
    if p.get('name'):
        if not NAME_RE.match(str(p['name'])): raise Bad('bad name')
        o.name = str(p['name'])
    if p.get('color'):
        m, b = material_for(o); b.inputs['Base Color'].default_value = color(p['color'])
    return describe(o)


def c_edit(p):
    o = obj(p.get('object'))
    if p.get('delete'):
        n = o.name; bpy.data.objects.remove(o, do_unlink=True); return {'deleted': n}
    if p.get('duplicate'):
        c = o.copy()
        if o.data: c.data = o.data.copy()
        bpy.context.scene.collection.objects.link(c); o = c
    if p.get('location') is not None: o.location = vec3(p['location'])
    if p.get('rotation_deg') is not None: o.rotation_euler = [math.radians(x) for x in vec3(p['rotation_deg'], -3600, 3600)]
    if p.get('scale') is not None: o.scale = vec3(p['scale'], 0.001, 1000)
    if p.get('rename'):
        if not NAME_RE.match(str(p['rename'])): raise Bad('bad new name')
        o.name = str(p['rename'])
    if o.type == 'MESH':
        if p.get('color') or p.get('roughness') is not None or p.get('metallic') is not None:
            m, b = material_for(o)
            if p.get('color'): b.inputs['Base Color'].default_value = color(p['color'])
            if p.get('roughness') is not None: b.inputs['Roughness'].default_value = num(p['roughness'], 0, 1, 0.5)
            if p.get('metallic') is not None: b.inputs['Metallic'].default_value = num(p['metallic'], 0, 1, 0)
        if p.get('smooth') is not None:
            for f in o.data.polygons: f.use_smooth = bool(p['smooth'])
    return describe(o)


def c_modifier(p):
    o = mesh(p.get('object')); kind = str(p.get('kind') or '')
    f0 = len(o.data.polygons)
    if kind == 'decimate':
        m = o.modifiers.new('decimate', 'DECIMATE'); m.ratio = num(p.get('amount'), 0.01, 1, 0.5)
    elif kind == 'subdivision':
        lv = int(num(p.get('amount'), 1, 3, 1))
        if f0 * 4 ** lv > MAX_FACES: raise Bad('that would make about %d faces; the limit is %d' % (f0 * 4 ** lv, MAX_FACES))
        m = o.modifiers.new('subdivision', 'SUBSURF'); m.levels = m.render_levels = lv
    elif kind == 'remesh':
        vs = num(p.get('amount'), 0.002, 10, 0.05); d = o.dimensions
        est = 2 * (d.x * d.y + d.y * d.z + d.x * d.z) / (vs * vs)
        if est > MAX_FACES: raise Bad('voxel size too small for this object (about %d faces); try %.3f or bigger' % (est, vs * math.sqrt(est / MAX_FACES)))
        m = o.modifiers.new('remesh', 'REMESH'); m.mode = 'VOXEL'; m.voxel_size = vs
    elif kind == 'bevel':
        m = o.modifiers.new('bevel', 'BEVEL'); m.width = num(p.get('amount'), 0.0005, 1, 0.02); m.segments = int(num(p.get('segments'), 1, 6, 2))
    elif kind == 'smooth':
        m = o.modifiers.new('smooth', 'SMOOTH'); m.factor = num(p.get('amount'), 0, 2, 0.5); m.iterations = int(num(p.get('segments'), 1, 30, 5))
    elif kind == 'weld':
        m = o.modifiers.new('weld', 'WELD'); m.merge_threshold = num(p.get('amount'), 0, 0.5, 0.001)
    elif kind == 'mirror':
        m = o.modifiers.new('mirror', 'MIRROR'); ax = str(p.get('axis') or 'x').lower(); m.use_axis = [ax == 'x', ax == 'y', ax == 'z']
    elif kind == 'solidify':
        m = o.modifiers.new('solidify', 'SOLIDIFY'); m.thickness = num(p.get('amount'), 0.0005, 1, 0.02)
    elif kind == 'triangulate':
        m = o.modifiers.new('triangulate', 'TRIANGULATE')
    else: raise Bad('kind is one of decimate, subdivision, remesh, bevel, smooth, weld, mirror, solidify, triangulate')
    if p.get('apply', True):
        dg = bpy.context.evaluated_depsgraph_get()
        me = bpy.data.meshes.new_from_object(o.evaluated_get(dg))
        o.modifiers.remove(m); old = o.data; o.data = me
        if old.users == 0: bpy.data.meshes.remove(old)
    return dict(describe(o), faces_before=f0)


def c_cleanup(p):
    o = mesh(p.get('object')); bm = bmesh.new(); bm.from_mesh(o.data)
    v0, f0 = len(bm.verts), len(bm.faces); done = []
    md = p.get('merge_distance')
    if md is not None:
        r = bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=num(md, 0, 0.5, 0.0001)); done.append('merged close points')
    if p.get('delete_loose'):
        loose = [v for v in bm.verts if not v.link_edges]; bmesh.ops.delete(bm, geom=loose, context='VERTS'); done.append('%d loose points' % len(loose))
    if p.get('fill_holes'):
        r = bmesh.ops.holes_fill(bm, edges=bm.edges, sides=int(num(p['fill_holes'], 3, 64, 8))); done.append('filled %d holes' % len(r.get('faces', [])))
    if p.get('dissolve_angle_deg') is not None:
        bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(num(p['dissolve_angle_deg'], 0.1, 30, 5)), verts=bm.verts, edges=bm.edges); done.append('flat areas simplified')
    if p.get('recalc_normals', True):
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces); done.append('normals pointed outward')
    bm.to_mesh(o.data); o.data.update(); bm.free()
    return dict(describe(o), verts_before=v0, faces_before=f0, done=done)


def _bounds(obs):
    pts = [o.matrix_world @ Vector(c) for o in obs for c in o.bound_box]
    if not pts: return Vector((0, 0, 0)), 1.0
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return (lo + hi) / 2, max((hi - lo).length, 0.01)


def c_render(p):
    view = str(p.get('view') or 'three_quarter')
    if view not in VIEWS: raise Bad('view is one of %s' % ', '.join(VIEWS))
    want = p.get('object')
    obs = [obj(want)] if want else [o for o in bpy.data.objects if o.type == 'MESH' and not o.hide_render]
    if not obs: raise Bad('nothing to render')
    size = int(num(p.get('size'), 128, 768, 512)); samples = int(num(p.get('samples'), 1, 32, 12))
    sc = bpy.context.scene; center, rad = _bounds(obs)
    tmp = []
    cam_d = bpy.data.cameras.new('_lb_cam'); cam = bpy.data.objects.new('_lb_cam', cam_d); sc.collection.objects.link(cam); tmp.append(cam)
    d = Vector(VIEWS[view]).normalized(); cam.location = center + d * rad * 1.3
    cam.rotation_euler = (center - cam.location).to_track_quat('-Z', 'Y').to_euler(); cam_d.lens = 50; cam_d.clip_end = rad * 20
    for i, (off, e) in enumerate((((1, -1, 1.5), 3.0), ((-1.2, -0.5, 0.8), 1.2), ((0, 1.5, 1.2), 1.5))):
        ld = bpy.data.lights.new('_lb_light%d' % i, 'SUN'); ld.energy = e
        lo = bpy.data.objects.new('_lb_light%d' % i, ld); sc.collection.objects.link(lo); tmp.append(lo)
        lo.rotation_euler = (-Vector(off)).to_track_quat('-Z', 'Y').to_euler()
    if sc.world is None: sc.world = bpy.data.worlds.new('_lb_world')
    sc.world.use_nodes = True
    bg = sc.world.node_tree.nodes.get('Background')
    if bg: bg.inputs[0].default_value = (0.42, 0.44, 0.48, 1); bg.inputs[1].default_value = 0.6
    sc.camera = cam; sc.render.engine = 'CYCLES'; sc.cycles.device = 'CPU'; sc.cycles.samples = samples
    try: sc.cycles.use_denoising = True
    except Exception: pass
    sc.render.resolution_x = sc.render.resolution_y = size; sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = 'JPEG'; sc.render.image_settings.quality = 85
    out = os.path.join(WORK, 'renders', 'render_%s_%s.jpg' % (time.strftime('%Y%m%d-%H%M%S'), view))
    sc.render.filepath = out
    t0 = time.time()
    try: bpy.ops.render.render(write_still=True)
    finally:
        for o in tmp:
            data, kind = o.data, o.type; bpy.data.objects.remove(o, do_unlink=True)
            if data and data.users == 0: (bpy.data.cameras if kind == 'CAMERA' else bpy.data.lights).remove(data)
    return {'image': out, 'view': view, 'size': size, 'seconds': round(time.time() - t0, 1)}


def c_save(p):
    n = str(p.get('name') or '')
    if not FILE_RE.match(n): raise Bad('file name: letters, numbers, _ and - only')
    b = os.path.join(WORK, n + '.blend'); g = os.path.join(WORK, 'out', n + '.glb')
    bpy.ops.wm.save_as_mainfile(filepath=b, copy=True)
    if p.get('glb', True): bpy.ops.export_scene.gltf(filepath=g, export_format='GLB')
    return {'blend': b, 'glb': g if p.get('glb', True) else None}


def c_open(p):
    n = str(p.get('name') or '')
    if not FILE_RE.match(n): raise Bad('file name: letters, numbers, _ and - only')
    f = os.path.join(WORK, n + '.blend')
    if not os.path.isfile(f): raise Bad('no saved scene called %s' % n)
    bpy.ops.wm.open_mainfile(filepath=f, load_ui=False, use_scripts=False)
    return c_scene({})


CMDS = {'scene': c_scene, 'new': c_new, 'import_asset': c_import_asset, 'add': c_add, 'edit': c_edit, 'modifier': c_modifier,
        'cleanup': c_cleanup, 'render': c_render, 'save': c_save, 'open': c_open, 'ping': lambda p: {'ok': True}}


def handle(line):
    try:
        req = json.loads(line)
        fn = CMDS.get(str(req.get('cmd')))
        if fn is None: return {'error': 'unknown command'}
        return {'ok': True, 'result': fn(req.get('params') or {})}
    except Bad as e: return {'error': str(e)}
    except Exception as e: return {'error': 'Blender said: %s' % (str(e).splitlines() or ['?'])[0][:300]}


def main():
    port = int(arg('--port', '8199'))
    s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(('127.0.0.1', port)); s.listen(1)
    print('blender worker ready on 127.0.0.1:%d, work folder %s' % (port, WORK), flush=True)
    while True:
        c, _ = s.accept()
        try:
            with c:
                c.settimeout(600)
                f = c.makefile('rwb')
                for line in f:
                    if len(line) > 200000: f.write(b'{"error": "request too big"}\n'); f.flush(); continue
                    if line.strip() == b'quit': return
                    f.write((json.dumps(handle(line.decode('utf-8', 'replace'))) + '\n').encode()); f.flush()
        except OSError:
            continue   # the caller hung up; wait for the next one


if __name__ == '__main__':
    main()

# h3d_clean.py - cleans up a Hunyuan 3D model so it's ready to voxelize.
#   - keeps the main piece plus any big secondary pieces (e.g. a canopy that floats off a trunk)
#   - throws away specks and the flat "floor plate" Hunyuan sometimes adds under an object
#   - stands it on the ground (bottom centre at 0,0,0) and scales it to a real height in metres
#
# Run with Blender (no window):
#   blender.exe -b --factory-startup --python h3d_clean.py -- in.glb out.glb 6.0
#   (last number = height in metres; leave it off to keep the size Hunyuan made)
import sys, bpy, bmesh
from mathutils import Vector

KEEP_RATIO = 0.03    # keep extra pieces with at least 3% of the main piece's faces...
BIG_PART = 0.15      # ...or that are physically big (15% of the object's size) even with few faces -
MIN_FACES = 0.002    #    thin cloth like an awning comes out as wide strips with few faces (0.2% minimum)
PLATE_FLAT = 0.15    # a piece whose height is under 15% of its own width...
PLATE_LOW = 0.25     # ...and whose top is in the bottom 25% of the object counts as a floor plate

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if len(argv) < 2:
    print("usage: blender -b --factory-startup --python h3d_clean.py -- in.glb out.glb [height_m]")
    sys.exit(1)
src, dst = argv[0], argv[1]
height = float(argv[2]) if len(argv) > 2 else None

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
if not meshes:
    print("h3d_clean: no mesh in", src); sys.exit(1)

# one object, transforms baked in
bpy.ops.object.select_all(action='DESELECT')
for o in meshes: o.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
if len(meshes) > 1: bpy.ops.object.join()
obj = bpy.context.view_layer.objects.active
for o in list(bpy.context.scene.objects):
    if o is not obj: bpy.data.objects.remove(o, do_unlink=True)
obj.parent = None
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

bm = bmesh.new(); bm.from_mesh(obj.data)
bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
bm.faces.index_update(); bm.faces.ensure_lookup_table()
total_faces = len(bm.faces)

# split into connected pieces (faces joined through clean two-face edges)
seen = set(); islands = []
for f in bm.faces:
    if f.index in seen: continue
    stack = [f]; seen.add(f.index); isl = []
    while stack:
        cur = stack.pop(); isl.append(cur)
        for e in cur.edges:
            if len(e.link_faces) != 2: continue   # Hunyuan glues junk on via edges shared by 3+ faces
            for nf in e.link_faces:
                if nf.index not in seen:
                    seen.add(nf.index); stack.append(nf)
    islands.append(isl)
islands.sort(key=len, reverse=True)

def bounds(isl):
    vs = {v for f in isl for v in f.verts}
    lo = Vector((min(v.co.x for v in vs), min(v.co.y for v in vs), min(v.co.z for v in vs)))
    hi = Vector((max(v.co.x for v in vs), max(v.co.y for v in vs), max(v.co.z for v in vs)))
    return lo, hi

def flat(isl):
    lo, hi = bounds(isl)
    return (hi.z - lo.z) < PLATE_FLAT * max(hi.x - lo.x, hi.y - lo.y, 1e-6)

# the main piece is the biggest one that isn't a flat sheet - Hunyuan sometimes builds a "floor" under the
# object with more faces than the object itself (it did under the motorbike)
big = [isl for isl in islands if len(isl) >= MIN_FACES * len(islands[0])]
solid = [isl for isl in big[:8] if not flat(isl)]
main = solid[0] if solid else islands[0]
mlo, mhi = bounds(main)
mh = max(mhi.z - mlo.z, 1e-6)
keep = [main]; plates = 0
msize = max(mhi.x - mlo.x, mhi.y - mlo.y, mh)
for isl in islands:
    if isl is main: continue
    if len(isl) < MIN_FACES * len(main): break    # sorted by size, so the rest are specks
    lo, hi = bounds(isl)
    width = max(hi.x - lo.x, hi.y - lo.y, 1e-6)
    if len(isl) < KEEP_RATIO * len(main) and max(width, hi.z - lo.z) < BIG_PART * msize:
        continue                                  # small and few faces: a speck
    print("  piece: %d faces, %.2f wide, %.2f tall, top at %.0f%% of main height" %
          (len(isl), width, hi.z - lo.z, 100 * (hi.z - mlo.z) / mh))
    if (hi.z - lo.z) < PLATE_FLAT * width and hi.z < mlo.z + PLATE_LOW * mh:
        plates += 1; continue
    keep.append(isl)

keep_idx = {f.index for isl in keep for f in isl}
bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.index not in keep_idx], context='FACES')
bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')

# v4 (Nov 17, Claude - playtest chat): a floor plate FUSED to the feet (one piece with the body) gets past the island test
# above. anteater, grubmaw, grumpy_orange and fox_scout came out 2-6x wider than the creature, and h3d_texmesh then stretched
# every picture over the plate's width (the blotchy / smeared paint the owner saw in the viewer). The plate is a thin sheet
# (0.1-0.8% of the height) much wider than the body just above it: cut it back to the body's footprint. Tested on all 77
# buddies + humans in Queue\State: only those four match (normal feet are 0.9-1.3x the body above them).
FUSED_SLAB = 0.015   # the plate lies in the bottom 1.5% of the height
FUSED_WIDER = 1.5    # ...is at least 1.5x wider (either way) than the body between 3% and 20% of the height
FUSED_SHARE = 0.08   # ...and holds at least 8% of the vertices (the four found: 17-52%)
if bm.verts:
    _zmin = min(v.co.z for v in bm.verts); _H = max(v.co.z for v in bm.verts) - _zmin
    _slab = [v for v in bm.verts if v.co.z < _zmin + FUSED_SLAB * _H]
    _band = [v for v in bm.verts if _zmin + 0.03 * _H < v.co.z < _zmin + 0.20 * _H]
    if _H > 0 and len(_band) > 50 and len(_slab) > FUSED_SHARE * len(bm.verts):
        def _ext(vs): return (max(v.co.x for v in vs) - min(v.co.x for v in vs), max(v.co.y for v in vs) - min(v.co.y for v in vs))
        _sw, _bw = _ext(_slab), _ext(_band)
        _ratio = max(_sw[0] / max(_bw[0], 1e-6), _sw[1] / max(_bw[1], 1e-6))
        if _ratio > FUSED_WIDER:
            _cell = max(max(_bw), 1e-6) * 0.02
            _ox = min(v.co.x for v in bm.verts); _oy = min(v.co.y for v in bm.verts)
            _occ = {(int((v.co.x - _ox) // _cell), int((v.co.y - _oy) // _cell)) for v in _band}
            _foot = {(a + i, b + j) for a, b in _occ for i in range(-2, 3) for j in range(-2, 3)}   # the footprint, 4% wider
            _top = _zmin + FUSED_SLAB * _H; _kill = []
            for f in bm.faces:
                if all(v.co.z < _top for v in f.verts):
                    c = f.calc_center_median()
                    if (int((c.x - _ox) // _cell), int((c.y - _oy) // _cell)) not in _foot: _kill.append(f)
            if _kill:
                bmesh.ops.delete(bm, geom=_kill, context='FACES')
                bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')
                print("h3d_clean: cut a floor plate fused to the feet (%.1fx wider than the body): %d faces" % (_ratio, len(_kill)))

# v2 (Nov 15): pieces glued on through 3+-face edges are often bits of the real surface, so dropping them as specks
# punched thousands of pinholes (the black speckle on the motorbike, vending machine, ramen cart...).
# Close every SMALL hole left behind (up to 60 edges round - pinhole size on a 200k-face model); real openings are far bigger and stay open.
bm.edges.index_update()
_bnd = [e for e in bm.edges if e.is_boundary]
if _bnd:
    _new = bmesh.ops.holes_fill(bm, edges=_bnd, sides=60)['faces']
    if _new: bmesh.ops.recalc_face_normals(bm, faces=_new)
    for f in _new: f.smooth = True
    print("h3d_clean: closed %d small holes (%d open edges before, %d after)" % (len(_new), len(_bnd), sum(1 for e in bm.edges if e.is_boundary)))

# v3 (Nov 15, Claude): holes_fill skips some holes (rims that touch another hole at one vertex, or a few edges over the
# limit) - those showed as black pinholes on npc_coworker's forehead. Fan-fill what's left: any open rim up to 120 edges
# gets a centre point and a triangle per edge, wound to match the face next to it.
bm.edges.index_update()
_left = [e for e in bm.edges if e.is_boundary]
if _left:
    _seen = set(); _fans = 0; _tris = []
    for e0 in _left:
        if e0.index in _seen: continue
        comp = []; stack = [e0]; _seen.add(e0.index)
        while stack:
            e = stack.pop(); comp.append(e)
            for v in e.verts:
                for e2 in v.link_edges:
                    if e2.is_boundary and e2.index not in _seen:
                        _seen.add(e2.index); stack.append(e2)
        if len(comp) > 120: continue
        c = Vector((0, 0, 0)); vs = {v for e in comp for v in e.verts}
        for v in vs: c += v.co
        cv = bm.verts.new(c / len(vs))
        for e in comp:
            f = e.link_faces[0]; a, b = e.verts
            # the neighbour face runs a->b or b->a; the cap must run the other way
            fv = list(f.verts); i = fv.index(a)
            if fv[(i + 1) % len(fv)] is b: a, b = b, a
            try: _tris.append(bm.faces.new((a, b, cv)))
            except ValueError: pass
        _fans += 1
    for f in _tris: f.smooth = True
    print("h3d_clean: fan-filled %d more holes (%d open edges left)" % (_fans, sum(1 for e in bm.edges if e.is_boundary)))

# stand it on the ground and scale to the real height
lo = Vector((min(v.co.x for v in bm.verts), min(v.co.y for v in bm.verts), min(v.co.z for v in bm.verts)))
hi = Vector((max(v.co.x for v in bm.verts), max(v.co.y for v in bm.verts), max(v.co.z for v in bm.verts)))
s = (height / max(hi.z - lo.z, 1e-6)) if height else 1.0
off = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))
for v in bm.verts: v.co = (v.co - off) * s
bm.normal_update()
dims = (hi - lo) * s
bm.to_mesh(obj.data); bm.free()
obj.data.update()
for p in obj.data.polygons: p.use_smooth = True   # smooth shading keeps the file small

print("h3d_clean: %d pieces found, kept %d, dropped %d floor plate(s) and %d specks" %
      (len(islands), len(keep), plates, len(islands) - len(keep) - plates))
print("h3d_clean: faces %d -> %d, size %.2f x %.2f x %.2f m" %
      (total_faces, len(obj.data.polygons), dims.x, dims.y, dims.z))

bpy.ops.object.select_all(action='SELECT')
bpy.ops.export_scene.gltf(filepath=dst, export_format='GLB', use_selection=True)
print("h3d_clean: saved", dst)

# h3d_voxelize.py - turns a cleaned 3D model (from h3d_clean.py) into real voxels at a fixed scale.
#   Output 1: a .glb made of cubes (only the outside faces, so it's light) - drop straight into Unity/Blender
#   Output 2: a MagicaVoxel .vox next to it (same name) - for editing/painting by hand
#
# Run with Blender (no window):
#   blender.exe -b --factory-startup --python h3d_voxelize.py -- in.glb out.glb 16 [colour or picture]
#   16 = voxels per metre (your house scale; 32 for small detailed things)
#   last argument: a hex colour (default 6a8f4e) for one flat colour, OR the picture the model was made
#   from (the white-background cut-out .png) to colour every voxel from it, reduced to a 32-colour palette,
#   OR the word  tex  (Nov 18): the model has its own texture (Pixal3D / TRELLIS.2 through h3d_pbr.py), so every voxel
#   takes the texture colour of the nearest point of the surface - every side is right, not only the pictured one.
#   If the model turns out to have no texture, a picture given as a 5th argument (or the flat colour) is used instead.
import os, sys, struct, bpy, bmesh
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mathutils import Vector
from mathutils.bvhtree import BVHTree

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if len(argv) < 3:
    print("usage: blender -b --factory-startup --python h3d_voxelize.py -- in.glb out.glb voxels_per_metre [hexcolour]")
    sys.exit(1)
src, dst, vpm = argv[0], argv[1], float(argv[2])
look = argv[3] if len(argv) > 3 else "6a8f4e"
use_tex = look.lower() == 'tex'
if use_tex: look = argv[4] if len(argv) > 4 else "6a8f4e"
picture = look if os.path.isfile(look) else None
if not picture:
    hexcol = look.lstrip("#")
    rgb = tuple(int(hexcol[i:i + 2], 16) for i in (0, 2, 4))
pitch = 1.0 / vpm

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
if not meshes:
    print("h3d_voxelize: no mesh in", src); sys.exit(1)
# tex mode: triangles with their UVs + the base colour picture, read before the mesh is turned into a search tree
TEX = None
if use_tex:
    try:
        img = None
        for o in meshes:
            for m in o.data.materials:
                if not m or not m.use_nodes: continue
                b = next((n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
                n = b.inputs['Base Color'].links[0].from_node if b and b.inputs['Base Color'].is_linked else None
                while n is not None and n.type != 'TEX_IMAGE': n = next((l.from_node for i in n.inputs for l in i.links), None)
                if n is not None and n.image: img = n.image; break
            if img: break
        if img is None: raise RuntimeError('no base colour texture in the model')
        tv, tuv = [], []
        for o in meshes:
            me_ = o.data
            if not me_.uv_layers: continue
            me_.calc_loop_triangles(); uvl = me_.uv_layers.active.data; mw = o.matrix_world
            for lt in me_.loop_triangles:
                tv.append([tuple(mw @ me_.vertices[v].co) for v in lt.vertices]); tuv.append([tuple(uvl[l].uv) for l in lt.loops])
        if not tv: raise RuntimeError('the model has no UV map')
        iw, ih = img.size
        pix = np.empty(iw * ih * 4, np.float32); img.pixels.foreach_get(pix); pix = pix.reshape(ih, iw, 4)[:, :, :3]
        if img.colorspace_settings.name not in ('sRGB', 'Filmic sRGB'):                 # stored linear: bring it to screen colours
            pix = np.where(pix <= 0.0031308, pix * 12.92, 1.055 * np.power(np.clip(pix, 0, None), 1 / 2.4) - 0.055)
        TEX = (np.array(tv, np.float64), np.array(tuv, np.float64), pix)
        print("h3d_voxelize: colours from the model's own texture (%s, %dx%d, %d triangles)" % (img.name[:30], iw, ih, len(tv)))
    except Exception as e:
        print("h3d_voxelize: no texture to take colours from (%s) - %s" % (e, 'using the picture' if picture else 'using one flat colour'))
dg = bpy.context.evaluated_depsgraph_get()
bm = bmesh.new()
for o in meshes:
    tmp = bmesh.new(); tmp.from_object(o, dg); tmp.transform(o.matrix_world)
    me = bpy.data.meshes.new("t"); tmp.to_mesh(me); tmp.free(); bm.from_mesh(me); bpy.data.meshes.remove(me)
bvh = BVHTree.FromBMesh(bm)
lo = Vector((min(v.co.x for v in bm.verts), min(v.co.y for v in bm.verts), min(v.co.z for v in bm.verts)))
hi = Vector((max(v.co.x for v in bm.verts), max(v.co.y for v in bm.verts), max(v.co.z for v in bm.verts)))
bm.free()

nx, ny, nz = (max(1, int(round((hi[i] - lo[i]) / pitch))) for i in range(3))
if max(nx, ny, nz) > 256:
    print("h3d_voxelize: %dx%dx%d is over MagicaVoxel's 256 limit - lower voxels_per_metre" % (nx, ny, nz)); sys.exit(1)
org = Vector(((lo.x + hi.x) / 2 - nx * pitch / 2, (lo.y + hi.y) / 2 - ny * pitch / 2, lo.z))
filled = set()

# 1) solid inside. Hunyuan meshes have small holes, so a plain inside/outside count fills whole
#    columns by mistake. Instead: shoot rays along X, Y and Z, fill only from a surface facing
#    in to the next surface facing out, and keep a cell when at least 2 of the 3 directions agree.
n = (nx, ny, nz)
votes = {}
for ax in range(3):
    u, v = [i for i in range(3) if i != ax]
    d = Vector((0, 0, 0)); d[ax] = 1.0
    for iu in range(n[u]):
        for iv in range(n[v]):
            p = Vector((0, 0, 0))
            p[u] = org[u] + (iu + 0.5) * pitch; p[v] = org[v] + (iv + 0.5) * pitch
            p[ax] = org[ax] - pitch
            start = None; guard = 0
            while guard < 400:
                guard += 1
                loc, nrm, idx, dist = bvh.ray_cast(p, d)
                if loc is None: break
                t = loc[ax]; p = loc + d * 1e-5
                if nrm[ax] < 0:            # surface facing back at the ray: going in
                    if start is None: start = t
                elif start is not None:    # facing along the ray: coming out
                    k0 = max(0, int(round((start - org[ax]) / pitch)))
                    k1 = min(n[ax], int(round((t - org[ax]) / pitch)))
                    for k in range(k0, k1):
                        c = [0, 0, 0]; c[ax] = k; c[u] = iu; c[v] = iv
                        c = tuple(c); votes[c] = votes.get(c, 0) + 1
                    start = None
filled = {c for c, nv in votes.items() if nv >= 2}

# 2) surface shell: any cell the surface passes through (catches thin parts and holes in the mesh)
half = pitch * 0.5; reach = pitch * 0.87   # half the cube's diagonal
for ix in range(nx):
    for iy in range(ny):
        for iz in range(nz):
            c = Vector((org.x + (ix + 0.5) * pitch, org.y + (iy + 0.5) * pitch, org.z + (iz + 0.5) * pitch))
            loc, nrm, idx, d = bvh.find_nearest(c, reach)
            if loc is not None and all(abs(loc[i] - c[i]) <= half for i in range(3)):
                filled.add((ix, iy, iz))

# 3) drop stray floating bits (scraps of thin parts that came out as loose voxel clumps).
#    Separate real parts - stools, lanterns - are far bigger than this and are kept.
groups = []; seen = set()
for c in filled:
    if c in seen: continue
    stack = [c]; seen.add(c); g = []
    while stack:
        x, y, z = stack.pop(); g.append((x, y, z))
        for n in ((x+1, y, z), (x-1, y, z), (x, y+1, z), (x, y-1, z), (x, y, z+1), (x, y, z-1)):
            if n in filled and n not in seen: seen.add(n); stack.append(n)
    groups.append(g)
min_group = max(6, int(0.001 * len(filled)))
strays = [g for g in groups if len(g) < min_group]
for g in strays: filled.difference_update(g)
print("h3d_voxelize: %d voxels in a %d x %d x %d grid (%.0f per metre), removed %d stray bits (%d voxels)" %
      (len(filled), nx, ny, nz, vpm, len(strays), sum(len(g) for g in strays)))

# colours: palette (list of 0-255 rgb) + palette index per voxel
cells = list(filled)
if TEX is not None:
    from h3d_project import palette
    tv, tuv, pix = TEX
    tbvh = BVHTree.FromPolygons([tuple(p) for p in tv.reshape(-1, 3)], [(i * 3, i * 3 + 1, i * 3 + 2) for i in range(len(tv))])
    cols = np.zeros((len(cells), 3), np.float32); ih, iw = pix.shape[:2]; miss = 0
    for n_, (i, j, k) in enumerate(cells):
        c = Vector((org.x + (i + 0.5) * pitch, org.y + (j + 0.5) * pitch, org.z + (k + 0.5) * pitch))
        loc, nrm, idx, dist = tbvh.find_nearest(c)
        if loc is None: miss += 1; continue
        a, b, cc = tv[idx]; p = np.array(loc)
        v0, v1, v2 = b - a, cc - a, p - a
        d00, d01, d11, d20, d21 = v0 @ v0, v0 @ v1, v1 @ v1, v2 @ v0, v2 @ v1
        den = d00 * d11 - d01 * d01
        if abs(den) < 1e-18: w1 = w2 = 0.0
        else: w1 = (d11 * d20 - d01 * d21) / den; w2 = (d00 * d21 - d01 * d20) / den
        uv = tuv[idx][0] * (1 - w1 - w2) + tuv[idx][1] * w1 + tuv[idx][2] * w2
        x = min(iw - 1, max(0, int((uv[0] % 1.0) * iw))); y = min(ih - 1, max(0, int((uv[1] % 1.0) * ih)))
        # a small 3x3 average: one texel is noisier than a voxel face should be
        cols[n_] = pix[max(0, y - 1):y + 2, max(0, x - 1):x + 2].reshape(-1, 3).mean(0)
    if miss: print("h3d_voxelize: %d voxels found no surface nearby (left dark)" % miss)
    pal_f, idx = palette(cols, k=32)
    pal_rgb = [tuple(int(round(c * 255)) for c in col) for col in np.clip(pal_f, 0, 1)]
    vidx = dict(zip(cells, idx.tolist()))
elif picture:
    from h3d_project import colours_for, palette, known_front
    centres = np.array([(org.x + (i + 0.5) * pitch, org.y + (j + 0.5) * pitch, org.z + (k + 0.5) * pitch)
                        for i, j, k in cells])
    out = centres - (centres.min(0) + centres.max(0)) / 2          # rough "which way does this voxel face": away from the middle
    out = out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)
    cols, report = colours_for(centres, picture, cell=pitch, normals=out, fixed=known_front(src))      # Nov 22: front from the engine
    print("h3d_voxelize:", report)
    pal_f, idx = palette(cols, k=32)
    pal_rgb = [tuple(int(round(c * 255)) for c in col) for col in np.clip(pal_f, 0, 1)]
    vidx = dict(zip(cells, idx.tolist()))
else:
    pal_rgb = [rgb]; vidx = dict.fromkeys(cells, 0)

# cube mesh, outside faces only, with "greedy meshing": neighbouring outside faces of the same colour
# are merged into one big rectangle - looks identical, but the file is many times smaller
grid = np.zeros((nx, ny, nz), np.int16)          # 0 = empty, else palette index + 1
for (i, j, k), pi in vidx.items(): grid[i, j, k] = pi + 1
bm = bmesh.new(); vcache = {}
def vert(p):
    if p not in vcache: vcache[p] = bm.verts.new((p[0] * pitch + org.x, p[1] * pitch + org.y, p[2] * pitch + org.z))
    return vcache[p]
face_pal = []
for ax in range(3):
    u, v = [i for i in range(3) if i != ax]
    for sgn in (1, -1):
        pad = np.zeros_like(grid)                 # the neighbour in the face direction
        if sgn > 0: pad[tuple(slice(0, -1) if i == ax else slice(None) for i in range(3))] = \
            grid[tuple(slice(1, None) if i == ax else slice(None) for i in range(3))]
        else: pad[tuple(slice(1, None) if i == ax else slice(None) for i in range(3))] = \
            grid[tuple(slice(0, -1) if i == ax else slice(None) for i in range(3))]
        exposed = np.where((grid > 0) & (pad == 0), grid, 0)
        for k in range(grid.shape[ax]):
            sl = np.take(exposed, k, axis=ax).copy()   # 2D: [u, v]
            if not sl.any(): continue
            nu, nv = sl.shape
            for iu, iv in zip(*np.nonzero(sl)):
                c = sl[iu, iv]
                if c == 0: continue
                w = 1
                while iu + w < nu and sl[iu + w, iv] == c: w += 1
                h = 1
                while iv + h < nv and (sl[iu:iu + w, iv + h] == c).all(): h += 1
                sl[iu:iu + w, iv:iv + h] = 0
                plane = k + (1 if sgn > 0 else 0)
                pts = []
                for du, dv in ((0, 0), (w, 0), (w, h), (0, h)):
                    p = [0, 0, 0]; p[ax] = plane; p[u] = iu + du; p[v] = iv + dv; pts.append(tuple(p))
                # make the face point outwards
                e1 = np.subtract(pts[1], pts[0]); e2 = np.subtract(pts[3], pts[0])
                if np.cross(e1, e2)[ax] * sgn < 0: pts = pts[::-1]
                bm.faces.new([vert(p) for p in pts])
                face_pal.append(int(c) - 1)
me = bpy.data.meshes.new("voxels"); bm.to_mesh(me); bm.free()
# per-face colour as a colour attribute (exported to .glb as vertex colours, which Unity reads)
attr = me.color_attributes.new("Col", 'BYTE_COLOR', 'CORNER')
pal_arr = np.array([(r / 255, g / 255, b / 255, 1.0) for r, g, b in pal_rgb], np.float32)
corner_cols = np.repeat(pal_arr[np.array(face_pal, np.int32)], 4, axis=0)   # every face is a quad
attr.data.foreach_set("color_srgb", corner_cols.ravel())
me.color_attributes.active_color = attr
mat = bpy.data.materials.new("voxel"); mat.use_nodes = True
nt = mat.node_tree; bsdf = nt.nodes.get("Principled BSDF")
if bsdf:
    ca = nt.nodes.new("ShaderNodeVertexColor"); ca.layer_name = "Col"
    nt.links.new(ca.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.9
me.materials.append(mat)
for o in list(bpy.context.scene.objects): bpy.data.objects.remove(o, do_unlink=True)
obj = bpy.data.objects.new("voxels", me); bpy.context.scene.collection.objects.link(obj)
try:
    bpy.ops.export_scene.gltf(filepath=dst, export_format='GLB', export_vertex_color='ACTIVE')
except TypeError:
    bpy.ops.export_scene.gltf(filepath=dst, export_format='GLB')
print("h3d_voxelize: saved", dst, "(%d faces)" % len(me.polygons))

# MagicaVoxel .vox (z up; palette slot n+1 = our colour n)
def chunk(cid, content, children=b""):
    return cid + struct.pack("<ii", len(content), len(children)) + content + children
xyzi = struct.pack("<i", len(cells)) + b"".join(struct.pack("<BBBB", i, j, k, vidx[(i, j, k)] + 1) for i, j, k in cells)
pal = bytearray()
for n in range(256): pal += bytes((*pal_rgb[n], 255)) if n < len(pal_rgb) else bytes((128, 128, 128, 255))
body = chunk(b"SIZE", struct.pack("<iii", nx, ny, nz)) + chunk(b"XYZI", xyzi) + chunk(b"RGBA", bytes(pal))
vox = dst.rsplit(".", 1)[0] + ".vox"
with open(vox, "wb") as f: f.write(b"VOX " + struct.pack("<i", 150) + chunk(b"MAIN", b"", body))
print("h3d_voxelize: saved", vox)

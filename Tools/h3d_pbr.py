# h3d_pbr.py (Nov 18, Claude - Fable) - a 3D model that ALREADY has its own texture (Pixal3D / TRELLIS.2: base colour, normal map,
# roughness) made ready for games WITHOUT repainting it. The old chain (h3d_clean -> h3d_gamemesh / h3d_texmesh) paints the
# model from the front picture, which is exactly what smears the sides; this keeps the texture the model came with.
#   - one object, stood on the ground (bottom centre at 0,0,0), scaled to its real height in metres
#   - thinned to the triangle budget if it has more (the UV map and so the texture stay in place)
#   - saved as out.glb (texture inside) + out.fbx for Unity (textures inside, also written next to it as <out>_albedo.png ...)
#   - clean.glb = the same model for the voxel step (h3d_voxelize.py ... tex) and the review pictures
# Run with Blender (no window):
#   blender.exe -b --factory-startup --python h3d_pbr.py -- raw.glb clean.glb out.glb [height_m] [triangles=50000] [more_out.glb ...]
#   (every extra path gets a copy of out.glb / out.fbx under that name, e.g. <name>_textured.glb)
#   match=<cut.png> anywhere after the triangles: the base colour is nudged to the concept picture's colours. These engines
#   give a "de-lit" colour map that comes out darker and redder than the picture (the grocery bag's golden baguette turned
#   salmon); this matches each colour channel's average and spread, measured over the model's surface, to the picture's.
#   project=<cut.png>: the concept picture is painted straight onto the parts of the model that face the front and can be
#   seen from there (the engines blur and fade the front: Lil Boom's cyan face came out near white). The picture is lined
#   up with the model's outline first; if the outlines do not agree (overlap under 85 %) nothing is painted.
#   back=<back.png>: the same from behind, only when the model was made from a back picture too (the hub writes which
#   pictures it used into the .glb); back!=<back.png> paints it anyway.
#   matte=1: no shine - roughness raised to at least 0.85 and metal taken out (the engines make plastic look glossy and
#   metal-ish; the PC game's look is flat matte cartoon colour). Build-Chain asks for it when the asset's description or
#   style says matte / flat / cartoon / stylized.
#   Next to the .fbx: <out>_albedo.png, <out>_normal.png, <out>_mask.png (Unity HDRP mask map / URP metallic map:
#   R metallic, G occlusion, A smoothness) and <out>_orm.png (the glTF original: R occlusion, G roughness, B metallic).
#   level=1 (Nov 27): a tilted prop is stood up straight on its biggest flat top (Tools\h3d_level.py, Unity's own Level()
#   method), after the pictures are painted on (they need the pose the engine made) and before anything is saved. What was
#   done goes in frame.json next to raw.glb. Build-Chain asks for it on props only (not creatures, people or build parts).
#   Tools\Unity\prop_fix.txt "name nolevel" skips it; a "name rx ry rz" line is left to Unity, which applies it itself.
# The front of these models faces Blender -Y after import (the engines pose the model to the picture), which is the
# pipeline's "forward", so it is not turned.
import os, sys, shutil, bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if len(argv) < 3:
    print("usage: blender -b --factory-startup --python h3d_pbr.py -- raw.glb clean.glb out.glb [height_m] [triangles] [more_out.glb ...]"); sys.exit(1)
src, clean, dst = argv[0], os.path.abspath(argv[1]), os.path.abspath(argv[2])
height = float(argv[3]) if len(argv) > 3 and float(argv[3]) > 0 else None
budget = int(float(argv[4])) if len(argv) > 4 else 50000
opts = {}
for a in argv[5:]:
    k = a.split('=', 1)[0].lower()
    if '=' in a and k in ('match', 'project', 'back', 'back!', 'matte', 'level'): opts[k] = a.split('=', 1)[1]
extra = [os.path.abspath(a) for a in argv[5:] if not ('=' in a and a.split('=', 1)[0].lower() in ('match', 'project', 'back', 'back!', 'matte', 'level'))]
match = opts.get('match')


def glb_extras(path):
    """the asset.extras the hub stamped into the .glb (which engine and pictures made it), {} if none"""
    import json, struct
    try:
        with open(path, 'rb') as f:
            h = f.read(20)
            if h[:4] != b'glTF': return {}
            n = struct.unpack('<I', h[12:16])[0]
            return (json.loads(f.read(n).decode('utf-8')).get('asset') or {}).get('extras') or {}
    except Exception: return {}
made = glb_extras(src)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src, merge_vertices=True)     # welded: a .glb splits the mesh at every UV seam, and thinning a split mesh tears it
meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
if not meshes: print("h3d_pbr: no mesh in", src); sys.exit(1)
bpy.ops.object.select_all(action='DESELECT')
for o in meshes: o.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
if len(meshes) > 1: bpy.ops.object.join()
obj = bpy.context.view_layer.objects.active
bpy.ops.object.parent_clear(type='CLEAR_KEEP_TRANSFORM')
for o in list(bpy.context.scene.objects):
    if o is not obj: bpy.data.objects.remove(o, do_unlink=True)
bpy.ops.object.select_all(action='DESELECT'); obj.select_set(True); bpy.context.view_layer.objects.active = obj
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
me = obj.data

# does it really carry a texture? (a bare Hunyuan shape must go through the old chain)
images = []
for m in me.materials:
    if m and m.use_nodes:
        for n in m.node_tree.nodes:
            if n.type == 'TEX_IMAGE' and n.image and n.image not in images: images.append(n.image)
if not images or not me.uv_layers:
    print("h3d_pbr: this model has no texture of its own - use the standard chain (h3d_clean / h3d_gamemesh)"); sys.exit(2)

tris0 = sum(len(p.vertices) - 2 for p in me.polygons)
if tris0 > budget * 1.15:
    # weld first: a .glb stores the mesh split at every UV seam (and at every face when it is flat shaded), and thinning a
    # split mesh tears it apart. The UV map lives on the face corners, so welding the points does not disturb the texture.
    span = max(max(v.co[i] for v in me.vertices) - min(v.co[i] for v in me.vertices) for i in range(3))
    bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.remove_doubles(threshold=max(span * 1e-6, 1e-9)); bpy.ops.object.mode_set(mode='OBJECT')
    try: bpy.ops.mesh.customdata_custom_splitnormals_clear()
    except Exception: pass
    mod = obj.modifiers.new("thin", 'DECIMATE'); mod.decimate_type = 'COLLAPSE'; mod.ratio = budget / float(tris0); mod.use_collapse_triangulate = True
    bpy.ops.object.modifier_apply(modifier=mod.name)
    me = obj.data
    bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT'); bpy.ops.mesh.delete_loose(); bpy.ops.object.mode_set(mode='OBJECT')
tris = sum(len(p.vertices) - 2 for p in me.polygons)

# stand it on the ground and scale to the real height
co = [v.co.copy() for v in me.vertices]
lo = Vector((min(c.x for c in co), min(c.y for c in co), min(c.z for c in co)))
hi = Vector((max(c.x for c in co), max(c.y for c in co), max(c.z for c in co)))
s = (height / max(hi.z - lo.z, 1e-6)) if height else 1.0
off = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))
for v in me.vertices: v.co = (v.co - off) * s
me.update()
for p in me.polygons: p.use_smooth = True
dims = (hi - lo) * s
print("h3d_pbr: triangles %d -> %d, size %.2f x %.2f x %.2f m, %d texture(s): %s" %
      (tris0, tris, dims.x, dims.y, dims.z, len(images), ", ".join("%s %dx%d" % (i.name[:24], i.size[0], i.size[1]) for i in images)))

def base_image():
    for m in me.materials:
        if m and m.use_nodes:
            b = next((n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
            if b and b.inputs['Base Color'].is_linked:
                n = b.inputs['Base Color'].links[0].from_node
                while n is not None and n.type != 'TEX_IMAGE':        # the importer may put a mix / colour node in between
                    n = next((l.from_node for i in n.inputs for l in i.links), None)
                if n is not None and n.image: return n.image
    return None


def match_colours(img, pic_path):
    """nudge the base colour to the picture: per channel, same average and spread (spread change limited to 0.8 - 1.35)"""
    import numpy as np
    pic = bpy.data.images.load(pic_path); pw, ph = pic.size
    P = np.empty(pw * ph * 4, dtype=np.float32); pic.pixels.foreach_get(P); P = P.reshape(ph, pw, 4)
    st = max(1, max(pw, ph) // 256); P = P[::st, ::st]
    if float((P[..., 3] < 0.5).mean()) > 0.02: fg = P[..., 3] > 0.8                 # the picture has its own cut-out
    else:                                                                          # plain white background: the white that touches the edge
        white = (P[..., :3].min(axis=2) > 0.93); bg = np.zeros(white.shape, bool)
        bg[0, :] = white[0, :]; bg[-1, :] = white[-1, :]; bg[:, 0] = white[:, 0]; bg[:, -1] = white[:, -1]
        for _ in range(600):
            g = bg.copy(); g[1:, :] |= bg[:-1, :]; g[:-1, :] |= bg[1:, :]; g[:, 1:] |= bg[:, :-1]; g[:, :-1] |= bg[:, 1:]; g &= white
            if (g == bg).all(): break
            bg = g
        fg = ~bg
    if float(fg.mean()) < 0.02: print("h3d_pbr: colour match skipped (no object found in the picture)"); return False
    pm = P[..., :3][fg].mean(axis=0); ps = P[..., :3][fg].std(axis=0)
    w, h = img.size
    T = np.empty(w * h * 4, dtype=np.float32); img.pixels.foreach_get(T); T = T.reshape(h, w, 4)
    # what the model shows: the texture sampled at 4 points of every triangle, weighted by the triangle's size
    uvl = me.uv_layers.active.data; nl = len(me.loops)
    uv = np.empty(nl * 2, dtype=np.float32); uvl.foreach_get('uv', uv); uv = uv.reshape(nl, 2)
    me.calc_loop_triangles(); nt = len(me.loop_triangles)
    lt = np.empty(nt * 3, dtype=np.int32); me.loop_triangles.foreach_get('loops', lt); lt = lt.reshape(nt, 3)
    ar = np.empty(nt, dtype=np.float32); me.loop_triangles.foreach_get('area', ar)
    a, b, c = uv[lt[:, 0]], uv[lt[:, 1]], uv[lt[:, 2]]
    pts = np.concatenate([(a + b + c) / 3, (4 * a + b + c) / 6, (a + 4 * b + c) / 6, (a + b + 4 * c) / 6]); wt = np.tile(ar, 4).astype(np.float64)
    x = np.clip((pts[:, 0] % 1.0) * w, 0, w - 1).astype(int); y = np.clip((pts[:, 1] % 1.0) * h, 0, h - 1).astype(int)
    S = T[y, x, :3].astype(np.float64); wt /= max(wt.sum(), 1e-12)
    tm = (S * wt[:, None]).sum(axis=0); ts = np.sqrt((((S - tm) ** 2) * wt[:, None]).sum(axis=0))
    gain = np.clip(ps / np.maximum(ts, 1e-4), 0.8, 1.35)
    T[..., :3] = np.clip((T[..., :3] - tm) * gain + pm, 0.0, 1.0)
    img.pixels.foreach_set(T.ravel()); img.update()
    print("h3d_pbr: colours matched to the picture: average %s -> %s, spread x %s" % (
        " ".join("%d" % round(v * 255) for v in tm), " ".join("%d" % round(v * 255) for v in pm), " ".join("%.2f" % v for v in gain)))
    return True


def load_picture(path):
    """(H x W x 3 colours 0-1, H x W object mask): the object is what is not the background colour touching the edge
    (white for the queue's cut.png, black for the hub's view pictures) or what is opaque when the picture has alpha"""
    import numpy as np
    pic = bpy.data.images.load(path); pw, ph = pic.size
    P = np.empty(pw * ph * 4, dtype=np.float32); pic.pixels.foreach_get(P); P = P.reshape(ph, pw, 4)[::-1].copy()    # top row first
    bpy.data.images.remove(pic)
    if float((P[..., 3] < 0.5).mean()) > 0.02: return P[..., :3], P[..., 3] > 0.6
    st = max(1, max(pw, ph) // 512); Q = P[::st, ::st, :3]
    edge = np.concatenate([Q[0], Q[-1], Q[:, 0], Q[:, -1]]); bgc = np.median(edge, axis=0)
    near = np.abs(Q - bgc).max(axis=2) < 0.08
    bg = np.zeros(near.shape, bool); bg[0] = near[0]; bg[-1] = near[-1]; bg[:, 0] = near[:, 0]; bg[:, -1] = near[:, -1]
    for _ in range(2000):
        g = bg.copy(); g[1:] |= bg[:-1]; g[:-1] |= bg[1:]; g[:, 1:] |= bg[:, :-1]; g[:, :-1] |= bg[:, 1:]; g &= near
        if (g == bg).all(): break
        bg = g
    pure = np.abs(Q - bgc).max(axis=2) < 0.02                          # big patches of exactly the background (the gap under a handle)
    k = pure.copy()
    for dy in (-2, -1, 1, 2):
        k &= np.roll(pure, dy, 0)
    for dx in (-2, -1, 1, 2):
        k &= np.roll(pure, dx, 1)
    fg = ~(bg | k)
    fg = np.repeat(np.repeat(fg, st, 0), st, 1)[:ph, :pw]
    return P[..., :3], fg


def bake_float(kind):
    """position or normal (object space) of the surface at every texel of the base colour map; alpha 0 where no surface"""
    import numpy as np
    w, h = base.size
    img = bpy.data.images.new('lb_bake_' + kind.lower(), w, h, alpha=True, float_buffer=True); img.generated_color = (0, 0, 0, 0)
    added, cut = [], []
    for m in me.materials:
        if not (m and m.use_nodes): continue
        nt = m.node_tree; n = nt.nodes.new('ShaderNodeTexImage'); n.image = img; nt.nodes.active = n; added.append((nt, n))
        if kind == 'NORMAL':                                           # the shape's own normals, not the bumpy normal map
            b = next((x for x in nt.nodes if x.type == 'BSDF_PRINCIPLED'), None)
            if b and b.inputs['Normal'].is_linked:
                l = b.inputs['Normal'].links[0]; cut.append((nt, l.from_socket, l.to_socket)); nt.links.remove(l)
    sc = bpy.context.scene; sc.render.engine = 'CYCLES'; sc.cycles.samples = 1; sc.cycles.device = 'CPU'
    sc.render.bake.margin = 4; sc.render.bake.use_clear = False
    try: sc.render.bake.margin_type = 'EXTEND'
    except Exception: pass
    bpy.ops.object.select_all(action='DESELECT'); obj.select_set(True); bpy.context.view_layer.objects.active = obj
    bpy.ops.object.bake(type=kind, normal_space='OBJECT', use_clear=False, margin=4)
    for nt, a, b in cut: nt.links.new(a, b)
    for nt, n in added: nt.nodes.remove(n)
    A = np.empty(w * h * 4, dtype=np.float32); img.pixels.foreach_get(A); bpy.data.images.remove(img)
    return A.reshape(h, w, 4)


def project_picture(T, Pos, Nrm, valid, path, side):
    """paints the picture onto the texels that face it and can be seen from it. side 'front' looks from -Y, 'back' from +Y"""
    import numpy as np
    pic, fg = load_picture(path); ph, pw = fg.shape
    d = np.array((0.0, -1.0, 0.0) if side == 'front' else (0.0, 1.0, 0.0), np.float32)
    sx_ = 1.0 if side == 'front' else -1.0                                      # picture right = +X from the front, -X from behind
    X = Pos[..., 0] * sx_; Z = Pos[..., 2]
    xs, zs = X[valid], Z[valid]
    x0, x1, z0, z1 = float(xs.min()), float(xs.max()), float(zs.min()), float(zs.max())
    ys_, xs_ = np.nonzero(fg)
    if len(xs_) < 100: print("h3d_pbr: %s picture: no object found in it, not painted" % side); return None
    bx0, bx1, by0, by1 = float(xs_.min()), float(xs_.max() + 1), float(ys_.min()), float(ys_.max() + 1)
    # line the model's outline up with the picture's: small changes of size and place, best overlap wins
    G = 256; gs = G / float(max(pw, ph))
    F = np.zeros((G, G), bool); F[(ys_ * gs).astype(int).clip(0, G - 1), (xs_ * gs).astype(int).clip(0, G - 1)] = True
    # the model's outline, seen from that side, drawn from every surface point (u, v: 0-1 across its own box)
    Mg = 256; um = ((xs - x0) / max(x1 - x0, 1e-6) * (Mg - 1)).astype(int); vm = ((z1 - zs) / max(z1 - z0, 1e-6) * (Mg - 1)).astype(int)
    Mm = np.zeros((Mg, Mg), bool); Mm[vm, um] = True
    g = Mm.copy(); g[1:] |= Mm[:-1]; g[:-1] |= Mm[1:]; g[:, 1:] |= Mm[:, :-1]; g[:, :-1] |= Mm[:, 1:]                       # close pin holes
    Mm = g & np.roll(g, 1, 0) & np.roll(g, -1, 0) & np.roll(g, 1, 1) & np.roll(g, -1, 1) | Mm
    gy_, gx_ = np.mgrid[0:G, 0:G]; ppx = (gx_ + 0.5) / gs; ppy = (gy_ + 0.5) / gs
    a0 = (ppx - bx0) / (bx1 - bx0) - 0.5; b0 = (ppy - by0) / (by1 - by0) - 0.5
    best = (-1.0, 1.0, 1.0, 0.0, 0.0)
    for sx in (0.96, 0.98, 1.0, 1.02, 1.04):
        for sy in (0.96, 0.98, 1.0, 1.02, 1.04):
            for dx in (-0.03, -0.02, -0.01, 0.0, 0.01, 0.02, 0.03):
                for dy in (-0.03, -0.02, -0.01, 0.0, 0.01, 0.02, 0.03):
                    u = (a0 - dx) / sx + 0.5; v = (b0 - dy) / sy + 0.5
                    ok = (u >= 0) & (u < 1) & (v >= 0) & (v < 1)
                    M = np.zeros((G, G), bool)
                    M[ok] = Mm[(v[ok] * Mg).astype(int), (u[ok] * Mg).astype(int)]
                    iou = (M & F).sum() / max((M | F).sum(), 1)
                    if iou > best[0]: best = (iou, sx, sy, dx, dy)
    iou, sx, sy, dx, dy = best
    if iou < 0.85:
        print("h3d_pbr: %s picture does not line up with the model (outline overlap %d%%), not painted" % (side, iou * 100)); return None
    U = (X - x0) / max(x1 - x0, 1e-6); V = (z1 - Z) / max(z1 - z0, 1e-6)
    px = bx0 + ((U - 0.5) * sx + 0.5 + dx) * (bx1 - bx0); py = by0 + ((V - 0.5) * sy + 0.5 + dy) * (by1 - by0)
    # what can be seen from that side: a depth buffer built from the surface points themselves
    toward = Pos @ d; ext = float(toward[valid].max() - toward[valid].min())
    Db = 512; ds = Db / float(max(pw, ph))
    ix = (px * ds).astype(int).clip(0, Db - 1); iy = (py * ds).astype(int).clip(0, Db - 1)
    zb = np.full(Db * Db, -1e9, np.float32); np.maximum.at(zb, (iy * Db + ix)[valid], toward[valid])
    vis = toward >= zb.reshape(Db, Db)[iy, ix] - 0.02 * ext
    # how squarely the surface faces the picture, and keep off the picture's own edge (background bleeds in there)
    f = (Nrm[..., :3] * 2.0 - 1.0) @ d
    wf = np.clip((f - 0.35) / 0.4, 0.0, 1.0); wf = wf * wf * (3 - 2 * wf)
    e = fg.copy()
    for _ in range(max(2, int(max(pw, ph) / 256))):
        e = e & np.roll(e, 1, 0) & np.roll(e, -1, 0) & np.roll(e, 1, 1) & np.roll(e, -1, 1)
    inside = (px >= 0) & (px < pw - 1) & (py >= 0) & (py < ph - 1)
    pxi = px.clip(0, pw - 2); pyi = py.clip(0, ph - 2)
    w = wf * vis * inside * valid * e[pyi.astype(int), pxi.astype(int)]
    if not w.any(): print("h3d_pbr: %s picture: nothing of the model faces it" % side); return None
    # bilinear sample of the picture
    x0i = pxi.astype(int); y0i = pyi.astype(int); fx = (pxi - x0i)[..., None]; fy = (pyi - y0i)[..., None]
    c = (pic[y0i, x0i] * (1 - fx) * (1 - fy) + pic[y0i, x0i + 1] * fx * (1 - fy) + pic[y0i + 1, x0i] * (1 - fx) * fy + pic[y0i + 1, x0i + 1] * fx * fy)
    share = float((w > 0.5).sum()) / max(float(valid.sum()), 1)
    print("h3d_pbr: %s picture painted onto %d%% of the surface (outline overlap %d%%)" % (side, share * 100, iou * 100))
    return w.astype(np.float32), c.astype(np.float32)


def recolour_rest(T0, W, C, valid, Pos):
    """the parts no picture reaches keep the engine's colours, which are off (darker, redder, bluer). The shift each painted
    spot got (picture colour - engine colour) is spread over the nearby surface in 3D and applied to the unpainted parts,
    so a narrow side between a painted front and back, or the far end of the baguette, takes the colour of its painted
    neighbours. Spots far from anything painted keep their colours.
    (Nov 18: replaces one global colour correction, which the grocery bag could not use - its baguette and paper are off
    in different ways - leaving a salmon stripe down the middle of its narrow sides between the painted halves.)"""
    import numpy as np
    m = (W > 0.6) & valid
    if m.sum() < 5000: return T0
    P = Pos[..., :3]; lo = P[valid].min(0); hi = P[valid].max(0); span = float((hi - lo).max()) or 1.0
    n = 40; cell = span / n
    def ijk(Q): return np.clip(((Q - lo) / cell).astype(int), 0, n - 1)
    g = ijk(P[m]); flat = (g[:, 0] * n + g[:, 1]) * n + g[:, 2]
    shift = (C[m] - T0[m][:, :3]).astype(np.float64); wt = W[m].astype(np.float64)
    S = np.stack([np.bincount(flat, weights=shift[:, k] * wt, minlength=n ** 3) for k in range(3)], 1).reshape(n, n, n, 3)
    Wg = np.bincount(flat, weights=wt, minlength=n ** 3).reshape(n, n, n)
    def blur(A):                                                 # a few box passes along each axis (about 3 cells each way)
        for ax in range(3):
            for _ in range(2):
                A = (A + np.roll(A, 1, ax) + np.roll(A, -1, ax)) / 3.0
                sl = [slice(None)] * A.ndim; sl[ax] = 0; A[tuple(sl)] *= 1.5; sl[ax] = -1; A[tuple(sl)] *= 1.5   # roughly undo the wrap at the edges
        return A
    Sb = blur(S); Wb = blur(Wg.astype(np.float64))
    out = T0.copy(); u = valid & (W < 0.999)
    # smooth (trilinear) lookup between grid cells: a plain per-cell lookup left a faint grid of blocks on the surface
    q = np.clip((P[u] - lo) / cell - 0.5, 0, n - 1.0001); i0 = q.astype(int); f = (q - i0).astype(np.float64); i1 = np.minimum(i0 + 1, n - 1)
    sw = np.zeros(len(q)); ssum = np.zeros((len(q), 3))
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                ix = i1[:, 0] if dx else i0[:, 0]; iy = i1[:, 1] if dy else i0[:, 1]; iz = i1[:, 2] if dz else i0[:, 2]
                wgt = (f[:, 0] if dx else 1 - f[:, 0]) * (f[:, 1] if dy else 1 - f[:, 1]) * (f[:, 2] if dz else 1 - f[:, 2])
                sw += Wb[ix, iy, iz] * wgt; ssum += Sb[ix, iy, iz] * wgt[:, None]
    sh = ssum / np.maximum(sw, 1e-9)[:, None]
    conf = np.clip(sw / (0.25 * float(Wb.max()) + 1e-9), 0, 1) ** 0.5 if Wb.max() > 0 else np.zeros_like(sw)
    k = (conf * (1 - W[u]))[:, None]
    out[u, :3] = np.clip(T0[u][:, :3] + sh * k, 0, 1).astype(np.float32)
    print("h3d_pbr: rest of the model recoloured from its painted neighbours (%d%% of the unpainted surface changed)" % (100.0 * float((conf > 0.2).mean())))
    return out


def swap_image(old, path):
    """the glTF exporter writes an imported picture's ORIGINAL packed bytes, not the changed pixels: so a changed map is
    saved to a file and that file is loaded in its place. Returns the new picture."""
    new = bpy.data.images.load(path, check_existing=False)
    try: new.colorspace_settings.name = old.colorspace_settings.name
    except Exception: pass
    for m in me.materials:
        if m and m.use_nodes:
            for n in m.node_tree.nodes:
                if n.type == 'TEX_IMAGE' and n.image is old: n.image = new
    if old in images: images[images.index(old)] = new
    bpy.data.images.remove(old)
    return new


def swap_base(path):
    global base
    base = swap_image(base, path)


base = base_image()
if match and base is not None:
    if os.path.isfile(match):
        try:
            if match_colours(base, match):                                        # written out now, so the .glb gets the matched colours
                base.filepath_raw = os.path.splitext(dst)[0] + "_albedo.png"; base.file_format = 'PNG'; base.save()
                swap_base(os.path.splitext(dst)[0] + "_albedo.png")
        except Exception as e: print("h3d_pbr: colour match failed (the model keeps its own colours):", e)
    else: print("h3d_pbr: colour match skipped, no picture at", match)

jobs = []
if opts.get('project'): jobs.append((opts['project'], 'front'))
bk = opts.get('back!') or opts.get('back')
if bk:
    if opts.get('back!') or 'back' in (made.get('lb_views') or []): jobs.append((bk, 'back'))
    else: print("h3d_pbr: back picture not painted (this model was not made from a back picture)")
if jobs and base is not None:
    import numpy as np
    try:
        Pos = bake_float('POSITION'); Nrm = bake_float('NORMAL'); valid = Pos[..., 3] > 0.5
        w_, h_ = base.size
        T = np.empty(w_ * h_ * 4, dtype=np.float32); base.pixels.foreach_get(T); T = T.reshape(h_, w_, 4)
        Wsum = np.zeros((h_, w_), np.float32); Csum = np.zeros((h_, w_, 3), np.float32); done = 0
        for p, side in jobs:
            if not os.path.isfile(p): print("h3d_pbr: no picture at", p); continue
            r = project_picture(T, Pos[..., :3], Nrm, valid, p, side)
            if r: Wsum += r[0]; Csum += r[1] * r[0][..., None]; done += 1
        if done:
            Cm = Csum / np.maximum(Wsum, 1e-6)[..., None]; W = np.clip(Wsum, 0, 1)[..., None]
            T0 = recolour_rest(T, W[..., 0], Cm, valid, Pos)
            T[..., :3] = T0[..., :3] * (1 - W) + Cm * W
            base.pixels.foreach_set(T.ravel()); base.update()
            base.filepath_raw = os.path.splitext(dst)[0] + "_albedo.png"; base.file_format = 'PNG'; base.save()
            swap_base(os.path.splitext(dst)[0] + "_albedo.png")
    except Exception as e:
        import traceback; traceback.print_exc(); print("h3d_pbr: painting the pictures on failed (the model keeps its own colours):", e)

if str(opts.get('matte') or '').lower() in ('1', 'yes', 'true', 'on') or made.get('lb_matte') is True:
    # the occlusion / roughness / metal map: in glTF that is R occlusion, G roughness, B metal (all through one picture)
    import numpy as np
    done = False
    for m in me.materials:
        if not (m and m.use_nodes) or done: continue
        b = next((x for x in m.node_tree.nodes if x.type == 'BSDF_PRINCIPLED'), None)
        if b is None: continue
        rough = b.inputs['Roughness']; metal = b.inputs['Metallic']
        src_node = None
        for sock in (rough, metal):
            if sock.is_linked:
                x = sock.links[0].from_node
                for _ in range(4):
                    if x.type == 'TEX_IMAGE': src_node = x; break
                    nxt = [l.from_node for i in x.inputs for l in i.links]
                    if not nxt: break
                    x = nxt[0]
            if src_node: break
        if src_node and src_node.image:
            im = src_node.image; w_, h_ = im.size
            A = np.empty(w_ * h_ * 4, dtype=np.float32); im.pixels.foreach_get(A); A = A.reshape(-1, 4)
            before = (float(A[:, 1].mean()), float(A[:, 2].mean()))
            A[:, 1] = np.maximum(A[:, 1], 0.85); A[:, 2] = 0.0
            im.pixels.foreach_set(A.ravel()); im.update()
            p = os.path.splitext(dst)[0] + "_orm.png"; im.filepath_raw = p; im.file_format = 'PNG'; im.save()
            swap_image(im, p)
            print("h3d_pbr: matte: roughness %.2f -> at least 0.85, metal %.2f -> 0" % before)
        else:
            if not rough.is_linked: rough.default_value = max(rough.default_value, 0.85)
            if not metal.is_linked: metal.default_value = 0.0
            print("h3d_pbr: matte: no roughness map, plain values set")
        done = True

def level_prop():
    """stand a tilted prop up straight (level=1), then on the ground again at its real height; writes frame.json"""
    import json, time
    import numpy as np
    from mathutils import Matrix
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import h3d_level
    state = os.path.dirname(os.path.abspath(src)); name = os.path.basename(state)
    rec = {'by': 'h3d_pbr', 'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'level_deg': [0.0, 0.0, 0.0]}
    fix = h3d_level.prop_fix(name, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'Unity', 'prop_fix.txt'))
    if fix:
        rec['why'] = 'prop_fix.txt says ' + fix + (' (left to Unity)' if fix == 'manual' else '')
        print("h3d_pbr: level: %s in prop_fix.txt, not levelled here" % fix)
    else:
        me.calc_loop_triangles()
        V = np.empty(len(me.vertices) * 3); me.vertices.foreach_get('co', V); V = V.reshape(-1, 3)
        T = np.empty(len(me.loop_triangles) * 3, np.int64); me.loop_triangles.foreach_get('vertices', T)
        R, tilt, flat, why = h3d_level.decide(V[T.reshape(-1, 3)])
        rec.update(tilt_deg=round(tilt, 2), flat_share=round(flat, 4), why=why)
        print("h3d_pbr: level: top tilted %.1f deg (flat %.0f%%) - %s" % (tilt, 100 * flat, why))
        if R is not None:
            c = V.mean(axis=0)
            M = Matrix.Translation(Vector(c)) @ Matrix([list(r) for r in R]).to_4x4() @ Matrix.Translation(Vector(-c))
            me.transform(M); me.update()
            # on the ground again (bottom centre at 0,0,0) and at the real height, like at the start
            V = np.empty(len(me.vertices) * 3); me.vertices.foreach_get('co', V); V = V.reshape(-1, 3)
            lo2, hi2 = V.min(axis=0), V.max(axis=0)
            k = (height / max(hi2[2] - lo2[2], 1e-6)) if height else 1.0
            off2 = np.array(((lo2[0] + hi2[0]) / 2, (lo2[1] + hi2[1]) / 2, lo2[2]))
            V = (V - off2) * k; me.vertices.foreach_set('co', V.ravel()); me.update()
            rec['level_deg'] = h3d_level.euler_xyz_deg(R)
            d2 = (hi2 - lo2) * k
            print("h3d_pbr: level: turned %s deg (XYZ), now %.2f x %.2f x %.2f m" % (rec['level_deg'], d2[0], d2[1], d2[2]))
    try:
        with open(os.path.join(state, 'frame.json'), 'w', encoding='utf-8') as f: json.dump(rec, f, indent=1)
    except OSError as e: print("h3d_pbr: level: frame.json not written:", e)

if str(opts.get('level') or '').lower() in ('1', 'yes', 'true', 'on'):
    try: level_prop()
    except Exception as e:
        import traceback; traceback.print_exc(); print("h3d_pbr: levelling failed (the model is saved as it came):", e)

bpy.ops.object.select_all(action='DESELECT'); obj.select_set(True)
bpy.ops.export_scene.gltf(filepath=dst, export_format='GLB', use_selection=True)
print("h3d_pbr: saved", dst, "(%.1f MB)" % (os.path.getsize(dst) / 1048576.0))
if clean != dst: shutil.copyfile(dst, clean); print("h3d_pbr: saved", clean)

# Unity does not read .glb: a .fbx goes next to it. The textures are written out as files first (the FBX writer can
# only pack textures that exist on disk); the base colour is <out>_albedo.png, like every other textured asset here.
fbx = os.path.splitext(dst)[0] + ".fbx"
try:
    def feeds(im, kinds):
        """does this picture's texture node lead (maybe through a few nodes) into a node of one of these kinds?"""
        for m in me.materials:
            if not (m and m.use_nodes): continue
            for n in m.node_tree.nodes:
                if n.type == 'TEX_IMAGE' and n.image is im:
                    todo = [l.to_node for o in n.outputs for l in o.links]; seen = 0
                    while todo and seen < 20:
                        x = todo.pop(); seen += 1
                        if x.type in kinds: return True
                        todo += [l.to_node for o in x.outputs for l in o.links]
        return False
    stem = os.path.splitext(dst)[0]; k = 0
    for im in images:
        k += 1
        if im is base: p = stem + "_albedo.png"
        elif feeds(im, ('NORMAL_MAP',)): p = stem + "_normal.png"
        elif feeds(im, ('SEPARATE_COLOR', 'SEPRGB', 'SEPARATE_RGB')): p = stem + "_orm.png"
        else: p = stem + "_map%d.png" % k
        im.filepath_raw = p; im.file_format = 'PNG'; im.save(); im.name = os.path.basename(p)
        if p.endswith("_orm.png"):
            # Unity: HDRP mask map (R metallic, G occlusion, B detail mask, A smoothness); URP's metallic map reads R and A
            try:
                import numpy as np
                w_, h_ = im.size; A = np.empty(w_ * h_ * 4, dtype=np.float32); im.pixels.foreach_get(A); A = A.reshape(-1, 4)
                Mk = np.empty_like(A); Mk[:, 0] = A[:, 2]; Mk[:, 1] = A[:, 0]; Mk[:, 2] = 0.0; Mk[:, 3] = 1.0 - A[:, 1]
                mi = bpy.data.images.new("mask", w_, h_, alpha=True); mi.pixels.foreach_set(Mk.ravel())
                mi.filepath_raw = stem + "_mask.png"; mi.file_format = 'PNG'; mi.save(); bpy.data.images.remove(mi)
                print("h3d_pbr: saved", stem + "_mask.png")
            except Exception as e: print("h3d_pbr: could not write the mask map:", e)
    bpy.ops.export_scene.fbx(filepath=fbx, use_selection=True, add_leaf_bones=False, bake_anim=False,
                             axis_forward='-Z', axis_up='Y', path_mode='COPY', embed_textures=True)
    print("h3d_pbr: saved", fbx)
except Exception as e:
    print("h3d_pbr: could not write the .fbx:", e)
    raise      # Nov 22 (audit S7): a missing .fbx must fail the step - Unity reads the .fbx, not the .glb
for x in extra:
    shutil.copyfile(dst, x)
    if os.path.isfile(fbx): shutil.copyfile(fbx, os.path.splitext(x)[0] + ".fbx")
    for suf in ("_albedo.png", "_normal.png", "_mask.png", "_orm.png"):
        if os.path.isfile(os.path.splitext(dst)[0] + suf): shutil.copyfile(os.path.splitext(dst)[0] + suf, os.path.splitext(x)[0] + suf)
    print("h3d_pbr: saved", x)

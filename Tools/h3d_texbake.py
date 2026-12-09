# h3d_texbake.py - paints a model from its pictures (front, plus back/left/right next to it) into a clean texture,
# keeping the model's shape, skeleton and skin weights. Used to fix a textured character (no white holes, no torn
# seams) and to RE-SKIN the shared human body: new pictures of a new person in the same pose -> same body, new look.
#
#   blender.exe -b --factory-startup --python h3d_texbake.py -- in.glb front.png out_basename [size=2048]
# writes out_basename.glb, out_basename.fbx and out_basename_albedo.png.
#
# How it differs from h3d_texmesh.py (which gives every triangle ONE picture and copies from it):
#  - the model gets a proper UV unwrap, and every texel is coloured from every picture that really sees it,
#    blended by how squarely it faces that camera (so seams between pictures fade instead of tearing);
#  - a picture only counts where the texel is visible in it (a depth test per view: the inner arm hidden behind
#    the body in the side picture is not painted with the body) and inside the drawn outline (no white);
#  - anything no picture sees (armpits, soles) is filled from the nearest painted surface, never left white.
import os, sys, math, bpy, bmesh
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from h3d_project import load_picture as _load_picture, fit_view, _bbox
def _fill_holes(mask):
    # white parts INSIDE the drawing (white spots on a cap, white gloves, eye shines) read as background in the cut-out;
    # anything the outside background can't reach is part of the object
    out = np.zeros_like(mask); out[0, :] = ~mask[0, :]; out[-1, :] = ~mask[-1, :]; out[:, 0] = ~mask[:, 0]; out[:, -1] = ~mask[:, -1]
    free = ~mask
    for _ in range(4000):
        g = out | (np.roll(out, 1, 0) | np.roll(out, -1, 0) | np.roll(out, 1, 1) | np.roll(out, -1, 1)) & free
        if (g == out).all(): break
        out = g
    filled = ~out
    print("h3d_texbake: %d px of white inside the drawing kept as part of it" % int((filled & ~mask).sum()))
    return filled
def load_picture(path):
    if OPT.get('holes', '1' if (MOSAIC or WARP) else '0') == '1':
        rgb, m = _load_picture_up(path); return rgb, _fill_holes(m)
    return _load_picture_up(path)
def _load_picture_up(path):
    if UPSCALE <= 1: return _load_picture(path)
    import tempfile
    im = bpy.data.images.load(path); w, h = im.size
    im.scale(w * UPSCALE, h * UPSCALE)          # Blender's own resample
    px = np.array(im.pixels[:], np.float32).reshape(h * UPSCALE, w * UPSCALE, im.channels)
    k = np.array([1, 4, 6, 4, 1], np.float32) / 16   # light unsharp mask
    bl = px.copy()
    for ax in (0, 1): bl = sum(np.roll(bl, i - 2, ax) * k[i] for i in range(5))
    px[:, :, :3] = np.clip(px[:, :, :3] + 0.6 * (px[:, :, :3] - bl[:, :, :3]), 0, 1)
    im.pixels.foreach_set(px.ravel())
    tmp = os.path.join(tempfile.gettempdir(), 'texbake_up_' + os.path.basename(path))
    im.filepath_raw = tmp; im.file_format = 'PNG'; im.save(); bpy.data.images.remove(im)
    return _load_picture(tmp)

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if len(argv) < 3:
    print("usage: blender -b --factory-startup --python h3d_texbake.py -- in.glb front.png out_basename [size]"); sys.exit(1)
src, front, dst = argv[0], argv[1], os.path.abspath(argv[2])
S = int(argv[3]) if len(argv) > 3 and '=' not in argv[3] else 2048
SIDE_TRUST = float(argv[4]) if len(argv) > 4 and '=' not in argv[4] else 0.2
# key=value options after the numbers (Dec 8, blender-paint chat; all off by default so the old chains stay the same):
#   warp=1     line-up guide: every picture is bent onto the model's own outline as that camera sees it, row by row
#              (left and right edge of the drawn object moved onto the model's edges), so spots, eyes and stripes in the
#              back/side pictures land on the same place on the mesh as in the front one: no doubled spots
#   upscale=2  pictures enlarged 2x (Lanczos + a light unsharp mask) before projecting: smooth, crisp edges, no stair steps
#   sharpen=0.6  unsharp mask on the finished texture (0 = off)
#   ink=6      the drawn black outline is cut off the pictures (mask shrunk by this many pixels), so it is never smeared
#              over the surface where a camera looks at it edge-on (the dark stripe over the top of a cap)
#   mosaic=1   every patch of the surface takes its colour from ONE picture (no see-through double spots where two
#              pictures disagree); the seams between pictures are walked to where the two pictures agree, so a spot is
#              not cut in half; a one-triangle feather hides the seam
#   (mosaic extras) frontlock=0.45 the front picture alone paints what faces it at least this squarely (the face);
#              island=0.01 patches of one picture smaller than this share of the surface go to the picture around them;
#              seam=1.2 how hard seams are pushed to where pictures agree; holes=1 (on with warp/mosaic) white inside a
#              drawing (spots, shines) counts as drawing; debug=1 paints which picture won (front red, back green,
#              left blue, right yellow)
#   graze=0.3  a picture does not paint surface it sees more edge-on than this (0..1, facing towards the camera)
OPT = dict(a.split('=', 1) for a in argv[3:] if '=' in a)
WARP = OPT.get('warp', '0') == '1'; INK = int(OPT.get('ink', 0)); GRAZE = float(OPT.get('graze', 0)); UPSCALE = int(OPT.get('upscale', 1)); SHARPEN = float(OPT.get('sharpen', 0)); MOSAIC = OPT.get('mosaic', '0') == '1'
SHARP = float(argv[5]) if len(argv) > 5 and '=' not in argv[5] else 8.0      # how strongly the picture that faces a spot best wins (higher = less ghosting)
pdir = os.path.dirname(os.path.abspath(front))
def find(n):
    p = os.path.join(pdir, n); return p if os.path.isfile(p) else None
back, left, right = find('back.png'), find('left.png'), find('right.png')
top = find('top.png')   # optional 5th picture looking straight down, picture top = the model's back

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
arm = next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)
# the glTF importer adds a display shape for the bones (an "Icosphere" mesh): it is not part of the model
if arm:
    shapes = {pb.custom_shape for pb in arm.pose.bones if pb.custom_shape}
    for o in list(bpy.context.scene.objects):
        if o in shapes or (o.type == 'MESH' and o.parent is None and not o.data.materials and o.name.startswith('Icosphere')):
            bpy.data.objects.remove(o, do_unlink=True)
meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
for o in bpy.context.scene.objects: o.select_set(False)
for o in meshes: o.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
if len(meshes) > 1: bpy.ops.object.join()
obj = bpy.context.view_layer.objects.active
me = obj.data

# ---- a fresh UV unwrap (the skeleton and skin weights do not care about UVs) ----
for uv in list(me.uv_layers): me.uv_layers.remove(uv)
me.uv_layers.new(name="UVMap")
bpy.ops.object.mode_set(mode='EDIT')
bpy.ops.mesh.select_all(action='SELECT')
bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=0.004, scale_to_bounds=True)
bpy.ops.object.mode_set(mode='OBJECT')

# ---- geometry in world space (the rest pose) ----
Mw = np.array(obj.matrix_world)
V = np.array([v.co[:] for v in me.vertices]); V = V @ Mw[:3, :3].T + Mw[:3, 3]
me.calc_loop_triangles()
tris = np.array([t.vertices[:] for t in me.loop_triangles])
tloops = np.array([t.loops[:] for t in me.loop_triangles])
UV = np.zeros((len(me.loops), 2)); me.uv_layers.active.data.foreach_get("uv", UV.ravel())
FN = np.cross(V[tris[:, 1]] - V[tris[:, 0]], V[tris[:, 2]] - V[tris[:, 0]])
FN /= np.maximum(np.linalg.norm(FN, axis=1, keepdims=True), 1e-12)
size = np.ptp(V, axis=0).max()
print("h3d_texbake: %d triangles, %s" % (len(tris), "skeleton kept" if arm else "no skeleton"))

# ---- the views: same placement rules as h3d_texmesh ----
frgb, fmask = load_picture(front)
to_front, report = fit_view(V, fmask)
axis, flip, hmin, hmax, zmin, zmax = to_front.view
depth = 1 - axis
front_sign = (-1 if not flip else 1) if axis == 0 else (1 if not flip else -1)
left_sign = 1 if not flip else -1
print("h3d_texbake:", report)
s_all = V[:, depth] * front_sign; smin, smax = s_all.min(), s_all.max()
def u_width(p):
    u = (p[:, axis] - hmin) / max(hmax - hmin, 1e-9); return 1 - u if flip else u
def u_depth(p): return (smax - p[:, depth] * front_sign) / max(smax - smin, 1e-9)
def v_height(p): return (zmax - p[:, 2]) / max(zmax - zmin, 1e-9)
views = []          # (name, rgb, mask, p -> (x, y) picture pixels as floats, unit vector pointing at that camera)
def add(name, path, ufun, toward, vfun=None):
    rgb, mask = (frgb, fmask) if path == front else load_picture(path)
    x0, x1, y0, y1 = _bbox(mask)
    vf = vfun or v_height
    f = lambda p, x0=x0, x1=x1, y0=y0, y1=y1, ufun=ufun, vf=vf: (x0 + ufun(p) * (x1 - x0), y0 + vf(p) * (y1 - y0))
    views.append((name, rgb, mask, f, toward))
d_front = np.zeros(3); d_front[depth] = front_sign
d_left = np.zeros(3); d_left[axis] = left_sign
add('front', front, u_width, d_front)
if back: add('back', back, lambda p: 1 - u_width(p), -d_front)
if left: add('left', left, u_depth, d_left)
if right: add('right', right, lambda p: 1 - u_depth(p), -d_left)
if top: add('top', top, u_width, np.array([0.0, 0.0, 1.0]), lambda p: (p[:, depth] * front_sign - smin) / max(smax - smin, 1e-9))
print("h3d_texbake: pictures - %s" % ", ".join(v[0] for v in views))

def raster(P2, vals, W, H, zbuf=None):
    """P2: Tx3x2 pixel coords, vals: Tx3xK. Returns (pixel index list, interpolated values) for every covered pixel,
    or, with zbuf (HxW, filled with -inf), keeps the largest value (vals Tx3x1 = nearness to the camera)."""
    idx_out, val_out = [], []
    for t in range(len(P2)):
        p = P2[t]
        xa, ya = np.floor(p.min(0)).astype(int); xb, yb = np.ceil(p.max(0)).astype(int)
        xa, ya = max(xa, 0), max(ya, 0); xb, yb = min(xb, W - 1), min(yb, H - 1)
        if xb < xa or yb < ya: continue
        xs, ys = np.meshgrid(np.arange(xa, xb + 1) + 0.5, np.arange(ya, yb + 1) + 0.5)
        x, y = xs.ravel(), ys.ravel()
        (x0, y0), (x1, y1), (x2, y2) = p
        den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(den) < 1e-12: continue
        a = ((y1 - y2) * (x - x2) + (x2 - x1) * (y - y2)) / den
        b = ((y2 - y0) * (x - x2) + (x0 - x2) * (y - y2)) / den
        c = 1 - a - b
        ins = (a >= -1e-4) & (b >= -1e-4) & (c >= -1e-4)
        if not ins.any(): continue
        a, b, c = a[ins], b[ins], c[ins]
        v = vals[t]; val = a[:, None] * v[0] + b[:, None] * v[1] + c[:, None] * v[2]
        ix = (y[ins] - 0.5).astype(int) * W + (x[ins] - 0.5).astype(int)
        if zbuf is not None:
            np.maximum.at(zbuf.ravel(), ix, val[:, 0])
        else:
            idx_out.append(ix); val_out.append(val)
    if zbuf is not None: return None
    return np.concatenate(idx_out), np.concatenate(val_out)

# ---- line-up guide (warp=1): bend each picture onto the model's outline seen from that camera ----
def _spans(m):
    rows = m.any(1); l = np.where(rows, m.argmax(1), -1).astype(float)
    r = np.where(rows, m.shape[1] - 1 - m[:, ::-1].argmax(1), -1).astype(float); return l, r, rows
def _smooth(a, ok, n=7):
    out = a.copy(); idx = np.nonzero(ok)[0]
    for i in idx:
        j = idx[(idx >= i - n // 2) & (idx <= i + n // 2)]; out[i] = np.median(a[j])
    return out
if WARP:
    new = []
    for name, rgb, mask, f, toward in views:
        H, W = mask.shape; q = 2; Hq, Wq = H // q + 1, W // q + 1
        zb = np.full((Hq, Wq), -np.inf); px, py = f(V)
        raster(np.stack([px / q, py / q], 1)[tris], (V @ toward)[tris][..., None], Wq, Hq, zbuf=zb)
        sil = np.isfinite(zb)
        sil = np.repeat(np.repeat(sil, q, 0), q, 1)[:H, :W]
        ml, mr, mrow = _spans(sil); pl, pr, prow = _spans(mask)
        ok = mrow & prow & ((mr - ml) > 3) & ((pr - pl) > 3)
        # smooth bend: gain and offset follow a gentle curve over the height (2nd order), never row-by-row jumps,
        # so a face or a spot is moved and stretched as a whole, not torn into strips
        yy = np.arange(H) / H
        if ok.sum() > 20 and (name != 'front' or OPT.get('warpfront') == '1'):
            cg = np.polyfit(yy[ok], ((pr - pl) / np.maximum(mr - ml, 1))[ok], 2)
            gain = np.polyval(cg, yy)
            co_ = np.polyfit(yy[ok], ((pl + pr) / 2 - (ml + mr) / 2 * gain)[ok], 2)
            off = np.polyval(co_, yy)
        else:
            gain = np.ones(H); off = np.zeros(H)
        moved = np.abs(np.where(ok, (pl - ml), 0)).mean() + np.abs(np.where(ok, (pr - mr), 0)).mean()
        print("h3d_texbake: %s lined up on the model outline (edges moved %.1f px on average)" % (name, moved / 2))
        def g(p, f=f, gain=gain, off=off, H=H):
            x, y = f(p); yi = np.clip(np.round(y).astype(int), 0, H - 1)
            return x * gain[yi] + off[yi], y
        new.append((name, rgb, mask, g, toward))
    views = new

# ---- every texel: where it is on the model and which way it faces ----
UVt = UV[tloops] * [S, S]; UVt[..., 1] = S - UVt[..., 1]          # texture rows top first
vals = np.concatenate([V[tris], np.repeat(FN[:, None, :], 3, axis=1)], axis=2)
tix, tv = raster(UVt, vals, S, S)
# a texel shared by two triangles (on an edge): keep one
tix, first = np.unique(tix, return_index=True); tv = tv[first]
TP, TN = tv[:, :3], tv[:, 3:]
print("h3d_texbake: %d texels on the model" % len(tix))

# ---- colour from each view, weighted, with a depth test ----
acc = np.zeros((len(tix), 3)); wsum = np.zeros(len(tix))
per_view = []      # mosaic: texel colour + weight, triangle colour + score, per picture
PC = V[tris].mean(1)
for name, rgb, mask, f, toward in views:
    H, W = mask.shape
    # depth map of the model as this camera sees it, at a quarter of the picture size (enough for the test)
    q = 4; Hq, Wq = H // q + 1, W // q + 1
    zb = np.full((Hq, Wq), -np.inf)
    px, py = f(V); near = V @ toward
    P2 = np.stack([px / q, py / q], 1)[tris]
    raster(P2, near[tris][..., None], Wq, Hq, zbuf=zb)
    tx, ty = f(TP); tnear = TP @ toward
    ix = np.clip((tx / q).astype(int), 0, Wq - 1); iy = np.clip((ty / q).astype(int), 0, Hq - 1)
    # visible = nothing in front of it here (or a neighbouring pixel, to forgive the coarse map)
    zmax_n = zb[iy, ix]
    for dy, dx in ((0, 1), (1, 0), (0, -1), (-1, 0)):
        zmax_n = np.minimum(zmax_n, zb[np.clip(iy + dy, 0, Hq - 1), np.clip(ix + dx, 0, Wq - 1)])
    vis = tnear >= zmax_n - 0.012 * size
    xi = np.clip(tx.round().astype(int), 0, W - 1); yi = np.clip(ty.round().astype(int), 0, H - 1)
    if INK > 0:
        m2 = mask.copy()
        for _ in range(INK):
            m2 = m2 & np.roll(m2, 1, 0) & np.roll(m2, -1, 0) & np.roll(m2, 1, 1) & np.roll(m2, -1, 1)
        inside = m2[yi, xi]
    else:
        inside = mask[yi, xi]
    facing = np.clip(TN @ toward, 0, 1)
    if GRAZE > 0: facing = np.where(facing < GRAZE, 0, facing)
    # the side pictures are the least reliable (the picture AI rarely draws the arms in exactly the model's pose),
    # so they only lead where nothing else sees the surface well
    trust = 1.0 if name in ('front', 'back', 'top') else SIDE_TRUST
    w = (facing ** SHARP + 0.002) * vis * inside * trust
    if GRAZE > 0: w = w * (facing > 0)
    acc += rgb[yi, xi] * w[:, None]; wsum += w
    if MOSAIC:
        cx, cy = f(PC); cn = PC @ toward
        cix = np.clip((cx / q).astype(int), 0, Wq - 1); ciy = np.clip((cy / q).astype(int), 0, Hq - 1)
        czn = zb[ciy, cix]
        for dy, dx in ((0, 1), (1, 0), (0, -1), (-1, 0)):
            czn = np.minimum(czn, zb[np.clip(ciy + dy, 0, Hq - 1), np.clip(cix + dx, 0, Wq - 1)])
        cxi = np.clip(cx.round().astype(int), 0, W - 1); cyi = np.clip(cy.round().astype(int), 0, H - 1)
        cfac = np.clip(FN @ toward, 0, 1)
        cok = (cn >= czn - 0.012 * size) & mask[cyi, cxi] & (cfac > max(GRAZE, 0.05))
        per_view.append((rgb[yi, xi], w, rgb[cyi, cxi], np.where(cok, 1 - cfac, np.inf) / (trust ** 0.5)))
    print("h3d_texbake: %s sees %d%% of the surface" % (name, round(100 * (w > 0.01).mean())))
if MOSAIC and per_view:
    K = len(per_view); T = len(tris)
    Dc = np.stack([pv[3] for pv in per_view], 1)                    # T,K data cost (inf = that picture can't see it)
    Cc = np.stack([pv[2] for pv in per_view], 0)                    # K,T,3 colour at the triangle centre
    L = np.where(np.isfinite(Dc).any(1), np.argmin(np.where(np.isfinite(Dc), Dc, 1e9), 1), 0)
    e = np.concatenate([np.sort(tris[:, [0, 1]], 1), np.sort(tris[:, [1, 2]], 1), np.sort(tris[:, [2, 0]], 1)])
    eid = e[:, 0].astype(np.int64) * (len(V) + 1) + e[:, 1]; tt = np.tile(np.arange(T), 3)
    o = np.argsort(eid, kind='stable'); eid, tt = eid[o], tt[o]; sm = np.nonzero(eid[1:] == eid[:-1])[0]
    EA = np.concatenate([tt[sm], tt[sm + 1]]); EB = np.concatenate([tt[sm + 1], tt[sm]])
    # the front picture owns everything it sees squarely (the face): a side picture's own eye never lands on the cheek
    fi = [v[0] for v in views].index('front')
    flock = np.isfinite(Dc[:, fi]) & (Dc[:, fi] < 1 - float(OPT.get('frontlock', 0.45)))
    Dc[flock] = np.inf; Dc[flock, fi] = 0
    LAM = float(OPT.get('seam', 1.2)); Dfin = np.where(np.isfinite(Dc), Dc, 1e6)
    for it in range(12):
        cost = Dfin.copy()
        for kk in range(K):
            lb = L[EB]
            diff = np.abs(Cc[kk, EA] - Cc[lb, EA]).sum(1) + np.abs(Cc[kk, EB] - Cc[lb, EB]).sum(1)
            pen = np.where(lb == kk, 0.0, LAM * (0.15 + diff))
            np.add.at(cost[:, kk], EA, pen)
        nl = cost.argmin(1); ch = (nl != L).sum(); L = nl
        if ch == 0: break
    # small islands (a patch of one picture inside another's area) are taken over by the picture around them
    tarea = 0.5 * np.linalg.norm(np.cross(V[tris[:, 1]] - V[tris[:, 0]], V[tris[:, 2]] - V[tris[:, 0]]), axis=1)
    order_ = np.argsort(EA, kind='stable'); NA, NB = EA[order_], EB[order_]; nst = np.searchsorted(NA, np.arange(T + 1))
    MINI = float(OPT.get('island', 0.01)) * tarea.sum()
    for rnd in range(3):
        comp = -np.ones(T, np.int64); nc = 0
        for s0 in range(T):
            if comp[s0] >= 0: continue
            st = [s0]; comp[s0] = nc
            while st:
                t0 = st.pop()
                for u in NB[nst[t0]:nst[t0 + 1]]:
                    if comp[u] < 0 and L[u] == L[t0]: comp[u] = nc; st.append(u)
            nc += 1
        carea = np.bincount(comp, weights=tarea, minlength=nc); moved = 0
        for c in np.nonzero(carea < MINI)[0]:
            ts = np.nonzero(comp == c)[0]
            nb = np.concatenate([NB[nst[t0]:nst[t0 + 1]] for t0 in ts]); nb = nb[comp[nb] != c]
            if not len(nb): continue
            votes = np.bincount(L[nb], weights=tarea[nb], minlength=K)
            for kk in np.argsort(-votes):
                if votes[kk] <= 0: break
                if np.isfinite(Dc[ts, kk]).mean() > 0.5: L[ts] = kk; moved += len(ts); break
        if not moved: break
    print("h3d_texbake: mosaic - %s" % ", ".join("%s %d%%" % (views[kk][0], round(100 * (L == kk).mean())) for kk in range(K)))
    onehot = np.eye(K)[L]                                            # T,K
    Wv = np.zeros((len(V), K)); cntv = np.zeros(len(V))
    for c in range(3): np.add.at(Wv, tris[:, c], onehot); np.add.at(cntv, tris[:, c], 1)
    Wv /= np.maximum(cntv, 1)[:, None]
    tix2, wv = raster(UVt, Wv[tris], S, S)
    tix2, first2 = np.unique(tix2, return_index=True); wv = wv[first2]
    pos = np.searchsorted(tix2, tix); pos = np.clip(pos, 0, len(tix2) - 1)
    wv = np.where((tix2[pos] == tix)[:, None], wv[pos], 0)
    acc2 = np.zeros((len(tix), 3)); ws2 = np.zeros(len(tix))
    for kk, (ct, wt, _, _) in enumerate(per_view):
        ww = wv[:, kk] * (wt > 0); acc2 += ct * ww[:, None]; ws2 += ww
    use = ws2 > 0.05
    acc[use] = acc2[use]; wsum[use] = ws2[use]
    if OPT.get('debug') == '1':      # which picture paints where: front red, back green, left blue, right yellow
        dbg = np.array([[1, 0, 0], [0, 0.8, 0], [0, 0.3, 1], [1, 0.9, 0], [0.8, 0, 1]])[:K]
        acc = wv @ dbg; wsum = np.ones(len(tix)); np.save(dst + '_labels.npy', L)
known = wsum > 1e-4
col = np.zeros((len(tix), 3)); col[known] = acc[known] / wsum[known][:, None]
print("h3d_texbake: %d%% of the surface painted from the pictures, %d%% filled in" % (round(100 * known.mean()), round(100 * (~known).mean())))

# ---- fill what no picture saw from the nearest painted spot on the model ----
if (~known).any() and known.any():
    from mathutils.kdtree import KDTree
    kp = np.nonzero(known)[0]; step = max(1, len(kp) // 400000); kp = kp[::step]
    kd = KDTree(len(kp))
    for i, j in enumerate(kp): kd.insert(TP[j], i)
    kd.balance()
    for j in np.nonzero(~known)[0]:
        found = kd.find_n(TP[j], 6)
        if found:
            ws = np.array([1.0 / (d + 1e-4) for _, _, d in found]); cs = np.array([col[kp[i]] for _, i, _ in found])
            col[j] = (cs * ws[:, None]).sum(0) / ws.sum()

# ---- texture: painted texels, then grown outward a few pixels so mipmaps never pull in a border colour ----
tex = np.zeros((S * S, 3)); have = np.zeros(S * S, bool)
tex[tix] = col; have[tix] = True
tex = tex.reshape(S, S, 3); have = have.reshape(S, S)
for _ in range(12):
    a = np.zeros_like(tex); c = np.zeros(have.shape)
    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        a += np.roll(tex, (dy, dx), (0, 1)) * np.roll(have, (dy, dx), (0, 1))[..., None]; c += np.roll(have, (dy, dx), (0, 1))
    g = (~have) & (c > 0); tex[g] = a[g] / c[g][:, None]; have |= g
tex[~have] = col.mean(0)
if SHARPEN > 0:
    k = np.array([1, 4, 6, 4, 1]) / 16; bl = tex.copy()
    for ax in (0, 1): bl = sum(np.roll(bl, i - 2, ax) * k[i] for i in range(5))
    tex = np.clip(tex + SHARPEN * (tex - bl), 0, 1)

img = bpy.data.images.new("albedo", S, S, alpha=True)
img.pixels.foreach_set(np.concatenate([tex[::-1], np.ones((S, S, 1))], 2).astype(np.float32).ravel())
tex_path = dst + "_albedo.png"; os.makedirs(os.path.dirname(tex_path) or '.', exist_ok=True)
img.filepath_raw = tex_path; img.file_format = 'PNG'; img.save()
img.name = os.path.basename(tex_path)

for c in list(me.color_attributes): me.color_attributes.remove(c)
me.materials.clear()
mat = bpy.data.materials.new("skin"); mat.use_nodes = True
nt = mat.node_tree; bsdf = nt.nodes.get("Principled BSDF")
tn = nt.nodes.new("ShaderNodeTexImage"); tn.image = img
nt.links.new(tn.outputs["Color"], bsdf.inputs["Base Color"]); bsdf.inputs["Roughness"].default_value = 0.8
me.materials.append(mat)
for p in me.polygons: p.use_smooth = True

# ---- skin-weight clean-up: arm and hand bones may only move skin near them ----
# The auto-rig let the hands pull on the thighs and the upper arms on the chest, which tore long triangles out of the
# hips when the arms swing. Any arm/hand weight on a vertex far from that bone is moved to the nearest body bone.
if arm:
    from mathutils.geometry import intersect_point_line
    Ma = arm.matrix_world; segs = {b.name: (Ma @ b.head_local, Ma @ b.tail_local) for b in arm.data.bones}
    limb = {n: (0.16 if 'UpperArm' in n else 0.12) for n in segs if ('Arm' in n or 'Hand' in n)}
    core = [n for n in segs if n not in limb and 'Shoulder' not in n]
    gidx = {g.name: g.index for g in obj.vertex_groups}; gname = {g.index: g.name for g in obj.vertex_groups}
    def segdist(p, n):
        h, t = segs[n]; q, f = intersect_point_line(p, h, t); f = max(0.0, min(1.0, f)); return (p - (h + (t - h) * f)).length
    Mo = obj.matrix_world; moved = 0
    for v in me.vertices:
        p = Mo @ v.co
        ds = {n: segdist(p, n) for n in segs if n in gidx}
        best = min(ds.values())
        # a bone may only hold this skin if it is about as close as the closest bone (arms/hands: only if really near)
        for g in list(v.groups):
            n = gname.get(g.group)
            if n not in ds or g.weight <= 0: continue
            far = ds[n] > best + 0.08 or (n in limb and ds[n] > limb[n])
            if far: obj.vertex_groups[g.group].remove([v.index]); moved += 1
        tot = sum(g.weight for g in v.groups if gname.get(g.group) in ds)
        if tot < 1e-4:
            near = min(ds, key=ds.get); obj.vertex_groups[gidx[near]].add([v.index], 1.0, 'REPLACE')
        else:
            for g in v.groups:
                if gname.get(g.group) in ds: g.weight = g.weight / tot
    print("h3d_texbake: skin weights cleaned on %d vertices (arm/hand pull on far-away skin removed)" % moved)
    # where a hand rests on the thigh in the model's pose the mesh is fused: skin there must belong to one or the other,
    # and the few faces joining a hand to a leg are cut, so a swinging arm no longer drags a sheet of skin off the hip
    import bmesh
    chain = lambda n: 'arm' if ('Arm' in n or 'Hand' in n or 'Shoulder' in n) else 'leg' if ('Leg' in n or 'Foot' in n or 'Toes' in n) else 'core'
    dom = {}
    for v in me.vertices:
        tot = {'arm': 0.0, 'leg': 0.0, 'core': 0.0}
        for g in v.groups:
            n = gname.get(g.group)
            if n: tot[chain(n)] += g.weight
        if tot['arm'] > 0 and tot['leg'] > 0:
            drop = 'leg' if tot['arm'] >= tot['leg'] else 'arm'
            for g in list(v.groups):
                n = gname.get(g.group)
                if n and chain(n) == drop: obj.vertex_groups[g.group].remove([v.index])
            keep = sum(g.weight for g in v.groups) or 1.0
            for g in v.groups: g.weight = g.weight / keep
            tot[drop] = 0.0
        dom[v.index] = max(tot, key=tot.get)
    bm = bmesh.new(); bm.from_mesh(me)
    cut = [f for f in bm.faces if len({dom.get(v.index) for v in f.verts} & {'arm', 'leg'}) == 2]
    key = lambda e: tuple(sorted(v.index for v in e.verts))
    was_open = {key(e) for e in bm.edges if e.is_boundary}
    touched = {v for f in cut for v in f.verts}
    bmesh.ops.delete(bm, geom=cut, context='FACES')
    # crumbs: tiny pieces next to the cut that are no longer joined to anything are dropped
    seen, crumbs = set(), []
    for v0 in [v for v in touched if v.is_valid]:
        for f0 in v0.link_faces:
            if f0 in seen: continue
            isl, stack = [], [f0]; seen.add(f0)
            while stack and len(isl) < 60:
                f = stack.pop(); isl.append(f)
                for e in f.edges:
                    for g in e.link_faces:
                        if g not in seen: seen.add(g); stack.append(g)
            if len(isl) < 60 and not stack: crumbs += isl
    if crumbs: bmesh.ops.delete(bm, geom=list(set(crumbs)), context='FACES')
    # close only the holes the cut opened (the thigh where a fingertip rested), coloured like the skin around them
    uvl = bm.loops.layers.uv.active
    new_open = [e for e in bm.edges if e.is_boundary and key(e) not in was_open]
    made = bmesh.ops.holes_fill(bm, edges=new_open, sides=60)['faces'] if new_open else []
    made_set = set(made)
    for f in made:
        # one colour per patch: the UV of a neighbouring skin corner (averaging UVs across islands lands on random texels)
        src = next((l2[uvl].uv.copy() for l in f.loops for l2 in l.vert.link_loops if l2.face not in made_set), None)
        if src is not None:
            for l in f.loops: l[uvl].uv = src
    if made: bmesh.ops.recalc_face_normals(bm, faces=made)
    bm.to_mesh(me); bm.free(); me.update()
    print("h3d_texbake: closed %d small holes left by the cut" % len(made))
    print("h3d_texbake: cut %d faces where a hand touched a leg" % len(cut))

for o in bpy.context.scene.objects: o.select_set(True)
bpy.ops.export_scene.gltf(filepath=dst + ".glb", export_format='GLB')
try:
    bpy.ops.export_scene.fbx(filepath=dst + ".fbx", use_selection=False, add_leaf_bones=False, armature_nodetype='NULL', bake_anim=False,
                             axis_forward='-Z', axis_up='Y', path_mode='COPY', embed_textures=True)
except Exception as e:
    print("h3d_texbake: FBX export failed:", e)
    raise      # Nov 22 (audit S7): a missing .fbx must fail the step - Unity reads the .fbx, not the .glb
print("h3d_texbake: saved %s.glb / .fbx and %s" % (dst, tex_path))

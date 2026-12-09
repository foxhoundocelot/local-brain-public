# h3d_project.py - shared helper: colours a 3D model from the picture it was made from.
# Used by h3d_voxelize.py (coloured voxels) and h3d_gamemesh.py (coloured game mesh). Runs inside Blender.
#
# How it works: Hunyuan builds the model looking at the picture from the front, but which side of the
# model is "the front" isn't stored anywhere. So we flatten the model's outline from each of the 4 sides,
# compare each to the object's outline in the picture, and use the side that matches best. Every point
# then takes the colour of the picture pixel straight in front of it (the back gets the front's colours,
# which works well for trees, rocks, statues and the like).
import bpy
import numpy as np


def _read_px(path):
    img = bpy.data.images.load(path, check_existing=False)
    w, h = img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    bpy.data.images.remove(img)
    return px.reshape(h, w, 4)[::-1]          # Blender stores bottom row first


def mask_file(path):
    """Nov 22 (audit K9/K10): BiRefNet's own mask saved next to the cut (<stem>_mask.png, white = object), when it
    belongs to this picture: not older than it (a redrawn cut never pairs with an old mask). '' when there is none."""
    import os
    m = os.path.splitext(path)[0] + '_mask.png'
    try:
        if os.path.isfile(m) and os.path.getmtime(m) >= os.path.getmtime(path) - 120: return m
    except OSError: pass
    return ''


def load_picture(path):
    """Returns (rgb HxWx3 floats 0-1, top row first, object mask HxW bool)."""
    px = _read_px(path)
    h, w = px.shape[:2]
    rgb = px[:, :, :3].copy()
    mf = mask_file(path); real = None
    if mf:
        m = _read_px(mf)
        if m.shape[:2] == (h, w): real = m[:, :, :3].mean(axis=2) > 0.5
    if real is not None and real.any():
        # Nov 22: the real mask - white or pale parts of the object stay object (the old near-white test made white
        # panels background and repainted them from their neighbours), thin parts are not voted away
        mask = real
        shave = 2
    else:
        # the cut-out sits on pure white (or on transparency); anything near-white is background
        mask = (rgb.min(axis=2) < 0.94) & (px[:, :, 3] > 0.5)
        # keep the biggest part of the mask from being fooled by stray flecks: drop pixels with
        # almost no object neighbours
        k = np.zeros_like(mask, dtype=np.int32)
        for dy in (-2, 0, 2):
            for dx in (-2, 0, 2):
                k += np.roll(np.roll(mask, dy, 0), dx, 1)
        mask &= k >= 4
        shave = 4
    # shave the outline: the cut-out's edge pixels are blended with the white background
    # (a pale fringe), so only trust colours a few pixels inside the object
    core = mask.copy()
    for _ in range(shave):
        core = core & np.roll(core, 1, 0) & np.roll(core, -1, 0) & np.roll(core, 1, 1) & np.roll(core, -1, 1)
    # fill background with the nearest object colour (so points on the outline never pick up white)
    filled = rgb.copy(); have = core.copy()
    for _ in range(600):
        if have.all(): break
        acc = np.zeros_like(filled); cnt = np.zeros(have.shape, np.float32)
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            hv = np.roll(have, (dy, dx), (0, 1)); fv = np.roll(filled, (dy, dx), (0, 1))
            acc += fv * hv[..., None]; cnt += hv
        grow = (~have) & (cnt > 0)
        filled[grow] = acc[grow] / cnt[grow][:, None]
        have = have | grow
    return filled, mask


def _bbox(mask):
    ys, xs = np.nonzero(mask)
    return xs.min(), xs.max(), ys.min(), ys.max()


KNOWN_FRONT_ENGINES = ('triposg', 'pixal3d', 'pixal3d-mv', 'trellis2')
def glb_engine(path):
    """the lb_engine stamp the panel writes into raw.glb's asset.extras (89t / 89z), '' when there is none (Hunyuan, old)"""
    import json, struct
    try:
        with open(path, 'rb') as f:
            h = f.read(20)
            if h[:4] != b'glTF': return ''
            n = struct.unpack('<I', h[12:16])[0]
            return str(((json.loads(f.read(n)).get('asset') or {}).get('extras') or {}).get('lb_engine') or '')
    except (OSError, ValueError): return ''
def known_front(model_path):
    """Nov 22 (audit K2): engines that always put the pictured front on glTF +Z = Blender -Y. For their models the front
    is NOT guessed from the outline (that guess turned the TripoSG care station 90 deg and painted the front picture on
    its side, and mirrored back.png colours onto the front). Looks at the model, then raw.glb in the same folder (the
    state folder: clean.glb lives next to raw.glb). Returns (0, False) = picture-right is +X, front on -Y, else None."""
    import os
    for p in (model_path, os.path.join(os.path.dirname(os.path.abspath(model_path)), 'raw.glb')):
        e = glb_engine(p)
        if e: return (0, False) if e in KNOWN_FRONT_ENGINES else None
    return None
def fit_view(points, mask, free=False, fixed=None):
    """points: Nx3 (Blender, Z up). Returns a function Nx3 -> (img x, img y) arrays, plus a report.
    free=True also tries three-quarter camera angles (the picture AI often draws boxy props from a corner,
    slightly above) and uses one when it matches the outline clearly better than the four straight sides.
    fixed=(axis, flip) (Nov 22): the front side is known (known_front) - no straight-side search, and three-quarter
    angles only within 60 degrees of that front."""
    x0, x1, y0, y1 = _bbox(mask)
    G = 64
    target = mask[y0:y1 + 1, x0:x1 + 1]
    ty = (np.arange(G) * (target.shape[0] - 1) / (G - 1)).astype(int)
    tx = (np.arange(G) * (target.shape[1] - 1) / (G - 1)).astype(int)
    target = target[np.ix_(ty, tx)]
    zmin, zmax = points[:, 2].min(), points[:, 2].max()
    best = None
    sample = points[:: max(1, len(points) // 200000)]
    for axis in ((fixed[0],) if fixed else (0, 1)):          # horizontal axis of the picture = model X or model Y
        hmin, hmax = points[:, axis].min(), points[:, axis].max()
        for flip in ((fixed[1],) if fixed else (False, True)):
            u = (sample[:, axis] - hmin) / max(hmax - hmin, 1e-9)
            if flip: u = 1 - u
            v = (zmax - sample[:, 2]) / max(zmax - zmin, 1e-9)
            sil = np.zeros((G, G), bool)
            sil[np.clip((v * (G - 1)).round().astype(int), 0, G - 1),
                np.clip((u * (G - 1)).round().astype(int), 0, G - 1)] = True
            # thicken a little - the samples are points, not filled faces
            sil = sil | np.roll(sil, 1, 0) | np.roll(sil, -1, 0) | np.roll(sil, 1, 1) | np.roll(sil, -1, 1)
            iou = (sil & target).sum() / max((sil | target).sum(), 1)
            if best is None or iou > best[0]:
                best = (iou, axis, flip, hmin, hmax)
    iou, axis, flip, hmin, hmax = best

    def to_pixels(p):
        u = (p[:, axis] - hmin) / max(hmax - hmin, 1e-9)
        if flip: u = 1 - u
        v = (zmax - p[:, 2]) / max(zmax - zmin, 1e-9)
        return (x0 + u * (x1 - x0)).round().astype(int), (y0 + v * (y1 - y0)).round().astype(int)

    side = ("X" if axis == 0 else "Y") + (" mirrored" if flip else "")
    to_pixels.view = (axis, flip, hmin, hmax, zmin, zmax)
    to_pixels.free = None
    report = "picture matched to model side %s (outline match %.0f%%)%s" % (side, iou * 100, ' - front known from the 3D engine, not guessed' if fixed else '')
    if not free: return to_pixels, report

    # ---- three-quarter views: camera swung round the object (az) and raised (el) ----
    def cam(az, el):
        a, e = np.radians(az), np.radians(el)
        right = np.array([-np.sin(a), np.cos(a), 0.0])
        up = np.array([-np.sin(e) * np.cos(a), -np.sin(e) * np.sin(a), np.cos(e)])
        return right, up
    def score(az, el):
        right, up = cam(az, el)
        x = sample @ right; y = sample @ up
        u = (x - x.min()) / max(np.ptp(x), 1e-9); v = (y.max() - y) / max(np.ptp(y), 1e-9)
        sil = np.zeros((G, G), bool)
        sil[np.clip((v * (G - 1)).round().astype(int), 0, G - 1), np.clip((u * (G - 1)).round().astype(int), 0, G - 1)] = True
        sil = sil | np.roll(sil, 1, 0) | np.roll(sil, -1, 0) | np.roll(sil, 1, 1) | np.roll(sil, -1, 1)
        return (sil & target).sum() / max((sil | target).sum(), 1)
    if fixed:     # the camera that sees the known front straight on, +-60 deg (cam(az): right = (-sin az, cos az, 0))
        c0 = {(0, False): 270, (0, True): 90, (1, False): 0, (1, True): 180}[(fixed[0], bool(fixed[1]))]   # (0, False) = camera at -Y
        azs = [(c0 + d) % 360 for d in range(-60, 61, 15)]
    else: azs = list(range(0, 360, 15))
    bestf = max(((score(az, el), az, el) for az in azs for el in (0, 10, 20, 30)), key=lambda t: t[0])
    bestf = max([bestf] + [(score(bestf[1] + d, bestf[2] + e), bestf[1] + d, bestf[2] + e)
                           for d in (-7, 0, 7) for e in (-5, 0, 5)], key=lambda t: t[0])
    fi, az, el = bestf
    if fi < iou + 0.05: return to_pixels, report          # the straight side view is as good: keep it
    right, up = cam(az, el)
    X = points @ right; Y = points @ up
    xa, xb, ya, yb = X.min(), X.max(), Y.min(), Y.max()
    def to_pixels_free(p):
        u = (p @ right - xa) / max(xb - xa, 1e-9); v = (yb - p @ up) / max(yb - ya, 1e-9)
        return (x0 + u * (x1 - x0)).round().astype(int), (y0 + v * (y1 - y0)).round().astype(int)
    to_pixels_free.view = to_pixels.view
    to_pixels_free.free = (az, el)
    return to_pixels_free, "picture matched to a three-quarter view (turned %d deg, raised %d deg, outline match %.0f%% vs %.0f%% straight-on)" % (az, el, fi * 100, iou * 100)


def _box_blur(img, r):
    if r < 1: return img
    out = img.copy()
    for axis in (0, 1):
        c = np.cumsum(np.pad(out, [(r + 1, r) if a == axis else (0, 0) for a in range(3)], mode='edge'), axis=axis)
        hi = np.take(c, np.arange(2 * r + 1, c.shape[axis]), axis=axis)
        lo = np.take(c, np.arange(0, c.shape[axis] - 2 * r - 1), axis=axis)
        out = (hi - lo) / (2 * r + 1)
    return out


def colours_for(points, picture_path, cell=None, back_path=None, normals=None, fixed=None):
    """cell = voxel size in model units: each point then gets the average colour of the patch of
    picture one voxel covers, instead of a single noisy pixel.
    back_path = optional picture of the BACK of the object (same white background). If not given, a file
    called back.png next to the front picture is used when it exists. Points on the back half of the model
    then take their colour from it, with a soft blend across the sides."""
    import os
    rgb, mask = load_picture(picture_path)
    if back_path is None:
        cand = os.path.join(os.path.dirname(os.path.abspath(picture_path)), 'back.png')
        back_path = cand if os.path.isfile(cand) else None
    to_pixels, report = fit_view(points, mask, free=not back_path, fixed=fixed)

    def blurred(img, msk, tp):
        if not cell: return img
        a, b = tp(np.array([[0, 0, 0], [cell, cell, cell]], float))
        return _box_blur(img, int(max(abs(a[1] - a[0]), abs(b[1] - b[0]), 1) // 2))

    def sample(img, tp):
        px, py = tp(points)
        h, w = img.shape[:2]
        return img[np.clip(py, 0, h - 1), np.clip(px, 0, w - 1)]

    cols = sample(blurred(rgb, mask, to_pixels), to_pixels)

    if normals is not None and not back_path:
        # sides of the model the picture never saw: a soft blurred version of the picture instead of
        # sharp detail smeared through from the visible side (which looks like shattered glass)
        if to_pixels.free:
            a, e = np.radians(to_pixels.free[0]), np.radians(to_pixels.free[1])
            toward = np.array([np.cos(e) * np.cos(a), np.cos(e) * np.sin(a), np.sin(e)])
        else:
            axis, flip = to_pixels.view[0], to_pixels.view[1]
            toward = np.zeros(3); toward[1 - axis] = (-1 if not flip else 1) if axis == 0 else (1 if not flip else -1)
        facing = normals @ toward                                   # +1 looks at the camera, -1 looks away
        x0, x1, y0, y1 = _bbox(mask)
        soft = sample(_box_blur(rgb, max(2, int(0.05 * max(x1 - x0, y1 - y0)))), to_pixels)
        w = np.clip((0.15 - facing) / 0.3, 0, 1)[:, None]           # blend across faces seen edge-on
        cols = cols * (1 - w) + soft * w
        report += "; hidden sides softened"

    if back_path:
        brgb, bmask = load_picture(back_path)
        axis, flip, hmin, hmax, zmin, zmax = to_pixels.view
        x0, x1, y0, y1 = _bbox(bmask)
        def to_back(p):
            u = (p[:, axis] - hmin) / max(hmax - hmin, 1e-9)
            if flip: u = 1 - u
            u = 1 - u                                   # seen from behind: left and right swap
            v = (zmax - p[:, 2]) / max(zmax - zmin, 1e-9)
            return (x0 + u * (x1 - x0)).round().astype(int), (y0 + v * (y1 - y0)).round().astype(int)
        bcols = sample(blurred(brgb, bmask, to_back), to_back)
        # which way the model faces (glTF front = +Z = Blender -Y; checked on the ramen cart's stools)
        depth = 1 - axis
        front_sign = (-1 if not flip else 1) if axis == 0 else (1 if not flip else -1)
        d = points[:, depth]
        t = (d - (d.min() + d.max()) / 2) / max((d.max() - d.min()) / 2, 1e-9) * front_sign   # +1 front, -1 back
        w_back = np.clip((0.15 - t) / 0.3, 0, 1)[:, None]                                       # blend over the middle
        cols = cols * (1 - w_back) + bcols * w_back
        report += "; back colours from %s" % os.path.basename(back_path)
    return cols, report


def palette(colours, k=32, iters=12, seed=1):
    """Reduce colours (Nx3, 0-1) to k palette colours. Returns (palette kx3, index per colour)."""
    rng = np.random.default_rng(seed)
    pts = colours.astype(np.float32)
    samp = pts[rng.choice(len(pts), min(len(pts), 60000), replace=False)]
    cent = samp[rng.choice(len(samp), min(k, len(samp)), replace=False)].copy()
    for _ in range(iters):
        d = ((samp[:, None, :] - cent[None, :, :]) ** 2).sum(2)
        lab = d.argmin(1)
        for i in range(len(cent)):
            sel = samp[lab == i]
            if len(sel): cent[i] = sel.mean(0)
    idx = np.empty(len(pts), np.int32)
    for s in range(0, len(pts), 50000):
        d = ((pts[s:s + 50000, None, :] - cent[None, :, :]) ** 2).sum(2)
        idx[s:s + 50000] = d.argmin(1)
    return cent, idx

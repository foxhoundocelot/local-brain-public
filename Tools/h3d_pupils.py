# h3d_pupils.py - eye directions for the clerk-style faces (big white eyes, small dark pupils), no AI.
#   python h3d_pupils.py face.png out_prefix [amount]
# Finds both eye whites, finds the dark pupil inside each, and slides the pupils inside the eye opening:
# writes out_prefix_look_left.png, _look_right, _look_up, _look_down, _look_up_left, _look_up_right, _look_down_left,
# _look_down_right and out_prefix_eyes.png (a debug picture with the masks). Everything outside the eyes is untouched.
# Needs only numpy and PIL (runs on ComfyUI's Python on the Dell). "left" = toward the left edge of the picture.
import sys, json
import numpy as np
from PIL import Image, ImageFilter
from collections import deque


def label(mask):
    """4-connected components; returns (labels, sizes)"""
    h, w = mask.shape; lab = np.zeros((h, w), np.int32); sizes = [0]; n = 0
    ys, xs = np.nonzero(mask)
    for y0, x0 in zip(ys, xs):
        if lab[y0, x0]: continue
        n += 1; q = deque([(y0, x0)]); lab[y0, x0] = n; c = 0
        while q:
            y, x = q.popleft(); c += 1
            for yy, xx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= yy < h and 0 <= xx < w and mask[yy, xx] and not lab[yy, xx]:
                    lab[yy, xx] = n; q.append((yy, xx))
        sizes.append(c)
    return lab, np.array(sizes)


def fill_rows_cols(m):
    """cheap 'convex-ish' fill: fill each row and each column between its first and last pixel, keep the intersection"""
    r = np.zeros_like(m); c = np.zeros_like(m)
    for y in np.nonzero(m.any(1))[0]:
        xs = np.nonzero(m[y])[0]; r[y, xs[0]:xs[-1] + 1] = True
    for x in np.nonzero(m.any(0))[0]:
        ys = np.nonzero(m[:, x])[0]; c[ys[0]:ys[-1] + 1, x] = True
    return r


def find_eyes(rgb):
    h, w, _ = rgb.shape; f = rgb.astype(np.float32)
    lum = f.mean(2); sat = f.max(2) - f.min(2)
    # eye whites: the most colourless part of the face (can be shaded grey). The limits follow this character's skin, so pale
    # or grey-skinned characters still work: whites must be clearly less coloured than the skin (and brighter, if the skin is pale)
    sk = (slice(int(h * 0.50), int(h * 0.62)), slice(int(w * 0.36), int(w * 0.64)))
    ok = lum[sk] > 100
    skin_sat = float(np.median(sat[sk][ok])) if ok.sum() > 50 else 60.0; skin_lum = float(np.median(lum[sk][ok])) if ok.sum() > 50 else 170.0
    sat_lim = min(28.0, max(5.0, skin_sat * 0.5))
    lum_lim = 105.0 if skin_sat >= 30 else max(105.0, skin_lum + 4)
    white = (lum > lum_lim) & (sat < sat_lim)
    white[:int(h * 0.15)] = False; white[int(h * 0.62):] = False      # eyes sit in the upper-middle of a head-and-shoulders crop
    white[:, :int(w * 0.12)] = False; white[:, int(w * 0.88):] = False
    S = 4; small = white[::S, ::S]                                          # label at 1/4 size (fast enough in pure Python)
    lab, sizes = label(small)
    cands = []
    for i in range(1, len(sizes)):
        if sizes[i] < 40: continue
        ys, xs = np.nonzero(lab == i)
        bw, bh = np.ptp(xs) + 1, np.ptp(ys) + 1
        if bw < 6 or bw > small.shape[1] * 0.35 or bh > bw * 1.6: continue
        cands.append((sizes[i], i, xs.mean(), ys.mean()))
    cands.sort(reverse=True)
    best = None
    for a in range(min(6, len(cands))):                                     # two blobs of similar size, side by side, same height
        for b in range(a + 1, min(6, len(cands))):
            sa, ia, xa, ya = cands[a]; sb, ib, xb, yb = cands[b]
            if min(sa, sb) / max(sa, sb) < 0.45 or abs(ya - yb) > 12 or abs(xa - xb) < 15: continue
            if not best or sa + sb > best[0]: best = (sa + sb, ia, ib)
    if not best: raise RuntimeError('could not find two eyes')
    eyes = []
    for i in best[1:]:
        ys, xs = np.nonzero(lab == i)
        x0, x1, y0, y1 = xs.min() * S - 8, (xs.max() + 1) * S + 8, ys.min() * S - 24, (ys.max() + 1) * S + 8
        x0, y0 = max(0, x0), max(0, y0); x1, y1 = min(w, x1), min(h, y1)
        wm = np.zeros((h, w), bool); wm[y0:y1, x0:x1] = white[y0:y1, x0:x1]
        lab2, s2 = label(wm[y0:y1, x0:x1]); k = 1 + int(np.argmax(s2[1:]))
        blob = lab2 == k
        k_px = max(9, int((x1 - x0) * 0.45) | 1)                            # closing swallows the pupil sitting in the white
        pad = k_px + 2                                                     # pad, or the fill sticks to the crop edge (rectangles)
        im = Image.fromarray((np.pad(blob, pad) * 255).astype(np.uint8))
        closed = (np.array(im.filter(ImageFilter.MaxFilter(k_px)).filter(ImageFilter.MinFilter(k_px))) > 127)[pad:-pad, pad:-pad]
        opening = np.zeros((h, w), bool); opening[y0:y1, x0:x1] = (closed | blob)
        for x in np.nonzero(opening.any(0))[0]:                            # grow up through the shadow / pupil under the lid,
            y = np.nonzero(opening[:, x])[0][0]                             # stopping at the lid's skin
            for k in range(1, 22):
                yy = y - k
                if yy < 0 or not (lum[yy, x] < 120 or sat[yy, x] < sat_lim): break
                opening[yy, x] = True
        cols = np.nonzero(opening.any(0))[0]                               # even out the top edge (the lid line is a smooth curve)
        tops = np.array([np.nonzero(opening[:, x])[0][0] for x in cols])
        sm = np.array([np.median(tops[max(0, i - 6):i + 7]) for i in range(len(tops))]).astype(int)
        for x, t in zip(cols, sm):
            opening[:t, x] = False; ys_ = np.nonzero(opening[:, x])[0]
            if len(ys_): opening[t:ys_.max() + 1, x] = True
        eyes.append(opening)
    eyes.sort(key=lambda e: np.nonzero(e)[1].mean())
    return eyes, lum, white


def pupil_of(eye, lum, rgb):
    dark = eye & (lum < 120)
    im = Image.fromarray((dark * 255).astype(np.uint8))                     # drop the thin lid line, keep the round pupil
    dark = np.array(im.filter(ImageFilter.MinFilter(9)).filter(ImageFilter.MaxFilter(9))) > 127
    if dark.sum() < 30: raise RuntimeError('no pupil found inside an eye')
    lab, sizes = label(dark); p = lab == 1 + int(np.argmax(sizes[1:]))
    ys, xs = np.nonzero(p)
    r = np.ptp(xs) / 2.0 + 1.0                                               # pupils are round; the lid hides the top, not the sides
    cx = xs.mean(); cy = ys.max() - r                                       # the bottom of the pupil is visible
    col = np.median(rgb[p], axis=0)
    yy, xx = np.mgrid[:lum.shape[0], :lum.shape[1]]
    disk = ((yy - cy) ** 2 + (xx - cx) ** 2) <= (r + 1.5) ** 2
    hl = disk & eye & (lum > max(200, float(np.percentile(lum[eye], 97))))                                           # the little highlight inside the pupil
    hlo = (np.nonzero(hl)[0].mean() - cy, np.nonzero(hl)[1].mean() - cx, max(2.0, np.sqrt(hl.sum() / np.pi))) if hl.sum() > 4 else None
    return {'cx': cx, 'cy': cy, 'r': r, 'col': col, 'hl': hlo, 'mask': disk & eye}


def repaint(rgb, eye, white, pup, dx, dy, ss=4):
    out = rgb.astype(np.float32).copy(); h, w, _ = rgb.shape
    ys, xs = np.nonzero(eye); y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    inner = eye
    hole = np.array(Image.fromarray((pup['mask'] * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(11))) > 127
    hole &= inner                                                           # the old pupil and its soft edge, lids untouched
    f = rgb.astype(np.float32); sat_ = f.max(2) - f.min(2)
    clean = eye & ~hole & white
    cy_, cx_ = np.nonzero(clean)
    if len(cy_) < 30: raise RuntimeError('no clean white left in an eye')
    def basis(yv, xv):                                                      # smooth eyeball shading: a 2D quadratic fitted to its white
        u = (xv - x0) / max(1.0, x1 - x0); v = (yv - y0) / max(1.0, y1 - y0)
        return np.stack([np.ones_like(u), u, v, u * u, v * v, u * v], 1)
    A = basis(cy_.astype(np.float32), cx_.astype(np.float32))
    hy, hx = np.nonzero(hole)
    B = basis(hy.astype(np.float32), hx.astype(np.float32))
    for c in range(3):
        coef = np.linalg.lstsq(A, rgb[cy_, cx_, c].astype(np.float32), rcond=None)[0]
        out[hy, hx, c] = B @ coef
    # seamless: relax the hole toward its eye-white neighbours (masked Jacobi), so no ring or colour step is left
    by0, by1, bx0, bx1 = max(0, hy.min() - 2), min(h, hy.max() + 3), max(0, hx.min() - 2), min(w, hx.max() + 3)
    sub = out[by0:by1, bx0:bx1]; hm = hole[by0:by1, bx0:bx1]; em = eye[by0:by1, bx0:bx1].astype(np.float32)
    for _ in range(250):
        acc = np.zeros_like(sub); cnt = np.zeros(hm.shape, np.float32)
        for dy_, dx_ in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            sh = np.roll(sub, (dy_, dx_), (0, 1)); se = np.roll(em, (dy_, dx_), (0, 1))
            acc += sh * se[..., None]; cnt += se
        avg = acc / np.maximum(cnt, 1)[..., None]
        sub[hm] = avg[hm]
    out[by0:by1, bx0:bx1] = sub
    # a fresh pupil (anti-aliased by supersampling), clipped by the lids
    cx, cy, r = pup['cx'] + dx, pup['cy'] + dy, pup['r']
    yy, xx = np.mgrid[y0:y1, x0:x1]
    cov = np.zeros(yy.shape, np.float32); hcov = np.zeros(yy.shape, np.float32)
    for sy in range(ss):
        for sx in range(ss):
            py = yy + (sy + 0.5) / ss - 0.5; px = xx + (sx + 0.5) / ss - 0.5
            cov += ((py - cy) ** 2 + (px - cx) ** 2) <= r * r
            if pup['hl']:
                oy, ox, hr = pup['hl']; hcov += ((py - cy - oy) ** 2 + (px - cx - ox) ** 2) <= hr * hr
    cov /= ss * ss; hcov /= ss * ss
    sm = np.array(Image.fromarray((inner * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.6))).astype(np.float32) / 255.0
    clip = np.clip((sm[y0:y1, x0:x1] - 0.5) * 2.2 + 0.5, 0, 1)            # smooth lid edges, no stair steps
    a = (cov * clip)[..., None]; patch = out[y0:y1, x0:x1]
    patch = patch * (1 - a) + pup['col'][None, None, :] * a
    if pup['hl']:
        b = (hcov * cov * clip)[..., None]; patch = patch * (1 - b) + np.array([245, 245, 245], np.float32) * b
    out[y0:y1, x0:x1] = patch
    # blend the repainted eye back with a 1 px soft edge so it sits in the old picture
    return out.clip(0, 255).astype(np.uint8)


DIRS = {'look_left': (-1, 0), 'look_right': (1, 0), 'look_up': (0, -1), 'look_down': (0, 1),
        'look_up_left': (-0.75, -0.75), 'look_up_right': (0.75, -0.75), 'look_down_left': (-0.75, 0.75), 'look_down_right': (0.75, 0.75)}


def main(src, prefix, amount=0.30):
    rgb = np.array(Image.open(src).convert('RGB'))
    eyes, lum, white = find_eyes(rgb)
    pups = [pupil_of(e, lum, rgb) for e in eyes]
    info = []
    for e, p in zip(eyes, pups):
        ys, xs = np.nonzero(e); info.append({'eye_w': int(np.ptp(xs)), 'eye_h': int(np.ptp(ys)), 'pupil_r': round(float(p['r']), 1)})
    for name, (ux, uy) in DIRS.items():
        out = rgb
        for e, p, inf in zip(eyes, pups, info):
            room_x = max(0.0, inf['eye_w'] / 2.0 - p['r'] - 2)
            dx = ux * min(room_x, amount * inf['eye_w']); dy = uy * max(p['r'] * 0.55, amount * inf['eye_h'])
            out = repaint(out, e, white, p, dx, dy)
        Image.fromarray(out).save('%s_%s.png' % (prefix, name))
    dbg = rgb.copy()
    for e, p in zip(eyes, pups):
        dbg[e] = (dbg[e] * 0.5 + np.array([0, 255, 0]) * 0.5).astype(np.uint8)
        dbg[p['mask']] = (dbg[p['mask']] * 0.4 + np.array([255, 0, 0]) * 0.6).astype(np.uint8)
    Image.fromarray(dbg).save('%s_eyes.png' % prefix)
    print('PUPILS ' + json.dumps({'eyes': info, 'made': list(DIRS)}))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 0.30)

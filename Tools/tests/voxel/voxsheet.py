"""Review sheet for one voxel asset: concept picture, cut-out, cubes before (h3d_voxelize file) and after (vox_finish
pack file), each next to a real pack person, straight views, qa surface noise.

usage: python voxsheet.py <before.vox> <out.png> --after <pack.vox> --vpm 16 --category prop --title NAME
          --person Citizen_male-a.vox --pic picture.png --cut cut.png --height-m 1.7 [--notes notes.txt] [--kit dir]
Densities must divide evenly (16 models with 32 people). CPU only: numpy, scipy, pillow.
"""
import argparse, struct, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage


# ---------- .vox reader (MagicaVoxel) ----------
def read_vox(path):
    data = open(path, "rb").read()
    assert data[:4] == b"VOX ", "not a .vox file"
    pos = 8
    sizes, models, palette = [], [], None

    def chunks(p, end):
        while p < end:
            cid = data[p:p + 4]; n, m = struct.unpack_from("<ii", data, p + 4)
            yield cid, p + 12, n, m
            p += 12 + n + m

    main_id, main_body, n, m = next(chunks(pos, len(data)))
    for cid, body, n, m in chunks(main_body + n, main_body + n + m):
        if cid == b"SIZE":
            sizes.append(struct.unpack_from("<iii", data, body))
        elif cid == b"XYZI":
            cnt = struct.unpack_from("<i", data, body)[0]
            models.append(np.frombuffer(data, np.uint8, cnt * 4, body + 4).reshape(-1, 4).copy())
        elif cid == b"RGBA":
            palette = np.frombuffer(data, np.uint8, 1024, body).reshape(256, 4).copy()
    if palette is None:  # default palette not needed for our files; fall back to grey
        palette = np.full((256, 4), 180, np.uint8)
    # .vox colour index i maps to palette[i-1]
    pal = np.vstack([np.zeros((1, 4), np.uint8), palette[:255]])
    # combine models side by side is wrong; our files have one model. Use the first, warn on more.
    if len(models) > 1:
        print(f"note: {len(models)} models in file, using all stacked at origin", file=sys.stderr)
    sx = max(s[0] for s in sizes); sy = max(s[1] for s in sizes); sz = max(s[2] for s in sizes)
    grid = np.zeros((sx, sy, sz), np.uint8)  # x, y, z(up)
    for mdl in models:
        grid[mdl[:, 0], mdl[:, 1], mdl[:, 2]] = mdl[:, 3]
    return grid, pal


# ---------- block person 1.75 m ----------
def block_person(vpm):
    """Simple soft-voxel style person, 1.75 m tall, front = -y. Returns (grid of colour ids, palette rows)."""
    h = int(round(1.75 * vpm))
    s = h / 28.0  # proportions designed on 28 voxels (16/m)
    def r(v): return max(1, int(round(v * s)))
    W, D = r(10), r(5)
    g = np.zeros((W, D, h), np.uint8)
    SKIN, SHIRT, PANTS, SHOE, HAIR = 1, 2, 3, 4, 5
    leg_h, torso_h = r(12), r(10)
    lx = r(2); lw = r(2)
    g[lx:lx + lw, :, 0:r(2)] = SHOE; g[W - lx - lw:W - lx, :, 0:r(2)] = SHOE
    g[lx:lx + lw, :, r(2):leg_h] = PANTS; g[W - lx - lw:W - lx, :, r(2):leg_h] = PANTS
    g[r(1):W - r(1), :, leg_h:leg_h + torso_h] = SHIRT
    g[0:r(1), :, leg_h + r(2):leg_h + torso_h] = SHIRT; g[W - r(1):, :, leg_h + r(2):leg_h + torso_h] = SHIRT
    g[0:r(1), :, leg_h:leg_h + r(2)] = SKIN; g[W - r(1):, :, leg_h:leg_h + r(2)] = SKIN
    hx = r(3)
    g[hx:W - hx, :, leg_h + torso_h:h] = SKIN
    g[hx:W - hx, :, h - r(2):h] = HAIR
    g[hx:W - hx, D - r(2):, h - r(4):h] = HAIR
    pal = np.zeros((256, 4), np.uint8)
    pal[SKIN] = (226, 182, 145, 255); pal[SHIRT] = (70, 120, 200, 255); pal[PANTS] = (60, 60, 75, 255)
    pal[SHOE] = (35, 30, 30, 255); pal[HAIR] = (90, 60, 35, 255)
    return g, pal


# ---------- rendering ----------
FACES = {  # normal -> shade
    (0, 0, 1): 1.0, (0, 0, -1): 0.45, (1, 0, 0): 0.78, (-1, 0, 0): 0.62, (0, 1, 0): 0.70, (0, -1, 0): 0.86}


def surface_faces(grid):
    filled = grid > 0
    pad = np.pad(filled, 1)
    out = []
    for n in FACES:
        nb = pad[1 + n[0]:pad.shape[0] - 1 + n[0], 1 + n[1]:pad.shape[1] - 1 + n[1], 1 + n[2]:pad.shape[2] - 1 + n[2]]
        vis = filled & ~nb
        idx = np.argwhere(vis)
        out.append((n, idx))
    return out


def face_quad(v, n):
    x, y, z = v
    if n[2]:
        zz = z + (1 if n[2] > 0 else 0)
        return [(x, y, zz), (x + 1, y, zz), (x + 1, y + 1, zz), (x, y + 1, zz)]
    if n[0]:
        xx = x + (1 if n[0] > 0 else 0)
        return [(xx, y, z), (xx, y + 1, z), (xx, y + 1, z + 1), (xx, y, z + 1)]
    yy = y + (1 if n[1] > 0 else 0)
    return [(x, yy, z), (x + 1, yy, z), (x + 1, yy, z + 1), (x, yy, z + 1)]


def render_iso(scenes, yaw_deg, size, bg=(236, 238, 242), pitch_deg=30, margin=20, outline=True):
    """scenes: list of (grid, pal, offset_xyz). Orthographic view from yaw around z, pitched down."""
    yaw, pitch = np.radians(yaw_deg), np.radians(pitch_deg)
    # camera basis
    # camera sits at (-sin yaw, -cos yaw) from the model: yaw 35 = front-left, front = -y
    fwd = np.array([np.sin(yaw) * np.cos(pitch), np.cos(yaw) * np.cos(pitch), -np.sin(pitch)])
    right = np.array([np.cos(yaw), -np.sin(yaw), 0.0])
    up = np.cross(right, fwd)
    if up[2] < 0: up = -up
    polys = []
    for sc in scenes:
        grid, pal, off = sc[:3]; unit = sc[3] if len(sc) > 3 else 1.0
        off = np.array(off, float)
        for n, idx in surface_faces(grid):
            if np.dot(n, fwd) >= 0:  # back face
                continue
            shade = FACES[n]
            cols = pal[grid[idx[:, 0], idx[:, 1], idx[:, 2]]][:, :3].astype(float)
            for k in range(len(idx)):
                q = np.array(face_quad(idx[k], n), float) * unit + off
                polys.append((q, cols[k] * shade))
    if not polys:
        return Image.new("RGB", size, bg)
    allpts = np.concatenate([p[0] for p in polys])
    sx, sy = allpts @ right, allpts @ up
    w, h = size
    scale = min((w - 2 * margin) / (sx.max() - sx.min() + 1e-6), (h - 2 * margin) / (sy.max() - sy.min() + 1e-6))
    ox = margin + ((w - 2 * margin) - (sx.max() - sx.min()) * scale) / 2 - sx.min() * scale
    oy = margin + ((h - 2 * margin) - (sy.max() - sy.min()) * scale) / 2 + sy.max() * scale
    depth = np.array([(p[0].mean(0) @ fwd) for p in polys])
    order = np.argsort(-depth)  # far first
    img = Image.new("RGB", size, bg)
    d = ImageDraw.Draw(img)
    line = outline and scale >= 4
    for i in order:
        q, c = polys[i]
        pts = [(ox + (p @ right) * scale, oy - (p @ up) * scale) for p in q]
        col = tuple(int(min(255, v)) for v in c)
        d.polygon(pts, fill=col, outline=tuple(int(v * 0.8) for v in col) if line else None)
    return img, scale


def render_elev(scenes, axis, flip, size, bg=(236, 238, 242), margin=20):
    """Straight orthographic elevation. axis 1 = look along y (front/back), axis 0 = along x (side)."""
    # merge scenes into one big grid
    sc2 = []
    for sc in scenes:
        g, pal, off = sc[:3]; unit = int(sc[3]) if len(sc) > 3 else 1
        if unit > 1:
            g = g.repeat(unit, 0).repeat(unit, 1).repeat(unit, 2)
        sc2.append((g, pal, off))
    scenes = sc2
    mins = np.min([np.array(off) for _, _, off in scenes], 0).astype(int)
    maxs = np.max([np.array(off) + np.array(g.shape) for g, _, off in scenes], 0).astype(int)
    big = np.zeros(tuple(maxs - mins) + (3,), np.uint8)
    filled = np.zeros(tuple(maxs - mins), bool)
    for g, pal, off in scenes:
        o = np.array(off, int) - mins
        sl = tuple(slice(o[i], o[i] + g.shape[i]) for i in range(3))
        m = g > 0
        sub = big[sl]; sub[m] = pal[g[m]][:, :3]
        filled[sl] |= m
    f = filled
    c = big
    # bring the view axis to position 1 and the screen-horizontal axis to position 0
    if axis == 1:   # look along +y (camera at -y = front). screen right = +x
        if flip:    # camera at +y: depth reversed, screen right = -x
            f, c = f[::-1, ::-1], c[::-1, ::-1]
    else:           # look along x. camera at +x: depth runs -x, screen right = +y
        f, c = f.transpose(1, 0, 2), c.transpose(1, 0, 2, 3)   # now (y, x, z)
        if not flip:
            f, c = f[:, ::-1], c[:, ::-1]
        else:       # camera at -x: screen right = -y
            f, c = f[::-1], c[::-1]
    first = np.argmax(f, axis=1)
    has = f.any(axis=1)
    X, Z = np.meshgrid(np.arange(f.shape[0]), np.arange(f.shape[2]), indexing="ij")
    im = c[X, first, Z]
    dep = first
    # depth cue: slightly darker further back
    rng = max(1, dep[has].max() - dep[has].min()) if has.any() else 1
    shade = 1.0 - 0.25 * (dep - (dep[has].min() if has.any() else 0)) / rng
    im = (im.astype(float) * shade[..., None]).clip(0, 255).astype(np.uint8)
    im[~has] = bg
    im = np.transpose(im, (1, 0, 2))[::-1]  # rows = z top-down
    pil = Image.fromarray(im)
    w, h = size
    f = min((w - 2 * margin) / pil.width, (h - 2 * margin) / pil.height)
    s = int(f) if f >= 1 else f            # Dec 3: a model taller than the panel is scaled down, not cut off
    pil = pil.resize((max(1, int(pil.width * s)), max(1, int(pil.height * s))), Image.NEAREST)
    out = Image.new("RGB", size, bg)
    out.paste(pil, ((w - pil.width) // 2, h - margin - pil.height))
    return out, s


# ---------- stats ----------
def stats(grid, pal, vpm):
    filled = grid > 0
    n = int(filled.sum())
    idx = np.argwhere(filled)
    lo, hi = idx.min(0), idx.max(0) + 1
    dims = hi - lo
    lab, ncomp = ndimage.label(filled, structure=np.ones((3, 3, 3)))
    sizes = np.bincount(lab.ravel())[1:]
    main = sizes.max() if len(sizes) else 0
    floating = int(n - main)
    # surface + speckle: surface voxels whose colour matches none of their 6 filled neighbours
    pad = np.pad(grid, 1)
    shifts = [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)]
    core = pad[1:-1, 1:-1, 1:-1]
    nbs = [pad[1 + a:pad.shape[0] - 1 + a, 1 + b:pad.shape[1] - 1 + b, 1 + c:pad.shape[2] - 1 + c] for a, b, c in shifts]
    empty_nb = np.zeros_like(filled)
    same = np.zeros_like(filled); any_filled_nb = np.zeros_like(filled)
    for nb in nbs:
        empty_nb |= nb == 0
        same |= (nb == core) & (nb > 0)
        any_filled_nb |= nb > 0
    surface = filled & empty_nb
    speck = surface & any_filled_nb & ~same
    # colour distance check: only count it as speckle if it is visibly different from all neighbours
    nsurf = int(surface.sum())
    speck_pct = 100.0 * speck.sum() / max(1, nsurf)
    # thin: 1-voxel walls along any axis (both opposite neighbours empty)
    thin = np.zeros_like(filled)
    for a in range(3):
        p = [s for s in shifts if s[a] != 0]
        nb1 = nbs[shifts.index(p[0])] == 0; nb2 = nbs[shifts.index(p[1])] == 0
        thin |= filled & nb1 & nb2
    thin_pct = 100.0 * thin.sum() / max(1, n)
    cols = np.unique(grid[filled])
    # ground contact: lowest layer area vs footprint
    bottom = filled[:, :, lo[2]].sum()
    foot = filled.any(2).sum()
    # tilt hint: centre of the top 20% vs bottom 20% (in voxels, x and y)
    zz = idx[:, 2]
    t = idx[zz >= lo[2] + 0.8 * dims[2]][:, :2].mean(0) if n else np.zeros(2)
    b = idx[zz <= lo[2] + 0.2 * dims[2]][:, :2].mean(0) if n else np.zeros(2)
    lean = np.degrees(np.arctan2(np.linalg.norm(t - b), 0.6 * dims[2]))
    return {
        "voxels": n, "grid": [int(v) for v in grid.shape], "bbox_vox": [int(v) for v in dims],
        "size_m": [round(float(v) / vpm, 2) for v in dims], "colours": int(len(cols)),
        "parts": int(ncomp), "floating_vox": floating, "surface_vox": nsurf,
        "speckle_pct": round(speck_pct, 1), "thin_pct": round(thin_pct, 1),
        "bottom_layer_vs_footprint": round(float(bottom) / max(1, foot), 2),
        "lean_deg_hint": round(float(lean), 1),
    }


def crop_bounds(grid):
    idx = np.argwhere(grid > 0)
    lo, hi = idx.min(0), idx.max(0) + 1
    return grid[lo[0]:hi[0], lo[1]:hi[1], lo[2]:hi[2]]


# ---------- sheet ----------
# Axes (proved by test T2, Tools\\tests\\voxel): an h3d_voxelize file is the true object, front -y, as stored.
# A pack file (voxkit.write_vox) is its mirror image with front +y; flipping y gives the true object, front -y.
# The cameras here treat -y as the front. So: raw files are drawn as stored, pack files with y flipped. No turns.
def as_true(grid, kind):
    return grid if kind == "raw" else grid[:, ::-1, :]


def font(sz, bold=False):
    names = (["arialbd.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf"] if bold else ["arial.ttf", "segoeui.ttf", "DejaVuSans.ttf"])
    for f in names:
        try:
            return ImageFont.truetype(f, sz)
        except OSError:
            pass
    try:
        return ImageFont.load_default(size=sz)
    except TypeError:
        return ImageFont.load_default()


def fit(img, box, bg=(255, 255, 255)):
    im = img.copy(); im.thumbnail(box, Image.LANCZOS)
    out = Image.new("RGB", box, bg); out.paste(im, ((box[0] - im.width) // 2, (box[1] - im.height) // 2))
    return out


def qa_noise(grid, vpm, category):
    """qa.check's surface-noise number (same metric as the packs' 0.02-0.40) and its FAIL/WARN lines.
    grid: true-object grid (z up); qa wants y up, any facing is fine for this metric."""
    import qa, voxkit
    g = np.ascontiguousarray(grid.transpose(0, 2, 1))
    m = voxkit.Model("x", *g.shape, voxkit.Palette()); m.g = g
    old = (qa.VPM, dict(qa.CATEGORIES)); qa.VPM = vpm; qa.CATEGORIES.setdefault("monument", (1.0, 20.0, 2.0, 40.0))
    try:
        rep = qa.check(m, category)
    finally:
        qa.VPM = old[0]; qa.CATEGORIES.clear(); qa.CATEGORIES.update(old[1])
    info = [t for l, t in rep if l == "INFO"][-1]
    nz = float(info.split("surface noise ")[1].split(",")[0])
    return nz, [f"{l}: {t}" for l, t in rep if l in ("FAIL", "WARN")]


def make_sheet(args):
    """one sheet per asset: concept, cut-out, cubes before (cube step file) and after (vox_finish pack file),
    each next to a real pack person. Works for whole-number density ratios (16 with 32 people) only."""
    bg_, bpal = read_vox(args.before); before = crop_bounds(as_true(bg_, "raw"))
    afters = []
    labels = list(args.after_label or [])
    for i, fa in enumerate(args.after or []):
        ag, ap_ = read_vox(fa)
        afters.append((labels[i] if i < len(labels) else ("AFTER" if len(args.after) == 1 else "AFTER %d" % (i + 1)),
                       crop_bounds(as_true(ag, "pack")), ap_))
    after, apal = (afters[-1][1], afters[-1][2]) if afters else (None, None)
    if args.person:
        person, ppal = read_vox(args.person); person = crop_bounds(as_true(person, "pack")); pvpm = args.person_vpm
    else:
        person, ppal = block_person(args.vpm); pvpm = args.vpm
    fine = max(pvpm, args.vpm)
    if fine % args.vpm or fine % pvpm:
        raise SystemExit("voxsheet: densities must divide evenly (e.g. 16 and 32)")
    um, up = fine // args.vpm, fine // pvpm
    gap = int(0.5 * fine)

    def with_person(g, pal):
        return [(g, pal, (0, 0, 0), um), (person, ppal, (-person.shape[0] * up - gap, 0, 0), up)]

    def side_person(g, pal):
        return [(g, pal, (0, 0, 0), um), (person, ppal, (0, -person.shape[1] * up - gap, 0), up)]

    W = 2000
    sheet = Image.new("RGB", (W, 2400), (250, 250, 250)); d = ImageDraw.Draw(sheet)
    d.text((30, 18), args.title, fill=(20, 20, 25), font=font(40, True))
    who = args.person_label or "person"
    d.text((30, 70), f"{args.vpm} voxels per metre  |  asked height {args.height_m} m  |  person: {who} ({pvpm}/m)  |  "
                     f"front = -y in every view (pack file drawn with y flipped = as in the game)", fill=(80, 80, 90), font=font(21))
    y0 = 112; tw = 330
    tiles = []
    if args.pic: tiles.append(("concept picture", Image.open(args.pic).convert("RGB")))
    if args.cut: tiles.append(("cut-out", Image.open(args.cut).convert("RGB")))
    for i, (lab, im) in enumerate(tiles):
        sheet.paste(fit(im, (tw, tw)), (30, y0 + 30 + i * (tw + 40))); d.text((30, y0 + i * (tw + 40)), lab, fill=(40, 40, 50), font=font(21, True))
    panels = [("BEFORE: cube step file, as stored", before, bpal)] if not args.no_before else []
    for lab, g, pal in afters: panels.append((lab, g, pal))
    bx = 30 + tw + 30; bw = (W - bx - 30 - 20 * (len(panels) - 1)) // max(1, len(panels))
    for i, (lab, g, pal) in enumerate(panels):
        x = bx + i * (bw + 20)
        d.text((x, y0), lab + ", 3/4 front-left", fill=(40, 40, 50), font=font(21 if len(panels) < 3 else 18, True))
        sheet.paste(render_iso(with_person(g, pal), 35, (bw, 700))[0], (x, y0 + 30))
    # elevations of AFTER (or BEFORE when there is no after)
    g, pal = (after, apal) if after is not None else (before, bpal)
    y1 = y0 + 30 + 700 + 24
    # Dec 3 (1b review): the side views get half the sheet width each on their own row - in a fifth of the width a long
    # vehicle came out tiny. Each view is framed to its own model + person, as before.
    vw3 = (W - 60 - 2 * 16) // 3; vw2 = (W - 60 - 16) // 2; sh = 330
    row1 = [("front (-y)", render_elev(with_person(g, pal), 1, False, (vw3, 440))[0]),
            ("back (+y)", render_elev(with_person(g, pal), 1, True, (vw3, 440))[0]),
            ("3/4 back-right", render_iso([(g, pal, (0, 0, 0), um)], 215, (vw3, 440))[0])]
    row2 = [("side from +x", render_elev(side_person(g, pal), 0, False, (vw2, sh))[0]),
            ("side from -x", render_elev(side_person(g, pal), 0, True, (vw2, sh))[0])]
    d.text((30, y1), ((afters[-1][0] if afters else "BEFORE") + " - straight views"), fill=(40, 40, 50), font=font(21, True))
    for i, (lab, im) in enumerate(row1):
        x = 30 + i * (vw3 + 16)
        d.text((x, y1 + 30), lab, fill=(60, 60, 70), font=font(19)); sheet.paste(im, (x, y1 + 56))
    yb = y1 + 56 + 440 + 10
    for i, (lab, im) in enumerate(row2):
        x = 30 + i * (vw2 + 16)
        d.text((x, yb), lab, fill=(60, 60, 70), font=font(19)); sheet.paste(im, (x, yb + 26))
    y2 = yb + 26 + sh + 18
    lines = []
    rows = ([("before", before)] if not args.no_before else []) + [(lab.split(":")[0].lower(), gg) for lab, gg, _ in afters]
    for lab, gg in rows:
        if gg is None: continue
        st = stats(gg, None, args.vpm)
        nz, flags = qa_noise(gg, args.vpm, args.category)
        lines.append(f"{lab}: {st['size_m'][0]} x {st['size_m'][1]} x {st['size_m'][2]} m (x, y, up), {st['voxels']:,} voxels, "
                     f"{st['colours']} colours, qa surface noise {nz:.2f} (packs 0.02-0.40), {st['parts']} part(s), "
                     f"{st['floating_vox']} floating; hints: thin {st['thin_pct']}%, lean {st['lean_deg_hint']} deg")
        if flags: lines.append(f"   qa {lab}: " + " | ".join(flags)[:230])
    for i, ln in enumerate(lines):
        d.text((30, y2 + i * 28), ln, fill=(20, 20, 25), font=font(19))
    yy = y2 + len(lines) * 28 + 14
    if args.notes:
        for ln in open(args.notes, encoding="utf-8").read().strip().splitlines():
            d.text((30, yy), ln, fill=(20, 20, 25), font=font(21, ln.startswith(("VERDICT", "WRONG", "OK"))))
            yy += 29
    sheet = sheet.crop((0, 0, W, min(2400, yy + 20)))
    sheet.save(args.out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="review sheet: cube step file before, vox_finish pack file after, next to a pack person")
    ap.add_argument("before", help="h3d_voxelize .vox (drawn as stored)")
    ap.add_argument("out")
    ap.add_argument("--after", action="append", help="vox_finish pack .vox (drawn with y flipped); give it more than once to compare")
    ap.add_argument("--after-label", action="append", help="panel title for each --after, in order")
    ap.add_argument("--no-before", action="store_true", help="leave out the raw cube step panel")
    ap.add_argument("--vpm", type=int, default=16); ap.add_argument("--title", default="asset")
    ap.add_argument("--category", default="prop")
    ap.add_argument("--pic"); ap.add_argument("--cut"); ap.add_argument("--height-m", default="?")
    ap.add_argument("--notes")
    ap.add_argument("--person", help="a pack people .vox (drawn with y flipped)"); ap.add_argument("--person-vpm", type=int, default=32)
    ap.add_argument("--person-label")
    ap.add_argument("--kit", help="folder with voxkit.py and qa.py (default: voxkit_ref beside vox_finish)")
    a = ap.parse_args()
    import sys as _s
    if a.kit: _s.path.insert(0, a.kit)
    make_sheet(a)

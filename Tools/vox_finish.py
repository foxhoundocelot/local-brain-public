"""vox_finish.py - turns a .vox from h3d_voxelize.py (the ai route's cube step) into a pack-format model.

Phase 1a of the voxel pipeline (spec Handoff\\SPEC-voxel-pipeline-v1.md, work order
Handoff\\WORKORDER-voxel-phase1a-opus-dec3.md). Low rez: 16 voxels per metre by default; the density is a plain
parameter (--vpm) so the high rez pipeline can reuse this later.

    python vox_finish.py <in.vox> --name Hearse --vpm 16 --kind vehicle --pack VoxelCityTest_HD --out <root>
                         [--yaw 0|90|180|270|auto] [--nose left|right] [--symmetric x] [--concept cut.png]
                         [--note TEXT] [--warn TEXT] [--report out.json]

Steps: read -> into a voxkit grid (to_pack_grid) -> turn (--yaw) -> ground + centre -> mirror left/right (--symmetric x,
after the turn, so x is the model's own left/right) ->
clean the shape -> pack colours (12 bases, 3-tone ramp, majority filter) -> voxkit.export_all into <root>\\<pack>\\ ->
qa.check -> QA_summary.txt, README.txt, READY.txt (only when every model in the pack passed).
Exit 1 on any QA FAIL or when a side is over 256 voxels (no splitting in this phase).

Kit: imports voxkit and qa from VOXKIT_DIR if set, else from voxkit_ref next to this file (read-only copies of the
Z440 generator kit; see voxkit_ref\\VERSION.txt). The copies are never edited; run-time changes (qa.VPM, voxkit.V,
a 'monument' size range) are set for the run and put back after.
CPU only: numpy, scipy, pillow. No Blender.
"""
import argparse, json, os, struct, sys, time
import numpy as np
from scipy import ndimage
from scipy.cluster.vq import kmeans2

HERE = os.path.dirname(os.path.abspath(__file__))
KIT_DIR = os.environ.get('VOXKIT_DIR') or os.path.join(HERE, 'voxkit_ref')
if KIT_DIR not in sys.path:
    sys.path.insert(0, KIT_DIR)
import voxkit  # noqa: E402
import qa      # noqa: E402

KINDS = {'vehicle': 'vehicle', 'prop': 'prop', 'sign': 'sign', 'tree': 'tree', 'animal': 'animal',
         'building': 'building', 'monument': 'monument', 'statue': 'monument', 'person': 'character'}
MONUMENT = (1.0, 20.0, 2.0, 40.0)          # footprint 1-20 m, height 2-40 m (work order section 3 step 8)
MAX_BASES = 12
MERGE_DE = 12.0                           # bases closer than this (CIE76) are one colour: lit-texture gradients of one material
SHADE, HIGHLIGHT = 0.82, 1.12             # hdkit.ramp
STATUS_FILE = 'vox_finish_status.json'
RAMP_NOISE_LIMIT = 0.50                   # self-limiting ramp: drop highlights, then shades, while qa noise is over this


# ------------------------------------------------------------------ read

def read_vox(path):
    """MagicaVoxel .vox -> (grid[X, Y, Z] uint8 colour index, rgba[256, 4]) exactly as stored (file axes, z up).
    Colour index i (1..255) is rgba[i - 1], as h3d_voxelize and voxkit write it. One model per file."""
    data = open(path, 'rb').read()
    if data[:4] != b'VOX ':
        raise ValueError('%s is not a .vox file' % path)
    p = 8
    cid, n, m = data[p:p + 4], *struct.unpack_from('<ii', data, p + 4)
    if cid != b'MAIN':
        raise ValueError('%s: no MAIN chunk' % path)
    p += 12 + n
    end = p + m
    sizes, models, rgba = [], [], None
    while p < end:
        cid = data[p:p + 4]; n, m = struct.unpack_from('<ii', data, p + 4); b = p + 12
        if cid == b'SIZE':
            sizes.append(struct.unpack_from('<iii', data, b))
        elif cid == b'XYZI':
            c = struct.unpack_from('<i', data, b)[0]
            models.append(np.frombuffer(data, np.uint8, c * 4, b + 4).reshape(-1, 4))
        elif cid == b'RGBA':
            rgba = np.frombuffer(data, np.uint8, 1024, b).reshape(256, 4).copy()
        p = b + n + m
    if len(models) != 1:
        raise ValueError('%s: %d models in the file; vox_finish takes one' % (path, len(models)))
    if rgba is None:
        raise ValueError('%s: no RGBA palette chunk' % path)
    g = np.zeros(sizes[0], np.uint8)
    xyzi = models[0]
    g[xyzi[:, 0], xyzi[:, 1], xyzi[:, 2]] = xyzi[:, 3]
    return g, rgba


def grid_rgb(g, rgba):
    """per-cell RGB (float) for a grid of colour indices (0 = empty -> 0,0,0)"""
    lut = np.zeros((256, 3), np.float64)
    lut[1:] = rgba[:255, :3]
    return lut[g]


# ------------------------------------------------------------------ axes

def to_pack_grid(a):
    """h3d_voxelize .vox (file axes) -> voxkit grid g[x, y, z]: y up, front +Z, left and right as the packs have them.

    PROOF (test T2, Tools\\tests\\voxel\\t2_out\\):
    * h3d_voxelize writes Blender's x, y, z straight into the file (h3d_voxelize.py, .vox block at the end). A glTF
      model faces +Z; Blender's glTF import turns +Z into -y. So an ai file is the TRUE object (right-handed), front -y,
      the object's own left (glTF +X) at +x.
    * Pack files: voxkit.write_vox writes file (X, Y, Z) = (SX-1-x, z, y). T2 part 1 drew four pack signs exactly as
      stored (right-handed, z up): the lettering is on +y and reads BACKWARDS from +y, i.e. a pack file is the MIRROR
      image of the object, front +y. (In the game the .obj is right again: write_obj flips x once more and the grid is
      in Unity's left-handed frame - hdkit.text_front writes text along -x so it "reads correctly for the viewer".)
    * So a pack-style file from an ai file is a front/back flip only: P[X, Y, Z] = A[X, SY-1-Y, Z], and the grid is
      g[x, y, z] = P[SX-1-x, z, y] = A[SX-1-x, SY-1-z, y].
    * T2 part 2 runs a marked fixture through the unchanged h3d_voxelize.py and this function and asserts: front mark
      at high grid z, the object's left (glTF +X) at LOW grid x - the same side as the END of a pack sign's text.
    """
    return np.ascontiguousarray(a[::-1, ::-1, :].transpose(0, 2, 1))


def from_pack_file(p):
    """inverse of voxkit.write_vox's axes: pack .vox file (X, Y, Z) -> voxkit grid g[x, y, z] = P[SX-1-x, z, y]"""
    return np.ascontiguousarray(p[::-1, :, :].transpose(0, 2, 1))


# ------------------------------------------------------------------ grid steps (colour as an RGB array beside occ)

def crop_ground_centre(occ, rgb):
    """crop to the filled box. That puts the lowest filled layer at y = 0 and leaves no empty margin round the
    footprint, so voxkit's pivot (bottom centre of the grid) is the bottom centre of the model's own box."""
    idx = np.argwhere(occ)
    lo, hi = idx.min(0), idx.max(0) + 1
    sl = tuple(slice(lo[i], hi[i]) for i in range(3))
    return occ[sl].copy(), rgb[sl].copy()


def turn_yaw(a, yaw):
    """turn a voxkit grid (or any [x, y, z, ...] array) about the up axis in exact quarter turns.
    yaw 90: the model's right side (+x) becomes its front (+Z); 270: its left side (-x) becomes the front;
    180: its back becomes the front. (In the pack frame a model facing +Z has its right at +x, its left at -x: test T2.)"""
    k = (int(yaw) // 90) % 4
    if int(yaw) % 90:
        raise SystemExit('vox_finish: --yaw must be 0, 90, 180 or 270 (got %s)' % yaw)
    for _ in range(k):
        # new[x', y, z'] = old[z', y, SZ-1-x']: old +x -> new +z, old +z -> new -x (a proper turn, no mirror)
        a = np.flip(np.swapaxes(a, 0, 2), axis=0)
    return np.ascontiguousarray(a)


def auto_yaw(occ, nose=None):
    """--yaw auto (vehicles): put the longer ground side along z. Which end is the nose is not in the shape: `nose` is
    where the vehicle's front pointed in the concept picture ('left' / 'right'; the picture shows the model's front, so
    the nose pointing right is the model's left side -> yaw 270). Returns (yaw, note)."""
    idx = np.argwhere(occ)
    ext = idx.max(0) - idx.min(0) + 1
    if ext[0] <= ext[2]:
        return 0, 'long side already along z' + ('' if nose is None else ' (nose answer not used)')
    if nose == 'right':
        return 270, 'long side along x, nose to the picture\'s right = model\'s left -> yaw 270'
    if nose == 'left':
        return 90, 'long side along x, nose to the picture\'s left = model\'s right -> yaw 90'
    return 90, 'long side along x -> yaw 90; nose end not checked'


SPIKE_KINDS = ('vehicle', 'prop')           # categories whose thin spikes off the top are pruned before mirroring


def prune_spikes(occ, rgb, log, max_voxels=48, reach=4):
    """thin spikes sticking up off the top (an antenna, a whip): a part no wider than 3 voxels on x and z (what a 3 x 3
    horizontal opening removes), at least 3 layers tall, at most `max_voxels`, whose top is above every solid cell within
    `reach` voxels around it. Before --symmetric, so one antenna does not become two horns, and before the thickening.
    Wing mirrors (lower than the pillar beside them), poles that hold something up and long thin parts stay."""
    st = np.zeros((3, 1, 3), bool); st[:, 0, :] = True
    solid = ndimage.binary_opening(occ, structure=st)
    thin = occ & ~solid
    lab, n = ndimage.label(thin, structure=np.ones((3, 3, 3)))
    gone, parts = 0, 0
    if n:
        ys = np.where(solid.any(1), solid.shape[1] - 1 - np.argmax(solid[:, ::-1, :], axis=1), -1)   # top solid y per (x, z)
        for i, sl in enumerate(ndimage.find_objects(lab), 1):
            if sl is None: continue
            part = lab[sl] == i
            cnt = int(part.sum()); w, h, d = part.shape
            if cnt > max_voxels or w > 3 or d > 3 or h < 3: continue
            top = sl[1].stop - 1
            x0, x1 = max(0, sl[0].start - reach), min(occ.shape[0], sl[0].stop + reach)
            z0, z1 = max(0, sl[2].start - reach), min(occ.shape[2], sl[2].stop + reach)
            if top <= ys[x0:x1, z0:z1].max(): continue
            m = np.zeros_like(occ); m[sl] = part
            occ = occ & ~m; gone += cnt; parts += 1
    log['spikes_pruned'] = [parts, gone]
    return occ, rgb


def mirror_x(occ, rgb):
    """--symmetric x: keep a cell when it or its mirror is filled; colours come from the side with more filled cells
    in that x row (each y, z), so the fuller half wins"""
    sx = occ.shape[0]
    h = sx // 2
    nl = occ[:h].sum(0); nr = occ[sx - h:].sum(0)           # per (y, z)
    left_wins = nl >= nr
    m_occ = occ[::-1]; m_rgb = rgb[::-1]
    # primary = the winning side, laid out in the original x order
    prim_occ = np.where(left_wins[None], occ, m_occ)
    prim_rgb = np.where(left_wins[None, ..., None], rgb, m_rgb)
    sec_occ = prim_occ[::-1]; sec_rgb = prim_rgb[::-1]
    out_occ = prim_occ | sec_occ
    out_rgb = np.where(prim_occ[..., None], prim_rgb, sec_rgb)
    # make it exact: the left half decides, the right half is its mirror (middle column of odd widths stays)
    out_occ[sx - h:] = out_occ[:h][::-1]
    out_rgb[sx - h:] = out_rgb[:h][::-1]
    return out_occ, out_rgb


N6 = [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)]


def shifted(a, d, fill=False):
    """a shifted so out[c] = a[c + d] (cells outside the grid read as `fill`)"""
    out = np.full_like(a, fill)
    src = tuple(slice(max(0, k), a.shape[i] + min(0, k)) for i, k in enumerate(d))
    dst = tuple(slice(max(0, -k), a.shape[i] + min(0, -k)) for i, k in enumerate(d))
    out[dst] = a[src]
    return out


def nearest_colour(occ, rgb, cells):
    """colour for new cells: the colour of the nearest filled cell"""
    _, ind = ndimage.distance_transform_edt(~occ, return_indices=True)
    src = tuple(ind[i][cells] for i in range(3))
    return rgb[src]


def clean_shape(occ, rgb, log):
    """close sealed cavities and one-voxel pits, drop specks and floating parts (qa.py's rule), thicken shape parts
    thinner than 2 voxels. Colour stripes are not shape: only occupancy is looked at here."""
    # 1) sealed cavities: fill solid (they export as hidden faces)
    filled = ndimage.binary_fill_holes(occ)
    new = filled & ~occ
    if new.any():
        rgb[new] = nearest_colour(occ, rgb, new); occ = filled
    log['cavity_filled'] = int(new.sum())
    # 2) one-voxel pits: an empty cell with 5 or 6 filled face neighbours
    pits = 0
    for _ in range(2):
        cnt = sum(shifted(occ, d).astype(np.int8) for d in N6)
        pit = ~occ & (cnt >= 5)
        if not pit.any(): break
        rgb[pit] = nearest_colour(occ, rgb, pit); occ = occ | pit; pits += int(pit.sum())
    log['pits_closed'] = pits
    # 3) specks: a cell with no face neighbour at all (hangs on by an edge or a corner)
    cnt = sum(shifted(occ, d).astype(np.int8) for d in N6)
    speck = occ & (cnt == 0)
    occ = occ & ~speck
    log['specks_dropped'] = int(speck.sum())
    # 4) thicken: a cell whose two opposite face neighbours along an axis are both empty is 1 voxel thick there.
    #    Add the missing layer on the side towards the model's centre on that axis, so the outline does not grow outward.
    added = 0
    centre = np.argwhere(occ).mean(0) if occ.any() else np.zeros(3)
    for ax in range(3):
        dp = [0, 0, 0]; dp[ax] = 1; dm = [0, 0, 0]; dm[ax] = -1
        thin = occ & ~shifted(occ, dp) & ~shifted(occ, dm)
        if not thin.any(): continue
        pts = np.argwhere(thin)
        coord = pts[:, ax]
        step = np.where(coord < centre[ax], 1, -1)
        if ax == 1:                       # y: a thin cell on the ground grows upward, never below y = 0
            step = np.where(coord == 0, 1, step)
        tgt = pts.copy(); tgt[:, ax] += step
        ok = (tgt[:, ax] >= 0) & (tgt[:, ax] < occ.shape[ax])
        tgt, src = tgt[ok], pts[ok]
        t = tuple(tgt.T); s = tuple(src.T)
        fresh = ~occ[t]
        occ[t] = True
        rgb[t] = np.where(fresh[:, None], rgb[s], rgb[t])
        added += int(fresh.sum())
    log['thickened'] = added
    # 5) floating parts by qa.py's rule: 26-neighbour parts; the biggest stays, a part standing on the ground (y = 0)
    #    stays, everything else goes. Tiny grounded scraps (3 voxels or fewer) go too.
    lab, n = ndimage.label(occ, structure=np.ones((3, 3, 3)))
    dropped = 0
    if n > 1:
        sizes = ndimage.sum(occ, lab, range(1, n + 1))
        main = int(np.argmax(sizes)) + 1
        mins = ndimage.minimum(np.indices(occ.shape)[1], lab, range(1, n + 1))
        for i in range(1, n + 1):
            if i == main: continue
            if mins[i - 1] == 0 and sizes[i - 1] > 3: continue
            occ[lab == i] = False; dropped += int(sizes[i - 1])
    log['floating_dropped'] = dropped
    return occ, rgb


# ------------------------------------------------------------------ colours

def srgb_to_lab(rgb):
    c = np.asarray(rgb, np.float64) / 255.0
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    M = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750], [0.0193339, 0.1191920, 0.9503041]])
    xyz = c @ M.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 216 / 24389, np.cbrt(xyz), (24389 / 27 * xyz + 16) / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def surface_mask(occ):
    """filled cells with at least one empty face neighbour (what can be seen)"""
    s = np.zeros_like(occ)
    for d in N6:
        s |= ~shifted(occ, d)
    return occ & s


def base_colours(occ, rgb, log, max_bases=MAX_BASES, merge_de=MERGE_DE):
    """group the colours into at most `max_bases` base colours in CIELAB, weighted by what is seen (surface cells).
    Returns label grid (-1 = empty) and base RGB list. Deterministic (fixed seed)."""
    surf = surface_mask(occ)
    cells = np.argwhere(occ)
    lab_all = srgb_to_lab(rgb[occ])
    w_pts = srgb_to_lab(rgb[surf])
    k = min(max_bases, len(np.unique(np.round(w_pts).astype(np.int32), axis=0)))
    k = max(k, 1)
    rng_state = np.random.get_state(); np.random.seed(7)
    try:
        cent, _ = kmeans2(w_pts, k, minit='++', seed=7, iter=30) if k > 1 else (w_pts.mean(0, keepdims=True), None)
    finally:
        np.random.set_state(rng_state)
    # merge near-identical bases: keep joining the closest pair (weighted by how many seen cells each has) until every
    # pair is at least merge_de apart (CIE76). Order-independent, so a lit gradient of one material ends as one base.
    cent = np.array([c for c in cent if np.all(np.isfinite(c))])
    wts = ((w_pts[:, None, :] - cent[None]) ** 2).sum(-1).argmin(1)
    wts = np.bincount(wts, minlength=len(cent)).astype(np.float64)
    cent = cent[wts > 0]; wts = wts[wts > 0]
    while len(cent) > 1:
        d2 = ((cent[:, None, :] - cent[None]) ** 2).sum(-1); np.fill_diagonal(d2, np.inf)
        i, j = np.unravel_index(d2.argmin(), d2.shape)
        if np.sqrt(d2[i, j]) >= merge_de: break
        cent[i] = (cent[i] * wts[i] + cent[j] * wts[j]) / (wts[i] + wts[j]); wts[i] += wts[j]
        cent = np.delete(cent, j, 0); wts = np.delete(wts, j)
    d = ((lab_all[:, None, :] - cent[None]) ** 2).sum(-1)
    lab_lbl = d.argmin(1)
    labels = np.full(occ.shape, -1, np.int32)
    labels[tuple(cells.T)] = lab_lbl
    # base colour = median RGB of the SURFACE cells in each group (what the eye sees), else of all cells
    bases = []
    srgb = rgb[surf]; sl = labels[surf]
    argb = rgb[occ]
    for i in range(len(cent)):
        pick = srgb[sl == i]
        if not len(pick): pick = argb[lab_lbl == i]
        bases.append(tuple(int(round(v)) for v in np.median(pick, 0)))
    log['colours_in'] = int(len(np.unique(rgb[occ].astype(np.int32), axis=0)))
    log['bases'] = len(bases)
    return labels, bases


def majority_filter(occ, labels, log, min_patch=3, rounds=3):
    """on the visible surface, a patch of one base colour smaller than `min_patch` cells (26-connected over surface
    cells) takes the most common base colour around it. A one-voxel stripe 3 or more long is a patch of 3+: it stays."""
    surf = surface_mask(occ)
    changed = 0
    K = np.ones((3, 3, 3), bool)
    for _ in range(rounds):
        moved = 0
        for b in np.unique(labels[surf]):
            m = surf & (labels == b)
            lab, n = ndimage.label(m, structure=K)
            if n == 0: continue
            sizes = ndimage.sum(m, lab, range(1, n + 1))
            boxes = ndimage.find_objects(lab)
            for i in np.nonzero(sizes < min_patch)[0]:
                bx = tuple(slice(max(0, s.start - 1), s.stop + 1) for s in boxes[i])   # the patch's box, one cell wider
                patch = lab[bx] == (i + 1)
                ring = ndimage.binary_dilation(patch, structure=K) & surf[bx] & ~patch
                around = labels[bx][ring]
                around = around[around != b]
                if not len(around): continue
                vals, cnts = np.unique(around, return_counts=True)
                sub = labels[bx]; sub[patch] = vals[cnts.argmax()]
                moved += int(patch.sum())
        changed += moved
        if not moved: break
    log['majority_changed'] = changed
    return labels


FLAT_CHROMA = 20.0                        # CIELAB chroma under this = a grey / black / white: may be flattened


def flatten_faces(occ, labels, bases, log, max_patch=6, chroma=FLAT_CHROMA):
    """speckle on flat faces (glare on a black roof): on each visible face plane, a patch of up to 6 cells of one base colour
    (in-plane 8-connected) takes the colour around it when at least 5 in-plane neighbours show and 60 %% of them agree.
    Only between greys / blacks / whites (chroma < `chroma`): red tail lights, tinted glass and neon are never touched,
    and bigger patches (rims, trims, stripes) stay."""
    lab_b = srgb_to_lab(np.array(bases, np.float64)) if len(bases) else np.zeros((0, 3))
    grey = np.hypot(lab_b[:, 1], lab_b[:, 2]) < chroma if len(bases) else np.zeros(0, bool)
    moved = 0
    for d in N6:
        ax = [i for i in range(3) if d[i]][0]
        st = np.ones((3, 3, 3), bool); idx = [slice(None)] * 3; idx[ax] = [0, 2]; st[tuple(idx)] = False
        vis = occ & ~shifted(occ, d)
        for b in np.unique(labels[vis]):
            if b < 0 or not grey[b]: continue
            m = vis & (labels == b)
            lab, n = ndimage.label(m, structure=st)
            if not n: continue
            sizes = ndimage.sum(m, lab, range(1, n + 1))
            boxes = ndimage.find_objects(lab)
            for i in np.nonzero(sizes <= max_patch)[0]:
                bx = tuple(slice(max(0, s.start - 1), s.stop + 1) for s in boxes[i])
                patch = lab[bx] == (i + 1)
                ring = ndimage.binary_dilation(patch, structure=st) & vis[bx] & ~patch
                around = labels[bx][ring]
                if len(around) < 5: continue
                vals, cnts = np.unique(around, return_counts=True)
                top = vals[cnts.argmax()]
                if top == b or not grey[top] or cnts.max() < 0.6 * len(around): continue
                sub = labels[bx]; sub[patch] = top; moved += int(patch.sum())
    log['flattened'] = moved
    return labels


def ramp_tones(occ):
    """tone per cell: 0 base, 1 shade, 2 highlight.
    highlight: up-facing top edges (open above and open on at least one side)
    shade: undersides (open below, above the ground) and recesses (the open cell in front of it is walled on 4+ sides)"""
    tone = np.zeros(occ.shape, np.int8)
    up = ~shifted(occ, (0, 1, 0))
    down = ~shifted(occ, (0, -1, 0))
    side_open = np.zeros_like(occ)
    for d in [(1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1)]:
        side_open |= ~shifted(occ, d)
    ground = np.zeros_like(occ); ground[:, 0, :] = True
    # recess: some open face neighbour of this cell is an empty cell with 4+ filled face neighbours
    walls = sum(shifted(occ, d).astype(np.int8) for d in N6)
    deep = ~occ & (walls >= 4)
    recess = np.zeros_like(occ)
    for d in N6:
        recess |= shifted(deep, d)
    recess &= occ
    tone[occ & ((down & ~ground) | recess)] = 1
    tone[occ & up & side_open] = 2
    return tone


def build_palette_grid(occ, labels, bases, tone):
    pal = voxkit.Palette()
    g = np.zeros(occ.shape, np.uint8)
    for i, (r, gg, b) in enumerate(bases):
        idx = (pal(r, gg, b), pal.shade(pal(r, gg, b), SHADE), pal(min(255, r * HIGHLIGHT), min(255, gg * HIGHLIGHT), min(255, b * HIGHLIGHT)))
        for t in range(3):
            g[occ & (labels == i) & (tone == t)] = idx[t]
    return g, pal


RAMPS = [('full', lambda t: t), ('no highlights', lambda t: np.where(t == 2, 0, t)),
         ('none', lambda t: np.zeros_like(t))]


def qa_noise(rep):
    info = [t for lvl, t in rep if lvl == 'INFO']
    try:
        return float(info[-1].split('surface noise ')[1].split(',')[0])
    except (IndexError, ValueError):
        return None


# ------------------------------------------------------------------ pack files

def pack_readme(vpm):
    return (
        "Made by the ai route (picture -> 3D shape -> h3d_voxelize.py -> vox_finish.py), Local-Brain voxel pipeline.\n"
        "SCALE: %d voxels = 1 metre. The .obj files are in metres - import at scale 1. A .vox voxel is 1/%d m.\n"
        "PIVOT: bottom centre of each model. FRONT: +Z (in the .vox file: +y). x is pre-mirrored for Unity, like every\n"
        "HD pack (a .vox opened in MagicaVoxel shows lettering mirrored; the .obj in the game is the right way round).\n"
        "Folders: vox\\  obj\\  previews\\   QA_summary.txt (one block per model), READY.txt when every model passed.\n"
        "Colours: up to %d base colours, each a 3-tone ramp (base, shade x%.2f, highlight x%.2f).\n"
    ) % (vpm, vpm, MAX_BASES, SHADE, HIGHLIGHT)


def update_pack_status(root, name, passed, block=None):
    """per-model store (vox_finish_status.json): PASS / FAIL and the model's QA block. QA_summary.txt is rewritten from
    it, one block per model (a re-run replaces that model's block). READY.txt only when every model passed."""
    p = os.path.join(root, STATUS_FILE)
    st = {}
    if os.path.isfile(p):
        try: st = json.load(open(p, encoding='utf-8'))
        except ValueError: st = {}
    st = {k: (v if isinstance(v, dict) else {'status': v, 'qa': ''}) for k, v in st.items()}   # 1a files held a string
    st[name] = {'status': 'PASS' if passed else 'FAIL', 'qa': block if block is not None else st.get(name, {}).get('qa', '')}
    with open(p, 'w', encoding='utf-8', newline='\n') as fh: json.dump(st, fh, indent=1, sort_keys=True)
    with open(os.path.join(root, 'QA_summary.txt'), 'w', encoding='utf-8', newline='\n') as fh:
        fh.write('%s - QA, one block per model (vox_finish.py). %d models, %d FAIL\n\n' % (
            os.path.basename(os.path.normpath(root)), len(st), sum(v['status'] != 'PASS' for v in st.values())))
        for k in sorted(st):
            fh.write(st[k]['qa'].rstrip('\n') + '\n\n')
    ready = os.path.join(root, 'READY.txt')
    if st and all(v['status'] == 'PASS' for v in st.values()):
        with open(ready, 'w', encoding='utf-8', newline='\n') as fh:
            fh.write('READY %s - %d models, 0 FAIL (vox_finish.py)\n' % (time.strftime('%Y-%m-%d %H:%M'), len(st)))
    elif os.path.isfile(ready):
        os.remove(ready)
    return {k: v['status'] for k, v in st.items()}


# ------------------------------------------------------------------ main

def finish(in_vox, name, vpm=16, kind='prop', pack='AI_HD', out='.', symmetric=None, concept=None, report=None,
           grid=None, rgba=None, yaw=0, nose=None, notes=(), warns=(), flatten=False):
    """run every step; returns (passed, info). `grid`/`rgba` may be given instead of `in_vox` (tests; already in the
    voxkit grid frame). yaw: 0/90/180/270 or 'auto' (vehicles: longer ground side to z, nose from `nose`)."""
    t0 = time.time()
    log = {'name': name, 'in': in_vox, 'vpm': vpm, 'kind': kind, 'pack': pack, 'concept': concept}
    if kind not in KINDS:
        raise SystemExit('vox_finish: unknown --kind %s (one of %s)' % (kind, ', '.join(KINDS)))
    if grid is None:
        grid, rgba = read_vox(in_vox)
        grid = to_pack_grid(grid)
    if not (grid > 0).any():
        raise SystemExit('vox_finish: %s is empty' % name)
    extra = [('WARN', w) for w in warns]
    if str(yaw) == 'auto':
        yaw, why = auto_yaw(grid > 0, nose)
        log['yaw_auto'] = why
        if 'not checked' in why or (nose is None and why.startswith('long side already')):
            extra.append(('WARN', 'nose end not checked: set yaw= on the job (%s)' % why))
    yaw = int(yaw)
    grid = turn_yaw(grid, yaw)
    log['yaw'] = yaw
    occ = grid > 0
    rgb = grid_rgb(grid, rgba)
    log['voxels_in'] = int(occ.sum())
    occ, rgb = crop_ground_centre(occ, rgb)
    if KINDS[kind] in SPIKE_KINDS:
        occ, rgb = prune_spikes(occ, rgb, log)
        if log['spikes_pruned'][0]:
            notes = list(notes) + ['pruned %d thin spike(s) off the top (%d voxels) before %s' % (
                log['spikes_pruned'][0], log['spikes_pruned'][1], 'mirroring' if symmetric == 'x' else 'thickening')]
    if symmetric == 'x':
        occ, rgb = mirror_x(occ, rgb)
    occ, rgb = clean_shape(occ, rgb, log)
    occ, rgb = crop_ground_centre(occ, rgb)
    if max(occ.shape) > 256:
        raise SystemExit('vox_finish: %s is %d x %d x %d voxels at %d per metre - over 256 on a side. No splitting in '
                         'this phase: make it at a lower density or split it by hand.' % ((name,) + occ.shape + (vpm,)))
    labels, bases = base_colours(occ, rgb, log)
    labels = majority_filter(occ, labels, log)
    if flatten:
        labels = flatten_faces(occ, labels, bases, log)
    tone0 = ramp_tones(occ)
    category = KINDS[kind]
    root = os.path.join(out, pack)
    os.makedirs(root, exist_ok=True)
    old = (voxkit.V, voxkit.VPM, qa.VPM, dict(qa.CATEGORIES))
    voxkit.V = 1.0 / vpm; voxkit.VPM = vpm; qa.VPM = vpm
    qa.CATEGORIES['monument'] = MONUMENT
    try:
        # self-limiting ramp: full; over the noise limit -> no highlights; still over -> no ramp. qa's limits untouched.
        tried = []
        for ramp_name, fn in RAMPS:
            g, pal = build_palette_grid(occ, labels, bases, fn(tone0))
            m = voxkit.Model(name, *g.shape, pal); m.g = g
            rep = qa.check(m, category)
            nz = qa_noise(rep); tried.append('%s %.2f' % (ramp_name, nz if nz is not None else -1))
            if nz is None or nz <= RAMP_NOISE_LIMIT: break
        log['ramp'] = ramp_name; log['ramp_tried'] = tried
        rep = list(rep)
        if category == 'vehicle':
            idx = np.argwhere(g > 0); ext = idx.max(0) - idx.min(0) + 1
            if ext[0] > ext[2]:
                rep.insert(0, ('FAIL', 'vehicle is not facing front: its longer ground side runs along x (%d > %d voxels) '
                                       '- use --yaw' % (ext[0], ext[2])))
        # qa's own summary line (the last INFO) stays last; extra lines go before it
        summary = rep.pop() if rep and rep[-1][0] == 'INFO' else None
        rep = extra + rep + [('NOTE', t) for t in notes]
        rep.append(('INFO', 'ramp: %s (tried %s), yaw %d%s' % (ramp_name, ', '.join(tried), yaw,
                                                              ', symmetric x' if symmetric == 'x' else '')))
        if summary: rep.append(summary)
        line = voxkit.export_all(m, root)
        rep_txt = qa.format_report(m, category, rep, line)
    finally:
        voxkit.V, voxkit.VPM, qa.VPM = old[0], old[1], old[2]
        qa.CATEGORIES.clear(); qa.CATEGORIES.update(old[3])
    fails = [t for lvl, t in rep if lvl == 'FAIL']
    passed = not fails
    block = '[%s] %s %s at %d per m, from %s\n%s' % (time.strftime('%Y-%m-%d %H:%M'), name, kind, vpm,
                                                    os.path.basename(in_vox or 'grid'), rep_txt)
    with open(os.path.join(root, 'README.txt'), 'w', encoding='utf-8', newline='\n') as fh:
        fh.write('%s - ai route voxel pack\n%s\n' % (pack, '=' * (len(pack) + 22)) + pack_readme(vpm))
    st = update_pack_status(root, name, passed, block)
    noise = [t for lvl, t in rep if lvl == 'INFO']
    log.update({'shape': list(g.shape), 'size_m': [round(s / vpm, 2) for s in g.shape], 'colours_out': int(len(np.unique(g[g > 0]))),
                'qa': [[lvl, t] for lvl, t in rep], 'passed': passed, 'pack_ready': all(v == 'PASS' for v in st.values()),
                'seconds': round(time.time() - t0, 1), 'export': line.strip()})
    print('%s  %s  QA %s%s' % (line.rstrip(), kind, 'PASS' if passed else 'FAIL', ('  - ' + '; '.join(fails)) if fails else ''))
    for t in noise[-2:]: print('   ' + t[:170])
    if report:
        with open(report, 'w', encoding='utf-8', newline='\n') as fh: json.dump(log, fh, indent=1)
    return passed, log


def main(argv=None):
    ap = argparse.ArgumentParser(description='finish an h3d_voxelize .vox into a pack-format model (voxkit + qa)')
    ap.add_argument('vox')
    ap.add_argument('--name', required=True)
    ap.add_argument('--vpm', type=int, default=16, help='voxels per metre (low rez 16; high rez later)')
    ap.add_argument('--kind', default='prop', choices=sorted(KINDS))
    ap.add_argument('--pack', default='AI_HD')
    ap.add_argument('--out', default='.')
    ap.add_argument('--symmetric', choices=['x'])
    ap.add_argument('--concept', help='the cut-out the model was made from (recorded in the report)')
    ap.add_argument('--report', help='write a JSON report here')
    ap.add_argument('--yaw', default='0', choices=['0', '90', '180', '270', 'auto'],
                    help='turn first: 90 = right side becomes the front, 270 = left side, 180 = back; auto = vehicles: '
                         'longer ground side to z')
    ap.add_argument('--nose', choices=['left', 'right'], help="with --yaw auto: where the vehicle's front pointed in the concept picture")
    ap.add_argument('--note', action='append', default=[], help='a line for the QA block (e.g. UNPAINTED: front-picture colours)')
    ap.add_argument('--warn', action='append', default=[], help='a WARN line for the QA block')
    ap.add_argument('--flatten', action='store_true', help='experimental: flatten grey/black speckle on flat faces')
    a = ap.parse_args(argv)
    passed, _ = finish(a.vox, a.name, a.vpm, a.kind, a.pack, a.out, a.symmetric, a.concept, a.report,
                       yaw=a.yaw, nose=a.nose, notes=a.note, warns=a.warn, flatten=a.flatten)
    return 0 if passed else 1


if __name__ == '__main__':
    sys.exit(main())

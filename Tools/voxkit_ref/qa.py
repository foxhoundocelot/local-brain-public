"""qa - automatic checks for HD voxel assets. FAIL = must fix, WARN = look at it."""
import numpy as np
from scipy import ndimage

VPM = 16
# expected real-world size ranges in metres: (min_w, max_w, min_h, max_h)  w = max(x, z)
CATEGORIES = {
    "building": (4.0, 60.0, 3.0, 120.0),
    "enterable": (4.0, 60.0, 3.0, 120.0),
    "vehicle": (1.5, 14.0, 1.2, 4.5),
    "prop": (0.1, 6.0, 0.05, 6.0),
    "character": (0.3, 1.2, 1.4, 2.1),
    "animal": (0.2, 2.5, 0.15, 2.0),
    "tree": (0.5, 12.0, 1.5, 20.0),
    "road": (2.0, 64.0, 0.0, 12.0),
    "sign": (0.2, 8.0, 0.2, 8.0),
}


def check(m, category, noise_model=None):
    g = m.g; occ = g > 0; out = []
    SX, SY, SZ = g.shape

    def add(level, msg): out.append((level, msg))
    if not occ.any():
        add("FAIL", "model is empty"); return out
    # --- grid size for MagicaVoxel
    if max(g.shape) > 256: add("INFO" if category == "enterable" else "FAIL", f"grid {g.shape} exceeds 256 on an axis - " + ("parts are split sideways on export" if category == "enterable" else "split into parts"))
    # --- real size (bounding box of filled voxels)
    xs, ys, zs = np.where(occ)
    w = (max(xs.max() - xs.min(), zs.max() - zs.min()) + 1) / VPM
    h = (ys.max() - ys.min() + 1) / VPM
    lo_w, hi_w, lo_h, hi_h = CATEGORIES[category]
    if not (lo_w <= w <= hi_w): add("FAIL", f"footprint {w:.2f} m outside {lo_w}-{hi_w} m for a {category} (true scale is 16 voxels = 1 m)")
    if not (lo_h <= h <= hi_h): add("FAIL", f"height {h:.2f} m outside {lo_h}-{hi_h} m for a {category}")
    # --- grounded at y = 0
    if ys.min() != 0: add("FAIL", f"lowest voxel is at y={ys.min()}, not 0 (pivot must be bottom centre)")
    # --- floating parts (26-connectivity)
    lab, n = ndimage.label(occ, structure=np.ones((3, 3, 3)))
    if n > 1:
        sizes = ndimage.sum(occ, lab, range(1, n + 1))
        main = int(np.argmax(sizes)) + 1
        for i in range(1, n + 1):
            if i == main: continue
            p = np.argwhere(lab == i); mn, mx = p.min(0), p.max(0)
            if mn[1] == 0: continue          # separate but standing on the ground is fine
            add("FAIL" if sizes[i - 1] > 6 else "WARN",
                f"floating part: {int(sizes[i - 1])} voxels at x{mn[0]}-{mx[0]} y{mn[1]}-{mx[1]} z{mn[2]}-{mx[2]}")
    # --- sealed cavities (hidden faces; fill them solid)
    empty = ~occ
    lab_e, ne = ndimage.label(np.pad(empty, 1, constant_values=True))
    outside = lab_e[0, 0, 0]
    sealed = int(((lab_e != outside) & (lab_e > 0)).sum())
    if sealed > 200 and category != "enterable": add("WARN", f"{sealed} sealed empty voxels inside - fill solid (they export as hidden faces)")
    # --- colours
    ncol = len(np.unique(g[occ]))
    if ncol > 64: add("WARN", f"{ncol} colours - the style uses chosen 3-tone ramps, usually 12-50")
    if ncol < 4: add("WARN", f"only {ncol} colours - looks flat; add shade/highlight tones")
    # --- surface noise (share of surface voxels touching a different colour)
    if noise_model is not None:
        g = noise_model.g; occ = g > 0
    # visible-surface noise: for every face direction, compare each visible face with its in-plane
    # neighbours that face the same way (what the eye sees), not with the voxel behind it
    pad = np.pad(g, 1); core = (slice(1, -1),) * 3
    tot = 0; dif = 0
    for ax in range(3):
        for s_ in (1, -1):
            face = occ & (np.roll(pad, s_, axis=ax)[core] == 0)
            fp = np.pad(face, 1)
            d = np.zeros_like(face)
            for ax2 in range(3):
                if ax2 == ax: continue
                for t in (1, -1):
                    nf = np.roll(fp, t, axis=ax2)[core]
                    nc = np.roll(pad, t, axis=ax2)[core]
                    d |= face & nf & (nc != g)
            tot += int(face.sum()); dif += int(d.sum())
    exposed = occ; diff = occ
    surf = tot
    ratio = dif / max(tot, 1)
    if ratio > 0.60: add("FAIL", f"surface noise {ratio:.2f} - speckled mush (old Opus packs 0.62-0.87). Use patterns + 3-tone ramps, not random jitter")
    elif ratio > 0.50: add("WARN", f"surface noise {ratio:.2f} - on the busy side (Fable 0.02-0.40)")
    elif ratio < 0.04 and surf > 2000: add("WARN", f"surface noise {ratio:.2f} - big flat areas; add trims, joints, props")
    # --- detail density: count distinct small features on top surfaces (props) for buildings
    if category in ("building", "enterable"):
        top = occ & np.concatenate([~occ[:, 1:, :], np.ones((SX, 1, SZ), bool)], axis=1)
        roof_y = int(np.percentile(np.where(top)[1], 90))
        above = occ[:, roof_y + 1:, :]
        nprops = ndimage.label(above, structure=np.ones((3, 3, 3)))[1] if above.size else 0
        if nprops < 3: add("WARN", f"only {nprops} rooftop objects - the style wants busy roofs (AC, vents, hatch, mast)")
    add("INFO", f"{w:.2f} m footprint, {h:.2f} m tall, {ncol} colours, surface noise {ratio:.2f}, {int(occ.sum())} voxels")
    return out


def format_report(m, category, rep, export_line):
    fails = [r for r in rep if r[0] == "FAIL"]; warns = [r for r in rep if r[0] == "WARN"]
    head = f"QA {m.name} ({category}): {'FAIL' if fails else 'PASS'}  ({len(fails)} fail, {len(warns)} warn)"
    lines = [head] + [f"  [{l}] {t}" for l, t in rep]
    if export_line: lines.append(export_line)
    return "\n".join(lines) + "\n"

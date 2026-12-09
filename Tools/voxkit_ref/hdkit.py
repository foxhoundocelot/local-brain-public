"""hdkit - the locked HD voxel style for Bodega Empire / VoxelCity / life sim.
Built on Fable's voxkit (Nov 3 CivicHD pack). Every asset script does:
    from hdkit import *
    m = Model("Name", sx, sy, sz, pal)   ... build ...
    finish(m, "building")                # export + QA + preview
Rules live in STYLE.md. Grid: g[x,y,z], y up, front = +Z, 16 voxels = 1 m.
"""
import math, random, os, sys
from voxkit import Palette, Model, export_all, render_preview, VPM, V

random.seed(7)
pal = Palette()

# ------------------------------------------------ locked material palette
# Every material is a 3-tone ramp: base, shade (_D), highlight (_L). Add new
# materials the same way (shade ~0.82x, highlight ~1.1x) - never random jitter.
BLK = pal(28, 28, 31); BLK2 = pal(40, 40, 44)
DKGRAY = pal(70, 72, 76); GRAY = pal(118, 120, 124); LTGRAY = pal(168, 170, 172)
WHITE = pal(238, 238, 234); CHROME = pal(205, 208, 212); CHROME2 = pal(160, 164, 170)
GLASS = pal(60, 92, 128); GLASS_L = pal(96, 138, 178); GLASS_HI = pal(150, 190, 220)
RED = pal(198, 36, 32); RED_D = pal(150, 24, 22)
AMBER = pal(245, 170, 30); ORANGE = pal(240, 120, 20)
RUBBER = pal(34, 34, 36)
STONE = pal(214, 206, 190); STONE_D = pal(190, 182, 166); STONE_L = pal(228, 222, 208)
CONC = pal(176, 174, 168); CONC_D = pal(156, 154, 148); CURB = pal(206, 204, 198)
ASPH = pal(60, 60, 64); YPAINT = pal(238, 190, 40); WPAINT = pal(230, 230, 224)
ROOFG = pal(96, 96, 100); ROOFG2 = pal(84, 84, 88)
LAMP = pal(255, 240, 190)
LEAF = pal(78, 142, 58); LEAF_D = pal(62, 120, 46); LEAF_L = pal(104, 168, 70)
SOIL = pal(96, 72, 50)

BRICK_RED = ((158, 62, 44), (172, 72, 52), (140, 54, 40), (150, 96, 80))      # tones..., mortar
BRICK_BUFF = ((176, 140, 100), (190, 154, 112), (158, 124, 88), (206, 196, 176))
BRICK_BROWN = ((112, 74, 56), (126, 86, 64), (98, 64, 48), (168, 150, 130))


def ramp(r, g, b):
    """3-tone material: (base, shade, highlight)"""
    return pal(r, g, b), pal(r * .82, g * .82, b * .82), pal(min(255, r * 1.12), min(255, g * 1.12), min(255, b * 1.12))


def brick_set(spec):
    *tones, mortar = spec
    return tuple(pal(*t) for t in tones), pal(*mortar)


# ------------------------------------------------ text (always use these)
def text_front(m, s, cx, y, z, c, scale=1):
    """text on a +Z (front) face, centred on cx, reads correctly for the viewer"""
    tw = m.text_width(s, scale) - scale
    return m.text(s, cx + tw // 2, y, z, '-x', c, scale)


def text_back(m, s, cx, y, z, c, scale=1):
    tw = m.text_width(s, scale) - scale
    return m.text(s, cx - tw // 2, y, z, 'x', c, scale)


def text_right(m, s, x, y, cz, c, scale=1):
    """text on a +X face, centred on cz"""
    tw = m.text_width(s, scale) - scale
    return m.text(s, x, y, cz - tw // 2, 'z', c, scale)


def text_left(m, s, x, y, cz, c, scale=1):
    tw = m.text_width(s, scale) - scale
    return m.text(s, x, y, cz + tw // 2, '-z', c, scale)


# ------------------------------------------------ surfaces
def brick_wall(m, x0, x1, y0, y1, z0, z1, spec=BRICK_RED, course=4, brick=8, vary=0.35):
    """solid box with running-bond brick on its 4 side faces (course every 4, mortar line) - vectorised"""
    import numpy as _np
    tones, mortar = brick_set(spec)
    m.box(x0, x1, y0, y1, z0, z1, tones[0])
    rng = _np.random.default_rng(abs(hash((x0, x1, y0, y1, z0, z1))) % (2 ** 32))
    tarr = _np.array(tones, _np.uint8)
    def fn(U, Y):
        c = Y // course
        off = _np.where(c % 2 == 1, brick // 2, 0)
        pick = _np.where(rng.random((U.shape[0], Y.shape[1])) < vary, tarr[rng.integers(0, len(tones), (U.shape[0], Y.shape[1]))], tones[0])
        joint = ((U + off) % brick == brick - 1) | (Y % course == course - 1)
        return _np.where(joint, mortar, pick)
    paint_sides(m, x0, x1, y0, y1, z0, z1, fn)


def flat_roof(m, x0, x1, y, z0, z1, patches=40):
    m.box(x0, x1, y, y, z0, z1, ROOFG)
    for _ in range(patches):
        x = random.randrange(x0 + 2, max(x0 + 3, x1 - 6)); z = random.randrange(z0 + 2, max(z0 + 3, z1 - 6))
        m.box(x, x + random.randrange(2, 6), y, y, z, z + random.randrange(2, 6), ROOFG2)


def sidewalk(m, x0, x1, z0, z1, joint=16):
    m.box(x0, x1, 0, 1, z0, z1, CONC)
    for x in range(x0, x1 + 1, joint): m.box(x, x, 1, 1, z0, z1, CONC_D)
    for z in range(z0, z1 + 1, joint): m.box(x0, x1, 1, 1, z, z, CONC_D)
    m.box(x0, x1, 0, 2, z1 - 1, z1, CURB)


def stone_band(m, x0, x1, y0, y1, z, d=1, c=None):
    m.box(x0, x1, y0, y1, z, z + d, c or STONE)


def cornice(m, x0, x1, y, zface, depth=2, dentils=True):
    m.box(x0 - 1, x1 + 1, y, y + 4, zface, zface + depth, STONE)
    if dentils:
        for x in range(x0, x1 + 1, 4): m.box(x, x + 1, y - 1, y - 1, zface + 1, zface + 1, STONE_D)


# ------------------------------------------------ openings
def window_z(m, x0, x1, y0, y1, zp, d=1, frame=WHITE, mullion=True):
    """window on a wall face at z=zp (d=+1 for a front/+Z face, -1 for a back face)"""
    inner = zp - d
    m.box(x0, x1, y0, y1, zp, zp, frame); m.box(x0 + 1, x1 - 1, y0 + 1, y1 - 1, zp, zp, 0)
    m.box(x0 + 1, x1 - 1, y0 + 1, y1 - 1, inner, inner, GLASS)
    m.box(x0 + 1, x1 - 1, y1 - 3, y1 - 1, inner, inner, GLASS_L)
    if mullion:
        mx = (x0 + x1) // 2; m.box(mx, mx, y0 + 1, y1 - 1, inner, inner, frame)
        my = (y0 + y1) // 2; m.box(x0 + 1, x1 - 1, my, my, inner, inner, frame)
    m.box(x0 - 1, x1 + 1, y0 - 1, y0 - 1, zp, zp + d, STONE)
    m.box(x0 - 1, x1 + 1, y1 + 1, y1 + 2, zp, zp, STONE_D)


def window_x(m, xp, d, y0, y1, z0, z1, frame=WHITE, mullion=True):
    inner = xp - d
    m.box(xp, xp, y0, y1, z0, z1, frame); m.box(xp, xp, y0 + 1, y1 - 1, z0 + 1, z1 - 1, 0)
    m.box(inner, inner, y0 + 1, y1 - 1, z0 + 1, z1 - 1, GLASS)
    m.box(inner, inner, y1 - 3, y1 - 1, z0 + 1, z1 - 1, GLASS_L)
    if mullion:
        mz = (z0 + z1) // 2; m.box(inner, inner, y0 + 1, y1 - 1, mz, mz, frame)
        my = (y0 + y1) // 2; m.box(inner, inner, my, my, z0 + 1, z1 - 1, frame)
    m.box(xp, xp + d, y0 - 1, y0 - 1, z0 - 1, z1 + 1, STONE)
    m.box(xp, xp, y1 + 1, y1 + 2, z0 - 1, z1 + 1, STONE_D)


def awning_z(m, x0, x1, ytop, zface, depth=15, c1=RED, c2=WHITE, stripe=4):
    """sloped striped awning on a +Z face with a valance and side arms"""
    for k in range(depth):
        y = ytop - k // 2; z = zface + 1 + k
        for x in range(x0, x1 + 1):
            c = c1 if ((x - x0) // stripe) % 2 == 0 else c2
            m.set(x, y, z, c); m.set(x, y + 1, z, c)
    yv = ytop - depth // 2
    for x in range(x0, x1 + 1):
        m.box(x, x, yv - 5, yv, zface + depth, zface + depth, c1 if ((x - x0) // stripe) % 2 == 0 else LTGRAY)
    m.box(x0, x0, yv - 3, ytop + 1, zface + 1, zface + depth, BLK2)
    m.box(x1, x1, yv - 3, ytop + 1, zface + 1, zface + depth, BLK2)


# ------------------------------------------------ props (Fable originals + new)
def ac_unit(m, x, y, z, w=14, h=10, d=14):
    m.box(x, x + w, y, y + h, z, z + d, LTGRAY); m.box(x, x + w, y + h - 1, y + h, z, z + d, GRAY)
    m.cyl_y((2 * x + w) // 2, (2 * z + d) // 2, y + h, y + h + 1, w // 2 - 2, DKGRAY)
    m.cyl_y((2 * x + w) // 2, (2 * z + d) // 2, y + h + 1, y + h + 1, w // 2 - 4, BLK2)
    for i in range(1, h - 1, 2):
        m.box(x + w, x + w, y + i, y + i, z + 1, z + d - 1, GRAY); m.box(x, x + w, y + i, y + i, z + d, z + d, GRAY)


def vent(m, x, y, z):
    m.box(x, x + 3, y, y + 10, z, z + 3, GRAY); m.box(x - 1, x + 4, y + 10, y + 12, z - 1, z + 4, LTGRAY)
    m.box(x, x + 3, y + 13, y + 13, z, z + 3, LTGRAY)


def skylight(m, x0, x1, y, z0, z1):
    FR = pal(140, 142, 146)
    m.box(x0, x1, y, y + 2, z0, z1, FR); m.box(x0 + 1, x1 - 1, y + 1, y + 3, z0 + 1, z1 - 1, GLASS_HI)
    m.box(x0 + 2, x1 - 2, y + 3, y + 4, z0 + 2, z1 - 2, GLASS_L); m.box(x0 + 3, x1 - 3, y + 5, y + 5, z0 + 3, z1 - 3, GLASS_HI)
    mx = (x0 + x1) // 2; m.box(mx, mx, y + 1, y + 5, z0 + 1, z1 - 1, FR)


def roof_hatch(m, x, y, z, w=14):
    m.box(x, x + w, y, y + 3, z, z + w, GRAY); m.box(x + 1, x + w - 1, y + 3, y + 3, z + 1, z + w - 1, DKGRAY)


def antenna(m, x, y, z, h=26):
    m.box(x, x, y, y + h, z, z, DKGRAY)
    for k, w in ((h - 8, 8), (h - 4, 6), (h, 4)): m.box(x - w, x + w, y + k, y + k, z, z, CHROME2)


def planter(m, x0, x1, z0, z1, y):
    PC = pal(190, 186, 178)
    m.box(x0, x1, y, y + 8, z0, z1, PC); m.box(x0 + 1, x1 - 1, y + 8, y + 8, z0 + 1, z1 - 1, SOIL)
    for x in range(x0 + 2, x1 - 1):
        for z in range(z0 + 2, z1 - 1):
            if random.random() < 0.8:
                m.box(x, x, y + 9, y + 8 + random.choice((2, 3, 4, 5)), z, z, random.choice((LEAF, LEAF_D, LEAF_L)))


def lamp_post(m, x, z, y, arm=-8):
    """arm < 0 reaches toward -Z (over the sidewalk from a kerb), > 0 toward +Z"""
    s = 1 if arm > 0 else -1
    m.box(x - 1, x + 1, y, y + 1, z - 1, z + 1, DKGRAY); m.box(x, x, y, y + 62, z, z, BLK2)
    m.box(x, x, y + 62, y + 63, min(z, z + arm), max(z, z + arm), BLK2)
    hz = z + arm
    m.box(x - 2, x + 2, y + 60, y + 62, hz - 3, hz + 2, DKGRAY); m.box(x - 1, x + 1, y + 59, y + 59, hz - 2, hz + 1, LAMP)


def hydrant(m, x, z, y):
    m.box(x - 1, x + 1, y, y + 2, z - 1, z + 1, RED_D); m.box(x - 1, x + 1, y + 2, y + 10, z - 1, z + 1, RED)
    m.box(x - 3, x + 3, y + 6, y + 7, z - 1, z + 1, RED); m.box(x - 1, x + 1, y + 6, y + 7, z + 2, z + 2, RED)
    m.box(x - 1, x + 1, y + 10, y + 12, z - 1, z + 1, RED_D); m.box(x, x, y + 12, y + 13, z, z, CHROME2)


def trash_can(m, x, z, y, c=None):
    G, GD, _ = ramp(44, 92, 60) if c is None else c
    m.cyl_y(x, z, y, y + 14, 4, G); m.cyl_y(x, z, y + 14, y + 15, 5, GD)


def sandwich_board(m, x0, z, y, lines, w=24):
    m.box(x0, x0 + w, y, y + 20, z, z, BLK2); m.box(x0 + 1, x0 + w - 1, y + 2, y + 19, z + 1, z + 1, BLK)
    for i, t in enumerate(lines[:2]): text_front(m, t, x0 + w // 2, y + 12 - i * 7, z + 2, WHITE)
    m.box(x0, x0, y, y + 6, z + 1, z + 3, BLK2); m.box(x0 + w, x0 + w, y, y + 6, z + 1, z + 3, BLK2)


def wheel_x(m, cx_range, cy, cz, r=10):
    a, b = cx_range
    m.cyl_x(0, cy, cz, r, a, b, RUBBER); m.cyl_x(0, cy, cz, r // 2, a, b, LTGRAY); m.cyl_x(0, cy, cz, 2, a, b, DKGRAY)


# ------------------------------------------------ finish: export + QA + preview
def finish(m, category, out_root=None):
    import qa
    out_root = out_root or os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), "out", m.name)
    rep = qa.check(m, category)
    os.makedirs(out_root, exist_ok=True)
    line = export_all(m, out_root) if max(m.g.shape) <= 256 else None
    rep_txt = qa.format_report(m, category, rep, line)
    with open(os.path.join(out_root, "QA.txt"), "w") as fh:
        fh.write(rep_txt)
    print(rep_txt)
    return rep


# ------------------------------------------------ other wall finishes (patterns, never jitter)
def paint_sides(m, x0, x1, y0, y1, z0, z1, fn):
    """repaint the 4 outer side faces of a box: fn(U, Y) -> colour array (numpy, vectorised), U = run along the face"""
    import numpy as _np
    g = m.g
    Y = _np.arange(y1 - y0 + 1)[None, :]
    for (u0, u1, face) in ((x0, x1, ("z", z0)), (x0, x1, ("z", z1)), (z0, z1, ("x", x0)), (z0, z1, ("x", x1))):
        U = _np.arange(u1 - u0 + 1)[:, None]
        pat = _np.broadcast_to(_np.asarray(fn(U, Y), dtype=_np.uint8), (U.shape[0], Y.shape[1]))
        sl = g[u0:u1 + 1, y0:y1 + 1, face[1]] if face[0] == "z" else g[face[1], y0:y1 + 1, u0:u1 + 1].T
        mask = sl > 0
        if face[0] == "z": g[u0:u1 + 1, y0:y1 + 1, face[1]] = _np.where(mask, pat, sl)
        else: g[face[1], y0:y1 + 1, u0:u1 + 1] = _np.where(mask, pat, sl).T


def parallel_jobs():
    """how many buildings to build at once: HDVOX_JOBS, else half the logical CPUs, capped by RAM (~1.5 GB each)"""
    if os.environ.get("HDVOX_JOBS"): return max(1, int(os.environ["HDVOX_JOBS"]))
    cpu = os.cpu_count() or 2
    ram_gb = 8.0
    try:
        if os.name == "nt":
            import ctypes
            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                            ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            st = MS(); st.dwLength = ctypes.sizeof(MS); ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
            ram_gb = st.ullAvailPhys / 2 ** 30
        else:
            ram_gb = os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2 ** 30
    except Exception:
        pass
    return max(1, min(cpu // 2, int(ram_gb / 1.5), 8))


def _lazy(kind, rgb, make):
    return dict(kind=kind, rgb=tuple(rgb), make=make)


def materialize(mat):
    """turn a lazy material into dict(fill=..., fn=...) (takes palette slots only now)"""
    if isinstance(mat, dict) and "fill" not in mat:
        fill, fn = mat["make"](*ramp(*mat["rgb"])); mat["fill"] = fill; mat["fn"] = fn
    return mat


def mat_fill(mat):
    """base colour index of any wall material (lazy dict or brick spec)"""
    return materialize(mat)["fill"] if isinstance(mat, dict) else pal(*mat[0])


def stucco(rgb):
    """smooth painted render: base, control joint every 2 m of height, darker plinth"""
    import numpy as _np
    return _lazy("stucco", rgb, lambda B, D, L: (B, lambda u, y: _np.where((y < 6) | (y % 32 == 31), D, _np.where(y % 32 == 30, L, B)) + 0 * u))


def siding(rgb):
    """lap siding: 4-voxel boards with a shadow line under each board and corner boards"""
    import numpy as _np
    return _lazy("siding", rgb, lambda B, D, L: (B, lambda u, y: _np.where(u < 2, WHITE, _np.where(y % 4 == 0, D, _np.where(y % 4 == 3, L, B)))))


def finish_box(m, x0, x1, y0, y1, z0, z1, material):
    """solid box in a wall material: a BRICK_* spec or stucco()/siding()"""
    if isinstance(material, dict):
        materialize(material)
        m.box(x0, x1, y0, y1, z0, z1, material["fill"])
        paint_sides(m, x0, x1, y0, y1, z0, z1, material["fn"])
    else:
        brick_wall(m, x0, x1, y0, y1, z0, z1, material)


def roof_props(m, x0, x1, z0, z1, y, seed, big=False, billboard_text=None, water_tank=False):
    """varied rooftop clutter inside the parapet (x0..x1, z0..z1) at deck height y - deterministic per seed"""
    import random as _r
    r = _r.Random(seed); taken = []
    def place(w, d):
        for _ in range(40):
            x = r.randrange(x0 + 3, max(x0 + 4, x1 - w - 3)); z = r.randrange(z0 + 3, max(z0 + 4, z1 - d - 3))
            if all(x + w + 3 < a or x > b2 + 3 or z + d + 3 < c or z > e + 3 for a, b2, c, e in taken):
                taken.append((x, x + w, z, z + d)); return x, z
        return None
    for _ in range(r.randint(1, 3 if big else 2)):
        w = r.choice((12, 14)); p = place(w, w)
        if p: ac_unit(m, p[0], y, p[1], w=w, h=r.choice((8, 10)), d=w)
    for _ in range(r.randint(1, 3)):
        p = place(5, 5)
        if p: vent(m, p[0] + 1, y, p[1] + 1)
    if r.random() < 0.6:
        p = place(20, 30)
        if p: skylight(m, p[0], p[0] + 20, y, p[1], p[1] + 30)
    if r.random() < 0.5:
        p = place(14, 14)
        if p: roof_hatch(m, p[0], y, p[1])
    if r.random() < 0.5:
        p = place(2, 2)
        if p: antenna(m, p[0] + 8, y, p[1], h=r.choice((18, 26, 34)))
    if water_tank:
        p = place(20, 20)
        if p:
            WD, WDD, WDL = ramp(130, 92, 60); cxv, czv = p[0] + 10, p[1] + 10
            for dx in (-7, 6):
                for dz in (-7, 6): m.box(cxv + dx, cxv + dx + 1, y, y + 14, czv + dz, czv + dz + 1, BLK2)
            m.box(cxv - 8, cxv + 8, y + 14, y + 15, czv - 8, czv + 8, BLK2); m.cyl_y(cxv, czv, y + 16, y + 34, 8, WD)
            for yy in range(y + 18, y + 34, 5): m.cyl_y(cxv, czv, yy, yy, 9, BLK2)
            for k in range(5): m.cyl_y(cxv, czv, y + 35 + k, y + 35 + k, max(1, 8 - k * 2), WDD)
    if billboard_text:
        bx0, bx1 = x0 + 6, x1 - 6; bz = z0 + (z1 - z0) // 3
        for px in (bx0 + 6, bx1 - 6): m.box(px, px + 1, y, y + 30, bz, bz + 1, DKGRAY)
        m.box(bx0, bx1, y + 30, y + 54, bz + 2, bz + 3, WHITE); m.box(bx0 + 1, bx1 - 1, y + 31, y + 53, bz + 4, bz + 4, ramp(*[r.randrange(40, 200) for _ in range(3)])[0])
        tw = m.text_width(billboard_text, 2)
        if tw < bx1 - bx0 - 4: text_front(m, billboard_text, (bx0 + bx1) // 2, y + 38, bz + 5, WHITE, 2)


def panels(rgb, w=32, h=26):
    """precast concrete / metal cladding: panel joints every w across and h up"""
    import numpy as _np
    return _lazy("panels", rgb, lambda B, D, L: (B, lambda u, y: _np.where((u % w == w - 1) | (y % h == h - 1), D, _np.where(y % h == h - 2, L, B))))


def planks(rgb):
    """weathered vertical board-and-batten (frontier)"""
    import numpy as _np
    return _lazy("planks", rgb, lambda B, D, L: (B, lambda u, y: _np.where(u % 6 == 5, D, _np.where(u % 6 == 0, L, B)) + 0 * y))


def solar_array(m, x0, x1, z0, z1, y):
    PV, PVD, PVL = ramp(40, 60, 110)
    for z in range(z0, z1 - 10, 14):
        for k in range(10):
            m.box(x0, x1, y + k // 3, y + k // 3, z + k, z + k, PV if k % 3 else PVL)
        m.box(x0, x1, y, y + 3, z + 10, z + 10, PVD)


def green_roof(m, x0, x1, z0, z1, y, seed=0):
    import random as _r
    r = _r.Random(seed)
    for x in range(x0, x1 + 1, 2):
        for z in range(z0, z1 + 1, 2):
            if r.random() < 0.7: m.box(x, x + 1, y, y + r.choice((0, 0, 1, 2)), z, z + 1, r.choice((LEAF, LEAF_D, LEAF_L)))

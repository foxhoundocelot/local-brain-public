"""voxkit - tiny voxel modelling + export toolkit matching the Bodega / VoxelCity packs.
Grid g[x, y, z] uint8 palette index (0 = empty). y up, front = +Z, 16 voxels = 1 m.
Exports: MagicaVoxel .vox, greedy OBJ/MTL + palette png, isometric preview png.
"""
import math, os, struct
import numpy as np
from PIL import Image, ImageDraw

VPM = 16
V = 1.0 / VPM


class Palette:
    def __init__(self):
        self.cols = {}      # rgb -> index
        self.rgb = {}       # index -> rgb
        self.next = 1

    def __call__(self, r, g, b):
        k = (int(r), int(g), int(b))
        if k not in self.cols:
            if self.next > 255:
                raise RuntimeError("palette full")
            self.cols[k] = self.next
            self.rgb[self.next] = k
            self.next += 1
        return self.cols[k]

    def shade(self, idx, f):
        r, g, b = self.rgb[idx]
        return self(min(255, r * f), min(255, g * f), min(255, b * f))


class Model:
    def __init__(self, name, sx, sy, sz, pal):
        self.name = name
        self.g = np.zeros((sx, sy, sz), np.uint8)
        self.pal = pal

    # ---- primitives (inclusive ranges)
    def box(self, x0, x1, y0, y1, z0, z1, c):
        sx, sy, sz = self.g.shape
        x0, x1 = max(0, min(x0, x1)), min(sx - 1, max(x0, x1))
        y0, y1 = max(0, min(y0, y1)), min(sy - 1, max(y0, y1))
        z0, z1 = max(0, min(z0, z1)), min(sz - 1, max(z0, z1))
        if x1 < x0 or y1 < y0 or z1 < z0:
            return
        self.g[x0:x1 + 1, y0:y1 + 1, z0:z1 + 1] = c

    def clear(self, x0, x1, y0, y1, z0, z1):
        self.box(x0, x1, y0, y1, z0, z1, 0)

    def set(self, x, y, z, c):
        sx, sy, sz = self.g.shape
        if 0 <= x < sx and 0 <= y < sy and 0 <= z < sz:
            self.g[x, y, z] = c

    def cyl_x(self, cx, cy, cz, r, x0, x1, c, hollow=None):
        """cylinder along x axis (a wheel). hollow: inner radius to leave untouched"""
        for y in range(cy - r, cy + r + 1):
            for z in range(cz - r, cz + r + 1):
                d = math.hypot(y - cy + 0.5, z - cz + 0.5)
                if d <= r and (hollow is None or d > hollow):
                    self.box(x0, x1, y, y, z, z, c)

    def cyl_y(self, cx, cz, y0, y1, r, c):
        for x in range(cx - r, cx + r + 1):
            for z in range(cz - r, cz + r + 1):
                if math.hypot(x - cx + 0.5, z - cz + 0.5) <= r:
                    self.box(x, x, y0, y1, z, z, c)

    def text(self, s, x, y, z, axis, c, scale=1, spacing=1):
        """pixel text (3x5 font). axis: 'x' = letters run along +x (face normal +/-z),
        'z' = letters run along +z, '-z' = letters run along -z (so it reads right on a +x face)."""
        cx = 0
        for ch in s.upper():
            rows = FONT.get(ch, FONT[' '])
            w = max(len(r) for r in rows)
            for ry, row in enumerate(rows):
                for rx, bit in enumerate(row):
                    if bit != '#':
                        continue
                    for sy_ in range(scale):
                        for sx_ in range(scale):
                            yy = y + (4 - ry) * scale + sy_
                            off = (cx + rx) * scale + sx_
                            if axis == 'x':
                                self.set(x + off, yy, z, c)
                            elif axis == '-x':      # for a +Z face (viewer sees +x on their left)
                                self.set(x - off, yy, z, c)
                            elif axis == 'z':
                                self.set(x, yy, z + off, c)
                            else:
                                self.set(x, yy, z - off, c)
            cx += w + spacing
        return cx * scale

    def text_width(self, s, scale=1, spacing=1):
        w = 0
        for ch in s.upper():
            w += max(len(r) for r in FONT.get(ch, FONT[' '])) + spacing
        return w * scale


FONT = {
    'A': ["###", "#.#", "###", "#.#", "#.#"], 'B': ["##.", "#.#", "##.", "#.#", "##."],
    'C': ["###", "#..", "#..", "#..", "###"], 'D': ["##.", "#.#", "#.#", "#.#", "##."],
    'E': ["###", "#..", "##.", "#..", "###"], 'F': ["###", "#..", "##.", "#..", "#.."],
    'G': ["###", "#..", "#.#", "#.#", "###"], 'H': ["#.#", "#.#", "###", "#.#", "#.#"],
    'I': ["###", ".#.", ".#.", ".#.", "###"], 'J': ["..#", "..#", "..#", "#.#", "###"],
    'K': ["#.#", "#.#", "##.", "#.#", "#.#"], 'L': ["#..", "#..", "#..", "#..", "###"],
    'M': ["#...#", "##.##", "#.#.#", "#...#", "#...#"], 'N': ["#..#", "##.#", "#.##", "#..#", "#..#"],
    'O': ["###", "#.#", "#.#", "#.#", "###"], 'P': ["###", "#.#", "###", "#..", "#.."],
    'Q': ["###", "#.#", "#.#", "###", "..#"], 'R': ["###", "#.#", "##.", "#.#", "#.#"],
    'S': ["###", "#..", "###", "..#", "###"], 'T': ["###", ".#.", ".#.", ".#.", ".#."],
    'U': ["#.#", "#.#", "#.#", "#.#", "###"], 'V': ["#.#", "#.#", "#.#", "#.#", ".#."],
    'W': ["#...#", "#...#", "#.#.#", "##.##", "#...#"], 'X': ["#.#", "#.#", ".#.", "#.#", "#.#"],
    'Y': ["#.#", "#.#", ".#.", ".#.", ".#."], 'Z': ["###", "..#", ".#.", "#..", "###"],
    '0': ["###", "#.#", "#.#", "#.#", "###"], '1': [".#.", "##.", ".#.", ".#.", "###"],
    '2': ["###", "..#", "###", "#..", "###"], '3': ["###", "..#", "###", "..#", "###"],
    '4': ["#.#", "#.#", "###", "..#", "..#"], '5': ["###", "#..", "###", "..#", "###"],
    '6': ["###", "#..", "###", "#.#", "###"], '7': ["###", "..#", "..#", "..#", "..#"],
    '8': ["###", "#.#", "###", "#.#", "###"], '9': ["###", "#.#", "###", "..#", "###"],
    ' ': ["..", "..", "..", "..", ".."], '-': ["...", "...", "###", "...", "..."],
    '&': [".#.", "#.#", ".#.", "#.#", ".##"], '.': [".", ".", ".", ".", "#"],
}


# ------------------------------------------------------------------ export

def write_vox(m, path):
    g = m.g
    SX, SY, SZ = g.shape
    assert max(SX, SY, SZ) <= 256, "split into parts first"
    idx = np.argwhere(g > 0)
    xyzi = bytearray()
    for (x, y, z) in idx:
        xyzi += bytes((SX - 1 - x, z, y, int(g[x, y, z])))

    def chunk(cid, content, children=b""):
        return cid + struct.pack("<ii", len(content), len(children)) + content + children
    size = chunk(b"SIZE", struct.pack("<iii", SX, SZ, SY))
    xyz = chunk(b"XYZI", struct.pack("<i", len(idx)) + bytes(xyzi))
    rgba = bytearray()
    for i in range(1, 257):
        c = m.pal.rgb.get(i, (200, 0, 200))
        rgba += bytes((c[0], c[1], c[2], 255))
    pal = chunk(b"RGBA", bytes(rgba[:1024]))
    main = chunk(b"MAIN", b"", size + xyz + pal)
    with open(path, "wb") as fh:
        fh.write(b"VOX " + struct.pack("<i", 150) + main)


def _empty(a, axis, shift):
    out = np.ones_like(a)
    if shift > 0:
        sl = [slice(None)] * 3; sl[axis] = slice(0, -1)
        src = [slice(None)] * 3; src[axis] = slice(1, None)
        out[tuple(sl)] = ~a[tuple(src)]
    else:
        sl = [slice(None)] * 3; sl[axis] = slice(1, None)
        src = [slice(None)] * 3; src[axis] = slice(0, -1)
        out[tuple(sl)] = ~a[tuple(src)]
    return out


def render_preview(m, path, max_px=1100, bg=(43, 45, 49), flip=True):
    """Isometric preview. With flip=True the camera looks at the +X / +Z faces (front-right)."""
    g = m.g[::-1, :, ::-1] if flip else m.g
    pal = m.pal.rgb
    SX, SY, SZ = g.shape
    occ = g > 0
    top = occ & _empty(occ, 1, +1)
    west = occ & _empty(occ, 0, -1)
    south = occ & _empty(occ, 2, -1)
    # cheap ambient occlusion
    pad = np.pad(occ, 1)
    ao_top = (pad[0:-2, 2:, 1:-1] | pad[2:, 2:, 1:-1] | pad[1:-1, 2:, 0:-2] | pad[1:-1, 2:, 2:])
    ao_west = (pad[0:-2, 2:, 1:-1] | pad[0:-2, 1:-1, 0:-2] | pad[0:-2, 1:-1, 2:])
    ao_south = (pad[1:-1, 2:, 0:-2] | pad[0:-2, 1:-1, 0:-2] | pad[2:, 1:-1, 0:-2])
    vis = top | west | south
    pts = np.argwhere(vis)
    a = min(3.0, max_px / (SX + SZ))
    b = a * 0.5
    c = a * 0.82
    W = int((SX + SZ) * a) + 8
    H = int((SX + SZ) * b + SY * c) + 8
    ox, oy = SZ * a + 4, (SX + SZ) * b + SY * c + 4
    img = Image.new("RGB", (W, H), bg)
    dr = ImageDraw.Draw(img)

    def P(x, y, z):
        return (ox + (x - z) * a, oy - (x + z) * b - y * c)
    depth = pts[:, 0] + pts[:, 2] - pts[:, 1]
    order = np.argsort(-depth, kind="stable")
    for k in order:
        x, y, z = pts[k]
        col = pal[int(g[x, y, z])]
        if top[x, y, z]:
            f = 0.86 if ao_top[x, y, z] else 1.0
            cc = tuple(int(v * f) for v in col)
            dr.polygon([P(x, y + 1, z), P(x + 1, y + 1, z), P(x + 1, y + 1, z + 1), P(x, y + 1, z + 1)], fill=cc)
        if west[x, y, z]:
            f = 0.66 * (0.86 if ao_west[x, y, z] else 1.0)
            cc = tuple(int(v * f) for v in col)
            dr.polygon([P(x, y, z), P(x, y + 1, z), P(x, y + 1, z + 1), P(x, y, z + 1)], fill=cc)
        if south[x, y, z]:
            f = 0.82 * (0.86 if ao_south[x, y, z] else 1.0)
            cc = tuple(int(v * f) for v in col)
            dr.polygon([P(x, y, z), P(x + 1, y, z), P(x + 1, y + 1, z), P(x, y + 1, z)], fill=cc)
    # crop to content with a margin
    arr = np.asarray(img)
    mask = np.any(arr != np.array(bg, np.uint8), axis=2)
    ys, xs = np.where(mask)
    if len(xs):
        pad_px = 24
        img = img.crop((max(0, xs.min() - pad_px), max(0, ys.min() - pad_px),
                        min(W, xs.max() + pad_px), min(H, ys.max() + pad_px)))
    img.save(path)
    return img


def write_obj(m, folder):
    """Greedy-meshed OBJ (metres, Y up, pivot bottom centre) + MTL + 256x1 palette PNG."""
    g = m.g
    SX, SY, SZ = g.shape
    dims = (SX, SY, SZ)
    verts, uvs, faces = [], [], []
    off = np.array([-SX / 2, 0, -SZ / 2])
    for axis in range(3):
        u, w = (axis + 1) % 3, (axis + 2) % 3
        for sign in (-1, 1):
            for d in range(dims[axis]):
                sl = [slice(None)] * 3; sl[axis] = d
                a = g[tuple(sl)]
                if d + sign < 0 or d + sign >= dims[axis]:
                    nb = np.zeros_like(a)
                else:
                    sl2 = [slice(None)] * 3; sl2[axis] = d + sign
                    nb = g[tuple(sl2)]
                mask = np.where((a > 0) & (nb == 0), a, 0)
                rem = [i for i in range(3) if i != axis]
                if rem != [u, w]:
                    mask = mask.T
                mask = mask.copy()
                nu, nw = mask.shape
                if not mask.any():
                    continue
                for j in range(nw):
                    i = 0
                    if not mask[:, j].any():
                        continue
                    while i < nu:
                        cval = mask[i, j]
                        if cval == 0:
                            i += 1; continue
                        wd = 1
                        while i + wd < nu and mask[i + wd, j] == cval:
                            wd += 1
                        hh = 1
                        while j + hh < nw and np.all(mask[i:i + wd, j + hh] == cval):
                            hh += 1
                        mask[i:i + wd, j:j + hh] = 0
                        o = [0, 0, 0]; o[axis] = d + (1 if sign > 0 else 0); o[u] = i; o[w] = j
                        du = [0, 0, 0]; du[u] = wd
                        dw = [0, 0, 0]; dw[w] = hh
                        q = [np.array(o, float), np.array(o, float) + du, np.array(o, float) + du + dw, np.array(o, float) + dw]
                        q = [(v + off) * V for v in q]
                        n = np.zeros(3); n[axis] = sign
                        if np.dot(np.cross(q[1] - q[0], q[2] - q[0]), n) < 0:
                            q = [q[0], q[3], q[2], q[1]]
                        b0 = len(verts)
                        verts.extend(q)
                        uvs.append(((cval - 0.5) / 256.0, 0.5))
                        faces.append((b0, len(uvs) - 1))
                        i += wd
    name = m.name
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, name + ".obj"), "w") as fh:
        fh.write(f"# {name} - Bodega Voxel\nmtllib {name}.mtl\no {name}\n")
        for v in verts:
            fh.write(f"v {-v[0]:.4f} {v[1]:.4f} {v[2]:.4f}\n")
        for uv in uvs:
            fh.write(f"vt {uv[0]:.6f} {uv[1]:.6f}\n")
        fh.write(f"usemtl {name}_palette\n")
        for b0, t in faces:
            i0, i1, i2, i3 = b0 + 1, b0 + 2, b0 + 3, b0 + 4
            fh.write(f"f {i0}/{t + 1} {i2}/{t + 1} {i1}/{t + 1}\nf {i0}/{t + 1} {i3}/{t + 1} {i2}/{t + 1}\n")
    with open(os.path.join(folder, name + ".mtl"), "w") as fh:
        fh.write(f"newmtl {name}_palette\nKd 1 1 1\nmap_Kd {name}_palette.png\n")
    pal = np.zeros((1, 256, 3), np.uint8)
    for i in range(1, 256):
        pal[0, i - 1] = m.pal.rgb.get(i, (200, 0, 200))
    Image.fromarray(pal).save(os.path.join(folder, name + "_palette.png"))
    return len(faces) * 2


def export_all(m, root):
    os.makedirs(os.path.join(root, "vox"), exist_ok=True)
    os.makedirs(os.path.join(root, "previews"), exist_ok=True)
    write_vox(m, os.path.join(root, "vox", m.name + ".vox"))
    nf = write_obj(m, os.path.join(root, "obj"))
    render_preview(m, os.path.join(root, "previews", m.name + ".png"))
    sx, sy, sz = m.g.shape
    return f"  {m.name:<28}{sx:>4} x {sy:>3} x {sz:>3} voxels  ({sx*V:.2f} x {sy*V:.2f} x {sz*V:.2f} m)  {nf} faces"

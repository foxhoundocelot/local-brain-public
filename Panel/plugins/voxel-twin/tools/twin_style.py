# twin_style.py - Voxel twin plug-in: a smooth painted model's cube grid (from twin_sample.py, run in Blender) -> a voxel twin
# (.vox for MagicaVoxel / voxel games, .obj + .mtl, a before/after picture). The functions below are copied unchanged from the
# voxel buddy tools another chat made on Dec 8 2026 (make_voxel_buddies.py: tint, write_vox, write_obj, draw; twin_build.py: reduce2, quant).
import os, sys, json, struct, collections
from PIL import Image, ImageDraw, ImageEnhance

def tint(c, f): return tuple(max(0, min(255, int(v * f + (255 - v) * max(0, f - 1) * 0.6))) for v in c)

def write_vox(path, vox, size):
    w, h, dp = size; cols = sorted(set(vox.values())); idx = {c: i + 1 for i, c in enumerate(cols)}
    assert len(cols) <= 255
    xyzi = struct.pack('<I', len(vox)) + b''.join(struct.pack('BBBB', x, z, y, idx[c]) for (x, y, z), c in vox.items())
    rgba = b''.join(struct.pack('BBBB', *c, 255) for c in cols) + b'\x00\x00\x00\xff' * (256 - len(cols))
    chunk = lambda n, b: n + struct.pack('<II', len(b), 0) + b
    body = chunk(b'SIZE', struct.pack('<III', w, dp, h)) + chunk(b'XYZI', xyzi) + chunk(b'RGBA', rgba)
    open(path, 'wb').write(b'VOX ' + struct.pack('<I', 150) + b'MAIN' + struct.pack('<II', 0, len(body)) + body)

FACES = [((1, 0, 0), [(1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)]), ((-1, 0, 0), [(0, 0, 1), (0, 1, 1), (0, 1, 0), (0, 0, 0)]),
         ((0, 1, 0), [(0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0)]), ((0, -1, 0), [(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)]),
         ((0, 0, 1), [(0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]), ((0, 0, -1), [(0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0)])]

def write_obj(path, mtlname, vox, size, cube):
    w, h, dp = size; verts = {}; vl = []; by = {}
    def v(p):
        if p not in verts: verts[p] = len(vl) + 1; vl.append(p)
        return verts[p]
    for (x, y, z), c in vox.items():
        for (dx, dy, dz), quad in FACES:
            if (x + dx, y + dy, z + dz) in vox: continue
            by.setdefault(c, []).append([v((x + a, y + b, z + cc)) for a, b, cc in quad])
    with open(path, 'w', newline='\n') as f:
        f.write('# voxel twin, cube %.5f m, front = -Z, feet at y 0\nmtllib %s\n' % (cube, mtlname))
        for x, y, z in vl: f.write('v %.5f %.5f %.5f\n' % ((x - w / 2) * cube, y * cube, (z - dp / 2) * cube))
        for c, quads in by.items():
            f.write('usemtl c%02x%02x%02x\n' % c)
            for q in quads: f.write('f %d %d %d %d\n' % tuple(q))
    return set(by)

def draw(vox, size, s, back=False):
    w, h, dp = size
    if back: vox = {(w - 1 - x, y, dp - 1 - z): c for (x, y, z), c in vox.items()}
    k = s * 0.5; W = int(w * s + dp * k) + 4; H = int(h * s + dp * k) + 4
    im = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    for (x, y, z), c in sorted(vox.items(), key=lambda t: (-t[0][2], t[0][0], t[0][1])):
        ox = 2 + x * s + z * k; oy = H - 2 - y * s - z * k
        if (x, y, z - 1) not in vox: d.rectangle([ox, oy - s, ox + s, oy], fill=c)
        if (x, y + 1, z) not in vox: d.polygon([(ox, oy - s), (ox + s, oy - s), (ox + s + k, oy - s - k), (ox + k, oy - s - k)], fill=tint(c, 1.18))
        if (x + 1, y, z) not in vox: d.polygon([(ox + s, oy), (ox + s, oy - s), (ox + s + k, oy - s - k), (ox + s + k, oy - k)], fill=tint(c, 0.78))
    return im

def reduce2(vox):
    acc = collections.defaultdict(list)
    for x, y, z, r, g, b in vox: acc[(x // 2, y // 2, z // 2)].append((r, g, b))
    out = {}
    for k, v in acc.items():
        if len(v) < 2: continue
        lum = sorted((0.3 * c[0] + 0.6 * c[1] + 0.1 * c[2], c) for c in v); mean = sum(l for l, _ in lum) / len(lum)
        dark = [c for l, c in lum if l < mean * 0.6 and l < 90]; light = [c for l, c in lum if l > mean * 1.5 and l > 200]
        pick = dark if len(dark) >= 2 else light if len(light) >= 3 else v   # eyes, pupils and eye-whites win over the body colour
        out[k] = tuple(sum(c[i] for c in pick) // len(pick) for i in range(3))
    return out

def quant(vox, k, sat):
    keys = list(vox); im = Image.new('RGB', (len(keys), 1)); im.putdata([vox[q] for q in keys])
    im = ImageEnhance.Color(im).enhance(sat); q = im.quantize(k, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).convert('RGB')
    return dict(zip(keys, q.getdata()))


# ---------- the locked "fine" style of twin_build2.py, for one model ----------
# python twin_style.py <grid.json> <front.png or -> <out folder> <name> [colours=24] [halve=1]
#   grid.json comes from twin_sample.py (sample at 128 cubes tall; halving gives 64, the locked style).
#   Writes <out>\<name>_twin.vox / .obj / .mtl and <name>_before_after.png (smooth original | voxel front | voxel back).
def main(argv):
    grid, front, out, name = argv[1:5]
    k = int(argv[5]) if len(argv) > 5 else 24
    halve = (argv[6] != '0') if len(argv) > 6 else True
    d = json.load(open(grid))
    if halve:
        vox = quant(reduce2(d['vox']), k, 1.1); size = tuple((v + 1) // 2 for v in d['size'])
    else:
        vox = quant({(x, y, z): (r, g, b) for x, y, z, r, g, b in d['vox']}, k, 1.1); size = tuple(d['size'])
    if not vox: raise SystemExit('the model gave no cubes: is it painted and closed?')
    if max(size) > 255:      # .vox keeps each place in one byte
        print('TOO BIG This model is %d cubes across (most is 255): pick a smaller size (chunky or retro).' % max(size)); raise SystemExit(1)
    os.makedirs(out, exist_ok=True); base = name + '_twin'
    write_vox(os.path.join(out, base + '.vox'), vox, size)
    used = write_obj(os.path.join(out, base + '.obj'), base + '.mtl', vox, size, 1.0 / 64)
    with open(os.path.join(out, base + '.mtl'), 'w', newline='\n') as f:
        for c in sorted(used): f.write('newmtl c%02x%02x%02x\nKd %.4f %.4f %.4f\n' % (tuple(c) + tuple(v / 255 for v in c)))
    row = [draw(vox, size, 3), draw(vox, size, 3, back=True)]
    if front != '-' and os.path.isfile(front): row.insert(0, Image.open(front).convert('RGBA').resize((240, 240)))
    W = sum(im.width for im in row) + 20 * (len(row) + 1); H = max(im.height for im in row) + 40
    sheet = Image.new('RGB', (W, H), (38, 34, 58)); dr = ImageDraw.Draw(sheet); x = 20
    dr.text((12, 8), '%s: %s | voxel front | voxel back   (%d cubes, %d colours)' % (name, 'smooth original' if len(row) == 3 else '', len(vox), len(set(vox.values()))), fill=(255, 255, 255))
    for im in row: sheet.paste(im, (x, 30 + (H - 30 - im.height) // 2), im); x += im.width + 20
    sheet.save(os.path.join(out, name + '_before_after.png'))
    print('twin: %s %d cubes %dx%dx%d, %d colours -> %s' % (name, len(vox), size[0], size[1], size[2], len(set(vox.values())), out))


if __name__ == '__main__': main(sys.argv)

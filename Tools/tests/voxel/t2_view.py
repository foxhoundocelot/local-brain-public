"""T2 part 1: draw a .vox file exactly as stored, as a plain right-handed grid (x, y, z with z up).
View from +y: the camera is at +y looking toward -y, z up, so the viewer's right is -x (columns run from high x on
the left to low x on the right). Same for the -y side (camera at -y: viewer's right is +x). No turn, no flip.
usage: python t2_view.py out.png file.vox [file.vox ...]
"""
import struct, sys
import numpy as np
from PIL import Image, ImageDraw


def read_vox_raw(path):
    data = open(path, 'rb').read()
    assert data[:4] == b'VOX '
    p = 8 + 12
    size = None; xyzi = None; pal = None
    while p < len(data):
        cid = data[p:p + 4]; n, m = struct.unpack_from('<ii', data, p + 4); b = p + 12
        if cid == b'SIZE' and size is None: size = struct.unpack_from('<iii', data, b)
        elif cid == b'XYZI' and xyzi is None:
            c = struct.unpack_from('<i', data, b)[0]
            xyzi = np.frombuffer(data, np.uint8, c * 4, b + 4).reshape(-1, 4)
        elif cid == b'RGBA': pal = np.frombuffer(data, np.uint8, 1024, b).reshape(256, 4)
        p = b + n + m
    g = np.zeros(size, np.uint8); g[xyzi[:, 0], xyzi[:, 1], xyzi[:, 2]] = xyzi[:, 3]
    return g, pal


def side(g, pal, from_plus_y):
    f = g > 0
    order = range(g.shape[1] - 1, -1, -1) if from_plus_y else range(g.shape[1])
    img = np.full((g.shape[2], g.shape[0], 3), 235, np.uint8)
    seen = np.zeros((g.shape[0], g.shape[2]), bool)
    for y in order:
        hit = f[:, y, :] & ~seen
        cols = pal[g[:, y, :] - 1][..., :3]
        xs, zs = np.where(hit)
        img[g.shape[2] - 1 - zs, xs] = cols[xs, zs]
        seen |= hit
    # columns: image col = x. Viewer at +y has -x on the right -> high x must be on the left: flip columns
    if from_plus_y: img = img[:, ::-1]
    return img


def sheet(out, files):
    rows = []
    for fn in files:
        g, pal = read_vox_raw(fn)
        a = side(g, pal, True); b = side(g, pal, False)
        s = max(1, int(380 / max(a.shape[1], a.shape[0])))
        A = Image.fromarray(a).resize((a.shape[1] * s, a.shape[0] * s), Image.NEAREST)
        B = Image.fromarray(b).resize((b.shape[1] * s, b.shape[0] * s), Image.NEAREST)
        rows.append((fn.split('/')[-1].split('__')[-1], g.shape, A, B))
    W = max(r[2].width + r[3].width for r in rows) + 60
    H = sum(max(r[2].height, r[3].height) + 46 for r in rows) + 40
    im = Image.new('RGB', (W, H), 'white'); d = ImageDraw.Draw(im)
    d.text((10, 8), 'T2: .vox drawn as stored (right-handed, z up). Left: seen from +y (viewer right = -x). Right: seen from -y.', fill=0)
    y = 30
    for name, shp, A, B in rows:
        d.text((10, y), f'{name}  size {shp}', fill=0)
        im.paste(A, (10, y + 16)); im.paste(B, (30 + A.width, y + 16))
        y += max(A.height, B.height) + 46
    im.save(out)


if __name__ == '__main__':
    sheet(sys.argv[1], sys.argv[2:])

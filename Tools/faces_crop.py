# faces_crop.py - the asset queue's "faces" branch (Nov 24, code chat; SPEC-pipeline-branches.md from the KC main-game chat)
# Crops each flat face picture to the object (the largest non-white blob, so the stray size labels and arrows the picture
# models like to draw are dropped) and writes <out>\<face>.png plus faces.json {w, d, h, faces, aspect}.
#   python faces_crop.py <out_dir> <w> <d> <h> front=<png> side=<png> top=<png> [back=<png>]
import json, os, sys, time
from collections import deque
from PIL import Image

WHITE = 236          # a pixel is "object" when any channel is darker than this
GRID = 256           # the blob search runs on a picture this size (fast in plain Python), the crop is made at full size


def largest_blob_box(img):
    small = img.convert('RGB').copy(); small.thumbnail((GRID, GRID))
    sw, sh = small.size; px = small.load()
    obj = [[min(px[x, y]) < WHITE for x in range(sw)] for y in range(sh)]
    seen = [[False] * sw for _ in range(sh)]
    best = None
    for y0 in range(sh):
        for x0 in range(sw):
            if not obj[y0][x0] or seen[y0][x0]: continue
            q = deque([(x0, y0)]); seen[y0][x0] = True; n = 0; bx0 = bx1 = x0; by0 = by1 = y0
            while q:
                x, y = q.popleft(); n += 1
                bx0, bx1, by0, by1 = min(bx0, x), max(bx1, x), min(by0, y), max(by1, y)
                for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if 0 <= nx < sw and 0 <= ny < sh and obj[ny][nx] and not seen[ny][nx]: seen[ny][nx] = True; q.append((nx, ny))
            if not best or n > best[0]: best = (n, bx0, by0, bx1, by1)
    if not best: return None, 0.0
    n, bx0, by0, bx1, by1 = best
    sx, sy = img.width / sw, img.height / sh
    pad = 1
    box = (max(0, int((bx0 - pad) * sx)), max(0, int((by0 - pad) * sy)), min(img.width, int((bx1 + 1 + pad) * sx)), min(img.height, int((by1 + 1 + pad) * sy)))
    return box, n / float(sw * sh)


def main():
    out, w, d, h = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4])
    want = {'front': w / h, 'back': w / h, 'side': d / h, 'top': w / d}
    os.makedirs(out, exist_ok=True)
    faces, aspect, problems = [], {}, []
    for a in sys.argv[5:]:
        face, _, path = a.partition('=')
        img = Image.open(path).convert('RGB')
        box, share = largest_blob_box(img)
        if not box: problems.append('%s: nothing but white' % face); continue
        crop = img.crop(box); crop.save(os.path.join(out, face + '.png'))
        got = crop.width / float(crop.height)
        aspect[face] = {'want': round(want[face], 3), 'got': round(got, 3), 'px': [crop.width, crop.height], 'fill': round(share, 3)}
        off = abs(got / want[face] - 1.0)
        if off > 0.25: problems.append('%s: shape %.2f but the box says %.2f (%d%% off)' % (face, got, want[face], round(off * 100)))
        faces.append(face)
        print('faces: %s cropped to %dx%d (aspect %.2f, box %.2f)' % (face, crop.width, crop.height, got, want[face]))
    info = {'w': w, 'd': d, 'h': h, 'faces': faces, 'aspect': aspect, 'problems': problems, 'made': time.strftime('%Y-%m-%d %H:%M')}
    with open(os.path.join(out, 'faces.json'), 'w', encoding='utf-8') as f: json.dump(info, f, indent=1)
    for p in problems: print('faces: WARNING ' + p)
    if not faces: sys.exit(1)


if __name__ == '__main__':
    main()

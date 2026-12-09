# check_concept.py (Dec 3, mvpaint dial-in step 1) - does a concept / cut-out picture look like flat 2D ink art?
# MV painting copies the reference picture onto 6 views. Thick black comic outlines around every small part get copied too
# and collide where the views meet (bytewyrm, Dec 3 audit: "cracked stained glass" smudges). This measures how much of the
# object is thin dark line work, so the pipeline can warn before painting. numpy + Pillow only (runs on the hub and in the
# painter's venv; mvpaint_run.py imports it when it lies beside it).
#   python check_concept.py <picture.png> [more.png ...]     -> one line per picture, exit code 0
# Numbers (measured at 512 px):
#   ink  = share of the object covered by THIN dark lines (dark pixels that an opening of radius 3 removes)
#   rim  = share of the object's outer edge that is dark (a drawn outline around the silhouette)
#   verdict 'ink' when both are high (INK_MIN, RIM_MIN), 'some' when one is, else 'clean'
import sys
import numpy as np
from PIL import Image

SIZE = 512
DARK = 45          # luma below this = ink
AREA = 90          # luma below this over a wide patch = a dark part of the object, not a line
INK_MIN = 0.045    # calibrated Dec 3 on 68 Queue\State cut-outs (3D-lit props 0-0.01, inked art 0.08-0.11), see Tools\tests\mvpaint-dialin\t_mvpaint_dialin.py
RIM_MIN = 0.55


def _shrink(m, r):
    """erosion with a (2r+1) square, numpy only"""
    out = m.copy()
    for ax in (0, 1):
        acc = out.copy()
        for s in range(1, r + 1):
            for sg in (s, -s):
                sh = np.roll(out, sg, axis=ax)
                if ax == 0:
                    if sg > 0: sh[:sg] = False
                    else: sh[sg:] = False
                else:
                    if sg > 0: sh[:, :sg] = False
                    else: sh[:, sg:] = False
                acc &= sh
        out = acc
    return out


def _grow(m, r):
    return ~_shrink(~m, r) if r else m


def object_mask(a):
    """a = RGBA uint8. The alpha when the picture has one, else everything that is not the white touching the border."""
    if a[..., 3].min() < 250: return a[..., 3] > 127
    white = a[..., :3].min(-1) > 250
    h, w = white.shape; bg = np.zeros_like(white)
    stack = [(0, x) for x in range(w)] + [(h - 1, x) for x in range(w)] + [(y, 0) for y in range(h)] + [(y, w - 1) for y in range(h)]
    while stack:
        y, x = stack.pop()
        if 0 <= y < h and 0 <= x < w and white[y, x] and not bg[y, x]:
            bg[y, x] = True; stack += [(y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)]
    return ~bg


def measure(image, mask=None):
    """image: path or PIL image; mask: optional bool array / L image (True or white = object).
    Returns {'ink', 'rim', 'verdict', 'why'}."""
    im = Image.open(image) if isinstance(image, str) else image
    im = im.convert('RGBA'); k = SIZE / float(max(im.size))
    sz = (max(8, int(round(im.size[0] * k))), max(8, int(round(im.size[1] * k))))
    a = np.array(im.resize(sz, Image.LANCZOS))
    if mask is not None:
        mk = mask if isinstance(mask, Image.Image) else Image.fromarray((np.asarray(mask) > 0).astype(np.uint8) * 255)
        obj = np.array(mk.convert('L').resize(sz, Image.NEAREST)) > 127
    else:
        obj = object_mask(a)
    n = int(obj.sum())
    if n < 200: return {'ink': 0.0, 'rim': 0.0, 'verdict': 'clean', 'why': 'no object found'}
    rgb = a[..., :3].astype(np.float32)
    luma = rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114
    dark = (luma < DARK) & obj
    # ink = thin dark lines. Dark clothes, hair, coal or tyres are dark AREAS, not ink: everything in or right beside a
    # dark-ish area (luma < AREA, wider than 7 px) is left out (citizen_01's grey trousers were counted before this, Dec 3).
    area = _grow(_shrink((luma < AREA) & obj, 3), 6)
    thin = dark & ~area
    ink = float(thin.sum()) / n
    band = obj & ~_shrink(obj, 3)
    rim = float((dark & band).sum()) / max(1, int(band.sum()))
    hi = (ink >= INK_MIN) + (rim >= RIM_MIN)
    verdict = ('clean', 'some', 'ink')[hi]
    why = 'thin dark lines on %.1f%% of the object, %.0f%% of its edge is a dark outline' % (ink * 100, rim * 100)
    return {'ink': round(ink, 4), 'rim': round(rim, 4), 'verdict': verdict, 'why': why}


def warning(res):
    """the one line the pipeline shows, or '' when the picture is fine"""
    if res['verdict'] != 'ink': return ''
    return 'concept is flat 2D ink art (ink %.0f%%, outline %.0f%%): outlines smudge where views meet - use a 3D-lit concept without outlines' % (res['ink'] * 100, res['rim'] * 100)


if __name__ == '__main__':
    for p in sys.argv[1:]:
        r = measure(p); print('%-5s ink %.3f rim %.2f  %s' % (r['verdict'], r['ink'], r['rim'], p))

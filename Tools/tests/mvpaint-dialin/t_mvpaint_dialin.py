# t_mvpaint_dialin.py - Dec 3, MV paint dial-in steps 1 + 2 (branch mvpaint-dialin). No GPU, no Blender.
#   1. Tools\mvpaint\check_concept.py: flat 2D ink art is flagged, 3D-lit pictures and dark-coloured objects are not.
#   2. mvpaint_run.py ref_rgba: closed paper-white pockets (coil / handle holes) are keyed out; shaded white parts,
#      small highlights and big white bodies stay; --holes off and the mask path are as before.
#   3. the panel packs check_concept.py beside mvpaint_run.py.
# Run: <python with numpy + Pillow> t_mvpaint_dialin.py [--real]   (--real also measures real Queue\State cut-outs)
import ast, contextlib, io, os, sys, tempfile
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
MV = os.path.join(ROOT, 'Tools', 'mvpaint')
STATE = r'C:\LocalAI\Queue\State'
ok = bad = 0

def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1; print('  ok   ' + name)
    else: bad += 1; print('  FAIL ' + name + ('  (' + str(extra) + ')' if extra != '' else ''))

def func(path, name):
    s = open(path, encoding='utf-8').read()
    return '\n'.join(ast.get_source_segment(s, n) for n in ast.parse(s).body if isinstance(n, ast.FunctionDef) and n.name == name)

sys.path.insert(0, MV)
import check_concept as cc

print('== 1. check_concept')
def blob(lines, fill=(60, 170, 220), outline=None):
    im = Image.new('RGB', (512, 512), 'white'); d = ImageDraw.Draw(im)
    d.ellipse((96, 96, 416, 416), fill=fill, outline=outline, width=7 if outline else 0)
    if lines:
        for v in range(120, 400, 24): d.line((v, 100, v, 412), fill=(12, 12, 40), width=4); d.line((100, v, 412, v), fill=(12, 12, 40), width=4)
        d.ellipse((96, 96, 416, 416), outline='white', width=1)
    return im
r = cc.measure(blob(False)); check('plain coloured ball: clean', r['verdict'] == 'clean' and r['ink'] < 0.005, r)
r = cc.measure(blob(True, outline=(10, 10, 30))); check('ball with a tile grid and black outline: ink', r['verdict'] == 'ink', r)
check('ink picture gives a warning line under 200 characters', 0 < len(cc.warning(r)) < 190, len(cc.warning(r)))
r = cc.measure(blob(False, fill=(15, 15, 15))); check('an all-black ball is a dark object, not ink', r['ink'] < 0.01 and r['verdict'] != 'ink', r)
check('clean picture gives no warning', cc.warning(cc.measure(blob(False))) == '')
r = cc.measure(Image.new('RGB', (64, 64), 'white')); check('empty picture: clean, no crash', r['verdict'] == 'clean')
rg = blob(True, outline=(10, 10, 30)).convert('RGBA'); a = np.array(rg); a[..., 3] = 0; yy, xx = np.ogrid[:512, :512]
a[..., 3][(yy - 256) ** 2 + (xx - 256) ** 2 < 160 ** 2] = 255
r = cc.measure(Image.fromarray(a)); check('works on a picture with alpha', r['verdict'] == 'ink', r)

print('== 2. ref_rgba closed pockets (mvpaint_run.py)')
ns = {'os': os, 'np': np, 'Image': Image}; exec(func(os.path.join(MV, 'mvpaint_run.py'), 'ref_rgba'), ns); ref_rgba = ns['ref_rgba']
td = tempfile.mkdtemp(prefix='mvdial_'); rp = os.path.join(td, 'ref.png')
def quiet(*a, **k):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf): out = ref_rgba(*a, **k)
    return np.array(out)[..., 3], buf.getvalue()
def ring(hole=(255, 255, 255)):
    im = Image.new('RGB', (400, 400), 'white'); d = ImageDraw.Draw(im)
    d.ellipse((60, 60, 340, 340), fill=(40, 120, 220)); d.ellipse((150, 150, 250, 250), fill=hole)   # ring with a hole in it
    d.ellipse((90, 190, 100, 200), fill='white')                                                   # a small highlight
    return im
ring().save(rp); al, log = quiet(rp)
check('hole in the ring is keyed out', al[200, 200] == 0, al[200, 200])
check('ring itself stays', al[200, 100 + 20] == 255 and al[80, 200] == 255)
check('small white highlight stays', al[195, 95] == 255)
check('outside stays clear', al[5, 5] == 0)
check('log names the pocket', 'closed white pocket' in log, log)
al, log = quiet(rp, holes=False); check('holes=False: pocket kept as before', al[200, 200] == 255 and 'pocket' not in log)
ring(hole=(251, 251, 251)).save(rp); al, _ = quiet(rp); check('shaded white (251) part inside stays', al[200, 200] == 255)
im = Image.new('RGB', (400, 400), 'white'); d = ImageDraw.Draw(im); d.rectangle((60, 60, 340, 340), fill=(30, 30, 30)); d.rectangle((75, 75, 325, 325), fill='white')
im.save(rp); al, _ = quiet(rp); check('big white body inside a frame stays (over 15% of the object)', al[200, 200] == 255)
im = Image.new('RGB', (400, 400), 'white'); d = ImageDraw.Draw(im); d.rectangle((40, 40, 360, 360), fill=(150, 20, 20))
for y in range(60, 340, 14): d.rectangle((60, y, 340, y + 11), fill='white'); d.rectangle((60, y + 12, 340, y + 13), fill=(190, 190, 190))
im.save(rp); al, log = quiet(rp); check('white boards between fine lines stay (flat-drawn house siding)', al[80, 200] == 255 and al[206, 200] == 255 and 'left in' in log, log)
ring().save(rp); m = np.zeros((400, 400), np.uint8); m[60:340, 60:340] = 255; Image.fromarray(m).save(os.path.join(td, 'ref_mask.png'))
al, log = quiet(rp); check('with a fitting ref_mask.png the mask decides (unchanged)', al[200, 200] == 255 and 'cut-out mask' in log)
os.remove(os.path.join(td, 'ref_mask.png'))
ra = np.array(ring().convert('RGBA')); ra[:50, :, 3] = 0; Image.fromarray(ra).save(rp)
al, _ = quiet(rp); check('a ref with its own alpha keeps it (unchanged)', al[200, 200] == 255 and al[10, 10] == 0)

print('== 3. wiring')
run = open(os.path.join(MV, 'mvpaint_run.py'), encoding='utf-8').read()
p89 = open(os.path.join(ROOT, 'Panel', 'plugins', '3d-asset-pipeline', 'parts', '89v_mvpaint.py'), encoding='utf-8').read()
check('mvpaint_run has --holes auto/off', "'--holes', default='auto', choices=['auto', 'off']" in run)
check('mvpaint_run imports check_concept inside try (old packs still run)', 'import check_concept' in run and "print('mvpaint: no concept check" in run)
check('panel packs check_concept.py', "z.write(J(MV_TOOLS, 'check_concept.py'), 'check_concept.py')" in p89)
check('node keeps the last 16 mvpaint lines', 'Select -Last 16' in p89)

print('== 3b. styles_no_ink.py (on a made-up copy, never the live file)')
import json, shutil
import styles_no_ink as sn
sp = os.path.join(td, 'styles.json')
demo = [{'id': 'voxel', 'look': 'blocky', 'avoid': 'gradients'}, {'id': 'buddies', 'look': 'cel-shaded toon look', 'avoid': 'photorealistic, harsh shadows'},
        {'id': 'stylized3d', 'look': 'soft shading', 'avoid': ''}]
json.dump(demo, open(sp, 'w', encoding='utf-8'))
with contextlib.redirect_stdout(io.StringIO()): sn.main(sp, apply=False)
check('without --apply nothing is saved', json.load(open(sp, encoding='utf-8')) == demo)
with contextlib.redirect_stdout(io.StringIO()): sn.main(sp, apply=True)
got = {s['id']: s for s in json.load(open(sp, encoding='utf-8'))}
check('voxel style untouched', got['voxel'] == demo[0])
check('buddies: outline words in avoid, old words kept, no doubles', 'black outlines' in got['buddies']['avoid'] and got['buddies']['avoid'].startswith('photorealistic, harsh shadows') and got['buddies']['avoid'].count('harsh shadows') == 1, got['buddies']['avoid'])
check('buddies keeps its cel look, no "matte figurine"', got['buddies']['look'].startswith('cel-shaded toon look') and 'matte figurine' not in got['buddies']['look'] and 'no outlines' in got['buddies']['look'])
check('stylized3d gets the matte figurine wording; empty avoid has no leading comma', 'matte figurine' in got['stylized3d']['look'] and got['stylized3d']['avoid'].startswith('black outlines'))
check('old file kept as .before-no-ink', json.load(open(sp + '.before-no-ink', encoding='utf-8')) == demo)
first = open(sp, encoding='utf-8').read()
with contextlib.redirect_stdout(io.StringIO()): sn.main(sp, apply=True)
check('second run changes nothing', open(sp, encoding='utf-8').read() == first)
live = json.load(open(sn.STYLES, encoding='utf-8')) if os.path.isfile(sn.STYLES) else []
check('the live styles.json has all four 3D-paint styles', {s['id'] for s in live} >= set(sn.IDS), [s.get('id') for s in live])

if '--real' in sys.argv:
    print('== 4. real cut-outs (Queue\\State)')
    want = {'bytewyrm': 'ink', 'prop_tree_oak': 'clean', 'prop_fridge_glass_v2': 'clean', 'prop_electric_meter_p3d': 'clean',
            'prop_river_marsh_marigold_v2': 'clean', 'base_buddy_care_station': 'clean', 'citizen_01': 'clean'}
    for n, v in want.items():
        p = os.path.join(STATE, n, 'cut.png')
        if not os.path.isfile(p): print('  skip ' + n); continue
        r = cc.measure(p); check('%s: %s (ink %.3f rim %.2f)' % (n, v, r['ink'], r['rim']), r['verdict'] == v, r)
    p = os.path.join(STATE, 'bytewyrm', 'cut.png')
    if os.path.isfile(p):
        Image.open(p).convert('RGB').save(rp); al, log = quiet(rp); print('     ' + log.strip().replace('\n', '\n     '))
        check('bytewyrm: the coil holes are keyed out', 'closed white pocket' in log)
        out = os.path.join(td, 'bytewyrm_cut_check.png'); c = np.array(Image.open(rp).convert('RGB')); c[al == 0] = (255, 0, 255)
        Image.fromarray(c).save(out); print('     picture (magenta = keyed out): ' + out)
print('\n%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)

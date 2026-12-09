# t_paint_fixes.py - Nov 27, KC chat requests 4 + 5 done by the code chat (branch paint-fixes).
#   4. h3d_mvbake.py: UV-overlap check on every bake (v1 too), from 2%, one "UVS CHANGED" tag that 89v mv_install reacts to.
#   5. cut_mask.png (BiRefNet) goes in the paint pack as ref_mask.png when it is not older than cut.png; mvpaint_run.py uses it
#      as the reference's edge, the white key stays the fallback.
# Run: python t_paint_fixes.py [--blender]   (--blender also measures the real _uv_overlap on a made cube + real assets, CPU)
import ast, glob, io, json, os, random, re, subprocess, sys, tempfile, time, types, zipfile
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))       # the repo (worktree or C:\LocalAI)
MV = os.path.join(ROOT, 'Tools', 'mvpaint')
P89 = os.path.join(ROOT, 'Panel', 'plugins', '3d-asset-pipeline', 'parts', '89v_mvpaint.py')
ok = bad = 0

def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1; print('  ok   ' + name)
    else: bad += 1; print('  FAIL ' + name + ('  (' + str(extra) + ')' if extra != '' else ''))

def funcs(path, *names):
    src = open(path, encoding='utf-8').read(); tree = ast.parse(src)
    return '\n\n'.join(ast.get_source_segment(src, n) for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names)

print('== 4. bake script: UV check + tag (static)')
bake = open(os.path.join(MV, 'h3d_mvbake.py'), encoding='utf-8').read()
check('check no longer needs v2', "if V2 and not CREATED and os.environ.get('MV_REUV'" not in bake)
check('check runs when the model has UVs', "if me.uv_layers and os.environ.get('MV_REUV', '1') != '0':" in bake)
check('2% default threshold', "REUV_AT = float(os.environ.get('MV_REUV_AT') or 0.02)" in bake and 'if _ov > REUV_AT:' in bake)
check('re-UV path sets the tag', 'CREATED = True; UVS_CHANGED = True' in bake)
nt = bake.split("print('h3d_mvbake: the model had no texture")[1].split('W, H = base.size')[0]
check('no-texture path sets the tag', 'UVS_CHANGED = True' in nt)
check('one tag printed after both paths', "if UVS_CHANGED: print('h3d_mvbake: UVS CHANGED')" in nt)
check('the UV check line itself never matches the install tag', 'new UVs' not in bake.split('UV check - ')[1].splitlines()[0])
check('UVS_CHANGED starts False before the check', bake.index('UVS_CHANGED = False') < bake.index('if _ov > REUV_AT'))

print('== 4. install moves stale maps on the tag')
p89 = open(P89, encoding='utf-8').read()
check('install looks for UVS CHANGED', "any('UVS CHANGED' in l or 'new UVs' in l for l in lines)" in p89)
# run the install's own reuv test on sample bake lines
expr = re.search(r"any\('UVS CHANGED'.*?for l in lines\)", p89).group(0)
for lines, want in ((['h3d_mvbake: UV check - 0.0%', 'h3d_mvbake: the model had no texture - made UVs and a 2048 texture for it', 'h3d_mvbake: UVS CHANGED'], True),
                    (['h3d_mvbake: new UVs - the old ones were 54% used twice', 'h3d_mvbake: UVS CHANGED'], True),
                    (['h3d_mvbake: UV check - 0.0% of the used map is used twice (re-UV above 2%)'], False)):
    check('tag test %s' % want, eval(expr, {'lines': lines}) == want, lines)

print('== 5. mv_mask_fits (89v)')
ns = {'os': os, 'J': os.path.join}; exec(funcs(P89, 'mv_mask_fits'), ns); fits = ns['mv_mask_fits']
td = tempfile.mkdtemp(prefix='t_paint_')
c, m = os.path.join(td, 'cut.png'), os.path.join(td, 'cut_mask.png')
Image.new('RGB', (8, 8), 'white').save(c)
check('no mask -> no', fits(td) is False)
Image.new('L', (8, 8), 255).save(m); now = time.time()
os.utime(c, (now, now)); os.utime(m, (now, now)); check('mask same time -> yes', fits(td) is True)
os.utime(m, (now - 60, now - 60)); check('mask older than cut -> no', fits(td) is False)
os.utime(m, (now + 60, now + 60)); check('mask newer -> yes', fits(td) is True)
check('pack line writes ref_mask.png only when it fits', "if mv_mask_fits(d): z.write(J(d, 'cut_mask.png'), 'ref_mask.png')" in p89)

print('== 5. ref_rgba (mvpaint_run.py)')
ns = {'os': os, 'np': np, 'Image': Image}; exec(funcs(os.path.join(MV, 'mvpaint_run.py'), 'ref_rgba'), ns); ref_rgba = ns['ref_rgba']
# a white-bodied object touching the edge: the white key eats it, the mask keeps it
H = W = 64; img = np.full((H, W, 3), 255, np.uint8); img[20:44, 0:40] = 255; img[20:44, 40:50] = (200, 50, 50)
obj = np.zeros((H, W), bool); obj[20:44, 0:50] = True
for f in glob.glob(os.path.join(td, '*')): os.remove(f)
rp = os.path.join(td, 'ref.png'); Image.fromarray(img).save(rp)
a0 = np.array(ref_rgba(rp))[..., 3]
check('no mask: white key (white body lost, red kept)', a0[30, 10] == 0 and a0[30, 45] == 255)
Image.fromarray(np.where(obj, 255, 0).astype(np.uint8)).save(os.path.join(td, 'ref_mask.png'))
a1 = np.array(ref_rgba(rp))[..., 3]
check('mask: white body kept', a1[30, 10] == 255 and a1[30, 45] == 255)
check('mask: background clear', a1[5, 5] == 0 and a1[60, 60] == 0)
check('mask: alpha is hard 0/255', set(np.unique(a1)) <= {0, 255})
Image.fromarray(np.where(obj, 255, 0).astype(np.uint8)).resize((32, 32)).save(os.path.join(td, 'ref_mask.png'))
a2 = np.array(ref_rgba(rp))[..., 3]
check('wrong-size mask: falls back to white key', a2[30, 10] == 0 and a2[30, 45] == 255)
Image.new('L', (W, H), 0).save(os.path.join(td, 'ref_mask.png'))
check('empty mask: falls back to white key', np.array(ref_rgba(rp))[30, 10, 3] == 0)
ra = np.zeros((H, W, 4), np.uint8); ra[10:20, 10:20] = (9, 9, 9, 255); Image.fromarray(ra).save(rp)
Image.new('L', (W, H), 255).save(os.path.join(td, 'ref_mask.png'))
check('ref with its own alpha keeps it (mask ignored)', np.array(ref_rgba(rp))[0, 0, 3] == 0)

if '--blender' in sys.argv:
    print('== 4. real _uv_overlap in Blender (CPU)')
    bl = sorted(glob.glob(r'C:\Program Files\Blender Foundation\*\blender.exe'))[-1]
    assets = sorted(glob.glob(r'C:\LocalAI\Assets\*\*\*_game.glb')); random.Random(27).shuffle(assets)
    pick = assets[:16] + glob.glob(r'C:\LocalAI\Assets\*\base_campfire\base_campfire_*.glb')
    out = os.path.join(td, 'uv.json')
    r = subprocess.run([bl, '-b', '--factory-startup', '--python', os.path.join(HERE, 'b_uv_overlap.py'), '--', MV, out] + pick,
                       capture_output=True, text=True, timeout=1500)
    check('blender ran', os.path.isfile(out), r.stdout[-600:] + r.stderr[-600:])
    if os.path.isfile(out):
        res = json.load(open(out))
        check('stacked cube measures high (> 50%)', res['cube_stacked'] > 0.5, res['cube_stacked'])
        check('smart-UV cube measures under 2%', res['cube_smart'] < 0.02, res['cube_smart'])
        for f, v in res.items():
            if f.startswith('cube'): continue
            tag = 'n/a' if v is None else (v if isinstance(v, str) else '%5.1f%%%s' % (100 * v, '  -> NEW UVs' if v > 0.02 else ''))
            print('     %s  %s' % (tag, os.path.relpath(f, r'C:\LocalAI\Assets')))
print('\n%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)

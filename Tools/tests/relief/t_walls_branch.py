# t_walls_branch.py - the asset queue's walls branch (Run-Queue.ps1 + Tools\relief_run.py walls), on Fable's apartments2 example
# (Handoff\kc-tools-nov25\examples). Everything runs in a throw-away root in %TEMP% (LOCALAI_ROOT); the queue passes run beside
# the live watcher under a test mutex (LOCALAI_QUEUE_TEST). The guide pictures stand in for Gemini paintings, as in Fable's proof.
#   D:\LocalAI-Tools\venv-relief\Scripts\python.exe C:\LocalAI\Tools\tests\relief\t_walls_branch.py [path\to\Run-Queue.ps1]
import filecmp, json, os, shutil, subprocess, sys, tempfile, time
import numpy as np
from PIL import Image
from scipy import ndimage

LIVE = r'C:\LocalAI'
HERE_TOOLS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the Tools folder this test sits in (a branch tests its own copy)
EX = os.path.join(LIVE, 'Handoff', 'kc-tools-nov25', 'examples')
PY = r'D:\LocalAI-Tools\venv-relief\Scripts\python.exe'
RQ = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE_TOOLS, 'Run-Queue.ps1')
fails = []


def check(name, ok, info=''):
    print('%-52s %s %s' % (name, 'ok' if ok else 'FAIL', str(info)[:150])); ok or fails.append(name)


def paint_out_window(src, dst):
    """the guide with its first window painted over in the wall colour (a 'missing window' painting)"""
    a = np.asarray(Image.open(src).convert('RGB')).astype(int)
    blue = (a[..., 2] > a[..., 0] + 40) & (a[..., 2] > 150)
    lab, n = ndimage.label(ndimage.binary_dilation(blue, iterations=12)); sl = ndimage.find_objects(lab)    # bars split panes: merge them
    big = max(range(n), key=lambda i: (sl[i][0].stop - sl[i][0].start) * (sl[i][1].stop - sl[i][1].start))
    ys, xs = sl[big]; wall = None
    # the wall colour: the most common colour that is not the magenta background and not white trim
    flat = a.reshape(-1, 3); keys, cnt = np.unique(flat // 8, axis=0, return_counts=True)
    for k in keys[np.argsort(-cnt)]:
        c = k * 8 + 4
        if not (c[0] > 200 and c[2] > 200 and c[1] < 80) and not (c > 235).all(): wall = c; break
    b = a.copy(); b[ys.start - 6:ys.stop + 6, xs.start - 6:xs.stop + 6] = wall
    Image.fromarray(b.astype(np.uint8)).save(dst)


def queue_pass(root):
    env = dict(os.environ, LOCALAI_ROOT=root, LOCALAI_QUEUE_TEST='1')
    r = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', os.path.join(root, 'Tools', 'Run-Queue.ps1'), '-Resume'],
                       capture_output=True, text=True, env=env, timeout=600)
    return r.returncode, r.stdout + r.stderr


def log_lines(root):
    p = os.path.join(root, 'Queue', 'Queue-Log-test.txt')     # Dec 4: with LOCALAI_QUEUE_TEST the queue logs here (voxel 1b)
    return open(p, encoding='utf-8', errors='replace').read().splitlines() if os.path.isfile(p) else []


root = tempfile.mkdtemp(prefix='walls_t_')
try:
    src = os.path.join(root, 'Assets', 'Code', 'town_src'); tools = os.path.join(src, 'tools'); walls_d = os.path.join(src, 'walls')
    for d in (tools, walls_d, os.path.join(root, 'Assets', 'Code', 'town_art'), os.path.join(root, 'Tools'), os.path.join(root, 'Queue')): os.makedirs(d)
    for f in ('facade_layout.py', 'relief_redo.py', 'prop_shapes.py', 'relief_check.py'): shutil.copy(os.path.join(LIVE, 'Assets', 'Code', 'town_src', 'tools', f), tools)
    shutil.copy(os.path.join(HERE_TOOLS, 'relief_run.py'), os.path.join(root, 'Tools'))
    shutil.copy(RQ, os.path.join(root, 'Tools', 'Run-Queue.ps1'))
    shutil.copy(os.path.join(EX, 'plan_apartments2.json'), os.path.join(walls_d, 'plan_apartments2.json'))       # default places
    shutil.copy(os.path.join(EX, 'style_brick_apartments.json'), os.path.join(walls_d, 'style_apartments2.json'))
    with open(os.path.join(root, 'Queue', 'Jobs.txt'), 'w') as fh:
        fh.write('set = Town\napartments2 | 1 | Maple Court 2-floor block | | | | | | walls\n')
    G = lambda sd: os.path.join(walls_d, 'apartments2', 'guide_apartments2_%s.png' % sd)
    K = lambda sd: os.path.join(src, 'kc_w_apartments2_%s.png' % sd)
    state = os.path.join(root, 'Queue', 'State', 'apartments2')
    new = os.path.join(root, 'Assets', 'Code', 'town_art', 'new')

    # pass 1: layout only, asks for 4 paintings
    code, out = queue_pass(root); L = log_lines(root)
    check('pass 1 runs', code == 0, out.strip().splitlines()[-1:] if code else '')
    check('  guides + prompts written', all(os.path.isfile(G(s)) for s in ('front', 'back', 'left', 'right'))
          and os.path.isfile(os.path.join(walls_d, 'apartments2', 'prompt_apartments2_front.txt')))
    check('  layout = Fable example recipe', json.load(open(os.path.join(walls_d, 'apartments2', 'layout_apartments2_front.recipe.json')))
          == json.load(open(os.path.join(EX, 'out', 'layout_apartments2_front.recipe.json'))))
    check('  log asks for paintings', any('apartments2: paint front, back, left, right' in l for l in L), [l for l in L if 'apartments2' in l][-1:])
    check('  no ComfyUI / picture run started', not any('=== Queue:' in l or 'ComfyUI' in l for l in L))
    n1 = len(L)

    # pass 2: nothing changed -> nothing logged
    queue_pass(root); check('pass 2 (no change) logs nothing', len(log_lines(root)) == n1, log_lines(root)[n1:])

    # pass 3: front + right good, back the wrong shape, left with a window painted out
    shutil.copy(G('front'), K('front')); shutil.copy(G('right'), K('right'))
    shutil.copy(G('left'), K('back'))                     # 4:3 picture on a 2:1 wall
    paint_out_window(G('left'), K('left'))
    queue_pass(root); L = log_lines(root)[n1:]; S = json.load(open(os.path.join(state, 'walls.json')))['sides']
    check('pass 3: front + right built', S['front']['status'] == 'built' and S['right']['status'] == 'built', (S['front'].get('tris'), S['right'].get('tris')))
    for sd in ('front', 'right'):     # re-baselined Nov 25 22:20: Fable changed apartments2 on purpose (door bay 3, 2.45 m; front 786)
        check('  %s = Fable proof_art (guide as painting)' % sd, filecmp.cmp(os.path.join(new, 'art_apartments2_%s.json' % sd), os.path.join(EX, 'out', 'proof_art_apartments2_%s.json' % sd), False))
    check('  front 786 tris', S['front'].get('tris') == 786, S['front'].get('tris'))
    check('  relief_check ran on built faces, with the texture', S['front'].get('check') == 'pass' and S['right'].get('check') == 'pass'
          and 6 not in (json.load(open(os.path.join(new, 'art_apartments2_front.check.json'))).get('skipped') or []), (S['front'].get('check'), S['front'].get('check_lines')))
    check('  back: repaint, wrong shape', S['back']['status'] == 'repaint' and 'shape' in str(S['back'].get('why')), S['back'].get('why'))
    check('  left: repaint, window missing', S['left']['status'] == 'repaint' and any(r.get('why') == 'missing' for r in S['left'].get('reasons') or []), S['left'].get('reasons'))
    check('  one log line saying so', len([l for l in L if 'repaint back' in l and 'repaint left' in l]) == 1, L)
    check('  no build.done yet', not os.path.isfile(os.path.join(state, 'build.done')))
    check('  outputs in town_art\\new (json, png, overlay, sheet, check)', all(os.path.isfile(os.path.join(new, 'art_apartments2_front' + e)) for e in ('.json', '.png', '.overlay.jpg', '.sheet.jpg', '.check.json')))
    check('  no sheet for a face that failed its painting', not os.path.isfile(os.path.join(new, 'art_apartments2_left.sheet.jpg')))

    # pass 4: repainted -> all built, build.done
    time.sleep(1.1); shutil.copy(G('back'), K('back')); shutil.copy(G('left'), K('left'))
    queue_pass(root); L = log_lines(root); S = json.load(open(os.path.join(state, 'walls.json')))['sides']
    check('pass 4: all four built', all(S[s]['status'] == 'built' for s in S), {s: S[s].get('tris') for s in S})
    for sd in ('back', 'left'):
        check('  %s = Fable proof_art' % sd, filecmp.cmp(os.path.join(new, 'art_apartments2_%s.json' % sd), os.path.join(EX, 'out', 'proof_art_apartments2_%s.json' % sd), False))
    check('  all four checked: pass', all(S[s].get('check') == 'pass' for s in S), {s: S[s].get('check') for s in S})
    check('  build.done written', os.path.isfile(os.path.join(state, 'build.done')))
    check('  log says built + checks pass', 'walls built' in L[-1] and 'all checks pass' in L[-1], L[-1])
    check('  failed try left a failed_*.jpg for the repaint', os.path.isfile(os.path.join(walls_d, 'apartments2', 'failed_apartments2_left.jpg')))
    good = open(os.path.join(new, 'art_apartments2_front.png'), 'rb').read()
    n4 = len(L); queue_pass(root); check('pass 5: finished job is left alone', not any('apartments2' in l for l in log_lines(root)[n4:]), log_lines(root)[n4:])

    # relief_run.py directly: 3 bad paintings -> stuck; install brings the picture too
    env = dict(os.environ, LOCALAI_ROOT=root)
    rr = lambda *a: json.loads(subprocess.run([PY, os.path.join(root, 'Tools', 'relief_run.py')] + list(a), capture_output=True, text=True, env=env).stdout.strip().splitlines()[-1])
    st2 = os.path.join(root, 'Queue', 'State', 'apartments2_b'); plan, style = os.path.join(walls_d, 'plan_apartments2.json'), os.path.join(walls_d, 'style_apartments2.json')
    for f in ('front', 'back', 'right'): os.remove(K(f))
    for i in range(4):
        time.sleep(1.1); shutil.copy(G('front') if i % 2 else G('right'), K('left'))     # wrong shape every time (2:1 / 4:3 mixed)
        if i % 2 == 0: paint_out_window(G('left'), K('left'))
        r = rr('walls', 'apartments2', plan, style, st2)
    time.sleep(1.1); shutil.copy(G('left'), K('front')); rr('walls', 'apartments2', plan, os.path.join(walls_d, 'style_apartments2.json'), state)
    check('failed repaint of a built face keeps the good build', open(os.path.join(new, 'art_apartments2_front.png'), 'rb').read() == good)
    check('3 bad paintings -> stuck', r['state'] == 'stuck' and r['sides']['left']['status'] == 'stuck' and r['sides']['left']['tries'] == 3, r['message'])
    r = rr('walls', 'other_block', plan, style, os.path.join(root, 'Queue', 'State', 'other_block'))
    check('plan for another skin refused', r['state'] == 'error' and 'not' in r['message'], r.get('message'))
    live_png = os.path.join(root, 'Assets', 'Code', 'town_art', 'art_apartments2_front.png')
    r = rr('install', 'relief', 'apartments2', 'front')
    check('install front brings json + picture', r['ok'] and os.path.isfile(live_png) and r['installed'][0].get('picture'), r)
    # a face whose checks fail: the words the queue log uses
    sys.path.insert(0, os.path.join(root, 'Tools')); import relief_run
    w = relief_run.check_words({'status': 'fail', 'failed': [6], 'warned': [], 'fail_lines': ['FAIL 6 glass matches the paint: w2 52% glass'], 'why': None})
    check('failed check -> NEEDS A LOOK with the reason', w.startswith('NEEDS A LOOK') and 'w2 52%' in w, w)
    check('check that could not run says so', 'could not run' in relief_run.check_words({'status': 'error', 'failed': [], 'warned': [], 'fail_lines': [], 'why': 'x'}))
finally:
    shutil.rmtree(root, ignore_errors=True)
print('ALL OK' if not fails else 'FAILED: %s' % ', '.join(fails))
sys.exit(1 if fails else 0)

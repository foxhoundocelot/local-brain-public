# t_walls_autopaint.py - the walls branch's auto-paint step (Nov 30, Handoff\WORKORDER-code-chat-walls-autopaint-nov30.md step 1).
# Fable's apartments2 example in a throw-away root; Tools\wall_paint.py is swapped for a stand-in painter (no Gemini, no GPU)
# that logs its arguments and "paints" by copying the guide (a bad try paints the first window out). The real wall_paint.py is
# tested only for what needs no engine: finishing (size + magenta margin), the prompt words, and that it waits while the
# P40 is held / ComfyUI is down.
#   D:\LocalAI-Tools\venv-relief\Scripts\python.exe C:\LocalAI\Tools\tests\relief\t_walls_autopaint.py
import json, os, shutil, subprocess, sys, tempfile, time
import numpy as np
from PIL import Image

LIVE = r'C:\LocalAI'
HERE_TOOLS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EX = os.path.join(LIVE, 'Handoff', 'kc-tools-nov25', 'examples')
PY = r'D:\LocalAI-Tools\venv-relief\Scripts\python.exe'
from scipy import ndimage
fails = []


def check(name, ok, info=''):
    print('%-56s %s %s' % (name, 'ok' if ok else 'FAIL', str(info)[:160])); ok or fails.append(name)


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


STUB = r'''
import json, os, shutil, sys
a = sys.argv[1:]; g = lambda k: a[a.index(k) + 1] if k in a else None
log = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'paint_calls.jsonl')
open(log, 'a').write(json.dumps(a) + '\n')
mode = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'paint_mode.txt')).read().strip()
side = g('--label').split('_')[-1]
if mode == 'busy':
    print(json.dumps({'ok': False, 'wait': True, 'why': 'local: someone holds dell:p40'})); sys.exit(1)
bad = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'bad_' + side + '.png')
src = bad if (mode == 'bad_left_once' and side == 'left' and '--extra' not in a and os.path.isfile(bad)) else g('--guide')
shutil.copy(src, g('--out'))
print(json.dumps({'ok': True, 'by': 'stub painter', 'out': g('--out')}))
'''

root = tempfile.mkdtemp(prefix='walls_auto_')
try:
    src = os.path.join(root, 'Assets', 'Code', 'town_src'); tools = os.path.join(src, 'tools'); walls_d = os.path.join(src, 'walls')
    T = os.path.join(root, 'Tools')
    for d in (tools, walls_d, os.path.join(root, 'Assets', 'Code', 'town_art'), T, os.path.join(root, 'Queue')): os.makedirs(d)
    for f in ('facade_layout.py', 'relief_redo.py', 'prop_shapes.py', 'relief_check.py'): shutil.copy(os.path.join(LIVE, 'Assets', 'Code', 'town_src', 'tools', f), tools)
    shutil.copy(os.path.join(HERE_TOOLS, 'relief_run.py'), T); shutil.copy(os.path.join(HERE_TOOLS, 'Run-Queue.ps1'), T)
    open(os.path.join(T, 'wall_paint.py'), 'w').write(STUB)
    shutil.copy(os.path.join(EX, 'plan_apartments2.json'), os.path.join(walls_d, 'plan_apartments2.json'))
    shutil.copy(os.path.join(EX, 'style_brick_apartments.json'), os.path.join(walls_d, 'style_apartments2.json'))
    look = os.path.join(root, 'look.png'); Image.new('RGB', (64, 32), (200, 40, 40)).save(look)
    with open(os.path.join(root, 'Queue', 'Jobs.txt'), 'w') as fh:
        fh.write('set = Town\napartments2 | 1 | Maple Court | | | | %s | | walls | auto\n' % look)
    open(os.path.join(T, 'paint_mode.txt'), 'w').write('bad_left_once')
    K = lambda sd: os.path.join(src, 'kc_w_apartments2_%s.png' % sd)
    G = lambda sd: os.path.join(walls_d, 'apartments2', 'guide_apartments2_%s.png' % sd)
    state = os.path.join(root, 'Queue', 'State', 'apartments2')
    calls = lambda: [json.loads(l) for l in open(os.path.join(T, 'paint_calls.jsonl'))] if os.path.isfile(os.path.join(T, 'paint_calls.jsonl')) else []
    env = dict(os.environ, LOCALAI_ROOT=root, LOCALAI_QUEUE_TEST='1')

    def qpass():
        r = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', os.path.join(T, 'Run-Queue.ps1'), '-Resume'],
                           capture_output=True, text=True, env=env, timeout=600)
        return r.returncode, r.stdout + r.stderr
    W = lambda: json.load(open(os.path.join(state, 'walls.json')))

    # pass 1: layout, then the front is painted (and only the front) and built
    code, out = qpass(); c = calls()
    check('pass 1 runs', code == 0, out.strip().splitlines()[-1:])
    check('  one painting asked for, the front', len(c) == 1 and c[0][c[0].index('--label') + 1] == 'apartments2_front', [x[x.index('--label') + 1] for x in c])
    st = W()['sides']
    check('  front painting saved as town_src\\kc_w_..._front.png', os.path.isfile(K('front')))
    check('  front built from it', st['front']['status'] == 'built' and st['front'].get('painted_by') == 'stub painter', st['front'].get('status'))
    a0 = c[0]
    looks = [a0[i + 1] for i, x in enumerate(a0) if x == '--style']
    check('  job field 7 reached the painter as a look picture', look in looks, looks)
    check('  face box passed (magenta margin kept)', '--face-box' in a0)
    check('  guide + prompt from the layout', a0[a0.index('--guide') + 1] == G('front') and a0[a0.index('--prompt-file') + 1].endswith('prompt_apartments2_front.txt'))
    check('  back/left/right waiting', all(st[s]['status'] == 'paint' for s in ('back', 'left', 'right')))

    # pass 2: back, with the finished front as an extra look picture
    qpass(); c = calls(); a1 = c[-1]
    check('pass 2 paints the back', len(c) == 2 and a1[a1.index('--label') + 1] == 'apartments2_back')
    looks = [a1[i + 1] for i, x in enumerate(a1) if x == '--style']
    check('  the finished front is a look picture', K('front') in looks, looks)

    # a hand-saved left painting: never painted over, built as before
    shutil.copy(G('left'), K('left')); time.sleep(1)
    qpass(); c = calls(); st = W()['sides']
    check('hand-saved left built, painted_by hand', st['left']['status'] == 'built' and st['left'].get('painted_by') == 'hand', st['left'])
    check('  the pass painted the right, not the left', c[-1][c[-1].index('--label') + 1] == 'apartments2_right', [x[x.index('--label') + 1] for x in c])
    check('all four built -> build.done', os.path.isfile(os.path.join(state, 'build.done')), [st[s]['status'] for s in st])

    # bad first try -> the next try's prompt says what failed; built on try 2
    shutil.rmtree(state); [os.remove(K(s)) for s in ('front', 'back', 'left', 'right') if os.path.isfile(K(s))]
    paint_out_window(G('left'), os.path.join(T, 'bad_left.png')); os.remove(os.path.join(T, 'paint_calls.jsonl'))
    rr = lambda: json.loads(subprocess.run([PY, os.path.join(T, 'relief_run.py'), 'walls', 'apartments2', os.path.join(walls_d, 'plan_apartments2.json'),
                                            os.path.join(walls_d, 'style_apartments2.json'), state, '--auto'], capture_output=True, text=True, env=env).stdout.strip().splitlines()[-1])
    for _ in range(3): r = rr()
    st = W()['sides']
    check('bad left try -> repaint', st['left']['status'] == 'repaint' and st['left']['tries'] == 1, (st['left']['status'], r['message']))
    r = rr(); c = calls(); last = c[-1]
    ex = last[last.index('--extra') + 1] if '--extra' in last else ''
    check('  the retry prompt names what failed', 'missing' in ex and 'window number 1' in ex, ex[:160])
    check('  left built on the retry', W()['sides']['left']['status'] == 'built', W()['sides']['left'].get('status'))

    # painter busy -> waits, no try counted, retried after 5 min
    shutil.rmtree(state); [os.remove(K(s)) for s in ('front', 'back', 'left', 'right') if os.path.isfile(K(s))]
    open(os.path.join(T, 'paint_mode.txt'), 'w').write('busy')
    r = rr(); st = W()['sides']['front']
    check('busy painter: front still paint, 0 tries', st['status'] == 'paint' and st['tries'] == 0 and st.get('auto_next', 0) > time.time(), r['message'])
    check('  message says auto-paint and why', 'auto-paint' in r['message'] and 'dell:p40' in r['message'], r['message'])
    n = len(calls()); rr(); check('  not asked again at once', len(calls()) == n)

    # without auto: the old behaviour (asks a person, never calls the painter)
    shutil.rmtree(state); n = len(calls())
    r = json.loads(subprocess.run([PY, os.path.join(T, 'relief_run.py'), 'walls', 'apartments2', os.path.join(walls_d, 'plan_apartments2.json'),
                                   os.path.join(walls_d, 'style_apartments2.json'), state], capture_output=True, text=True, env=env).stdout.strip().splitlines()[-1])
    check('no auto: asks a person, painter not called', len(calls()) == n and 'save as town_src' in r['message'], r['message'][:100])

    # the real wall_paint.py: finishing, words, waiting
    sys.path.insert(0, HERE_TOOLS); os.environ['LOCALAI_ROOT'] = root
    import importlib; wp = importlib.import_module('wall_paint'); wp.ROOT = root
    raw = os.path.join(root, 'raw.png'); Image.new('RGB', (1000, 1000), (10, 200, 10)).save(raw)
    out = os.path.join(root, 'fin.png'); info = wp.finish(raw, G('front'), out, [100, 50, 900, 450])
    im = np.asarray(Image.open(out)); gs = Image.open(G('front')).size
    check('finish: guide size', Image.open(out).size == gs, (Image.open(out).size, gs))
    check('finish: magenta outside the face box', tuple(im[10, 10]) == (255, 0, 255) and tuple(im[200, 500]) == (10, 200, 10))
    check('finish: shape_off reported', info['shape_off'] > 0.4, info)
    words = wp.clean_prompt(open(os.path.join(walls_d, 'apartments2', 'prompt_apartments2_front.txt')).read())
    check('prompt words drop ATTACH / SAVE lines', 'ATTACH IN THIS ORDER' not in words and 'SAVE THE RESULT' not in words and len(words) > 200)
    os.makedirs(os.path.join(root, 'Callosum', 'chats'))
    import datetime
    json.dump({'chat': 'big-brain-chat', 'holds': ['dell:p40'], 'doing': 'big brain', 'done_by': (datetime.datetime.now().astimezone() + datetime.timedelta(minutes=30)).isoformat()},
              open(os.path.join(root, 'Callosum', 'chats', 'big-brain-chat.json'), 'w'))
    json.dump({'chat': 'lb-queue', 'holds': ['dell:p40'], 'done_by': (datetime.datetime.now().astimezone() + datetime.timedelta(minutes=30)).isoformat()},
              open(os.path.join(root, 'Callosum', 'chats', 'lb-queue.json'), 'w'))
    b = wp.board_blockers()
    check('board: another chat on the P40 blocks, lb-* jobs do not', len(b) == 1 and 'big-brain-chat' in b[0], b)
    res = wp.paint(G('front'), [look], 'paint it', os.path.join(root, 'x.png'), engines=('local',))
    check('P40 held -> wait, no picture', res['ok'] is False and res['wait'] and not os.path.isfile(os.path.join(root, 'x.png')), res.get('why'))
    os.remove(os.path.join(root, 'Callosum', 'chats', 'big-brain-chat.json')); wp.COMFY = 'http://127.0.0.1:1'
    res = wp.paint(G('front'), [look], 'paint it', os.path.join(root, 'x.png'), engines=('local',))
    check('ComfyUI down -> wait', res['ok'] is False and res['wait'] and 'not answering' in res['why'], res.get('why'))
    open(os.path.join(root, 'Queue', 'PAUSED'), 'w').write('paused by test\n')
    check('Queue\\PAUSED -> busy', 'paused' in wp.local_busy())
    open(os.path.join(root, 'Queue', 'PAUSED'), 'w').write('off - resumed\n')
    check('PAUSED starting with off -> not paused', not wp.queue_paused())
    es = wp.edit_size(2048, 1024); check('edit size ~1 MP, multiples of 16, same shape', es[0] % 16 == 0 and es[1] % 16 == 0 and 0.9e6 < es[0] * es[1] < 1.2e6 and abs(es[0] / es[1] - 2) < 0.05, es)
finally:
    shutil.rmtree(root, ignore_errors=True)
print('ALL OK' if not fails else 'FAILED: %s' % ', '.join(fails))
sys.exit(1 if fails else 0)

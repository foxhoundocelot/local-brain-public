# Tests for the Dec 8 Unity slots in Panel\parts\60_swaps_runner_plans.py. Plain Python: python3 tests/t_runner_slots.py
# Runs the runner block of new/ (and of orig/ for the golden compare) with stubbed globals. Exit code 1 on any failure.
import os, sys, re, json, time, glob, threading, tempfile, shutil, py_compile, textwrap

HERE = os.path.dirname(os.path.abspath(__file__))
# the live part from Panel\parts, the pre-Dec-8 runner kept beside this test for the golden compare, fake PCs in caps.json
NEW = os.environ.get('LB_PARTS') or os.path.join(HERE, '..', '..', '..', 'Panel', 'parts')
ORIG = HERE   # orig copy saved as 60_swaps_runner_plans.py next to this file
CAPS = json.load(open(os.path.join(HERE, 'caps.json'), encoding='utf-8'))
Z440, GE76, GF75, SHOP = 'PC-XEON6', 'PC-LAPTOP8', 'PC-LAPTOP4', 'PC-RYZEN8U'
FAILS, PASSES = [], [0]
def check(name, got, want=True):
    if got == want: PASSES[0] += 1
    else: FAILS.append(name); print('FAIL %s\n     got  %r\n     want %r' % (name, got, want))

def cut(src, a, b):
    i = src.index(a); return src[i:src.index(b, i)]

class FakeSocket:
    @staticmethod
    def gethostname(): return 'dellhub'

def make(which, cfg=None, caps=CAPS):
    """a fresh copy of the runner code (which = 'new' or 'orig') over its own temp folder"""
    src = open(os.path.join(NEW if which == 'new' else ORIG, '60_swaps_runner_plans.py'), encoding='utf-8').read().replace('\r\n', '\n')
    root = tempfile.mkdtemp(prefix='lbtest-')
    g = {'__name__': 'lb', 'os': os, 're': re, 'json': json, 'time': time, 'glob': glob, 'threading': threading, 'socket': FakeSocket,
         'CFG': dict(cfg or {}), 'J': os.path.join, 'ROOT': root, 'PLOGS': root, 'GL': {'caps': json.loads(json.dumps(caps))},
         'LOG': [], 'ORDER': [], 'STARTED': [], 'DONE': [], 'EV': {}}
    g['TASK_IN'], g['TASK_OUT'] = os.path.join(root, 'in'), os.path.join(root, 'out')
    for d in (g['TASK_IN'], g['TASK_OUT']): os.makedirs(d)
    def load_json(p, default=None):
        try:
            with open(p, encoding='utf-8-sig') as fh: return json.load(fh)
        except (OSError, ValueError): return default
    def save_json(p, o):
        with open(p, 'w', encoding='utf-8') as fh: json.dump(o, fh)
    g.update(load_json=load_json, save_json=save_json, plog=lambda m: g['LOG'].append(m),
             node_is_hub=lambda who: str(who or '').strip().lower() in ('hub', 'dell', 'dellhub'),
             admin_pc=lambda who: 'DELLHUB' if str(who or '').strip().lower() in ('hub', 'dell') else str(who or '').strip().upper())
    code = cut(src, "RUNNER = {'busy': '', 'last': ''}", 'def rlog(msg):')
    code += "def rlog(msg): LOG.append(msg)\n"
    code += cut(src, 'RUNNER_SEEN, RUNNER_SEEN_T = {}, {}', 'def runner_loop():')
    if which == 'orig':                                  # the old loop body, word for word, as one pass
        body = cut(src, '                held = set()', "        except Exception as e: rlog('runner error: %r' % e)")
        code += 'def runner_pass():\n' + textwrap.indent(textwrap.dedent(body), '    ')
    def run_task(path, lane=None):                       # the fake job: waits until the test lets it finish
        tag = os.path.splitext(os.path.basename(path))[0]; lane = lane or g['runner_hub_lane']()
        req = load_json(path, None); g['runner_mark'](lane, tag, req.get('tool') if isinstance(req, dict) else '?')
        g['STARTED'].append((tag, lane))
        g['EV'].setdefault(tag, threading.Event()).wait(20)
        os.makedirs(os.path.join(g['TASK_IN'], 'done'), exist_ok=True); os.replace(path, os.path.join(g['TASK_IN'], 'done', os.path.basename(path)))
        g['runner_unmark'](lane, tag, tag + ': ok'); g['DONE'].append(tag)
    g['run_task'] = run_task
    exec(compile(code, which + '-runner', 'exec'), g)
    mark = g['runner_mark']
    def runner_mark(lane, tag, tool):                    # ORDER = the order the runner started them in (threads race, this does not)
        if tag not in g['ORDER']: g['ORDER'].append(tag)
        mark(lane, tag, tool)
    g['runner_mark'] = runner_mark
    g['N'] = [0]
    return g

def put(g, tag, req):
    """a request file, older than 2 s and in the order they are put"""
    f = os.path.join(g['TASK_IN'], tag + '.json')
    with open(f, 'w', encoding='utf-8') as fh: json.dump(req, fh)
    g['N'][0] += 1; t = time.time() - 1000 + g['N'][0]; os.utime(f, (t, t))
    g['EV'].setdefault(tag, threading.Event())
def wait(cond, what):
    t = time.time()
    while not cond():
        if time.time() - t > 10: raise RuntimeError('timed out: ' + what)
        time.sleep(0.002)
def tick(g):
    """two passes (the first only notes file sizes), then wait until every taken job has really started"""
    for _ in range(2):
        g['runner_pass']()
        wait(lambda: all(os.path.splitext(os.path.basename(p))[0] in {t for t, _ in g['STARTED']}
                         for p in glob.glob(os.path.join(g['TASK_IN'], 'running', '*.json'))), 'jobs starting')
    return running(g)
def running(g): return sorted((t, l) for t, l in g['STARTED'] if t not in g['DONE'])
def tags(run): return [t for t, _ in run]
def finish(g, tag):
    g['EV'][tag].set(); wait(lambda: tag in g['DONE'], 'finish ' + tag)
    wait(lambda: not any(p.endswith(os.sep + tag + '.json') for p in g['RUNNER_TAKEN']), 'untake ' + tag)
def drain(g, order=None):
    """run the whole queue: tick, note what runs, finish the job that started first, again. The trace is the result."""
    trace = []
    for _ in range(200):
        run = tick(g); trace.append(tuple(run))
        if not run: break
        first = next(t for t in g['ORDER'] if t not in g['DONE']); finish(g, first)
    left = sorted(os.path.basename(p) for p in glob.glob(os.path.join(g['TASK_IN'], '*.json')))
    return trace, list(g['ORDER']), left
def U(pc, proj, **kw): return dict({'tool': 'node_run', 'node': pc, 'timeout': 3600,
                                    'script': '& "C:\\Program Files\\Unity\\Hub\\Editor\\6000.6.7f1\\Editor\\Unity.exe" -batchmode -quit -projectPath "%s" -executeMethod Build.Go' % proj}, **kw)
def X(pc): return {'tool': 'node_run', 'node': pc, 'timeout': 3600, 'script': 'blender -b scene.blend -a'}

# ---------------------------------------------------------------- 0. the four files still compile
for f in sorted(glob.glob(os.path.join(NEW, '*.py'))):
    try: py_compile.compile(f, doraise=True, cfile=os.path.join(tempfile.gettempdir(), 'lbtest-' + os.path.basename(f) + 'c')); ok = True
    except py_compile.PyCompileError as e: ok = str(e)
    check('compiles ' + os.path.basename(f), ok)

# ---------------------------------------------------------------- 1. is it a Unity build, and of which project
g = make('new', {'runner_shared_drives': ['N:']})
info = g['runner_unity_info']; K = 'Z440|c:\\proj\\game'
un = lambda arg, pre='': {'tool': 'node_run', 'node': 'z440', 'script': pre + 'Unity.exe -batchmode -projectPath ' + arg + ' -quit'}
check('explicit', info({'tool': 'node_run', 'node': 'z440', 'script': 'build.ps1', 'unity_project': 'C:\\Proj\\Game'}), K)
check('explicit wins over the script', info(dict(un('D:\\Other'), unity_project='C:/Proj/Game/')), K)
check('quoted', info(un('"C:\\Proj\\Game"')), K)
check('single quoted with a space', info(un("'C:\\My Proj\\Game'")), 'Z440|c:\\my proj\\game')
check('bare', info(un('C:\\Proj\\Game')), K)
check('bare, Unity without .exe, lower case flag', info({'tool': 'node_run', 'node': 'z440', 'script': '& $unity -projectpath C:\\Proj\\Game; # unity build'}), K)
check('$var single quotes', info(un('$proj', "$proj = 'C:\\Proj\\Game'\n")), K)
check('$var double quotes, quoted use', info(un('"$p"', '$p = "C:/Proj/Game"; ')), K)
check('$var not set = unknown', info(un('$proj')), '')
check('$var worked out = unknown', info(un('$proj', '$proj = Join-Path $root "Game"\n')), '')
check('$var set twice = unknown', info(un('$proj', "$proj = 'C:\\A'\n$proj = 'C:\\B'\n")), '')
check('path with a variable inside = unknown', info(un('"$root\\Game"')), '')
check('forward slashes', info(un('C:/Proj/Game')), K)
check('trailing slash', info(un('"C:\\Proj\\Game\\"')), K)
check('upper case and ..', info(un('"C:\\PROJ\\x\\..\\GAME"')), K)
check('same path twice = one project', info(un('C:\\Proj\\Game', 'Unity.exe -projectPath "c:/proj/game/" -runTests\n')), K)
check('two different paths = unknown', info(un('C:\\Proj\\Game', 'Unity.exe -projectPath C:\\Proj\\Other -runTests\n')), '')
check('relative path = unknown', info(un('.\\Game')), '')
check('UNC = cluster-wide', info(un('"\\\\DELL\\Share\\Game\\"')), '\\\\dell\\share\\game')
check('shared drive = cluster-wide', info(un('N:\\Proj\\Game')), 'n:\\proj\\game')
check('shared drive, explicit', info({'tool': 'node_run', 'node': 'ge76', 'script': 'x', 'unity_project': 'n:/Proj/Game'}), 'n:\\proj\\game')
check('opt-out', info(dict(un('C:\\Proj\\Game'), unity_project=False)), None)
check('not Unity', info(X('z440')), None)
check('-projectPath without Unity', info({'tool': 'node_run', 'node': 'z440', 'script': 'godot -projectPath C:\\Proj\\Game'}), None)
check('the hub is never a Unity slot', info(dict(un('C:\\Proj\\Game'), node='hub')), None)
check('other tools', info({'tool': 'node_admin', 'node': 'z440', 'script': un('C:\\P')['script'], 'unity_project': 'C:\\P'}), None)
check('short shared read stays free', info(dict(un('C:\\Proj\\Game'), shared=True, timeout=30)), None)
check('not a dict', info(None), None)
check('runner_lane unchanged', g['runner_lane'](un('C:\\Proj\\Game')), 'pc:Z440')

# ---------------------------------------------------------------- 2. how many builds a PC takes
g = make('new'); slots = g['runner_unity_slots']
for pc, want in ((Z440, 2), (GE76, 2), (GF75, 1), (SHOP, 1), ('NOBODY', 1), ('PHONE-1', 1), ('DELLHUB', 1)):
    check('slots ' + pc, slots(pc)[0], want)
check('slots: lower-case name', slots(Z440.lower())[0], 2)
check('slots: why names the limit', 'CPU' in slots(Z440)[1] and 'disk' in slots(Z440)[1], True)
check('slots: unknown says why', slots('NOBODY')[1], 'no capability check yet')
big = {'BIG': {'cores': 16, 'threads': 32, 'ram_gb': 128, 'free_gb': 900}, 'LOWDISK': {'cores': 16, 'threads': 32, 'ram_gb': 128, 'free_gb': 29},
       'NORAM': {'cores': 16, 'threads': 32, 'free_gb': 900}}
g = make('new', caps=big)
check('slots: clamped to 3', g['runner_unity_slots']('BIG')[0], 3)
check('slots: disk under 30 GB = 1', g['runner_unity_slots']('LOWDISK')[0], 1)
check('slots: a missing field = 1', g['runner_unity_slots']('NORAM')[0], 1)
g = make('new', {'runner_unity_slots': {GE76.lower(): 1, GF75: 9, '*': 3}})
check('override: PC first, any case', g['runner_unity_slots'](GE76)[0], 1)
check('override: clamped', g['runner_unity_slots'](GF75)[0], 3)
check('override: * for the rest', g['runner_unity_slots'](Z440)[0], 3)
check('override: * also for an unknown PC', g['runner_unity_slots']('NOBODY')[0], 3)
check('override: never the hub', g['runner_unity_slots']('DELLHUB')[0], 1)
g = make('new', {'runner_unity_slots': {'*': 0}})
check('override: 0 = 1', g['runner_unity_slots'](Z440)[0], 1)

# ---------------------------------------------------------------- 3. 1 slot = the old runner, step for step (golden)
def mixed(g):
    put(g, 'a1', U(Z440, 'C:\\P\\A')); put(g, 'x1', X(Z440)); put(g, 'b1', U(Z440, 'C:\\P\\B')); put(g, 'h1', {'tool': 'blender', 'script': 'h3d_clean.py'})
    put(g, 's1', {'tool': 'runner_status'}); put(g, 'g1', U(GE76, 'C:\\P\\A')); put(g, 'a2', U(Z440, 'C:\\P\\A')); put(g, 'h2', U('hub', 'C:\\P\\H'))
    put(g, 'f1', {'tool': 'node_files', 'node': Z440, 'op': 'read'}); put(g, 'g2', {'tool': 'node_admin', 'node': GE76, 'action': 'x'})
    put(g, 'c1', U(GF75, 'C:\\P\\C')); put(g, 'c2', U(GF75, 'C:\\P\\D')); put(g, 'g3', U(GE76, 'C:\\P\\B')); put(g, 's2', {'tool': 'pc_status'})
    with open(os.path.join(g['TASK_IN'], 'bad.json'), 'w') as fh: fh.write('[1, 2]')
    t = time.time() - 990; os.utime(os.path.join(g['TASK_IN'], 'bad.json'), (t, t)); g['EV']['bad'] = threading.Event()
old = drain(make('orig'))
check('golden: the old runner ran everything', (len(old[1]), old[2]), (0, []))      # sanity of the harness itself (empty queue)
go = make('orig'); mixed(go); old = drain(go)
check('golden: the old queue emptied', (len(old[1]), old[2]), (15, []))
for name, cfg, caps in (('override * = 1', {'runner_unity_slots': {'*': 1}}, CAPS), ('no caps known', {}, {})):
    gn = make('new', cfg, caps); mixed(gn); new = drain(gn)
    check('golden (%s): same steps, same lanes' % name, new[0], old[0])
    check('golden (%s): same start order' % name, new[1], old[1])
def plain(g):                                            # no Unity builds at all, default limits: nothing may change
    for i, pc in enumerate((Z440, GE76, Z440, 'hub', GF75, Z440, GE76)): put(g, 'p%d' % i, X(pc))
    put(g, 's1', {'tool': 'runner_status'}); put(g, 'h1', {'tool': 'backup'})
go, gn = make('orig'), make('new'); plain(go); plain(gn)
check('golden: no Unity jobs, default limits', drain(gn), drain(go))

# ---------------------------------------------------------------- 4. two slots (the Z440)
g = make('new'); put(g, 'a1', U(Z440, 'C:\\P\\A')); put(g, 'b1', U(Z440, 'C:\\P\\B')); put(g, 'c1', U(Z440, 'C:\\P\\C'))
check('2 slots: A and B together, C waits', tick(g), [('a1', 'pc:' + Z440), ('b1', 'pc:%s#u2' % Z440)])
st = g['runner_state']()
check('state: old keys kept', all(k in st for k in ('lanes_on', 'busy', 'last', 'lanes')) and all(set(r) == {'lane', 'busy', 'secs', 'last'} for r in st['lanes']), True)
check('state: slot lane row', [r['lane'] for r in st['lanes']], [Z440, Z440 + '#u2'])
check('state: unity block', (st['unity'][Z440]['slots'], sorted(x['tag'] for x in st['unity'][Z440]['running']), st['unity'][GF75]['slots']), (2, ['a1', 'b1'], 1))
check('state: running row', st['unity'][Z440]['running'][1], {'tag': 'b1', 'project': Z440 + '|c:\\p\\b', 'lane': Z440 + '#u2'})
check('busy list: old format', sorted(g['runner_busy_list']()), ['runner %s#u2: b1 (node_run)' % Z440, 'runner %s: a1 (node_run)' % Z440])
check('pc busy: both slots', [x['lane'] for x in g['runner_pc_busy'](Z440.lower())], ['pc:' + Z440, 'pc:%s#u2' % Z440])
check('pc lanes', g['runner_pc_lanes'](Z440), ['pc:' + Z440, 'pc:%s#u2' % Z440, 'pc:%s#u3' % Z440])
finish(g, 'a1')
check('2 slots: C takes the freed slot 1', tick(g), [('b1', 'pc:%s#u2' % Z440), ('c1', 'pc:' + Z440)])
finish(g, 'b1'); finish(g, 'c1'); check('2 slots: all idle after', (tick(g), g['runner_pc_busy'](Z440), g['RUNNER_UNITY']), ([], [], {}))

g = make('new'); put(g, 'a1', U(Z440, 'C:\\P\\A')); put(g, 'a2', U(Z440, 'c:/p/a/')); put(g, 'a3', U(Z440, 'C:\\P\\A')); put(g, 'c1', U(Z440, 'C:\\P\\C'))
check('same project waits, a later other project passes', tick(g), [('a1', 'pc:' + Z440), ('c1', 'pc:%s#u2' % Z440)])
finish(g, 'a1'); check('then the next A, in order', tags(tick(g)), ['a2', 'c1'])
finish(g, 'c1'); check('A3 still waits for A2', tags(tick(g)), ['a2'])
finish(g, 'a2'); check('A3 last', tags(tick(g)), ['a3'])

g = make('new'); put(g, 'a1', U(Z440, 'C:\\P\\A')); put(g, 'x1', X(Z440)); put(g, 'b1', U(Z440, 'C:\\P\\B')); put(g, 'c1', U(Z440, 'C:\\P\\C'))
check('no starving: only A starts', tags(tick(g)), ['a1'])
finish(g, 'a1'); check('no starving: X next, alone', tags(tick(g)), ['x1'])
check('a whole-PC job running blocks Unity', tags(tick(g)), ['x1'])
finish(g, 'x1'); check('no starving: then B and C', tags(tick(g)), ['b1', 'c1'])
check('no starving: start order', g['ORDER'], ['a1', 'x1', 'b1', 'c1'])

g = make('new'); put(g, 'u0', dict(X(Z440), unity_project='')); put(g, 'b1', U(Z440, 'C:\\P\\B'))
check('Unity with an unknown project runs alone', tags(tick(g)), ['u0'])
g = make('new'); put(g, 'a1', dict(U(Z440, 'C:\\P\\A'), unity_project=False)); put(g, 'b1', U(Z440, 'C:\\P\\B'))
check('opt-out runs alone', tags(tick(g)), ['a1'])
g = make('new'); put(g, 'a1', U(GF75, 'C:\\P\\A')); put(g, 'b1', U(GF75, 'C:\\P\\B')); put(g, 'z1', U(Z440, 'C:\\P\\A'))
check('a 1-slot PC stays one at a time; same path on another PC is another project', tick(g), [('a1', 'pc:' + GF75), ('z1', 'pc:' + Z440)])
g = make('new', {'runner_unity_slots': {Z440: 3}})
for t in 'abcd': put(g, t + '1', U(Z440, 'C:\\P\\' + t))
check('3 slots by override', tick(g), [('a1', 'pc:' + Z440), ('b1', 'pc:%s#u2' % Z440), ('c1', 'pc:%s#u3' % Z440)])
g['CFG']['runner_unity_slots'] = {Z440: 1}; finish(g, 'a1')
check('limit lowered while builds run: nothing new until they are done', tags(tick(g)), ['b1', 'c1'])

# ---------------------------------------------------------------- 5. a project on a shared drive: one build in the whole cluster
g = make('new', {'runner_shared_drives': ['n']})
put(g, 'z1', U(Z440, 'N:\\Proj\\Game')); put(g, 'g1', U(GE76, 'n:/proj/game')); put(g, 'g2', U(GE76, 'C:\\P\\B')); put(g, 'g3', X(GE76))
check('shared project: second PC waits, its other build runs', tick(g), [('g2', 'pc:' + GE76), ('z1', 'pc:' + Z440)])
finish(g, 'g2'); check('shared project: a waiting build does not hold its PC', tick(g), [('g3', 'pc:' + GE76), ('z1', 'pc:' + Z440)])
finish(g, 'z1'); finish(g, 'g3'); check('shared project: free again', tick(g), [('g1', 'pc:' + GE76)])
g = make('new'); put(g, 'z1', U(Z440, '\\\\DELL\\Share\\Game')); put(g, 'g1', U(GE76, '//dell/share/game/'))
check('UNC project: locked across PCs', tags(tick(g)), ['z1'])

# ---------------------------------------------------------------- 6. a build carried over a Local-Brain update (94z marks its lane)
g = make('new'); os.makedirs(g['RUNNER_DIR_RUN'])
g['save_json'](os.path.join(g['RUNNER_DIR_RUN'], 'car1.json'), U(Z440, 'C:\\P\\A'))
g['runner_mark']('pc:%s#u2' % Z440, 'car1', 'node_run'); g['STARTED'].append(('car1', 'pc:%s#u2' % Z440))
put(g, 'a2', U(Z440, 'C:\\P\\A')); put(g, 'b1', U(Z440, 'C:\\P\\B')); put(g, 'c1', U(Z440, 'C:\\P\\C'))
check('carry: same project waits, B takes slot 1, C waits (2 running)', tick(g), [('b1', 'pc:' + Z440), ('car1', 'pc:%s#u2' % Z440)])
check('carry: shown as a Unity build', [x['tag'] for x in g['runner_state']()['unity'][Z440]['running']], ['b1', 'car1'])
os.replace(os.path.join(g['RUNNER_DIR_RUN'], 'car1.json'), os.path.join(g['TASK_IN'], 'car1.done')); g['runner_unmark']('pc:%s#u2' % Z440, 'car1', 'ok'); g['DONE'].append('car1')
check('carry: done, A2 takes slot 2', tick(g), [('a2', 'pc:%s#u2' % Z440), ('b1', 'pc:' + Z440)])
g = make('new'); g['runner_mark']('pc:%s#u2' % Z440, 'lost1', 'node_run'); put(g, 'b1', U(Z440, 'C:\\P\\B'))
check('carry: request file unreadable = needs the whole PC', tags(tick(g)), [])
g = make('new'); os.makedirs(g['RUNNER_DIR_RUN']); g['save_json'](os.path.join(g['RUNNER_DIR_RUN'], 'car2.json'), X(Z440))
g['runner_mark']('pc:' + Z440, 'car2', 'node_run'); g['STARTED'].append(('car2', 'pc:' + Z440)); put(g, 'b1', U(Z440, 'C:\\P\\B'))
check('carry: a carried whole-PC job blocks Unity', tags(tick(g)), ['car2'])


# ---------------------------------------------------------------- 8. Dec 8: jobs that name their parts ("uses") share a PC
def P(pc, *uses, **kw): return dict({'tool': 'node_run', 'node': pc, 'timeout': 3600, 'script': 'python job.py', 'uses': list(uses)}, **kw)
g = make('new'); uses = g['runner_uses']
check('uses: plain names', uses(P(Z440, 'cpu', '3060')), frozenset(['cpu', '3060']))
check('uses: pc: prefix and slot number dropped', uses(P(Z440, 'z440:CPU', 'z440:unity#2')), frozenset(['cpu', 'unity']))
check('uses: a string works too', uses(dict(X(Z440), uses='cpu, blender')), frozenset(['cpu', 'blender']))
check('uses: * or junk = whole PC', (uses(P(Z440, '*')), uses(P(Z440, 'a b/c')), uses(P(Z440))), (None, None, None))
check('uses: never for the hub or other tools', (uses(P('hub', 'cpu')), uses({'tool': 'blender', 'uses': ['cpu']})), (None, None))
check('parts: a Unity build without uses = unity', g['runner_job_parts'](U(Z440, 'C:\\P\\A'))[0], frozenset(['unity']))
check('parts: a Unity build with uses adds unity', g['runner_job_parts'](dict(U(Z440, 'C:\\P\\A'), uses=['igpu']))[0], frozenset(['unity', 'igpu']))
check('parts: unity named but project unknown = whole PC', g['runner_job_parts'](P(Z440, 'unity'))[0], None)
g = make('new'); put(g, 'c1', P(GF75, 'cpu')); put(g, 'c2', P(GF75, 'cpu')); put(g, 'c3', P(GF75, 'cpu')); put(g, 'k1', P(GF75, '3060'))
check('two CPU shares + a card job share one PC, the 3rd CPU job waits', tags(tick(g)), ['c1', 'c2', 'k1'])
finish(g, 'c1'); check('a CPU share frees: the 3rd starts', tags(tick(g)), ['c2', 'c3', 'k1'])
g = make('new'); put(g, 'x1', X(GF75)); put(g, 'c1', P(GF75, 'cpu'))
check('a whole-PC job running: a part job waits', tags(tick(g)), ['x1'])
g = make('new'); put(g, 'c1', P(GF75, 'cpu')); put(g, 'x1', X(GF75)); put(g, 'c2', P(GF75, '3060'))
check('a part job running: a whole-PC job waits, and later jobs for that PC wait behind it', tags(tick(g)), ['c1'])
g = make('new', {'runner_cpu_shares': 1}); put(g, 'c1', P(GF75, 'cpu')); put(g, 'c2', P(GF75, 'cpu'))
check('runner_cpu_shares 1: one CPU job at a time', tags(tick(g)), ['c1'])
g = make('new'); put(g, 'u1', U(Z440, 'C:\\P\\A')); put(g, 'c1', P(Z440, 'cpu')); put(g, 'u2', U(Z440, 'C:\\P\\B'))
run = tick(g)
check('Z440: a Unity build, a CPU job and a 2nd Unity build together (2 Unity slots, 3 lanes)', tags(run), ['c1', 'u1', 'u2'])
check('... each in its own lane', len({l for _, l in run}), 3)
check('runner_parts_now: what each PC\'s jobs use', sorted(map(tuple, g['runner_parts_now']()[Z440])), [('cpu',), ('unity',), ('unity',)])
g = make('new'); put(g, 'u1', dict(U(GF75, 'C:\\P\\A'), uses=['igpu'])); put(g, 'u2', dict(U(GF75, 'C:\\P\\B'), uses=['3060']))
check('GF75 has 1 Unity slot: a 2nd build waits even with its own card', tags(tick(g)), ['u1'])
g = make('new'); g['cb_part_blocker'] = lambda pc, part, chat, used, cap: 'kc-chat holds %s' % part if part == '3060' and chat != 'kc-chat' else ''
put(g, 'k1', P(GF75, '3060', chat='paint-chat')); put(g, 'k2', P(GF75, '3060', chat='kc-chat')); put(g, 'c1', P(GF75, 'cpu', chat='paint-chat'))
check('a chat holds the 3060 on the board: another chat\'s 3060 job waits, its own job and a CPU job go', tags(tick(g)), ['c1', 'k2'])
check('the wait is shown in the runner status', g['runner_state']()['waiting_parts'], {'k1': 'kc-chat holds 3060'})
g = make('new'); g['cb_part_blocker'] = lambda *a: 'never'
put(g, 'x1', X(GF75)); check('the board is not asked for jobs without "uses" (as before)', tags(tick(g)), ['x1'])

# ---------------------------------------------------------------- 7. runner_lanes off: the single runner, untouched
def single(which):
    g = make(which, {'runner_lanes': False}); mixed(g)
    for e in g['EV'].values(): e.set()                   # it runs each job inside the pass, one after the other
    g['runner_pass'](); g['runner_pass']()
    return g['ORDER'], g['STARTED'], g['DONE'], sorted(os.path.basename(p) for p in glob.glob(os.path.join(g['TASK_IN'], '*.json')))
check('single runner: same as before', single('new'), single('orig'))
check('single runner: every job in the hub lane', {l for _, l in single('new')[1]}, {'pc:DELLHUB'})

for d in glob.glob(os.path.join(tempfile.gettempdir(), 'lbtest-*')): shutil.rmtree(d, ignore_errors=True) if os.path.isdir(d) else os.remove(d)
print('%d checks passed, %d failed%s' % (PASSES[0], len(FAILS), '' if not FAILS else ': ' + '; '.join(FAILS)))
sys.exit(1 if FAILS else 0)

# t_activity_review.py - one regression test per finding of the Dec 8 review of the activity registry + process scan
# (Tools\activity.py, Tools\Activity.ps1, Neuron's loader, What-Is-Running.bat). The hub side of the same findings (the update
# gate's rule, a fault in the view not stopping the gate, heartbeat numbers) is in t_activity_panel.py, section "review".
#   1. Neuron loads activity.py by path: works under the small Python Neuron ships (its ._pth hides the script folder)
#   2. nothing secret from a command line is shown: only file names; switch values, name=value, user:pw@host, e-mails dropped
#   3. a failed command-line query settles nothing: processes stay "not read yet", the error is kept, it is asked again
#   4. one malformed Activity\*.json never breaks the list; unreadable files and old temp files are swept
#   5. a reader holding the file: heartbeats / progress / end never raise, and get through once the reader lets go
#   6. PC names: PowerShell and Python write the same name, 15-letter short names match, other PCs' entries expire
#   7. watchers and monitors go on the "also" line (the gate's side: t_activity_panel.py)
#   8. small ones: NaN / Infinity, the stray quote, ComfyUI started as plain "python main.py", What-Is-Running.bat
# Never touches the real install: temp folders only.  Run:  python Tools\tests\activity\t_activity_review.py
import json, os, re, subprocess, sys, tempfile, threading, time, socket

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
TMP = tempfile.mkdtemp(prefix='lb_actrev_')
os.environ['LB_ACTIVITY_DIR'] = os.path.join(TMP, 'never-used-default')
sys.path.insert(0, os.path.join(ROOT, 'Tools'))
import activity as A
OK, BAD, SKIP = [], [], []
NOWIN = A.NOWIN


def check(name, cond, extra=''):
    (OK if cond else BAD).append(name); print(('PASS ' if cond else 'FAIL ') + name + ('' if cond else '  ' + str(extra)[:900]))


def newdir(n):
    d = os.path.join(TMP, n); os.makedirs(d, exist_ok=True); return d


def put(d, name, obj, age=0):
    f = os.path.join(d, name)
    with open(f, 'w', encoding='utf-8') as fh: fh.write(obj if isinstance(obj, str) else json.dumps(obj))
    if age: os.utime(f, (time.time() - age, time.time() - age))
    return f


NOW = time.time(); PC = A.this_pc(); ME = os.getpid()
def P(pid, ppid, name, cmd='', age=600, **kw): return dict({'pid': pid, 'ppid': ppid, 'name': name, 'cmd': cmd, 'since': NOW - age}, **kw)

# ---------------------------------------------------------------- 1. Neuron's loader under the Python Neuron ships
neuron_dir = os.path.join(ROOT, 'Neuron', 'Neuron')
src = open(os.path.join(neuron_dir, 'neuron.py'), encoding='utf-8').read()
check('1 neuron.py no longer does a plain "import activity"', not re.search(r'(?m)^\s*(try:\s*)?import activity\b', src))
m = re.search(r'(?ms)^def _load_activity\(\):.*?^ACTM = _load_activity\(\)\n', src)
check('1 neuron.py loads activity.py by its path (spec_from_file_location) and logs a failure', bool(m) and 'spec_from_file_location' in m.group(0) and 'log(' in m.group(0))
PRE = 'import importlib.util, os, sys, json\nHERE = sys.argv[1]\nJ = os.path.join\nLOGS = []\nlog = LOGS.append\n'
POST = '\nprint(json.dumps({"ok": ACTM is not None and hasattr(ACTM, "view") and ACTM.entries(sys.argv[2]) == [], "logs": LOGS, "plain": __import__("importlib").util.find_spec("activity") is not None}))\n'
loader = os.path.join(TMP, 'loader.py')
with open(loader, 'w', encoding='utf-8') as fh: fh.write(PRE + (m.group(0) if m else 'ACTM = None\n') + POST)
r = subprocess.run([sys.executable, loader, os.path.join(TMP, 'no-such-folder'), newdir('l0')], capture_output=True, text=True, timeout=60, creationflags=NOWIN)
o = json.loads(r.stdout or '{}') if r.returncode == 0 else {}
check('1 with no activity.py next to it: no crash, no work list, one line in the Neuron log', o.get('ok') is False and len(o.get('logs') or []) == 1 and 'activity.py' in o['logs'][0], (r.stdout, r.stderr[-300:]))
install = re.match(r'(?i)^(.*)[\\/]\.claude[\\/]worktrees[\\/][^\\/]+$', ROOT)
cands = [os.path.join(base, 'Neuron', 'Neuron', 'python', arch, 'python.exe') for base in ([ROOT] + ([install.group(1)] if install else [])) for arch in ('amd64', 'arm64')]
bundled = next((c for c in cands if os.path.isfile(c)), None)
if not bundled:
    SKIP.append('1 the small Python Neuron ships is not unpacked on this PC: the bundled-Python checks were skipped'); print('SKIP ' + SKIP[-1])
else:
    pth = [f for f in os.listdir(os.path.dirname(bundled)) if f.endswith('._pth')]
    r = subprocess.run([bundled, loader, neuron_dir, newdir('l1')], capture_output=True, text=True, timeout=60, creationflags=NOWIN)
    o = json.loads(r.stdout or '{}') if r.returncode == 0 else {}
    check('1 under the bundled Python (it has a ._pth file) the loader gets activity.py, nothing logged', bool(pth) and o.get('ok') is True and o.get('logs') == [], (pth, r.stdout, r.stderr[-400:]))
    check('1 ... where a plain "import activity" would not have found it (the bug)', o.get('plain') is False, o)
    r = subprocess.run([bundled, os.path.join(neuron_dir, 'activity.py'), '--dir', newdir('l2'), 'list'], capture_output=True, text=True, timeout=60, creationflags=NOWIN)
    check('1 activity.py itself runs under the bundled Python (What-Is-Running.bat uses it)', r.returncode == 0 and 'Nothing registered' in r.stdout, (r.stdout, r.stderr[-300:]))

# ---------------------------------------------------------------- 2. nothing secret is shown
D = A.describe
SECRETS = ['hunter2', 'abc123', '4321', 'bob@example.com', 'bob', 'user:pw', 'pw@host', 'sk-live-12345', 'sk-live', 's3cr3t', 'example.com', 'tok_9', 'mypin', '10.0.0.5']
cases = [('python.exe', r'python.exe D:\x\tool.py --password hunter2 --token abc123 run'),
         ('powershell.exe', r'powershell.exe -NoProfile -File D:\x\Sync.ps1 -Pin 4321 -User bob@example.com'),
         ('python.exe', r'python.exe upload.py user:pw@host'),
         ('node.exe', r'node.exe D:\x\send.js --apikey sk-live-12345'),
         ('python.exe', r'python.exe deploy.py --password=hunter2 /user bob https://bob:s3cr3t@example.com/x.json'),
         ('python.exe', r'python.exe mail.py bob@example.com pin=4321 tok_9 10.0.0.5:8080'),
         ('cmd.exe', r'cmd.exe /c "D:\x\Push.bat hunter2 -u bob mypin"'),
         ('node.exe', r'node.exe user:pw@host'),
         ('python.exe', r'python.exe -m ftplib -p bob:hunter2@example.com'),
         ('wscript.exe', r'wscript.exe D:\x\Run-Hidden.vbs D:\x\Job.bat hunter2')]
got = [D(n, c) for n, c in cases]
blob = json.dumps([(g['label'], g['detail'], g['kind']) for g in got])      # what is shown ('script' is only compared inside classify)
check('2 passwords, PINs, keys, user:pw@host and e-mail addresses from a command line are never shown', not any(s in blob for s in SECRETS), [s for s in SECRETS if s in blob])
check('2 the script names are still there', [g['detail'] for g in got[:5]] == ['tool.py', 'Sync.ps1', 'upload.py', 'send.js', 'deploy.py'] and got[6]['detail'] == 'Push.bat', [g['detail'] for g in got])
check('2 a "script" that is not plainly a file name is not shown either', got[7]['detail'] == '(name not shown)', got[7])
check('2 file and folder names are kept: an ending or a rooted path; bare words are not',
      A._args_txt(['round1b.json', r'D:\clips\kzm6', 'walls', '.\\out', '/c/Users/x/plan.json'], 5) == 'round1b.json kzm6 out plan.json', A._args_txt(['round1b.json', r'D:\clips\kzm6', 'walls', '.\\out', '/c/Users/x/plan.json'], 5))
check('2 the word after any switch goes with it; --x=value goes whole; the next file is kept', A._args_txt(['-Pin', 'a.json', '--mode=fast', 'b.json', '/user', 'c.json', 'd.json']) == 'b.json d.json',
      A._args_txt(['-Pin', 'a.json', '--mode=fast', 'b.json', '/user', 'c.json', 'd.json']))
check('2 a long random word with a folder in front is still not shown', A._args_txt([r'D:\k\ZXhhbXBsZXRva2VuZXhhbXBsZXRva2Vu', 'aGVsbG8/d29ybGQ']) == '')
v = A.view([P(4, 0, 'System', age=9e5), P(300, 4, 'claude.exe', '', 9000)] + [P(310 + i, 300, n, c) for i, (n, c) in enumerate(cases)], [], now=NOW)
blob = json.dumps(v)
check('2 the whole view (jobs, also, always-on) of those processes holds none of it', not any(s in blob for s in SECRETS) and len(v['jobs']) >= 8, [s for s in SECRETS if s in blob])
check('2 the run wrapper\'s own detail line follows the same rule', A._args_txt(['check.py', r'D:\clips', '--key', 'sk-live-12345', 'hunter2']) == 'check.py clips')

# ---------------------------------------------------------------- 3. a failed command-line query settles nothing
if A.WIN:
    orig = A.cim_scan; calls = []
    def boom(*a, **k): calls.append(1); raise RuntimeError('timeout')
    A.cim_scan = boom
    st = {}
    p1 = A.scan(st, min_age=0); me1 = next(x for x in p1 if x['pid'] == ME)
    check('3 the query fails: this process stays "not read yet" (never "not readable"), the reason is kept', me1['cmd'] is None and 'timeout' in st.get('err', '') and st.get('fail_n') == 1 and st.get('cim_n', 0) == 0, (me1, st.get('err')))
    check('3 ... so it is not turned into an always-on program that drops off every view', D(me1['name'], me1['cmd'])['role'] == 'pending')
    p2 = A.scan(st, min_age=0)
    check('3 it is asked again on the next pass', len(calls) == 2 and st.get('fail_n') == 2 and st['retry_at'] > time.time() + 5, (len(calls), st.get('fail_n')))
    p3 = A.scan(st, min_age=0); p3 = A.scan(st, min_age=0)
    check('3 ... then with a growing pause, not on every pass', len(calls) == 2 and next(x for x in p3 if x['pid'] == ME)['cmd'] is None, len(calls))
    for n in range(3, 12): A._scan_failed(st, RuntimeError('x'), 1000.0)
    check('3 the pause never grows past 10 minutes', st['retry_at'] == 1600.0, st['retry_at'])
    aged = [dict(x, seen=time.time() - 300) if x['pid'] == ME else x for x in p3]
    va = A.view(aged, [], min_age=0)
    check('3 after two minutes the view says that programs could not be identified', any('not identified yet' in x for x in va['also']), va['also'])
    A.cim_scan = orig; st['retry_at'] = 0
    p4 = A.scan(st, min_age=0); me4 = next(x for x in p4 if x['pid'] == ME)
    check('3 when the query works again everything is read and the error is cleared', 't_activity_review.py' in (me4['cmd'] or '') and st.get('err') == '' and st.get('fail_n') == 0 and st.get('cim_n') == 1, (me4, st.get('err')))
    check('3 the query also gives where the program is (its exe path)', me4.get('exe', '').lower().endswith('.exe'), me4.get('exe'))
    class R0(object): stdout = b''; stderr = b'boom'; returncode = 1
    real_run = A.subprocess.run; A.subprocess.run = lambda *a, **k: R0()
    try:
        try: A.cim_scan(); raised = ''
        except RuntimeError as e: raised = str(e)
    finally: A.subprocess.run = real_run
    check('3 a PowerShell that answers nothing counts as a failure, not as "no processes"', 'answered nothing' in raised, raised)
    # only an answer that leaves a process out settles it
    A.cim_scan = lambda *a, **k: [{'pid': 1, 'ppid': 0, 'name': 'x.exe', 'since': 0.0, 'cmd': '', 'exe': ''}]
    st2 = {}; p5 = A.scan(st2, min_age=0); A.cim_scan = orig
    check('3 a query that answered but did not list a process settles it as not readable', next(x for x in p5 if x['pid'] == ME)['cmd'] == '' and st2.get('cim_n') == 1)

# ---------------------------------------------------------------- 4. malformed entries
d = newdir('bad')
good = A.start('good job', kind='test', by='t', dir=d)
put(d, 'x.json', {'id': 'x', 'pid': ME, 'pc': PC})                                  # no name
put(d, 'y.json', {'id': 'y', 'name': 'n', 'pid': 'abc'})                            # a process id that is no number
put(d, 'z.json', '[1, 2, 3]'); put(d, 'w.json', '{"id": "w", "name": "half'); put(d, 'v.json', '')
put(d, 'u.json', {'name': 'no id', 'pid': 0, 'started': 'yesterday', 'heartbeat': None, 'beat_s': 'often', 'progress': 'half', 'detail': ['a'], 'max_min': float('nan')})
put(d, 't.json', '{"id": "t", "name": "nan", "pid": 0, "started": NaN, "heartbeat": Infinity, "progress": NaN, "beat_s": -Infinity}')
put(d, 's.json', {'id': {'a': 1}, 'name': 'dict id', 'pid': 0}); put(d, 'r.json', {'id': 'r', 'name': 'neg', 'pid': -5}); put(d, 'q.json', {'id': 'q', 'name': 'float pid', 'pid': 12.5})
try: es = A.entries(d); err = ''
except Exception as e: es, err = [], repr(e)
ids = sorted(e['id'] for e in es)
check('4 ten broken files next to a good one: the list still comes, with every entry that can be read', not err and good in ids and {'x', 'u', 't'} <= set(ids) and not ({'y', 'z', 'w', 'v', 'r', 'q'} & set(ids)), (err, ids))
ex = {e['id']: e for e in es}
check('4 missing and wrong fields are filled in: a name, numbers that are numbers', ex['x']['name'] == 'x' and ex['u']['name'] == 'no id' and ex['u']['beat_s'] == 0.0 and ex['u']['progress'] is None and isinstance(ex['u']['started'], float)
      and ex['u']['detail'] == "['a']" and ex['t']['progress'] is None and ex['t']['started'] > NOW - 60 and ex['t']['beat_s'] == 0.0 and ex['u']['max_min'] == 0.0, (ex['x'], ex['u'], ex['t']))
try: v = A.view([P(ME, 1, 'python.exe', 'python x.py', 100)], es, now=time.time()); err = ''
except Exception as e: v, err = None, repr(e)
check('4 the view draws them (the entry with no name too) instead of raising', not err and any(j['label'] == 'x' and j['pid'] == ME for j in v['jobs']), err or v)
try: v = A.view([P(ME, 1, 'python.exe', 'python x.py', 100)], [{'id': 'raw'}, {'pid': 'abc', 'id': 'bad'}, 'junk', None, {'id': 'm', 'name': 'in memory', 'pid': 0, 'pc': ''}], now=time.time()); err = ''
except Exception as e: v, err = None, repr(e)
check('4 entries handed straight to the view (the panel\'s in-memory ones) are checked the same way', not err and {'raw', 'in memory'} <= {j['label'] for j in v['jobs']} and 'bad' not in json.dumps(v), err or v)
check('4 a fresh unreadable file is left alone (it may be half written)', all(os.path.exists(os.path.join(d, n)) for n in ('y.json', 'z.json', 'w.json', 'v.json')))
for n in ('y.json', 'z.json', 'w.json', 'v.json', 'r.json', 'q.json', 's.json'): os.utime(os.path.join(d, n), (time.time() - 90, time.time() - 90))
put(d, 'old.json.123.456.tmp', '{', age=300); put(d, 'new.json.123.456.tmp', '{')
A.entries(d)
left = sorted(os.listdir(d))
check('4 after a minute the unreadable files are deleted; forgotten temp files after two', not ({'y.json', 'z.json', 'w.json', 'v.json', 'r.json', 'q.json', 's.json', 'old.json.123.456.tmp'} & set(left))
      and 'new.json.123.456.tmp' in left and good + '.json' in left, left)
check('4 with clean=False nothing is deleted', (put(d, 'k.json', 'junk', age=500), A.entries(d, clean=False), os.path.exists(os.path.join(d, 'k.json')))[2])
r = subprocess.run([sys.executable, os.path.join(ROOT, 'Tools', 'activity.py'), '--dir', d, 'list'], capture_output=True, text=True, timeout=60, creationflags=NOWIN)
check('4 the command line lists them too', r.returncode == 0 and 'good job' in r.stdout and 'Traceback' not in r.stderr, (r.stdout, r.stderr[-300:]))

# ---------------------------------------------------------------- 5. a reader has the file open
d = newdir('held')
aid = A.start('held', dir=d, beat_s=30); f = A._file(aid, d)
hb0 = A._load(f)['heartbeat']; time.sleep(0.05)
fh = open(f, 'rb')                                         # a status view reading the file, and not letting go
try: res = A.beat(aid, 55, dir=d); err = ''
except Exception as e: res, err = None, repr(e)
check('5 a heartbeat while a reader holds the file never raises (it is written by the next one)', not err and res is True, err)
try: ended = A.end(aid, dir=d); err = ''
except Exception as e: ended, err = None, repr(e)
fh.close()
check('5 end() while it is held says it could not, without raising', not err and ended in (True, False), err)
if not os.path.exists(f): aid = A.start('held', dir=d, beat_s=30, id=aid)
check('5 no temp file is left behind by the failed write', not [n for n in os.listdir(d) if n.endswith('.tmp')], os.listdir(d))
fh = open(f, 'rb'); threading.Timer(0.25, fh.close).start()
ok1 = A.beat(aid, 66, 'through', dir=d); e2 = A._load(f)
check('5 a reader that lets go after a quarter second: the heartbeat gets through (it is tried again)', ok1 and e2 and e2['progress'] == 66 and e2['detail'] == 'through' and e2['heartbeat'] > hb0, e2)
fh = open(f, 'rb'); threading.Timer(0.25, fh.close).start()
check('5 ... and so does end()', A.end(aid, dir=d) is True and not os.path.exists(f))
aid = A.start('many', dir=d); errs = []
def hammer(i):
    try:
        for k in range(25): A.beat(aid, i, dir=d); A.entries(d, clean=False)
    except Exception as e: errs.append(repr(e))
ts = [threading.Thread(target=hammer, args=(i,)) for i in range(8)]
[t.start() for t in ts]; [t.join(60) for t in ts]
e3 = A._load(A._file(aid, d))
check('5 eight threads writing and reading one entry at once: no error, the file is whole, no temp files left', not errs and e3 and e3['name'] == 'many' and not [n for n in os.listdir(d) if n.endswith('.tmp')], (errs[:2], os.listdir(d)))
A.end(aid, dir=d)
blocked = put(TMP, 'not-a-folder', 'x')                    # the Activity "folder" can not be made: nothing can be written
ran = []
try:
    with A.running('cannot write', dir=blocked, beat_s=30) as a:
        a.progress(10, 'still works'); ran.append(1)
    err = ''
except Exception as e: err = repr(e)
check('5 the work goes on when its status line can not be written at all (with running(...), progress())', ran == [1] and not err, err)
dd = newdir('ctx'); fhs = []
with A.running('ctx job', dir=dd, beat_s=30) as a:
    fx = A._file(a.id, dd); fh = open(fx, 'rb')
    try: a.progress(40, 'held'); err = ''
    except Exception as e: err = repr(e)
    fh.close(); a.progress(50, 'free')
    mid = A._load(fx)
    os.remove(fx); a._again(); back = A._load(fx)           # the entry went missing (swept by mistake): the heartbeat writes it again
check('5 progress() under a reader never raises into the job; the next one lands', not err and mid and mid['progress'] == 50, (err, mid))
check('5 an entry that went missing while its job still runs is written again by the heartbeat', bool(back) and back['name'] == 'ctx job')
check('5 ... and leaving the block removes it for good (a late heartbeat can not bring it back)', (a._again(), os.listdir(dd))[1] == [], os.listdir(dd))
code = subprocess.run([sys.executable, os.path.join(ROOT, 'Tools', 'activity.py'), '--dir', blocked, 'run', '--name', 'x', '--', sys.executable, '-c', 'import sys; print("ran"); sys.exit(3)'],
                      capture_output=True, text=True, timeout=60, creationflags=NOWIN)
check('5 "activity.py run" still runs the command and passes its exit code on when it can not register', code.returncode == 3 and 'ran' in code.stdout, (code.returncode, code.stdout, code.stderr[-300:]))

# ---------------------------------------------------------------- 6. PC names and entries of other PCs
S = A.same_pc
check('6 same PC: case and domain do not matter', S('desktop-ab12', 'DESKTOP-AB12') and S('host.lan.example', 'HOST') and S('', 'ANY') and S(PC.lower()))
check('6 same PC: the 15-letter short name matches the long name it was cut from', S('LONGHOSTNAME-TR', 'LONGHOSTNAME-TRUNCATED') and S('LONGHOSTNAME-TRUNCATED', 'longhostname-tr'))
check('6 different PCs stay different', not S('DESKTOP-AB12', 'DESKTOP-AB13') and not S('HOST', 'HOSTESS') and not S('SHORT', 'SHORT-BUT-NOT-CUT'))
d = newdir('pc')
put(d, 'z.json', {'id': 'z', 'name': 'ps job', 'pid': 999999, 'pc': 'OTHER-PC-SOMEWHERE', 'started': NOW - 86400 * 30, 'heartbeat': NOW - 86400 * 30, 'beat_s': 0})
put(d, 'f.json', {'id': 'f', 'name': 'fresh foreign', 'pid': 999999, 'pc': 'OTHER-PC-SOMEWHERE', 'started': NOW - 600, 'heartbeat': NOW - 600})
put(d, 'g.json', {'id': 'g', 'name': 'foreign with its own limit', 'pid': 999999, 'pc': 'OTHER-PC-SOMEWHERE', 'started': NOW - 1300, 'heartbeat': NOW - 1300, 'max_min': 20})
put(d, 'h.json', {'id': 'h', 'name': 'foreign, beats stopped', 'pid': 999999, 'pc': 'OTHER-PC-SOMEWHERE', 'started': NOW - 900, 'heartbeat': NOW - 900, 'beat_s': 30})
ids = [e['id'] for e in A.entries(d)]
check('6 another PC\'s entry (its process can not be checked here) expires: 30 days old is gone, 10 minutes old stays', ids == ['f'], ids)
check('6 ... and the stale files were deleted', sorted(os.listdir(d)) == ['f.json'], os.listdir(d))
sleeper = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], creationflags=NOWIN); time.sleep(0.3)
real_start = A.pid_started(sleeper.pid)
short = PC[:15] if len(PC) > 15 else PC.lower() + '.lan.example'
put(d, 'own.json', {'id': 'own', 'name': 'written under the short name', 'pid': sleeper.pid, 'pid_started': real_start, 'pc': short, 'started': NOW - 86400 * 3, 'heartbeat': NOW - 86400 * 3})
check('6 this PC\'s entry written under another spelling of its name is checked by its process: alive = kept, however old', 'own' in [e['id'] for e in A.entries(d)], A.stale(A._load(os.path.join(d, 'own.json'))))
put(d, 'p0.json', {'id': 'p0', 'name': 'no start time, process older than the entry', 'pid': sleeper.pid, 'pid_started': 0, 'pc': PC, 'started': time.time() + 1, 'heartbeat': time.time()})
put(d, 'p1.json', {'id': 'p1', 'name': 'no start time, process NEWER than the entry', 'pid': sleeper.pid, 'pid_started': 0, 'pc': PC, 'started': real_start - 500, 'heartbeat': real_start - 500})
ids = [e['id'] for e in A.entries(d)]
check('6 an entry without its process\'s start time: a process that began after the entry is another program (dropped)', 'p0' in ids and 'p1' not in ids and real_start > 0, ids)
sleeper.kill(); sleeper.wait()
check('6 ... and when the process ends, both go', not ({'own', 'p0'} & {e['id'] for e in A.entries(d)}))
if A.WIN:
    dp = newdir('psname'); ps1 = os.path.join(ROOT, 'Tools', 'Activity.ps1')
    script = "$env:LB_ACTIVITY_DIR = '%s'; . '%s'; $id = Start-LBActivity 'name check'; Write-Output (Get-LBActivityPC); Start-Sleep 3" % (dp, ps1)
    pp = subprocess.Popen(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', script], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, creationflags=NOWIN)
    seen, t0 = [], time.time()
    while time.time() - t0 < 20 and not seen: seen = A.entries(dp, clean=False); time.sleep(0.2)
    check('6 Activity.ps1 writes the same PC name as Python (the real host name, not the 15-letter one)', bool(seen) and seen[0]['pc'] == (socket.gethostname() or '').upper() == PC, seen and seen[0]['pc'])
    check('6 ... and the entry counts as this PC\'s and alive', bool(seen) and A.same_pc(seen[0]['pc']) and A.stale(seen[0]) == '')
    held = open(A._file(seen[0]['id'], dp), 'rb') if seen else None
    if held: threading.Timer(0.3, held.close).start()
    script2 = "$env:LB_ACTIVITY_DIR = '%s'; . '%s'; Update-LBActivity '%s' -Progress 77; Stop-LBActivity '%s'" % (dp, ps1, seen[0]['id'] if seen else 'x', seen[0]['id'] if seen else 'x')
    r2 = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', script2], capture_output=True, text=True, timeout=60, creationflags=NOWIN)
    check('6 Stop-LBActivity gets through a reader that holds the file for a moment; no temp file left', r2.returncode == 0 and not r2.stderr.strip() and os.listdir(dp) == [], (os.listdir(dp), r2.stderr[-300:]))
    pp.kill(); pp.wait()
    check('6 Activity.ps1 no longer uses $env:COMPUTERNAME for the entry', 'pc = $env:COMPUTERNAME' not in open(ps1, encoding='utf-8').read())

# ---------------------------------------------------------------- 7. watchers and monitors are not work
procs = [P(4, 0, 'System', age=9e5), P(200, 4, 'explorer.exe', age=9e5), P(300, 200, 'claude.exe', '', 9000),
         P(320, 300, 'python.exe', r'python.exe C:\Install\Tools\popup_spy.py 14400', 2400),
         P(321, 200, 'powershell.exe', r'powershell.exe -File D:\x\Disk-Monitor.ps1', 3000),
         P(322, 300, 'python.exe', r'python.exe D:\x\wait_for_build.py', 500), P(323, 300, 'python.exe', r'python.exe D:\x\folder_watcher.py D:\in', 500),
         P(324, 300, 'python.exe', r'python.exe D:\x\poll-status.py', 500),
         P(330, 300, 'python.exe', r'python.exe D:\x\kc_video_check.py D:\clips\kzm6', 500), P(331, 300, 'python.exe', r'python.exe D:\x\tailor.py', 500),
         P(332, 300, 'python.exe', r'python.exe D:\x\display_fix.py', 500), P(ME, 300, 'python.exe', r'python.exe D:\x\gpu_watch.py', 500)]
v = A.view(procs, [], now=NOW)
labs = ['%s: %s' % (j['label'], j['detail']) for j in v['jobs']]
check('7 popup_spy, a monitor, a wait script, a watcher and a poller are on the "also" line with who started them and for how long',
      all(any(w in x and x.startswith('watching in the background: ') for x in v['also']) for w in ('popup_spy.py', 'Disk-Monitor.ps1', 'wait_for_build.py', 'folder_watcher.py', 'poll-status.py', 'gpu_watch.py'))
      and any('popup_spy.py (started by a Claude chat, 40 min)' in x for x in v['also']), v['also'])
check('7 ... and not among the jobs; real work (and names that only look alike: tailor.py, display_fix.py) still is', labs == ['video checker: kzm6', 'Claude chat script: tailor.py', 'Claude chat script: display_fix.py'], labs)
reg = [{'id': 'r1', 'name': 'gpu watch run', 'kind': 'test', 'pc': PC, 'by': 'a chat', 'pid': ME, 'started': NOW - 500, 'heartbeat': NOW}]
v2 = A.view(procs, reg, now=NOW)
check('7 registered work is always a job, whatever its script is called', any(j['label'] == 'gpu watch run' and j['source'] == 'registry' for j in v2['jobs']) and not any('gpu_watch' in x for x in v2['also']), v2)

# ---------------------------------------------------------------- 8. the small ones
check('8 numbers: text, NaN, Infinity and True are no numbers', [A._f(x, None) for x in ('abc', float('nan'), float('inf'), float('-inf'), True, None, '7.5', 3)] == [None, None, None, None, None, None, 7.5, 3.0])
dq = D('cmd.exe', r'cmd.exe /d /s /c ""chcp.com" 65001 > nul & "C:\tools\thing.exe" --x"')
vq = A.view([P(4, 0, 'System', age=9e5), P(300, 4, 'claude.exe', '', 9000), P(340, 300, 'cmd.exe', r'cmd.exe /d /s /c ""chcp.com" 65001 > nul & "C:\tools\thing.exe" --x"', 600)], [], now=NOW)
check('8 no stray quote in the "also" line (chcp.com")', dq['detail'] == 'chcp.com' and '"' not in ''.join(vq['also']) and any('chcp.com' in x for x in vq['also']), (dq, vq['also']))
comfy = [P(4, 0, 'System', age=9e5), P(200, 4, 'explorer.exe', age=9e5), P(700, 200, 'pythonw.exe', r'pythonw.exe D:\Neuron\neuron.py', 9000),
         P(710, 700, 'python.exe', 'python main.py --listen 127.0.0.1 --port 8188', 5000), P(711, 710, 'python.exe', 'python main.py --listen 127.0.0.1 --port 8188', 5000),
         P(720, 700, 'python.exe', 'python main.py --port 9000', 5000)]
vc = A.view(comfy, [], own_pids=[700], own_name='Neuron', now=NOW, named={710: 'ComfyUI'})
check('8 the ComfyUI a Neuron started as plain "python main.py" is always-on (and its second python), not a job',
      'ComfyUI x2' in vc['services'] and [j['pid'] for j in vc['jobs']] == [720] and vc['jobs'][0]['by'] == 'Neuron', vc)
ce = [P(4, 0, 'System', age=9e5), P(730, 4, 'python.exe', 'python main.py --port 8188', 5000, exe=r'D:\AI\ComfyUI\python_embeded\python.exe'), P(731, 4, 'python.exe', 'python main.py', 5000, exe=r'C:\Python312\python.exe')]
ve = A.view(ce, [], now=NOW)
check('8 ... on the hub it is known by where its Python is (the exe path the scan now reads)', ve['services'] == ['ComfyUI'] and [j['pid'] for j in ve['jobs']] == [731], ve)
nsrc = src
check('8 Neuron hands its own ComfyUI processes to the view, sends the elapsed seconds of each job, and clears the list when the check fails',
      "named[pr.pid] = 'ComfyUI'" in nsrc and 'named=named' in nsrc and "secs=max(0, int(time.time() - j['since']))" in nsrc and 'WORK.update(jobs=[], also=[], services=[], folded=set()' in nsrc)
bat = os.path.join(ROOT, 'Tools', 'What-Is-Running.bat'); bt = open(bat, 'rb').read()
check('8 What-Is-Running.bat does not count on a bare "python" (it looks for the Python Neuron ships first); CRLF line ends',
      not re.search(rb'(?mi)^\s*python(\.exe)?\s', bt) and b'Neuron\\Neuron\\python' in bt and b'\r\n' in bt and b'\n' not in bt.replace(b'\r\n', b''))
if A.WIN:
    sysdir = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32'); cmd = os.path.join(sysdir, 'cmd.exe')
    hasb = any(os.path.isfile(c) for c in cands[:2])
    r = subprocess.run([cmd, '/d', '/c', bat], capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL, creationflags=NOWIN, env=dict(os.environ, PATH=sysdir))
    if hasb: check('8 What-Is-Running.bat with no Python on the PATH: runs with the bundled one', r.returncode == 0 and 'Always-on programs' in r.stdout, (r.returncode, r.stdout[-300:]))
    else: check('8 What-Is-Running.bat with no Python anywhere: says so in plain words instead of "python is not recognized"', r.returncode == 1 and 'No Python found' in r.stdout and 'not recognized' not in (r.stdout + r.stderr), (r.returncode, r.stdout[-300:], r.stderr[-200:]))
    r = subprocess.run([cmd, '/d', '/c', bat], capture_output=True, text=True, timeout=180, stdin=subprocess.DEVNULL, creationflags=NOWIN,
                       env=dict(os.environ, PATH=os.path.dirname(sys.executable) + os.pathsep + sysdir + os.pathsep + os.path.join(sysdir, 'WindowsPowerShell', 'v1.0')))
    check('8 What-Is-Running.bat with a Python on the PATH: prints the scan', r.returncode == 0 and 'Jobs:' in r.stdout and 'Always-on programs' in r.stdout, (r.returncode, r.stdout[-300:], r.stderr[-300:]))

# ---------------------------------------------------------------- the shipped copy
a, b = open(os.path.join(ROOT, 'Tools', 'activity.py'), 'rb').read(), open(os.path.join(ROOT, 'Neuron', 'Neuron', 'activity.py'), 'rb').read()
check('Neuron\\Neuron\\activity.py is still the same file as Tools\\activity.py', a == b)
# Dec 8, after go-live: two always-on programs held the update gate as "hub work"
_d = A.describe('powershell.exe', r'powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:\LocalAI\Tools\Sync-Assets.ps1 -Watch')
check('9 the asset sync watcher (Sync-Assets.ps1 -Watch) is always-on, not work', _d['role'] == 'service' and _d['label'] == 'the asset sync', _d)
_d = A.describe('powershell.exe', r'powershell.exe -NoProfile -File C:\LocalAI\Tools\Sync-Assets.ps1')
check('9 a one-off Sync-Assets.ps1 run is still a job', _d['role'] == 'job', _d)
_d = A.describe('python.exe', r'"C:\Program Files\Python311\python.exe" C:\x\scratchpad\tripo_srv.py 8780')
check('9 a chat\'s little server (tripo_srv.py) is always-on, not work', _d['role'] == 'service', _d)
_d = A.describe('python.exe', r'python.exe C:\t\tool.py --watchdog-token s3cr3t D:\clips')
check('9 switch names in the match never bring their values into the row', 's3cr3t' not in json.dumps(_d), _d)

check('nothing was written outside the test folders', not os.path.exists(os.environ['LB_ACTIVITY_DIR']))

print('\n%d passed, %d failed%s' % (len(OK), len(BAD), ', %d skipped' % len(SKIP) if SKIP else ''))
if BAD: print('FAILED: ' + '; '.join(BAD))
sys.exit(1 if BAD else 0)

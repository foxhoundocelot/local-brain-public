# t_queue_cancel.py - Nov 27, code chat. Tests Panel/parts/89zq_queue_cancel.py (Cancel / Resume / Remove / Cancel all / Clear
# on the asset queue) without the live queue: a throw-away Queue folder, stubbed queue_jobs / plog / Neurons.
#   --dell: also runs the real stop script on this PC against two dummy python processes (qctest_dummy and
#   qctest_dummy_tall): the first must be stopped, the second must live. Reads ComfyUI's /queue on 8188 (changes nothing
#   there: no job is named qctest_dummy).
import os, re, subprocess, sys, tempfile, threading, time
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
PART = os.path.join(ROOT, 'Panel', 'plugins', '3d-asset-pipeline', 'parts', '89zq_queue_cancel.py')
ok = bad = 0
def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1; print('  ok   ' + name)
    else: bad += 1; print('  FAIL ' + name + ('  (' + str(extra) + ')' if extra else ''))

Q = tempfile.mkdtemp(prefix='qc_')
os.makedirs(os.path.join(Q, 'State')); os.makedirs(os.path.join(Q, 'Inbox'))
jobs_txt = 'set = Test\nprop_bush | 1 | a bush | front | 32\nprop_bush_tall | 2 | a tall bush | front | 32\n# old | 1 | x\nrock_done | 1 | a rock | front | 32\nprop_lamp | 3 | lamp | front | 32\n'
open(os.path.join(Q, 'Jobs.txt'), 'w', newline='').write(jobs_txt.replace('\n', '\r\n'))
os.makedirs(os.path.join(Q, 'State', 'rock_done')); open(os.path.join(Q, 'State', 'rock_done', 'build.done'), 'w').close()
os.makedirs(os.path.join(Q, 'State', 'prop_bush')); open(os.path.join(Q, 'State', 'prop_bush', 'picjob.json'), 'w').write('{}')
open(os.path.join(Q, 'Inbox', 'panel-x.txt'), 'w').write('prop_new | 1 | new | front | 32\n')

def fake_jobs():
    out = []
    for ln in open(os.path.join(Q, 'Jobs.txt'), encoding='utf-8').read().splitlines():
        s = ln.strip()
        if not s or s.startswith('#') or '|' not in s: continue
        n = s.split('|')[0].strip()
        out.append({'name': n, 'stage': 'done' if os.path.isfile(os.path.join(Q, 'State', n, 'build.done')) else 'waiting', 'failed': False})
    return out

LOG, STOPS = [], []
G = {'__name__': 'qc', 're': re, 'os': os, 'time': time, 'threading': threading, 'subprocess': subprocess, 'J': os.path.join, 'QUEUE': Q, 'DEMO': False,
     'queue_jobs': fake_jobs, 'plog': LOG.append, 'NODES': {}, 'node_online': lambda l: True, 'node_is_phone': lambda n: False,
     'node_label': lambda n: n, 'node_run': lambda *a: {'ok': True, 'out': ''}, 'ext_route': lambda *a, **k: None,
     'owner_name': lambda: 'the owner'}       # 00_core (repo split, Nov 30: no owner name in the code)
exec(compile(open(PART, encoding='utf-8').read(), PART, 'exec'), G)
G['qc_stop_everywhere'] = lambda names: (STOPS.append(sorted(names)) or [])        # the stop itself is tested with --dell

print('== name matching')
rx = re.compile(G['qc_regex'](['prop_bush'], {'prop_bush', 'prop_bush_tall', 'prop_lamp'}), re.I)
for s, want in (('"filename_prefix": "queue/prop_bush_rcut"', True), (r'blender.exe -- C:\LocalAI\Queue\State\prop_bush\raw.glb', True),
                (r'Assets\Test\prop_bush\prop_bush_game.glb', True), ('prop_bush__front', True), ('prop_bush.png', True),
                ('queue/prop_bush_tall_rcut', False), (r'State\prop_bush_tall\raw.glb', False), ('xprop_bush', False), ('my_prop_bush', False),
                ('prop_bushy', False), ('prop_bush2', False)):
    check('%-55s -> %s' % (s, want), bool(rx.search(s)) == want)
rx2 = re.compile(G['qc_regex'](['prop_bush_tall'], {'prop_bush', 'prop_bush_tall'}), re.I)
check('the longer name still matches itself', bool(rx2.search('queue/prop_bush_tall_rcut')) and not rx2.search('queue/prop_bush_rcut'))
check('Jobs.txt + State names are read', {'prop_bush', 'prop_bush_tall', 'old', 'rock_done', 'prop_lamp'} <= G['_qc_all_names']())

act = G['queue_cancel_action']
def wait_bg():
    for _ in range(50):
        if not G['QC']['busy']: return
        time.sleep(0.05)
print('== cancel / resume / remove')
r = act({'action': 'cancel', 'name': 'prop_bush'}); wait_bg()
d = os.path.join(Q, 'State', 'prop_bush')
check('cancel writes fails.txt 2', open(os.path.join(d, 'fails.txt')).read().split()[0] == '2')
check('cancel writes cancelled.txt + mv.fails', os.path.isfile(os.path.join(d, 'cancelled.txt')) and open(os.path.join(d, 'mv.fails')).read() == '2')
check('cancel deletes the untaken offer picjob.json', not os.path.isfile(os.path.join(d, 'picjob.json')))
check('cancel stops only prop_bush', STOPS[-1:] == [['prop_bush']], STOPS)
check('cancel keeps the Jobs.txt line', 'prop_bush | 1' in open(os.path.join(Q, 'Jobs.txt')).read() and '# removed' not in open(os.path.join(Q, 'Jobs.txt')).read())
G['_queue_jobs_before_qc'] = fake_jobs
j = {x['name']: x for x in G['queue_jobs']()}
check('the list shows it as cancelled', j['prop_bush'].get('cancelled') and j['prop_bush']['failed'] and not j['prop_bush_tall'].get('cancelled'))
act({'action': 'resume', 'name': 'prop_bush'})
check('resume removes the three files', not any(os.path.isfile(os.path.join(d, x)) for x in ('fails.txt', 'cancelled.txt', 'mv.fails')))
try: act({'action': 'resume', 'name': 'prop_bush'}); check('resume of a not-cancelled job refused', False)
except RuntimeError: check('resume of a not-cancelled job refused', True)
try: act({'action': 'cancel', 'name': 'rock_done'}); check('a finished asset cannot be cancelled', False)
except RuntimeError: check('a finished asset cannot be cancelled', True)
try: act({'action': 'cancel', 'name': 'nothing_here'}); check('unknown name refused', False)
except RuntimeError: check('unknown name refused', True)
act({'action': 'remove', 'name': 'prop_lamp'}); wait_bg()
t = open(os.path.join(Q, 'Jobs.txt'), newline='').read()
check('remove comments its line out', re.search(r'(?m)^# removed .*: prop_lamp \| 3', t) is not None and 'prop_bush | 1' in t, t)
check('Jobs.txt keeps CRLF', '\r\n' in t and '\n' not in t.replace('\r\n', ''))
print('== cancel all / clear')
act({'action': 'cancel', 'name': 'prop_bush'}); wait_bg(); STOPS.clear()
r = act({'action': 'cancel_all'}); wait_bg()
check('cancel all skips the already cancelled one', STOPS == [['prop_bush_tall']], STOPS)
check('cancel all leaves the finished asset alone', not os.path.isfile(os.path.join(Q, 'State', 'rock_done', 'fails.txt')))
STOPS.clear(); r = act({'action': 'clear'}); wait_bg()
t = open(os.path.join(Q, 'Jobs.txt')).read()
check('clear takes every unfinished line out', '\nprop_bush |' not in t and '\nprop_bush_tall |' not in t and 'rock_done | 1' in t and t.count('# removed') == 3, t)
check('clear moves Inbox files to Inbox\\cleared', os.listdir(os.path.join(Q, 'Inbox', 'cleared')) == ['panel-x.txt'])
check('clear stops both unfinished jobs', STOPS == [['prop_bush', 'prop_bush_tall']], STOPS)
check('every action logged', len(LOG) >= 6, LOG)
r = act({'action': 'clear'}); check('clear on an empty queue says so', 'Nothing to stop' in r['message'], r)

if '--dell' in sys.argv:
    print('== the real stop script on this PC (two dummy processes)')
    py = sys.executable
    a = subprocess.Popen([py, '-c', 'import time; time.sleep(120)', r'C:\nowhere\Queue\State\qctest_dummy\raw.glb'])
    b = subprocess.Popen([py, '-c', 'import time; time.sleep(120)', r'C:\nowhere\Queue\State\qctest_dummy_tall\raw.glb'])
    time.sleep(1.5)
    ps = G['qc_stop_ps'](G['qc_regex'](['qctest_dummy'], {'qctest_dummy', 'qctest_dummy_tall'}))
    out = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', ps], capture_output=True, text=True, timeout=120)
    print('     ' + (out.stdout.strip() or out.stderr.strip()).replace('\n', '\n     '))
    time.sleep(1)
    check('qctest_dummy stopped', a.poll() is not None)
    check('qctest_dummy_tall still running', b.poll() is None)
    check('the script ran without errors', not out.stderr.strip(), out.stderr[:400])
    for p in (a, b):
        try: p.kill()
        except Exception: pass
print('\n%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)

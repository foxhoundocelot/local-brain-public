# t_swap.py - the big brain's P40 hand-off (bigbrain.py swap / p40_ready / queue_idle, skills_mcp hand_off_p40 / while_away).
# Fake GPU, fake queue, fake ComfyUI: nothing is stopped or started.
import json, os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'BigBrain'))
import bigbrain as b, skills_mcp as s
ok = bad = 0
def check(name, cond, info=''):
    global ok, bad
    if cond: ok += 1; print('ok  ', name)
    else: bad += 1; print('FAIL', name, info)
def raises(f, *a):
    try: f(*a)
    except Exception as e: return e
tmp = tempfile.mkdtemp(); os.makedirs(os.path.join(tmp, 'Queue', 'Inbox')); os.makedirs(os.path.join(tmp, 'Claude-Tasks', 'out'))
b.ROOT = tmp; b.RUN = os.path.join(tmp, 'BigBrain'); b.AWAY = os.path.join(b.RUN, 'away.json'); b.QUEUE_LOG = os.path.join(tmp, 'Queue', 'Queue-Log.txt')
b.time.sleep = lambda x: None
print('== the P40 must be empty before loading')
mem = [22000, 22000, 600]; freed = []
b.p40_used_mb = lambda: mem.pop(0) if len(mem) > 1 else mem[0]
b.comfy_busy = lambda: False
import urllib.request as ur
real = ur.urlopen
class R:
    def read(self): return b'{}'
ur.urlopen = lambda req, timeout=10: freed.append(getattr(req, 'full_url', req)) or R()
okk, why = b.p40_ready(wait=60)
check('ComfyUI asked to unload, then ready', okk and any('/free' in str(x) for x in freed), (okk, why, freed))
b.p40_used_mb = lambda: 20000
okk, why = b.p40_ready(wait=0)
check('still full: refuses with the MB', not okk and '20000 MB' in why, why)
b.p40_used_mb = lambda: -1
check('no nvidia-smi: refuses', not b.p40_ready(wait=0)[0])
ur.urlopen = real
print('== when is the P40 work done')
t0 = time.time() - 200
open(b.QUEUE_LOG, 'w').write('11-29 20:00:00  Building prop_lamp: 3D shape\n'); os.utime(b.QUEUE_LOG, (t0, t0))
check('busy log line = not idle', not b.queue_idle(t0))
open(b.QUEUE_LOG, 'w').write('11-29 20:00:00  === Finished: 1 of 1 assets built ===\n11-29 20:00:01  Waiting for new jobs...\n'); os.utime(b.QUEUE_LOG, (t0, t0))
check('waiting line, quiet = idle', b.queue_idle(t0))
check('too soon after the hand-off = not idle', not b.queue_idle(time.time()))
open(os.path.join(tmp, 'Queue', 'Inbox', 'job.txt'), 'w').write('x')
check('a job file waiting = not idle', not b.queue_idle(t0))
os.remove(os.path.join(tmp, 'Queue', 'Inbox', 'job.txt'))
b.comfy_busy = lambda: True
check('ComfyUI busy = not idle', not b.queue_idle(t0)); b.comfy_busy = lambda: False
check('task: waits for the result file', not b.done_waiting('task:bb-1', t0))
open(os.path.join(tmp, 'Claude-Tasks', 'out', 'bb-1.json'), 'w').write('{}')
check('task: done when it is there', b.done_waiting('task:bb-1', t0))
check('minutes: counts', b.done_waiting('minutes:3', t0) and not b.done_waiting('minutes:5', t0))
print('== a swap round trip')
calls = []
b.stop = lambda note=True, everything=False: calls.append('stop')
b.start = lambda: calls.append('start') or 0
b.done_waiting = lambda w, since: True
open(b.QUEUE_LOG, 'w').write(time.strftime('%m-%d %H:%M:%S') + '  Building prop_lamp\n' + time.strftime('%m-%d %H:%M:%S') + '  Waiting for new jobs...\n')
rc = b.swap('3D shapes for prop_lamp', 'queue', 1)
a = json.load(open(b.AWAY))
check('stop, then start', rc == 0 and calls == ['stop', 'start'], calls)
check('note says back, with the queue lines', a['state'] == 'back' and any('prop_lamp' in l for l in a['result']) and a['why'] == '3D shapes for prop_lamp', a)
print('== the tools')
s.AWAY_FILE = b.AWAY
check('while_away reports it', 'prop_lamp' in s.t_while_away({}) and 'back' in s.t_while_away({}))
check('hand-off needs a reason', raises(s.t_hand_off_p40, {'why': 'x'}) is not None)
check('bad wait_for refused', raises(s.t_hand_off_p40, {'why': 'shapes for a lamp', 'wait_for': 'forever'}) is not None)
check('minutes out of range refused', raises(s.t_hand_off_p40, {'why': 'shapes for a lamp', 'wait_for': 'minutes:999'}) is not None)
json.dump({'state': 'away'}, open(b.AWAY, 'w'))
check('only one hand-off at a time', 'already' in str(raises(s.t_hand_off_p40, {'why': 'shapes for a lamp'})))
started = []
s.subprocess.Popen = lambda cmd, **k: started.append(cmd)
s.big_up = lambda: True
json.dump({'state': 'on'}, open(b.AWAY, 'w'))
r = s.t_hand_off_p40({'why': 'shapes for a lamp', 'wait_for': 'task:bb-20261129-1', 'max_hours': 9})
check('starts bigbrain.py swap with the reason, wait and a 6 h cap', started and started[0][2:] == ['swap', '--why', 'shapes for a lamp', '--wait', 'task:bb-20261129-1', '--max', '6.0'], started)
check('tells the model to stop and tell the owner', 'call no more tools' in r and s.OWNER in r)
print('== two brains')
s.big_up = lambda: False
json.dump({'state': 'on'}, open(b.AWAY, 'w'))
check('small brain: no hand-off, just queue', 'No hand-off needed' in s.t_hand_off_p40({'why': 'shapes for a lamp'}))
started.clear()
r = s.t_switch_brain({'to': 'big'})
check('switch to big starts the 120B', started and started[-1][2:] == ['start'] and 'carry on' in r, (started, r))
check('switch to small when it is not running', 'already goes to Minerva' in s.t_switch_brain({'to': 'small'}))
s.big_up = lambda: True; started.clear()
r = s.t_switch_brain({'to': 'small'})
check('switch to small unloads it after its answer', started and started[-1][2:] == ['stop-later'] and 'no more tools' in r, (started, r))
check('switch to big when it runs', 'already running' in s.t_switch_brain({'to': 'big'}))
check('bad target refused', raises(s.t_switch_brain, {'to': 'huge'}) is not None)
check('small prompt says when to switch up', 'switch_brain to=big' in s.system_prompt('small') and 'M40' in s.system_prompt('small'))
check('big prompt offers to switch down', 'switch_brain to=small' in s.system_prompt('big') and 'gpt-oss-120b' in s.system_prompt('big'))
print('\n%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)

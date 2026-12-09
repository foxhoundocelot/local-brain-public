# audit A9: quick read-only runner tools answer while a long job holds the hub lane, and long hub jobs still run one at a time.
# Runs the real runner loop (panel parts in demo mode, temp LOCALAI_ROOT) with a fake 8 s hub tool. No GPU, no Neuron, no live folders.
# Usage: python Tools\tests\a9-runner\t_a9_runner.py
import os, sys, json, time, threading
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
import lbtest
lbtest.PANEL = os.path.join(HERE, '..', '..', '..', 'Panel')
ns = lbtest.load()
fails = []
def check(ok, what):
    print('PASS' if ok else 'FAIL', what)
    if not ok: fails.append(what)

# 1) lanes: the new reads are free, their write forms stay in the hub lane
lane, hub = ns['runner_lane'], ns['runner_hub_lane']()
for req in ({'tool': 'cards_made'}, {'tool': 'pc_status'}, {'tool': 'callosum'}, {'tool': 'handoffs'}, {'tool': 'cards'},
            {'tool': 'triposg'}, {'tool': 'shape3d'}, {'tool': 'pchelp'}, {'tool': 'glia', 'action': 'state'}, {'tool': 'node_status'}):
    check(lane(req) == 'free', 'A9 lane: %s is free' % json.dumps(req))
for req in ({'tool': 'cards', 'pc': 'Z440', 'job': 'x'}, {'tool': 'triposg', 'action': 'auto'}, {'tool': 'shape3d', 'action': 'redo'},
            {'tool': 'pchelp', 'action': 'selfcheck'}, {'tool': 'blender'}, {'tool': 'backup'}, {'tool': 'selftest'}):
    check(lane(req) == hub, 'A9 lane: %s stays in the hub lane' % json.dumps(req))

# 2) the real loop: two long hub jobs and quick checks
LOG = []; LK = threading.Lock()
def fake_long(req):
    with LK: LOG.append(('start', req.get('n'), time.time()))
    time.sleep(8)
    with LK: LOG.append(('end', req.get('n'), time.time()))
    return {'ok': True}
ns['ext_runner_tool']('a9_fake_long', fake_long)
tin, tout = ns['TASK_IN'], ns['TASK_OUT']
os.makedirs(tin, exist_ok=True); os.makedirs(tout, exist_ok=True)
reqs = [('a9_long1', {'tool': 'a9_fake_long', 'n': 1}), ('a9_long2', {'tool': 'a9_fake_long', 'n': 2}),
        ('a9_q_node_status', {'tool': 'node_status'}), ('a9_q_runner_status', {'tool': 'runner_status'}),
        ('a9_q_callosum', {'tool': 'callosum'}), ('a9_q_glia', {'tool': 'glia', 'action': 'state'})]
old = time.time() - 60
for i, (tag, req) in enumerate(reqs):
    p = os.path.join(tin, tag + '.json')
    with open(p, 'w', encoding='utf-8') as fh: json.dump(req, fh)
    os.utime(p, (old + i, old + i))                     # long1 oldest, so it is taken first
threading.Thread(target=ns['runner_loop'], daemon=True).start()

def started(n):
    with LK: return next((t for k, m, t in LOG if k == 'start' and m == n), None)
def ended(n):
    with LK: return next((t for k, m, t in LOG if k == 'end' and m == n), None)
t0 = time.time()
while started(1) is None and time.time() - t0 < 30: time.sleep(0.1)
check(started(1) is not None, 'A9 loop: the long job started')
quick = [t for t, _ in reqs if t.startswith('a9_q_')]
seen = {}
while time.time() - t0 < 40 and len(seen) < len(quick):
    for t in quick:
        if t not in seen and os.path.isfile(os.path.join(tout, t + '.json')): seen[t] = (time.time(), ended(1))
    time.sleep(0.1)
for t in quick:
    if t not in seen: check(False, 'A9 loop: %s answered' % t); continue
    at, e1 = seen[t]
    ans = json.load(open(os.path.join(tout, t + '.json'), encoding='utf-8'))
    check(e1 is None, 'A9 loop: %s answered %.1f s after the long job started, while it still ran (lane %s, ok=%s)' % (t, at - started(1), ans.get('lane'), ans.get('ok')))
while ended(2) is None and time.time() - t0 < 60: time.sleep(0.2)
check(ended(1) is not None and started(2) is not None and started(2) >= ended(1),
      'A9 loop: the second long job waited for the first (one at a time in the hub lane)')
for tag in ('a9_long1', 'a9_long2'):
    check(os.path.isfile(os.path.join(tout, tag + '.json')), 'A9 loop: %s answer written' % tag)
print('ALL PASS' if not fails else '%d FAILED' % len(fails))
sys.exit(1 if fails else 0)

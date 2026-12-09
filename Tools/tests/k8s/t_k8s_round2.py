# k8s ideas round 2 (Dec 8): auto-restart services (site.json heartbeat.restart), any PC that fits ("node": "any" + "needs"),
# move if dead ("rerun_ok" + "any": once to another PC), PC warnings (site.json cluster.warnings + "ok_with").
# Real panel functions in a temp folder (lbtest), fake Neurons, no network, no real services.
# Run: python Tools\tests\k8s\t_k8s_round2.py
import os, sys, time, json, threading
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))

ns = load(); root = ns['_ROOT']
ns['DEMO'] = False
J, SITE, CFG, HB, K8 = ns['J'], ns['SITE'], ns['CFG'], ns['HB'], ns['K8']

print('== 5. auto-restart')
calls = []
ns['_hb_svc_stop'] = lambda n: (calls.append(('stop', n)), 'stopped')[1]
ns['_hb_svc_start'] = lambda n: (calls.append(('start', n)), 'started')[1]
ns['svc_running'] = lambda n: True
ns['time'].sleep = (lambda real: (lambda s: real(0) if s >= 1 else real(s)))(time.sleep)
ns['SERVICES'].setdefault('gpuwatch', {'title': 'GPU-Watch log'})
ns['SERVICES'].setdefault('assetsync', {'title': 'Asset sync'})
quiet = {'gpuwatch': {'status': 'quiet', 'note': 'Quiet: no sign of life for 8 min', 'said': 'logging'},
         'assetsync': {'status': 'quiet', 'note': 'Quiet', 'said': ''}}
t0 = 1000.0
ns['k8_restart_tick'](quiet, t0)
ok('not listed in site.json: never restarted (default off)', not calls and not K8['ar'])
SITE['heartbeat'] = {'restart': {'gpuwatch': {'tries': 2, 'wait_s': [30, 120]}}}
ns['k8_restart_tick'](quiet, t0)
ok('listed: waits wait_s[0] before the first try', not calls and K8['ar']['gpuwatch']['tries'] == 0)
ns['k8_restart_tick'](quiet, t0 + 31)
ok('first try: stop + start through the panel (not the Services page path)', calls == [('stop', 'gpuwatch'), ('start', 'gpuwatch')], calls)
ok('not marked off on purpose by the restart', 'gpuwatch' not in (CFG.get('heartbeat_off') or []))
ok('assetsync (not listed) untouched', 'assetsync' not in K8['ar'])
calls.clear(); ns['k8_restart_tick'](quiet, t0 + 60)
ok('waits wait_s[1] before the next try', not calls)
HB['alerts'] = []
ns['k8_restart_tick'](quiet, t0 + 31 + 121)
ok('second try', calls == [('stop', 'gpuwatch'), ('start', 'gpuwatch')], calls)
calls.clear(); ns['k8_restart_tick'](quiet, t0 + 31 + 121 + 121)
al = [a['text'] for a in HB['alerts']]
ok('after the last try: one alert, stopped trying', not calls and len(al) == 1 and 'did not come back after 2 automatic restarts' in al[0], al)
ns['k8_restart_tick'](quiet, t0 + 5000)
ok('no more tries or alerts while it stays quiet', not calls and len(HB['alerts']) == 1)
ns['k8_restart_tick']({'gpuwatch': {'status': 'ok'}}, t0 + 6000)
ok('back: the count is cleared and it says so', 'gpuwatch' not in K8['ar'] and 'Service back after 2 automatic restarts' in HB['alerts'][-1]['text'], HB['alerts'][-1])
inc = []
ns['incident_report'] = lambda **k: inc.append(k)
ns['k8_restart_tick'](quiet, 10000); ns['k8_restart_tick'](quiet, 10031); ns['k8_restart_tick'](quiet, 10152); ns['k8_restart_tick'](quiet, 10273)
ok('gave up: an incident goes to the journal when it is there', inc and inc[0]['where'] == 'service:gpuwatch', inc)
del ns['incident_report']
K8['ar'].clear(); calls.clear()
CFG['heartbeat_off'] = ['gpuwatch']
ns['k8_restart_tick'](quiet, 20000); ns['k8_restart_tick'](quiet, 20100)
ok('switched off on purpose: never restarted', not calls and 'switched off' in K8['ar']['gpuwatch']['last'], K8['ar'].get('gpuwatch'))
CFG['heartbeat_off'] = []; K8['ar'].clear()
ns['k8_restart_tick']({'gpuwatch': dict(quiet['gpuwatch'], said='paused by owner')}, 30000); ns['k8_restart_tick']({'gpuwatch': dict(quiet['gpuwatch'], said='paused by owner')}, 30100)
ok('heartbeat says paused: not restarted', not calls)
K8['ar'].clear()
SITE['heartbeat'] = {'restart': {'queue': {'tries': 1, 'wait_s': [5]}}}
ns['SERVICES'].setdefault('queue', {'title': 'Asset queue'})
os.makedirs(J(root, 'Queue'), exist_ok=True); open(J(root, 'Queue', 'PAUSED'), 'w').close()
ns['k8_restart_tick']({'queue': {'status': 'quiet', 'note': 'q'}}, 40000); ns['k8_restart_tick']({'queue': {'status': 'quiet', 'note': 'q'}}, 40010)
ok('queue paused (Queue\\PAUSED): not restarted', not calls)
os.remove(J(root, 'Queue', 'PAUSED')); K8['ar'].clear()
SITE['heartbeat'] = {'restart': {'panel': {'tries': 3}, 'nosuch': {'tries': 2, 'wait_s': [5]}, 'bad': 'x'}}
ok('the panel itself and junk rules are ignored', list(ns['k8_restart_cfg']()) == ['nosuch'])
ns['k8_restart_tick']({'nosuch': {'status': 'quiet'}}, 50000); ns['k8_restart_tick']({'nosuch': {'status': 'quiet'}}, 50010)
ok('unknown service: not started', not calls)
SITE['heartbeat'] = {'restart': {'gpuwatch': {'tries': 1, 'wait_s': [5]}}}
K8['ar'].clear()
ok('hb_state shows the rules', 'gpuwatch' in ns['hb_state']()['restart']['rules'])

print('== 6. any PC that fits')
NODES, GL = ns['NODES'], ns['GL']
ns['_NODE_SAVED']['d'] = {'n-a': {'approved': True}, 'n-b': {'approved': True}, 'n-c': {'approved': True}, 'n-x': {}}
def beat(name, temp=50, online=True):
    return {'t': time.time() if online else 0, 'beat': {'name': name, 'id': name, 'hw': {'cpu_temp': temp, 'gpus': []}, 'neuron': '2.20'}}
NODES.update({'n-a': beat('PC-A', 70), 'n-b': beat('PC-B', 40), 'n-c': beat('PC-C', 30, online=False), 'n-x': beat('PC-X', 20)})
cap = lambda **k: dict({'state': 'ok', 'cores': 8, 'threads': 16, 'ram_gb': 32, 'free_gb': 200, 'unity': ['6000.6.7f1'], 'ffmpeg': 'x', 'share': True}, **k)
GL['caps'].update({'PC-A': cap(), 'PC-B': cap(ram_gb=16, unity=[]), 'PC-C': cap(), 'PC-X': cap()})
pick = ns['k8_pick']
pc, why, skip = pick({'tool': 'node_run', 'node': 'any', 'script': 'x'})
ok('no needs: the coolest idle PC (PC-B 40 C over PC-A 70 C)', pc == 'PC-B', (pc, why, skip))
ok('not accepted / offline PCs are never picked', 'PC-X' not in str(skip) and any('PC-C: offline' in s for s in skip), skip)
pc, why, skip = pick({'tool': 'node_run', 'node': 'any', 'needs': {'unity': '6000.6.7f1', 'ram_gb': 24}, 'script': 'x'})
ok('needs Unity + 24 GB: PC-A', pc == 'PC-A' and 'fits (unity 6000.6.7f1, ram_gb 24)' in why, (pc, why))
ok('the others say why not', any('PC-B: has Unity none, needs 6000.6.7f1' in s for s in skip), skip)
pc, why, skip = pick({'tool': 'node_run', 'node': 'any', 'needs': {'unity': '6000.6'}, 'script': 'x'})
ok('a version prefix works (6000.6 -> 6000.6.7f1)', pc == 'PC-A', (pc, skip))
pc, _, skip = pick({'tool': 'node_run', 'node': 'any', 'needs': {'unity': '6000.9'}, 'script': 'x'})
ok('nobody has that Unity: no PC', pc is None and any('needs 6000.9' in s for s in skip), skip)
pc, _, skip = pick({'tool': 'node_run', 'node': 'any', 'needs': {'gpu_brand': 'x'}, 'script': 'x'})
ok('an unknown need is not guessed', pc is None and any('does not know the need "gpu_brand"' in s for s in skip), skip)
SITE.setdefault('cluster', {})['labels'] = {'PC-B': ['fast-gpu', 'Home-Only']}
pc, _, _ = pick({'tool': 'node_run', 'node': 'any', 'needs': {'label': 'home-only'}, 'script': 'x'})
ok('own labels from site.json (any case)', pc == 'PC-B', pc)
pc, _, _ = pick({'tool': 'node_run', 'node': 'any', 'needs': {'os': 'linux'}, 'script': 'x'})
ok('os label (Linux PCs join this way)', pc is None)
GL['caps']['PC-A']['os'] = 'linux'
pc, _, _ = pick({'tool': 'node_run', 'node': 'any', 'needs': {'os': 'linux'}, 'script': 'x'})
ok('a PC that says os linux is picked for it', pc == 'PC-A'); del GL['caps']['PC-A']['os']
ns['pcs_set']('PC-B', 'rest', 'driver update')
pc, _, skip = pick({'tool': 'node_run', 'node': 'any', 'script': 'x'})
ok('a resting PC is skipped', pc == 'PC-A' and any('PC-B: resting (driver update)' in s for s in skip), skip)
ns['pcs_set']('PC-B', 'work')
ns['runner_mark']('pc:PC-B', 'busy1', 'node_run')
pc, _, _ = pick({'tool': 'node_run', 'node': 'any', 'script': 'x'})
ok('a busy PC loses to an idle one even if hotter', pc == 'PC-A', pc)
ns['runner_unmark']('pc:PC-B', 'busy1', 'done')
ok('runner lane for an any job = the picked PC', ns['runner_lane']({'tool': 'node_run', 'node': 'any', 'script': 'x'}) == 'pc:PC-B')
ok('runner lane when nothing fits = waits', ns['runner_lane']({'tool': 'node_run', 'node': 'any', 'needs': {'unity': '1'}, 'script': 'x'}) == ns['K8_NOFIT'])
with ns['RUNNER_LOCK']: lane = ns['runner_admit']({'tool': 'node_run', 'node': 'any'}, ns['K8_NOFIT'], set(), set())
ok('nothing fits: never starts', lane is None)
ok('named-PC jobs unchanged', ns['runner_lane']({'tool': 'node_run', 'node': 'PC-A', 'script': 'x'}) == 'pc:PC-A')
w = ns['why_runner']('t', {'tool': 'node_run', 'node': 'any', 'needs': {'ram_gb': 64}, 'script': 'x'})
ok('why-waiting: "no PC fits it now: PC-A: has ram GB 32, needs 64; ..."', w.startswith('Waiting: no PC fits it now:') and 'needs 64' in w, w)

print('== 8. warnings')
SITE['cluster']['warnings'] = {'PC-B': 'hot', 'PC-A:1660': 'flaky-riser'}
pc, _, skip = pick({'tool': 'node_run', 'node': 'any', 'script': 'x'})
ok('a PC with a warning is skipped', pc == 'PC-A' and any('PC-B: has a warning: hot' in s for s in skip), skip)
pc, _, _ = pick({'tool': 'node_run', 'node': 'any', 'ok_with': ['hot'], 'script': 'x'})
ok('ok_with the warning: it can be picked', pc == 'PC-B', pc)
pc, _, skip = pick({'tool': 'node_run', 'node': 'any', 'ok_with': ['hot'], 'uses': ['1660'], 'script': 'x'})
ok('a card warning counts when the job names that card', pc == 'PC-B' and any('flaky-riser' in s for s in skip), skip)
ok('Glia skips a PC with a warning', ns['k8_warn_why']('PC-B', {'kind': 'render'}).startswith('has a warning: hot'))
ok('Glia: ok_with on the job', ns['k8_warn_why']('PC-B', {'ok_with': ['hot']}) == '')
v = ns['pcs_view']()
row = next(p for p in v['pcs'] if p['key'] == ns['pcs_key']('PC-B')) if any(p['key'] == ns['pcs_key']('PC-B') for p in v['pcs']) else None
SITE['cluster']['warnings'] = {}

print('== running an any job, and move if dead')
TI, TO = ns['TASK_IN'], ns['TASK_OUT']; RUN = ns['RUNNER_DIR_RUN']
for d in (TI, TO, RUN): os.makedirs(d, exist_ok=True)
seen = {}
def fake_node_run(who, script, timeout=120, wait=150):
    seen['who'] = who
    cid = ns['_cid']('r')
    t0 = time.time()
    while time.time() - t0 < 3:
        r = ns['NODE_RUN_RESULTS'].pop(cid, None)
        if r: return dict(r, cid=cid, node=who)
        if seen.get('finish'): return {'ok': True, 'output': 'built', 'cid': cid, 'node': who}
        time.sleep(0.05)
    return {'ok': False, 'pending': True, 'cid': cid, 'node': who}
ns['node_run'] = fake_node_run
CFG['k8_watch_s'] = 0.1
def go(tag, body, lane):
    f = J(RUN, tag + '.json'); json.dump(body, open(f, 'w')); ns['run_task'](f, lane); return json.load(open(J(TO, tag + '.json')))
seen['finish'] = True
a = go('any1', {'tool': 'node_run', 'node': 'any', 'needs': {'unity': True}, 'script': 'build'}, 'pc:PC-A')
ok('the job runs on the PC its lane picked', seen['who'] == 'PC-A' and a.get('ok'), a)
ok('the answer says which PC and why', a['picked']['pc'] == 'PC-A' and 'fits' in a['picked']['why'] and a['tries'] == ['finished on PC-A at %s' % time.strftime('%H:%M')], a.get('picked'))
seen['finish'] = False
def drop(): time.sleep(0.3); NODES['n-a']['t'] = 0
threading.Thread(target=drop).start()
a = go('any2', {'tool': 'node_run', 'node': 'any', 'rerun_ok': True, 'script': 'build'}, 'pc:PC-A')
NODES['n-a']['t'] = time.time()
again = J(TI, 'any2.json')
ok('PC went offline mid-job: the wait ends at once and it goes back in the line', os.path.isfile(again) and a.get('pending') and a.get('moving'), a)
q = json.load(open(again)) if os.path.isfile(again) else {}
ok('it goes back as "any", without the PC it failed on', q.get('node') == 'any' and q.get('_any_tries') == ['PC-A'] and not q.get('_any'), q)
ok('the answer says so in plain words', 'PC-A went offline at' in a.get('note', '') and 'another PC' in a.get('note', ''), a.get('note'))
pc, _, skip = pick(q)
ok('the next pick skips the PC it failed on', pc == 'PC-B' and any('PC-A: tried it already' in s for s in skip), (pc, skip))
os.replace(again, J(RUN, 'any2.json')); seen['finish'] = True
ns['run_task'](J(RUN, 'any2.json'), 'pc:PC-B'); a = json.load(open(J(TO, 'any2.json')))
ok('second try finishes; the answer shows both tries', a.get('ok') and len(a['tries']) == 2 and a['tries'][0].startswith('PC-A went offline at') and a['tries'][1].startswith('finished on PC-B'), a.get('tries'))
seen['finish'] = False
threading.Thread(target=drop).start()
a = go('any3', {'tool': 'node_run', 'node': 'any', 'rerun_ok': True, 'script': 'b', '_any_tries': ['PC-B'], '_any_log': ['PC-B went offline at 10:00']}, 'pc:PC-A')
NODES['n-a']['t'] = time.time()
ok('moved once already: it stops (once only)', not os.path.exists(J(TI, 'any3.json')) and 'already moved once' in a.get('note', ''), a.get('note'))
threading.Thread(target=drop).start()
a = go('any4', {'tool': 'node_run', 'node': 'any', 'script': 'b'}, 'pc:PC-A')
NODES['n-a']['t'] = time.time()
ok('no rerun_ok: not watched, not moved (as before)', not os.path.exists(J(TI, 'any4.json')) and a.get('pending') and not a.get('moving'), a)
threading.Thread(target=drop).start()
a = go('named1', {'tool': 'node_run', 'node': 'PC-A', 'rerun_ok': True, 'script': 'b'}, 'pc:PC-A')
NODES['n-a']['t'] = time.time()
ok('a named-PC job: unchanged (not moved, no picked)', 'picked' not in a and not os.path.exists(J(TI, 'named1.json')))
f = J(RUN, 'cut1.json'); json.dump({'tool': 'node_run', 'node': 'PC-A', 'rerun_ok': True, 'script': 'b', '_any': {'pc': 'PC-A'}}, open(f, 'w'))
ns['runner_recover']()
q = json.load(open(J(TI, 'cut1.json')))
ok('cut off by a crash mid-run: back in the line as "any" (not stuck on its old PC)', q.get('node') == 'any' and '_any' not in q and q.get('_reruns') == 1, q)
os.remove(J(TI, 'cut1.json'))

print('== tools')
r = ns['EXT']['runner']['pc_pick']({'needs': {'unity': True}})
ok('runner tool pc_pick: would pick, and why not the others', r['pc'] == 'PC-A' and 'Would pick PC-A' in r['text'] and 'PC-B' in r['text'], r['text'])
ok('pc_pick is a free-lane read', ns['runner_lane']({'tool': 'pc_pick'}) == 'free')
ok('MCP pc_pick', 'Would pick' in ns['EXT']['mcp']['pc_pick']['fn']({'needs': {}}))
v = ns['pcs_view']()
rb = [p for p in v['pcs'] if p['name'] == 'PC-B']
ok('Rest-a-PC card rows carry labels (automatic + own)', rb and 'fast-gpu' in rb[0]['labels'] and 'GB RAM 16' not in rb[0]['labels'] and any('16' in x for x in rb[0]['labels']), rb and rb[0].get('labels'))
w = ns['k8_fits'](ns['k8_labels']('PC-B'), {'ram_gb': 64})
ok('plain words: "has 16 GB RAM, needs 64 GB RAM"', w == 'has 16 GB RAM, needs 64 GB RAM', w)

print('\n%d of %d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)

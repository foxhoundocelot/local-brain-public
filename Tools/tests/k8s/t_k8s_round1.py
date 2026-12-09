# k8s ideas round 1 (Dec 8): crash-proof to-do list (94z gate-pending.json), safe-to-rerun flag (rerun_ok), Rest this PC
# (Callosum\pc-state.json, 94x_k8s_pcs.py, Tools\callosum.py rest/work/off/pcs) and the "why is it waiting" lines.
# Real panel functions in a temp folder (lbtest), no network, no real PCs.
# Run: python Tools\tests\k8s\t_k8s_round1.py
import os, sys, time, json, subprocess, shutil
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))

ns = load(); root = ns['_ROOT']
ns['DEMO'] = False
UG, J = ns['UG'], ns['J']
PF = ns['UG_PENDING_FILE']
CB_PY = os.path.join(HERE, '..', '..', 'callosum.py')

print('== 1. crash-proof to-do list')
ok('nothing waits: no file', not os.path.exists(PF))
ns['ug_blockers'] = lambda: ([], ['a test hold'])         # keep it waiting
msg = ns['ug_request']('merge', 'Merge test-br', 'test-br')
d = json.load(open(PF, encoding='utf-8'))
ok('queued merge is in the file at once', d['pending']['kind'] == 'merge' and d['pending']['branch'] == 'test-br' and d['pid'] == os.getpid(), d)
ok('file has a last-alive time', d.get('alive') and d.get('alive_at'))
r = ns['ug_api'](None, {'action': 'cancel'})
ok('cancel: the file goes at once', not os.path.exists(PF), r.get('message'))

def leave(pending=None, cutoff=None, alive=None):
    ns['_ug_write_atomic'](PF, {'pending': pending, 'cutoff': cutoff, 'alive': alive or time.time() - 300, 'pid': 999999})
    ns['_UG_SAVED']['text'] = None
leave({'kind': 'merge', 'what': 'Merge kc-fix', 'branch': 'kc-fix', 'since': time.time() - 400, 'at': '14:02'}, alive=time.mktime(time.strptime('2026-12-08 14:02', '%Y-%m-%d %H:%M')))
UG['pending'] = None
ns['ug_pending_restore']()
p = UG['pending'] or {}
ok('after a crash: the merge is queued again', p.get('kind') == 'merge' and p.get('branch') == 'kc-fix', p)
ok('it says "picked up again after a crash at 14:02"', 'picked up again after a crash at 14:02' in p.get('what', ''), p.get('what'))
ok('file rewritten by this copy', json.load(open(PF, encoding='utf-8'))['pid'] == os.getpid())
ok('page shows it', ns['ug_state']()['picked_up'].startswith('picked up again'))
UG['pending'] = None; ns['ug_pending_save'](None)

sys.argv.append('--handoff'); sys.argv.append('0123456789ab')
leave({'kind': 'merge', 'what': 'Merge a', 'branch': 'a', 'since': 1, 'at': '1'})
ns['ug_pending_restore']()
ok('after a handoff it says restart, not crash', 'after a restart at' in (UG['pending'] or {}).get('what', ''), UG['pending'])
del sys.argv[-2:]
UG['pending'] = None; ns['ug_pending_save'](None)

leave({'kind': 'merge', 'what': 'Merge evil', 'branch': '../x', 'since': 1, 'at': '1'})
ns['ug_pending_restore']()
ok('a bad branch name in the file is not queued', UG['pending'] is None)
for k in ('restart', 'disk', 'release', 'release-restart'):
    leave({'kind': k, 'what': 'thing ' + k, 'branch': '', 'since': 1, 'at': '1'})
    ns['ug_pending_restore']()
    ok('waiting %s is not queued again (the restart did it / the updater retries)' % k, UG['pending'] is None and not os.path.exists(PF))

leave({'kind': 'merge', 'what': 'Merge mid', 'branch': 'mid', 'since': 1, 'at': '1', 'phase': 'merging'})
ns['ug_pending_restore']()
s = ns['ug_state']()
ok('a merge cut off mid-way is NOT guessed at: nothing queued', UG['pending'] is None)
ok('red line "cut off, press Check"', s['cutoff'] and 'cut off' in s['error'] and 'Press Check' in s['error'], s['error'])
ok('the cut-off mark stays in the file (survives a second crash)', (json.load(open(PF, encoding='utf-8')).get('cutoff') or {}).get('branch') == 'mid')
ns['ug_pending_save'](None)
ok('saving "nothing waits" keeps the cut-off mark', os.path.exists(PF))
os.makedirs(J(root, '.git'), exist_ok=True); open(J(root, '.git', 'MERGE_HEAD'), 'w').close()
r = ns['ug_api'](None, {'action': 'check'})
ok('Check while git is half done: says so, keeps the mark', 'half done' in r['message'] and r['cutoff'], r['message'])
os.remove(J(root, '.git', 'MERGE_HEAD')); shutil.rmtree(J(root, '.git'))
r = ns['ug_api'](None, {'action': 'check'})
ok('Check with git clean: clears the red line and the file', not r['cutoff'] and not r['error'] and not os.path.exists(PF), (r['message'], r['cutoff'], r['error'], os.path.exists(PF)))

# the merge itself writes its mark before git runs
marks = []
real_save = ns['ug_pending_save']
ns['ug_merge'] = lambda br: (marks.append(json.load(open(PF, encoding='utf-8'))['pending']), True)[1]
ns['ug_handoff'] = lambda why: None
UG['state'] = 'idle'
ns['_ug_act_run']({'kind': 'merge', 'what': 'Merge m', 'branch': 'm', 'since': 1, 'at': '1'}, 'merge')
ok('the "merging" mark is in the file while git merges', marks and marks[0].get('phase') == 'merging', marks)
ok('after the merge the mark is gone', not os.path.exists(PF))
def boom(br): raise RuntimeError('conflict')
ns['ug_merge'] = boom
ns['_ug_act_run']({'kind': 'merge', 'what': 'Merge m', 'branch': 'm', 'since': 1, 'at': '1'}, 'merge')
ok('a refused merge leaves no mark either', not os.path.exists(PF) and 'conflict' in UG['error'])
UG['error'] = ''
UG['pending'] = {'kind': 'restart', 'what': 'Restart', 'branch': '', 'since': 1, 'at': '1'}; ns['ug_pending_save']()
ok('a waiting restart is saved', os.path.exists(PF))
ns['ug_acting_enter'] = lambda: 'x'; ns['ug_acting_exit'] = lambda how: None
UG['pending'] = None; ns['ug_act']({'kind': 'restart', 'what': 'Restart', 'branch': '', 'since': 1, 'at': '1'})
ok('when it goes in, the file goes (the new copy will not say it was waiting)', not os.path.exists(PF))

print('== 2. rerun_ok')
TI, TO = ns['TASK_IN'], ns['TASK_OUT']; RUN = ns['RUNNER_DIR_RUN']
os.makedirs(RUN, exist_ok=True); os.makedirs(TO, exist_ok=True)
def running(tag, req, age=600):
    f = J(RUN, tag + '.json'); json.dump(req, open(f, 'w')); t = time.time() - age; os.utime(f, (t, t)); return f, t
f, t0 = running('build1', {'tool': 'node_run', 'node': 'am5', 'script': 'x', 'rerun_ok': True})
running('plain1', {'tool': 'node_run', 'node': 'am5', 'script': 'x'})
running('str1', {'tool': 'node_run', 'node': 'am5', 'script': 'x', 'rerun_ok': 'yes'})
ns['runner_recover']()
back = J(TI, 'build1.json')
ok('rerun_ok job goes back in the queue', os.path.isfile(back) and not os.path.exists(f))
q = json.load(open(back))
ok('the count is kept in the request', q.get('_reruns') == 1 and 'picked up again' in q.get('_rerun_note', ''), q)
ok('it keeps its place in the line (old file time)', abs(os.path.getmtime(back) - t0) < 2)
ok('one copy only (renamed, not copied)', not os.path.exists(f))
ok('the request hash of the sender is kept for the answer', len(q.get('_orig_sha1', '')) == 12)
ok('a node_run rerun waits until the first try has surely ended (timeout + 1 min)', q.get('_rerun_after', 0) > time.time() + 170 and 'starts at' in q['_rerun_note'], q.get('_rerun_note'))
with ns['RUNNER_LOCK']: ok('the runner does not start it before then', ns['runner_admit'](q, 'pc:AM5', set(), set()) is None)
ok('why-waiting says so', 'picked up again after a crash; starts at' in ns['why_runner']('build1', q))
ok('no "cut off" answer for it', not os.path.exists(J(TO, 'build1.json')))
ok('a job without rerun_ok fails as before', os.path.isfile(J(TI, 'failed', 'plain1.json')) and json.load(open(J(TO, 'plain1.json')))['cut_off'])
ok('"rerun_ok": "yes" is not true: fails as before', os.path.isfile(J(TI, 'failed', 'str1.json')))
os.replace(back, J(RUN, 'build1.json'))
ns['runner_recover']()
ok('cut off a second time: fails (once only)', os.path.isfile(J(TI, 'failed', 'build1.json')) and not os.path.exists(back))
running('dup1', {'tool': 'node_run', 'node': 'am5', 'script': 'x', 'rerun_ok': True}); json.dump({'tool': 'runner_status'}, open(J(TI, 'dup1.json'), 'w'))
ns['runner_recover']()
ok('a new request with the same name is never overwritten', json.load(open(J(TI, 'dup1.json'))) == {'tool': 'runner_status'} and os.path.isfile(J(TI, 'failed', 'dup1.json')))
os.remove(J(TI, 'dup1.json'))
json.dump({'tool': 'runner_status', '_rerun_note': 'cut off at 14:02, picked up again (rerun_ok)', '_orig_sha1': 'abcdefabcdef'}, open(J(RUN, 'rs1.json'), 'w'))
ns['run_task'](J(RUN, 'rs1.json'), 'free')
a = json.load(open(J(TO, 'rs1.json')))
ok('the rerun answer carries the hash of the sender', a.get('request_sha1') == 'abcdefabcdef')
ok('the answer of a rerun says so', a.get('picked_up_again', '').startswith('cut off at 14:02') and a.get('ok'), {k: a.get(k) for k in ('ok', 'picked_up_again', 'error')})

print('== 3. Rest this PC')
NODES = ns['NODES']
NODES['nid-abc'] = {'t': time.time(), 'beat': {'name': 'DESKTOP-ABC', 'id': 'nid-abc', 'hw': {}}}
NODES['nid-z'] = {'t': time.time(), 'beat': {'name': 'Z440BOX', 'id': 'nid-z', 'hw': {}}}
key = ns['pcs_key']
ok('names: PC name, lane, Neuron id, board name all give one key', key('DESKTOP-ABC') == key('pc:DESKTOP-ABC#u2') == key('nid-abc') == key('abc') == 'abc', [key('DESKTOP-ABC'), key('pc:DESKTOP-ABC#u2'), key('nid-abc')])
ok('no file: every PC takes work', ns['pc_takes_work']('abc') and ns['pcs_load']() == {})
m = ns['pcs_set']('DESKTOP-ABC', 'rest', 'driver update', 'test')
ok('rest answer in plain words', 'ABC is resting' in m and ('Nothing is running' in m or 'still finishing' in m), m)
pf = J(root, 'Callosum', 'pc-state.json')
d = json.load(open(pf))
ok('pc-state.json has it', d['abc']['mode'] == 'rest' and d['abc']['why'] == 'driver update' and d['abc']['since'])
ok('pc_takes_work false, the why is plain', not ns['pc_takes_work']('pc:DESKTOP-ABC') and ns['pc_rest_why']('abc') == 'resting (driver update)')
ok('other PCs still take work', ns['pc_takes_work']('Z440BOX'))
with ns['RUNNER_LOCK']: lane = ns['runner_admit']({'tool': 'node_run', 'node': 'DESKTOP-ABC', 'script': 'x'}, 'pc:DESKTOP-ABC', set(), set())
ok('runner: a job for the resting PC waits', lane is None)
with ns['RUNNER_LOCK']: lane = ns['runner_admit']({'tool': 'node_run', 'node': 'Z440BOX', 'script': 'x'}, 'pc:Z440BOX', set(), set())
ok('runner: other PCs start as before', lane == 'pc:Z440BOX', lane)
with ns['RUNNER_LOCK']: lane = ns['runner_admit']({'tool': 'node_run', 'node': 'DESKTOP-ABC', 'script': 'Unity.exe -projectPath "C:/p"'}, 'pc:DESKTOP-ABC', set(), set())
ok('runner: a Unity build (slots) for the resting PC waits too', lane is None)
ok('pictures / shapes: nothing handed to it', ns['pic_hold']('nid-abc', {'job': 'j', 'name': 'n'}) is False)
ok('cards (paint): nothing handed to it', ns['card_hold']('nid-abc', 1, {'job': 'j', 'name': 'n'}) is False)
ok('Glia: says resting', ns['glia_pc_why']('nid-abc', 'DESKTOP-ABC', None) == 'resting (driver update)')
ok('Blender builds: not handed out', ns['bh_handout_one']({'id': 'b'}, 'nid-abc', 'DESKTOP-ABC') is False)
ns['_k8_bh_free_before'] = lambda: [('nid-abc', 'DESKTOP-ABC'), ('nid-z', 'Z440BOX')]
ok('Blender builds / script jobs: a resting PC is not even offered (bh_free)', ns['bh_free']() == [('nid-z', 'Z440BOX')])
try: ns['pcs_set']('am55', 'rest', 'typo'); ok('a mistyped PC name is refused', False)
except RuntimeError as e: ok('a mistyped PC name is refused', 'No PC called AM55' in str(e), e)
ok('"work" for an unknown name is fine (clears old entries)', 'back at work' in ns['pcs_set']('am55', 'work'))
ok('a look-only phone away from home cannot rest a PC', 'pcrest' in ns['PHONE_CHANGES'])
ns['SITE'].setdefault('cluster', {})['callosum_names'] = 'broken'
ok('an odd site.json never breaks a scheduler (counts as at work)', ns['pc_rest_why']('pc:Z440BOX') == '')
ns['SITE']['cluster'].pop('callosum_names', None)
ns['pcs_set']('hub', 'rest', 'reboot')
ok('hub resting: the P40 slot takes nothing new', 'the hub is resting (reboot)' in ns['p40_slot_why']())
ns['pcs_set']('hub', 'work')
ok('hub back: P40 slot reason is not ours', 'resting' not in str(ns['p40_slot_why']()))
fake = {'name': 'DESKTOP-ABC', 'jobs': [{'kind': 'runner task', 'name': 'kc-build'}], 'paused': ''}
d2 = ns['_k8_mark'](dict(fake))
ok('tile / wall board: "resting (driver update): 1 job still finishing"', d2['paused'] == 'resting (driver update): 1 job still finishing' and d2['mode'] == 'rest', d2['paused'])
d3 = ns['_k8_mark'](dict(fake, jobs=[]))
ok('tile: nothing running', d3['paused'].endswith('nothing running'))
ok('working PC tile untouched', ns['_k8_mark']({'name': 'Z440BOX', 'jobs': [], 'paused': ''})['paused'] == '')
v = ns['pcs_view']()
row = next((x for x in v['pcs'] if x['key'] == 'abc'), None)
ok('Neurons page list has the resting PC', row and row['mode'] == 'rest' and row['why'] == 'driver update', row)
m = ns['pcs_set']('abc', 'off', 'at work with me')
ok('mark as off', ns['pc_rest_why']('abc').startswith('switched off by you'), m)
try: ns['pcs_set']('abc', 'sleep'); ok('bad mode refused', False)
except RuntimeError: ok('bad mode refused', True)
m = ns['pcs_set']('abc', 'work')
ok('back to work: gone from the file, takes work', 'back at work' in m and 'abc' not in json.load(open(pf)) and ns['pc_takes_work']('abc'))
open(pf, 'w').write('{broken')
ok('a broken file: every PC at work, the page says why', ns['pc_takes_work']('abc') and 'could not be read' in ns['pcs_view']()['error'])
os.remove(pf)

print('== board tool <-> panel (same file)')
env = dict(os.environ, LOCALAI_ROOT=root, CALLOSUM_DIR=J(root, 'Callosum'))
out = subprocess.run([sys.executable, CB_PY, 'rest', 'DESKTOP-ABC', '--why', 'reboot'], capture_output=True, text=True, env=env)
ok('callosum.py rest', out.returncode == 0 and 'abc: resting (reboot)' in out.stdout, out.stdout + out.stderr)
ok('the panel sees it', ns['pc_rest_why']('nid-abc') == 'resting (reboot)')
out = subprocess.run([sys.executable, CB_PY, 'pcs', '--json'], capture_output=True, text=True, env=env)
ok('callosum.py pcs --json', json.loads(out.stdout)['abc']['mode'] == 'rest')
out = subprocess.run([sys.executable, CB_PY, 'work', 'abc'], capture_output=True, text=True, env=env)
ok('callosum.py work', 'back at work' in out.stdout and ns['pc_takes_work']('abc'))
out = subprocess.run([sys.executable, CB_PY, 'rest', 'x', '--why', 'y', '--root', J(root, 'cb2')], capture_output=True, text=True, env=env)
ok('--root after the command works', os.path.isfile(J(root, 'cb2', 'pc-state.json')), out.stdout + out.stderr)
out = subprocess.run([sys.executable, CB_PY, 'list'], capture_output=True, text=True, env=env)
ok('the board commands are unchanged (list)', out.returncode == 0 and 'CORPUS CALLOSUM BOARD' in out.stdout)

print('== runner tool, phone, MCP')
r = ns['EXT']['runner']['pc_rest']({'pc': 'abc', 'mode': 'rest', 'why': 'test', 'chat': 'kc-chat'})
ok('runner tool pc_rest sets it', r['ok'] and 'resting' in r['message'] and json.load(open(pf))['abc']['by'] == 'kc-chat')
ok('runner tools run in the free lane', ns['runner_lane']({'tool': 'pc_rest'}) == 'free' and ns['runner_lane']({'tool': 'why_waiting'}) == 'free')
ok('MCP tools added', 'why_waiting' in ns['EXT']['mcp'] and 'pc_rest' in ns['EXT']['mcp'])
ok('wall board may read pcs / why, never pcrest', 'pcs' in ns['PANEL_OPS'] and 'why' in ns['PANEL_OPS'] and 'pcrest' not in ns['PANEL_OPS'])
r = ns['phone_op']('dev', 'pcrest', {'pc': 'abc', 'mode': 'work'})
ok('phone op pcrest', 'back at work' in r['message'])
ok('phone op pcs', isinstance(ns['phone_op']('dev', 'pcs', {})['pcs'], list))

print('== 4. why is it waiting')
for f in os.listdir(TI):
    if f.endswith('.json'): os.remove(J(TI, f))
def req(tag, body, age=60):
    f = J(TI, tag + '.json'); json.dump(body, open(f, 'w')); t = time.time() - age; os.utime(f, (t, t))
ns['pcs_set']('abc', 'rest', 'driver update')
req('a1', {'tool': 'node_run', 'node': 'DESKTOP-ABC', 'script': 'x'}, 300)
req('a2', {'tool': 'node_run', 'node': 'Z440BOX', 'script': 'x'}, 200)
req('a3', {'tool': 'node_run', 'node': 'Z440BOX', 'script': 'y'}, 100)
req('a4', {'tool': 'runner_status'}, 50)
req('a5', {'tool': 'node_run', 'node': 'nobody', 'script': 'x'}, 40)
ns['runner_mark']('pc:Z440BOX', 'kc-build', 'node_run')
v = ns['why_waiting']()
W = {i['name']: i['why'] for i in v['items'] if i['kind'] == 'runner'}
ok('resting PC: "Waiting: ABC is resting (driver update)" (the board name, not the Windows name)', W.get('a1') == 'Waiting: ABC is resting (driver update)', W.get('a1'))
ok('busy PC: says with what and how long', W.get('a2', '').startswith('Waiting: Z440BOX is busy with kc-build (node_run) (0 min so far)'), W.get('a2'))
ok('second job for the same PC: behind the first', W.get('a3') == 'Waiting: behind a2 for Z440BOX (same PC, in order)', W.get('a3'))
ok('a quick read: starting', W.get('a4') == 'Starting in a moment', W.get('a4'))
ok('unknown Neuron: says it will fail', 'no Neuron called "nobody"' in W.get('a5', ''), W.get('a5'))
ns['runner_unmark']('pc:Z440BOX', 'kc-build', 'done')
ns['CFG']['runner'] = False
ok('runner off: says so', ns['why_waiting']()['items'][0]['why'] == 'Waiting: the task runner is switched off (Services page)')
ns['CFG']['runner'] = True
NODES['nid-z']['t'] = 0
W = {i['name']: i['why'] for i in ns['why_waiting']()['items']}
ok('offline Neuron: says offline', 'is offline' in W.get('a2', ''), W.get('a2'))
NODES['nid-z']['t'] = time.time()
UG['pending'] = {'kind': 'merge', 'what': 'Merge q', 'branch': 'q', 'since': time.time() - 120, 'at': '1'}; UG['waiting_for'] = ['kc-chat holds dell:p40']
u = [i for i in ns['why_waiting']()['items'] if i['kind'] == 'update']
ok('update at the gate: what it waits for', u and u[0]['why'] == 'Waiting: kc-chat holds dell:p40', u)
UG['pending'] = None; UG['waiting_for'] = []
GL = ns['GL']
GL['jobs']['g1'] = {'id': 'g1', 'kind': 'render', 'created': time.time() - 60, 'needs': ['blender']}
GL['parts']['g1-1'] = {'id': 'g1-1', 'job': 'g1', 'name': 'frames 1-8', 'idx': 0, 'state': 'queued', 'tries': []}
ns['glia_names'] = lambda: [('nid-abc', 'DESKTOP-ABC'), ('nid-z', 'Z440BOX')]
_before = ns['_k8_glia_pc_why_before']
ns['_k8_glia_pc_why_before'] = lambda nid, name, job=None: 'has no blender'
g = [i for i in ns['why_waiting']()['items'] if i['kind'] == 'glia']
ok('Glia part: every PC and why', g and g[0]['why'] == 'Waiting: no PC can take it: DESKTOP-ABC resting (driver update); Z440BOX has no blender', g)
ns['_k8_glia_pc_why_before'] = lambda nid, name, job=None: ''
g = [i for i in ns['why_waiting']()['items'] if i['kind'] == 'glia']
ok('Glia part with a free PC: starting', g and g[0]['why'].startswith('Starting in a moment (Z440BOX is free)'), g)
ns['_k8_glia_pc_why_before'] = _before
GL['parts'].clear(); GL['jobs'].clear()
t = ns['st_text']({'online': 1, 'working': 0, 'jobs': 0, 'waiting': {}, 'pcs': []})
ok('pc_status text (runner + MCP) lists the waits', 'Waiting, and why:' in t and 'ABC is resting' in t, t[-300:])
pr = ns['phone_runner']()
ok('wall board runner tile: waiting lines (no app update needed)', any(l['lane'] == 'waiting' and 'a1: Waiting: ABC is resting' in l['busy'] for l in pr['lanes']) and pr['why'], pr['lanes'][-3:])
ok('phone op why', ns['phone_op']('dev', 'why', {})['count'] >= 4)
ok('MCP why_waiting text', 'resting (driver update)' in ns['EXT']['mcp']['why_waiting']['fn']({}))
for f in os.listdir(TI):
    if f.endswith('.json'): os.remove(J(TI, f))
ok('nothing waiting: says so', ns['why_text']() == 'Nothing is waiting.')

print('\n%d of %d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)

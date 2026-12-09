# unity-ci (Dec 8): Panel\parts\94wa_unityci.py - watched Unity repos, build + EditMode / PlayMode tests through the task
# runner's Unity slots, Callosum hold, NUnit counts, history, the kiosk line. Fake nodes / fake node_run / temp folders only:
# Unity is never started (the one local PowerShell run uses where.exe as a stand-in Unity.exe).
# Run: python Tools\tests\unity-ci\t_unityci.py
import os, sys, json, time, tempfile, shutil, subprocess, types
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
def raises(fn, word=''):
    try: fn(); return False
    except Exception as e: return word.lower() in str(e).lower()
J = os.path.join
ns = load()
ROOT = ns['_ROOT']
roots_dir = tempfile.mkdtemp(prefix='uci_roots_')           # no real Unity install is ever seen
ns['SITE']['unity_ci'] = {'editor_roots': [roots_dir]}
ns['CFG']['uci_out_root'] = J(ROOT, 'ci-out')
ns['save_json'] = (lambda real: (lambda p, d: None if p == ns['CFG_FILE'] else real(p, d)))(ns['save_json'])

# ---- registration
ok('route, page script, runner tool and background loop registered', ('GET', '/api/x/unityci') in ns['EXT']['routes'] and ('POST', '/api/x/unityci') in ns['EXT']['routes']
   and '/x/unityci.js' in ns['EXT']['scripts'] and 'unity_ci' in ns['EXT']['runner'] and ns['uci_loop'] in ns['EXT']['bg'])
ok('the page script file exists', os.path.isfile(J(ns['HERE'], 'ui', 'x_unityci.js')))
w = ns['workload_get']('unity-ci')
ok('workload_add entry: id unity-ci, kind build, start + status', w and w['kind'] == 'build' and callable(w.get('start')) and callable(w.get('status')))
ok('empty watch list by default', ns['CFG']['uci_repos'] == [])

# ---- missing Unity: said plainly, nothing starts
lst = {x['id']: x for x in ns['workloads_action']({'action': 'list'})['workloads']}
ok('no PC with Unity: ok() is False with plain words', not lst['unity-ci']['ok'] and 'No PC with Unity' in lst['unity-ci']['why'], lst['unity-ci']['why'])
r = ns['_wl_runner']({'action': 'start', 'id': 'unity-ci', 'goal': 'x'})
ok('  ...and start is refused', not r.get('ok') and 'cannot run yet' in r.get('error', ''), r)

# ---- fake cluster: one PC with Unity, a fake Neuron
ns['GL']['caps']['PC2'] = {'name': 'PC2', 'unity': ['2022.3.10f1', '6000.0.23f1'], 'cores': 8, 'threads': 16, 'ram_gb': 32, 'free_gb': 200}
LIVE = {'t': time.time(), 'beat': {'name': 'PC2', 'id': 'n1'}}
ns['node_find'] = lambda who: ('n1', LIVE) if str(who).upper() == 'PC2' else (_ for _ in ()).throw(RuntimeError('No Neuron called "%s"' % who))
ns['node_online'] = lambda live: True
CALLS = []
HEAD = {'sha': 'a' * 40, 'nogit': False}
def fake_node_run(who, script, timeout=120, wait=150):
    CALLS.append((who, script))
    if 'Unity.exe' in script or '-runTests' in script: raise AssertionError('a build was sent straight to a PC, not through the runner')
    if HEAD['nogit']: return {'ok': False, 'out': '@@UCI NOGIT', 'code': 9}
    if 'for-each-ref' in script: return {'ok': True, 'out': 'main\nfeature/x\n', 'code': 0}
    if 'abbrev-ref' in script: return {'ok': True, 'out': 'main\n', 'code': 0}
    return {'ok': True, 'out': HEAD['sha'] + '\n', 'code': 0}
ns['node_run'] = fake_node_run
IDLE = {'why': '', 'blender': set(), 'gpu': False}
ns['glia_pc_why'] = lambda nid, pc, job=None: IDLE['why']
ns['bh_busy_pcs'] = lambda: IDLE['blender']
ns['pc_busy'] = lambda nid: IDLE['gpu']
okk, why = ns['uci_ok']()
ok('a PC with Unity in its capability check: ok() is True', okk, why)
ok('uci_pcs lists it with its Unity versions', [p for p in ns['uci_pcs']() if p['pc'] == 'PC2' and '2022.3.10f1' in p['unity']])

# ---- adding a repo: checked settings only
add = lambda **k: ns['uci_action'](dict({'action': 'add', 'path': r'D:\Games\MyGame', 'branch': 'main', 'pc': 'PC2'}, **k))
ok('a folder with a quote is refused', raises(lambda: add(path="D:\\Games\\My'Game"), 'character'))
ok('a folder with $ or ; is refused', raises(lambda: add(path=r'D:\Games\$x'), 'character') and raises(lambda: add(path=r'D:\a;calc'), 'character'))
ok('a relative folder is refused', raises(lambda: add(path=r'Games\MyGame'), 'full folder'))
ok('a branch with spaces / .. is refused', raises(lambda: add(branch='main; rm'), 'branch') and raises(lambda: add(branch='a..b'), 'branch'))
ok('a bad build method is refused', raises(lambda: add(build='method', method='X; Y'), 'build method'))
ok('a build method build needs a method', raises(lambda: add(build='method', method=''), 'build method'))
ok('nothing to do is refused', raises(lambda: add(build='none', edit=False, play=False), 'at least one'))
ok('a bad Unity version is refused', raises(lambda: add(unity='2022 & x'), 'unity version'))
rep = add(unity='2022.3.10f1')['repo']
ok('a good repo is added with an id', rep['id'].startswith('mygame-') and rep['pc'] == 'PC2' and rep['branch'] == 'main', rep)
ok('the same folder + branch again is refused', raises(lambda: add(), 'already watched'))
rid = rep['id']

# ---- the command lines (shown before anything runs)
c = ns['uci_action']({'action': 'command', 'repo': rid})
txt = '\n'.join(c['lines'])
ok('three steps: build, EditMode, PlayMode', [l.split(':')[0] for l in c['lines']] == ['build', 'editmode', 'playmode'], c['lines'])
ok('test lines carry -batchmode -runTests -testPlatform and -testResults <xml>', '-runTests -testPlatform EditMode -testResults' in txt and '-testPlatform PlayMode' in txt
   and 'editmode.xml' in txt and txt.count('-batchmode') == 3, txt)
ok('the build line builds a Windows player into the run folder', '-buildTarget Win64 -buildWindows64Player' in txt and '\\Build\\MyGame.exe' in txt)
ok('Unity comes from the picked version + the editor roots', '<Unity 2022.3.10f1>' in c['unity'] and roots_dir in c['unity_why'], c['unity_why'])
ok('the board hold is named', 'pc2:unity' in c['board'] and 'lb-unityci' in c['board'], c['board'])
ns['CFG']['uci_unity_exe'] = {'PC2': r'E:\Unity\6000.0.23f1\Editor\Unity.exe'}
c2 = ns['uci_command'](rep)
ok('a fixed Unity.exe from the settings wins', c2['unity'] == r'E:\Unity\6000.0.23f1\Editor\Unity.exe' and 'settings' in c2['unity_why'])
ns['CFG']['uci_unity_exe'] = {'PC2': r'E:\x\calc.exe'}
ok('  ...but only a Unity.exe', ns['uci_command'](rep)['unity'] != r'E:\x\calc.exe')
ns['CFG'].pop('uci_unity_exe')
scr = ns['uci_script'](rep, '20261208-030000')
low = scr.lower()
ok('the script only reads git (no pull / checkout / reset / clean)', not any(x in low for x in ('git pull', 'checkout -', 'git checkout', 'reset --', 'git clean', 'git fetch')) and 'rev-parse' in low)
ok('the script refuses a folder on another branch', "checked out, not" in scr)
ok('the script stays under the runner\'s 20,000 characters', len(scr) < 20000, len(scr))

# ---- NUnit XML
FULL = '''<?xml version="1.0" encoding="utf-8"?>
<test-run id="2" testcasecount="4" result="Failed(Child)" total="4" passed="2" failed="1" inconclusive="0" skipped="1" asserts="0" duration="3.21">
 <test-suite type="Assembly" name="Tests.dll"><test-suite type="TestFixture" name="PlayerTests">
  <test-case id="1" name="Moves" fullname="Game.PlayerTests.Moves" result="Passed" duration="0.1"/>
  <test-case id="2" name="Jumps" fullname="Game.PlayerTests.Jumps" result="Passed" duration="0.1"/>
  <test-case id="3" name="Dies" fullname="Game.PlayerTests.Dies" result="Failed" duration="0.2"><failure><message><![CDATA[Expected 0 but was 3]]></message></failure></test-case>
  <test-case id="4" name="Later" fullname="Game.PlayerTests.Later" result="Skipped"/>
 </test-suite></test-suite></test-run>'''
n = ns['uci_parse_nunit'](FULL)
ok('full NUnit XML: counts', n and (n['total'], n['passed'], n['failed'], n['skipped']) == (4, 2, 1, 1), n)
ok('full NUnit XML: the failed test and its message', n and n['failures'] == [{'name': 'Game.PlayerTests.Dies', 'message': 'Expected 0 but was 3'}])
SHORT_OK = '<test-run result="Passed" total="12" passed="12" failed="0" skipped="0" inconclusive="0" duration="8.5"></test-run>'
ok('the short form the script prints parses too', ns['uci_parse_nunit'](SHORT_OK)['passed'] == 12)
ok('garbage is None, not a crash', ns['uci_parse_nunit']('not xml <<') is None and ns['uci_parse_nunit']('') is None)

# ---- watching: the first look only remembers; a new commit queues a watched build
ns['uci_poll'](force=True)
rep = ns['uci_repo'](rid)
ok('first look remembers the commit and queues nothing', rep['last_seen'] == 'a' * 40 and not ns['uci_active'](rid))
ns['uci_poll'](force=False)
ok('the poll waits its minutes between looks', len([c for c in CALLS if 'rev-parse' in c[1]]) == 1)
HEAD['sha'] = 'b' * 40
ns['uci_poll'](force=True)
act = ns['uci_active'](rid)
ok('a new commit queues one watched (auto) run', len(act) == 1 and act[0]['auto'] and act[0]['state'] == 'waiting' and 'new commit bbbbbbbb' in act[0]['why'], act)
ns['uci_poll'](force=True)
ok('no second run while one waits', len(ns['uci_active'](rid)) == 1)
run = act[0]

# ---- dispatch: idle PC, Callosum hold, runner request with unity_project
ns['runner_pc_busy'] = lambda pc: [{'lane': 'pc:PC2', 'busy': 'other-job (node_run)'}]
ns['uci_dispatch']()
ok('a watched build waits while the PC has another runner job (idle only)', run['state'] == 'waiting' and 'busy' in run['wait_why'], run['wait_why'])
ns['runner_pc_busy'] = lambda pc: []
IDLE['why'] = 'paused (a program it pauses for is running)'; ns['uci_dispatch']()
ok('agy#2: a watched build waits while the PC is paused (game / Unity editor open)', run['state'] == 'waiting' and 'paused' in run['wait_why'], run['wait_why'])
IDLE['why'] = ''; IDLE['blender'] = {'PC2'}; ns['uci_dispatch']()
ok('agy#2: ...while a Blender build runs there', run['state'] == 'waiting' and 'Blender' in run['wait_why'], run['wait_why'])
IDLE['blender'] = set(); IDLE['gpu'] = True; ns['uci_dispatch']()
ok('agy#2: ...while a GPU job runs there', run['state'] == 'waiting' and 'GPU' in run['wait_why'], run['wait_why'])
IDLE['gpu'] = False
IDLE['why'] = 'capability check not done yet'; ok('agy#2: a missing capability check alone does not hold it', ns['uci_pc_idle_why'](run) == '')
IDLE['why'] = ''
CBM, CB_DIR = ns['CBM'], ns['CB_DIR']
CBM.claim('kc-build', ['pc2:unity'], 'a chat build', mins=20, root=CB_DIR)
ns['uci_dispatch']()
ok('it waits while a chat holds pc2:unity on the board', run['state'] == 'waiting' and 'Callosum' in run['wait_why'] and 'kc-build' in run['wait_why'], run['wait_why'])
CBM.release('kc-build', root=CB_DIR)
before = len(CALLS)
ns['uci_dispatch']()
reqf = J(ns['TASK_IN'], run['id'] + '.json')
ok('then it is handed to the task runner (Claude-Tasks\\in)', run['state'] == 'sent' and os.path.isfile(reqf), run.get('wait_why'))
ok('no node_run straight to the PC for the build', len(CALLS) == before)
req = json.load(open(reqf, encoding='utf-8'))
ok('the request: node_run for PC2 with unity_project and the script', req['tool'] == 'node_run' and req['node'] == 'PC2' and req['unity_project'] == r'D:\Games\MyGame'
   and '-runTests' in req['script'] and req['timeout'] <= 3600)
ok('the runner treats it as a Unity build (one Unity slot, project locked)', ns['runner_unity_info'](req) == 'PC2|d:\\games\\mygame', ns['runner_unity_info'](req))
held = [e for e in CBM.board(CB_DIR) if e['chat'] == 'lb-unityci' and e['status'] == 'live']
ok('lb-unityci holds pc2:unity on the board while it runs', held and 'pc2:unity' in held[0]['holds'], held)
ok('workload status: running', ns['uci_wl_status'](run['id'])['state'] == 'running')

# agy #2: a second watched repo on the same PC waits for ours (the runner only marks the lane busy 2 s later)
rep2 = add(path=r'D:\Games\Other', unity='')['repo']
r_b = ns['uci_queue'](rep2['id'], 'test', 'watch', auto=True); ns['uci_dispatch']()
ok('agy#2: a second watched build for the same PC waits while ours is sent', r_b['state'] == 'waiting' and 'another Unity CI build' in r_b['wait_why'], r_b['wait_why'])
r_m = None
# agy #7: shared hold - a manual run of the other repo on the same PC goes; finishing one run keeps the hold for the other
r_b['auto'] = False; ns['uci_dispatch']()
ok('agy#7: a hand run of another project on the same PC goes (runner Unity slots decide)', r_b['state'] == 'sent')
json.dump({'request': r_b['id'], 'ok': False, 'error': 'Cut off by a Local-Brain restart (or crash) while it ran.', 'cut_off': True,
           'out': '@@UCI DONE build 0 30'}, open(J(ns['TASK_OUT'], r_b['id'] + '.json'), 'w'))
ns['uci_collect']()
hb = ns['uci_history'](1)[0]
ok('agy#3: a cut-off run keeps the runner\'s error even when a step reported', hb['result'] == 'error' and 'Cut off' in hb['error'], hb['error'])
held = [e for e in CBM.board(CB_DIR) if e['chat'] == 'lb-unityci' and e['status'] == 'live']
ok('agy#7: the other run still holds pc2:unity after this one ends', held and 'pc2:unity' in held[0]['holds'], held)
ns['uci_action']({'action': 'remove', 'repo': rep2['id']})

# ---- the answer: passed
def out_lines(*ls): return '\n'.join(['some output'] + ['@@UCI ' + l for l in ls])
SHORT_FAIL = ('<test-run result="Failed" total="5" passed="4" failed="1" skipped="0" inconclusive="0" duration="2">'
              '<test-case fullname="Game.T.Boom" result="Failed"><failure><message>NullReference</message></failure></test-case></test-run>')
outp = out_lines('COMMIT ' + 'b' * 40, r'UNITY E:\U\Editor\Unity.exe', r'OUT C:\Users\x\UnityCI\r1', 'LOG build Build succeeded', 'DONE build 0 300',
                 'XML editmode ' + SHORT_OK, 'DONE editmode 0 60', 'XML playmode ' + SHORT_OK.replace('12', '3'), 'DONE playmode 0 90', 'SUMMARY {"ok":true}')
json.dump({'request': run['id'], 'ok': True, 'out': outp, 'code': 0}, open(J(ns['TASK_OUT'], run['id'] + '.json'), 'w'))
ns['uci_collect']()
h = ns['uci_history'](5)
ok('passed run: history line with counts, commit and build output', h and h[0]['result'] == 'passed' and h[0]['total'] == 15 and h[0]['passed'] == 15
   and h[0]['commit'] == 'b' * 40 and h[0]['build']['out'] == r'C:\Users\x\UnityCI\r1\Build', h[0] if h else None)
ok('history file is jsonl in Logs', os.path.isfile(J(ROOT, 'Logs', 'unity-ci.jsonl')))
ok('the kiosk line (task runner last) says PASSED', 'PASSED' in ns['RUNNER']['last'] and '15 tests passed' in ns['RUNNER']['last'], ns['RUNNER']['last'])
ok('the board hold is released', not [e for e in CBM.board(CB_DIR) if e['chat'] == 'lb-unityci' and e['status'] == 'live' and e['holds']])
ok('the repo shows its last result', ns['uci_repo'](rid)['last']['result'] == 'passed' and ns['uci_repo'](rid)['last_built'] == 'b' * 40)
ok('workload status: done', ns['uci_wl_status'](run['id'])['state'] == 'done')

# ---- by hand + failed tests
r = ns['_wl_runner']({'action': 'start', 'id': 'unity-ci', 'goal': 'mygame', 'by': 'staff'})
ok('workload start queues a run by name', r.get('ok') and r['id'].startswith('uci-' + rid), r)
r2 = ns['uci_action']({'action': 'start', 'repo': rid})
ok('a second start while one waits is not a second run', r2['run']['id'] == r['id'] and 'already' in (r2['run'].get('note') or ''))
ns['uci_dispatch']()
run2 = ns['uci_runs_all']()[r['id']]
ok('a hand run goes even though nothing checks idle (manual)', run2['state'] == 'sent')
outf = out_lines('COMMIT ' + 'b' * 40, 'DONE build 0 300', 'XML editmode ' + SHORT_FAIL, 'DONE editmode 2 60', 'XML playmode MISSING', 'DONE playmode 3 10')
json.dump({'request': run2['id'], 'ok': False, 'out': outf, 'code': 1}, open(J(ns['TASK_OUT'], run2['id'] + '.json'), 'w'))
ns['uci_collect']()
h = ns['uci_history'](1)[0]
ok('failed run: result failed, counts, failed test listed', h['result'] == 'failed' and h['failed'] == 1 and h['failures'][0]['name'] == 'Game.T.Boom' and h['xml_missing'] == ['playmode'], h)
ok('the kiosk line says FAILED with the counts', 'FAILED' in ns['RUNNER']['last'] and '1 of 5 tests failed' in ns['RUNNER']['last'] and 'playmode' in ns['RUNNER']['last'], ns['RUNNER']['last'])
ok('workload status: failed', ns['uci_wl_status'](run2['id'])['state'] == 'failed')

# agy #3: ok=True with empty / cut output is not a PASS
r4 = ns['uci_queue'](rid, 'test', 'test'); ns['uci_dispatch']()
json.dump({'request': r4['id'], 'ok': True, 'out': '', 'code': 0}, open(J(ns['TASK_OUT'], r4['id'] + '.json'), 'w'))
ns['uci_collect'](); h = ns['uci_history'](1)[0]
ok('agy#3: ok with empty output is an error, never PASSED', h['result'] == 'error' and 'no step' in h['error'] and 'PASSED' not in ns['RUNNER']['last'], h['error'])
r5 = ns['uci_queue'](rid, 'test', 'test'); ns['uci_dispatch']()
json.dump({'request': r5['id'], 'ok': True, 'out': out_lines('DONE build 0 30', 'XML editmode ' + SHORT_OK, 'DONE editmode 0 10'), 'code': 0},
          open(J(ns['TASK_OUT'], r5['id'] + '.json'), 'w'))
ns['uci_collect'](); h = ns['uci_history'](1)[0]
ok('agy#3: a step that never reported (playmode) is not a pass', h['result'] == 'failed' and h['not_run'] == ['playmode'] and 'playmode did not run' in ns['RUNNER']['last'], h)
# agy #4: the 16 KB cut - XML lines lost, the SUMMARY line (always last) still gives counts, commit and folder
r6 = ns['uci_queue'](rid, 'test', 'test'); ns['uci_dispatch']()
summ = json.dumps({'ok': True, 'out': r'C:\o\r6', 'commit': 'd' * 40, 'unity': 'U.exe', 'steps': [
    {'name': 'build', 'code': 0, 'secs': 5, 'tests': None}, {'name': 'editmode', 'code': 0, 'secs': 5, 'tests': {'total': '7', 'passed': '7', 'failed': '0', 'skipped': '0'}},
    {'name': 'playmode', 'code': 0, 'secs': 5, 'tests': {'total': '2', 'passed': '2', 'failed': '0', 'skipped': '0'}}]})
cut = 'ure></test-case></test-run>\n@@UCI LOG playmode x\n@@UCI SUMMARY ' + summ
json.dump({'request': r6['id'], 'ok': True, 'out': cut, 'code': 0}, open(J(ns['TASK_OUT'], r6['id'] + '.json'), 'w'))
ns['uci_collect'](); h = ns['uci_history'](1)[0]
ok('agy#4: with the top cut off, the summary still gives counts, commit, folder and steps', h['result'] == 'passed' and h['total'] == 9
   and h['commit'] == 'd' * 40 and h['out'] == r'C:\o\r6' and h['build']['out'] == r'C:\o\r6\Build', h)
worst = ns['uci_ps']
ok('agy#4: the script prints at most 8 log lines of 160 chars and 8 failures of 200 chars per step', '-Tail 8' in worst and '-gt 160' in worst and '-ge 8' in worst and '-gt 200' in worst)
budget = 3 * 8 * (len('@@UCI LOG playmode ') + 160) + 2 * (300 + 8 * (60 + 150 + 200 + 60)) + 3000
ok('agy#4: worst-case output stays under the 16,000 characters node_run keeps', budget < 16000, budget)

# ---- a run that never got to Unity (wrong branch checked out / Unity missing on the PC)
r3 = ns['uci_queue'](rid, 'test', 'test'); ns['uci_dispatch']()
json.dump({'request': r3['id'], 'ok': False, 'out': out_lines("ERROR Unity 2022.3.10f1 is not installed on this PC (found: none)."), 'code': 3},
          open(J(ns['TASK_OUT'], r3['id'] + '.json'), 'w'))
ns['uci_collect']()
h = ns['uci_history'](1)[0]
ok('Unity missing on the PC: result error with the plain words', h['result'] == 'error' and 'not installed' in h['error'] and 'DID NOT RUN' in ns['RUNNER']['last'])

# ---- git missing
HEAD['nogit'] = True; HEAD['sha'] = 'c' * 40
ns['uci_poll'](force=True)
ok('git missing on the PC: watch_error in plain words, no crash', 'git is not installed on PC2' in ns['uci_repo'](rid).get('watch_error', ''), ns['uci_repo'](rid).get('watch_error'))
HEAD['nogit'] = False
real_shutil = ns['shutil']; ns['shutil'] = types.SimpleNamespace(which=lambda x: None)
ok('git missing on the hub: plain words', raises(lambda: ns['uci_git']('hub', r'C:\x', ['status']), 'git is not installed on this PC'))
ns['shutil'] = real_shutil
ok('branches over the fake node: list + current', ns['uci_action']({'action': 'branches', 'pc': 'PC2', 'path': r'D:\Games\MyGame'})['branches'] == ['main', 'feature/x'])

# ---- the hub's own git on a real temp repo (no Unity)
g = shutil.which('git')
if g:
    tr = tempfile.mkdtemp(prefix='uci_repo_')
    run_g = lambda *a: subprocess.run([g, '-C', tr] + list(a), capture_output=True, text=True)
    run_g('init', '-q', '-b', 'main'); run_g('-c', 'user.email=t@t', '-c', 'user.name=t', 'commit', '-q', '--allow-empty', '-m', 'one')
    b = ns['uci_branches']('hub', tr)
    ok('hub git: the branch list of a real repo', b['branches'] == ['main'] and b['current'] == 'main', b)
    sha = run_g('rev-parse', 'HEAD').stdout.strip()
    ok('hub git: rev-parse of the watched branch', ns['uci_head']({'pc': 'hub', 'path': tr, 'branch': 'main'}) == sha)
    ok('hub git: a missing branch is a plain error', raises(lambda: ns['uci_head']({'pc': 'hub', 'path': tr, 'branch': 'nope'})))
else: ok('hub git test skipped (no git here)', True)

# agy #5: uci_set
r_old = ns['uci_repo'](rid)
ok('agy#5: set to a duplicate folder/branch is refused', raises(lambda: ns['uci_action']({'action': 'set', 'repo': rid, 'branch': 'main'}) and
   (add(path=r'D:\Games\Dup'), ns['uci_action']({'action': 'set', 'repo': ns['uci_repos']()[-1]['id'], 'path': r'D:\Games\MyGame'})), 'already watched'))
ns['uci_action']({'action': 'remove', 'repo': ns['uci_repos']()[-1]['id']})
n = ns['uci_action']({'action': 'set', 'repo': rid, 'branch': 'feature/x'})['repo']
ok('agy#5: a new branch starts watching afresh (last_seen cleared) and the record is replaced, not changed in place',
   n['branch'] == 'feature/x' and n['last_seen'] == '' and ns['uci_repo'](rid) is n and r_old is not n and r_old['branch'] == 'main')
n = ns['uci_action']({'action': 'set', 'repo': rid, 'watch': False})['repo']
ok('agy#5: switching watch off keeps where it was', n['watch'] is False and n['branch'] == 'feature/x')
ns['uci_action']({'action': 'set', 'repo': rid, 'watch': True, 'branch': 'main'})
# agy #7: build method
mrep = ns['uci_clean']({'path': r'D:\Games\M', 'branch': 'main', 'pc': 'PC2', 'build': 'method', 'method': 'Ci.Build.Run', 'edit': False, 'play': False})
mrep['id'] = 'm-1'
ml = ns['uci_command'](mrep)['lines']
ok('agy#7: build method: one step with -executeMethod and no test steps', len(ml) == 1 and '-executeMethod Ci.Build.Run' in ml[0] and '-runTests' not in ml[0], ml)
# agy #7: a hub project: the version is read from ProjectVersion.txt
hp = tempfile.mkdtemp(prefix='uci_hubproj_'); os.makedirs(J(hp, 'ProjectSettings'))
open(J(hp, 'ProjectSettings', 'ProjectVersion.txt'), 'w').write('m_EditorVersion: 2021.3.5f1\nm_EditorVersionWithRevision: x\n')
hrep = {'id': 'h-1', 'path': hp, 'branch': 'main', 'pc': 'hub', 'unity': '', 'build': 'none', 'edit': True, 'play': False, 'method': ''}
ok('agy#7: hub project: Unity version from its ProjectVersion.txt', ns['uci_project_version'](hrep) == '2021.3.5f1' and '<Unity 2021.3.5f1>' in ns['uci_command'](hrep)['unity'])
ok('agy#7: a project on another PC is not read from the hub', ns['uci_project_version'](dict(hrep, pc='PC2')) == '')

# ---- runner tool + page route rules
ok('runner: state / history / command are read-only, start / add / remove are not',
   all(ns['RUNNER_READ_ONLY']['unity_ci']({'action': a}) for a in ('state', 'history', 'command')) and not any(ns['RUNNER_READ_ONLY']['unity_ci']({'action': a}) for a in ('start', 'add', 'remove', 'watch')))
st = ns['uci_runner']({'action': 'state'})
ok('runner state answers in plain words', st['ok'] and 'Unity build & test runner' in st['text'] and rid in json.dumps(st['repos']))
ok('runner: an unknown action is an error, not a crash', not ns['uci_runner']({'action': 'boom'})['ok'])
class H: pass
ns['is_owner'] = lambda: False
ok('the page: a non-owner cannot start or add', ns['uci_route_post'](H(), {'action': 'start', 'repo': rid}).get('_status') == 403)
ok('  ...but can read the state', ns['uci_route_post'](H(), {'action': 'state'}).get('ok'))
ns['is_owner'] = lambda: True
ok('watch switch and minutes are bounded', ns['uci_action']({'action': 'watch', 'on': False, 'poll_min': 0, 'timeout_min': 999}) ['poll_min'] == 1 and ns['CFG']['uci_timeout_min'] == 60 and not ns['CFG']['uci_watch'])
CALLS.clear(); ns['uci_poll']()
ok('watch off: no polling', not CALLS)
ns['uci_action']({'action': 'remove', 'repo': rid})
ok('remove drops the repo', ns['uci_repo'](rid) is None)
ok('runner state survives a restart (runs file)', isinstance(json.load(open(J(ROOT, 'Logs', 'unity-ci-runs.json'))), dict))

# ---- the PowerShell: parse check, then a local run with where.exe standing in for Unity.exe (never Unity)
ps = shutil.which('powershell') or shutil.which('powershell.exe')
if ps:
    tmp = tempfile.mkdtemp(prefix='uci_ps_')
    proj = J(tmp, 'Proj'); os.makedirs(J(proj, 'ProjectSettings'))
    rp = {'id': 'proj-1', 'path': proj, 'branch': '', 'pc': 'hub', 'unity': '', 'build': 'none', 'edit': True, 'play': False, 'method': ''}
    ns['CFG']['uci_out_root'] = J(tmp, 'out')
    def run_ps(script):
        f = J(tmp, 'x.ps1'); open(f, 'w', encoding='utf-8-sig').write(script)
        chk = subprocess.run([ps, '-NoProfile', '-Command', "$e=$null;[void][System.Management.Automation.Language.Parser]::ParseFile('%s',[ref]$null,[ref]$e);$e.Count" % f],
                             capture_output=True, text=True)
        r = subprocess.run([ps, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', f], capture_output=True, text=True, timeout=120)
        return chk.stdout.strip(), r.returncode, r.stdout
    errs, code, out = run_ps(ns['uci_script'](dict(rp, path=J(tmp, 'Nope')), 'r0'))
    ok('PowerShell parses the generated script', errs == '0', errs)
    ok('local run: no project there -> plain error, exit 3', code == 3 and 'No Unity project' in ns['uci_parse_out'](out)['error'], out[-300:])
    errs, code, out = run_ps(ns['uci_script'](dict(rp, unity='1.2.3f1'), 'r1'))
    ok('local run: Unity version not installed -> plain error, exit 3', code == 3 and 'not installed on this PC' in ns['uci_parse_out'](out)['error'], out[-300:])
    real_unity = ns['uci_unity']
    ns['uci_unity'] = lambda repo: (r'C:\Windows\System32\where.exe', '', 'test stand-in')
    os.makedirs(J(tmp, 'out', 'proj-1', 'r2'))
    open(J(tmp, 'out', 'proj-1', 'r2', 'editmode.xml'), 'w', encoding='utf-8').write(FULL)
    errs, code, out = run_ps(ns['uci_script'](rp, 'r2'))
    p = ns['uci_parse_out'](out)
    ok('local run with a stand-in exe: the step runs, exit code recorded, script exits 1', code == 1 and 'editmode' in p['steps'] and p['steps']['editmode']['code'] != 0, out[-500:])
    ok('local run: the results XML is cut down and read back into counts', p['tests'].get('editmode', {}).get('failed') == 1 and p['tests']['editmode']['failures'][0]['name'] == 'Game.PlayerTests.Dies', p['tests'])
    ok('local run: summary JSON printed', isinstance(p['summary'], dict) and p['summary'].get('ok') is False)
    ok('agy#4: local run: the summary carries the per-step counts', (p['summary']['steps'] if isinstance(p['summary']['steps'], dict) else p['summary']['steps'][0])['tests']['failed'] == '1', p['summary'])
    ns['uci_unity'] = lambda repo: (r'C:\Windows\System32\where.exe', '', 'test stand-in')
    errs, code, out = run_ps(ns['uci_script'](dict(rp, build='win64'), 'r3'))
    p = ns['uci_parse_out'](out)
    ok('agy#7: local run: a failed build skips the tests', code == 1 and list(p['steps']) == ['build'] and any('tests were skipped' in n for n in p['notes']), out[-400:])
    if g:
        run_g2 = lambda *a: subprocess.run([g, '-C', proj] + list(a), capture_output=True, text=True)
        run_g2('init', '-q', '-b', 'main'); run_g2('-c', 'user.email=t@t', '-c', 'user.name=t', 'commit', '-q', '--allow-empty', '-m', 'one'); run_g2('checkout', '-q', '-b', 'other')
        errs, code, out = run_ps(ns['uci_script'](dict(rp, branch='main'), 'r4'))
        e = ns['uci_parse_out'](out)['error']
        ok('agy#7: local run: a folder on another branch is refused, nothing switched', code == 3 and "'other' checked out, not 'main'" in e
           and run_g2('rev-parse', '--abbrev-ref', 'HEAD').stdout.strip() == 'other', e)
    ns['uci_unity'] = real_unity
    shutil.rmtree(tmp, ignore_errors=True)
else: ok('PowerShell checks skipped (no PowerShell)', True)
staff = J(HERE, '..', '..', '..', 'Panel', 'staff', 'jobs.d', 'unity-ci.json')
sj = json.load(open(staff, encoding='utf-8'))
ok('staff job file: workload unity-ci, tools unity_ci + workloads', sj['jobs'][0]['workload'] == 'unity-ci' and set(sj['jobs'][0]['tools']) >= {'unity_ci', 'workloads'})
print('%d/%d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)

# code-checks workload (Dec 8): Tools\code_checks.py on a fake repo (a lint error, a planted fake secret, a failing test, a
# skipped test, a slow test), the tool-missing paths, and the panel part 94wf_codechecks.py through lbtest (workload entry,
# runner tool, board hold, nightly decision, owner check). Nothing here touches the live hub.
# Run: python Tools\tests\code-checks\t_code_checks.py
import os, sys, json, time, shutil, subprocess, tempfile, importlib.util
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
J = os.path.join
TOOLS = os.path.abspath(J(HERE, '..', '..'))
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)[:300]) if extra and not cond else ''))

spec = importlib.util.spec_from_file_location('code_checks', J(TOOLS, 'code_checks.py'))
cc = importlib.util.module_from_spec(spec); spec.loader.exec_module(cc)
HAVE_GIT = bool(shutil.which('git'))
# planted values are built here so this file itself holds no matching text
AWS = 'AKIA' + 'Q7XK2M9PLR4TWZ8B'
GHP = 'ghp_' + 'a8F3kL0pQ2rS7tU1vW4xY6zB9cD5eG' + 'h2Jm9N'
HIDDEN = 'sk-' + 'ant-' + 'Zq81Lm2Vx93Kp7Rt4Wy6'          # in files the scan must skip


def w(root, rel, text):
    p = J(root, *rel.split('/')); os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8', newline='') as f: f.write(text)


def fake_repo(slow=False):
    root = tempfile.mkdtemp(prefix='cc_fake_')
    os.makedirs(J(root, 'Tools'), exist_ok=True); shutil.copy(J(TOOLS, 'run_all_tests.py'), J(root, 'Tools', 'run_all_tests.py'))
    w(root, 'Tools/good.py', 'import os\nprint(os.sep)\n')
    w(root, 'Tools/broken.py', 'def f(:\n    pass\n')                                     # the lint error
    w(root, 'Panel/settings_demo.py', 'API = "%s"\nGH = "%s"\nOK = "sk-ant-not-a-real-sample"\n' % (AWS, GHP))
    w(root, 'Panel/panel-config.json', '{"key": "%s"}' % HIDDEN)
    w(root, 'Panel/remote.json', '{"key": "%s"}' % HIDDEN)
    w(root, 'Panel/nodes.json', '{"key": "%s"}' % HIDDEN)
    w(root, 'Keys/hub.txt', HIDDEN + '\n')
    w(root, 'Tools/tests/skip-in-run-all.txt', 'demo/t_skipme.py   # needs a robot arm\n')
    w(root, 'Tools/tests/demo/t_pass.py', "import os\nopen('ran-here.txt','w').write(os.environ.get('LOCALAI_ROOT',''))\nprint('PASS one')\n")
    w(root, 'Tools/tests/demo/t_fail.py', "print('FAIL two: the answer was wrong')\nraise SystemExit(1)\n")
    w(root, 'Tools/tests/demo/t_skipme.py', "raise SystemExit(1)\n")
    if slow: w(root, 'Tools/tests/demo/t_zslow.py', "import time\ntime.sleep(120)\n")
    w(root, 'untracked_secret.py', 'K = "%s"\n' % AWS)                                       # not added to git
    if HAVE_GIT:
        subprocess.run(['git', 'init', '-q'], cwd=root, capture_output=True)
        files = [l for l in subprocess.run(['git', 'ls-files', '-o'], cwd=root, capture_output=True, text=True).stdout.split('\n') if l and l != 'untracked_secret.py']
        subprocess.run(['git', 'add', '-f', '--'] + files, cwd=root, capture_output=True)
    return root


# ---------------------------------------------------------------- 1. the checker on a fake repo (no ruff / pyflakes / pip-audit forced)
real_tools = cc.tools
cc.tools = lambda: {'ruff': False, 'pyflakes': False, 'pip-audit': False, 'git': HAVE_GIT}
repo = fake_repo()
out = J(tempfile.mkdtemp(prefix='cc_out_'), 'report.json')
import io, contextlib
buf = io.StringIO()
with contextlib.redirect_stdout(buf): code = cc.main(['--repo', repo, '--out', out, '--test-limit-min', '3'])
rep = json.load(open(out, encoding='utf-8')); txt = open(out, encoding='utf-8').read() + buf.getvalue()
ch = rep['checks']
ok('exit code 1 when something is red', code == 1, code)
ok('lint: compile check used and said so', ch['lint']['tool'] == 'py_compile' and 'compile check' in ch['lint']['summary'], ch['lint']['summary'])
ok('lint: the broken file is an error', ch['lint']['state'] == 'red' and any(i['file'] == 'Tools/broken.py' and i['level'] == 'error' for i in ch['lint']['items']), ch['lint']['items'])
if HAVE_GIT:
    ok('tests: one failed, one passed, the skip list honored', ch['tests']['state'] == 'red' and ch['tests']['counts'].get('failed') == 1
       and ch['tests']['counts'].get('passed') == 1 and not any('skipme' in i['test'] for i in ch['tests']['items']), ch['tests'])
    ok('tests: the failing test says why', any(not i['ok'] and 'answer was wrong' in i['why'] for i in ch['tests']['items']), ch['tests']['items'])
    ok('tests: the skipped test is listed with its reason', ch['tests'].get('skipped') and ch['tests']['skipped'][0]['why'] == 'needs a robot arm')
    ok('tests: ran in a throw-away copy (nothing written in the repo)', not os.path.exists(J(repo, 'Tools', 'tests', 'demo', 'ran-here.txt'))
       and not os.path.isdir(J(repo, 'Logs')), os.listdir(repo))
    ok('tests: the full log is kept next to the report', ch['tests'].get('log') and os.path.isfile(ch['tests']['log']))
    sec = ch['secrets']
    ok('secrets: both planted values found', sec['state'] == 'red' and {i['rule'] for i in sec['items']} >= {'AWS access key', 'GitHub token'}, sec['items'])
    ok('secrets: values are masked (not in the report or the printout)', AWS not in txt and GHP not in txt and AWS[4:] not in txt, '')
    ok('secrets: file:line + rule + masked', all(set(i) == {'file', 'line', 'rule', 'masked'} and '*' in i['masked'] for i in sec['items']), sec['items'])
    ok('secrets: a word-like sample is not flagged', not any(i['line'] == 3 for i in sec['items']), sec['items'])
    ok('secrets: Keys\\, panel-config/remote/nodes.json skipped', HIDDEN not in txt and not any(i['file'].lower().startswith('keys/') or i['file'].endswith(('panel-config.json', 'remote.json', 'nodes.json')) for i in sec['items'])
       and sec['counts']['skipped'] == 4, sec['counts'])
    ok('secrets: untracked files are not scanned', not any('untracked' in i['file'] for i in sec['items']))
else:
    ok('no git: tests and secrets are grey with a reason', ch['tests']['state'] == 'grey' and ch['secrets']['state'] == 'grey')
ok('deps: pip-audit missing is grey, plainly', ch['deps']['state'] == 'grey' and 'not installed' in ch['deps']['summary'])
ok('missing tools listed with install hints', {m['tool'] for m in rep['missing_tools']} >= {'ruff', 'pyflakes', 'pip-audit'} and all(m['hint'] for m in rep['missing_tools']))
ok('the checker changed nothing in the repo', open(J(repo, 'Tools', 'broken.py')).read() == 'def f(:\n    pass\n')

# time limit
if HAVE_GIT:
    slow = fake_repo(slow=True); out2 = J(os.path.dirname(out), 'r2.json')
    t0 = time.time()
    with contextlib.redirect_stdout(io.StringIO()): cc.main(['--repo', slow, '--out', out2, '--checks', 'tests', '--test-limit-min', '0.15'])
    r2 = json.load(open(out2, encoding='utf-8'))['checks']['tests']
    ok('tests: stopped at the time limit, red, plain words', r2['state'] == 'red' and 'time limit' in r2['summary'] and time.time() - t0 < 60, r2['summary'])
    shutil.rmtree(slow, ignore_errors=True)

# no git at all
r = cc.tests(repo, None, 1, 0, lambda *a: None, None); s = cc.secrets(repo, None, lambda *a: None)
ok('no git: tests and secret scan grey, "needs git"', r['state'] == 'grey' and s['state'] == 'grey' and 'git' in r['summary'] and 'git' in s['summary'])
ok('no test runner: grey', cc.tests(tempfile.mkdtemp(), [], 1, 0, lambda *a: None, None)['state'] == 'grey')

# pyflakes / ruff / pip-audit output parsing (fake tool output). fake(stdout, stderr, code) answers like run() does.
real_run = cc.run
def fake(out, err='', code=0, calls=None):
    def f(cmd, cwd=None, timeout=600, env=None, split=False):
        if calls is not None: calls.append(list(cmd))
        if 'list' in cmd and '--format=freeze' in cmd:
            return (0, 'oldlib==1.0\nfine==2\n-e git+https://x/y#egg=z\n', '') if split else (0, 'oldlib==1.0\nfine==2\n')
        return (code, out, err) if split else (code, out + ('\n' + err if err else ''))
    return f
cc.run = fake("Panel/parts/50_x.py:3:1: undefined name 'J'\nTools/good.py:1:1: 'os' imported but unused\nTools/broken.py:5:1: undefined name 'zz'\n", code=1)
L = cc.lint(repo, ['Tools/good.py', 'Tools/broken.py'], {'pyflakes': True}, lambda *a: None)
ok('pyflakes: parts\' shared names not counted, 1 error + 1 warning', L['tool'] == 'pyflakes' and L['counts']['errors'] == 1 and L['counts']['warnings'] == 1, L)
ruff_out = json.dumps([{'code': 'F401', 'message': 'unused', 'filename': J(repo, 'Tools', 'good.py'), 'location': {'row': 1}},
                       {'code': 'F821', 'message': 'undef', 'filename': J(repo, 'Panel', 'parts', '50_x.py'), 'location': {'row': 2}}])
cc.run = fake(ruff_out)
L = cc.lint(repo, ['Tools/good.py'], {'ruff': True}, lambda *a: None)
ok('ruff: amber on warnings only, parts F821 left out', L['tool'] == 'ruff' and L['state'] == 'amber' and L['counts'] == {'files': 1, 'errors': 0, 'warnings': 1}, L)
cc.run = fake(ruff_out, err='warning: [tool.ruff] section {old} is deprecated]')
L = cc.lint(repo, ['Tools/good.py'], {'ruff': True}, lambda *a: None)
ok('ruff: a warning with ] and } on stderr does not break the JSON', L['state'] == 'amber' and L['counts']['warnings'] == 1, L)
cc.run = fake(json.dumps([{'code': 'invalid-syntax', 'message': 'Expected an expression', 'filename': J(repo, 'Tools', 'broken.py'), 'location': {'row': 1}},
                          {'code': None, 'message': 'SyntaxError: bad', 'filename': J(repo, 'Tools', 'good.py'), 'location': {'row': 2}}]))
L = cc.lint(repo, ['Tools/good.py'], {'ruff': True}, lambda *a: None)
ok('ruff: "invalid-syntax" (newer ruff) and a null code are errors, red', L['state'] == 'red' and L['counts']['errors'] == 2, L)
calls = []
audit = json.dumps({'dependencies': [{'name': 'oldlib', 'version': '1.0', 'vulns': [{'id': 'PYSEC-1', 'fix_versions': ['1.2']}]}, {'name': 'fine', 'version': '2'}]})
seen_req = []
def audit_fake(cmd, cwd=None, timeout=600, env=None, split=False):
    if 'list' in cmd and '--format=freeze' in cmd: return fake('')(cmd, cwd, timeout, env, split)
    calls.append(list(cmd))
    if '-r' in cmd:
        rq = cmd[cmd.index('-r') + 1]; seen_req.append((rq, open(rq, encoding='utf-8').read()))
    return (1, audit, 'WARNING: {cache} [skipped]') if split else (1, audit)
cc.run = audit_fake
D = cc.deps(repo, [], {'pip-audit': True}, lambda *a: None)
ok('pip-audit: a known hole is red with the fix version (stderr noise ignored)', D['state'] == 'red' and D['items'][0]['fix'] == '1.2' and D['counts']['packages'] == 2, D)
ok('pip-audit audits the panel\'s Python: its pip list, --no-deps --disable-pip', calls and '--no-deps' in calls[0] and '--disable-pip' in calls[0]
   and seen_req and seen_req[0][1] == 'oldlib==1.0\nfine==2\n', (calls, seen_req))
ok('pip-audit: the temporary package list is removed', seen_req and not os.path.exists(seen_req[0][0]))
ok('pip-audit: the shown command names the panel\'s Python, not a temp file', D['commands'] and '<pip list of' in D['commands'][0])
cc.run = fake('', err='did not finish', code='timeout')
D = cc.deps(repo, [], {'pip-audit': True}, lambda *a: None)
ok('pip-audit offline / stuck: a plain error, no crash', D['state'] == 'error' and 'internet' in D['summary'], D)
cc.run = real_run; cc.tools = real_tools
ok('--tools prints which tools are here', set(json.loads(subprocess.run([sys.executable, J(TOOLS, 'code_checks.py'), '--tools'], capture_output=True, text=True).stdout)) == {'ruff', 'pyflakes', 'pip-audit', 'git'})
# the Code Inspector's own tools folder (venv) is found first
vd = tempfile.mkdtemp(prefix='cc_venv_'); sd = J(vd, 'Scripts' if os.name == 'nt' else 'bin'); os.makedirs(sd)
exe = J(sd, 'ruff' + ('.exe' if os.name == 'nt' else '')); open(exe, 'w').close()
os.environ['LB_CODECHECKS_VENV'] = vd
try:
    ok('own venv: ruff found there first and used for the command', cc.find_tool('ruff') == exe and cc.tools()['ruff'] and cc.tool_cmd('ruff') == [exe])
finally: os.environ.pop('LB_CODECHECKS_VENV', None); shutil.rmtree(vd, ignore_errors=True)
# the other secret rules and the ignore mark
PK = '-----BEGIN ' + 'RSA PRIVATE KEY-----'
PW = 'password = "' + 'Hq7Zr2Lx9Vm4Pk8Tn3Wc' + '"'
f = cc.scan_text('a.py', 'x = 1\n' + PK + '\n' + PW + '\nk = "' + AWS + '"  # codechecks: ignore\n' + 'password = "changeme_please_1234567"\n')
ok('private key + password rules found; masked; ignore mark and placeholders skipped', [(x['line'], x['rule']) for x in f] == [(2, 'private key'), (3, 'password / key / token in the code')]
   and 'Hq7Z' in f[1]['masked'] and 'Zr2Lx9' not in json.dumps(f), f)

# ---------------------------------------------------------------- 2. the panel part
ns = load()
ok('routes, page script, runner tool, background loop registered', ('GET', '/api/x/codechecks') in ns['EXT']['routes'] and ('POST', '/api/x/codechecks') in ns['EXT']['routes']
   and '/x/codechecks.js' in ns['EXT']['scripts'] and 'codechecks' in ns['EXT']['runner'] and ns['cc_loop'] in ns['EXT']['bg'])
ok('the page script file is there', os.path.isfile(J(ns['HERE'], 'ui', 'x_codechecks.js')))
ok('repo root = the folder above Panel; the tool sits in its Tools', os.path.isfile(ns['CC_TOOL']) and os.path.normcase(ns['CC_REPO']) == os.path.normcase(os.path.dirname(ns['HERE'])))
ns['CC_REPO'] = repo
ns['CC']['tools'] = (time.time() + 9999, {'ruff': False, 'pyflakes': False, 'pip-audit': False, 'git': HAVE_GIT})
lst = {x['id']: x for x in ns['workloads_action']({'action': 'list'})['workloads']}
e = lst.get('code-checks') or {}
ok('workload code-checks listed, kind scan, can start + status', e.get('kind') == 'scan' and e.get('can_start') and e.get('has_status') and e.get('ok'), e)
ok('workload ok() names the missing tools', 'py_compile' in e.get('why', '') and 'pip-audit' in e.get('why', ''), e.get('why'))
ok('missing tools have install hints', {m['tool'] for m in ns['cc_missing']()} >= {'ruff', 'pip-audit'} and all('Install-Code-Check-Tools.bat' in m['hint'] or m['tool'] == 'git' for m in ns['cc_missing']()))
ok('quick goal = no tests; words pick checks', ns['cc_checks_from']('quick') == ['lint', 'deps', 'secrets'] and ns['cc_checks_from']('secrets') == ['secrets'] and ns['cc_checks_from']('') == list(ns['CC_CHECKS']))

# board hold while running
ns['CC'].update(running=True, step='lint', text='compile check')
try:
    holds = ns['cb_panel_holds']()
    ok('while running, the board shows lb-codechecks holding <hub>:cpu', 'lb-codechecks' in holds and holds['lb-codechecks'][0] == [ns['cc_hub_res']()] and holds['lb-codechecks'][0][0].endswith(':cpu'), holds.get('lb-codechecks'))
    ok('a restart waits while it runs', any('code checks' in b for b in ns['ext_busy']()))
    r = ns['cc_start']('t')
    ok('a second start while running returns the running one', r.get('already'), r)
finally: ns['CC'].update(running=False, step='', text='')
ok('idle: no hold', ns['cb_panel_holds']()['lb-codechecks'] == ([], ''))

# a real (quick) run through the workloads runner
r = ns['_wl_runner']({'action': 'start', 'id': 'code-checks', 'goal': 'lint secrets'})
ok('start through the workloads list', r.get('ok') and str(r.get('id', '')).startswith('cc-'), r)
jid = r.get('id'); t0 = time.time()
while ns['CC']['running'] and time.time() - t0 < 120: time.sleep(0.5)
st = ns['_wl_runner']({'action': 'status', 'id': 'code-checks', 'job': jid})
ok('status: done with each check\'s colour', st.get('ok') and st.get('state') == 'done' and 'lint: red' in st.get('text', ''), st)
ok('status: the report file is named', st.get('files') and os.path.isfile(st['files'][0]))
s = ns['_cc_runner']({'action': 'state'})
ok('runner state: last run per check', s.get('ok') and s['per_check']['lint']['state'] == 'red' and 'tests' not in s['per_check'] and not s['running'], s.get('per_check'))
rp = ns['_cc_runner']({'action': 'report'})
ok('runner report: masked findings, no secret value', rp.get('ok') and (not HAVE_GIT or rp['report']['checks']['secrets']['items']) and AWS not in json.dumps(rp) and GHP not in json.dumps(rp))
full = ns['cc_state']()
ok('page state: details, history, nightly, names', full['details'].get('lint', {}).get('items') and full['history'][0]['job'] == jid and 'idle_why' in full['nightly'] and full['names']['tests'])
ok('runner read-only: state/report yes, run no', ns['RUNNER_READ_ONLY']['codechecks']({'action': 'state'}) and ns['RUNNER_READ_ONLY']['codechecks']({'action': 'report'}) and not ns['RUNNER_READ_ONLY']['codechecks']({'action': 'run'}))
ok('unknown action refused plainly', not ns['_cc_runner']({'action': 'fix'}).get('ok'))
ok('unknown job status = failed, plainly', ns['_cc_wl_status']('cc-nope')['state'] == 'failed')


# details per check come from the run each check came from (a quick check after a full run keeps the tests' details)
def fake_run(job, started, checks):
    rp = J(ns['CC_REPORTS'], 'report-%s.json' % job); os.makedirs(ns['CC_REPORTS'], exist_ok=True)
    json.dump({'checks': {c: dict(v, items=v.get('items', [])) for c, v in checks.items()}}, open(rp, 'w', encoding='utf-8'))
    return {'job': job, 'by': 'page', 'why': 'by hand', 'started': started, 'secs': 5, 'report': rp, 'error': '', 'overall': 'red',
            'checks': {c: {'state': v['state'], 'summary': v['summary'], 'counts': {}, 'tool': ''} for c, v in checks.items()}}
saved_hist = ns['cc_history']()
full_run = fake_run('cc-20261201-010000', '2026-12-01 01:00', {'tests': {'state': 'red', 'summary': '1 failed', 'items': [{'test': 'a/t_x.py', 'ok': False}],
                                                                       'skipped': [{'test': 'b', 'why': 'needs Blender'}], 'log': 'L.txt'},
                                                              'lint': {'state': 'green', 'summary': 'ok'}})
quick_run = fake_run('cc-20261201-020000', '2026-12-01 02:00', {'lint': {'state': 'amber', 'summary': '1 warning', 'items': [{'file': 'q.py', 'line': 1}]}})
ns['save_json'](ns['CC_HIST_FILE'], [quick_run, full_run])
st2 = ns['cc_state']()
ok('quick check after a full run: tests details (list, skipped, log) still from the full run', st2['per_check']['tests']['job'] == full_run['job']
   and st2['details']['tests']['items'] and st2['details']['tests']['skipped'] and st2['details']['tests']['log'] == 'L.txt'
   and st2['details']['lint']['items'][0]['file'] == 'q.py', st2['details'])
ok('page state carries the plan for "What runs, exactly"', set(st2['plan']) == set(ns['CC_CHECKS']) and 'throw-away copy' in st2['plan']['tests'])
ns['save_json'](ns['CC_HIST_FILE'], saved_hist)

# old reports are pruned to the newest CC_REPORTS_KEEP; other files are left alone
rd = ns['CC_REPORTS']
for i in range(25): open(J(rd, 'report-cc-20261102-%06d.json' % i), 'w').write('{}')
open(J(rd, 'mine.txt'), 'w').write('x')
ns['cc_prune']()
left = [f for f in os.listdir(rd) if f.startswith('report-cc-20261102')]
ok('prune keeps the newest reports and nothing else is touched', len(left) <= ns['CC_REPORTS_KEEP'] and 'report-cc-20261102-000024.json' in left and os.path.exists(J(rd, 'mine.txt')), len(left))

# heavy runs from the runner / workloads wait for an idle hub; the quick check and the page's own button do not
ns['busy_jobs'] = lambda: ['the asset queue']
r = ns['_cc_runner']({'action': 'run', 'checks': ['lint', 'tests']})
ok('runner: a run with tests while the hub is busy is refused, plainly', not r.get('ok') and 'not now' in r.get('error', '') and 'quick' in r.get('error', ''), r)
r = ns['_cc_runner']({'action': 'run', 'checks': ['lint', 'tests'], 'by': 'page'})
ok('runner cannot pass itself off as the page', not r.get('ok') and 'not now' in r.get('error', ''), r)
r = ns['_wl_runner']({'action': 'start', 'id': 'code-checks', 'goal': 'full'})
ok('workloads start with tests while busy: refused', not r.get('ok') and 'not now' in r.get('error', ''), r)
r = ns['_cc_runner']({'action': 'run', 'checks': ['secrets']})
ok('runner: a quick run (no tests) still starts while busy', r.get('ok') and r.get('id'), r)
t0 = time.time()
while ns['CC']['running'] and time.time() - t0 < 60: time.sleep(0.3)
ns['busy_jobs'] = lambda: []

# a checker that crashes, and one that hangs past the time limit
crash = J(tempfile.mkdtemp(), 'crash.py'); open(crash, 'w').write('import sys\nsys.exit(3)\n')
hang = J(os.path.dirname(crash), 'hang.py'); open(hang, 'w').write('import time\ntime.sleep(120)\n')
real_tool = ns['CC_TOOL']
ns['CC_TOOL'] = crash; ns['cc_start']('page', 'by hand', ['lint']); t0 = time.time()
while ns['CC']['running'] and time.time() - t0 < 30: time.sleep(0.2)
e0 = ns['cc_history']()[0]
ok('checker crash: the run is failed with a plain reason, not hanging', e0['error'] and 'without a report' in e0['error'] and ns['_cc_wl_status'](e0['job'])['state'] == 'failed', e0)
ns['CC_TOOL'] = hang; ns['CFG']['cc_test_limit_min'] = 5; ns['CC_SLACK_MIN'] = -4.95
ns['cc_start']('page', 'by hand', ['lint']); t0 = time.time()
while ns['CC']['running'] and time.time() - t0 < 60: time.sleep(0.3)
e0 = ns['cc_history']()[0]
ok('checker hangs: stopped after the limit, failed, panel free again', 'took longer' in e0['error'] and not ns['CC']['running'] and time.time() - t0 < 40, (e0, time.time() - t0))
ns['CC_TOOL'] = real_tool; ns['CC_SLACK_MIN'] = 30; ns['CFG']['cc_test_limit_min'] = 90

# a night window across midnight counts as one night
ns['CFG'].update(cc_from=22, cc_to=5)
d0 = time.mktime(time.strptime('2026-12-01 22:05', '%Y-%m-%d %H:%M'))
ns['save_json'](ns['CC_HIST_FILE'], [{'job': 'cc-n', 'why': 'nightly', 'started': '2026-12-01 22:05', 'checks': {}}] + saved_hist)
ok('22:05 run, then 01:00 the same night: already ran', ns['cc_ran_today'](d0 + 3 * 3600))
ok('the next evening at 22:30: a new night', not ns['cc_ran_today'](d0 + 24 * 3600 + 25 * 60))
ns['CFG'].update(cc_from=1, cc_to=6)
ok('1-6 window: night = the calendar day', ns['cc_night_of'](time.mktime(time.strptime('2026-12-02 03:00', '%Y-%m-%d %H:%M'))) == '2026-12-02')
ns['save_json'](ns['CC_HIST_FILE'], saved_hist)

# owner check on the page's POST
ns['_f_bind'] = lambda h, b, p: None; ns['is_owner'] = lambda: False
ok('only the owner can start a run from the page', ns['_cc_post'](None, {'action': 'run'}).get('_status') == 403 and ns['_cc_post'](None, {'action': 'state'}).get('ok'))
ns['is_owner'] = lambda: True
ns['save_json'] = lambda p, d, _real=ns['save_json']: None if p == ns['CFG_FILE'] else _real(p, d)
r = ns['_cc_post'](None, {'action': 'settings', 'nightly': True, 'from': 22, 'to': 5, 'test_limit_min': 9999})
ok('settings: hours and a clamped time limit', r.get('ok') and r['nightly'] == {'on': True, 'from': 22, 'to': 5, 'test_limit_min': 600}, r)

# nightly window and decision
ok('window 22-5 wraps midnight', ns['cc_in_window'](23) and ns['cc_in_window'](2) and not ns['cc_in_window'](5) and not ns['cc_in_window'](12))
ns['CFG'].update(cc_from=1, cc_to=6)
ok('window 1-6', ns['cc_in_window'](1) and not ns['cc_in_window'](0) and not ns['cc_in_window'](6))
started = []
ns['cc_start'] = lambda by='page', why='', checks=None: started.append(why) or {'id': 'x'}
ns['CFG']['cc_nightly'] = False
ok('nightly off: nothing starts', ns['cc_nightly_tick']() == 'nightly runs are switched off' and not started)
ns['CFG']['cc_nightly'] = True; ns['cc_in_window'] = lambda hour=None: False
ok('outside the hours: nothing starts', ns['cc_nightly_tick']() == 'outside the nightly hours' and not started)
ns['cc_in_window'] = lambda hour=None: True; ns['busy_jobs'] = lambda: ['the night shift (a story)']; ns['CC']['last_try'] = 0
d = ns['cc_nightly_tick']()
ok('hub busy: waits and says why', d.startswith('waiting: the hub is busy') and not started, d)
ok('looks again only after 10 min', ns['cc_nightly_tick']() == 'waiting to look again')
ns['busy_jobs'] = lambda: []; ns['image_work_waiting'] = lambda: 0; ns['CC']['last_try'] = 0
ns['cb_chat_holder'] = lambda res: {'chat': 'some-chat', 'doing': 'tests'} if res.endswith(':cpu') else None
d = ns['cc_nightly_tick']()
ok('a chat holding the hub cpu on the board: waits', 'holds' in d and not started, d)
ns['cb_chat_holder'] = lambda res: None; ns['image_work_waiting'] = lambda: 0; ns['CC']['last_try'] = 0
ok('idle inside the hours: starts the nightly run', ns['cc_nightly_tick']() == 'started' and started == ['nightly'])
h = ns['cc_history'](); h[0]['why'] = 'nightly'; h[0]['started'] = time.strftime('%Y-%m-%d %H:%M'); ns['save_json'](ns['CC_HIST_FILE'], h)
ok('once a night', ns['cc_nightly_tick']() == 'already ran tonight')

# tool missing in the panel
ns['CC_TOOL'] = J(tempfile.mkdtemp(), 'nope.py')
lst = {x['id']: x for x in ns['workloads_list']()}
ok('code_checks.py missing: workload not ok, start refused, no crash', not lst['code-checks']['ok'] and 'missing' in lst['code-checks']['why']
   and not ns['_wl_runner']({'action': 'start', 'id': 'code-checks'}).get('ok'))

# staff job file
sj = json.load(open(J(ns['HERE'], 'staff', 'jobs.d', 'code-checks.json'), encoding='utf-8'))
jb = sj['jobs'][0]
ok('staff job: Code Inspector, tools + workload', jb['title'] == 'Code Inspector' and jb['workload'] == 'code-checks' and 'codechecks' in jb['tools'] and 'workloads' in jb['tools']
   and sj['departments'][0]['id'] == jb['dept'])
ok('new top-level names use the cc_ prefix', all(n.startswith(('cc_', 'CC', '_cc')) for n in ('cc_state', 'CC_DIR', '_cc_runner')))

shutil.rmtree(repo, ignore_errors=True)
print('%d/%d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)

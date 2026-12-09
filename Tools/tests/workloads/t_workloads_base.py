# glia-plugins (Dec 8): the workloads list (94w_workloads.py) and Glia plugin runners (Tools\Glia-Runners\<runner>.ps1).
# Run: python Tools\tests\workloads\t_workloads_base.py
import os, sys, json, zipfile, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
J = os.path.join
ns = load()
ok('workloads route + runner tool registered', ('GET', '/api/x/workloads') in ns['EXT']['routes'] and 'workloads' in ns['EXT']['runner'])
ns['workload_add']({'id': 'zz-test', 'name': 'Test', 'what': 'a test', 'kind': 'scan', 'ok': lambda: (True, ''),
                    'start': lambda goal, by: {'id': 'job1', 'text': 'started ' + goal},
                    'status': lambda jid: {'state': 'done', 'text': jid, 'files': []}})
ns['workload_add']({'id': 'zz-watch', 'name': 'Watch', 'ok': lambda: (False, 'no tool')})
ns['workload_add']({'id': 'zz-boom', 'name': 'Boom', 'ok': lambda: 1 / 0})
ns['workload_add']({'id': 'zz-notready', 'name': 'Not ready', 'ok': lambda: (False, 'no PC has the tool'), 'start': lambda g, by: {'id': 'x'}})
ns['workload_add']({'id': 'zz-err', 'name': 'Err', 'ok': lambda: (True, ''), 'start': lambda g, by: {'ok': False, 'error': 'bad goal'}})
lst = {w['id']: w for w in ns['workloads_action']({'action': 'list'})['workloads']}
ok('list shows each entry with its ok() answer', lst['zz-test']['ok'] and not lst['zz-watch']['ok'] and lst['zz-watch']['why'] == 'no tool')
ok('a crashing ok() is reported, not raised', not lst['zz-boom']['ok'] and 'check failed' in lst['zz-boom']['why'])
r = ns['_wl_runner']({'action': 'start', 'id': 'zz-test', 'goal': 'go'})
ok('start runs the entry', r.get('ok') and r.get('id') == 'job1' and r.get('text') == 'started go', r)
r = ns['_wl_runner']({'action': 'status', 'id': 'zz-test', 'job': 'job1'})
ok('status runs the entry', r.get('ok') and r.get('state') == 'done', r)
r = ns['_wl_runner']({'action': 'start', 'id': 'zz-watch'})
ok('a watch-only / not-ready workload refuses start plainly', not r.get('ok') and 'nothing to start' in r.get('error', ''), r)
r = ns['_wl_runner']({'action': 'start', 'id': 'nope'})
r = ns['_wl_runner']({'action': 'start', 'id': 'zz-notready'})
ok('start refused while ok() says no, with its reason', not r.get('ok') and 'no PC has the tool' in r.get('error', ''), r)
r = ns['_wl_runner']({'action': 'start', 'id': 'zz-err'})
ok('an entry answering ok False keeps it', r.get('ok') is False and r.get('error') == 'bad goal', r)
try: ns['workload_add']({'id': 'Bad Id!', 'ok': lambda: True}); bad = False
except ValueError: bad = True
ok('a bad workload id is refused', bad)
ok('GET /api/x/workloads lists them', any(w['id'] == 'zz-test' for w in ns['EXT']['routes'][('GET', '/api/x/workloads')](None, {})['workloads']))
ok('status is read-only for the runner', ns['RUNNER_READ_ONLY']['workloads']({'action': 'status'}))
r = ns['_wl_runner']({'action': 'start', 'id': 'nope'})
ok('unknown id refused', not r.get('ok') and 'no workload' in r.get('error', ''))
ns['workload_add']({'id': 'zz-test', 'name': 'Again', 'ok': lambda: (True, '')})
ok('same id replaces', len([w for w in ns['WORKLOADS'] if w['id'] == 'zz-test']) == 1)
ok('start is a write, list/status are read-only for the runner', ns['RUNNER_READ_ONLY']['workloads']({'action': 'list'}) and not ns['RUNNER_READ_ONLY']['workloads']({'action': 'start'}))
# ---- plugin runners
ns['GLIA_PLUGIN_DIR'] = plug = tempfile.mkdtemp(prefix='glplug_'); made = []   # never the repo's own folder
os.makedirs(plug, exist_ok=True)
for f in ('zz-plugtest.ps1', 'zz-plugtest.py'):
    p = J(plug, f)
    if not os.path.exists(p): open(p, 'w').write('# test'); made.append(p)
try:
    ok('a plugin runner file is a known runner', 'zz-plugtest' in ns['glia_runner_names']() and 'test-hello' in ns['glia_runner_names']())
    rdir = ns['GLIA_RECIPES']; rp = J(rdir, 'zz-plugtest.json')
    json.dump({'title': 'plug', 'runner': 'zz-plugtest', 'heat': 'light', 'split': {'by': 'none'}}, open(rp, 'w')); made.append(rp)
    ok('a recipe on a plugin runner loads', 'zz-plugtest' in ns['glia_recipes']())
    seen = []
    ns['GLIA_PACK_HOOKS']['zz-plugtest'] = lambda part, job, jj, z, pc: (seen.append(pc), jj.update(extra=7))
    ns['GLIA_PACKS'] = tempfile.mkdtemp()
    part = {'name': 'p1', 'args': {}, 'inputs': []}; job = {'id': 'j1', 'runner': 'zz-plugtest', 'params': {}, 'files': {}}
    ns['glia_job_dir'] = lambda job: tempfile.mkdtemp()
    import shutil; os.makedirs(ns['TOOLS'], exist_ok=True); shutil.copy(J(HERE, '..', '..', 'Glia-Worker.ps1'), J(ns['TOOLS'], 'Glia-Worker.ps1'))
    path = ns['glia_pack'](part, job, 'tok1', 'PC1')
    z = zipfile.ZipFile(path); names = z.namelist(); jj = json.loads(z.read('job.json'))
    ok('the pack carries the plugin files', 'tools/runners/zz-plugtest.ps1' in names and 'tools/runners/zz-plugtest.py' in names, names)
    ok('the pack hook adds job.json fields', jj.get('extra') == 7 and seen == ['PC1'])
    z.close()
    GL = ns['GL']; ns['NODES']['n1'] = {'ip': '10.0.0.5'}
    GL['caps']['PC1'] = {'base': 'D:\\G', 'ffmpeg': 'D:\\ff\\ffmpeg.exe', 'blender': 'C:\\B\\blender.exe'}
    GL['jobs']['j2'] = {'id': 'j2', 'runner': 'zz-plugtest', 'params': {}, 'files': {}, 'needs': ['ffmpeg']}
    GL['parts']['p2'] = {'job': 'j2', 'name': 'p2', 'args': {}, 'inputs': [], 'pc': 'PC1', 'nid': 'n1', 'token': 'tok2', 'state': 'sending'}
    seen_ps = []
    ns['node_run'] = lambda who, script, *a, **k: (seen_ps.append(script), {'ok': True})[1]
    ns['_bh_my_ip'] = lambda ip: '10.0.0.1'
    ns['glia_handout']('p2', 'tok2')
    ok('a plugin runner that needs ffmpeg gets the PC\'s ffmpeg', seen_ps and 'ffmpeg.exe' in seen_ps[0], (seen_ps[0][-400:] if seen_ps else GL['parts']['p2']))
finally:
    for p in made:
        try: os.remove(p)
        except OSError: pass
w = open(J(HERE, '..', '..', 'Glia-Worker.ps1'), encoding='utf-8').read()
ok('the worker runs tools\\runners\\<runner>.ps1 for an unknown runner', 'Run-Plugin $jj $out' in w and "runners\\" in w)
print('%d/%d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)

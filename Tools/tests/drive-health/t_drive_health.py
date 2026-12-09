# drive-health (Dec 8): parts\94we_drivehealth.py on the real panel functions, temp folders, fake heartbeats, node_run and the
# hub's PowerShell faked with canned answers (healthy, failing, smartctl missing, offline / paused PCs).
# Run: python Tools\tests\drive-health\t_drive_health.py          (DH_LIVE=1 also runs the read-only script on this PC once)
import os, sys, json, time, subprocess, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)[:300]) if extra and not cond else ''))
J = os.path.join
ns = load()
CFG, NODES, DH = ns['CFG'], ns['NODES'], ns['DH']
HUB = ns['dh_hub']()

# ---- canned answers (the shape DH_PS prints)
def disk(num, model, serial, media='SSD', health='Healthy', **kw):
    d = {'num': str(num), 'model': model, 'serial': serial, 'media': media, 'bus': 'NVMe' if 'NVMe' in model else 'SATA', 'size_gb': 1000,
         'health': health, 'op': 'OK', 'rel': False, 'temp': None, 'temp_max': None, 'wear': None, 'read_unc': None, 'write_unc': None, 'hours': None}
    d.update(kw); return d
def ata(serial, model, passed=True, temp=35, hours=9000, realloc=0, pending=0, unc=0, wear_left=None, exit=0, thresh_fail=False):
    at = [{'id': 5, 'name': 'Reallocated_Sector_Ct', 'value': 100, 'worst': 100, 'thresh': 10, 'raw': realloc},
          {'id': 197, 'name': 'Current_Pending_Sector', 'value': 100, 'worst': 100, 'thresh': 0, 'raw': pending},
          {'id': 198, 'name': 'Offline_Uncorrectable', 'value': 100, 'worst': 100, 'thresh': 0, 'raw': unc}]
    if wear_left is not None: at.append({'id': 177, 'name': 'Wear_Leveling_Count', 'value': wear_left, 'worst': wear_left, 'thresh': 0, 'raw': 1234})
    if thresh_fail: at.append({'id': 1, 'name': 'Raw_Read_Error_Rate', 'value': 5, 'worst': 5, 'thresh': 6, 'raw': 0})
    return {'dev': '/dev/sda', 'type': 'ata', 'exit': exit, 'msgs': [], 'model': model, 'serial': serial, 'passed': passed, 'temp': temp, 'hours': hours, 'attrs': at, 'nvme': None}
def nvme(serial, model, used=3, media_errors=0, crit=0, spare=100, temp=41):
    return {'dev': '/dev/sdb', 'type': 'nvme', 'exit': 0, 'msgs': [], 'model': model, 'serial': serial, 'passed': True, 'temp': temp, 'hours': 1200, 'attrs': [],
            'nvme': {'used': used, 'media_errors': media_errors, 'crit': crit, 'spare': spare, 'spare_th': 10, 'temp': temp}}
def answer(pc, disks, smart, sc=r'C:\Program Files\smartmontools\bin\smartctl.exe', admin=True):
    return json.dumps({'v': 1, 'pc': pc, 'admin': admin, 'disks': disks, 'rel_error': '' if admin else 'Access to a CIM resource was not available to the client.',
                       'smartctl': sc, 'smart_error': '', 'smart': smart})

HEALTHY = answer(HUB, [disk(0, 'Samsung SSD 980 PRO NVMe 1TB', '0025_3881_91B0_ABCD.', media='SSD'), disk(1, 'WDC WD40EFRX-68N32N0', 'WD-WCC7K1234567', media='HDD')],
                 [nvme('S5GXNX0R123456', 'Samsung SSD 980 PRO NVMe 1TB'), ata('WD-WCC7K1234567', 'WDC WD40EFRX-68N32N0', wear_left=None)])
FAILING = answer('PC1', [disk(0, 'ST2000DM008-2FR102', 'ZFL1ABCD', media='HDD', health='Unhealthy'), disk(1, 'Crucial MX500', '2045E1234567', media='SSD'),
                         disk(2, 'Old Seagate', 'ZA9OLD01', media='HDD')],
                 [ata('ZFL1ABCD', 'ST2000DM008-2FR102', passed=False, temp=63, realloc=8, pending=3, unc=2, exit=8),
                  ata('2045E1234567', 'Crucial MX500', wear_left=8, temp=45), ata('ZA9OLD01', 'Old Seagate', realloc=4, temp=38)])
NOSMART = answer('PC2', [disk(0, 'KINGSTON SA400S37240G', '50026B7782ABCDEF', media='SSD')], [], sc='', admin=False)

# ---- fake PCs: PC1 failing, PC2 no smartctl, PC3 offline, PC4 paused (Unity running)
def beat(name, **kw):
    b = {'name': name, 'neuron': '2.16.0', 'roles': [], 'hw': {'cpu': 5, 'ram_total': 32, 'ram_used': 8}}; b.update(kw); return b
NODES['n1'] = {'beat': beat('PC1'), 't': time.time(), 'ip': '10.0.0.1'}
NODES['n2'] = {'beat': beat('PC2'), 't': time.time(), 'ip': '10.0.0.2'}
NODES['n3'] = {'beat': beat('PC3'), 't': time.time() - 3600, 'ip': '10.0.0.3'}
NODES['n4'] = {'beat': beat('PC4', roles=[{'role': 'chat', 'state': 'paused', 'note': 'Stopped to free the GPU: Unity.exe is running.'}]), 't': time.time(), 'ip': '10.0.0.4'}
ns['nodes_saved'] = lambda: {k: {'approved': True} for k in ('n1', 'n2', 'n3', 'n4')}
ns['node_is_phone'] = lambda nid: False
CALLS = []
def fake_run(who, script, timeout=120, wait=150):
    CALLS.append((who, script))
    if who == 'PC1': return {'ok': True, 'out': 'noise\n' + FAILING, 'cid': 'r1'}
    if who == 'PC2': return {'ok': True, 'out': NOSMART, 'cid': 'r2'}
    raise RuntimeError('%s is offline.' % who)
ns['node_run'] = fake_run
HUBCALLS = []
ns['powershell'] = lambda script, timeout=25: (HUBCALLS.append(script), HEALTHY)[1]

# ---- registration
ok('route, page script and runner tool registered', ('GET', '/api/x/drivehealth') in ns['EXT']['routes'] and ('POST', '/api/x/drivehealth') in ns['EXT']['routes']
   and '/x/drivehealth.js' in ns['EXT']['scripts'] and 'drivehealth' in ns['EXT']['runner'])
w = ns['workload_get']('drive-health')
ok('workload entry: id drive-health, kind drives, ok/start/status', w and w['kind'] == 'drives' and callable(w['ok']) and callable(w['start']) and callable(w['status']))
ok('the page script file exists', os.path.isfile(J(ns['HERE'], 'ui', 'x_drivehealth.js')))
sj = json.load(open(J(HERE, '..', '..', '..', 'Panel', 'staff', 'jobs.d', 'drive-health.json'), encoding='utf-8'))
job = sj['jobs'][0]
ok('staff job: Drive Health Watcher, workload drive-health, tools drivehealth + workloads', job['title'] == 'Drive Health Watcher' and job['workload'] == 'drive-health'
   and job['tools'] == ['drivehealth', 'workloads'] and job['dept'] == 'operations' and sj['departments'][0]['id'] == 'operations')

# ---- the script is read only
ps = ns['DH_PS']
bad = [x for x in ('Remove-', 'Set-', 'New-Item', 'Out-File', 'Add-Content', 'Install-', 'Format-', 'Clear-', 'Initialize-', 'Repair-', 'Optimize-', 'Invoke-WebRequest',
                   "'-s'", "'-t'", '--smart=', 'Start-Process') if x in ps]
ok('DH_PS has no command that writes, installs or changes anything', not bad, bad)
ok('DH_PS uses Get-PhysicalDisk, Get-StorageReliabilityCounter and smartctl --scan / -A -H -j', all(x in ps for x in ('Get-PhysicalDisk', 'Get-StorageReliabilityCounter', '--scan', "'-A', '-H'", "'-j'")))
ok('DH_PS fits node_run (20,000 characters)', len(ps) < 20000, len(ps))
if os.name == 'nt':
    p = subprocess.run(['powershell.exe', '-NoProfile', '-Command', '$e = $null; $t = $null; [void][System.Management.Automation.Language.Parser]::ParseInput([Console]::In.ReadToEnd(), [ref]$t, [ref]$e); $e.Count'],
                       input=ps, capture_output=True, text=True, timeout=60)
    ok('DH_PS parses in PowerShell with no errors', p.stdout.strip() == '0', p.stdout + p.stderr)

# ---- parsing and judging (canned answers)
hd = ns['dh_parse'](ns['dh_json_out'](HEALTHY), HUB)
ok('healthy: two drives, both matched to smartctl (NVMe by model, HDD by serial)', len(hd) == 2 and all('smartctl' in d['sources'] for d in hd), hd)
lv = [ns['dh_judge'](d)[0] for d in hd]
ok('healthy: both green', lv == ['ok', 'ok'], lv)
ok('healthy: NVMe wear and temperature read', hd[0]['wear'] == 3 and hd[0]['temp'] == 41 and hd[1]['realloc'] == 0)
fd = ns['dh_parse'](ns['dh_json_out'](FAILING), 'PC1')
l0, w0 = ns['dh_judge'](fd[0])
txt0 = ' '.join(t for _, t in w0)
ok('failing: Unhealthy + SMART failing + pending + hot = red with plain words', l0 == 'bad' and 'Unhealthy' in txt0 and 'self-check' in txt0 and 'pending' in txt0 and 'Very hot: 63 C' in txt0, txt0)
l1, w1 = ns['dh_judge'](fd[1])
ok('failing: worn 92% = red (red line 90%)', l1 == 'bad' and any('Worn 92%' in t for _, t in w1), w1)
l2, w2 = ns['dh_judge'](fd[2])
ok('steady reallocated sectors (no history) = amber, "not rising"', l2 == 'warn' and 'Not rising' in w2[0][1], w2)
CFG['dh_wear_bad'] = 95
ok('the wear red line is a setting (92% at a 95% red line = amber)', ns['dh_judge'](fd[1])[0] == 'warn')
CFG.pop('dh_wear_bad')
x = dict(fd[1], failing_attrs=['Raw_Read_Error_Rate'], wear=10)
ok('an attribute under the maker\'s threshold = red', ns['dh_judge'](x)[0] == 'bad')
x = dict(hd[0], nvme={'used': 3, 'media_errors': 0, 'crit': 4, 'spare': 5, 'spare_th': 10, 'temp': 40})
ok('NVMe critical warning / spare low = red', ns['dh_judge'](x)[0] == 'bad' and len(ns['dh_judge'](x)[1]) == 2)
ok('no details at all = grey "unknown"', ns['dh_judge']({'health': '', 'details': False})[0] == 'unknown')
ok('only Windows health (no smartctl, no admin) = green when Healthy', ns['dh_judge'](ns['dh_parse'](ns['dh_json_out'](NOSMART), 'PC2')[0])[0] == 'ok')
try: ns['dh_json_out']('Access denied'); ok('garbage answer raises', False)
except RuntimeError as e: ok('garbage answer raises plain words', 'no answer' in str(e))
op = ns['_dh_smart_fields']({'exit': 2, 'attrs': [], 'nvme': None, 'passed': None})
ok('smartctl that could not open the drive (no admin) is said so, not counted', op['open_failed'])

# ---- trend: rising counts go red and stay red for a week
key = fd[0]['key']
DH['disks'][key] = {'pc': 'PC1', 'model': 'x', 'serial': 'ZFL1ABCD', 'points': [{'t': time.time() - 2 * 86400, 'd': '2026-12-06', 'realloc': 2, 'pending': 0, 'unc': 0, 'health': 'Healthy'}]}
oldk = fd[2]['key']
DH['disks'][oldk] = {'pc': 'PC1', 'model': 'x', 'serial': 'ZA9OLD01', 'points': [{'t': time.time() - 3 * 86400, 'd': '2026-12-05', 'realloc': 4, 'pending': 0, 'unc': 0, 'health': 'Healthy'}]}
rec = ns['dh_record']('PC1', ns['dh_json_out'](FAILING))
r0 = [d for d in rec if d['key'] == key][0]; r2 = [d for d in rec if d['key'] == oldk][0]
ok('reallocated 2 -> 8 in two days = "up from 2 since ..." (red)', r0['level'] == 'bad' and any('up from 2 since 2026-12-06' in t for t in r0['why']), r0['why'])
ok('reallocated 4 -> 4 = amber, not rising', r2['level'] == 'warn' and any('Not rising' in t for t in r2['why']), r2['why'])
ok('a trend point was added (changed counts get their own point)', len(DH['disks'][key]['points']) == 2)
ns['dh_record']('PC1', ns['dh_json_out'](FAILING))
ok('a second check within 6 h with the same numbers replaces the last point', len(DH['disks'][key]['points']) == 2)
rec = ns['dh_record']('PC1', ns['dh_json_out'](FAILING))
ok('...and the rise stays red (compared with the oldest point of the week)', [d for d in rec if d['key'] == key][0]['level'] == 'bad')

# ---- skipping
ok('offline PC skipped', ns['dh_skip_why']('n3', 'PC3') == 'offline')
ok('paused PC skipped and said why', 'paused' in ns['dh_skip_why']('n4', 'PC4'))
ok('the hub is never skipped', ns['dh_skip_why'](None, HUB) == '')
NODES['n1']['beat']['hw']['cpu'] = 90
ok('nightly: a busy PC waits ("tried again later tonight"); a button check does not', 'later tonight' in ns['dh_skip_why']('n1', 'PC1', True) and ns['dh_skip_why']('n1', 'PC1') == '')
NODES['n1']['beat']['hw']['cpu'] = 5
_gbh = ns['glia_board_holder']; ns['glia_board_holder'] = lambda name, *a, **k: 'kc-build holds pc2:cpu on the board' if name == 'PC2' else ''
ok('a PC a chat holds on the Callosum board is skipped and named', 'kc-build' in ns['dh_skip_why']('n2', 'PC2'))
ns['glia_board_holder'] = _gbh

# ---- a whole check (as the button / workload runs it)
CALLS.clear(); HUBCALLS.clear()
run = ns['dh_check'](by='test', wait=60)
ok('check all: done', run['state'] == 'done', run)
ok('check all: the hub ran the script locally, PC1 + PC2 through node_run, offline / paused PCs not asked',
   len(HUBCALLS) == 1 and sorted(c[0] for c in CALLS) == ['PC1', 'PC2'] and all(c[1] == ps for c in CALLS), [c[0] for c in CALLS])
ok('check all: the result names what to act on and what was skipped', 'Act now: PC1' in run['text'] and 'PC3 (offline)' in run['text'] and 'PC4 (paused' in run['text'], run['text'])
st = ns['dh_state']()
ok('state: PC2 listed without smartctl, with the install hint', st['no_smartctl'] == ['PC2'] and 'smartmontools' in [p for p in st['pcs'] if p['name'] == 'PC2'][0]['hint'])
ok('state: PC2 says the details need admin rights', 'normal user' in [p for p in st['pcs'] if p['name'] == 'PC2'][0]['admin_hint'])
ok('state: the hub has smartctl, no hint', [p for p in st['pcs'] if p['name'] == HUB][0]['hint'] == '')
ok('state: PC3 / PC4 shown with why they were skipped', [p for p in st['pcs'] if p['name'] == 'PC3'][0]['state'] == 'offline' and [p for p in st['pcs'] if p['name'] == 'PC4'][0]['state'] == 'skipped')
ok('state: warnings red first, with PC and drive', st['warnings'][0]['level'] == 'bad' and st['warnings'][0]['pc'] == 'PC1' and 'GB' in st['warnings'][0]['drive'])
ok('state: each drive carries its trend', all('trend' in d for p in st['pcs'] for d in p.get('disks') or []))
ns['nodes_saved'] = lambda: {k: {'approved': True} for k in ('n2', 'n3', 'n4')}
gone = [p for p in ns['dh_state']()['pcs'] if p['name'] == 'PC1'][0]
ok('a PC taken off the Neurons page keeps its last answer and trend, marked', gone.get('gone') and all(d.get('trend') for d in gone['disks']), gone.get('now'))
ns['nodes_saved'] = lambda: {k: {'approved': True} for k in ('n1', 'n2', 'n3', 'n4')}
ok('trend file written in Logs\\drive-health.json', os.path.isfile(ns['DH_FILE']) and 'PC1' in json.load(open(ns['DH_FILE']))['pcs'])
ok('the script is only sent with ?script=1', 'script' not in st and ns['_dh_get'](None, {'script': ['1']})['script'].startswith('$ErrorActionPreference'))
ok('nothing is busy after the check', ns['ext_busy']() == [] or not any('drive health' in x for x in ns['ext_busy']()))

# ---- a PC that fails / does not answer
ns['node_run'] = lambda who, script, timeout=120, wait=150: {'cid': 'r', 'ok': False, 'pending': True, 'note': 'No answer after 150 s.'}
r = ns['dh_check_pc']('n1', 'PC1')
ok('no answer in time = error state, last answer kept', r['state'] == 'error' and 'in time' in r['note'] and r.get('disks'))
ns['node_run'] = lambda who, script, timeout=120, wait=150: (_ for _ in ()).throw(RuntimeError('PC1 runs Neuron 1.8; signed commands need 1.9'))
r = ns['dh_check_pc']('n1', 'PC1')
ok('node_run refusing = error with its words, no crash', r['state'] == 'error' and '1.9' in r['note'])
ns['node_run'] = fake_run

# ---- runner tool
rt = ns['EXT']['runner']['drivehealth']; ro = ns['RUNNER_READ_ONLY']['drivehealth']
r = rt({'action': 'state'})
ok('runner state: plain text with PCs, drives and the warnings', r['ok'] and 'ACT NOW' in r['text'] and 'PC1' in r['text'] and r['no_smartctl'] == ['PC2'], r.get('text', '')[:400])
r = rt({'action': 'check', 'pc': 'PC2', 'wait': True})
ok('runner check one PC with wait: done + report', r['ok'] and r['state'] == 'done' and 'report' in r, r)
r = rt({'action': 'check', 'pc': 'NOPE'})
ok('runner check of an unknown PC refused plainly', not r['ok'] and 'No PC called' in r['error'])
r = rt({'action': 'history', 'pc': 'PC1'})
ok('runner history: points per drive', r['ok'] and len(r['disks']) == 3 and all(d['points'] for d in r['disks']))
ok('runner: state / history read only, check is a write', ro({'action': 'state'}) and ro({'action': 'history'}) and not ro({'action': 'check'}))
ok('runner: unknown action refused', not rt({'action': 'format'})['ok'])
ok('workloads runner lists drive-health', any(x['id'] == 'drive-health' and x['kind'] == 'drives' for x in ns['_wl_runner']({'action': 'list'})['workloads']))

# ---- workload entry
okv, why = w['ok']()
ok('workload ok(): ready, names the PCs without smartctl', okv and 'PC2' in why, why)
r = ns['_wl_runner']({'action': 'start', 'id': 'drive-health', 'goal': 'check'})
ok('workload start = check now', r['ok'] and r['id'].startswith('dh'), r)
for _ in range(100):
    if not DH['running']: break
    time.sleep(0.1)
r = ns['_wl_runner']({'action': 'status', 'id': 'drive-health', 'job': r['id']})
ok('workload status: done, the trend file as its file', r['ok'] and r['state'] == 'done' and r['files'] == [ns['DH_FILE']], r)
ok('workload status of an unknown check says so', ns['_wl_runner']({'action': 'status', 'id': 'drive-health', 'job': 'zz'})['state'] == 'failed')

# ---- one check at a time
import threading
gate = threading.Event()
ns['node_run'] = lambda who, script, timeout=120, wait=150: (gate.wait(10), fake_run(who, script))[1]
r1 = ns['dh_check'](by='t'); time.sleep(0.3)
r2 = ns['dh_check'](by='t')
ok('a second check while one runs is not started twice', r2.get('already') and r2['id'] == r1['id'])
ok('while it runs a safe restart waits for it', any('drive health' in x for x in ns['ext_busy']()))
gate.set()
for _ in range(100):
    if not DH['running']: break
    time.sleep(0.1)
ns['node_run'] = fake_run

# ---- nightly
ns['image_work_waiting'] = lambda: 0           # (the temp test folder itself counts as 2 waiting)
h = time.localtime().tm_hour
CFG['dh_from'], CFG['dh_to'] = (h + 2) % 24, (h + 3) % 24
ok('nightly: nothing due outside the window', ns['dh_night_due']() == [])
CFG['dh_from'], CFG['dh_to'] = h, (h + 1) % 24
DH['night'].clear()
due = [n for _, n in ns['dh_night_due']()]
ok('nightly: inside the window every online PC is due (offline PC3 left out)', HUB in due and 'PC1' in due and 'PC3' not in due, due)
ns['image_work_waiting'] = lambda: 2
ok('nightly: waits while pictures / shapes are queued (cluster not idle)', ns['dh_night_due']() == [] and 'waiting' in ns['dh_cluster_idle']())
ns['image_work_waiting'] = lambda: 0
CFG['dh_auto'] = False
ok('nightly: switched off = nothing due', ns['dh_night_due']() == [])
CFG['dh_auto'] = True
run = {'id': 'dhN', 'state': 'running', 'by': 'nightly', 'auto': True, 'started': int(time.time()), 'pcs': [], 'ended': 0, 'plan': due, 'text': ''}
DH['running'] = 'dhN'; DH['runs']['dhN'] = run
ns['_dh_run'](run, ns['dh_night_due']() or [(t, n) for t, n in ns['dh_pcs']() if n in due], True)
left = [n for _, n in ns['dh_night_due']()]
ok('nightly: a checked PC is done for tonight; a paused PC is not started (no run every 5 min)', HUB not in left and 'PC1' not in left and 'PC4' not in left, left)
_roles = NODES['n4']['beat']['roles']; NODES['n4']['beat']['roles'] = []
ok('nightly: ...and is due again once it is no longer paused', 'PC4' in [n for _, n in ns['dh_night_due']()])
NODES['n4']['beat']['roles'] = _roles
nruns = len(DH['runs']); DH['night'].pop('PC2', None)
for _ in range(3):
    ns['node_run'] = lambda who, script, timeout=120, wait=150: (_ for _ in ()).throw(RuntimeError('boom'))
    due2 = [(t, n) for t, n in ns['dh_night_due']() if n == 'PC2']
    if due2:
        r3 = {'id': 'dhE%d' % _, 'state': 'running', 'by': 'nightly', 'auto': True, 'started': int(time.time()) + _, 'pcs': [], 'ended': 0, 'plan': [], 'text': ''}
        with DH['lock']: ns['dh_add_run'](r3)
        ns['_dh_run'](r3, due2, True)
ns['node_run'] = fake_run
ok('nightly: a PC that fails 3 times is left for tomorrow (no retry all night)', 'PC2' not in [n for _, n in ns['dh_night_due']()] and DH['night']['tries:PC2'][1] == 3, DH['night'].get('tries:PC2'))
ok('nightly: the "tries" bookkeeping is not shown as a checked PC', not any(k.startswith('tries:') for k in ns['dh_state']()['night_done']))
for i in range(30):
    with DH['lock']: ns['dh_add_run']({'id': 'dhT%d' % i, 'state': 'done', 'by': 't', 'started': int(time.time()) + 100 + i, 'pcs': [], 'text': ''})
DH['running'] = ''
ok('the runs list is trimmed to 20 (nightly runs too)', len(DH['runs']) == 20)
ok('night key: 3 AM belongs to the evening before', ns['dh_night_key'](time.mktime((2026, 12, 9, 3, 0, 0, 0, 0, -1))) == '2026-12-08')
CFG['dh_from'], CFG['dh_to'] = 22, 4
ok('a window over midnight (10 PM - 4 AM)', ns['dh_in_window'](time.mktime((2026, 12, 9, 1, 0, 0, 0, 0, -1))) and not ns['dh_in_window'](time.mktime((2026, 12, 9, 12, 0, 0, 0, 0, -1))))

# ---- settings (owner only, clamped)
ns['_f_bind'] = lambda *a, **k: None
ns['is_owner'] = lambda: False
ok('settings refused for a non-owner', ns['_dh_post'](None, {'action': 'settings', 'settings': {'dh_from': 1}}).get('_status') == 403)
ns['is_owner'] = lambda: True
r = ns['_dh_post'](None, {'action': 'settings', 'settings': {'dh_from': 30, 'dh_wear_warn': 70, 'dh_auto': False, 'dh_hdd_bad': 5}})
ok('settings saved and clamped (hour 30 -> 23, temp 5 -> 30)', r['ok'] and r['settings']['dh_from'] == 23 and r['settings']['dh_wear_warn'] == 70 and r['settings']['dh_auto'] is False and r['settings']['dh_hdd_bad'] == 30, r)
ok('unknown POST action refused', 'error' in ns['_dh_post'](None, {'action': 'format'}))

# ---- agy review fixes (Dec 8)
NOADMIN = answer('PC5', [disk(0, 'Samsung SSD 870 EVO 1TB', 'S6PNNX0R111111', media='SSD'), disk(1, 'WDC WD20EZRZ', 'WD-WCC4M2222222', media='HDD')],
                 [{'dev': '/dev/sda', 'exit': 2, 'model': '', 'serial': '', 'passed': None, 'temp': None, 'hours': None, 'a': '', 'fail': [], 'nvme': None},
                  {'dev': '/dev/sdb', 'exit': 2, 'model': '', 'serial': '', 'passed': None, 'temp': None, 'hours': None, 'a': '', 'fail': [], 'nvme': None}], admin=False)
na = ns['dh_parse'](ns['dh_json_out'](NOADMIN), 'PC5')
ok('smartctl without admin rights: no phantom drives (2 Windows drives stay 2)', len(na) == 2 and [d['model'] for d in na] == ['Samsung SSD 870 EVO 1TB', 'WDC WD20EZRZ'], [d['model'] for d in na])
ok('...and it is counted for the PC note (2 drives smartctl could not open)', ns['dh_smart_blocked'](ns['dh_json_out'](NOADMIN)) == 2)
V2 = answer('PC6', [disk(0, 'ST4000DM004', 'ZFN0V2V2', media='HDD')],
            [{'dev': '/dev/sda', 'exit': 0, 'model': 'ST4000DM004', 'serial': 'ZFN0V2V2', 'passed': True, 'temp': 39, 'hours': 20000,
              'a': '5:100:10:16;197:100:0:2;198:100:0:0;187:100:0:1', 'fail': ['Spin_Retry_Count'], 'nvme': None}])
v2 = ns['dh_parse'](ns['dh_json_out'](V2), 'PC6')[0]
ok('compact smartctl answer (v2) read: reallocated, pending, uncorrectable, failing attribute', v2['realloc'] == 16 and v2['pending'] == 2 and v2['unc'] == 1 and v2['failing_attrs'] == ['Spin_Retry_Count'], v2)
REL = answer('PC7', [disk(0, 'Samsung SSD 990 PRO NVMe', '0025_38B1', media='SSD', rel=True, temp=74, wear=85, read_unc=0, write_unc=0, hours=9000)], [], sc='', admin=True)
rl = ns['dh_parse'](ns['dh_json_out'](REL), 'PC7')[0]
lv, wy = ns['dh_judge'](rl)
ok('Windows counters only (admin, no smartctl): temperature and wear judged (amber)', rl['details'] and lv == 'warn' and len(wy) == 2, wy)
UNK = answer('PC8', [disk(0, 'USB bridge', 'ABC', media='Unspecified', health='Unknown')], [], sc='', admin=False)
ok('Windows health "Unknown" with no other details = grey, not green', ns['dh_judge'](ns['dh_parse'](ns['dh_json_out'](UNK), 'PC8')[0])[0] == 'unknown')
nok_run = {'id': 'dhX', 'state': 'running', 'by': 't', 'auto': False, 'started': int(time.time()), 'pcs': [], 'ended': 0, 'plan': [], 'text': ''}
with DH['lock']: ns['dh_add_run'](nok_run)
ns['_dh_run'](nok_run, [('n3', 'PC3')], False)
ok('result text: no PC answered says so (not "every drive looks fine", not "1 PCs")', 'Checked 0 PCs.' in nok_run['text'] and 'No PC answered' in nok_run['text'] and 'looks fine' not in nok_run['text'], nok_run['text'])
one = {'id': 'dhY', 'state': 'running', 'by': 't', 'auto': False, 'started': int(time.time()), 'pcs': [], 'ended': 0, 'plan': [], 'text': ''}
with DH['lock']: ns['dh_add_run'](one)
ns['_dh_run'](one, [('n2', 'PC2'), ('n3', 'PC3')], False)
ok('result text: "Checked 1 PC."', one['text'].startswith('Checked 1 PC.'), one['text'])
_sv = ns['nodes_saved']; ns['nodes_saved'] = lambda: dict(_sv(), n7={'approved': True, 'name': 'PC9'})
st9 = [p for p in ns['dh_state']()['pcs'] if p['name'] == 'PC9']
ok('an accepted PC with no heartbeat since the restart is listed as offline, not dropped', st9 and st9[0]['now'] == 'offline' and not st9[0].get('gone'), st9)
ns['nodes_saved'] = _sv
ok('offline / paused shows before the first check too', [p for p in ns['dh_state']()['pcs'] if p['name'] == 'PC4'][0]['now'].startswith('paused'))
saved_pcs = json.load(open(ns['DH_FILE']))['pcs']; DH['pcs'] = {}; DH['disks'] = {}
ns['dh_load']()
ok('restart: dh_load brings back each PC\'s last answer and the trend', set(DH['pcs']) == set(saved_pcs) and DH['disks'] and 'PC1' in DH['pcs'])
ns['_f_bind'] = lambda *a, **k: None; ns['is_owner'] = lambda: True
r = ns['_dh_post'](None, {'action': 'check', 'pc': 'PC2'})
for _ in range(100):
    if not DH['running']: break
    time.sleep(0.1)
ok('POST check (the button) starts a check of that PC', r.get('ok') and r['run']['plan'] == ['PC2'], r)
try:
    stx = ns['st_state']()
    if stx.get('pcs'):
        nm = stx['pcs'][0]['name']; before = stx['pcs'][0].get('paused')
        DH['pcs'][nm] = {'name': nm, 'disks': [{'level': 'bad', 'model': 'X', 'size_gb': 1, 'why': ['test']}]}
        xs = ns['phone_xstatus']()
        ok('real phone_xstatus: the board copy gets the line, the Status page\'s own data is untouched',
           'Drive ACT NOW' in [p for p in xs['pcs'] if p['name'] == nm][0]['paused'] and ns['st_state']()['pcs'][0].get('paused') == before)
        DH['pcs'].pop(nm, None)
except Exception as e: ok('real phone_xstatus ran', False, repr(e))

# ---- the real script with a fake smartctl (Windows only): many drives stay under the Neuron's 12,000-character output cap,
# and smartctl without admin rights adds no drives
if os.name == 'nt':
    fk = tempfile.mkdtemp(prefix='dh_fake_')
    open(J(fk, 'fake_smartctl.py'), 'w').write(r'''import json, os, sys
mode = os.environ.get('DH_FAKE', 'many'); a = sys.argv[1:]
if '--scan' in a: print(json.dumps({'devices': [{'name': '/dev/sd%s' % chr(97 + i), 'type': 'sat'} for i in range(16)]})); sys.exit(0)
if mode == 'noadmin': print(json.dumps({'smartctl': {'exit_status': 2, 'messages': [{'string': 'Read Device Identity failed: Access denied'}]}})); sys.exit(2)
dev = a[-1]; n = ord(dev[-1]) - 97
names = ['Raw_Read_Error_Rate', 'Throughput_Performance', 'Spin_Up_Time', 'Start_Stop_Count', 'Reallocated_Sector_Ct', 'Seek_Error_Rate', 'Seek_Time_Performance',
         'Power_On_Hours', 'Spin_Retry_Count', 'Calibration_Retry_Count', 'Power_Cycle_Count', 'Wear_Leveling_Count', 'Reported_Uncorrect', 'Command_Timeout',
         'Airflow_Temperature_Cel', 'Temperature_Celsius', 'Hardware_ECC_Recovered', 'Reallocated_Event_Count', 'Current_Pending_Sector', 'Offline_Uncorrectable',
         'UDMA_CRC_Error_Count', 'Multi_Zone_Error_Rate', 'Total_LBAs_Written', 'Total_LBAs_Read']
ids = [1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 177, 187, 188, 190, 194, 195, 196, 197, 198, 199, 200, 241, 242]
model = ('Very Long Model Name Hard Disk Drive ' * (14 if mode == 'huge' else 1)) + str(n)
t = [{'id': i, 'name': nm, 'value': 100, 'worst': 100, 'thresh': 6 if i == 1 else 0, 'when_failed': '', 'flags': {'value': 51, 'string': 'POSR-K'},
      'raw': {'value': (n if i == 5 else 0), 'string': str(n if i == 5 else 0)}} for i, nm in zip(ids, names)]
print(json.dumps({'json_format_version': [1, 0], 'smartctl': {'version': [7, 4], 'exit_status': 0}, 'device': {'name': dev, 'type': 'sat'},
                  'model_name': model, 'serial_number': 'FAKESERIAL%04d' % n, 'smart_status': {'passed': True}, 'temperature': {'current': 30 + n},
                  'power_on_time': {'hours': 1000 * n}, 'ata_smart_attributes': {'revision': 16, 'table': t}}))
''')
    open(J(fk, 'smartctl.cmd'), 'w').write('@python "%~dp0fake_smartctl.py" %*\n')
    fps = ps.replace("'D:\\smartmontools\\bin\\smartctl.exe'", "'" + J(fk, 'smartctl.cmd') + "'")
    ok('test hook: the fake smartctl path was put into the script', J(fk, 'smartctl.cmd') in fps)
    for mode in ('many', 'huge', 'noadmin'):
        out = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', fps], capture_output=True, text=True, timeout=600,
                             env=dict(os.environ, DH_FAKE=mode)).stdout.strip()
        try: d = ns['dh_json_out'](out); drv = ns['dh_parse'](d, 'FAKE')
        except Exception as e: d, drv = {}, []; print('   ', mode, repr(e), out[:200])
        smart = [x for x in drv if 'smartctl' in x['sources']]
        if mode == 'many':
            ok('16 SATA drives: the answer stays under 11,000 characters and reads whole (%d chars)' % len(out), len(out) < 11000 and len(smart) == 16 and d.get('trimmed') == ''
               and sorted(x['realloc'] for x in smart) == list(range(16)), (len(out), len(smart), d.get('trimmed')))
        elif mode == 'huge':
            ok('an answer that would be too long is trimmed by the script, still under 11,000 and readable (%s)' % d.get('trimmed'), len(out) < 11000 and d.get('trimmed') in ('attributes', 'smart'), (len(out), d.get('trimmed')))
        else:
            ok('fake smartctl without admin rights: only the real Windows drives, smartctl blocked on 16', d and len(drv) == len(d['disks']) and ns['dh_smart_blocked'](d) == 16, (len(drv), len(d.get('disks') or [])))

# ---- the wall board
ns['_dh_phone_xstatus_before'] = lambda: {'pcs': [{'id': 'n1', 'name': 'PC1', 'paused': ''}, {'id': 'n2', 'name': 'PC2', 'paused': 'paused: Unity'}]}
x = ns['phone_xstatus']()
p1 = x['pcs'][0]; p2 = x['pcs'][1]
ok('board: PC1 tile gets a "Drive ACT NOW" line', p1['paused'].startswith('Drive ACT NOW: ') and p1['drive_warn'][0]['level'] == 'bad', p1)
ok('board: a PC with healthy drives keeps its own line', p2['paused'] == 'paused: Unity')
ns['_dh_phone_extras_before'] = lambda: {'backup': None}
e = ns['phone_extras']()
ok('board extras carry drive_health warnings', e['backup'] is None and e['drive_health']['warnings'][0]['pc'] == 'PC1')

# ---- optional: the real read-only script on this PC once (parser check against a live answer)
if os.environ.get('DH_LIVE') == '1' and os.name == 'nt':
    out = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', ps], capture_output=True, text=True, timeout=180).stdout
    d = ns['dh_json_out'](out); live = ns['dh_parse'](d, HUB)
    ok('LIVE: this PC answered with its drives', len(live) >= 1, out[:300])
    print('   live: admin=%s smartctl=%s drives=%s' % (d.get('admin'), d.get('smartctl') or 'none', ['%s %s %s' % (x['model'], x['health'], ns['dh_judge'](x)[0]) for x in live]))

print('%d/%d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)

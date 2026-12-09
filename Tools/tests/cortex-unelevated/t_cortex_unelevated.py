# t_cortex_unelevated.py - audit A40/A41 (Nov 27): Cortex (Z440) runs as the normal user, drive readings via the admin helper.
# Run: python Tools\tests\cortex-unelevated\t_cortex_unelevated.py   (no admin, no Z440 needed; touches only a temp folder)
import os, sys, json, time, shutil, tempfile, subprocess, importlib.util, re
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
NN = os.path.join(ROOT, 'Neuron', 'Neuron')
FAILS = []
def ok(name, cond, extra=''):
    print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra and not cond else ''))
    if not cond: FAILS.append(name)
def rd(p): return open(os.path.join(NN, p), encoding='utf-8').read()

SSACLI = r'''
Smart HBA H240 in Slot 2 (RAID Mode)
   Slot: 2
   Serial Number: PDNNF0ARH8X0XX
   Controller Status: OK
   Firmware Version: 7.00
   Controller Temperature (C): 51
   Controller Mode: Mixed

   Unassigned

      physicaldrive 1I:1:1
         Port: 1I
         Box: 1
         Bay: 1
         Status: OK
         Drive Type: Unassigned Drive
         Interface Type: Solid State SATA
         Size: 1 TB
         Firmware Revision: 1B6Q
         Serial Number: TESTSERIAL01
         Model: ATA     Samsung SSD 870
         Current Temperature (C): 33
         Maximum Temperature (C): 41
         Disk Name: \\.\PhysicalDrive1
         Mount Points: G:\ 931 GB
'''
WINJ = {'disks': [{'id': 1, 'name': 'Samsung SSD 870', 'serial': 'TESTSERIAL01', 'bus': 'RAID', 'media': 'SSD', 'size': 1000204886016,
                   'health': 'Healthy', 'op': 'OK', 'temp': 33, 'temp_max': 41, 'poh': 1234, 'rerr': 0, 'werr': 0, 'wear': 1,
                   'rcor': 0, 'wcor': 0, 'ssc': None, 'luc': None}],
        'parts': [{'disk': 1, 'letter': 'G'}],
        'vols': [{'letter': 'G', 'label': 'Bay1', 'fs': 'NTFS', 'type': 'Fixed', 'health': 'Healthy', 'size': 1000202039296, 'free': 500101019648}],
        'shares': [{'name': 'Cluster', 'path': 'G:\\Cluster'}], 'admin': True}

tmp = tempfile.mkdtemp(prefix='cortex-t-')
try:
    # ---- the plugin, loaded from a copy (it keeps data\ next to itself), pointed at a fake helper folder
    pdir = os.path.join(tmp, 'plugin'); os.makedirs(pdir)
    shutil.copy(os.path.join(NN, 'profiles', 'cortex-z440', 'plugin.py'), pdir)
    hdir = os.path.join(tmp, 'helper'); os.makedirs(os.path.join(hdir, 'ask'))
    os.environ['CORTEX_HELPER_DIR'] = hdir
    spec = importlib.util.spec_from_file_location('cortex_plugin_t', os.path.join(pdir, 'plugin.py'))
    pl = importlib.util.module_from_spec(spec); spec.loader.exec_module(pl)
    logs = []
    class N:
        profile = {'read_every_s': 300, 'lhm_url': 'http://127.0.0.1:9/none'}
        log = staticmethod(lambda m: logs.append(m))
    pl.NEURON = N(); os.makedirs(pl.HISTORY, exist_ok=True)
    ok('plugin reads through the helper when told to', pl.use_helper())

    pl.read_once()
    ok('no helper reading yet -> clear message, admin False', pl.CUR['admin'] is False and 'Fix-Cortex.bat' in pl.CUR['error'], pl.CUR['error'])
    ok('no helper reading yet -> shown as a problem once', sum(1 for p in pl.CUR['problems'] if 'Fix-Cortex' in p['text']) == 1, pl.CUR['problems'])

    d = os.path.join(hdir, 'drives'); os.makedirs(d)
    at = int(time.time()) - 30
    open(os.path.join(d, 'ssacli.txt'), 'w', encoding='utf-8').write(SSACLI)
    json.dump(WINJ, open(os.path.join(d, 'windows.json'), 'w', encoding='utf-8'))
    json.dump({'at': at, 'took_s': 12.5, 'errors': ['smartmontools not installed (Health page: Install smartmontools)'], 'by': 'NT AUTHORITY\\SYSTEM'},
              open(os.path.join(d, 'at.json'), 'w', encoding='utf-8'))
    pl.read_once()
    C = pl.CUR
    ok('helper reading -> drive found', len(C['drives']) == 1 and C['drives'][0].get('serial') == 'TESTSERIAL01', C['drives'])
    ok('helper reading -> volume G', any(v['letter'].startswith('G') for v in C['volumes']), C['volumes'])
    ok('helper reading -> card found', len(C['controllers']) == 1)
    ok("read time = the helper's time", abs(C['read_at'] - at) < 1, (C['read_at'], at))
    ok('took_s from the helper', C['took_s'] == 12.5, C['took_s'])
    ok('sources say via admin helper', C['sources'].get('via') == 'admin helper' and C['sources']['ssacli'] == 'ok', C['sources'])
    ok('smart error passed on', 'smartmontools' in C['sources'].get('smartctl', ''), C['sources'])
    ok('admin flag from the helper reading (True)', C['admin'] is True)
    ok('logged as an admin helper read', any('(admin helper)' in m for m in logs), logs[-2:])

    n = len(pl.TEMPS); pl.read_once()
    ok('same helper reading is not processed twice', len(pl.TEMPS) == n and C['reading'] is False)

    sm = [{'_dev': '/dev/sda', 'device': {'name': '/dev/sda', 'type': 'sat'}, 'serial_number': 'TESTSERIAL01', 'model_name': 'Samsung SSD 870',
           'smart_status': {'passed': True}, 'power_on_time': {'hours': 1234}, 'temperature': {'current': 33}}]
    json.dump(sm, open(os.path.join(d, 'smart.json'), 'w', encoding='utf-8'))
    json.dump({'at': at + 300, 'took_s': 20, 'errors': []}, open(os.path.join(d, 'at.json'), 'w', encoding='utf-8'))
    pl.read_once()
    ok('newer reading picked up, smartctl ok', C['sources'].get('smartctl') == 'ok' and abs(C['read_at'] - (at + 300)) < 1, C['sources'])
    ok('smart joined by serial', 'smartctl' in (C['drives'][0].get('source') or ''), C['drives'][0].get('source'))

    ok('read now asks the helper (ask\\read-now)', pl.ask_helper() and os.path.isfile(os.path.join(hdir, 'ask', 'read-now')))
    ok('drives api answers', pl.api('drives', {})['sources'].get('via') == 'admin helper')
finally:
    os.environ.pop('CORTEX_HELPER_DIR', None)
    shutil.rmtree(tmp, ignore_errors=True)

# ---- the files themselves
ok('both plugin copies are the same', rd('profiles/cortex-z440/plugin.py') == rd('profiles/_roles/storage/plugin.py'))
for p in ('drives.html', 'CORTEX-GUIDE.md'):
    ok('both %s copies are the same' % p, rd('profiles/cortex-z440/' + p) == rd('profiles/_roles/storage/' + p))
ok('profile cortex-z440: run_as_admin false', json.loads(rd('profiles/cortex-z440/profile.json')).get('run_as_admin') is False)
ok('role storage: run_as_admin false', json.loads(rd('profiles/_roles/storage.json')).get('run_as_admin') is False)
profs = [x for x in os.listdir(os.path.join(NN, 'profiles')) if os.path.isfile(os.path.join(NN, 'profiles', x, 'profile.json'))]
ok('no profile asks for admin', not any(json.loads(rd('profiles/%s/profile.json' % x)).get('run_as_admin') for x in profs))
nsrc = rd('neuron.py')
ok('Neuron 2.13.1 or newer', tuple(int(x) for x in re.search(r"VERSION = '([\d.]+)'", nsrc).group(1).split('.')) >= (2, 13, 1))
ok('heartbeat says elevated', "'elevated': is_elevated()" in nsrc)
ok('elevated Neuron still refuses scripts (other PCs)', 'refuses scripts' in nsrc)
ok('neuron.ini with a BOM is read (utf-8-sig)', "c.read(INI_FILE, encoding='utf-8-sig')" in nsrc)
ok('Fix-Cortex writes neuron.ini without a BOM', 'Set-Content -Path $ini' not in rd('Fix-Cortex.bat') and 'UTF8Encoding $false' in rd('Fix-Cortex.bat'))
ah = rd('admin-helper.ps1')
acts = re.findall(r"^\s+'([a-z_]+)' \{", ah.split('function Do-Action')[1].split('default {')[0], re.M)
ok('admin helper: still only ping, gpu_query, pl_set, pl_restore', acts == ['ping', 'gpu_query', 'pl_set', 'pl_restore'], acts)
ok('admin helper v2', "$Version = '2'" in ah)
ok('admin helper runs cortex-drives.ps1 from its own folder only', "$DrivesPs = Join-Path $Root 'cortex-drives.ps1'" in ah)
ok('admin helper never reads the ask file (time only)', 'Get-Content -LiteralPath $AskFile' not in ah and '$f.LastWriteTime' in ah)
cd = rd('cortex-drives.ps1')
ok('cortex-drives: no paths from profile/ini', 'profile.json' not in cd and 'neuron.ini' not in cd)
ok('cortex-drives: read-only ssacli command', re.search(r"& \$ssacli ctrl all show config detail", cd) is not None)
ok('cortex-drives: Windows script same as plugin', all(k in cd for k in ('Get-StorageReliabilityCounter', 'temp_max = $r.TemperatureMax', 'luc = $r.LoadUnloadCycleCount')))
ia = rd('Install-AdminHelper.bat')
ok('installer copies cortex-drives.ps1 and turns drives on', 'cortex-drives.ps1' in ia and 'drives = yes' in ia)
ok('installer: users may write only ask\\', ia.count("'*S-1-5-32-545:(OI)(CI)M'") == 1 and "Join-Path $Dst 'ask') /grant" in ia)
fc = rd('Fix-Cortex.bat')
ok('Fix-Cortex: tasks to Limited, not deleted', '-RunLevel Limited' in fc and 'Unregister-ScheduledTask' not in fc)
ok('Fix-Cortex: runs the installer in its own scope', '[scriptblock]::Create' in fc)
ok('Fix-Cortex: CRLF', open(os.path.join(NN, 'Fix-Cortex.bat'), 'rb').read().count(b'\r\n') > 50)
for f in ('admin-helper.ps1', 'Install-AdminHelper.bat', 'Fix-Cortex.bat', 'cortex-drives.ps1'):
    b = open(os.path.join(NN, f), 'rb').read()
    names = {}
    for v in re.findall(r'\$([A-Za-z_][A-Za-z0-9_]*)', b.decode('ascii', 'replace')): names.setdefault(v.lower(), set()).add(v)
    clash = {k: v for k, v in names.items() if len(v) > 1}
    ok('%s: no PowerShell variables that differ only by case ($n vs $N overwrote the folder on Nov 27)' % f, not clash, clash)
    ok('%s: no lone CR, ASCII only' % f, not re.search(rb'\r(?!\n)', b) and all(c < 128 for c in b))
    ok('%s: no control characters (a backspace once hid in "ssacli\\bin")' % f, not re.search(rb'[\x00-\x08\x0b\x0c\x0e-\x1f]', b))

for f in ('neuron.py', 'Neuron.ps1', 'profiles/cortex-z440/plugin.py', 'profiles/cortex-z440/profile.json'):
    ok('%s: no control characters' % f, not re.search(rb'[\x00-\x08\x0b\x0c\x0e-\x1f]', open(os.path.join(NN, f), 'rb').read()))

# ---- PowerShell: every script parses; cortex-drives.ps1 runs here as a normal user into a temp folder (read-only)
if os.name == 'nt':
    ps = ("foreach($f in 'cortex-drives.ps1','admin-helper.ps1'){$e=$null;[void][Management.Automation.Language.Parser]::ParseFile((Join-Path '%s' $f),[ref]$null,[ref]$e);\"$f $($e.Count)\"};"
          "foreach($f in 'Fix-Cortex.bat','Install-AdminHelper.bat'){$s=[IO.File]::ReadAllText((Join-Path '%s' $f));$e=$null;[void][Management.Automation.Language.Parser]::ParseInput($s.Substring($s.IndexOf('#PS'+'START')),[ref]$null,[ref]$e);\"$f $($e.Count)\"}") % (NN, NN)
    out = subprocess.run(['powershell.exe', '-NoProfile', '-Command', ps], capture_output=True, text=True, timeout=60).stdout
    for f in ('cortex-drives.ps1', 'admin-helper.ps1', 'Fix-Cortex.bat', 'Install-AdminHelper.bat'):
        ok('%s parses' % f, ('%s 0' % f) in out, out)
    o2 = tempfile.mkdtemp(prefix='cortex-drv-')
    try:
        subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', os.path.join(NN, 'cortex-drives.ps1'), '-Out', o2],
                       capture_output=True, text=True, timeout=240)
        a = json.load(open(os.path.join(o2, 'at.json'), encoding='utf-8-sig'))
        w = json.load(open(os.path.join(o2, 'windows.json'), encoding='utf-8-sig'))
        ok('cortex-drives.ps1 runs: at.json + windows.json', a.get('at') and isinstance(w.get('disks'), list) and len(w['disks']) >= 1, (a, list(w)))
        ok('cortex-drives.ps1: no .tmp left', not [x for x in os.listdir(o2) if x.endswith('.tmp')], os.listdir(o2))
        print('     (this PC: %s, errors: %s)' % (', '.join(sorted(os.listdir(o2))), a.get('errors')))
    finally:
        shutil.rmtree(o2, ignore_errors=True)

print('\n%d failed' % len(FAILS) if FAILS else '\nALL PASS')
sys.exit(1 if FAILS else 0)

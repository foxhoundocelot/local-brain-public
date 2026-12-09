# Cortex plug-in - the Z440's storage keeper (CORTEX-SPEC.md). Loaded by neuron.py for the cortex-z440 profile.
#
# Every few minutes (profile.json "read_every_s", default 300) one background thread reads:
#   1. HP ssacli  - every bay (card slot, port, box, bay), model, serial, status, temperature for the SATA drives,
#                   and each card's own status and temperature. Read-only "show" commands ONLY, never anything else.
#   2. Windows    - Get-PhysicalDisk + Get-StorageReliabilityCounter (temperature, power-on hours and uncorrected
#                   errors for the SAS drives), Get-Partition, Get-Volume and Get-SmbShare. Joined to ssacli by serial.
#   3. LibreHardwareMonitor's web server (optional) - only for drives the two above give no temperature (the C: SSD).
# Nothing here writes to a data drive, formats, deletes, rebuilds or changes the HBA cards.
# ssacli, the reliability counters and smartctl need admin. Since Nov 27 (audit A40/A41) Cortex runs as the NORMAL user:
# the Local-Brain admin helper (SYSTEM, C:\ProgramData\LocalAI-AdminHelper, cortex-drives.ps1) does those three reads
# every 5 minutes and leaves the answers in its drives\ folder; this file reads them from there. Only when Cortex
# itself runs as admin (an old install) does it still run them itself.
# Files it keeps (next to this file, in data\): known.json (every drive ever seen, to spot a missing one),
# temps.json (the strip's temperature graph), history\YYYY-MM.csv (one line per drive per day), history\volumes.csv
# (one line per volume per day: used space, for "days until full").
# Dec 1 (intranet-drives branch): the intranet drive picker. pick_intranet_drives (hub action, the Local-Brain button "pick
# intranet drives" on the Cortex card, and /drives pick in its chat) and the Volumes page's "Intranet drives" button open
# intranet-drives.ps1 (next to this file) on this PC's screen; it asks Windows for admin itself (Yes on this screen), so
# this plug-in still changes nothing on its own. The Volumes page shows which drives are on the intranet (drives.json).

import os, re, json, time, threading, subprocess, urllib.request, csv, io

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, 'data')
HISTORY = os.path.join(DATA, 'history')
WIN = os.name == 'nt'
NOWIN = 0x08000000 if WIN else 0
NEURON = None          # set by setup(): log(), profile, run()
LOCK = threading.RLock()
CUR = {'drives': [], 'volumes': [], 'controllers': [], 'shares': [], 'problems': [], 'read_at': 0.0, 'took_s': None,
       'error': '', 'sources': {}, 'admin': None, 'reading': False}
TEMPS = []             # [[time, hottest, average], ...] one per read, last 150 (12.5 h at 5 min)
KNOWN = {}             # every drive ever seen (data\known.json), kept in memory so judging is cheap
WAKE = threading.Event()

DEFAULT_LIMITS = {'drive_temp_warn': 45, 'drive_temp_bad': 55, 'vol_used_warn': 85, 'vol_used_bad': 95,
                  'ctrl_temp_warn': 75, 'ctrl_temp_bad': 85, 'stale_warn_min': 15, 'stale_bad_min': 60}

def P():
    return (NEURON.profile if NEURON else {}) or {}
def limits():
    l = dict(DEFAULT_LIMITS); l.update(P().get('limits') or {}); return l
def log(m):
    if NEURON: NEURON.log(m)

# ----------------------------------------------------------------------------- 1. ssacli
def ssacli_exe():
    for p in [P().get('ssacli') or '', r'C:\Program Files\Smart Storage Administrator\ssacli\bin\ssacli.exe',
              r'C:\Program Files\Smart Storage Administrator\ssacli\bin\ssacli']:
        if p and os.path.isfile(p): return p
    return ''

def _num(x):
    m = re.search(r'-?\d+(\.\d+)?', str(x or ''))
    return float(m.group()) if m else None

def parse_ssacli(text):
    """ssacli 'ctrl all show config detail' text -> (controllers, drives). Pure function, tested on the survey."""
    ctrls, drives = [], []
    ctrl = None; drv = None; drv_ind = 0; section = ''
    for raw in text.splitlines():
        if not raw.strip():
            continue
        ind = len(raw) - len(raw.lstrip(' '))
        line = raw.strip()
        if ind == 0:
            m = re.match(r'^(.+?) in Slot (\S+)', line)
            if m:                                    # a new card ("Smart HBA H240 in Slot 2")
                ctrl = {'model': m.group(1).replace('Smart HBA ', '').replace('Smart Array ', ''), 'name': m.group(1),
                        'slot': m.group(2), 'status': '', 'temp_c': None, 'firmware': '', 'mode': '', 'serial': '', 'drives': 0}
                ctrls.append(ctrl); drv = None; section = ''
            continue
        if ctrl is None:
            continue
        m = re.match(r'^physicaldrive (\S+)$', line)          # the detail block of one drive (not the "(port ..." summary)
        if m:
            loc = m.group(1)
            parts = loc.split(':')
            drv = {'loc': loc, 'ctrl_slot': ctrl['slot'], 'port': parts[0] if len(parts) > 0 else '', 'box': parts[1] if len(parts) > 1 else '',
                   'bay': parts[2] if len(parts) > 2 else '', 'pending': section.startswith('Pending')}
            drives.append(drv); drv_ind = ind; ctrl['drives'] += 1
            continue
        if drv is not None and ind > drv_ind and ':' in line:
            k, v = line.split(':', 1); k = k.strip(); v = v.strip()
            if k == 'Disk Name':
                mm = re.search(r'PhysicalDrive(\d+)', v); drv['disk_no'] = int(mm.group(1)) if mm else None
            elif k == 'Mount Points':
                drv['letters'] = sorted(set(re.findall(r'\b([A-Z]):\\', v)))
            elif k == 'Model':
                drv['model'] = re.sub(r'^ATA\s+', '', re.sub(r'\s+', ' ', v)).strip()
            elif k in ('Serial Number', 'Status', 'Interface Type', 'Size', 'Firmware Revision', 'Rotational Speed', 'Drive Type',
                       'Current Temperature (C)', 'Maximum Temperature (C)', 'Shingled Magnetic Recording Support'):
                drv[k] = v
            continue
        if drv is not None and ind <= drv_ind:
            drv = None
        if ind <= 3 and not line.startswith('physicaldrive'):
            section = line if ':' not in line else section
        if ind == 3 and ':' in line:                       # the card's own properties
            k, v = line.split(':', 1); k = k.strip(); v = v.strip()
            if k == 'Controller Status': ctrl['status'] = v
            elif k == 'Controller Temperature (C)': ctrl['temp_c'] = _num(v)
            elif k == 'Firmware Version': ctrl['firmware'] = v
            elif k == 'Controller Mode': ctrl['mode'] = v
            elif k == 'Serial Number': ctrl['serial'] = v
    for d in drives:
        d['temp_c'] = _num(d.get('Current Temperature (C)'))
        d['temp_max_c'] = _num(d.get('Maximum Temperature (C)'))
        d['serial'] = (d.get('Serial Number') or '').strip()
        d['letters'] = d.get('letters') or []
    return ctrls, drives

SAMPLE = os.environ.get('CORTEX_SAMPLE', '')   # developer test only: a folder with ssacli.txt + windows.json from a survey

def read_ssacli():
    if SAMPLE:
        with open(os.path.join(SAMPLE, 'ssacli.txt'), encoding='utf-8') as f: return f.read(), ''
    exe = ssacli_exe()
    if not exe:
        return None, 'ssacli is not installed (HPE Smart Storage Administrator CLI)'
    try:
        r = subprocess.run([exe, 'ctrl', 'all', 'show', 'config', 'detail'], capture_output=True, text=True, timeout=180, creationflags=NOWIN)
    except (OSError, subprocess.SubprocessError) as e:
        return None, 'ssacli failed: %s' % e
    out = (r.stdout or '') + (r.stderr or '')
    if r.returncode != 0 or 'in Slot' not in out:
        hint = ' (it needs admin)' if 'admin' in out.lower() or 'privilege' in out.lower() else ''
        return None, 'ssacli gave no controllers%s: %s' % (hint, out.strip()[-160:])
    return out, ''

# ----------------------------------------------------------------------------- 2. Windows
PS_SCRIPT = r'''
$ErrorActionPreference = 'SilentlyContinue'
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
$d = foreach ($p in Get-PhysicalDisk) {
  $r = $p | Get-StorageReliabilityCounter
  [pscustomobject]@{ id = [int]$p.DeviceId; name = [string]$p.FriendlyName; serial = ([string]$p.SerialNumber).Trim(); bus = [string]$p.BusType
    media = [string]$p.MediaType; size = [int64]$p.Size; health = [string]$p.HealthStatus; op = (@($p.OperationalStatus) -join ',')
    temp = $r.Temperature; temp_max = $r.TemperatureMax; poh = $r.PowerOnHours; rerr = $r.ReadErrorsUncorrected; werr = $r.WriteErrorsUncorrected; wear = $r.Wear
    rcor = $r.ReadErrorsCorrected; wcor = $r.WriteErrorsCorrected; ssc = $r.StartStopCycleCount; luc = $r.LoadUnloadCycleCount }
}
$pa = Get-Partition | Where-Object { $_.DriveLetter } | ForEach-Object { [pscustomobject]@{ disk = [int]$_.DiskNumber; letter = [string]$_.DriveLetter } }
$v = Get-Volume | Where-Object { $_.DriveLetter } | ForEach-Object { [pscustomobject]@{ letter = [string]$_.DriveLetter; label = [string]$_.FileSystemLabel
    fs = [string]$_.FileSystem; type = [string]$_.DriveType; health = [string]$_.HealthStatus; size = [int64]$_.Size; free = [int64]$_.SizeRemaining } }
$s = Get-SmbShare | Where-Object { $_.Name -notmatch '\$$' } | ForEach-Object { [pscustomobject]@{ name = [string]$_.Name; path = [string]$_.Path } }
[pscustomobject]@{ disks = @($d); parts = @($pa); vols = @($v); shares = @($s); admin = $isAdmin } | ConvertTo-Json -Depth 4 -Compress
'''

def read_windows():
    if SAMPLE:
        with open(os.path.join(SAMPLE, 'windows.json'), encoding='utf-8') as f: return json.load(f), ''
    if not WIN:
        return None, 'not Windows'
    try:
        r = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command', PS_SCRIPT],
                           capture_output=True, text=True, timeout=180, creationflags=NOWIN)
        txt = (r.stdout or '').strip()
        i = txt.find('{')
        if i < 0: return None, 'Windows gave no disk list: %s' % (r.stderr or '').strip()[-160:]
        return json.loads(txt[i:]), ''
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        return None, 'Windows disk read failed: %s' % e

# ----------------------------------------------------------------------------- 2b. the admin helper's readings (A40/A41)
HELPER_DIR = os.environ.get('CORTEX_HELPER_DIR') or os.path.join(os.environ.get('ProgramData') or r'C:\ProgramData', 'LocalAI-AdminHelper')
def helper_drives(): return os.path.join(HELPER_DIR, 'drives')
def elevated():
    if not WIN: return False
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception: return False
def use_helper():
    """read through the admin helper: on Windows, not in a developer sample test, and Cortex not running as admin"""
    return bool(os.environ.get('CORTEX_HELPER_DIR')) or (WIN and not SAMPLE and not elevated())
def ask_helper():
    """asks the helper for a fresh read: touches ask\\read-now (the helper only looks at its time, at most once a minute)"""
    try:
        with open(os.path.join(HELPER_DIR, 'ask', 'read-now'), 'w', encoding='utf-8') as fh: fh.write(str(time.time()))
        return True
    except OSError as e:
        log('could not ask the admin helper for a read: %s' % e); return False
def helper_at():
    try:
        with open(os.path.join(helper_drives(), 'at.json'), encoding='utf-8-sig') as f: return json.load(f)
    except (OSError, ValueError): return None
HELPER_MISSING = "needs the admin helper's drive readings: run Fix-Cortex.bat on this PC (it asks for admin once)"
def read_helper():
    """-> dict(at, took_s, ssacli=(text, err), windows=(obj, err), smart=({serial: parsed}, err)) from the helper's
    drives\\ folder, or None when the helper has never read the drives here"""
    at = helper_at()
    if not at: return None
    errs = [str(e) for e in (at.get('errors') or [])]
    def err_for(word, default):
        return next((e for e in errs if word in e.lower()), default)
    d = helper_drives(); out = {'at': float(at.get('at') or 0), 'took_s': at.get('took_s')}
    try:
        with open(os.path.join(d, 'ssacli.txt'), encoding='utf-8-sig') as f: out['ssacli'] = (f.read(), err_for('ssacli', ''))
    except OSError: out['ssacli'] = (None, err_for('ssacli', 'the admin helper has no ssacli reading'))
    try:
        with open(os.path.join(d, 'windows.json'), encoding='utf-8-sig') as f: out['windows'] = (json.load(f), err_for('windows', ''))
    except (OSError, ValueError): out['windows'] = (None, err_for('windows', 'the admin helper has no Windows disk reading'))
    try:
        with open(os.path.join(d, 'smart.json'), encoding='utf-8-sig') as f: lst = json.load(f)
        if isinstance(lst, dict): lst = [lst]
        sm = {}
        for x in lst or []:
            s = parse_smart(x)
            if s: s['dev'] = x.get('_dev') or s.get('dev'); sm[s['serial'].upper()] = s
        out['smart'] = (sm, err_for('smart', '' if sm else 'smartctl found no drives'))
    except (OSError, ValueError): out['smart'] = ({}, err_for('smart', 'smartmontools not installed (Health page: Install smartmontools)'))
    return out

# ----------------------------------------------------------------------------- 3. LibreHardwareMonitor (optional)
NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))
def read_lhm():
    url = P().get('lhm_url') or 'http://127.0.0.1:8085/data.json'
    try:
        with NOPROXY.open(url, timeout=4) as r: return json.loads(r.read().decode('utf-8', 'replace')), ''
    except Exception as e:
        return None, 'LibreHardwareMonitor web server not answering (Options > Remote Web Server > Run)'

def lhm_temp(tree, model):
    """first temperature under the LHM hardware node whose name matches this drive model"""
    if not tree or not model: return None
    key = re.sub(r'\W', '', model).lower()[:18]
    def walk(n, inside):
        txt = str(n.get('Text') or '')
        here = inside or (key and key in re.sub(r'\W', '', txt).lower())
        if here and 'emperature' in txt and n.get('Value'):
            v = _num(str(n['Value']).replace(',', '.'))
            if v and 0 < v < 120: return v
        for c in n.get('Children') or []:
            t = walk(c, here)
            if t is not None: return t
        return None
    return walk(tree, False)

# ----------------------------------------------------------------------------- 4. smartctl (smartmontools) - the CrystalDiskInfo numbers
# Optional but the richest source: power-on hours, power cycles, start/stop and load cycles, reallocated / pending /
# uncorrectable sectors and CRC errors (SATA), grown defects, error counter logs and non-medium errors (SAS), the full
# attribute table, and the drive's own SMART pass/fail. Read-only: "smartctl -a" plus "-n standby" so a sleeping drive
# is left asleep. Never runs a self-test. Installed with the "Install smartmontools" button (Health page) or by hand.
SMART_PATHS = [r'C:\Program Files\smartmontools\bin\smartctl.exe', r'C:\Program Files (x86)\smartmontools\bin\smartctl.exe']
def smartctl_exe():
    for p in [P().get('smartctl') or ''] + SMART_PATHS:
        if p and os.path.isfile(p): return p
    return ''
def _sj(args, exe, timeout=40):
    r = subprocess.run([exe] + args + ['-j'], capture_output=True, text=True, timeout=timeout, creationflags=NOWIN)
    try: return json.loads(r.stdout or '{}')
    except ValueError: return {}
def _first(d, *paths):
    for path in paths:
        cur = d
        for k in path.split('.'):
            cur = cur.get(k) if isinstance(cur, dict) else None
            if cur is None: break
        if cur is not None: return cur
    return None
ATA_KEYS = {5: 'reallocated', 9: None, 10: 'spin_retry', 12: None, 4: 'start_stop', 193: 'load_cycles', 197: 'pending', 198: 'offline_unc',
            199: 'crc', 187: 'reported_unc', 188: 'cmd_timeout', 196: 'realloc_events', 241: 'lbas_written', 242: 'lbas_read'}
def parse_smart(j):
    """one smartctl -a -j answer -> flat dict (None where the drive does not report it). Pure, tested on samples."""
    if not isinstance(j, dict) or not j.get('serial_number'): return None
    out = {'serial': str(j.get('serial_number')).strip(), 'model': j.get('model_name') or j.get('scsi_model_name') or '',
           'firmware': j.get('firmware_version') or j.get('scsi_revision') or '', 'passed': _first(j, 'smart_status.passed'),
           'poh': _first(j, 'power_on_time.hours'), 'power_cycles': j.get('power_cycle_count'), 'temp': _first(j, 'temperature.current'),
           'temp_trip': _first(j, 'temperature.drive_trip', 'temperature.op_limit_max'), 'rpm': j.get('rotation_rate'),
           'kind': 'nvme' if j.get('nvme_smart_health_information_log') else 'scsi' if any(k.startswith('scsi_') for k in j) else 'ata',
           'asleep': False, 'attrs': []}
    if out['kind'] == 'ata':
        for a in _first(j, 'ata_smart_attributes.table') or []:
            raw = _first(a, 'raw.value')
            out['attrs'].append([a.get('id'), a.get('name'), a.get('value'), a.get('worst'), a.get('thresh'), _first(a, 'raw.string') or raw, a.get('when_failed') or ''])
            k = ATA_KEYS.get(a.get('id'))
            if k: out[k] = raw
            if a.get('id') == 9 and out['poh'] is None: out['poh'] = raw
            if a.get('id') == 12 and out['power_cycles'] is None: out['power_cycles'] = raw
    elif out['kind'] == 'scsi':
        ss = j.get('scsi_start_stop_cycle_counter') or {}
        out.update(start_stop=ss.get('accumulated_start_stop_cycles'), start_stop_spec=ss.get('specified_cycle_count_over_device_lifetime'),
                   load_cycles=ss.get('accumulated_load_unload_cycles'), load_spec=ss.get('specified_load_unload_count_over_device_lifetime'),
                   grown_defects=j.get('scsi_grown_defect_list'),
                   nonmedium=_first(j, 'scsi_nonmedium_error_count', 'scsi_non_medium_error.count'))
        log_ = j.get('scsi_error_counter_log') or {}
        for op in ('read', 'write', 'verify'):
            e = log_.get(op) or {}
            out[op + '_unc'] = e.get('total_uncorrected_errors'); out[op + '_cor'] = e.get('total_errors_corrected')
            out[op + '_gb'] = e.get('gigabytes_processed')
            if out[op + '_gb'] is not None:
                try: out[op + '_gb'] = float(out[op + '_gb'])
                except (TypeError, ValueError): out[op + '_gb'] = None
        out['attrs'] = [[None, k.replace('_', ' '), None, None, None, v, ''] for k, v in
                        [('grown defects', out['grown_defects']), ('non-medium errors', out['nonmedium']),
                         ('start/stop cycles', '%s of %s rated' % (out['start_stop'], out['start_stop_spec']) if out['start_stop'] is not None else None),
                         ('load/unload cycles', '%s of %s rated' % (out['load_cycles'], out['load_spec']) if out['load_cycles'] is not None else None)] +
                        [('%s: corrected / uncorrected / GB' % op, '%s / %s / %s' % (out[op + '_cor'], out[op + '_unc'], out[op + '_gb'])) for op in ('read', 'write', 'verify')]
                        if v is not None]
    else:
        n = j.get('nvme_smart_health_information_log') or {}
        out.update(pct_used=n.get('percentage_used'), media_errors=n.get('media_errors'), unsafe_shutdowns=n.get('unsafe_shutdowns'),
                   spare=n.get('available_spare'), read_gb=round((n.get('data_units_read') or 0) * 512000 / 1e9, 1) or None,
                   write_gb=round((n.get('data_units_written') or 0) * 512000 / 1e9, 1) or None)
        out['attrs'] = [[None, k.replace('_', ' '), None, None, None, v, ''] for k, v in n.items() if not isinstance(v, (list, dict))]
    return out
def read_smart():
    """{SERIAL: parsed} for every drive smartctl can open, or ({}, why)"""
    if SAMPLE:
        f = os.path.join(SAMPLE, 'smart.json')
        if not os.path.isfile(f): return {}, 'smartmontools not installed'
        with open(f, encoding='utf-8') as fh: lst = json.load(fh)
        return {s['serial'].upper(): s for s in (parse_smart(x) for x in lst) if s}, ''
    exe = smartctl_exe()
    if not exe: return {}, 'smartmontools not installed (Health page: Install smartmontools)'
    try:
        scan = _sj(['--scan-open'], exe, 60).get('devices') or []
        out = {}
        for dev in scan[:40]:
            name, typ = dev.get('name'), dev.get('type')
            if not name: continue
            j = _sj(['-a', '-n', 'standby,7'] + (['-d', typ] if typ else []) + [name], exe)
            if (j.get('smartctl') or {}).get('exit_status') == 7 or 'STANDBY' in json.dumps(j.get('smartctl', {}).get('messages') or [])[:400].upper():
                continue                                                         # asleep: left alone
            s = parse_smart(j)
            if s: s['dev'] = name; out[s['serial'].upper()] = s
        return out, '' if out else 'smartctl found no drives'
    except (OSError, subprocess.SubprocessError) as e:
        return {}, 'smartctl failed: %s' % e
def add_smart(drives, smart, win):
    """joins smartctl (and the extra Windows counters) onto the merged drives by serial; fills gaps, never overwrites ssacli's status"""
    wdisks = {str(d.get('serial') or '').strip().upper(): d for d in ((win or {}).get('disks') or []) if d.get('serial')}
    for d in drives:
        key = (d.get('serial') or '').strip().upper()
        s = smart.get(key) or next((v for k, v in smart.items() if key and (k.endswith(key) or key.endswith(k))), None)
        w = wdisks.get(key) or {}
        sm = {'start_stop': _int(w.get('ssc')), 'load_cycles': _int(w.get('luc')), 'read_cor': _int(w.get('rcor')), 'write_cor': _int(w.get('wcor'))}
        sm = {k: v for k, v in sm.items() if v is not None}
        if s:
            sm.update({k: v for k, v in s.items() if v is not None and k not in ('serial', 'model')})
            if d.get('poh') is None: d['poh'] = s.get('poh')
            if d.get('temp_c') is None: d['temp_c'] = s.get('temp')
            for k in ('grown_defects', 'reallocated', 'pending'):
                if s.get(k) is not None: d[k] = s[k]
            unc = sum(x for x in (s.get('read_unc'), s.get('write_unc'), s.get('verify_unc'), s.get('offline_unc')) if isinstance(x, int))
            if any(isinstance(s.get(k), int) for k in ('read_unc', 'write_unc', 'verify_unc', 'offline_unc')):
                d['uncorrected'] = max(d.get('uncorrected') or 0, unc)
            d['source'] = d.get('source', '') + '+smartctl'
        d['smart'] = sm
        d['power_cycles'] = sm.get('power_cycles') if sm.get('power_cycles') is not None else sm.get('start_stop')
    return drives

# ----------------------------------------------------------------------------- merge + judge (pure, tested)
def _int(x):
    try: return int(x)
    except (TypeError, ValueError): return None
def _gb(b):
    return round((b or 0) / 2**30, 1)

def merge(ctrls, sdrives, win, lhm, ignore_vols=()):
    """one record per physical drive and per volume, as CORTEX-SPEC.md section 2 describes"""
    win = win or {}
    wdisks = {str(d.get('serial') or '').strip().upper(): d for d in (win.get('disks') or []) if d.get('serial')}
    wbyid = {_int(d.get('id')): d for d in (win.get('disks') or [])}
    part_letters = {}
    for p in win.get('parts') or []:
        part_letters.setdefault(_int(p.get('disk')), []).append(str(p.get('letter')))
    drives, used_ids = [], set()
    for s in sdrives:
        w = wdisks.get(s['serial'].upper()) or (wbyid.get(s.get('disk_no')) if s.get('disk_no') is not None else None) or {}
        if w: used_ids.add(_int(w.get('id')))
        wt = _int(w.get('temp')) or None                     # Windows reads 0 for drives it can't see the temperature of
        temp = s.get('temp_c') if s.get('temp_c') is not None else wt
        tmax = s.get('temp_max_c') if s.get('temp_max_c') is not None else (_int(w.get('temp_max')) or None)
        rerr, werr = _int(w.get('rerr')), _int(w.get('werr'))
        letters = sorted(set((s.get('letters') or []) + part_letters.get(_int(w.get('id')), [])) - set(ignore_vols))
        drives.append({
            'id': 'c%s-%s' % (s['ctrl_slot'], s['loc']), 'serial': s['serial'], 'model': s.get('model') or w.get('name') or '',
            'size_gb': _gb(w.get('size')) or None, 'size_txt': s.get('Size', ''), 'bus': s.get('Interface Type') or w.get('bus') or '',
            'rpm': _int(s.get('Rotational Speed')), 'smr': (s.get('Shingled Magnetic Recording Support') or 'None') != 'None',
            'slot': 'Card %s · %s box %s bay %s' % (s['ctrl_slot'], s['port'], s['box'], s['bay']),
            'ctrl_slot': s['ctrl_slot'], 'port': s['port'], 'box': s['box'], 'bay': _int(s['bay']), 'enclosure': '%s:%s:%s' % (s['ctrl_slot'], s['port'], s['box']),
            'health': s.get('Status') or '?', 'win_health': w.get('health') or '', 'temp_c': temp, 'temp_max_c': tmax,
            'poh': _int(w.get('poh')), 'uncorrected': (rerr or 0) + (werr or 0) if (rerr is not None or werr is not None) else None,
            'grown_defects': None, 'reallocated': None, 'pending': None,
            'disk_no': s.get('disk_no') if s.get('disk_no') is not None else _int(w.get('id')),
            'volume': letters, 'pending_hba': bool(s.get('pending')), 'firmware': s.get('Firmware Revision', ''),
            'source': 'ssacli' + ('+windows' if w else '')})
    for w in win.get('disks') or []:                          # drives not behind the HBAs (C: on the motherboard), never USB sticks
        if _int(w.get('id')) in used_ids or str(w.get('bus')).upper() in ('USB', 'SD', 'MMC', 'FILE BACKED VIRTUAL'): continue
        temp = _int(w.get('temp')) or lhm_temp(lhm, w.get('name'))
        rerr, werr = _int(w.get('rerr')), _int(w.get('werr'))
        hba = str(w.get('bus')).upper() in ('RAID', 'SAS')          # behind an HP card, but ssacli did not report it
        drives.append({
            'id': 'w%s' % w.get('id'), 'serial': str(w.get('serial') or ''), 'model': w.get('name') or '', 'size_gb': _gb(w.get('size')),
            'size_txt': '', 'bus': w.get('bus') or '', 'rpm': None, 'smr': False,
            'slot': ('HBA card, disk %s (bay unknown: ssacli did not report it)' % w.get('id')) if hba else 'Motherboard (%s)' % (w.get('bus') or '?'),
            'ctrl_slot': '', 'port': '', 'box': '', 'bay': None, 'enclosure': 'hba' if hba else 'board', 'health': w.get('health') or '?', 'win_health': w.get('health') or '',
            'temp_c': temp, 'temp_max_c': _int(w.get('temp_max')) or None, 'poh': _int(w.get('poh')),
            'uncorrected': (rerr or 0) + (werr or 0) if (rerr is not None or werr is not None) else None,
            'grown_defects': None, 'reallocated': None, 'pending': None, 'disk_no': _int(w.get('id')),
            'volume': sorted(set(part_letters.get(_int(w.get('id')), [])) - set(ignore_vols)), 'pending_hba': False, 'firmware': '',
            'source': 'windows' + ('+lhm' if temp and not _int(w.get('temp')) else '')})
    by_letter = {}
    for d in drives:
        for L in d['volume']: by_letter.setdefault(L, []).append(d)
    shares = win.get('shares') or []
    vols = []
    for v in win.get('vols') or []:
        L = str(v.get('letter') or '')
        if not L or str(v.get('type')) != 'Fixed' or L in ignore_vols: continue
        size, free = v.get('size') or 0, v.get('free') or 0
        on = by_letter.get(L, [])
        vols.append({'letter': L + ':', 'label': v.get('label') or '', 'fs': v.get('fs') or '', 'health': v.get('health') or '',
                     'size_gb': _gb(size), 'free_gb': _gb(free), 'used_gb': _gb(size - free),
                     'used_pct': round((size - free) / size * 100, 1) if size else None,
                     'drives': [d['serial'] for d in on], 'slots': [d['slot'] for d in on], 'bay': any(d['enclosure'] != 'board' for d in on),
                     'shares': [s['name'] for s in shares if str(s.get('path') or '').upper().startswith(L.upper() + ':')]})
    vols.sort(key=lambda v: v['letter'])
    return drives, vols

def judge(drives, vols, ctrls, known, read_at, now, lim):
    """sets d['level'] / d['why'] on every drive and returns the problem lines (worst first). One place for the rules."""
    probs = []
    def add(level, text): probs.append((2 if level == 'bad' else 1, text))
    seen = set()
    for d in drives:
        why, found = [], []
        def up(l, w): why.append(w); found.append((l, w))
        name = d['slot']
        h = (d.get('health') or '').upper()
        if h not in ('OK', 'HEALTHY'): up('bad', 'status %s' % d.get('health'))
        if d.get('win_health') and d['win_health'] not in ('Healthy',): up('bad', 'Windows says %s' % d['win_health'])
        t = d.get('temp_c')
        if t is not None:
            if t >= lim['drive_temp_bad']: up('bad', '%d °C (hot)' % t)
            elif t >= lim['drive_temp_warn']: up('warn', '%d °C (warm)' % t)
        if d.get('uncorrected'): up('bad', '%d uncorrected errors' % d['uncorrected'])
        sm = d.get('smart') or {}
        if sm.get('passed') is False: up('bad', 'the drive\'s own SMART check says FAILED')
        if (d.get('grown_defects') or 0) > 0: up('warn', '%d grown defects' % d['grown_defects'])
        if (d.get('reallocated') or 0) > 0: up('warn', '%d reallocated sectors' % d['reallocated'])
        if (d.get('pending') or 0) > 0: up('warn', '%d sectors waiting to be reallocated' % d['pending'])
        if (sm.get('crc') or 0) > 0: up('warn', '%d CRC errors (cable or backplane)' % sm['crc'])
        if (sm.get('media_errors') or 0) > 0: up('bad', '%d media errors' % sm['media_errors'])
        if (sm.get('pct_used') or 0) >= 90: up('warn', 'worn %d%% (rated life)' % sm['pct_used'])
        for k, spec in (('start_stop', 'start_stop_spec'), ('load_cycles', 'load_spec')):
            if sm.get(k) and sm.get(spec) and sm[k] >= 0.9 * sm[spec]: up('warn', '%s at %d of %d rated' % (k.replace('_', ' '), sm[k], sm[spec]))
        if not d['volume'] and d['enclosure'] != 'board': d['note'] = 'no volume (not in use)'
        d['level'] = 'bad' if any(l == 'bad' for l, _ in found) else ('warn' if found else 'ok')
        d['verdict'] = {'bad': 'Bad', 'warn': 'Caution', 'ok': 'Good'}[d['level']]
        d['why'] = why
        for l, w in found: add(l, '%s (%s): %s' % (name, d.get('model', ''), w))
        if d.get('serial'): seen.add(d['serial'])
    missing = []
    for ser, k in (known or {}).items():
        if ser not in seen and k.get('bay_drive'):
            missing.append(ser)
            add('bad', 'Missing: %s (serial %s) was in %s, last seen %s' % (k.get('model', 'drive'), ser, k.get('slot', '?'), k.get('last_seen', '?')))
    for v in vols:
        u = v.get('used_pct'); v['level'] = 'ok'
        if u is not None:
            if u >= lim['vol_used_bad']: v['level'] = 'bad'; add('bad', '%s %s is %d%% full (%s GB free)' % (v['letter'], v['label'], u, v['free_gb']))
            elif u >= lim['vol_used_warn']: v['level'] = 'warn'; add('warn', '%s %s is %d%% full (%s GB free)' % (v['letter'], v['label'], u, v['free_gb']))
        if v.get('health') and v['health'] != 'Healthy': v['level'] = 'bad'; add('bad', '%s volume health: %s' % (v['letter'], v['health']))
    for c in ctrls:
        c['level'] = 'ok'
        if (c.get('status') or '').upper() != 'OK': c['level'] = 'bad'; add('bad', 'Card in slot %s: status %s' % (c['slot'], c.get('status') or '?'))
        t = c.get('temp_c')
        if t is not None:
            if t >= lim['ctrl_temp_bad']: c['level'] = 'bad'; add('bad', 'Card in slot %s is %d °C (hot: aim a fan at it)' % (c['slot'], t))
            elif t >= lim['ctrl_temp_warn']:
                if c['level'] == 'ok': c['level'] = 'warn'
                add('warn', 'Card in slot %s is %d °C (warm)' % (c['slot'], t))
    if read_at:
        age = (now - read_at) / 60
        if age >= lim['stale_bad_min']: add('bad', 'drive data stale: last good read %d min ago' % age)
        elif age >= lim['stale_warn_min']: add('warn', 'drive data stale: last good read %d min ago' % age)
    probs.sort(key=lambda p: -p[0])
    return [{'level': 'bad' if l == 2 else 'warn', 'text': t} for l, t in probs], missing

# ----------------------------------------------------------------------------- files: known drives, history, temps
def _load(name, default):
    try:
        with open(os.path.join(DATA, name), encoding='utf-8') as f: return json.load(f)
    except (OSError, ValueError): return default
def _save(name, obj):
    os.makedirs(DATA, exist_ok=True)
    p = os.path.join(DATA, name); tmp = p + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f: json.dump(obj, f, indent=1)
    os.replace(tmp, p)

def update_known(known, drives, today):
    for d in drives:
        if not d.get('serial'): continue
        k = known.setdefault(d['serial'], {'first_seen': today})
        k.update(model=d.get('model', ''), slot=d['slot'], last_seen=today, bay_drive=d['enclosure'] != 'board')
    return known

def write_history(drives, vols, today):
    os.makedirs(HISTORY, exist_ok=True)
    f = os.path.join(HISTORY, today[:7] + '.csv')
    done = set()
    if os.path.isfile(f):
        with open(f, encoding='utf-8') as fh:
            for row in csv.reader(fh):
                if len(row) > 1: done.add((row[0], row[1]))
    new = not os.path.isfile(f)
    with open(f, 'a', encoding='utf-8', newline='') as fh:
        w = csv.writer(fh)
        if new: w.writerow(['date', 'serial', 'slot', 'model', 'temp_c', 'temp_max_c', 'poh', 'uncorrected', 'health'])
        for d in drives:
            if d.get('serial') and (today, d['serial']) not in done:
                w.writerow([today, d['serial'], d['slot'], d.get('model', ''), d.get('temp_c'), d.get('temp_max_c'), d.get('poh'), d.get('uncorrected'), d.get('health')])
    vf = os.path.join(HISTORY, 'volumes.csv')
    vdone = set()
    if os.path.isfile(vf):
        with open(vf, encoding='utf-8') as fh:
            for row in csv.reader(fh):
                if len(row) > 1: vdone.add((row[0], row[1]))
    new = not os.path.isfile(vf)
    with open(vf, 'a', encoding='utf-8', newline='') as fh:
        w = csv.writer(fh)
        if new: w.writerow(['date', 'letter', 'used_gb', 'size_gb', 'bay'])
        for v in vols:
            if (today, v['letter']) not in vdone: w.writerow([today, v['letter'], v['used_gb'], v['size_gb'], int(bool(v['bay']))])

def volume_history(days=31):
    """{letter: [(date, used_gb, size_gb)]} for the last days, plus daily totals of the bay volumes"""
    vf = os.path.join(HISTORY, 'volumes.csv')
    per, tot = {}, {}
    if not os.path.isfile(vf): return per, []
    with open(vf, encoding='utf-8') as fh:
        for row in csv.DictReader(fh):
            try: u, s = float(row['used_gb']), float(row['size_gb'])
            except (TypeError, ValueError, KeyError): continue
            per.setdefault(row['letter'], []).append((row['date'], u, s))
            if row.get('bay') == '1':
                t = tot.setdefault(row['date'], [0.0, 0.0]); t[0] += u; t[1] += s
    for k in per: per[k] = per[k][-days:]
    totals = [(d, u, s) for d, (u, s) in sorted(tot.items())][-days:]
    return per, totals

def days_until_full(hist, free_gb):
    if len(hist) < 2: return None
    (d0, u0, _), (d1, u1, _) = hist[0], hist[-1]
    try:
        days = (time.mktime(time.strptime(d1, '%Y-%m-%d')) - time.mktime(time.strptime(d0, '%Y-%m-%d'))) / 86400
    except ValueError: return None
    if days < 1 or u1 <= u0: return None
    return int(free_gb / ((u1 - u0) / days))

# ----------------------------------------------------------------------------- the reading loop
LAST_HELPER_AT = [0.0]
def read_once():
    t0 = time.time()
    errs, src = [], {}
    H = None
    if use_helper():
        H = read_helper()
        if H is None:                                    # the helper has never read the drives on this PC
            with LOCK:
                CUR.update(error=HELPER_MISSING, sources={'ssacli': HELPER_MISSING, 'windows': HELPER_MISSING, 'via': 'admin helper'},
                           admin=False, reading=False, took_s=None)
            rejudge(); return
        if H['at'] and H['at'] == LAST_HELPER_AT[0]:     # nothing new since the last look
            with LOCK: CUR['reading'] = False
            return
        LAST_HELPER_AT[0] = H['at']
    with LOCK: CUR['reading'] = True
    text, e1 = H['ssacli'] if H else read_ssacli(); src['ssacli'] = e1 or 'ok'
    if e1: errs.append(e1)
    ctrls, sdrives = parse_ssacli(text) if text else ([], [])
    win, e2 = H['windows'] if H else read_windows(); src['windows'] = e2 or 'ok'
    if e2: errs.append(e2)
    lhm, e3 = read_lhm(); src['lhm'] = e3 or 'ok'
    drives, vols = merge(ctrls, sdrives, win, lhm, set(P().get('ignore_volumes') or []))
    smart, e4 = H['smart'] if H else read_smart(); src['smartctl'] = e4 or 'ok'
    add_smart(drives, smart, win)
    src['via'] = 'admin helper' if H else ('Cortex itself (admin)' if elevated() else 'Cortex itself')
    now = H['at'] if H and H['at'] else time.time(); today = time.strftime('%Y-%m-%d', time.localtime(now))
    good = bool(drives)
    with LOCK:
        read_at = now if good else CUR['read_at']
        if good:
            known = update_known(dict(KNOWN), drives, today)
            KNOWN.clear(); KNOWN.update(known)
            try: _save('known.json', known)
            except OSError as e: errs.append('could not save known.json: %s' % e)
            try: write_history(drives, vols, today)
            except OSError as e: errs.append('could not write history: %s' % e)
            per, _ = volume_history()
            for v in vols: v['days_full'] = days_until_full(per.get(v['letter'], []), v['free_gb'])
            temps = [d['temp_c'] for d in drives if d.get('temp_c') is not None and d['enclosure'] != 'board']
            if temps:
                TEMPS.append([round(now), max(temps), round(sum(temps) / len(temps), 1)]); del TEMPS[:-150]
                try: _save('temps.json', TEMPS)
                except OSError: pass
            CUR.update(drives=drives, volumes=vols, controllers=ctrls, shares=(win or {}).get('shares') or [])
        CUR.update(read_at=read_at, took_s=(H.get('took_s') if H else round(time.time() - t0, 1)), error='; '.join(errs), sources=src,
                   admin=(win or {}).get('admin'), reading=False)
    rejudge()
    log('drives read%s: %d drives, %d volumes, %d cards in %.0f s%s' % (' (admin helper)' if H else '', len(drives), len(vols), len(ctrls),
        (H.get('took_s') or 0) if H else time.time() - t0, (' - ' + '; '.join(errs)) if errs else ''))

def rejudge():
    with LOCK:
        probs, missing = judge(CUR['drives'], CUR['volumes'], CUR['controllers'], KNOWN, CUR['read_at'], time.time(), limits())
        for k, why in (CUR.get('sources') or {}).items():
            if k in ('ssacli', 'windows') and why != 'ok' and not (k == 'windows' and why == (CUR.get('sources') or {}).get('ssacli')):
                probs.append({'level': 'warn', 'text': why[:120]})
        CUR['problems'] = probs; CUR['missing'] = missing

def loop():
    TEMPS[:] = _load('temps.json', [])[-150:]
    KNOWN.update(_load('known.json', {}))
    every = max(60, int(P().get('read_every_s') or 300))
    while True:
        try: read_once()
        except Exception as e:
            log('drive read failed: %s' % e)
            with LOCK: CUR.update(error=str(e)[:200], reading=False)
        if use_helper():
            # the helper reads every 5 minutes by itself; look for its new reading every 20 s. "Read now" asks it for one.
            if WAKE.wait(20):
                WAKE.clear()
                if ask_helper():
                    with LOCK: CUR['reading'] = True
        else:
            WAKE.wait(every); WAKE.clear()

# ----------------------------------------------------------------------------- what Neuron calls
def cluster_folder():
    """the folder behind the Cluster share (N: on the other PCs), from the last Windows read; F:\\Cluster when unknown"""
    for sh in CUR.get('shares') or []:
        if str(sh.get('name') or '').lower() == 'cluster' and sh.get('path'): return str(sh['path']).rstrip('\\')
    return r'F:\Cluster'

def intranet_drives():
    """{letter + ':': {'mode', 'folder'}} from <cluster folder>\\Drives\\drives.json (the picker's choices)"""
    try:
        with open(os.path.join(cluster_folder(), 'Drives', 'drives.json'), encoding='utf-8-sig') as f: j = json.load(f)
        return {str(d['letter'])[:1].upper() + ':': {'mode': d.get('mode') or 'rw', 'folder': d.get('folder') or ''}
                for d in j.get('drives') or [] if isinstance(d, dict) and d.get('letter')}
    except Exception: return {}

def open_drive_picker(args=None):
    """opens the intranet drive picker on this PC's screen (it asks for admin itself)"""
    ps1 = os.path.join(HERE, 'intranet-drives.ps1')
    if not os.path.isfile(ps1): raise RuntimeError('intranet-drives.ps1 is missing next to the Cortex plug-in')
    subprocess.Popen(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', ps1,
                      '-Root', cluster_folder()], creationflags=NOWIN)
    log('intranet drive picker opened')
    return 'The drive picker is opening on the Z440\'s screen: say Yes to the admin question there, tick the drives, Apply.'

def setup(neuron):
    global NEURON
    NEURON = neuron
    os.makedirs(HISTORY, exist_ok=True)
    threading.Thread(target=loop, daemon=True, name='cortex-drives').start()
    neuron.log('Cortex drive reader started')

def summary():
    with LOCK:
        drives = list(CUR['drives']); vols = list(CUR['volumes']); probs = list(CUR['problems']); read_at = CUR['read_at']
    bay_vols = [v for v in vols if v['bay']]
    size = sum(v['size_gb'] for v in bay_vols); used = sum(v['used_gb'] for v in bay_vols)
    bays = [d for d in drives if d['enclosure'] != 'board']
    temps = [(d['temp_c'], d['slot']) for d in bays if d.get('temp_c') is not None]
    hot = max(temps) if temps else (None, '')
    return {'used_pct': round(used / size * 100, 1) if size else None, 'free_tb': round((size - used) / 1024, 2), 'total_tb': round(size / 1024, 2),
            'used_tb': round(used / 1024, 2), 'drives': len(bays), 'ok': sum(1 for d in bays if d.get('level') == 'ok'),
            'warn': sum(1 for d in bays if d.get('level') == 'warn'), 'bad': sum(1 for d in bays if d.get('level') == 'bad') + len(CUR.get('missing') or []),
            'hot_c': hot[0], 'hot_slot': hot[1], 'avg_c': round(sum(t for t, _ in temps) / len(temps), 1) if temps else None,
            'cool_c': min(t for t, _ in temps) if temps else None,
            'problems': [p['text'][:90] for p in probs[:5]], 'age_min': int((time.time() - read_at) / 60) if read_at else None}

def status():
    """small: goes into every heartbeat to Local-Brain (Neuron's 'extra'), must stay under 2,000 bytes"""
    rejudge()
    s = summary()
    return {'cortex': {k: s[k] for k in ('used_pct', 'free_tb', 'total_tb', 'drives', 'ok', 'warn', 'bad', 'hot_c', 'hot_slot', 'problems', 'age_min')}}

def strip():
    """up to 4 boxes for the top strip: {name, big, unit, lines[], series[], cls}"""
    rejudge()
    s = summary()
    with LOCK: ctrls = list(CUR['controllers']); temps = list(TEMPS); reading = CUR['reading']; err = CUR['error']; read_at = CUR['read_at']
    _, totals = volume_history()
    boxes = []
    stale = s['age_min'] is not None and s['age_min'] >= limits()['stale_warn_min']
    lines = ['%s / %s TB used' % (s['used_tb'], s['total_tb']), '%s TB free' % s['free_tb']]
    if stale: lines.append('drive data stale')
    elif not read_at: lines.append('reading drives…' if reading or not err else err[:40])
    boxes.append({'name': 'Storage (%d bay volumes)' % len([1 for v in CUR['volumes'] if v['bay']]), 'big': s['used_pct'], 'unit': '%', 'lines': lines,
                  'series': [{'vals': [round(u / t * 100, 1) if t else None for _, u, t in totals], 'label': 'Used, last %d day%s' % (len(totals), '' if len(totals) == 1 else 's')}],
                  'cls': 'hot' if stale and s['age_min'] >= limits()['stale_bad_min'] else ''})
    boxes.append({'name': 'Drive health', 'big': '%d/%d' % (s['ok'], s['drives'] + len(CUR.get('missing') or [])), 'unit': '',
                  'lines': ['%d warning%s' % (s['warn'], '' if s['warn'] == 1 else 's'), '%d bad' % s['bad'], 'missing %d' % len(CUR.get('missing') or [])],
                  'series': None, 'cls': 'hot' if s['bad'] else ('warm' if s['warn'] else '')})
    lim = limits()
    boxes.append({'name': 'Drive temps', 'big': s['hot_c'], 'unit': '°C',
                  'lines': ['average %s °C' % (s['avg_c'] if s['avg_c'] is not None else '--'), 'coolest %s °C' % (s['cool_c'] if s['cool_c'] is not None else '--'),
                            'hottest: %s' % short_slot(s['hot_slot'])],
                  'series': [{'vals': [t[1] for t in temps], 'label': 'Hottest'}, {'vals': [t[2] for t in temps], 'label': 'Average'}],
                  'cls': 'hot' if (s['hot_c'] or 0) >= lim['drive_temp_bad'] else ('warm' if (s['hot_c'] or 0) >= lim['drive_temp_warn'] else '')})
    if ctrls:
        ht = max((c['temp_c'] or 0) for c in ctrls)
        boxes.append({'name': 'HBA cards', 'big': ht or None, 'unit': '°C',
                      'lines': ['slot %s: %s °C · %s' % (c['slot'], int(c['temp_c']) if c['temp_c'] is not None else '--', c.get('status') or '?') for c in ctrls][:3],
                      'series': None, 'cls': 'hot' if any(c.get('level') == 'bad' for c in ctrls) else ('warm' if any(c.get('level') == 'warn' for c in ctrls) else '')})
    return boxes[:4]

def short_slot(slot):
    m = re.match(r'Card (\S+) · \S+ box \S+ bay (\S+)', slot or '')
    return 'c%s bay %s' % (m.group(1), m.group(2)) if m else (slot or '--')[:18]

def api(path, body):
    """GET/POST /api/x/<path> from the Cortex pages (this PC only)"""
    if path == 'drives':
        rejudge()
        with LOCK:
            out = {k: CUR[k] for k in ('drives', 'volumes', 'controllers', 'shares', 'problems', 'read_at', 'took_s', 'error', 'sources', 'admin', 'reading')}
            out['missing'] = [dict(KNOWN.get(s, {}), serial=s) for s in CUR.get('missing') or []]
        out['summary'] = summary(); out['limits'] = limits(); out['now'] = time.time()
        out['every_s'] = max(60, int(P().get('read_every_s') or 300))
        per, totals = volume_history()
        out['vol_history'] = {k: [[d, u] for d, u, _ in v] for k, v in per.items()}
        out['drive_history'] = drive_history()
        out['intranet'] = intranet_drives()
        return out
    if path == 'pick_drives':
        return {'message': open_drive_picker()}
    if path == 'install_smart':
        threading.Thread(target=install_smartmontools, daemon=True).start()
        return {'message': 'Downloading and installing smartmontools (about a minute). The Health page fills in after the next read.'}
    if path == 'smart_state':
        return {'installed': bool(smartctl_exe()), 'install': dict(INSTALL)}
    if path == 'read_now':
        WAKE.set(); return {'message': 'Reading the drives now (takes a minute or two).'}
    raise RuntimeError('unknown Cortex request: %s' % path)

INSTALL = {'state': '', 'note': ''}
def install_smartmontools():
    """downloads the newest smartmontools Windows installer from its GitHub releases and installs it silently (/S).
    Cortex runs as the normal user (A40/A41): Windows asks for admin once, on this PC's screen. Then reads the drives again."""
    import tempfile
    try:
        INSTALL.update(state='downloading', note='')
        op = urllib.request.build_opener()
        rel = json.loads(op.open(urllib.request.Request('https://api.github.com/repos/smartmontools/smartmontools/releases/latest',
                                                       headers={'User-Agent': 'Cortex'}), timeout=30).read().decode())
        asset = next((a for a in rel.get('assets') or [] if str(a.get('name', '')).endswith('win32-setup.exe')), None)
        if not asset: raise RuntimeError('no Windows installer in the newest release')
        dst = os.path.join(tempfile.gettempdir(), asset['name'])
        with op.open(urllib.request.Request(asset['browser_download_url'], headers={'User-Agent': 'Cortex'}), timeout=120) as r, open(dst, 'wb') as f:
            f.write(r.read())
        INSTALL.update(state='installing', note=asset['name'])
        code = None
        if elevated() or not WIN:
            code = subprocess.run([dst, '/S'], timeout=300, creationflags=NOWIN).returncode
        else:
            import ctypes
            INSTALL.update(note=asset['name'] + ' - say Yes to the admin prompt on this PC')
            if ctypes.windll.shell32.ShellExecuteW(None, 'runas', dst, '/S', None, 0) <= 32:
                raise RuntimeError('the admin prompt was declined')
            for _ in range(300):
                if smartctl_exe(): break
                time.sleep(1)
        if not smartctl_exe(): raise RuntimeError('the installer finished (code %s) but smartctl.exe is not there' % code)
        INSTALL.update(state='done', note='smartmontools %s installed' % rel.get('tag_name', ''))
        log('smartmontools installed: %s' % asset['name']); WAKE.set()
    except Exception as e:
        INSTALL.update(state='failed', note=str(e)[:200]); log('smartmontools install failed: %s' % e)

def drive_history(days=31):
    """{serial: [[date, temp_c, uncorrected], ...]} from this month's and last month's files"""
    out = {}
    if not os.path.isdir(HISTORY): return out
    files = sorted(f for f in os.listdir(HISTORY) if re.match(r'^\d{4}-\d{2}\.csv$', f))[-2:]
    for fn in files:
        try:
            with open(os.path.join(HISTORY, fn), encoding='utf-8') as fh:
                for row in csv.DictReader(fh):
                    out.setdefault(row['serial'], []).append([row['date'], _num(row.get('temp_c')), _num(row.get('uncorrected'))])
        except (OSError, KeyError): continue
    return {k: v[-days:] for k, v in out.items()}

def read_drives_now(args):
    WAKE.set(); return 'Reading the drives now.'

def forget_missing_drives(args):
    """a drive you took out on purpose: stop reporting it as missing"""
    with LOCK:
        gone = list(CUR.get('missing') or [])
        for s in gone: KNOWN.pop(s, None)
        _save('known.json', dict(KNOWN))
    rejudge()
    return 'Forgot %d missing drive(s).' % len(gone) if gone else 'No missing drives to forget.'

ACTIONS = {'read_drives_now': read_drives_now, 'forget_missing_drives': forget_missing_drives, 'pick_intranet_drives': open_drive_picker}

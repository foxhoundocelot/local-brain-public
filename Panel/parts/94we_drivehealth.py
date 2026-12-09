# 94we_drivehealth.py - DRIVE HEALTH WATCHER (Dec 8, drive-health branch): SMART / disk health of every drive on every PC, read only.
# How: the same signed node_run path the Glia capability check uses (no Neuron update needed); on the hub the same PowerShell runs
# here. The script (DH_PS) only READS: Get-PhysicalDisk + Get-StorageReliabilityCounter (temperature, wear, uncorrected errors,
# power-on hours) and, when smartctl (smartmontools) is installed, `smartctl --scan` + `smartctl -A -H -i -j` per drive
# (reallocated / pending / uncorrectable sectors, media wear, NVMe health log). Nothing is installed, changed or written on a PC.
# Windows hides the detailed counters from a normal user: without admin rights a PC shows Windows' basic health only (said so).
# When: once a night inside a window (Drive health card: on/off, from/to hour) when the cluster is idle, and "Check all drives now".
# Offline and paused PCs (a game / Unity / Blender running) and PCs a chat holds on the Callosum board are skipped and named.
# Kept: Logs\drive-health.json: each PC's last answer + a small per-drive trend (keyed by serial, one point per 6 h, 120 points).
# Warnings in plain words: health not OK, SMART failing, reallocated / pending / uncorrectable sectors (and rising), wear 80 / 90 %,
# temperature over the limit, NVMe critical warning / spare low.
# Shows: Jobs page card (ui\x_drivehealth.js), a Drive health tile on the Status page (same script), a warning line on the
# wall board's PC tile (phone_xstatus) and 'drive_health' in the board's extras.
#   GET  /api/x/drivehealth            state (no PIN, read only)          ?script=1 adds the PowerShell that runs
#   POST /api/x/drivehealth            {action: check [pc] | settings {...}}  (owner)
#   runner {"tool":"drivehealth","action":"state|check|history", "pc":"...", "disk":"...", "wait":true}
#   workloads: id 'drive-health', kind 'drives' (start = check now, status = that check)
DH_FILE = J(ROOT, 'Logs', 'drive-health.json')
DH_KEEP = 120                       # points per drive
DH_MERGE_S = 6 * 3600               # checks closer than this replace the last point (a click-happy day stays one point)
DH_RISE_S = 7 * 86400               # "went up" = compared with the oldest point of the last 7 days: a rise stays red a week
DH_DEFAULTS = {'dh_auto': True, 'dh_from': 2, 'dh_to': 6, 'dh_hdd_warn': 50, 'dh_hdd_bad': 60, 'dh_ssd_warn': 70, 'dh_ssd_bad': 80,
               'dh_wear_warn': 80, 'dh_wear_bad': 90}
DH = globals().setdefault('DH', {'lock': threading.Lock(), 'running': '', 'step': '', 'runs': {}, 'pcs': {}, 'disks': {}, 'night': {}, 'error': ''})
DH_SMART_HINT = ('smartctl is not installed on this PC, so only Windows\' own disk health is read. To add the deeper SMART check: '
                 'download smartmontools (free) from smartmontools.org, run the Windows installer with the normal options, then press '
                 '"Check all drives now". Local-Brain never installs it for you.')
DH_ADMIN_HINT = ('Local-Brain runs as a normal user here, so Windows hides the detailed counters (temperature, wear, error counts) and '
                 'smartctl cannot open the drives. The basic health from Windows is still checked.')

DH_PS = r'''
$ErrorActionPreference = 'SilentlyContinue'
$admin = $false; try { $admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator) } catch { }
function N($v) { if ($null -eq $v -or "$v" -eq '') { return $null }; try { return [double]$v } catch { return $null } }
$disks = @(); $relErr = ''
foreach ($d in @(Get-PhysicalDisk | Sort-Object { [int]"$($_.DeviceId)" })) {
  $r = $null; try { $r = $d | Get-StorageReliabilityCounter -ErrorAction Stop } catch { $relErr = "$($_.Exception.Message)".Trim() }
  $disks += [ordered]@{ num = "$($d.DeviceId)"; model = "$($d.FriendlyName)".Trim(); serial = "$($d.SerialNumber)".Trim(); media = "$($d.MediaType)"; bus = "$($d.BusType)";
    size_gb = [math]::Round([double]$d.Size / 1GB); health = "$($d.HealthStatus)"; op = (@($d.OperationalStatus) | ForEach-Object { "$_" }) -join ', ';
    rel = [bool]$r; temp = (N $r.Temperature); wear = (N $r.Wear); read_unc = (N $r.ReadErrorsUncorrected);
    write_unc = (N $r.WriteErrorsUncorrected); hours = (N $r.PowerOnHours) }
}
$sc = ''
foreach ($p in @((Get-Command smartctl.exe -ErrorAction SilentlyContinue | Select-Object -First 1).Source, "$env:ProgramFiles\smartmontools\bin\smartctl.exe", "${env:ProgramFiles(x86)}\smartmontools\bin\smartctl.exe", 'D:\smartmontools\bin\smartctl.exe')) { if ($p -and (Test-Path $p)) { $sc = $p; break } }
$smart = @(); $scErr = ''
if ($sc) {
  $devs = @(); try { $devs = @(((& $sc --scan -j 2>$null) | Out-String | ConvertFrom-Json).devices) } catch { $scErr = 'smartctl --scan gave no list' }
  $want = @(5, 177, 187, 197, 198, 202, 231, 233)
  foreach ($dv in ($devs | Select-Object -First 16)) {
    $a = @('-A', '-H', '-i', '-j'); if ($dv.type) { $a += @('-d', "$($dv.type)") }; $a += "$($dv.name)"
    $j = $null; try { $j = (& $sc @a 2>$null) | Out-String | ConvertFrom-Json } catch { }
    if (-not $j) { $smart += [ordered]@{ dev = "$($dv.name)"; error = 'no answer' }; continue }
    $tab = @($j.ata_smart_attributes.table)
    $at = (@($tab | Where-Object { $want -contains [int]$_.id } | ForEach-Object { '{0}:{1}:{2}:{3}' -f [int]$_.id, $_.value, $_.thresh, $_.raw.value }) -join ';')
    $fail = @($tab | Where-Object { [int]$_.thresh -gt 0 -and [int]$_.value -le [int]$_.thresh } | ForEach-Object { "$($_.name)" })
    $nv = $j.nvme_smart_health_information_log
    $smart += [ordered]@{ dev = "$($dv.name)"; exit = (N $j.smartctl.exit_status); model = "$($j.model_name)".Trim(); serial = "$($j.serial_number)".Trim();
      passed = $j.smart_status.passed; temp = (N $j.temperature.current); hours = (N $j.power_on_time.hours); a = $at; fail = $fail;
      nvme = $(if ($nv) { [ordered]@{ used = (N $nv.percentage_used); media_errors = (N $nv.media_errors); crit = (N $nv.critical_warning); spare = (N $nv.available_spare); spare_th = (N $nv.available_spare_threshold); temp = (N $nv.temperature) } } else { $null }) }
  }
}
$o = [ordered]@{ v = 2; pc = "$env:COMPUTERNAME"; admin = $admin; disks = @($disks); rel_error = $relErr; smartctl = $sc; smart_error = $scErr; smart = @($smart); trimmed = '' }
$t = $o | ConvertTo-Json -Compress -Depth 6
if ($t.Length -gt 11000) { foreach ($x in $smart) { if ($x.Contains('a')) { $x['a'] = '' } }; $o.trimmed = 'attributes'; $t = $o | ConvertTo-Json -Compress -Depth 6 }
if ($t.Length -gt 11000) { $o.smart = @(); $o.smart_error = 'too many drives for one answer: Windows health only'; $o.trimmed = 'smart'; $t = $o | ConvertTo-Json -Compress -Depth 6 }
$t
'''


def dh_cfg(k):
    v = CFG.get(k, DH_DEFAULTS[k])
    if isinstance(DH_DEFAULTS[k], bool): return bool(v)
    try: return int(v)
    except (TypeError, ValueError): return DH_DEFAULTS[k]


def dh_load():
    d = load_json(DH_FILE, {}) or {}
    with DH['lock']:
        DH['pcs'] = d.get('pcs') if isinstance(d.get('pcs'), dict) else {}
        DH['disks'] = d.get('disks') if isinstance(d.get('disks'), dict) else {}
        DH['night'] = d.get('night') if isinstance(d.get('night'), dict) else {}


def dh_save():
    with DH['lock']: data = json.loads(json.dumps({'pcs': DH['pcs'], 'disks': DH['disks'], 'night': DH['night']}))
    try: os.makedirs(os.path.dirname(DH_FILE), exist_ok=True); save_json(DH_FILE, data)
    except Exception as e: DH['error'] = 'saving %s: %s' % (DH_FILE, str(e)[:120])


dh_load()


# ---------------------------------------------------------------- reading one PC's answer
def _dh_num(v):
    if v is None or v == '' or isinstance(v, bool): return None
    try: return float(v)
    except (TypeError, ValueError): return None


def _dh_int(v):
    n = _dh_num(v)
    return None if n is None else int(n)


def _dh_sn(s): return re.sub(r'[^A-Z0-9]', '', str(s or '').upper())
def _dh_model(s): return re.sub(r'\s+', ' ', str(s or '')).strip()


def dh_json_out(text):
    m = re.search(r'\{.*\}', str(text or ''), re.S)
    if not m: raise RuntimeError('the PC sent no answer')
    d = json.loads(m.group(0))
    if not isinstance(d, dict) or not isinstance(d.get('disks', []), (list, dict)): raise RuntimeError('the answer is not a disk list')
    return d


def _dh_list(v): return v if isinstance(v, list) else [v] if isinstance(v, dict) else []


def _dh_smart_fields(s):
    """what one smartctl answer says, in plain numbers (None = not reported)"""
    A = {}
    for a in _dh_list(s.get('attrs')):                 # (the v1 answer: a list of attribute objects)
        if isinstance(a, dict) and _dh_int(a.get('id')) is not None: A[_dh_int(a['id'])] = a
    for part in str(s.get('a') or '').split(';'):      # v2: 'id:value:thresh:raw;...' (keeps the answer under the Neuron's 12,000 characters)
        f = part.split(':')
        if len(f) == 4 and _dh_int(f[0]) is not None: A[_dh_int(f[0])] = {'id': f[0], 'value': f[1], 'thresh': f[2], 'raw': f[3]}
    raw = lambda i: _dh_int((A.get(i) or {}).get('raw'))
    o = {'realloc': raw(5), 'pending': raw(197), 'unc': None, 'wear': None, 'temp': _dh_num(s.get('temp')), 'hours': _dh_int(s.get('hours')),
         'passed': s.get('passed') if isinstance(s.get('passed'), bool) else None, 'failing_attrs': [], 'nvme': None, 'open_failed': False}
    u = [x for x in (raw(198), raw(187)) if x is not None]
    o['unc'] = max(u) if u else None
    for aid in (177, 231, 233, 202):                  # normalized value = life left in %
        v = _dh_num((A.get(aid) or {}).get('value'))
        if v is not None and 0 <= v <= 100: o['wear'] = 100 - v; break
    for a in A.values():
        v, th = _dh_num(a.get('value')), _dh_num(a.get('thresh'))
        if v is not None and th and v <= th: o['failing_attrs'].append(str(a.get('name') or a.get('id')))
    for n in _dh_list(s.get('fail')) if isinstance(s.get('fail'), list) else ([s['fail']] if isinstance(s.get('fail'), str) and s['fail'] else []):
        if str(n) not in o['failing_attrs']: o['failing_attrs'].append(str(n)[:40])
    nv = s.get('nvme') if isinstance(s.get('nvme'), dict) else None
    if nv:
        o['nvme'] = {k: _dh_num(nv.get(k)) for k in ('used', 'media_errors', 'crit', 'spare', 'spare_th', 'temp')}
        if o['nvme']['used'] is not None: o['wear'] = o['nvme']['used']
        if o['nvme']['media_errors'] is not None: o['unc'] = int(o['nvme']['media_errors'])
        if o['temp'] is None: o['temp'] = o['nvme']['temp']
    ex = _dh_int(s.get('exit')) or 0
    if ex & 2 and not A and not nv and o['passed'] is None: o['open_failed'] = True
    if ex & 8 and o['passed'] is None: o['passed'] = False
    return o


def dh_parse(d, pc):
    """the PC's answer -> its drives: Windows' list matched to smartctl's by serial number (or by model when only one fits)"""
    pc = str(pc).upper()
    smart = [s for s in _dh_list(d.get('smart')) if isinstance(s, dict) and not s.get('error')]
    used = set(); out = []
    for w in _dh_list(d.get('disks')):
        if not isinstance(w, dict): continue
        sn, model = _dh_sn(w.get('serial')), _dh_model(w.get('model'))
        hit = None
        for i, s in enumerate(smart):
            ss = _dh_sn(s.get('serial'))
            if i not in used and sn and ss and (sn == ss or (len(sn) >= 6 and len(ss) >= 6 and (sn in ss or ss in sn))): hit = i; break
        if hit is None:
            same = [i for i, s in enumerate(smart) if i not in used and _dh_model(s.get('model')).lower() == model.lower() and model]
            if len(same) == 1: hit = same[0]
        rec = {'pc': pc, 'num': str(w.get('num') or ''), 'model': model or 'drive %s' % w.get('num'), 'serial': str(w.get('serial') or '').strip(),
               'media': str(w.get('media') or ''), 'bus': str(w.get('bus') or ''), 'size_gb': _dh_int(w.get('size_gb')), 'health': str(w.get('health') or ''),
               'op': str(w.get('op') or ''), 'temp': _dh_num(w.get('temp')), 'wear': _dh_num(w.get('wear')), 'hours': _dh_int(w.get('hours')),
               'unc': None, 'realloc': None, 'pending': None, 'passed': None, 'failing_attrs': [], 'nvme': None, 'sources': ['windows'],
               'details': bool(w.get('rel'))}
        wu = [x for x in (_dh_int(w.get('read_unc')), _dh_int(w.get('write_unc'))) if x is not None]
        if wu: rec['unc'] = sum(wu)
        if hit is not None:
            used.add(hit); _dh_merge(rec, _dh_smart_fields(smart[hit]))
        out.append(rec)
    for i, s in enumerate(smart):                       # a drive only smartctl sees (behind a RAID / USB bridge)
        if i in used: continue
        if _dh_smart_fields(s)['open_failed'] or not (_dh_sn(s.get('serial')) or _dh_model(s.get('model'))): continue   # no admin: not a drive
        rec = {'pc': pc, 'num': str(s.get('dev') or ''), 'model': _dh_model(s.get('model')) or str(s.get('dev') or 'drive'), 'serial': str(s.get('serial') or '').strip(),
               'media': 'SSD' if isinstance(s.get('nvme'), dict) else '', 'bus': str(s.get('type') or ''), 'size_gb': None, 'health': '', 'op': '', 'temp': None,
               'wear': None, 'hours': None, 'unc': None, 'realloc': None, 'pending': None, 'passed': None, 'failing_attrs': [], 'nvme': None, 'sources': [], 'details': False}
        _dh_merge(rec, _dh_smart_fields(s)); out.append(rec)
    for r in out: r['key'] = dh_key(r)
    return out


def dh_smart_blocked(d):
    """how many drives smartctl could not open (it needs admin rights) -> int"""
    return len([s for s in _dh_list(d.get('smart')) if isinstance(s, dict) and not s.get('error') and _dh_smart_fields(s)['open_failed']])


def _dh_merge(rec, f):
    if f['open_failed']: rec['smart_note'] = 'smartctl could not open this drive (it needs admin rights)'; return
    rec['sources'].append('smartctl'); rec['details'] = True
    for k in ('temp', 'wear', 'hours'):
        if f[k] is not None: rec[k] = f[k]
    for k in ('realloc', 'pending', 'passed', 'nvme'):
        rec[k] = f[k]
    if f['unc'] is not None: rec['unc'] = max(f['unc'], rec['unc'] or 0)
    rec['failing_attrs'] = f['failing_attrs']


def dh_key(r):
    sn = _dh_sn(r.get('serial'))
    return sn if len(sn) >= 4 else '%s|%s|%s' % (r.get('pc'), _dh_model(r.get('model')), r.get('num'))


def _dh_kind(r):
    m = str(r.get('media') or '').upper()
    if m == 'HDD': return 'hdd'
    if m == 'SSD' or r.get('nvme') or 'NVME' in str(r.get('bus') or '').upper(): return 'ssd'
    return 'hdd' if (r.get('realloc') is not None and r.get('wear') is None) else 'ssd'


def dh_base(key, now_t=None):
    """the point to compare with: the oldest of the last 7 days (else the newest older one)"""
    now_t = now_t or time.time()
    pts = ((DH['disks'].get(key) or {}).get('points') or [])
    recent = [p for p in pts if now_t - float(p.get('t') or 0) <= DH_RISE_S]
    return recent[0] if recent else (pts[-1] if pts else None)


def dh_judge(r, base=None):
    """-> ('ok' | 'warn' | 'bad' | 'unknown', [(level, plain words)])"""
    why = []
    add = lambda lvl, t: why.append((lvl, t))
    h = str(r.get('health') or '')
    if h.lower() == 'unhealthy': add('bad', 'Windows says this drive is failing (health: Unhealthy). Copy what matters off it now.')
    elif h.lower() == 'warning': add('warn', 'Windows has a warning for this drive (health: Warning).')
    if r.get('passed') is False: add('bad', 'The drive\'s own self-check (SMART) says it is failing. Copy what matters off it now.')
    if r.get('failing_attrs'): add('bad', 'Below the maker\'s failure line: %s.' % ', '.join(r['failing_attrs'][:4]))
    op = str(r.get('op') or '')
    if op and 'OK' not in [x.strip().upper() for x in op.split(',')]: add('warn', 'Windows reports: %s.' % op)
    b = base or {}
    def rise(k):
        v, was = r.get(k), b.get(k)
        return v is not None and was is not None and v > was
    since = (' since %s' % b.get('d')) if b.get('d') else ''
    if r.get('realloc'):
        if rise('realloc'): add('bad', '%d worn-out spots moved to spare space (reallocated sectors), up from %d%s. Back it up and plan a new drive.' % (r['realloc'], b['realloc'], since))
        else: add('warn', '%d worn-out spots were moved to spare space (reallocated sectors). Not rising; keep an eye on it.' % r['realloc'])
    if r.get('pending'):
        if rise('pending'): add('bad', '%d unreadable spots waiting to be dealt with (pending sectors), up from %d%s. Back it up now.' % (r['pending'], b['pending'], since))
        else: add('warn', '%d unreadable spots waiting to be dealt with (pending sectors). Back up this drive.' % r['pending'])
    if r.get('unc'):
        if rise('unc'): add('bad', '%d errors the drive could not fix, up from %d%s. Back it up now.' % (r['unc'], b['unc'], since))
        else: add('warn', '%d errors the drive could not fix (an old count, not rising).' % r['unc'])
    nv = r.get('nvme') or {}
    if nv.get('crit'): add('bad', 'The drive raised a critical warning (NVMe code %d).' % int(nv['crit']))
    if nv.get('spare') is not None and nv.get('spare_th') and nv['spare'] < nv['spare_th']:
        add('bad', 'Spare space is almost used up (%d%% left, maker\'s limit %d%%).' % (nv['spare'], nv['spare_th']))
    w = r.get('wear')
    if w is not None:
        if w >= dh_cfg('dh_wear_bad'): add('bad', 'Worn %d%% (red line %d%%). Replace it soon.' % (w, dh_cfg('dh_wear_bad')))
        elif w >= dh_cfg('dh_wear_warn'): add('warn', 'Worn %d%% (amber line %d%%). Plan a replacement.' % (w, dh_cfg('dh_wear_warn')))
    t = r.get('temp')
    if t is not None and t > 0:
        kind = _dh_kind(r)
        warn_t, bad_t = (dh_cfg('dh_hdd_warn'), dh_cfg('dh_hdd_bad')) if kind == 'hdd' else (dh_cfg('dh_ssd_warn'), dh_cfg('dh_ssd_bad'))
        nm = 'a hard disk' if kind == 'hdd' else 'an SSD'
        if t >= bad_t: add('bad', 'Very hot: %d C (limit %d C for %s). Check its fan and airflow.' % (t, bad_t, nm))
        elif t >= warn_t: add('warn', 'Running warm: %d C (amber at %d C for %s).' % (t, warn_t, nm))
    lv = 'bad' if any(x[0] == 'bad' for x in why) else 'warn' if why else 'ok'
    if lv == 'ok' and h.lower() in ('', 'unknown') and not r.get('details'): lv = 'unknown'
    return lv, why


def dh_point(r, lvl):
    return {'t': int(time.time()), 'd': time.strftime('%Y-%m-%d'), 'lvl': lvl, 'temp': r.get('temp'), 'wear': r.get('wear'),
            'realloc': r.get('realloc'), 'pending': r.get('pending'), 'unc': r.get('unc'), 'hours': r.get('hours'), 'health': r.get('health')}


def dh_record(pc, d):
    """one PC's answer -> judged drives, kept in the trend file"""
    disks = dh_parse(d, pc)
    with DH['lock']:
        for r in disks:
            base = dh_base(r['key'])
            r['level'], why = dh_judge(r, base)
            r['why'] = [t for _, t in why]
            rec = DH['disks'].setdefault(r['key'], {'points': []})
            rec.update(pc=r['pc'], model=r['model'], serial=r['serial'])
            pts = rec['points']
            pt = dh_point(r, r['level'])
            same = pts and all(pts[-1].get(k) == pt[k] for k in ('realloc', 'pending', 'unc', 'health'))   # a change always gets its own point
            if same and pt['t'] - float(pts[-1].get('t') or 0) < DH_MERGE_S: pts[-1] = pt
            else: pts.append(pt)
            del pts[:-DH_KEEP]
        if len(DH['disks']) > 300:                                  # drives gone for good fall off the oldest first
            for k in sorted(DH['disks'], key=lambda k: (DH['disks'][k].get('points') or [{}])[-1].get('t') or 0)[:len(DH['disks']) - 300]:
                DH['disks'].pop(k, None)
    return disks


# ---------------------------------------------------------------- which PCs, and which are skipped
def dh_hub(): return (socket.gethostname() or 'HUB').upper()


def dh_pcs():
    """[(nid or None for the hub, PC name)] the hub first, then every accepted Neuron (not a lent phone)"""
    out = [(None, dh_hub())]
    with NODE_LOCK:
        saved = nodes_saved()
        items = [(nid, str(((NODES.get(nid) or {}).get('beat') or {}).get('name') or rec.get('name') or '').upper())
                 for nid, rec in saved.items() if isinstance(rec, dict) and rec.get('approved')]
    for nid, name in sorted(items, key=lambda x: x[1]):
        if not name or name == out[0][1]: continue
        try:
            if node_is_phone(nid): continue
        except NameError: pass
        out.append((nid, name))
    return out


def dh_skip_why(nid, name, auto=False):
    """'' = check it now, else why it is skipped (plain words)"""
    if nid is None: return ''
    with NODE_LOCK:
        live = NODES.get(nid)
        if not node_online(live): return 'offline'
        b = dict(live.get('beat') or {})
    try:
        if glia_paused(b, name): return 'paused (a program it pauses for is running)'
    except NameError: pass
    try:
        held = glia_board_holder(name)
        if held: return held
    except NameError: pass
    if auto:
        hw = b.get('hw') or {}
        try: cpu = float(hw.get('cpu') or 0)
        except (TypeError, ValueError): cpu = 0.0
        if cpu > 60: return 'busy (CPU %d %%), tried again later tonight' % cpu
        try:
            if glia_running_on(name): return 'running a Glia job, tried again later tonight'
        except NameError: pass
    return ''


def dh_ask(nid, name):
    """runs DH_PS on that PC (node_run) or here (the hub) -> its parsed answer"""
    if nid is None:
        if os.name != 'nt': raise RuntimeError('this check needs Windows PowerShell')
        return dh_json_out(powershell(DH_PS, 150))
    r = node_run(name, DH_PS, 120, 150)
    if (r or {}).get('pending'): raise RuntimeError('no answer in time (the PC may be busy)')
    if (r or {}).get('error') and not (r or {}).get('out'): raise RuntimeError(str(r['error'])[:200])
    return dh_json_out((r or {}).get('out'))


def dh_check_pc(nid, name, auto=False):
    """checks one PC (or says why not) -> its state record"""
    name = str(name).upper()
    with DH['lock']: rec = dict(DH['pcs'].get(name) or {}, name=name, hub=nid is None)
    rec['tried'] = int(time.time())
    why = dh_skip_why(nid, name, auto)
    if why:
        rec.update(state='offline' if why == 'offline' else 'skipped', note=why)
    else:
        try:
            d = dh_ask(nid, name)
            disks = dh_record(name, d)
            rec.update(state='ok', note='', checked=int(time.time()), disks=disks, smartctl=str(d.get('smartctl') or ''), smart_blocked=dh_smart_blocked(d),
                       trimmed=str(d.get('trimmed') or ''),
                       admin=bool(d.get('admin')), limited=not any(x.get('details') for x in disks),
                       rel_error=str(d.get('rel_error') or '')[:200], smart_error=str(d.get('smart_error') or '')[:200])
        except Exception as e:
            rec.update(state='offline' if 'offline' in str(e).lower() else 'error', note=str(e)[:200])
    lv = [x.get('level') for x in rec.get('disks') or []]
    rec['level'] = 'bad' if 'bad' in lv else 'warn' if 'warn' in lv else 'ok' if lv else 'unknown'
    with DH['lock']: DH['pcs'][name] = rec
    return rec


# ---------------------------------------------------------------- a check run (button, runner, workload, nightly)
def _dh_run(run, targets, auto):
    try:
        for nid, name in targets:
            if run.get('stop'): break
            with DH['lock']: DH['step'] = name
            rec = dh_check_pc(nid, name, auto)
            line = {'pc': name, 'state': rec['state'], 'note': rec.get('note') or '', 'level': rec.get('level'), 'disks': len(rec.get('disks') or [])}
            with DH['lock']:
                run['pcs'].append(line)
                if auto and rec['state'] == 'ok': DH['night'][name] = dh_night_key()
                if auto and rec['state'] == 'error':
                    k = 'tries:%s' % name; n = DH['night'].get(k) or [dh_night_key(), 0]
                    DH['night'][k] = [dh_night_key(), (n[1] if n[0] == dh_night_key() else 0) + 1]
            dh_save()
        bad = [p['pc'] for p in run['pcs'] if p['level'] == 'bad' and p['state'] == 'ok']
        warn = [p['pc'] for p in run['pcs'] if p['level'] == 'warn' and p['state'] == 'ok']
        skipped = ['%s (%s)' % (p['pc'], p['note'] or p['state']) for p in run['pcs'] if p['state'] != 'ok']
        nok = len([p for p in run['pcs'] if p['state'] == 'ok'])
        run['text'] = 'Checked %d PC%s.%s%s%s' % (nok, '' if nok == 1 else 's',
                                                  ' Act now: %s.' % ', '.join(bad) if bad else '', ' Watch: %s.' % ', '.join(warn) if warn else '',
                                                  ' Skipped: %s.' % '; '.join(skipped) if skipped else '')
        known = [p for p in run['pcs'] if p['state'] == 'ok' and p['level'] in ('ok', 'warn', 'bad')]
        if not bad and not warn and known: run['text'] += ' Every drive that answered looks fine.'
        elif not nok: run['text'] += ' No PC answered.'
        run['state'] = 'done'
    except Exception as e:
        run.update(state='failed', text='The check stopped: %s' % str(e)[:200])
    finally:
        run['ended'] = int(time.time())
        with DH['lock']: DH['running'] = ''; DH['step'] = ''
        try:
            if not auto or any(p['state'] == 'ok' for p in run['pcs']): plog('drive health: %s' % run['text'][:300])
        except Exception: pass


def dh_check(pc='', by='page', auto=False, wait=0):
    """starts a check of every PC (or one) in the background -> the run record"""
    targets = dh_pcs()
    if pc:
        want = str(pc).upper()
        targets = [t for t in targets if t[1] == want or (want in ('HUB', 'THIS', 'LOCAL') and t[0] is None)]
        if not targets: raise RuntimeError('No PC called %s (have: %s)' % (pc, ', '.join(t[1] for t in dh_pcs())))
    with DH['lock']:
        if DH['running']:
            r = DH['runs'].get(DH['running']) or {}
            return dict(r, already=True, text='A check is already running (%s); it is on %s.' % (r.get('id'), DH['step'] or 'its first PC'))
        rid = 'dh%d' % (time.time() * 1000 % 10 ** 11)
        run = {'id': rid, 'state': 'running', 'by': str(by)[:30], 'auto': auto, 'started': int(time.time()), 'pcs': [], 'ended': 0,
               'plan': [t[1] for t in targets], 'text': 'Checking %s.' % ', '.join(t[1] for t in targets)}
        dh_add_run(run)
    th = threading.Thread(target=_dh_run, args=(run, targets, auto), daemon=True, name='drive-health')
    th.start()
    if wait: th.join(max(1, min(900, int(wait))))
    return run


def dh_add_run(run):
    """(under DH['lock']) keeps a run as the running one; the last 20 are kept"""
    DH['runs'][run['id']] = run; DH['running'] = run['id']
    for k in sorted(DH['runs'], key=lambda k: DH['runs'][k]['started'])[:-20]: DH['runs'].pop(k, None)


def dh_night_key(t=None):
    """the night a time belongs to: hours before noon count to the evening before"""
    t = t or time.time()
    return time.strftime('%Y-%m-%d', time.localtime(t - (12 * 3600 if time.localtime(t).tm_hour < 12 else 0)))


def dh_in_window(t=None):
    h = time.localtime(t or time.time()).tm_hour
    a, b = dh_cfg('dh_from') % 24, dh_cfg('dh_to') % 24
    return False if a == b else (a <= h < b) if a < b else (h >= a or h < b)


def dh_cluster_idle():
    """'' when the cluster is idle enough for the nightly check, else why not"""
    try:
        if image_work_waiting(): return 'pictures or 3D shapes are waiting'
    except NameError: pass
    return ''


def dh_night_due():
    """the PCs the nightly check still has to do tonight (none outside the window, when switched off or when busy)"""
    if not dh_cfg('dh_auto') or not dh_in_window() or DH['running'] or dh_cluster_idle(): return []
    key = dh_night_key()
    out = []
    for nid, name in dh_pcs():
        if DH['night'].get(name) == key: continue
        t = DH['night'].get('tries:%s' % name)
        if t and t[0] == key and t[1] >= 3: continue                 # failed 3 times tonight: tomorrow again (the card shows why)
        if dh_skip_why(nid, name, True): continue                      # offline / paused / held / busy: looked at again in 5 min
        out.append((nid, name))
    return out


def dh_loop():
    while True:
        time.sleep(300)
        try:
            due = dh_night_due()
            if not due: continue
            with DH['lock']:
                if DH['running']: continue
                rid = 'dh%d' % (time.time() * 1000 % 10 ** 11)
                run = {'id': rid, 'state': 'running', 'by': 'nightly', 'auto': True, 'started': int(time.time()), 'pcs': [], 'ended': 0,
                       'plan': [t[1] for t in due], 'text': 'Nightly check: %s.' % ', '.join(t[1] for t in due)}
                dh_add_run(run)
            _dh_run(run, due, True)
        except Exception as e:
            DH['error'] = 'nightly check: %s' % str(e)[:160]


ext_background(dh_loop)
ext_busy_check(lambda: ['the drive health check (%s)' % (DH['step'] or 'starting')] if DH['running'] else [])


# ---------------------------------------------------------------- what the pages, the runner and the board read
def dh_trend(key, n=30):
    with DH['lock']: pts = list(((DH['disks'].get(key) or {}).get('points') or [])[-n:])
    return [{k: p.get(k) for k in ('t', 'd', 'lvl', 'temp', 'wear', 'realloc', 'pending', 'unc')} for p in pts]


def dh_state(script=False):
    with DH['lock']:
        pcs = json.loads(json.dumps(DH['pcs'])); running = DH['running']; step = DH['step']
        night = {k: v for k, v in DH['night'].items() if not k.startswith('tries:')}
        runs = sorted(DH['runs'].values(), key=lambda r: r['started'], reverse=True)[:5]
        runs = json.loads(json.dumps([{k: v for k, v in r.items() if k != 'stop'} for r in runs]))
    order = [n for _, n in dh_pcs()]
    known = set(order)
    rows = []
    for nid, name in dh_pcs():
        p = pcs.get(name) or {'name': name, 'state': 'never', 'note': 'not checked yet', 'disks': [], 'level': 'unknown', 'hub': nid is None}
        p['now'] = dh_skip_why(nid, name)                              # offline / paused right now (the last answer stays shown)
        p['hint'] = DH_SMART_HINT if p.get('checked') and not p.get('smartctl') else ''
        p['admin_hint'] = DH_ADMIN_HINT if p.get('checked') and (p.get('limited') or p.get('smart_blocked')) else ''
        rows.append(p)
    for name, p in pcs.items():                                        # a PC that left the list keeps its last answer (marked)
        if name not in known: rows.append(dict(p, gone=True, now='no longer on the Neurons page'))
    for p in rows:
        for d in p.get('disks') or []: d['trend'] = dh_trend(d.get('key'))
    disks = [d for p in rows for d in p.get('disks') or []]
    cnt = {lv: len([d for d in disks if d.get('level') == lv]) for lv in ('ok', 'warn', 'bad', 'unknown')}
    last = max([p.get('checked') or 0 for p in rows] or [0])
    o = {'pcs': rows, 'counts': cnt, 'drives': len(disks), 'running': running, 'step': step, 'runs': runs, 'last': last,
         'no_smartctl': [p['name'] for p in rows if p.get('checked') and not p.get('smartctl')],
         'warnings': dh_warnings(rows), 'error': DH.get('error') or '',
         'settings': {k: dh_cfg(k) for k in DH_DEFAULTS}, 'window_now': dh_in_window(), 'tonight': dh_night_key(),
         'night_done': night, 'idle_why': dh_cluster_idle()}
    if script: o['script'] = DH_PS.strip()
    return o


def dh_warnings(rows=None):
    """[{pc, level, drive, text}] every amber / red drive, red first"""
    if rows is None:
        with DH['lock']: rows = list(json.loads(json.dumps(DH['pcs'])).values())
    out = []
    for p in rows:
        for d in p.get('disks') or []:
            if d.get('level') in ('warn', 'bad'):
                out.append({'pc': p.get('name'), 'level': d['level'], 'drive': '%s%s' % (d.get('model') or 'drive', ' (%d GB)' % d['size_gb'] if d.get('size_gb') else ''),
                            'text': (d.get('why') or [''])[0]})
    return sorted(out, key=lambda w: (w['level'] != 'bad', w['pc'] or ''))


def dh_text(s=None):
    s = s or dh_state()
    c = s['counts']
    lines = ['%d drives on %d PCs: %d fine, %d to watch, %d to act on now%s.%s' % (s['drives'], len(s['pcs']), c['ok'], c['warn'], c['bad'],
             ', %d with no details' % c['unknown'] if c['unknown'] else '', ' A check is running (%s).' % s['step'] if s['running'] else '')]
    for p in s['pcs']:
        when = time.strftime('%Y-%m-%d %H:%M', time.localtime(p['checked'])) if p.get('checked') else 'never'
        head = '%s: last checked %s' % (p['name'], when)
        if p.get('state') not in ('ok', 'never'): head += ' (last try: %s)' % (p.get('note') or p.get('state'))
        if p.get('now'): head += ' [now: %s]' % p['now']
        if p.get('checked') and not p.get('smartctl'): head += ' [no smartctl: basic health only]'
        lines.append(head)
        for d in p.get('disks') or []:
            bits = [x for x in ('%d C' % d['temp'] if d.get('temp') else '', 'worn %d%%' % d['wear'] if d.get('wear') is not None else '',
                                '%d h on' % d['hours'] if d.get('hours') else '') if x]
            lines.append('  - [%s] %s %s%s%s' % ({'ok': 'fine', 'warn': 'WATCH', 'bad': 'ACT NOW', 'unknown': 'no details'}.get(d.get('level'), '?'), d.get('model'),
                         '%s GB' % d['size_gb'] if d.get('size_gb') else '', (' (' + ', '.join(bits) + ')') if bits else '',
                         (': ' + ' '.join(d.get('why') or [])) if d.get('why') else ''))
    return '\n'.join(lines)


def dh_history(disk='', pc=''):
    q, pcq = str(disk or '').strip().lower(), str(pc or '').strip().upper()
    out = []
    with DH['lock']:
        for k, rec in DH['disks'].items():
            if pcq and str(rec.get('pc') or '').upper() != pcq: continue
            if q and q not in k.lower() and q not in str(rec.get('model') or '').lower() and q not in str(rec.get('serial') or '').lower(): continue
            out.append({'key': k, 'pc': rec.get('pc'), 'model': rec.get('model'), 'serial': rec.get('serial'), 'points': list(rec.get('points') or [])})
    return out


def dh_settings(b):
    s = b.get('settings') if isinstance(b.get('settings'), dict) else {}
    for k, dv in DH_DEFAULTS.items():
        if k not in s: continue
        if isinstance(dv, bool): CFG[k] = bool(s[k]); continue
        try: v = int(float(s[k]))
        except (TypeError, ValueError): raise RuntimeError('%s must be a number' % k)
        lim = (0, 23) if k in ('dh_from', 'dh_to') else (1, 100) if k.startswith('dh_wear') else (30, 100)
        CFG[k] = max(lim[0], min(lim[1], v))
    save_json(CFG_FILE, CFG)
    return {k: dh_cfg(k) for k in DH_DEFAULTS}


def _dh_get(h, q):
    return dh_state((q.get('script') or [''])[0] == '1')


def _dh_post(h, b):
    _f_bind(h, b, True)
    if not is_owner(): return {'_status': 403, 'error': 'only the owner can do this'}
    a = str(b.get('action') or '')
    try:
        if a == 'check':
            r = dh_check(str(b.get('pc') or ''), 'page')
            return {'ok': True, 'run': {k: v for k, v in r.items() if k != 'stop'}, 'text': r.get('text')}
        if a == 'settings': return {'ok': True, 'settings': dh_settings(b)}
    except Exception as e: return {'error': str(e)[:300]}
    return {'error': 'unknown action'}


def _dh_runner(req):
    a = str(req.get('action') or 'state')
    try:
        if a == 'state': return {'ok': True, 'text': dh_text(), 'warnings': dh_warnings(), 'no_smartctl': dh_state()['no_smartctl']}
        if a == 'check':
            r = dh_check(str(req.get('pc') or ''), str(req.get('by') or 'runner')[:20], wait=300 if req.get('wait') else 0)
            out = {'ok': True, 'id': r['id'], 'state': r['state'], 'text': r.get('text')}
            if r['state'] != 'running': out['report'] = dh_text()
            return out
        if a == 'history': return {'ok': True, 'disks': dh_history(req.get('disk'), req.get('pc'))}
        return {'ok': False, 'error': 'unknown drivehealth action: %s (state, check, history)' % a}
    except Exception as e: return {'ok': False, 'error': str(e)[:300]}


ext_route('GET', '/api/x/drivehealth', _dh_get)
ext_route('POST', '/api/x/drivehealth', _dh_post)
ext_route('GET', '/x/drivehealth.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_drivehealth.js')))
ext_page_script('/x/drivehealth.js')
ext_runner_tool('drivehealth', _dh_runner)
RUNNER_READ_ONLY['drivehealth'] = lambda r: str(r.get('action') or 'state') in ('state', 'history')


# ---------------------------------------------------------------- the workloads list
def _dh_wl_ok():
    if os.name != 'nt' and not dh_pcs()[1:]: return False, 'needs Windows PowerShell (on the hub or on a Neuron)'
    miss = dh_state()['no_smartctl']
    return True, ('smartctl missing on %s (basic health only there)' % ', '.join(miss)) if miss else ''


def _dh_wl_start(goal, by):
    r = dh_check(by=by or 'workload')
    return {'id': r['id'], 'text': r.get('text') or ''}


def _dh_wl_status(job_id):
    with DH['lock']: r = dict(DH['runs'].get(str(job_id)) or {})
    if not r: return {'state': 'failed', 'text': 'no check called %s (checks are kept until Local-Brain restarts)' % job_id, 'files': []}
    return {'state': r['state'], 'text': r.get('text') or '', 'files': [DH_FILE], 'pcs': r.get('pcs')}


workload_add({'id': 'drive-health', 'name': 'Drive Health Watcher', 'kind': 'drives',
              'what': 'Reads every drive\'s health (SMART) on every PC each night and warns early, in plain words, before a drive dies.',
              'ok': _dh_wl_ok, 'start': _dh_wl_start, 'status': _dh_wl_status})


# ---------------------------------------------------------------- the wall board (status panel): a warning line on the PC's tile
_dh_phone_xstatus_before = phone_xstatus
def phone_xstatus():
    d = _dh_phone_xstatus_before()
    try:
        ws = dh_warnings()
        if ws:
            for p in d.get('pcs') or []:
                mine = [w for w in ws if str(w['pc']).upper() == str(p.get('name') or '').upper()]
                if not mine: continue
                line = 'Drive %s: %s' % ('ACT NOW' if mine[0]['level'] == 'bad' else 'warning', mine[0]['drive'])
                if len(mine) > 1: line += ' (+%d more)' % (len(mine) - 1)
                # the board draws 'paused' as its bold amber line on the PC tile; this copy is the board's own (Status keeps its value)
                p['paused'] = ' · '.join(x for x in (p.get('paused') or '', line) if x)
                p['drive_warn'] = mine[:4]
    except Exception as e: plog('drive health on the board: %s' % e)
    return d


_dh_phone_extras_before = phone_extras
def phone_extras():
    o = _dh_phone_extras_before()
    try: o['drive_health'] = {'warnings': dh_warnings()[:8], 'last': dh_state()['last']}
    except Exception: pass
    return o

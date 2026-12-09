# Neuron - a Local-Brain node. One base app for every PC; what a PC can do comes from its profile.
#
#   Local-Brain (the hub, on the Dell) <- heartbeat every few seconds <- Neuron (this program, on any PC)
#   Local-Brain -> work (chat requests) -> this PC's engine (LM Studio, llama.cpp ...) on the port the profile names
#
# Neuron opens NO port on the network. Its own window is http://127.0.0.1:8195 (this PC only).
# Standard library only, so it runs on the small "embeddable" Python that Neuron.bat carries for Arm64 and x64.
# Files: neuron.ini (made on first run), profiles\<name>\profile.json (+ optional plugin.py), logs\neuron.log.
# See NEURON-SPEC.md for the whole design and GUIDE.md (Local-Brain) for how to write a profile.

import os, sys, json, time, uuid, socket, threading, subprocess, platform, configparser, importlib.util, traceback, re, hashlib, zipfile, io, shutil, gzip
import urllib.request, urllib.error, urllib.parse, base64, hmac
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

VERSION = '2.16.0'          # 2.16.0 (Dec 8): the heartbeat says EVERYTHING that runs on this PC ('work'): scripts a Claude chat or a scheduled task started, registered jobs (activity.py, next to this file; Activity\*.json), each with who started it and since when, helpers folded into their job; always-on programs and wait loops on their own lines ('work_services', 'work_also'); the Cluster tab shows them (neuron.ini: activity_scan = no switches the scan off, activity_ignore = more always-on patterns, ';' between them). 2.15.0 (Nov 30): house runner - neuron.ini house_runner = yes: this PC watches the hub (alarm + Windows notice when Local-Brain / the Dell is down and the router still answers, quiet hours, outages sent when it is back, pings the Neurons and checks the cluster share for the hub); Local-Brain then gives it no other jobs. 2.14.0 (Nov 27): the heartbeat reports power - 'ac' (on AC / on battery, from Windows) and this PC's own watts (rest of the PC + CPU + cards; CPU from LibreHardwareMonitor when it has a package reading, else guessed from the CPU's name and load; neuron.ini idle_watts / cpu_watts override); audit A45 part 2 - the pairing code shows on this window, and a Neuron that once pinned a key never pairs again when hub_pub.json becomes unreadable or goes missing (logs\hub-pinned.json remembers it). 2.13.1 (Nov 27): audit A40/A41 - Cortex (Z440) runs as the normal user; its drive readings come from the admin helper (cortex-drives.ps1); the heartbeat says 'elevated'. 2.13.0 (Nov 27): the heartbeat says WHY it paused and which watched apps run (Unity build / editor, Blender background job, ffmpeg encode, games) for Local-Brain's Status view; the Cluster tab shows that view. 2.12.0 (Nov 26): Handoffs - this PC's C:\Claude Handoffs\<PC>\HANDOFF.md, sent to Local-Brain, a Handoffs tab, hub action handoff_save. 2.11.2 (Nov 26): keep_chat - a picture leaves LM Studio loaded when chat is pinned to another card. 2.11.1: new node id when neuron.ini was copied from another PC (audit A43); never re-pair over an unreadable hub_pub.json (A45)
HERE = os.path.dirname(os.path.abspath(__file__))
J = os.path.join
WIN = os.name == 'nt'
NOWIN = 0x08000000 if WIN else 0               # CREATE_NO_WINDOW: commands never flash a console
INI_FILE = J(HERE, 'neuron.ini')
PROFILE_DIR = J(HERE, 'profiles')
LOG_DIR = J(HERE, 'logs')
HUB_PORT = 8191                                 # Local-Brain's node door
HUB_NAMES = []                                  # E4: filled from hub.json (written by the hub into every update, and by pairing); neuron.ini "hub" wins
def _hub_json():
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'hub.json'), encoding='utf-8') as f: j = json.load(f)
        # 2.11 (Nov 25): up to 6 - the hub's name, then its Tailscale address and MagicDNS name (a PC off-site finds it that way)
        return [str(x).lower() for x in (j.get('names') or []) if isinstance(x, str)][:6]
    except (OSError, ValueError): return []
HUB_NAMES[:] = _hub_json()
os.makedirs(LOG_DIR, exist_ok=True)
LOCK = threading.RLock()
LOGLINES = []

def log_rotate(path, max_mb=5):
    """2.10.4 (audit A46): a log over max_mb becomes <name>.old, so logs stop filling C: on PCs that run all the time"""
    try:
        if os.path.getsize(path) > max_mb * 1048576: os.replace(path, path + '.old')
    except OSError: pass
_LOG_N = [0]
def log(msg):
    _LOG_N[0] += 1
    if _LOG_N[0] % 300 == 1: log_rotate(J(LOG_DIR, 'neuron.log'))
    line = '%s  %s' % (time.strftime('%m-%d %H:%M:%S'), msg)
    with LOCK:
        LOGLINES.append(line); del LOGLINES[:-200]
    try:
        with open(J(LOG_DIR, 'neuron.log'), 'a', encoding='utf-8') as f: f.write(line + '\n')
    except OSError: pass
    try: print(line, flush=True)
    except Exception: pass

# ----------------------------------------------------------------------------- settings (neuron.ini)
def load_ini():
    c = configparser.ConfigParser()
    c.read(INI_FILE, encoding='utf-8-sig')     # 2.13.1: a neuron.ini saved by PowerShell / Notepad with a BOM no longer stops Neuron
    if not c.has_section('neuron'): c.add_section('neuron')
    s = c['neuron']; changed = False
    defaults = {'id': str(uuid.uuid4()), 'name': (platform.node() or 'NODE').upper(), 'hub': '', 'profile': '', 'ui_port': '8195'}
    for k, v in defaults.items():
        if not s.get(k, '').strip() and k not in ('hub', 'profile'): s[k] = v; changed = True
        elif k not in s: s[k] = v; changed = True
    if _id_rehost(s): changed = True
    if changed: save_ini(c)
    return c
# audit A43 (Nov 26): the node id is bound to the PC it was made on (id_host). A neuron.ini copied to another PC (a copied
# Neuron folder, like Robot Brain from the Dell's package) used to keep the old id, so two PCs heartbeat as one node and
# signed commands for one were valid on the other. Now a different PC name gets a NEW id (the hub shows it as a new Neuron to
# accept); a name that was just the old PC's name is changed to this PC's. An ini from before 2.11.1 is bound to this PC as is.
def _id_rehost(s):
    host = (platform.node() or '').strip().lower()
    if not host: return False
    was = s.get('id_host', '').strip().lower()
    if not was: s['id_host'] = host; return True
    if was == host: return False
    old = s.get('id', '')
    s['id'] = str(uuid.uuid4()); s['id_host'] = host
    if s.get('name', '').strip().lower() == was: s['name'] = host.upper()
    try: print('neuron.ini came from %s: new node id for %s (was %s...)' % (was, host, old[:8]))
    except Exception: pass
    _REHOSTED.append((was, host, old))
    return True
_REHOSTED = []
def save_ini(c):
    tmp = INI_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write('; Neuron settings. id = this node (keep it), name = shown in Local-Brain, hub = Local-Brain address (blank = find it),\n'
                '; profile = folder in profiles\\ (blank = pick by this PC name, else none), ui_port = this window (this PC only)\n')
        c.write(f)
    os.replace(tmp, INI_FILE)
    _INI_MT[0] = _ini_mtime()
def _ini_mtime():
    try: return os.path.getmtime(INI_FILE)
    except OSError: return None
_INI_MT = [None]
INI = load_ini(); _INI_MT[0] = _ini_mtime()
def _ini_fresh():
    # 2.3: a neuron.ini edited by hand while Neuron runs is read again (no restart needed), and never overwritten
    mt = _ini_mtime()
    if mt != _INI_MT[0]:
        try:
            c = load_ini(); INI.clear(); INI.read_dict({s: dict(c[s]) for s in c.sections()})
        except Exception: pass
        _INI_MT[0] = _ini_mtime()
def ini(k, d=''):
    _ini_fresh(); return INI['neuron'].get(k, d).strip()
def ini_set(k, v):
    with LOCK:
        _ini_fresh(); INI['neuron'][k] = str(v); save_ini(INI)

# ----------------------------------------------------------------------------- hardware (no extra packages)
HW = {'cpu_temp': None, 'temp_src': '', 'cpu': None, 'ram_used': None, 'ram_total': None, 'battery': None, 'on_battery': False, 'ac': None, 'cpu_w_lhm': None, 'gpus': [],
      'net_down': None, 'net_up': None, 'disks': [], 'uptime_h': None, 'cpu_name': '', 'threads': os.cpu_count()}
HIST = []          # last 150 samples (5 minutes at 2 s) for the graphs: {'c': cpu, 'r': ram %, 'g': [[util, mem%] per gpu]}
if WIN:
    import ctypes
    from ctypes import wintypes
    class _FT(ctypes.Structure): _fields_ = [('lo', wintypes.DWORD), ('hi', wintypes.DWORD)]
    class _MEM(ctypes.Structure):
        _fields_ = [('dwLength', wintypes.DWORD), ('dwMemoryLoad', wintypes.DWORD), ('ullTotalPhys', ctypes.c_ulonglong), ('ullAvailPhys', ctypes.c_ulonglong),
                    ('ullTotalPageFile', ctypes.c_ulonglong), ('ullAvailPageFile', ctypes.c_ulonglong), ('ullTotalVirtual', ctypes.c_ulonglong),
                    ('ullAvailVirtual', ctypes.c_ulonglong), ('ullAvailExtendedVirtual', ctypes.c_ulonglong)]
    class _PWR(ctypes.Structure):
        _fields_ = [('ACLineStatus', ctypes.c_ubyte), ('BatteryFlag', ctypes.c_ubyte), ('BatteryLifePercent', ctypes.c_ubyte),
                    ('SystemStatusFlag', ctypes.c_ubyte), ('BatteryLifeTime', wintypes.DWORD), ('BatteryFullLifeTime', wintypes.DWORD)]
_last_cpu = None
def read_cpu():
    global _last_cpu
    if not WIN: return None
    i, k, u = _FT(), _FT(), _FT()
    if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i), ctypes.byref(k), ctypes.byref(u)): return None
    v = [(x.hi << 32) | x.lo for x in (i, k, u)]
    prev, _last_cpu = _last_cpu, v
    if not prev: return None
    idle, kern, user = (a - b for a, b in zip(v, prev)); tot = kern + user        # kernel time includes idle
    return round(max(0.0, min(100.0, 100.0 * (tot - idle) / tot)), 1) if tot else None
def read_mem():
    if not WIN: return None, None
    m = _MEM(); m.dwLength = ctypes.sizeof(_MEM)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)): return None, None
    g = 1024 ** 3
    return round((m.ullTotalPhys - m.ullAvailPhys) / g, 1), round(m.ullTotalPhys / g, 1)
_PAGEF = {'at': 0.0, 'gb': None}
def pagefile_gb():
    """E4: the page file's size in GB (Windows), read every 10 minutes"""
    if not WIN: return None
    if time.time() - _PAGEF['at'] < 600: return _PAGEF['gb']
    _PAGEF['at'] = time.time()
    try:
        r = subprocess.run(['powershell', '-NoProfile', '-Command', '(Get-CimInstance Win32_PageFileUsage | Measure-Object AllocatedBaseSize -Sum).Sum'],
                           capture_output=True, text=True, timeout=20, creationflags=0x08000000)
        _PAGEF['gb'] = round(int((r.stdout or '0').strip() or 0) / 1024, 1)
    except Exception: pass
    return _PAGEF['gb']
def read_power():
    """(battery %, on battery, ac). ac: True = on mains power, False = on battery, None = Windows doesn't know.
    2.14: ac is the reading a "power cut" rule on the hub can use (a canary laptop that drops to battery)."""
    if not WIN: return None, False, None
    p = _PWR()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(p)): return None, False, None
    ac = True if p.ACLineStatus == 1 else False if p.ACLineStatus == 0 else None
    if p.BatteryFlag == 128 or p.BatteryLifePercent == 255: return None, False, (True if ac is None else ac)   # no battery (a desktop): it runs on mains
    return int(p.BatteryLifePercent), p.ACLineStatus == 0, ac
def read_gpus():
    """NVIDIA cards through nvidia-smi when it is there; none otherwise (Snapdragon, AMD, Intel: not shown in v1)"""
    exe = None
    for c in ('nvidia-smi', r'C:\Windows\System32\nvidia-smi.exe'):
        try:
            r = subprocess.run([c, '--query-gpu=name,temperature.gpu,utilization.gpu,memory.used,memory.total,power.draw,power.limit,fan.speed,clocks.sm',
                                '--format=csv,noheader,nounits'], capture_output=True, text=True, timeout=8, creationflags=NOWIN)
            if r.returncode == 0: exe = r.stdout; break
        except (OSError, subprocess.SubprocessError): continue
    if not exe: return []
    out = []
    for line in exe.strip().splitlines():
        p = [x.strip() for x in line.split(',')]
        if len(p) < 6: continue
        num = lambda x: None if not re.match(r'^[\d.]+$', x) else float(x)
        x = lambda i: num(p[i]) if len(p) > i else None              # laptop GPUs answer [N/A] for some of these
        out.append({'name': p[0].replace('NVIDIA ', ''), 'temp': num(p[1]), 'util': num(p[2]), 'mem': num(p[3]), 'mem_total': num(p[4]), 'watts': num(p[5]),
                    'limit': x(6), 'fan': x(7), 'clock': x(8)})
    return out
# v2.6: sensors on any PC. NVIDIA cards still come from nvidia-smi. Other cards (Radeon, Intel, Snapdragon Adreno) come
# from Windows' own GPU counters (the same numbers Task Manager shows). Temperatures: LibreHardwareMonitor's web server
# (port 8085) when it runs here, with real CPU package and GPU temperatures; otherwise the ACPI thermal zones
# (one rough board/CPU-area reading, marked "approx").
def _typeperf(counters):
    try:
        r = subprocess.run(['typeperf'] + counters + ['-sc', '1'], capture_output=True, text=True, timeout=12, creationflags=NOWIN)
    except (OSError, subprocess.SubprocessError): return []
    rows = [l for l in r.stdout.splitlines() if l.startswith('"')]
    if len(rows) < 2: return []
    import csv as _csv
    head, vals = next(_csv.reader([rows[0]])), next(_csv.reader([rows[1]]))
    out = []
    for h, v in zip(head[1:], vals[1:]):
        try: out.append((h, float(v)))
        except ValueError: continue
    return out
_GPU_NAMES = {'t': 0, 'names': []}
def _gpu_names():
    if time.time() - _GPU_NAMES['t'] > 600:
        try:
            r = subprocess.run(['powershell.exe', '-NoProfile', '-Command', "(Get-CimInstance Win32_VideoController | Where-Object { $_.Name -notmatch 'Basic|Remote|Virtual|Parsec|Meta' }).Name"],
                               capture_output=True, text=True, timeout=20, creationflags=NOWIN)
            _GPU_NAMES['names'] = [l.strip() for l in r.stdout.splitlines() if l.strip()]
        except (OSError, subprocess.SubprocessError): pass
        _GPU_NAMES['t'] = time.time()
    return _GPU_NAMES['names']
SENS = {'gpu_every': 3, 'acpi_off_until': 0.0}
def read_gpus_any():
    """busy % (highest engine type: 3D, compute or video) and memory per graphics adapter, from Windows' GPU counters"""
    if not WIN: return []
    rows = _typeperf([r'\GPU Engine(*)\Utilization Percentage', r'\GPU Adapter Memory(*)\Dedicated Usage', r'\GPU Adapter Memory(*)\Shared Usage'])
    eng, ded, shr = {}, {}, {}
    for h, v in rows:
        m = re.search(r'luid_(0x[0-9a-f]+_0x[0-9a-f]+)', h, re.I)
        if not m: continue
        luid = m.group(1).lower()
        if 'GPU Engine' in h:
            t = re.search(r'engtype_(\w+)', h); t = t.group(1) if t else 'x'
            eng.setdefault(luid, {}); eng[luid][t] = eng[luid].get(t, 0.0) + v
        elif 'Dedicated' in h: ded[luid] = ded.get(luid, 0.0) + v
        elif 'Shared' in h: shr[luid] = shr.get(luid, 0.0) + v
    luids = [l for l in set(eng) | set(ded) if ded.get(l, 0) > 0 or shr.get(l, 0) > 0 or eng.get(l)]
    luids.sort(key=lambda l: -(ded.get(l, 0) + shr.get(l, 0)))      # the adapter with the most memory in use first
    names = [n for n in _gpu_names() if 'nvidia' not in n.lower()]
    out = []
    for i, l in enumerate(luids[:2]):
        e = eng.get(l, {})
        busy = max([e.get(k, 0.0) for k in ('3D', 'Compute_0', 'Compute_1', 'Compute', 'VideoDecode', 'VideoEncode', 'Copy')] + [0.0])
        if i and busy < 1 and ded.get(l, 0) + shr.get(l, 0) < 8 * 2**20: continue   # an idle extra adapter with nothing in it (DisplayLink, a basic display)
        mem = (ded.get(l, 0.0) or shr.get(l, 0.0)) / 2**20
        out.append({'name': (names[i] if i < len(names) else 'GPU %d' % (i + 1))[:40], 'util': round(min(100.0, busy), 1), 'mem': round(mem), 'mem_total': None,
                    'temp': None, 'watts': None, 'limit': None, 'fan': None, 'src': 'counters'})
    return out
def read_lhm():
    """LibreHardwareMonitor's web server (Options > Remote Web Server). Returns {'cpu_temp', 'gpus': [{name, temp, util}]} or None"""
    try:
        with urllib.request.urlopen('http://127.0.0.1:8085/data.json', timeout=2) as r: tree = json.loads(r.read().decode('utf-8', 'replace'))
    except Exception: return None
    cpu_t, cpu_p, gpus = [], [], {}
    def num(s):
        m = re.match(r'\s*(-?[\d.,]+)', str(s or '')); return float(m.group(1).replace(',', '.')) if m else None
    def walk(n, hw=None):
        sid = str(n.get('SensorId') or ''); txt = str(n.get('Text') or '')
        if not sid and n.get('ImageURL', '').endswith(('cpu.png', 'nvidia.png', 'ati.png', 'amd.png', 'intel.png')): hw = txt
        if sid:
            v = num(n.get('Value'))
            if v is not None:
                if re.match(r'^/(amdcpu|intelcpu|cpu)/', sid) and '/temperature/' in sid:
                    rank = 0 if re.search(r'package|tctl', txt, re.I) else 1 if re.search(r'core max', txt, re.I) else 2 if re.search(r'tdie|ccd|core', txt, re.I) else 3
                    cpu_t.append((rank, v))
                if re.match(r'^/(amdcpu|intelcpu|cpu)/', sid) and '/power/' in sid and re.search(r'package', txt, re.I) and 0 < v < 1000:
                    cpu_p.append(v)                         # 2.14: "CPU Package" / "Package" watts (all sockets added up)
                m = re.match(r'^/(gpu-\w+|nvidiagpu|atigpu|intelgpu)/(\d+)/', sid)
                if m:
                    g = gpus.setdefault(m.group(0), {'name': hw or 'GPU', 'temp': None, 'util': None})
                    if '/temperature/' in sid and (g['temp'] is None or re.search(r'core|edge|gpu$', txt, re.I)): g['temp'] = v
                    if '/load/0' in sid or ('/load/' in sid and re.search(r'^gpu core$|^d3d 3d$', txt, re.I) and g['util'] is None): g['util'] = v
        for c in n.get('Children') or []: walk(c, hw)
    walk(tree)
    best = max(v for r, v in cpu_t if r == min(x[0] for x in cpu_t)) if cpu_t else None   # the best kind of reading, hottest of that kind
    if best is not None and not (5 < best < 125): best = None
    return {'cpu_temp': best, 'gpus': list(gpus.values()), 'cpu_w': round(sum(cpu_p), 1) if cpu_p else None}
def read_acpi_temp():
    """the ACPI thermal zones: often one fixed or slow value, so it is marked approx"""
    rows = _typeperf([r'\Thermal Zone Information(*)\High Precision Temperature'])
    vals = [v / 10.0 - 273.15 for h, v in rows if v > 2000]
    if not vals: vals = [v - 273.15 for h, v in _typeperf([r'\Thermal Zone Information(*)\Temperature']) if v > 200]
    vals = [v for v in vals if 5 < v < 125]
    return round(max(vals), 1) if vals else None
_net_prev = [None]
def read_net():
    """whole-PC network traffic in bytes per second (down, up), from Windows' own counters (same way as Local-Brain)"""
    if not WIN: return None, None
    cur = None
    try: txt = subprocess.run(['netstat', '-e'], capture_output=True, text=True, timeout=8, creationflags=NOWIN).stdout
    except (OSError, subprocess.SubprocessError): txt = ''
    for line in txt.splitlines():
        f = line.split()
        if len(f) >= 3 and f[-1].isdigit() and f[-2].isdigit(): cur = (int(f[-2]), int(f[-1]), time.time()); break
    prev, _net_prev[0] = _net_prev[0], cur
    if not cur or not prev or cur[2] <= prev[2]: return None, None
    d, u, dt = cur[0] - prev[0], cur[1] - prev[1], cur[2] - prev[2]
    if d < 0 or u < 0: return None, None
    return round(d / dt), round(u / dt)
def read_disks():
    """free space on every fixed drive (C:, D: ...) - the MSI once filled C: with models"""
    out = []
    if not WIN: return out
    import shutil, string
    for L in string.ascii_uppercase[2:]:
        root = L + ':\\'
        try:
            if ctypes.windll.kernel32.GetDriveTypeW(root) != 3: continue        # 3 = fixed disk (no sticks, no network drives)
            u = shutil.disk_usage(root); out.append({'d': L + ':', 'free': round(u.free / 2**30, 1), 'total': round(u.total / 2**30, 1)})
        except OSError: continue
    return out
# 2.14 (Nov 27): this PC reports its own watts in the heartbeat (the owner's call: no wall meter). Whole PC =
# the rest of the PC (board, RAM, drives, fans, a laptop's screen) + the CPU + what the cards report themselves.
# CPU: LibreHardwareMonitor's package reading when it has one, else a guess from the CPU's name x its load.
# neuron.ini idle_watts = <rest of the PC at idle>, cpu_watts = <CPU at full load> override the guess.
CPU_CLASSES = [      # (pattern on the CPU name, rest-of-PC W, CPU W at full load, what it is)
    (r'snapdragon|qualcomm|\barm\b', 5, 20, 'ARM laptop'),
    (r'xeon', 55, 140, 'workstation Xeon'),
    (r'\d{4,5}[uy]\b|celeron|pentium|atom|\bn\d{3}\b', 8, 18, 'low-power laptop CPU'),
    (r'\d{4,5}h[a-z]?\b', 10, 50, 'gaming laptop CPU'),
    (r'\d{4,5}x3d\b|\d{4,5}x\b|\d{4,5}k[sf]?\b|threadripper', 35, 110, 'desktop CPU (unlocked)'),
]
def cpu_class(name, laptop):
    """(rest-of-PC W, CPU W at full load, label) for this CPU name; a laptop (has a battery) with an unknown CPU is a 'laptop'"""
    n = str(name or '').lower()
    for pat, base, cpu, label in CPU_CLASSES:
        if re.search(pat, n): return base, cpu, label
    return (10, 35, 'laptop') if laptop else (35, 75, 'desktop CPU')
def _ini_num(k):
    try:
        v = float(ini(k) or 'x'); return v if 0 <= v <= 3000 else None
    except ValueError: return None
def power_now(hw, idle_w=None, cpu_full_w=None):
    """this PC's draw right now, for the heartbeat: {'ac', 'watts', 'cpu_w', 'gpu_w', 'base_w', 'src', 'cpu_src', 'class'}.
    src 'est' = guessed; 'ini' = neuron.ini gave the numbers. cpu_src 'lhm' = the CPU's own package reading."""
    base, full, label = cpu_class(hw.get('cpu_name'), hw.get('battery') is not None)
    src = 'est'
    if idle_w is not None: base = idle_w; src = 'ini'
    if cpu_full_w is not None: full = cpu_full_w; src = 'ini'
    try: load = max(0.0, min(100.0, float(hw.get('cpu') or 0))) / 100.0
    except (TypeError, ValueError): load = 0.0
    lhm = hw.get('cpu_w_lhm')
    if isinstance(lhm, (int, float)) and 0 < lhm < 1000: cpu_w, cpu_src = float(lhm), 'lhm'
    else: cpu_w, cpu_src = full * (0.1 + 0.9 * load), src          # a CPU at idle still draws about a tenth
    gpu_w = 0.0
    for g in hw.get('gpus') or []:
        try: gpu_w += max(0.0, float(g.get('watts') or 0))
        except (TypeError, ValueError): pass
    return {'ac': hw.get('ac'), 'watts': round(base + cpu_w + gpu_w, 1), 'cpu_w': round(cpu_w, 1), 'gpu_w': round(gpu_w, 1),
            'base_w': round(base, 1), 'src': src, 'cpu_src': cpu_src, 'class': label}
def read_cpu_name():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'HARDWARE\DESCRIPTION\System\CentralProcessor\0') as k:
            return re.sub(r'\s+', ' ', str(winreg.QueryValueEx(k, 'ProcessorNameString')[0])).strip()[:48]
    except Exception: return platform.processor()[:48]
def read_uptime_h():
    try: return round(ctypes.windll.kernel32.GetTickCount64() / 3.6e6, 1) if WIN else None
    except Exception: return None

def hw_loop():
    n = 0; want_gpus = True
    HW['cpu_name'] = read_cpu_name()
    while True:
        try:
            cpu = read_cpu(); used, total = read_mem(); bat, onbat, ac = read_power(); nd, nu = read_net()
            disks = read_disks() if n % 15 == 0 else HW['disks']
            gpus = HW['gpus']; ctemp, tsrc = HW['cpu_temp'], HW['temp_src']
            if n % 3 == 0:
                if want_gpus:
                    gpus = read_gpus()
                    if n == 0 and not gpus: want_gpus = False       # no NVIDIA card: stop asking, use Windows' counters
                if not want_gpus and n % SENS['gpu_every'] == 0:
                    t0 = time.time()
                    try: gpus = read_gpus_any()                     # v2.6: Radeon, Intel, Snapdragon
                    except Exception as e: gpus = []; log('gpu counters: %s' % e) if n % 300 == 0 else None
                    took = time.time() - t0                         # v2.6.2: a slow read (a busy laptop) is done less often
                    if took > 4 and SENS['gpu_every'] < 15: SENS['gpu_every'] = 15; log('GPU counters took %.1f s: reading them every 30 s' % took)
            if n % 5 == 0:
                lhm = read_lhm(); HW['_lhm_gpus'] = (lhm or {}).get('gpus') or []; HW['cpu_w_lhm'] = (lhm or {}).get('cpu_w')
                if lhm and lhm['cpu_temp'] is not None: ctemp, tsrc = lhm['cpu_temp'], 'lhm'
                elif (n % 30 == 0 or tsrc == 'lhm') and time.time() > SENS['acpi_off_until']:   # no LHM, or LHM without a CPU sensor (Snapdragon)
                    t0 = time.time(); ctemp, tsrc = read_acpi_temp(), 'approx'; took = time.time() - t0
                    if took > 3:                                    # v2.6.2: some laptops stall while ACPI is read: back off
                        SENS['acpi_off_until'] = time.time() + 1800; log('thermal zones took %.1f s: not reading them for 30 min' % took)
            lg = HW.get('_lhm_gpus') or []
            for g in gpus:                                          # cards nvidia-smi or the counters gave no temperature for
                if g.get('temp') is None and lg:
                    m = next((x for x in lg if x.get('temp') is not None and (len(lg) == 1 or
                              any(w in x['name'].lower() for w in g['name'].lower().split() if len(w) > 3))), None)
                    if m: g['temp'] = m['temp']
            with LOCK:
                HW.update(cpu_temp=ctemp, temp_src=tsrc if ctemp is not None else '', cpu=cpu, ram_used=used, ram_total=total, battery=bat, on_battery=onbat, ac=ac, gpus=gpus, net_down=nd, net_up=nu, disks=disks, uptime_h=read_uptime_h())
                HIST.append({'c': cpu, 'r': round(used / total * 100, 1) if used and total else None,
                             'g': [[g.get('util'), round(g['mem'] / g['mem_total'] * 100, 1) if g.get('mem') is not None and g.get('mem_total') else None] for g in gpus],     # 2.9.2: 0 MB is 0 %, not "no data"
                             'n': [nd, nu]})
                del HIST[:-150]
        except Exception as e:
            log('hardware read failed: %s' % e)
        n += 1; time.sleep(2)

# ----------------------------------------------------------------------------- profile and plug-in
PROFILE = {'name': '', 'data': {}, 'plugin': None, 'error': ''}
ROLES = []         # live state per role: dict(role, engine, port, path, state, models, ctx, served, last_used, tps)
PLUGIN_ACTIONS = {}

def profiles_list():
    out = []
    if os.path.isdir(PROFILE_DIR):
        for d in sorted(os.listdir(PROFILE_DIR)):
            if d.startswith(('_', '.')): continue          # _example and the like are templates, not profiles
            f = J(PROFILE_DIR, d, 'profile.json')
            if os.path.isfile(f):
                try:
                    with open(f, encoding='utf-8-sig') as fh: p = json.load(fh)
                    out.append({'name': d, 'title': p.get('title') or d, 'match_hostname': p.get('match_hostname') or ''})
                except (OSError, ValueError) as e: out.append({'name': d, 'title': d + ' (broken: %s)' % e, 'match_hostname': ''})
    return out
def pick_profile():
    want = ini('profile')
    names = profiles_list()
    if want and any(p['name'] == want for p in names): return want
    host = (platform.node() or '').lower()
    for p in names:
        if p['match_hostname'] and p['match_hostname'].lower() == host: return p['name']
    return ''

class NeuronAPI:
    """what a plug-in gets: neuron.log(), neuron.profile, neuron.run(cmd_list), neuron.name"""
    def __init__(self): self.name = ini('name')
    def log(self, msg): log('[plug-in] %s' % msg)
    @property
    def profile(self): return PROFILE['data']
    def run(self, cmd, timeout=120): return run_cmd(cmd, timeout)

def load_profile(name):
    PROFILE.update(name=name, data={}, plugin=None, error='')
    PLUGIN_ACTIONS.clear()
    with LOCK: ROLES[:] = []
    if not name:
        log('no profile: this node reports status only'); return
    d = J(PROFILE_DIR, name)
    try:
        with open(J(d, 'profile.json'), encoding='utf-8-sig') as f: data = json.load(f)
    except (OSError, ValueError) as e:
        PROFILE['error'] = 'profile.json could not be read: %s' % e; log(PROFILE['error']); return
    PROFILE['data'] = data
    with LOCK:
        for r in data.get('roles') or []:
            ROLES.append({'role': r.get('role', '?'), 'engine': r.get('engine', ''), 'port': int(r.get('port') or 0), 'path': r.get('path') or '/v1',
                          'state': 'starting', 'models': [], 'ctx': r.get('ctx'), 'served': 0, 'last_used': '', 'tps': None, 'live': False, 'cfg': r, 'note': ''})
    pf = J(d, 'plugin.py')
    if os.path.isfile(pf):
        try:
            spec = importlib.util.spec_from_file_location('neuron_plugin_' + re.sub(r'\W', '_', name), pf)
            mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
            if hasattr(mod, 'setup'): mod.setup(NeuronAPI())
            PROFILE['plugin'] = mod
            for k, fn in (getattr(mod, 'ACTIONS', {}) or {}).items():
                if callable(fn): PLUGIN_ACTIONS[str(k)] = fn
            log('plug-in loaded: %s (%d actions)' % (pf, len(PLUGIN_ACTIONS)))
        except Exception as e:
            PROFILE['plugin'] = None; PLUGIN_ACTIONS.clear()
            log('plug-in skipped, it failed to load: %s' % e)
    log('profile: %s (%s), %d role(s)' % (name, data.get('title', ''), len(ROLES)))

def plugin_call(fn_name, *a):
    mod = PROFILE.get('plugin')
    fn = getattr(mod, fn_name, None) if mod else None
    if not callable(fn): return None
    try: return fn(*a)
    except Exception as e:
        log('plug-in %s() failed: %s' % (fn_name, e)); return None

# ----------------------------------------------------------------------------- plug-in "head" (1.5): app name, pages, plug-in data, strip boxes
# Generic: any profile may use these; Cortex (the Z440) is the first. With none of them, Neuron looks as before.
def app_info():
    a = PROFILE['data'].get('app') if isinstance(PROFILE['data'].get('app'), dict) else {}
    return {'name': str(a.get('name') or 'NEURON')[:20], 'title': str(a.get('title') or 'Neuron')[:40], 'icon': bool(app_icon_path())}
def app_icon_path():
    a = PROFILE['data'].get('app') if isinstance(PROFILE['data'].get('app'), dict) else {}
    ic = os.path.basename(str(a.get('icon') or ''))
    p = J(PROFILE_DIR, PROFILE['name'], ic) if ic and PROFILE['name'] else ''
    return p if p and os.path.isfile(p) else ''
def plugin_pages():
    out = []
    for pg in PROFILE['data'].get('pages') or []:
        if not isinstance(pg, dict): continue
        pid = re.sub(r'[^a-z0-9_-]', '', str(pg.get('id') or '').lower())[:30]
        fn = os.path.basename(str(pg.get('file') or ''))
        if pid and fn and os.path.isfile(J(PROFILE_DIR, PROFILE['name'], fn)): out.append({'id': pid, 'title': str(pg.get('title') or pid)[:30], 'file': fn})
    return out
def plugin_strip():
    boxes = plugin_call('strip')
    if not isinstance(boxes, list): return []
    out = []
    for b in boxes[:4]:
        if not isinstance(b, dict): continue
        ser = []
        for se in (b.get('series') or [])[:2]:
            if isinstance(se, dict) and isinstance(se.get('vals'), list):
                ser.append({'vals': [v if isinstance(v, (int, float)) else None for v in se['vals'][-150:]], 'label': str(se.get('label') or '')[:60]})
        big = b.get('big')
        out.append({'name': str(b.get('name') or '')[:40], 'big': big if isinstance(big, (int, float, str)) or big is None else str(big),
                    'unit': str(b.get('unit') or '')[:6], 'lines': [str(x)[:80] for x in (b.get('lines') or [])[:4]], 'series': ser or None,
                    'cls': b.get('cls') if b.get('cls') in ('warm', 'hot') else ''})
    return out

# ----------------------------------------------------------------------------- commands and actions
def expand(x, extra=None):
    x = os.path.expandvars(str(x))
    for k, v in (extra or {}).items(): x = x.replace('{%s}' % k, str(v))
    return x
def run_cmd(cmd, timeout=120, extra=None):
    """runs one command given as a list (no shell). Returns (ok, last output lines)."""
    if not cmd: return False, 'no command'
    args = [expand(a, extra) for a in cmd]
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, creationflags=NOWIN, cwd=HERE)
        out = ((r.stdout or '') + (r.stderr or '')).strip()
        return r.returncode == 0, out[-600:]
    except FileNotFoundError: return False, 'program not found: %s' % args[0]
    except subprocess.TimeoutExpired: return False, 'took longer than %d s' % timeout
    except OSError as e: return False, str(e)
def first_role(name='chat'):
    with LOCK: return next((r for r in ROLES if r['role'] == name), None)

# ----------------------------------------------------------------------------- signed commands from Local-Brain (1.9)
# Local-Brain signs every "run" command and every update package with its private key. This PC holds only the public
# key (hub_pub.json, next to this file). A command is run only if: the signature checks out, it names THIS node's id,
# it has not expired, and it was not seen before. Scripts run as the user Neuron runs as; while Neuron itself runs as
# admin they are refused, unless neuron.ini says allow_elevated_run = yes. Every script is written to logs\commands.log.
_PUB = {'mt': None, 'key': None}
_SEEN = {}
_SEEN_LOCK = threading.Lock()
SEEN_FILE = J(LOG_DIR, 'seen-commands.json')
def _seen_load():
    """2.10.4 (audit A44): command ids already run are kept on disk, so a captured command can't be replayed after a restart"""
    try:
        with open(SEEN_FILE, encoding='utf-8') as f: d = json.load(f)
        if isinstance(d, dict): _SEEN.update({str(k): float(v) for k, v in d.items() if float(v) > time.time() - 7200})
    except (OSError, ValueError, TypeError): pass
def _seen_save():
    try:
        tmp = SEEN_FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f: json.dump(_SEEN, f)
        os.replace(tmp, SEEN_FILE)
    except OSError: pass
_seen_load()
_DIGEST_SHA256 = bytes.fromhex('3031300d060960864801650304020105000420')
PIN_MARK = J(LOG_DIR, 'hub-pinned.json')         # 2.14 (A45 part 2): "this PC has pinned a hub key" - updates never write into logs\
def pin_mark(n, kid):
    """remember (once) that a key is pinned here, with its code, so a vanished or broken hub_pub.json is never re-paired"""
    if os.path.isfile(PIN_MARK): return
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(PIN_MARK, 'w', encoding='utf-8') as f:
            json.dump({'id': kid, 'code': pair_code_of(n.to_bytes((n.bit_length() + 7) // 8, 'big')), 'at': time.strftime('%Y-%m-%d %H:%M')}, f)
    except OSError: pass
def pin_marked():
    """the mark's contents, {'code': ''} if it is there but broken, None if this PC never pinned a key"""
    try:
        with open(PIN_MARK, encoding='utf-8') as f: j = json.load(f)
        return j if isinstance(j, dict) else {'code': ''}
    except (OSError, ValueError): return {'code': ''} if os.path.exists(PIN_MARK) else None
def hub_pub():
    f = J(HERE, 'hub_pub.json')
    try: mt = os.path.getmtime(f)
    except OSError: _PUB.update(mt=None, key=None); return None
    if _PUB['mt'] != mt:
        try:
            with open(f, encoding='utf-8') as fh: j = json.load(fh)
            n = int.from_bytes(base64.b64decode(j['n']), 'big')
            _PUB.update(mt=mt, key=(n, int(j.get('e') or 65537), str(j.get('id') or '')))
            pin_mark(n, str(j.get('id') or ''))
        except Exception as e: log('hub_pub.json unreadable: %s' % e); _PUB.update(mt=mt, key=None)
    return _PUB['key']
# ----- E4 pairing: a Neuron with no hub_pub.json fetches the hub's public key, shows a 6-digit code made from it, and pins
# the key only once the hub has ACCEPTED it (the owner compared the codes on both screens). A pinned key is never replaced
# by another one: that takes running Neuron-Setup again.
def pair_code_of(n_bytes):
    v = int.from_bytes(hashlib.sha256(b'local-brain-pair:' + n_bytes).digest()[:8], 'big') % 1000000
    return '%03d %03d' % (v // 1000, v % 1000)
def pair_state():
    k = hub_pub()
    if k:
        n = k[0]; return {'code': pair_code_of(n.to_bytes((n.bit_length() + 7) // 8, 'big')), 'pinned': True}
    why = pub_broken()
    if why: return {'code': '', 'pinned': False, 'broken': why, 'was': str((pin_marked() or {}).get('code') or '')[:8]}
    try:
        with open(J(HERE, 'hub_pub.pending.json'), encoding='utf-8') as f: j = json.load(f)
        return {'code': pair_code_of(base64.b64decode(j['n'])), 'pinned': False}
    except (OSError, ValueError, KeyError): return {'code': '', 'pinned': False}
def pub_broken():
    """audit A45 (Nov 26): hub_pub.json is there but cannot be read - never pair again over it (that would let whatever
    answers as "the hub" get its key pinned). Fix: run Neuron-Setup again (it ships the right hub_pub.json).
    2.14 (A45 part 2): also when it went MISSING on a PC that had pinned a key (logs\hub-pinned.json). Returns why, or ''."""
    if hub_pub(): return ''
    if os.path.exists(J(HERE, 'hub_pub.json')): return 'unreadable'
    return 'missing' if pin_marked() is not None else ''
def pair_fetch():
    """no key yet: ask the hub for its public key (kept as pending until the hub accepts this PC)"""
    if pub_broken():
        if not _PUB.get('warned'): log('hub_pub.json is %s: NOT pairing again. Waiting - run Neuron-Setup on this PC to put the hub\'s key back.' % pub_broken()); _PUB['warned'] = True
        return
    _PUB['warned'] = False
    if hub_pub() or os.path.isfile(J(HERE, 'hub_pub.pending.json')) or not HUB.get('addr'): return
    try:
        j = http_json(hub_url(HUB['addr'], '/neuron/pubkey'), timeout=5)
        if isinstance(j, dict) and j.get('n'):
            with open(J(HERE, 'hub_pub.pending.json'), 'w', encoding='utf-8') as f: json.dump(j, f, indent=1)
            log('pairing: this PC shows code %s. Accept it on the hub\'s Neurons page only if the hub shows the same code.' % pair_state()['code'])
    except Exception as e: log('pairing: could not get the hub\'s key: %s' % e)
def pair_pin(reply):
    """the hub accepted this PC and names the same code: pin its key"""
    if hub_pub() or pub_broken(): return      # audit A45: an unreadable hub_pub.json is never replaced by pairing
    st = pair_state()
    if reply.get('accepted') and st['code'] and reply.get('pair') == st['code']:
        os.replace(J(HERE, 'hub_pub.pending.json'), J(HERE, 'hub_pub.json'))
        hub_pub()                                                  # 2.14: reads it back and writes logs\hub-pinned.json
        try:
            hj = J(HERE, 'hub.json')
            if not os.path.isfile(hj):
                with open(hj, 'w', encoding='utf-8') as f: json.dump({'names': [str(reply.get('hub') or '').lower()], 'code': st['code']}, f, indent=1)
        except OSError: pass
        log('pairing: accepted by %s, key pinned (code %s)' % (reply.get('hub'), st['code']))
    elif reply.get('pair') and st['code'] and reply.get('pair') != st['code']:
        log('pairing: the hub answers with code %s but this PC has %s - not pinned' % (reply.get('pair'), st['code']))
def sig_ok(data, sig):
    k = hub_pub()
    if not k or not sig: return False
    n, e, _ = k; kl = (n.bit_length() + 7) // 8
    try: s = int.from_bytes(base64.b64decode(sig), 'big')
    except Exception: return False
    if s >= n: return False
    t = _DIGEST_SHA256 + hashlib.sha256(data).digest()
    want = b'\x00\x01' + b'\xff' * (kl - len(t) - 3) + b'\x00' + t
    return hmac.compare_digest(pow(s, e, n).to_bytes(kl, 'big'), want)
def signed_body(cmd, kind):
    """checks a signed command and returns its body, or raises with the reason"""
    if not isinstance(cmd, dict) or not isinstance(cmd.get('body'), str): raise RuntimeError('not a signed command')
    if not hub_pub(): raise RuntimeError('no hub_pub.json here yet (it comes with the next update from Local-Brain)')
    if not sig_ok(cmd['body'].encode('utf-8'), cmd.get('sig')): raise RuntimeError('signature does not match Local-Brain\'s key: refused')
    b = json.loads(cmd['body'])
    if b.get('k') != kind: raise RuntimeError('wrong kind of command')
    if str(b.get('node')) != ini('id'): raise RuntimeError('this command was signed for another node')
    now_t = time.time(); exp = float(b.get('exp') or 0)
    if now_t > exp + 300 or exp - now_t > 7200: raise RuntimeError('expired (or this PC\'s clock is off by a lot)')
    cid = str(b.get('cid') or '')
    with _SEEN_LOCK:                                   # 2.10.4 (audit A44): check and note in one step; kept until the command expires
        for c in [c for c, x in list(_SEEN.items()) if x < now_t - 7200]: _SEEN.pop(c, None)
        if not cid or cid in _SEEN: raise RuntimeError('already run (replayed command)')
        _SEEN[cid] = max(exp + 300, now_t + 600)
        _seen_save()
    return b
def is_elevated():
    if not WIN: return hasattr(os, 'geteuid') and os.geteuid() == 0
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception: return False
def kill_tree(pid):
    """2.10.3 (pipeline audit B1): stop a process AND everything it started. subprocess.run's timeout only killed
    powershell.exe, so a timed-out script's python / MV-Adapter / Blender child kept running and held the card while
    Local-Brain already gave the card to the next job."""
    try:
        subprocess.run(['taskkill', '/T', '/F', '/PID', str(int(pid))], capture_output=True, timeout=30, creationflags=NOWIN)
        return True
    except Exception as e:
        log('could not stop process tree %s: %s' % (pid, e)); return False
def run_signed(cmd):
    """runs a signed PowerShell script; returns a result for the next heartbeat"""
    t0 = time.time(); cid = str(cmd.get('cmd') or '')[:20]
    try:
        b = signed_body((cmd.get('args') or {}).get('signed'), 'run')
        cid = str(b.get('cid'))[:20]
        if is_elevated() and ini('allow_elevated_run', '').strip().lower() not in ('yes', 'true', '1', 'on'):
            raise RuntimeError('Neuron runs as admin on this PC, so it refuses scripts (set allow_elevated_run = yes in neuron.ini to allow)')
        script, timeout = str(b.get('script') or ''), max(5, min(3600, int(b.get('timeout') or 120)))
        log_rotate(J(LOG_DIR, 'commands.log'))
        try:
            with open(J(LOG_DIR, 'commands.log'), 'a', encoding='utf-8') as f:
                f.write('==== %s  %s  (up to %d s)\n%s\n' % (time.strftime('%m-%d %H:%M:%S'), cid, timeout, script))
        except OSError: pass
        log('signed command %s from Local-Brain: PowerShell, %d characters' % (cid, len(script)))
        d = J(HERE, '_cmd'); os.makedirs(d, exist_ok=True)
        ps1 = J(d, re.sub(r'[^\w-]', '', cid) + '.ps1')
        with open(ps1, 'w', encoding='utf-8-sig') as f:
            f.write("$ProgressPreference='SilentlyContinue'; try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch { }\r\n" + script)
        try:
            p = subprocess.Popen(['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', ps1], stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, creationflags=NOWIN, cwd=os.path.expanduser('~'), encoding='utf-8', errors='replace', stdin=subprocess.DEVNULL)
            try:
                so, se = p.communicate(timeout=timeout)
                out, code = ((so or '') + (('\n[stderr]\n' + se) if (se or '').strip() else '')).strip(), p.returncode
            except subprocess.TimeoutExpired:
                kill_tree(p.pid)                                  # 2.10.3: the script and everything it started
                try: so, se = p.communicate(timeout=30)
                except Exception: so, se = '', ''
                out, code = ('%s\n[stopped after %d s, with everything it started]' % ((so or '').strip(), timeout)).strip(), -1
        finally:
            try: os.remove(ps1)
            except OSError: pass
        last = out.splitlines()[-1] if out else ''
        log('signed command %s finished: exit %s in %.0f s' % (cid, code, time.time() - t0))
        return {'cmd': cid, 'ok': code == 0, 'note': ('exit %s: %s' % (code, last))[:300], 'out': out[-12000:], 'code': code, 'secs': round(time.time() - t0, 1)}
    except Exception as e:
        log('signed command %s refused: %s' % (cid, e))
        return {'cmd': cid, 'ok': False, 'note': str(e)[:300], 'out': '', 'code': None, 'secs': round(time.time() - t0, 1)}

# ----------------------------------------------------------------------------- files pushed from Local-Brain (2.0)
# Local-Brain sends a SIGNED "get_file" command: file name, size, SHA-256, an optional sub-folder, expiry, made for THIS
# node. Neuron checks the signature (same key as the "run" commands), fetches the file from Local-Brain's node door,
# checks the size and SHA-256, and saves it in the inbox: Downloads\From Local-Brain, or neuron.ini "inbox_dir".
# A name that already exists gets " (2)" etc. Nothing is ever written outside the inbox. Allowed even when Neuron
# runs as admin: it only saves a file, it never runs one.
def inbox_dir():
    d = ini('inbox_dir') or J(os.path.expanduser('~'), 'Downloads', 'From Local-Brain')
    os.makedirs(d, exist_ok=True); return d
def _clean_part(p):
    p = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', '_', str(p or '')).strip(' .')
    return '' if p in ('', '.', '..') else p
def fetch_file(cmd):
    t0 = time.time(); cid = str(cmd.get('cmd') or '')[:20]; part = None
    try:
        b = signed_body((cmd.get('args') or {}).get('signed'), 'file')
        cid = str(b.get('cid'))[:20]
        name = _clean_part(os.path.basename(str(b.get('name') or '').replace('\\', '/')))
        if not name: raise RuntimeError('bad file name')
        sub = [x for x in (_clean_part(q) for q in re.split(r'[\\/]+', str(b.get('folder') or ''))) if x]
        base = os.path.realpath(inbox_dir()); d = os.path.realpath(J(base, *sub)) if sub else base
        if os.path.commonpath([d.lower(), base.lower()]) != base.lower(): raise RuntimeError('folder outside the inbox: refused')
        os.makedirs(d, exist_ok=True)
        stem, ext = os.path.splitext(name); dest = J(d, name); k = 2
        while os.path.exists(dest): dest = J(d, '%s (%d)%s' % (stem, k, ext)); k += 1
        size, want = int(b.get('size') or 0), str(b.get('sha256') or '').lower()
        if not HUB.get('addr'): raise RuntimeError('Local-Brain not found on the network')
        part = dest + '.part'; h = hashlib.sha256(); got = 0
        req = urllib.request.Request(hub_url(HUB['addr'], '/neuron/file/' + re.sub(r'[^\w]', '', str(b.get('xid') or ''))), headers={'User-Agent': 'Neuron/' + VERSION})
        with NOPROXY.open(req, timeout=60) as r, open(part, 'wb') as f:
            while True:
                chunk = r.read(1048576)
                if not chunk: break
                f.write(chunk); h.update(chunk); got += len(chunk)
                if got > size: raise RuntimeError('more data than announced: refused')
        if got != size: raise RuntimeError('got %d of %d bytes' % (got, size))
        if h.hexdigest() != want: raise RuntimeError('the file does not match its fingerprint (SHA-256): thrown away')
        os.replace(part, dest); part = None
        log('file from Local-Brain saved: %s (%d KB)' % (dest, size // 1024))
        return {'cmd': cid, 'ok': True, 'note': 'saved %s (%.1f MB in %.0f s)' % (dest, size / 1048576.0, time.time() - t0)}
    except Exception as e:
        log('file from Local-Brain refused: %s' % e)
        return {'cmd': cid, 'ok': False, 'note': str(e)[:300]}
    finally:
        if part:
            try: os.remove(part)
            except OSError: pass

def actions_list():
    """every action this node can do: built-ins the profile gives commands for, plus plug-in actions"""
    acts = []
    for r in ROLES:
        c = r['cfg']
        if r['engine'] == 'comfyui': acts += ['draw_picture', 'make_file']; continue      # v2.5: make_file = can return video / audio files          # pictures: ComfyUI is started and freed by Neuron itself
        if c.get('start'): acts += ['start_engine']
        if c.get('stop'): acts += ['stop_engine']
        if c.get('start') and c.get('stop'): acts += ['restart_engine']
        if c.get('load'): acts += ['load_model']
    acts += list(PLUGIN_ACTIONS) + ['net_test', 'handoff_save']      # v2.1: built in, read-only; 2.12: handoff_save writes only this PC's HANDOFF.md
    seen = []
    for a in acts:
        if a not in seen: seen.append(a)
    return seen
def hub_actions():
    allowed = list(PROFILE['data'].get('hub_actions') or []) + ['net_test', 'handoff_save']   # v2.1: the link test is read-only, so Local-Brain may always ask; 2.12: handoff_save (one file)
    if 'draw_picture' in allowed: allowed.append('make_file')                 # v2.5.1: same ComfyUI path as pictures, so the same permission
    return [a for a in actions_list() if a in allowed]
def net_test():
    """ping Local-Brain 10 times, then with "don't fragment" at falling sizes: finds lost packets and a packet-size black hole
    (big packets vanish on some mesh / bridge links while small ones pass, which stalls the heartbeat for seconds)"""
    ip = HUB.get('addr') or ini('hub')
    if not ip: raise RuntimeError('Local-Brain has not been found yet.')
    def ping(args, t=40):
        r = subprocess.run(['ping'] + args + [ip], capture_output=True, text=True, timeout=t, creationflags=NOWIN)
        out = r.stdout or ''
        m = re.search(r'Lost = (\d+)', out); lost = int(m.group(1)) if m else None
        m = re.search(r'Average = (\d+)ms', out); avg = int(m.group(1)) if m else None
        return lost, avg, ('needs to be fragmented' in out or 'Packet needs' in out)
    lost, avg, _ = ping(['-n', '10'])
    sizes = []
    for size in (1472, 1440, 1400, 1360, 1300, 1200, 1000, 576):
        l, a, frag = ping(['-n', '2', '-f', '-l', str(size)], 20)
        ok = (l is not None and l < 2 and not frag); sizes.append((size, ok))
        if ok: break
    best = next((sz for sz, ok in sizes if ok), None)
    note = 'to %s: %s of 10 small pings lost, average %s ms. ' % (ip, lost if lost is not None else '?', avg if avg is not None else '?')
    if best == 1472: note += 'Full-size packets get through (no size problem).'
    elif best: note += 'Biggest packet that gets through: %d bytes (normal is 1472) - set this PC\'s network MTU to %d.' % (best, best + 28)
    else: note += 'Even 576-byte packets with "don\'t fragment" are lost: the link drops packets, check the access points.'
    log('net test: ' + note); return note

def do_action(action, args=None, who='window'):
    args = args or {}
    if action not in actions_list(): raise RuntimeError('This node has no action "%s".' % action)
    if who == 'hub' and action not in hub_actions(): raise RuntimeError('Local-Brain may not ask for "%s" on this node (not in hub_actions).' % action)
    log('action %s asked by %s %s' % (action, who, json.dumps(args)[:200] if args else ''))
    if action == 'net_test': return net_test()
    if action == 'handoff_save': return ho_save(args)['message']
    if action in PLUGIN_ACTIONS:
        r = PLUGIN_ACTIONS[action](args)
        return str(r or 'done')
    if action == 'draw_picture': return draw_picture(args)
    role = first_role(args.get('role') or 'chat') or next((x for x in ROLES if x['engine'] != 'comfyui'), None)
    if not role: raise RuntimeError('No role to act on.')
    c = role['cfg']
    def start():
        for pre in c.get('before_start') or []: run_cmd(pre, 120)
        ok, out = run_cmd(c.get('start'), 120)
        if c.get('default_model') and c.get('load'):
            ok2, out2 = run_cmd(c['load'], 600, {'model': c['default_model']})
            out += '\n' + out2
        role['state'] = 'starting'
        return ('started. ' if ok else 'start may have failed: ') + out[-300:]
    def stop():
        ok, out = run_cmd(c.get('stop'), 60); role['state'] = 'down'
        return ('stopped. ' if ok else 'stop may have failed: ') + out[-300:]
    if action == 'start_engine': return start()
    if action == 'stop_engine': return stop()
    if action == 'restart_engine': stop(); time.sleep(2); return start()
    if action == 'load_model':
        first = next((m if isinstance(m, str) else m.get('id') for m in (c.get('models') or []) if (m if isinstance(m, str) else isinstance(m, dict) and m.get('id'))), '')
        model = re.sub(r'[^\w./:@-]', '', str(args.get('model') or c.get('default_model') or first or ''))
        if not model: raise RuntimeError('Which model?')
        ok, out = run_cmd(c.get('load'), 900, {'model': model})
        return ('loaded %s. ' % model if ok else 'loading %s may have failed: ' % model) + out[-300:]
    raise RuntimeError('Unknown action.')

# ----------------------------------------------------------------------------- engine health
# no proxy lookups: on Windows, urllib checks the system proxy settings (and may try auto-detection) on every call,
# which can add seconds to each heartbeat. Everything Neuron talks to is on this PC or the home network.
NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))
def http_json(url, data=None, timeout=6):
    req = urllib.request.Request(url, data=None if data is None else json.dumps(data).encode(), headers={'Content-Type': 'application/json', 'User-Agent': 'Neuron/' + VERSION})
    with NOPROXY.open(req, timeout=timeout) as r: return json.loads(r.read().decode('utf-8') or '{}')
_PAUSE = {'at': 0.0, 'why': ''}
def pause_reason():
    """why this node should take no work right now ('' = take work): a program from the profile's "pause_when" list is
    running (a game, Unity, Blender...), or the plug-in's status() says {"pause": "why"}. Checked at most every 10 s."""
    if time.time() - _PAUSE['at'] < 10: return _PAUSE['why']
    # 2.11.2: a picture whose job says keep_chat (Local-Brain: chat is pinned to another card of this PC) doesn't pause chat
    why = 'drawing a picture for Local-Brain' if DRAW['job'] and not DRAW.get('keep_chat') else ''
    names = [n.lower() for n in (PROFILE['data'].get('pause_when') or []) if isinstance(n, str)]
    if names and WIN and not why:
        try:
            r = subprocess.run(['tasklist', '/FO', 'CSV', '/NH'], capture_output=True, text=True, timeout=10, creationflags=NOWIN)
            running = {line.split('","')[0].strip('"').lower() for line in (r.stdout or '').splitlines() if line.startswith('"')}
            hit = [n for n in names if n in running]
            if hit and not why: why = '%s is running' % hit[0]
        except (OSError, subprocess.SubprocessError): pass
    st = plugin_call('status')
    if not why and isinstance(st, dict) and st.get('pause'): why = str(st['pause'])[:80]
    if why != _PAUSE['why']: log('paused: %s' % why if why else 'taking work again')
    _PAUSE.update(at=time.time(), why=why)
    return why

# ----------------------------------------------------------------------------- 2.13.0: what is running (for Local-Brain's Status view)
# Every 20 s: the programs from the profile's "pause_when" list plus Unity / Blender / ffmpeg. Only when one of them runs
# (tasklist, cheap) are their command lines read (CIM, one PowerShell) so a Unity BUILD (-batchmode) is told apart from the
# open editor and a Blender background job (-b) from Blender open. Sent in the heartbeat as 'apps'; nothing is changed.
APPS = {'list': [], 'at': 0.0}
APPS_ALWAYS = ('unity.exe', 'blender.exe', 'ffmpeg.exe')
APPS_PS = r"""
$n = @(__NAMES__)
$f = ($n | ForEach-Object { "Name='" + $_ + "'" }) -join ' or '
@(Get-CimInstance Win32_Process -Filter $f -ErrorAction SilentlyContinue | ForEach-Object {
  [ordered]@{ name = $_.Name; pid = $_.ProcessId; since = $(try { ([DateTimeOffset]$_.CreationDate).ToUnixTimeSeconds() } catch { 0 }); cmd = "$($_.CommandLine)" } }) | ConvertTo-Json -Compress -Depth 2
"""
def _app_arg(cmd, flag):
    m = re.search(r'(?i)(?:^|\s)' + re.escape(flag) + r'\s+("([^"]+)"|(\S+))', cmd or '')
    return (m.group(2) or m.group(3) or '') if m else ''
def app_kind(name, cmd):
    """(kind, detail) in plain words from a process name and its command line"""
    n = (name or '').lower(); c = cmd or ''; base = lambda s: os.path.basename(s.replace('\\', '/').rstrip('/')) if s else ''
    if n == 'unity.exe':
        proj = base(_app_arg(c, '-projectPath'))
        if re.search(r'(?i)(?:^|\s)-batchmode\b', c):
            what = 'Unity build' if re.search(r'(?i)-(buildTarget|executeMethod|build\w*Player)\b', c) else 'Unity batch job'
            meth = _app_arg(c, '-executeMethod')
            return what, ' '.join(x for x in (proj, meth.split('.')[-1] if meth else '') if x)
        return 'Unity editor open', proj
    if n == 'blender.exe':
        if re.search(r'(?:^|\s)(-b|--background)\b', c):
            mb = re.search(r'"([^"]+\.blend)"|(\S+\.blend)\b', c); blend = base(mb.group(1) or mb.group(2)) if mb else ''
            py = base(_app_arg(c, '--python') or _app_arg(c, '-P'))
            return 'Blender background job', ' '.join(x for x in (blend, py) if x)
        return 'Blender open', ''
    if n == 'ffmpeg.exe':
        outs = re.findall(r'"([^"]+\.(?:mp4|mkv|mov|webm|m4a|mp3|wav))"|(\S+\.(?:mp4|mkv|mov|webm|m4a|mp3|wav))\b', c)
        last = [a or b for a, b in outs][-1:] if outs else []
        return 'ffmpeg encode', base(last[0]) if last else ''
    if n in ('steam.exe', 'steamwebhelper.exe'): return 'Steam running', ''
    return '%s running' % re.sub(r'(?i)\.exe$', '', name or '?'), ''
def apps_scan():
    if not WIN: return []
    watch = list(dict.fromkeys([str(x).lower() for x in (PROFILE['data'].get('pause_when') or []) if isinstance(x, str)] + list(APPS_ALWAYS)))
    try:
        r = subprocess.run(['tasklist', '/FO', 'CSV', '/NH'], capture_output=True, text=True, timeout=10, creationflags=NOWIN)
        running = {line.split('","')[0].strip('"').lower() for line in (r.stdout or '').splitlines() if line.startswith('"')}
    except (OSError, subprocess.SubprocessError): return APPS['list']
    hit = [n for n in watch if n in running]
    if not hit: return []
    ps = APPS_PS.replace('__NAMES__', ','.join("'%s'" % re.sub(r"[^A-Za-z0-9._ -]", '', h) for h in hit))
    try:
        r = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', ps], capture_output=True, text=True, timeout=25, creationflags=NOWIN)
        raw = json.loads((r.stdout or '').strip() or '[]')
    except (OSError, subprocess.SubprocessError, ValueError): return [{'name': h, 'kind': app_kind(h, '')[0], 'detail': '', 'since': 0, 'pid': 0} for h in hit]
    if isinstance(raw, dict): raw = [raw]
    out = []
    for x in raw if isinstance(raw, list) else []:
        if not isinstance(x, dict): continue
        nm = str(x.get('name') or '')
        kind, detail = app_kind(nm, str(x.get('cmd') or ''))
        out.append({'name': nm[:40], 'kind': kind, 'detail': detail[:80], 'since': int(x.get('since') or 0), 'pid': int(x.get('pid') or 0),
                    'ours': 'LocalAI-Glia' in str(x.get('cmd') or '') or 'LocalAI-Blender' in str(x.get('cmd') or '')})
    out.sort(key=lambda a: (a['kind'].startswith(('Unity editor', 'Blender open', 'Steam')), a['since']))
    return out[:10]
def apps_loop():
    time.sleep(8)
    while True:
        try: APPS.update(list=apps_scan(), at=time.time())
        except Exception as e: log('apps check failed: %s' % e)
        time.sleep(20)

# ----------------------------------------------------------------------------- 2.16.0: everything that runs (activity.py, next to this file)
# The owner: "I thought the cluster was idle and things like the vid checker were actually running". The 'apps' above only
# know Unity / Blender / ffmpeg / games. activity.py lists every python / PowerShell / node / cmd / bash job with a plain name,
# who started it (a Claude chat, a scheduled task, Neuron, you) and since when, plus what was registered in Activity\*.json
# (python activity.py run --name "..." -- <command>). Read only: Windows' own process list every 20 s, a hidden PowerShell
# only when a new long-running process showed up. Sent in the heartbeat as 'work' (jobs), 'work_also' (wait loops, open
# editors, things left running for more than 12 h: not counted as work) and 'work_services' (always-on programs).
WORK = {'jobs': [], 'also': [], 'services': [], 'folded': set(), 'at': 0.0, 'state': {}, 'err': '', 'scan_err': ''}
def _load_activity():
    """activity.py next to this file, loaded by its path like pc_help.py: the small Python Neuron ships has a ._pth file
    that keeps the script's own folder off the import path, so a plain "import activity" finds nothing there"""
    try:
        spec = importlib.util.spec_from_file_location('lb_activity', J(HERE, 'activity.py'))
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        return m
    except Exception as e:
        log('The work check (activity.py) could not load, so this PC sends no list of running work: %s' % e)
        return None
ACTM = _load_activity()
# ----------------------------------------------------------------------------- Dec 9: Screens (screens.py, next to this file)
# Local-Brain's Parsec-style remote desktop. Sunshine streams this PC's screen (set up once with Screens-Setup-This-PC.bat);
# screens.py reports its state in the heartbeat ('screens') and runs the hub's SIGNED 'screens' commands (pair, notice,
# unpair_all, status). neuron.ini "screens = no" switches it off here.
def _load_screens():
    try:
        spec = importlib.util.spec_from_file_location('lb_screens', J(HERE, 'screens.py'))
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
    except Exception as e:
        log('Screens (screens.py) could not load, so this PC offers no remote screen: %s' % e); return None
SCRM = _load_screens()
def screens_sum():
    if SCRM is None: return None
    try: return SCRM.status(HERE, ini)
    except Exception as e: return {'v': getattr(SCRM, 'SC_VERSION', '?'), 'sunshine': 'error', 'note': str(e)[:150]}
def run_screens(cmd):
    """a signed Screens command from Local-Brain (kind 'screens'); the signature is the permission"""
    t0 = time.time(); cid = str(cmd.get('cmd') or '')[:20]
    try:
        b = signed_body((cmd.get('args') or {}).get('signed'), 'screens')
        cid = str(b.get('cid'))[:20]
        if SCRM is None: raise RuntimeError('screens.py is missing or broken on this PC')
        log('Screens command %s from Local-Brain: %s' % (cid, str(b.get('op'))[:20]))
        out = SCRM.handle(HERE, ini, b, [x for x in (HUB.get('addr'),) if x])
        return {'cmd': cid, 'ok': True, 'note': str(out)[:300], 'out': str(out)[:4000], 'code': 0, 'secs': round(time.time() - t0, 1)}
    except Exception as e:
        log('Screens command %s refused or failed: %s' % (cid, e))
        return {'cmd': cid, 'ok': False, 'note': str(e)[:300], 'out': '', 'code': None, 'secs': round(time.time() - t0, 1)}
ACT_DIR = J(HERE, 'Activity')
def work_scan():
    if ACTM is None or not WIN or ini('activity_scan', 'yes').lower() in ('no', 'off', '0', 'false'): return {'jobs': [], 'also': [], 'services': [], 'folded': set()}
    ents = ACTM.entries(ACT_DIR)
    procs = ACTM.scan(WORK['state'], registered=[e.get('pid') for e in ents])
    more = [x.strip() for x in ini('activity_ignore').split(';') if x.strip()]
    named = {}                                             # the ComfyUI this Neuron started itself is always-on, however it was started
    for k in ('proc', 'proc3'):                            # ("python main.py" from ComfyUI's folder says nothing in its command line)
        pr = DRAW.get(k)
        if pr is not None and pr.poll() is None: named[pr.pid] = 'ComfyUI'
    v = ACTM.view(procs, ents, own_pids=[os.getpid()], own_name='Neuron', services=more, old_h=12.0, named=named)
    err = (WORK['state'] or {}).get('err') or ''
    if err != WORK['scan_err']:
        WORK['scan_err'] = err
        log('work check: command lines could not be read (it tries again): %s' % err if err else 'work check: command lines can be read again')
    app_pids = {int(a.get('pid') or 0) for a in APPS['list']} - {0}
    jobs = [j for j in v['jobs'] if j['pid'] not in app_pids or j['source'] == 'registry']       # Unity / Blender / ffmpeg on their own: 'apps' has them
    folded = set()
    for j in jobs: folded |= set(j.get('pids') or []) - ({j['pid']} if j['source'] != 'registry' else set())
    return {'jobs': [{'label': j['label'][:60], 'detail': j['detail'][:90], 'by': j['by'][:40], 'since': int(j['started']), 'pid': j['pid'], 'n': j['n'],
                      'source': j['source'], 'progress': j.get('progress')} for j in jobs[:20]],
            'also': [x[:140] for x in v['also'] if not x.startswith(('Unity editor open', 'Blender open'))][:10], 'services': [x[:60] for x in v['services']][:24], 'folded': folded}
def work_tick():
    try: WORK.update(work_scan(), at=time.time(), err='')
    except Exception as e:
        if str(e) != WORK['err']: log('work check failed: %s' % e)
        WORK.update(jobs=[], also=[], services=[], folded=set(), err=str(e))      # never keep sending a list that is no longer checked
def work_loop():
    time.sleep(12)
    while True:
        work_tick(); time.sleep(20)

LAN_FIX = {}
def my_lan_ip():
    """this PC's address on the home network: the one it would use to reach Local-Brain (no packet is sent)"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try: s.connect((HUB.get('addr') or '10.254.254.254', 9)); return s.getsockname()[0]        # E4: no fixed home-network address (no packet is sent)
    except OSError: return ''
    finally: s.close()
def lan_open(port):
    """does the engine answer on the network address too, not only on 127.0.0.1? (True when it can't be told)"""
    ip = my_lan_ip()
    if not ip or ip.startswith('127.'): return True
    try: socket.create_connection((ip, port), 2).close(); return True
    except OSError: return False
FREED = {}         # 2.3: roles stopped to free the GPU while a pause_when program runs: role -> time the pause ended (0 = still paused)
def engine_loop():
    """2.10.4 (audit A48): one bad pass (a profile value, a role) used to end engine health for good, silently"""
    while True:
        try: _engine_loop_inner()
        except Exception as e: log('engine check stopped on an error, starting it again: %r' % e); time.sleep(10)
def _engine_loop_inner():
    started = set()
    while True:
        for r in list(ROLES):
            c = r['cfg']
            if r['engine'] != 'comfyui' and c.get('free_when_paused') and c.get('stop') and c.get('start'):
                # 2.3: "free_when_paused": stop the engine while a pause_when program runs (Unity, a game...) so it gets
                # the whole card, and start it again once nothing has needed the card for "resume_after_min" minutes
                pr = pause_reason()
                if pr:
                    if r['role'] not in FREED or FREED[r['role']]:
                        log('%s engine stopped to free the GPU: %s' % (r['role'], pr))
                        _safe(do_action, 'stop_engine', {'role': r['role']}, 'pause')
                    FREED[r['role']] = 0; started.add(r['role'])
                    r['state'], r['models'], r['note'] = 'paused', [], 'Stopped to free the GPU: %s.' % pr
                    continue
                if r['role'] in FREED:
                    if not FREED[r['role']]: FREED[r['role']] = time.time()
                    wait = float(c.get('resume_after_min') or 5) * 60; left = FREED[r['role']] + wait - time.time()
                    if left > 0:
                        r['state'], r['models'], r['note'] = 'paused', [], 'Starts again in %d min if nothing needs the GPU.' % (left // 60 + 1)
                        continue
                    del FREED[r['role']]; log('%s engine: the GPU is free again, starting it' % r['role'])
                    _safe(do_action, 'start_engine', {'role': r['role']}, 'resume')
            if r['engine'] == 'comfyui':                   # pictures: started on demand, so "standby" (not "down") when it isn't running
                try:
                    up = comfy_up(r)
                    r['models'] = [m if isinstance(m, str) else m.get('id') for m in (c.get('models') or ['qwen-image']) if m]
                    if comfy_has_edit(c) and 'qwen-image-edit' not in r['models']: r['models'].append('qwen-image-edit')
                    r['models'] += [m for m in comfy3d_models(c) if m not in r['models']]      # 2.9.6: textured 3D engines
                    if DRAW['job']: r['state'], r['note'] = 'drawing', 'Drawing %s (%s).' % (DRAW['name'] or DRAW['job'], DRAW['step'])
                    elif not comfy_root(c) or not os.path.isdir(comfy_root(c)): r['state'], r['note'] = 'down', 'ComfyUI is not installed here (run the Qwen setup).'
                    else:
                        r['state'], r['note'] = ('ready', 'ComfyUI is running.') if up else ('standby', 'ComfyUI starts when a picture job comes.')
                        pr = pause_reason()
                        if pr: r['state'], r['note'] = 'paused', 'Taking no work: %s.' % pr
                    idle = float(c.get('idle_free_min') or 3) * 60
                    if up and not DRAW['job'] and not DRAW['freed'] and DRAW['last_end'] and time.time() - DRAW['last_end'] > idle:
                        DRAW['freed'] = True; comfy_free(r)
                except Exception as e: r['state'], r['note'] = 'down', str(e)[:120]
                continue
            try:
                j = http_json('http://127.0.0.1:%d%s' % (r['port'], c.get('health') or (r['path'] + '/models')), timeout=5)
                ids = [m.get('id') for m in (j.get('data') or []) if isinstance(m, dict) and m.get('id')]
                ids = [x for x in ids if 'embed' not in x.lower()]          # text-embedding models can't chat
                # the profile's "models" come first, in its order (the engine loads one on demand when it is asked for),
                # then anything else the engine has. "model_id" is the preferred one when there is no list.
                want, hints = [], {}
                for m in c.get('models') or []:                    # "id" or {"id": ..., "good_for": ["light", "code", ...]}
                    mid = m if isinstance(m, str) else (m.get('id') if isinstance(m, dict) else None)
                    if not mid: continue
                    want.append(mid)
                    if isinstance(m, dict) and isinstance(m.get('good_for'), list): hints[mid] = [str(t) for t in m['good_for']][:6]
                r['hints'] = hints
                pref = c.get('model_id')
                if pref and pref not in want and pref in ids: want = [pref] + want
                # a profile with a model list is the whole offer (aliases and stray models the engine lists stay out)
                ids = want if want else ids
                r['models'] = ids
                r['state'] = 'ready' if ids else 'no model'
                r['note'] = '' if ids else 'The engine is running but no model is loaded.'
                if r['state'] == 'ready' and not lan_open(r['port']):
                    # the engine answers on this PC but not from the network (LM Studio's own window restarts its
                    # server for "this PC only"): Local-Brain could not reach it, so restart it the profile's way
                    r['state'], r['note'] = 'local only', 'Answers on this PC but not from the network, so Local-Brain cannot reach it.'
                    if c.get('start') and c.get('stop') and time.time() - LAN_FIX.get(r['role'], 0) > 300:
                        LAN_FIX[r['role']] = time.time(); log('%s engine only answers on this PC: restarting it for the network' % r['role'])
                        threading.Thread(target=_safe, args=(do_action, 'restart_engine', {'role': r['role']}, 'lan fix'), daemon=True).start()
                pr = pause_reason()
                if pr and r['state'] == 'ready': r['state'], r['note'] = 'paused', 'Taking no work: %s.' % pr
            except Exception as e:
                r['state'] = 'down'; r['models'] = []; r['note'] = 'Not answering on port %d.' % r['port']
                # first time it is found down: start it, if the profile says so
                if c.get('autostart') and r['role'] not in started and c.get('start'):
                    started.add(r['role'])
                    log('%s engine is not running: starting it (autostart)' % r['role'])
                    threading.Thread(target=_safe, args=(do_action, 'start_engine', {'role': r['role']}, 'autostart'), daemon=True).start()
            if r['state'] == 'ready': started.add(r['role'])
        time.sleep(5)
def _safe(fn, *a):
    try: return fn(*a)
    except Exception as e: log('%s failed: %s' % (getattr(fn, '__name__', 'job'), e))


# ----------------------------------------------------------------------------- pictures (1.6): this PC draws the asset queue's pictures
# A role with "engine": "comfyui" makes this node a picture helper. Local-Brain sends a "draw_picture" command with the
# finished ComfyUI workflow (the Dell's own Qwen-Image settings); Neuron frees the GPU (the profile's "before_picture",
# e.g. LM Studio unload), starts ComfyUI if it isn't running, draws, and uploads the PNG to Local-Brain's node door.
# While it draws, the node takes no chat work. A few minutes after the last picture ComfyUI is asked to let go of the
# GPU and RAM so chat is quick again. ComfyUI itself is started with no window; its output goes to logs\comfyui.log.
DRAW = {'job': '', 'name': '', 'since': 0.0, 'step': '', 'last_end': 0.0, 'freed': True, 'done': 0, 'proc': None, 'proc3': None}
def pic_role():
    with LOCK: return next((r for r in ROLES if r['engine'] == 'comfyui'), None)
def comfy_root(c):
    """the ComfyUI install folder: "root", or the path written in the file named by "root_file" (the setup script writes one)"""
    if c.get('root'): return expand(c['root'])
    f = expand(c.get('root_file') or '')
    try:
        with open(f, encoding='utf-8-sig') as fh: return fh.read().strip()
    except OSError: return ''
def comfy_base(r): return 'http://127.0.0.1:%d' % r['port']
def comfy_has_edit(c):
    """True when Qwen-Image-Edit is installed in this PC's ComfyUI (Add-Qwen-Edit.bat): Local-Brain may then send it pictures to redraw"""
    root = comfy_root(c); f = c.get('edit_file') or 'qwen_image_edit_2511_fp8mixed.safetensors'
    return bool(root) and os.path.isfile(J(root, 'ComfyUI_windows_portable', 'ComfyUI', 'models', 'diffusion_models', f))
def comfy_upload(r, name, data):
    """puts a picture into ComfyUI's input folder (multipart POST /upload/image) so a workflow's LoadImage can read it"""
    bnd = 'neuron' + hashlib.sha1(data[:64] + name.encode()).hexdigest()[:16]
    body = (('--%s\r\nContent-Disposition: form-data; name="overwrite"\r\n\r\ntrue\r\n' % bnd).encode()
            + ('--%s\r\nContent-Disposition: form-data; name="image"; filename="%s"\r\nContent-Type: image/png\r\n\r\n' % (bnd, name)).encode()
            + data + ('\r\n--%s--\r\n' % bnd).encode())
    req = urllib.request.Request(comfy_base(r) + '/upload/image', data=body, headers={'Content-Type': 'multipart/form-data; boundary=' + bnd})
    with NOPROXY.open(req, timeout=60) as fh: return json.loads(fh.read().decode('utf-8') or '{}')
def comfy_up(r):
    try: http_json(comfy_base(r) + (r['cfg'].get('health') or '/system_stats'), timeout=4); return True
    except Exception: return False
def comfy_start(r):
    """starts ComfyUI with no window (Popen, not waited for). The profile's "start" may use {root}."""
    c = r['cfg']; root = comfy_root(c)
    if not root or not os.path.isdir(root): raise RuntimeError('ComfyUI folder not found (%s). Run the Qwen setup on this PC first.' % (root or c.get('root_file') or 'no root'))
    args = [expand(a, {'root': root}) for a in (c.get('start') or [])]
    if not args: raise RuntimeError('The profile has no "start" for ComfyUI.')
    os.makedirs(LOG_DIR, exist_ok=True)
    log_rotate(J(LOG_DIR, 'comfyui.log'), 20); out = open(J(LOG_DIR, 'comfyui.log'), 'ab')
    cwd = expand(c.get('cwd') or '{root}', {'root': root})
    DRAW['proc'] = subprocess.Popen(args, cwd=cwd if os.path.isdir(cwd) else root, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=NOWIN)
    log('pictures: starting ComfyUI (%s)' % root)
def comfy_wait(r, secs=300):
    t0 = time.time()
    while time.time() - t0 < secs:
        if comfy_up(r): return True
        if DRAW['proc'] is not None and DRAW['proc'].poll() is not None: raise RuntimeError('ComfyUI stopped while starting (see logs\\comfyui.log).')
        time.sleep(3)
    return False
def comfy_free(r):
    try: http_json(comfy_base(r) + '/free', {'unload_models': True, 'free_memory': True}, timeout=20); log('pictures: ComfyUI let go of the GPU (idle)')
    except Exception as e: log('pictures: could not ask ComfyUI to free memory: %s' % e)
# 2.9.6: a SECOND ComfyUI just for textured 3D models (Pixal3D / TRELLIS.2), in its own folder with its own newer ComfyUI,
# so the picture ComfyUI is never touched. A draw_picture command with "comfy": "3d" runs there (port 8189 by default).
# The pictures role may carry "comfy3d": {"root": "D:\\ComfyUI-3D", "port": 8189}; without it D:\ComfyUI-3D is used when it
# exists (made by Setup-ComfyUI-3D.ps1, which writes SETUP.done when it is complete). It runs only for the length of one
# job: the picture ComfyUI is asked to let go of the card first, and the 3D one is stopped again afterwards.
def comfy3d_cfg(c):
    x = c.get('comfy3d') if isinstance(c.get('comfy3d'), dict) else {}
    root = expand(x.get('root') or 'D:\\ComfyUI-3D')
    try: port = int(x.get('port') or 8189)
    except (TypeError, ValueError): port = 8189
    return root, port
def comfy3d_models(c):
    """which 3D engines this PC has: 'pixal3d' / 'pixal3d-mv' / 'trellis2' (by model file), [] when the 3D ComfyUI is not set up"""
    root, _ = comfy3d_cfg(c)
    if not os.path.isfile(J(root, 'SETUP.done')) or not os.path.isfile(J(root, 'python_embeded', 'python.exe')): return []
    dm = J(root, 'ComfyUI', 'models', 'diffusion_models')
    return [tag for tag, fn in (('pixal3d', 'pixal3d_int8_convrot.safetensors'), ('pixal3d-mv', 'pixal3d_multiview_int8_convrot.safetensors'),
                                ('trellis2', 'trellis_2_int8_convrot.safetensors')) if os.path.isfile(J(dm, fn))]
def comfy3d_role(r):
    """a stand-in "role" for the 3D ComfyUI, so comfy_base / comfy_up / comfy_upload work on it"""
    root, port = comfy3d_cfg(r['cfg'])
    return {'port': port, 'cfg': {'health': '/system_stats', 'root3d': root}}
def comfy3d_start(r3):
    root = r3['cfg']['root3d']
    if not os.path.isfile(J(root, 'ComfyUI', 'main.py')): raise RuntimeError('The 3D ComfyUI is not installed here (%s).' % root)
    os.makedirs(LOG_DIR, exist_ok=True)
    log_rotate(J(LOG_DIR, 'comfyui3d.log'), 20); out = open(J(LOG_DIR, 'comfyui3d.log'), 'ab')
    args = [J(root, 'python_embeded', 'python.exe'), '-s', J(root, 'ComfyUI', 'main.py'), '--windows-standalone-build',
            '--listen', '127.0.0.1', '--port', str(r3['port']), '--disable-auto-launch']
    DRAW['proc3'] = subprocess.Popen(args, cwd=root, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=NOWIN)
    log('3D models: starting the 3D ComfyUI (%s, port %d)' % (root, r3['port']))
def comfy3d_stop():
    p = DRAW.get('proc3'); DRAW['proc3'] = None
    if p is None or p.poll() is not None: return
    try:
        p.terminate()
        try: p.wait(15)
        except Exception: p.kill()
        log('3D models: the 3D ComfyUI is stopped again (the card is free)')
    except Exception as e: log('3D models: could not stop the 3D ComfyUI: %s' % e)
def comfy_cancel(r, pid):
    """2.10.3 (pipeline audit B1/B6): take a job we gave up on out of ComfyUI - out of its queue, and interrupted if it is
    the one running. It used to keep the GPU busy after Local-Brain had already handed the card to the next job."""
    try: http_json(comfy_base(r) + '/queue', {'delete': [pid]}, timeout=10)
    except Exception: pass
    try:
        q = http_json(comfy_base(r) + '/queue', timeout=10) or {}
        if any(isinstance(x, list) and len(x) > 1 and x[1] == pid for x in q.get('queue_running') or []):
            http_json(comfy_base(r) + '/interrupt', {}, timeout=10); log('pictures: stopped the ComfyUI job %s that was given up' % pid[:8])
    except Exception as e: log('pictures: could not stop ComfyUI job %s: %s' % (pid[:8], e))
def draw_picture(args):
    r = pic_role()
    if not r: raise RuntimeError('This node has no pictures role.')
    if DRAW['job']: raise RuntimeError('Already drawing %s.' % DRAW['name'])
    wf, job, name = args.get('workflow'), re.sub(r'[^\w-]', '', str(args.get('job') or ''))[:64], re.sub(r'[^\w-]', '', str(args.get('name') or ''))[:64]
    if not isinstance(wf, dict) or not job: raise RuntimeError('No workflow or job id.')
    if HW.get('on_battery') and not PROFILE['data'].get('work_on_battery'): raise RuntimeError('On battery: no pictures.')
    keep = bool(args.get('keep_chat'))
    DRAW.update(job=job, name=name, since=time.time(), step='freeing the GPU', freed=False, keep_chat=keep); _PAUSE['at'] = 0
    t0 = time.time(); c = r['cfg']
    try:
        for pre in c.get('before_picture') or []:
            # 2.11.2 (per-card claims): Local-Brain sends keep_chat when the chat model is pinned to another card of this PC,
            # so the LM Studio unload is skipped (LM Studio unloads all or nothing; the picture's card is not the chat card)
            if keep and any('lms' in os.path.basename(str(a)).lower() or 'lmstudio' in str(a).lower() for a in (pre or [])[:1]):
                log('pictures: chat lives on another card, LM Studio stays loaded'); continue
            ok, out = run_cmd(pre, 120)
            if not ok and out: log('pictures: before_picture: %s' % out[-160:])
        if args.get('comfy') == '3d':                            # 2.9.6: this job runs in the 3D ComfyUI
            r_pic = r; r = comfy3d_role(r_pic)
            if comfy_up(r_pic): DRAW['step'] = 'freeing the picture ComfyUI'; comfy_free(r_pic); time.sleep(3)
            if not comfy_up(r):
                DRAW['step'] = 'starting the 3D ComfyUI'; comfy3d_start(r)
                t1 = time.time()
                while not comfy_up(r):
                    if DRAW['proc3'] is not None and DRAW['proc3'].poll() is not None: raise RuntimeError('The 3D ComfyUI stopped while starting (see logs\\comfyui3d.log).')
                    if time.time() - t1 > 300: raise RuntimeError('The 3D ComfyUI did not start within 5 minutes (see logs\\comfyui3d.log).')
                    time.sleep(3)
        elif not comfy_up(r):
            DRAW['step'] = 'starting ComfyUI'; comfy_start(r)
            if not comfy_wait(r, 300): raise RuntimeError('ComfyUI did not start within 5 minutes (see logs\\comfyui.log).')
        imgs = args.get('images') or {}
        if imgs:
            DRAW['step'] = 'sending the reference picture to ComfyUI'
            for fn, b64 in list(imgs.items())[:6]:
                fn = re.sub(r'[^\w.-]', '_', str(fn))[:80]
                comfy_upload(r, fn, base64.b64decode(b64))
        DRAW['step'] = 'drawing'
        try: res = http_json(comfy_base(r) + '/prompt', {'prompt': wf, 'client_id': 'neuron-' + ini('id')[:8]}, timeout=30)
        except urllib.error.HTTPError as e:
            raise RuntimeError('ComfyUI refused the picture: %s' % e.read().decode('utf-8', 'replace')[:300])
        pid = res.get('prompt_id')
        if not pid: raise RuntimeError('ComfyUI gave no job id.')
        DRAW['comfy_pid'] = pid; DRAW['comfy_r'] = r
        img = None; want3d = args.get('want') == '3d'          # v2.2: a Hunyuan 3D shape job returns a .glb, not a picture
        wantfile = args.get('want') == 'file'                    # v2.5: video / music / sound jobs return any file type listed in "ext"
        exts = tuple(str(x).lower() for x in (args.get('ext') or ('.mp4', '.webm', '.flac', '.mp3', '.wav', '.opus', '.ogg')))[:12]
        DRAW['step'] = 'making the 3D shape' if want3d else (str(args.get('step') or 'making it')[:60] if wantfile else 'drawing')
        lost = 0                                                 # 2.9.5: ComfyUI gone (stopped / crashed) -> fail in ~1 min, not after 45
        # 2.10.3: Local-Brain sends its own limit (timeout_min, a little under its own wait) - the fixed 45 min ended shapes
        # Local-Brain still waited 60 min for. Older Local-Brains send none: 45 as before.
        try: limit = max(5.0, min(120.0, float(args.get('timeout_min') or 45))) * 60
        except (TypeError, ValueError): limit = 45 * 60
        while time.time() - t0 < limit:
            time.sleep(3)
            try: h = http_json(comfy_base(r) + '/history/' + pid, timeout=15); lost = 0
            except Exception:
                lost += 1
                if lost >= 20: raise RuntimeError('ComfyUI stopped answering in the middle of the job')
                continue
            e = h.get(pid) if isinstance(h, dict) else None
            if not e: continue
            st = e.get('status') or {}
            if st.get('status_str') == 'error':
                msg = ' '.join(str(m[1].get('exception_message', '')) for m in st.get('messages') or [] if isinstance(m, list) and len(m) > 1 and m[0] == 'execution_error' and isinstance(m[1], dict))
                raise RuntimeError('ComfyUI failed: %s' % (msg or 'error')[:300])
            if st.get('completed') or st.get('status_str') == 'success':
                for out in (e.get('outputs') or {}).values():
                    for key, lst in ((out or {}).items() if (want3d or wantfile) else [('images', (out or {}).get('images'))]):
                        for im in (lst if isinstance(lst, list) else []):
                            if wantfile and isinstance(im, str) and im.lower().endswith(exts) and not os.path.isabs(im) and '..' not in im:
                                im = {'filename': os.path.basename(im), 'subfolder': os.path.dirname(im).replace('\\', '/'), 'type': 'output'}   # v2.9.7: nodes that report a plain output file name (UniRig's FBX)
                            fn = str((im or {}).get('filename') or '') if isinstance(im, dict) else ''
                            if wantfile and not fn.lower().endswith(exts): continue
                            if fn and (not want3d or fn.lower().endswith('.glb')) and im.get('type', 'output') == 'output': img = im; break
                        if img: break
                    if img: break
                break
        if not img: raise RuntimeError('No %s after %d min.' % ('3D shape' if want3d else 'file' if wantfile else 'picture', (time.time() - t0) // 60))
        if wantfile:
            DRAW['step'] = 'sending it to Local-Brain'
            q = urllib.parse.urlencode({'filename': img['filename'], 'subfolder': img.get('subfolder', ''), 'type': 'output'})
            with NOPROXY.open(comfy_base(r) + '/view?' + q, timeout=300) as fh: data = fh.read()
            if len(data) > 90 * 1048576: raise RuntimeError('the file is too big to send (%d MB)' % (len(data) // 1048576))
            secs = round(time.time() - t0)
            pic_upload({'id': ini('id'), 'job': job, 'name': name, 'seconds': secs, 'filename': os.path.basename(img['filename']), 'file': base64.b64encode(data).decode('ascii')})
            DRAW['done'] += 1
            log('jobs: %s made in %d s and sent (%s, %d KB)' % (name or job, secs, img['filename'], len(data) // 1024))
            return 'made %s in %d s' % (name or job, secs)
        if want3d:
            DRAW['step'] = 'sending the shape to Local-Brain'
            q = urllib.parse.urlencode({'filename': img['filename'], 'subfolder': img.get('subfolder', ''), 'type': 'output'})
            with NOPROXY.open(comfy_base(r) + '/view?' + q, timeout=300) as fh: glb = fh.read()
            if glb[:4] != b'glTF': raise RuntimeError('ComfyUI did not return a .glb file.')
            secs = round(time.time() - t0)
            pic_upload({'id': ini('id'), 'job': job, 'name': name, 'seconds': secs, 'glb': base64.b64encode(glb).decode('ascii')})
            DRAW['done'] += 1
            log('pictures: 3D shape %s made in %d s and sent (%d KB)' % (name or job, secs, len(glb) // 1024))
            return 'made the 3D shape of %s in %d s' % (name or job, secs)
        DRAW['step'] = 'sending it to Local-Brain'
        q = urllib.parse.urlencode({'filename': img['filename'], 'subfolder': img.get('subfolder', ''), 'type': 'output'})
        with NOPROXY.open(comfy_base(r) + '/view?' + q, timeout=60) as fh: png = fh.read()
        if png[:8] != b'\x89PNG\r\n\x1a\n': raise RuntimeError('ComfyUI did not return a PNG.')
        secs = round(time.time() - t0)
        pic_upload({'id': ini('id'), 'job': job, 'name': name, 'seconds': secs, 'png': base64.b64encode(png).decode('ascii')})
        DRAW['done'] += 1
        log('pictures: %s drawn in %d s and sent' % (name or job, secs))
        return 'drew %s in %d s' % (name or job, secs)
    except Exception as e:
        log('pictures: %s failed: %s' % (name or job, e))
        if DRAW.get('comfy_pid'): comfy_cancel(DRAW['comfy_r'], DRAW['comfy_pid'])      # 2.10.3: don't leave it running
        try: pic_upload({'id': ini('id'), 'job': job, 'name': name, 'error': str(e)[:300]})
        except Exception: pass
        raise
    finally:
        DRAW['comfy_pid'] = ''; DRAW['comfy_r'] = None
        if args.get('comfy') == '3d': comfy3d_stop()
        DRAW.update(job='', name='', step='', last_end=time.time(), keep_chat=False); _PAUSE['at'] = 0
def pic_upload(body):
    if not HUB['addr']: raise RuntimeError('Local-Brain is not linked.')
    data = json.dumps(body).encode()
    req = urllib.request.Request(hub_url(HUB['addr'], '/neuron/picture'), data=data, headers={'Content-Type': 'application/json', 'User-Agent': 'Neuron/' + VERSION})
    last = None
    for i in range(4):                                # Wi-Fi hiccups: try a few times
        try:
            with NOPROXY.open(req, timeout=300) as fh: return json.loads(fh.read().decode('utf-8') or '{}')
        except urllib.error.HTTPError as e:
            raise RuntimeError('Local-Brain refused the picture: %s' % e.read().decode('utf-8', 'replace')[:200])
        except Exception as e: last = e; time.sleep(5 * (i + 1))
    raise RuntimeError('Could not send the picture to Local-Brain: %s' % last)
def pic_state():
    if not pic_role(): return None
    return {'job': DRAW['job'], 'name': DRAW['name'], 'step': DRAW['step'], 'secs': round(time.time() - DRAW['since']) if DRAW['job'] else None, 'done': DRAW['done']}

# ----------------------------------------------------------------------------- Handoffs (2.12, Nov 26)
# This PC keeps one HANDOFF.md (C:\Claude Handoffs\<PC-NAME>\HANDOFF.md; neuron.ini handoff_dir to move it): notes a Claude chat
# or Local-Brain leaves so the next chat can carry on. Each heartbeat carries its fingerprint; when Local-Brain's copy is out of
# date the reply says handoff_send and the file is posted to the node door (/neuron/x/handoff). Local-Brain writes an entry
# with the signed command handoff_save; the Handoffs tab writes here directly. Only this one file is ever written.
HO_PC = re.sub(r'[^A-Za-z0-9_-]', '', (os.environ.get('COMPUTERNAME') or platform.node() or 'PC')).upper()[:40] or 'PC'
HO_MAX = 512 * 1024
HO_STATUSES = ('in progress', 'done', 'parked')
HO_HEAD_RE = re.compile(r'^##\s+(\d{4}-\d{2}-\d{2})(?:[ T](\d{1,2}:\d{2}))?\s*[:\-\u2013\u2014]\s*(.+?)\s*$')
HOS = {'sending': False, 'sum': None, 'mt': None, 'sent': '', 'error': '', 'lock': threading.Lock()}
def ho_file(): return J(ini('handoff_dir') or r'C:\Claude Handoffs', HO_PC, 'HANDOFF.md')
def ho_read():
    try:
        with open(ho_file(), encoding='utf-8-sig', errors='replace') as f: return f.read(HO_MAX + 1)[:HO_MAX]
    except OSError: return None
def ho_write(text):
    p = ho_file(); os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + '.tmp', 'w', encoding='utf-8', newline='\n') as f: f.write(text)
    os.replace(p + '.tmp', p); HOS['mt'] = None
def ho_parse(text):
    out, cur = [], None
    for line in (text or '').splitlines():
        m = HO_HEAD_RE.match(line)
        if m:
            cur = {'date': m.group(1), 'time': m.group(2) or '', 'title': m.group(3), 'lines': [line]}; out.append(cur); continue
        if line.startswith('## ') or line.startswith('# '): cur = None; continue
        if cur is not None: cur['lines'].append(line)
    for e in out:
        while e['lines'] and e['lines'][-1].strip() in ('', '---'): e['lines'].pop()
        e['md'] = '\n'.join(e.pop('lines'))
        m = re.search(r'(?im)^\*\*Status:\*\*\s*(.+)$', e['md']); e['status'] = m.group(1).strip() if m else ''
        m = re.search(r'(?im)^\*\*Resume prompt:\*\*\s*(.+)$', e['md']); e['resume'] = m.group(1).strip() if m else ''
    return out
def ho_render(entries):
    idx = '\n'.join('- %s: %s%s' % (e['date'], e['title'], ' (%s)' % e['status'] if e.get('status') else '') for e in entries)
    return '# Handoffs: %s\n\n## Index\n%s\n\n---\n\n%s\n' % (HO_PC, idx, '\n\n---\n\n'.join(e['md'] for e in entries))
def _ho_block(label, v):
    if isinstance(v, (list, tuple)): v = '\n'.join('- %s' % str(x).strip() for x in v if str(x).strip())
    v = str(v or '').strip()
    if not v: return ''
    return '**%s:**\n%s\n' % (label, v) if '\n' in v or v.startswith('- ') or re.match(r'^\d+\.', v) else '**%s:** %s\n' % (label, v)
def ho_save(a):
    a = a if isinstance(a, dict) else {}
    title = re.sub(r'[\r\n#]+', ' ', str(a.get('title') or '')).strip()[:120]
    if not title: raise RuntimeError('give the entry a title (the project or chat)')
    status = str(a.get('status') or 'in progress').strip().lower()
    if status not in HO_STATUSES: status = 'in progress'
    md = '## %s: %s\n**Status:** %s\n' % (time.strftime('%Y-%m-%d %H:%M'), title, status)
    for label, key in (('Where things are', 'where'), ('Done so far', 'done'), ('Next steps', 'next'), ('Gotchas / decisions', 'gotchas'), ('Resume prompt', 'resume')):
        md += _ho_block(label, a.get(key))
    if re.search(r'(?i)(api[_ -]?key|password|passwd|secret|token)\s*[:=]\s*\S{6,}', md): raise RuntimeError('that looks like it holds a key or password; handoffs never keep those')
    if len(md) > 24000: raise RuntimeError('that entry is too long (24 000 characters at most)')
    with HOS['lock']:
        rest = [e for e in ho_parse(ho_read() or '') if e['title'].strip().lower() != title.lower()]
        ho_write(ho_render(ho_parse(md.rstrip('\n')) + rest))
    log('handoff saved: %s (%s)' % (title, status))
    return {'ok': True, 'pc': HO_PC, 'title': title, 'message': 'Saved to %s' % ho_file()}
def ho_sum():
    """the fingerprint sent with every heartbeat (the file is only read again when its date changes)"""
    try:
        p = ho_file()
        if not os.path.isfile(p): ho_write(ho_render([]))
        mt = os.path.getmtime(p)
        if HOS['mt'] != mt or not HOS['sum']:
            t = ho_read() or ''
            HOS['sum'] = {'pc': HO_PC, 'sha': hashlib.sha256(t.encode('utf-8')).hexdigest()[:16], 'size': len(t), 'n': len(ho_parse(t)),
                          'at': time.strftime('%Y-%m-%d %H:%M', time.localtime(mt))}
            HOS['mt'] = mt
        return HOS['sum']
    except Exception as e:
        HOS['error'] = str(e)[:160]; return {'pc': HO_PC, 'error': HOS['error']}
def ho_upload():
    HOS['sending'] = True
    try:
        t = ho_read()
        if t is None or not HUB.get('addr'): return
        req = urllib.request.Request(hub_url(HUB['addr'], '/neuron/x/handoff'), data=json.dumps({'text': t}).encode('utf-8'),
                                     headers={'Content-Type': 'application/json', 'User-Agent': 'Neuron/' + VERSION, 'X-Neuron-Id': ini('id')})
        with NOPROXY.open(req, timeout=30) as r: r.read()
        HOS['sent'] = time.strftime('%H:%M:%S'); HOS['error'] = ''
    except Exception as e: HOS['error'] = 'sending to Local-Brain: %s' % str(e)[:140]
    finally: HOS['sending'] = False
def ho_ui_state():
    """the Handoffs tab: this PC's file, and every PC's list from Local-Brain (through the node relay)"""
    es = ho_parse(ho_read() or '')
    out = {'pc': HO_PC, 'file': ho_file(), 'entries': [{k: e[k] for k in ('date', 'time', 'title', 'status', 'resume', 'md')} for e in es],
           'statuses': list(HO_STATUSES), 'sent': HOS['sent'], 'problem': HOS['error'], 'hub': None, 'hub_error': ''}
    if HUB.get('addr'):
        try:
            env = json.dumps({'method': 'GET', 'path': '/api/x/handoffs'}).encode('utf-8')
            req = urllib.request.Request(hub_url(HUB['addr'], '/neuron/x/panel'), data=env, headers={'Content-Type': 'application/json', 'User-Agent': 'Neuron/' + VERSION, 'X-Neuron-Id': ini('id')})
            with NOPROXY.open(req, timeout=8) as r: out['hub'] = json.loads(r.read().decode('utf-8') or '{}')
        except Exception as e: out['hub_error'] = str(e)[:140]
    else: out['hub_error'] = 'not linked to Local-Brain'
    return out

# ----------------------------------------------------------------------------- the hub link
HUB = {'addr': '', 'state': 'looking', 'name': '', 'last_ok': 0.0, 'last_try': 0.0, 'error': '', 'accepted': None, 'beat_s': 5, 'stats': {}, 'rtt': []}
RESULTS = []        # results of hub commands, sent with the next beat

def hub_port():
    try: return int(ini('hub_port') or HUB_PORT)          # E4/E5: a test hub on another port pair
    except ValueError: return HUB_PORT
def hub_url(addr, path): return 'http://%s:%d%s' % (addr, hub_port(), path)
def hub_ping(addr):
    try:
        j = http_json(hub_url(addr, '/neuron/ping'), timeout=3)
        return j.get('hub') or addr if isinstance(j, dict) and j.get('v') else None
    except Exception: return None
def hub_discover():
    """UDP broadcast "NEURON?" on 8191; Local-Brain answers "LOCALBRAIN 8191". Returns the answering address."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1); s.settimeout(2.0)
        s.sendto(b'NEURON?', ('255.255.255.255', hub_port()))
        t0 = time.time()
        while time.time() - t0 < 2.5:
            try: data, (ip, _) = s.recvfrom(256)
            except socket.timeout: break
            if data.startswith(b'LOCALBRAIN'): return ip
    except OSError: pass
    finally: s.close()
    return None
def via_tailscale(ip):
    """2.11: is this a Tailscale address (100.64.0.0/10)? Then the hub is reached through Tailscale (this PC may be off-site)"""
    try: a, b = [int(x) for x in str(ip or '').split('.')[:2]]
    except ValueError: return False
    return a == 100 and 64 <= b <= 127
def hub_find():
    """returns Local-Brain's IP address. A name (the hub PC's name) is looked up once here, not on every heartbeat:
    name lookups on a home network can take seconds each time."""
    for cand in [ini('hub')] + HUB_NAMES:
        if cand and hub_ping(cand):
            try: return socket.gethostbyname(cand)
            except OSError: return cand
    ip = hub_discover()
    if ip and hub_ping(ip): return ip
    return None

# ----------------------------------------------------------------------------- updates from Local-Brain
# Local-Brain keeps the master copy of Neuron. Its heartbeat reply names the current version and fingerprint; when
# ours differs, we fetch its file list, compare with our own files, and - when Local-Brain says go (we are idle) -
# download the whole set, check every file, test-compile neuron.py, and hand over to a small helper that swaps the
# files (old ones kept in _prev) and starts Neuron again. Our neuron.ini, logs and Python are never touched.
UPD = {'state': '', 'note': '', 'sha': '', 'checked': '', 'busy': False, 'fail_at': 0.0, 'at': ''}
def ver_tuple(v):
    try: return tuple(int(x) for x in re.findall(r'\d+', str(v or '0')))
    except ValueError: return (0,)
def upd_set(state, note=''):
    UPD.update(state=state, note=note[:200], at=time.strftime('%H:%M:%S'))
    if state not in ('up to date', 'checking'): log('update: %s%s' % (state, (' - ' + note) if note else ''))
def file_sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 16), b''): h.update(chunk)
    return h.hexdigest()
def upd_differs(man):
    out = []
    for rel, sha in man.items():
        p = J(HERE, *rel.split('/'))
        try:
            if not os.path.isfile(p) or file_sha(p) != sha: out.append(rel)
        except OSError: out.append(rel)
    return out
def upd_safe(rel):
    parts = rel.split('/')
    return rel and not rel.startswith('/') and '..' not in parts and ':' not in rel and parts[0] not in ('logs', 'python', '_update', '_prev') and parts[-1] not in ('neuron.ini', 'hub_pub.pending.json')
def upd_check(offer):
    try:
        UPD['busy'] = True
        sha = str(offer.get('sha') or '')
        if ver_tuple(offer.get('version')) < ver_tuple(VERSION):
            # Local-Brain holds an older Neuron than this one (copy the new Neuron folder to the Dell): never go backwards
            UPD.update(checked=sha); upd_set('kept newer', 'Local-Brain offers %s, this is %s: copy the new Neuron to the Dell' % (offer.get('version'), VERSION)); return
        if UPD['checked'] != sha:
            man = http_json(hub_url(HUB['addr'], '/neuron/manifest'), timeout=15)
            files = man.get('files') if isinstance(man, dict) else None
            if not isinstance(files, dict) or not files: raise RuntimeError('Local-Brain sent no file list')
            if not hub_pub(): raise RuntimeError('not paired yet: updates come only from a hub whose key this PC has pinned')       # E4: no unsigned updates
            if not sig_ok(json.dumps(files, sort_keys=True, separators=(',', ':')).encode('utf-8'), man.get('sig')):
                raise RuntimeError('the update is not signed with Local-Brain\'s key: refused (if the Dell made a new key, run Update-Neuron.bat from the stick)')
            # 2.10.4 (audit A35): the version is signed together with the files, so an old signed package can't be passed off as new
            vbody = json.dumps({'files': files, 'version': str(man.get('version') or '')}, sort_keys=True, separators=(',', ':')).encode('utf-8')
            if not sig_ok(vbody, man.get('vsig')): raise RuntimeError('the update\'s version is not signed (Local-Brain older than Nov 23?): refused')
            if ver_tuple(man.get('version')) < ver_tuple(VERSION):
                UPD.update(checked=sha); upd_set('kept newer', 'the signed package is %s, this is %s' % (man.get('version'), VERSION)); return
            bad = [r for r in files if not upd_safe(r)]
            if bad: raise RuntimeError('refused unsafe file names: %s' % ', '.join(bad[:3]))
            diff = upd_differs(files)
            if not diff:
                UPD.update(checked=sha, sha=sha); upd_set('up to date', 'version %s' % offer.get('version')); return
            UPD['want'] = (sha, files, diff)
        sha, files, diff = UPD.get('want') or (sha, {}, [])
        if not offer.get('go'):
            UPD['checked'] = sha
            upd_set('update ready', '%s: %d file(s) differ; waits until Local-Brain says go' % (offer.get('version'), len(diff))); return
        upd_apply(offer, files, diff)
    except Exception as e:
        UPD['fail_at'] = time.time(); UPD['checked'] = ''; upd_set('failed', str(e))
    finally:
        UPD['busy'] = False
def upd_apply(offer, files, diff):
    upd_set('downloading', '%s (%d file(s) differ)' % (offer.get('version'), len(diff)))
    req = urllib.request.Request(hub_url(HUB['addr'], '/neuron/bundle'), headers={'User-Agent': 'Neuron/' + VERSION})
    with NOPROXY.open(req, timeout=60) as r: data = r.read(30 * 1024 * 1024)
    stage = J(HERE, '_update', 'new')
    shutil.rmtree(J(HERE, '_update'), ignore_errors=True); os.makedirs(stage, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = [i.filename for i in z.infolist() if not i.is_dir()]
        if sorted(names) != sorted(files): raise RuntimeError('the package does not match its file list')
        for rel in names:
            if not upd_safe(rel): raise RuntimeError('unsafe file name in the package: %s' % rel)
            blob = z.read(rel)
            if hashlib.sha256(blob).hexdigest() != files[rel]: raise RuntimeError('%s is damaged (fingerprint differs)' % rel)
            dst = J(stage, *rel.split('/')); os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, 'wb') as f: f.write(blob)
    with open(J(stage, 'neuron.py'), encoding='utf-8') as f: compile(f.read(), 'neuron.py', 'exec')     # never install code that cannot run
    helper = J(HERE, '_update', 'apply.py')
    with open(helper, 'w', encoding='utf-8') as f: f.write(UPD_HELPER)
    flags = (0x00000008 | 0x00000200 | 0x08000000) if WIN else 0        # detached, own group, no console
    exe = sys.executable
    if WIN and exe.lower().endswith('pythonw.exe') and os.path.isfile(exe[:-5] + '.exe'): exe = exe[:-5] + '.exe'
    subprocess.Popen([exe, helper, HERE, str(UI_PORT), str(os.getpid())], cwd=J(HERE, '_update'), creationflags=flags, close_fds=True)
    upd_set('restarting', 'installing %s; back in a few seconds' % offer.get('version'))
    UPD['restart'] = True                                    # the next heartbeat says so, then we close
    def _close_soon():                                       # 2.10.4 (audit A36): ...or after 10 s anyway (a lost link used to keep the
        time.sleep(10); log('closing for the update'); os._exit(0)      # old Neuron running while the helper copied files under it)
    threading.Thread(target=_close_soon, daemon=True).start()
UPD_HELPER = r"""
# written by Neuron: swaps in the new files once Neuron has closed, then starts it again (no window)
import os, sys, time, shutil, socket, subprocess
here, port, pid = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
new, prev = os.path.join(here, '_update', 'new'), os.path.join(here, '_prev')
logf = os.path.join(here, 'logs', 'update.log')
def L(m):
    try:
        with open(logf, 'a', encoding='utf-8') as f: f.write(time.strftime('%m-%d %H:%M:%S') + '  ' + m + '\n')
    except OSError: pass
def up():
    try: socket.create_connection(('127.0.0.1', port), 1).close(); return True
    except OSError: return False
def wait_pid(p, secs):
    # 2.10.4 (audit A36): wait for the old Neuron PROCESS to end (not only its window port)
    try:
        import ctypes
        k = ctypes.windll.kernel32; h = k.OpenProcess(0x00100000, False, p)
        if not h: return True
        r = k.WaitForSingleObject(h, int(secs * 1000)); k.CloseHandle(h); return r == 0
    except Exception: return True
wait_pid(pid, 120)
for _ in range(60):
    if not up(): break
    time.sleep(0.5)
time.sleep(1.5)
L('Neuron closed; installing')
try:
    shutil.rmtree(prev, ignore_errors=True)
    for d, _, names in os.walk(new):
        for nm in names:
            src = os.path.join(d, nm); rel = os.path.relpath(src, new); dst = os.path.join(here, rel)
            if os.path.isfile(dst):
                os.makedirs(os.path.dirname(os.path.join(prev, rel)), exist_ok=True); shutil.copy2(dst, os.path.join(prev, rel))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            for i in range(10):
                try: shutil.copy2(src, dst + '.new'); os.replace(dst + '.new', dst); break      # 2.10.4 (audit A37): never half a file
                except OSError: time.sleep(0.5)
            else: raise OSError('could not replace ' + rel)
    L('installed; old files kept in _prev')
except Exception as e:
    L('INSTALL FAILED: %r - putting the old files back' % e)
    for d, _, names in os.walk(prev):
        for nm in names:
            src = os.path.join(d, nm)
            try: shutil.copy2(src, os.path.join(here, os.path.relpath(src, prev)))
            except OSError: pass
ps1 = os.path.join(here, 'Neuron.ps1')
def start():
    subprocess.Popen(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', ps1, '-NoWindow'],
                     cwd=here, creationflags=0x08000000)
start()
L('started Neuron again')
# 2.10.4 (audit A37): the new Neuron must answer within 90 s, else the old files go back and it is started again
for _ in range(90):
    if up(): L('the new Neuron answers'); break
    time.sleep(1)
else:
    if os.path.isdir(prev):
        L('the new Neuron did not come up in 90 s - putting the old files back')
        for d, _, names in os.walk(prev):
            for nm in names:
                src = os.path.join(d, nm); dst = os.path.join(here, os.path.relpath(src, prev))
                try: shutil.copy2(src, dst + '.new'); os.replace(dst + '.new', dst)
                except OSError as e: L('could not put back %s: %r' % (dst, e))
        start(); L('started the old Neuron again')
"""

def beat_body():
    pf = pagefile_gb()                  # 2.10.4 (audit A42): may run PowerShell for up to 20 s - not while holding the lock everything else needs
    with LOCK:
        roles = [{'role': r['role'], 'engine': r['engine'], 'port': r['port'], 'path': r['path'], 'models': r['models'][:20], 'state': r['state'],
                  'busy': False, 'ctx': r['ctx'], 'hints': r.get('hints') or {}, 'max_jobs': r['cfg'].get('max_jobs', 1)} for r in ROLES]
        res = RESULTS[:]; RESULTS.clear()
        hw = {'cpu_temp': HW['cpu_temp'], 'temp_src': HW['temp_src'], 'cpu': HW['cpu'], 'ram_used': HW['ram_used'], 'ram_total': HW['ram_total'], 'battery': HW['battery'], 'on_battery': HW['on_battery'], 'ac': HW['ac'],
              'gpus': [{k: g.get(k) for k in ('name', 'temp', 'util', 'mem', 'mem_total', 'watts', 'limit', 'fan')} for g in HW['gpus']],
              'net_down': HW['net_down'], 'net_up': HW['net_up'], 'disks': HW['disks'][:8], 'uptime_h': HW['uptime_h'], 'cpu_name': HW['cpu_name'],
              'pagefile_gb': pf, 'ram_gb': HW['ram_total']}        # E4: for the hub's routing (14B video needs a big page file)
        hw['power'] = power_now(dict(HW), _ini_num('idle_watts'), _ini_num('cpu_watts'))      # 2.14
    extra = plugin_call('status')
    return {'v': 1, 'id': ini('id'), 'name': ini('name'), 'neuron': VERSION, 'os': platform.platform(terse=True), 'arch': os.environ.get('PROCESSOR_ARCHITECTURE') or platform.machine(),
            'profile': PROFILE['name'], 'profile_title': PROFILE['data'].get('title', ''), 'work_on_battery': bool(PROFILE['data'].get('work_on_battery')),
            'roles': roles, 'hw': hw, 'actions': hub_actions(), 'results': res, 'extra': _with_watch(extra), 'net': net_sum(),
            'upd': {k: UPD.get(k, '') for k in ('state', 'note', 'sha', 'at')}, 'pic': pic_state(), 'cluster': want_cluster(), 'pause_why': _PAUSE['why'][:120], 'apps': [a for a in APPS['list'] if a.get('pid') not in WORK['folded']][:10], 'elevated': is_elevated(),
            'work': [dict(j, secs=max(0, int(time.time() - j['since']))) for j in WORK['jobs']], 'work_also': WORK['also'], 'work_services': WORK['services'],       # 2.16: everything that runs (a helper folded into a job is not also an app)
            'link': {'beat_every': beat_every(), 'slow': link_slow()}, 'access': access_sum(), 'pair': pair_state(),
            'tags': [str(t)[:20] for t in (PROFILE['data'].get('tags') or [])][:12], 'help': help_sum(), 'handoff': ho_sum(), 'screens': screens_sum(),
            'os_arch': (os.environ.get('PROCESSOR_ARCHITEW6432') or os.environ.get('PROCESSOR_ARCHITECTURE') or platform.machine()).lower()}
# v2.1: links with lost or slow packets (a PC behind two access points and a Wi-Fi mesh): the heartbeat is gzipped both
# ways (fewer packets to lose), its timeout grows with the link's own round trip, a failed beat is retried once before
# the hub counts as lost, the full Cluster view is only fetched while this window is open (or every 6th beat), and on a
# slow link the heartbeat slows down to every 15 s and tells Local-Brain so (it then waits 3 missed beats before it
# shows the PC as offline). net_test (ping with "don't fragment" at falling sizes) finds a packet-size black hole.
UI_SEEN = {'t': 0.0}
BEAT_N = {'n': 0}
def link_slow():
    h = [x for x in (HUB.get('rtt') or [])[-6:] if x is not None]
    return bool(h) and sum(h) / len(h) > 1500
def beat_every():
    return max(HUB.get('beat_s') or 5, 15 if link_slow() else 0)
def beat_timeout():
    h = [x for x in (HUB.get('rtt') or [])[-12:] if x is not None]
    return min(45.0, max(8.0, 3.0 * (max(h) / 1000.0 if h else 0)))
def hub_post_json(url, body, timeout):
    raw = json.dumps(body).encode('utf-8'); hdr = {'Content-Type': 'application/json', 'User-Agent': 'Neuron/' + VERSION, 'Accept-Encoding': 'gzip'}
    if len(raw) > 1200: raw = gzip.compress(raw, 6); hdr['Content-Encoding'] = 'gzip'
    req = urllib.request.Request(url, data=raw, headers=hdr)
    with NOPROXY.open(req, timeout=timeout) as r:
        data = r.read()
        if (r.headers.get('Content-Encoding') or '').lower() == 'gzip': data = gzip.decompress(data)
        return json.loads(data.decode('utf-8') or '{}')
def want_cluster():
    BEAT_N['n'] += 1
    return time.time() - UI_SEEN['t'] < 60 or BEAT_N['n'] % 6 == 1
def net_sum():
    h = [x for x in (HUB.get('rtt') or [])[-12:] if x is not None]         # the last minute or so
    return {'hub_ms': h[-1] if h else None, 'hub_avg': round(sum(h) / len(h), 1) if h else None, 'hub_max': max(h) if h else None}

def beat_loop():
    while True:
        wait = HUB.get('beat_s') or 5
        try:
            if not HUB['addr']:
                HUB['state'] = 'looking'; HUB['last_try'] = time.time()
                a = hub_find()
                if not a:
                    HUB['error'] = 'No Local-Brain found yet (tried %s and a network search).' % ', '.join(x for x in [ini('hub')] + HUB_NAMES if x)
                    if time.time() - HUB.get('miss_logged', 0) > 60: HUB['miss_logged'] = time.time(); log(HUB['error'])
                    _safe(watch_on_miss)                            # 2.15: house runner
                    time.sleep(10); continue
                if not re.match(r'^\d+\.\d+\.\d+\.\d+$', a):      # v2.6.3: found by name: look it up once.
                    try:                                            # Windows name lookups (LLMNR/NetBIOS) can stall for many seconds,
                        ip = socket.getaddrinfo(a, None, socket.AF_INET)[0][4][0]   # and doing one on every heartbeat made the PC
                        log('found Local-Brain at %s (%s)%s' % (a, ip, ' over Tailscale' if via_tailscale(ip) else '')); a = ip          # drop out of the cluster every minute or so
                    except OSError: log('found Local-Brain at %s (could not turn the name into an address)' % a)
                else: log('found Local-Brain at %s%s' % (a, ' over Tailscale' if via_tailscale(a) else ''))
                HUB['addr'] = a; HUB['error'] = ''
            if not hub_pub(): pair_fetch()
            body = beat_body()
            j = None; err = None
            for attempt in (1, 2):                                  # v2.1: one quick retry before the hub counts as lost
                try:
                    t_send = time.perf_counter()
                    j = hub_post_json(hub_url(HUB['addr'], '/neuron/beat'), body, beat_timeout())
                    HUB['rtt'] = (HUB['rtt'] + [round((time.perf_counter() - t_send) * 1000, 1)])[-150:]   # heartbeat round trip, ms
                    break
                except Exception as e:
                    err = e
                    if attempt == 1: time.sleep(2)
            if j is None:
                with LOCK: RESULTS[:0] = body['results']             # not delivered: send again next time
                raise err
            try: pair_pin(j) if not hub_pub() else None                  # E4
            except Exception as e: log('pairing: %s' % e)
            HUB.update(last_ok=time.time(), state='linked' if j.get('accepted', True) else 'waiting', name=str(j.get('hub') or '')[:60],
                       accepted=j.get('accepted', True), error='', stats=j.get('stats') if isinstance(j.get('stats'), dict) else {},
                       cluster=j.get('cluster') if isinstance(j.get('cluster'), dict) else None, cluster_at=time.time() if isinstance(j.get('cluster'), dict) else HUB.get('cluster_at', 0))
            try: HUB['beat_s'] = max(2, min(30, int(j.get('beat_s') or 5)))
            except (TypeError, ValueError): pass
            _safe(watch_on_reply, j)                                     # 2.15: house runner (hub health, acks, chores, "back")
            st = HUB['stats'].get('roles') or {}
            with LOCK:
                for r in ROLES:
                    s = st.get(r['role']) or {}
                    if s: r.update(served=s.get('served', r['served']), last_used=s.get('last_used', r['last_used']), tps=s.get('tps', r['tps']), live=bool(s.get('live')), best=s.get('best'))
            if UPD.get('restart'):
                log('closing for the update (the helper starts Neuron again)'); time.sleep(0.3); os._exit(0)
            offer = j.get('update')
            if isinstance(offer, dict) and offer.get('sha') and not UPD['busy'] and time.time() - UPD['fail_at'] > 600 \
                    and (UPD['checked'] != offer['sha'] or offer.get('go') and UPD['state'] == 'update ready'):
                threading.Thread(target=upd_check, args=(offer,), daemon=True).start()
            for cmd in (j.get('commands') or [])[:10]:
                if not isinstance(cmd, dict): continue
                threading.Thread(target=run_hub_cmd, args=(cmd,), daemon=True).start()
            if j.get('handoff_send') and not HOS['sending']:            # 2.12: Local-Brain's copy of HANDOFF.md is out of date
                threading.Thread(target=ho_upload, daemon=True).start()
        except Exception as e:
            if HUB['state'] != 'lost': log('lost Local-Brain at %s: %s' % (HUB['addr'], str(e)[:120]))
            HUB['state'] = 'lost'; HUB['error'] = str(e)[:160]
            _safe(watch_on_miss)                                         # 2.15: house runner
            # look for it again only after 3 minutes: a network search does not cross access points, and the saved address still works
            if time.time() - HUB['last_ok'] > 180: HUB['addr'] = ''
            wait = 5
        else:
            wait = beat_every()
        time.sleep(wait)
# ----------------------------------------------------------------------------- house runner (2.15, Nov 30)
# neuron.ini house_runner = yes makes this PC keep an eye on the hub (Local-Brain's PLAN-house-runners.md, hub part
# parts\89zzzzzzz_house.py). It WATCHES ONLY: no restart, no scripts toward the hub. Local-Brain then gives it no other jobs.
#   - The hub counts as down after 3 missed heartbeats in a row AND no answer for 3 x watch_every_s (default 60 s, so 3 min:
#     a panel restart does not alarm) WHILE the router answers. Router silent too = this PC's own network: no alarm.
#     The Dell still answers ping -> "panel" down, no ping either -> "dell" down.
#   - One alarm per outage (this window + a Windows notice) and one "back" notice. Only the panel / Dell counts
#     (house.health.alarm_for). Quiet hours (house.health.quiet, else neuron.ini watch_quiet, default 23:00-07:00): the alarm
#     waits; at the end of quiet hours one notice says "still down since ..." or "was down from ... to ...".
#   - Outages are kept in logs\house-watch.json and sent as extra.watch.outages with the heartbeats after the hub is back;
#     each one the hub acks (house.ack) is dropped.
#   - Chores for the hub (house.chores): ping every Neuron, read the cluster share's free space, every chores.every_s.
WATCH_FILE = J(LOG_DIR, 'house-watch.json')
WATCH_QUIET_DEFAULT = '23:00-07:00'
WATCH = {'misses': 0, 'down': None, 'outages': [], 'held': [], 'health': None, 'health_at': 0.0, 'chores': None, 'chores_res': None,
         'chores_at': 0.0, 'alarm': '', 'alarm_at': '', 'note': '', 'hub_ip': '', 'gw': '', 'gw_at': 0.0, 'loaded': False,
         'started': time.time(), 'was_quiet': False, 'busy': False}
WATCH_LOCK = threading.RLock()
_WATCH_TIME_RE = re.compile(r'^([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)$')


def watch_on(): return ini('house_runner', 'no').lower() in ('yes', 'true', '1', 'on')
def watch_every():
    try: return max(10, min(600, int(ini('watch_every_s', '60') or 60)))
    except ValueError: return 60
def _wstamp(t=None): return time.strftime('%Y-%m-%d %H:%M', time.localtime(t or time.time()))


def watch_load():
    if WATCH['loaded']: return
    try:
        d = json.load(open(WATCH_FILE, encoding='utf-8'))
        WATCH['outages'] = [o for o in d.get('outages') or [] if isinstance(o, dict) and o.get('from')][-50:]
        WATCH['held'] = [str(x)[:200] for x in d.get('held') or []][-20:]
        if isinstance(d.get('down'), dict) and d['down'].get('from'): WATCH['down'] = d['down']
        WATCH['hub_ip'] = str(d.get('hub_ip') or '')[:64]
    except (OSError, ValueError): pass
    WATCH['loaded'] = True
def watch_save():
    try:
        os.makedirs(LOG_DIR, exist_ok=True); tmp = WATCH_FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump({'outages': WATCH['outages'][-50:], 'held': WATCH['held'][-20:], 'down': WATCH['down'], 'hub_ip': WATCH['hub_ip']}, f, indent=1)
        os.replace(tmp, WATCH_FILE)
    except OSError as e: log('house runner: could not save %s: %s' % (WATCH_FILE, e))


def watch_quiet():
    q = str(((WATCH.get('health') or {}).get('quiet')) or ini('watch_quiet', '') or WATCH_QUIET_DEFAULT).strip()
    return q if _WATCH_TIME_RE.match(q) else WATCH_QUIET_DEFAULT
def in_quiet(t=None):
    m = _WATCH_TIME_RE.match(watch_quiet()); lt = time.localtime(t or time.time())
    a, b, n = int(m.group(1)) * 60 + int(m.group(2)), int(m.group(3)) * 60 + int(m.group(4)), lt.tm_hour * 60 + lt.tm_min
    if a == b: return False
    return a <= n < b if a < b else (n >= a or n < b)


def default_gateway():
    """neuron.ini watch_router, else this PC's default gateway (route print), looked up every 10 minutes"""
    want = ini('watch_router', '')
    if want: return want
    if WATCH['gw'] and time.time() - WATCH['gw_at'] < 600: return WATCH['gw']
    gw = ''
    try:
        out = subprocess.run(['route', 'print', '-4', '0.0.0.0'], capture_output=True, text=True, timeout=10, creationflags=NOWIN).stdout if WIN else ''
        for line in out.splitlines():
            p = line.split()
            if len(p) >= 3 and p[0] == '0.0.0.0' and p[1] == '0.0.0.0' and re.match(r'^\d+\.\d+\.\d+\.\d+$', p[2]): gw = p[2]; break
    except Exception: pass
    WATCH['gw'], WATCH['gw_at'] = gw, time.time()
    return gw


def ping_ok(ip, ms=1500):
    """one ICMP ping; True only when a reply came back (Windows ping can exit 0 on 'destination host unreachable')"""
    if not ip or not re.match(r'^[\w.:-]{1,64}$', ip): return None
    try:
        r = subprocess.run(['ping', '-n' if WIN else '-c', '1', '-w' if WIN else '-W', str(ms if WIN else max(1, ms // 1000)), ip],
                           capture_output=True, text=True, timeout=ms / 1000.0 + 5, creationflags=NOWIN)
        return r.returncode == 0 and 'ttl=' in (r.stdout or '').lower()
    except Exception: return False


_TOAST_PS = r"""
$ErrorActionPreference = 'Stop'
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$x = New-Object Windows.Data.Xml.Dom.XmlDocument
$x.LoadXml('<toast><visual><binding template="ToastGeneric"><text></text><text></text></binding></visual></toast>')
$t = $x.GetElementsByTagName('text'); $t.Item(0).InnerText = $env:NEURON_TOAST_T; $t.Item(1).InnerText = $env:NEURON_TOAST_B
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show([Windows.UI.Notifications.ToastNotification]::new($x))
"""
def toast(title, body):
    """a Windows notice (the text goes in through the environment, never into the script)"""
    if not WIN: return False
    try:
        env = dict(os.environ, NEURON_TOAST_T=str(title)[:120], NEURON_TOAST_B=str(body)[:240])
        subprocess.Popen(['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command', _TOAST_PS], env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NOWIN)
        return True
    except Exception as e: log('house runner: Windows notice failed: %s' % e); return False


def watch_alarm(title, text):
    """one notice now, or held until the end of quiet hours"""
    with WATCH_LOCK:
        WATCH['alarm'], WATCH['alarm_at'] = text, _wstamp()
        if in_quiet():
            WATCH['held'].append(text); watch_save(); log('house runner (quiet hours, notice waits): %s' % text); return 'held'
    log('house runner: %s' % text); toast(title, text); return 'shown'


def _hub_word(what): return 'the Dell' if what == 'dell' else 'Local-Brain (the panel)'


def watch_on_miss():
    """called by beat_loop after each failed heartbeat (or failed search for the hub)"""
    if not watch_on(): return
    watch_load()
    with WATCH_LOCK:
        WATCH['misses'] += 1
        if WATCH['down'] or WATCH['busy']: return
        last = HUB.get('last_ok') or WATCH['started']
        if WATCH['misses'] < 3 or time.time() - last < 3 * watch_every(): return
        WATCH['busy'] = True
    try:
        gw = default_gateway(); router = ping_ok(gw) if gw else None
        if router is False:
            if WATCH['note'] != 'own network':
                WATCH['note'] = 'own network'; log('house runner: no answer from Local-Brain AND none from the router (%s): this PC\'s own network, no alarm' % gw)
            return
        dell = ping_ok(WATCH['hub_ip'] or HUB.get('addr') or '')
        what = 'panel' if dell else 'dell'
        with WATCH_LOCK:
            WATCH['note'] = ''
            WATCH['down'] = {'from': _wstamp(last), 'what': what, 'router': router}
            watch_save()
        watch_alarm('Local-Brain is down', '%s has not answered since %s%s.' % (_hub_word(what), time.strftime('%H:%M', time.localtime(last)),
                                                                                 ' (the Dell still answers ping)' if what == 'panel' else ' (no ping answer either)'))
    finally: WATCH['busy'] = False


def watch_on_reply(j):
    """called by beat_loop after each good heartbeat reply"""
    watch_load()
    h = j.get('house') if isinstance(j, dict) else None
    back = None
    with WATCH_LOCK:
        WATCH['misses'] = 0; WATCH['note'] = ''
        if HUB.get('addr') and HUB['addr'] != WATCH['hub_ip']: WATCH['hub_ip'] = HUB['addr']; watch_save()
        if isinstance(h, dict):
            if isinstance(h.get('health'), dict): WATCH['health'], WATCH['health_at'] = h['health'], time.time()
            if isinstance(h.get('chores'), dict): WATCH['chores'] = h['chores']
            ack = {str(x) for x in (h.get('ack') or []) if isinstance(x, str)}
            if ack and any(o['from'] in ack for o in WATCH['outages']):
                WATCH['outages'] = [o for o in WATCH['outages'] if o['from'] not in ack]; watch_save()
        if WATCH['down']:
            back = dict(WATCH['down'], to=_wstamp()); back.pop('router', None)
            WATCH['outages'].append(back); WATCH['down'] = None; watch_save()
    if back and watch_on():
        watch_alarm('Local-Brain is back', '%s is back (down from %s to %s).' % (_hub_word(back['what']), back['from'][11:], back['to'][11:]))


def watch_extra():
    """extra.watch for the heartbeat; None when this PC is not a house runner"""
    if not watch_on(): return None
    watch_load()
    with WATCH_LOCK:
        w = {'on': True, 'every_s': watch_every(), 'outages': [dict(o) for o in WATCH['outages'][-20:]]}
        if WATCH['chores_res']: w['chores'] = WATCH['chores_res']
    return w


def watch_chores():
    c = WATCH.get('chores') or {}
    pings = []
    for p in (c.get('ping') or [])[:20]:
        if not isinstance(p, dict) or not p.get('ip'): continue
        t0 = time.perf_counter(); okp = ping_ok(str(p['ip']))
        pings.append({'pc': str(p.get('pc') or p['ip'])[:40], 'ok': bool(okp), 'ms': round((time.perf_counter() - t0) * 1000) if okp else None})
    res = {'pings': pings}
    share = str(c.get('share') or '')
    if share.startswith('\\\\'):
        try: res['share_free_gb'] = round(shutil.disk_usage(share).free / 1e9, 1); res['share_ok'] = True
        except OSError: res['share_ok'] = False
    with WATCH_LOCK: WATCH['chores_res'], WATCH['chores_at'] = res, time.time()


def watch_tick():
    """every 15 s: quiet hours ending (the held notices go out as one), chores when due"""
    if not watch_on(): return
    watch_load()
    q = in_quiet(); notice = None
    with WATCH_LOCK:
        if WATCH['was_quiet'] and not q and WATCH['held']:
            n = len(WATCH['held'])
            notice = ('Local-Brain is still down', '%s has been down since %s.' % (_hub_word(WATCH['down']['what']), WATCH['down']['from'])) if WATCH['down'] \
                else ('Local-Brain overnight', 'While you slept: %s' % ' / '.join(WATCH['held'][-3:]) + (' (+%d more)' % (n - 3) if n > 3 else ''))
            WATCH['held'] = []; watch_save()
        WATCH['was_quiet'] = q
        due = WATCH.get('chores') and time.time() - WATCH['chores_at'] >= max(60, int((WATCH['chores'] or {}).get('every_s') or 300))
    if notice: log('house runner: %s' % notice[1]); toast(*notice)
    if due: watch_chores()


def watch_loop():
    while True:
        try: watch_tick()
        except Exception as e: log('house runner: %r' % e)
        time.sleep(15)


def watch_ui():
    on = watch_on()
    if not on: return {'on': False}
    watch_load()
    with WATCH_LOCK:
        return {'on': True, 'every_s': watch_every(), 'down': WATCH['down'], 'alarm': WATCH['alarm'], 'alarm_at': WATCH['alarm_at'], 'held': len(WATCH['held']),
                'quiet': watch_quiet(), 'in_quiet': in_quiet(), 'note': WATCH['note'], 'misses': WATCH['misses'],
                'outages': WATCH['outages'][-5:], 'health': WATCH['health'], 'chores': WATCH['chores_res'],
                'chores_at': time.strftime('%H:%M', time.localtime(WATCH['chores_at'])) if WATCH['chores_at'] else ''}


def _with_watch(extra):
    e = dict(extra) if isinstance(extra, dict) else {}
    try:
        w = watch_extra()
        if w: e['watch'] = w
    except Exception as x: log('house runner: %r' % x)
    return e


# ----------------------------------------------------------------------------- AI file access (2.7)
# The owner ticks, per PC on Local-Brain's Neurons page, which drives / folders the AI may READ, and one WORK folder it may
# change. Local-Brain sends that choice as a SIGNED "files" command (the signature is the permission: nobody else on the
# network can widen it). This PC keeps a catalog of the readable places (names, sizes, dates; not file contents) so a
# search is instant. Reading is only inside the ticked places; changing is only inside the work folder, where every change
# is written to _ai_changes.log and "delete" means moving the file into _trash (nothing is ever really deleted).
ACCESS_FILE = J(HERE, 'access.json')
CAT = {'rows': [], 'at': 0.0, 'busy': False, 'note': ''}
CAT_MAX = 300000
CAT_SKIP_DIRS = {'windows', 'program files', 'program files (x86)', 'programdata', '$recycle.bin', 'system volume information', 'appdata',
                 'node_modules', '.git', '__pycache__', '.venv', 'venv', 'packagecache', 'library', 'temp', 'tmp', '$windows.~bt', 'recovery',
                 'msocache', 'windowsapps', '.cache', '_trash', 'python_embeded', 'site-packages'}
SECRET_RE = re.compile(r'(password|passwd|\.kdbx$|\.pem$|\.key$|\.pfx$|\.p12$|id_rsa|id_ed25519|\.env$|credential|secrets?\.|wallet|\.ssh|hub_pub\.json|neuron\.ini)', re.I)
KINDS = {'pictures': ('.png', '.jpg', '.jpeg', '.webp', '.bmp', '.tga', '.psd', '.gif'), '3d': ('.glb', '.gltf', '.fbx', '.obj', '.vox', '.blend', '.stl', '.ply', '.3mf'),
         'text': ('.md', '.txt', '.json', '.yaml', '.yml', '.csv', '.cs', '.cpp', '.c', '.h', '.hpp', '.py', '.ps1', '.ini', '.cfg', '.xml', '.html', '.js', '.lua', '.shader'),
         'audio': ('.wav', '.mp3', '.flac', '.ogg', '.m4a'), 'video': ('.mp4', '.mkv', '.mov', '.webm', '.avi'), 'docs': ('.pdf', '.docx', '.xlsx', '.pptx', '.epub')}
def access_load():
    try:
        with open(ACCESS_FILE, encoding='utf-8') as f: a = json.load(f)
    except (OSError, ValueError): a = {}
    return {'read': [str(x) for x in a.get('read') or [] if str(x).strip()], 'work': str(a.get('work') or '')}
def _real(p): return os.path.normcase(os.path.realpath(os.path.abspath(str(p))))
def _under(p, root):
    try: return os.path.commonpath([_real(p), _real(root)]) == _real(root)
    except ValueError: return False
def may_read(p):
    a = access_load()
    # 2.10.4 (audit A38): the rules are checked on the name as given AND on the real long path - an 8.3 short name
    # (APPDAT~1) or the old "Application Data" junction got past them into AppData
    for q in (str(p), _real(p)):
        if SECRET_RE.search(q): return False
        if any(part.lower() in CAT_SKIP_DIRS - {'library', 'temp', 'tmp'} for part in re.split(r'[\\/]+', q)): return False
    return any(_under(p, r) for r in a['read'] + ([a['work']] if a['work'] else []))
def work_root():
    w = access_load()['work']
    if not w: raise RuntimeError('no work folder is set on this PC (Neurons page in Local-Brain)')
    if not os.path.isdir(w): raise RuntimeError('the work folder %s does not exist' % w)
    return w
def work_path(p):
    """a path inside the work folder (relative paths are taken from the work folder). Raises if it leaves it."""
    root = work_root(); p = str(p or '').strip().strip('"')
    full = os.path.abspath(p if os.path.isabs(p) else J(root, p))
    if not _under(full, root): raise RuntimeError('%s is outside the work folder: refused' % p)
    if SECRET_RE.search(full): raise RuntimeError('that looks like a secrets file: refused')
    if _under(full, HERE): raise RuntimeError('that is inside Neuron\'s own folder: refused')      # 2.10.4 (audit A49c): access.json, help-*.json
    return full
def cat_build():
    if CAT['busy']: return
    CAT['busy'] = True; t0 = time.time()
    def go():
        rows, n = [], 0
        try:
            a = access_load()
            for root in a['read'] + ([a['work']] if a['work'] else []):
                stack = [root]
                while stack and len(rows) < CAT_MAX:
                    d = stack.pop()
                    try: it = list(os.scandir(d))
                    except OSError: continue
                    for e in it:
                        try:
                            if e.is_dir(follow_symlinks=False):
                                if e.name.lower() not in CAT_SKIP_DIRS and not e.name.startswith('$'): stack.append(e.path)
                            elif e.is_file(follow_symlinks=False) and not SECRET_RE.search(e.name):
                                st = e.stat(); rows.append((e.path, st.st_size, int(st.st_mtime)))
                        except OSError: continue
                    n += 1
                    if n % 400 == 0: time.sleep(0.02)          # stay out of the way of real work
            CAT.update(rows=rows, at=time.time(), note='%d files%s' % (len(rows), ' (stopped at the limit)' if len(rows) >= CAT_MAX else ''))
            log('file catalog: %d files in %.0f s' % (len(rows), time.time() - t0))
        except Exception as e: CAT['note'] = 'catalog failed: %s' % e; log(CAT['note'])
        finally: CAT['busy'] = False
    threading.Thread(target=go, daemon=True).start()
def cat_loop():
    time.sleep(90)
    while True:
        try:
            if access_load()['read'] and time.time() - CAT['at'] > 6 * 3600: cat_build()
        except Exception as e: log('catalog loop: %s' % e)
        time.sleep(600)
def files_search(q, kind='', limit=40):
    words = [w for w in re.split(r'[\s_\-./\\]+', str(q or '').lower()) if w]
    exts = KINDS.get(str(kind or '').lower())
    hits = []
    for p, size, mt in CAT['rows']:
        lp = p.lower()
        if exts and not lp.endswith(exts): continue
        if words and not all(w in lp for w in words): continue
        name = os.path.basename(lp)
        hits.append((sum(w in name for w in words), mt, p, size))
        if len(hits) > 5000: break
    hits.sort(key=lambda x: (-x[0], -x[1]))
    return {'pc': ini('name'), 'files_in_catalog': len(CAT['rows']), 'matches': len(hits),
            'results': [{'path': p, 'kb': round(size / 1024), 'modified': time.strftime('%Y-%m-%d', time.localtime(mt))} for _, mt, p, size in hits[:max(1, min(200, int(limit or 40)))]]}
def files_read(path, max_chars=60000):
    p = str(path or '')
    if not may_read(p): raise RuntimeError('not inside a place the AI may read on this PC: refused')
    if not os.path.isfile(p): raise RuntimeError('no such file')
    if os.path.getsize(p) > 8 * 2**20: raise RuntimeError('too big to read as text (over 8 MB)')
    with open(p, 'rb') as f: raw = f.read(max_chars * 4)
    if b'\x00' in raw[:4000]: raise RuntimeError('not a text file')
    return {'path': p, 'text': raw.decode('utf-8', 'replace')[:max_chars]}
def files_list(path):
    p = str(path or '')
    if not (may_read(p) and os.path.isdir(p)): raise RuntimeError('not a folder the AI may read on this PC')
    out = []
    for e in sorted(os.scandir(p), key=lambda e: (not e.is_dir(), e.name.lower()))[:500]:
        if SECRET_RE.search(e.name): continue
        try: out.append({'name': e.name, 'dir': e.is_dir(), 'kb': None if e.is_dir() else round(e.stat().st_size / 1024)})
        except OSError: pass
    return {'path': p, 'entries': out}
def work_log(entry):
    try:
        with open(J(work_root(), '_ai_changes.log'), 'a', encoding='utf-8') as f: f.write(json.dumps(dict(entry, at=time.strftime('%Y-%m-%d %H:%M:%S'))) + '\n')
    except OSError: pass
def work_trash(full):
    rel = os.path.relpath(full, work_root())
    dest = J(work_root(), '_trash', time.strftime('%Y%m%d-%H%M%S'), rel)
    os.makedirs(os.path.dirname(dest), exist_ok=True); shutil.move(full, dest); return dest
def work_op(op, a):
    op = str(op or '')
    if op == 'list': return files_list(work_path(a.get('path') or '.'))
    if op == 'mkdir':
        p = work_path(a.get('path')); os.makedirs(p, exist_ok=True); work_log({'op': 'mkdir', 'path': p}); return {'made': p}
    if op in ('move', 'rename'):
        src, dst = work_path(a.get('src')), work_path(a.get('dst'))
        if not os.path.exists(src): raise RuntimeError('no such file or folder: %s' % src)
        if os.path.exists(dst): raise RuntimeError('%s already exists: pick another name' % dst)
        if os.path.basename(src) == '_ai_changes.log' or _under(src, J(work_root(), '_trash')): raise RuntimeError('the change log and the trash stay where they are')
        os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.move(src, dst); work_log({'op': 'move', 'from': src, 'to': dst}); return {'moved': src, 'to': dst}
    if op == 'write':
        p = work_path(a.get('path')); text = str(a.get('text') or '')
        if len(text) > 2 * 2**20: raise RuntimeError('more than 2 MB of text: refused')
        old = work_trash(p) if os.path.exists(p) and a.get('overwrite') else None
        if os.path.exists(p): raise RuntimeError('%s already exists (say overwrite: true to replace it; the old one goes to _trash)' % p)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8') as f: f.write(text)
        work_log({'op': 'write', 'path': p, 'chars': len(text), 'old_copy': old}); return {'wrote': p, 'old_copy_in_trash': old}
    if op in ('trash', 'delete'):
        p = work_path(a.get('path'))
        if not os.path.exists(p): raise RuntimeError('no such file or folder')
        if _real(p) == _real(work_root()) or _under(p, J(work_root(), '_trash')): raise RuntimeError('not that one')
        dest = work_trash(p); work_log({'op': 'trash', 'path': p, 'to': dest}); return {'moved_to_trash': dest}
    if op == 'copy_in':
        src, dst = str(a.get('src') or ''), work_path(a.get('dst') or os.path.basename(str(a.get('src') or '')))
        if not (may_read(src) and os.path.isfile(src)): raise RuntimeError('the source is not a file the AI may read')
        if os.path.exists(dst): raise RuntimeError('%s already exists' % dst)
        os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.copy2(src, dst); work_log({'op': 'copy_in', 'from': src, 'to': dst}); return {'copied': src, 'to': dst}
    raise RuntimeError('unknown work action %s (list, mkdir, move, rename, write, trash, copy_in)' % op)
def run_files(cmd):
    """a SIGNED files command from Local-Brain: set_access, search, read, list, work"""
    t0 = time.time(); cid = str(cmd.get('cmd') or '')[:20]
    try:
        b = signed_body((cmd.get('args') or {}).get('signed'), 'files')
        cid = str(b.get('cid'))[:20]; op = str(b.get('op') or ''); a = b.get('args') if isinstance(b.get('args'), dict) else {}
        if op == 'set_access':
            read = [str(x).strip() for x in (a.get('read') or []) if str(x).strip()][:20]
            work = str(a.get('work') or '').strip()
            bad = [x for x in read + ([work] if work else []) if not os.path.isdir(x)]
            if bad: raise RuntimeError('not a folder on this PC: %s' % ', '.join(bad))
            if work and re.match(r'^[A-Za-z]:\\?$', work): raise RuntimeError('the work folder must be a folder, not a whole drive')
            if work and (_under(HERE, work) or _under(work, HERE)): raise RuntimeError('the work folder cannot contain Neuron\'s own folder (%s)' % HERE)   # 2.10.4 (audit A49c)
            if work and any(part.lower() in CAT_SKIP_DIRS for part in re.split(r'[\\/]+', work)): raise RuntimeError('the work folder cannot be inside Windows, Program Files or AppData')
            with open(ACCESS_FILE + '.tmp', 'w', encoding='utf-8') as f: json.dump({'read': read, 'work': work, 'set': time.strftime('%Y-%m-%d %H:%M')}, f, indent=1)
            os.replace(ACCESS_FILE + '.tmp', ACCESS_FILE)        # 2.10.4 (audit A49d): a power cut can't leave it half-written
            CAT.update(rows=[], at=0.0); cat_build()
            log('AI file access set by Local-Brain: read %s; work folder %s' % (', '.join(read) or 'nothing', work or 'none'))
            res = {'read': read, 'work': work}
        elif op == 'search': res = files_search(a.get('q'), a.get('kind'), a.get('limit'))
        elif op == 'read': res = files_read(a.get('path'))
        elif op == 'list': res = files_list(a.get('path'))
        elif op == 'work': res = work_op(a.get('op'), a)
        else: raise RuntimeError('unknown files command %s' % op)
        out = json.dumps(res, ensure_ascii=False)
        return {'cmd': cid, 'ok': True, 'note': 'files %s done' % op, 'out': out[-15000:] if op != 'read' else out[:15000], 'code': 0, 'secs': round(time.time() - t0, 1)}
    except Exception as e:
        log('files command %s refused: %s' % (cid, e))
        return {'cmd': cid, 'ok': False, 'note': str(e)[:300], 'out': json.dumps({'error': str(e)[:300]}), 'code': None, 'secs': round(time.time() - t0, 1)}
def access_sum():
    a = access_load()
    return {'read': a['read'], 'work': a['work'], 'files': len(CAT['rows']), 'busy': CAT['busy'], 'note': CAT['note'],
            'at': time.strftime('%Y-%m-%d %H:%M', time.localtime(CAT['at'])) if CAT['at'] else ''}

# ----------------------------------------------------------------------------- PC help (2.9, Block G2)
# pc_help.py (next to this file) lets Local-Brain's AI see and use the apps on this PC - but only after someone AT this PC
# switches it on (PC help tab in this window), only in the apps on this PC's list, with a red bar on screen and Pause/Break
# to stop. Commands are SIGNED like "run" and "files" (nothing else on the network can send them). Its files live in logs\
# (help-session.json, help-settings.json, help\help.log, help\shots) so updates never touch them.
HELP = {'obj': None, 'tried': False, 'err': ''}
def help_obj():
    if not HELP['tried']:
        HELP['tried'] = True
        try:
            spec = importlib.util.spec_from_file_location('pc_help', J(HERE, 'pc_help.py'))
            m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
            HELP['obj'] = m.Help(LOG_DIR, log, ini('name') or socket.gethostname(), 'this PC', may_read=may_read)      # 2.10.2: "open" follows file access (audit A39)
        except Exception as e:
            HELP['err'] = str(e)[:300]; log('PC help could not load: %s' % e)
    return HELP['obj']
def help_upload(cid, png):
    """a screenshot goes straight to Local-Brain's node door (too big for the heartbeat)"""
    if not HUB.get('addr'): return False
    body = json.dumps({'cid': cid, 'png': base64.b64encode(png).decode()}).encode('utf-8')
    req = urllib.request.Request(hub_url(HUB['addr'], '/neuron/g/helpshot'), data=body,
                                 headers={'Content-Type': 'application/json', 'User-Agent': 'Neuron/' + VERSION, 'X-Neuron-Id': ini('id')})
    try:
        with NOPROXY.open(req, timeout=30) as r: return r.status == 200
    except Exception as e: log('PC help: screenshot upload failed: %s' % e); return False
def run_help(cmd):
    t0 = time.time(); cid = str(cmd.get('cmd') or '')[:20]
    try:
        b = signed_body((cmd.get('args') or {}).get('signed'), 'help')
        cid = str(b.get('cid'))[:20]
        h = help_obj()
        if not h: raise RuntimeError('PC help could not load on this PC: %s' % HELP['err'])
        op = str(b.get('op') or ''); a = b.get('args') if isinstance(b.get('args'), dict) else {}
        ctx = {'approved': bool(b.get('approved')), 'who': str(b.get('who') or 'Local-Brain')[:40], 'task': str(b.get('task') or '')[:40]}
        if isinstance(b.get('grant'), dict):          # 2.10: an account approval made on the Dell, inside the signed command
            try: ctx['grant'] = {'account': str(b['grant'].get('account') or '')[:40], 'name': str(b['grant'].get('name') or '')[:40], 'until': float(b['grant'].get('until') or 0)}
            except (TypeError, ValueError): pass
        res = h.do(op, a, ctx)
        if isinstance(res, dict) and isinstance(res.get('png'), (bytes, bytearray)):
            png = res.pop('png'); res['shot_bytes'] = len(png)
            res['shot'] = cid if help_upload(cid, png) else ''
            if not res['shot']: res['shot_error'] = 'the picture could not be sent to Local-Brain'
        if isinstance(res, dict): res.pop('log', None)
        out = json.dumps(res, ensure_ascii=False, default=str)
        return {'cmd': cid, 'ok': True, 'note': 'help %s done' % op, 'out': out[:15000], 'code': 0, 'secs': round(time.time() - t0, 1)}
    except Exception as e:
        return {'cmd': cid, 'ok': False, 'note': str(e)[:300], 'out': json.dumps({'error': str(e)[:300]}), 'code': None, 'secs': round(time.time() - t0, 1)}
def help_sum():
    h = help_obj()
    if not h: return {'v': None, 'error': HELP['err'][:120]}
    st = h.status()
    return {'v': st['version'], 'mode': st['mode'], 'active': st['active'], 'busy': st['busy'], 'secs_left': st['secs_left'], 'paused_s': st['paused_s'],
            'apps': [x.get('name') for x in st['apps']][:20], 'last_op': st['last_op'], 'last_s': st['last_s'], 'ready': st['ready']}

def run_hub_cmd(cmd):
    cid = str(cmd.get('cmd') or '')[:20]
    if cmd.get('action') == 'run_ps':                     # signed: the signature is the permission, not the profile
        r = run_signed(cmd)
        with LOCK: RESULTS.append(r)
        return
    if cmd.get('action') == 'files':                      # 2.7: AI file access (signed: the signature is the permission)
        r = run_files(cmd)
        with LOCK: RESULTS.append(r)
        return
    if cmd.get('action') == 'help':                       # 2.9: PC help (signed; and only while someone at this PC switched it on)
        r = run_help(cmd)
        with LOCK: RESULTS.append(r)
        return
    if cmd.get('action') == 'screens':                    # Dec 9: Screens (signed; screens.py)
        r = run_screens(cmd)
        with LOCK: RESULTS.append(r)
        return
    if cmd.get('action') == 'get_file':                   # 2.0: a file pushed from Local-Brain (signed too)
        r = fetch_file(cmd)
        with LOCK: RESULTS.append(r)
        return
    if hub_pub():                                        # 2.10.4 (audit A33): unsigned hub commands used to run (draw_picture, hub actions)
        try: cmd_check(cmd)
        except Exception as e:
            log('refused a command from %s: %s' % (HUB.get('addr') or 'the hub', e))
            with LOCK: RESULTS.append({'cmd': cid, 'ok': False, 'note': ('refused: %s' % e)[:300]})
            return
    try: note = do_action(str(cmd.get('action') or ''), cmd.get('args') if isinstance(cmd.get('args'), dict) else {}, who='hub'); ok = True
    except Exception as e: note, ok = str(e), False
    with LOCK: RESULTS.append({'cmd': cid, 'ok': ok, 'note': str(note)[:300]})
def cmd_check(cmd):
    """2.10.4: a plain hub command carries csig = Local-Brain's signature over {action, digest of its args, this PC's id, cid, expiry}"""
    b = signed_body(cmd.get('csig'), 'cmd')
    if str(b.get('action')) != str(cmd.get('action')): raise RuntimeError('the signature is for another action')
    args = cmd.get('args') if isinstance(cmd.get('args'), dict) else {}
    if b.get('args') != hashlib.sha256(json.dumps(args, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest(): raise RuntimeError('the arguments were changed')
    if str(b.get('cid')) != str(cmd.get('cmd')): raise RuntimeError('the signature is for another command')
    return b

# ----------------------------------------------------------------------------- the window (this PC only)
def state():
    with LOCK:
        roles = [dict({k: r[k] for k in ('role', 'engine', 'port', 'state', 'models', 'ctx', 'served', 'last_used', 'tps', 'live', 'note')}, best=r.get('best')) for r in ROLES]
        hw = dict(HW); hist = list(HIST); lines = LOGLINES[-100:]
    c = PROFILE['data']
    return {'name': ini('name'), 'id': ini('id'), 'version': VERSION, 'arch': os.environ.get('PROCESSOR_ARCHITECTURE') or platform.machine(),
            'os': platform.platform(terse=True), 'hw': hw, 'hist': hist, 'roles': roles,
            'profile': {'name': PROFILE['name'], 'title': c.get('title', ''), 'notes': c.get('notes', ''), 'error': PROFILE['error'],
                        'plugin': bool(PROFILE['plugin']), 'work_on_battery': bool(c.get('work_on_battery'))},
            'profiles': profiles_list(), 'actions': actions_list(), 'hub_actions': hub_actions(), 'plugin_actions': list(PLUGIN_ACTIONS),
            'hub': {'addr': HUB['addr'], 'state': HUB['state'], 'name': HUB['name'], 'error': HUB['error'], 'saved': ini('hub'), 'pair': pair_state(),
                    'last_ok': time.strftime('%H:%M:%S', time.localtime(HUB['last_ok'])) if HUB['last_ok'] else '',
                    'rtt': list(HUB.get('rtt') or []), 'net': net_sum(), 'ping': (HUB.get('stats') or {}).get('ping'),
                    'ttft': ((HUB.get('stats') or {}).get('roles') or {}).get('chat', {}).get('ttft'),
                    'upd': {k: UPD.get(k, '') for k in ('state', 'note', 'at')}},
            'extra': plugin_call('status') or {}, 'log': lines, 'time': time.strftime('%H:%M:%S'),
            'app': app_info(), 'pages': [{'id': x['id'], 'title': x['title']} for x in plugin_pages()] + [{'id': 'chat', 'title': 'Chat'}, {'id': 'users', 'title': 'Users'}, {'id': 'handoffs', 'title': 'Handoffs'}, {'id': 'help', 'title': 'PC help'}], 'pstrip': plugin_strip(), 'pic': pic_state(),
            'cluster': HUB.get('cluster'), 'cluster_age': round(time.time() - HUB['cluster_at']) if HUB.get('cluster_at') else None, 'watch': watch_ui()}

def same_page_caller(h, port):
    """2.10.2 (audit A32): a browser request must come from this window's own page: the Origin, when sent, is exactly
    http://127.0.0.1:<port> or http://localhost:<port> (the old check compared only the port, so http://any-site:<port> passed),
    and a request a browser marks as coming from another site is refused - except opening a page (not /api/...) by a link or frame."""
    org = h.headers.get('Origin')
    if org is not None and org not in ('http://127.0.0.1:%d' % port, 'http://localhost:%d' % port): return False
    sfs = (h.headers.get('Sec-Fetch-Site') or '').lower()
    if sfs in ('cross-site', 'same-site'):
        path = urllib.parse.urlparse(h.path).path
        return h.command == 'GET' and (h.headers.get('Sec-Fetch-Mode') or '').lower() == 'navigate' and not path.startswith('/api/')
    return True
class UI(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'
    def log_message(self, *a): pass
    def send(self, code, body, ctype='application/json'):
        if not isinstance(body, (bytes, bytearray)): body = json.dumps(body).encode()
        self.send_response(code); self.send_header('Content-Type', ctype); self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store'); self.end_headers(); self.wfile.write(body)
    def ok_caller(self):
        # this PC only, and only this page (a web page elsewhere can't drive Neuron, even through a renamed address)
        host = (self.headers.get('Host') or '').split(':')[0].lower()
        if self.client_address[0] not in ('127.0.0.1', '::1') or host not in ('127.0.0.1', 'localhost'):
            self.send(403, {'error': 'Only this PC can use Neuron\'s window.'}); return False
        if not same_page_caller(self, UI_PORT):           # 2.10.2 (audit A32): exact origin, no requests from other sites
            self.send(403, {'error': 'Refused.'}); return False
        return True
    def do_GET(self):
        if not self.ok_caller(): return
        p = urllib.parse.urlparse(self.path).path
        try:
            if p in ('/', '/index.html'):
                with open(J(HERE, 'neuron.html'), 'rb') as f: return self.send(200, f.read(), 'text/html; charset=utf-8')
            if p in ('/favicon.ico', '/neuron.ico'):
                with open(J(HERE, 'neuron.ico'), 'rb') as f: return self.send(200, f.read(), 'image/x-icon')
            if p == '/app.ico':
                with open(app_icon_path() or J(HERE, 'neuron.ico'), 'rb') as f: return self.send(200, f.read(), 'image/x-icon')
            if p == '/look.css':                       # 2.10: the new look (same as Local-Brain's); Classic look is a switch in the window
                with open(J(HERE, 'look.css'), 'rb') as f: return self.send(200, f.read(), 'text/css; charset=utf-8')
            if p == '/api/fullchat': return self.send(200, fullchat_state())
            if p == '/api/handoffs': return self.send(200, ho_ui_state())
            if p in ('/page/chat', '/page/users', '/page/help', '/page/handoffs'):   # 2.4: chat with Local-Brain's AI in your own account (served from this folder); 2.9 PC help
                with open(J(HERE, p[6:] + '.html'), 'rb') as f: return self.send(200, f.read(), 'text/html; charset=utf-8')
            if p.startswith('/page/'):
                pg = next((x for x in plugin_pages() if x['id'] == p[6:]), None)
                if not pg: return self.send(404, {'error': 'no such page'})
                with open(J(PROFILE_DIR, PROFILE['name'], pg['file']), 'rb') as f: return self.send(200, f.read(), 'text/html; charset=utf-8')
            if p.startswith('/api/x/'): return self.plugin_api(p[7:], None)
            if p == '/api/state': UI_SEEN['t'] = time.time(); return self.send(200, state())
            if p == '/api/help':                      # 2.9: PC help, from this PC's own window only (ok_caller above)
                h = help_obj()
                if not h: return self.send(200, {'ready': False, 'error': HELP['err'] or 'PC help could not load'})
                return self.send(200, dict(h.status(), running=h.running_apps(), hub=HUB.get('name') or '', linked=HUB.get('state') == 'linked'))
            return self.send(404, {'error': 'not found'})
        except OSError as e: return self.send(404, {'error': str(e)})
    # 2.4: the Chat tab. Requests go to Local-Brain's node door with this node's id; Local-Brain checks the workspace and PIN.
    def hub_req(self, path, body, timeout):
        if not HUB['addr']: raise RuntimeError('Not linked to Local-Brain right now (see the Node tab).')
        return urllib.request.Request(hub_url(HUB['addr'], path), data=json.dumps(body).encode('utf-8'),
                                      headers={'Content-Type': 'application/json', 'User-Agent': 'Neuron/' + VERSION, 'X-Neuron-Id': ini('id')})
    def hub_ws(self, b):
        try:
            with NOPROXY.open(self.hub_req('/neuron/ws', b, 30), timeout=30) as r: return self.send(200, json.loads(r.read().decode('utf-8') or '{}'))
        except urllib.error.HTTPError as e:
            try: msg = json.loads(e.read().decode('utf-8')).get('error')
            except Exception: msg = None
            return self.send(e.code if e.code in (400, 403, 404) else 502, {'error': msg or 'Local-Brain answered %d.' % e.code})
        except Exception as e: return self.send(502, {'error': str(e)[:200]})
    def hub_chat(self, b):
        try: r = NOPROXY.open(self.hub_req('/neuron/chat', b, 900), timeout=900)
        except urllib.error.HTTPError as e:
            try: msg = json.loads(e.read().decode('utf-8')).get('error')
            except Exception: msg = None
            return self.send(e.code if e.code in (400, 403, 404) else 502, {'error': msg or 'Local-Brain answered %d.' % e.code})
        except Exception as e: return self.send(502, {'error': str(e)[:200]})
        with r:
            self.send_response(200); self.send_header('Content-Type', 'text/plain; charset=utf-8'); self.send_header('Cache-Control', 'no-store'); self.end_headers()
            try:
                while True:
                    chunk = r.read1(4096) if hasattr(r, 'read1') else r.read(256)
                    if not chunk: break
                    self.wfile.write(chunk); self.wfile.flush()
            except (BrokenPipeError, ConnectionError): pass
    def plugin_api(self, path, body):
        mod = PROFILE.get('plugin'); fn = getattr(mod, 'api', None) if mod else None
        if not callable(fn): return self.send(404, {'error': 'this profile has no plug-in data'})
        try: return self.send(200, fn(re.sub(r'[^\w/.-]', '', path)[:80], body))
        except Exception as e:
            log('plug-in api(%s) failed: %s' % (path, e)); return self.send(400, {'error': str(e)[:300]})
    def do_POST(self):
        if not self.ok_caller(): return
        p = urllib.parse.urlparse(self.path).path
        n = int(self.headers.get('Content-Length') or 0)
        if n > (8 * 1048576 if p in ('/api/hubws', '/api/hubchat') else 65536): return self.send(413, {'error': 'too big'})
        try: b = json.loads(self.rfile.read(n).decode('utf-8') or '{}') if n else {}
        except ValueError: b = {}
        try:
            if p.startswith('/api/x/'): return self.plugin_api(p[7:], b)
            if p == '/api/handoffs':                      # 2.12: save an entry to this PC's own HANDOFF.md
                if str(b.get('action') or '') != 'save': return self.send(400, {'error': 'unknown action'})
                return self.send(200, ho_save(b))
            if p == '/api/hubws': return self.hub_ws(b)
            if p == '/api/hubchat': return self.hub_chat(b)
            if p == '/api/help':
                h = help_obj()
                if not h: raise RuntimeError(HELP['err'] or 'PC help could not load')
                r = h.page(b, 'this PC')
                return self.send(200, r if isinstance(r, dict) and 'message' in r else {'message': 'PC help: %s.' % {'off': 'off', 'watch': 'on while you watch', 'away': 'approved tasks, even when you are away'}.get(r.get('mode'), r.get('mode')), 'state': r})
            if p == '/api/action':
                return self.send(200, {'message': do_action(str(b.get('action') or ''), b.get('args') if isinstance(b.get('args'), dict) else {}, 'window')})
            if p == '/api/hub':
                addr = re.sub(r'[^A-Za-z0-9.\-]', '', str(b.get('addr') or ''))[:80]
                ini_set('hub', addr); HUB['addr'] = ''; HUB['state'] = 'looking'
                return self.send(200, {'message': ('Looking for Local-Brain at %s...' % addr) if addr else 'Looking for Local-Brain...'})
            if p == '/api/name':
                nm = re.sub(r'[^\w .\-]', '', str(b.get('name') or ''))[:40].strip()
                if not nm: raise RuntimeError('Give the node a name.')
                ini_set('name', nm); return self.send(200, {'message': 'This node is now called %s.' % nm})
            if p == '/api/profile':
                nm = str(b.get('profile') or '')
                if nm and nm not in [x['name'] for x in profiles_list()]: raise RuntimeError('No such profile.')
                ini_set('profile', nm); load_profile(nm)
                return self.send(200, {'message': 'Profile: %s' % (nm or 'none (status only)')})
            if p == '/api/quit':
                self.send(200, {'message': 'Neuron is closing.'}); log('closing (asked from the window)')
                threading.Thread(target=lambda: (time.sleep(0.5), os._exit(0)), daemon=True).start(); return
            return self.send(404, {'error': 'not found'})
        except Exception as e:
            return self.send(400, {'error': str(e)})

UI_PORT = int(ini('ui_port', '8195') or 8195)

# ----- 2.10 (H2): the Chat tab shows Local-Brain's own Chat page. This second door (this PC only, port UI_PORT + 1) passes the
# hub page's requests to Local-Brain's node door as /neuron/x/panel; Local-Brain checks this PC (accepted, same address)
# and allows only the Chat page's own calls. A separate port keeps that page away from this window's /api/action.
PANEL_PORT = int(ini('panel_port', str(UI_PORT + 1)) or UI_PORT + 1)
FULLCHAT = {'ok': None, 'at': 0.0, 'why': '', 'door': False}
def fullchat_state():
    """can the Chat tab show Local-Brain's own Chat page? (asks the hub once a minute; an older hub answers 404)"""
    if time.time() - FULLCHAT['at'] > 60 or FULLCHAT['ok'] is None:
        FULLCHAT['at'] = time.time()
        if not FULLCHAT['door']: FULLCHAT.update(ok=False, why='port %d is in use on this PC' % PANEL_PORT)
        elif not HUB.get('addr'): FULLCHAT.update(ok=False, why='Local-Brain is not linked')
        else:
            try:
                env = json.dumps({'method': 'GET', 'path': '/h/shell.js'}).encode('utf-8')
                req = urllib.request.Request(hub_url(HUB['addr'], '/neuron/x/panel'), data=env, headers={'Content-Type': 'application/json', 'User-Agent': 'Neuron/' + VERSION, 'X-Neuron-Id': ini('id')})
                with NOPROXY.open(req, timeout=8) as r: r.read(64)
                FULLCHAT.update(ok=True, why='')
            except urllib.error.HTTPError as e: FULLCHAT.update(ok=False, why='Local-Brain answered %d (it needs the H2 update)' % e.code if e.code == 404 else 'Local-Brain answered %d' % e.code)
            except Exception as e: FULLCHAT.update(ok=False, why=str(e)[:120])
    return {'ok': bool(FULLCHAT['ok']), 'port': PANEL_PORT, 'why': FULLCHAT['why']}

class PanelDoor(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'
    def log_message(self, *a): pass
    def send(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store'); self.end_headers(); self.wfile.write(data)
    def ok_caller(self):
        host = (self.headers.get('Host') or '').split(':')[0].lower()
        org = self.headers.get('Origin')
        if self.client_address[0] not in ('127.0.0.1', '::1') or host not in ('127.0.0.1', 'localhost') or not same_page_caller(self, PANEL_PORT):
            self.send(403, {'error': 'Refused.'}); return False
        return True
    def relay(self, method):
        if not self.ok_caller(): return
        if not HUB.get('addr'): return self.send(502, {'error': 'Not linked to Local-Brain right now (see the Node tab).'})
        body = None
        if method == 'POST':
            try: n = int(self.headers.get('Content-Length') or 0)
            except ValueError: n = -1
            if n < 0 or n > 8 * 1048576: return self.send(413, {'error': 'too big'})
            try: body = json.loads(self.rfile.read(n).decode('utf-8') or '{}') if n else {}
            except ValueError: return self.send(400, {'error': 'not JSON'})
        env = json.dumps({'method': method, 'path': self.path, 'body': body}).encode('utf-8')
        req = urllib.request.Request(hub_url(HUB['addr'], '/neuron/x/panel'), data=env,
                                     headers={'Content-Type': 'application/json', 'User-Agent': 'Neuron/' + VERSION, 'X-Neuron-Id': ini('id')})
        try: r = NOPROXY.open(req, timeout=900 if self.path.startswith('/api/chat') else 180)
        except urllib.error.HTTPError as e: r = e
        except Exception as e: return self.send(502, {'error': 'Local-Brain did not answer: %s' % str(e)[:160]})
        with r:
            self.send_response(getattr(r, 'status', None) or r.code)
            for k in ('Content-Type', 'Content-Length', 'X-Seq', 'Content-Encoding'):
                v = r.headers.get(k)
                if v: self.send_header(k, v)
            self.send_header('Cache-Control', 'no-store'); self.end_headers()
            try:
                while True:
                    chunk = r.read1(65536) if hasattr(r, 'read1') else r.read(65536)
                    if not chunk: break
                    self.wfile.write(chunk); self.wfile.flush()
            except (BrokenPipeError, ConnectionError): pass
    def do_GET(self): self.relay('GET')
    def do_POST(self): self.relay('POST')

def panel_door_start():
    def run():
        for i in range(12):                    # right after an update the old Neuron may still hold the port for a moment
            try:
                srv = ThreadingHTTPServer(('127.0.0.1', PANEL_PORT), PanelDoor); srv.daemon_threads = True
            except OSError as e:
                if i == 11: log('Chat tab door: port %d is in use (%s); the Chat tab uses the simple chat' % (PANEL_PORT, e))
                time.sleep(10); continue
            FULLCHAT.update(door=True, at=0.0); log('Chat tab door: http://127.0.0.1:%d (Local-Brain\'s own Chat page)' % PANEL_PORT)
            srv.serve_forever(); return
    threading.Thread(target=run, daemon=True).start()

def main():
    log('Neuron %s starting on %s (%s), folder %s' % (VERSION, ini('name'), os.environ.get('PROCESSOR_ARCHITECTURE') or platform.machine(), HERE))
    for was, host, old_id in _REHOSTED: log('neuron.ini was made on %s: this PC (%s) got a NEW node id (old one %s...). Accept it on the hub Neurons page.' % (was, host, old_id[:8]))     # audit A43
    try: srv = ThreadingHTTPServer(('127.0.0.1', UI_PORT), UI)
    except OSError:
        log('port %d is in use: Neuron is probably already running' % UI_PORT); return 2
    srv.daemon_threads = True
    panel_door_start()
    load_profile(pick_profile())
    for fn in (hw_loop, engine_loop, beat_loop, cat_loop, apps_loop, work_loop, watch_loop): threading.Thread(target=fn, daemon=True).start()
    log('window: http://127.0.0.1:%d' % UI_PORT)
    try: srv.serve_forever()
    except KeyboardInterrupt: pass
    return 0

# ----- E4: a profile made from role templates (profiles\_roles\*.json), for a PC nobody wrote a profile for
CHAT_BY_VRAM = [(0, [('google/gemma-4-e4b', ['light', 'vision'])]),
                (5.5, [('google/gemma-4-e4b', ['light', 'vision']), ('qwen/qwen3-8b', ['medium', 'code'])]),
                (11.5, [('google/gemma-4-e4b', ['light', 'vision']), ('qwen/qwen3-8b', ['medium', 'code']), ('qwen/qwen3-14b', ['hard'])])]
def make_profile(jobs, title=''):
    """python neuron.py --make-profile chat,pictures,bench  ->  profiles\\this-pc\\profile.json (an existing one is kept as profile.json.old)"""
    rd = J(PROFILE_DIR, '_roles'); out = {'title': title or ('%s - %s' % (platform.node(), ', '.join(jobs))), 'match_hostname': (platform.node() or '').lower(),
                                         'work_on_battery': False, 'pause_when': ['Unity.exe', 'blender.exe'], 'roles': [], 'hub_actions': [], 'tags': [], 'made_from': jobs}
    names = {'chat': 'chat-lmstudio.json', 'pictures': 'pictures-comfyui.json', 'bench': 'bench.json', 'storage': 'storage.json'}
    gpus = read_gpus() if WIN else []
    vram = max([(g.get('mem_total') or 0) / 1024 for g in gpus] + [0])
    copy_from = ''
    for j in jobs:
        if j not in names: raise SystemExit('unknown job %s (chat, pictures, bench, storage)' % j)
        with open(J(rd, names[j]), encoding='utf-8') as f: t = json.load(f)
        for r in t.get('roles', []):
            if r.get('role') == 'chat' and not r.get('models'):
                r['models'] = [{'id': m, 'good_for': g} for m, g in [x for v, x in CHAT_BY_VRAM if vram >= v][-1]]
            out['roles'].append(r)
        out['hub_actions'] += [a for a in t.get('hub_actions', []) if a not in out['hub_actions']]
        out['tags'] += t.get('tags', [])
        for k in ('app', 'pages', 'read_every_s', 'lhm_url', 'ignore_volumes', 'limits', 'run_as_admin'):
            if k in t: out[k] = t[k]
        copy_from = t.get('plugin_from') or copy_from
    d = J(PROFILE_DIR, 'this-pc'); os.makedirs(d, exist_ok=True)
    f = J(d, 'profile.json')
    if os.path.isfile(f): shutil.copyfile(f, f + '.old')
    if copy_from and os.path.isdir(J(PROFILE_DIR, copy_from)):
        for x in os.listdir(J(PROFILE_DIR, copy_from)):
            if x.endswith(('.py', '.html', '.ico', '.md')): shutil.copyfile(J(PROFILE_DIR, copy_from, x), J(d, x))
    with open(f, 'w', encoding='utf-8') as fh: json.dump(out, fh, indent=1)
    print('wrote %s (%s; card %.0f GB)' % (f, ', '.join(jobs), vram))
    return f

if __name__ == '__main__':
    if '--make-profile' in sys.argv:
        make_profile([x.strip() for x in sys.argv[sys.argv.index('--make-profile') + 1].split(',') if x.strip()]); sys.exit(0)
    sys.exit(main() or 0)

# activity.py - WHAT IS RUNNING ON THIS PC: the activity registry + the process scan (Dec 8 2026, task-visibility chat).
#
# The owner: "the task viewer is missing things, I thought the cluster was idle and things like the vid checker were actually
# running. The status tiles need to show literally everything they are doing."  Local-Brain only showed the work it handed out
# itself. A script a Claude chat started from its shell, a scheduled task, a checker that spawns ffmpeg: nothing showed.
#
# Two halves, both in this one file (standard library only, so it runs under any Python, and Neuron ships a copy):
#
# 1. THE REGISTRY: a folder "Activity" with one small JSON file per running job
#       {id, name, kind, pc, by, detail, started, heartbeat, pid, pid_started, progress, beat_s, max_min}
#    Whoever starts work says so; the Status page, the Neuron Cluster tab and the wall panel show it with its elapsed time.
#       from a shell:     python activity.py run --name "video check" --kind video --by "kc chat" -- python check.py D:\clips
#                         (registers, runs the command with no window, passes its output and exit code on, un-registers)
#                         python activity.py start --name "long copy" --pid 1234      -> prints an id
#                         python activity.py beat <id> --progress 40                  python activity.py end <id>
#                         python activity.py list          python activity.py scan    (what the scan sees, for checking)
#       from Python:      import activity
#                         with activity.running('feed round 1b', kind='script', by='kc chat') as a:
#                             ...; a.progress(40, 'file 4 of 10')
#       from PowerShell:  . Tools\Activity.ps1;  $id = Start-LBActivity 'walls pass' -Kind queue;  ...;  Stop-LBActivity $id
#    An entry goes away by itself when its process is gone, or when it promised heartbeats (beat_s) and they stopped, or
#    (an entry with no process and no heartbeat) after max_min minutes. Nobody has to tidy up after a crash.
#    Where the folder is: LB_ACTIVITY_DIR if set; else next to the Tools folder this file is in (<install>\Activity; a copy in
#    a git worktree under .claude\worktrees still writes to the real install, where the hub looks); else next to this file
#    (a Neuron: <Neuron folder>\Activity).
#
# 2. THE SCAN, for everything that did not register: which python / PowerShell / node / cmd / ffmpeg / Blender / Unity /
#    llama-server / agy / claude processes run, read only. A process list from Windows itself (no program started), and one
#    hidden PowerShell CIM query for command lines only when a process is there that was not seen before. classify() turns
#    that into plain words: what it is ("video checker", "Python script: feed.py round1b.json"), who started it (a Claude
#    chat, a scheduled task, Local-Brain, the asset queue, you) from its parent processes, and since when. Helper processes
#    a job started (ffmpeg, agy, a venv's second python) are folded into the job. Programs that are always on (the panel, MCP
#    servers, ComfyUI, the hardware logger ...) are listed as services, never as jobs. A registered entry wins over the scan
#    (matched by process id). Inline commands are never shown, only script names (a command line can hold a password).
import os, sys, json, time, re, subprocess, threading, socket

WIN = os.name == 'nt'
NOWIN = 0x08000000 if WIN else 0               # CREATE_NO_WINDOW: nothing ever flashes a console
HERE = os.path.dirname(os.path.abspath(__file__))
MARK = 'lb-activity-scan'                      # in the scan's own PowerShell command, so the scan never lists itself


def default_dir():
    d = os.environ.get('LB_ACTIVITY_DIR')
    if d: return d
    if os.path.basename(HERE).lower() == 'tools':
        root = os.path.dirname(HERE)
        m = re.match(r'(?i)^(.*)[\\/]\.claude[\\/]worktrees[\\/][^\\/]+$', root)     # a chat's worktree copy: the real install
        return os.path.join(m.group(1) if m else root, 'Activity')
    return os.path.join(HERE, 'Activity')


def this_pc():
    return (socket.gethostname() or 'PC').upper()


def _short(pc): return str(pc or '').strip().upper().split('.')[0]


def same_pc(a, b=None):
    """is <a> this PC (or <b>)? Compared without case and without a domain. A 15-letter name also matches the longer name it
    was cut from: Windows' short name ($env:COMPUTERNAME) stops at 15 letters, the real host name does not. No name = here."""
    a, b = _short(a), _short(b or this_pc())
    if not a or not b or a == b: return True
    return (len(a) == 15 and b.startswith(a)) or (len(b) == 15 and a.startswith(b))


def _f(x, default=0.0):
    """a plain number, or <default>: text that is no number, NaN and Infinity never get into a status view"""
    if isinstance(x, bool): return default
    try: v = float(x)
    except (TypeError, ValueError, OverflowError): return default
    return v if v == v and abs(v) != float('inf') else default


# ----------------------------------------------------------------------------- is that process still there
def pid_started(pid):
    """when process <pid> started (unix seconds); 0 = it runs but its start time can not be read; None = no such process"""
    try: pid = int(pid)
    except (TypeError, ValueError): return None
    if pid <= 0: return None
    if not WIN:
        try: os.kill(pid, 0); return 0
        except PermissionError: return 0
        except OSError: return None
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE; k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    h = k.OpenProcess(0x1000, False, pid)                  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h: return 0 if ctypes.get_last_error() == 5 else None      # 5 = access denied: it exists, it is someone else's
    try:
        code = wintypes.DWORD()
        k.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        if k.GetExitCodeProcess(h, ctypes.byref(code)) and code.value != 259: return None      # 259 = still running
        c, e, kt, ut = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
        k.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
        if not k.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut)): return 0
        return ((c.dwHighDateTime << 32) | c.dwLowDateTime) / 1e7 - 11644473600.0
    finally: k.CloseHandle(h)


# ----------------------------------------------------------------------------- 1. the registry
def _file(aid, d): return os.path.join(d or default_dir(), re.sub(r'[^A-Za-z0-9._-]', '_', str(aid))[:80] + '.json')


def _retry(fn, *a):
    """Windows refuses to replace or delete a file for the instant another program has it open (a status view reading it):
    try again for a little under a second before giving up"""
    for i in range(8):
        try: return fn(*a)
        except FileNotFoundError: raise
        except OSError:
            if i == 7: raise
            time.sleep(0.03 * (i + 1))


def _save(e, d):
    d = d or default_dir(); os.makedirs(d, exist_ok=True)
    f = _file(e['id'], d); tmp = '%s.%d.%d.tmp' % (f, os.getpid(), threading.get_ident())      # two threads never share a temp file
    with open(tmp, 'w', encoding='utf-8', newline='') as fh: json.dump(e, fh)
    try: _retry(os.replace, tmp, f)
    except OSError:
        try: os.remove(tmp)
        except OSError: pass
        raise


def _norm(e, fallback_id='', mtime=0.0):
    """an entry with every field in its right type, or None when it can not be one (not a dict, no id, a process id that is
    no number). Anybody may write these files by hand or from another language: one bad file must never break the list for
    everything else, so nothing after this has to guess at types."""
    if not isinstance(e, dict): return None
    aid = e.get('id') or fallback_id
    if not aid or not isinstance(aid, (str, int)) or isinstance(aid, bool): return None
    pid = e.get('pid')
    try:
        if isinstance(pid, bool) or (isinstance(pid, float) and (pid != pid or pid != int(pid))): return None
        pid = int(pid) if pid not in (None, '') else 0
    except (TypeError, ValueError, OverflowError): return None
    if pid < 0 or pid > 0xffffffff: return None
    S = lambda k, n: re.sub(r'[\x00-\x1f]', ' ', str(e.get(k) if e.get(k) is not None else '')).strip()[:n]
    hb = _f(e.get('heartbeat')); st = _f(e.get('started')) or hb or mtime or time.time()
    out = dict(e)
    out.update(id=str(aid)[:80], name=S('name', 80) or str(aid)[:80], kind=S('kind', 24), pc=S('pc', 64), by=S('by', 40), detail=S('detail', 120),
               started=st, heartbeat=hb or st, pid=pid, pid_started=max(0.0, _f(e.get('pid_started'))), progress=_f(e.get('progress'), None),
               beat_s=max(0.0, _f(e.get('beat_s'))), max_min=max(0.0, _f(e.get('max_min'))), wrapper_pid=max(0, int(_f(e.get('wrapper_pid')))))
    return out


def _load(f):
    try:
        with open(f, encoding='utf-8-sig') as fh: e = json.load(fh)        # utf-8-sig: a file written by PowerShell 5 may carry a BOM
        return _norm(e, os.path.basename(f)[:-5], os.path.getmtime(f))
    except Exception: return None


def start(name, kind='', by='', detail='', pid=None, progress=None, beat_s=0, max_min=0, dir=None, id=None, pc=None, wrapper_pid=0):
    """registers a running job and returns its id. pid: the process doing the work (default: this one; 0 = none, then the
    entry lives on heartbeats: beat_s = "I send one at least this often", or max_min = "drop me after this many minutes")"""
    pid = os.getpid() if pid is None else int(pid or 0)
    t = time.time()
    aid = id or '%s-%d-%s' % (re.sub(r'[^a-z0-9]+', '-', str(name).lower()).strip('-')[:32] or 'job', pid, '%04x' % (int(t * 1000) & 0xffff))
    e = {'id': aid, 'name': str(name)[:80], 'kind': str(kind or '')[:24], 'pc': pc or this_pc(), 'by': str(by or os.environ.get('LB_ACTIVITY_BY') or '')[:40],
         'detail': str(detail or '')[:120], 'started': t, 'heartbeat': t, 'pid': pid, 'pid_started': (pid_started(pid) or 0) if pid else 0,
         'progress': progress, 'beat_s': float(beat_s or 0), 'max_min': float(max_min or 0), 'wrapper_pid': int(wrapper_pid or 0)}
    _save(e, dir)
    return aid


def beat(aid, progress=None, detail=None, dir=None):
    """heartbeat: "still at it" (and, if given, how far). False when the entry is gone."""
    e = _load(_file(aid, dir))
    if not e: return False
    e['heartbeat'] = time.time()
    if progress is not None: e['progress'] = progress
    if detail is not None: e['detail'] = str(detail)[:120]
    try: _save(e, dir)
    except OSError: pass                                   # a reader held the file for too long: the next heartbeat writes it
    return True


def end(aid, dir=None):
    if not aid: return False
    try: _retry(os.remove, _file(aid, dir)); return True
    except OSError: return False


def stale(e, now=None, pc=None):
    """why this entry is no longer true ('' = it is): its process is gone, its heartbeats stopped, or it is past its time.
    The process is only looked up when the entry is this PC's (same_pc). An entry whose process can not be checked for sure
    (another PC's entry in a shared folder, no process at all, a process Windows will not let us read) lives on heartbeats,
    or with none for max_min minutes (240): nothing stays listed for ever."""
    now = now or time.time(); hb = _f(e.get('heartbeat')) or _f(e.get('started'))
    pid = int(_f(e.get('pid'))); bs = _f(e.get('beat_s')); sure = False
    if pid > 0 and same_pc(e.get('pc'), pc):
        st = pid_started(pid)
        if st is None: return 'its process is gone'
        ps = _f(e.get('pid_started'))
        if st and ps:
            if abs(st - ps) > 3: return 'its process is gone (the number went to another program)'
            sure = True
        elif st:                                           # the entry does not say when its process started: a process that
            if st > (_f(e.get('started')) or hb) + 3: return 'its process is gone (the number went to another program)'      # began after the entry was written is another program
            sure = True
    if bs > 0 and now - hb > max(120.0, 4 * bs): return 'its heartbeats stopped'
    if not sure and bs <= 0 and now - hb > (_f(e.get('max_min')) or 240.0) * 60: return 'past its time with no heartbeat'
    return ''


def entries(dir=None, clean=True, now=None):
    """every live entry, oldest first. clean: the files of entries that are no longer true are deleted on the way (and
    unreadable files and forgotten temp files once they are a minute old). One bad file never hides the others."""
    d = dir or default_dir(); out = []
    try: names = sorted(os.listdir(d))
    except OSError: return []
    for nm in names:
        f = os.path.join(d, nm)
        try:
            if nm.endswith('.tmp'):
                if clean and time.time() - os.path.getmtime(f) > 120: os.remove(f)      # a writer that died between write and rename
                continue
            if not nm.endswith('.json'): continue
            e = _load(f)
            if not e:
                if clean and time.time() - os.path.getmtime(f) > 60: os.remove(f)       # unreadable and not being written right now
                continue
            if stale(e, now):
                if clean: os.remove(f)
                continue
            out.append(e)
        except Exception: continue
    out.sort(key=lambda e: e['started'])
    return out


class running(object):
    """with activity.running('name', kind=..., by=...) as a: ...   registers, sends a heartbeat every 30 s, un-registers"""
    def __init__(self, name, kind='', by='', detail='', dir=None, beat_s=30):
        self.kw = dict(name=name, kind=kind, by=by, detail=detail, dir=dir, beat_s=beat_s); self.dir = dir; self.id = None
        self._stop = threading.Event(); self._lk = threading.Lock()

    def _again(self):
        """the heartbeat; an entry that could not be written or went missing is written again. Never raises:
        a status line must never stop the work it describes (a full disk, a locked file, a folder that is gone)."""
        try:
            with self._lk:
                if self._stop.is_set(): return
                if self.id is None: self.id = start(**self.kw)
                elif not beat(self.id, dir=self.dir): start(id=self.id, **self.kw)
        except Exception: pass

    def __enter__(self):
        self._again()
        def loop():
            while not self._stop.wait(max(5.0, _f(self.kw['beat_s']) or 30.0)): self._again()
        threading.Thread(target=loop, daemon=True).start()
        return self

    def progress(self, pct=None, detail=None):
        try:
            if self.id: beat(self.id, pct, detail, self.dir)
        except Exception: pass

    def __exit__(self, *a):
        self._stop.set()
        try:
            with self._lk: end(self.id, self.dir)          # the lock: a heartbeat in flight can not write the entry back
        except Exception: pass
        return False


def run_cmd(cmd, name='', kind='', by='', detail='', dir=None):
    """runs a command with no window as a registered job; its output and exit code are passed on"""
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, creationflags=NOWIN)
    try: aid = start(name or os.path.basename(str(cmd[0])), kind, by, detail, pid=p.pid, dir=dir, wrapper_pid=os.getpid())
    except Exception: aid = None                           # the command runs all the same
    def pump(src, dst):
        try:
            for chunk in iter(lambda: src.read1(65536) if hasattr(src, 'read1') else src.read(4096), b''):
                try: (getattr(dst, 'buffer', None) or dst).write(chunk); dst.flush()
                except (OSError, ValueError, AttributeError): pass
        except (OSError, ValueError): pass
    ts = [threading.Thread(target=pump, args=(p.stdout, sys.stdout), daemon=True), threading.Thread(target=pump, args=(p.stderr, sys.stderr), daemon=True)]
    for t in ts: t.start()
    try: code = p.wait()
    except KeyboardInterrupt:
        p.terminate(); code = 130
    finally:
        for t in ts: t.join(5)
        end(aid, dir)
    return code


# ----------------------------------------------------------------------------- 2. the scan
WATCH = ('python.exe', 'pythonw.exe', 'py.exe', 'powershell.exe', 'pwsh.exe', 'node.exe', 'cmd.exe', 'wscript.exe', 'cscript.exe',
         'bash.exe', 'sh.exe', 'ffmpeg.exe', 'blender.exe', 'unity.exe', 'llama-server.exe', 'agy.exe', 'claude.exe')
_BY_NAME = ('claude.exe', 'agy.exe', 'ffmpeg.exe', 'llama-server.exe', 'unity.exe', 'blender.exe')     # told apart without a command line
_PS_VALUE = re.compile(r'(?i)^-(ex\w*|ep|w\w*|wd|v\w*|in\w*|o\w*|config\w*|settingsfile|psconsolefile)$')      # PowerShell switches that take a value
_PS_FILE = re.compile(r'(?i)^-(f|fi|fil|file)$')
_PS_CMD = re.compile(r'(?i)^-(c|co|com|comm|comma|comman|command|e|ec|en|enc\w*)$')
SCAN_PS = r"""# __MARK__
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$w = @(__NAMES__)
@(Get-CimInstance -Query 'SELECT ProcessId,ParentProcessId,Name,CreationDate,CommandLine,ExecutablePath FROM Win32_Process' -ErrorAction SilentlyContinue | ForEach-Object {
  $n = "$($_.Name)"
  [ordered]@{ n = $n; p = $_.ProcessId; pp = $_.ParentProcessId; s = $(try { ([DateTimeOffset]$_.CreationDate).ToUnixTimeSeconds() } catch { 0 }); c = $(if ($w -contains $n) { "$($_.CommandLine)" } else { '' }); x = $(if ($w -contains $n) { "$($_.ExecutablePath)" } else { '' }) } }) | ConvertTo-Json -Compress -Depth 2
"""


def snapshot():
    """[(pid, parent pid, name)] of every process, straight from Windows (no program is started); None when that fails"""
    if not WIN: return None
    try:
        import ctypes
        from ctypes import wintypes

        class PE(ctypes.Structure):
            _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD), ('th32ProcessID', wintypes.DWORD), ('th32DefaultHeapID', ctypes.c_size_t),
                        ('th32ModuleID', wintypes.DWORD), ('cntThreads', wintypes.DWORD), ('th32ParentProcessID', wintypes.DWORD),
                        ('pcPriClassBase', ctypes.c_long), ('dwFlags', wintypes.DWORD), ('szExeFile', ctypes.c_wchar * 260)]
        k = ctypes.WinDLL('kernel32', use_last_error=True)
        k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE; k.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
        k.Process32FirstW.argtypes = k.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(PE)); k.CloseHandle.argtypes = (wintypes.HANDLE,)
        h = k.CreateToolhelp32Snapshot(2, 0)               # TH32CS_SNAPPROCESS
        if not h or h == wintypes.HANDLE(-1).value: return None
        out = []
        try:
            e = PE(); e.dwSize = ctypes.sizeof(PE)
            ok = k.Process32FirstW(h, ctypes.byref(e))
            while ok:
                out.append((int(e.th32ProcessID), int(e.th32ParentProcessID), str(e.szExeFile)))
                ok = k.Process32NextW(h, ctypes.byref(e))
        finally: k.CloseHandle(h)
        return out or None
    except Exception: return None


def cim_scan(watch=WATCH, timeout=30):
    """every process {pid, ppid, name, since, cmd, exe}; command line and exe path only for the watched names. One hidden
    PowerShell. Raises when the query fails or answers nothing (there is always a process list), so a failed query is
    never mistaken for "none of these has a readable command line"."""
    if not WIN: return []
    ps = SCAN_PS.replace('__MARK__', MARK).replace('__NAMES__', ','.join("'%s'" % re.sub(r"[^A-Za-z0-9._ -]", '', n) for n in watch))
    r = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command', ps], capture_output=True, timeout=timeout,
                       creationflags=NOWIN, stdin=subprocess.DEVNULL)
    raw = json.loads((r.stdout or b'').decode('utf-8', 'replace').strip() or '[]')
    if isinstance(raw, dict): raw = [raw]
    out = [{'pid': int(_f(x.get('p'))), 'ppid': int(_f(x.get('pp'))), 'name': str(x.get('n') or ''), 'since': _f(x.get('s')), 'cmd': str(x.get('c') or ''),
            'exe': str(x.get('x') or '')} for x in raw if isinstance(x, dict)]
    if not out: raise RuntimeError('the process query answered nothing (exit %s) %s' % (r.returncode, (r.stderr or b'').decode('utf-8', 'replace').strip()[:120]))
    return out


def _scan_failed(state, e, now):
    """a failed command-line query: say so in state['err'] and wait longer before each new try (next pass, 15 s, 45 s ... 10 min)"""
    n = state['fail_n'] = state.get('fail_n', 0) + 1
    state['err'] = ('%s: %s' % (type(e).__name__, e))[:200]
    state['retry_at'] = now + min(600.0, 15.0 * (2 ** min(n - 1, 8) - 1))


def scan(state, watch=WATCH, min_age=10.0, registered=()):
    """the process list for classify(). state: a dict the caller keeps between calls. The cheap way: Windows' own process
    list every time; PowerShell only when a watched process is there for more than min_age seconds whose command line is not
    known yet (so a one-second helper never costs a PowerShell, and a steady PC costs none at all).
    When that PowerShell fails or times out, nothing is concluded: the processes stay "not read yet" (cmd None), the reason
    is in state['err'], and it is asked again with a growing pause. Only a query that ANSWERED and did not list a process
    (or listed it with no command line: it runs as another user) settles it as "not readable"."""
    if not WIN: return []
    wl = {n.lower() for n in watch}
    snap = snapshot(); now = time.time()
    known = state.setdefault('known', {}); seen = state.setdefault('seen', {})
    if snap is None:                                       # no cheap list on this Windows: ask CIM every time
        if now >= state.get('retry_at', 0):
            try:
                state['last'] = cim_scan(watch); state.update(cim_at=now, cim_n=state.get('cim_n', 0) + 1, err='', fail_n=0, retry_at=0)
            except Exception as e: _scan_failed(state, e, now)
        return state.get('last') or []
    keys = {(p, n.lower(), pp) for p, pp, n in snap}
    for kx in list(seen):
        if kx not in keys: seen.pop(kx, None)
    for kx in list(known):
        if kx not in keys: known.pop(kx, None)
    need = False; reg = {int(_f(x)) for x in registered if x}
    for kx in keys:
        seen.setdefault(kx, now)
        if kx[1] in wl and kx not in known and kx[0] not in reg and now - seen[kx] >= min_age: need = True
    if need and now >= state.get('retry_at', 0):
        try:
            for x in cim_scan(watch): known[(x['pid'], x['name'].lower(), x['ppid'])] = {'since': x['since'], 'cmd': x['cmd'], 'exe': x.get('exe') or ''}
            state.update(cim_at=now, cim_n=state.get('cim_n', 0) + 1, err='', fail_n=0, retry_at=0)
            for kx in keys:                                # asked, answered, and this one was not in the answer: do not ask again for it
                if kx[1] in wl and kx not in known and now - seen[kx] >= min_age: known[kx] = {'since': seen[kx], 'cmd': '', 'exe': ''}
        except Exception as e: _scan_failed(state, e, now)
    out = []
    for p, pp, n in snap:
        kn = known.get((p, n.lower(), pp))
        out.append({'pid': p, 'ppid': pp, 'name': n, 'since': kn['since'] if kn else 0.0, 'cmd': kn['cmd'] if kn else None, 'exe': kn.get('exe', '') if kn else '',
                    'seen': seen.get((p, n.lower(), pp), now)})
    return out


# ----------------------------------------------------------------------------- 3. plain words for a process
# always-on programs: (pattern on "exe name + exe path + script", what to call it). Never jobs, never "busy".
# What they start is a job, "started by" them. More patterns: the panel's setting activity_ignore / neuron.ini activity_ignore.
SERVICES = [
    (r'[\\/ ]panel\.py\b', 'Local-Brain'), (r'[\\/ ]neuron\.py\b', 'Neuron'),
    (r'Run-Queue\.ps1', 'the asset queue'), (r'Glia-Worker\.ps1', 'the Glia worker'), (r'Blend-Worker\.ps1', 'the Blender worker'),
    (r'mcp[_-]?server|[_-]mcp\b|[_-]mcp\.(py|js|exe)|\bmcp[\\/ ]|blender-mcp|modelcontextprotocol', 'an MCP server'),
    (r'bigbrain_ui\.py', 'the BigBrain window'), (r'ComfyUI.*[\\/ ]main\.py', 'ComfyUI'),
    (r'_serve\.py|_srv\.py|[_-]server\.py|http\.server|[\\/ ]serve\.(py|js)\b', 'a small web server'),     # Dec 8: tripo_srv.py held the gate
    (r'Sync-Assets\.ps1.* -watch\b', 'the asset sync'),      # Dec 8: its -Watch copy runs all day (a one-off sync is still a job)
    (r'LibreHardwareMonitor', 'the hardware monitor'), (r'HW-Logger|GPU-Watch|Hardware-?Log', 'the hardware logger'),
    (r'Gemini-Mailbox', 'the Gemini mailbox'), (r'llama-server', 'a llama.cpp model server'),
    # Dec 9: other apps' own background helpers are never hub work. Adobe Creative Cloud starts its node.exe (js\main.js) at
    # every sign-in and it runs for ever, so it held the update gate all evening. Any node.exe that ships inside an app's folder
    # under Program Files (not a Node.js install) counts the same.
    (r'Adobe Creative Cloud|[\\/]Adobe[\\/]', 'Adobe Creative Cloud (background)'),
    (r'Program Files(?: \(x86\))?[\\/](?!nodejs[\\/])[^\\/]+[\\/](?:[^\\/]+[\\/])*node\.exe', "an app's own background helper"),
    (r'Start-Panel\.ps1|Launch-All\.ps1|Neuron\.ps1', 'a Local-Brain starter'),
]
# who a parent process is, for "started by"
ACTORS = {'claude.exe': 'a Claude chat', 'antigravity.exe': 'Antigravity (Gemini)', 'agy.exe': 'the Gemini CLI', 'code.exe': 'VS Code',
          'svchost.exe': 'a scheduled task', 'taskeng.exe': 'a scheduled task', 'taskhostw.exe': 'a scheduled task',
          'explorer.exe': 'you (by hand)', 'windowsterminal.exe': 'you (a terminal window)', 'openconsole.exe': 'you (a terminal window)',
          'sshd.exe': 'someone over SSH'}
# known jobs: (pattern on the script's file name, label). Everything else is named by its script.
LABELS = [(r'video[_-]?check', 'video checker'), (r'^relief_run\.py$', 'walls / relief pass'), (r'^ask_brain\.py$', 'ask the brain')]
# programs that sit and watch for hours (popup_spy.py, GPU-Watch, a "wait for the build" script): named on the "also" line,
# never counted as work and never a reason to hold an update. By the script's name; registered work is never one of these.
WATCHERS = re.compile(r'(?i)watch|monitor|spy|(?:^|[\W_])(?:wait|waiting|sleep|poll|tail|idle)(?:$|[\W_])')
_LAUNCHERS = ('cmd.exe', 'powershell.exe', 'pwsh.exe', 'wscript.exe', 'cscript.exe', 'bash.exe', 'sh.exe')     # only shells are "just a starter"
_GENERIC = {'main.py', '__main__.py', 'run.py', 'app.py', 'server.py', 'index.js', 'cli.js', 'main.js', 'server.js', 'start.bat', 'run.bat', 'run.ps1'}
_SECRET = re.compile(r'(?i)key|token|secret|passw|bearer|auth')
_SCRIPT_EXT = r'\.(?:py|pyw|ps1|bat|cmd|vbs|js|mjs|ts|sh)'


def _split(cmd): return [a if a or not b else b for a, b in re.findall(r'"([^"]*)"|(\S+)', cmd or '')]
def _base(p): return os.path.basename(str(p or '').replace('\\', '/').rstrip('/'))


_FILEISH = re.compile(r'^[\w .()+,~#-]{1,60}$')
_SWITCH = re.compile(r'^(?:-|/[A-Za-z?]{1,14}(?::|$))')    # -x  --x  --x=value  /x  /x:value


def _safe_name(a):
    """the file name of an argument that is plainly a file or folder, else ''. Plainly = it has a rooted folder in front
    (D:\\x\\clips, .\\out, /c/x) or an ending like .json. Never shown: anything with @ (an e-mail address, user:pw@host),
    a web address, name=value, user:password, host:port, a word with key / token / secret / passw in it, and bare words
    (a bare word after a program can be a password as easily as a mode)."""
    if not a or '@' in a or '://' in a or '=' in a or _SECRET.search(a): return ''
    if re.search(r'^[^\\/]*:(?![\\/])', a) or re.search(r':', a[2:]): return ''
    b = _base(a); ext = bool(re.search(r'\.[A-Za-z0-9]{1,5}$', b))
    if not b or not _FILEISH.match(b) or b.strip('.') == '': return ''
    if not ext and not re.match(r'^(?:[A-Za-z]:[\\/]|[\\/.~])', a): return ''
    if not ext and len(b) >= 24 and not re.search(r'[ ._-]', b): return ''
    return b[:40]


def _nice(path):
    """a script's name for people: its file name; with its folder when the name alone says nothing (main.py, index.js)"""
    b = _base(path)
    if not _FILEISH.match(b) or _SECRET.search(b): return '(name not shown)'
    if b.lower() in _GENERIC:
        par = _base(os.path.dirname(str(path).replace('\\', '/')))
        if par and _FILEISH.match(par): return par + '/' + b
    return b


def _args_txt(rest, n=3):
    """what may be shown of a command's arguments: the names of files and folders, nothing else. A command line can hold
    a password, a PIN, an API key or an e-mail address, and these lines go to pages that need no PIN (/api/x/status, every
    Neuron's Cluster tab, the wall panel). So: every switch is dropped together with the word after it (-Pin 4321,
    --password x, /user bob), --x=value is dropped whole, and what is left must pass _safe_name."""
    out, skip = [], False
    for a in rest:
        if len(out) >= n: break
        if not a: continue
        if _SWITCH.match(a): skip = '=' not in a; continue
        if skip: skip = False; continue
        b = _safe_name(a)
        if b: out.append(b)
    return ' '.join(out)[:70]


def _py_script(args):
    i = 0
    while i < len(args):
        x = args[i]
        if x == '-m' and i + 1 < len(args): return 'module ' + args[i + 1], args[i + 2:], True
        if x == '-c': return '', [], True
        if x in ('-W', '-X') and i + 1 < len(args): i += 2; continue
        if x.startswith('-'): i += 1; continue
        return x, args[i + 1:], False
    return '', [], False


def _known(script, rest, generic):
    b = _base(script)
    for rx, label in LABELS:
        if re.search(rx, b, re.I): return label, _args_txt(rest, 2)
    return generic, (_nice(script) + ' ' + _args_txt(rest)).strip()


_SH_SKIP = ('cd', 'export', 'source', 'set', 'pushd', '.', 'true')
_SH_LOOP = ('until', 'while', 'for', 'sleep', 'wait', 'timeout', 'if', '[', '{', '(')


def _shell_what(c):
    '''what a shell one-liner runs, in one safe word: "wait loop" (until / while / for ... sleep) or the program's name.
    Never the line itself. Claude Code wraps a chat's command as: bash -c "source <snapshot> && ... && eval '<command>' ..."'''
    m = re.search(r"eval '(.*)$", c or '', re.S) or re.search(r'''\s-[a-z]*c\s+["']?(.*)$''', c or '', re.S)
    body = m.group(1) if m else ''
    for seg in re.split(r';|&&|\|\|', body)[:6]:
        w = re.match(r'''[\s\\"'(]*([\w./:\\\[{-]+)(=?)''', seg)
        if not w or w.group(2): continue                   # nothing, or a variable being set
        first = re.sub(r'(?i)\.exe$', '', _base(w.group(1).replace('\\', '/')))
        if first.lower() in _SH_SKIP: continue
        if not re.match(r'^[\w.+\[{-]+$', first): return ''      # not plainly a program's name: say nothing
        return 'wait loop' if first.lower() in _SH_LOOP else first[:24]
    return ''


def _app_arg(cmd, flag):
    m = re.search(r'(?i)(?:^|\s)' + re.escape(flag) + r'\s+("([^"]+)"|(\S+))', cmd or '')
    return (m.group(2) or m.group(3) or '') if m else ''


def describe(name, cmd, services=(), exe=''):
    """one process in plain words: {'role', 'label', 'detail', 'kind'}.
    role: job (work), open (a program someone has open: shown, never "busy"), service (always on), actor (a chat program:
    only says who started things), wrap (a shell that only runs something else), shell (an open prompt), skip."""
    n = (name or '').lower(); c = cmd or ''; a = _split(c); args = a[1:]
    R = lambda role, label='', detail='', kind='': {'role': role, 'label': label, 'detail': detail[:90], 'kind': kind, 'script': _base(script).lower()}
    script = ''
    if MARK in c: return R('skip')
    if cmd is None: return R('pending')                    # too new: its command line has not been read yet
    if c == '' and n not in _BY_NAME:                      # runs as admin / another user: Windows hides its command line
        return R('service', '%s (runs as another user: not readable)' % re.sub(r'(?i)\.exe$', '', name or '?'))
    script, rest, inline, generic, kind = '', [], False, '', 'script'
    if n in ('python.exe', 'pythonw.exe', 'py.exe'):
        script, rest, inline = _py_script(args); generic = 'Python script'
    elif n in ('powershell.exe', 'pwsh.exe'):
        generic = 'PowerShell script'
        i, pos = 0, []
        while i < len(args):
            x = args[i]
            if _PS_FILE.match(x) and i + 1 < len(args): script = args[i + 1]; rest = args[i + 2:]; break
            if _PS_CMD.match(x): inline = True; break
            if _PS_VALUE.match(x): i += 2; continue
            if not x.startswith('-'): pos.append(x)
            i += 1
        if not script and not inline:
            if not pos: return R('shell')                  # an open PowerShell window
            if re.search(r'(?i)\.ps1$', pos[0]): script, rest = pos[0], pos[1:]
            else: inline = True
        if inline:                                         # -Command "& 'D:\x\Thing.ps1' ...": the script is the job
            tail = c.split(a[0], 1)[1] if a and a[0] in c else c
            m2 = re.search(r'''["']([^"']+\.ps1)["']''', tail, re.I) or re.search(r'''([^\s"'|;&<>(]+\.ps1)\b''', tail, re.I)
            if m2: script, rest, inline = m2.group(1).strip(), [], False
    elif n == 'cmd.exe':
        generic = 'batch file'
        m = re.search(r'(?i)\s/c\s*(.*)$', c)                # /k = a prompt someone keeps open: not a job
        if not m: return R('shell')
        body = m.group(1).strip().strip('"').strip()
        mb = re.match(r'"?([^"|&<>]+?\.(?:bat|cmd))\b"?(.*)$', body, re.I)
        if mb: script = mb.group(1).strip(); rest = _split(mb.group(2))
        else:
            first = _split(body)[:1]
            return R('wrap', 'command', re.sub(r'[^\w.+-]', '', re.sub(r'(?i)\.exe$', '', _base(first[0].strip('"\'')))) [:24] if first else '', 'command')
    elif n in ('wscript.exe', 'cscript.exe'):
        generic = 'script'
        sc = [x for x in args if re.search(_SCRIPT_EXT + r'$', x, re.I)]
        if not sc: return R('skip')
        real = [x for x in sc if not re.search(r'(?i)\.(vbs|js)$', x)]      # Run-Hidden.vbs Some.bat: the .bat is the job
        script = (real or sc)[-1]; rest = args[args.index(script) + 1:]
    elif n in ('bash.exe', 'sh.exe'):
        generic = 'shell script'
        if any(re.match(r'^-[a-z]*c$', x) for x in args): return R('wrap', 'shell command', _shell_what(c), 'command')
        plain = [x for x in args if not x.startswith('-')]
        if not plain: return R('shell')
        script = plain[0]; rest = args[args.index(script) + 1:]
    elif n == 'node.exe':
        generic = 'node script'
        plain = [x for x in args if not x.startswith('-')]
        script = plain[0] if plain else ''; rest = args[args.index(script) + 1:] if script else []
        if not script: return R('shell')
    subject = '%s %s %s %s' % (name, a[0] if a else '', exe or '', script)      # exe: where the program really is (python started as plain "python" from ComfyUI's folder)
    if n in ('powershell.exe', 'pwsh.exe', 'cmd.exe') and (inline or not script): subject = '%s %s' % (name, c)
    elif script: subject += ' ' + ' '.join(x for x in rest if x.startswith('-'))     # switch names only (-Watch), never their values
    for rx, friendly in list(SERVICES) + [(x, '') for x in services if x]:
        try:
            if re.search(rx, subject, re.I): return R('service', friendly or (_nice(script) if script else re.sub(r'(?i)\.exe$', '', name)), _nice(script) if script else '')
        except re.error: continue
    if n == 'claude.exe' or (n == 'node.exe' and re.search(r'(?i)claude-code|@anthropic-ai|[\\/]claude[\\/]', script)): return R('actor', 'a Claude chat')
    if n == 'unity.exe':
        proj = _base(_app_arg(c, '-projectPath'))
        if re.search(r'(?i)(?:^|\s)-batchmode\b', c):
            what = 'Unity build' if re.search(r'(?i)-(buildTarget|executeMethod|build\w*Player)\b', c) else 'Unity batch job'
            meth = _app_arg(c, '-executeMethod')
            return R('job', what, ' '.join(x for x in (proj, meth.split('.')[-1] if meth else '') if x), 'unity')
        return R('open', 'Unity editor open', proj, 'unity')
    if n == 'blender.exe':
        if re.search(r'(?:^|\s)(-b|--background)\b', c):
            mb = re.search(r'"([^"]+\.blend)"|(\S+\.blend)\b', c); blend = _base(mb.group(1) or mb.group(2)) if mb else ''
            return R('job', 'Blender background job', ' '.join(x for x in (blend, _base(_app_arg(c, '--python') or _app_arg(c, '-P'))) if x), 'blender')
        return R('open', 'Blender open', '', 'blender')
    if n == 'ffmpeg.exe':
        outs = re.findall(r'"([^"]+\.(?:mp4|mkv|mov|webm|m4a|mp3|wav|png|jpg|gif))"|(\S+\.(?:mp4|mkv|mov|webm|m4a|mp3|wav|png|jpg|gif))\b', c)
        last = [x or y for x, y in outs][-1:] if outs else []
        return R('job', 'ffmpeg encode', _base(last[0]) if last else '', 'video')
    if n == 'agy.exe': return R('job', 'Gemini CLI (agy)', '', 'ai')
    if n == 'llama-server.exe': return R('service', 'a llama.cpp model server')
    if inline or not script:
        if n in ('python.exe', 'pythonw.exe', 'py.exe'):
            return R('wrap', 'Python', 'inline code', 'command') if inline and not script else R('shell') if not script else R('job', 'Python', script, 'script')
        return R('wrap', 'PowerShell command' if n != 'cmd.exe' else 'command', '', 'command')
    if n in ('python.exe', 'pythonw.exe', 'py.exe') and _base(script).lower() == 'activity.py' and rest[:1] == ['run']: return R('wrap', 'command', '', 'command')
    label, detail = _known(script, rest, generic)
    return R('job', label, detail, kind)


def classify(procs, entries=(), own_pids=(), own_name='Local-Brain', services=(), now=None, min_age=10.0, pc=None, named=None):
    """the process list + the registry -> {'jobs': [...], 'services': [...]}.
    job: {id, label, detail, kind, by, started, pid, pids, n, source ('registry' / 'scan'), open, weak, idle, watch, progress}
    named: {pid: 'ComfyUI'} = processes the caller started itself as always-on programs (Neuron's own ComfyUI)"""
    now = now or time.time(); pc = pc or this_pc(); named = named or {}
    entries = [x for x in (_norm(e) for e in entries) if x]
    P = {p['pid']: p for p in procs if p.get('pid')}
    wl = set(WATCH); own = {int(x) for x in own_pids if x}
    reg = {}
    for e in entries:
        pid = int(e.get('pid') or 0)
        if pid and same_pc(e.get('pc'), pc): reg[pid] = e
    wrappers = {int(e.get('wrapper_pid') or 0) for e in entries} - {0}
    D = {}; kids = {}
    for p in procs: kids.setdefault(p.get('ppid'), []).append(p)
    for pid, p in P.items():
        if p['name'].lower() in wl or pid in reg:
            d = describe(p['name'], p.get('cmd'), services, p.get('exe') or '') if p['name'].lower() in wl else {'role': 'job', 'label': p['name'], 'detail': '', 'kind': '', 'script': ''}
            if pid in wrappers: d = dict(d, role='wrap')
            if pid in own and pid not in reg: d = dict(d, role='service', label=own_name)
            elif pid in named and pid not in reg: d = dict(d, role='service', label=str(named[pid])[:40], detail='')
            D[pid] = d

    def parents(pid):
        """the chain of parents, nearest first; stops when a parent is gone or its number was taken by a newer process"""
        out, cur, n = [], P.get(pid), 0
        while cur and n < 16:
            par = P.get(cur.get('ppid'))
            if not par or par['pid'] == cur['pid']: break
            if par.get('since') and cur.get('since') and par['since'] > cur['since'] + 3: break
            out.append(par); cur = par; n += 1
        return out

    # a venv's python starts the real python with the same script: the child of a service running the same script is that service
    for pid, d in D.items():
        pd = D.get(P[pid].get('ppid'))
        if d['role'] == 'job' and pid not in reg and pd and pd['role'] == 'service' and d.get('script') and d['script'] == pd.get('script'):
            d.update(role='service', label=pd['label'], detail=pd['detail'])
    # a script whose only point is to start a service (Start-X.bat -> the service) is not a job: it is looked through
    for pid, d in D.items():
        if d['role'] != 'service': continue
        for par in parents(pid):
            pd = D.get(par['pid'])
            if par['pid'] in own or (pd and pd['role'] in ('service', 'actor')): break
            if pd and pd['role'] in ('job', 'wrap') and par['pid'] not in reg and par['name'].lower() in _LAUNCHERS: pd['role'] = 'launcher'
    groups, by_of, has_job_below = {}, {}, set()
    for pid, d in D.items():
        if d['role'] not in ('job', 'open', 'wrap', 'pending'): continue
        top = pid if d['role'] in ('job', 'open') or pid in reg else None
        who = ''; passed = []; wtop = None
        if d['role'] == 'wrap' and pid not in reg and P[pid].get('ppid') in own: continue      # the app's own one-line helper commands
        if pid not in reg:
            for par in parents(pid):
                pd = D.get(par['pid']); nm = par['name'].lower()
                if par['pid'] in reg: top = par['pid']; who = ''; break
                if par['pid'] in own: who = own_name; break
                if pd and pd['role'] == 'service': who = pd['label']; break
                if pd and pd['role'] == 'actor': who = pd['label']; break
                if pd and pd['role'] in ('job', 'open'): top = par['pid']; who = ''; continue
                if pd and pd['role'] in ('wrap', 'launcher', 'pending', 'shell'):
                    passed.append(par['pid'])
                    if pd['role'] == 'wrap' and par['pid'] not in wrappers: wtop = par['pid']
                    continue
                if nm in ACTORS: who = ACTORS[nm]; break
        else:
            for par in parents(pid):
                pd = D.get(par['pid']); nm = par['name'].lower()
                if par['pid'] in own: who = own_name; break
                if pd and pd['role'] in ('service', 'actor'): who = pd['label']; break
                if nm in ACTORS: who = ACTORS[nm]; break
        if top is None:
            if d['role'] == 'pending': continue
            top = wtop or pid                              # a bare shell command with no job above it (nested shells: the outer one)
        elif d['role'] in ('job', 'open') or pid in reg: has_job_below.update(passed)
        groups.setdefault(top, []).append(pid)
        if top == pid: by_of[pid] = who
        elif who and top not in by_of: by_of[top] = who
    jobs = []
    for top, members in groups.items():
        d, p, e = D[top], P[top], reg.get(top)
        if d['role'] == 'wrap' and not e and (top in has_job_below or top in wrappers): continue
        if d['role'] == 'wrap' and not e and any(D[m]['role'] in ('job', 'open') for m in members if m != top): continue
        started = float((e or {}).get('started') or p.get('since') or p.get('seen') or now)
        if not e and now - started < min_age: continue
        if top not in by_of:                               # a folded child found the top first: ask the top itself
            who = ''
            for par in parents(top):
                pd = D.get(par['pid']); nm = par['name'].lower()
                if par['pid'] in own: who = own_name; break
                if pd and pd['role'] in ('service', 'actor'): who = pd['label']; break
                if nm in ACTORS: who = ACTORS[nm]; break
            by_of[top] = who
        label, detail = (e['name'], e.get('detail') or '') if e else (d['label'], d['detail'])
        weak = d['role'] == 'wrap' and not e               # a bare shell command: shown, but nobody waits for it
        # a .bat with nothing running under it sits at its "pause" / a question (Merge-When-Idle.bat ends that way): not work
        idle = (not e and d['role'] == 'job' and p['name'].lower() == 'cmd.exe' and set(members) <= {top}
                and not any(k['name'].lower() != 'conhost.exe' for k in kids.get(top, []) if k['pid'] != top))
        if weak and not detail:                            # say what it runs: the names of the programs under it (never the command line)
            nm = []
            for m in members:
                for k in kids.get(m, []):
                    x = re.sub(r'(?i)\.exe$', '', k['name'])
                    if k['pid'] not in members and x.lower() not in ('conhost', 'bash', 'sh', 'cmd') and x not in nm: nm.append(x)
            detail = ', '.join(nm[:3])
        who = (e or {}).get('by') or by_of.get(top) or ''
        if not e and d['role'] == 'job' and who == 'a Claude chat' and label in ('Python script', 'PowerShell script', 'batch file', 'node script', 'script'):
            label = 'Claude chat script'
        jobs.append({'id': (e or {}).get('id') or 'pid-%d' % top, 'label': label, 'detail': detail, 'kind': (e or {}).get('kind') or d['kind'], 'by': who,
                     'started': started, 'pid': top, 'pids': sorted(set(members) | {top})[:16], 'n': len(set(members) - {top}),
                     'source': 'registry' if e else 'scan', 'open': d['role'] == 'open' and not e, 'weak': weak, 'idle': idle,
                     'watch': bool(not e and d['role'] == 'job' and WATCHERS.search('%s %s' % (d.get('script') or '', d['label']))), 'progress': (e or {}).get('progress')})
    for e in entries:                                      # registered work whose process the scan does not see (or that has none)
        pid = int(e.get('pid') or 0)
        if pid and pid in groups and same_pc(e.get('pc'), pc): continue
        jobs.append({'id': e['id'], 'label': e.get('name') or '?', 'detail': e.get('detail') or '', 'kind': e.get('kind') or '', 'by': e.get('by') or '',
                     'started': float(e.get('started') or now), 'pid': pid, 'pids': [pid] if pid else [], 'n': 0, 'source': 'registry', 'open': False, 'weak': False, 'idle': False, 'watch': False,
                     'progress': e.get('progress')})
    jobs.sort(key=lambda j: (j['open'] or j['idle'], j['source'] != 'registry', j['started']))      # registered work first, then the longest-running
    sv = {}
    for pid, d in D.items():
        if d['role'] == 'service':
            s = sv.setdefault(d['label'], {'name': d['label'], 'n': 0, 'since': 0.0, 'what': []})
            s['n'] += 1; s['since'] = min(x for x in (s['since'] or 9e18, P[pid].get('since') or 9e18)); s['since'] = 0.0 if s['since'] >= 9e18 else s['since']
            if d['detail'] and d['detail'] not in s['what']: s['what'].append(d['detail'])
    return {'jobs': jobs, 'services': sorted(sv.values(), key=lambda s: s['name'])}


def view(procs, entries=(), own_pids=(), own_name='Local-Brain', services=(), now=None, min_age=10.0, old_h=12.0, pc=None, named=None):
    '''what the status views draw: {'jobs': real work now, 'also': other things worth a line, 'services': always-on programs}.
    Not counted as work, so a PC is not "busy" forever, but still named under "also":
      - bare shell one-liners (mostly a chat's wait loop), counted per starter;
      - programs someone has open (the Unity editor, Blender), a .bat window sitting at its "press any key";
      - watchers and monitors (WATCHERS: popup_spy.py, anything named *watch* / *monitor* / *spy* / wait / sleep / poll);
      - unregistered programs running longer than old_h hours (a server a chat left behind days ago).
    Registered work is always a job, however old.'''
    now = now or time.time()
    entries = [x for x in (_norm(e) for e in entries) if x]
    c = classify(procs, entries, own_pids, own_name, services, now, min_age, pc, named)
    jobs, also, weak, old = [], [], {}, []
    for j in c['jobs']:
        age = now - j['started']; what = j['label'] + (': ' + j['detail'] if j['detail'] else '')
        if j['source'] != 'scan': jobs.append(j)
        elif j['weak']: weak.setdefault(j['by'] or 'someone', []).append(j['detail'] or 'command')
        elif j['open']: also.append(what)
        elif j['watch']: also.append('watching in the background: %s (%s%s)' % (what, 'started by %s, ' % j['by'] if j['by'] else '', ago(age)))
        elif j['idle']: also.append('%s is waiting at its prompt%s' % (what, ' (started by %s)' % j['by'] if j['by'] else ''))
        elif old_h and age > old_h * 3600: old.append('left running %s: %s%s' % (ago(age), what, ' (started by %s)' % j['by'] if j['by'] else ''))
        else: jobs.append(j)
    for who, ds in sorted(weak.items()):
        kinds = sorted(set(ds), key=ds.index)
        also.append('%d shell command%s started by %s (%s)' % (len(ds), '' if len(ds) == 1 else 's', who, ', '.join(kinds[:3])))
    regp = {e['pid'] for e in entries}; wl = set(WATCH)       # programs the scan could not read for two minutes: say so, never hide it
    unread = sum(1 for p in procs if p.get('cmd') is None and str(p.get('name') or '').lower() in wl and p.get('pid') not in regp and now - _f(p.get('seen'), now) > 120)
    if unread: old.append('%d running program%s not identified yet (the scan could not read %s; it keeps trying)' % (unread, '' if unread == 1 else 's', 'it' if unread == 1 else 'them'))
    return {'jobs': jobs, 'also': also + old,
            'services': ['%s%s' % (x['name'], ' x%d' % x['n'] if x['n'] > 1 else '') for x in c['services']]}


def ago(secs):
    secs = max(0, int(secs))
    return '%d s' % secs if secs < 90 else '%d min' % (secs // 60) if secs < 5400 else '%.1f h' % (secs / 3600.0) if secs < 172800 else '%d days' % (secs // 86400)


def job_line(j, now=None):
    """one job in a line: 'video checker: clips-kzm6 (started by a Claude chat, 42 min, +2 helpers)'"""
    bits = [x for x in ('started by ' + j['by'] if j.get('by') else '', ago((now or time.time()) - j['started']), '+%d helper%s' % (j['n'], '' if j['n'] == 1 else 's') if j.get('n') else '') if x]
    return '%s%s (%s)' % (j['label'], ': ' + j['detail'] if j.get('detail') else '', ', '.join(bits))


# ----------------------------------------------------------------------------- the command line
def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog='activity.py', description='Say what is running on this PC, so every status view shows it.')
    ap.add_argument('--dir', default=None, help='the Activity folder (default: the install\'s own)')
    sub = ap.add_subparsers(dest='do')
    def common(p):
        p.add_argument('--name', default=''); p.add_argument('--kind', default=''); p.add_argument('--by', default=''); p.add_argument('--detail', default='')
    r = sub.add_parser('run', help='run a command (no window) as a registered job: run --name "video check" -- python check.py'); common(r)
    r.add_argument('cmd', nargs=argparse.REMAINDER)
    s = sub.add_parser('start', help='register a job; prints its id'); common(s)
    s.add_argument('--pid', type=int, default=0, help='the process doing the work (the entry goes when it does)')
    s.add_argument('--beat-s', type=float, default=0, help='"I send a heartbeat at least this often" (seconds)')
    s.add_argument('--max-min', type=float, default=0, help='with no --pid and no heartbeat: drop the entry after this many minutes (default 240)')
    b = sub.add_parser('beat', help='heartbeat: still running'); b.add_argument('id'); b.add_argument('--progress', type=float, default=None); b.add_argument('--detail', default=None)
    e = sub.add_parser('end', help='the job is done'); e.add_argument('id')
    l = sub.add_parser('list', help='what is registered now'); l.add_argument('--json', action='store_true')
    sc = sub.add_parser('scan', help='what the process scan sees on this PC (jobs and services)'); sc.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    if a.do == 'run':
        cmd = a.cmd[1:] if a.cmd[:1] == ['--'] else a.cmd
        if not cmd: ap.error('run needs a command after --')
        return run_cmd(cmd, a.name or _base(cmd[0]), a.kind, a.by, a.detail or _args_txt(cmd[1:]), a.dir)
    if a.do == 'start':
        if not a.name: ap.error('start needs --name')
        print(start(a.name, a.kind, a.by, a.detail, pid=a.pid, beat_s=a.beat_s, max_min=a.max_min, dir=a.dir)); return 0
    if a.do == 'beat': return 0 if beat(a.id, a.progress, a.detail, a.dir) else 1
    if a.do == 'end': return 0 if end(a.id, a.dir) else 1
    if a.do == 'list':
        es = entries(a.dir)
        if a.json: print(json.dumps(es)); return 0
        for x in es: print('%-34s %-10s %8s  %s%s%s' % (x['id'][:34], x.get('kind') or '-', ago(time.time() - x['started']), x['name'],
                                                         ' (' + x['detail'] + ')' if x.get('detail') else '', '  by ' + x['by'] if x.get('by') else ''))
        if not es: print('Nothing registered.')
        return 0
    if a.do == 'scan':
        st = {}; scan(st, min_age=0); v = view(scan(st, min_age=0), entries(a.dir), own_pids=[os.getpid()], own_name='this scan', min_age=0)
        if a.json: print(json.dumps(v)); return 0
        print('Jobs:'); [print('  ' + job_line(j)) for j in v['jobs']] or print('  none')
        print('Also (not counted as work):'); [print('  ' + x) for x in v['also']] or print('  nothing')
        print('Always-on programs: ' + (', '.join(v['services']) or 'none'))
        return 0
    ap.print_help(); return 2


if __name__ == '__main__':
    sys.exit(main())

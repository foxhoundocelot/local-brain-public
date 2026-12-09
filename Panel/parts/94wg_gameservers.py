# 94wg_gameservers.py - playtest game servers on an idle PC (Dec 8, game-servers branch)
#
# A server type is a recipe file Panel\gameservers\<type>.json (dedicated-exe.json is the generic one): which build files it
# takes (.exe), the program's arguments as a template whose only blanks are {port} {map} {maxplayers} (each filled from a
# checked field, never typed command lines), the default port, udp or tcp, whether it may use the graphics card.
#   Start (Jobs page wizard, the runner or the workloads list): type + build (a file from the builds folder on the cluster
#   share, or a path on that PC when the recipe allows it) + an idle PC (online, not paused, not on battery, not held on the
#   Callosum board, no Glia / Blender / runner / card job, CPU not busy). The hub starts the program there with the signed
#   node_run, keeps its pid, holds <pc>:cpu (and the PC's cards when the GPU box is ticked) on the board as lb-gameservers for
#   as long as it runs, and shows the address (LAN ip from the heartbeat, the Tailscale name when the hub knows it).
#   Stop: kills that pid (and its children) on the PC - only when the pid is still the same program - and lets go of the hold.
#   Watch (every gs_watch_s, 60 s): stops a server when nobody played for gs_idle_min minutes (TCP: established connections
#   on its port; UDP: the server program's network/disk traffic, a guess), when the PC's owner starts using it (a pause_when
#   program runs, the PC is paused, on battery, a chat holds the PC on the board, or - setting gs_stop_on_input - someone
#   touched the keyboard / mouse there), or after gs_max_hours. A server that closed by itself is marked ended.
#   State: <LocalAI>\GameServers\state.json (running + the last 50 in history), so a restart keeps the holds and the watch.
#   GET /api/x/gameservers (?builds=<type>), POST /api/x/gameservers {action: start|stop|preview|settings}
#   runner {"tool":"gameservers","action":"types|pcs|builds|preview|start|stop|state|settings", ...}
#   workloads list: id game-servers, kind game-server.
CFG.setdefault('gs_idle_min', 20)
CFG.setdefault('gs_max_hours', 6)
CFG.setdefault('gs_watch_s', 60)
CFG.setdefault('gs_stop_on_input', False)
GS_DIR = J(ROOT, 'GameServers')
GS_STATE = J(GS_DIR, 'state.json')
GS_RECIPES = J(HERE, 'gameservers')
GS_FIELDS = ('port', 'map', 'maxplayers')
GS_LIVE = ('starting', 'running', 'stopping')
GS_HISTORY_MAX = 50
GS_TOKEN_RE = re.compile(r'^[A-Za-z0-9_\-+=:./,]+$')
GS_MAP_RE = re.compile(r'^[A-Za-z0-9_\-.]{0,64}$')
GS_PCPATH_RE = re.compile(r'^[A-Za-z]:\\[^"\'`$;&|<>*?\r\n%]{1,220}$')
GS = {'lock': threading.RLock(), 'servers': {}, 'history': [], 'error': '', 'recipe_error': '', 'ts': (0.0, {}), 'watch_at': ''}


# ---------------------------------------------------------------- state
def gs_load():
    d = load_json(GS_STATE, None)
    if isinstance(d, dict):
        with GS['lock']:
            GS['servers'] = {k: v for k, v in (d.get('servers') or {}).items() if isinstance(v, dict)}
            GS['history'] = [h for h in (d.get('history') or []) if isinstance(h, dict)][-GS_HISTORY_MAX:]
            # agy review: a start cut off by a restart had no pid and stayed 'starting' (PC held for good, no Stop button)
            for sid, rec in list(GS['servers'].items()):
                if rec.get('state') != 'running' or not rec.get('pid'):
                    GS['servers'].pop(sid)
                    rec.update(state='failed', ended=time.time(), note='Local-Brain restarted while this server was %s: check %s by hand, '
                               'the program may be running there' % (rec.get('state') or 'starting', rec.get('pc') or 'the PC'))
                    GS['history'].append(rec)
            GS['history'] = GS['history'][-GS_HISTORY_MAX:]


def gs_save():
    try:
        os.makedirs(GS_DIR, exist_ok=True)
        with GS['lock']: d = json.loads(json.dumps({'servers': GS['servers'], 'history': GS['history'][-GS_HISTORY_MAX:]}, default=str))
        save_json(GS_STATE, d)
    except Exception as e: GS['error'] = 'could not save the game server list: %s' % str(e)[:200]


# ---------------------------------------------------------------- recipes (server types)
def gs_template_ok(tpl):
    """'' when an args template only has safe words and the three blanks, else why not"""
    if not isinstance(tpl, str) or len(tpl) > 400: return 'args must be text (400 characters at most)'
    for tok in tpl.split():
        names = re.findall(r'\{(\w+)\}', tok)
        bad = [n for n in names if n not in GS_FIELDS]
        if bad: return 'unknown blank {%s} (only {port} {map} {maxplayers})' % bad[0]
        rest = re.sub(r'\{\w+\}', '', tok)
        if '{' in rest or '}' in rest or (rest and not GS_TOKEN_RE.match(rest)): return 'unsafe word in args: %s' % tok[:40]
    return ''


def gs_recipes():
    """{type: recipe} from Panel\\gameservers\\*.json; a broken file is named in GS['recipe_error'] and left out"""
    out, bad = {}, []
    for f in sorted(glob.glob(J(GS_RECIPES, '*.json'))):
        r = load_json(f, None)
        t = os.path.splitext(os.path.basename(f))[0]
        why = '' if isinstance(r, dict) and re.match(r'^[a-z0-9][a-z0-9-]{0,40}$', t) else 'not a server type'
        if not why: why = gs_template_ok(r.get('args', ''))
        if not why and r.get('protocol', 'udp') not in ('udp', 'tcp'): why = 'protocol must be udp or tcp'
        if why: bad.append('%s (%s)' % (os.path.basename(f), why)); continue
        try: out[t] = gs_recipe_clean(t, r)
        except Exception as e: bad.append('%s (%s)' % (os.path.basename(f), str(e)[:60]))
    GS['recipe_error'] = ('broken server types: ' + ', '.join(bad)) if bad else ''
    return out


def gs_recipe_clean(t, r):
    b = r.get('build') if isinstance(r.get('build'), dict) else {}
    try: port = int(r.get('port') or 7777)
    except (TypeError, ValueError): port = 7777
    try: maxp = int(r.get('maxplayers') or 8)
    except (TypeError, ValueError): maxp = 8
    try: cap = int(r.get('maxplayers_cap') or 64)
    except (TypeError, ValueError): cap = 64
    cap = max(1, min(1000, cap))
    try: udp_kb = max(1.0, float(r.get('udp_active_kb_min') or 64))
    except (TypeError, ValueError): raise ValueError('udp_active_kb_min must be a number')
    maps = r.get('maps') if isinstance(r.get('maps'), list) else []
    ext = b.get('ext') if isinstance(b.get('ext'), list) else ['.exe']
    return {'type': t, 'title': str(r.get('title') or t)[:80], 'what': str(r.get('what') or '')[:400], 'args': r.get('args') or '',
            'protocol': r.get('protocol', 'udp'), 'port': max(1024, min(65535, port)), 'maxplayers': max(1, min(cap, maxp)),
            'maxplayers_cap': cap, 'map': str(r.get('map') or '') if GS_MAP_RE.match(str(r.get('map') or '')) else '',
            'maps': [m for m in maps if isinstance(m, str) and GS_MAP_RE.match(m) and '..' not in m][:50],
            'ext': [str(e).lower() for e in ext if re.match(r'^\.[a-z0-9]{1,6}$', str(e).lower())] or ['.exe'],
            'allow_pc_path': bool(b.get('allow_pc_path', True)), 'gpu_choice': bool(r.get('gpu_choice', True)),
            'idle_min': r.get('idle_min'), 'max_hours': r.get('max_hours'),
            'udp_active_kb_min': udp_kb, 'uses': [n for n in GS_FIELDS if '{%s}' % n in (r.get('args') or '')]}


def gs_recipe(t):
    r = gs_recipes().get(str(t or ''))
    if not r: raise RuntimeError('no server type called %s (have: %s)' % (t, ', '.join(gs_recipes()) or 'none'))
    return r


def gs_values(r, b):
    """the checked port / map / maxplayers for one start (defaults from the recipe)"""
    def num(k, lo, hi, d):
        v = b.get(k)
        if v in (None, ''): return d
        try: v = int(str(v).strip())
        except (TypeError, ValueError): raise RuntimeError('%s must be a whole number' % k)
        if not lo <= v <= hi: raise RuntimeError('%s must be between %d and %d' % (k, lo, hi))
        return v
    port = num('port', 1024, 65535, r['port'])
    maxp = num('maxplayers', 1, r['maxplayers_cap'], r['maxplayers'])
    m = b.get('map')
    m = r['map'] if m is None else str(m).strip()
    if not GS_MAP_RE.match(m) or '..' in m: raise RuntimeError('map: letters, digits, _ - . only (64 at most)')
    if r['maps'] and m and m not in r['maps']: raise RuntimeError('map must be one of: %s' % ', '.join(r['maps']))
    return {'port': port, 'map': m, 'maxplayers': maxp}


def gs_args(tpl, vals):
    """the template filled in, as a list of words. A word whose blanks are all empty is left out, with the -flag before it."""
    out, words = [], tpl.split()
    for i, tok in enumerate(words):
        names = re.findall(r'\{(\w+)\}', tok)
        if names and all(str(vals.get(n, '')) == '' for n in names):
            if out and out[-1] == words[i - 1] and out[-1].startswith('-') and not re.search(r'\{\w+\}', words[i - 1]): out.pop()
            continue
        w = re.sub(r'\{(\w+)\}', lambda m: str(vals.get(m.group(1), '')), tok)
        if not GS_TOKEN_RE.match(w): raise RuntimeError('unsafe value in %s' % tok)
        out.append(w)
    return out


# ---------------------------------------------------------------- builds
def gs_builds_dir():
    """the folder build files are picked from: setting gs_builds, else site.json cluster.gameserver_builds, else
    <cluster share>\\GameServers. '' = none known."""
    v = str(CFG.get('gs_builds') or site('cluster.gameserver_builds') or '').strip()
    if v: return v
    sh = ''
    try: sh = house_share()
    except NameError: pass
    if not sh:
        try:
            g = glia_share_root()
            sh = g if g.startswith('\\\\') else ''
        except NameError: pass
    return (sh.rstrip('\\') + '\\GameServers') if sh else ''


def gs_builds(t):
    """[{'file': relative path, 'size_mb', 'date'}] of the type's build files in the builds folder (3 folders deep, 200 at most)"""
    r = gs_recipe(t); base = gs_builds_dir()
    if not base: return {'folder': '', 'files': [], 'note': 'No builds folder yet: set one below (a folder on the cluster share every PC can read).'}
    if not os.path.isdir(base): return {'folder': base, 'files': [], 'note': 'The builds folder cannot be reached from the hub: %s' % base}
    out = []
    for dp, dns, fns in os.walk(base):
        depth = os.path.relpath(dp, base).count(os.sep) + (0 if dp == base else 1)
        if depth >= 3: dns[:] = []
        dns[:] = [d for d in dns if not d.startswith('.')]
        for f in fns:
            if os.path.splitext(f)[1].lower() in r['ext']:
                p = J(dp, f)
                try: st = os.stat(p)
                except OSError: continue
                out.append({'file': os.path.relpath(p, base), 'size_mb': round(st.st_size / 1048576.0, 1),
                            'date': time.strftime('%Y-%m-%d %H:%M', time.localtime(st.st_mtime))})
        if len(out) >= 200: break
    out.sort(key=lambda x: x['file'].lower())
    return {'folder': base, 'files': out[:200], 'note': '' if out else 'No %s files in %s yet: copy a server build there.' % ('/'.join(r['ext']), base)}


def gs_build_path(r, b):
    """(path the PC runs, 'share'|'pc') from the picked build file or the checked path on the PC"""
    pick = str(b.get('build') or '').strip()
    pcp = str(b.get('pc_path') or '').strip().strip('"')
    if pick and pcp: raise RuntimeError('pick a build from the folder OR give a path on the PC, not both')
    if pcp:
        if not r['allow_pc_path']: raise RuntimeError('this server type only runs builds from the builds folder')
        if not GS_PCPATH_RE.match(pcp) or '..' in pcp: raise RuntimeError('the path on the PC must look like D:\\Servers\\Game\\Server.exe (no quotes or symbols)')
        if os.path.splitext(pcp)[1].lower() not in r['ext']: raise RuntimeError('the build must be a %s file' % '/'.join(r['ext']))
        return pcp, 'pc'
    if not pick: raise RuntimeError('pick a build file')
    base = gs_builds_dir()
    if not base: raise RuntimeError('no builds folder set')
    full = os.path.normpath(J(base, pick))
    if '..' in pick.replace('\\', '/').split('/') or not inside(full, base): raise RuntimeError('the build must be inside the builds folder')
    if os.path.splitext(full)[1].lower() not in r['ext']: raise RuntimeError('the build must be a %s file' % '/'.join(r['ext']))
    if not os.path.isfile(full): raise RuntimeError('build not found: %s' % pick)
    if re.search(r'["\'`$;&|<>\r\n%]', full): raise RuntimeError('the build path has symbols the PC cannot be given safely: rename it')
    return full, 'share'


# ---------------------------------------------------------------- PCs
def gs_names():
    """[(nid, PC name)] accepted Neurons that may host (not the hub, not a lent phone); setting gs_pcs limits the list"""
    want = [str(x).upper() for x in (CFG.get('gs_pcs') or [])]
    hub = (socket.gethostname() or '').upper()
    with NODE_LOCK:
        saved = nodes_saved()
        all_ = [(nid, str((live.get('beat') or {}).get('name') or '').upper()) for nid, live in NODES.items() if (saved.get(nid) or {}).get('approved')]
    all_ = [x for x in all_ if x[1] and x[1] != hub]
    f = globals().get('node_is_phone')
    if f: all_ = [x for x in all_ if not f(x[0])]
    if want: all_ = [x for x in all_ if x[1] in want]
    return sorted(all_, key=lambda x: x[1])


def gs_board_holder(name):
    """a live chat (not a Local-Brain lb-* job) holding anything on this PC: 'chat holds res', else ''"""
    try:
        s = cb_pc(name)
        if not CBM or not CFG.get('callosum_respect', True): return ''
        for e in cb_board():
            if e['status'] != 'live' or e['panel_job']: continue
            for h in e['holds']:
                if h.split(':')[0] == s: return '%s holds %s on the board' % (e['chat'], h)
    except NameError: pass
    return ''


def gs_owner_why(nid, name):
    """'' while the PC's owner is not using it (paused, pause_why, battery), else why"""
    with NODE_LOCK:
        live = NODES.get(nid)
        if not node_online(live): return 'offline'
        b = live.get('beat') or {}
    f = globals().get('glia_paused')
    if f and f(b, name): return 'paused (a program it pauses for is running)'
    if str(b.get('pause_why') or '').strip(): return 'paused: %s' % str(b.get('pause_why'))[:80]
    if (b.get('hw') or {}).get('on_battery'): return 'on battery'
    return ''


def gs_hosting(name):
    with GS['lock']: return [s for s in GS['servers'].values() if s.get('pc') == name and s.get('state') in GS_LIVE]


def gs_pc_why(nid, name):
    """'' = this PC may host a game server now, else the reason in plain words (Glia / Blender-build style rules)"""
    why = gs_owner_why(nid, name)
    if why: return why
    if gs_hosting(name): return 'already hosts a game server'
    held = gs_board_holder(name)
    if held: return held
    f = globals().get('glia_running_on')
    if f and f(name): return 'running a Glia job'
    f = globals().get('bh_busy_pcs')
    try:
        if f and name in f(): return 'running a Blender job'
    except Exception: pass
    f = globals().get('_lane_busy')
    lane = f(name) if f else ''
    if lane: return 'runner busy: %s' % str(lane)[:80]
    f = globals().get('pc_busy')
    try:
        if f and f(nid): return 'busy with a job on its graphics card'
    except Exception: pass
    with NODE_LOCK: hw = ((NODES.get(nid) or {}).get('beat') or {}).get('hw') or {}
    try: cpu = float(hw.get('cpu') or 0)
    except (TypeError, ValueError): cpu = 0.0
    if cpu > globals().get('BH_CPU_BUSY', 60): return 'CPU busy (%d %%)' % cpu
    return ''


def gs_pcs():
    out = []
    for nid, name in gs_names():
        why = gs_pc_why(nid, name)
        with NODE_LOCK: live = NODES.get(nid) or {}
        out.append({'name': name, 'label': gs_label(nid, name), 'idle': not why, 'why': why, 'ip': live.get('ip') or '',
                    'cards': len(((live.get('beat') or {}).get('hw') or {}).get('gpus') or [])})
    return out


def gs_label(nid, name):
    try: return node_label(nid)
    except Exception: return name


def gs_ts_name(name):
    """the PC's Tailscale name (MagicDNS, else its 100.x address) when the hub's Tailscale lists it, else ''"""
    if DEMO or not WIN: return ''
    t, peers = GS['ts']
    if time.time() - t > 120:
        peers = {}
        exe = globals().get('TS_EXE') or ''
        if exe and os.path.isfile(exe):
            try:
                import subprocess as _gs_sp
                r = _gs_sp.run([exe, 'status', '--json'], capture_output=True, text=True, timeout=10, creationflags=getattr(_gs_sp, 'CREATE_NO_WINDOW', 0))
                for p in (json.loads(r.stdout or '{}').get('Peer') or {}).values():
                    hn = str(p.get('HostName') or '').upper()
                    ips = [x for x in (p.get('TailscaleIPs') or []) if '.' in x]
                    if hn: peers[hn] = str(p.get('DNSName') or '').rstrip('.') or (ips[0] if ips else '')
            except Exception: pass
        GS['ts'] = (time.time(), peers)
    return peers.get(str(name).upper(), '')


def gs_find_pc(pc):
    w = str(pc or '').strip().upper()
    for nid, name in gs_names():
        if w in (name, gs_label(nid, name).upper()): return nid, name
    raise RuntimeError('no PC called %s can host (have: %s)' % (pc, ', '.join(n for _, n in gs_names()) or 'none'))


# ---------------------------------------------------------------- the scripts that run on the PC
def gs_ps_args(words): return ', '.join("'%s'" % _ps_q(w) for w in words)


def gs_start_ps(rec):
    return r'''$ErrorActionPreference = 'Stop'
function Out-J($h) { $h | ConvertTo-Json -Compress }
$exe = '__EXE__'; $port = __PORT__; $proto = '__PROTO__'
try {
  if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { Out-J @{ ok = $false; error = "the build is not there (or this PC cannot read it): $exe" } }
  else {
    if ($proto -eq 'udp') { $inuse = @(Get-NetUDPEndpoint -LocalPort $port -ErrorAction SilentlyContinue) } else { $inuse = @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) }
    if ($inuse.Count) { Out-J @{ ok = $false; error = "port $port ($proto) is already in use on this PC" } }
    else {
      $a = @(__ARGS__)
      $sp = @{ FilePath = $exe; WorkingDirectory = [System.IO.Path]::GetDirectoryName($exe); PassThru = $true; WindowStyle = 'Minimized' }
      if ($a.Count) { $sp.ArgumentList = $a }
      $p = Start-Process @sp
      Start-Sleep -Seconds 4
      if ($p.HasExited) { Out-J @{ ok = $false; error = "the server closed right away (exit code $($p.ExitCode))" } }
      else { Out-J ([ordered]@{ ok = $true; pid = $p.Id; path = "$($p.Path)" }) }
    }
  }
} catch { Out-J @{ ok = $false; error = "$($_.Exception.Message)" } }
'''.replace('__EXE__', _ps_q(rec['exe'])).replace('__PORT__', str(int(rec['port']))).replace('__PROTO__', rec['protocol']).replace('__ARGS__', gs_ps_args(rec['args']))


def gs_stop_ps(rec):
    return r'''$id = __PID__; $exe = '__EXE__'
$p = Get-Process -Id $id -ErrorAction SilentlyContinue
if (-not $p) { '{"ok":true,"was":"gone"}' }
elseif ($p.Path -and $exe -and ($p.Path -ne $exe)) { '{"ok":true,"was":"other"}' }
else {
  & taskkill.exe /PID $id /T /F 2>&1 | Out-Null
  Start-Sleep -Seconds 1
  if (Get-Process -Id $id -ErrorAction SilentlyContinue) { '{"ok":false,"error":"the server program did not close"}' } else { '{"ok":true,"was":"stopped"}' }
}
'''.replace('__PID__', str(int(rec['pid']))).replace('__EXE__', _ps_q(rec.get('path') or rec['exe']))


GS_IDLE_PS = r'''
try {
  if (-not ('Lb.GsIdle' -as [type])) { Add-Type -Namespace Lb -Name GsIdle -MemberDefinition '[StructLayout(LayoutKind.Sequential)] public struct LII { public uint cbSize; public uint dwTime; } [DllImport("user32.dll")] public static extern bool GetLastInputInfo(ref LII p);' }
  $l = New-Object 'Lb.GsIdle+LII'; $l.cbSize = 8
  if ([Lb.GsIdle]::GetLastInputInfo([ref]$l)) { $d = ([int64][Environment]::TickCount -band 4294967295) - [int64]$l.dwTime; if ($d -lt 0) { $d += 4294967296 }; $idle = [int]($d / 1000) }
} catch { }
'''


def gs_probe_ps(rec, idle=False):
    return r'''$ErrorActionPreference = 'SilentlyContinue'
$id = __PID__; $exe = '__EXE__'; $port = __PORT__
$p = Get-Process -Id $id -ErrorAction SilentlyContinue
$alive = [bool]$p
if ($alive -and $exe -and $p.Path -and ($p.Path -ne $exe)) { $alive = $false }
$tcp = @(Get-NetTCPConnection -State Established -LocalPort $port -ErrorAction SilentlyContinue | Where-Object { $_.OwningProcess -eq $id }).Count
$udp = @(Get-NetUDPEndpoint -LocalPort $port -ErrorAction SilentlyContinue | Where-Object { $_.OwningProcess -eq $id }).Count
$io = 0; $w = Get-CimInstance Win32_Process -Filter "ProcessId=$id"
if ($w) { $io = [double]$w.ReadTransferCount + [double]$w.WriteTransferCount + [double]$w.OtherTransferCount }
$idle = -1
__IDLE__
[ordered]@{ alive = $alive; tcp = $tcp; udp = $udp; io = $io; idle_s = $idle } | ConvertTo-Json -Compress
'''.replace('__PID__', str(int(rec['pid']))).replace('__EXE__', _ps_q(rec.get('path') or rec['exe'])).replace('__PORT__', str(int(rec['port']))).replace('__IDLE__', GS_IDLE_PS if idle else '')


def gs_json_out(r):
    out = str((r or {}).get('out') or '')
    m = re.search(r'\{.*\}', out, re.S)
    if not m:
        raise RuntimeError(str((r or {}).get('error') or (r or {}).get('note') or (r or {}).get('err') or 'no answer from the PC')[:200])
    return json.loads(m.group(0))


# ---------------------------------------------------------------- start / stop
def gs_plan(b):
    """everything a start would do, checked, without doing it: {'type','exe','from','args','port',...,'command','holds'}"""
    r = gs_recipe(b.get('type'))
    vals = gs_values(r, b)
    exe, src = gs_build_path(r, b)
    args = gs_args(r['args'], vals)
    gpu = bool(b.get('gpu')) and r['gpu_choice']
    plan = dict(vals, type=r['type'], title=r['title'], exe=exe, src=src, args=args, protocol=r['protocol'], gpu=gpu,
                command='"%s" %s' % (exe, ' '.join(args)), idle_min=gs_num(r.get('idle_min'), CFG.get('gs_idle_min'), 1, 24 * 60),
                max_hours=gs_num(r.get('max_hours'), CFG.get('gs_max_hours'), 0.1, 72), udp_kb=r['udp_active_kb_min'])
    if b.get('pc'):
        nid, name = gs_find_pc(b['pc'])
        plan.update(pc=name, nid=nid, holds=gs_holds_for(nid, name, gpu), why=gs_pc_why(nid, name))
    return plan


def gs_num(a, b, lo, hi):
    for v in (a, b):
        try:
            if v not in (None, ''): return max(lo, min(hi, float(v)))
        except (TypeError, ValueError): pass
    return lo


def gs_holds_for(nid, name, gpu):
    s = cb_pc(name) if 'cb_pc' in globals() else name.lower()
    h = ['%s:cpu' % s]
    if gpu:
        with NODE_LOCK: n = len((((NODES.get(nid) or {}).get('beat') or {}).get('hw') or {}).get('gpus') or [])
        cards = []
        for i in range(n):
            try: cards.append(cb_card(nid, i, name))
            except Exception: pass
        h += cards or ['%s:gpu' % s]
    return h


def gs_cb_post():
    f = globals().get('cb_post_tick')
    if f:
        try: f()
        except Exception as e: GS['error'] = 'board: %s' % str(e)[:200]


def gs_start(b, by='page'):
    if not CFG.get('nodes_on', True): raise RuntimeError('Neurons are switched off (Neurons page): no PC can host now')
    if not b.get('pc'): raise RuntimeError('pick a PC')
    p = gs_plan(b)
    if p['why']: raise RuntimeError('%s cannot host now: %s' % (p['pc'], p['why']))
    with NODE_LOCK: ip = (NODES.get(p['nid']) or {}).get('ip') or ''
    ts = gs_ts_name(p['pc'])                                   # can take seconds: before the lock
    GS['n'] = GS.get('n', 0) + 1
    sid = 'gs%d%02d' % (int(time.time() * 1000) % 10 ** 10, GS['n'] % 100)
    rec = {k: p[k] for k in ('type', 'title', 'exe', 'src', 'args', 'port', 'map', 'maxplayers', 'protocol', 'gpu', 'pc', 'nid', 'holds', 'idle_min', 'max_hours', 'udp_kb')}
    rec.update(id=sid, state='starting', by=str(by)[:20], created=time.time(), started=0, pid=0, path='', ip=ip, ts=ts,
               players=None, last_active=time.time(), note='starting on %s ...' % p['pc'], io=None, io_at=0)
    with GS['lock']:                                           # agy review: two starts for one PC at once - only one gets it
        if gs_hosting(rec['pc']) or sid in GS['servers']: raise RuntimeError('%s cannot host now: already hosts a game server' % rec['pc'])
        GS['servers'][sid] = rec
    gs_save(); gs_cb_post()
    plog('game servers: start %s on %s: %s (%s %d)' % (rec['type'], rec['pc'], p['command'][:200], rec['protocol'], rec['port']))
    try:
        d = gs_json_out(node_run(rec['pc'], gs_start_ps(rec), 60, 75))
        if not d.get('ok'): raise RuntimeError(str(d.get('error') or 'did not start')[:300])
        pid = int(d.get('pid') or 0)
        if pid <= 0: raise RuntimeError('the PC gave no process id')
        with GS['lock']:
            rec.update(state='running', pid=pid, path=str(d.get('path') or ''), started=time.time(), last_active=time.time(), note='running')
            cleared = sid not in GS['servers']
        if cleared:                                            # Clear was pressed while it started: it does not stay running
            try: node_run(rec['pc'], gs_stop_ps(rec), 40, 50)
            except Exception: pass
            raise RuntimeError('it was cleared while starting, so it was stopped again')
    except Exception as e:
        gs_end(sid, 'failed', 'did not start: %s' % str(e)[:300])
        raise RuntimeError('the server did not start on %s: %s' % (rec['pc'], str(e)[:300]))
    gs_save(); gs_cb_post()
    return gs_view(rec)


def gs_end(sid, state, why):
    """move a server to the history and let go of its hold"""
    with GS['lock']:
        rec = GS['servers'].pop(sid, None)
        if not rec: return None
        rec.update(state=state, note=why, ended=time.time())
        GS['history'].append(rec); GS['history'] = GS['history'][-GS_HISTORY_MAX:]
    plog('game servers: %s on %s %s: %s' % (rec.get('type'), rec.get('pc'), state, why))
    gs_save(); gs_cb_post()
    return rec


def gs_stop(sid, why='stopped from the page', by='page'):
    with GS['lock']:
        rec = GS['servers'].get(str(sid or ''))
        if not rec: raise RuntimeError('no running game server %s' % sid)
        if not rec.get('pid'):
            rec = None
    if rec is None: return gs_view(gs_end(sid, 'stopped', why) or {})
    try:
        d = gs_json_out(node_run(rec['pc'], gs_stop_ps(rec), 40, 50))
        if not d.get('ok'): raise RuntimeError(str(d.get('error') or 'did not stop')[:200])
    except Exception as e:
        with GS['lock']: rec.update(note='stop did not work yet (tried again every minute): %s' % str(e)[:200], stop_why=why)
        gs_save()
        raise RuntimeError('could not stop the server on %s: %s' % (rec['pc'], str(e)[:200]))
    extra = ' (it had already closed)' if d.get('was') == 'gone' else ' (its process id now belongs to another program: left alone)' if d.get('was') == 'other' else ''
    return gs_view(gs_end(sid, 'stopped', '%s%s, by %s' % (why, extra, by)) or {})


# ---------------------------------------------------------------- the watch
def gs_check(rec, t=None):
    """one watch pass for one running server -> ('', '') keep running, or (kind, why): kind stop | ended | lost"""
    t = t or time.time()
    why = gs_owner_why(rec['nid'], rec['pc'])
    if why == 'offline':
        if t - float(rec.get('offline_since') or t) > 600: return 'lost', 'lost: %s went offline' % rec['pc']
        rec.setdefault('offline_since', t); return '', ''
    rec.pop('offline_since', None)
    if rec.get('stop_why'): return 'stop', rec['stop_why']
    if rec.get('started') and t - rec['started'] > float(rec.get('max_hours') or 6) * 3600: return 'stop', 'auto-stop: reached its %g h limit' % float(rec.get('max_hours') or 6)
    if why: return 'stop', 'auto-stop: the PC owner needs %s (%s)' % (rec['pc'], why)
    held = gs_board_holder(rec['pc'])
    if held: return 'stop', 'auto-stop: %s' % held
    try: d = gs_json_out(node_run(rec['pc'], gs_probe_ps(rec, bool(CFG.get('gs_stop_on_input'))), 40, 50))
    except Exception as e:
        rec['note'] = 'could not ask the PC: %s' % str(e)[:120]; return '', ''
    if not d.get('alive'): return 'ended', 'ended: the server program closed by itself'
    if rec['protocol'] == 'tcp':
        n = int(d.get('tcp') or 0); rec['players'] = n; active = n > 0
    else:
        io, last, at = float(d.get('io') or 0), rec.get('io'), float(rec.get('io_at') or 0)
        rate = ((io - last) / 1024.0) / max(1.0, (t - at) / 60.0) if last is not None and at and io >= last else 0.0
        rec['io'], rec['io_at'] = io, t
        active = rate >= float(rec.get('udp_kb') or 64)
        rec['players'] = 'traffic' if active else 'none'
    rec['note'] = 'running'
    if active: rec['last_active'] = t
    if CFG.get('gs_stop_on_input'):
        try: idle = int(d.get('idle_s'))
        except (TypeError, ValueError): idle = -1
        if 0 <= idle < max(30, int(CFG.get('gs_watch_s') or 60)) and t - float(rec.get('started') or t) > 120:
            return 'stop', 'auto-stop: someone is using the keyboard / mouse on %s' % rec['pc']
    if t - float(rec.get('last_active') or t) > float(rec.get('idle_min') or 20) * 60:
        return 'stop', 'auto-stop: no players for %d min' % int(float(rec.get('idle_min') or 20))
    return '', ''


def gs_watch_tick(t=None):
    with GS['lock']: live = [s for s in GS['servers'].values() if s.get('state') == 'running']
    for rec in live:
        try:
            kind, why = gs_check(rec, t)
            if not kind: continue
            if kind == 'ended': gs_end(rec['id'], 'ended', why)
            elif kind == 'lost': gs_end(rec['id'], 'lost', why + ' (the program may still run there: stop it by hand)')
            else:
                try: gs_stop(rec['id'], why, 'watch')
                except Exception: pass
        except Exception as e: GS['error'] = 'watch: %s' % str(e)[:200]
    GS['watch_at'] = now()
    gs_save()


def gs_loop():
    time.sleep(20)
    while True:
        try: gs_watch_tick()
        except Exception as e: GS['error'] = 'watch: %s' % str(e)[:200]
        time.sleep(max(20, int(CFG.get('gs_watch_s') or 60)))


# ---------------------------------------------------------------- what the page / runner see
def gs_view(rec):
    if not rec: return {}
    v = {k: rec.get(k) for k in ('id', 'type', 'title', 'pc', 'port', 'map', 'maxplayers', 'protocol', 'gpu', 'state', 'note', 'players', 'by', 'holds', 'src')}
    v['exe'] = rec.get('exe'); v['command'] = '"%s" %s' % (rec.get('exe'), ' '.join(rec.get('args') or []))
    v['address'] = '%s:%s' % (rec.get('ip') or '?', rec.get('port')) if rec.get('ip') else ''
    v['ts_address'] = '%s:%s' % (rec['ts'], rec.get('port')) if rec.get('ts') else ''
    st, end = rec.get('started') or rec.get('created') or 0, rec.get('ended') or time.time()
    v['uptime_min'] = round((end - st) / 60.0, 1) if st else 0
    v['idle_for_min'] = round((time.time() - float(rec.get('last_active') or time.time())) / 60.0, 1) if rec.get('state') == 'running' else None
    v['auto'] = 'stops after %d min without players or %g h' % (int(float(rec.get('idle_min') or 20)), float(rec.get('max_hours') or 6))
    v['started_at'] = time.strftime('%m-%d %H:%M', time.localtime(st)) if st else ''
    v['ended_at'] = time.strftime('%m-%d %H:%M', time.localtime(rec['ended'])) if rec.get('ended') else ''
    return v


def gs_problem():
    if not gs_recipes(): return 'no server types in Panel\\gameservers'
    return ''


def gs_state():
    rs = gs_recipes()
    with GS['lock']:
        run = [gs_view(s) for s in GS['servers'].values()]
        hist = [gs_view(s) for s in reversed(GS['history'][-20:])]
    return {'types': list(rs.values()), 'pcs': gs_pcs(), 'running': run, 'history': hist, 'builds_folder': gs_builds_dir(),
            'settings': {'idle_min': CFG.get('gs_idle_min'), 'max_hours': CFG.get('gs_max_hours'), 'stop_on_input': bool(CFG.get('gs_stop_on_input')),
                         'builds': str(CFG.get('gs_builds') or '')},
            'nodes_on': bool(CFG.get('nodes_on', True)), 'watch_at': GS['watch_at'],
            'error': ' / '.join(x for x in (GS['error'], GS['recipe_error']) if x), 'at': now()}


def gs_settings(b):
    if 'idle_min' in b: CFG['gs_idle_min'] = int(gs_num(b['idle_min'], 20, 1, 24 * 60))
    if 'max_hours' in b: CFG['gs_max_hours'] = gs_num(b['max_hours'], 6, 0.1, 72)
    if 'stop_on_input' in b: CFG['gs_stop_on_input'] = bool(b['stop_on_input'])
    if 'builds' in b:
        v = str(b.get('builds') or '').strip().strip('"').rstrip('\\')
        if v and (not re.match(r'^(\\\\[^\\/:*?"<>|]+\\|[A-Za-z]:\\)[^"\'`$;&|<>*?\r\n%]{0,200}$', v) or '..' in v):
            raise RuntimeError('the builds folder must look like \\\\PC\\share\\GameServers (a share every PC can read; a drive letter only works when every PC has that drive, like N:)')
        CFG['gs_builds'] = v
    save_json(CFG_FILE, CFG)
    return gs_state()


GS_READ = ('state', 'types', 'pcs', 'builds', 'preview')


def gs_action(b, by='runner'):
    a = str(b.get('action') or 'state')
    if a == 'state': return dict(gs_state(), ok=True)
    if a == 'types': return {'ok': True, 'types': list(gs_recipes().values()), 'error': GS['recipe_error']}
    if a == 'pcs': return {'ok': True, 'pcs': gs_pcs()}
    if a == 'builds': return dict(gs_builds(b.get('type')), ok=True)
    if a == 'preview': return dict(gs_plan(b), ok=True)
    if a == 'start': return dict(gs_start(b, by), ok=True)
    if a == 'stop': return dict(gs_stop(b.get('id'), str(b.get('why') or 'stopped by %s' % by)[:120], by), ok=True)
    if a == 'settings': return dict(gs_settings(b), ok=True)
    raise RuntimeError('unknown game servers action: %s (types, pcs, builds, preview, start, stop, state, settings)' % a)


def gs_route_get(h, q):
    t = (q.get('builds') or [''])[0]
    if t:
        try: return dict(gs_builds(t), ok=True)
        except Exception as e: return {'ok': False, 'error': str(e)[:300]}
    return gs_state()


def gs_route_post(h, b):
    _f_bind(h, b, True)
    a = str(b.get('action') or 'state')
    if a not in GS_READ and not is_owner(): return {'_status': 403, 'error': 'only the owner can start or stop game servers'}
    try: return gs_action(b, str(b.get('by') or 'page')[:20])
    except Exception as e: return {'ok': False, 'error': str(e)[:300]}


def gs_runner(req):
    try: return gs_action(req, str(req.get('by') or 'runner')[:20])
    except Exception as e: return {'ok': False, 'error': str(e)[:300]}


# ---------------------------------------------------------------- the board: lb-gameservers holds the PCs while servers run
gs_cb_panel_holds_before = cb_panel_holds
def cb_panel_holds():
    out = gs_cb_panel_holds_before()
    holds, doing = [], []
    with GS['lock']: live = [s for s in GS['servers'].values() if s.get('state') in GS_LIVE]
    for s in live:
        holds += s.get('holds') or []
        doing.append('game server %s on %s port %s' % (s.get('type'), s.get('pc'), s.get('port')))
    out['lb-gameservers'] = (list(dict.fromkeys(holds)), '; '.join(doing))
    return out


# agy review: the lb-gameservers file is a panel job, which cb_chat_holder skips, so Local-Brain's own schedulers did not see
# it. A hosting PC takes no Glia part and no Blender build / script job; with the GPU box ticked its cards take no picture,
# shape, paint or tag team either.
def gs_gpu_hosting(nid):
    with GS['lock']: return any(s.get('nid') == nid and s.get('gpu') and s.get('state') in GS_LIVE for s in GS['servers'].values())


gs_bh_busy_pcs_before = bh_busy_pcs
def bh_busy_pcs():
    with GS['lock']: hosting = {s.get('pc') for s in GS['servers'].values() if s.get('state') in GS_LIVE}
    return gs_bh_busy_pcs_before() | hosting


gs_glia_pc_why_before = glia_pc_why
def glia_pc_why(nid, name, job=None):
    if gs_hosting(name): return 'hosts a game server'
    return gs_glia_pc_why_before(nid, name, job)


gs_pic_hold_before = pic_hold
def pic_hold(nid, rec):
    if gs_gpu_hosting(nid): return False
    return gs_pic_hold_before(nid, rec)


gs_card_hold_before = card_hold
def card_hold(nid, n, rec):
    if gs_gpu_hosting(nid): return False
    return gs_card_hold_before(nid, n, rec)


# ---------------------------------------------------------------- workloads list
def gs_wl_ok():
    p = gs_problem()
    if p: return False, p
    if not gs_names(): return False, 'no accepted Neuron PC to host on yet'
    base = gs_builds_dir()
    if not any(r['allow_pc_path'] for r in gs_recipes().values()) and not (base and os.path.isdir(base)):
        return False, 'the builds folder cannot be reached (%s)' % (base or 'not set')
    return True, ''


def gs_wl_start(goal, by):
    """goal: a JSON start request, or words naming a type plus optional build= pc= port= map= maxplayers= gpu=yes.
    Missing build = the newest file in the builds folder; missing pc = the first idle PC."""
    g = str(goal or '').strip()
    b = {}
    if g.startswith('{'):
        try: b = json.loads(g)
        except ValueError: raise RuntimeError('the goal looks like JSON but does not read')
    else:
        for k, v in re.findall(r'(\w+)=(\S+)', g):
            if k in ('build', 'pc', 'pc_path', 'port', 'map', 'maxplayers', 'type'): b[k] = v
            if k == 'gpu': b['gpu'] = v.lower() in ('1', 'yes', 'true', 'on')
        rs = gs_recipes()
        if not b.get('type'): b['type'] = next((t for t in rs if re.search(r'\b%s\b' % re.escape(t), g)), next(iter(rs), ''))
    if not b.get('build') and not b.get('pc_path'):
        fs = gs_builds(b.get('type')).get('files') or []
        if not fs: raise RuntimeError('no build to run: copy one into the builds folder (%s) or name build=' % (gs_builds_dir() or 'not set'))
        b['build'] = max(fs, key=lambda f: f['date'])['file']
    if not b.get('pc'):
        idle = [p['name'] for p in gs_pcs() if p['idle']]
        if not idle: raise RuntimeError('no PC is idle right now')
        b['pc'] = idle[0]
    v = gs_start(b, by)
    return {'id': v['id'], 'text': 'game server %s started on %s at %s%s' % (v['type'], v['pc'], v['address'], (' (Tailscale %s)' % v['ts_address']) if v['ts_address'] else '')}


def gs_wl_status(jid):
    with GS['lock']:
        rec = GS['servers'].get(jid) or next((h for h in reversed(GS['history']) if h.get('id') == jid), None)
    if not rec: raise RuntimeError('no game server %s' % jid)
    v = gs_view(rec)
    st = {'starting': 'running', 'running': 'running', 'stopping': 'running', 'stopped': 'done', 'ended': 'done'}.get(v['state'], 'failed')
    return {'state': st, 'text': '%s on %s (%s): %s, up %s min, players %s' % (v['type'], v['pc'], v['address'] or '?', v['note'], v['uptime_min'], v['players']), 'files': [], 'server': v}


workload_add({'id': 'game-servers', 'name': 'Playtest game servers', 'kind': 'game-server',
              'what': 'Starts a dedicated game server build on an idle PC for a playtest and stops it when nobody plays.',
              'ok': gs_wl_ok, 'start': gs_wl_start, 'status': gs_wl_status})

gs_load()
ext_route('GET', '/api/x/gameservers', gs_route_get)
ext_route('POST', '/api/x/gameservers', gs_route_post)
ext_route('GET', '/x/gameservers.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_gameservers.js')))
ext_page_script('/x/gameservers.js')
ext_runner_tool('gameservers', gs_runner)
RUNNER_READ_ONLY['gameservers'] = lambda r: str(r.get('action') or 'state') in GS_READ
ext_background(gs_loop)

# ----------------------------------------------------------------------------- Dec 1: stop a Unity build from Local-Brain
# The owner: "i need a way to remoteley kill unity builds from local brain like i cancel image gen".
# Same pattern as the queue cancel (89zq): one PowerShell stop script, run on the Dell directly and on a Neuron as one
# signed node_run. It stops ONLY Unity.exe started with -batchmode (a build / batch job) plus the processes it started
# (bee_backend, ilpp, UnityShaderCompiler, ...: found by walking the parent ids). An open Unity editor (no -batchmode) and
# its own helpers are never touched. After a stop:
#   - Callosum board: a live chat holding exactly <pc>:unity lets go of it (its other holds stay; a wildcard like z440:*
#     is left alone and named in the report);
#   - overnight talk files (TALK-PROTOCOL.md, Dell builds only): UNITY_BUILD: claimed / running ... becomes
#     "none (stopped from Local-Brain HH:MM)" and a "BUILD:" line is added to that chat's log (the owner's exception to
#     "your file only", written into TALK-PROTOCOL.md);
#   - a Glia job whose Unity was stopped is cancelled, so it is not retried on another PC;
#   - a Claude-Tasks runner task that started the build gets Unity's failure back and frees its lane by itself.
# Where: a Stop build button on every Unity build / batch job row of the Status page (the Dell's own Unity runs now show
# there too), POST /api/x/unitystop {pc: 'hub' | <Neuron> | 'all', pid: optional}, owner only, and the chat command
# /stopbuild [pc] (also /stopunity). Not in --demo.
US_KINDS = ('Unity build', 'Unity batch job')
US_DELL = {'list': [], 'at': 0.0, 'busy': False, 'lock': threading.Lock()}
US_TALK_DIR = ROOT                     # talk-*.txt (tests point this elsewhere)
US_RE = re.compile(r'(?is)^\s*/stop[ _-]?(?:unity[ _-]?)?(?:build|unity)s?\b[ \t]*([^\n]*)')


def us_arg(cmd, flag):
    m = re.search(r'(?i)(?:^|\s)' + re.escape(flag) + r'\s+("([^"]+)"|(\S+))', cmd or '')
    return (m.group(2) or m.group(3) or '') if m else ''


def us_kind(cmd):
    """(kind, detail) of a Unity.exe command line, the same words the Neuron uses (neuron.py app_kind)"""
    c = cmd or ''
    proj = os.path.basename(us_arg(c, '-projectPath').replace('\\', '/').rstrip('/'))
    if re.search(r'(?i)(?:^|\s)-batchmode\b', c):
        what = 'Unity build' if re.search(r'(?i)-(buildTarget|executeMethod|build\w*Player)\b', c) else 'Unity batch job'
        meth = us_arg(c, '-executeMethod')
        return what, ' '.join(x for x in (proj, meth.split('.')[-1] if meth else '') if x)
    return 'Unity editor open', proj


def us_stop_ps(pid=0, exe='Unity.exe'):
    """PowerShell (normal user) that stops this PC's Unity batch runs (or just the one with this pid) and their child
    processes; prints JSON {editors, stopped: [{pid, cmd, ok, err, kids, kids_failed}]}. exe is only changed by the tests."""
    return r"""$exe = '%s'; $only = %d
$all = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)
$isBatch = { param($p) "$($p.CommandLine)" -match '(?i)(^|\s)-batchmode\b' }
$mine = @($all | Where-Object { $_.Name -ieq $exe })
$batch = @($mine | Where-Object { (& $isBatch $_) -and ($only -eq 0 -or $_.ProcessId -eq $only) })
$editors = @($mine | Where-Object { -not (& $isBatch $_) }).Count
$byParent = @{}
foreach ($p in $all) { $k = [int]$p.ParentProcessId; if (-not $byParent.ContainsKey($k)) { $byParent[$k] = New-Object System.Collections.ArrayList }; [void]$byParent[$k].Add($p) }
$res = @()
foreach ($u in $batch) {
  $seen = @{ ([int]$u.ProcessId) = 1 }; $kids = @(); $todo = New-Object System.Collections.Queue; $todo.Enqueue($u)
  while ($todo.Count) {
    $x = $todo.Dequeue()
    foreach ($c in @($byParent[[int]$x.ProcessId])) {
      if (-not $c -or $seen.ContainsKey([int]$c.ProcessId)) { continue }
      if ($c.CreationDate -and $x.CreationDate -and $c.CreationDate -lt $x.CreationDate) { continue }
      if ($c.Name -ieq $exe -and -not (& $isBatch $c)) { continue }
      $seen[[int]$c.ProcessId] = 1; $kids += $c; $todo.Enqueue($c) } }
  $r = [ordered]@{ pid = [int]$u.ProcessId; cmd = "$($u.CommandLine)"; ok = $false; err = ''; kids = @(); kids_failed = @() }
  try { Stop-Process -Id $u.ProcessId -Force -ErrorAction Stop; $r.ok = $true } catch { $r.err = "$_" }
  foreach ($c in $kids) {
    try { Stop-Process -Id $c.ProcessId -Force -ErrorAction Stop; $r.kids += "$($c.Name)" }
    catch { if (Get-Process -Id $c.ProcessId -ErrorAction SilentlyContinue) { $r.kids_failed += "$($c.Name) ($($c.ProcessId))" } else { $r.kids += "$($c.Name)" } } }
  $res += New-Object PSObject -Property $r }
ConvertTo-Json -InputObject ([ordered]@{ editors = $editors; stopped = @($res) }) -Depth 5 -Compress
""" % (re.sub(r"[^A-Za-z0-9._ -]", '', exe), int(pid or 0))


def us_parse(out):
    """the stop script's JSON -> {editors, stopped}, or {'error': ...}"""
    s = str(out or '').strip()
    i = s.find('{')
    try: d = json.loads(s[i:]) if i >= 0 else None
    except ValueError: d = None
    if not isinstance(d, dict): return {'error': (s or 'no answer')[:300]}
    st = d.get('stopped') or []
    if isinstance(st, dict): st = [st]
    for x in st:
        for k in ('kids', 'kids_failed'):
            v = x.get(k)
            x[k] = [] if v in (None, '') else ([v] if isinstance(v, str) else list(v))
        x['kind'], x['detail'] = us_kind(x.get('cmd'))
        x['glia'] = 'LocalAI-Glia' in str(x.get('cmd') or '')
    return {'editors': int(d.get('editors') or 0), 'stopped': st}


def us_run_dell(ps):
    p = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', ps], capture_output=True, text=True,
                       timeout=90, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    return (p.stdout or '').strip() or (p.stderr or '').strip()


def us_targets(pc):
    """[(label, pc name, board short name, is_dell)] for 'hub' / 'dell' / a Neuron / 'all'"""
    w = str(pc or 'all').strip().lower()
    hub = (socket.gethostname() or 'HUB').upper()
    dell = ('Dell', hub, 'dell', True)
    if w in ('hub', 'dell', hub.lower()): return [dell]
    out = []
    if w in ('all', '', '*', 'everywhere'):
        out.append(dell)
        with NODE_LOCK: items = list(NODES.items())
        for nid, live in items:
            try:
                if node_online(live) and not node_is_phone(nid):
                    name = str((live.get('beat') or {}).get('name') or nid).upper()
                    if name != hub: out.append((node_label(nid), name, cb_pc(name) if 'cb_pc' in globals() else name.lower(), False))
            except Exception: pass
        return out
    nid, live = node_find(pc)                      # says which names exist when it is none of them
    name = str((live.get('beat') or {}).get('name') or nid).upper()
    return [(node_label(nid), name, cb_pc(name) if 'cb_pc' in globals() else name.lower(), False)]


def us_release_board(short):
    """live chats holding exactly <short>:unity let go of it; [(chat, note)]"""
    out = []
    if not globals().get('CBM'): return out
    res = '%s:unity' % short
    try: board = CBM.board(CB_DIR)
    except Exception as e: return [('board', 'could not read: %s' % str(e)[:120])]
    for e in board:
        if e.get('status') != 'live' or e.get('panel_job'): continue
        holds = [str(h).lower() for h in e.get('holds') or []]
        if res in holds:
            try:
                f = CBM.read_chat(e['chat'], CB_DIR) or {}
                f['holds'] = [h for h in (f.get('holds') or []) if str(h).lower() != res]
                if not f['holds']: f['doing'] = 'idle'; f['done_by'] = CBM.iso(CBM.now_dt())
                f['note'] = '%s let go: Unity build stopped from Local-Brain by %s at %s' % (res, owner_name(), time.strftime('%H:%M'))
                CBM._write_json(CBM.chat_file(e['chat'], CB_DIR), f)
                out.append((e['chat'], 'released %s' % res))
            except Exception as x: out.append((e['chat'], 'could not release %s: %s' % (res, str(x)[:120])))
        elif any(h == short + ':*' for h in holds):
            out.append((e['chat'], 'still holds %s:* (left alone)' % short))
    return out


def us_release_talk(what):
    """talk-*.txt: a claimed / running UNITY_BUILD goes to none, with a BUILD line in the log; [file names]"""
    done = []
    try: names = sorted(f for f in os.listdir(US_TALK_DIR) if re.fullmatch(r'(?i)talk-[\w.-]+\.txt', f))
    except OSError: return done
    hm = time.strftime('%H:%M')
    for f in names:
        p = J(US_TALK_DIR, f)
        try:
            with open(p, encoding='utf-8', errors='replace', newline='') as fh: txt = fh.read()
        except OSError: continue
        nl = '\r\n' if '\r\n' in txt else '\n'
        top, sep, rest = txt.partition(nl + '---')
        m = re.search(r'(?im)^(UNITY_BUILD:[ \t]*)((?:claimed|running)\b[^\r\n]*)', top)
        if not m: continue
        top = top[:m.start()] + m.group(1) + 'none (stopped from Local-Brain %s)' % hm + top[m.end():]
        line = '%s  BUILD: Unity build stopped from Local-Brain by %s (%s); UNITY_BUILD was "%s", now none' % (hm, owner_name(), what, m.group(2).strip())
        new = top + sep + rest
        new = new + ('' if new.endswith(nl) or not new else nl) + line + nl
        try:
            with open(p + '.us.tmp', 'w', encoding='utf-8', newline='') as fh: fh.write(new)
            os.replace(p + '.us.tmp', p); done.append(f)
        except OSError: pass
    return done


def us_cancel_glia(pc):
    """Glia jobs that use Unity and run on this PC: cancelled (no retry on another PC); [job ids]"""
    try:
        with GL['lock']:
            jobs = sorted({p['job'] for p in GL['parts'].values() if p.get('pc') == pc and p.get('state') in ('sending', 'running')
                           and 'unity' in (glia_part_job(p).get('needs') or [])})
    except NameError: return []
    for j in jobs:
        try: glia_cancel(j)
        except Exception: pass
    return jobs


def us_stop_one(label, pc, short, is_dell, pid=0, run=None):
    """stop on one PC; returns (lines, stopped count)"""
    ps = us_stop_ps(pid)
    try:
        if run: out = run(pc, ps)
        elif is_dell: out = us_run_dell(ps)
        else:
            r = node_run(pc, ps, 60, 75)
            out = (r.get('out') or r.get('error') or r.get('note') or '') if isinstance(r, dict) else str(r)
    except Exception as e: return ['%s: could not check (%s)' % (label, str(e)[:160])], 0
    d = us_parse(out)
    if d.get('error'): return ['%s: no clear answer (%s)' % (label, d['error'][:160])], 0
    lines, n = [], 0
    for x in d['stopped']:
        nm = x['detail'] or 'no project name'
        if x.get('ok'):
            n += 1
            k = x['kids']; kf = x['kids_failed']
            kids = (' and %d helper process%s (%s)' % (len(k), '' if len(k) == 1 else 'es', ', '.join(sorted(set(k)))[:160])) if k else ''
            lines.append('%s: stopped %s %s (pid %s)%s%s' % (label, x['kind'], nm, x['pid'], kids, ('; could not stop %s' % ', '.join(kf)[:160]) if kf else ''))
        else: lines.append('%s: could not stop %s %s (pid %s): %s' % (label, x['kind'], nm, x['pid'], str(x.get('err'))[:160]))
    if not d['stopped']:
        lines.append('%s: no Unity build running%s' % (label, ' with pid %s' % pid if pid else ''))
    if d['editors']: lines.append('%s: %d Unity editor%s left open (not touched)' % (label, d['editors'], '' if d['editors'] == 1 else 's'))
    if n:
        for chat, note in us_release_board(short): lines.append('%s: Callosum %s - %s' % (label, chat, note))
        if is_dell:
            for f in us_release_talk('%s' % ', '.join(x['detail'] or x['kind'] for x in d['stopped'] if x.get('ok'))):
                lines.append('%s: %s - UNITY_BUILD set to none' % (label, f))
        if any(x.get('glia') for x in d['stopped']):
            js = us_cancel_glia(pc)
            if js: lines.append('%s: Glia job%s %s cancelled (no retry)' % (label, '' if len(js) == 1 else 's', ', '.join(js)))
    return lines, n


def unity_stop(pc='all', pid=0, run=None):
    """stops Unity builds on one PC or all; {'message', 'lines', 'stopped'}"""
    if DEMO: return {'message': 'Demo: nothing to stop.', 'lines': [], 'stopped': 0}
    tg = us_targets(pc)
    if pid and len(tg) != 1: raise RuntimeError('A pid only works with one PC.')
    res = {}

    def go(t):
        res[t[1]] = us_stop_one(*t, pid=pid, run=run)
    th = [threading.Thread(target=go, args=(t,), daemon=True) for t in tg]
    for t in th: t.start()
    for t in th: t.join(100)
    lines, n = [], 0
    for t in tg:
        ls, k = res.get(t[1]) or (['%s: no answer in time' % t[0]], 0)
        lines += ls; n += k
    plog('unity stop (%s, %s): %s' % (pc, owner_name(), ' | '.join(lines))[:1500])
    with US_DELL['lock']: US_DELL['at'] = 0.0                 # the Status page looks again now
    head = ('Stopped %d Unity build%s.' % (n, '' if n == 1 else 's')) if n else 'No Unity build was stopped.'
    return {'message': head + '\n' + '\n'.join(lines), 'lines': lines, 'stopped': n}


# ---------------------------------------------------------------- the Dell's own Unity runs on the Status page
US_SCAN_PS = r"""@(Get-CimInstance Win32_Process -Filter "Name='Unity.exe'" -ErrorAction SilentlyContinue | ForEach-Object {
  [ordered]@{ pid = $_.ProcessId; since = $(try { ([DateTimeOffset]$_.CreationDate).ToUnixTimeSeconds() } catch { 0 }); cmd = "$($_.CommandLine)" } }) | ConvertTo-Json -Compress -Depth 2"""


def _us_scan():
    out = []
    try:
        r = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq Unity.exe', '/FO', 'CSV', '/NH'], capture_output=True, text=True, timeout=10,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if 'unity.exe' in (r.stdout or '').lower():
            raw = json.loads(us_run_dell(US_SCAN_PS) or '[]')
            for x in ([raw] if isinstance(raw, dict) else raw if isinstance(raw, list) else []):
                kind, detail = us_kind(str(x.get('cmd') or ''))
                out.append({'pid': int(x.get('pid') or 0), 'since': int(x.get('since') or 0), 'kind': kind, 'detail': detail})
    except Exception: out = US_DELL['list']
    with US_DELL['lock']: US_DELL.update(list=out, at=time.time(), busy=False)


def us_dell_apps():
    """the Dell's Unity processes, looked at every 20 s in the background (never blocks the Status page)"""
    if DEMO or not WIN: return []
    with US_DELL['lock']:
        if time.time() - US_DELL['at'] > 20 and not US_DELL['busy']:
            US_DELL['busy'] = True; threading.Thread(target=_us_scan, daemon=True).start()
        return list(US_DELL['list'])


_st_hub_before_us = st_hub
def st_hub():
    d = _st_hub_before_us()
    try:
        apps = sorted(us_dell_apps(), key=lambda a: (a['kind'].startswith('Unity editor'), a['since']))
        for a in apps:
            j = st_job(a['kind'], a['detail'], '', None, 'Unity.exe', a['since'] or None, None, False, None, None, 'app')
            if a['kind'] in US_KINDS: j['stop'] = {'pc': 'hub', 'pid': a['pid']}
            d['jobs'].append(j)
    except Exception: pass
    return d


_st_apps_before_us = st_apps
def st_apps(pc, beat):
    rows = _st_apps_before_us(pc, beat)
    used = set()
    for a in beat.get('apps') or []:
        if a.get('kind') not in US_KINDS or not a.get('pid'): continue
        for i, j in enumerate(rows):
            if i in used or j.get('source') != 'app' or j.get('kind') != a['kind']: continue
            if j.get('name') != str(a.get('detail') or a.get('name') or '')[:80]: continue
            j['stop'] = {'pc': pc, 'pid': int(a['pid'])}; used.add(i); break
    return rows


# ---------------------------------------------------------------- the button (POST) and the chat command
def _us_post(h, b):
    _f_bind(h, b, True)
    if not is_owner(): return {'_status': 403, 'error': 'only the owner can do this'}
    try: pid = int(b.get('pid') or 0)
    except (TypeError, ValueError): pid = 0
    r = unity_stop(str(b.get('pc') or 'all'), pid)
    with _ST['lock']: _ST['at'] = 0.0                         # the next Status read is fresh
    return dict(r, ok=True)


ext_route('POST', '/api/x/unitystop', _us_post)


_chat_before_us = Handler.chat
def us_chat(self, b):
    msgs = b.get('messages') or []
    last = next((m.get('content', '') for m in reversed(msgs) if m.get('role') == 'user'), '') or ''
    m = US_RE.match(last) if isinstance(last, str) else None
    if not m or not is_owner(): return _chat_before_us(self, b)
    pc = m.group(1).strip().strip('"\'') or 'all'
    pc = re.sub(r'(?i)^(?:on|the)\s+', '', pc).strip() or 'all'
    try: r = unity_stop(pc)
    except Exception as e: return self.archive_reply('Could not stop: %s' % e)
    head = r['message'].split('\n')[0]
    return self.archive_reply(head + '\n\n' + '\n'.join('- ' + x for x in r['lines']))


Handler.chat = us_chat

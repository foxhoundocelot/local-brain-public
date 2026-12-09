# 94wa_unityci.py - UNITY BUILD & TEST RUNNER (workload 'unity-ci', Dec 8 2026, unity-ci branch). Loads after 94w_workloads.
#
# Watches Unity project git repos (a list set on the Jobs page: folder + branch + the PC the folder is on; empty by default,
# kept in CFG uci_repos). When the watched branch gets a new commit (a merge, a commit), a Unity batch build plus EditMode and
# PlayMode tests are queued; a "Build + test now" button does the same by hand.
#   - Watching: every uci_poll_min minutes (5) a background loop asks git for the branch's commit (git rev-parse; on another PC
#     through a short signed node_run, on the hub with the hub's own git). Only reads; never pulls, switches or resets anything.
#     The first look only remembers the commit; a build starts on the next new one.
#   - Running: the build goes to the task runner as an ordinary node_run request (Claude-Tasks\in) carrying "unity_project", so
#     it takes one of that PC's Unity slots (60_swaps_runner_plans: runner_unity_slots; two builds of one project never run
#     together). Before it is handed over it claims <pc>:unity (+ a card) on the Callosum board as lb-unityci (callosum.pick)
#     and lets go when the answer is in. A watched (automatic) build also waits until that PC has no other runner job (idle).
#   - The command lines come from checked settings only (a folder, a branch, a Unity version from the PC's capability check or
#     the project's ProjectVersion.txt, CFG uci_unity_exe / site.json unity_ci.unity_exe for a fixed Unity.exe, three
#     switches and an optional build method) and are shown on the page before anything runs.
#   - Results: NUnit XML from -testResults (counts + the failed tests), the build's exit code and output folder, the last lines
#     of each Unity log; one line per run in Logs\unity-ci.jsonl. The one-line PASS / FAIL goes to the task runner's "last"
#     line (RUNNER['last']), which the wall status panel's Task runner tile shows, and to the panel log.
# GET/POST /api/x/unityci, runner tool {"tool":"unity_ci","action":"state|history|command|start|add|remove|watch"},
# workloads entry 'unity-ci' (kind build), page script /x/unityci.js (a card on the Jobs page).
import xml.etree.ElementTree as uci_et

CFG.setdefault('uci_repos', [])                  # [{id, path, branch, pc, unity, build, edit, play, method, last_seen, ...}]
CFG.setdefault('uci_watch', True)                # the background watch (nothing happens while the list is empty)
CFG.setdefault('uci_poll_min', 5)
CFG.setdefault('uci_timeout_min', 60)            # per build + tests run (the runner allows an hour at most)
uci_d = {'lock': threading.RLock(), 'runs': None, 'polled': {}, 'error': '', 'feed': [], 'ticking': False}
uci_runs_file = J(LOGS, 'unity-ci-runs.json')    # runs waiting or with the runner (a restart picks them up again)
uci_hist_file = J(LOGS, 'unity-ci.jsonl')        # every finished run, one JSON line each
uci_chat = 'lb-unityci'                          # its Callosum board file
uci_roots_default = [r'%ProgramFiles%\Unity\Hub\Editor', r'D:\Unity\Hub\Editor', r'D:\Program Files\Unity\Hub\Editor']
uci_bad_path = re.compile(r'''['"$%`;|&<>\r\n\t]''')
uci_branch_re = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._/-]{0,99}$')
uci_method_re = re.compile(r'^[A-Za-z_][A-Za-z0-9_.]{0,120}$')
uci_ver_re = re.compile(r'^[0-9][0-9A-Za-z.]{2,30}$')
uci_builds = ('win64', 'method', 'none')


# ---------------------------------------------------------------- settings: the watched repos
def uci_repos():
    r = CFG.get('uci_repos')
    return r if isinstance(r, list) else []


def uci_repo(rid):
    for r in uci_repos():
        if r.get('id') == rid: return r
    return None


def uci_save():
    try: save_json(CFG_FILE, CFG)
    except Exception as e: uci_d['error'] = 'saving the settings: %s' % str(e)[:160]


def uci_is_hub(pc):
    try: return node_is_hub(pc)
    except NameError: return str(pc or '').lower() in ('hub', '')


def uci_pc_name(pc):
    """the PC's name as the runner and the board know it (upper case; the hub = this PC's name)"""
    return (socket.gethostname() or 'HUB').upper() if uci_is_hub(pc) else str(pc or '').upper()


def uci_check_path(path):
    p = str(path or '').strip().strip('"').replace('/', '\\').rstrip('\\')
    if not p: raise ValueError('Type the Unity project folder (the one with Assets and ProjectSettings in it).')
    if uci_bad_path.search(p): raise ValueError('That folder name has a character the build command cannot carry safely (quotes, $, %, ;, |, & ...).')
    if not re.match(r'^(?:[A-Za-z]:\\.+|\\\\[^\\]+\\[^\\]+.*)$', p): raise ValueError('Give the full folder, e.g. D:\\Projects\\MyGame (or \\\\PC\\share\\MyGame).')
    if '\\..' in p: raise ValueError('No .. in the folder, please: give it in full.')
    return p


def uci_check_branch(b):
    b = str(b or '').strip()
    if not uci_branch_re.match(b) or '..' in b or b.endswith(('.lock', '/', '.')): raise ValueError('Pick a branch from the list (letters, digits, . _ - /).')
    return b


def uci_clean(b, old=None):
    """a repo record from the page's fields; ValueError with plain words when something is off"""
    o = dict(old or {})
    if 'path' in b or not old: o['path'] = uci_check_path(b.get('path'))
    if 'branch' in b or not old: o['branch'] = uci_check_branch(b.get('branch'))
    if 'pc' in b or not old:
        pc = str(b.get('pc') or 'hub').strip()
        if not re.match(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,40}$', pc): raise ValueError('Pick the PC the folder is on.')
        o['pc'] = 'hub' if uci_is_hub(pc) else pc.upper()
    if 'unity' in b or not old:
        u = str(b.get('unity') or '').strip()
        if u and not uci_ver_re.match(u): raise ValueError('Pick a Unity version from the list (or "the project\'s own").')
        o['unity'] = u
    if 'build' in b or not old:
        bd = str(b.get('build') or 'win64')
        if bd not in uci_builds: raise ValueError('Build: Windows player, a build method, or no build.')
        o['build'] = bd
    if 'method' in b or not old:
        m = str(b.get('method') or '').strip()
        if m and not uci_method_re.match(m): raise ValueError('A build method looks like MyBuild.PerformBuild (letters, digits, _ and dots).')
        o['method'] = m
    if o.get('build') == 'method' and not o.get('method'): raise ValueError('Type the build method (e.g. MyBuild.PerformBuild) or pick another build.')
    for k, d in (('edit', True), ('play', True), ('watch', True)):
        if k in b or not old: o[k] = bool(b.get(k, d))
    if not (o.get('build') != 'none' or o.get('edit') or o.get('play')): raise ValueError('Switch on at least one of: build, EditMode tests, PlayMode tests.')
    return o


def uci_add(b):
    o = uci_clean(b or {})
    key = '%s|%s|%s' % (o['path'].lower(), o['branch'], o['pc'])
    for r in uci_repos():
        if '%s|%s|%s' % (str(r.get('path')).lower(), r.get('branch'), r.get('pc')) == key: raise ValueError('That folder and branch are already watched.')
    base = re.sub(r'[^a-z0-9]+', '-', os.path.basename(o['path']).lower()).strip('-')[:24] or 'project'
    o['id'] = '%s-%s' % (base, hashlib.sha1(key.encode()).hexdigest()[:4])
    o.update(last_seen='', last_queued='', last_built='', added=time.strftime('%Y-%m-%d %H:%M'))
    CFG['uci_repos'] = uci_repos() + [o]; uci_save()
    return o


def uci_remove(rid):
    if not uci_repo(rid): raise ValueError('No watched repo called %s.' % rid)
    CFG['uci_repos'] = [r for r in uci_repos() if r.get('id') != rid]; uci_save()
    with uci_d['lock']:
        for run in uci_runs_all().values():
            if run['repo'] == rid and run['state'] == 'waiting': run['state'] = 'cancelled'
        uci_runs_save()
    return True


def uci_set(rid, b):
    with uci_d['lock']:
        r = uci_repo(rid)
        if not r: raise ValueError('No watched repo called %s.' % rid)
        n = uci_clean(b or {}, r)
        key = lambda x: '%s|%s|%s' % (str(x.get('path')).lower(), x.get('branch'), x.get('pc'))
        if key(n) != key(r):
            if any(key(o) == key(n) for o in uci_repos() if o is not r): raise ValueError('That folder and branch are already watched.')
            n.update(last_seen='', last_queued='', last_built='', watch_error='')     # a different folder / branch / PC: look afresh
            uci_d['polled'].pop(rid, None)
        CFG['uci_repos'] = [n if o is r else o for o in uci_repos()]     # a new dict: readers holding the old one are not disturbed
        uci_save()
        return n


# ---------------------------------------------------------------- Unity: which PCs have it, which Unity.exe, which command
def uci_caps():
    try:
        with GL['lock']: return json.loads(json.dumps(GL.get('caps') or {}))
    except (NameError, KeyError): return {}


def uci_roots():
    r = site('unity_ci.editor_roots', None)
    return [str(x) for x in r if str(x).strip()][:8] if isinstance(r, list) and r else list(uci_roots_default)


def uci_hub_versions():
    out = []
    for r in uci_roots():
        d = os.path.expandvars(r)
        try:
            for v in sorted(os.listdir(d)):
                if os.path.isfile(J(d, v, 'Editor', 'Unity.exe')) and v not in out: out.append(v)
        except OSError: pass
    return out


def uci_pcs():
    """PCs a build can run on: [{'pc', 'label', 'hub', 'unity': [versions], 'note'}] - from Glia's capability check, plus the hub"""
    out = []
    hv = uci_hub_versions()
    if hv or uci_exe_override('hub'):
        out.append({'pc': 'hub', 'label': 'this PC (the hub)', 'hub': True, 'unity': hv, 'note': ''})
    for pc, c in sorted(uci_caps().items()):
        if not isinstance(c, dict) or uci_is_hub(pc): continue
        vers = [str(v) for v in (c.get('unity') or []) if v][:8]
        if vers or uci_exe_override(pc):
            out.append({'pc': str(pc).upper(), 'label': str(pc).upper(), 'hub': False, 'unity': vers, 'note': c.get('note') or ''})
    return out


def uci_exe_override(pc):
    """a fixed Unity.exe for a PC: CFG uci_unity_exe {"<PC>": path} first, then site.json unity_ci.unity_exe"""
    name = uci_pc_name(pc)
    for src in (CFG.get('uci_unity_exe'), site('unity_ci.unity_exe', None)):
        if isinstance(src, dict):
            for k, v in src.items():
                if (str(k).upper() == name or (uci_is_hub(k) and uci_is_hub(pc))) and str(v or '').lower().endswith('unity.exe') and not uci_bad_path.search(str(v)):
                    return str(v)
    return ''


def uci_project_version(repo):
    """the Unity version the project asks for, when the hub can read its ProjectSettings\\ProjectVersion.txt ('' otherwise)"""
    try:
        if not uci_is_hub(repo.get('pc')) and not str(repo.get('path') or '').startswith('\\\\'): return ''
        with open(J(repo['path'], 'ProjectSettings', 'ProjectVersion.txt'), encoding='utf-8', errors='replace') as f:
            m = re.search(r'm_EditorVersion:\s*(\S+)', f.read(4000))
        return m.group(1) if m and uci_ver_re.match(m.group(1)) else ''
    except Exception: return ''


def uci_unity(repo):
    """(exe or '', version or '', plain words on where Unity comes from)"""
    ov = uci_exe_override(repo.get('pc'))
    if ov: return ov, '', 'set in the settings (uci_unity_exe / site.json unity_ci.unity_exe)'
    want = repo.get('unity') or uci_project_version(repo)
    pcs = {p['pc']: p for p in uci_pcs()}
    have = (pcs.get('hub' if uci_is_hub(repo.get('pc')) else str(repo.get('pc')).upper()) or {}).get('unity') or []
    if want:
        why = 'Unity %s (%s), the first of these that exists on the PC: %s' % (
            want, 'picked on this page' if repo.get('unity') else "the project's ProjectVersion.txt", '; '.join(uci_roots()))
        return '', want, why + ('' if not have or want in have else '. Not in that PC\'s capability check (it has %s).' % ', '.join(have))
    return '', '', "the version in the project's ProjectSettings\\ProjectVersion.txt, read on the PC when the run starts (installed there: %s)" % (', '.join(have) or 'none found')


def uci_out_root():
    v = str(CFG.get('uci_out_root') or site('unity_ci.out_root', '') or r'%USERPROFILE%\UnityCI')
    return v if not re.search(r'''['"$`;|&<>\r\n]''', v) else r'%USERPROFILE%\UnityCI'


def uci_steps(repo):
    """[(name, args, xml)] - every argument from a checked setting; {OUT} is the run's folder on the PC, -logFile is added per step"""
    p = repo['path']; st = []
    safe = re.sub(r'[^A-Za-z0-9_-]+', '', os.path.basename(p)) or 'Game'
    if repo.get('build') == 'win64':
        st.append(('build', ['-batchmode', '-nographics', '-quit', '-projectPath', p, '-buildTarget', 'Win64', '-buildWindows64Player', '{OUT}\\Build\\%s.exe' % safe], ''))
    elif repo.get('build') == 'method':
        st.append(('build', ['-batchmode', '-nographics', '-quit', '-projectPath', p, '-executeMethod', repo['method'], '-buildOutput', '{OUT}\\Build'], ''))
    if repo.get('edit'):
        st.append(('editmode', ['-batchmode', '-nographics', '-projectPath', p, '-runTests', '-testPlatform', 'EditMode', '-testResults', '{OUT}\\editmode.xml'], 'editmode.xml'))
    if repo.get('play'):
        st.append(('playmode', ['-batchmode', '-projectPath', p, '-runTests', '-testPlatform', 'PlayMode', '-testResults', '{OUT}\\playmode.xml'], 'playmode.xml'))
    return st


def uci_q(a):
    return '"%s"' % a if re.search(r'\s', a) else a


def uci_command(repo, run_id='<run>'):
    """what will run, in plain words and as command lines (shown on the page before anything runs)"""
    exe, ver, why = uci_unity(repo)
    out = '%s\\%s\\%s' % (uci_out_root(), repo['id'], run_id)
    shown = exe or ('<Unity %s>\\Editor\\Unity.exe' % ver if ver else '<Unity from ProjectVersion.txt>\\Editor\\Unity.exe')
    lines = []
    for name, args, xml in uci_steps(repo):
        a = [x.replace('{OUT}', out) for x in args] + ['-logFile', '%s\\%s.log' % (out, name)]
        lines.append('%s: %s %s' % (name, uci_q(shown), ' '.join(uci_q(x) for x in a)))
    pc = uci_pc_name(repo.get('pc'))
    return {'pc': pc, 'hub': uci_is_hub(repo.get('pc')), 'unity': shown, 'unity_why': why, 'out': out, 'lines': lines,
            'board': '%s:unity (+ a free card) as %s' % (uci_cb_pc(repo.get('pc')), uci_chat),
            'git': 'only reads: checks the folder has %s checked out and notes its commit; never pulls or switches' % repo['branch']}


uci_ps = r"""$ErrorActionPreference = 'Continue'
function Say($k, $v) { Write-Output ('@@UCI ' + $k + ' ' + $v) }
$proj = '__PROJ__'; $branch = '__BRANCH__'; $want = '__UNITY__'; $exeSet = '__EXE__'
$out = [Environment]::ExpandEnvironmentVariables('__OUT__')
$roots = @(__ROOTS__)
$steps = @(__STEPS__)
if (-not (Test-Path -LiteralPath (Join-Path $proj 'ProjectSettings'))) { Say 'ERROR' ('No Unity project at ' + $proj + ' on this PC (no ProjectSettings folder).'); exit 3 }
$head = ''
if (Get-Command git -ErrorAction SilentlyContinue) {
  $cur = "$(& git -C $proj rev-parse --abbrev-ref HEAD 2>$null)".Trim()
  if ($cur -and $branch -and $cur -ne $branch) { Say 'ERROR' ("The folder has branch '" + $cur + "' checked out, not '" + $branch + "'. Nothing was switched: check out " + $branch + ' there first.'); exit 3 }
  $head = "$(& git -C $proj rev-parse HEAD 2>$null)".Trim()
} else { Say 'NOTE' 'git is not installed on this PC: the commit is not recorded.' }
Say 'COMMIT' $head
if (-not $want) { $pv = Join-Path $proj 'ProjectSettings\ProjectVersion.txt'; if (Test-Path -LiteralPath $pv) { $m = Select-String -LiteralPath $pv -Pattern 'm_EditorVersion:\s*(\S+)' | Select-Object -First 1; if ($m) { $want = $m.Matches[0].Groups[1].Value } } }
$exe = ''
if ($exeSet) { if (Test-Path -LiteralPath $exeSet) { $exe = $exeSet } else { Say 'ERROR' ('The Unity set in the settings is not there: ' + $exeSet); exit 3 } }
if (-not $exe -and $want) { foreach ($r in $roots) { $c = Join-Path ([Environment]::ExpandEnvironmentVariables($r)) ($want + '\Editor\Unity.exe'); if (Test-Path -LiteralPath $c) { $exe = $c; break } } }
if (-not $exe) {
  $have = @(); foreach ($r in $roots) { $d = [Environment]::ExpandEnvironmentVariables($r); if (Test-Path -LiteralPath $d) { $have += @(Get-ChildItem -LiteralPath $d -Directory -ErrorAction SilentlyContinue | ForEach-Object { $_.Name }) } }
  if (-not $have) { $have = @('none') }
  Say 'ERROR' ('Unity ' + $want + ' is not installed on this PC (found: ' + ($have -join ', ') + ').'); exit 3
}
Say 'UNITY' $exe
New-Item -ItemType Directory -Force -Path $out | Out-Null
Say 'OUT' $out
$all = $true; $res = @()
foreach ($s in $steps) {
  $log = Join-Path $out ($s.name + '.log')
  $a = @($s.args | ForEach-Object { $_.Replace('{OUT}', $out) }) + @('-logFile', $log)
  $line = ($a | ForEach-Object { if ($_ -match '\s') { '"' + $_ + '"' } else { $_ } }) -join ' '
  Say 'STEP' ($s.name + ' ' + $line)
  $t0 = Get-Date
  try { $p = Start-Process -FilePath $exe -ArgumentList $line -Wait -PassThru -WindowStyle Hidden; $code = $p.ExitCode } catch { Say 'NOTE' ('could not start Unity: ' + $_); $code = 99 }
  $secs = [int]((Get-Date) - $t0).TotalSeconds
  if (Test-Path -LiteralPath $log) { Get-Content -LiteralPath $log -Tail 8 -ErrorAction SilentlyContinue | ForEach-Object { $t = "$_"; if ($t.Length -gt 160) { $t = $t.Substring(0, 160) }; Say 'LOG' ($s.name + ' ' + $t) } }
  $cnt = $null
  if ($s.xml) {
    $xf = Join-Path $out $s.xml
    if (Test-Path -LiteralPath $xf) {
      try {
        [xml]$x = Get-Content -LiteralPath $xf -Raw; $r = $x.SelectSingleNode('/test-run'); $sb = '<test-run'
        foreach ($k in 'result', 'total', 'passed', 'failed', 'skipped', 'inconclusive', 'duration') { $sb += ' ' + $k + '="' + [Security.SecurityElement]::Escape("$($r.GetAttribute($k))") + '"' }
        $sb += '>'; $n = 0
        $cnt = @{ total = "$($r.GetAttribute('total'))"; passed = "$($r.GetAttribute('passed'))"; failed = "$($r.GetAttribute('failed'))"; skipped = "$($r.GetAttribute('skipped'))" }
        foreach ($tc in $x.SelectNodes("//test-case[@result='Failed']")) {
          if ($n -ge 8) { break }; $n++; $msg = ''; $mn = $tc.SelectSingleNode('failure/message'); if ($mn) { $msg = ($mn.InnerText -replace '\s+', ' ').Trim() }
          if ($msg.Length -gt 200) { $msg = $msg.Substring(0, 200) }
          $sb += '<test-case fullname="' + [Security.SecurityElement]::Escape("$($tc.GetAttribute('fullname'))") + '" result="Failed"><failure><message>' + [Security.SecurityElement]::Escape($msg) + '</message></failure></test-case>'
        }
        Say 'XML' ($s.name + ' ' + $sb + '</test-run>')
      } catch { Say 'XML' ($s.name + ' UNREADABLE') }
    } else { Say 'XML' ($s.name + ' MISSING') }
  }
  Say 'DONE' ($s.name + ' ' + $code + ' ' + $secs)
  $res += @{ name = $s.name; code = $code; secs = $secs; tests = $cnt }
  if ($code -ne 0) { $all = $false; if ($s.name -eq 'build') { Say 'NOTE' 'The build failed: the tests were skipped.'; break } }
}
Say 'SUMMARY' (@{ ok = $all; out = $out; commit = $head; unity = $exe; steps = $res } | ConvertTo-Json -Compress -Depth 4)
if ($all) { exit 0 } else { exit 1 }
"""


def uci_ps_q(s): return str(s or '').replace("'", "''")


def uci_script(repo, run_id):
    exe, ver, _ = uci_unity(repo)
    steps = []
    for name, args, xml in uci_steps(repo):
        steps.append("@{ name = '%s'; xml = '%s'; args = @(%s) }" % (name, xml, ', '.join("'%s'" % uci_ps_q(a) for a in args)))
    s = uci_ps
    for k, v in (('__PROJ__', repo['path']), ('__BRANCH__', repo['branch']), ('__UNITY__', ver), ('__EXE__', exe),
                 ('__OUT__', '%s\\%s\\%s' % (uci_out_root(), repo['id'], run_id))):
        s = s.replace(k, uci_ps_q(v))
    s = s.replace('__ROOTS__', ', '.join("'%s'" % uci_ps_q(r) for r in uci_roots())).replace('__STEPS__', ', '.join(steps))
    return s


# ---------------------------------------------------------------- reading the answer: NUnit XML, the log tails, the summary
def uci_parse_nunit(text):
    """NUnit 3 XML (Unity's -testResults, whole or the short form the script prints) -> counts + failed tests, None if unreadable"""
    try: root = uci_et.fromstring(str(text or '').strip())
    except Exception: return None
    run = root if root.tag == 'test-run' else root.find('.//test-run')
    if run is None: return None
    def n(k):
        try: return int(float(run.get(k) or 0))
        except ValueError: return 0
    fails = []
    for tc in run.iter('test-case'):
        if str(tc.get('result') or '').lower() == 'failed':
            m = tc.find('failure/message')
            fails.append({'name': tc.get('fullname') or tc.get('name') or '?', 'message': ((m.text if m is not None else '') or '').strip()[:300]})
    c = {'result': run.get('result') or '', 'total': n('total'), 'passed': n('passed'), 'failed': n('failed'), 'skipped': n('skipped'),
         'inconclusive': n('inconclusive'), 'failures': fails[:15]}
    try: c['duration'] = round(float(run.get('duration') or 0), 1)
    except ValueError: c['duration'] = None
    return c


def uci_parse_out(out):
    """the script's @@UCI lines -> {'error', 'commit', 'unity', 'out', 'steps': {name: {code, secs}}, 'tests': {...}, 'logs': {...}, 'summary'}"""
    r = {'error': '', 'commit': '', 'unity': '', 'out': '', 'notes': [], 'steps': {}, 'tests': {}, 'logs': {}, 'summary': None, 'xml_missing': []}
    for line in str(out or '').splitlines():
        if not line.startswith('@@UCI '): continue
        k, _, v = line[6:].partition(' ')
        if k == 'ERROR': r['error'] = v[:300]
        elif k in ('COMMIT', 'UNITY', 'OUT'): r[k.lower()] = v.strip()[:300]
        elif k == 'NOTE': r['notes'].append(v[:200])
        elif k == 'LOG':
            nm, _, t = v.partition(' '); r['logs'].setdefault(nm, []).append(t[:200])
        elif k == 'XML':
            nm, _, t = v.partition(' ')
            c = uci_parse_nunit(t) if t.strip().startswith('<') else None
            if c is not None: r['tests'][nm] = c
            else: r['xml_missing'].append(nm)
        elif k == 'DONE':
            p = v.split()
            if len(p) >= 3:
                try: r['steps'][p[0]] = {'code': int(p[1]), 'secs': int(p[2])}
                except ValueError: pass
        elif k == 'SUMMARY':
            try: r['summary'] = json.loads(v)
            except ValueError: pass
    sm = r['summary'] if isinstance(r['summary'], dict) else {}
    for k in ('commit', 'unity', 'out'):
        if not r[k] and isinstance(sm.get(k), str): r[k] = sm[k][:300]
    st = sm.get('steps')
    for s in (st if isinstance(st, list) else [st] if isinstance(st, dict) else []):
        if not isinstance(s, dict) or not s.get('name'): continue
        nm = str(s['name'])[:20]
        try:
            if nm not in r['steps']: r['steps'][nm] = {'code': int(s.get('code')), 'secs': int(s.get('secs') or 0)}
        except (TypeError, ValueError): pass
        t = s.get('tests')
        if nm not in r['tests'] and isinstance(t, dict):           # the XML line was cut off: the counts from the summary
            try:
                r['tests'][nm] = dict({k: int(float(t.get(k) or 0)) for k in ('total', 'passed', 'failed', 'skipped')}, result='', failures=[], duration=None, inconclusive=0)
                if nm in r['xml_missing']: r['xml_missing'].remove(nm)
            except (TypeError, ValueError): pass
    return r


# ---------------------------------------------------------------- runs: waiting -> sent (with the runner) -> passed / failed
def uci_runs_all():
    with uci_d['lock']:
        if uci_d['runs'] is None:
            d = load_json(uci_runs_file, {})
            uci_d['runs'] = d if isinstance(d, dict) else {}
        return uci_d['runs']


def uci_runs_save():
    with uci_d['lock']:
        live = {k: v for k, v in uci_runs_all().items() if v.get('state') in ('waiting', 'sent')}
        uci_d['runs'] = dict(live, **{k: v for k, v in uci_runs_all().items() if v.get('state') not in ('waiting', 'sent')
                                     and time.time() - (v.get('finished_t') or 0) < 3600})
        try: os.makedirs(LOGS, exist_ok=True); save_json(uci_runs_file, live)
        except Exception as e: uci_d['error'] = 'saving the runs: %s' % str(e)[:160]


def uci_active(rid):
    return [r for r in uci_runs_all().values() if r['repo'] == rid and r['state'] in ('waiting', 'sent')]


def uci_queue(rid, why='by hand', by='page', auto=False):
    """a run waits for its PC (the dispatcher hands it to the runner); one at a time per repo"""
    repo = uci_repo(rid)
    if not repo: raise ValueError('No watched repo called %s.' % rid)
    ok, msg = uci_ok()
    if not ok: raise RuntimeError(msg)
    with uci_d['lock']:
        act = uci_active(rid)
        if act: return dict(act[0], note='already %s' % ('waiting for its PC' if act[0]['state'] == 'waiting' else 'running'))
        run_id = time.strftime('%Y%m%d-%H%M%S')
        tag = 'uci-%s-%s' % (rid[:30], run_id)
        run = {'id': tag, 'run': run_id, 'repo': rid, 'name': os.path.basename(repo['path']), 'path': repo['path'], 'branch': repo['branch'],
               'pc': uci_pc_name(repo.get('pc')), 'why': str(why)[:120], 'by': str(by)[:30], 'auto': bool(auto), 'state': 'waiting',
               'queued': time.strftime('%Y-%m-%d %H:%M:%S'), 'queued_t': time.time(), 'wait_why': 'waiting for its turn', 'commit_seen': repo.get('last_seen') or ''}
        uci_runs_all()[tag] = run
        if auto: repo['last_queued'] = repo.get('last_seen') or ''; uci_save()
        uci_runs_save()
    plog('Unity CI: %s queued (%s)' % (tag, why))
    threading.Thread(target=uci_dispatch, daemon=True).start() if not DEMO else None
    return run


def uci_cb_pc(pc):
    try: return cb_pc(uci_pc_name(pc))
    except NameError: return re.sub(r'[^a-z0-9]', '', uci_pc_name(pc).lower()) or 'pc'


def uci_pc_ready(run):
    """'' = it may go now, else plain words on why it waits"""
    pc = run['pc']
    if not uci_is_hub(pc):
        try:
            nid, live = node_find(pc)
            if not node_online(live): return '%s is offline' % pc
        except Exception as e: return str(e)[:120]
    if run.get('auto'): return uci_pc_idle_why(run)
    return ''


def uci_pc_idle_why(run):
    """a watched (automatic) build: '' only when that PC is idle - no runner job, no other Unity CI run of ours there, not paused
    (a game / the Unity editor open), on mains, inside its hours, cool, no Glia part, Blender build or GPU job (Glia's own rules)"""
    pc = run['pc']; tail = '; a watched build waits for it to be idle'
    try: busy = runner_pc_busy(pc)
    except NameError: busy = []
    if busy: return '%s is busy (%s)%s' % (pc, busy[0].get('busy') or 'a runner job', tail)
    mine = [r for r in uci_runs_all().values() if r is not run and r.get('state') == 'sent' and r.get('pc') == pc]
    if mine: return '%s is running another Unity CI build (%s)%s' % (pc, mine[0]['name'], tail)
    if uci_is_hub(pc):
        try: b = [x for x in busy_jobs() if not str(x).startswith('runner ')]
        except NameError: b = []
        if b: return 'the hub is busy (%s)%s' % (b[0], tail)
        return ''
    try: nid, live = node_find(pc)
    except Exception as e: return str(e)[:120]
    fn = globals().get('glia_pc_why')
    if fn:
        try: why = fn(nid, pc, None)
        except Exception as e: why = 'check failed: %s' % str(e)[:80]
        if why and not why.startswith('capability check'): return '%s: %s%s' % (pc, why, tail)
    try:
        if pc in (bh_busy_pcs() or ()): return '%s has a Blender build running%s' % (pc, tail)
    except Exception: pass
    try:
        if pc_busy(nid): return '%s has a GPU job running%s' % (pc, tail)
    except Exception: pass
    return ''


def uci_claim(run):
    """(ok, holds, why): <pc>:unity + a free card on the Callosum board, as lb-unityci"""
    if not globals().get('CBM'): return True, [], 'no Callosum board here'
    try:
        mins = int(CFG.get('uci_timeout_min') or 60) + 15
        okp, card, e, why = CBM.pick(uci_chat, uci_cb_pc(run['pc']), 'Unity CI: %s (%s)' % (run['name'], run['branch']), mins=mins, root=CB_DIR)
        if not okp: return False, [], why
        pcs = uci_cb_pc(run['pc'])
        return True, ['%s:unity' % pcs] + (['%s:%s' % (pcs, card)] if card else []), ''
    except Exception as e: return False, [], 'the Callosum board: %s' % str(e)[:160]


def uci_release(run):
    holds = run.get('holds') or []
    if not holds or not globals().get('CBM'): return
    keep = set()
    for r in uci_runs_all().values():
        if r is not run and r.get('state') == 'sent': keep.update(r.get('holds') or [])
    drop = [h for h in holds if h not in keep]
    try:
        if drop: CBM.release(uci_chat, drop, root=CB_DIR)
    except Exception as e: uci_d['error'] = 'releasing the board: %s' % str(e)[:160]


def uci_send(run):
    """hand one run to the task runner: a node_run request with unity_project, so it takes one of that PC's Unity slots"""
    repo = uci_repo(run['repo'])
    if not repo: run.update(state='cancelled', wait_why='the repo was removed'); return False
    why = uci_pc_ready(run)
    if why: run['wait_why'] = why; return False
    okc, holds, why = uci_claim(run)
    if not okc: run['wait_why'] = 'waits for the Callosum board: %s' % why; return False
    cmd = uci_command(repo, run['run'])
    req = {'tool': 'node_run', 'node': 'hub' if uci_is_hub(repo.get('pc')) else run['pc'], 'script': uci_script(repo, run['run']),
           'timeout': max(300, min(3600, int(CFG.get('uci_timeout_min') or 60) * 60)), 'unity_project': repo['path'], 'chat': 'unity-ci', 'by': 'unity-ci'}
    try:
        os.makedirs(TASK_IN, exist_ok=True)
        p = J(TASK_IN, run['id'] + '.json'); tmp = p + '.tmp'
        with open(tmp, 'w', encoding='utf-8', newline='') as f: json.dump(req, f, indent=1)
        os.replace(tmp, p)
    except Exception as e:
        run['holds'] = holds; uci_release(run); run['holds'] = []
        run['wait_why'] = 'could not write the runner request: %s' % str(e)[:120]; return False
    run.update(state='sent', sent=time.strftime('%Y-%m-%d %H:%M:%S'), sent_t=time.time(), holds=holds, command=cmd['lines'], out=cmd['out'],
               want_steps=[x[0] for x in uci_steps(repo)],
               wait_why='', unity=cmd['unity'])
    plog('Unity CI: %s handed to the task runner for %s' % (run['id'], run['pc']))
    return True


def uci_dispatch():
    with uci_d['lock']:
        changed = False
        for run in sorted(uci_runs_all().values(), key=lambda r: r.get('queued_t') or 0):
            if run['state'] != 'waiting': continue
            before = (run['state'], run.get('wait_why'))
            uci_send(run)
            changed = changed or before != (run['state'], run.get('wait_why'))
        if changed: uci_runs_save()


def uci_feed(line):
    """the one-line PASS / FAIL: the task runner's last line (the wall panel's Task runner tile) + the panel log"""
    uci_d['feed'] = (uci_d['feed'] + [{'t': time.strftime('%m-%d %H:%M'), 'text': line}])[-20:]
    plog(line)
    try:
        with RUNNER_LOCK: RUNNER['last'] = line
    except NameError: pass


def uci_finish(run, res):
    """turn the runner's answer into the result: counts, pass / fail, the history line, the board released, the feed line"""
    out = str(res.get('out') or '')
    p = uci_parse_out(out)
    tests = p['tests']
    tot = {k: sum(int(t.get(k) or 0) for t in tests.values()) for k in ('total', 'passed', 'failed', 'skipped')}
    build = p['steps'].get('build')
    repo = uci_repo(run['repo'])
    want = [x[0] for x in uci_steps(repo)] if repo else list(run.get('want_steps') or [])
    want = list(run.get('want_steps') or want)
    err = p['error']
    if not err and not res.get('ok'):                    # the runner's own words: cut off by a restart, no answer, crashed
        why = str(res.get('error') or '') or (str(res.get('note') or '') if res.get('pending') or not p['steps'] else '')
        if res.get('cut_off') or res.get('pending') or not p['steps'] or res.get('error'): err = (why or 'no answer from the PC')[:300]
    if not err and not p['steps']: err = 'the PC answered but no step reported back (output empty or cut off)'
    missing = [n for n in ('editmode', 'playmode') if n in p['steps'] and n not in tests]
    not_run = [n for n in want if n not in p['steps'] and not (build and build['code'] != 0)]
    passed = (bool(res.get('ok')) and not err and tot['failed'] == 0 and bool(p['steps']) and all(s['code'] == 0 for s in p['steps'].values())
              and not missing and not not_run)
    if passed: result = 'passed'
    elif err: result = 'error'
    else: result = 'failed'
    logs = []
    for nm, ls in p['logs'].items(): logs += ['[%s] %s' % (nm, l) for l in ls]
    secs = round(time.time() - (run.get('sent_t') or time.time()))
    build_out = ((p['out'] or run.get('out') or '') + '\\Build') if build is not None and build.get('code') == 0 else ''
    rec = {k: run.get(k) for k in ('id', 'run', 'repo', 'name', 'path', 'branch', 'pc', 'why', 'by', 'auto', 'queued', 'sent', 'command')}
    rec.update(finished=time.strftime('%Y-%m-%d %H:%M:%S'), secs=secs, ok=passed, result=result, error=err, commit=p['commit'] or run.get('commit_seen') or '',
               unity=p['unity'] or run.get('unity') or '', out=p['out'] or run.get('out') or '', build=({'code': build['code'], 'secs': build['secs'], 'out': build_out} if build else None),
               steps=p['steps'], tests={k: {x: v.get(x) for x in ('result', 'total', 'passed', 'failed', 'skipped', 'duration')} for k, v in tests.items()},
               failures=[dict(f, platform=k) for k, v in tests.items() for f in v.get('failures') or []][:20], xml_missing=missing,
               notes=p['notes'][:5], log_tail=logs[-40:], not_run=not_run, **tot)
    try:
        os.makedirs(LOGS, exist_ok=True)
        with open(uci_hist_file, 'a', encoding='utf-8', newline='') as f: f.write(json.dumps(rec, default=str) + '\n')
    except Exception as e: uci_d['error'] = 'writing the history: %s' % str(e)[:160]
    uci_release(run)
    run.update(state=result if result != 'error' else 'failed', finished_t=time.time(), result=result, holds=[])
    repo = uci_repo(run['repo'])
    if repo:
        if rec['commit']: repo['last_built'] = rec['commit']
        repo['last'] = {k: rec[k] for k in ('result', 'finished', 'total', 'passed', 'failed', 'error', 'commit', 'id')}
        uci_save()
    if result == 'passed':
        line = 'Unity CI %s (%s): PASSED - %d tests passed%s on %s' % (run['name'], run['branch'], tot['passed'], ', build ok' if build else '', run['pc'])
    elif result == 'error':
        line = 'Unity CI %s (%s): DID NOT RUN - %s' % (run['name'], run['branch'], err[:120])
    else:
        bits = []
        if build and build['code'] != 0: bits.append('build failed (exit %s)' % build['code'])
        if tot['failed']: bits.append('%d of %d tests failed' % (tot['failed'], tot['total']))
        if missing: bits.append('no results from %s' % ', '.join(missing))
        if not_run: bits.append('%s did not run' % ', '.join(not_run))
        if not bits: bits.append('a step ended with an error')
        line = 'Unity CI %s (%s): FAILED - %s on %s' % (run['name'], run['branch'], ', '.join(bits), run['pc'])
    uci_feed(line)
    return rec


def uci_collect():
    """answers of runs the runner finished (Claude-Tasks\\out\\<tag>.json)"""
    with uci_d['lock']:
        changed = False
        for run in list(uci_runs_all().values()):
            if run['state'] != 'sent': continue
            f = J(TASK_OUT, run['id'] + '.json')
            res = load_json(f, None) if os.path.isfile(f) else None
            if isinstance(res, dict) and (res.get('request') in (None, run['id'])):
                uci_finish(run, res); changed = True
            elif time.time() - (run.get('sent_t') or 0) > int(CFG.get('uci_timeout_min') or 60) * 60 + 3 * 3600:
                uci_finish(run, {'ok': False, 'error': 'no answer from the task runner after %d hours' % ((time.time() - run['sent_t']) // 3600)}); changed = True
        if changed: uci_runs_save()


# ---------------------------------------------------------------- watching: git rev-parse of each watched branch
def uci_git(pc, path, args, timeout=30):
    """git -C <path> <args> on the PC the folder is on; text out, RuntimeError with plain words"""
    if uci_is_hub(pc):
        g = shutil.which('git')
        if not g: raise RuntimeError('git is not installed on this PC (the hub): install Git for Windows to watch repos.')
        r = subprocess.run([g, '-C', path] + list(args), capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout,
                           creationflags=NOWIN, stdin=subprocess.DEVNULL)
        if r.returncode: raise RuntimeError(((r.stderr or r.stdout or '').strip().splitlines() or ['git failed'])[-1][:200])
        return r.stdout
    scr = ("if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Write-Output '@@UCI NOGIT'; exit 9 }\n"
           "& git -C '%s' %s 2>&1; exit $LASTEXITCODE" % (uci_ps_q(path), ' '.join("'%s'" % uci_ps_q(a) for a in args)))
    r = node_run(pc, scr, timeout, timeout + 15) or {}
    out = str(r.get('out') or '')
    if '@@UCI NOGIT' in out: raise RuntimeError('git is not installed on %s: install Git for Windows there to watch repos.' % pc)
    if r.get('pending'): raise RuntimeError('%s did not answer in time.' % pc)
    if not r.get('ok'): raise RuntimeError((out.strip().splitlines() or [str(r.get('note') or 'git failed')])[-1][:200])
    return out


def uci_branches(pc, path):
    path = uci_check_path(path)
    out = uci_git(pc or 'hub', path, ['for-each-ref', '--format=%(refname:short)', 'refs/heads'])
    br = [l.strip() for l in out.splitlines() if l.strip() and uci_branch_re.match(l.strip())]
    if not br: raise RuntimeError('No branches found there: is it a git repo?')
    cur = ''
    try: cur = uci_git(pc or 'hub', path, ['rev-parse', '--abbrev-ref', 'HEAD']).strip()
    except Exception: pass
    return {'branches': br[:200], 'current': cur if cur in br else ''}


def uci_head(repo):
    out = uci_git(repo.get('pc'), repo['path'], ['rev-parse', '--verify', '--quiet', 'refs/heads/' + repo['branch']]).strip()
    m = re.search(r'\b[0-9a-f]{40}\b', out)
    if not m: raise RuntimeError('branch %s not found in %s' % (repo['branch'], repo['path']))
    return m.group(0)


def uci_poll(force=False):
    """look at each watched branch (every uci_poll_min minutes); a new commit queues a build"""
    if not CFG.get('uci_watch', True) and not force: return
    every = max(1, int(CFG.get('uci_poll_min') or 5)) * 60
    for repo in list(uci_repos()):
        if not repo.get('watch', True): continue
        if not force and time.time() - uci_d['polled'].get(repo['id'], 0) < every: continue
        uci_d['polled'][repo['id']] = time.time()
        try: sha = uci_head(repo)
        except Exception as e:
            repo['watch_error'] = str(e)[:200]; continue
        repo['watch_error'] = ''; repo['checked'] = time.strftime('%H:%M')
        if not repo.get('last_seen'):                    # the first look only remembers where the branch is
            repo['last_seen'] = sha; repo['last_queued'] = sha; uci_save(); continue
        if sha != repo['last_seen']: repo['last_seen'] = sha; uci_save()
        if sha != repo.get('last_queued') and not uci_active(repo['id']):
            try: uci_queue(repo['id'], 'new commit %s on %s' % (sha[:8], repo['branch']), 'watch', auto=True)
            except Exception as e: repo['watch_error'] = str(e)[:200]


def uci_tick():
    if uci_d['ticking']: return
    uci_d['ticking'] = True
    try:
        uci_collect()
        uci_poll()
        uci_dispatch()
    finally: uci_d['ticking'] = False


def uci_loop():
    time.sleep(40)
    while True:
        try: uci_tick(); uci_d['error'] = '' if uci_d['error'].startswith('loop:') else uci_d['error']
        except Exception as e: uci_d['error'] = 'loop: %s' % str(e)[:200]
        time.sleep(20)


# ---------------------------------------------------------------- what the page, the runner and the workloads list see
def uci_history(n=30, rid=None):
    out = []
    try:
        with open(uci_hist_file, encoding='utf-8', errors='replace') as f: lines = f.readlines()[-2000:]
    except OSError: return []
    for l in reversed(lines):
        try: r = json.loads(l)
        except ValueError: continue
        if rid and r.get('repo') != rid: continue
        out.append(r)
        if len(out) >= n: break
    return out


def uci_ok():
    if not uci_pcs(): return False, ('No PC with Unity found yet. Install Unity (through Unity Hub) on a PC, then press "Check PCs\' tools" on the Jobs page '
                                     'so Local-Brain sees it. Unity somewhere unusual? Ask Claude to point Local-Brain at that Unity.exe.')
    return True, ''


def uci_state():
    ok, why = uci_ok()
    runs = sorted(uci_runs_all().values(), key=lambda r: -(r.get('queued_t') or 0))
    repos = []
    for r in uci_repos():
        q = dict(r)
        try: q['command'] = uci_command(r)
        except Exception as e: q['command'] = {'lines': [], 'error': str(e)[:160]}
        q['active'] = [{k: a.get(k) for k in ('id', 'state', 'wait_why', 'queued', 'sent', 'why')} for a in uci_active(r['id'])]
        repos.append(q)
    return {'ok': ok, 'why': why, 'watch': bool(CFG.get('uci_watch', True)), 'poll_min': int(CFG.get('uci_poll_min') or 5),
            'timeout_min': int(CFG.get('uci_timeout_min') or 60), 'out_root': uci_out_root(), 'pcs': uci_pcs(), 'repos': repos,
            'runs': [{k: r.get(k) for k in ('id', 'repo', 'name', 'branch', 'pc', 'state', 'wait_why', 'queued', 'sent', 'why', 'result')} for r in runs[:20]],
            'history': uci_history(25), 'feed': uci_d['feed'][-10:], 'error': uci_d['error'], 'roots': uci_roots(),
            'board': bool(globals().get('CBM'))}


def uci_action(b, by='page'):
    a = str(b.get('action') or 'state')
    if a == 'state': return dict(uci_state(), ok=True)
    if a == 'history': return {'ok': True, 'history': uci_history(int(b.get('n') or 30), b.get('repo') or None)}
    if a == 'pcs': return {'ok': True, 'pcs': uci_pcs()}
    if a == 'branches': return dict(uci_branches(str(b.get('pc') or 'hub'), b.get('path')), ok=True)
    if a == 'command':
        r = uci_repo(str(b.get('repo') or ''))
        if not r: raise ValueError('No watched repo called %s.' % b.get('repo'))
        return dict(uci_command(r), ok=True)
    if a == 'add': return {'ok': True, 'repo': uci_add(b)}
    if a == 'set': return {'ok': True, 'repo': uci_set(str(b.get('repo') or ''), {k: v for k, v in b.items() if k not in ('action', 'repo', 'user', 'pin')})}
    if a == 'remove': uci_remove(str(b.get('repo') or '')); return {'ok': True}
    if a == 'start':
        run = uci_queue(str(b.get('repo') or ''), str(b.get('why') or 'by hand from %s' % by), by)
        return {'ok': True, 'run': {k: run.get(k) for k in ('id', 'state', 'wait_why', 'note', 'pc')}}
    if a == 'watch':
        if 'on' in b: CFG['uci_watch'] = bool(b.get('on'))
        if b.get('poll_min') is not None: CFG['uci_poll_min'] = max(1, min(120, int(b.get('poll_min'))))
        if b.get('timeout_min') is not None: CFG['uci_timeout_min'] = max(5, min(60, int(b.get('timeout_min'))))
        uci_save(); return {'ok': True, 'watch': CFG['uci_watch'], 'poll_min': CFG['uci_poll_min'], 'timeout_min': CFG['uci_timeout_min']}
    if a == 'check': uci_poll(force=True); uci_dispatch(); return dict(uci_state(), ok=True)
    raise ValueError('unknown unity_ci action: %s' % a)


def uci_runner(req):
    try:
        a = str(req.get('action') or 'state')
        if a == 'state':
            s = uci_state()
            return {'ok': True, 'text': uci_text(s), 'repos': [{k: r.get(k) for k in ('id', 'path', 'branch', 'pc', 'last', 'watch_error')} for r in s['repos']],
                    'runs': s['runs'], 'pcs': s['pcs']}
        return uci_action(req, str(req.get('by') or 'runner')[:20])
    except Exception as e: return {'ok': False, 'error': str(e)[:300]}


def uci_text(s=None):
    s = s or uci_state()
    lines = ['Unity build & test runner: %s, watching %s (every %d min). %s' % ('ready' if s['ok'] else 'not ready: ' + s['why'], 'on' if s['watch'] else 'off',
                                                                              s['poll_min'], '%d repo(s).' % len(s['repos']))]
    for r in s['repos']:
        l = r.get('last') or {}
        lines.append('- %s [%s] on %s: last %s%s' % (r['path'], r['branch'], r['pc'], l.get('result') or 'never run',
                                                    ' (%s/%s tests passed, %s)' % (l.get('passed'), l.get('total'), l.get('finished')) if l else ''))
    for run in s['runs'][:5]:
        lines.append('  run %s: %s %s' % (run['id'], run['state'], run.get('wait_why') or ''))
    return '\n'.join(lines)


def uci_wl_start(goal, by):
    g = str(goal or '').strip().lower()
    rs = uci_repos()
    hit = [r for r in rs if g and (g == r['id'].lower() or g == r['path'].lower() or g in os.path.basename(r['path']).lower())]
    if not hit and not g and len(rs) == 1: hit = rs
    if len(hit) != 1:
        raise RuntimeError('Say which watched repo to build (%s).' % (', '.join(r['id'] for r in rs) or 'none is watched yet: add one on the Jobs page'))
    run = uci_queue(hit[0]['id'], 'asked by %s' % by, by)
    return {'id': run['id'], 'text': 'Unity build + tests for %s (%s) %s' % (hit[0]['path'], hit[0]['branch'], run.get('note') or 'queued for %s' % run['pc'])}


def uci_wl_status(jid):
    run = uci_runs_all().get(str(jid or ''))
    if run and run['state'] in ('waiting', 'sent'):
        return {'state': 'queued' if run['state'] == 'waiting' else 'running', 'text': run.get('wait_why') or 'with the task runner on %s' % run['pc'], 'files': []}
    rec = next((h for h in uci_history(200) if h.get('id') == jid), None)
    if not rec:
        if run: return {'state': 'failed', 'text': run.get('wait_why') or run['state'], 'files': []}
        raise RuntimeError('No Unity CI run called %s.' % jid)
    t = '%s: %s/%s tests passed%s' % (rec['result'], rec.get('passed'), rec.get('total'), (' - ' + rec['error']) if rec.get('error') else '')
    return {'state': 'done' if rec['ok'] else 'failed', 'text': t, 'files': [x for x in (rec.get('out'),) if x]}


def uci_route_get(h, q): return uci_state()


def uci_route_post(h, b):
    _f_bind(h, b, True)
    if str(b.get('action') or 'state') not in ('state', 'history', 'command', 'pcs') and not is_owner():
        return {'_status': 403, 'error': 'only the owner can change the Unity build & test runner'}
    return uci_action(b, 'page')


workload_add({'id': 'unity-ci', 'name': 'Unity build & test runner', 'kind': 'build',
              'what': 'Builds watched Unity projects and runs their EditMode / PlayMode tests after each new commit, on a free Unity slot.',
              'ok': uci_ok, 'start': uci_wl_start, 'status': uci_wl_status})
ext_route('GET', '/api/x/unityci', uci_route_get)
ext_route('POST', '/api/x/unityci', uci_route_post)
ext_route('GET', '/x/unityci.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_unityci.js')))
ext_page_script('/x/unityci.js')
ext_runner_tool('unity_ci', uci_runner)
RUNNER_READ_ONLY['unity_ci'] = lambda r: str(r.get('action') or 'state') in ('state', 'history', 'command', 'pcs')
ext_background(uci_loop)

# ----------------------------------------------------------------------------- Block G2 add-on: Unity compile loop
# The owner (2026-11-15 22:47): "Local Coder writes C# into an approved Unity project, Unity batchmode compiles, errors go back
# to the model until it builds". The agent "unitycoder" (Unity Coder) works only in projects on the approved list (PC help
# tab), only under Assets\, only .cs / .asmdef / .asmref files. Every file it touches is copied first (D:\LocalAI-Help\
# unity-loop\<task>\), so "Undo this task" puts the project back exactly as it was. Unity runs in batch mode on the hub at
# below-normal priority, at most 8 compiles per task, one Unity at a time. It cannot compile a project that is open in the
# Unity editor (Unity locks it): close the editor first. Local models only (it never climbs to an online model).
# Honest limit: the local models write single scripts and editor scripts well; they do not build whole games.
UNITY_AGENT = 'unitycoder'
UL_DIR = J(PCH_DIR, 'unity-loop')
UL_MAX_COMPILES = 8
UL_EXT = ('.cs', '.asmdef', '.asmref')
UL_LOCK = threading.Lock()
UL_STATE = {'compiling': ''}
CFG.setdefault('unity_loop_projects', [])
os.makedirs(UL_DIR, exist_ok=True)
UL_ERR_RE = re.compile(r'(Assets[/\\][^\r\n(]+?)\((\d+),(\d+)\):\s*(error|warning)\s+(CS\d+):\s*([^\r\n]+)')


def ul_projects(): return [p for p in (CFG.get('unity_loop_projects') or []) if isinstance(p, str)]


def ul_proj_ok(p): return os.path.isdir(J(p, 'Assets')) and os.path.isdir(J(p, 'ProjectSettings'))


def ul_proj(t):
    p = str((t or {}).get('unity_project') or '')
    if not p: raise RuntimeError('this task has no Unity project (start it from the PC help tab)')
    if not any(os.path.normcase(os.path.abspath(p)) == os.path.normcase(os.path.abspath(x)) for x in ul_projects()):
        raise RuntimeError('%s is no longer on the approved Unity projects list' % p)
    if not ul_proj_ok(p): raise RuntimeError('%s is not a Unity project (no Assets / ProjectSettings folder)' % p)
    return os.path.abspath(p)


def ul_path(t, rel, write=False):
    proj = ul_proj(t)
    r = str(rel or '').strip().strip('"').replace('\\', '/').lstrip('/')
    if not r: r = 'Assets'
    full = os.path.abspath(J(proj, *r.split('/')))
    if not inside(full, proj): raise RuntimeError('that path is outside the project')
    if write:
        if not inside(full, J(proj, 'Assets')): raise RuntimeError('only files under Assets/ may be written')
        if not full.lower().endswith(UL_EXT): raise RuntimeError('only %s files may be written' % ', '.join(UL_EXT))
    return proj, full, os.path.relpath(full, proj).replace('\\', '/')


def ul_snap(t, proj, full, rel):
    d = J(UL_DIR, t['id']); man_f = J(d, 'manifest.json')
    man = load_json(man_f, {'project': proj, 'files': {}})
    if rel not in man['files']:
        if os.path.isfile(full):
            dst = J(d, 'before', *rel.split('/')); os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.copy2(full, dst); man['files'][rel] = 'changed'
        else: man['files'][rel] = 'new'
        os.makedirs(d, exist_ok=True); save_json(man_f, man)
    return man


def ucs_list(a, t):
    try:
        proj, full, rel = ul_path(t, a.get('path') or 'Assets')
        if not os.path.isdir(full): return {'error': 'not a folder'}
        out = []
        for n in sorted(os.listdir(full))[:300]:
            if n.endswith('.meta') or n.startswith('.') or n.lower() in ('library', 'temp', 'obj', 'logs'): continue
            q = J(full, n); out.append(n + ('/' if os.path.isdir(q) else ''))
        return {'folder': rel, 'items': out}
    except Exception as e: return {'error': str(e)[:300]}


def ucs_read(a, t):
    try:
        proj, full, rel = ul_path(t, a.get('path'))
        if not os.path.isfile(full): return {'error': 'no such file: %s' % rel}
        with open(full, encoding='utf-8', errors='replace') as f: lines = f.read().splitlines()
        lo = max(1, int(a.get('from') or 1)); hi = min(len(lines), int(a.get('to') or lo + 199))
        body = '\n'.join('%5d  %s' % (i, lines[i - 1]) for i in range(lo, hi + 1))
        return {'file': rel, 'lines': '%d-%d of %d' % (lo, hi, len(lines)), 'text': body[:9000]}
    except Exception as e: return {'error': str(e)[:300]}


def ucs_search(a, t):
    try:
        proj = ul_proj(t); q = str(a.get('text') or '').strip()
        if len(q) < 2: return {'error': 'give at least 2 characters'}
        hits = []
        for b, ds, fs in os.walk(J(proj, 'Assets')):
            ds[:] = [d for d in ds if not d.startswith('.')]
            for fn in fs:
                if not fn.endswith('.cs'): continue
                try:
                    with open(J(b, fn), encoding='utf-8', errors='replace') as f:
                        for i, line in enumerate(f, 1):
                            if q.lower() in line.lower():
                                hits.append('%s:%d: %s' % (os.path.relpath(J(b, fn), proj).replace('\\', '/'), i, line.strip()[:160]))
                                if len(hits) >= 50: return {'matches': hits, 'note': 'first 50 only'}
                except OSError: pass
        return {'matches': hits, 'note': '' if hits else 'nothing found'}
    except Exception as e: return {'error': str(e)[:300]}


def ucs_write(a, t):
    try:
        proj, full, rel = ul_path(t, a.get('path'), write=True)
        text = str(a.get('text') or '')
        if not text.strip(): return {'error': 'give the whole file in "text"'}
        if len(text) > 400000: return {'error': 'too big for one script'}
        ul_snap(t, proj, full, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, 'w', encoding='utf-8', newline='\n') as f: f.write(text)
        alog('unity loop %s: wrote %s (%d chars)' % (t['id'], rel, len(text)))
        return {'ok': True, 'wrote': rel, 'lines': text.count('\n') + 1, 'note': 'compile with ucs_compile to check it'}
    except Exception as e: return {'error': str(e)[:300]}


def ucs_edit(a, t):
    try:
        proj, full, rel = ul_path(t, a.get('path'), write=True)
        if not os.path.isfile(full): return {'error': 'no such file (use ucs_write to make a new one)'}
        old, new = str(a.get('old') or ''), str(a.get('new') or '')
        if not old: return {'error': 'give "old": exact lines copied from ucs_read (without the line numbers)'}
        with open(full, encoding='utf-8', errors='replace', newline='') as f: cur = f.read()
        crlf = '\r\n' in cur; body = cur.replace('\r\n', '\n'); o = old.replace('\r\n', '\n')
        n = body.count(o)
        if n != 1: return {'error': '"old" is in %s %d times; it must be there exactly once (copy it exactly, add lines to make it unique)' % (rel, n)}
        ul_snap(t, proj, full, rel)
        body = body.replace(o, new.replace('\r\n', '\n'), 1)
        with open(full, 'w', encoding='utf-8', newline='') as f: f.write(body.replace('\n', '\r\n') if crlf else body)
        alog('unity loop %s: edited %s' % (t['id'], rel))
        return {'ok': True, 'edited': rel}
    except Exception as e: return {'error': str(e)[:300]}


def ul_compile(proj, tag):
    """Unity batch mode opens the project (which compiles every script) and quits. -> dict with errors"""
    if DEMO: return {'ok': True, 'errors': [], 'warnings': 0, 'seconds': 0, 'note': 'demo: no Unity here'}
    unity = find_unity()
    if not unity: raise RuntimeError('Unity was not found under Program Files\\Unity\\Hub\\Editor')
    lock = J(proj, 'Temp', 'UnityLockfile')
    if os.path.isfile(lock):
        try: os.remove(lock)
        except OSError: raise RuntimeError('the project is open in the Unity editor; close it (save first) and compile again')
    log = J(PLOGS, 'unity-loop-%s.log' % tag)
    log_rotate(log, 10)                              # audit A89: a log over 10 MB becomes .old; only the newest 50 compile logs stay
    for x in sorted(glob.glob(J(PLOGS, 'unity-loop-*.log*')), key=lambda p: os.path.getmtime(p) if os.path.exists(p) else 0)[:-50]:
        try: os.remove(x)
        except OSError: pass
    if not UL_LOCK.acquire(timeout=1200): raise RuntimeError('another Unity compile is still running')
    UL_STATE['compiling'] = proj; t0 = time.time()
    try: code, out = run_logged([unity, '-batchmode', '-nographics', '-quit', '-accept-apiupdate', '-projectPath', proj, '-logFile', log], proj, 1800)
    except subprocess.TimeoutExpired: raise RuntimeError('Unity took more than 30 minutes; stopped')
    finally: UL_STATE['compiling'] = ''; UL_LOCK.release()
    txt = tail(log, 30000, 4000000) if os.path.isfile(log) else ''
    errs, warns, seen = [], 0, set()
    for m in UL_ERR_RE.finditer(txt):
        k = m.group(0)
        if k in seen: continue
        seen.add(k)
        if m.group(4) == 'error': errs.append({'file': m.group(1).replace('\\', '/'), 'line': int(m.group(2)), 'col': int(m.group(3)), 'code': m.group(5), 'message': m.group(6).strip()[:300]})
        else: warns += 1
    other = []
    if not errs and code != 0:
        other = [l.strip() for l in txt.splitlines() if ('error' in l.lower() or 'exception' in l.lower()) and 'warning' not in l.lower()][-6:]
        if 'another unity instance' in txt.lower() or 'multiple unity instances' in txt.lower(): other.insert(0, 'the project is open in another Unity editor')
    return {'ok': not errs and code == 0, 'exit': code, 'errors': errs[:25], 'more_errors': max(0, len(errs) - 25), 'warnings': warns,
            'other': other, 'seconds': round(time.time() - t0), 'log': log}


# audit A73: Unity batch mode runs editor scripts when it opens the project, so before a compile every file this task wrote is
# scanned for calls that start programs, use the network, touch the registry, delete files, quit the process or load native code.
# One hit = no compile. The owner can allow it for one task by putting the words "allow unsafe compile" in the task's goal
# (only the owner can start a Unity Coder task, from the PC help tab).
UL_UNSAFE = [(re.compile(p), why) for p, why in (
    (r'System\s*\.\s*Diagnostics\s*\.\s*Process|\bProcess\s*\.\s*Start\b|\bProcessStartInfo\b|\bnew\s+Process\s*\(', 'starts a program (System.Diagnostics.Process)'),
    (r'\bSystem\s*\.\s*Net\b|\bWebClient\b|\bHttpClient\b|\bUnityWebRequest\b|\bSocket\b|\bTcpClient\b|\bUdpClient\b|\bTcpListener\b', 'uses the network'),
    (r'\bMicrosoft\s*\.\s*Win32\b|\bRegistry(Key)?\b', 'touches the Windows registry'),
    (r'\bFile\s*\.\s*Delete\b|\bDirectory\s*\.\s*Delete\b|\bFileUtil\s*\.\s*DeleteFileOrDirectory\b', 'deletes files or folders'),
    (r'\bEnvironment\s*\.\s*Exit\b', 'quits the process (Environment.Exit)'),
    (r'\bDllImport\b|\bextern\b', 'loads native code (DllImport / extern)'),
    (r'\bType\s*\.\s*GetType\s*\(|\bAssembly\s*\.\s*Load', 'loads types by name (a way round this check)'))]
UL_UNSAFE_OK = 'allow unsafe compile'


def ul_unsafe_scan(t):
    """-> list of 'file: why' lines for the files this task wrote (empty = nothing found)"""
    man = load_json(J(UL_DIR, t['id'], 'manifest.json'), None)
    if not isinstance(man, dict): return []
    proj = man.get('project') or ''; hits = []
    for rel in sorted(man.get('files') or {}):
        full = os.path.abspath(J(proj, *rel.split('/')))
        if not os.path.isfile(full): continue
        try:
            with open(full, encoding='utf-8', errors='replace') as f: txt = f.read()
        except OSError: continue
        for rx, why in UL_UNSAFE:
            m = rx.search(txt)
            if m: hits.append('%s line %d: %s ("%s")' % (rel, txt.count('\n', 0, m.start()) + 1, why, m.group(0)[:40]))
    return hits


def ucs_compile(a, t):
    try:
        proj = ul_proj(t)
        hits = ul_unsafe_scan(t)
        if hits and UL_UNSAFE_OK not in str((task_get(t['id']) or t).get('goal') or '').lower():
            alog('unity loop %s: compile refused (audit A73): %s' % (t['id'], '; '.join(hits)[:400]))
            return {'error': 'compile NOT run: a script this task wrote does something an editor script must not do on its own: %s. '
                             'Remove those calls (or stop and tell the owner; he can allow it for one task by adding "%s" to the goal).' % ('; '.join(hits[:6]), UL_UNSAFE_OK)}
        tt = task_get(t['id']) or t; n = int(tt.get('unity_compiles') or 0)
        if n >= UL_MAX_COMPILES: return {'error': 'this task has used its %d compiles: stop and report what still fails' % UL_MAX_COMPILES}
        task_update(t['id'], unity_compiles=n + 1)
        r = ul_compile(proj, '%s-%d' % (t['id'], n + 1))
        r['compile'] = '%d of %d' % (n + 1, UL_MAX_COMPILES)
        task_update(t['id'], unity_last={'ok': r['ok'], 'errors': len(r['errors']) + r.get('more_errors', 0), 'at': time.strftime('%H:%M:%S')})
        r['note'] = 'It builds: no compile errors.' if r['ok'] else ('Fix the errors (read each file at its line), then compile again.' if r['errors'] else 'Unity failed without C# errors: see "other".')
        r.pop('log', None)
        return r
    except Exception as e: return {'error': str(e)[:300]}


UL_TOOLS = {
    'ucs_list': (ucs_list, 'List a folder of the Unity project (default Assets).', {'path': 'folder relative to the project, e.g. Assets/Scripts'}, False),
    'ucs_read': (ucs_read, 'Read lines of a file in the project (with line numbers).', {'path': 'file, e.g. Assets/Scripts/Player.cs', 'from': 'first line', 'to': 'last line'}, False),
    'ucs_search': (ucs_search, 'Find text in the project\'s C# scripts (file:line: text).', {'text': 'text to look for'}, False),
    'ucs_write': (ucs_write, 'Write a whole C# file under Assets/ (new, or replacing one; the old copy is kept for Undo).', {'path': 'e.g. Assets/Scripts/Spinner.cs', 'text': 'the complete file'}, True),
    'ucs_edit': (ucs_edit, 'Change part of a C# file: replace "old" (exact lines from ucs_read) with "new".', {'path': 'file under Assets/', 'old': 'exact lines to replace', 'new': 'replacement lines'}, True),
    'ucs_compile': (ucs_compile, 'Compile the project in Unity (batch mode, 1-5 minutes). Returns the errors with file and line.', {}, True),
}
for _n, (_f, _d, _a, _ch) in UL_TOOLS.items():
    AGENT_TOOLS[_n] = {'fn': _f, 'desc': _d, 'args': dict(_a), 'changes': _ch}

UL_TEXT = _sn('''name: Unity Coder
good at: C# scripts for an approved Unity project on ⟨THEHUB⟩: writes the code, compiles it in Unity and fixes the errors until it builds
tools: ucs_list, ucs_read, ucs_search, ucs_write, ucs_edit, ucs_compile
max_steps: 24
check: yes
climb: no
climb_to: local

You are the Unity Coder. You write C# for one Unity 6 project and keep going until it compiles.
1. Look first: ucs_search and ucs_read the scripts you will change or call, so names and namespaces match what is really there.
2. New script: ucs_write the whole file under Assets/ (editor scripts under Assets/Editor/). One public class per file, file name = class name.
   Change to an existing script: ucs_edit with "old" copied exactly from ucs_read.
3. ucs_compile. If there are errors, read each one's file around its line, fix it with ucs_edit, and compile again.
   Fix the first errors first: later errors are often caused by earlier ones.
4. Stop when it compiles with no errors, or when you run out of compiles; then say exactly what still fails.
Never delete files, never touch ProjectSettings or Packages, never write outside Assets/. Use only Unity and .NET APIs you are sure exist.
Single scripts and editor tools work well; a whole game does not: if the task is that big, do the first script and say what comes next.
Finish with: the files you wrote or changed, the last compile result, and how to use it in the editor.
''')
DEFAULT_AGENTS[UNITY_AGENT] = UL_TEXT


def ul_seed():
    f = J(AGENT_DIR, UNITY_AGENT + '.md')
    try:
        if not os.path.isfile(f):
            os.makedirs(AGENT_DIR, exist_ok=True)
            with open(f, 'w', encoding='utf-8') as fh: fh.write(UL_TEXT)
    except OSError: pass


ul_seed()


def ul_undo(tid):
    t = task_get(tid)
    if not t or t.get('agent') != UNITY_AGENT: raise RuntimeError('No such Unity task.')
    if t.get('status') == 'running': raise RuntimeError('Stop it first.')
    d = J(UL_DIR, tid); man = load_json(J(d, 'manifest.json'), None)
    if not man or not man.get('files'): raise RuntimeError('This task changed no files.')
    proj = man['project']; done = []
    for rel, kind in man['files'].items():
        full = os.path.abspath(J(proj, *rel.split('/')))
        if not inside(full, J(proj, 'Assets')): continue
        if kind == 'changed':
            src = J(d, 'before', *rel.split('/'))
            if os.path.isfile(src): shutil.copy2(src, full); done.append('restored ' + rel)
        elif os.path.isfile(full):
            dst = J(d, 'removed', *rel.split('/')); os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.move(full, dst); done.append('took out ' + rel)
            meta = full + '.meta'
            if os.path.isfile(meta): shutil.move(meta, dst + '.meta')
    task_update(tid, unity_undone=time.strftime('%Y-%m-%d %H:%M'))
    alog('unity loop %s: undone (%s)' % (tid, '; '.join(done)))
    return {'message': 'Undone: %s.' % ('; '.join(done) or 'nothing to put back'), 'done': done}


def unity_loop_state():
    tasks = []
    for t in reversed(tasks_load()):
        if t.get('agent') != UNITY_AGENT: continue
        man = load_json(J(UL_DIR, t['id'], 'manifest.json'), {'files': {}})
        tasks.append({'id': t['id'], 'goal': t.get('goal', '')[:500], 'project': t.get('unity_project', ''), 'status': t.get('status'), 'created': t.get('created'),
                      'compiles': int(t.get('unity_compiles') or 0), 'last': t.get('unity_last'), 'files': man.get('files') or {}, 'undone': t.get('unity_undone', ''),
                      'result': str(t.get('result') or '')[:2500], 'steps_n': len(t.get('steps') or []), 'check': t.get('check')})
        if len(tasks) >= 10: break
    projs = []
    for p in ul_projects():
        projs.append({'path': p, 'name': os.path.basename(p.rstrip('\\/')), 'ok': ul_proj_ok(p), 'open': os.path.isfile(J(p, 'Temp', 'UnityLockfile'))})
    return {'projects': projs, 'unity': (find_unity() or '') if not DEMO else 'demo', 'compiling': UL_STATE['compiling'], 'tasks': tasks, 'max': UL_MAX_COMPILES}


def ul_post(h, b):
    if not is_owner(): raise PermissionError(_sn('Only ⟨OWNER⟩\'s workspace can use the Unity compile loop.'))
    a = b.get('action')
    if a == 'add':
        p = os.path.abspath(str(b.get('path') or '').strip().strip('"'))
        if not ul_proj_ok(p): raise RuntimeError('%s is not a Unity project folder (it needs Assets and ProjectSettings inside).' % p)
        if any(os.path.normcase(p) == os.path.normcase(x) for x in ul_projects()): raise RuntimeError('Already on the list.')
        CFG.setdefault('unity_loop_projects', []).append(p); save_json(CFG_FILE, CFG)
        return {'message': 'Approved for the Unity compile loop: %s' % p}
    if a == 'remove':
        p = str(b.get('path') or '')
        CFG['unity_loop_projects'] = [x for x in ul_projects() if x != p]; save_json(CFG_FILE, CFG)
        return {'message': 'Removed from the list (its files are untouched).'}
    if a == 'start':
        p = str(b.get('path') or ''); goal = str(b.get('goal') or '').strip()
        if p not in ul_projects(): raise RuntimeError('Pick an approved project.')
        if len(goal) < 8: raise RuntimeError('Say what the script should do.')
        ul_seed()
        t = task_add(UNITY_AGENT, goal, by='you', status='approved'); task_update(t['id'], unity_project=p)
        return {'message': 'Task %s started: it writes the code, compiles and fixes until it builds (at most %d compiles).' % (t['id'], UL_MAX_COMPILES), 'id': t['id']}
    if a == 'undo': return ul_undo(b.get('id'))
    if a == 'stop':
        t = task_get(b.get('id'))
        if not t or t.get('agent') != UNITY_AGENT: raise RuntimeError('No such Unity task.')
        AGENT['stop'].add(t['id']); return {'message': 'Stopping after the current step.'}
    raise RuntimeError('Unknown action.')


def _r_ul_post(h, b):
    _f_bind(h, b, True)
    return ul_post(h, b)


ext_route('POST', '/api/g/unityloop', _r_ul_post)
ext_busy_check(lambda: ['Unity is compiling a project for the Unity Coder'] if UL_STATE['compiling'] else [])


def _ul_runner(req):
    """task file {"tool": "unity_loop", "action": "compile", "path": "<approved project>"} - Claude checks the compile step on its own"""
    if req.get('action') == 'compile':
        p = str(req.get('path') or '')
        if p not in ul_projects(): return {'error': 'not an approved project'}
        return ul_compile(p, 'runner-%s' % time.strftime('%H%M%S'))
    return unity_loop_state()


ext_runner_tool('unity_loop', _ul_runner)

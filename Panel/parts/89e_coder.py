# ----------------------------------------------------------------------------- Block F9: local coding agent (BUILD-TASKS-F.md)
# "Local Coder" (agent id devcoder; the older "coder" agent hands work to Claude Code and stays as it is).
# It works in ONE project's linked code folder (set on the Projects page) and nowhere else:
#   code_list / code_read / code_search  look around
#   code_propose(path, old, new)         a change: written into the task as a diff, applied only when you press Allow on it
#                                        (the file is copied to <file>.lb-bak first)
#   code_run(cmd)                        only a command on the project's allow-list (e.g. "pio run", "dotnet build"), 60 s, output cut to 4000 characters
# The checker reads its result (check: yes). Honest limits: a local 30B model with a 16k context handles one file / one bug at a
# time well; it is not for whole-project rewrites.
CODER_ID = 'devcoder'
CODER_TEXT = '''name: Local Coder
good at: one focused code change in a project's linked folder (a bug, a small feature, one file at a time), on the local model
tools: code_list, code_read, code_search, code_propose, code_run
max_steps: 14
check: yes
climb: no

You are the Local Coder. You change code in one project folder, carefully, one small step at a time.
1. Find the right file: code_search for a word from the task, or code_list. Read only the part you need with code_read (line ranges).
2. Make the change with code_propose: "old" must be copied EXACTLY from the file (a few whole lines, unique in the file), "new" is the replacement.
   Keep each change small. Several small proposals beat one big one. Never invent code you have not read.
3. If the project allows a build command, run it with code_run after proposing, and say what it printed. (Proposals are not applied
   until the owner presses Allow, so a build before that tests the old code: say so.)
4. Finish with: what you changed and why, which proposals to allow, and how to test it.
If the job is bigger than one or two files, say so and propose the first step only.
'''
CODER_OUT = 4000


def coder_proj(t):
    slug = (t or {}).get('project') or ''
    if not slug and (t or {}).get('agent'):        # audit A89b (Nov 26): the agent file's "project:" line is the default
        try: slug = (agent_load(t['agent']) or {}).get('project') or ''
        except Exception: slug = ''
    m = load_json(J(proj_path(slug), 'project.json'), None) if slug else None
    if not isinstance(m, dict): raise RuntimeError('This task is not tied to a project (start it from the Projects page).')
    link = m.get('link') or ''
    if not link or not os.path.isdir(link): raise RuntimeError('The project has no code folder linked (Projects page > Code folder).')
    return slug, m, os.path.abspath(link)


def _coder_path(t, path):
    slug, m, link = coder_proj(t)
    p = str(path or '').strip().strip('"').replace('/', os.sep)
    fp = os.path.abspath(p if os.path.isabs(p) else J(link, p))
    if not inside(fp, link): raise RuntimeError('That path is outside the project\'s code folder.')
    return fp, link


def code_list(a, t):
    fp, link = _coder_path(t, a.get('path') or '.')
    if not os.path.isdir(fp): return {'error': 'not a folder'}
    out = []
    for n in sorted(os.listdir(fp))[:300]:
        if n.lower() in LIB_SKIP_DIRS or n.startswith('.'): continue
        q = J(fp, n); out.append(n + ('/' if os.path.isdir(q) else '  (%d lines)' % _lines(q)))
    return {'folder': os.path.relpath(fp, link), 'items': out}


def _lines(fp):
    try:
        if os.path.getsize(fp) > 4 * 2**20: return -1
        with open(fp, 'rb') as f: return f.read().count(b'\n') + 1
    except OSError: return -1


def code_read(a, t):
    fp, link = _coder_path(t, a.get('path'))
    if not os.path.isfile(fp): return {'error': 'no such file'}
    with open(fp, encoding='utf-8', errors='replace') as f: lines = f.read().splitlines()
    try: lo = max(1, int(a.get('from') or 1))
    except (TypeError, ValueError): lo = 1
    try: hi = min(len(lines), int(a.get('to') or (lo + 199)))
    except (TypeError, ValueError): hi = min(len(lines), lo + 199)
    body = '\n'.join('%5d  %s' % (i, lines[i - 1]) for i in range(lo, hi + 1))
    if len(body) > 9000: body = body[:9000] + '\n...(cut: ask for fewer lines)'
    return {'file': os.path.relpath(fp, link), 'lines': '%d-%d of %d' % (lo, hi, len(lines)), 'text': body}


def code_search(a, t):
    slug, m, link = coder_proj(t)
    q = str(a.get('text') or '').strip()
    if len(q) < 2: return {'error': 'give at least 2 characters to look for'}
    hits = []
    for b, ds, fs in os.walk(link):
        ds[:] = [d for d in ds if d.lower() not in LIB_SKIP_DIRS and not d.startswith('.')]
        for fn in fs:
            if not fn.lower().endswith(LIB_EXT): continue
            fp = J(b, fn)
            try:
                if os.path.getsize(fp) > 2 * 2**20: continue
                with open(fp, encoding='utf-8', errors='replace') as f:
                    for i, line in enumerate(f, 1):
                        if q.lower() in line.lower():
                            hits.append('%s:%d: %s' % (os.path.relpath(fp, link), i, line.strip()[:160]))
                            if len(hits) >= 60: return {'matches': hits, 'note': 'first 60 only'}
            except OSError: pass
    return {'matches': hits} if hits else {'matches': [], 'note': 'nothing found'}


def _diff(old, new, path):
    import difflib
    return '\n'.join(difflib.unified_diff(old.splitlines(), new.splitlines(), 'a/' + path, 'b/' + path, lineterm='', n=2))


def code_propose(a, t):
    fp, link = _coder_path(t, a.get('path'))
    old, new = str(a.get('old') or ''), str(a.get('new') or '')
    rel = os.path.relpath(fp, link)
    if os.path.isfile(fp):
        with open(fp, encoding='utf-8', errors='replace', newline='') as f: cur = f.read()
        if not old: return {'error': 'give "old": the exact lines to replace (copied from code_read, without the line numbers)'}
        n = cur.count(old)
        if n == 0:
            cur2 = cur.replace('\r\n', '\n')
            if cur2.count(old.replace('\r\n', '\n')) != 1: return {'error': '"old" is not in %s exactly as written; read the file again and copy the lines exactly' % rel}
        elif n > 1: return {'error': '"old" appears %d times in %s; include more lines so it is unique' % (n, rel)}
    elif old: return {'error': 'that file does not exist; to make a new file leave "old" empty'}
    with AGENT_LOCK:
        tt = task_get(t['id']) or t
        props = list(tt.get('proposals') or [])
        props.append({'n': len(props) + 1, 'path': rel, 'old': old, 'new': new, 'diff': _diff(old, new, rel.replace('\\', '/')), 'state': 'waiting', 'at': now()})
        task_update(t['id'], proposals=props)
    return {'ok': True, 'proposal': len(props), 'note': 'saved as proposal %d; it is applied only when the owner presses Allow on it' % len(props)}


def code_apply(tid, n, skip=False):
    t = task_get(tid)
    if not t: raise RuntimeError('No such task.')
    props = list(t.get('proposals') or [])
    p = next((x for x in props if x['n'] == int(n)), None)
    if not p: raise RuntimeError('No such change.')
    if p['state'] != 'waiting': raise RuntimeError('That change is already %s.' % p['state'])
    if skip:
        p['state'] = 'skipped'; task_update(tid, proposals=props); return {'message': 'Skipped.'}
    fp, link = _coder_path(t, p['path'])
    if os.path.isfile(fp):
        with open(fp, encoding='utf-8', errors='replace', newline='') as f: cur = f.read()
        crlf = '\r\n' in cur
        old = p['old'].replace('\r\n', '\n'); new = p['new'].replace('\r\n', '\n'); body = cur.replace('\r\n', '\n')
        if body.count(old) != 1: raise RuntimeError('The file changed since this was proposed: the old lines are no longer there exactly once. Skip it and ask again.')
        body = body.replace(old, new, 1)
        if crlf: body = body.replace('\n', '\r\n')
        shutil.copy2(fp, fp + '.lb-bak')
    else:
        os.makedirs(os.path.dirname(fp), exist_ok=True); body = p['new']
    with open(fp, 'w', encoding='utf-8', newline='') as f: f.write(body)
    p['state'] = 'applied'; p['applied_at'] = now(); task_update(tid, proposals=props)
    plog('local coder: applied change %s to %s (task %s)' % (n, fp, tid))
    return {'message': 'Applied to %s (the old copy is %s.lb-bak).' % (p['path'], os.path.basename(fp))}


CODE_BAD = re.compile(r'[&|<>;`$^%\r\n]')
def code_cmd_allowed(cmd, entry):
    """audit A85: an allow-list entry matches the WHOLE command exactly ("pio run" allows "pio run" only, not
    "pio run -t upload" or "-t erase"). An entry ending in " *" (space star) keeps the old prefix behaviour for that entry:
    "pio run *" allows "pio run" and "pio run <anything>"."""
    e = ' '.join(str(entry or '').split())
    if not e: return False
    if e.endswith(' *'):
        pre = e[:-2].strip()
        return bool(pre) and (cmd == pre or cmd.startswith(pre + ' '))
    return cmd == e


def code_run(a, t):
    slug, m, link = coder_proj(t)
    cmd = ' '.join(str(a.get('cmd') or '').split())
    allow = m.get('allow_cmds') or []
    if not allow: return {'error': 'this project allows no commands (Projects page > Commands the coding agent may run)'}
    if CODE_BAD.search(cmd): return {'error': 'no shell symbols (& | < > ; ` $ ^ %) in a command'}
    if not any(code_cmd_allowed(cmd, x) for x in allow): return {'error': 'not on the allow-list: %s' % ', '.join(allow)}
    try: timeout = max(5, min(600, int(a.get('timeout') or 60)))
    except (TypeError, ValueError): timeout = 60
    if DEMO: return {'code': 0, 'output': 'demo: would run "%s" in %s' % (cmd, link)}
    import shlex
    args = shlex.split(cmd, posix=not WIN)
    exe = shutil.which(args[0]) or args[0]
    try:
        r = subprocess.run([exe] + args[1:], cwd=link, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout, creationflags=NOWIN)
        out = (r.stdout or b'').decode('utf-8', 'replace') + (r.stderr or b'').decode('utf-8', 'replace')
        code = r.returncode
    except subprocess.TimeoutExpired as e:
        out = ((e.stdout or b'').decode('utf-8', 'replace') if isinstance(e.stdout, bytes) else '') + '\n(stopped after %d s)' % timeout; code = None
    except OSError as e: return {'error': 'could not start %s: %s' % (args[0], e)}
    if len(out) > CODER_OUT: out = out[:1500] + '\n...(cut)...\n' + out[-(CODER_OUT - 1500):]
    return {'code': code, 'output': out}


AGENT_TOOLS['code_list'] = {'fn': code_list, 'desc': 'List one folder of the project\'s code folder.', 'args': _P(path='folder, relative to the code folder ("." = top)')}
AGENT_TOOLS['code_read'] = {'fn': code_read, 'desc': 'Read lines of one file (with line numbers).', 'args': _P(path='file, relative to the code folder', **{'from': 'first line (default 1)', 'to': 'last line (default from+199)'})}
AGENT_TOOLS['code_search'] = {'fn': code_search, 'desc': 'Find text in the code folder\'s files (file:line: text).', 'args': _P(text='text to look for')}
AGENT_TOOLS['code_propose'] = {'fn': code_propose, 'desc': 'Propose one change to one file: replace "old" (exact lines from the file) with "new". Applied only when the owner presses Allow.',
                               'args': _P(path='file', old='exact lines to replace (empty = new file)', new='the replacement lines'), 'changes': True}
AGENT_TOOLS['code_run'] = {'fn': code_run, 'desc': 'Run one command from the project\'s allow-list in the code folder (60 s, output cut to 4000 characters).',
                           'args': _P(cmd='the command, e.g. pio run', timeout='seconds, optional'), 'changes': True}


def coder_seed():
    f = J(AGENT_DIR, CODER_ID + '.md')
    if not os.path.isfile(f):
        with open(f, 'w', encoding='utf-8') as fh: fh.write(CODER_TEXT)
DEFAULT_AGENTS[CODER_ID] = CODER_TEXT                 # agents_seed() writes it with the others if it is missing


def coder_start(slug, goal):
    m = proj_mine(slug)
    if not m: raise RuntimeError('No such project.')
    if not m.get('link'): raise RuntimeError('Link the project\'s code folder first (Code folder, below).')
    if not str(goal or '').strip(): raise RuntimeError('Say what to change.')
    coder_seed()
    t = task_add(CODER_ID, str(goal).strip(), status='proposed', by='project %s' % slug)
    task_update(t['id'], project=slug)
    return {'message': 'Task %s made. Press Allow on the Agents page (or here) to let it start; its changes wait for your Allow one by one.' % t['id'], 'id': t['id']}


def coder_tasks(slug):
    return [{k: t.get(k) for k in ('id', 'goal', 'status', 'result', 'proposals', 'check', 'answered_by', 'finished')}
            for t in reversed(tasks_load()) if t.get('agent') == CODER_ID and t.get('project') == slug][:20]


def _r_coder_get(h, q):
    _f_bind(h, q, False)
    slug = (q.get('id') or [''])[0]
    if not proj_mine(slug): return {'_status': 404, 'error': 'No such project.'}
    return {'tasks': coder_tasks(slug)}


def _r_coder_post(h, b):
    _f_bind(h, b, True)
    if not is_owner(): raise PermissionError('Only the owner\'s workspace can run the coding agent.')
    a = b.get('action')
    if a == 'start': return coder_start(b.get('project'), b.get('goal'))
    t = task_get(b.get('task'))
    if not t or t.get('agent') != CODER_ID or not proj_mine(t.get('project')): raise RuntimeError('No such coding task.')
    if a == 'apply': return code_apply(t['id'], b.get('n'))
    if a == 'skip': return code_apply(t['id'], b.get('n'), skip=True)
    raise RuntimeError('Unknown action.')

ext_route('GET', '/api/f/coder', _r_coder_get)
ext_route('POST', '/api/f/coder', _r_coder_post)

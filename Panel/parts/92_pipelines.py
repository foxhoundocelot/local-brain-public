# ----------------------------------------------------------------------------- user pipelines (Dec 4, modular-core, phase 4)
# Your own multi-step workflows without writing panel code. A pipeline is a folder: <Root>\Pipelines\<id>\pipeline.json (plus any
# scripts it runs). Starter pipelines come with Local-Brain in Panel\pipelines\<id>\ (run as they are, or copy one to edit it).
#   {"id": "doc-digest", "name": "...", "about": "...",
#    "inputs": {"folder": {"type": "folder", "label": "..."}, "topic": {"type": "text", "default": "", "label": "..."}},
#    "steps": [{"id": "read", "kind": "read_files", "path": "{{inputs.folder}}"},
#              {"id": "sum",  "kind": "llm", "prompt": "Summarise:\n{{read.out}}"},
#              {"id": "ok",   "kind": "approve", "text": "Save it?"},
#              {"id": "save", "kind": "save_md", "name": "digest", "text": "{{sum.out}}"}]}
# {{inputs.x}} is an input, {{step.out}} an earlier step's text, {{date}} today, {{run}} the run folder. Steps run in order, one run
# at a time per pipeline; "approve" waits for your click (Pipelines page). Step kinds: the ones below, plus any an add-on or plugin
# registers (api.pipeline_step). Each run keeps its own folder: <Root>\Pipelines\<id>\runs\<date-time>\ (run.json + what it wrote).
# Unlike Glia (one job split over the cluster's PCs, studio only) this runs on this PC, step by step; its "glia" step hands a job
# to the farm where there is one.
#   GET  /api/e/pipelines                 pipelines (yours + starters, each with its problems), recent runs, step kinds
#   POST /api/e/pipelines {action: run (id, inputs) | approve (run, yes) | stop (run) | copy (id) | save (pipeline) | delete (id)}
PIPE_DIR = J(ROOT, 'Pipelines')
PIPE_STARTERS = J(HERE, 'pipelines')
PIPE_RUNS = {}
PIPE_LOCK = threading.Lock()
PIPE_TPL = re.compile(r'\{\{\s*([a-z][a-z0-9_]*)(?:\.([a-z][a-z0-9_]*))?\s*\}\}')
PIPE_MAX_STEPS, PIPE_OUT_KEEP = 30, 20000
PIPE_PRIVATE = re.compile(r'(^|[\\/])(keys|old[\\/]settings)([\\/]|$)|panel-config\.json|remote\.json|nodes\.json|users\.json', re.I)


def _pl_id(v): return re.sub(r'[^a-z0-9_-]', '', str(v or '').lower())[:40]


def _pl_path(p, must_exist=True):
    """a folder or file a step may read: on this PC, never Keys or a settings file"""
    p = os.path.realpath(os.path.expanduser(str(p or '').strip().strip('"')))
    if not p or PIPE_PRIVATE.search(p): raise ValueError('that place is private: %s' % p)
    if must_exist and not os.path.exists(p): raise ValueError('not found: %s' % p)
    return p


# ----- built-in step kinds (ext_pipeline_step, by '' = Local-Brain: no plugin can take these names)
def _pl_llm(st, ctx):
    msgs = ([{'role': 'system', 'content': st['system']}] if st.get('system') else []) + [{'role': 'user', 'content': st['prompt']}]
    return {'out': str(chat_once(msgs, max_tokens=int(st.get('max_tokens') or 1500)) or '').strip()}


def _pl_files(st, exts=None):
    p = _pl_path(st['path']); ex = tuple(x.lower() for x in (st.get('ext') or exts or []))
    fs = [p] if os.path.isfile(p) else sorted(J(p, f) for f in os.listdir(p) if os.path.isfile(J(p, f)))
    fs = [f for f in fs if not ex or f.lower().endswith(ex)]
    return [f for f in fs if not PIPE_PRIVATE.search(f)][:int(st.get('max_files') or 50)]


def _pl_read(st, ctx):
    out, left = [], int(st.get('max_chars') or 40000)
    fs = _pl_files(st, ('.md', '.txt', '.yaml', '.yml', '.json', '.csv', '.log', '.py'))
    for f in fs:
        if left <= 0: break
        try: t = open(f, encoding='utf-8', errors='replace').read()[:left]
        except OSError as e: t = '(could not read: %s)' % e
        out.append('## %s\n%s' % (os.path.basename(f), t)); left -= len(t)
    if not fs: raise ValueError('no files to read in %s' % st['path'])
    return {'out': '\n\n'.join(out), 'files': fs}


def _pl_list(st, ctx):
    fs = _pl_files(st)
    return {'out': '\n'.join(fs), 'files': fs}


def _pl_vision(st, ctx):
    fs = _pl_files(st, ('.png', '.jpg', '.jpeg', '.webp'))[:int(st.get('max') or 6)]
    if not fs: raise ValueError('no pictures in %s' % st['path'])
    q = st.get('question') or 'Describe this picture in 3 to 5 plain sentences, and anything that looks wrong.'
    out = []
    for f in fs:
        if ctx['stop']: break
        a = '(demo) a picture named %s' % os.path.basename(f) if DEMO else str((vision_ask(f, q, 400) or {}).get('answer') or '').strip()
        out.append('## %s\n%s' % (os.path.basename(f), a or '(no answer)'))
    return {'out': '\n\n'.join(out), 'files': fs}


def _pl_script(st, ctx):
    f = os.path.realpath(J(ctx['pipe_dir'], str(st['file'])))
    if not inside(f, ctx['pipe_dir']) or not f.endswith('.py') or not os.path.isfile(f): raise ValueError('the script must be a .py file inside the pipeline folder')
    args = [str(a) for a in (st.get('args') or [])]
    r = subprocess.run([sys.executable, f] + args, cwd=ctx['run_dir'], capture_output=True, text=True, timeout=int(st.get('timeout_s') or 600),
                       env=dict(os.environ, PIPE_RUN_DIR=ctx['run_dir']), **({'creationflags': 0x08000000} if WIN else {}))
    if r.returncode: raise RuntimeError('the script stopped with code %d: %s' % (r.returncode, (r.stderr or r.stdout or '')[-600:]))
    return {'out': (r.stdout or '').strip()}


def _pl_save(st, ctx):
    name = re.sub(r'[^A-Za-z0-9._ -]', '_', str(st.get('name') or st['id'])).strip()[:80] or 'output'
    if not name.lower().endswith('.md'): name += '.md'
    where = st.get('folder') or 'run'
    d = {'run': ctx['run_dir'], 'notes': J(ROOT, 'Library', 'Project-Notes'), 'handoff': J(ROOT, 'Handoff')}.get(where)
    if not d: raise ValueError('folder is run, notes or handoff')
    os.makedirs(d, exist_ok=True); p = J(d, name)
    if where != 'run' and os.path.exists(p): p = J(d, name[:-3] + '-' + time.strftime('%Y%m%d-%H%M%S') + '.md')
    with open(p, 'w', encoding='utf-8', newline='') as fh: fh.write(str(st['text']))
    return {'out': p, 'files': [p]}


def _pl_handoff(st, ctx): return _pl_save(dict(st, folder='handoff'), ctx)


def _pl_room(st, ctx):
    R = room_get(st['room'])
    room_add(R, 'room', '[pipeline %s] %s' % (ctx['pipeline'], st['text']), doc='pipeline')
    return {'out': 'posted in the room %s' % R['id']}


def _pl_glia(st, ctx):
    if 'glia_submit' not in globals() or not style_at_least('studio'): raise ValueError('the glia step needs the Jobs farm (studio style)')
    r = glia_submit({'kind': st['recipe'], 'params': st.get('params') or {}}, by='pipeline')
    return {'out': json.dumps(r, default=str)[:2000]}


def _pl_approve(st, ctx): return {'out': 'approved'}            # the runner does the waiting (status "waiting")


for _pl_k, _pl_f, _pl_s in (
        ('llm', _pl_llm, {'about': 'Ask the local chat AI (nothing leaves this PC).', 'need': ['prompt'], 'opt': ['system', 'max_tokens']}),
        ('read_files', _pl_read, {'about': 'Read text files from a folder (or one file) into the next steps.', 'need': ['path'], 'opt': ['ext', 'max_chars', 'max_files']}),
        ('list_files', _pl_list, {'about': 'List the files in a folder.', 'need': ['path'], 'opt': ['ext', 'max_files']}),
        ('vision', _pl_vision, {'about': 'Describe the pictures in a folder with the local vision checker.', 'need': ['path'], 'opt': ['question', 'max']}),
        ('script', _pl_script, {'about': 'Run a Python script from the pipeline folder (in the run folder).', 'need': ['file'], 'opt': ['args', 'timeout_s']}),
        ('save_md', _pl_save, {'about': 'Save text as a .md file: in the run folder, Library\\Project-Notes (notes) or Handoff.', 'need': ['text'], 'opt': ['name', 'folder']}),
        ('save_handoff', _pl_handoff, {'about': 'Save text as a hand-off in the Handoff folder.', 'need': ['text'], 'opt': ['name']}),
        ('room_post', _pl_room, {'about': 'Post text into a Board Room.', 'need': ['room', 'text'], 'opt': []}),
        ('glia', _pl_glia, {'about': 'Hand a job to the Jobs farm (studio).', 'need': ['recipe'], 'opt': ['params']}),
        ('approve', _pl_approve, {'about': 'Wait until you click Approve on the Pipelines page.', 'need': [], 'opt': ['text']})):
    ext_pipeline_step(_pl_k, _pl_f, _pl_s, by='')


# ----- reading, checking
def _pl_load(d, source):
    j = load_json(J(d, 'pipeline.json'), None)
    if not isinstance(j, dict): return None
    j = dict(j); j['id'] = _pl_id(j.get('id') or os.path.basename(d)); j['source'] = source; j['dir'] = d
    j['problems'] = pipe_check(j)
    return j


def pipe_all():
    out = {}
    for base, source in ((PIPE_STARTERS, 'starter'), (PIPE_DIR, 'mine')):           # yours win over a starter with the same id
        for n in sorted(os.listdir(base)) if os.path.isdir(base) else []:
            if n.startswith(('_', '.')) or not os.path.isdir(J(base, n)): continue
            p = _pl_load(J(base, n), source)
            if p: out[p['id']] = p
    return out


def pipe_check(p):
    """plain-sentence problems with a pipeline, [] = fine to run"""
    bad = []
    if not str(p.get('name') or '').strip(): bad.append('it has no name')
    steps = p.get('steps')
    if not isinstance(steps, list) or not steps: return bad + ['it has no steps']
    if len(steps) > PIPE_MAX_STEPS: bad.append('more than %d steps' % PIPE_MAX_STEPS)
    ins = p.get('inputs') if isinstance(p.get('inputs'), dict) else {}
    seen = []
    for i, st in enumerate(steps):
        if not isinstance(st, dict): bad.append('step %d is not an object' % (i + 1)); continue
        sid = str(st.get('id') or '')
        if not re.match(r'^[a-z][a-z0-9_]{0,30}$', sid): bad.append('step %d needs an id (a-z, 0-9, _)' % (i + 1))
        elif sid in seen or sid in ('inputs', 'date', 'run'): bad.append('step id %s is used twice (or is a reserved word)' % sid)
        k = EXT['steps'].get(st.get('kind'))
        if not k: bad.append('step %s: unknown kind %r' % (sid or i + 1, st.get('kind'))); seen.append(sid); continue
        for f in k['spec'].get('need') or []:
            if st.get(f) in (None, ''): bad.append('step %s (%s) needs %s' % (sid, st['kind'], f))
        for v in [x for x in st.values() if isinstance(x, str)] + [x for x in (st.get('args') or []) if isinstance(x, str)]:
            for m in PIPE_TPL.finditer(v):
                a, b = m.group(1), m.group(2)
                if a == 'inputs' and b not in ins: bad.append('step %s uses {{inputs.%s}}, which is not an input' % (sid, b))
                elif a not in ('inputs', 'date', 'run') and a not in seen: bad.append('step %s uses {{%s.%s}} before that step runs' % (sid, a, b or 'out'))
        seen.append(sid)
    return bad


def _pl_fill(v, ctx):
    if isinstance(v, list): return [_pl_fill(x, ctx) for x in v]
    if isinstance(v, dict): return {k: _pl_fill(x, ctx) for k, x in v.items()}
    if not isinstance(v, str): return v
    def one(m):
        a, b = m.group(1), m.group(2)
        if a == 'inputs': return str(ctx['inputs'].get(b, ''))
        if a == 'date': return time.strftime('%Y-%m-%d')
        if a == 'run': return ctx['run_dir']
        s = ctx['outs'].get(a) or {}
        return str(s.get(b or 'out', '') if b != 'files' else '\n'.join(s.get('files') or []))
    return PIPE_TPL.sub(one, v)


# ----- running
def _pl_save_run(r):
    try: save_json(J(r['dir'], 'run.json'), {k: v for k, v in r.items() if not k.startswith('_')})
    except OSError: pass


def pipe_run(pid, inputs=None):
    P = pipe_all().get(_pl_id(pid))
    if not P: raise ValueError('no pipeline %s' % pid)
    if P['problems']: raise ValueError('fix it first: ' + '; '.join(P['problems'][:5]))
    with PIPE_LOCK:
        if any(r['pipeline'] == P['id'] and r['status'] in ('running', 'waiting') for r in PIPE_RUNS.values()):
            raise ValueError('%s is already running' % P['name'])
        ins = {}
        for k, spec in (P.get('inputs') or {}).items():
            v = (inputs or {}).get(k, (spec or {}).get('default', ''))
            if (spec or {}).get('required') and v in (None, ''): raise ValueError('%s is needed' % ((spec or {}).get('label') or k))
            ins[k] = str(v)[:4000] if not isinstance(v, (int, float)) else v
        rid = '%s-%s' % (P['id'], time.strftime('%Y%m%d-%H%M%S'))
        d = J(PIPE_DIR, P['id'], 'runs', time.strftime('%Y%m%d-%H%M%S'))
        n = 1
        while os.path.exists(d): n += 1; d = J(PIPE_DIR, P['id'], 'runs', time.strftime('%Y%m%d-%H%M%S') + '-%d' % n)
        os.makedirs(d)
        r = {'id': rid, 'pipeline': P['id'], 'name': P['name'], 'status': 'running', 'step': '', 'dir': d, 'inputs': ins,
             'started': time.strftime('%Y-%m-%d %H:%M:%S'), 'ended': '', 'error': '',
             'steps': [{'id': s['id'], 'kind': s['kind'], 'status': 'waiting', 'out': '', 'files': [], 'error': '', 'secs': 0} for s in P['steps']],
             '_ev': threading.Event(), '_yes': None, '_stop': False}
        PIPE_RUNS[rid] = r
    threading.Thread(target=_pl_worker, args=(r, P), daemon=True, name='pipeline ' + rid).start()
    return r


def _pl_worker(r, P):
    ctx = {'inputs': r['inputs'], 'outs': {}, 'run_dir': r['dir'], 'pipe_dir': P['dir'], 'pipeline': P['name'], 'stop': False}
    try:
        for st, row in zip(P['steps'], r['steps']):
            if r['_stop']: row['status'] = 'skipped'; continue
            r['step'] = st['id']; row['status'] = 'running'; t0 = time.time(); _pl_save_run(r)
            if st['kind'] == 'approve':
                row['status'] = 'waiting'; row['out'] = _pl_fill(st.get('text') or 'Go on?', ctx); r['status'] = 'waiting'; _pl_save_run(r)
                while not r['_ev'].wait(1):
                    if r['_stop']: break
                r['_ev'].clear(); r['status'] = 'running'
                if r['_stop'] or not r['_yes']:
                    row['status'] = 'stopped'; r['_stop'] = True; r['error'] = 'not approved'; continue
            try:
                k = EXT['steps'][st['kind']]
                res = k['fn'](_pl_fill(st, ctx), ctx) or {}
                ctx['outs'][st['id']] = {'out': str(res.get('out', '')), 'files': list(res.get('files') or [])}
                row.update(status='done', out=str(res.get('out', ''))[:PIPE_OUT_KEEP], files=list(res.get('files') or [])[:50])
            except Exception as e:
                row.update(status='failed', error=str(e)[:600]); r['error'] = '%s: %s' % (st['id'], str(e)[:300]); r['_stop'] = True
            row['secs'] = round(time.time() - t0, 1)
        r['status'] = 'failed' if r['error'] and r['error'] != 'not approved' else 'stopped' if r['_stop'] else 'done'
    except Exception as e:
        r['status'], r['error'] = 'failed', str(e)[:300]
    r['ended'] = time.strftime('%Y-%m-%d %H:%M:%S'); r['step'] = ''; _pl_save_run(r)
    plog('pipeline %s: %s%s' % (r['id'], r['status'], (' (' + r['error'] + ')') if r['error'] else ''))


def pipe_runs_view(n=20):
    with PIPE_LOCK: rs = sorted(PIPE_RUNS.values(), key=lambda x: x['started'], reverse=True)[:n]
    return [{k: v for k, v in x.items() if not k.startswith('_')} for x in rs]


def pipe_state():
    ps = pipe_all()
    return {'pipelines': [dict({k: p.get(k) for k in ('id', 'name', 'about', 'inputs', 'source', 'problems', 'dir')}, **{'steps': [{'id': s.get('id'), 'kind': s.get('kind')} for s in p.get('steps') or [] if isinstance(s, dict)]})
                          for p in sorted(ps.values(), key=lambda x: (x['source'] != 'mine', str(x.get('name'))))],
            'runs': pipe_runs_view(), 'folder': PIPE_DIR,
            'kinds': [{'kind': k, 'about': v['spec'].get('about', ''), 'need': v['spec'].get('need') or [], 'by': v['by'] or 'Local-Brain'} for k, v in sorted(EXT['steps'].items())]}


def pipe_post(b):
    a = (b or {}).get('action')
    if a == 'run':
        r = pipe_run(b.get('id'), b.get('inputs') or {}); return {'message': 'Started %s.' % r['name'], 'run': r['id']}
    if a in ('approve', 'stop'):
        r = PIPE_RUNS.get(str(b.get('run') or ''))
        if not r: raise ValueError('no such run')
        if a == 'stop': r['_stop'] = True
        else: r['_yes'] = bool(b.get('yes', True))
        r['_ev'].set(); return {'message': 'Stopping.' if a == 'stop' else ('Approved.' if r['_yes'] else 'Not approved: the run stops.')}
    if a == 'copy':
        P = pipe_all().get(_pl_id(b.get('id')))
        if not P or P['source'] != 'starter': raise ValueError('no starter pipeline %s' % b.get('id'))
        dst = J(PIPE_DIR, P['id'])
        if os.path.exists(J(dst, 'pipeline.json')): raise ValueError('you already have %s in %s' % (P['id'], dst))
        shutil.copytree(P['dir'], dst, dirs_exist_ok=True); return {'message': 'Copied to %s: edit pipeline.json there.' % dst}
    if a == 'save':
        p = b.get('pipeline') if isinstance(b.get('pipeline'), dict) else None
        if not p: raise ValueError('send the pipeline as JSON')
        pid = _pl_id(p.get('id') or p.get('name'))
        if not pid: raise ValueError('it needs an id')
        p = dict(p, id=pid); bad = pipe_check(p)
        os.makedirs(J(PIPE_DIR, pid), exist_ok=True)
        save_json(J(PIPE_DIR, pid, 'pipeline.json'), {k: v for k, v in p.items() if k not in ('source', 'dir', 'problems')})
        return {'message': 'Saved.' if not bad else 'Saved, but fix these before it runs: ' + '; '.join(bad[:5]), 'problems': bad}
    if a == 'delete':
        pid = _pl_id(b.get('id')); d = J(PIPE_DIR, pid)
        if not pid or not os.path.isfile(J(d, 'pipeline.json')): raise ValueError('only your own pipelines can be deleted')
        old = J(ROOT, 'Old', 'pipelines', '%s-%s' % (pid, time.strftime('%Y%m%d-%H%M%S'))); os.makedirs(os.path.dirname(old), exist_ok=True)
        shutil.move(d, old); return {'message': 'Moved to %s.' % old}
    raise ValueError('unknown action')


def _pl_get(h, q): return pipe_state()
def _pl_post(h, b):
    if not e_owner_only(h): raise PermissionError('Pipelines run from this PC (or signed in as the owner).')
    return pipe_post(b)
ext_route('GET', '/api/e/pipelines', _pl_get)
ext_route('POST', '/api/e/pipelines', _pl_post)
ext_busy_check(lambda: ['pipeline %s' % r['name'] for r in list(PIPE_RUNS.values()) if r['status'] == 'running'])
ext_page_script('/ui/pipelines.js?v=' + LB_VERSION)

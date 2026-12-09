# ----------------------------------------------------------------------------- voxel plans (Dec 4 2026, test)
# A plan writer for the voxel parts-and-plans kit (SPEC-voxel-parts-and-plans-v1.md, Handoff). The owner: "wire the plan
# into Local-Brain as a test, but we will likely just use Opus to make the plan... Antigravity we may fall back to too".
# Three writers:
#   local       : Minerva (the hub's chat AI) through chat_once - free
#   opus        : Claude Opus through claude_once - your API credits, Hybrid mode + the Claude key (counted on Usage)
#   antigravity : Antigravity writes the plan itself with the local-brain MCP tools voxel_plan_context / voxel_check_plan /
#                 voxel_build_plan (this part only answers those calls)
# Loop: context (finder + builders + parts) -> writer -> plan check (plain sentences back, up to 4 rounds) -> build on the
# build PC with the kit (vox_plan.py) -> sheet next to Citizen_male-a -> a QA FAIL goes back to the writer as one more round.
# The plans code lives on the Z440 share (CFG voxplan_dir); checks run here with plain Python (the kit is never loaded
# on the hub). Builds run through node_run on a build PC from CFG voxplan_nodes: 'msi' (default, CFG voxplan_build_on;
# its own venv D:\VoxPlans\venv and a mirror of the Z440 kit at Cluster\voxpipe-plans\kit) or 'z440' (the kit itself).
# Set plans always build on the Z440: they copy finished assets out of the 37 GB HD Voxel Assets library that only it has. Every request: Workspace\voxplan\<id>\ (prompts, replies, plans,
# errors, result.json, sheet.png). Runner tool: {"tool": "voxplan", "action": "make" | "context" | "check" | "build" | "state"}.
import subprocess, shutil, re, threading
# Dec 8: the QA / cut-off / JSON checks moved to Panel\pipeline_qa.py so other pipelines share them; the vp_* names stay.
# Panel is on the import path inside Local-Brain; a test that loads this part on its own finds the file next to Panel.
try: import pipeline_qa as PQ
except ImportError:
    import importlib.util as _pq_ilu, sys as _pq_sys
    for _pq_p in (J(HERE, 'pipeline_qa.py'), J(HERE, '..', '..', '..', 'pipeline_qa.py')):
        if os.path.isfile(_pq_p):
            _pq_s = _pq_ilu.spec_from_file_location('pipeline_qa', _pq_p); PQ = _pq_ilu.module_from_spec(_pq_s)
            _pq_s.loader.exec_module(PQ); _pq_sys.modules['pipeline_qa'] = PQ; break
VP_WRITERS = ('local', 'opus', 'antigravity')
VP_WORK = J(ROOT, 'Workspace', 'voxplan')
VP_STATE = {'busy': '', 'since': 0, 'last': None}
VP_LOCK = threading.Lock()
# Dec 4 (modular-core): this cluster's share and build PCs moved to site.json (cluster.voxplan_share / cluster.voxplan_nodes,
# written by Tools\repo_split_site.py on the maker's hub), so the add-on can ship. Each node: {'node': computer name, 'root': the
# voxpipe-plans folder as that PC sees it, 'python', 'kit' ('' = the kit's own default), 'assets'}.
VP_SHARE = site('cluster.voxplan_share', '') or ''
VP_NODES = site('cluster.voxplan_nodes', {}) or {}
for _k, _v in (('voxplan_dir', (VP_SHARE + '\\plans') if VP_SHARE else J(ROOT, 'Workspace', 'voxplan', 'plans')),   # the plans folder as the hub sees it
               ('voxplan_nodes', VP_NODES),
               ('voxplan_build_on', site('cluster.voxplan_build_on', '') or next(iter(VP_NODES), '')),
               ('voxplan_python', r'C:\Program Files\Python311\python.exe'),
               ('voxplan_opus_model', 'claude-opus-5-5'),
               ('voxplan_rounds', 4)):
    CFG.setdefault(_k, _v)


def vp_log(text):
    try:
        with open(J(ROOT, 'Logs', 'voxplan.log'), 'a', encoding='utf-8') as f: f.write('%s %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), text))
    except OSError: pass


def vp_run(args, timeout=120):
    """a plans-folder script with plain Python on the hub -> (exit code, stdout)"""
    args = [J(CFG['voxplan_dir'], args[0])] + list(args[1:])          # full path: no UNC working folder needed
    r = subprocess.run([CFG['voxplan_python']] + args, capture_output=True, timeout=timeout,
                       encoding='utf-8', errors='replace', creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                       env=dict(os.environ, PYTHONIOENCODING='utf-8'))
    out = r.stdout or ''
    if r.stderr and (r.returncode not in (0, 1, 2) or not out.strip()): out += '\n' + r.stderr     # a crash shows its error
    return r.returncode, out


def vp_context(request, parts=True):
    code, out = vp_run([J('k2', 'plan_context.py'), '--request', request] + ([] if parts else ['--no-parts']), 180)
    if code != 0: raise RuntimeError('plan_context.py failed: ' + out[-400:])
    return json.loads(out)


def vp_id(request):
    return time.strftime('%Y%m%d-%H%M%S') + '-' + (re.sub(r'[^a-z0-9]+', '-', request.lower()).strip('-')[:32] or 'plan')


def vp_check(plan, folder=None):
    """the plan checker's sentences ([] = the plan is fine). Nothing is built."""
    d = folder or J(VP_WORK, '_checks'); os.makedirs(d, exist_ok=True)
    p = J(d, 'check_%d.json' % int(time.time() * 1000))
    save_json(p, plan)
    code, out = vp_run(['vox_plan.py', p, '--check-only', '--out', d, '--pack', 'checks'], 120)   # its errors.txt goes here, not the kit's out
    if code == 0: return []
    lines = [l.strip() for l in out.splitlines() if l.startswith('  ')]
    return lines or [out.strip()[-400:] or 'the checker stopped (exit %d)' % code]


def vp_node(plan, on=None):
    """(profile name, profile) for one plan: set plans -> z440, else `on` or CFG voxplan_build_on"""
    nodes = CFG.get('voxplan_nodes') or VP_NODES
    name = 'z440' if plan.get('plan') == 'set' else (on or CFG.get('voxplan_build_on') or 'msi')
    if name not in nodes: raise RuntimeError('no build PC "%s" (have: %s)' % (name, ', '.join(nodes)))
    return name, nodes[name]


def vp_build(plan, rid, on=None):
    """build one checked plan on a build PC into out\\VoxPlans_HD and sheet it -> {'qa', 'status', 'sheet', 'text', 'on'}"""
    share = os.path.dirname(CFG['voxplan_dir'].rstrip('\\/'))                 # ...\voxpipe-plans as the hub sees it
    req_dir = J(share, 'requests', rid); os.makedirs(req_dir, exist_ok=True)
    save_json(J(req_dir, 'plan.json'), plan)
    on, nd = vp_node(plan, on)
    z = nd['root']; name = plan.get('name', 'plan')
    dens = '--people' if (plan.get('base') or {}).get('part', '').startswith('person.') else ''
    script = '\n'.join([
        "$py = '%s'; Set-Location '%s\\plans'" % (nd['python'], z),
        "$env:VOXASSETS = '%s'; $env:VOXPLANS_OUT = '%s\\out'" % (nd['assets'], z) + ("; $env:VOXKIT = '%s'" % nd['kit'] if nd.get('kit') else ''),
        "& $py vox_plan.py '%s\\requests\\%s\\plan.json' --pack VoxPlans_HD 2>&1 | %% { \"$_\" }" % (z, rid),
        "\"EXIT $LASTEXITCODE\"",
        "$v = '%s\\out\\VoxPlans_HD\\vox\\%s.vox'" % (z, name),
        "if (Test-Path $v) { New-Item -ItemType Directory -Force -Path '%s\\requests\\%s' | Out-Null; & $py plansheet.py '%s\\requests\\%s\\sheet.png' $v %s 2>&1 | Out-Null; \"SHEET $LASTEXITCODE\" }" % (z, rid, z, rid, dens),
    ])
    res = node_run(nd['node'], script, 600, 620) or {}
    text = str(res.get('out') or '') + ('\n' + str(res.get('err')) if res.get('err') else '')
    m = re.search(r'EXIT (\d+)', text)
    code = int(m.group(1)) if m else -1
    sheet = J(req_dir, 'sheet.png')
    local = ''
    if os.path.isfile(sheet):
        local = J(VP_WORK, rid, 'sheet.png'); os.makedirs(os.path.dirname(local), exist_ok=True)
        try: shutil.copyfile(sheet, local)
        except OSError: local = sheet
    status = {0: 'PASS', 1: 'FAIL', 2: 'NOT BUILT'}.get(code, 'ERROR')
    qa = vp_qa_lines(text)
    return {'status': status, 'qa': qa, 'sheet': local, 'text': text[-2500:], 'on': on, 'vox': '%s\\out\\VoxPlans_HD\\vox\\%s.vox' % (z, name)}


def vp_qa_lines(text):
    """the QA lines of a build: the head ("QA name (kind): FAIL ...") and its findings, which qa.format_report prints as
    "  [FAIL] ..." / "  [WARN] ..." (the brackets were missed before Dec 4, so a QA fail went back to the writer blank)"""
    return PQ.qa_lines(text)


def vp_qa_problem(built):
    """one plain sentence for the writer from a failed build: the QA findings that failed, else the end of the build text"""
    return PQ.feedback(PQ.failed(built.get('qa')), built.get('text') or '', "The plan was built but failed the kit's QA: ")


def vp_note_problem(plan):
    """the note is required (the writer says what is not as asked, or "all as asked"); before Dec 4 nothing enforced it"""
    return PQ.note_problem(plan, 'note', 'plan')


def vp_extract(text):
    """the plan in a writer's answer (they wrap JSON in words or code fences) -> (plan, None) or (None, why).
    Dec 4 (bake-off): the first balanced {...} is no longer taken blindly. An answer cut off mid-plan (Minerva's working-out
    used up its tokens) used to hand back the plan's inner "base" object, and the writer was told "plan: None is not a plan
    type". Now: the first object with a "plan" field wins; a cut-off answer is said to be cut off."""
    return PQ.extract(text, 'plan')


def vp_ask(writer, messages):
    if writer == 'local': return chat_once(messages, timeout=900, max_tokens=6000)
    if writer == 'opus': return claude_once(messages, model=CFG.get('voxplan_opus_model') or 'claude-opus-5-5', max_tokens=4000, timeout=300)
    raise RuntimeError('Antigravity writes its plans itself through the local-brain MCP tools voxel_plan_context, voxel_check_plan and voxel_build_plan.')


def vp_make(request, writer='opus', build=True, parts=True, on=None, page=False):
    """the whole loop for one request -> result dict (also saved as Workspace\\voxplan\\<id>\\result.json)"""
    if writer not in VP_WRITERS: raise RuntimeError('writer is one of %s' % ', '.join(VP_WRITERS))
    if writer == 'opus' and not claude_ready(): raise RuntimeError('Opus needs Hybrid mode and a Claude key on the Chat page.')
    request = str(request or '').strip()
    if len(request) < 4: raise RuntimeError('Say what to make.')
    other = VP_STATE['busy'] or (None if page else (globals().get('VP_PAGE') or {}).get('running'))     # early, before the prompt work
    if other: raise RuntimeError('A voxel plan is already being made: %s' % other)
    rid = vp_id(request); d = J(VP_WORK, rid); os.makedirs(d, exist_ok=True)
    ctx = vp_context(request, parts)
    msgs = [{'role': 'system', 'content': ctx['system']}, {'role': 'user', 'content': ctx['user']}]
    rec = {'id': rid, 'request': request, 'writer': writer, 'prompt_v': ctx.get('prompt_v'), 'rounds': [], 'check': False, 'built': None}
    rounds = PQ.rounds(CFG, 'voxplan_rounds', 4); plan = None; t_all = time.time()
    with VP_LOCK:                                    # Dec 5 (Fable F5e): one plan at a time; check and claim in one step
        other = VP_STATE['busy'] or (None if page else (globals().get('VP_PAGE') or {}).get('running'))
        if other: raise RuntimeError('A voxel plan is already being made: %s' % other)
        VP_STATE.update(busy='%s (%s)' % (request[:60], writer), since=time.time())
    try:
        for rnd in range(1, rounds + 1):
            t0 = time.time()
            reply = vp_ask(writer, msgs)
            save_json(J(d, 'round%d_prompt.json' % rnd), msgs)
            with open(J(d, 'round%d_reply.txt' % rnd), 'w', encoding='utf-8') as f: f.write(reply)
            plan, perr = vp_extract(reply)
            problems = [perr] if plan is None else vp_check(plan, d)
            if plan is not None and not problems and vp_note_problem(plan): problems = [vp_note_problem(plan)]
            if plan is not None: save_json(J(d, 'round%d_plan.json' % rnd), plan)
            built = None
            if not problems and build:
                built = vp_build(plan, rid, on)
                if built['status'] == 'FAIL':
                    problems = [vp_qa_problem(built)]
                elif built['status'] not in ('PASS',):
                    problems = ['The plan could not be built: ' + built['text'][-600:]]
            rec['rounds'].append({'round': rnd, 'seconds': round(time.time() - t0, 1), 'problems': problems,
                                  'built': (built or {}).get('status')})
            vp_log('%s round %d (%s): %s' % (rid, rnd, writer, 'OK' if not problems else problems[0][:160]))
            if not problems:
                rec.update(check=True, built=built, plan=plan, note=plan.get('note'))
                save_json(J(d, 'final_plan.json'), plan)
                break
            msgs += [{'role': 'assistant', 'content': reply},
                     {'role': 'user', 'content': 'The plan checker found these problems:\n' + '\n'.join('- ' + p for p in problems) +
                      '\nReply with the corrected plan as JSON only.'}]
        if not rec['check'] and plan is not None: rec['plan'] = plan
    finally:
        with VP_LOCK: VP_STATE.update(busy='', last={'id': rid, 'request': request, 'writer': writer, 'ok': rec['check']})
    rec['seconds'] = round(time.time() - t_all, 1)
    save_json(J(d, 'result.json'), rec)
    return rec


def vp_state():
    items = []
    if os.path.isdir(VP_WORK):
        for n in sorted(os.listdir(VP_WORK), reverse=True)[:20]:
            r = load_json(J(VP_WORK, n, 'result.json'), None)
            if r: items.append({k: r.get(k) for k in ('id', 'request', 'writer', 'check', 'seconds', 'note')} | {'built': (r.get('built') or {}).get('status'),
                                'sheet': (r.get('built') or {}).get('sheet'), 'rounds': len(r.get('rounds') or [])})
    return {'busy': VP_STATE['busy'], 'since': VP_STATE['since'], 'last': VP_STATE['last'], 'recent': items,
            'opus_ready': bool(claude_ready()), 'dir': CFG['voxplan_dir'], 'build_on': CFG.get('voxplan_build_on')}


def _vp_runner(req):
    """task file {"tool": "voxplan", "action": ...}:
       make    : {"request": "...", "writer": "opus" | "local", "build": true, "parts": true, "on": "msi" | "z440"} - the whole loop
       context : {"request": "..."} - what a writer is given (for Antigravity)
       check   : {"plan": {...}} - the checker's sentences
       build   : {"plan": {...}, "on": ...} - check, then build on a build PC and sheet (set plans: always the Z440)
       state   : the recent requests"""
    a = req.get('action') or 'state'
    try:
        if a == 'make': return vp_make(req.get('request'), req.get('writer') or 'opus', req.get('build', True) is not False, req.get('parts', True) is not False, req.get('on'))
        if a == 'context': return vp_context(str(req.get('request') or ''), req.get('parts', True) is not False)
        if a == 'check':
            p = vp_check(req.get('plan') or {})
            return {'ok': not p, 'problems': p}
        if a == 'build':
            plan = req.get('plan') or {}
            p = vp_check(plan)
            if p: return {'ok': False, 'problems': p}
            rid = vp_id(str(plan.get('name') or 'plan'))
            with VP_LOCK: VP_STATE.update(busy='build %s' % plan.get('name'), since=time.time())
            try: b = vp_build(plan, rid, req.get('on'))
            finally:
                with VP_LOCK: VP_STATE.update(busy='')
            save_json(J(VP_WORK, rid, 'result.json'), {'id': rid, 'request': plan.get('name'), 'writer': req.get('writer') or 'antigravity',
                                                         'check': True, 'built': b, 'plan': plan, 'note': plan.get('note')})
            return dict(b, ok=b['status'] == 'PASS', id=rid)
        if a == 'state': return vp_state()
        return {'error': 'unknown action %s' % a}
    except Exception as e:
        vp_log('error in %s: %s' % (a, e))
        return {'error': str(e)}


ext_runner_tool('voxplan', _vp_runner)
ext_busy_check(lambda: ['A voxel plan is being written / built: %s' % VP_STATE['busy']] if VP_STATE['busy'] else [])

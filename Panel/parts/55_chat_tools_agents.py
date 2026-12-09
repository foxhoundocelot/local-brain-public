# ----------------------------------------------------------------------------- v34: the chat AI knows the cluster (design: Panel\AWARENESS-BRIEF.md)
# 1. cluster_context(): a short "you are here" block (which PC and card answers, the mode, the hub's cards, every
#    Neuron, the asset queue) put at the top of every chat-page message. Snapshot only, rebuilt every 5 seconds.
# 2. CHAT_TOOLS: read-only tools Minerva can call from Local-Brain's own chat page (cluster, one node, queue,
#    services, storage, a log, today's usage, this chat's earlier messages). Nothing here changes anything.
#    Step 3 (actions with Allow/Deny) will add entries with 'ask': True.
_IP_RE = re.compile(r'\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b')
def no_ips(text): return _IP_RE.sub('<address>', str(text or ''))
def amps(w):
    try: return round(float(w) / 120, 2) if w is not None else None      # amps at the 120 V wall, next to every watt figure
    except (TypeError, ValueError): return None
def _ri(x): return int(round(x)) if isinstance(x, (int, float)) else '?'
def _cards_text(cards):
    return '+'.join(role_label(ROLE_OF_TOKEN.get(c, c)) for c in cards) if cards else 'no card (system RAM)'
def gpu_doing(name):
    """what one of the hub's cards is doing right now, in a few words (E2: by role)"""
    on = LIVE.get('llm_on') or []
    chat_here = svc_running('llama') and any(card_is(name, ROLE_OF_TOKEN.get(c, c)) for c in on)
    if card_is(name, 'pictures'):
        if COMFY_PROG.get('max'): return 'drawing (ComfyUI, step %s of %s)' % (COMFY_PROG.get('value'), COMFY_PROG.get('max'))
        if chat_here: return 'chat AI'
        return 'pictures and 3D (ComfyUI, idle)' if svc_running('comfy') else 'idle'
    if card_is(name, 'chat'): return 'chat AI' if chat_here else 'idle'
    if card_is(name, 'small'): return 'display and vision checker' if svc_running('vision') else 'display'
    return 'in use' if name else ''
MODE_TEXT = {'offline': 'Offline: nothing leaves the house. No web search, no hosted models.',
             'free': 'Free online: web search and free hosted models allowed, nothing paid.',
             'hybrid': 'Hybrid: free hosted models plus the paid ones (Claude, Gemini Pro) when needed.'}
_CC = {'at': 0.0, 'key': None, 'text': ''}
def cluster_context(who='local', hosted=False, model=None, provider_name=None):
    """the block for the system message. who: 'local', a Neuron id, or a provider id. hosted: send the short form only."""
    key = (who, bool(hosted), model, provider_name)
    if _CC['key'] == key and time.time() - _CC['at'] < 5: return _CC['text']
    try: text = _cluster_context(who, hosted, model, provider_name)
    except Exception as e:
        plog('cluster context failed: %r' % e); return ''
    _CC.update(at=time.time(), key=key, text=text)
    return text
def _cluster_context(who, hosted, model, provider_name):
    cs = cluster_summary(); mode = CFG.get('mode', 'offline')
    hub = (socket.gethostname() or 'Local-Brain').upper()
    nodes = cs.get('nodes') or []; on = [n for n in nodes if n.get('online')]
    q = cs.get('queue') or {}
    if hosted:
        line1 = (_sn('You are %s%s, answering through Local-Brain, ⟨OWNER⟩\'s home AI control panel. The cluster below is his, not yours: '
                 'you cannot see or change it.') % (provider_name or 'a hosted model', (' (' + model + ')') if model else ''))
        qtxt = 'paused' if queue_paused() else ('working on %s' % q['now']['name']) if q.get('now') else 'idle'
        return '\n'.join([line1, 'Mode: ' + MODE_TEXT.get(mode, mode),
                          'Cluster: the hub PC plus %d Neuron PC(s), %d online; asset queue %s, %d job(s) waiting.' % (len(nodes), len(on), qtxt, q.get('left', 0))])
    if who == 'local':
        cards = list(LIVE.get('llm_on') or [])
        line1 = (_sn('You are the chat AI inside Local-Brain, ⟨OWNER⟩\'s home AI control panel. You are running on the hub PC, ⟨THEHUB⟩ (%s), '
                 'model %s, on %s.') % (hub, model or CFG.get('llm_model') or 'the default model', _cards_text(cards)))
    else:
        line1 = (_sn('You are a chat AI on %s, one of the Neuron PCs in ⟨OWNER⟩\'s home AI cluster, answering through Local-Brain (the hub is ⟨THEHUB⟩, %s). '
                 'Model: %s.') % (node_label(who), hub, model or 'its default model'))
    lines = [line1, 'Mode: ' + MODE_TEXT.get(mode, mode)]
    parts = []                                   # sections in order; dropped from the end when the block is too long
    hl = []
    for g in (cs.get('hub') or {}).get('gpus') or []:
        w = g.get('watts')
        hl.append('  %s: %s, %s C, %s%% busy, %s W (%s A)' % (g.get('name'), gpu_doing(g.get('name') or ''), _ri(g.get('temp')), _ri(g.get('util')),
                                                               _ri(w), amps(w) if w is not None else '?'))
    if hl: parts.append('Hub cards (this PC):\n' + '\n'.join(hl))
    nl = []; tps_by = {x['name']: x.get('tps') for x in node_list()}
    for n in nodes:
        nm = n.get('name') if n.get('online') else (n.get('pc') or n.get('name'))
        if not n.get('online'):
            nl.append('  %s: offline (last seen %s)' % (nm, n.get('last_seen') or '?')); continue
        roles = ', '.join(sorted({str(r.get('role')) for r in (n.get('roles') or []) if r.get('role')})) or 'no roles'
        bits = [roles]
        if n.get('busy'): bits.append('%d job(s) running' % n['busy'])
        if n.get('drawing'): bits.append('drawing %s' % n['drawing'].get('name'))
        if tps_by.get(n.get('pc')): bits.append('%s tok/s' % tps_by[n.get('pc')])
        for g in (n.get('gpus') or [])[:1]:
            w = g.get('watts')
            bits.append('%s %s C, %s%% busy%s' % (g.get('name'), _ri(g.get('temp')), _ri(g.get('util')), (', %s W (%s A)' % (_ri(w), amps(w))) if w is not None else ''))
        nl.append('  %s: online, %s' % (nm, ', '.join(bits)))
    if nl: parts.append('Neuron PCs (%d of %d online):\n' % (len(on), len(nodes)) + '\n'.join(nl))
    else: parts.append('Neuron PCs: none linked.')
    if queue_paused(): qt = 'Asset queue: paused.'
    elif q.get('now'): qt = 'Asset queue: working on %s (%s step, %s min so far), %d job(s) not finished.' % (q['now']['name'], q['now']['step'], q['now']['mins'], q.get('left', 0))
    else: qt = 'Asset queue: idle, %d job(s) not finished.' % q.get('left', 0)
    parts.append(qt)
    if NIGHT.get('busy'): parts.append('Night shift: ' + str(NIGHT['busy'])[:120])
    st = cs.get('storage') or {}
    if st.get('problems'): parts.append(_sn('Storage warnings (Cortex, ⟨THESTORE⟩): ') + '; '.join(st['problems'][:3]))
    tail_line = ('This block is a snapshot taken at %s. Answer questions about the cluster from it. If something is not in it, '
                 'say you can\'t see that; do not guess.' % time.strftime('%H:%M:%S'))
    if CFG.get('chat_tools', True) and who == 'local':
        tail_line += ' You also have read-only tools to look things up (cluster, a node, the queue, services, storage, logs, usage, this chat).'
    while parts:
        text = no_ips('\n'.join(lines + parts + [tail_line]))
        if len(text) <= 1400: return text
        parts.pop()
    return no_ips('\n'.join(lines + [tail_line]))[:1400]

# ----- the tools (read-only). Each returns a small dict; the loop cuts any result to about 2,000 characters.
def _t_cluster(a, ctx):
    cs = cluster_summary()
    return {'at': cs.get('at'), 'mode': CFG.get('mode'), 'hub': cs.get('hub'), 'queue': {'now': (cs.get('queue') or {}).get('now'),
            'left': (cs.get('queue') or {}).get('left'), 'paused': queue_paused()},
            'nodes': [{'name': n.get('name') if n.get('online') else n.get('pc'), 'online': n.get('online'), 'busy': n.get('busy'),
                       'roles': [r.get('role') for r in n.get('roles') or []], 'drawing': n.get('drawing'),
                       'gpus': [{'name': g.get('name'), 'temp': g.get('temp'), 'util': g.get('util'), 'watts': g.get('watts'), 'amps': amps(g.get('watts'))}
                                for g in n.get('gpus') or []]} for n in cs.get('nodes') or []]}
def _t_node(a, ctx):
    name = str(a.get('name') or '').strip()
    if not name: return {'error': 'give the node\'s name, e.g. "MSI GE76" or "5060"'}
    hits = []
    for n in node_list():
        lbl = node_label(n['id']) if n['online'] else n['name']
        if name.lower() in (lbl + ' ' + n['name'] + ' ' + (n.get('profile_title') or '')).lower(): hits.append((lbl, n))
    if not hits: return {'error': 'no Neuron matches "%s"' % name, 'known': [node_label(n['id']) if n['online'] else n['name'] for n in node_list()]}
    lbl, n = hits[0]; hw = n.get('hw') or {}
    return {'name': lbl, 'pc': n['name'], 'online': n['online'], 'last_seen': n.get('last_seen'), 'neuron_version': n.get('neuron'), 'os': n.get('os'),
            'busy': n.get('busy'), 'speed_tok_s': n.get('tps'), 'speed_now': n.get('tps_now'), 'first_word_s': n.get('ttft'),
            'ping_ms': (n.get('ping') or {}).get('avg') if n.get('ping') else None, 'cpu_pct': hw.get('cpu'), 'ram_gb': [hw.get('ram_used'), hw.get('ram_total')],
            'gpus': [dict(g, amps=amps(g.get('watts'))) for g in hw.get('gpus') or []],
            'disks': hw.get('disks'), 'roles': [{'role': r.get('role'), 'engine': r.get('engine'), 'state': r.get('state'), 'busy': r.get('busy'),
                                                 'models': (r.get('models') or [])[:8], 'ctx': r.get('ctx')} for r in n.get('roles') or []],
            'problem': n.get('problem') or '', 'other_matches': [h[0] for h in hits[1:]]}
def _t_queue(a, ctx):
    try: lim = max(1, min(30, int(a.get('limit') or 10)))
    except (TypeError, ValueError): lim = 10
    jobs = queue_jobs(); left = [j for j in jobs if j['stage'] != 'done' and not j['failed']]
    done = [j for j in jobs if j['stage'] == 'done'][-5:]
    nq = None if DEMO else queue_now()
    return {'paused': queue_paused(), 'now': {'name': nq['name'], 'step': nq['step'], 'minutes': round((time.time() - nq['since']) / 60)} if nq else None,
            'waiting': [{'name': j['name'], 'set': j['set'], 'stage': j['stage'], 'where': j.get('where', ''), 'pct': j.get('pct')} for j in left[:lim]],
            'waiting_total': len(left), 'failed': [j['name'] for j in jobs if j['failed']][-10:],
            'last_finished': [{'name': j['name'], 'set': j['set'], 'approved': j.get('approved')} for j in done]}
def _t_services(a, ctx):
    return {'services': [{'name': s['name'], 'title': s['title'], 'state': 'starting' if s.get('starting') else 'running' if s.get('up') else 'stopped',
                          'note': _s(s.get('note'), 120)} for s in svc_state()], 'chat_ai_cards': LIVE.get('llm_on'), 'tesla_target': GPU.get('target')}
def _t_storage(a, ctx):
    c = cortex_now()
    if not c: return {'error': _sn('no Cortex node (⟨THESTORE⟩) is linked right now, so there is no storage data')}
    keep = {k: c.get(k) for k in ('problems', 'volumes', 'drives', 'cards', 'at', 'summary') if c.get(k) is not None}
    return keep or {k: v for k, v in c.items() if k not in ('history',)}
LOG_FILES = {'panel': lambda: J(PLOGS, 'panel.log'), 'queue': lambda: J(QUEUE, 'Queue-Log.txt'), 'runner': lambda: J(PLOGS, 'runner.log')}
def _t_log(a, ctx):
    which = str(a.get('which') or 'panel').lower()
    if which not in LOG_FILES: return {'error': 'which must be one of: ' + ', '.join(LOG_FILES)}
    try: n = max(1, min(40, int(a.get('lines') or 20)))
    except (TypeError, ValueError): n = 20
    lines = [l[:200] for l in tail(LOG_FILES[which](), n + 10).splitlines() if l.strip()][-n:]
    return {'log': which, 'lines': lines or ['(empty)']}
def _t_usage(a, ctx):
    t = tokens_report(); s = (t.get('savings') or {}).get('today') or {}; h = (t.get('house') or {}).get('today') or {}
    u = usage_summary()
    return {'day': time.strftime('%Y-%m-%d'), 'local_tokens_out': (t.get('today') or {}).get('out'), 'local_tok_s': (t.get('today') or {}).get('tps'),
            'house_tokens_out': h.get('out'), 'pictures_on_neurons': s.get('node_pics'), 'picture_jobs': s.get('jobs'), 'gpu_hours': s.get('gpu_hours'),
            'electricity_usd': s.get('power_usd'), 'net_saved_usd': s.get('net'),
            'hosted_today': {k: v.get('today') for k, v in u.items() if k != 'local' and v.get('today')}}
def _t_chat(a, ctx):
    q = str(a.get('query') or '').strip()
    if not q: return {'error': 'give a few words to look for'}
    hits = bm25_top(msgs_index(ctx.get('full') or []), q, k=4, budget=3000)
    return {'matches': [{'message': ch['n'], 'text': ch['text']} for sc, ch in hits]} if hits else {'matches': [], 'note': 'nothing in this chat matches those words'}
CHAT_TOOLS = {
    'cluster_status': {'fn': _t_cluster, 'desc': 'Every PC in the cluster right now: the hub\'s cards, each Neuron PC (online, busy, cards, temperatures), the asset queue.', 'params': {}},
    'node_detail': {'fn': _t_node, 'desc': 'Full detail on one Neuron PC by name: cards, memory, disks, models it has, speed, problems.',
                    'params': {'name': {'type': 'string', 'description': _sn('the PC\'s name, e.g. "MSI GE76", "5060", "Surface", "⟨STORE⟩"')}}, 'required': ['name']},
    'queue_status': {'fn': _t_queue, 'desc': 'The asset queue: paused or not, the job and step being worked on, jobs waiting, failed jobs, the last finished ones.',
                     'params': {'limit': {'type': 'integer', 'description': 'how many waiting jobs to list (default 10)'}}},
    'services_status': {'fn': _t_services, 'desc': 'Which programs on the hub are running: ComfyUI, the chat AI, the queue, the vision checker and the rest.', 'params': {}},
    'storage_status': {'fn': _t_storage, 'desc': _sn('Drives and volumes on ⟨THESTORE⟩ storage server (from Cortex): space used, drive health warnings.'), 'params': {}},
    'recent_log': {'fn': _t_log, 'desc': 'The last lines of a log: panel (Local-Brain), queue (asset queue), or runner (build tools). Use it to find why something failed.',
                   'params': {'which': {'type': 'string', 'enum': ['panel', 'queue', 'runner']}, 'lines': {'type': 'integer', 'description': 'how many lines, at most 40'}},
                   'required': ['which']},
    'usage_today': {'fn': _t_usage, 'desc': 'Today\'s numbers: tokens written, pictures made, electricity cost and money saved by working at home.', 'params': {}},
    'chat_lookup': {'fn': _t_chat, 'desc': 'Search the earlier messages of THIS conversation, word for word. Use it when the user refers to something said before that you cannot see.',
                    'params': {'query': {'type': 'string', 'description': 'a few words to look for'}}, 'required': ['query']},
}
def chat_tools_spec():
    out = []
    for name, t in CHAT_TOOLS.items():
        out.append({'type': 'function', 'function': {'name': name, 'description': t['desc'],
                    'parameters': {'type': 'object', 'properties': t['params'], 'required': t.get('required', [])}}})
    return out
CHAT_TOOL_SAY = {'cluster_status': 'the cluster', 'node_detail': 'a Neuron PC', 'queue_status': 'the asset queue', 'services_status': 'the services',
                 'storage_status': 'storage (Cortex)', 'recent_log': 'a log', 'usage_today': 'today\'s usage', 'chat_lookup': 'earlier in this chat'}
# ----------------------------------------------------------------------------- v39: agents (taskers, runners, checkers, firmware)
# An agent = a text file in C:\LocalAI\Agents (<id>.md): a few settings lines, then its playbook in plain words.
# A task = a goal for one agent. Tasks wait in a queue as "proposed" until the owner presses Allow; an allowed task then
# runs on its own: the model thinks, calls one of the agent's tools, reads the result, and repeats until it is done or
# out of steps. Every step is saved with the task (Agents\Tasks\tasks.json) and written to Logs\panel\agents.log.
# The model answers each step with one JSON object, so any model can drive it: Minerva first, then the free
# online services (not in Offline mode). A schedule makes the same task again every N minutes or at a time of day.
AGENT_DIR = J(ROOT, 'Agents'); AGENT_TASKS = J(AGENT_DIR, 'Tasks', 'tasks.json'); AGENT_SCHED = J(AGENT_DIR, 'Tasks', 'schedules.json')
CASE_DIR = J(ROOT, 'Cases'); GHIDRA_DIR = J(ROOT, 'Tools', 'Ghidra')
for _d in (J(AGENT_DIR, 'Tasks'), CASE_DIR): os.makedirs(_d, exist_ok=True)
AGENT = {'running': None, 'stop': set(), 'note': ''}
AGENT_LOCK = threading.RLock()
CFG.setdefault('agents_on', True)

# ---- v46: Claude Code as an agent tool. The Coder agent hands real code work to Claude Code ("claude -p") in one project
# folder. It runs on the owner's Claude plan (the login of Claude Code itself, no API key here), only inside an approved task,
# only in the folders listed in cfg cc_folders, and only with file tools (Read / Edit / Write / Glob / Grep: no shell, no web).
CFG.setdefault('cc_folders', [J(ROOT, 'Projects'), J(ROOT, 'Workspace')])
CC_TOOLS = 'Read,Edit,Write,Glob,Grep,MultiEdit'
def claude_code_exe():
    for c in (shutil.which('claude'), J(os.path.expanduser('~'), '.local', 'bin', 'claude.exe'),
              J(os.environ.get('APPDATA', ''), 'npm', 'claude.cmd')):
        if c and os.path.isfile(c): return c
    return None
def cc_folder_ok(p):
    p = os.path.abspath(str(p or '').strip().strip('"'))
    return p if os.path.isdir(p) and any(inside(p, r) or os.path.normcase(p) == os.path.normcase(os.path.abspath(r)) for r in (CFG.get('cc_folders') or [])) else None
def claude_code_status(a=None, t=None):
    exe = claude_code_exe(); roots = CFG.get('cc_folders') or []
    projects = []
    for r in roots:
        try: projects += [J(r, d) for d in sorted(os.listdir(r)) if os.path.isdir(J(r, d)) and not d.startswith('.')][:30]
        except OSError: pass
    return {'installed': bool(exe), 'exe': exe, 'folders_allowed': roots, 'projects': projects,
            'note': '' if exe else _sn('Claude Code is not installed on ⟨THEHUB⟩ (it installs with: irm https://claude.ai/install.ps1 | iex, then "claude" once to log in).')}
def claude_code_run(a, t=None):
    exe = claude_code_exe()
    if not exe: return {'error': claude_code_status()['note']}
    folder = cc_folder_ok(a.get('folder'))
    if not folder: return {'error': 'That folder is not one Claude Code may work in. Allowed: %s' % ', '.join(CFG.get('cc_folders') or [])}
    task = str(a.get('task') or '').strip()
    if len(task) < 10: return {'error': 'Say what Claude Code should do.'}
    turns = max(3, min(60, int(a.get('max_turns') or 30)))
    args = [exe, '-p', task, '--output-format', 'json', '--max-turns', str(turns), '--permission-mode', 'acceptEdits', '--allowedTools', CC_TOOLS]
    if a.get('model'): args += ['--model', str(a['model'])[:40]]
    t0 = time.time(); plog('claude code: %s in %s' % (task[:80], folder))
    try: r = subprocess.run(args, cwd=folder, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=45 * 60, creationflags=NOWIN, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired: return {'error': 'Claude Code took more than 45 minutes and was stopped.'}
    try: j = json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else {}
    except ValueError: j = {}
    res = {'folder': folder, 'seconds': round(time.time() - t0), 'turns': j.get('num_turns'), 'cost_usd': j.get('total_cost_usd'),
           'result': str(j.get('result') or r.stdout or '')[-6000:], 'error': '' if r.returncode == 0 and not j.get('is_error') else (r.stderr or j.get('subtype') or 'failed')[-600:]}
    plog('claude code: done in %d s, %s turns%s' % (res['seconds'], res['turns'], ', error' if res['error'] else ''))
    return res
DEFAULT_AGENTS = {
'tasker': _sn('''name: Tasker
good at: splitting one big request into small jobs for the other agents
tools: cluster_status, queue_status, list_agents, propose_task
max_steps: 8

You are the Tasker. You do not do the work yourself. Read the goal, look at the cluster and the queue if that helps,
then break the goal into small, clear tasks and hand each one to the agent that fits (use list_agents to see them).
Rules:
- One task = one outcome that can be checked. Say exactly what "done" looks like in the task's goal.
- At most 6 tasks. If the goal is already one small job, propose one task.
- Each task you propose waits for ⟨OWNER⟩'s Allow, unless he allowed sub-tasks when he started you.
- When every task is proposed, finish with a short list of what you proposed and why.
'''),
'runner': _sn('''name: Runner
good at: doing one job on the cluster: checking things, looking things up, queueing assets and night-shift writing
tools: cluster_status, queue_status, services_status, storage_status, recent_log, usage_today, search_reference, read_reference, search_library, queue_asset, night_job, write_note, check_back
max_steps: 12
check: yes

You are the Runner. Do exactly the one job in the goal, then stop.
Rules:
- Look before you act: check the cluster or the queue first when the job depends on them.
- queue_asset and night_job change things. Use them only when the goal asks for it, once per item, and say what you added.
- If the job is "see whether X is finished" and it is not, use check_back to look again later (at most a few times).
- If something fails, read the log for the reason and report it. Do not guess.
- If the goal needs a tool you do not have (for example writing a file), say which one and stop. Never say you made, wrote or saved something you did not.
- Finish with what you did, what you found, and anything ⟨OWNER⟩ should know.
'''),
'checker': '''name: Checker
good at: checking another agent's result against what was asked
tools: cluster_status, queue_status, recent_log
max_steps: 4

You are the Checker. You get a goal, the steps an agent took and its result. Decide whether the goal was really met.
Be strict about facts: a claim with no step behind it does not count. Be fair about wording.
Tool results may be cut short ("...(cut)"): do not fail a claim only because the part that would prove it was cut off.
A file the goal asks for must be shown to exist (a step that wrote or listed it). A claim like "Generated X" with no such step fails.
Numbers: check them against the fields in the results (for example waiting_total is the count of waiting jobs, not the length of the list shown).
Answer with JSON only: {"pass": true or false, "why": "one or two sentences", "fix": "what to do differently, or empty"}
''',
'firmware': _sn('''name: Firmware
good at: taking apart a firmware dump from your own hardware: what chip, what is inside, where the interesting code is
tools: fw_identify, fw_strings, fw_scan, fw_extract, fw_functions, fw_decompile, search_reference, write_note
max_steps: 16

You are the Firmware agent. The file is a dump from hardware ⟨OWNER⟩ owns, in its case folder under C:\\LocalAI\\Cases.
Work in this order and write what you learn to the case notes (write_note) as you go:
1. fw_identify: size, type, entropy. High entropy everywhere (above 7.9) means compressed or encrypted: say so early.
2. fw_scan: what is packed inside (bootloader, kernel, filesystem, compressed parts) and at which offsets.
3. fw_strings: chip names, SDK and version strings, URLs, AT commands, error messages. Use "find" to look for specifics.
4. Decide what it is: the chip family (ESP32, STM32 / Cortex-M, MIPS or ARM Linux router ...) and the likely load address.
   A Cortex-M image starts with a stack pointer (0x2000....) then a reset address (0x0800.... is usual for STM32).
5. fw_extract the parts worth a closer look (a filesystem, a compressed block).
6. Only if Ghidra is installed and the goal needs code: fw_functions, then fw_decompile the few functions that matter.
Rules: never invent an address, a chip or a function: every claim needs a tool result behind it. If a tool cannot
read something, say what was tried. Finish with: what the device is, what is in the image (a table of offsets), what you
could not determine, and the next step you would take by hand.
'''),
'coder': _sn('''name: Coder
good at: real code changes across a project folder (fixes, features, refactors), done by Claude Code on ⟨OWNER⟩'s Claude plan
tools: claude_code_status, claude_code, write_note
max_steps: 6

You are the Coder. You hand the actual coding to Claude Code (tool claude_code), which edits files in one project folder.
1. claude_code_status: see that Claude Code is installed and which project folders it may work in.
2. Write one clear instruction for claude_code: what to change, in which files if you know, and what done looks like.
   Ask it to finish with a short summary of what it changed. Use one call for one job; a second call only to fix what the first left.
3. write_note: the summary, the files changed and anything ⟨OWNER⟩ should test.
Never ask Claude Code to delete folders, push to GitHub or run programs. Finish with the summary.
'''),
}
def agents_seed():
    for aid, text in DEFAULT_AGENTS.items():
        f = J(AGENT_DIR, aid + '.md')
        if aid == 'checker' and os.path.isfile(f) and 'waiting_total' not in open(f, encoding='utf-8').read() and 'Be strict about facts' in open(f, encoding='utf-8').read(): os.remove(f)   # v39b: the first checker text
        if not os.path.isfile(f):
            with open(f, 'w', encoding='utf-8') as fh: fh.write(text)
def agent_load(aid):
    aid = re.sub(r'[^a-z0-9_-]', '', str(aid or '').lower())[:30]
    try:
        with open(J(AGENT_DIR, aid + '.md'), encoding='utf-8') as fh: text = fh.read()
    except OSError: return None
    head, _, body = text.partition('\n\n')
    a = {'id': aid, 'name': aid.title(), 'good': '', 'tools': [], 'max_steps': 10, 'check': False, 'playbook': body.strip(), 'text': text,
         'runs_on': 'dell', 'climb': True, 'climb_to': 'free'}
    for line in head.splitlines():
        k, _, v = line.partition(':'); k = k.strip().lower(); v = v.strip()
        if k == 'name': a['name'] = v[:40]
        elif k == 'good at': a['good'] = v[:200]
        elif k == 'tools': a['tools'] = [x.strip() for x in v.split(',') if x.strip() in AGENT_TOOLS]
        elif k == 'max_steps':
            try: a['max_steps'] = max(2, min(40, int(v)))
            except ValueError: pass
        elif k == 'check': a['check'] = v.lower() in ('yes', 'true', 'on')
        elif k == 'runs_on': a['runs_on'] = v[:40] or 'dell'                     # v47: whose model thinks for it: dell, a PC name, or "any node"
        elif k == 'climb': a['climb'] = v.lower() not in ('no', 'false', 'off')  # v47: may hand the task up to a stronger model when stuck
        elif k == 'climb_to': a['climb_to'] = 'claude' if 'claude' in v.lower() else 'free' if v.lower() in ('free', 'online') else 'local'
    return a
def agents_list():
    return [a for a in (agent_load(f[:-3]) for f in sorted(os.listdir(AGENT_DIR)) if f.endswith('.md')) if a]
def agent_save(aid, text):
    aid = re.sub(r'[^a-z0-9_-]', '', str(aid or '').lower())[:30]
    if not aid or len(text or '') < 20: raise RuntimeError('An agent needs a name and a playbook.')
    f = J(AGENT_DIR, aid + '.md')
    if os.path.isfile(f):
        os.makedirs(J(AGENT_DIR, 'Old'), exist_ok=True); shutil.copy2(f, J(AGENT_DIR, 'Old', '%s-%s.md' % (aid, time.strftime('%Y%m%d-%H%M%S'))))
    with open(f, 'w', encoding='utf-8') as fh: fh.write(text.replace('\r\n', '\n'))
    return {'message': 'Agent %s saved. The old copy is in Agents\\Old.' % aid}

# ---- tasks and schedules
def tasks_load(): return load_json(AGENT_TASKS, [])
def tasks_save(ts): save_json(AGENT_TASKS, ts[-300:])
def task_get(tid): return next((t for t in tasks_load() if t['id'] == tid), None)
def task_update(tid, **kw):
    with AGENT_LOCK:
        ts = tasks_load()
        for t in ts:
            if t['id'] == tid: t.update(kw); tasks_save(ts); return t
    return None
def alog(msg):
    log_rotate(J(PLOGS, 'agents.log'), 10)                 # audit A89: over 10 MB it becomes agents.log.old
    try:
        with open(J(PLOGS, 'agents.log'), 'a', encoding='utf-8') as fh: fh.write('%s  %s\n' % (time.strftime('%m-%d %H:%M:%S'), msg))
    except OSError: pass
def case_name(x): return re.sub(r'[^A-Za-z0-9 _-]', '', str(x or '')).strip()[:40]
# ---- v47: standing permissions. A rule says "tasks for <agent> from <who> run without asking", optionally look-only
# (its tools that change something refuse), for N days, at most M a day. Made and removed on the Agents page only.
CFG.setdefault('agent_rules', [])
def rule_match(agent, by):
    src = 'chat' if by == 'chat' else 'you' if by in ('you', '') else 'agents'
    today = time.strftime('%Y-%m-%d'); now_t = time.time()
    for r in CFG.get('agent_rules') or []:
        if r.get('until') and now_t > r['until']: continue
        if r.get('agent') not in ('*', agent): continue
        if r.get('from') not in ('any', src): continue
        used = r.get('used') or {}
        if int(used.get(today, 0)) >= int(r.get('max_per_day') or 20): continue
        return r
    return None
def rule_use(r):
    today = time.strftime('%Y-%m-%d')
    for x in CFG.get('agent_rules') or []:
        if x.get('id') == r.get('id'): x['used'] = {today: int((x.get('used') or {}).get(today, 0)) + 1}
    save_json(CFG_FILE, CFG)
def rule_add(b):
    agent = str(b.get('agent') or '*').strip().lower() or '*'
    if agent != '*' and not agent_load(agent): raise RuntimeError('There is no agent called %s.' % agent)
    frm = b.get('from') if b.get('from') in ('any', 'chat', 'agents', 'you') else 'chat'
    days = max(0, min(365, int(b.get('days') or 0)))
    r = {'id': 'r' + time.strftime('%m%d%H%M%S'), 'agent': agent, 'from': frm, 'look_only': bool(b.get('look_only', True)),
         'max_per_day': max(1, min(200, int(b.get('max_per_day') or 20))), 'until': time.time() + days * 86400 if days else 0,
         'made': time.strftime('%Y-%m-%d %H:%M'), 'used': {}}
    CFG.setdefault('agent_rules', []).append(r); save_json(CFG_FILE, CFG)
    alog('standing rule %s added: %s tasks from %s%s' % (r['id'], agent, frm, ', look-only' if r['look_only'] else ''))
    return {'message': 'Rule added: %s tasks from %s now run without asking%s%s.' % ('all' if agent == '*' else agent, {'any': 'anyone', 'chat': 'the chat', 'agents': 'other agents', 'you': 'you'}[frm],
            ' (look-only)' if r['look_only'] else '', ', for %d day%s' % (days, '' if days == 1 else 's') if days else '')}
def task_add(agent, goal, case='', by='you', status='proposed', parent='', run_at=0, auto_children=False, check_backs=0):
    a = agent_load(agent)
    if not a: raise RuntimeError('There is no agent called %s.' % agent)
    goal = str(goal or '').strip()
    if len(goal) < 4: raise RuntimeError('Say what the task should do.')
    t = {'id': time.strftime('%m%d-%H%M%S-') + '%03d' % random.randint(0, 999), 'agent': a['id'], 'goal': goal[:4000], 'case': case_name(case), 'by': by,
         'status': status, 'parent': parent, 'created': time.strftime('%Y-%m-%d %H:%M'), 'run_at': run_at, 'auto_children': bool(auto_children),
         'check_backs': check_backs, 'steps': [], 'result': '', 'tries': 0}
    if status == 'proposed':                                  # v47: a standing rule may allow it straight away
        r = rule_match(a['id'], by)
        if r: t.update(status='approved', allowed_by=r['id'], look_only=bool(r.get('look_only'))); rule_use(r)
    with AGENT_LOCK:
        ts = tasks_load(); ts.append(t); tasks_save(ts)
    alog('task %s for %s (%s, by %s): %s' % (t['id'], a['name'], status, by, goal[:160]))
    return t
def scheds_load(): return load_json(AGENT_SCHED, [])
def sched_add(agent, goal, case='', every_min=0, at=''):
    if not agent_load(agent): raise RuntimeError('There is no agent called %s.' % agent)
    every_min = int(every_min or 0); at = str(at or '').strip()
    if at and not re.match(r'^([01]?\d|2[0-3]):[0-5]\d$', at): raise RuntimeError('The time looks like 07:30 or 22:00.')
    if not at and every_min < 5: raise RuntimeError('Repeat every 5 minutes or more, or give a time of day.')
    s = {'id': 's' + time.strftime('%m%d%H%M%S'), 'agent': agent, 'goal': str(goal).strip()[:4000], 'case': case_name(case), 'every_min': every_min, 'at': at,
         'next': sched_next(every_min, at), 'runs': 0, 'made': time.strftime('%Y-%m-%d %H:%M')}
    with AGENT_LOCK:
        ss = scheds_load(); ss.append(s); save_json(AGENT_SCHED, ss)
    return s
def sched_next(every_min, at):
    if at:
        h, m = [int(x) for x in at.split(':')]; lt = time.localtime()
        t = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, h, m, 0, 0, 0, -1))
        return t if t > time.time() + 30 else t + 86400
    return time.time() + every_min * 60

# ---- the tools an agent may be given. fn(args, task) -> something JSON can hold. 'changes' = it changes something.
def _at_list_agents(a, t): return [{'agent': x['id'], 'good_at': x['good']} for x in agents_list() if x['id'] not in ('tasker', 'checker')]
def _at_propose(a, t):
    kids = [x for x in tasks_load() if x.get('parent') == t['id']]
    if len(kids) >= 6: return {'error': 'that is already 6 tasks: finish now'}
    k = task_add(a.get('agent'), a.get('goal'), a.get('case') or t.get('case'), by=agent_load(t['agent'])['name'],
                 status='approved' if t.get('auto_children') else 'proposed', parent=t['id'])
    return {'proposed': k['id'], 'agent': k['agent'], 'waits_for_allow': k['status'] == 'proposed'}
def task_root(tid, ts=None):
    """the first task of a parent chain (a task's own id when it has no parent)"""
    by_id = {x['id']: x for x in (ts if ts is not None else tasks_load())}
    cur, seen = tid, set()
    while cur in by_id and by_id[cur].get('parent') and cur not in seen:
        seen.add(cur); cur = by_id[cur]['parent']
    return cur
def _at_check_back(a, t):
    # audit A76: the old limit read the running task's own counter, which never changes while it runs. Now: at most one
    # check-back waiting per chain, at most 5 in all per root task (counted from the task list), and the new task keeps the
    # parent's goal (the model's own "goal" text is not used, so a check-back can not turn into a different job).
    ts = tasks_load(); root = task_root(t['id'], ts)
    chain = [x for x in ts if x.get('by') == 'check-back' and (x.get('cb_root') or task_root(x['id'], ts)) == root]
    if any(x['id'] != t['id'] and x.get('status') in ('approved', 'proposed', 'running') for x in chain):
        return {'error': 'a check-back for this job is already waiting: report what you know now'}
    if len(chain) >= 5 or int(t.get('check_backs') or 0) >= 5: return {'error': 'this job has already checked back 5 times: report what you know'}
    mins = max(1, min(720, int(a.get('minutes') or 10)))
    k = task_add(t['agent'], t['goal'], t.get('case'), by='check-back', status='approved', parent=t['id'],
                 run_at=time.time() + mins * 60, check_backs=len(chain) + 1)
    task_update(k['id'], cb_root=root)
    return {'will_check_again_in_minutes': mins, 'task': k['id']}
def _at_queue_asset(a, t): return {'message': queue_add({k: a.get(k) for k in ('name', 'height', 'desc', 'set', 'view', 'style')})}
def _at_night_job(a, t):
    r = night_add({'kind': 'write', 'title': a.get('title'), 'brief': a.get('brief'), 'length': a.get('length') or 'medium', 'notes': True})
    return {'message': r['message'], 'job': r['job']['id']}
def case_path(t, make=True):
    c = case_name(t.get('case')) or 'general'
    d = J(CASE_DIR, c)
    if make: os.makedirs(d, exist_ok=True)
    return d
def _at_note(a, t):
    text = str(a.get('text') or '').strip()
    if not text: return {'error': 'nothing to write'}
    with open(J(case_path(t), 'notes.md'), 'a', encoding='utf-8') as fh:
        fh.write('\n## %s (%s, task %s)\n\n%s\n' % (time.strftime('%Y-%m-%d %H:%M'), t['agent'], t['id'], text[:6000]))
    return {'saved_to': J(case_path(t), 'notes.md')}
def _at_lib(a, t):
    n = str(a.get('library') or '')
    if n not in lib_list(): return {'error': 'no such library', 'libraries': lib_list()}
    return [{'file': os.path.basename(h['file']), 'text': h['text'][:1200]} for h in lib_search(n, str(a.get('query') or ''), 4, 5000)]

# reference library: Kiwix servers (the Dell's own, then the Z440's), offline encyclopaedias and manuals
REF_SERVERS = site('storage.reference_servers', ['http://127.0.0.1:8095'])     # E1: Kiwix servers, from site.json
def ref_get(url, timeout=20):
    with NOPROXY_OPEN(urllib.request.Request(url, headers={'User-Agent': 'Local-Brain'}), timeout=timeout) as r: return r.read(600000).decode('utf-8', 'replace')
def NOPROXY_OPEN(req, timeout=20): return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=timeout)
def html_text(h):
    h = re.sub(r'(?is)<(script|style|nav|header|footer)[^>]*>.*?</\1>', ' ', h)
    h = re.sub(r'(?i)<(br|/p|/div|/li|/h\d|/tr)[^>]*>', '\n', h); h = re.sub(r'<[^>]+>', ' ', h)
    import html as _h
    return re.sub(r'\n\s*\n+', '\n', re.sub(r'[ \t]+', ' ', _h.unescape(h))).strip()
def ref_search(query, k=6):
    query = ' '.join(str(query or '').split())[:120]
    if not query: return {'error': 'give a few words to search for'}
    out, down = [], []
    for base in (CFG.get('ref_servers') or REF_SERVERS):
        try: x = ref_get(base + '/search?pattern=%s&pageLength=%d&format=xml' % (urllib.parse.quote(query), k))
        except Exception as e: down.append('%s (%s)' % (base, str(e)[:60])); continue
        items = re.findall(r'(?is)<item>(.*?)</item>', x)
        for it in items:
            g = lambda tag: html_text((re.search(r'(?is)<%s>(.*?)</%s>' % (tag, tag), it) or [None, ''])[1])
            link = g('link')
            out.append({'title': g('title'), 'book': g('book') or '', 'url': link if link.startswith('http') else base + link, 'snippet': g('description')[:300]})
        if not items:                                            # an older kiwix-serve: read the result page
            for m in re.finditer(r'(?is)<a href="(/[^"]+)"[^>]*>(.*?)</a>\s*(?:<cite>(.*?)</cite>)?', x):
                if '/search' in m.group(1) or len(out) >= k * 2: continue
                out.append({'title': html_text(m.group(2))[:120], 'url': base + m.group(1), 'snippet': html_text(m.group(3) or '')[:300]})
    if not out and down and len(down) == len(CFG.get('ref_servers') or REF_SERVERS):
        return {'error': 'no reference server is running. Start Reference\\Start-Reference-Server.bat on %s (%s), or install reference packs from the Library page.' % (hub_name(), J(ROOT, 'Reference')), 'tried': down}
    return {'results': out[:k * 2], 'not_reachable': down} if out else {'results': [], 'note': 'nothing found for "%s"' % query, 'not_reachable': down}
def ref_read(url, limit=6000):
    url = str(url or '')
    if not any(url.startswith(b + '/') for b in (CFG.get('ref_servers') or REF_SERVERS)): return {'error': 'only pages from the reference library can be read (use a url from search_reference)'}
    try: return {'url': url, 'text': html_text(ref_get(url))[:limit]}
    except Exception as e: return {'error': 'could not read it: %s' % str(e)[:120]}

# ---- firmware tools (pure Python + 7-Zip + Ghidra; files must be inside C:\LocalAI\Cases)
FW_MAGIC = [(b'\x7fELF', 'ELF program'), (b'MZ', 'Windows/DOS program (PE)'), (b'\x27\x05\x19\x56', 'U-Boot image (uImage)'), (b'hsqs', 'SquashFS filesystem (little-endian)'),
            (b'sqsh', 'SquashFS filesystem (big-endian)'), (b'UBI#', 'UBI flash image'), (b'UBI!', 'UBI volume'), (b'\x85\x19', 'JFFS2 filesystem (little-endian)'),
            (b'\x19\x85', 'JFFS2 filesystem (big-endian)'), (b'HDR0', 'TRX router firmware'), (b'\x1f\x8b\x08', 'gzip data'), (b'\x5d\x00\x00', 'LZMA data'),
            (b'\xfd7zXZ\x00', 'XZ data'), (b'BZh', 'bzip2 data'), (b'PK\x03\x04', 'ZIP archive'), (b'070701', 'cpio archive'), (b'UF2\n', 'UF2 flash file (RP2040 and others)'),
            (b'\xd0\x0d\xfe\xed', 'device tree blob'), (b'-----BEGIN', 'PEM certificate or key'), (b'ANDROID!', 'Android boot image'), (b'DfuSe', 'ST DfuSe file'),
            (b'\xe9', 'ESP32/ESP8266 app image')]
def fw_file(a, t):
    p = str(a.get('file') or '').strip().strip('"')
    if p and not os.path.isabs(p): p = J(case_path(t), p)
    if not p:
        fs = [f for f in sorted(os.listdir(case_path(t))) if os.path.isfile(J(case_path(t), f)) and not f.endswith(('.md', '.json', '.txt'))]
        if len(fs) == 1: p = J(case_path(t), fs[0])
        else: raise RuntimeError('say which file. In this case folder: %s' % (', '.join(fs) or 'nothing yet (put the dump in %s)' % case_path(t)))
    if not inside(p, CASE_DIR) or not os.path.isfile(p): raise RuntimeError('file not found inside C:\\LocalAI\\Cases: %s' % p)
    if os.path.getsize(p) > 512 * 1048576: raise RuntimeError('that file is over 512 MB')
    return p
def fw_entropy(b):
    if not b: return 0.0
    c = [0] * 256
    for x in b: c[x] += 1
    n = len(b); return round(-sum((v / n) * math.log2(v / n) for v in c if v), 2)
def fw_identify(a, t):
    p = fw_file(a, t)
    with open(p, 'rb') as fh: d = fh.read()
    n = len(d); out = {'file': os.path.basename(p), 'size_bytes': n, 'sha256': hashlib.sha256(d).hexdigest(), 'first_16_bytes': d[:16].hex(' ')}
    out['type'] = next((name for m, name in FW_MAGIC[:-1] if d.startswith(m)), '')
    txt = d[:200]
    if not out['type'] and txt[:1] == b':' and re.match(rb'^:[0-9A-Fa-f]{10,}', txt): out['type'] = 'Intel HEX text file (convert to binary first: fw_extract kind=hex)'
    if not out['type'] and re.match(rb'^S[0-9][0-9A-Fa-f]{6,}', txt): out['type'] = 'Motorola S-record text file'
    if n >= 8:
        sp, rv = struct.unpack('<II', d[:8])
        if 0x20000000 <= sp <= 0x20100000 and rv & 1 and (0x08000000 <= rv < 0x08200000 or rv < 0x00200000 or 0x10000000 <= rv < 0x10200000):
            base = 0x08000000 if rv >= 0x08000000 else (0x10000000 if rv >= 0x10000000 else 0)
            out['type'] = out['type'] or 'raw ARM Cortex-M image'
            out['cortex_m'] = {'initial_stack': hex(sp), 'reset_handler': hex(rv), 'likely_load_address': hex(base), 'ghidra_processor': 'ARM:LE:32:Cortex',
                               'note': 'STM32 if the load address is 0x08000000; RP2040 flash is 0x10000000'}
    if d[:1] == b'\xe9' and n > 24 and d[1] <= 16:
        segs, off = [], 24
        for i in range(d[1]):
            if off + 8 > n: break
            la, ln = struct.unpack('<II', d[off:off + 8]); segs.append({'n': i, 'file_offset': off + 8, 'load_address': hex(la), 'size': ln}); off += 8 + ln
        out['type'] = 'ESP32/ESP8266 app image'; out['esp'] = {'segments': segs, 'entry': hex(struct.unpack('<I', d[4:8])[0]), 'ghidra_processor': 'Xtensa:LE:32:default',
                                                              'note': 'for code, extract a segment (fw_extract kind=raw with its file_offset and size) and analyse it with base = its load_address'}
    out['type'] = out['type'] or 'unknown (run fw_scan to see what is inside)'
    out['entropy'] = fw_entropy(d[:4 * 1048576] if n > 4 * 1048576 else d)
    step = max(1, n // 16)
    out['entropy_by_sixteenths'] = [fw_entropy(d[i:i + min(step, 262144)]) for i in range(0, step * 16, step)][:16]
    out['entropy_note'] = 'mostly compressed or encrypted' if out['entropy'] > 7.9 else 'plain code/data with some packed parts' if out['entropy'] > 6.5 else 'plain code/data'
    out['blank_ff_percent'] = round(100.0 * d.count(b'\xff') / max(1, n), 1)
    return out
def fw_scan(a, t):
    p = fw_file(a, t)
    with open(p, 'rb') as fh: d = fh.read()
    hits = []
    for m, name in FW_MAGIC[:-1]:
        if len(m) < 3 and m not in (b'\x85\x19', b'\x19\x85'): continue
        i = d.find(m); cnt = 0
        while i >= 0 and cnt < 12:
            ok = True
            if m in (b'\x85\x19', b'\x19\x85'): ok = i % 4 == 0 and d[i + 2:i + 4] in (b'\x01\xe0', b'\xe0\x01', b'\x02\xe0', b'\xe0\x02', b'\x03\x20', b'\x20\x03')
            if m == b'\x5d\x00\x00': ok = d[i + 5:i + 13] == b'\xff' * 8 or struct.unpack('<Q', d[i + 5:i + 13].ljust(8, b'\0'))[0] < 512 * 1048576
            if m == b'\x7fELF': ok = d[i + 4:i + 5] in (b'\x01', b'\x02')
            if ok: hits.append({'offset': i, 'hex': hex(i), 'what': name}); cnt += 1
            i = d.find(m, i + 1)
    hits.sort(key=lambda h: h['offset'])
    return {'file': os.path.basename(p), 'size': len(d), 'found': hits[:60], 'note': 'offsets are where each part starts; short signatures can be false alarms, so check with fw_extract or fw_strings' if hits else 'no known signatures: likely a bare microcontroller image (see fw_identify) or encrypted'}
FW_HOT = re.compile(r'(?i)(https?://|ver(sion)?[ ._:=]|v\d+\.\d+|esp-?idf|esp32|esp8266|stm32|nrf5|rp2040|gd32|uart|baud|ssid|passw|wifi|bluetooth|mqtt|firmware|bootloader|u-boot|linux|busybox|/dev/|/etc/|\.bin|\.cfg|AT\+|%s|%d|error|assert|copyright|\(c\)|build|sdk)')
def fw_strings(a, t):
    p = fw_file(a, t); mn = max(4, min(32, int(a.get('min') or 6))); find = str(a.get('find') or '').lower(); limit = max(10, min(200, int(a.get('limit') or 80)))
    with open(p, 'rb') as fh: d = fh.read()
    allv = [(m.start(), m.group().decode('ascii', 'replace')) for m in re.finditer(rb'[\x20-\x7e]{%d,}' % mn, d)]
    if find: sel = [x for x in allv if find in x[1].lower()]
    else:
        hot = [x for x in allv if FW_HOT.search(x[1])]; sel = hot if len(hot) >= 15 else allv
    seen, out = set(), []
    for off, s in sel:
        k = s[:60]
        if k in seen: continue
        seen.add(k); out.append({'offset': hex(off), 'text': s[:160]})
        if len(out) >= limit: break
    return {'file': os.path.basename(p), 'strings_total': len(allv), 'shown': len(out), 'filter': find or ('interesting ones' if sel is not allv else 'first ones'), 'strings': out}
def seven_zip():
    for c in (CFG.get('sevenzip') or '', r'C:\Program Files\7-Zip\7z.exe', r'C:\Program Files (x86)\7-Zip\7z.exe', J(ROOT, 'Tools', '7zip', '7z.exe')):
        if c and os.path.isfile(c): return c
    return shutil.which('7z') or ''
def fw_extract(a, t):
    p = fw_file(a, t); kind = str(a.get('kind') or 'auto').lower()
    off = int(str(a.get('offset') or 0), 0); size = int(str(a.get('size') or 0), 0)
    with open(p, 'rb') as fh: d = fh.read()
    if off < 0 or off >= len(d): return {'error': 'offset is outside the file'}
    part = d[off:off + size] if size else d[off:]
    outd = J(os.path.dirname(p), 'parts'); os.makedirs(outd, exist_ok=True)
    stem = '%s_%s' % (os.path.splitext(os.path.basename(p))[0][:30], hex(off))
    if kind == 'auto': kind = next((k for m, k in ((b'\x1f\x8b\x08', 'gzip'), (b'\x5d\x00\x00', 'lzma'), (b'\xfd7zXZ', 'xz'), (b'BZh', 'bzip2'), (b'hsqs', 'archive'), (b'sqsh', 'archive'),
                                                   (b'PK\x03\x04', 'archive'), (b'070701', 'archive'), (b'\x27\x05\x19\x56', 'uimage')) if part.startswith(m)), 'raw')
    if kind == 'hex':
        # audit A83: no byte map over the whole address span (flash at 0x08000000 + option bytes at 0x1FFFF800 was ~400 MB of
        # Python loop). The data records are gathered as chunks, joined into ranges (a gap over 64 KB starts a new range, smaller
        # gaps are filled with 0xFF), one .bin per range, at most 64 MB written in all.
        chunks = []; base = 0
        for line in part.decode('ascii', 'replace').splitlines():
            if not line.startswith(':') or len(line) < 11: continue
            try: b = bytes.fromhex(line[1:].strip())
            except ValueError: continue
            ln, ad, ty = b[0], (b[1] << 8) | b[2], b[3]
            if ty == 0: chunks.append((base + ad, b[4:4 + ln]))
            elif ty == 4: base = ((b[4] << 8) | b[5]) << 16
            elif ty == 2: base = ((b[4] << 8) | b[5]) << 4
        if not chunks: return {'error': 'no data records found in the HEX file'}
        chunks.sort(key=lambda c: c[0]); ranges = []; total = 0; cap = 64 * 1048576; capped = False
        for ad, data in chunks:
            if ranges and ad <= ranges[-1][0] + len(ranges[-1][1]) + 65536:
                st, buf = ranges[-1]; o = ad - st
                grow = max(0, o + len(data) - len(buf))
                if total + grow > cap: capped = True; break
                if o > len(buf): buf.extend(b'\xff' * (o - len(buf)))
                buf[o:o + len(data)] = data; total += grow
            else:
                if total + len(data) > cap: capped = True; break
                ranges.append((ad, bytearray(data))); total += len(data)
        saved = []
        for st, buf in ranges:
            f = J(outd, stem + ('.bin' if len(ranges) == 1 else '_%08x.bin' % st))
            with open(f, 'wb') as fh: fh.write(bytes(buf))
            saved.append({'file': f, 'load_address': hex(st), 'bytes': len(buf)})
        note = 'binary made from the HEX file; analyse it with this load address' if len(saved) == 1 else \
               'the HEX file has %d separate ranges (gaps over 64 KB), one .bin each; analyse each with its own load address' % len(saved)
        if capped: note += '. STOPPED at 64 MB: the rest of the HEX file was not written (this is far more than a normal firmware image).'
        return {'saved': saved[0]['file'], 'bytes': saved[0]['bytes'], 'load_address': saved[0]['load_address'], 'ranges': saved[:40],
                'total_bytes': total, 'capped': capped, 'note': note}
    if kind == 'uimage' and len(part) >= 64:
        hs = struct.unpack('>IIIIIII', part[:28]); name = part[32:64].split(b'\0')[0].decode('ascii', 'replace')
        f = J(outd, stem + '_payload.bin')
        with open(f, 'wb') as fh: fh.write(part[64:64 + hs[3]])
        return {'saved': f, 'bytes': hs[3], 'image_name': name, 'load_address': hex(hs[4]), 'entry': hex(hs[5]), 'os': part[28], 'arch': part[29], 'compression': {0: 'none', 1: 'gzip', 2: 'bzip2', 3: 'lzma'}.get(part[31], str(part[31])),
                'note': 'the payload is saved; if it is compressed, run fw_extract on it'}
    if kind in ('gzip', 'lzma', 'xz', 'bzip2'):
        try:
            if kind == 'gzip':
                import zlib; data = zlib.decompressobj(31).decompress(part, 256 * 1048576)
            elif kind == 'bzip2':
                import bz2; data = bz2.BZ2Decompressor().decompress(part, 256 * 1048576)
            else:
                import lzma; data = lzma.LZMADecompressor(lzma.FORMAT_AUTO if kind == 'xz' else lzma.FORMAT_ALONE).decompress(part, 256 * 1048576)
        except Exception as e: return {'error': 'could not unpack it as %s: %s' % (kind, str(e)[:120])}
        f = J(outd, stem + '_unpacked.bin')
        with open(f, 'wb') as fh: fh.write(data)
        return {'saved': f, 'bytes': len(data), 'entropy': fw_entropy(data[:1048576]), 'note': 'unpacked; run fw_identify / fw_scan / fw_strings on this file next'}
    f = J(outd, stem + ('.img' if kind == 'archive' else '.bin'))
    with open(f, 'wb') as fh: fh.write(part)
    if kind != 'archive': return {'saved': f, 'bytes': len(part)}
    z = seven_zip()
    if not z: return {'saved': f, 'bytes': len(part), 'note': '7-Zip is not installed, so the filesystem was saved but not unpacked. Install 7-Zip, or open this file with it by hand.'}
    dest = J(outd, stem + '_files')
    try: r = subprocess.run([z, 'x', '-y', '-o' + dest, f], capture_output=True, text=True, timeout=300, creationflags=NOWIN)
    except Exception as e: return {'saved': f, 'error': '7-Zip failed: %s' % str(e)[:120]}
    files = []
    for dd, _, fs in os.walk(dest):
        for x in fs:
            files.append(os.path.relpath(J(dd, x), dest).replace('\\', '/'))
            if len(files) >= 400: break
    return {'saved': f, 'unpacked_to': dest, 'files': len(files), 'listing': files[:120], '7zip': (r.stdout or r.stderr or '')[-300:] if r.returncode else 'ok'}
def ghidra_info():
    g = load_json(J(GHIDRA_DIR, 'ghidra.json'), {})
    return g if g.get('headless') and os.path.isfile(g['headless']) else None
def ghidra_run(p, t, script, sargs, a):
    g = ghidra_info()
    if not g: return None, {'error': _sn('Ghidra is not installed on this PC yet. ⟨OWNER⟩ can run C:\\LocalAI\\Tools\\Install-Ghidra-Java25.bat once. Carry on with the other tools.')}
    proj = J(GHIDRA_DIR, 'projects'); os.makedirs(proj, exist_ok=True)
    pname = re.sub(r'[^A-Za-z0-9_]', '_', (case_name(t.get('case')) or 'general'))[:30]
    prog = os.path.basename(p); outf = J(os.path.dirname(p), 'ghidra_%s_%s.json' % (script, re.sub(r'[^A-Za-z0-9]', '_', prog)[:40]))
    proc, base = str(a.get('processor') or '')[:60], str(a.get('base') or '')[:20]
    if not proc:                                   # v40: a raw Cortex-M image has no header, so tell Ghidra the chip and load address
        cm = fw_cortex_guess(p)
        if cm: proc, base = 'ARM:LE:32:Cortex', base or cm
    cfg = '%s|%s' % (proc, base or '0x0')
    rec = load_json(J(os.path.dirname(p), 'ghidra_imported.json'), {}).get(prog)     # re-import if it was loaded with other chip settings
    have = os.path.isdir(J(proj, pname + '.rep')) and isinstance(rec, dict) and rec.get('cfg') == cfg
    cmd = [g['headless'], proj, pname]
    if have: cmd += ['-process', prog, '-noanalysis']
    else:
        cmd += ['-import', p, '-overwrite']
        if proc: cmd += ['-processor', proc, '-loader', 'BinaryLoader', '-loader-baseAddr', base or '0x0']
    cmd += ['-scriptPath', J(GHIDRA_DIR, 'scripts'), '-postScript', 'LBCortexSeed.java', '-postScript', script + '.java', outf] + [str(x) for x in sargs]
    jh = g.get('java_home', ''); env = dict(os.environ, JAVA_HOME=jh, PATH=J(jh, 'bin') + os.pathsep + os.environ.get('PATH', ''))   # v40: Ghidra looks for java on PATH
    try: r = subprocess.run(cmd, capture_output=True, text=True, timeout=1500, env=env, creationflags=NOWIN)
    except subprocess.TimeoutExpired: return None, {'error': 'Ghidra took more than 25 minutes and was stopped'}
    except Exception as e: return None, {'error': 'Ghidra could not start: %s' % str(e)[:160]}
    res = load_json(outf, None)
    if res is None: return None, {'error': 'Ghidra ran but gave no result', 'ghidra_said': ((r.stdout or '') + (r.stderr or ''))[-700:]}
    if not have:
        imp = load_json(J(os.path.dirname(p), 'ghidra_imported.json'), {}); imp[prog] = {'cfg': cfg, 'at': time.strftime('%Y-%m-%d %H:%M')}; save_json(J(os.path.dirname(p), 'ghidra_imported.json'), imp)
    return res, None
def fw_cortex_guess(p):
    """v40: the load address if the file starts like a Cortex-M vector table (stack pointer in RAM, odd reset address in flash), else ''"""
    try:
        with open(p, 'rb') as f: h = f.read(8)
        if len(h) < 8: return ''
        sp, rv = int.from_bytes(h[:4], 'little'), int.from_bytes(h[4:], 'little')
        if not (0x20000000 <= sp <= 0x20100000) or not rv & 1: return ''
        for b in (0x08000000, 0x10000000, 0x00000000):
            if b <= rv < b + 0x01000000: return '0x%08x' % b
    except OSError: pass
    return ''
def fw_functions(a, t):
    p = fw_file(a, t); res, err = ghidra_run(p, t, 'LBFunctions', [], a)
    if err: return err
    fs = res.get('functions', []); find = str(a.get('find') or '').lower()
    if find: fs = [f for f in fs if find in f.get('name', '').lower()]
    fs.sort(key=lambda f: -int(f.get('size') or 0))
    return {'file': os.path.basename(p), 'language': res.get('language'), 'functions_total': len(res.get('functions', [])), 'shown': min(60, len(fs)),
            'biggest_first': fs[:60], 'note': 'pick a few by size, name or the strings they use, then fw_decompile them by address'}
def fw_decompile(a, t):
    p = fw_file(a, t); addr = str(a.get('address') or '').strip()
    if not re.match(r'^(0x)?[0-9a-fA-F]{1,16}$', addr): return {'error': 'give the function address, e.g. 0x08001234'}
    res, err = ghidra_run(p, t, 'LBDecompile', [addr], a)
    if err: return err
    code = str(res.get('c') or '')
    return {'function': res.get('name'), 'address': res.get('address'), 'c': code[:6000] + (' ...(cut)' if len(code) > 6000 else ''), 'calls': res.get('calls', [])[:30]} if code else {'error': res.get('error') or 'no function at that address'}
GHIDRA_SCRIPTS = {
'LBCortexSeed.java': r'''// Local-Brain: on a raw ARM Cortex-M image, marks the reset handler and the other vector-table handlers as functions
// (a raw .bin has no header, so Ghidra's analysis finds nothing on its own). Does nothing on other files or when already done.
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.lang.Register;
import ghidra.program.model.listing.*;
import ghidra.program.model.mem.*;
import java.math.BigInteger;
public class LBCortexSeed extends GhidraScript {
    @Override public void run() throws Exception {
        if (!currentProgram.getLanguageID().toString().startsWith("ARM")) return;
        Memory mem = currentProgram.getMemory(); Address base = mem.getMinAddress(); if (base == null) return;
        long sp = mem.getInt(base) & 0xffffffffL;
        if (sp < 0x20000000L || sp > 0x20100000L) return;                 // not a vector table
        FunctionManager fm = currentProgram.getFunctionManager(); Register tm = currentProgram.getRegister("TMode"); int made = 0;
        for (int i = 1; i < 100; i++) {
            Address va = base.add(4L * i); if (!mem.contains(va.add(3))) break;
            long v = mem.getInt(va) & 0xffffffffL;
            if ((v & 1L) == 0 || v == 0xffffffffL) continue;
            Address tgt; try { tgt = base.getNewAddress(v - 1); } catch (Exception e) { continue; }
            if (!mem.contains(tgt) || fm.getFunctionAt(tgt) != null) continue;
            try { if (tm != null) currentProgram.getProgramContext().setValue(tm, tgt, tgt, BigInteger.ONE); } catch (Exception e) { }
            disassemble(tgt);
            if (createFunction(tgt, i == 1 ? "Reset_Handler" : ("vector_" + i)) != null) made++;
        }
        if (made > 0) analyzeAll(currentProgram);
        println("LBCortexSeed: " + made + " handler(s) marked");
    }
}
''',
'LBFunctions.java': r'''// Local-Brain: lists every function (name, address, size) as JSON. Run by analyzeHeadless as a post-script.
import ghidra.app.script.GhidraScript;
import ghidra.program.model.listing.*;
import java.io.*;
public class LBFunctions extends GhidraScript {
    private static String esc(String s) { return s.replace("\\", "\\\\").replace("\"", "\\\""); }
    @Override public void run() throws Exception {
        String[] a = getScriptArgs(); StringBuilder sb = new StringBuilder();
        sb.append("{\"language\":\"").append(esc(currentProgram.getLanguageID().toString())).append("\",\"functions\":[");
        FunctionIterator it = currentProgram.getFunctionManager().getFunctions(true); boolean first = true; int n = 0;
        while (it.hasNext() && n < 20000) { Function f = it.next(); n++;
            if (!first) sb.append(","); first = false;
            sb.append("{\"name\":\"").append(esc(f.getName())).append("\",\"address\":\"0x").append(f.getEntryPoint().toString()).append("\",\"size\":").append(f.getBody().getNumAddresses()).append("}"); }
        sb.append("]}");
        try (Writer w = new OutputStreamWriter(new FileOutputStream(a[0]), "UTF-8")) { w.write(sb.toString()); }
    }
}
''',
'LBDecompile.java': r'''// Local-Brain: decompiles the function at (or containing) an address to C, as JSON. Run by analyzeHeadless as a post-script.
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import java.io.*;
import java.util.*;
public class LBDecompile extends GhidraScript {
    private static String esc(String s) { StringBuilder b = new StringBuilder();
        for (char c : s.toCharArray()) { if (c == '\\' || c == '"') b.append('\\').append(c); else if (c == '\n') b.append("\\n"); else if (c == '\r') {} else if (c == '\t') b.append("\\t"); else if (c < 32) b.append(' '); else b.append(c); }
        return b.toString(); }
    @Override public void run() throws Exception {
        String[] a = getScriptArgs(); String out;
        Address ad = currentProgram.getAddressFactory().getAddress(a[1].startsWith("0x") ? a[1].substring(2) : a[1]);
        Function f = ad == null ? null : getFunctionContaining(ad);
        if (f == null && ad != null) { disassemble(ad); f = createFunction(ad, null); }
        if (f == null) out = "{\"error\":\"no function at that address\"}";
        else { DecompInterface d = new DecompInterface(); d.openProgram(currentProgram);
            DecompileResults r = d.decompileFunction(f, 120, monitor);
            String c = r != null && r.decompileCompleted() ? r.getDecompiledFunction().getC() : "";
            StringBuilder calls = new StringBuilder(); boolean first = true;
            for (Function g : f.getCalledFunctions(monitor)) { if (!first) calls.append(","); first = false; calls.append("\"").append(esc(g.getName())).append(" @0x").append(g.getEntryPoint().toString()).append("\""); }
            out = "{\"name\":\"" + esc(f.getName()) + "\",\"address\":\"0x" + f.getEntryPoint().toString() + "\",\"c\":\"" + esc(c) + "\",\"calls\":[" + calls + "]" + (c.isEmpty() ? ",\"error\":\"the decompiler gave nothing\"" : "") + "}"; }
        try (Writer w = new OutputStreamWriter(new FileOutputStream(a[0]), "UTF-8")) { w.write(out); }
    }
}
'''}
def ghidra_scripts_seed():
    d = J(GHIDRA_DIR, 'scripts')
    try:
        os.makedirs(d, exist_ok=True)
        for fn, src in GHIDRA_SCRIPTS.items():
            f = J(d, fn)
            if not os.path.isfile(f) or open(f, encoding='utf-8').read() != src:
                with open(f, 'w', encoding='utf-8') as fh: fh.write(src)
    except OSError as e: plog('agents: could not write the Ghidra scripts: %s' % e)

def _P(**kw): return kw
AGENT_TOOLS = {
    'list_agents': {'fn': _at_list_agents, 'desc': 'The agents a task can be given to, and what each is good at.', 'args': {}},
    'propose_task': {'fn': _at_propose, 'desc': 'Hand one small task to another agent. It waits in the queue for Allow.', 'args': _P(agent='agent id', goal='exactly what to do and what done looks like', case='optional case folder name'), 'changes': True},
    'check_back': {'fn': _at_check_back, 'desc': 'Look at this job again later (for "is it finished yet").', 'args': _P(minutes='how long to wait, 1 to 720', goal='optional: what to check then'), 'changes': True},
    'queue_asset': {'fn': _at_queue_asset, 'desc': 'Add one asset to the asset queue (picture, then 3D).', 'args': _P(name='short_name', height='height in metres', desc='what it looks like', set='asset set name', view='front or side', style='style name, optional'), 'changes': True},
    'night_job': {'fn': _at_night_job, 'desc': 'Add one writing job (lore, card text, descriptions) to the night shift.', 'args': _P(title='short title', brief='what to write', length='short, medium or long'), 'changes': True},
    'write_note': {'fn': _at_note, 'desc': 'Append findings to this task\'s case notes (notes.md in the case folder).', 'args': _P(text='what you found, in plain words'), 'changes': True},
    'search_reference': {'fn': lambda a, t: ref_search(a.get('query')), 'desc': 'Search the offline reference library (medical, repair, survival, C/C++/Python docs, game dev Q&A, and more).', 'args': _P(query='a few words')},
    'read_reference': {'fn': lambda a, t: ref_read(a.get('url')), 'desc': 'Read one page found by search_reference.', 'args': _P(url='the url from a search result')},
    'make': {'fn': lambda a, t: make_tool(a, None, 'agent'), 'desc': 'Make a video (1-5 s), music or a sound effect on the cluster; returns the file when short, else queues it.', 'args': _P(kind='video, music or sfx', prompt='what to make', seconds='length', lyrics='optional song lyrics', start='video only: path of a start picture under C:\\LocalAI'), 'changes': True},
    'claude_code_status': {'fn': claude_code_status, 'desc': 'Is Claude Code installed, and which project folders may it work in.', 'args': {}},
    'claude_code': {'fn': claude_code_run, 'desc': _sn('Have Claude Code (⟨OWNER⟩\'s Claude plan) make code changes in one project folder: reads and edits files only, no shell. Returns its summary.'),
                    'args': _P(folder='full path of the project folder (must be one of the allowed ones)', task='exactly what to change and what done looks like', max_turns='optional, default 30'), 'changes': True},
    'transcribe': {'fn': lambda a, t: trans_queue(a.get('folder'), a.get('library'), by='agent'), 'desc': 'Turn the videos and audio in a folder into text transcripts saved in a library (whisper, in the background).', 'args': _P(folder='full path of a folder or one file', library='library name'), 'changes': True},
    'transcripts_status': {'fn': lambda a, t: trans_state(), 'desc': 'How the transcript queue is doing.', 'args': {}},
    'search_library': {'fn': _at_lib, 'desc': _sn('Search one of ⟨OWNER⟩\'s own libraries (code examples, lore, docs).'), 'args': _P(library='library name', query='a few words')},
    'fw_identify': {'fn': fw_identify, 'desc': 'First look at a firmware file: size, type, entropy, Cortex-M or ESP32 header.', 'args': _P(file='file name in the case folder (leave out if there is only one)')},
    'fw_scan': {'fn': fw_scan, 'desc': 'Find what is packed inside a firmware file and at which offsets.', 'args': _P(file='file name')},
    'fw_strings': {'fn': fw_strings, 'desc': 'Readable text inside the file, with offsets.', 'args': _P(file='file name', find='optional word to look for', min='shortest string, default 6', limit='how many, default 80')},
    'fw_extract': {'fn': fw_extract, 'desc': 'Cut out or unpack one part: gzip/lzma/xz/bzip2 data, a filesystem (needs 7-Zip), a uImage payload, an Intel HEX file, or raw bytes.', 'args': _P(file='file name', offset='where it starts, e.g. 0x40000', size='bytes, optional', kind='auto, raw, gzip, lzma, xz, bzip2, archive, uimage or hex'), 'changes': True},
    'fw_functions': {'fn': fw_functions, 'desc': 'List the functions Ghidra finds (slow the first time: minutes). For a raw image give processor and base.', 'args': _P(file='file name', processor='e.g. ARM:LE:32:Cortex (raw images only)', base='load address, e.g. 0x08000000', find='optional name filter')},
    'fw_decompile': {'fn': fw_decompile, 'desc': 'Decompile one function to C by its address (after fw_functions).', 'args': _P(file='file name', address='e.g. 0x08001234')},
}
for _n in ('cluster_status', 'queue_status', 'services_status', 'storage_status', 'recent_log', 'usage_today'):
    AGENT_TOOLS[_n] = {'fn': (lambda nm: (lambda a, t: call_chat_tool(nm, a, {'full': [], 'chat_id': None}, who=None)))(_n), 'desc': CHAT_TOOLS[_n]['desc'],
                       'args': {k: v.get('description') or '/'.join(v.get('enum', [])) or v.get('type', '') for k, v in CHAT_TOOLS[_n]['params'].items()}}

# ---- the loop
# ---- v47: which model thinks for an agent, and climbing to a stronger one inside a task.
# The ladder: the agent's own PC (runs_on), then the Dell's chat AI, then the free online services (Online mode), then
# Claude (only if the agent's header says "climb_to: claude", in Hybrid mode with a Claude key). A rung that cannot
# answer is skipped on the spot; a CLIMB happens when the model keeps breaking the step format, keeps getting tool
# errors, or asks for it ({"climb": true, "why": ...}). Every climb is written into the task's steps.
def agent_ladder(a):
    rungs = []
    ro = str((a or {}).get('runs_on') or 'dell').strip().lower()
    if ro not in ('dell', 'local', 'here', ''):
        if ro in ('any node', 'node', 'any'): rungs.append(('node', None, 'a free Neuron'))
        else:
            try: nid = node_find(ro)[0]; rungs.append(('node', nid, node_label(nid) or ro))
            except Exception: pass                              # an unknown or missing PC: the Dell does it
    rungs.append(('dell', None, _sn('⟨THEHUB⟩\'s chat AI')))
    ct = (a or {}).get('climb_to') or 'free'
    if ct in ('free', 'claude') and CFG.get('online'): rungs.append(('free', None, 'a free online model'))
    if ct == 'claude' and claude_ready(): rungs.append(('claude', None, 'Claude (%s)' % CLAUDE_MAIN))
    return rungs
def agent_ask(rung, msgs):
    kind, nid, label = rung
    if kind == 'node':
        ans, name, _nid, model = node_chat_once(msgs, nid, max_tokens=1200, timeout=600); return ans, '%s on %s' % (model.split('/')[-1], name)
    if kind == 'dell': return chat_once(msgs, None, None, timeout=600, max_tokens=1200), _sn('⟨THEHUB⟩\'s chat AI')
    if kind == 'free':
        probs = []
        for pr, c in hosted_ready(ROUTES['deep']['order']):
            if pr.get('paid'): continue
            try: return chat_once(msgs, pr, c, timeout=300, max_tokens=1200), '%s (%s)' % (pr['name'], c['model'])
            except RuntimeError as e: probs.append(str(e)[:100])
        raise RuntimeError('no free online model answered: ' + (' | '.join(probs) or 'none has a key'))
    if kind == 'claude': return claude_once(msgs, model=CLAUDE_MAIN, max_tokens=1500, timeout=300), 'Claude (%s)' % CLAUDE_MAIN
    raise RuntimeError('unknown rung %s' % kind)
def agent_llm_at(rungs, i, msgs, say):
    """an answer from rung i, or the next rung up that works. Returns (answer, who, rung index used)."""
    errs = []
    for j in range(i, len(rungs)):
        try:
            ans, who = agent_ask(rungs[j], msgs)
            return ans, who, j
        except Exception as e:
            errs.append('%s: %s' % (rungs[j][2], str(e)[:100])); say('%s could not answer (%s)' % (rungs[j][2], str(e)[:80]))
    raise RuntimeError('No model could answer. ' + ' | '.join(errs))
def agent_llm(msgs, say):
    """one step's answer. Minerva first; if it is down or keeps answering nonsense, a free online one (not in Offline mode)."""
    if DEMO:
        n = sum(1 for m in msgs if m['role'] == 'assistant'); tools = re.findall(r'^- (\w+)\(', msgs[0]['content'], re.M)
        if n == 0 and tools: return json.dumps({'thought': 'Demo: look first.', 'tool': tools[0], 'args': {}}), 'demo'
        if n == 1 and len(tools) > 2: return json.dumps({'thought': 'Demo: one more look.', 'tool': tools[2], 'args': {}}), 'demo'
        return json.dumps({'thought': 'Demo: enough to answer.', 'done': True, 'result': 'Demo result: the job was looked at with %d tool call(s).' % n}), 'demo'
    try: return chat_once(msgs, None, None, timeout=600, max_tokens=1200), 'Minerva'
    except Exception as e:
        say('Minerva did not answer (%s)' % str(e)[:80])
        if not CFG.get('online'): raise RuntimeError('Minerva is not answering and Local-Brain is in Offline mode.')
        return chat_fallback(msgs, True, None, 600)
def agent_system(a, t):
    tl = '\n'.join('- %s(%s): %s' % (n, ', '.join('%s = %s' % kv for kv in AGENT_TOOLS[n]['args'].items()), AGENT_TOOLS[n]['desc']) for n in a['tools'])
    return (_sn('You are "%s", an agent inside Local-Brain, ⟨OWNER⟩\'s home AI cluster. Today is %s.\n\n%s\n\nYour tools:\n%s\n\n'
            'How to answer: reply with ONE JSON object and nothing else.\n'
            'To use a tool: {"thought": "why, in one sentence", "tool": "tool_name", "args": {...}}\n'
            'When finished: {"thought": "...", "done": true, "result": "the full answer for ⟨OWNER⟩, plain words"}\n'
            'One tool per reply. You have at most %d steps. Never make up a tool result.%s%s%s')
            % (a['name'], time.strftime('%A %Y-%m-%d %H:%M'), a['playbook'], tl or '(none)', a['max_steps'],
               ('\nCase folder: %s' % case_path(t)) if t.get('case') else '',
               '\nIf you are stuck (the job is beyond you, or you keep getting it wrong), reply {"climb": true, "why": "..."} and a stronger model takes over the task.' if a.get('climb') else '',
               '\nThis task was allowed by a look-only rule: tools marked as changing something will refuse. Report what should be done instead.' if t.get('look_only') else ''))
def agent_run(tid):
    t = task_get(tid); a = agent_load(t['agent']) if t else None
    if not t or not a: return
    AGENT['running'] = tid; t0 = time.time()
    task_update(tid, status='running', started=time.strftime('%Y-%m-%d %H:%M:%S'), tries=int(t.get('tries') or 0) + 1)
    say = lambda m: alog('  %s: %s' % (tid, m))
    msgs = [{'role': 'system', 'content': agent_system(a, t)}, {'role': 'user', 'content': 'Your task:\n' + t['goal'] + (('\n\nA checker looked at the last try and said: ' + t['fix']) if t.get('fix') else '')}]
    steps = list(t.get('steps') or []) if t.get('fix') else []
    if steps: steps.append({'n': len(steps) + 1, 'thought': 'Trying again after the checker\'s note: ' + t['fix'][:300], 'tool': '', 'args': {}, 'result': '', 'at': now()})
    result, status, bad, who = '', 'failed', 0, ''
    rungs = agent_ladder(a); rung = int(t.get('rung') or 0) if t.get('fix') else 0; tool_errs = 0
    rung = min(rung, len(rungs) - 1)
    def climb(why):
        nonlocal rung, bad, tool_errs
        if not a.get('climb') or rung >= len(rungs) - 1: return False
        rung += 1; bad = 0; tool_errs = 0
        steps.append({'n': len(steps) + 1, 'thought': 'Climbed to %s: %s' % (rungs[rung][2], why), 'tool': '', 'args': {}, 'result': '', 'at': now(), 'by': 'Local-Brain'})
        say('climbed to %s (%s)' % (rungs[rung][2], why)); task_update(tid, steps=steps, rung=rung); return True
    try:
        for n in range(a['max_steps'] + 1):
            if tid in AGENT['stop']: status = 'stopped'; result = 'Stopped by you after %d step(s).' % n; break
            if n == a['max_steps']: msgs.append({'role': 'user', 'content': 'You are out of steps. Reply now with {"done": true, "result": ...} using what you have.'})
            if DEMO: ans, who = agent_llm(msgs, say)
            else: ans, who, rung = agent_llm_at(rungs, rung, msgs, say)
            try: v = find_json(ans, '{')
            except Exception: v = None
            if isinstance(v, dict) and v.get('climb') and not v.get('done'):
                if climb('the model asked for help: ' + str(v.get('why') or '')[:200]):
                    msgs.append({'role': 'user', 'content': 'A stronger model takes over now. Carry on with the task from here.'}); continue
                msgs.append({'role': 'user', 'content': 'There is no stronger model to hand this to. Carry on yourself, or finish with what you have.'}); continue
            if not isinstance(v, dict) or not (v.get('done') or v.get('tool')):
                bad += 1
                if bad == 2 and climb('it broke the step format twice'):
                    msgs.append({'role': 'user', 'content': 'Reply with ONE JSON object: {"thought": ..., "tool": ..., "args": {...}} or {"thought": ..., "done": true, "result": ...}.'}); continue
                if bad >= 3: result = 'The model did not follow the step format three times. Its last answer: ' + str(ans)[:600]; break
                msgs.append({'role': 'assistant', 'content': str(ans)[:1500]}); msgs.append({'role': 'user', 'content': 'That was not one JSON object with "tool" or "done". Reply again with only the JSON.'}); continue
            if v.get('done'):
                result = str(v.get('result') or '').strip() or '(no result text)'; status = 'done'
                steps.append({'n': len(steps) + 1, 'thought': str(v.get('thought') or '')[:600], 'tool': '', 'args': {}, 'result': '', 'at': now(), 'by': who}); break
            name = str(v.get('tool')); args = v.get('args') if isinstance(v.get('args'), dict) else {}
            if name not in a['tools']: res = {'error': 'you do not have a tool called %s. Yours: %s' % (name, ', '.join(a['tools']))}
            elif t.get('look_only') and AGENT_TOOLS[name].get('changes'):
                res = {'error': 'this task was allowed by a look-only standing rule, so %s (which changes something) is not allowed. Finish and say what should be done.' % name}
            else:
                try: res = AGENT_TOOLS[name]['fn'](args, t)
                except Exception as e: res = {'error': str(e)[:300]}
            tool_errs = tool_errs + 1 if isinstance(res, dict) and res.get('error') else 0
            rt = res if isinstance(res, str) else json.dumps(res, default=str)
            if len(rt) > 7000: rt = rt[:7000] + ' ...(cut)'
            steps.append({'n': len(steps) + 1, 'thought': str(v.get('thought') or '')[:600], 'tool': name, 'args': args, 'result': rt[:3000], 'at': now(), 'by': who})
            say('step %d %s %s -> %s' % (len(steps), name, json.dumps(args)[:120], rt[:160].replace('\n', ' ')))
            task_update(tid, steps=steps)
            msgs.append({'role': 'assistant', 'content': json.dumps({'thought': v.get('thought'), 'tool': name, 'args': args})})
            msgs.append({'role': 'user', 'content': 'Result of %s:\n%s' % (name, rt)})
            if tool_errs >= 3 and climb('three tool errors in a row'):
                msgs.append({'role': 'user', 'content': 'A stronger model takes over now: look at the errors above and carry on.'})
            for m in msgs[2:-6]:                                   # keep the prompt small: older results are shortened
                if m['role'] == 'user' and len(m['content']) > 700: m['content'] = m['content'][:700] + ' ...(older result shortened)'
        else: result = result or 'Ran out of steps.'
    except Exception as e:
        result = 'The agent stopped on an error: %s' % str(e)[:300]; plog('agent %s failed: %r' % (tid, e))
    verdict = None
    if status == 'done':
        verdict = goal_outputs_check(t['goal'], t0)          # audit A72: files the goal asks for must really be there, before any checker
    if verdict is None and status == 'done' and a.get('check') and int(task_get(tid).get('tries') or 1) <= 2 and not DEMO:
        try: verdict = agent_check(t, steps, result)
        except Exception as e: plog('agent checker failed: %r' % e)
        if verdict is None: verdict = {'pass': None, 'why': 'Not checked: the checker gave no usable answer.', 'fix': ''}
    kw = dict(status=status, result=result[:8000], steps=steps, secs=round(time.time() - t0), finished=time.strftime('%Y-%m-%d %H:%M:%S'), answered_by=who, fix='', rung=rung,
              climbed=rung > 0 and len(rungs) > 1)
    if verdict is not None:
        kw['check'] = verdict
        if verdict.get('pass') is False and int(task_get(tid).get('tries') or 1) < 2 and verdict.get('fix'):
            kw.update(status='approved', fix=str(verdict.get('fix'))[:600]); say('checker: not passed, trying once more (%s)' % verdict.get('why', '')[:120])
        elif verdict.get('pass') is False:
            kw['status'] = 'failed'; say('checker: not passed, task marked failed (%s)' % verdict.get('why', '')[:120])
    task_update(tid, **kw); AGENT['running'] = None; AGENT['stop'].discard(tid)
    alog('task %s %s in %d s: %s' % (tid, kw['status'], kw['secs'], result[:200].replace('\n', ' ')))
    if t.get('case') and kw['status'] == 'done':                # audit A86: only a result that was not sent back or failed
        try:
            with open(J(case_path(t), 'notes.md'), 'a', encoding='utf-8') as fh: fh.write('\n## Result %s (%s, task %s)\n\n%s\n' % (time.strftime('%Y-%m-%d %H:%M'), a['name'], tid, result[:6000]))
        except OSError: pass
def agent_check(t, steps, result):
    c = agent_load('checker')
    if not c: return None
    did = '\n'.join('%d. %s(%s) -> %s' % (s['n'], s['tool'], json.dumps(s['args'])[:150], s['result'][:1800]) for s in steps if s.get('tool'))[-12000:]
    ans, _ = agent_llm([{'role': 'system', 'content': c['playbook']}, {'role': 'user', 'content': 'GOAL:\n%s\n\nSTEPS TAKEN:\n%s\n\nRESULT:\n%s' % (t['goal'], did or '(no tool was used)', result[:3000])}], lambda m: None)
    v = find_json(ans, '{')
    return {'pass': verdict_pass(v), 'why': str(v.get('why') or '')[:400], 'fix': str(v.get('fix') or '')[:600]} if isinstance(v, dict) else None
def verdict_pass(v):
    """audit A72: a checker's answer passes only when it clearly says true; missing, "false", "no" or anything else is a fail"""
    x = v.get('pass') if isinstance(v, dict) else None
    return x is True or (isinstance(x, str) and x.strip().lower() == 'true')
_OUT_PATH = re.compile(r'[A-Za-z]:[\\/][^\s"\'<>|*?,;]+\.[A-Za-z0-9]{1,6}')
_WRITE_W = re.compile(r'\b(write|writes|writing|wrote|create|creates|make|makes|save|saves|saving|generate|generates|produce|export|output|put|draft)\b', re.I)
_READ_W = re.compile(r'\b(read|reads|from|open|opens|check|look|use|uses|using|in|of|based|about|see|load|loads)\b', re.I)
def goal_outputs_check(goal, t0):
    """audit A72 (the Nov 16 runner case): when the goal asks for a file to be written (C:\\...\\name.ext right after write/create/save/...),
    that file must exist, be written during this task, and parse when it is .json. Returns a failed verdict, or None (nothing to say)."""
    bad = []
    for m in _OUT_PATH.finditer(str(goal or '')):
        before = goal[max(0, m.start() - 60):m.start()]
        w = [x.end() for x in _WRITE_W.finditer(before)]; r = [x.end() for x in _READ_W.finditer(before)]
        if not w or (r and max(r) > max(w)): continue                  # named as something to read or use, not to make
        f = m.group(0).rstrip('.')
        if not os.path.isfile(f): bad.append('%s is not there' % f); continue
        if os.path.getmtime(f) < t0 - 5: bad.append('%s was not written during this task' % f); continue
        if f.lower().endswith('.json'):
            try:
                with open(f, encoding='utf-8-sig') as fh: json.load(fh)
            except (OSError, ValueError) as e: bad.append('%s is not valid JSON (%s)' % (f, str(e)[:80]))
    if not bad: return None
    return {'pass': False, 'why': 'The goal asks for a file that was not made: ' + '; '.join(bad)[:380],
            'fix': 'Write the file(s) the goal names with a tool that can write files. If you have no such tool, say so and stop.'}
def agent_loop():
    agents_seed(); ghidra_scripts_seed(); time.sleep(8)
    with AGENT_LOCK:                                     # a task cut off by a restart goes back to waiting
        ts = tasks_load(); ch = False
        for t in ts:
            if t['status'] == 'running': t['status'] = 'approved'; ch = True
        if ch: tasks_save(ts)
    while True:
        try:
            if CFG.get('agents_on', True):
                with AGENT_LOCK:
                    ss = scheds_load(); due = [s for s in ss if s.get('next', 0) <= time.time()]
                    for s in due:
                        s['next'] = sched_next(s.get('every_min', 0), s.get('at', '')); s['runs'] = s.get('runs', 0) + 1; s['last'] = time.strftime('%Y-%m-%d %H:%M')
                    if due: save_json(AGENT_SCHED, ss)
                for s in due:
                    if not any(t.get('sched') == s['id'] and t['status'] in ('approved', 'running') for t in tasks_load()):
                        k = task_add(s['agent'], s['goal'], s.get('case'), by='schedule', status='approved'); task_update(k['id'], sched=s['id'])
                nxt = next((t for t in tasks_load() if t['status'] == 'approved' and float(t.get('run_at') or 0) <= time.time()), None)
                if nxt: agent_run(nxt['id']); continue
        except Exception as e:
            plog('agent loop error: %r' % e); AGENT['running'] = None
        time.sleep(5)
def agents_state():
    ts = tasks_load()
    return {'on': bool(CFG.get('agents_on', True)), 'running': AGENT['running'],
            'agents': [{k: a[k] for k in ('id', 'name', 'good', 'tools', 'max_steps', 'check', 'text', 'runs_on', 'climb', 'climb_to')} for a in agents_list()],
            'tools': {n: {'desc': x['desc'], 'changes': bool(x.get('changes'))} for n, x in AGENT_TOOLS.items()},
            'tasks': [dict(t, steps_n=len(t.get('steps') or [])) for t in reversed(ts[-80:])], 'schedules': scheds_load(),
            'waiting': sum(1 for t in ts if t['status'] == 'proposed'), 'rules': CFG.get('agent_rules') or [], 'online': bool(CFG.get('online')), 'claude': bool(claude_ready()),
            'ladders': {a['id']: [r[2] for r in agent_ladder(a)] for a in agents_list()},
            'ghidra': bool(ghidra_info()), 'sevenzip': bool(seven_zip()), 'cases': sorted(d for d in os.listdir(CASE_DIR) if os.path.isdir(J(CASE_DIR, d))), 'case_dir': CASE_DIR}
def agents_post(b):
    a = b.get('action')
    if a == 'add':
        if b.get('every_min') or b.get('at'):
            s = sched_add(b.get('agent'), b.get('goal'), b.get('case'), b.get('every_min'), b.get('at'))
            return {'message': 'Scheduled: %s. It runs on its own each time (you allowed it by making it).' % (('every day at ' + s['at']) if s['at'] else 'every %d minutes' % s['every_min'])}
        if b.get('case'): os.makedirs(J(CASE_DIR, case_name(b.get('case'))), exist_ok=True)
        t = task_add(b.get('agent'), b.get('goal'), b.get('case'), status='approved' if b.get('allow') else 'proposed', auto_children=b.get('auto_children'),
                     run_at=time.time() + 60 * max(0, int(b.get('in_min') or 0)))
        return {'message': 'Task added%s.' % (' and allowed' if b.get('allow') else '. Press Allow to let it run'), 'id': t['id']}
    if a in ('allow', 'deny', 'stop', 'delete', 'rerun'):
        t = task_get(b.get('id'))
        if not t: raise RuntimeError('No such task.')
        if a == 'allow' and t['status'] == 'proposed': task_update(t['id'], status='approved'); return {'message': 'Allowed. It runs when the agent is free.'}
        if a == 'deny' and t['status'] in ('proposed', 'approved'): task_update(t['id'], status='denied'); return {'message': 'Denied.'}
        if a == 'stop': AGENT['stop'].add(t['id']); return {'message': 'Stopping after the current step.'}
        if a == 'rerun': task_update(t['id'], status='approved', steps=[], result='', tries=0, fix=''); return {'message': 'Queued to run again.'}
        if a == 'delete':
            if t['status'] == 'running': raise RuntimeError('Stop it first.')
            with AGENT_LOCK: tasks_save([x for x in tasks_load() if x['id'] != t['id']])
            return {'message': 'Removed.'}
        return {'message': 'Nothing to do.'}
    if a == 'allow_all':
        n = 0
        with AGENT_LOCK:
            ts = tasks_load()
            for t in ts:
                if t['status'] == 'proposed': t['status'] = 'approved'; n += 1
            tasks_save(ts)
        return {'message': 'Allowed %d task(s).' % n}
    if a == 'save_agent': return agent_save(b.get('id'), b.get('text'))
    if a == 'rule_add': return rule_add(b)                       # v47
    if a == 'rule_delete':
        CFG['agent_rules'] = [r for r in CFG.get('agent_rules') or [] if r.get('id') != b.get('id')]; save_json(CFG_FILE, CFG)
        alog('standing rule %s removed' % b.get('id')); return {'message': 'Rule removed.'}
    if a == 'sched_delete':
        with AGENT_LOCK: save_json(AGENT_SCHED, [s for s in scheds_load() if s['id'] != b.get('id')])
        return {'message': 'Schedule removed.'}
    if a == 'on': CFG['agents_on'] = bool(b.get('on')); save_json(CFG_FILE, CFG); return {'message': 'Agents %s.' % ('on' if CFG['agents_on'] else 'paused')}
    raise RuntimeError('Unknown agents action.')
CHAT_PROPOSE_AGENTS = ('runner', 'tasker', 'firmware')
def _t_propose(a, ctx):
    """chat tool: the chat AI may put a task in the agents' queue; it always waits for Allow"""
    if not is_owner(): return {'error': _sn('only ⟨ACCOUNT⟩\'s workspace can queue agent tasks')}
    ag = str(a.get('agent') or 'runner').strip().lower()
    if ag not in CHAT_PROPOSE_AGENTS:                   # audit A77: only the agents the tool offers (a "from chat" rule must not start a coder or helper)
        return {'error': 'the chat can only queue tasks for: %s' % ', '.join(CHAT_PROPOSE_AGENTS)}
    t = task_add(ag, a.get('goal'), a.get('case'), by='chat', status='proposed')
    if t['status'] == 'approved':
        return {'queued': t['id'], 'agent': t['agent'], 'note': 'A standing rule allowed it, so it runs as soon as the agent is free%s.' % (' (look-only)' if t.get('look_only') else '')}
    if isinstance(ctx, dict): ctx.setdefault('proposed', []).append(t['id'])      # v47: the chat shows Allow / Deny buttons under the answer
    return {'queued': t['id'], 'agent': t['agent'], 'note': _sn('It waits for ⟨OWNER⟩\'s Allow: buttons appear under this answer and on the Agents page.')}
CHAT_TOOLS['propose_task'] = {'fn': _t_propose, 'desc': _sn('Put a job in the agents\' queue for ⟨OWNER⟩ to allow (agents: runner = do one job on the cluster, tasker = split a big request, firmware = take apart a firmware dump). Use it when he asks you to DO something rather than answer.'),
                              'params': {'agent': {'type': 'string', 'enum': ['runner', 'tasker', 'firmware']}, 'goal': {'type': 'string', 'description': 'exactly what to do'},
                                         'case': {'type': 'string', 'description': 'optional case folder name'}}, 'required': ['goal']}
CHAT_TOOL_SAY['propose_task'] = 'the agents\' queue (adding a task)'
agents_seed()
CHAT_TOOLS['search_reference'] = {'fn': lambda a, ctx: ref_search(a.get('query')), 'desc': 'Search the offline reference library: medicine, survival and repair, water, food, knots, C/C++/Python/PowerShell/CMake/git docs, game-dev Q&A and more. Use it for facts you are not sure of.',
                                  'params': {'query': {'type': 'string', 'description': 'a few words to look for'}}, 'required': ['query']}
CHAT_TOOLS['read_reference'] = {'fn': lambda a, ctx: ref_read(a.get('url'), 3500), 'desc': 'Read one page found by search_reference (give its url).',
                                'params': {'url': {'type': 'string', 'description': 'the url from a search_reference result'}}, 'required': ['url']}
CHAT_TOOLS['make'] = {'fn': lambda a, ctx: make_tool(a, ctx, 'chat'), 'desc': 'Make a video, music or a sound effect on the cluster (the PC that has the model does it: video and music on the AM5, sound effects on the MSI). '
                      'Use it when the user asks you to make, generate or create a clip, song, beat or sound. Short jobs come back with a link; a video is queued and shows on the Studio page.',
                      'params': {'kind': {'type': 'string', 'description': 'video, music or sfx'}, 'prompt': {'type': 'string', 'description': 'for video: what happens, the look and the camera; for music: style tags (genre, instruments, mood, tempo); for sfx: the sound'},
                                 'seconds': {'type': 'number', 'description': 'length: video 1-5, music 10-240, sfx 1-45'}, 'lyrics': {'type': 'string', 'description': 'song lyrics with [verse]/[chorus] tags, or leave out for an instrumental'},
                                 'start': {'type': 'string', 'description': 'video only: full path of a picture under C:\\LocalAI to start the clip from (it animates that picture)'}},
                      'required': ['kind', 'prompt']}
CHAT_TOOL_SAY.update(make='the cluster: making it')
CHAT_TOOL_SAY.update(search_reference='the reference library', read_reference='a reference page')
def ref_books():
    """the books on each reference server, for the Library page"""
    out = []
    for base in (CFG.get('ref_servers') or REF_SERVERS):
        try:
            x = ref_get(base + '/catalog/v2/entries?count=200', 8)
            names = [html_text(t) for t in re.findall(r'(?is)<entry>.*?<title>(.*?)</title>', x)]
            out.append({'server': base, 'up': True, 'books': names})
        except Exception as e: out.append({'server': base, 'up': False, 'error': str(e)[:100], 'books': []})
    return out

def chat_node_id(b):
    pid = str(b.get('preset') or '')
    return b.get('node') or pid[5:].rsplit(':', 1)[0]
def chat_who(b):
    """who will answer this chat message, for cluster_context(): Minerva, a Neuron, or a hosted service (short form)"""
    kind = b.get('kind')
    if kind == 'node': return {'who': chat_node_id(b), 'model': b.get('model')}
    if kind == 'openai':
        try: pr, c = provider(b.get('preset')); return {'hosted': True, 'provider_name': pr.get('name'), 'model': c.get('model')}
        except Exception: return {'hosted': True}
    if kind == 'auto' and CFG.get('online'): return {'hosted': True, 'provider_name': 'a hosted model picked for this message'}
    return {'who': 'local'}                       # llama, offline auto, and the local-first choices (escalate, switchyard)
def chat_engine_ctx(b):
    """the context size (tokens) of whatever answers this message, used to decide how much of the chat is sent as it is"""
    kind = b.get('kind')
    if kind == 'node':
        live = NODES.get(chat_node_id(b)) or {}
        r = node_chat_role(live) if live else None
        try: return int((r or {}).get('ctx') or 16384)
        except (TypeError, ValueError): return 16384
    if kind in ('openai', 'gemini'): return 16384
    return llm_ctx()
def call_chat_tool(name, args, ctx, who='local-brain-chat'):
    """runs one tool. Never raises: a problem comes back as {'error': ...} so the model can carry on."""
    t0 = time.time(); t = CHAT_TOOLS.get(name)
    if isinstance(args, str):
        try: args = json.loads(args or '{}')
        except ValueError: args = None
    if not t: res = {'error': 'there is no tool called %s' % name}
    elif not isinstance(args, dict): res = {'error': 'the arguments were not readable JSON'}
    else:
        try: res = t['fn'](args, ctx)
        except Exception as e: res = {'error': 'the tool failed: %s' % str(e)[:200]}
    text = no_ips(json.dumps(res, default=str))
    if len(text) > 2200: text = text[:2200] + ' ...(cut)'
    if who is None: return text                  # the MCP server logs its own calls
    log_rotate(CALL_LOG, 10)                     # audit A89: tool-calls.jsonl over 10 MB becomes .old
    try:
        with open(CALL_LOG, 'a', encoding='utf-8') as f:
            f.write(json.dumps({'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'server': who, 'tool': name, 'args': args if isinstance(args, dict) else str(args)[:200],
                                'ok': 'error' not in res if isinstance(res, dict) else True, 'secs': round(time.time() - t0, 2), 'result': text[:400]}) + '\n')
    except OSError: pass
    return text


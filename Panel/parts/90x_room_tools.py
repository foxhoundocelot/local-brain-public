# 90x_room_tools.py - Board Room tools (Dec 4 2026): seats that DO things (files, commands, builds, the Local-Brain connectors) and
# ask the owner first, the way Claude Code and Antigravity ask: "Allow once", "Allow for this session" or "Deny".
# Builds on 90s_room.py / 90u_board.py / 90w_room_pull.py (wraps a few of their functions; nothing there is edited).
#
#   - per room: Tools on / off (off by default) and the room's project folder (default Workspace\rooms\<room>).
#   - Claude-plan seats (@claude @fable @opus @sonnet) with Tools on: the claude command as a full agent (its own tools and the
#     connectors of his Claude Code setup) working in the room's folder. Every permission question goes through
#     Tools\room_perm_mcp.py to the panel (POST /api/x/room_perm, this PC + the run token) and waits for his click.
#   - every agy seat (@gemini = Gemini 4 Neon, @carbon, @hydrogen, @orchestrator (alias @gempro), @agy-opus, @agy-sonnet; the
#     level / model of each picked per room) and @gpt (OpenAI Codex, ChatGPT plan): ACP (Agent Client Protocol) over stdio.
#     Gemini CLI sign-in is closed to personal accounts, so the Google seats all go through agy. The agent's session/request_permission is the
#     same ask. With Tools off they still answer, chat only: agy --sandbox / codex read-only, a temp folder, every ask "no".
#   - "for this session" = that seat in that room, until Stop, Pause or a panel restart.
#   - a seat with Tools on keeps its own conversation between turns (it remembers what it did); "New conversation" forgets it.
#   - seats that run on a plan or a hosted service answer side by side (each its own thread); Minerva / Thoth / Eyes still go
#     one at a time. One seat never runs twice at once in the same room.
#   - what each seat is doing right now (its last steps) is shown in the room's status column, not as room lines.
#
#   POST /api/x/room  more actions: tools {on, workdir}, ask_answer {ask, answer: once|session|deny}, stop_seat {seat},
#                     tool_reset {seat|''}                                                                   (owner only)
#   POST /api/x/room_perm   the permission server's question (this PC only, no web page, + the run token); waits for the answer
import secrets as _rt_secrets
CFG.setdefault('room_tools_root', J(ROOT, 'Workspace', 'rooms'))
CFG.setdefault('room_ask_wait', 1800)            # seconds an ask waits for his click; then it is a "no"
CFG.setdefault('room_tool_timeout', 3 * 3600)    # one tool turn may work this long
# npm folder of the codex command (npm install --prefix <folder> @openai/codex). Dec 4 (modular-core): no PC's own path as the
# default any more: panel-config room_agents_dir, else site.json room.agents_dir, else <Root>\agents, else the command on PATH.
def rt_agents_dir(): return CFG.get('room_agents_dir') or site('room.agents_dir') or J(ROOT, 'agents')
# Dec 4: every Antigravity model on his Google AI Pro plan is a seat ("add all the anti grav models that i get with the plan"):
# one seat per model family, the level (low / medium / high / xhigh, or the Orchestrator's base) picked per room in Room options.
# Google turned off Gemini CLI sign-in for personal accounts ("migrate to Antigravity"), so all Google seats run through agy.
# The model names are the ones "agy models" lists; CFG['room_agy_models'] can replace a list when agy adds new ones.
CFG.setdefault('room_agy_models', {
    'gemini':     ['gemini-4-neon-low', 'gemini-4-neon-medium', 'gemini-4-neon-high', 'gemini-4-neon-xhigh'],
    'carbon':     ['gemini-4-carbon-low', 'gemini-4-carbon-medium', 'gemini-4-carbon-high'],
    'hydrogen':   ['gemini-4-hydrogen-low', 'gemini-4-hydrogen-medium', 'gemini-4-hydrogen-high', 'gemini-4-hydrogen-xhigh'],
    'gempro':     ['gemini-pro-orchestrator-neon', 'gemini-pro-orchestrator', 'gemini-pro-orchestrator-argon'],
    'agy-opus':   ['claude-opus-5-5-low', 'claude-opus-5-5-medium', 'claude-opus-5-5-high'],
    'agy-sonnet': ['claude-sonnet-5-5-low', 'claude-sonnet-5-5-medium', 'claude-sonnet-5-5-high']})
RT_AGY_DEFAULT = {'carbon': 'gemini-4-carbon-high', 'hydrogen': 'gemini-4-hydrogen-high', 'gempro': 'gemini-pro-orchestrator-neon'}
RT_AGY_LABEL = {'gemini-pro-orchestrator': 'Orchestrator (Carbon)', 'gemini-pro-orchestrator-neon': 'Orchestrator (Neon)',
                'gemini-pro-orchestrator-argon': 'Orchestrator (Argon)', 'gpt-6-luna': 'GPT-6 Luna', 'gpt-5.6-luna': 'GPT-5.6 Luna'}
CFG.setdefault('room_gpt_model', '')             # '' = the first of room_gpt_models
# Dec 4: @gpt runs on OpenAI's own "codex app-server" (codex 0.174). codex-acp 0.16 (the newest on npm) is too old: it cannot read
# OpenAI's model list ("unknown variant max") and falls back to gpt-5.5, which a ChatGPT account may not use. The models his ChatGPT
# plan lists ("codex debug models", visible ones):
CFG.setdefault('room_gpt_models', ['gpt-6-luna', 'gpt-5.6-luna'])
RT = {'token': _rt_secrets.token_hex(16), 'asks': {}, 'n': 0, 'seat_locks': {}}
RT_LOCK = threading.RLock()
RT_STEPS = 10                                    # steps kept per seat for the status column

_agy_what = ' through agy, on your Google AI plan: when you name it, or in Debate'
ROOM_SEATS['carbon'] = {'name': 'Carbon', 'alias': ('gemini-carbon',), 'paid': False, 'agy': True, 'agy_default': RT_AGY_DEFAULT['carbon'], 'what': 'Gemini 4 Carbon' + _agy_what}
ROOM_SEATS['hydrogen'] = {'name': 'Hydrogen', 'alias': ('gemini-hydrogen',), 'paid': False, 'agy': True, 'agy_default': RT_AGY_DEFAULT['hydrogen'], 'what': 'Gemini 4 Hydrogen' + _agy_what}
ROOM_SEATS['gempro'] = {'name': 'Orchestrator', 'alias': ('orchestrator', 'orch', 'geminipro', 'gemini-pro'), 'paid': False, 'agy': True,
                        'agy_default': RT_AGY_DEFAULT['gempro'], 'what': 'Gemini Orchestrator (sends work to helper agents)' + _agy_what}
ROOM_SEATS['gpt'] = {'name': 'GPT', 'alias': ('openai', 'codex', 'chatgpt'), 'paid': True, 'acp': 'codex',
                     'what': 'OpenAI Codex on your ChatGPT plan: only when you name it'}
# module-level names here are all _rt_* : every part shares one namespace, and a plain _s once replaced 70_nodes.py's _s() helper
# (Dec 4: the node door failed on every check-in after the restart)
_rt_order = [s for s in ROOM_ORDER if s not in ('carbon', 'hydrogen', 'gempro', 'gpt')]
_rt_at = _rt_order.index('gemini') + 1 if 'gemini' in _rt_order else len(_rt_order)
ROOM_ORDER = tuple(_rt_order[:_rt_at] + ['carbon', 'hydrogen', 'gempro'] + _rt_order[_rt_at:] + ['gpt'])
for _rt_seat in ('carbon', 'hydrogen', 'gempro', 'gpt'):
    for _rt_h in (_rt_seat,) + ROOM_SEATS[_rt_seat]['alias']: ROOM_HANDLE[_rt_h] = _rt_seat
ROOM_FAKE = re.compile(r'(?im)(?<=\n)[ \t]*\[(?:%s)\]' % '|'.join(re.escape(x) for x in [OWNER_ID, owner_name()] + [v['name'] for v in ROOM_SEATS.values()]))


# ----------------------------------------------------------------------------- which seat, which command
def rt_acp_seat(seat): return bool(ROOM_SEATS.get(seat, {}).get('acp'))
def rt_tool_seat(seat): return seat in ROOM_SEATS and (room_cli(seat) or rt_acp_seat(seat) or room_agy(seat))
def rt_uses_tools(R, seat):
    """does this turn run the seat as an agent? @gpt always (chat only when Tools are off); the Claude-plan and agy seats with
    Tools on (with Tools off they keep the tighter chat-only paths of 90s: claude with no tools, agy in plan mode)"""
    return rt_acp_seat(seat) or (bool(R.get('tools')) and (room_cli(seat) or room_agy(seat)))


def rt_bin(name):
    """a command from the agents folder on D: (npm install --prefix D:\\Tools\\agents), else from PATH"""
    p = J(rt_agents_dir(), 'node_modules', '.bin', name + ('.cmd' if WIN else ''))
    return p if os.path.isfile(p) else shutil.which(name)


def rt_acp_cmd(R, seat, tools_on):
    """the ACP command line for a seat, or None when its program is not installed"""
    S = ROOM_SEATS[seat]
    if S.get('acp') == 'gemini':
        b = rt_bin('gemini')
        if not b: return None
        cmd = [b, '--acp']
        if CFG.get('room_gempro_model'): cmd += ['-m', str(CFG['room_gempro_model'])]
        if not tools_on: cmd += ['--approval-mode', 'plan']                 # read only, besides every ask being a "no"
        return cmd
    if S.get('acp') == 'codex':
        b = rt_bin('codex')
        return [b, 'app-server'] if b else None
    if room_agy(seat):
        a = agy_path()
        if not a: return None
        cmd = [a, 'acp']
        if not tools_on: cmd += ['--sandbox']                       # chat only: terminal limits on top of every ask being a "no"
        pics = room_pics(R)
        if pics: cmd += ['--add-dir', room_att_dir(R['id'])]
        return cmd
    return None


def rt_agy_list(seat):
    if seat == 'gpt': return list(CFG.get('room_gpt_models') or [])
    return list((CFG.get('room_agy_models') or {}).get(seat) or [])
def rt_pick_seat(s): return room_agy(s) or s == 'gpt'                 # seats with a model picker in the room
def rt_agy_model(R, seat):
    """the model of a seat in this room: his pick (right column), else the seat's default (Gemini: the room's high / medium)"""
    m = str(((R or {}).get('agy_models') or {}).get(seat) or '')
    if m and m in rt_agy_list(seat): return m
    if seat == 'gpt': return str(CFG.get('room_gpt_model') or '') or (rt_agy_list('gpt') or [''])[0]
    if seat == 'gemini': return str(CFG.get('room_agy_model') or '') or 'gemini-4-neon-%s' % ((R or {}).get('gem') or 'high')
    return ROOM_SEATS[seat].get('agy_default') or ''


def rt_agy_label(m):
    """"gemini-4-neon-high" -> "Gemini 4 Neon (High)", as agy and the Antigravity app name them"""
    if m in RT_AGY_LABEL: return RT_AGY_LABEL[m]
    for pre, fam in (('gemini-4-', 'Gemini 4 '), ('claude-opus-5-5-', 'Claude Opus 5.5 '), ('claude-sonnet-5-5-', 'Claude Sonnet 5.5 ')):
        if m.startswith(pre):
            parts = m[len(pre):].split('-')
            lvl = 'XHigh' if parts[-1] == 'xhigh' else parts[-1].title()
            name = ' '.join(p.title() for p in parts[:-1])
            return '%s%s(%s)' % (fam, name + ' ' if name else '', lvl)
    return m


for _rt_seat in ('agy-opus', 'agy-sonnet'):                                 # their fixed model becomes the default of the per-room pick
    if 'agy_model' in ROOM_SEATS[_rt_seat]: ROOM_SEATS[_rt_seat]['agy_default'] = ROOM_SEATS[_rt_seat].pop('agy_model')
_RT_TL = threading.local()
_rt_gem_model_before = room_gem_model
def room_gem_model(R):
    """90s asks this for an agy seat's model (chat-only path, room_agy_ask): the seat it is asking for is in _RT_TL"""
    return rt_agy_model(R, getattr(_RT_TL, 'seat', None) or 'gemini')


_rt_agy_ask_before = room_agy_ask
def room_agy_ask(msgs, seat='gemini', R=None):
    """the chat-only agy turn (plan mode, sandbox; Tools off) on the model he picked for this seat in this room"""
    _RT_TL.seat = seat
    try: return _rt_agy_ask_before(msgs, seat, R)
    finally: _RT_TL.seat = None


def rt_acp_model(R, seat):
    if room_agy(seat): return rt_agy_model(R, seat)
    return ''                                                       # codex: chosen on the command line


# ----------------------------------------------------------------------------- the room's extra state (saved in its meta file)
_rt_room_get_before = room_get
def room_get(rid):
    R = _rt_room_get_before(rid)
    if 'tools' not in R:
        m = load_json(room_meta_path(R['id']), {})
        if not isinstance(m, dict): m = {}
        with ROOM_LOCK:
            R.setdefault('tools', m.get('tools') is True)
            R.setdefault('workdir', str(m.get('workdir') or ''))
            am = {k: str(v) for k, v in (m.get('agy_models') or {}).items() if k in ROOM_SEATS} if isinstance(m.get('agy_models'), dict) else {}
            if m.get('gempro_model') and 'gempro' not in am: am['gempro'] = str(m['gempro_model'])      # the first Dec 4 build saved it here
            R.setdefault('agy_models', am)
            R.setdefault('tool_sids', {k: str(v) for k, v in (m.get('tool_sids') or {}).items() if k in ROOM_SEATS} if isinstance(m.get('tool_sids'), dict) else {})
            R.setdefault('grants', {}); R.setdefault('procs', {}); R.setdefault('steps', {}); R.setdefault('running', [])
    return R


_rt_save_before = room_save_meta
def room_save_meta(R):
    _rt_save_before(R)
    if 'tools' not in R: return
    try:
        m = load_json(room_meta_path(R['id']), {})
        if isinstance(m, dict):
            m.update(tools=bool(R.get('tools')), workdir=str(R.get('workdir') or ''), tool_sids=dict(R.get('tool_sids') or {}),
                     agy_models=dict(R.get('agy_models') or {}))
            m.pop('gempro_model', None)
            save_json(room_meta_path(R['id']), m)
    except OSError: pass


def rt_workdir(R):
    w = str(R.get('workdir') or '') or J(CFG.get('room_tools_root') or J(ROOT, 'Workspace', 'rooms'), R['id'])
    os.makedirs(w, exist_ok=True)
    return w


def rt_workdir_ok(p):
    """a room's project folder: any existing folder except the Keys folder"""
    p = os.path.abspath(str(p or '').strip().strip('"'))
    low = os.path.normcase(os.path.realpath(p))
    if not os.path.isdir(p): raise ValueError('That folder does not exist: %s' % p)
    if os.path.normcase(J(ROOT, 'Keys')) in (low, os.path.dirname(low)) or '\\keys\\' in low + '\\': raise ValueError('Not the Keys folder.')
    return p


def rt_step(R, seat, text):
    with ROOM_LOCK:
        L = R.setdefault('steps', {}).setdefault(seat, [])
        L.append({'t': time.strftime('%H:%M:%S'), 'text': str(text)[:220]})
        del L[:-RT_STEPS]


def rt_short(t, n=160):
    t = re.sub(r'\s+', ' ', str(t or '')).strip()
    return t if len(t) <= n else t[:n - 3] + '...'


# ----------------------------------------------------------------------------- asks: Allow once / for this session / Deny
RT_CMD_TOOLS = ('bash', 'powershell', 'execute', 'run_command', 'run_shell_command', 'shell', 'exec', 'exec_command')
def rt_key(tool, what, kind):
    """what "for this session" covers: a command = the same program (git, npm, python...); a file = the same folder; else the tool"""
    t = str(tool or 'tool')
    w = str(what or '').strip()
    if kind == 'cmd':
        # a shell wrapper (Codex runs everything as powershell.exe -Command "..."): the program INSIDE it counts, else
        # "for this session" on one command would allow every command
        for _ in range(3):
            x = re.match(r'^\s*"?[^"\s]*?(?:powershell|pwsh|cmd|bash|sh)(?:\.exe)?"?\s+(?:-NoProfile\s+|-NoLogo\s+|-NonInteractive\s+)*(?:-Command|-c|/c|/s /c)\s+(.*)$', w, re.I | re.S)
            if not x: break
            w = x.group(1).strip().strip('"\'').strip()
        first = re.split(r'[\s;|&]+', w)[0].strip('"\'') if w else ''
        return '%s:%s' % (t, os.path.basename(first).lower())
    if kind == 'file' and w: return '%s:%s' % (t, os.path.normcase(os.path.dirname(os.path.abspath(w))))
    return t


def rt_ask(R, seat, tool, what, kind, where=''):
    """(allowed?, why) - waits for his click in the Board Room. Tools off = "no" at once."""
    name = ROOM_SEATS[seat]['name']
    key = rt_key(tool, what, kind)
    with ROOM_LOCK:
        if key in (R.get('grants') or {}).get(seat, []):
            rt_step(R, seat, 'allowed (this session): %s %s' % (tool, rt_short(what, 100)))
            return True, 'session'
    if not R.get('tools'):
        rt_step(R, seat, 'refused (Tools off): %s %s' % (tool, rt_short(what, 100)))
        return False, 'Tools are off in this Board Room: you can only talk here. Do not try another way; answer in words.'
    with RT_LOCK:
        RT['n'] += 1
        A = {'id': 'a%d' % RT['n'], 'room': R['id'], 'seat': seat, 'name': name, 'tool': str(tool)[:80], 'what': str(what)[:2000],
             'where': str(where or '')[:300], 'kind': kind, 'key': key, 'ts': time.strftime('%H:%M:%S'), 'ev': threading.Event(), 'answer': None}
        RT['asks'][A['id']] = A
    rt_step(R, seat, 'asking you: %s %s' % (tool, rt_short(what, 100)))
    A['ev'].wait(float(CFG.get('room_ask_wait') or 1800))
    with RT_LOCK: RT['asks'].pop(A['id'], None)
    ans = A['answer']
    if ans == 'session':
        with ROOM_LOCK:
            g = R.setdefault('grants', {}).setdefault(seat, [])
            if key not in g: g.append(key)
    if ans in ('once', 'session'):
        rt_step(R, seat, 'you allowed%s: %s %s' % (' (this session)' if ans == 'session' else ' once', tool, rt_short(what, 100)))
        return True, ans
    why = {'deny': '%s said no.' % owner_name(), 'stop': '%s stopped this seat.' % owner_name()}.get(ans, '%s did not answer in time, so it is a no.' % owner_name())
    rt_step(R, seat, 'refused: %s %s' % (tool, rt_short(what, 100)))
    if ans == 'deny': room_note(R, '%s: you said no to %s (%s).' % (name, tool, rt_short(what, 120)))
    return False, why + ' Do not try a way around it; carry on without it or ask him in your answer.'


def rt_asks_end(R, seat=None, answer='stop'):
    with RT_LOCK:
        for A in list(RT['asks'].values()):
            if A['room'] == R['id'] and (seat is None or A['seat'] == seat) and A['answer'] is None:
                A['answer'] = answer; A['ev'].set()


def rt_asks_view(rid=None):
    with RT_LOCK:
        return [{k: A[k] for k in ('id', 'room', 'seat', 'name', 'tool', 'what', 'where', 'kind', 'ts')}
                for A in RT['asks'].values() if A['answer'] is None and (rid is None or A['room'] == rid)]


def rt_claude_what(tool, inp):
    inp = inp if isinstance(inp, dict) else {}
    if str(tool).lower() in RT_CMD_TOOLS: return str(inp.get('command') or ''), 'cmd'
    for k in ('file_path', 'notebook_path', 'path'):
        if inp.get(k): return str(inp[k]), 'file'
    if inp.get('url'): return str(inp['url']), 'other'
    return json.dumps(inp, ensure_ascii=False)[:800], 'other'


def rt_acp_what(tc):
    """(what, kind, tool name) from an ACP toolCall"""
    tc = tc if isinstance(tc, dict) else {}
    raw = tc.get('rawInput') or tc.get('args') or {}
    raw = raw if isinstance(raw, dict) else {}
    tool = str(tc.get('name') or tc.get('kind') or 'tool')
    for k in ('CommandLine', 'command', 'cmd'):
        v = raw.get(k)
        if v: return (' '.join(v) if isinstance(v, list) else str(v)), 'cmd', tool
    for k in ('Path', 'path', 'file_path', 'TargetFile', 'AbsolutePath', 'filePath'):
        if raw.get(k): return str(raw[k]), 'file', tool
    locs = tc.get('locations') or []
    if locs and isinstance(locs[0], dict) and locs[0].get('path'): return str(locs[0]['path']), 'file', tool
    if tc.get('kind') == 'execute': return str(tc.get('title') or ''), 'cmd', tool
    return (str(tc.get('title') or '') or json.dumps(raw, ensure_ascii=False)[:800]), 'other', tool


def rt_perm_api(h, b):
    """POST /api/x/room_perm from Tools\\room_perm_mcp.py: a program on this PC with this run's token, never a web page"""
    if (not _is_loop(h.client_address[0]) or getattr(h, '_nui', None) or h.headers.get('Origin') is not None
            or h.headers.get('Sec-Fetch-Site') is not None):
        raise PermissionError('Only the room\'s own permission helper on this PC can ask here.')
    b = b or {}
    if not _rt_secrets.compare_digest(str(b.get('token') or ''), RT['token']): raise PermissionError('Wrong token.')
    rid, seat = room_id_ok(b.get('room')), str(b.get('seat') or '')
    R = ROOMS.get(rid)
    if not R or seat not in ROOM_SEATS: return {'behavior': 'deny', 'message': 'No such Board Room seat.'}
    with ROOM_LOCK: P = (R.get('procs') or {}).get(seat)
    if not P or P.get('run') != b.get('run'): return {'behavior': 'deny', 'message': 'This run was stopped.'}
    tool, inp = str(b.get('tool_name') or 'tool'), b.get('input') or {}
    what, kind = rt_claude_what(tool, inp)
    ok, why = rt_ask(R, seat, tool, what, kind, where=P.get('cwd', ''))
    return {'behavior': 'allow', 'updatedInput': inp} if ok else {'behavior': 'deny', 'message': why}


# ----------------------------------------------------------------------------- running and stopping a seat's program
def rt_proc_set(R, seat, p, run, cwd):
    with ROOM_LOCK: R.setdefault('procs', {})[seat] = {'p': p, 'run': run, 'cwd': cwd, 'since': time.time(), 'stopped': False}


def rt_kill_tree(p):
    try:
        if WIN: subprocess.run(['taskkill', '/T', '/F', '/PID', str(p.pid)], capture_output=True, creationflags=NOWIN, timeout=20)
        else: p.kill()
    except Exception:
        try: p.kill()
        except Exception: pass


def rt_stop_seat(R, seat):
    """Stop one seat: its asks are answered "no", its program is ended, its "for this session" permissions are forgotten"""
    rt_asks_end(R, seat)
    with ROOM_LOCK:
        P = (R.get('procs') or {}).get(seat)
        if P: P['stopped'] = True
        (R.get('grants') or {}).pop(seat, None)
    if P and P['p'].poll() is None: rt_kill_tree(P['p'])


_rt_stop_before = room_stop
def room_stop(R, why):
    _rt_stop_before(R, why)
    for s in list((R.get('procs') or {}).keys()): rt_stop_seat(R, s)
    rt_asks_end(R)
    with ROOM_LOCK: R['grants'] = {}


def rt_reader_err(p, sink):
    try:
        for ln in p.stderr: sink.append(ln.rstrip()[:300]); del sink[:-40]
    except Exception: pass


def rt_since(R, seat):
    """the room lines since this seat last spoke (for a seat that keeps its own conversation)"""
    name = lambda w: owner_name() if w == OWNER_ID else 'Room' if w == 'room' else ROOM_SEATS.get(w, {}).get('name', w)
    with ROOM_LOCK:
        L = [x for x in R['lines'] if x['from'] != 'room' or x.get('pic') or x.get('doc')]
        last = max([i for i, x in enumerate(L) if x['from'] == seat] or [-1])
        L = L[last + 1:][-ROOM_KEEP:]
    talk = '\n'.join('[%s] %s%s' % (name(x['from']), str(x['text'])[:6000], (' (attached: %s)' % ', '.join(x['files'])) if x.get('files') else '') for x in L)
    return (talk or '(nothing new in the room)') + '\n\nYour turn, %s.' % ROOM_SEATS[seat]['name']


def rt_sys(R, seat, work, tools_on):
    """the room's words for a seat that runs as an agent (its own agent prompt stays; this is added to it)"""
    me = ROOM_SEATS[seat]['name']
    others = ', '.join('%s (@%s)' % (ROOM_SEATS[s]['name'], s) for s in ROOM_ORDER if s != seat and s in R['checked'])
    t = ('You are %s, one seat in a Board Room (a group chat) inside Local-Brain, the control panel of ⟨OWNER⟩\'s home AI cluster. In the room: '
         '⟨OWNER⟩ (the human owner)%s. Room lines look like "[Name] text". Answer as yourself only, without a "[%s]" prefix, in plain short '
         'sentences, and never write lines for anyone else. Tag another seat with its @handle only when it should do something.' % (me, (' and ' + others) if others else '', me))
    if tools_on:
        t += (' TOOLS ARE ON in this room: you work like a coding agent on the hub PC (Windows, %s%s). Your working folder is '
              '%s. ⟨OWNER⟩ is asked before anything that needs permission; if the answer is no, do not try a way around it. House rules: never open '
              '%s or Panel\\panel-config.json, Panel\\remote.json, Panel\\nodes.json; never change NVIDIA drivers; never restart '
              'Local-Brain, ComfyUI or the chat AI yourself%s. When you finish, write your answer for the room: what you did, what you '
              'checked, what is still open.' % (hub_name(), (' (%s)' % site('hub.host')) if site('hub.host') else '', work, J(ROOT, 'Keys'),
              # Dec 4 (modular-core): the cluster rules only where there is a cluster with the Callosum board (studio)
              '; check the Callosum board (local-brain connector, callosum_board) before using a cluster PC or GPU; one big model on the '
              '⟨PIC⟩ card at a time' if style_at_least('studio') else ''))
        if ROOM_SEATS[seat].get('acp') == 'codex':
            t += (' Your sandbox shows as read-only (Windows): that is expected here. To write files or run commands, just run them and '
                  'request approval (escalated permissions); Local-Brain asks ⟨OWNER⟩ for each one. Do not give up because the workspace is read-only.')
    else:
        t += ' Tools are off in this room: you only talk. Do not run tools, read or change files, or start jobs; anything you try is refused.'
    pics = room_pics(R)
    if pics: t += ' ⟨OWNER⟩ attached pictures; look at them before you answer: ' + ', '.join(pics)
    if R.get('brief'): t += ' This room is "%s": %s' % (R.get('name') or R['id'], R['brief'])
    if (R.get('roles') or {}).get(seat): t += ' Your role in this room: %s.' % R['roles'][seat].rstrip('.')
    return _sn(t)                                     # ⟨OWNER⟩ / ⟨PIC⟩ from site.json


# ----------------------------------------------------------------------------- Claude-plan seats as agents (the claude command)
def rt_claude_turn(R, seat):
    S = ROOM_SEATS[seat]
    may_go_online(S['name'])
    exe = claude_code_exe()
    if not exe: raise RuntimeError('The claude command was not found.')
    work = rt_workdir(R)
    run = _rt_secrets.token_hex(6)
    cfgp = J(tempfile.gettempdir(), 'lb-room-perm-%s-%s.json' % (R['id'], seat))
    save_json(cfgp, {'mcpServers': {'lbperm': {'command': sys.executable, 'args': [os.path.normpath(J(HERE, '..', 'Tools', 'room_perm_mcp.py'))],
                     'env': {'LB_PANEL': 'http://127.0.0.1:%d' % PORT, 'LB_ROOM_TOKEN': RT['token'], 'LB_ROOM': R['id'], 'LB_SEAT': seat,
                             'LB_RUN': run, 'LB_ASK_WAIT': str(int(CFG.get('room_ask_wait') or 1800))}}}})
    model = S.get('cli') or str(CFG.get('room_claude_model') or '')
    sid = (R.get('tool_sids') or {}).get(seat)
    env = {k: v for k, v in os.environ.items() if not (k.startswith('CLAUDE_CODE_') or k in ('CLAUDECODE', 'ANTHROPIC_BASE_URL'))}
    env['MCP_TOOL_TIMEOUT'] = str((int(CFG.get('room_ask_wait') or 1800) + 120) * 1000)       # an ask may wait for his click
    for attempt in (1, 2):
        args = [exe, '-p', '--output-format', 'stream-json', '--verbose', '--append-system-prompt', rt_sys(R, seat, work, True)[:20000],
                '--mcp-config', cfgp, '--permission-prompt-tool', 'mcp__lbperm__ask', '--permission-mode', 'default']
        if model: args += ['--model', model]
        if room_pics(R): args += ['--add-dir', room_att_dir(R['id'])]
        if sid: args += ['--resume', sid]
        talk = rt_since(R, seat) if sid else room_prompt(R, seat)[1]['content']
        p = subprocess.Popen(args, cwd=work, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             encoding='utf-8', errors='replace', creationflags=NOWIN, env=env)
        rt_proc_set(R, seat, p, run, work)
        err = []
        threading.Thread(target=rt_reader_err, args=(p, err), daemon=True).start()
        killer = threading.Timer(float(CFG.get('room_tool_timeout') or 10800), rt_kill_tree, args=(p,)); killer.daemon = True; killer.start()
        rt_step(R, seat, 'started in %s%s' % (work, ' (same conversation)' if sid else ''))
        res = None
        try:
            p.stdin.write(talk); p.stdin.close()
            for ln in p.stdout:
                try: d = json.loads(ln)
                except ValueError: continue
                if d.get('type') == 'assistant':
                    for c in (d.get('message') or {}).get('content') or []:
                        if c.get('type') == 'tool_use':
                            what, _k = rt_claude_what(c.get('name'), c.get('input'))
                            rt_step(R, seat, '%s %s' % (c.get('name'), rt_short(what, 140)))
                elif d.get('type') == 'result': res = d
            p.wait()
        finally:
            killer.cancel()
            with ROOM_LOCK:
                P = (R.get('procs') or {}).get(seat)
                stopped = bool(P and P.get('stopped'))
                if P and P.get('run') == run: R['procs'].pop(seat, None)
        if stopped: raise RuntimeError('stopped by you.')
        if res and res.get('session_id'):
            with ROOM_LOCK: R.setdefault('tool_sids', {})[seat] = str(res['session_id'])
            room_save_meta(R)
        if not res and sid and attempt == 1 and any('conversation' in e.lower() or 'session' in e.lower() for e in err):
            with ROOM_LOCK: R.setdefault('tool_sids', {}).pop(seat, None)        # the old conversation is gone: start a new one
            sid = None; continue
        break
    try: os.remove(cfgp)
    except OSError: pass
    if not res or res.get('is_error') or not res.get('result'):
        why = (res or {}).get('result') or (res or {}).get('subtype') or ' / '.join(err[-3:]) or 'no answer'
        raise RuntimeError('claude: %s' % rt_short(why, 300))
    rt_step(R, seat, 'done')
    u = res.get('usage') or {}
    return str(res['result']), int(u.get('input_tokens') or 0) + int(u.get('output_tokens') or 0)


# ----------------------------------------------------------------------------- ACP seats (agy, Gemini CLI, Codex)
def rt_acp_turn(R, seat):
    S = ROOM_SEATS[seat]
    may_go_online(S['name'])
    tools_on = bool(R.get('tools'))
    cmd = rt_acp_cmd(R, seat, tools_on)
    if not cmd: raise RuntimeError('%s is not installed on this PC.' % S['name'])
    work = rt_workdir(R) if tools_on else J(tempfile.gettempdir(), 'lb-room-acp-%s' % seat)
    os.makedirs(work, exist_ok=True)
    run = _rt_secrets.token_hex(6)
    p = subprocess.Popen(cmd, cwd=work, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         encoding='utf-8', errors='replace', creationflags=NOWIN, bufsize=1)
    rt_proc_set(R, seat, p, run, work)
    err = []
    threading.Thread(target=rt_reader_err, args=(p, err), daemon=True).start()
    st = {'n': 0, 'waits': {}, 'text': [], 'loading': False}
    wlock = threading.Lock()

    def send(o):
        with wlock:
            p.stdin.write(json.dumps(o) + '\n'); p.stdin.flush()

    def call(method, params, timeout):
        with wlock: st['n'] += 1; i = st['n']
        ev = threading.Event(); st['waits'][i] = [ev, None]
        send({'jsonrpc': '2.0', 'id': i, 'method': method, 'params': params})
        if not ev.wait(timeout): st['waits'].pop(i, None); raise RuntimeError('%s: no answer to %s.' % (S['name'], method))
        m = st['waits'].pop(i)[1]
        if m is None: raise RuntimeError('%s stopped.' % S['name'])
        if 'error' in m:
            e = m['error'] or {}
            raise RuntimeError('%s: %s' % (S['name'], rt_short((e.get('data') or {}).get('message') or e.get('message') or e, 300)))
        return m.get('result') or {}

    def on_perm(m):
        try:
            prm = m.get('params') or {}
            what, kind, tool = rt_acp_what(prm.get('toolCall'))
            ok, why = rt_ask(R, seat, tool, what, kind, where=work)
            opts = prm.get('options') or []
            want = ('allow_once', 'allow_always') if ok else ('reject_once', 'reject_always')
            pick = next((o for k in want for o in opts if o.get('kind') == k), None)
            out = {'outcome': {'outcome': 'selected', 'optionId': pick['optionId']}} if pick else {'outcome': {'outcome': 'cancelled'}}
            send({'jsonrpc': '2.0', 'id': m['id'], 'result': out})
        except Exception as e: plog('Board Room: %s permission answer failed: %s' % (S['name'], e))

    def reader():
        try:
            for ln in p.stdout:
                try: m = json.loads(ln)
                except ValueError: continue
                if 'id' in m and ('result' in m or 'error' in m) and 'method' not in m:
                    w = st['waits'].get(m['id'])
                    if w: w[1] = m; w[0].set()
                    continue
                meth = m.get('method')
                if meth == 'session/update':
                    u = (m.get('params') or {}).get('update') or {}
                    k = u.get('sessionUpdate')
                    if st['loading']: continue                                  # the old conversation played back
                    if k == 'agent_message_chunk':
                        c = u.get('content') or {}
                        if c.get('type') == 'text': st['text'].append(str(c.get('text') or ''))
                    elif k == 'tool_call':
                        what, _k, tool = rt_acp_what(u)
                        rt_step(R, seat, '%s %s' % (u.get('title') or tool, rt_short(what, 140) if what != u.get('title') else ''))
                elif meth == 'session/request_permission':
                    threading.Thread(target=on_perm, args=(m,), daemon=True).start()
                elif 'id' in m:                                                 # fs / terminal requests: this room offers none
                    send({'jsonrpc': '2.0', 'id': m['id'], 'error': {'code': -32601, 'message': 'Not offered by Local-Brain.'}})
        except Exception: pass
        finally:
            for w in list(st['waits'].values()): w[0].set()

    threading.Thread(target=reader, daemon=True).start()
    killer = threading.Timer(float(CFG.get('room_tool_timeout') or 10800), rt_kill_tree, args=(p,)); killer.daemon = True; killer.start()
    tok = 0
    try:
        init = call('initialize', {'protocolVersion': 1, 'clientCapabilities': {'fs': {'readTextFile': False, 'writeTextFile': False}, 'terminal': False}}, 90)
        caps = init.get('agentCapabilities') or {}
        sid = (R.get('tool_sids') or {}).get(seat) if tools_on else None
        if sid and caps.get('loadSession'):
            st['loading'] = True
            try: call('session/load', {'sessionId': sid, 'cwd': work, 'mcpServers': []}, 180)
            except RuntimeError: sid = None
            st['loading'] = False
        else: sid = None
        if not sid:
            try: sid = call('session/new', {'cwd': work, 'mcpServers': []}, 180).get('sessionId')
            except RuntimeError as e:
                low = str(e).lower()
                if any(w in low for w in ('auth', 'login', 'log in', 'sign in', 'signed in', 'credential', 'api key')):
                    bat = {'codex': 'Room-OpenAI-Login.bat'}.get(S.get('acp'))
                    raise RuntimeError('%s is not signed in%s (%s).' % (S['name'], (': double-click Tools\\%s once' % bat) if bat else '', rt_short(e, 160)))
                raise
            text = room_prompt(R, seat)[1]['content']
        else: text = rt_since(R, seat)
        model = rt_acp_model(R, seat)
        if model:
            try: call('session/set_model', {'sessionId': sid, 'modelId': model}, 30)
            except RuntimeError as e: rt_step(R, seat, 'model %s not set (%s)' % (model, rt_short(e, 80)))
        rt_step(R, seat, 'started in %s%s' % (work, '' if tools_on else ' (chat only)'))
        prompt = rt_sys(R, seat, work, tools_on) + '\n\n' + text
        r = call('session/prompt', {'sessionId': sid, 'prompt': [{'type': 'text', 'text': prompt}]}, float(CFG.get('room_tool_timeout') or 10800))
        u = r.get('usage') or {}
        tok = int(u.get('totalTokens') or u.get('total_tokens') or 0)
        if tools_on:
            with ROOM_LOCK: R.setdefault('tool_sids', {})[seat] = str(sid)
            room_save_meta(R)
    except RuntimeError:
        with ROOM_LOCK: P = (R.get('procs') or {}).get(seat)
        if P and P.get('stopped'): raise RuntimeError('stopped by you.')
        raise                                                           # its own message (the agent's error), not the log lines
    finally:
        killer.cancel()
        try: p.stdin.close()
        except Exception: pass
        if p.poll() is None: rt_kill_tree(p)
        with ROOM_LOCK:
            P = (R.get('procs') or {}).get(seat)
            if P and P.get('run') == run: R['procs'].pop(seat, None)
    rt_step(R, seat, 'done')
    return ''.join(st['text']).strip(), tok


# ----------------------------------------------------------------------------- @gpt: OpenAI's "codex app-server" (JSON-RPC over stdio)
def rt_codex_turn(R, seat):
    """one @gpt turn. Tools on: the room folder, read-only sandbox (all codex has on Windows) + approval "on-request": every write and every command that is
    not plainly read-only is asked for and comes to the owner as an ask (item/commandExecution|fileChange/requestApproval). Tools off: a temp folder,
    read-only, approval "never" (nothing can ask, nothing can write). The thread is resumed next turn when Tools are on."""
    S = ROOM_SEATS[seat]
    may_go_online(S['name'])
    tools_on = bool(R.get('tools'))
    cmd = rt_acp_cmd(R, seat, tools_on)
    if not cmd: raise RuntimeError('%s is not installed on this PC (D:\\Tools\\agents).' % S['name'])
    work = rt_workdir(R) if tools_on else J(tempfile.gettempdir(), 'lb-room-acp-%s' % seat)
    os.makedirs(work, exist_ok=True)
    run = _rt_secrets.token_hex(6)
    p = subprocess.Popen(cmd, cwd=work, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         encoding='utf-8', errors='replace', creationflags=NOWIN, bufsize=1)
    rt_proc_set(R, seat, p, run, work)
    err = []
    threading.Thread(target=rt_reader_err, args=(p, err), daemon=True).start()
    st = {'n': 0, 'waits': {}, 'text': [], 'msgs': {}, 'order': [], 'files': {}, 'done': threading.Event(), 'turn': None, 'tok': 0, 'error': ''}
    wlock = threading.Lock()

    def send(o):
        with wlock:
            p.stdin.write(json.dumps(o) + '\n'); p.stdin.flush()

    def call(method, params, timeout):
        with wlock: st['n'] += 1; i = st['n']
        ev = threading.Event(); st['waits'][i] = [ev, None]
        send({'jsonrpc': '2.0', 'id': i, 'method': method, 'params': params})
        if not ev.wait(timeout): st['waits'].pop(i, None); raise RuntimeError('%s: no answer to %s.' % (S['name'], method))
        m = st['waits'].pop(i)[1]
        if m is None: raise RuntimeError('%s stopped.' % S['name'])
        if 'error' in m:
            e = m['error'] or {}
            raise RuntimeError('%s: %s' % (S['name'], rt_short((e.get('data') or {}).get('message') or e.get('message') or e, 300)))
        return m.get('result') or {}

    def on_ask(m):
        try:
            meth, prm = m.get('method'), m.get('params') or {}
            if meth in ('item/commandExecution/requestApproval', 'execCommandApproval'):
                c = prm.get('command'); what = ' '.join(c) if isinstance(c, list) else str(c or prm.get('reason') or 'a command')
                ok, why = rt_ask(R, seat, 'command', what, 'cmd', where=str(prm.get('cwd') or work))
            elif meth in ('item/fileChange/requestApproval', 'applyPatchApproval'):
                paths = st['files'].get(prm.get('itemId')) or list((prm.get('fileChanges') or prm.get('changes') or {}).keys()) or [str(prm.get('grantRoot') or prm.get('reason') or 'files')]
                ok, why = rt_ask(R, seat, 'edit', paths[0] if len(paths) == 1 else ', '.join(paths), 'file', where=work)
            else: ok, why = False, ''
            if meth.startswith('item/'): res = {'decision': 'accept' if ok else 'decline'}
            else: res = {'decision': 'approved' if ok else 'denied'}
            send({'jsonrpc': '2.0', 'id': m['id'], 'result': res})
        except Exception as e: plog('Board Room: %s permission answer failed: %s' % (S['name'], e))

    def reader():
        try:
            for ln in p.stdout:
                try: m = json.loads(ln)
                except ValueError: continue
                meth = m.get('method')
                if 'id' in m and not meth:
                    w = st['waits'].get(m['id'])
                    if w: w[1] = m; w[0].set()
                    continue
                prm = m.get('params') or {}
                if meth in ('item/commandExecution/requestApproval', 'execCommandApproval', 'item/fileChange/requestApproval', 'applyPatchApproval'):
                    threading.Thread(target=on_ask, args=(m,), daemon=True).start()
                elif meth == 'mcpServer/elicitation/request':
                    send({'jsonrpc': '2.0', 'id': m['id'], 'result': {'action': 'decline'}})
                elif 'id' in m:                                                  # permissions / user input / tool calls: not offered
                    send({'jsonrpc': '2.0', 'id': m['id'], 'error': {'code': -32601, 'message': 'Not offered by Local-Brain.'}})
                elif meth == 'item/agentMessage/delta':                          # the answer = its LAST message (earlier ones are "I will ask first")
                    k = prm.get('itemId') or ''
                    if k not in st['msgs']: st['msgs'][k] = []; st['order'].append(k)
                    st['msgs'][k].append(str(prm.get('delta') or '')); st['text'] = st['msgs'][k]
                elif meth == 'item/started':
                    it = prm.get('item') or {}; ty = it.get('type')
                    if ty == 'commandExecution':
                        c = it.get('command'); rt_step(R, seat, 'run %s' % rt_short(' '.join(c) if isinstance(c, list) else c, 140))
                    elif ty == 'fileChange':
                        st['files'][it.get('id')] = [str(x.get('path')) for x in it.get('changes') or [] if isinstance(x, dict)]
                        rt_step(R, seat, 'edit %s' % rt_short(', '.join(st['files'][it.get('id')]), 140))
                    elif ty == 'mcpToolCall': rt_step(R, seat, 'tool %s.%s' % (it.get('server'), it.get('tool')))
                    elif ty == 'webSearch': rt_step(R, seat, 'web search %s' % rt_short(it.get('query'), 100))
                elif meth == 'item/completed':
                    it = prm.get('item') or {}
                    if it.get('type') == 'agentMessage' and it.get('text'):
                        k = it.get('id') or ''
                        if k not in st['msgs']: st['order'].append(k)
                        st['msgs'][k] = [str(it['text'])]; st['text'] = st['msgs'][st['order'][-1]]
                elif meth == 'thread/tokenUsage/updated':
                    u = prm.get('tokenUsage') or {}
                    t = (u.get('total') or {}) if isinstance(u.get('total'), dict) else u
                    st['tok'] = int(t.get('totalTokens') or t.get('total_tokens') or st['tok'] or 0)
                elif meth == 'error': st['error'] = rt_short((prm.get('error') or {}).get('message') or prm, 300)
                elif meth == 'turn/completed':
                    st['turn'] = prm.get('turn') or {}; st['done'].set()
        except Exception: pass
        finally:
            for w in list(st['waits'].values()): w[0].set()
            st['done'].set()

    threading.Thread(target=reader, daemon=True).start()
    killer = threading.Timer(float(CFG.get('room_tool_timeout') or 10800), rt_kill_tree, args=(p,)); killer.daemon = True; killer.start()
    try:
        call('initialize', {'clientInfo': {'name': 'local-brain', 'title': 'Local-Brain Board Room', 'version': '1.0'}}, 60)
        send({'jsonrpc': '2.0', 'method': 'initialized'})
        tp = {'cwd': work, 'model': rt_agy_model(R, seat) or None, 'approvalPolicy': 'on-request' if tools_on else 'never', 'sandbox': 'read-only',
              'developerInstructions': rt_sys(R, seat, work, tools_on)}
        sid = (R.get('tool_sids') or {}).get(seat) if tools_on else None
        tid = None
        if sid:
            try: tid = (call('thread/resume', dict(tp, threadId=sid), 120).get('thread') or {}).get('id') or sid
            except RuntimeError: tid = None
        if not tid:
            r = call('thread/start', tp, 120)
            tid = (r.get('thread') or {}).get('id') or r.get('threadId')
            text = room_prompt(R, seat)[1]['content']
        else: text = rt_since(R, seat)
        if not tid: raise RuntimeError('%s: no thread.' % S['name'])
        rt_step(R, seat, 'started in %s%s (%s)' % (work, '' if tools_on else ', chat only', rt_agy_label(tp['model'] or '')))
        call('turn/start', {'threadId': tid, 'input': [{'type': 'text', 'text': text}]}, 120)
        st['done'].wait(float(CFG.get('room_tool_timeout') or 10800))
        with ROOM_LOCK: P = (R.get('procs') or {}).get(seat)
        if P and P.get('stopped'): raise RuntimeError('stopped by you.')
        T = st['turn'] or {}
        if not st['turn'] and not st['text']:
            raise RuntimeError('%s ended without an answer (%s).' % (S['name'], rt_short(st['error'] or ' / '.join(err[-2:]) or 'no reason given', 260)))
        if T.get('status') == 'failed' or (not st['text'] and (st['error'] or T.get('error'))):
            e = T.get('error') or {}
            raise RuntimeError('%s: %s' % (S['name'], rt_short((e.get('message') if isinstance(e, dict) else e) or st['error'] or 'the turn failed', 300)))
        if tools_on:
            with ROOM_LOCK: R.setdefault('tool_sids', {})[seat] = str(tid)
            room_save_meta(R)
    except RuntimeError:
        with ROOM_LOCK: P = (R.get('procs') or {}).get(seat)
        if P and P.get('stopped'): raise RuntimeError('stopped by you.')
        raise
    finally:
        killer.cancel()
        try: p.stdin.close()
        except Exception: pass
        if p.poll() is None: rt_kill_tree(p)
        with ROOM_LOCK:
            P = (R.get('procs') or {}).get(seat)
            if P and P.get('run') == run: R['procs'].pop(seat, None)
    rt_step(R, seat, 'done')
    return ''.join(st['text']).strip(), st['tok']


# ----------------------------------------------------------------------------- hooks into the room
_rt_room_ask_before = room_ask
def room_ask(R, seat, msgs=None):
    if DEMO or seat not in ROOM_SEATS or not rt_uses_tools(R, seat): return _rt_room_ask_before(R, seat, msgs)
    raw, tok = (rt_claude_turn(R, seat) if room_cli(seat) else rt_codex_turn(R, seat) if ROOM_SEATS[seat].get('acp') == 'codex'
                else rt_acp_turn(R, seat))
    a = room_clean(seat, raw)
    return a, tok or len(a) // 4, 0.0                                           # a plan's quota, not dollars


_rt_seat_state_before = room_seat_state
def room_seat_state(seat):
    if rt_acp_seat(seat) and not DEMO:
        if not rt_acp_cmd(None, seat, False):
            return False, ('The Antigravity tool (agy) was not found on this PC.' if ROOM_SEATS[seat]['acp'] == 'agy'
                           else '%s is not installed (%s, or on PATH).' % (ROOM_SEATS[seat]['name'], rt_agents_dir()))
        if not online_now(): return False, 'Online mode is off (Go online, top right).'
        if not hybrid(): return False, '%s runs on a paid plan: Hybrid mode only.' % ROOM_SEATS[seat]['name']
        return True, ''
    return _rt_seat_state_before(seat)


def room_seat_installed(seat):
    """Dec 4 (modular-core): is the program or key this seat runs on here at all? Seats that are not are left out of the room's
    seat list (90s room_view) unless the room already has them ticked or "Show every seat" is on (Paid services > Connect your
    plans). Off-for-now (offline, not Hybrid, model stopped) still lists the seat with its reason."""
    if DEMO or CFG.get('room_show_all_seats'): return True
    S = ROOM_SEATS.get(seat) or {}
    try:
        if S.get('acp') == 'codex': return bool(rt_bin('codex'))
        if S.get('acp') == 'agy' or (S.get('agy') and not S.get('prov')): return bool(agy_path())
        if 'cli' in S: return bool(claude_code_exe())
        if S.get('prov'): return room_has_key(seat)
        if seat == 'minerva': return bool(SERVICES['llama']['cmd']()[0])
        if seat == 'thoth': return os.path.isdir(J(ROOT, 'BigBrain'))
    except Exception: return True
    return True


_rt_plan_before = room_plan
def room_plan(seat): return rt_acp_seat(seat) or _rt_plan_before(seat)      # @gempro / @gpt run on a plan's quota, not dollars


def rt_parallel(seat):
    S = ROOM_SEATS.get(seat) or {}
    return bool(room_plan(seat) or S.get('acp') or S.get('prov'))


_rt_turn_before = room_turn
def room_turn(R, seat, epoch, ai_from):
    """plan / hosted seats answer side by side, each in its own thread; one seat never twice at once in the same room"""
    if seat not in ROOM_SEATS or not rt_parallel(seat): return _rt_turn_before(R, seat, epoch, ai_from)
    with RT_LOCK: lk = RT['seat_locks'].setdefault((R['id'], seat), threading.Lock())

    def go():
        with lk:
            with ROOM_LOCK: R.setdefault('running', []).append(seat)
            try: _rt_turn_before(R, seat, epoch, ai_from)
            except Exception as e: plog('Board Room: %s turn failed: %s' % (seat, e))
            finally:
                with ROOM_LOCK:
                    if seat in R['running']: R['running'].remove(seat)
    threading.Thread(target=go, daemon=True, name='room-%s-%s' % (R['id'], seat)).start()


_rt_view_before = room_board_view
_RT_BRIEFS = {'at': 0, 'by': {}}
def room_board_view(R, rooms):
    v = _rt_view_before(R, rooms)
    if time.time() - _RT_BRIEFS['at'] > 5:
        by = {}
        for r in rooms:
            m = load_json(room_meta_path(r), {})
            m = m if isinstance(m, dict) else {}
            by[r] = {'brief': str(m.get('brief') or '')[:160], 'tools': m.get('tools') is True}
        _RT_BRIEFS.update(at=time.time(), by=by)
    asks = rt_asks_view()
    for x in v.get('room_list') or []:
        Rx = ROOMS.get(x['id'])
        b = _RT_BRIEFS['by'].get(x['id'], {})
        x['brief'] = (Rx.get('brief') if Rx else b.get('brief', '')) or ''
        x['tools'] = bool(Rx.get('tools')) if Rx and 'tools' in Rx else b.get('tools', False)
        x['asks'] = sum(1 for A in asks if A['room'] == x['id'])
        x['running'] = len((Rx or {}).get('running') or [])
    with ROOM_LOCK:
        procs = {s: int(time.time() - P['since']) for s, P in (R.get('procs') or {}).items()}
        v.update(tools=bool(R.get('tools')), workdir=str(R.get('workdir') or ''), workdir_used=str(R.get('workdir') or '') or J(CFG.get('room_tools_root') or '', R['id']),
                 asks=[A for A in asks if A['room'] == R['id']], running=list(R.get('running') or []), procs=procs,
                 steps={s: list(L) for s, L in (R.get('steps') or {}).items()}, tool_sids=sorted((R.get('tool_sids') or {}).keys()),
                 grants={s: list(g) for s, g in (R.get('grants') or {}).items()}, tool_seats=[s for s in ROOM_ORDER if rt_tool_seat(s)],
                 agy_pick=[{'seat': s, 'name': ROOM_SEATS[s]['name'], 'cur': rt_agy_model(R, s),
                            'models': [{'id': m, 'label': rt_agy_label(m)} for m in rt_agy_list(s)]} for s in ROOM_ORDER if rt_pick_seat(s) and rt_agy_list(s)])
    for s in v.get('seats') or []:
        if rt_pick_seat(s.get('id')): s['what'] = ROOM_SEATS[s['id']]['what'] + ' - model: %s' % rt_agy_label(rt_agy_model(R, s['id']))
    return v


_rt_post_before = room_board_post
def room_board_post(R, act, b):
    if act == 'tools':
        with ROOM_LOCK:
            if 'workdir' in b:
                w = str(b.get('workdir') or '').strip()
                R['workdir'] = rt_workdir_ok(w) if w else ''
            if 'on' in b: R['tools'] = b.get('on') is True
        room_save_meta(R)
        if 'on' in b:
            room_note(R, ('Tools are ON: the Claude, Antigravity and GPT seats work in %s and ask you before anything that needs permission.' % rt_workdir(R))
                      if R['tools'] else 'Tools are off: every seat only talks.')
    elif act == 'agy_model':
        s, m = str(b.get('seat') or ''), str(b.get('model') or '')
        if s not in ROOM_SEATS or m not in rt_agy_list(s): raise ValueError('Not a model agy offers for that seat.')
        with ROOM_LOCK:
            R.setdefault('agy_models', {})[s] = m
            if s == 'gemini' and m.rsplit('-', 1)[-1] in ('high', 'medium'): R['gem'] = m.rsplit('-', 1)[-1]      # the old Gemini level, kept in step
            (R.get('tool_sids') or {}).pop(s, None)                          # a new model starts a new conversation
        room_save_meta(R)
    elif act == 'ask_answer':
        ans = b.get('answer')
        if ans not in ('once', 'session', 'deny'): raise ValueError('The answer is once, session or deny.')
        with RT_LOCK:
            A = RT['asks'].get(str(b.get('ask') or ''))
            if not A or A['room'] != R['id'] or A['answer'] is not None: raise ValueError('That question is no longer waiting.')
            A['answer'] = ans; A['ev'].set()
    elif act == 'stop_seat':
        s = b.get('seat')
        if s not in ROOM_SEATS: raise ValueError('No such seat.')
        rt_stop_seat(R, s)
        room_note(R, '%s stopped by you.' % ROOM_SEATS[s]['name'])
    elif act == 'tool_reset':
        s = b.get('seat') or ''
        with ROOM_LOCK:
            if s: (R.get('tool_sids') or {}).pop(s, None)
            else: R['tool_sids'] = {}
        room_save_meta(R)
        room_note(R, '%s starts a new conversation next time.' % (ROOM_SEATS[s]['name'] if s in ROOM_SEATS else 'Every tool seat'))
    else: return _rt_post_before(R, act, b)
    return True


ext_route('POST', '/api/x/room_perm', rt_perm_api)
ext_busy_check(lambda: ['Board Room: %s is working in "%s"' % (ROOM_SEATS[s]['name'], R['id']) for R in list(ROOMS.values()) for s in list((R.get('procs') or {}).keys())])

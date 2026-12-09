# 90s_room.py - AI Group Room v1 (Dec 1 2026): one chat room where the owner and several AIs talk together.
# Spec: C:\LocalAI\Robots POC\SPEC-ai-group-room.md (section 5 = what was decided). v1 is chat only: no tools at all.
#
# One room = one append-only log, Chats\rooms\<room>.jsonl:  {"id", "ts", "from", "to", "text", "tokens", "cost_usd"}
# Seats: @minerva (small brain, M40; alias @m40), @thoth (big brain, P40; alias @bigbrain), @claude (paid, claude_once).
# Free online seats (Dec 1): @nemotron (NVIDIA), @openrouter, @groq, @cerebras, @gemini (Google AI Studio). Each uses the key and
#   model saved for that service on the Chat page, needs online mode, and is listed only when it has a key. They count as
#   free seats (AIs may tag them, inside the hop cap). OpenRouter with a model that does not end in :free counts as paid.
#   A hosted seat sends the last ROOM_KEEP room lines over the internet.
# Gemini (Dec 2): runs through agy on the owner's Google AI plan when agy is installed (room_agy); then it is a named-only seat
#   like Claude (tag "plan"), Hybrid mode. Without agy it is the Google AI Studio key seat as before.
# Rules:
#   - a plain message goes to the seat(s) the owner last named (Dec 2: a follow-up stays with who he was talking to), else the
#     first ticked free seat; never a paid seat. @all = every ticked seat (does not stick); @name = that seat.
#   - a paid seat answers only when the OWNER names it (or @all with its box ticked). An AI writing @claude wakes nobody.
#   - AI-to-AI: an AI may tag a ticked local seat; each such turn is a hop. Past the hop cap the room pauses until
#     Continue or the owner's next message.
#   - the room never starts Thoth: its seat is on only while Thoth is already answering.
#   - turns run one at a time (one worker for all rooms), so Minerva is never asked twice at once by the room.
#   - each turn sends only the last ROOM_KEEP lines.
#   - library look-up (Dec 1): before a LOCAL seat (Minerva, Thoth) answers, the room looks up the owner's last message in his
#     project pages (Library\\Projects, the same slices the chat and ask_brain use) and in the libraries in CFG['room_libs']
#     (old chats, hand-offs, notes), and gives the seat the passages word for word with their file names. One look-up per
#     owner message, shared by the local seats. Free online seats get the project page only (Dec 2, his call; CFG
#     'room_share_page'); the passages from his chats and notes never leave the house, and paid seats get nothing.
#     Per room, on by default (the Library box).
#   - Dec 3, Board Rooms (the rest is in 90u_board.py): seats @agy-opus / @agy-sonnet (Claude through agy, the Google AI plan) and
#     @claude / @fable / @opus / @sonnet (the claude command, the Claude plan; no API key any more); a room has a name, a preset,
#     a brief, a role per seat and its own libraries; Debate (off by default) lets ticked paid / plan seats be tagged by AIs.
#   - --demo: every seat is a stand-in that answers from a script (no model, no network).
#
#   GET  /api/x/room?room=ID&after=N     the room: new lines, seats, pause state, tokens, rooms
#   POST /api/x/room {"action": "say" | "seats" | "cap" | "lookup" | "pause" | "continue" | "new", "room", ...}      owner only
#   page: TALK > AI Room (ui\x_room.js)
import queue as _room_queue, tempfile
CFG.setdefault('room_dir', J(ROOT, 'Chats', 'rooms'))
ROOM_KEEP = 20                       # lines of the room sent with each turn
CFG.setdefault('room_libs', ['Archive', 'Project-Notes', 'Claude-History', 'Gemini-History'])      # what ask_brain.py searches too
ROOM_LOOK_PAGE, ROOM_LOOK_LIB = 5000, 6000      # characters of project page / of library passages per look-up
ROOM_LOCAL = ('minerva', 'thoth')    # seats inside the house: the only ones that get library passages
ROOM_CAPS = (0, 2, 3, 5)
ROOM_SEATS = {
    'minerva': {'name': 'Minerva', 'alias': ('m40', 'small'), 'paid': False, 'what': 'small brain (M40), free'},
    'thoth':   {'name': 'Thoth', 'alias': ('bigbrain', 'big'), 'paid': False, 'what': 'big brain (P40), free, slow'},
    'nemotron':   {'name': 'Nemotron', 'alias': ('nvidia',), 'paid': False, 'prov': 'nvidia', 'what': 'NVIDIA hosted, free, rate-limited'},
    'openrouter': {'name': 'OpenRouter', 'alias': ('router',), 'paid': False, 'prov': 'openrouter', 'what': 'OpenRouter: free while the model name ends in :free'},
    'groq':       {'name': 'Groq', 'alias': (), 'paid': False, 'prov': 'groq', 'what': 'Groq hosted, free, very fast'},
    'cerebras':   {'name': 'Cerebras', 'alias': (), 'paid': False, 'prov': 'cerebras', 'what': 'Cerebras hosted, free, very fast'},
    'gemini':     {'name': 'Gemini', 'alias': ('google', 'agy'), 'paid': False, 'prov': 'google', 'agy': True, 'what': 'Google AI Studio key, free tier'},
    # Dec 3 (Board Rooms): Claude through agy = Antigravity's own Claude bucket on the Google AI plan (not the Claude plan)
    'agy-opus':   {'name': 'Agy Opus', 'alias': ('agy-claude',), 'paid': False, 'agy': True, 'agy_model': 'claude-opus-5-5-medium', 'what': 'Claude Opus through agy, on your Google AI plan: when you name it, or in Debate'},
    'agy-sonnet': {'name': 'Agy Sonnet', 'alias': (), 'paid': False, 'agy': True, 'agy_model': 'claude-sonnet-5-5-medium', 'what': 'Claude Sonnet through agy, on your Google AI plan: when you name it, or in Debate'},
    # Dec 3: the Claude seats run through the claude command on the Claude (Ultra) plan, chat only. No API key, no API dollars.
    # 'cli' = the model the command is started with ('' = its own default). Only the owner wakes them, also in Debate.
    'claude':  {'name': 'Claude', 'alias': ('ultra',), 'paid': True, 'cli': '', 'what': 'your Claude plan (claude command): only when you name it'},
    'fable':   {'name': 'Fable', 'alias': (), 'paid': True, 'cli': 'claude-fable-5-2', 'what': 'Fable on your Claude plan: only when you name it'},
    'opus':    {'name': 'Opus', 'alias': (), 'paid': True, 'cli': 'claude-opus-5-5', 'what': 'Opus on your Claude plan: only when you name it'},
    'sonnet':  {'name': 'Sonnet', 'alias': (), 'paid': True, 'cli': 'claude-sonnet-5-5', 'what': 'Sonnet on your Claude plan: only when you name it'},
}
ROOM_ORDER = ('minerva', 'thoth', 'nemotron', 'openrouter', 'groq', 'cerebras', 'gemini', 'agy-opus', 'agy-sonnet', 'claude', 'fable', 'opus', 'sonnet')
ROOM_HANDLE = {}
for _rk, _rv in ROOM_SEATS.items():
    ROOM_HANDLE[_rk] = _rk
    for _ra in _rv['alias']: ROOM_HANDLE[_ra] = _rk
ROOM_AT = re.compile(r'(?<![\w@])@([A-Za-z][A-Za-z0-9_]*(?:-[A-Za-z0-9_]+)*)')      # Dec 3: a dash inside a handle (@agy-opus)
ROOMS = {}
ROOM_LOCK = threading.RLock()
ROOM_Q = _room_queue.Queue()
ROOM_W = {'thread': None, 'mock_delay': 0.5}


def room_id_ok(r):
    r = re.sub(r'-{2,}', '-', re.sub(r'[^a-z0-9-]', '', str(r or 'main').lower().replace(' ', '-')))[:40].strip('-')      # Dec 3: "Coding / War Room" -> coding-war-room
    return r or 'main'


def room_dir(): return CFG.get('room_dir') or J(ROOT, 'Chats', 'rooms')
def room_log_path(rid): return J(room_dir(), rid + '.jsonl')
def room_meta_path(rid): return J(room_dir(), rid + '.meta.json')


def room_get(rid):
    """the room's state, read from its log the first time"""
    rid = room_id_ok(rid)
    with ROOM_LOCK:
        R = ROOMS.get(rid)
        if R: return R
        lines = []
        try:
            with open(room_log_path(rid), encoding='utf-8') as f:
                for ln in f:
                    try:
                        d = json.loads(ln)
                        if isinstance(d, dict) and 'id' in d: lines.append(d)
                    except ValueError: pass
        except OSError: pass
        m = load_json(room_meta_path(rid), {})
        if not isinstance(m, dict): m = {}
        cap = m.get('cap', 2)
        R = {'name': str(m.get('name') or '')[:60], 'preset': str(m.get('preset') or ''), 'brief': str(m.get('brief') or '')[:600],
             'roles': {k: str(v)[:200] for k, v in (m.get('roles') or {}).items() if k in ROOM_SEATS and v} if isinstance(m.get('roles'), dict) else {},
             'libs': [str(x) for x in m['libs']] if isinstance(m.get('libs'), list) else None, 'dispatch_to': str(m.get('dispatch_to') or 'handoff'),
             'auto_notes': [str(x)[:60] for x in m['auto_notes']][:6] if isinstance(m.get('auto_notes'), list) else [],
             'debate': m.get('debate') is True, 'gem': 'medium' if m.get('gem') == 'medium' else 'high', 'pending': [], 'draft': None, 'plan_calls': 0,
             'id': rid, 'lines': lines, 'lookup': m.get('lookup', True) is not False, 'look': None, 'checked': [s for s in (m.get('checked') or ['minerva']) if s in ROOM_SEATS],
             'cap': cap if cap in ROOM_CAPS else 2, 'paused': False, 'why': '', 'held': [], 'hops': 0, 'epoch': 0, 'busy': None, 'waiting': 0,
             'tokens': sum(int(x.get('tokens') or 0) for x in lines), 'cost': sum(float(x.get('cost_usd') or 0) for x in lines)}
        ROOMS[rid] = R
        return R


def room_save_meta(R):
    try:
        os.makedirs(room_dir(), exist_ok=True)
        save_json(room_meta_path(R['id']), {'checked': R['checked'], 'cap': R['cap'], 'lookup': bool(R.get('lookup', True)), 'name': R.get('name', ''),
                                            'preset': R.get('preset', ''), 'brief': R.get('brief', ''), 'roles': R.get('roles') or {}, 'libs': R.get('libs'),
                                            'dispatch_to': R.get('dispatch_to', 'handoff'), 'debate': bool(R.get('debate')), 'gem': R.get('gem', 'high'),
                                            'auto_notes': R.get('auto_notes') or []})
    except OSError: pass


def room_add(R, who, text, to=None, tokens=0, cost=0.0, files=None, pic=None, doc=None):
    """one more line in the room: memory + the log file"""
    with ROOM_LOCK:
        d = {'id': (R['lines'][-1]['id'] + 1) if R['lines'] else 1, 'ts': time.strftime('%Y-%m-%d %H:%M:%S'), 'from': who,
             'to': list(to or ['room']), 'text': owner_rename(str(text))}          # Dec 4: pulled notes, look-ups and answers use the owner's current name
        if tokens: d['tokens'] = int(tokens)
        if files: d['files'] = list(files)                # Dec 3: pictures attached to this line (names in the room's attachments folder)
        if pic: d['pic'] = pic                            # a room line that describes one attached picture: this one IS sent to the seats
        if doc: d['doc'] = str(doc)                       # Dec 4: a playtest doorway line (90w_room_pull.py): also sent to the seats
        if who in ROOM_SEATS: d['cost_usd'] = round(float(cost), 5)
        R['lines'].append(d); R['tokens'] += int(tokens or 0); R['cost'] += float(cost or 0)
        try:
            os.makedirs(room_dir(), exist_ok=True)
            with open(room_log_path(R['id']), 'a', encoding='utf-8', newline='') as f: f.write(json.dumps(d, ensure_ascii=False) + '\n')
        except OSError as e: plog('AI Room: could not write the log: %s' % e)
        return d


def room_note(R, text): return room_add(R, 'room', text)


def room_mentions(text):
    """(seat ids named in the text in order, all?)"""
    out, everyone = [], False
    for m in ROOM_AT.finditer(text or ''):
        h = m.group(1).lower()
        while h not in ROOM_HANDLE and '-' in h: h = h.rsplit('-', 1)[0]      # "@minerva-what do you think" still means @minerva
        if h in ('all', 'everyone'): everyone = True
        elif h in ROOM_HANDLE and ROOM_HANDLE[h] not in out: out.append(ROOM_HANDLE[h])
    return out, everyone


_ROOM_PR = {'at': 0, 'by': {}}
def room_prov(seat):
    """a hosted seat's service and its saved settings: (preset, settings) or (None, {}). The page asks every 1.5 s, so the
    preset list is read from disk at most every 5 s, and nothing is written to the settings here."""
    pid = ROOM_SEATS.get(seat, {}).get('prov')
    if not pid: return None, {}
    if time.time() - _ROOM_PR['at'] > 5:
        try: _ROOM_PR['by'] = {x['id']: x for x in presets()['chat'] if x.get('kind') == 'openai'}
        except Exception: _ROOM_PR['by'] = {}
        _ROOM_PR['at'] = time.time()
    pr = _ROOM_PR['by'].get(pid)
    if not pr: return None, {}
    c = dict(CFG.get('providers', {}).get(pid) or {})
    if not c.get('model') and pr.get('default_model'): c['model'] = pr['default_model']
    return pr, c


CFG.setdefault('room_gemini_agy', True)       # Gemini seat: through agy (the owner's Google AI plan) when agy is installed
CFG.setdefault('room_agy_model', '')          # '' = agy's own default model; else a name from "agy models"
def room_agy(seat):
    """Dec 2: is this the Gemini seat on the agy route? agy = the Antigravity command-line tool, signed in with the owner's
    Google AI plan (no API key, no per-token bill, its own quota). The panel already uses it for pictures (gemini_run)."""
    S = ROOM_SEATS.get(seat, {})
    if not S.get('agy') or (S.get('prov') and not CFG.get('room_gemini_agy', True)): return False
    return bool(DEMO or agy_path())


def room_cli(seat): return 'cli' in ROOM_SEATS.get(seat, {})          # a Claude-plan seat (the claude command)
def room_plan(seat): return room_agy(seat) or room_cli(seat)           # runs on a plan's quota, not on dollars
def room_gem_model(R):
    """the Gemini seat's model: room_agy_model when set by hand, else Gemini 4 Neon at the room's level (high / medium)"""
    return str(CFG.get('room_agy_model') or '') or 'gemini-4-neon-%s' % ((R or {}).get('gem') or 'high')


def room_agy_ask(msgs, seat='gemini', R=None):
    """one headless agy turn -> (text, total tokens). agy is an AGENT with tools of its own (files, the local-brain and blender
    connectors), so it is held as tight as its switches allow: plan mode (no edits), sandbox, never --dangerously-skip-permissions
    (nothing that asks for permission can run), an empty temp folder as its workspace, a fresh conversation each turn."""
    may_go_online(ROOM_SEATS[seat]['name'])
    agy = agy_path()
    if not agy: raise RuntimeError('The Antigravity tool (agy) was not found.')
    pics = room_pics(R) if R else []
    rule = 'In this room you only talk: do not run tools, do not read or change files, do not start jobs.'
    if pics: rule = ('In this room you only talk: do not run tools, do not change files, do not start jobs. The only files you may open are the '
                     'pictures ' + owner_name() + ' attached. Look at them before you answer: ' + ', '.join(pics))
    prompt = (msgs[0]['content'] + '\n\n' + rule + '\n\n' + msgs[1]['content']).replace('"', "'")
    if len(prompt) > 24000: prompt = prompt[:6000] + '\n[... cut ...]\n' + prompt[-17500:]      # a Windows command line holds about 32,000 characters
    work = J(tempfile.gettempdir(), 'lb-room-agy'); os.makedirs(work, exist_ok=True)
    args = [agy, '--print', prompt, '--output-format', 'json', '--mode', 'plan', '--sandbox', '--print-timeout', '4m']
    model = ROOM_SEATS[seat].get('agy_model') or room_gem_model(R)
    if model: args += ['--model', model]
    if pics: args += ['--add-dir', room_att_dir(R['id'])]                 # that one folder, nothing else on the PC
    t0 = time.time()
    r = subprocess.run(args, cwd=work, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300,
                       creationflags=NOWIN, stdin=subprocess.DEVNULL)
    out = (r.stdout or '').strip()
    d = None
    for ln in reversed(out.splitlines()):                      # the JSON result is the last line; warnings may come before it
        if ln.startswith('{'):
            try: d = json.loads(ln); break
            except ValueError: pass
    if not isinstance(d, dict) or d.get('status') != 'SUCCESS':
        why = (d or {}).get('error') or (d or {}).get('status') or (r.stderr or out or 'no answer').strip()
        raise RuntimeError('agy: %s' % str(why)[:200])
    try:
        if seat == 'gemini': usage_add('gemini', 'requests', time.time() - t0)
    except Exception: pass
    return str(d.get('response') or ''), int((d.get('usage') or {}).get('total_tokens') or 0)


CFG.setdefault('room_claude_model', '')       # @claude: '' = the claude command's own default model
def room_cli_ask(R, seat, msgs):
    """Dec 3: one headless turn of the claude command on the owner's Claude plan -> (text, tokens). Chat only: no tools at all
    (--tools ""), no connectors (--strict-mcp-config), an empty temp folder, the room talk typed in through stdin. With attached
    pictures it gets the Read tool and the room's attachments folder, nothing else."""
    S = ROOM_SEATS[seat]
    may_go_online(S['name'])
    exe = claude_code_exe()
    if not exe: raise RuntimeError('The claude command was not found.')
    pics = room_pics(R)
    sysm = msgs[0]['content'] + ' In this room you only talk: do not change files and do not start jobs.'
    if pics: sysm += ' ' + owner_name() + ' attached pictures: read them with the Read tool before you answer, and read nothing else: ' + ', '.join(pics)
    work = J(tempfile.gettempdir(), 'lb-room-claude'); os.makedirs(work, exist_ok=True)
    args = [exe, '-p', '--output-format', 'json', '--strict-mcp-config', '--system-prompt', sysm[:20000]]
    model = S.get('cli') or str(CFG.get('room_claude_model') or '')
    if model: args += ['--model', model]
    if pics: args += ['--add-dir', room_att_dir(R['id']), '--allowedTools', 'Read', '--tools', 'Read']
    else: args += ['--tools', '']
    r = subprocess.run(args, cwd=work, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300,
                       creationflags=NOWIN, input=msgs[1]['content'])
    d = None
    for ln in reversed((r.stdout or '').strip().splitlines()):
        if ln.startswith('{'):
            try: d = json.loads(ln); break
            except ValueError: pass
    if not isinstance(d, dict) or d.get('is_error') or not d.get('result'):
        why = (d or {}).get('result') or (d or {}).get('subtype') or (r.stderr or r.stdout or 'no answer').strip()
        raise RuntimeError('claude: %s' % str(why)[:200])
    u = d.get('usage') or {}
    return str(d['result']), int(u.get('input_tokens') or 0) + int(u.get('output_tokens') or 0)


def room_paid(seat):
    """does this seat cost money or a paid plan's quota? Claude always; Gemini through agy (the Google plan); OpenRouter when its
    model is not a :free one. A paid seat answers only when the owner names it."""
    S = ROOM_SEATS[seat]
    if S['paid'] or room_agy(seat) or (S.get('agy') and not S.get('prov')): return True
    if S.get('prov'):
        pr, c = room_prov(seat)
        if pr and pr.get('paid'): return True
        if S['prov'] == 'openrouter' and c.get('model') and not str(c['model']).endswith(':free'): return True
    return False


def room_has_key(seat):
    if not ROOM_SEATS[seat].get('prov') or room_agy(seat): return True
    return bool(DEMO or room_prov(seat)[1].get('key'))


def room_seat_state(seat):
    """(on?, why not) - asked fresh each time; never starts anything"""
    if DEMO: return True, ''
    if seat == 'minerva':
        return (True, '') if port_open(8080) else (False, 'Minerva is not running (Services page).')
    if seat == 'eyes': return room_eyes_state()                  # Dec 4: LM Studio on the MSI Thin (90w_room_pull.py)
    if seat == 'thoth':
        st = thoth_state()['state']
        return (True, '') if st == 'on' else (False, 'Thoth is %s. The room never starts it: use the Thoth button on the Chat page.' % st)
    if room_cli(seat):
        if not claude_code_exe(): return False, 'The claude command (Claude Code) is not installed on this PC.'
        if not online_now(): return False, 'Online mode is off (Go online, top right).'
        if not hybrid(): return False, '%s runs on your Claude plan: Hybrid mode only.' % ROOM_SEATS[seat]['name']
        return True, ''
    if ROOM_SEATS.get(seat, {}).get('agy') and not ROOM_SEATS[seat].get('prov') and not room_agy(seat):
        return False, 'The Antigravity tool (agy) was not found on this PC.'
    if room_agy(seat):
        if not online_now(): return False, 'Online mode is off (Go online, top right).'
        if not hybrid(): return False, '%s runs on your Google plan: Hybrid mode only.' % ROOM_SEATS[seat]['name']
        return True, ''
    if ROOM_SEATS.get(seat, {}).get('prov'):
        pr, c = room_prov(seat)
        if not pr: return False, 'This service is not set up in the panel.'
        if not online_now(): return False, 'Online mode is off (Go online, top right).'
        if not c.get('key'): return False, 'No key saved for %s (Chat page, pick the service, paste the key).' % pr['name']
        if not c.get('model'): return False, 'No model picked for %s (Chat page: load the list and pick one).' % pr['name']
        if room_paid(seat) and not hybrid(): return False, 'Its model is a paid one: Hybrid mode only.'
        return True, ''
    return False, 'No such seat.'


def room_look_search(q, older=(), libs=None):
    """(text, [sources], page) for a question: project page slices first, then the best library passages, word for word.
    older = the owner's earlier messages, newest first: a follow-up that names no project keeps the project of the talk so far.
    Passages must be on the subject: with a project in play they must mention it, otherwise they must hold enough of the question's words."""
    blocks, src, ps, pg = [], [], [], ''
    try:
        pl = _proj_lookup()
        if pl:
            names = list(pl.names())
            for cand in [q] + list(older)[:5]:
                low, qp = cand.lower(), cand
                for n in names:                              # "local brain" and "localbrain" also mean the page "Local-Brain"
                    if '-' in n and n not in low and (n.replace('-', ' ') in low or n.replace('-', '') in low): qp += ' ' + n
                page, ps = pl.context(qp if cand is q else qp + ' ' + q, ROOM_LOOK_PAGE)
                if page:
                    pg = '[Project page: %s]\n%s' % (', '.join(ps), page)
                    blocks.append(pg); src += ['Projects / %s.md' % x for x in ps]
                    break
    except Exception as e: plog('AI Room: project page look-up failed: %r' % e)
    terms = set()
    for x in ps or []:
        x = str(x).lower(); terms.update((x, x.replace('-', ' '), x.replace('-', ''), x.replace(' ', '-')))
    hits = []
    qw = sorted(set(lib_words(q)))
    need = max(2, (len(qw) * 2 + 4) // 5)                    # no project in play: a passage must hold about 40% of the question's own words
    if len(qw) >= 3:                                         # "go ahead" has nothing to search for
        for n in (libs if libs is not None else CFG.get('room_libs')) or []:      # Dec 3: a Board Room may have its own list
            try:
                if not os.path.isdir(lib_path(n)): continue
                for h in lib_search(n, q, k=3, budget=ROOM_LOOK_LIB // 2):
                    body = (str(h.get('file')) + ' ' + str(h.get('text'))).lower()
                    if (any(t in body for t in terms) if terms else sum(1 for w in qw if w in body) >= need): hits.append(dict(h, lib=n))
            except Exception as e: plog('AI Room: library "%s" look-up failed: %s' % (n, str(e)[:120]))
    hits.sort(key=lambda h: -float(h.get('score') or 0))
    used = 0
    for h in hits:
        t = str(h.get('text') or '')
        if not t or used + len(t) > ROOM_LOOK_LIB: continue
        used += len(t); blocks.append('[%s / %s, part %s]\n%s' % (h['lib'], h['file'], h.get('part'), t))
        tag = '%s / %s' % (h['lib'], os.path.basename(str(h['file'])))
        if tag not in src: src.append(tag)
    return '\n\n'.join(blocks), src, pg


def room_lookup(R, page_only=False):
    """what the house library says about the owner's last message; looked up once per owner message, then reused.
    A short follow-up ("go ahead", "and then?") keeps the look-up of the message before it.
    page_only: just the project page part (what a free online seat gets)."""
    pick = lambda L: L.get('page', '') if page_only else L['text']
    if not R.get('lookup', True): return ''
    clean = lambda t: ROOM_AT.sub(' ', t)[-1500:].strip()
    with ROOM_LOCK:
        mine = [x for x in R['lines'] if x['from'] == OWNER_ID][-6:]
        if not mine: return ''
        key = mine[-1]['id']; prev = R.get('look')
        if prev and prev['key'] == key: return pick(prev)
        q = clean(mine[-1]['text'])
        if prev and prev['text'] and len(lib_words(q)) < 3:
            R['look'] = dict(prev, key=key); return pick(prev)
    older = [clean(x['text']) for x in reversed(mine[:-1])]
    text, src, page = room_look_search(q, older, R['libs']) if R.get('libs') is not None else room_look_search(q, older)
    with ROOM_LOCK:
        if R.get('look') and R['look']['key'] == key: return pick(R['look'])
        R['look'] = {'key': key, 'text': text, 'src': src, 'page': page}
        if src: room_note(R, 'Looked up: %s%s.' % ('; '.join(src[:6]), (' and %d more' % (len(src) - 6)) if len(src) > 6 else ''))
    return pick(R['look'])


ROOM_LINE_MAX = 1500                 # characters of one room line sent to a seat (a runaway answer must not fill everyone's prompt)
def room_prompt(R, seat, small=False):
    """the last ROOM_KEEP room lines in the seat's own chat format. small: for a model that said the prompt was too long:
    the last 6 lines, 500 characters each, no project page and no passages."""
    me = ROOM_SEATS[seat]['name']
    others = ', '.join('%s (@%s)' % (ROOM_SEATS[s]['name'], s) for s in ROOM_ORDER if s != seat and s in R['checked'])
    sysm = ('You are %s, one seat in a group chat room inside Local-Brain, the control panel of ⟨OWNER⟩\'s home AI cluster '
            '("Local-Brain" is that panel and cluster, not a general term). In the room: ⟨OWNER⟩ (the human owner)%s. '
            'Lines look like "[Name] text". Answer as yourself only, in plain short sentences, without a "[%s]" prefix, and never write lines '
            'for anyone else. You have no tools here: chat only. If another AI in the room should check or add something, tag it with its '
            '@handle, otherwise tag nobody.' % (me, (' and ' + others) if others else '', me))
    if not small: sysm += room_pull_help(R, seat)                # Dec 4: the playtest doorway (90w_room_pull.py)
    if R.get('brief'): sysm += ' This room is "%s": %s' % (R.get('name') or R['id'], R['brief'])
    if (R.get('roles') or {}).get(seat): sysm += ' Your role in this room: %s.' % R['roles'][seat].rstrip('.')
    with ROOM_LOCK: last = [x for x in R['lines'] if x['from'] != 'room' or x.get('pic') or (x.get('doc') and not small)][-(6 if small else ROOM_KEEP):]
    name = lambda w: owner_name() if w == OWNER_ID else 'Room' if w == 'room' else ROOM_SEATS.get(w, {}).get('name', w)
    cap = 500 if small else ROOM_LINE_MAX
    # Dec 4: the newest 3 doorway lines (pulled files) go in at PULL_DOC_MAX for the house seats, PULL_DOC_ONLINE for the others
    docs = [x['id'] for x in last if x.get('doc')][-3:]
    dcap = PULL_DOC_MAX if seat in ROOM_LOCAL else PULL_DOC_ONLINE
    share = CFG.get('room_pull_share', True) or seat in ROOM_LOCAL
    last = [x for x in last if not x.get('doc') or x.get('files') or share]
    cut = lambda t, c=cap: t if len(t) <= c else t[:c].rstrip() + ' [... cut, %d more characters]' % (len(t) - c)
    talk = '\n'.join('[%s] %s%s' % (name(x['from']), cut(x['text'], dcap if x['id'] in docs else cap), (' (attached: %s)' % ', '.join(x['files'])) if x.get('files') else '') for x in last)
    look = room_lookup(R) if seat in ROOM_LOCAL and not small else ''
    page = ''
    if small:
        sysm += ' You cannot open files, pages or links: answer now, briefly, from what is written in the room.'
    elif seat not in ROOM_LOCAL:
        # Dec 2, the owner: "Yes, share page". A FREE online seat gets the project page (not the passages from his chats and notes).
        if CFG.get('room_share_page', True) and ROOM_SEATS[seat].get('prov') and (room_agy(seat) or not room_paid(seat)): page = room_lookup(R, page_only=True)
        sysm += (' You cannot open files, pages or links yourself (only through the doorway lines) and you do not see ⟨OWNER⟩\'s library, so never say you will review or read something '
                 'later: answer now from what is written in the room%s, and if you need more facts about his projects ask @minerva or @thoth '
                 'for them.' % (' and the project page below' if page else ''))
        if page: sysm += ('\n\n⟨OWNER⟩\'s own project page, looked up for his last message (each line ends with the chat it came from). Use it for '
                          'facts about the project.\n\n' + page)
    elif R.get('lookup', True):
        sysm += (' The online seats in the room cannot see ⟨OWNER⟩\'s library: when one of them needs facts, write the facts out in your answer.')
    if look:
        sysm += ('\n\nFrom ⟨OWNER⟩\'s own library (his project pages, old chats, hand-offs and notes), looked up for his last message. Use these '
                 'passages for facts about his projects and cluster, name the file a fact comes from when it helps, and say so when they do '
                 'not cover the question instead of guessing.\n\n' + look)
    return [{'role': 'system', 'content': _sn(sysm)}, {'role': 'user', 'content': talk + '\n\nYour turn, %s.' % me}]      # ⟨OWNER⟩ = site.json owner.name


ROOM_FAKE = re.compile(r'(?im)(?<=\n)[ \t]*\[(?:%s)\]' % '|'.join(re.escape(x) for x in [OWNER_ID, owner_name()] + [v['name'] for v in ROOM_SEATS.values()]))
def room_clean(seat, text):
    text = re.sub(r'(?is)<think>.*?</think>', '', text or '')
    text = re.sub(r'(?is)^.*?</think>', '', text).strip()                # a closing tag alone: everything before it was thinking
    # a made-up turn for somebody else ("[<owner>] ...", "[Thoth] ..." at the start of a line): the answer ends there (Dec 2:
    # Groq's small model wrote a page of pretend lines for everyone, which then went to every seat as room history)
    m = ROOM_FAKE.search(text)
    if m: text = text[:m.start()].rstrip()
    # the same line said again and again: keep the first time only
    seen, keep = set(), []
    for ln in text.split('\n'):
        k = re.sub(r'\W+', ' ', ln).strip().lower()
        if len(k) > 30 and k in seen: continue
        seen.add(k); keep.append(ln)
    text = re.sub(r'\n{3,}', '\n\n', '\n'.join(keep)).strip()
    # its own name in front, as "[Groq] ...", "Groq: ..." or "**Groq:** ..." (small models copy the room's line format)
    return re.sub(r'^\s*(?:\[%s\]\s*:?|\*\*%s:?\*\*:?|%s\s*:)\s*' % ((re.escape(ROOM_SEATS[seat]['name']),) * 3), '', text, flags=re.I).strip()


def room_mock(R, seat, msgs):
    """--demo stand-in. "debate" in the owner's last message makes the local stand-ins tag each other (shows the hop cap);
    "ask claude" makes one write @claude (shows that an AI cannot wake a paid seat)."""
    time.sleep(ROOM_W['mock_delay'])
    with ROOM_LOCK:
        mine = [x for x in R['lines'] if x['from'] == OWNER_ID]
        n = len([x for x in R['lines'] if x['from'] != 'room'])
    last = mine[-1]['text'] if mine else ''
    out = '(demo) %s here. I read the last %d lines. You said: "%s"' % (ROOM_SEATS[seat]['name'], min(n, ROOM_KEEP), last[:120].replace('@', ''))
    if 'debate' in last.lower() and seat in ('minerva', 'thoth'):
        out += ' @%s what do you think?' % ('thoth' if seat == 'minerva' else 'minerva')
    if 'ask claude' in last.lower() and seat == 'minerva': out += ' @claude can you check this?'
    if 'pull test' in last.lower() and seat == 'minerva' and not any(x['from'] == 'minerva' and 'PULL' in x['text'] for x in R['lines'][-4:]):
        out += '\nPULL SHOTS newest\nPULL NOTES newest'                # Dec 4: shows the doorway in --demo
    return out


def room_ask(R, seat, msgs=None):
    """one answer from one seat -> (text, tokens, cost in dollars)"""
    if seat == 'eyes':                                                  # Dec 4: the seat that sees (90w_room_pull.py)
        if DEMO: a = room_mock(R, seat, msgs or []); return a, len(a) // 4 + 200, 0.0
        a, tok = room_eyes_call(msgs or room_eyes_prompt(R))
        a = room_clean(seat, a)
        return a, tok or len(a) // 4, 0.0
    msgs = msgs or room_prompt(R, seat)
    chars = sum(len(m['content']) for m in msgs)
    if DEMO:
        a = room_mock(R, seat, msgs); return a, (chars + len(a)) // 4, 0.0
    if seat == 'minerva':
        # Dec 1: Qwen3.6 thinks first by default and spent all 700 tokens on it ("Minerva gave an empty answer"): thinking off here,
        # the same fix as Tools\\ask_brain.py. A direct call, because chat_once cannot pass that switch.
        local_busy_add(1)
        try: r = http_json(LLAMA + '/v1/chat/completions', {'messages': msgs, 'max_tokens': 1200, 'temperature': 0.4,
                                                            'chat_template_kwargs': {'enable_thinking': False}}, timeout=600)
        finally: local_busy_add(-1)
        a = room_clean(seat, (r.get('choices') or [{}])[0].get('message', {}).get('content') or '')
        u = r.get('usage') or {}
        return a, int(u.get('total_tokens') or (chars + len(a)) // 4), 0.0
    if seat == 'thoth':
        r = http_json('http://127.0.0.1:%d/v1/chat/completions' % THOTH_PORT, {'messages': msgs, 'max_tokens': 1500, 'temperature': 0.4}, timeout=1200)
        a = room_clean(seat, r['choices'][0]['message'].get('content') or '')
        u = r.get('usage') or {}
        return a, int(u.get('total_tokens') or (chars + len(a)) // 4), 0.0
    if room_cli(seat):
        raw, tok = room_cli_ask(R, seat, msgs)
        a = room_clean(seat, raw)
        return a, tok or (chars + len(a)) // 4, 0.0                         # the Claude plan's quota, not dollars
    if room_agy(seat):
        raw, tok = room_agy_ask(msgs, seat, R)
        a = room_clean(seat, raw)
        return a, tok or (chars + len(a)) // 4, 0.0                         # the plan's quota, not dollars
    if ROOM_SEATS[seat].get('prov'):
        pr, c = room_prov(seat)
        if not pr: raise RuntimeError('This service is not set up.')
        try: raw = chat_once(msgs, pr, c, timeout=180, max_tokens=900)
        except RuntimeError as e:
            why = str(e).lower()
            if 'developer instruction' in why or 'system' in why and 'not supported' in why:        # a model that takes no system message
                msgs = [{'role': 'user', 'content': msgs[0]['content'] + '\n\n' + msgs[1]['content']}]
            elif 'context_length' in why or 'reduce the length' in why or 'too long' in why or 'maximum context' in why:      # a small model
                msgs = room_prompt(R, seat, small=True)
            else: raise
            chars = sum(len(m['content']) for m in msgs)
            raw = chat_once(msgs, pr, c, timeout=180, max_tokens=600)                               # one second try, then it is an error
        a = room_clean(seat, raw)
        tin, tout = chars // 4, len(a) // 4
        if not room_paid(seat): return a, tin + tout, 0.0
        tp = token_prices()                                                 # a paid OpenRouter model: the same rough estimate as Claude
        return a, tin + tout, (tin * float(tp.get('in2', 3.0)) + tout * float(tp.get('out2', 15.0))) / 1e6
    raise RuntimeError('No such seat.')


def room_queue(R, seats, ai_from=None):
    with ROOM_LOCK:
        for s in seats:
            R['waiting'] += 1
            ROOM_Q.put((R['id'], s, R['epoch'], ai_from))
    room_worker_start()


def room_turn(R, seat, epoch, ai_from):
    if seat == '#see': return room_see(R, epoch, ai_from)          # Dec 3: describe the attached pictures (90u_board.py)
    if seat == '#draft': return room_draft(R, epoch, ai_from)      # Dec 3: write the work order for Dispatch
    if seat == '#pull': return room_pull_run(R, epoch, ai_from)    # Dec 4: fetch from the playtest doorway (90w_room_pull.py)
    with ROOM_LOCK:
        if epoch != R['epoch']: return                     # paused or cleared since it was queued
        if R['paused'] and ai_from:                        # the hop cap paused the room while this AI-to-AI turn waited: hold it for Continue
            if seat not in R['held']: R['held'].append(seat)
            return
        R['busy'] = seat
    try:
        on, why = room_seat_state(seat)
        if not on:
            if epoch == R['epoch']: room_note(R, '%s skipped: %s' % (ROOM_SEATS[seat]['name'], why))
            return
        try: text, tokens, cost = room_ask(R, seat)
        except Exception as e:
            if epoch == R['epoch']: room_note(R, '%s could not answer: %s' % (ROOM_SEATS[seat]['name'], str(e)[:200]))
            return
        with ROOM_LOCK:
            if epoch != R['epoch']:                          # Pause was pressed while it was answering: the answer is dropped
                if cost: R['cost'] += cost; R['tokens'] += tokens
                return
            if not text: room_note(R, '%s gave an empty answer.' % ROOM_SEATS[seat]['name']); return
            room_add(R, seat, text, tokens=tokens, cost=cost)
            if room_paid(seat): R['plan_calls'] = R.get('plan_calls', 0) + 1
            room_pull_from_seat(R, seat, text)              # Dec 4: its PULL / LIST lines, then a turn to look at them
            named, _all = room_mentions(text)
            named = [s for s in named if s != seat]
            # Dec 3, Debate (his switch, off by default): a ticked paid / plan seat may be tagged by another AI, inside the cap.
            # Never the Claude-plan seats (claude command): those stay his to wake.
            deb = lambda s: bool(R.get('debate')) and s in R['checked'] and room_paid(s) and not room_cli(s)
            paid = [s for s in named if room_paid(s) and not deb(s)]
            local = [s for s in named if s in R['checked'] and (not room_paid(s) or deb(s))]
            off = [s for s in named if not room_paid(s) and s not in R['checked']]
            me = ROOM_SEATS[seat]['name']
            for s in paid: room_note(R, '%s asked for @%s. Only you can wake a paid seat: name it yourself if you want it to answer.' % (me, s))
            for s in off: room_note(R, '%s asked for @%s, but that seat is not ticked.' % (me, s))
            if not local: return
            if R['cap'] == 0:
                room_note(R, '%s tagged %s. AI-to-AI turns are off (hop cap 0).' % (me, ', '.join('@' + s for s in local))); return
            if R['hops'] + 1 > R['cap']:
                R['paused'], R['why'], R['held'] = True, 'hop cap', list(dict.fromkeys((R['held'] if R['paused'] else []) + local))
                room_note(R, 'Paused: %d AI-to-AI turns in a row (the cap). %s is waiting on %s. Press Continue or write something.%s'
                          % (R['cap'], me, ', '.join('@' + s for s in local),
                             (' Paid / plan answers since your last message: %d.' % R['plan_calls']) if R.get('plan_calls') else ''))
                return
            R['hops'] += 1
            room_queue(R, local, ai_from=seat)
    finally:
        with ROOM_LOCK:
            if R['busy'] == seat: R['busy'] = None


def room_worker():
    while True:
        rid, seat, epoch, ai_from = ROOM_Q.get()
        R = ROOMS.get(rid)
        if not R: continue
        with ROOM_LOCK: R['waiting'] = max(0, R['waiting'] - 1)
        try: room_turn(R, seat, epoch, ai_from)
        except Exception as e: plog('AI Room: turn failed: %s' % e)


def room_worker_start():
    with ROOM_LOCK:
        t = ROOM_W['thread']
        if t and t.is_alive(): return
        t = threading.Thread(target=room_worker, daemon=True, name='ai-room'); ROOM_W['thread'] = t; t.start()


def room_stop(R, why):
    """Pause: nothing queued runs, an answer in progress is dropped when it arrives"""
    with ROOM_LOCK:
        R['epoch'] += 1; R['waiting'] = 0; R['paused'], R['why'], R['held'] = True, why, []


def room_say(R, text, files=None):
    text = str(text or '').strip()[:8000]
    if not text: raise ValueError('Write something first.')
    named, everyone = room_mentions(text)
    with ROOM_LOCK:
        R['paused'], R['why'], R['held'], R['hops'], R['plan_calls'] = False, '', [], 0, 0      # the owner spoke: hops start again
        if everyone: seats = [s for s in ROOM_ORDER if s in R['checked']]
        elif named: seats = [s for s in ROOM_ORDER if s in named]                 # naming a seat is the per-message opt-in
        else: seats = room_plain_to(R)
        room_add(R, OWNER_ID, text, to=['all'] if everyone else (seats or ['room']), files=files)
        if files: room_queue(R, ['#see'], ai_from=list(files))             # the local description comes first, so every seat can follow
        cmds = room_pull_cmds(text)
        try: auto = room_auto_notes(R)
        except Exception as e: auto = []; plog('AI Room: auto notes: %s' % e)
        if cmds or auto: room_queue(R, ['#pull'], ai_from={'by': None, 'cmds': cmds, 'auto': auto})      # Dec 4: before the seats
        if not seats: room_note(R, 'Nobody to answer: tick a free seat, or name one with @.'); return []
        if any(room_paid(s) for s in seats) and not user_may_pay():
            seats = [s for s in seats if not room_paid(s)]
            room_note(R, 'Paid seats are not allowed for this account.')
        room_queue(R, seats)
        return seats


def room_plain_to(R):
    """who a plain message goes to: the seat(s) the owner was last talking to (his last message named them, or was itself a
    plain one) while still ticked, else the first ticked free seat. Never a paid seat, and @all does not stick."""
    with ROOM_LOCK:
        mine = [x for x in R['lines'] if x['from'] == OWNER_ID]
        to = [s for s in (mine[-1].get('to') or []) if s in ROOM_SEATS and s in R['checked'] and not room_paid(s)] if mine else []
        return [s for s in ROOM_ORDER if s in to] or [s for s in ROOM_ORDER if s in R['checked'] and not room_paid(s)][:1]


def room_view(R, after=0):
    seats = []
    nokey = []
    for s in ROOM_ORDER:
        if not room_seat_installed(s) and s not in R['checked']:             # not set up here (no key / command): not listed, named in 'nokey' (90x)
            nokey.append(ROOM_SEATS[s]['name']); continue
        on, why = room_seat_state(s)
        what = ROOM_SEATS[s]['what']
        if room_agy(s) and s == 'gemini': what = 'Gemini through agy, on your Google AI plan (no API key): only when you name it' + ' - model: %s' % room_gem_model(R)
        elif ROOM_SEATS[s].get('prov'):
            mdl = room_prov(s)[1].get('model')
            if mdl: what += ' - model: %s' % mdl
        seats.append({'id': s, 'name': ROOM_SEATS[s]['name'], 'what': what, 'paid': room_paid(s), 'plan': room_plan(s), 'hosted': bool(ROOM_SEATS[s].get('prov')),
                      'alias': list(ROOM_SEATS[s]['alias']), 'checked': s in R['checked'], 'on': on, 'why': why})
    try: rooms = sorted(set(f[:-6] for f in os.listdir(room_dir()) if f.endswith('.jsonl')) | set(f[:-10] for f in os.listdir(room_dir()) if f.endswith('.meta.json')))
    except OSError: rooms = []
    with ROOM_LOCK:
        if R['id'] not in rooms: rooms = sorted(rooms + [R['id']])
        return {'room': R['id'], 'rooms': rooms, 'lines': [x for x in R['lines'] if x['id'] > after], 'last': R['lines'][-1]['id'] if R['lines'] else 0,
                'seats': seats, 'paused': R['paused'], 'why': R['why'], 'held': list(R['held']), 'hops': R['hops'], 'cap': R['cap'], 'caps': list(ROOM_CAPS),
                'busy': R['busy'], 'waiting': R['waiting'], 'tokens': R['tokens'], 'cost_usd': round(R['cost'], 4), 'keep': ROOM_KEEP, 'demo': bool(DEMO), 'nokey': nokey, 'plain_to': [ROOM_SEATS[s]['name'] for s in room_plain_to(R)], 'lookup': bool(R.get('lookup', True)), **room_board_view(R, rooms)}


def room_api_get(h, q):
    g = lambda k, d='': (q.get(k) or [d])[0] if isinstance(q.get(k), list) else (q.get(k) or d)
    try: after = int(g('after', '0') or 0)
    except ValueError: after = 0
    return room_view(room_get(g('room', 'main')), after)


def room_api_post(h, b):
    if not is_owner(): raise PermissionError('Only the owner can use the AI Room.')
    b = b or {}; act = b.get('action')
    R = room_get(b.get('new') if act == 'new' else b.get('room'))
    if act == 'say': room_say(R, b.get('text'), room_take_pending(R))
    elif act == 'seats':
        with ROOM_LOCK: R['checked'] = [s for s in ROOM_ORDER if s in (b.get('checked') or [])]
        room_save_meta(R)
    elif act == 'cap':
        if b.get('cap') not in ROOM_CAPS: raise ValueError('Hop cap is one of %s.' % ', '.join(map(str, ROOM_CAPS)))
        with ROOM_LOCK: R['cap'] = b['cap']
        room_save_meta(R)
    elif act == 'lookup':
        with ROOM_LOCK: R['lookup'] = bool(b.get('on')); R['look'] = None
        room_save_meta(R)
    elif act == 'pause':
        room_stop(R, 'you'); room_note(R, 'Paused by you. Waiting turns were dropped.')
    elif act == 'continue':
        with ROOM_LOCK:
            held = list(R['held']); R['paused'], R['why'], R['held'], R['hops'] = False, '', [], 0
            if held: room_queue(R, held, ai_from='continue')
    elif act == 'new': room_board_new(R, b); room_save_meta(R)
    elif not room_board_post(R, act, b): raise ValueError('Unknown action.')
    return room_view(R, int(b.get('after') or 0))


ext_route('GET', '/api/x/room', room_api_get)
ext_route('POST', '/api/x/room', room_api_post)
ext_route('GET', '/x/room.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_room.js')))
ext_page_script('/x/room.js')
ext_busy_check(lambda: ['AI Room: %s is answering in "%s"' % (ROOM_SEATS[R['busy']]['name'], R['id']) for R in list(ROOMS.values()) if R.get('busy')])

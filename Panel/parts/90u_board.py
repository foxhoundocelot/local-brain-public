# 90u_board.py - Board Rooms (Dec 3 2026): the AI Room grown into several saved rooms, each with its own team of AI seats.
# Builds on parts\90s_room.py (the room itself, the seats, the turns). Plan: C:\LocalAI\Handoff\PLAN-ai-room-v2-dispatch-dec3.md.
#
#   - a Board Room = a room with a name, a preset, a brief (what the room is for), a role per seat and its own libraries. All of it
#     is in Chats\rooms\<id>.meta.json next to the log, so a room is a saved thing that is called up again like any chat.
#   - 4 starter presets (Coding / War Room, 3D & Asset Studio, Lore & Drafting, Hardware & Shop Bench) + custom rooms.
#   - Debate (off by default, his switch): ticked paid / plan seats may be tagged by other AIs, inside the turn cap. At the cap the
#     page shows Continue (+N) and Do not continue; the second one drops what is queued and adds his line "Hold off for a sec
#     while I review." without waking anybody.
#   - pictures: up to 4 per message, kept in Chats\rooms\attachments\<room>\. The local vision checker writes a short description
#     into the room (so Minerva and the free seats can follow); the plan seats (agy, claude) may open the pictures themselves.
#     Pictures only, 8 MB each; never anything from Keys\ or the private settings files.
#   - Dispatch: one seat writes the agreed work order as fields, the PANEL builds the YAML hand-off from them, Tools\check_handoff.py
#     checks it, the page shows it with the live Callosum holds, and his click saves it in Handoff\. Nothing is started from here.
#
#   - Dec 4: the playtest doorway (PULL / LIST lines), the Eyes seat and the Bug Fix preset are in parts\90w_room_pull.py.
#
#   POST /api/x/room  more actions: debate, hold, room_set, attach, unattach, draft, draft_drop, dispatch      (owner only)
#   GET  /api/x/room/file?room=ID&f=NAME     one attached picture (owner only)
import base64 as _room_b64
ROOM_HOLD_TEXT = 'Hold off for a sec while I review.'
ROOM_PIC_EXT = ('.png', '.jpg', '.jpeg', '.webp', '.bmp')
ROOM_PIC_MAX, ROOM_PIC_N = 8 * 1024 * 1024, 4
ROOM_PRIVATE = ('panel-config.json', 'remote.json', 'nodes.json')
ROOM_PRESETS = {
    'coding': {'name': 'Coding / War Room', 'checked': ['minerva', 'gemini', 'agy-opus'], 'cap': 5,
               'libs': ['Project-Notes', 'Archive', 'Claude-History'],
               'roles': {'agy-opus': 'lead architect: propose the design and the order of the work', 'gemini': 'critic: look for what breaks and what was missed',
                         'minerva': 'librarian: bring the facts and file names from the library'},
               'brief': 'Plan code changes for Local-Brain and the game tools. End with a clear work order: files, steps, how it is tested.'},
    'studio': {'name': '3D & Asset Studio', 'checked': ['minerva', 'gemini', 'agy-opus'], 'cap': 5,
               'libs': ['Project-Notes', 'Archive'],
               'roles': {'gemini': 'eyes: say what the attached pictures show and what looks wrong', 'agy-opus': 'pipeline lead: say which step to change and how',
                         'minerva': 'librarian: bring what was decided before about this asset or style'},
               'brief': 'Review pictures, models and renders from the asset pipeline and decide what to change.'},
    'lore': {'name': 'Lore & Drafting', 'checked': ['minerva', 'thoth', 'groq', 'openrouter'], 'cap': 3,
             'libs': ['Project-Notes', 'Archive', 'Gemini-History'],
             'roles': {'minerva': 'keeper of the canon: say what is already written', 'thoth': 'writer: draft the longer text'},
             'brief': 'Stories, names, card text and drafts. Free seats only by default.'},
    'bench': {'name': 'Hardware & Shop Bench', 'checked': ['minerva', 'gemini', 'agy-opus'], 'cap': 5,
              'libs': ['Pinouts', 'Medical', 'Project-Notes'],
              'roles': {'minerva': 'bench book: pinouts, parts and notes from the library (works with the internet off)', 'gemini': 'second pair of eyes on photos and wiring',
                        'agy-opus': 'engineer: work out the cause and the safe next step'},
              'brief': 'Electronics, wiring, repairs and shop work. Minerva keeps working with the internet off.'},
}


def room_att_dir(rid): return J(room_dir(), 'attachments', room_id_ok(rid))


def room_pics(R):
    """full paths of the pictures attached to the lines a seat still sees (the newest ROOM_PIC_N)"""
    if not R: return []
    with ROOM_LOCK: last = [x for x in R['lines'] if x['from'] != 'room' or x.get('files')][-ROOM_KEEP:]      # Dec 4: + pulled pictures
    out = []
    for x in last:
        for f in x.get('files') or []:
            p = J(room_att_dir(R['id']), os.path.basename(str(f)))
            if os.path.isfile(p) and p not in out: out.append(p)
    return out[-ROOM_PIC_N:]


def room_attach_ok(path):
    """may this file be attached? Never the Keys folder, the private settings files or anything the plans inbox may not read."""
    full = os.path.realpath(path); low = full.lower().replace('/', '\\')
    if '\\keys\\' in low or os.path.basename(low) in ROOM_PRIVATE: return False
    try: return bool(plan_read_ok(full))
    except Exception: return False


def room_attach(R, b):
    with ROOM_LOCK:
        if len(R['pending']) >= ROOM_PIC_N: raise ValueError('%d pictures at most per message.' % ROOM_PIC_N)
    if b.get('path'):
        src = os.path.realpath(str(b['path']).strip().strip('"'))
        if not room_attach_ok(src): raise PermissionError('That file is private and cannot be attached (Keys folder and settings files never go into a room).')
        if not inside(src, ROOT) or not os.path.isfile(src): raise ValueError('Not found inside %s: %s' % (ROOT, src))
        name = os.path.basename(src)
        if not name.lower().endswith(ROOM_PIC_EXT): raise ValueError('Pictures only (%s).' % ', '.join(ROOM_PIC_EXT))
        if os.path.getsize(src) > ROOM_PIC_MAX: raise ValueError('That picture is larger than %d MB.' % (ROOM_PIC_MAX // 1048576))
        with open(src, 'rb') as f: data = f.read()
    else:
        name = os.path.basename(str(b.get('name') or '').replace('\\', '/'))
        if not name.lower().endswith(ROOM_PIC_EXT): raise ValueError('Pictures only (%s).' % ', '.join(ROOM_PIC_EXT))
        try: data = _room_b64.b64decode(str(b.get('data') or '').split(',')[-1], validate=False)
        except Exception: raise ValueError('The picture did not arrive whole.')
        if not data: raise ValueError('The picture is empty.')
        if len(data) > ROOM_PIC_MAX: raise ValueError('That picture is larger than %d MB.' % (ROOM_PIC_MAX // 1048576))
    d = room_att_dir(R['id']); os.makedirs(d, exist_ok=True)
    rel = '%s-%s' % (time.strftime('%m%d-%H%M%S'), re.sub(r'[^A-Za-z0-9._-]', '_', name)[-60:])
    n = 1
    while os.path.exists(J(d, rel)): n += 1; rel = '%s-%d-%s' % (time.strftime('%m%d-%H%M%S'), n, re.sub(r'[^A-Za-z0-9._-]', '_', name)[-60:])
    with open(J(d, rel), 'wb') as f: f.write(data)
    with ROOM_LOCK: R['pending'].append(rel)
    return rel


def room_take_pending(R):
    with ROOM_LOCK: files, R['pending'] = list(R.get('pending') or []), []
    return files


def room_see(R, epoch, files):
    """the local vision checker says what each attached picture shows, as a room line every seat gets. It is asked the normal way
    (vision_ask: loads itself only when its card has room); when it cannot look, the line says so."""
    for f in files or []:
        if epoch != R['epoch']: return
        p = J(room_att_dir(R['id']), os.path.basename(str(f)))
        try:
            q = ('Describe this picture in 3 to 5 plain sentences: what it shows, any text you can read in it, and anything that '
                 'looks wrong or broken.')
            by = 'the local vision checker'
            if DEMO: ans = '(demo) a picture named %s' % f
            elif room_eyes_node():                          # Dec 4: Eyes on the MSI Thin first, the Dell's vision checker when it is off
                ans, by = room_eyes_describe(p, q), 'Eyes (MSI Thin)'
            else: ans = str(vision_ask(p, 'Describe this picture in 3 to 5 plain sentences: what it shows, any text you can read in it, and anything that '
                                          'looks wrong or broken.', 300).get('answer') or '').strip()
            if not ans: raise RuntimeError('it gave no answer')
            room_add(R, 'room', 'Picture %s, as %s sees it: %s' % (f, by, ans[:1200]), pic=f)
        except Exception as e:
            room_add(R, 'room', 'Picture %s: no local description (%s). Only the plan seats (agy, Claude) can look at it themselves.' % (f, str(e)[:160]), pic=f)


# ----------------------------------------------------------------------------- rooms: presets, new, settings
def room_board_new(R, b):
    """a new Board Room: the preset's seats, roles, libraries, cap and brief, then what he typed. A room that already has lines or
    settings is only opened, never set up again."""
    with ROOM_LOCK:
        if R['lines'] or os.path.isfile(room_meta_path(R['id'])): return
        P = ROOM_PRESETS.get(str(b.get('preset') or ''))
        raw = str(b.get('new') or '').strip()
        if P:
            R.update(preset=str(b['preset']), checked=[s for s in ROOM_ORDER if s in P['checked']], roles=dict(P['roles']), libs=list(P['libs']),
                     cap=P['cap'], brief=P['brief'], auto_notes=list(P.get('auto_notes') or []))
        R['name'] = (raw or (P or {}).get('name') or R['id'])[:60]
        if str(b.get('brief') or '').strip(): R['brief'] = str(b['brief']).strip()[:600]
        R['debate'] = False                                   # Debate is never on by itself: it is his switch


def room_board_set(R, b):
    with ROOM_LOCK:
        if 'name' in b and str(b['name']).strip(): R['name'] = str(b['name']).strip()[:60]
        if 'brief' in b: R['brief'] = str(b['brief'] or '').strip()[:600]
        if isinstance(b.get('roles'), dict): R['roles'] = {k: str(v).strip()[:200] for k, v in b['roles'].items() if k in ROOM_SEATS and str(v).strip()}
        if 'libs' in b:
            have = lib_list()
            R['libs'] = [n for n in have if n in b['libs']] if isinstance(b['libs'], list) else None
            R['look'] = None
        if b.get('gem') in ('high', 'medium'): R['gem'] = b['gem']
    room_save_meta(R)


def room_hold(R):
    """Do not continue: what waits is dropped, an answer on its way is dropped, and his hold line goes into the room for every seat
    to see. Nobody is woken by it, and his next plain message still goes to who he was talking to."""
    with ROOM_LOCK:
        mine = [x for x in R['lines'] if x['from'] == OWNER_ID]
        to = (mine[-1].get('to') if mine else None) or ['room']
    room_stop(R, 'you')
    with ROOM_LOCK: R['paused'], R['why'], R['hops'], R['plan_calls'] = False, '', 0, 0
    room_add(R, OWNER_ID, ROOM_HOLD_TEXT, to=to)


# ----------------------------------------------------------------------------- Dispatch: the room's work order as a checked hand-off
ROOM_DRAFT_KEYS = ('done', 'next_steps', 'files_touched', 'dont_touch', 'waiting_on_owner', 'open_questions')      # Tools\check_handoff.py reads both owner keys
ROOM_DRAFT_ASK = ('Write the work order this room agreed on, as ONE JSON object and nothing else, with exactly these keys: "topic" (2 to 5 words, lowercase, '
                  'dashes between them), "goal" (one or two sentences), "done" (list: what is already decided or finished), "next_steps" (list: the '
                  'concrete steps to carry out, in order, with the full file paths the room named), "files_touched" (list), "dont_touch" (list), '
                  '"waiting_on_owner" (list), "open_questions" (list), "notes" (short text). Use only what was said in the room: do not invent '
                  'steps, files or decisions. Every list holds plain strings.')


def room_slug(t, rid):
    t = re.sub(r'-+', '-', re.sub(r'[^a-z0-9]+', '-', str(t or '').lower())).strip('-')[:40].strip('-')
    return t or 'board-room-' + rid


def room_yaml(d, R, by=''):
    """the hand-off file, built here from the seat's fields (models write broken YAML often; this cannot). Every value is a
    double-quoted string, which is valid YAML whatever is in it."""
    q = lambda v: json.dumps(re.sub(r'\s+', ' ', str(v)).strip(), ensure_ascii=False)
    def lst(k):
        v = d.get(k)
        items = [x for x in (v if isinstance(v, list) else [v] if v else []) if str(x).strip()]
        return '%s: []' % k if not items else '%s:\n%s' % (k, '\n'.join('  - ' + q(x) for x in items[:40]))
    name = R.get('name') or R['id']
    out = ['topic: ' + q(room_slug(d.get('topic'), R['id'])), 'written: ' + q(time.strftime('%Y-%m-%d %H:%M')),
           'session: ' + q('Board Room "%s" (work order%s)' % (name, (' written by ' + by) if by else '')),
           'goal: ' + q(d.get('goal') or 'Carry out what the Board Room "%s" agreed on.' % name), 'status: in_progress', 'branch: none', 'last_commit: none',
           lst('done'), 'running_now: []', lst('next_steps'), lst('files_touched'), lst('dont_touch'), lst('waiting_on_owner'), lst('open_questions'),
           'notes: ' + q(d.get('notes') or 'From the Board Room log Chats\\rooms\\%s.jsonl.' % R['id'])]
    return '\n'.join(out) + '\n'


def room_board_holds():
    """who holds which PC / card right now (the Callosum board), as plain lines for the Dispatch box"""
    try: return ['%s holds %s%s%s' % (e.get('chat'), ', '.join(e.get('holds') or []), (' for %s more min' % e['mins_left']) if (e.get('mins_left') or 0) > 0 else '',
                                      (': ' + str(e['doing'])[:90]) if e.get('doing') else '')
                 for e in cb_state().get('board') or [] if str(e.get('status')).lower() == 'live' and e.get('holds')]
    except Exception as e: return ['The Callosum board could not be read (%s).' % str(e)[:80]]


def room_draft(R, epoch, seat):
    """one seat writes the work order; runs in the room's worker like any turn"""
    def fail(why):
        with ROOM_LOCK:
            if epoch == R['epoch'] and R.get('draft'): R['draft'].update(state='failed', error=str(why)[:300])
    try:
        on, why = room_seat_state(seat)
        if not on: return fail('%s cannot write it: %s' % (ROOM_SEATS[seat]['name'], why))
        with ROOM_LOCK: last = [x for x in R['lines'] if x['from'] != 'room' or x.get('pic')][-40:]
        nm = lambda w: owner_name() if w == OWNER_ID else 'Room' if w == 'room' else ROOM_SEATS.get(w, {}).get('name', w)
        talk = '\n'.join('[%s] %s' % (nm(x['from']), str(x['text'])[:2500]) for x in last)
        if not talk: return fail('Nothing was said in this room yet.')
        if DEMO:
            mine = [x['text'] for x in last if x['from'] == OWNER_ID]
            d, tok = {'topic': 'demo work order', 'goal': 'Demo: ' + (mine[-1][:120] if mine else 'nothing said'), 'done': ['talked it through in the room'],
                      'next_steps': ['carry out what the room agreed on'], 'notes': 'demo draft: no model was asked'}, 0
        else:
            msgs = [{'role': 'system', 'content': 'You turn a group chat from ' + owner_name() + '\'s home AI cluster into a work order. You answer with one JSON object and nothing else.'},
                    {'role': 'user', 'content': talk + '\n\n' + ROOM_DRAFT_ASK}]
            text, tok, cost = room_ask(R, seat, msgs)
            m = re.search(r'\{.*\}', text or '', re.S)
            try: d = json.loads(m.group(0)) if m else None
            except ValueError: d = None
            if not isinstance(d, dict): return fail('%s did not answer in the asked form. Try again, or pick another seat.' % ROOM_SEATS[seat]['name'])
            with ROOM_LOCK: R['tokens'] += int(tok or 0); R['cost'] += float(cost or 0)
        y = room_yaml(d, R, ROOM_SEATS[seat]['name'])
        with ROOM_LOCK:
            if epoch != R['epoch'] or not R.get('draft'): return
            R['draft'].update(state='ready', yaml=y, error='', holds=room_board_holds())
    except Exception as e: fail(e)


def room_check_handoff(path):
    """[] when Tools\\check_handoff.py is happy with the file, else what it says is wrong"""
    tool = J(HERE, '..', 'Tools', 'check_handoff.py')
    if not os.path.isfile(tool): return ['Tools\\check_handoff.py is missing']
    exe = sys.executable
    if exe.lower().endswith('pythonw.exe') and os.path.isfile(exe[:-11] + 'python.exe'): exe = exe[:-11] + 'python.exe'
    try: r = subprocess.run([exe, tool, path], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60, creationflags=NOWIN, stdin=subprocess.DEVNULL)
    except Exception as e: return ['the check could not run: %s' % str(e)[:120]]
    if r.returncode == 0: return []
    return [ln.strip() for ln in ((r.stdout or '') + (r.stderr or '')).splitlines() if ln.strip()][:8] or ['the check failed']


def room_dispatch(R, text):
    """his click: check the hand-off and save it in Handoff\\. Nothing is started; the next chat (or he) picks the file up."""
    text = str(text or (R.get('draft') or {}).get('yaml') or '').replace('\r\n', '\n').strip() + '\n'
    if len(text) < 20: raise ValueError('There is no work order to save yet.')
    m = re.search(r'(?m)^topic:\s*"?([^"\n]+)', text)
    name = 'HANDOFF-%s-%s.yaml' % (room_slug(m.group(1) if m else '', R['id']), time.strftime('%Y%m%d-%H%M'))
    tmp = J(tempfile.gettempdir(), 'lb-room-' + name)
    with open(tmp, 'w', encoding='utf-8', newline='') as f: f.write(text)
    try: bad = room_check_handoff(tmp)
    finally:
        try: os.remove(tmp)
        except OSError: pass
    if bad: raise ValueError('Not saved: the hand-off did not pass the check. ' + ' | '.join(bad)[:700])
    d = J(ROOT, 'Handoff'); os.makedirs(d, exist_ok=True)
    with open(J(d, name), 'w', encoding='utf-8', newline='') as f: f.write(text)
    with ROOM_LOCK: R['draft'] = None
    room_note(R, 'Dispatched: the work order is saved as Handoff\\%s (checked by check_handoff.py). Nothing was started from here.' % name)
    return name


# ----------------------------------------------------------------------------- the page's extra data and actions
_ROOM_NAMES = {'at': 0, 'by': {}}
def room_board_view(R, rooms):
    if time.time() - _ROOM_NAMES['at'] > 5:
        by = {}
        for r in rooms:
            m = load_json(room_meta_path(r), {})
            try: t = os.path.getmtime(room_log_path(r))
            except OSError: t = 0
            by[r] = {'name': str((m if isinstance(m, dict) else {}).get('name') or ''), 't': t}
        _ROOM_NAMES.update(at=time.time(), by=by)
    by = _ROOM_NAMES['by']
    lst = []
    for r in rooms:
        t = by.get(r, {}).get('t') or 0
        lst.append({'id': r, 'name': (ROOMS[r].get('name') if r in ROOMS else by.get(r, {}).get('name')) or r,
                    'last': time.strftime('%m-%d %H:%M', time.localtime(t)) if t else ''})
    try: libs_all = lib_list()
    except Exception: libs_all = []
    with ROOM_LOCK:
        dr = R.get('draft')
        return {'name': R.get('name') or R['id'], 'preset': R.get('preset', ''), 'brief': R.get('brief', ''), 'roles': dict(R.get('roles') or {}),
                'libs': list(R['libs']) if R.get('libs') is not None else list(CFG.get('room_libs') or []), 'libs_all': libs_all,
                'debate': bool(R.get('debate')), 'gem': R.get('gem', 'high'), 'plan_calls': R.get('plan_calls', 0), 'pending': list(R.get('pending') or []),
                'room_list': lst, 'presets': [{'id': k, 'name': v['name'], 'brief': v['brief']} for k, v in ROOM_PRESETS.items()],
                'draft': dict(dr) if dr else None, 'hold_text': ROOM_HOLD_TEXT}


def room_board_post(R, act, b):
    """the Board Room actions; False = not one of mine"""
    if act == 'debate':
        with ROOM_LOCK:
            R['debate'] = b.get('on') is True
            if R['debate'] and R['cap'] in (0, 2): R['cap'] = 5          # Debate means "up to 5 turns" unless he picked 3 or 5 himself
        room_save_meta(R)
        room_note(R, 'Debate is ON: ticked paid / plan seats may answer each other, up to %d turns, then the room waits for you. The Claude-plan seats '
                     '(@claude, @fable, @opus, @sonnet) still answer only when you name them.' % R['cap'] if R['debate'] else 'Debate is off.')
    elif act == 'hold': room_hold(R)
    elif act == 'room_set': room_board_set(R, b)
    elif act == 'attach': room_attach(R, b)
    elif act == 'unattach':
        with ROOM_LOCK: R['pending'] = [f for f in R['pending'] if f != b.get('f')]
    elif act == 'draft':
        by = b.get('by') if b.get('by') in ROOM_SEATS else ''
        if not by:
            for s in ['minerva'] + [s for s in ROOM_ORDER if s in R['checked'] and not room_paid(s)]:
                if room_seat_state(s)[0]: by = s; break
        if not by: raise ValueError('No free seat is on to write the work order: pick a seat.')
        if room_paid(by) and not user_may_pay(): raise PermissionError('Paid seats are not allowed for this account.')
        with ROOM_LOCK: R['draft'] = {'state': 'working', 'by': ROOM_SEATS[by]['name'], 'yaml': '', 'error': '', 'holds': []}
        room_queue(R, ['#draft'], ai_from=by)
    elif act == 'draft_drop':
        with ROOM_LOCK: R['draft'] = None
    elif act == 'dispatch': room_dispatch(R, b.get('yaml'))
    else: return False
    return True


def room_file_get(h, q):
    if not is_owner(): raise PermissionError('Only the owner can open room pictures.')
    g = lambda k: (q.get(k) or [''])[0] if isinstance(q.get(k), list) else (q.get(k) or '')
    p = J(room_att_dir(g('room') or 'main'), os.path.basename(str(g('f'))))
    if not os.path.isfile(p) or not p.lower().endswith(ROOM_PIC_EXT): raise ValueError('No such picture.')
    return ('FILE', p)


ext_route('GET', '/api/x/room/file', room_file_get)

# callosum.py - the Corpus Callosum board: who is using which PC / card, until when (Nov 26, callosum chat).
# Every Claude chat and Local-Brain's own jobs read it before using cluster hardware (cluster-check skill, sections 2-5).
#
# The board is plain files, one per chat, so two chats never save over each other:
#   <Local-Brain>\Callosum\chats\<chat>.json   {"chat","pc","doing","holds":[...],"since","done_by","note"}
#   <Local-Brain>\Callosum\inbox\<chat>\<yyyymmdd-hhmm>-<from>.json   messages {"from","about","want","until","at"}
# A hold counts until done_by + 15 minutes; after that it is STALE (left behind): treat it as free.
# Files named lb-*.json are Local-Brain's own jobs (the panel writes them; parts\89zzzz_callosum.py).
#
#   python Tools\callosum.py list                                the board (also: double-click Callosum-Board.bat)
#   python callosum.py free pc1                                   every part of that PC: free or held by whom (no PC = all)
#   python callosum.py check pc1:unity pc2:card1                  exit 0 = all free, 1 = something is taken (says who)
#   python callosum.py claim my-chat pc1:unity pc2:card1 --doing "walk test" --mins 25     (or --until 15:30)
#   python callosum.py pick my-chat pc2 --doing "walk test" --mins 25      Unity run: pc2:unity + a free card, chosen for you
#   python callosum.py extend my-chat --mins 20                 running long: push done_by out
#   python callosum.py release my-chat                            all holds off, doing = idle (the file stays)
#   python callosum.py release my-chat pc2:card1                  just that one
#   python callosum.py message my-chat paint-chat --about pc1:unity --want "a 10 min Unity build" --until 16:00
#   python callosum.py inbox paint-chat [--done]                  your messages (--done moves them to inbox\<you>\read\)
#   python callosum.py rest am5 --why "driver update"   /  work am5  /  off ge76  /  pcs      Rest this PC (k8s round 1, see pc_main)
#   add --json to list / check / inbox for machine-readable output; --root <folder> for a test copy.
#
# A claim is refused while another chat holds one of the same names live (exit 2, says who and until when). --force only
# when the owner said so. This tool only ever writes the named chat's own file and new message files.
# Python: import callosum; callosum.board(), callosum.claim(...), callosum.release(...), callosum.post(...) (Local-Brain's jobs).
import argparse, datetime as dt, glob, json, os, re, socket, sys, time

STALE_AFTER_MIN = 15
DEFAULT_MINS = 30
NAME_RE = re.compile(r'^[a-z0-9][a-z0-9_.-]{0,47}$')
# the resource names table of the cluster-check skill (other <pc>:<thing> names are allowed, with a note)
# Dec 3 (part holds): a hold is on a PART of a PC, never on the PC. Every PC has the same kinds of part: each card by its
# name, igpu (the CPU's own graphics, where it has one), cpu (a heavy CPU job), unity (one build / editor run), blender, glia,
# plus its own services. Two chats on one PC are fine as long as they hold different parts. <pc>:* (the whole PC) is only for
# work that really needs all of it (a reboot, a driver or Windows job).
# Dec 8 (public build): the tables come from this install's Panel\site.json, key cluster.callosum_parts, so no PC names live in
# this file. Shape (every part optional):
#   {"cards":       {"<pc>": ["<card>", ...]},              each card by its name, igpu included where the PC has one
#    "services":    {"<pc>": ["<service>", ...]},           the PC's own services (llama, comfyui, glia, lmstudio...)
#    "unity_cards": {"<pc>": ["<card>", ...]},              the cards a Unity build / test may draw on, first choice first:
#                                                           the spare card or the igpu before the PC's best AI card (pick below);
#                                                           a PC not listed has one usable card: its Unity run claims <pc>:unity only
#    "open_pcs":    ["<pc>", ...]}                          PCs where any part name is fine (<pc>:anything)
# Every PC in "cards" also has cpu, unity and blender. No site.json or no key (a fresh install): empty tables, and every name
# is accepted without a note; list / claim / release / pick work the same.
BASE_PARTS = ['cpu', 'unity', 'blender']


def _site_file():
    base = os.environ.get('LOCALAI_ROOT') or os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
    return os.path.join(base, 'Panel', 'site.json')


def _load_tables(path=None):
    try:
        with open(path or _site_file(), encoding='utf-8-sig') as f: t = (json.load(f).get('cluster') or {}).get('callosum_parts') or {}
    except (OSError, ValueError, AttributeError): t = {}
    if not isinstance(t, dict): t = {}
    low = lambda d: {str(k).lower(): [str(x).lower() for x in (v or [])] for k, v in (d or {}).items()} if isinstance(d, dict) else {}
    cards, services = low(t.get('cards')), low(t.get('services'))
    parts = {pc: cards.get(pc, []) + BASE_PARTS + services.get(pc, []) for pc in list(dict.fromkeys(list(cards) + list(services)))}
    opn = {str(x).lower() for x in (t.get('open_pcs') or []) if isinstance(t.get('open_pcs'), list)}
    return cards, parts, low(t.get('unity_cards')), opn


CARDS, PARTS, UNITY_CARDS, OPEN_PCS = _load_tables()
KNOWN = {'%s:%s' % (pc, x) for pc, xs in PARTS.items() for x in xs} | {'panel-restart'}


def default_root():
    r = os.environ.get('CALLOSUM_DIR')
    if r: return r
    base = os.environ.get('LOCALAI_ROOT') or os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')     # Dec 8: the folder above Tools
    return os.path.join(base, 'Callosum')


def _root(root): return root or default_root()


def ensure(root=None):
    root = _root(root)
    for d in ('chats', 'inbox'): os.makedirs(os.path.join(root, d), exist_ok=True)
    return root


# ---------------------------------------------------------------- time
def now_dt(): return dt.datetime.now().astimezone()


def iso(t): return t.astimezone().isoformat(timespec='minutes')


def parse_time(s, ref=None):
    """ISO time ("2026-11-22T15:28-05:00"; seconds or no offset are fine) or a plain "HH:MM" (the next time it comes round)"""
    if not s: return None
    s = str(s).strip(); ref = ref or now_dt()
    m = re.fullmatch(r'(\d{1,2}):(\d\d)', s)
    if m:
        if int(m.group(1)) > 23 or int(m.group(2)) > 59: return None
        t = ref.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
        if t < ref - dt.timedelta(minutes=60): t += dt.timedelta(days=1)       # "02:00" said at 23:00 = tomorrow
        return t
    try: t = dt.datetime.fromisoformat(s.replace('Z', '+00:00'))
    except ValueError: return None
    return t.astimezone() if t.tzinfo else t.replace(tzinfo=ref.tzinfo)


def when(t, ref=None):
    """'15:28 (in 12 min)' / '15:28 (40 min ago)'"""
    ref = ref or now_dt()
    m = round((t - ref).total_seconds() / 60)
    rel = 'now' if m == 0 else ('in %d min' % m if m > 0 else '%d min ago' % -m)
    if abs(m) >= 90: rel = ('in %.1f h' % (m / 60)) if m > 0 else ('%.1f h ago' % (-m / 60))
    day = '' if t.astimezone().date() == ref.date() else t.astimezone().strftime('%b %d ')
    return '%s%s (%s)' % (day, t.astimezone().strftime('%H:%M'), rel)


# ---------------------------------------------------------------- names
def chat_name(s):
    n = str(s or '').strip().lower()
    if not NAME_RE.match(n): raise ValueError('chat name %r: use a short topic name like kc-chat (a-z, 0-9, - _ .)' % s)
    return n


def hold_name(s):
    h = str(s or '').strip().lower()
    if not re.fullmatch(r'panel-restart|[a-z0-9]+:[a-z0-9*._-]+', h): raise ValueError('resource %r: use names like pc:unity or pc:card (a PC name, a colon, a part)' % s)
    return h


def unknown_names(holds):
    if not PARTS: return []                            # no table on this install: every name is fine
    return [h for h in holds if h not in KNOWN and h.split(':')[0] not in OPEN_PCS]


def same(a, b):
    """true when two resource names mean the same thing (pc:* covers every pc:x)"""
    if a == b: return True
    pa, pb = a.split(':')[0], b.split(':')[0]
    return pa == pb and (a.endswith(':*') or b.endswith(':*'))


# ---------------------------------------------------------------- files
def chat_file(chat, root=None): return os.path.join(_root(root), 'chats', chat_name(chat) + '.json')


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = '%s.tmp-%d' % (path, os.getpid())
    with open(tmp, 'w', encoding='utf-8', newline='') as f: f.write(json.dumps(data, indent=1, ensure_ascii=False) + '\n')
    for i in range(20):                       # Windows: a reader holding the file open makes replace fail for a moment
        try: os.replace(tmp, path); return
        except PermissionError:
            if i == 19: raise
            time.sleep(0.1)


def read_chat(chat, root=None):
    try:
        with open(chat_file(chat, root), encoding='utf-8-sig') as f: d = json.load(f)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError): return None


def status(entry, ref=None):
    """('idle'|'live'|'stale', why) for one board entry"""
    ref = ref or now_dt()
    holds = entry.get('holds') or []
    if not holds: return 'idle', ''
    t = parse_time(entry.get('done_by'), ref)
    if t is None: return 'stale', 'no readable done_by'
    if ref > t + dt.timedelta(minutes=STALE_AFTER_MIN): return 'stale', 'left behind: done_by passed %s' % when(t, ref).split('(')[1].rstrip(')')
    if ref > t: return 'live', 'overdue: stale in %d min' % max(1, round((t + dt.timedelta(minutes=STALE_AFTER_MIN) - ref).total_seconds() / 60))
    return 'live', ''


def board(root=None, ref=None):
    """every chat file: live first, then stale, broken, idle; each with 'status', 'why', 'mins_left', 'panel_job' added"""
    ref = ref or now_dt(); out = []
    for f in sorted(glob.glob(os.path.join(_root(root), 'chats', '*.json'))):
        name = os.path.basename(f)[:-5]
        try:
            with open(f, encoding='utf-8-sig') as fh: e = json.load(fh)
            if not isinstance(e, dict): raise ValueError('not a JSON object')
        except (OSError, ValueError) as ex:
            out.append({'chat': name, 'holds': [], 'doing': '', 'status': 'broken', 'why': 'unreadable file: %s' % str(ex)[:80],
                        'file': f, 'mins_left': None, 'panel_job': name.startswith('lb-')}); continue
        e = dict(e); e.setdefault('chat', name)
        hs = e.get('holds') or []
        e['holds'] = [str(h).lower() for h in (hs if isinstance(hs, list) else [hs]) if h]
        e['status'], e['why'] = status(e, ref); e['file'] = f
        t = parse_time(e.get('done_by'), ref)
        e['mins_left'] = round((t - ref).total_seconds() / 60) if t else None
        e['panel_job'] = name.startswith('lb-')
        out.append(e)
    order = {'live': 0, 'stale': 1, 'broken': 2, 'idle': 3}
    out.sort(key=lambda e: (order.get(e['status'], 9), e['panel_job'], e['chat']))
    return out


def who_has(resource, root=None, ref=None, exclude=None):
    """live entries that hold this resource (or one it overlaps with); exclude = a chat name to leave out (yourself)"""
    r = hold_name(resource)
    return [e for e in board(root, ref) if e['status'] == 'live' and e['chat'] != exclude and any(same(r, h) for h in e['holds'])]


def free(pc, root=None, ref=None):
    """every part of one PC: [{'resource', 'free', 'chat', 'doing', 'done_by'}], the table's parts first, then anything else
    a chat holds there. A live <pc>:* hold takes every part."""
    pc = str(pc or '').strip().lower().split(':')[0]
    if not re.fullmatch(r'[a-z0-9]+', pc): raise ValueError('PC %r: use a short PC name (letters and digits, as on the board)' % pc)
    ref = ref or now_dt()
    live = [e for e in board(root, ref) if e['status'] == 'live']
    names = ['%s:%s' % (pc, x) for x in PARTS.get(pc, [])]
    for e in live:
        names += [h for h in e['holds'] if h.split(':')[0] == pc and not h.endswith(':*') and h not in names]
    out = []
    for r in names:
        hs = [e for e in live if any(same(r, h) for h in e['holds'])]
        row = {'resource': r, 'free': not hs, 'chat': '', 'doing': '', 'done_by': ''}
        if hs: row.update(chat=', '.join(e['chat'] for e in hs), doing=hs[0].get('doing', ''), done_by=hs[0].get('done_by', ''))
        out.append(row)
    return out


def unity_card_note(holds, old=()):
    """a Unity claim that names no card of that PC: the words to say so (others cannot tell which card the build draws on)"""
    out = []
    mine = [str(h).lower() for h in list(holds) + list(old)]
    for h in holds:
        pc, _, part = str(h).lower().partition(':')
        cards = CARDS.get(pc) or []
        if part != 'unity' or len(cards) < 2: continue
        if any(m == pc + ':*' or (m.split(':')[0] == pc and m.split(':')[-1] in cards) for m in mine): continue
        out.append('note: %s:unity alone does not say which card the build draws on. Add the card (%s) so the others know it is taken.' % (
            pc, ' / '.join('%s:%s' % (pc, c) for c in cards)))
    return out


def _done_by(until=None, mins=None, ref=None):
    ref = ref or now_dt()
    if until:
        t = parse_time(until, ref)
        if t is None: raise ValueError('until %r: use HH:MM or an ISO time' % until)
        return t
    return ref + dt.timedelta(minutes=float(mins if mins is not None else DEFAULT_MINS))


def post(chat, holds, doing='', done_by=None, pc=None, note='', root=None, since=None):
    """write the whole chat file as given (no conflict check). Local-Brain's own jobs use this for their lb-* files."""
    chat = chat_name(chat); holds = list(dict.fromkeys(hold_name(h) for h in holds or []))
    ref = now_dt()
    e = {'chat': chat, 'pc': (pc or socket.gethostname()).lower(), 'doing': doing or ('idle' if not holds else ''),
         'holds': holds, 'since': since or iso(ref),
         'done_by': iso(done_by) if isinstance(done_by, dt.datetime) else (done_by or iso(ref)), 'note': note or ''}
    ensure(root); _write_json(chat_file(chat, root), e)
    return e


def claim(chat, holds, doing='', until=None, mins=None, pc=None, note='', force=False, root=None):
    """add holds to your own file. Returns (ok, entry, conflicts); nothing is written when another chat holds one live."""
    chat = chat_name(chat); new = [hold_name(h) for h in holds]
    if not new: raise ValueError('say which resources to hold (e.g. pc:unity)')
    ref = now_dt()
    t = _done_by(until, mins, ref)                     # a bad --until stops here, before anything is written
    conflicts = []
    for h in new:
        for e in who_has(h, root, ref, exclude=chat):
            conflicts.append({'resource': h, 'chat': e['chat'], 'doing': e.get('doing', ''), 'done_by': e.get('done_by', ''), 'pc': e.get('pc', '')})
    if conflicts and not force: return False, read_chat(chat, root), conflicts
    old = read_chat(chat, root) or {}
    keep = (old.get('holds') or []) if status(old, ref)[0] == 'live' else []      # a stale old claim is not carried on
    allh = list(dict.fromkeys([str(h).lower() for h in keep] + new))
    old_t = parse_time(old.get('done_by'), ref) if keep else None
    if old_t and old_t > t and not until and mins is None: t = old_t           # adding a hold never shortens a longer claim
    e = post(chat, allh, doing or (old.get('doing') if keep else '') or '', t, pc or old.get('pc'), note or old.get('note') or '', root,
             since=old.get('since') if keep else None)
    return True, e, conflicts


def pick(chat, pc, doing='', until=None, mins=None, root=None, want=None):
    """Dec 3: the automatic card choice for a Unity run. Takes <pc>:unity plus the first free card of UNITY_CARDS[pc] (want =
    your own order of card names). Returns (ok, card or '', entry, why); nothing is claimed when Unity or every card is taken."""
    chat = chat_name(chat); pc = str(pc or '').strip().lower().split(':')[0]
    if not re.fullmatch(r'[a-z0-9]+', pc): raise ValueError('PC %r: use a short PC name (letters and digits, as on the board)' % pc)
    ref = now_dt()
    busy = who_has(pc + ':unity', root, ref, exclude=chat)
    if busy: return False, '', read_chat(chat, root), '%s:unity is held by %s until %s' % (pc, busy[0]['chat'], busy[0].get('done_by', '?'))
    cards = [str(c).lower() for c in (want or UNITY_CARDS.get(pc) or [])]
    card = next((c for c in cards if not who_has('%s:%s' % (pc, c), root, ref, exclude=chat)), '')
    if cards and not card: return False, '', read_chat(chat, root), 'every card a Unity run may use on %s is held (%s)' % (pc, ', '.join(cards))
    okc, e, conf = claim(chat, [pc + ':unity'] + (['%s:%s' % (pc, card)] if card else []), doing, until, mins, root=root)
    if not okc: return False, '', e, '%s was taken a moment ago by %s' % (conf[0]['resource'], conf[0]['chat'])
    return True, card, e, ''


def extend(chat, until=None, mins=None, root=None):
    e = read_chat(chat, root)
    if not e: raise ValueError('%s has no board file yet: claim first' % chat_name(chat))
    e['done_by'] = iso(_done_by(until, mins))
    _write_json(chat_file(chat, root), e)
    return e


def release(chat, holds=None, root=None):
    """take holds off (all when none are named); doing = idle when nothing is left. The file stays."""
    e = read_chat(chat, root)
    if not e: return None
    drop = [hold_name(h) for h in holds or []]
    left = [h for h in (e.get('holds') or []) if drop and not any(same(str(h).lower(), d) for d in drop)]
    e['holds'] = left
    if not left: e['doing'] = 'idle'; e['done_by'] = iso(now_dt())
    _write_json(chat_file(chat, root), e)
    return e


# ---------------------------------------------------------------- messages
def message(frm, to, about='', want='', until='', root=None):
    """a new file in the other chat's inbox (never edits one). Returns its path."""
    frm, to = chat_name(frm), chat_name(to)
    d = os.path.join(ensure(root), 'inbox', to); os.makedirs(d, exist_ok=True)
    ref = now_dt(); base = '%s-%s' % (ref.strftime('%Y%m%d-%H%M'), frm)
    data = {'from': frm, 'about': about, 'want': want, 'until': until, 'at': iso(ref)}
    for i in range(1, 100):
        p = os.path.join(d, base + ('' if i == 1 else '-%d' % i) + '.json')
        try: fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError: continue
        with os.fdopen(fd, 'w', encoding='utf-8', newline='') as f: f.write(json.dumps(data, indent=1, ensure_ascii=False) + '\n')
        return p
    raise RuntimeError('inbox of %s: too many messages this minute' % to)


def inbox(chat, root=None):
    d = os.path.join(_root(root), 'inbox', chat_name(chat)); out = []
    fs = glob.glob(os.path.join(d, '*.json'))
    for f in sorted(fs, key=lambda f: (os.path.basename(f)[:13], os.path.getmtime(f), len(f), f)):     # oldest first; x.json before x-2.json
        try:
            with open(f, encoding='utf-8-sig') as fh: m = json.load(fh)
        except (OSError, ValueError): m = {'from': '?', 'about': '(unreadable message)'}
        m = m if isinstance(m, dict) else {'about': str(m)}
        m['file'] = f; out.append(m)
    return out


def inbox_done(chat, root=None):
    """move your read messages to inbox\\<you>\\read\\ (only your own inbox)"""
    d = os.path.join(_root(root), 'inbox', chat_name(chat)); rd = os.path.join(d, 'read'); n = 0
    for m in inbox(chat, root):
        os.makedirs(rd, exist_ok=True)
        os.replace(m['file'], os.path.join(rd, os.path.basename(m['file']))); n += 1
    return n


# ---------------------------------------------------------------- text
def line(e, ref=None):
    ref = ref or now_dt()
    t = parse_time(e.get('done_by'), ref)
    tag = {'live': 'LIVE', 'stale': 'stale', 'idle': 'idle', 'broken': 'BROKEN'}.get(e['status'], e['status'])
    holds = ', '.join(e.get('holds') or []) or '-'
    s = '  %-6s %-18s %-28s' % (tag, e['chat'][:18], holds[:60])
    if e['status'] in ('live', 'stale') and t: s += ' until %s' % when(t, ref)
    if e.get('doing') and e['status'] != 'idle': s += '  - %s' % str(e['doing'])[:70]
    if e.get('pc') and e['status'] != 'idle': s += '  [%s]' % e['pc']
    if e.get('why'): s += '  (%s)' % e['why']
    return s


def show_board(root=None, every=False):
    ref = now_dt(); b = board(root, ref)
    print('CORPUS CALLOSUM BOARD  %s   (%s)' % (ref.strftime('%Y-%m-%d %H:%M'), os.path.join(_root(root), 'chats')))
    shown = [e for e in b if every or e['status'] != 'idle']
    if not shown: print('  nobody holds anything right now')
    for e in shown: print(line(e, ref))
    idle = [e['chat'] for e in b if e['status'] == 'idle']
    if idle and not every: print('  idle: %s' % ', '.join(idle))
    if any(e['status'] == 'stale' for e in b): print('  stale = left behind (done_by + %d min passed): treat as free' % STALE_AFTER_MIN)


# ---------------------------------------------------------------- Rest this PC (k8s ideas round 1, Dec 8 2026)
# <board folder>\pc-state.json: {"am5": {"mode": "rest", "why": "driver update", "since": "...", "by": "..."}}. Modes: work (also: not in
# the file), rest (finish what runs, take nothing new), off (the owner says it is gone). Local-Brain's runner, Glia, picture
# hand-out and Blender builds give a resting PC nothing new (Panel\parts\94x_k8s_pcs.py). Keys are board names (am5, z440 ...).
#   python callosum.py rest am5 --why "driver update"     python callosum.py work am5     python callosum.py off ge76     python callosum.py pcs
PC_MODES = ('work', 'rest', 'off')


def pc_state_file(root=None): return os.path.join(_root(root), 'pc-state.json')


def pc_key(pc):
    """a PC name as the board writes it: site.json cluster.callosum_names, else the name without "desktop-" """
    w = str(pc or '').strip()
    if w.lower() in ('hub', 'this', 'local', 'local-brain'): w = socket.gethostname() or w
    try:
        with open(_site_file(), encoding='utf-8-sig') as f: names = (json.load(f).get('cluster') or {}).get('callosum_names') or {}
    except (OSError, ValueError, AttributeError): names = {}
    m = {str(k).upper(): str(v) for k, v in names.items()} if isinstance(names, dict) else {}
    if w.upper() in m: return m[w.upper()].lower()
    return re.sub(r'[^a-z0-9]', '', re.sub(r'^desktop-', '', w.lower())) or ''


def pc_states(root=None):
    try:
        with open(pc_state_file(root), encoding='utf-8-sig') as f: d = json.load(f)
    except (OSError, ValueError): return {}
    return {str(k).lower(): v for k, v in d.items() if isinstance(v, dict) and v.get('mode') in PC_MODES} if isinstance(d, dict) else {}


def pc_set(pc, mode, why='', by='', root=None):
    mode = str(mode or '').lower()
    if mode not in PC_MODES: raise ValueError('mode is work, rest or off')
    k = pc_key(pc)
    if not k or not NAME_RE.match(k): raise ValueError('not a PC name: %s' % pc)
    ensure(root)
    try:
        with open(pc_state_file(root), encoding='utf-8-sig') as f: d = json.load(f)
        if not isinstance(d, dict): d = {}
    except (OSError, ValueError): d = {}
    if mode == 'work': d.pop(k, None)
    else: d[k] = {'mode': mode, 'why': str(why or '')[:120], 'since': now_dt().isoformat(timespec='minutes')[:16], 'by': str(by or 'board tool')[:40]}
    _write_json(pc_state_file(root), d)
    return k, d.get(k)


def pc_main(argv):
    """rest / work / off / pcs (kept apart from the board's own commands)"""
    p = argparse.ArgumentParser(prog='callosum')
    p.add_argument('--root'); sp = p.add_subparsers(dest='cmd')
    for c, h in (('rest', 'rest a PC: it finishes what runs, Local-Brain gives it nothing new'), ('work', 'back to work'), ('off', 'mark a PC as off (gone)')):
        a = sp.add_parser(c, help=h); a.add_argument('pc'); a.add_argument('--why', default=''); a.add_argument('--by', default='')
        a.add_argument('--root', default=argparse.SUPPRESS)
    a = sp.add_parser('pcs', help='which PCs rest'); a.add_argument('--json', action='store_true'); a.add_argument('--root', default=argparse.SUPPRESS)
    o = p.parse_args(argv)
    try:
        if o.cmd == 'pcs':
            d = pc_states(o.root)
            if o.json: print(json.dumps(d, indent=1, ensure_ascii=False)); return 0
            for k, e in sorted(d.items()): print('%-10s %-5s since %s  %s' % (k, e.get('mode'), str(e.get('since') or '')[:16], e.get('why') or ''))
            if not d: print('every PC is at work')
            return 0
        k, e = pc_set(o.pc, o.cmd, o.why, o.by, o.root)
        if o.cmd != 'work' and PARTS and k not in PARTS:
            print('note: %s is not in the PC table of this board (%s): check the name, Local-Brain matches it to a PC by its board name' % (k, ', '.join(sorted(PARTS))))
        print('%s: %s' % (k, 'back at work' if o.cmd == 'work' else ('%s%s' % ('resting' if o.cmd == 'rest' else 'off', ' (%s)' % o.why if o.why else ''))))
        return 0
    except ValueError as e:
        print('error: %s' % e); return 3


def main(argv=None):
    av = list(sys.argv[1:] if argv is None else argv)                   # rest / work / off / pcs: Rest this PC (see pc_main)
    first = next((x for k, x in enumerate(av) if not x.startswith('-') and not (k and av[k - 1] == '--root')), '')
    if first in ('rest', 'work', 'off', 'pcs'): return pc_main(av)
    p = argparse.ArgumentParser(prog='callosum', description='Corpus Callosum board: who uses which PC / card, until when.')
    p.add_argument('--root', help='board folder (default C:\\LocalAI\\Callosum)')
    sp = p.add_subparsers(dest='cmd')
    a = sp.add_parser('list', help='show the board'); a.add_argument('--json', action='store_true'); a.add_argument('--all', action='store_true', help='also idle chats, one per line')
    a = sp.add_parser('check', help='exit 0 if all free, 1 if any is taken'); a.add_argument('holds', nargs='+')
    a.add_argument('--me', help='your chat name (your own holds do not count)'); a.add_argument('--json', action='store_true')
    a = sp.add_parser('free', help='the parts of a PC: which are free, which are held'); a.add_argument('pcs', nargs='*'); a.add_argument('--json', action='store_true')
    a = sp.add_parser('pick', help='Unity run: claim <pc>:unity plus a free card of that PC, chosen for you'); a.add_argument('chat'); a.add_argument('pc')
    a.add_argument('--doing', default=''); a.add_argument('--until'); a.add_argument('--mins', type=float); a.add_argument('--json', action='store_true')
    a.add_argument('--want', nargs='+', help='your own order of cards, e.g. --want igpu 2060s')
    a = sp.add_parser('claim', help='hold resources'); a.add_argument('chat'); a.add_argument('holds', nargs='+')
    a.add_argument('--doing', default=''); a.add_argument('--until'); a.add_argument('--mins', type=float); a.add_argument('--pc'); a.add_argument('--note', default='')
    a.add_argument('--force', action='store_true', help='claim even if someone holds it (only when the owner said so)')
    a = sp.add_parser('extend', help='push done_by out'); a.add_argument('chat'); a.add_argument('--until'); a.add_argument('--mins', type=float)
    a = sp.add_parser('release', help='let go (all, or the named ones)'); a.add_argument('chat'); a.add_argument('holds', nargs='*')
    a = sp.add_parser('message', help='leave another chat a message'); a.add_argument('frm'); a.add_argument('to')
    a.add_argument('--about', default=''); a.add_argument('--want', default=''); a.add_argument('--until', default='')
    a = sp.add_parser('inbox', help='your messages'); a.add_argument('chat'); a.add_argument('--done', action='store_true'); a.add_argument('--json', action='store_true')
    o = p.parse_args(argv)
    root = o.root
    try:
        if o.cmd in (None, 'list'):
            if getattr(o, 'json', False): print(json.dumps(board(root), indent=1, ensure_ascii=False))
            else: show_board(root, getattr(o, 'all', False))
            return 0
        if o.cmd == 'check':
            taken = []
            for h in o.holds:
                for e in who_has(h, root, exclude=chat_name(o.me) if o.me else None):
                    taken.append({'resource': hold_name(h), 'chat': e['chat'], 'doing': e.get('doing', ''), 'done_by': e.get('done_by', '')})
            if o.json: print(json.dumps({'free': not taken, 'taken': taken}, indent=1))
            else:
                for t in taken:
                    d = parse_time(t['done_by'])
                    print('TAKEN %s: %s (%s) until %s' % (t['resource'], t['chat'], t['doing'], when(d) if d else '?'))
                if not taken: print('free: %s' % ', '.join(o.holds))
            return 1 if taken else 0
        if o.cmd == 'free':
            pcs = [str(p).lower() for p in o.pcs] or sorted(PARTS)
            res = {p.split(':')[0]: free(p, root) for p in pcs}
            if o.json: print(json.dumps(res, indent=1, ensure_ascii=False)); return 0
            for pc, rows in res.items():
                print('%s   free: %s' % (pc.upper(), ', '.join(r['resource'].split(':', 1)[1] for r in rows if r['free']) or '-'))
                for r in rows:
                    if r['free']: continue
                    t = parse_time(r['done_by'])
                    print('  HELD %-14s %s until %s  - %s' % (r['resource'], r['chat'], when(t) if t else '?', str(r['doing'])[:70]))
                if not rows: print('  (no parts listed for %s and nothing held there)' % pc)
            return 0
        if o.cmd == 'pick':
            okp, card, e, why = pick(o.chat, o.pc, o.doing, o.until, o.mins, root, o.want)
            if o.json: print(json.dumps({'ok': okp, 'card': card, 'why': why, 'holds': (e or {}).get('holds') or []}, indent=1))
            elif not okp: print('Nothing claimed: %s' % why)
            else:
                print('claimed: %s until %s' % (', '.join(e['holds']), when(parse_time(e['done_by']))))
                if card: print('card: %s  - on that PC, before the run:  Set-GPU-For-App.bat "<the .exe>" %s' % (card, card))
            return 0 if okp else 2
        if o.cmd == 'claim':
            unk = unknown_names([hold_name(h) for h in o.holds])
            if unk: print('note: not in the resource names table: %s (claimed anyway)' % ', '.join(unk))
            ok, e, conf = claim(o.chat, o.holds, o.doing, o.until, o.mins, o.pc, o.note, o.force, root)
            for c in conf:
                t = parse_time(c['done_by'])
                print('%s %s: %s holds it (%s) until %s' % ('TAKEN' if not ok else 'FORCED over', c['resource'], c['chat'], c['doing'], when(t) if t else '?'))
            if not ok:
                print('Nothing claimed. Leave them a message:  python %s message %s %s --about %s --want "..."' % (
                    os.path.abspath(__file__), chat_name(o.chat), conf[0]['chat'], conf[0]['resource']))
                return 2
            for n in unity_card_note([hold_name(h) for h in o.holds], e['holds']): print(n)
            if o.until is None and o.mins is None: print('note: no --until / --mins given, done_by is %d min from now' % DEFAULT_MINS)
            print('claimed: %s until %s' % (', '.join(e['holds']), when(parse_time(e['done_by']))))
            return 0
        if o.cmd == 'extend':
            e = extend(o.chat, o.until, o.mins, root); print('%s: done_by now %s' % (e['chat'], when(parse_time(e['done_by'])))); return 0
        if o.cmd == 'release':
            e = release(o.chat, o.holds, root)
            if e is None: print('%s has no board file: nothing to release' % chat_name(o.chat)); return 0
            print('%s: %s' % (e['chat'], ('still holds ' + ', '.join(e['holds'])) if e['holds'] else 'idle, nothing held')); return 0
        if o.cmd == 'message':
            print('left: %s' % message(o.frm, o.to, o.about, o.want, o.until, root)); return 0
        if o.cmd == 'inbox':
            ms = inbox(o.chat, root)
            if o.json: print(json.dumps(ms, indent=1, ensure_ascii=False))
            else:
                for m in ms:
                    print('  %s from %s: about %s - wants %s%s' % (str(m.get('at', ''))[:16], m.get('from'), m.get('about') or '-',
                                                                   m.get('want') or '-', (' until ' + m['until']) if m.get('until') else ''))
                if not ms: print('  no messages for %s' % chat_name(o.chat))
            if o.done: print('moved %d to read\\' % inbox_done(o.chat, root))
            return 0
    except ValueError as e:
        print('error: %s' % e); return 3
    return 0


if __name__ == '__main__':
    sys.exit(main())

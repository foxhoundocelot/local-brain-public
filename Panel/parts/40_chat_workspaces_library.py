# ----------------------------------------------------------------------------- chat history (saved on this PC)
# Every chat is a file in C:\LocalAI\Chats. Long chats are fitted to what the model can hold: the newest messages go as
# they are, and the older part is replaced by a short summary Minerva writes once and keeps in the file.
CHAT_DIR = J(ROOT, 'Chats'); os.makedirs(CHAT_DIR, exist_ok=True)
# ----------------------------------------------------------------------------- v38: workspaces (accounts) and the Brain repo
# Everyone on the home network can chat with the local AI from Local-Brain or any Neuron/Cortex window, in their own
# workspace: own chats, own memory, own past-chat search. the owner's workspace (the existing chats and
# memory, still in C:\LocalAI\Chats and Memory). Other accounts live in C:\LocalAI\Brain\Users\<id>. Guest saves nothing.
# A PIN is optional per account. Accounts other than the owner's can't use paid services or the chat AI's tools unless allowed.
# The whole lot (every account, shared notes, docs, handoffs) is mirrored to the storage location in site.json (storage.brain_mirror).
BRAIN_DIR = J(ROOT, 'Brain'); os.makedirs(J(BRAIN_DIR, 'Users'), exist_ok=True); os.makedirs(J(BRAIN_DIR, 'Shared'), exist_ok=True)
USERS_FILE = J(BRAIN_DIR, 'users.json')
SHARED_FILE = J(BRAIN_DIR, 'Shared', 'shared-notes.md')
def _ws_owner_guess():
    """Dec 4 (modular-core): the owner's account id is no longer written in the code. site.json owner.id, else the one account
    users.json marks as the owner (every install from before Dec 4 has exactly one), else 'owner' for a new install. A damaged
    users.json is put back from its backup first, so a crash never makes a second, PIN-less owner."""
    v = site('owner.id')
    if v: return re.sub(r'[^a-z0-9_-]', '', str(v).lower())[:30] or 'owner'
    u = load_json(USERS_FILE, None)
    if not isinstance(u, dict) and os.path.isfile(USERS_FILE) and settings_restore(USERS_FILE): u = load_json(USERS_FILE, None)
    if isinstance(u, dict):
        own = [k for k, x in u.items() if isinstance(x, dict) and x.get('owner')]
        if len(own) == 1: return own[0]
    return 'owner'
OWNER_ID, GUEST_ID = _ws_owner_guess(), 'guest'
USER_TL = threading.local()
USERS_LOCK = threading.Lock()
def users_load():
    with USERS_LOCK:
        u = load_json(USERS_FILE, None)
        lost = False
        if not isinstance(u, dict):
            # audit A5: a crash-damaged users.json is put back from Old\settings; it is never quietly replaced by an owner with no PIN
            if os.path.isfile(USERS_FILE): lost = not settings_restore(USERS_FILE)
            u = load_json(USERS_FILE, {})
            if not isinstance(u, dict): u = {}
        if OWNER_ID not in u:
            u[OWNER_ID] = {'name': _sn('⟨ACCOUNT⟩'), 'owner': True, 'created': time.strftime('%Y-%m-%d %H:%M')}
            if lost: u[OWNER_ID]['pin_lost'] = True       # nobody gets in as the owner until the PIN is set again on the Dell
            save_json(USERS_FILE, u)
        return u
def user_id_norm(x): return re.sub(r'[^a-z0-9_-]', '', str(x or '').lower().replace(' ', '-'))[:30]
def pin_hash(pin, salt): return hashlib.sha256(('lb-ws:%s:%s' % (salt, pin)).encode()).hexdigest()
# Dec 1 2026 (security check): wrong workspace PINs are counted everywhere a PIN is checked (node door, Neuron windows,
# panel, phone, LAN sign-in), not only on /api/login. Per caller and account: 5 wrong = 15 min lockout. Per account from all
# other PCs together: 20 wrong = 15 min lockout. This PC (127.0.0.1) is never locked out. In memory: a restart clears it.
PIN_FAILS, PIN_LOCK = {}, threading.Lock()
PIN_MAX_CALLER, PIN_MAX_ACCOUNT, PIN_LOCK_S = 5, 20, 900
def _pin_caller(caller=None):
    c = caller if caller is not None else getattr(USER_TL, 'caller', None)
    return str(c or '?')[:64]
def _pin_local(c): return c in ('127.0.0.1', '::1')
def pin_locked(uid, caller=None):
    """minutes left of a lockout for this caller and account, or 0"""
    c = _pin_caller(caller)
    if _pin_local(c): return 0
    now = time.time()
    with PIN_LOCK:
        left = max(float((PIN_FAILS.get((c, uid)) or [0, 0])[1]), float((PIN_FAILS.get(('*', uid)) or [0, 0])[1])) - now
    return int(left // 60) + 1 if left > 0 else 0
def pin_failed(uid, caller=None):
    c = _pin_caller(caller)
    if _pin_local(c): return
    now = time.time()
    with PIN_LOCK:
        for k, limit in (((c, uid), PIN_MAX_CALLER), (('*', uid), PIN_MAX_ACCOUNT)):
            f = PIN_FAILS.get(k) or [0, 0.0]
            if f[1] and f[1] <= now: f = [0, 0.0]             # an old lockout ran out: count from zero
            f[0] += 1
            if f[0] >= limit: f = [0, now + PIN_LOCK_S]
            PIN_FAILS[k] = f
    plog('wrong PIN for account %s from %s' % (uid, c))
def pin_ok(uid, caller=None):
    with PIN_LOCK: PIN_FAILS.pop((_pin_caller(caller), uid), None)
def user_bind(uid, pin=''):
    """picks the workspace for this request (each request has its own thread). '' = the owner. Wrong PIN -> PermissionError."""
    uid = user_id_norm(uid) or OWNER_ID
    if uid == GUEST_ID: USER_TL.id = GUEST_ID; return uid
    u = users_load().get(uid)
    if not u: raise PermissionError('No such account.')
    if u.get('pin_lost'): raise PermissionError('The accounts file was damaged and could not be restored: set the PIN again on the Users page of Local-Brain on the Dell.')
    if u.get('pin'):
        left = pin_locked(uid)
        if left: raise PermissionError('Too many wrong PINs for %s: try again in %d min.' % (u.get('name', uid), left))
        if not hmac.compare_digest(pin_hash(str(pin or ''), u.get('salt', '')), u['pin']):
            pin_failed(uid); raise PermissionError('Wrong PIN for %s.' % u.get('name', uid))
        pin_ok(uid)
    USER_TL.id = uid; return uid
def cur_user(): return getattr(USER_TL, 'id', OWNER_ID)
def is_owner(): return cur_user() == OWNER_ID
def user_name(uid=None):
    uid = uid or cur_user()
    return 'Guest' if uid == GUEST_ID else (users_load().get(uid) or {}).get('name', uid)
def user_may_pay(uid=None):
    uid = uid or cur_user()
    return uid == OWNER_ID or bool(CFG.get('ws_paid')) or bool((users_load().get(uid) or {}).get('paid'))
def chat_dir():
    if getattr(USER_TL, 'proj', None): return proj_chat_dir()          # F1: a chat inside a project keeps its chats there
    u = cur_user()
    if u == OWNER_ID: return CHAT_DIR
    d = J(BRAIN_DIR, '_guest') if u == GUEST_ID else J(BRAIN_DIR, 'Users', u, 'Chats')
    os.makedirs(d, exist_ok=True); return d
def trans_dir():
    d = J(chat_dir(), 'Transcripts'); os.makedirs(d, exist_ok=True); return d
def mem_paths():
    u = cur_user()
    if u == OWNER_ID: return MEM_DIR, MEM_FILE
    d = J(BRAIN_DIR, 'Users', u, 'Memory'); os.makedirs(d, exist_ok=True); return d, J(d, 'memory.md')
def users_public():
    out = []
    for uid, u in sorted(users_load().items(), key=lambda kv: (not kv[1].get('owner'), kv[1].get('name', '').lower())):
        d = CHAT_DIR if uid == OWNER_ID else J(BRAIN_DIR, 'Users', uid, 'Chats')
        n = len([f for f in os.listdir(d) if f.endswith('.json')]) if os.path.isdir(d) else 0
        out.append({'id': uid, 'name': u.get('name', uid), 'owner': bool(u.get('owner')), 'pin': bool(u.get('pin')), 'paid': user_may_pay(uid), 'chats': n, 'created': u.get('created', '')})
    out.append({'id': GUEST_ID, 'name': 'Guest', 'owner': False, 'pin': False, 'paid': False, 'chats': 0, 'guest': True})
    return out
def user_create(name, pin=''):
    name = ' '.join(str(name or '').split())[:30]
    if len(name) < 2: raise RuntimeError('Give the account a name (2 to 30 letters).')
    uid = user_id_norm(name)
    if not uid or uid in (GUEST_ID, 'admin'): raise RuntimeError('Pick another name.')
    pin = str(pin or '').strip()
    if pin and not re.match(r'^\d{4,12}$', pin): raise RuntimeError('A PIN is 4 to 12 digits (or leave it empty).')
    with USERS_LOCK:
        u = load_json(USERS_FILE, {}) or {}
        if uid in u: raise RuntimeError('There is already an account called %s.' % u[uid].get('name', name))
        rec = {'name': name, 'created': time.strftime('%Y-%m-%d %H:%M')}
        if pin: rec['salt'] = base64.b32encode(os.urandom(10)).decode(); rec['pin'] = pin_hash(pin, rec['salt'])
        u[uid] = rec; save_json(USERS_FILE, u)
    os.makedirs(J(BRAIN_DIR, 'Users', uid, 'Chats'), exist_ok=True)
    plog('workspace: new account %s' % name)
    return {'id': uid, 'name': name, 'message': 'Account %s made.%s' % (name, '' if pin else ' No PIN: anyone on your network can open it.')}
def user_set(uid, **kw):
    """owner-only changes (Local-Brain's own page): pin, paid, delete"""
    uid = user_id_norm(uid)
    with USERS_LOCK:
        u = load_json(USERS_FILE, {}) or {}
        if uid not in u: raise RuntimeError('No such account.')
        if kw.get('delete'):
            if uid == OWNER_ID: raise RuntimeError(_sn('⟨ACCOUNT⟩ can\'t be deleted.'))
            src = J(BRAIN_DIR, 'Users', uid)
            if os.path.isdir(src): os.makedirs(J(BRAIN_DIR, '_deleted'), exist_ok=True); shutil.move(src, J(BRAIN_DIR, '_deleted', '%s-%s' % (uid, time.strftime('%Y%m%d-%H%M%S'))))
            name = u.pop(uid).get('name', uid); save_json(USERS_FILE, u); return {'message': 'Account %s deleted (its files are kept in Brain\\_deleted).' % name}
        if 'pin' in kw:
            pin = str(kw['pin'] or '').strip()
            if pin and not re.match(r'^\d{4,12}$', pin): raise RuntimeError('A PIN is 4 to 12 digits.')
            u[uid].pop('pin_lost', None)                       # the owner chose a PIN (or none) again after a damaged accounts file
            if pin: u[uid]['salt'] = base64.b32encode(os.urandom(10)).decode(); u[uid]['pin'] = pin_hash(pin, u[uid]['salt'])
            else: u[uid].pop('pin', None); u[uid].pop('salt', None)
        if 'paid' in kw: u[uid]['paid'] = bool(kw['paid'])
        save_json(USERS_FILE, u)
    return {'message': 'Saved.'}
def shared_notes():
    try:
        with open(SHARED_FILE, encoding='utf-8') as f: t = f.read().strip()
    except OSError:
        t = ''
        try:
            with open(SHARED_FILE, 'w', encoding='utf-8') as f:
                f.write(_sn('# Shared notes\n\nWhat the local AI should know in EVERY workspace (the house, the cluster, house rules). One line per fact. '
                        'Lives on ⟨THESTORE⟩ in Cluster\\Brain\\Shared.\n\n'))
        except OSError: pass
    facts = [l[2:].strip() for l in t.splitlines() if l.startswith('- ') and l[2:].strip()]
    return ('Shared notes for everyone in this house (true unless the user says otherwise):\n' + '\n'.join('- ' + x for x in facts)[-4000:]) if facts else ''

# The Brain on the Z440: Local-Brain writes here first (fast, works with the Z440 off) and mirrors every change there
# every 2 minutes. On start it also copies back anything missing here (a new Dell disk gets everything back).
BRAIN = {'remote': '', 'ok': None, 'at': '', 'copied': 0, 'total': 0, 'error': '', 'restored': 0}
def brain_remote():
    for r in [CFG.get('brain_remote') or ''] + list(site('storage.brain_mirror', []) or []):      # E1: from site.json
        if not r: continue
        parent = os.path.dirname(r.rstrip('\\'))
        try:
            if os.path.isdir(parent): os.makedirs(r, exist_ok=True); return r
        except OSError: pass
    return ''
def brain_map():
    """(local folder, folder under the Brain on the Z440, pull back on start?)"""
    return [(CHAT_DIR, J('Users', OWNER_ID, 'Chats'), True), (MEM_DIR, J('Users', OWNER_ID, 'Memory'), True),
            (J(BRAIN_DIR, 'Users'), 'Users', True), (J(BRAIN_DIR, 'Shared'), 'Shared', True),
            (J(ROOT, 'Docs'), 'Docs', False), (AGENT_DIR, 'Agents', False), (CASE_DIR, 'Cases', False), (J(ROOT, 'Handoff'), 'Handoff', False), (J(ROOT, 'Library'), 'Library', False)]
def brain_copy(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True); tmp = dst + '.part'; shutil.copy2(src, tmp); os.replace(tmp, dst)
def brain_sync(pull=False):
    r = brain_remote(); BRAIN['remote'] = r
    if not r: BRAIN.update(ok=False, error=('The Brain mirror on %s is not reachable (%s). Changes are kept here and copied over when it is back.' % (storage_name(), ' or '.join(site('storage.brain_mirror', []))))
                                      if site('storage.brain_mirror') else 'No Brain mirror is set up (Storage settings). Chats and memory are kept on this PC only.'); return
    copied = total = restored = 0
    try:
        users = load_json(USERS_FILE, None)
        if users is not None:
            rf = J(r, 'users.json')
            if not os.path.isfile(rf) or abs(os.path.getmtime(rf) - os.path.getmtime(USERS_FILE)) > 2: brain_copy(USERS_FILE, rf); copied += 1
        for loc, rem, back in brain_map():
            rd = J(r, rem)
            if os.path.isdir(loc):
                for d, dirs, files in os.walk(loc):
                    dirs[:] = [x for x in dirs if x not in ('__pycache__', '_guest') and not x.startswith('.') and not (d == loc and rem == 'Users' and x == OWNER_ID)]
                    for fn in files:
                        if fn.endswith(('.part', '.tmp')): continue
                        f = J(d, fn); total += 1
                        try: st = os.stat(f)
                        except OSError: continue
                        if st.st_size > 200 * 1048576: continue
                        t = J(rd, os.path.relpath(f, loc))
                        try: ts = os.stat(t)
                        except OSError: ts = None
                        if ts is None or ts.st_size != st.st_size or st.st_mtime > ts.st_mtime + 2: brain_copy(f, t); copied += 1
            if pull and back and os.path.isdir(rd):
                for d, dirs, files in os.walk(rd):
                    if d == rd and rem == 'Users': dirs[:] = [x for x in dirs if x != OWNER_ID]      # the owner's own folders are pulled by their own lines
                    for fn in files:
                        t = J(loc, os.path.relpath(J(d, fn), rd))
                        if not fn.endswith('.part') and not os.path.exists(t): brain_copy(J(d, fn), t); restored += 1
        BRAIN.update(ok=True, error='', at=time.strftime('%H:%M:%S'), copied=BRAIN['copied'] + copied, total=total, restored=BRAIN['restored'] + restored)
        if copied or restored: plog(_sn('Brain on ⟨THESTORE⟩: %d file(s) copied%s') % (copied, (', %d brought back' % restored) if restored else ''))
    except Exception as e:
        BRAIN.update(ok=False, error=str(e)[:200]); plog('Brain sync failed: %r' % e)
def brain_loop():
    time.sleep(20); first = True
    while True:
        brain_sync(pull=first); first = False
        time.sleep(120)
def chat_file(cid): return J(chat_dir(), re.sub(r'[^A-Za-z0-9_-]', '', str(cid or ''))[:40] + '.json')
def chats_list():
    out = []
    if cur_user() == GUEST_ID: return out
    for fn in os.listdir(chat_dir()):
        if not fn.endswith('.json'): continue
        c = load_json(J(chat_dir(), fn), None)
        if not isinstance(c, dict): continue
        out.append({'id': c.get('id'), 'title': c.get('title') or 'Chat', 'updated': c.get('updated', ''), 'count': len(c.get('messages', [])),
                    'model': c.get('model', ''), 'library': c.get('library', '')})
    return sorted(out, key=lambda x: x['updated'], reverse=True)[:300]
def chat_save(b):
    msgs = [{'role': m.get('role'), 'content': str(m.get('content') or '')} for m in (b.get('messages') or []) if m.get('role') in ('user', 'assistant')]
    if not msgs: raise RuntimeError('Nothing to save yet.')
    if cur_user() == GUEST_ID: return {'id': '', 'title': '', 'guest': True}          # v38: Guest saves nothing
    cid = re.sub(r'[^A-Za-z0-9_-]', '', str(b.get('id') or ''))[:40] or time.strftime('%Y%m%d-%H%M%S-') + '%03d' % random.randint(0, 999)
    old = load_json(chat_file(cid), {})
    first = next((m['content'] for m in msgs if m['role'] == 'user'), 'Chat')
    c = {'id': cid, 'title': old.get('title') or ' '.join(first.split())[:70], 'created': old.get('created') or time.strftime('%Y-%m-%d %H:%M'),
         'updated': time.strftime('%Y-%m-%d %H:%M:%S'), 'model': b.get('model') or old.get('model', ''), 'library': b.get('library', old.get('library', '')),
         'messages': msgs, 'summary': old.get('summary', ''), 'summary_upto': old.get('summary_upto', 0)}
    for k in ('notes', 'trim_noted', 'transcript', 'transcript_n'):          # v34: kept between saves
        if k in old: c[k] = old[k]
    transcript_append(c, msgs)
    save_json(chat_file(cid), c)
    return {'id': cid, 'title': c['title']}
def chat_fit(msgs, cid, local, ctx_tokens=None, info=None):
    """keeps the newest messages that fit; the rest become a summary plus pinned notes (written by Minerva, saved
    with the chat). v34: how much is kept follows the model's context size; info (a dict) gets the trimmed older messages
    so the chat can look back through them, and whether this is the first time this chat was trimmed."""
    keep_max = keep_chars(ctx_tokens or 16384)
    c = load_json(chat_file(cid), {}) if cid else {}
    notes = c.get('notes') or []
    total = sum(len(m.get('content', '')) for m in msgs)
    if total <= keep_max * 1.3:
        if notes: return [{'role': 'system', 'content': NOTES_HEAD + '\n'.join('- ' + x for x in notes)}] + msgs
        return msgs
    keep, used = [], 0
    for m in reversed(msgs):
        if keep and used + len(m.get('content', '')) > keep_max: break
        keep.insert(0, m); used += len(m.get('content', ''))
    older = msgs[:len(msgs) - len(keep)]
    if not older: return msgs
    if info is not None:
        info['older'] = older; info['first_trim'] = bool(cid and c and not c.get('trim_noted'))
        if info['first_trim']: c['trim_noted'] = True; save_json(chat_file(cid), c)
    upto = c.get('summary_upto', 0); summary = ''
    if c.get('summary') and 0 < upto <= len(older):
        gap = older[upto:]
        if sum(len(m.get('content', '')) for m in gap) < 8000:   # a little past the last summary: reuse it, send the gap as it is
            summary = c['summary']; keep = gap + keep
    if not summary:
        prev = c.get('summary', ''); start = c.get('summary_upto', 0) if prev and c.get('summary_upto', 0) < len(older) else 0
        if not prev: start = 0
        text = '\n\n'.join(('User: ' if m['role'] == 'user' else 'Assistant: ') + m['content'] for m in older[start:])[-40000:]
        try:
            ans = chat_once([{'role': 'system', 'content': 'Summarise this conversation so it can be continued later. Answer ONLY with JSON: '
                              '{"summary": "the facts, names, decisions, open questions and what the user wants, as bullet points, at most 500 words", '
                              '"notes": ["one short line per thing that must never be forgotten: a decision, a name, a number, a file path, a rule the user set"]}'},
                             {'role': 'user', 'content': (('Earlier summary:\n' + prev + '\n\nThen:\n') if prev and start else '') + text}],
                            None, None, timeout=600, max_tokens=1600).strip()
            try:
                v = find_json(ans, '{')
                summary = str(v.get('summary') or '').strip() if isinstance(v, dict) else ''
                if isinstance(v, dict) and isinstance(v.get('notes'), list): notes = notes_merge(notes, v['notes'])
            except RuntimeError: v = None
            if not summary: summary = ans if not ans.lstrip().startswith('{') else ''
        except Exception as e:
            plog('chat summary failed: %s' % e); summary = ''
        if summary and cid and c:
            c = load_json(chat_file(cid), c)
            c.update(summary=summary, summary_upto=len(older), notes=notes); save_json(chat_file(cid), c)
    head = [{'role': 'system', 'content': 'Summary of the earlier part of this conversation:\n' + summary}] if summary else []
    if notes: head.append({'role': 'system', 'content': NOTES_HEAD + '\n'.join('- ' + x for x in notes)})
    return head + keep
NOTES_HEAD = 'Pinned notes from this conversation (decisions, names, numbers, paths and rules; true unless the user changes them):\n'

# ----------------------------------------------------------------------------- Memory and past chats
# Memory\memory.md: one fact per line, written by you (Memory page), by "remember ..." in a chat, or picked out of a chat by the
# local AI ("Save this chat to memory"). It goes to the AI with every chat and night-shift job. Past chats are searched like a library.
MEM_DIR = J(ROOT, 'Memory'); os.makedirs(MEM_DIR, exist_ok=True)
MEM_FILE = J(MEM_DIR, 'memory.md')
MEM_HEAD = '# Memory\n\nThings the chat AI should know about you and your projects. One fact per line. Edit freely.\n\n'
def mem_text():
    if cur_user() == GUEST_ID: return MEM_HEAD
    try:
        with open(mem_paths()[1], encoding='utf-8') as f: return f.read()
    except OSError: return MEM_HEAD
def mem_facts(): return [l[2:].strip() for l in mem_text().splitlines() if l.startswith('- ') and l[2:].strip()]
def mem_write(text):
    if cur_user() == GUEST_ID: raise RuntimeError('Guest has no memory: make an account to keep things.')
    mdir, mfile = mem_paths()
    if os.path.isfile(mfile):
        os.makedirs(J(mdir, 'old'), exist_ok=True); shutil.copy2(mfile, J(mdir, 'old', time.strftime('memory-%Y%m%d-%H%M%S.md')))
        olds = sorted(os.listdir(J(mdir, 'old')))
        for o in olds[:-30]:
            try: os.remove(J(mdir, 'old', o))
            except OSError: pass
    with open(mfile, 'w', encoding='utf-8') as f: f.write(text if text.strip() else MEM_HEAD)
def mem_add(facts):
    if cur_user() == GUEST_ID: return []
    have = {x.lower() for x in mem_facts()}; new = []
    for x in facts:
        x = ' '.join(str(x).split()).strip(' -*•')
        if len(x) > 2 and x.lower() not in have: new.append(x[:400]); have.add(x.lower())
    if new:
        t = mem_text(); t = (t if t.endswith('\n') else t + '\n') + ''.join('- %s\n' % x for x in new); mem_write(t)
    return new
def mem_context():
    f = mem_facts() if cur_user() != GUEST_ID else []
    sh = shared_notes()
    who = 'You are talking with %s%s.\n' % (user_name(), ' (a guest: nothing from this chat is kept)' if cur_user() == GUEST_ID else
                                            ('' if is_owner() else ', who has their own workspace; never mention other people\'s chats or memory'))
    if not f: return who + sh
    body = '\n'.join('- ' + x for x in f)[-9000:]
    return who + 'What you know about this user and their projects (their saved memory). Use it when it is relevant; do not recite it unprompted.\n' + body + ('\n\n' + sh if sh else '')
# ---- v43: skills profile per account. What the person already knows, so the chat answers them as a peer in those areas
# instead of explaining basics, adding beginner safety lectures or walking them through steps they do every day.
OWNER_SKILLS_SEED = site('owner.skills', '')      # E1: the owner's own skills list lives in site.json (the first-run page asks for it)

SKILL_SAY = re.compile(r"(?:^|[,.!;]\s*|\b(?:thanks|thank you|ty|cheers|cool|ok|okay)\b[,!.\s]*(?:but\s+)?)(?:i\s+(?:already\s+)?know\s+(?:all\s+about\s+|about\s+|how\s+to\s+do\s+|how\s+to\s+)?|i'?m\s+(?:already\s+)?(?:good|solid|experienced|fluent)\s+(?:at|with|in)\s+|skip\s+the\s+basics\s+(?:on|of|for)\s+|add\s+to\s+my\s+skills:?\s+)([a-z0-9][\w +/#.&'-]{2,60}?)(?:\s+(?:already|well|pretty well|fine|inside out))?\s*(?:[.!,;]|$)", re.I)
SKILL_NOT = re.compile(r"^(?:what|that|it|this|you|right|why|where|when|who|the answer|nothing|a little|some)\b", re.I)
def user_skills(uid=None):
    uid = uid or cur_user()
    if uid == GUEST_ID: return ''
    u = users_load().get(uid) or {}
    if 'skills' not in u and uid == OWNER_ID: return OWNER_SKILLS_SEED
    return str(u.get('skills') or '')
def user_skills_set(uid, text):
    uid = user_id_norm(uid) or OWNER_ID
    with USERS_LOCK:
        u = load_json(USERS_FILE, {}) or {}
        if uid not in u: raise RuntimeError('No such account.')
        u[uid]['skills'] = str(text or '').strip()[:4000]; save_json(USERS_FILE, u)
    return {'message': 'Saved what %s knows.' % u[uid].get('name', uid)}
def skills_learn(msg):
    """'thanks, but I know power systems' -> adds 'power systems' to this account's skills. Returns the added text or ''."""
    if cur_user() == GUEST_ID: return ''
    m = SKILL_SAY.search(str(msg or '')[:400])
    if not m: return ''
    what = m.group(1).strip(" .,'")
    if SKILL_NOT.match(what) or len(what) < 3: return ''
    cur = user_skills()
    if what.lower() in cur.lower(): return ''
    user_skills_set(cur_user(), (cur + '\n' if cur else '') + 'Knows %s well (said so in chat %s): no need to explain it.' % (what, time.strftime('%Y-%m-%d')))
    plog('skills: %s knows %s' % (user_name(), what))
    return what
def skills_context():
    sk = user_skills()
    if not sk: return ''
    return ('What %s already knows (their skills profile). In these areas talk to them as a fellow expert: give the specific answer first, '
            'skip the basics, beginner safety warnings and step-by-step hand-holding unless they ask for them, and do not suggest "consulting a professional" '
            'for things they do themselves. Outside these areas explain normally.\n%s' % (user_name(), sk))
REMEMBER = re.compile(r'^\s*(?:please\s+|hey\s+)?(?:remember|save to memory|note down)(?:\s+that)?[\s:,-]+(.{3,})', re.I | re.S)
def mem_extract(msgs):
    convo = '\n\n'.join(('User: ' if m.get('role') == 'user' else 'Assistant: ') + str(m.get('content', '')) for m in msgs if m.get('role') in ('user', 'assistant'))[-30000:]
    if not convo.strip(): raise RuntimeError('This chat is empty.')
    known = '\n'.join('- ' + x for x in mem_facts())[-4000:]
    ans = chat_once([{'role': 'system', 'content': 'You pick out facts worth remembering long-term from a conversation: the user\'s projects, names, decisions, '
                      'ideas they want to keep, preferences and plans. Skip small talk, one-off questions and anything already known. One fact per line starting with "- ", '
                      'short and self-contained (name the project). At most 12 lines. If nothing is worth keeping, answer "- none".'},
                     {'role': 'user', 'content': ('Already known:\n' + known + '\n\n' if known else '') + 'Conversation:\n' + convo}], None, None, timeout=600, max_tokens=700)
    facts = [l.strip()[2:] for l in ans.splitlines() if l.strip().startswith(('- ', '* '))]
    facts = [x for x in facts if x.strip().lower().strip('.') not in ('none', 'nothing')]
    return mem_add(facts)

CHAT_IDXS = {}
def chat_index():
    CHAT_IDX = CHAT_IDXS.setdefault((cur_user(), getattr(USER_TL, 'proj', None)), {})        # v38: one index per workspace (F1: and project)
    if cur_user() == GUEST_ID: CHAT_IDX.update(sig=(), chunks=[], df={}, avg=1); return CHAT_IDX
    files = sorted(J(chat_dir(), f) for f in os.listdir(chat_dir()) if f.endswith('.json'))
    sig = tuple((f, int(os.path.getmtime(f))) for f in files)
    if CHAT_IDX.get('sig') == sig: return CHAT_IDX
    chunks, df = [], {}
    for f in files:
        c = load_json(f, None)
        if not isinstance(c, dict): continue
        ms = c.get('messages', []); i = 0
        while i < len(ms):      # one passage per question and its answer
            piece = ms[i].get('content', ''); who = ms[i].get('role')
            if who == 'user' and i + 1 < len(ms) and ms[i + 1].get('role') == 'assistant':
                piece = 'User: ' + piece + '\nAssistant: ' + ms[i + 1].get('content', ''); i += 2
            else:
                piece = ('User: ' if who == 'user' else 'Assistant: ') + piece; i += 1
            piece = piece[:2400]
            ws = lib_words(piece + ' ' + c.get('title', '')); tf = {}
            for w in ws: tf[w] = tf.get(w, 0) + 1
            for w in tf: df[w] = df.get(w, 0) + 1
            chunks.append({'id': c.get('id'), 'title': c.get('title', 'Chat'), 'when': str(c.get('updated', ''))[:10], 'text': piece, 'tf': tf, 'len': max(1, len(ws))})
    CHAT_IDX.clear(); CHAT_IDX.update(sig=sig, chunks=chunks, df=df, avg=sum(ch['len'] for ch in chunks) / max(1, len(chunks)))
    return CHAT_IDX
# Dec 4: the owner got a new name (site.json owner.name). Old chat transcripts and archives keep the name they were written with;
# this layer turns every old name in site.json owner.old_nicks into the current one (same case) in each passage a search or a room
# hands on (chat, Board Rooms, ask_brain, agents, project pages, plans). No name is written in the code: both come from site.json.
OWNER_RX = {}
def owner_rename(text):
    """old owner names (site.json owner.old_nicks) -> owner_name(), whole words, same case"""
    if not isinstance(text, str) or not text: return text
    new = owner_name(); olds = tuple(o for o in (site('owner.old_nicks') or []) if isinstance(o, str) and o.strip() and o != new)
    if not olds: return text
    if (new, olds) not in OWNER_RX:
        m = {}
        for o in olds: m.update({o: new, o.lower(): new.lower(), o.upper(): new.upper()})
        OWNER_RX.clear(); OWNER_RX[(new, olds)] = (re.compile(r'\b(%s)\b' % '|'.join(sorted(map(re.escape, m), key=len, reverse=True))), m)
    rx, m = OWNER_RX[(new, olds)]
    return rx.sub(lambda g: m[g.group(1)], text)
def chats_search(query, skip_id=None, k=6, budget=6000, min_score=1.5):
    hits = bm25_top(chat_index(), query, k, budget, (lambda ch: ch['id'] == skip_id) if skip_id else None, min_score)
    return [(sc, dict(ch, text=owner_rename(ch.get('text')), title=owner_rename(ch.get('title')))) for sc, ch in hits]     # copies: the index stays as read
def past_context(query, skip_id):
    hits = chats_search(query, skip_id)
    if not hits: return ''
    return ('Parts of the user\'s earlier chats with you that match this message. Build on them when relevant (ideas, names, decisions), '
            'and mention which chat it came from if that helps.\n\n' + '\n\n'.join('[chat "%s", %s]\n%s' % (ch['title'], ch['when'], ch['text']) for sc, ch in hits))

# ----------------------------------------------------------------------------- web search for any chat model (local included)
# The panel searches, reads the top pages, keeps the passages that match the question and gives them to the AI with numbered
# sources. Two kinds of source (Nov 30):
#   Local web: kiwix-serve on this PC over the offline reference sets (.zim files: Wikipedia Medicine, NHS medicines...).
#              Never leaves the PC, so it works in Offline mode and with the online lock on.
#   Internet:  online modes only, asks the lock (89f_models.py wraps internet_search): Brave Search with your own free key
#              if one is saved, else DuckDuckGo, else Bing.
# Order: the local web first, except for current things (news, prices, today...), where the internet goes first.
WEB_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36'
WEB_ASK = re.compile(r'\b(search (the )?(web|internet|online)|look (it |this |that )?up|google|latest|news|today|this week|current(ly)?|right now|price of|how much (is|does|are))\b', re.I)
def _http(url, data=None, headers=None, timeout=10, limit=1500000):
    h = {'User-Agent': WEB_UA, 'Accept-Language': 'en-US,en;q=0.8'}; h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(limit); cs = r.headers.get_content_charset() or 'utf-8'
    return raw.decode(cs, 'replace')
def _unhtml(t):
    import html as _h
    return ' '.join(_h.unescape(re.sub(r'<[^>]+>', ' ', t)).split())
def internet_search(q, n=6):
    q = ' '.join(q.split())[:300]; res = []
    key = (CFG.get('brave_key') or '').strip()
    if key:
        try:
            j = json.loads(_http('https://api.search.brave.com/res/v1/web/search?count=%d&q=%s' % (n, urllib.parse.quote(q)), headers={'Accept': 'application/json', 'X-Subscription-Token': key}))
            res = [{'title': r.get('title', ''), 'url': r.get('url', ''), 'snippet': _unhtml(r.get('description', ''))} for r in (j.get('web') or {}).get('results', [])]
            if res: return res[:n], 'Brave Search'
        except Exception as e: plog('Brave search failed: %s' % e)
    try:
        page = _http('https://html.duckduckgo.com/html/', data=urllib.parse.urlencode({'q': q}).encode(), headers={'Content-Type': 'application/x-www-form-urlencoded'})
        for m in re.finditer(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>(.*?)(?=<a[^>]+class="result__a"|$)', page, re.S):
            href, title, rest = m.group(1), m.group(2), m.group(3)
            if 'uddg=' in href: href = urllib.parse.unquote(re.search(r'uddg=([^&]+)', href).group(1))
            if href.startswith('//'): href = 'https:' + href
            if 'duckduckgo.com/y.js' in href or not href.startswith('http'): continue
            sn = re.search(r'class="result__snippet"[^>]*>(.*?)</a>', rest, re.S)
            res.append({'title': _unhtml(title), 'url': href, 'snippet': _unhtml(sn.group(1)) if sn else ''})
        if res: return res[:n], 'DuckDuckGo'
    except Exception as e: plog('DuckDuckGo search failed: %s' % e)
    try:
        page = _http('https://www.bing.com/search?setlang=en&q=' + urllib.parse.quote(q))
        for m in re.finditer(r'<li class="b_algo".*?<h2[^>]*><a[^>]+href="(http[^"]+)"[^>]*>(.*?)</a>(.*?)</li>', page, re.S):
            sn = re.search(r'<p[^>]*>(.*?)</p>', m.group(3), re.S)
            res.append({'title': _unhtml(m.group(2)), 'url': m.group(1), 'snippet': _unhtml(sn.group(1)) if sn else ''})
        if res: return res[:n], 'Bing'
    except Exception as e: plog('Bing search failed: %s' % e)
    return [], ''

# Local web (Nov 30). Setting: panel-config "local_web_url" (default http://127.0.0.1:8194; "off" turns it off).
# Start the server with Tools\Kiwix\Kiwix-Server-Start.bat. Not running = no local results, no error, retried after a minute.
LOCAL_WEB_NAME = 'Local web (Kiwix)'
LOCAL_WEB_DEFAULT = 'http://127.0.0.1:8194'
CURRENT_ASK = re.compile(r'\b(latest|news|today|tonight|yesterday|this (week|month|year)|current(ly)?|right now|prices?|cost|how much (is|does|are)|'
                         r'weather|forecast|scores?|stocks?|release date|for sale|deals?)\b', re.I)
_LW = {'down_until': 0}
def local_web_url():
    u = str(CFG.get('local_web_url') or LOCAL_WEB_DEFAULT).strip().rstrip('/')
    return '' if u.lower() in ('off', 'no', 'false', '0', 'none') else u
def local_web_search(q, n=6):
    """[{title, url, snippet, book}] from kiwix-serve, all books at once; [] when it is off, not running or finds nothing useful"""
    base = local_web_url()
    q = ' '.join(str(q or '').split())[:300]
    if not base or not q or time.time() < _LW['down_until']: return []
    url = '%s/search?format=xml&pageLength=%d&pattern=%s' % (base, max(1, min(25, n * 2)), urllib.parse.quote(q))
    try:
        try: page = _http(url, timeout=6)
        except urllib.error.HTTPError as e:
            if e.code != 400: raise
            page = _http(url + '&books.filter.lang=eng', timeout=6)     # books in several languages: kiwix searches one language at a time
    except urllib.error.HTTPError as e:
        plog('local web search failed: HTTP %s' % e.code); return []
    except Exception:
        _LW['down_until'] = time.time() + 60; return []                    # not running: don't wait on it again for a minute
    import xml.etree.ElementTree as ET
    try: root = ET.fromstring(page.encode('utf-8'))
    except ET.ParseError as e: plog('local web search: bad answer (%s)' % e); return []
    def txt(el, path):                                                     # snippets hold <b> tags as XML elements: take all their text
        x = el.find(path)
        return _unhtml(''.join(x.itertext())) if x is not None else ''
    words = [w for w in lib_words(q) if len(w) > 2] or lib_words(q)
    need = max(1, (len(words) + 1) // 2)
    res = []
    for it in root.iter('item'):
        link = (it.findtext('link') or '').strip()
        if not link: continue
        title, snip = txt(it, 'title'), txt(it, 'description').strip('. ')
        hay = (title + ' ' + snip).lower()
        if sum(1 for w in words if w in hay) < need: continue             # kiwix returns something for nearly anything: keep real matches
        res.append({'title': title, 'url': urllib.parse.urljoin(base + '/', link), 'snippet': snip, 'book': txt(it, 'book/title')})
    res = res[:n]
    ths = [threading.Thread(target=_local_web_picture, args=(r,), daemon=True) for r in res[:4]]
    for t in ths: t.start()
    for t in ths: t.join(5)
    return res
LW_IMG = re.compile(r'<img\b[^>]*>', re.I)
def _local_web_picture(r):
    """r['image'] = the article's main picture (full kiwix URL, for tools), r['picture'] = the same through the panel
    (/localweb/..., shows on the chat page from any PC). Wikipedia 'maxi' books carry pictures; 'nopic' books and NHS pages don't."""
    try: page = _http(r['url'], timeout=4, limit=600000)
    except Exception: return
    for tag in LW_IMG.findall(page):
        src = re.search(r'\bsrc="([^"]+)"', tag)
        if not src or src.group(1).startswith(('data:', 'http://', 'https://', '//')): continue          # outside links (logos) are not in the book
        if not re.search(r'\.(jpe?g|png|webp|gif)(\?|$)', src.group(1), re.I) or re.search(r'(?i)icon|logo|star_|button|arrow', src.group(1)): continue
        w, h = (re.search(r'\b%s="(\d+)"' % k, tag) for k in ('width', 'height'))
        if (w and int(w.group(1)) < 100) or (h and int(h.group(1)) < 80): continue                        # badges, autographs, stars
        r['image'] = urllib.parse.urljoin(r['url'], src.group(1))
        r['picture'] = '/localweb' + urllib.parse.urlsplit(r['image']).path
        alt = re.search(r'\balt="([^"]+)"', tag)
        if alt: r['picture_alt'] = _unhtml(alt.group(1))[:120]
        return
def web_search(q, n=6):
    """(results, source name). Local web first for reference questions, the internet first for current things. The internet
    part runs only in an online mode and asks the online lock; the local part always runs."""
    q = ' '.join(str(q or '').split())[:300]
    current = bool(CURRENT_ASK.search(q))
    local = None
    if not current:
        local = local_web_search(q, n)
        if local: return local, LOCAL_WEB_NAME
    blocked = None
    if online_now():
        try:
            res, engine = internet_search(q, n)
            if res: return res, engine
        except RuntimeError as e: blocked = e                              # the online lock (Local only)
    if local is None:                                                       # a current question the internet could not answer:
        local = local_web_search(' '.join(CURRENT_ASK.sub(' ', q).split()) or q, n)      # the local web without "today", "price"...
        if local: return local, LOCAL_WEB_NAME
    if blocked: raise blocked
    return [], ''
def web_page_text(url):
    t = _http(url, timeout=8)
    t = re.sub(r'(?is)<(script|style|noscript|svg|nav|footer|header|form|aside)[^>]*>.*?</\1>', ' ', t)
    t = re.sub(r'(?i)<(br|p|div|li|h[1-6]|tr|section|article)[^>]*>', '\n', t)
    import html as _h
    lines = [' '.join(_h.unescape(re.sub(r'<[^>]+>', ' ', l)).split()) for l in t.split('\n')]
    return '\n'.join(l for l in lines if len(l) > 40)
def web_context(q, n_pages=4, budget=9000):
    hits, engine = web_search(q)
    if not hits: return '', []
    words = [w for w in lib_words(q) if len(w) > 2]
    def grab(h):
        if h.get('text'): return                                            # intranet documents bring their passage with them
        try:
            text = web_page_text(h['url'])
            paras = [p for p in text.split('\n') if p]
            scored = sorted(paras, key=lambda p: -sum(p.lower().count(w) for w in words))[:6]
            keep = [p for p in paras if p in scored][:6]                       # best paragraphs, in page order
            h['text'] = '\n'.join(keep)[:budget // n_pages]
        except Exception as e:
            h['text'] = ''; h['error'] = str(e)[:80]
    ths = [threading.Thread(target=grab, args=(h,), daemon=True) for h in hits[:n_pages]]
    for t in ths: t.start()
    for t in ths: t.join(12)
    for h in hits:
        if not h.get('text'): h['text'] = h.get('snippet', '')
    usage_add('web', 'searches', 0)
    ctx = ('Web search results for the user\'s message (%s, searched %s). Use them for anything current or factual, say when they '
           'disagree, cite them inline as [1], [2]... and do not invent sources. If they do not answer the question, say so.\n\n' % (engine, time.strftime('%Y-%m-%d %H:%M')) +
           '\n\n'.join('[%d] %s (%s)\n%s%s' % (i + 1, h['title'], h['url'], ('Picture: %s\n' % h['picture']) if h.get('picture') else '', h['text'])
                         for i, h in enumerate(hits) if h.get('text')))
    if any(h.get('picture') for h in hits):
        ctx += ('\n\nSome results have a picture. When a picture helps (a plant, a part, a rash, a pill), put its /localweb/... address '
                'on a line of its own in the answer: the chat page shows it there.')
    return ctx, hits

# ----------------------------------------------------------------------------- Library: your documents, searched before the AI answers
# Each folder in C:\LocalAI\Library is one library (Battle Buddies, Bodega Empire...). A library holds its own files
# (notes you paste, files you drop in) and can point at folders or files anywhere on the PC (library.json "links").
# Before an answer, the passages that best match the question are found (word-match scoring, no extra model, works
# offline) and given to the AI, so it can use a big pile of documents without them all fitting at once.
LIB_DIR = J(ROOT, 'Library'); os.makedirs(LIB_DIR, exist_ok=True)
LIB_EXT = ('.md', '.txt', '.json', '.csv', '.ini', '.cfg', '.yaml', '.yml', '.xml', '.html', '.htm', '.cs', '.cpp', '.c', '.h', '.hpp',
           '.py', '.ps1', '.bat', '.js', '.ts', '.lua', '.shader', '.docx', '.odt', '.pdf', '.rst', '.cmake')      # v34: .rst/.cmake for the Espressif and Pico docs
LIB_SKIP_DIRS = {'.git', '.pio', 'node_modules', '.vs', '.vscode', 'library', 'temp', 'obj', 'bin', 'build', 'logs', '__pycache__', 'packages'}
LIB_CACHE = {}          # name -> {'sig': ..., 'chunks': [...], 'df': {...}, 'avg': n}
_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9_'\-]*")
LIB_STOP = set('the a an and or of to in on for with is are was were be been it this that as at by from your you i we they he she his her its our their not no do does did can could would should will what which who whom how why when where there here than then so if but about into over under also just only very more most some any all each other such these those me my'.split())

def lib_name(n):
    n = re.sub(r'[^A-Za-z0-9 _-]', '', str(n or '')).strip()[:60]
    if not n: raise RuntimeError('Give the library a name (letters, numbers, spaces).')
    return n
def lib_path(n): return J(LIB_DIR, lib_name(n))
def lib_conf(n): return load_json(J(lib_path(n), 'library.json'), {'links': []})
def lib_shared(n):
    """Dec 1 2026 (security check): may other workspaces (Guest, family) search this library? Libraries made in Local-Brain
    (they have a library.json: Archive, Claude-History, Project-Notes, Drive X...) are the owner's own unless library.json says
    "shared": true. Downloaded reference packs (no library.json: ESP, Pico, Pinouts, Medical, Plants...) are open to all."""
    f = J(lib_path(lib_name(n)), 'library.json')
    if not os.path.isdir(lib_path(lib_name(n))): return False
    if not os.path.isfile(f): return True
    c = load_json(f, None)
    return isinstance(c, dict) and c.get('shared') is True
def lib_names_for(owner): return [n for n in lib_list() if owner or lib_shared(n)]
def lib_list(): return sorted(d for d in os.listdir(LIB_DIR) if os.path.isdir(J(LIB_DIR, d)) and not d.startswith('_'))
def lib_files(n):
    """every readable file in the library: its own folder plus the linked folders and files"""
    roots = [lib_path(n)] + [x for x in lib_conf(n).get('links', [])]
    seen, out = set(), []
    for r in roots:
        if os.path.isfile(r):
            if r.lower().endswith(LIB_EXT) and r not in seen: seen.add(r); out.append(r)
            continue
        if not os.path.isdir(r): continue
        for base, dirs, files in os.walk(r):
            dirs[:] = [d for d in dirs if d.lower() not in LIB_SKIP_DIRS and not d.startswith('.')]
            for fn in files:
                fp = J(base, fn)
                if fn == 'library.json' or not fn.lower().endswith(LIB_EXT) or fp in seen: continue
                try:
                    if os.path.getsize(fp) > 8 * 2**20: continue
                except OSError: continue
                seen.add(fp); out.append(fp)
                if len(out) >= 5000: return out
    return out
def lib_read(fp):
    low = fp.lower()
    try:
        if low.endswith(('.docx', '.odt')):
            import zipfile
            with zipfile.ZipFile(fp) as z:
                xml = z.read('word/document.xml' if low.endswith('.docx') else 'content.xml').decode('utf-8', 'replace')
            xml = re.sub(r'</w:p>|</text:p>|</text:h>', '\n', xml)
            return re.sub(r'<[^>]+>', '', xml).replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>').replace('&quot;', '"').replace('&apos;', "'")
        if low.endswith('.pdf'):
            try:
                import pypdf
                return '\n'.join((pg.extract_text() or '') for pg in pypdf.PdfReader(fp).pages[:300])
            except Exception: return ''
        with open(fp, encoding='utf-8', errors='replace') as f: return f.read(3 * 2**20)
    except Exception: return ''
def lib_words(t): return [w.lower() for w in _WORD.findall(t) if w.lower() not in LIB_STOP and len(w) > 1]
def lib_pieces(text):
    """pieces of about 1,200 characters on paragraph boundaries, overlapping a little so nothing is cut in half"""
    paras, cur, pieces = re.split(r'\n\s*\n', text), '', []
    for para in paras:
        if len(cur) + len(para) > 1200 and cur: pieces.append(cur); cur = cur[-200:]
        cur += ('\n\n' if cur else '') + para
        while len(cur) > 2400: pieces.append(cur[:1600]); cur = cur[1400:]
    if cur.strip(): pieces.append(cur)
    return pieces
def lib_index(n):
    files = lib_files(n)
    sig = tuple((f, int(os.path.getmtime(f))) for f in files if os.path.exists(f))
    c = LIB_CACHE.get(n)
    if c and c['sig'] == sig: return c
    chunks, df = [], {}
    for f in files:
        text = lib_read(f)
        if not text.strip(): continue
        pieces = lib_pieces(text)
        rel = os.path.relpath(f, lib_path(n)) if f.startswith(lib_path(n)) else f
        for k, piece in enumerate(pieces):
            ws = lib_words(piece + ' ' + os.path.basename(f))
            tf = {}
            for w in ws: tf[w] = tf.get(w, 0) + 1
            for w in tf: df[w] = df.get(w, 0) + 1
            chunks.append({'file': rel, 'part': k + 1, 'text': piece.strip(), 'tf': tf, 'len': max(1, len(ws))})
    avg = sum(ch['len'] for ch in chunks) / max(1, len(chunks))
    c = {'sig': sig, 'chunks': chunks, 'df': df, 'avg': avg, 'files': len(files), 'built': time.strftime('%H:%M:%S')}
    LIB_CACHE[n] = c
    return c
# ---- v41: meaning search over the libraries (vectors cached in C:\LocalAI\Vectors\<library>.vec; BM25 stays as the fallback)
import operator, array
VEC_DIR = J(ROOT, 'Vectors'); os.makedirs(VEC_DIR, exist_ok=True)
VEC = {}            # library -> {'h': {hash: array}, 'mtime': .., 'lock'}
VEC_STATE = {}      # library -> {'done', 'total', 'at'}
VEC_LOCK = threading.Lock()
VEC_USED = {}       # library -> when it was last searched (it gets its vectors first)
EMBED_Q = 'Instruct: Given a question, find the passages from the documents that answer it\nQuery: '
def vec_hash(text): return hashlib.sha1(text.encode('utf-8', 'replace')).digest()
def vec_file(n): return J(VEC_DIR, re.sub(r'[^A-Za-z0-9_.-]', '_', n) + '.vec')
REC = 20 + 4 * EMBED_DIMS
def vec_load(n):
    f = vec_file(n); mt = os.path.getmtime(f) if os.path.isfile(f) else 0
    c = VEC.get(n)
    if c and c['mtime'] == mt: return c['h']
    h = {}
    if mt:
        with open(f, 'rb') as fh: data = fh.read()
        for i in range(0, len(data) - REC + 1, REC):
            a = array.array('f'); a.frombytes(data[i + 20:i + REC]); h[data[i:i + 20]] = a
    VEC[n] = {'h': h, 'mtime': mt}
    return h
def embed(texts, query=False, timeout=60):
    """vectors (EMBED_DIMS long, unit length) for a list of texts, or None when the model is not running"""
    if not port_open(EMBED_PORT): return None
    body = json.dumps({'input': [(EMBED_Q if query else '') + t[:1000] for t in texts]}).encode()     # the start of a passage carries most of its meaning; half the work
    try:
        with NOPROXY_OPEN(urllib.request.Request('http://127.0.0.1:%d/v1/embeddings' % EMBED_PORT, body, {'Content-Type': 'application/json'}), timeout=timeout) as r:
            data = json.loads(r.read())['data']
    except Exception as e:
        plog('meaning search: the embedding model did not answer (%s)' % str(e)[:80]); return None
    out = []
    for d in sorted(data, key=lambda d: d.get('index', 0)):
        v = d['embedding'][:EMBED_DIMS]                     # Qwen3-Embedding keeps its meaning when cut short (MRL); unit length again after cutting
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        out.append(array.array('f', [x / norm for x in v]))
    return out
def vec_index_lib(n, budget_s=20):
    """embeds the passages of one library that have no vector yet, for about budget_s seconds; returns how many were added"""
    chunks = lib_index(n)['chunks']
    if zim_list(n): zim_sum_start(n); chunks = chunks + zim_sum_chunks(n)
    h = vec_load(n)
    todo = [ch for ch in chunks if vec_hash(ch['text']) not in h]
    VEC_STATE[n] = {'done': len(chunks) - len(todo), 'total': len(chunks), 'at': time.strftime('%H:%M')}
    added, t0 = 0, time.time()
    while todo and time.time() - t0 < budget_s:
        batch, todo = todo[:8], todo[8:]
        vs = embed([ch['text'] for ch in batch], timeout=240)
        if not vs: break
        with VEC_LOCK, open(vec_file(n), 'ab') as fh:
            for ch, v in zip(batch, vs): k = vec_hash(ch['text']); fh.write(k + v.tobytes()); h[k] = v
        VEC[n]['mtime'] = os.path.getmtime(vec_file(n)); added += len(batch)
        VEC_STATE[n]['done'] += len(batch)
    return added
def ram_free_gb():
    """free physical RAM in GB (None if it cannot be read)"""
    if not WIN: return None
    try:
        import ctypes
        class MS(ctypes.Structure):
            _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong)] + [(x, ctypes.c_ulonglong) for x in
                       ('ullTotalPhys', 'ullAvailPhys', 'ullTotalPageFile', 'ullAvailPageFile', 'ullTotalVirtual', 'ullAvailVirtual', 'ullAvailExtendedVirtual')]
        m = MS(); m.dwLength = ctypes.sizeof(MS); ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.ullAvailPhys / 2**30
    except Exception: return None
VEC_MIN_FREE_GB = 6
def vec_loop():
    """in the background: gives vectors to the passages of the libraries you search (only new or changed passages after the first time).
    v41d: never touches a library nobody has searched (reading every library at once ran the Dell out of RAM, 11-15 01:38),
    and waits while free RAM is under VEC_MIN_FREE_GB."""
    time.sleep(60)
    while True:
        busy = False
        try:
            free = ram_free_gb()
            if free is not None and free < VEC_MIN_FREE_GB:
                VEC_STATE['_paused'] = 'waiting: only %.1f GB RAM free' % free
                for n in list(LIB_CACHE):                      # give back word indexes nobody used in the last 10 minutes
                    if time.time() - VEC_USED.get(n, 0) > 600: LIB_CACHE.pop(n, None)
            elif port_open(EMBED_PORT):
                VEC_STATE.pop('_paused', None)
                order = sorted((n for n in lib_list() if n in VEC_USED), key=lambda n: -VEC_USED[n])   # only libraries you search, newest first
                for n in order:
                    if vec_index_lib(n): busy = True; break
        except Exception as e: plog('meaning search indexing: %r' % e)
        time.sleep(2 if busy else 120)
def vec_rank(n, query, chunks):
    """passages ranked by meaning (best first) as [(similarity, chunk)], or [] when vectors are not available"""
    h = vec_load(n)
    if not h: return []
    qv = embed([query], query=True, timeout=8)
    if not qv: return []
    q = qv[0]; mul = operator.mul; res = []
    for ch in chunks:
        v = h.get(vec_hash(ch['text']))
        if v is not None: res.append((sum(map(mul, q, v)), ch))
    res.sort(key=lambda x: -x[0])
    return res[:200]
def lib_search(n, query, k=8, budget=14000):
    """lib_search_raw with the owner's old names turned into the current one (Dec 4, owner_rename): every caller (chat, rooms, ask_brain, agents) gets it"""
    return [dict(h, text=owner_rename(h.get('text'))) for h in lib_search_raw(n, query, k, budget)]
def lib_search_raw(n, query, k=8, budget=14000):
    """the best-matching passages for a question: the library's own files and folders, plus its .zim files (Nov 30), taken turn about"""
    hits = lib_search_files(n, query, k, budget)
    zh = zim_search(n, query, k, budget) if zim_list(n) else []
    if not zh or not hits: return zh or hits
    out, used = [], 0
    for h in (h for pair in zip(hits + [None] * len(zh), zh + [None] * len(hits)) for h in pair if h):
        if len(out) >= k: break
        if used + len(h['text']) > budget: continue
        out.append(h); used += len(h['text'])
    return out
def lib_search_files(n, query, k=8, budget=14000):
    """the best-matching passages for a question, up to about budget characters.
    v41: word matching (BM25) and meaning (vectors) are merged by rank (reciprocal rank fusion), so a passage that says the same
    thing in other words is found too. Without the embedding model it is word matching alone, as before."""
    idx = lib_index(n); VEC_USED[n] = time.time()
    words = bm25_top(idx, query, 60, 10**9)
    meaning = vec_rank(n, query, idx['chunks'])
    if not meaning:
        return [{'file': ch['file'], 'part': ch['part'], 'score': sc, 'text': ch['text'], 'by': 'words'} for sc, ch in bm25_top(idx, query, k, budget)]
    fused = {}
    for rank, (sc, ch) in enumerate(words): fused.setdefault(id(ch), [0.0, ch, set()]); fused[id(ch)][0] += 1.0 / (60 + rank); fused[id(ch)][2].add('words')
    cut = max(0.2, meaning[0][0] * 0.6)                        # drop passages far less related than the best one
    for rank, (sim, ch) in enumerate(meaning):
        if sim < cut: break
        fused.setdefault(id(ch), [0.0, ch, set()]); fused[id(ch)][0] += 1.0 / (60 + rank); fused[id(ch)][2].add('meaning')
    out, used = [], 0
    for sc, ch, by in sorted(fused.values(), key=lambda x: -x[0]):
        if len(out) >= k: break
        if used + len(ch['text']) > budget: continue
        out.append({'file': ch['file'], 'part': ch['part'], 'score': round(sc * 1000, 1), 'text': ch['text'], 'by': '+'.join(sorted(by))}); used += len(ch['text'])
    return out
def bm25_top(idx, query, k=8, budget=14000, skip=None, min_score=0.0):
    q = list(dict.fromkeys(lib_words(query)))
    if not q or not idx['chunks']: return []
    N = len(idx['chunks']); res = []
    for ch in idx['chunks']:
        if skip and skip(ch): continue
        s = 0.0
        for w in q:
            f = ch['tf'].get(w)
            if not f: continue
            idf = math.log(1 + (N - idx['df'][w] + 0.5) / (idx['df'][w] + 0.5))
            s += idf * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * ch['len'] / idx['avg']))
        if s > min_score: res.append((s, ch))
    res.sort(key=lambda x: -x[0])
    out, used = [], 0
    for s, ch in res[:k * 2]:
        if len(out) >= k or used + len(ch['text']) > budget: continue
        out.append((round(s, 2), ch)); used += len(ch['text'])
    return out
# ---- ZIM libraries (Nov 30): a library can point at Kiwix .zim files (Wikipedia Medicine, iFixit, all of Wikipedia) without copying
# them into Library\: library.json "zim": "D:\\...\\file.zim" (or a list), or a .zim added with Add folder / file. Each search is a
# lookup, then a dip in: the .zim's own full-text index (its title index when it has none) names the best few articles, only those
# are read, cut into the usual ~1,200-char passages and ranked with the question's words. libzim runs in its own venv through
# Tools\Reference\zim_search.py (never pip-installed into the panel's Python, and a libzim crash cannot take the panel down).
# Mid-size .zims (up to ZIM_SUM_MAX articles) also get a summary table, title + first paragraph of every article, in
# Vectors\<library>__<zim>.zimsum.jsonl: the meaning search ranks it and brings in up to ZIM_SUM_EXTRA articles the words missed.
ZIM_HELPER = J(TOOLS, 'Reference', 'zim_search.py')
ZIM_ARTICLES, ZIM_SUM_MAX, ZIM_SUM_EXTRA = 5, 100000, 3
ZIM_SUM = {}            # summary file -> {'mtime', 'chunks'}
ZIM_BUILD = {}          # summary file -> the helper building it (once per panel run, also when it failed)
def zim_python(n=None):
    """a Python that has libzim: library.json zim_python, site.json reference.zim_python, Tools\Reference\venv, the reference venv on D:"""
    for p in ((lib_conf(n).get('zim_python') if n else None), site('reference.zim_python'),
              J(TOOLS, 'Reference', 'venv', 'Scripts', 'python.exe'), r'D:\LocalAI-Data\ref-venv\Scripts\python.exe'):
        if p and os.path.isfile(p): return p
    return None
def zim_list(n):
    """the .zim files of a library that are there right now"""
    conf = lib_conf(n); z = conf.get('zim') or []
    z = [z] if isinstance(z, str) else list(z)
    z += [x for x in conf.get('links', []) if str(x).lower().endswith('.zim')]
    return [p for p in dict.fromkeys(z) if os.path.isfile(p)]
def zim_tag(z): return os.path.splitext(os.path.basename(z))[0]
def zim_run(n, args, timeout=30):
    py = zim_python(n)
    if not py: raise RuntimeError('no Python with libzim for the .zim libraries (set reference.zim_python in site.json)')
    r = subprocess.run([py, '-I', ZIM_HELPER] + args, capture_output=True, timeout=timeout, creationflags=NOWIN)
    try: res = json.loads(r.stdout.decode('utf-8', 'replace') or '{}')
    except ValueError: res = {}
    if not res.get('ok'): raise RuntimeError(res.get('error') or r.stderr.decode('utf-8', 'replace').strip()[-200:] or 'the .zim helper gave no answer')
    return res
def zim_sum_file(n, z): return J(VEC_DIR, re.sub(r'[^A-Za-z0-9_.-]', '_', n) + '__' + re.sub(r'[^A-Za-z0-9_.-]', '_', zim_tag(z)) + '.zimsum.jsonl')
def zim_sum_start(n):
    """starts building the summary table of each .zim of the library that has none yet (in the background, one helper per .zim)"""
    py = zim_python(n)
    for z in zim_list(n):
        f = zim_sum_file(n, z)
        if not py or f in ZIM_BUILD or os.path.isfile(f) or os.path.isfile(f + '.skip'): continue
        ZIM_BUILD[f] = subprocess.Popen([py, '-I', ZIM_HELPER, 'summaries', '--zim', z, '--out', f, '--max', str(ZIM_SUM_MAX)],
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NOWIN)
        plog('zim library %s: building the summary table of %s' % (n, os.path.basename(z)))
def zim_sum_chunks(n):
    """the summary table entries of a library's .zim files, shaped like passages (only those whose table is built)"""
    out = []
    for z in zim_list(n):
        f = zim_sum_file(n, z)
        if not os.path.isfile(f): continue
        mt = os.path.getmtime(f); c = ZIM_SUM.get(f)
        if not c or c['mtime'] != mt:
            chunks, tag = [], zim_tag(z)
            with open(f, encoding='utf-8', errors='replace') as fh:
                for line in fh:
                    try: d = json.loads(line)
                    except ValueError: continue
                    chunks.append({'file': '%s / %s' % (tag, d['title']), 'part': 0, 'text': d['title'] + '\n' + d['sum'], 'zim': z, 'path': d['path'], 'zimsum': True})
            c = ZIM_SUM[f] = {'mtime': mt, 'chunks': chunks}
        out += c['chunks']
    return out
def zim_search(n, query, k=8, budget=14000):
    """passages from the library's .zim files for a question, shaped like lib_search's hits ('by': 'zim')"""
    query = ' '.join(str(query or '').split())[:300]
    zims = zim_list(n)
    if not zims or not query: return []
    extra = {}
    sums = zim_sum_chunks(n)
    if sums:
        for sim, ch in vec_rank(n, query, sums)[:ZIM_SUM_EXTRA * 2]: extra.setdefault(ch['zim'], []).append(ch['path'])
    arts = []
    for z in zims:
        try:
            got = zim_run(n, ['search', '--zim', z, '--q', query, '--n', str(ZIM_ARTICLES)])['articles']
            have = {a['path'] for a in got}
            more = [p for p in dict.fromkeys(extra.get(z, [])) if p not in have][:ZIM_SUM_EXTRA]
            if more: got += zim_run(n, ['get', '--zim', z] + [x for p in more for x in ('--path', p)])['articles']
            arts += [(z, a, rank) for rank, a in enumerate(got)]
        except Exception as e: plog('zim library %s (%s): %s' % (n, os.path.basename(z), str(e)[:160]))
    chunks, df = [], {}
    for z, a, rank in arts:
        for i, piece in enumerate(lib_pieces(a['text'])):
            ws = lib_words(piece + ' ' + a['title']); tf = {}
            for w in ws: tf[w] = tf.get(w, 0) + 1
            for w in tf: df[w] = df.get(w, 0) + 1
            chunks.append({'file': '%s / %s' % (zim_tag(z), a['title']), 'part': i + 1, 'text': piece.strip(), 'tf': tf, 'len': max(1, len(ws)), 'rank': rank})
    if not chunks: return []
    idx = {'chunks': chunks, 'df': df, 'avg': sum(ch['len'] for ch in chunks) / len(chunks)}
    scored = [(sc * (1.25 - 0.05 * min(ch['rank'], 5)), ch) for sc, ch in bm25_top(idx, query, len(chunks), 10**9)]   # the .zim's own order counts a little
    if not scored: scored = [(0.0, ch) for ch in chunks if ch['part'] == 1]            # the words never match (a title hit): the start of each article
    scored.sort(key=lambda x: -x[0])
    out, used = [], 0
    for sc, ch in scored:
        if len(out) >= k: break
        if used + len(ch['text']) > budget: continue
        out.append({'file': ch['file'], 'part': ch['part'], 'score': round(sc, 2), 'text': ch['text'], 'by': 'zim'}); used += len(ch['text'])
    return out
def lib_version(n):
    """v34: the version line from <library>\\VERSION.txt (written by Get-Code-Libraries.bat), or ''"""
    try:
        with open(J(lib_path(n), 'VERSION.txt'), encoding='utf-8', errors='replace') as f: t = f.read(600)
    except OSError: return ''
    m = re.search(r'^version:\s*(.+)$', t, re.M)
    return ' '.join(m.group(1).split())[:60] if m else ''
def lib_context(n, query, budget=14000):
    hits = lib_search(n, query, budget=budget)
    if not hits: return ''
    ver = lib_version(n)
    return ('Passages from the user\'s own documents (library "%s"%s). Use them when they are relevant, stay consistent with them, and '
            'say which file a fact comes from when it helps. If they do not cover the question, say so rather than guessing.\n\n' % (n, (', version ' + ver) if ver else '') +
            '\n\n'.join('[%s, part %d]\n%s' % (h['file'], h['part'], h['text']) for h in hits))
# ---- v42: transcripts. whisper.cpp (large-v3, q5) turns videos and audio into text that a library can search.
# Local-Brain installs whisper.cpp and ffmpeg by itself (official GitHub releases) into Tools\whisper and Tools\ffmpeg.
WHISPER_DIR, FFMPEG_DIR, WHISPER_MODELS = J(TOOLS, 'whisper'), J(TOOLS, 'ffmpeg'), J(LLM_DIR, 'whisper')
MEDIA_EXT = ('.mp4', '.mkv', '.mov', '.avi', '.webm', '.m4v', '.wmv', '.flv', '.mp3', '.wav', '.m4a', '.flac', '.ogg', '.opus', '.aac', '.wma')
TRANS = {'install': '', 'jobs': [], 'running': None, 'lock': threading.Lock()}
TRANS_FILE = J(PANEL_DIR, 'transcripts.json')
def _find(root, names):
    for base, _, files in os.walk(root):
        for fn in files:
            if fn.lower() in names: return J(base, fn)
    return None
def whisper_exe(): return _find(WHISPER_DIR, ('whisper-cli.exe',)) if os.path.isdir(WHISPER_DIR) else None     # main.exe is only a 'deprecated' stub in new builds
def ffmpeg_exe():
    return (_find(FFMPEG_DIR, ('ffmpeg.exe',)) if os.path.isdir(FFMPEG_DIR) else None) or shutil.which('ffmpeg')
def whisper_model():
    fs = sorted(glob.glob(J(WHISPER_MODELS, 'ggml-*.bin')), key=os.path.getsize, reverse=True)
    return fs[0] if fs else None
def _gh_latest_asset(repo, want):
    """the download link of the newest release file of a GitHub repo whose name passes want(name)"""
    # newest first; some projects (whisper.cpp) put the files on a build tag next to an empty version release
    req = urllib.request.Request('https://api.github.com/repos/%s/releases?per_page=10' % repo, headers={'User-Agent': 'Local-Brain', 'Accept': 'application/vnd.github+json'})
    with urllib.request.urlopen(req, timeout=30) as r: rels = json.loads(r.read())
    for rel in rels:
        if rel.get('draft') or rel.get('prerelease'): continue
        for a in rel.get('assets', []):
            if want(a['name'].lower()): return a['browser_download_url'], a['name'], rel.get('tag_name', '')
    raise RuntimeError('no matching file in the last %d %s releases' % (len(rels), repo))
def _fetch_unzip(url, dest_dir, label):
    os.makedirs(dest_dir, exist_ok=True); z = J(dest_dir, 'download.zip')
    TRANS['install'] = 'downloading %s...' % label
    r = subprocess.run(['curl.exe', '-L', '--fail', '-sS', '--retry', '3', '-o', z, url], capture_output=True, text=True, timeout=3600, creationflags=NOWIN)
    if r.returncode != 0: raise RuntimeError('%s download failed: %s' % (label, (r.stderr or '')[-200:]))
    TRANS['install'] = 'unpacking %s...' % label
    with zipfile.ZipFile(z) as zf: zf.extractall(dest_dir)
    os.remove(z)
def trans_install():
    """fetches whisper.cpp (CUDA build, CPU build as the fallback) and ffmpeg; runs in the background"""
    def go():
        try:
            if not whisper_exe():
                try: url, name, tag = _gh_latest_asset('ggml-org/whisper.cpp', lambda n: ('cuda-12' in n or 'cublas-12' in n) and n.endswith('x64.zip'))
                except Exception: url, name, tag = _gh_latest_asset('ggml-org/whisper.cpp', lambda n: n == 'whisper-bin-x64.zip')
                plog('transcripts: installing whisper.cpp %s (%s)' % (tag, name)); _fetch_unzip(url, WHISPER_DIR, 'whisper.cpp %s' % tag)
            if not ffmpeg_exe():
                _fetch_unzip('https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip', FFMPEG_DIR, 'ffmpeg')
            TRANS['install'] = 'ready' if whisper_exe() and ffmpeg_exe() else 'something is still missing (see the panel log)'
            plog('transcripts: whisper %s, ffmpeg %s' % (whisper_exe(), ffmpeg_exe()))
        except Exception as e:
            TRANS['install'] = 'install failed: %s' % str(e)[:200]; plog('transcripts install failed: %r' % e)
    if TRANS['install'].startswith(('downloading', 'unpacking')): return {'message': 'Already installing.'}
    threading.Thread(target=go, daemon=True).start()
    return {'message': 'Installing whisper.cpp and ffmpeg in the background (about 500 MB).'}
def _gpu_1660():
    """the 1660's index in PCI order and its free MB (whisper runs there so the Teslas keep their work), or (None, 0)"""
    out = run(['nvidia-smi', '--query-gpu=index,name,memory.free', '--format=csv,noheader,nounits'], 15)
    for line in out.splitlines():
        p = [x.strip() for x in line.split(',')]
        if len(p) >= 3 and card_is(p[1], 'small'):
            try: return p[0], int(float(p[2]))
            except ValueError: pass
    return None, 0
def trans_load(): return load_json(TRANS_FILE, {'jobs': []})
def trans_save(d): save_json(TRANS_FILE, d)
def trans_queue(folder, library, by='you'):
    folder = os.path.abspath(str(folder or '').strip().strip('"'))
    if not os.path.exists(folder): raise RuntimeError('Not found on this PC: %s' % folder)
    n = lib_name(library)
    if not os.path.isdir(lib_path(n)): raise RuntimeError('No library called %s.' % n)
    files = [folder] if os.path.isfile(folder) else [J(b, f) for b, _, fs in os.walk(folder) for f in sorted(fs) if f.lower().endswith(MEDIA_EXT)]
    files = [f for f in files if f.lower().endswith(MEDIA_EXT)]
    if not files: raise RuntimeError('No video or audio files in %s.' % folder)
    d = trans_load(); have = {(j['file'], j['library']) for j in d['jobs']}; added = 0
    for f in files:
        if (f, n) in have: continue
        d['jobs'].append({'file': f, 'library': n, 'root': folder if os.path.isdir(folder) else os.path.dirname(folder), 'status': 'waiting', 'by': by, 'added': time.strftime('%Y-%m-%d %H:%M')}); added += 1
    trans_save(d)
    msg = 'Queued %d file%s for transcripts into the library %s%s.' % (added, '' if added == 1 else 's', n, '' if added == len(files) else ' (%d already in the queue)' % (len(files) - added))
    if not (whisper_exe() and ffmpeg_exe()): msg += ' ' + trans_install()['message']
    return {'message': msg, 'queued': added}
def _ts(sec): sec = int(sec); return '%d:%02d:%02d' % (sec // 3600, sec % 3600 // 60, sec % 60) if sec >= 3600 else '%d:%02d' % (sec // 60, sec % 60)
def trans_one(job):
    src, n = job['file'], job['library']
    rel = os.path.relpath(src, job['root']) if src.startswith(job['root']) else os.path.basename(src)
    out_txt = J(lib_path(n), 'Transcripts', os.path.splitext(rel)[0] + '.txt')
    if os.path.isfile(out_txt) and os.path.getmtime(out_txt) >= os.path.getmtime(src): return 'already transcribed', out_txt
    os.makedirs(os.path.dirname(out_txt), exist_ok=True)
    tmp = J(PANEL_DIR, 'output', 'whisper-in.wav'); base = J(PANEL_DIR, 'output', 'whisper-out')
    r = subprocess.run([ffmpeg_exe(), '-y', '-v', 'error', '-i', src, '-vn', '-ar', '16000', '-ac', '1', '-c:a', 'pcm_s16le', tmp], capture_output=True, text=True, timeout=3600, creationflags=NOWIN)
    if r.returncode != 0 or not os.path.isfile(tmp): raise RuntimeError('ffmpeg could not read it: %s' % (r.stderr or '')[-200:])
    secs = max(1, (os.path.getsize(tmp) - 44) // 32000)
    idx, free = _gpu_1660(); env = cuda_env(want='-1')
    args = [whisper_exe(), '-m', whisper_model(), '-f', tmp, '-l', 'auto', '-osrt', '-of', base, '-t', '8', '-np']
    if idx is not None and free >= 2500 and not index_blocked(idx): env = cuda_env(want=[idx]); where = _sn('⟨SMALL⟩')
    else: args.append('-ng'); where = 'CPU'          # Dec 8: a blocked small card (the Dell's 1660) -> the CPU
    job['where'] = where
    r = subprocess.run(args, capture_output=True, text=True, timeout=max(1800, secs * 6), env=env, cwd=os.path.dirname(whisper_exe()), creationflags=NOWIN)
    srt = base + '.srt'
    if r.returncode != 0 or not os.path.isfile(srt): raise RuntimeError('whisper failed: %s' % ((r.stderr or r.stdout or '')[-300:]))
    lines = []
    with open(srt, encoding='utf-8', errors='replace') as f: blocks = f.read().strip().split('\n\n')
    for b in blocks:
        p = b.strip().splitlines()
        if len(p) >= 3:
            m = re.match(r'(\d+):(\d+):(\d+)', p[1])
            t = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) if m else 0
            lines.append('[%s] %s' % (_ts(t), ' '.join(x.strip() for x in p[2:])))
    with open(out_txt, 'w', encoding='utf-8') as f:
        f.write('Transcript of %s\n(%s long, made by whisper on the %s, %s)\n\n' % (src, _ts(secs), where, time.strftime('%Y-%m-%d')) + '\n'.join(lines) + '\n')
    for x in (tmp, srt):
        try: os.remove(x)
        except OSError: pass
    LIB_CACHE.pop(n, None)
    return '%d lines, %s on the %s' % (len(lines), _ts(secs), where), out_txt
def trans_loop():
    time.sleep(30)
    while True:
        try:
            d = trans_load(); job = next((j for j in d['jobs'] if j['status'] == 'waiting'), None)
            if job and whisper_exe() and ffmpeg_exe() and whisper_model():
                job['status'] = 'working'; job['started'] = time.strftime('%H:%M:%S'); trans_save(d); TRANS['running'] = job['file']; t0 = time.time()
                try:
                    note, out = trans_one(job); job.update(status='done', note=note, out=out, secs=round(time.time() - t0))
                    plog('transcript: %s (%s)' % (os.path.basename(job['file']), note))
                except Exception as e:
                    job.update(status='failed', note=str(e)[:300]); plog('transcript failed: %s: %s' % (job['file'], e))
                TRANS['running'] = None
                d2 = trans_load()
                for j in d2['jobs']:
                    if j['file'] == job['file'] and j['library'] == job['library']: j.update(job)
                trans_save(d2); continue
        except Exception as e: plog('transcripts loop: %r' % e)
        time.sleep(20)
def trans_state():
    d = trans_load(); jobs = d['jobs']
    return {'installed': bool(whisper_exe() and ffmpeg_exe()), 'model': os.path.basename(whisper_model() or '') or None, 'install': TRANS['install'],
            'running': TRANS['running'], 'counts': {s: sum(1 for j in jobs if j['status'] == s) for s in ('waiting', 'working', 'done', 'failed')},
            'recent': [{k: j.get(k) for k in ('file', 'library', 'status', 'note', 'secs', 'where')} for j in jobs[-15:]][::-1]}
def trans_action(b):
    a = b.get('action')
    if a == 'install': return trans_install()
    if a == 'queue': return trans_queue(b.get('folder'), b.get('library'))
    if a == 'retry':
        d = trans_load(); k = 0
        for j in d['jobs']:
            if j['status'] == 'failed': j['status'] = 'waiting'; k += 1
        trans_save(d); return {'message': 'Trying %d again.' % k}
    if a == 'clear':
        d = trans_load(); d['jobs'] = [j for j in d['jobs'] if j['status'] in ('waiting', 'working')]; trans_save(d); return {'message': 'Cleared the finished ones from the list.'}
    raise RuntimeError('unknown action')
def lib_state():
    res = []
    for n in lib_list():
        c = LIB_CACHE.get(n)
        res.append({'name': n, 'links': lib_conf(n).get('links', []), 'folder': lib_path(n), 'version': lib_version(n),
                    'own': sorted(os.path.relpath(f, lib_path(n)) for f in lib_files(n) if f.startswith(lib_path(n)))[:200],
                    'files': c['files'] if c else None, 'passages': len(c['chunks']) if c else None, 'meaning': VEC_STATE.get(n), 'zims': zim_list(n)})
    return {'libraries': res, 'root': LIB_DIR}
def lib_action(b):
    act = b.get('action')
    if act == 'create':
        n = lib_name(b.get('name'))
        if os.path.isdir(lib_path(n)): raise RuntimeError('There is already a library called %s.' % n)
        os.makedirs(lib_path(n)); save_json(J(lib_path(n), 'library.json'), {'links': []})
        return {'message': 'Made the library %s. Add folders, files or notes to it.' % n}
    n = lib_name(b.get('name'))
    if not os.path.isdir(lib_path(n)): raise RuntimeError('No library called %s.' % n)
    conf = lib_conf(n)
    if act == 'link':
        path = os.path.abspath(str(b.get('path') or '').strip().strip('"'))
        if not os.path.exists(path): raise RuntimeError('Not found on this PC: %s' % path)
        if path in conf['links']: return {'message': 'Already in the library.'}
        conf['links'].append(path); save_json(J(lib_path(n), 'library.json'), conf); LIB_CACHE.pop(n, None)
        if path.lower().endswith('.zim'):
            return {'message': 'Added %s. Searches look things up inside it directly; nothing is copied.%s' % (os.path.basename(path),
                    '' if zim_python(n) else ' But no Python with libzim was found, so it cannot be read yet (see the guide).')}
        cnt = len(lib_files(n))
        return {'message': 'Added %s. The library now reads %d file%s.' % (path, cnt, '' if cnt == 1 else 's')}
    if act == 'unlink':
        conf['links'] = [x for x in conf['links'] if x != b.get('path')]; save_json(J(lib_path(n), 'library.json'), conf); LIB_CACHE.pop(n, None)
        return {'message': 'Removed from the library (the files themselves are untouched).'}
    if act == 'note':
        title = re.sub(r'[^A-Za-z0-9 _-]', '', str(b.get('title') or 'note'))[:60].strip() or 'note'; text = str(b.get('text') or '').strip()
        if not text: raise RuntimeError('The note is empty.')
        with open(J(lib_path(n), title + '.md'), 'w', encoding='utf-8') as f: f.write(text + '\n')
        LIB_CACHE.pop(n, None); return {'message': 'Saved %s.md in %s.' % (title, n)}
    if act == 'search':
        t0 = time.time(); hits = lib_search(n, str(b.get('q') or ''), k=6, budget=9000); idx = LIB_CACHE.get(n) or {}
        return {'hits': hits, 'files': idx.get('files'), 'passages': len(idx.get('chunks', [])), 'seconds': round(time.time() - t0, 2)}
    if act == 'rebuild':
        LIB_CACHE.pop(n, None); idx = lib_index(n)
        return {'message': 'Read %d files into %d passages.' % (idx['files'], len(idx['chunks']))}
    if act == 'remove':
        dst = J(LIB_DIR, '_removed', '%s %s' % (n, time.strftime('%Y%m%d-%H%M%S'))); os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.move(lib_path(n), dst); LIB_CACHE.pop(n, None)
        return {'message': 'Library removed. Its own notes are kept in Library\\_removed; linked folders were never touched.'}
    raise RuntimeError('Unknown library action.')


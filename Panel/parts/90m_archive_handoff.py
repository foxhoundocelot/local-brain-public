# 90m_archive_handoff.py - a chat filed with /archive also gets a Handoffs entry (Nov 26; the owner: "in local brain i archived a few
# chats with hand offs but nothing shows up in that tab it needs to be automatic").
# After /archive saves a pasted chat (90g/90j), this writes one entry into the hub's own HANDOFF.md (90l), so it shows on TALK > Handoffs:
#   - if the paste already holds a handoff a Claude chat wrote ("## <date>: <title>" + "**Status:**"), the newest one is used as it is;
#   - otherwise Minerva (M40) writes one from the chat: status, where things are, done, next steps, gotchas.
# Title "<topic>: <archive title>", so each archived chat is its own entry; the resume prompt points at the archived file.
# Runs in the background after the reply, so /archive answers as fast as before. Chats Local-Brain archives by itself (90k) get no entry.
# Record of what got an entry: Library\Archive\_handoffs.json (a file is never given two).
# Backfill chats archived before this part: runner {"tool":"archive_handoffs","since":"2026-11-26"} (only /archive pastes, never 90k's).
# Switch off: CFG archive_handoffs = false.
CFG.setdefault('archive_handoffs', True)
AH_STATE = J(ARCHIVE_DIR, '_handoffs.json')
AH = {'last': '', 'made': 0, 'failed': 0, 'lock': threading.Lock()}
AH_LOCAL = threading.local()
AH_LABELS = (('where', 'Where things are'), ('done', 'Done so far'), ('next', 'Next steps'), ('gotchas', 'Gotchas / decisions'), ('resume', 'Resume prompt'))


def ah_state():
    return load_json(AH_STATE, {}) or {}


def ah_fields_from_md(md):
    """a pasted handoff entry -> the fields ho_save takes"""
    out = {}
    for key, label in AH_LABELS + (('status', 'Status'),):
        m = re.search(r'(?is)\*\*%s:\*\*[ \t]*(.*?)(?=\n\*\*[A-Z][^*\n]{0,40}:\*\*|\Z)' % re.escape(label), md)
        if m and m.group(1).strip(): out[key] = m.group(1).strip()
    for k in ('resume', 'status'):
        if out.get(k): out[k] = out[k].splitlines()[0].strip()
    return out


def ah_from_paste(text):
    """the newest handoff a Claude chat wrote inside the paste, or None"""
    best = None
    for e in ho_parse(text or ''):
        if not e.get('status'): continue
        k = (e['date'], e.get('time') or '')
        if best is None or k > best[0]: best = (k, e)
    return ah_fields_from_md(best[1]['md']) if best else None


def ah_from_ai(text, topic, title):
    sample = text if len(text) <= 9000 else text[:5000] + '\n\n[...]\n\n' + text[-4000:]
    msgs = [{'role': 'system', 'content':
             'You write a handoff note so a later AI chat can carry on this work. Reply with ONLY a JSON object: '
             '{"status": "in progress" | "done" | "parked", "where": "...", "done": "...", "next": "...", "gotchas": "...", "resume": "..."}. '
             'where = full file paths, folders, PCs, servers named in the chat. done = what got finished, one line each. '
             'next = numbered next steps still open (empty if the work is done). gotchas = decisions made and traps found. '
             'resume = one sentence the user can paste into a new chat to pick this up. Use only what the chat says. '
             'Never copy keys, passwords or tokens.'},
            {'role': 'user', 'content': 'Project: %s\nChat: %s\n\nThe chat:\n\n%s\n\nJSON object only:' % (topic, title, sample)}]
    r = http_json(LLAMA + '/v1/chat/completions', {'messages': msgs, 'max_tokens': 900, 'temperature': 0.1}, timeout=300)
    a = re.sub(r'(?s)<think>.*?</think>', '', r['choices'][0]['message']['content'] or '')
    d = json.loads(re.search(r'\{.*\}', a, re.S).group(0))
    return {k: (d.get(k) if isinstance(d.get(k), (str, list)) else '') for k in ('status', 'where', 'done', 'next', 'gotchas', 'resume')}


def ah_make(path, text=None):
    """one archived file -> one hub handoff entry; returns the entry title"""
    with AH['lock']:
        if path in ah_state(): return ah_state()[path]
    if text is None:
        with open(path, encoding='utf-8', errors='replace') as f: raw = f.read()
        text = raw.split('\n---\n', 1)[1] if '\n---\n' in raw else raw
    with open(path, encoding='utf-8', errors='replace') as f: head = f.read(1500)
    topic = os.path.basename(os.path.dirname(path))
    title = (re.search(r'(?m)^# (.*)$', head) or [None, os.path.basename(path)[11:-3].replace('_', ' ')])[1].strip()
    rel = os.path.relpath(path, LIB_DIR)
    f = ah_from_paste(text)
    how = 'from the chat\'s own handoff'
    if not f:
        f = ah_from_ai(text, topic, title); how = 'written by the local AI'
    for k in list(f):
        if isinstance(f[k], (list, tuple)): f[k] = '\n'.join('- %s' % str(x).strip() for x in f[k] if str(x).strip())
        f[k] = str(f[k] or '').strip()
    f['title'] = ('%s: %s' % (topic, title))[:120]
    f['resume'] = ((str(f.get('resume') or '').strip() + ' ') if f.get('resume') else '') + '(Full chat: Library\\%s)' % rel
    f['gotchas'] = (str(f.get('gotchas') or '').strip() + '\n- Archived with /archive; handoff %s.' % how).strip()
    if str(f.get('status') or '').strip().lower() not in HO_STATUSES: f['status'] = 'in progress'
    if not str(f.get('next') or '').strip(): f['next'] = '- (none listed)'
    ho_save(dict(f, pc=HO_HUB))
    with AH['lock']:
        st = ah_state(); st[path] = f['title']; save_json(AH_STATE, st)
    AH['made'] += 1; AH['last'] = '%s %s (%s)' % (now(), f['title'], how)
    plog('archive handoff: %s (%s)' % (f['title'], how))
    return f['title']


def ah_bg(path, text):
    def go():
        try: ah_make(path, text)
        except Exception as e:
            AH['failed'] += 1; AH['last'] = '%s failed for %s: %s' % (now(), os.path.basename(path), str(e)[:200])
            plog('archive handoff failed for %s: %r' % (path, e))
    threading.Thread(target=go, daemon=True, name='archive handoff').start()


_ah_auto_file_before = auto_file
def auto_file(c, text, rec):
    AH_LOCAL.auto = True
    try: return _ah_auto_file_before(c, text, rec)
    finally: AH_LOCAL.auto = False


_ah_archive_save_before = archive_save
def archive_save(text, hint=''):
    r = _ah_archive_save_before(text, hint)
    AH_LOCAL.queued = False
    if CFG.get('archive_handoffs', True) and not getattr(AH_LOCAL, 'auto', False):
        ah_bg(r[3], text); AH_LOCAL.queued = True
    return r


_ah_reply_before = Handler.archive_reply
def ah_reply(self, text):
    if getattr(AH_LOCAL, 'queued', False) and text.startswith('Archived under'):
        AH_LOCAL.queued = False
        text += '\n\nA handoff entry for it is being written now: it shows on **Handoffs** (this PC) in a minute or two.'
    return _ah_reply_before(self, text)
Handler.archive_reply = ah_reply


def ah_auto_paths():
    out = set()
    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k == 'path' and isinstance(v, str): out.add(os.path.normcase(os.path.abspath(v)))
                else: walk(v)
        elif isinstance(x, list):
            for v in x: walk(v)
    walk(load_json(J(ARCHIVE_DIR, '_auto.json'), {}))
    return out


def ah_runner(req):
    """{"tool":"archive_handoffs"} lists; "since":"YYYY-MM-DD" also makes entries for /archive files from that day on that have none"""
    st = ah_state(); auto = ah_auto_paths(); since = str(req.get('since') or '')
    todo, have = [], []
    if os.path.isdir(ARCHIVE_DIR):
        for topic in os.listdir(ARCHIVE_DIR):
            d = J(ARCHIVE_DIR, topic)
            if not os.path.isdir(d) or topic.startswith(('_', '.')): continue
            for fn in os.listdir(d):
                p = J(d, fn)
                if not fn.endswith('.md') or os.path.normcase(os.path.abspath(p)) in auto: continue
                if fn[:10] < since: continue
                (have if p in st else todo).append(p)
    made, errors = [], []
    if since:
        for p in sorted(todo):
            try: made.append(ah_make(p))
            except Exception as e: errors.append('%s: %s' % (os.path.basename(p), str(e)[:200]))
    return {'ok': not errors, 'made': made, 'errors': errors, 'with_entry': len(have), 'without_entry': [os.path.relpath(p, LIB_DIR) for p in todo] if not since else [],
            'stats': {k: AH[k] for k in ('last', 'made', 'failed')}, 'on': CFG.get('archive_handoffs', True)}


ext_runner_tool('archive_handoffs', ah_runner)
RUNNER_READ_ONLY['archive_handoffs'] = lambda r: not r.get('since')

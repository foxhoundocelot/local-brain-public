# 90g_archive.py - "/archive" in the chat (Nov 25, code chat; the owner: "if i paste a entire chat conversation in i want it to log it and
# categize it make is a command like /archive then i paste the context it reads it and puts it in a topic folder and adds it to a short
# call list it can read to find the files and context it needs").
#   /archive <pasted chat>        in one message, or
#   /archive                      then the pasted chat as the next message in the same chat (within 30 minutes).
#   /archive Robot <pasted chat> a first line that is just a topic name puts it in that topic.
# Minerva (M40) picks the topic, a title, a one-line summary and key words. The whole paste is saved as
# Library\Archive\<Topic>\<date> <title>.md, and Library\Archive\INDEX.md (the call list: one line per saved chat, by topic) is rebuilt.
# Asking about a topic later: when a chat message names an archive topic, the chat searches the Archive library before it answers,
# and the index lines for that topic go along, so the AI knows which files exist. The paste never goes to the AI as a chat turn.

ARCHIVE_DIR = J(LIB_DIR, 'Archive')
ARCHIVE_RE = re.compile(r'^\s*/archive\b[ \t]*([^\n]*)\n?(.*)$', re.S | re.I)
ARCHIVE_WAIT = {}           # chat id -> when "/archive" came alone (the next message is the paste)
ARCHIVE_MIN = 200           # characters: anything shorter is not a chat to archive


def archive_topics():
    t = set()
    if os.path.isdir(ARCHIVE_DIR):
        t |= {d for d in os.listdir(ARCHIVE_DIR) if os.path.isdir(J(ARCHIVE_DIR, d)) and not d.startswith(('_', '.'))}
    pj = load_json(J(LIB_DIR, 'Projects', 'projects.json'), {})
    t |= set(list((pj.get('projects') or {}).keys())[:40])
    return sorted(t, key=str.lower)


def archive_safe(s, n=60):
    return re.sub(r'\s+', ' ', re.sub(r'[^A-Za-z0-9 _\'-]', ' ', str(s or ''))).strip()[:n].strip() or ''


def archive_is_topic(s):
    # a first line counts as a topic name only when it looks like one: an existing topic, or up to 4 plain words
    # ("Robot", "KC TCG", "KC Battle Buddies"). A sentence ("let's continue the SFC3 Unity project") is part of the chat (Nov 25 fix).
    s = (s or '').strip()
    if not s or len(s) > 40: return False
    if s.lower() in {x.lower() for x in archive_topics()}: return True
    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]*", s)) and len(s.split()) <= 4


# archive_classify(): replaced by 90n_archive_topics.py (same code plus what each topic covers; this first copy was never called; removed Dec 2)


def archive_index():
    """rebuilds Library\\Archive\\INDEX.md from the saved files' headers: the short call list, newest first in each topic"""
    rows = {}
    for topic in sorted(os.listdir(ARCHIVE_DIR), key=str.lower):
        d = J(ARCHIVE_DIR, topic)
        if not os.path.isdir(d) or topic.startswith(('_', '.')): continue
        for fn in os.listdir(d):
            if not fn.endswith('.md'): continue
            try:
                with open(J(d, fn), encoding='utf-8', errors='replace') as f: head = f.read(1500)
            except OSError: continue
            g = lambda k: (re.search(r'(?m)^%s: (.*)$' % k, head) or [None, ''])[1].strip()
            rows.setdefault(topic, []).append((fn[:10], (re.search(r'(?m)^# (.*)$', head) or [None, fn[:-3]])[1].strip(), g('Summary'), g('Keywords'), '%s/%s' % (topic, fn)))
    out = ['# Archive call list', '', 'One line per archived chat, by topic: date | title | summary | key words | file (in Library\\Archive).',
           'Read the file for the full chat. Saved with /archive in the Local-Brain chat.', '']
    for topic in sorted(rows, key=str.lower):
        out += ['## %s (%d)' % (topic, len(rows[topic])), '']
        out += ['- %s | %s | %s | %s | %s' % r for r in sorted(rows[topic], reverse=True)]
        out.append('')
    with open(J(ARCHIVE_DIR, 'INDEX.md'), 'w', encoding='utf-8', newline='') as f: f.write('\n'.join(out))
    return sum(len(v) for v in rows.values())


def archive_save(text, hint=''):
    """saves one pasted chat; returns (topic, title, summary, path, total in archive)"""
    os.makedirs(ARCHIVE_DIR, exist_ok=True)
    lj = J(ARCHIVE_DIR, 'library.json')
    if not os.path.exists(lj):
        save_json(lj, {'links': [], 'title': 'Archive', 'about': 'Chats the owner pasted in with /archive, one folder per topic. INDEX.md lists them all.'})
    topic, title, summary, kw = archive_classify(text, hint)
    d = J(ARCHIVE_DIR, topic); os.makedirs(d, exist_ok=True)
    day = time.strftime('%Y-%m-%d')
    p = J(d, '%s %s.md' % (day, title.replace(' ', '_')))
    k = 2
    while os.path.exists(p): p = J(d, '%s %s (%d).md' % (day, title.replace(' ', '_'), k)); k += 1
    md = '# %s\n\nTopic: %s\nSaved: %s\nSummary: %s\nKeywords: %s\nWords: %d\n\n---\n\n%s\n' % (
        title, topic, time.strftime('%Y-%m-%d %H:%M'), summary, ', '.join(kw), len(text.split()), text.replace('\r\n', '\n').strip())
    with open(p, 'w', encoding='utf-8', newline='') as f: f.write(md)
    VEC_USED['Archive'] = time.time()                             # meaning search builds its vectors for the Archive next
    return topic, title, summary, p, archive_index()


def archive_topic_lines(msg):
    """index lines for any archive topic the message names (whole word), at most ~3,000 characters"""
    ix = J(ARCHIVE_DIR, 'INDEX.md')
    if not msg or not os.path.exists(ix): return ''
    with open(ix, encoding='utf-8', errors='replace') as f: t = f.read()
    out = []
    for m in re.finditer(r'(?m)^## (.+?) \(\d+\)\n\n((?:- .*\n?)+)', t):
        if re.search(r'(?i)\b%s\b' % re.escape(m.group(1)), msg): out.append('## %s\n%s' % (m.group(1), m.group(2).strip()))
    return '\n\n'.join(out)[:3000]


_chat_before_archive = Handler.chat
def archive_chat(self, b):
    msgs = b.get('messages') or []
    last = next((m.get('content', '') for m in reversed(msgs) if m.get('role') == 'user'), '') or ''
    cid = str(b.get('chat_id') or '')
    m = ARCHIVE_RE.match(last)
    paste = None; hint = ''
    if m and is_owner():
        same, rest = m.group(1).strip(), m.group(2).strip()
        if rest and archive_is_topic(same): hint, paste = archive_safe(same, 40), rest      # "/archive Robot" + the paste below it
        else: paste = (same + '\n' + rest).strip()
        if len(paste) < ARCHIVE_MIN:
            hint = hint or (archive_safe(paste, 40) if archive_is_topic(paste) else '')
            ARCHIVE_WAIT[cid] = (time.time(), hint)
            return self.archive_reply('Ready to archive. Paste the whole chat as your next message' + (' (topic: %s).' % hint if hint else '.'))
    elif cid in ARCHIVE_WAIT and is_owner():
        when, hint = ARCHIVE_WAIT.pop(cid)
        if time.time() - when < 1800: paste = last.strip()
    if paste is None:
        lines = archive_topic_lines(last) if is_owner() else ''
        if lines:                                                    # a question about an archived topic: search the Archive too
            if not b.get('library'): b['library'] = 'Archive'
            b['messages'] = [{'role': 'system', 'content': 'Archived chats on this topic (Library\\Archive\\INDEX.md - the files hold the full chats):\n' + lines}] + msgs
        return _chat_before_archive(self, b)
    if len(paste) < ARCHIVE_MIN: return self.archive_reply('That is too short to archive (%d characters). Paste the whole chat.' % len(paste))
    try: topic, title, summary, p, n = archive_save(paste, hint)
    except Exception as e:
        plog('archive failed: %r' % e); return self.archive_reply('Could not archive it: %s' % e)
    plog('archive: %s / %s (%d words)' % (topic, title, len(paste.split())))
    return self.archive_reply('Archived under **%s**: %s\n\n%s\n\nSaved as `%s` (%d words). The call list `Library\\Archive\\INDEX.md` now has %d chat(s). '
                              'Ask about "%s" any time and I will look there first.' % (topic, title, summary, os.path.relpath(p, LIB_DIR), len(paste.split()), n, topic))


def archive_reply(self, text):
    self.send_response(200); self.send_header('Content-Type', 'text/plain; charset=utf-8'); self.send_header('Cache-Control', 'no-store'); self.end_headers()
    self.wfile.write(text.encode('utf-8')); self.wfile.flush()


Handler.chat = archive_chat
Handler.archive_reply = archive_reply

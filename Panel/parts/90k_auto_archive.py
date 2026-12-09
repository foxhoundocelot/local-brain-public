# 90k_auto_archive.py - Local-Brain archives its own chats when they end (Nov 25, code chat; the owner: "every time a local chat is
# ended by start new chat session or 1hr time out i want it to automataclly archive its own chats").
# Every few minutes the panel looks at his saved chats (C:\LocalAI\Chats). A chat has ENDED when a newer chat was started after its
# last message, or nobody wrote in it for an hour. An ended chat is filed like /archive: the local AI picks topic, title, summary
# and key words, the files it names are backed up (90j), INDEX.md is rebuilt.
# A chat that goes on later is filed again into the SAME archive file (same topic), never a second copy.
# Left out: /archive and /update messages, chats pasted in with /archive (already archived), chats under 200 characters,
# guests' and other workspaces' chats. One chat per pass, so a backlog doesn't hog the chat AI.
# Stop it: create an empty file Library\Archive\_auto-off (delete it to start again). Record of what was filed: Library\Archive\_auto.json.
AUTO_STATE = J(ARCHIVE_DIR, '_auto.json')
AUTO_OFF = J(ARCHIVE_DIR, '_auto-off')
AUTO_IDLE = 3600            # seconds without a new message = ended
AUTO_EVERY = 180            # seconds between passes
AUTO_LOCK = threading.Lock()


def auto_ts(s):
    for f in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M'):
        try: return time.mktime(time.strptime(str(s or ''), f))
        except ValueError: pass
    return 0


def auto_text(c):
    """the chat as plain text without archive commands; '' when nothing worth keeping is left"""
    msgs = [m for m in c.get('messages') or [] if m.get('role') in ('user', 'assistant')]
    keep = []
    me = owner_name()                        # repo split: the owner's name from site.json (was a fixed nickname)
    for i, m in enumerate(msgs):
        t = str(m.get('content') or '').strip()
        nxt = str(msgs[i + 1].get('content') or '') if i + 1 < len(msgs) else ''
        if m['role'] == 'user' and (re.match(r'(?i)^/(archive|update)\b', t) or nxt.startswith('Archived under')): continue
        if m['role'] == 'assistant' and re.match(r'^(Archived under|Ready to archive|That is too short to archive|Checked \d+ archived chat|'
                                                 r'No archived chats|Docs lookup table rebuilt|Could not archive)', t): continue
        if t: keep.append((me if m['role'] == 'user' else 'Local-Brain') + ': ' + t)
    if not any(k.startswith(me + ': ') for k in keep): return ''
    head = 'Local-Brain chat "%s" (%s to %s, model %s, chat %s)' % (c.get('title') or 'Chat', c.get('created', '?'), c.get('updated', '?'),
                                                                  c.get('model') or '?', c.get('id'))
    return head + '\n\n' + '\n\n'.join(keep)


def auto_ended(chats, c, now):
    up = auto_ts(c.get('updated'))
    if not up: return False
    if now - up >= AUTO_IDLE: return True
    return any(auto_ts(o.get('created')) > up for o in chats if o is not c)        # a new chat was started after its last message


def auto_file(c, text, rec):
    """files one chat; returns the archive path"""
    old = rec.get('path') if rec else None
    if not old or not os.path.exists(old):
        return archive_save(text, '')[3]
    topic = os.path.basename(os.path.dirname(old))                                  # same file, same topic: the chat went on
    _, title, summary, kw = archive_classify(text, topic)
    md = '# %s\n\nTopic: %s\nSaved: %s\nSummary: %s\nKeywords: %s\nWords: %d\n\n---\n\n%s\n' % (
        title, topic, time.strftime('%Y-%m-%d %H:%M'), summary, ', '.join(kw), len(text.split()), text.replace('\r\n', '\n').strip())
    with open(old, 'w', encoding='utf-8', newline='') as f: f.write(md)
    try: afiles_backup(old)
    except Exception as e: plog('auto archive files: %r' % e)
    VEC_USED['Archive'] = time.time()
    archive_index()
    return old


def auto_pass(now=None):
    """one pass: files at most one ended chat; returns its id or None"""
    if os.path.exists(AUTO_OFF) or not os.path.isdir(CHAT_DIR): return None
    with AUTO_LOCK:
        now = now or time.time()
        state = load_json(AUTO_STATE, {}) if os.path.exists(AUTO_STATE) else {}
        chats = []
        for fn in os.listdir(CHAT_DIR):
            if fn.endswith('.json'):
                c = load_json(J(CHAT_DIR, fn), None)
                if isinstance(c, dict) and c.get('id'): chats.append(c)
        for c in sorted(chats, key=lambda x: auto_ts(x.get('updated'))):           # oldest first
            rec = state.get(c['id']) or {}
            n = len(c.get('messages') or [])
            if rec.get('n') == n or rec.get('skip') == n: continue                  # nothing new since it was filed
            if not auto_ended(chats, c, now): continue
            text = auto_text(c)
            if len(text) < ARCHIVE_MIN + 60:
                state[c['id']] = dict(rec, skip=n); save_json(AUTO_STATE, state); continue
            try: p = auto_file(c, text, rec)
            except Exception as e:
                plog('auto archive: chat %s failed (%r)' % (c['id'], e)); return None
            state[c['id']] = {'n': n, 'path': p, 'at': time.strftime('%Y-%m-%d %H:%M'), 'title': c.get('title', '')}
            save_json(AUTO_STATE, state)
            plog('auto archive: chat %s -> %s' % (c['id'], os.path.relpath(p, ARCHIVE_DIR)))
            return c['id']
    return None


def auto_loop():
    time.sleep(90)
    while True:
        try: auto_pass()
        except Exception as e: plog('auto archive: %r' % e)
        time.sleep(AUTO_EVERY)


ext_background(auto_loop)

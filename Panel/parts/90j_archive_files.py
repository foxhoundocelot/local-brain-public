# 90j_archive_files.py - /archive also backs up the files the chat names (.md .txt .yaml .json .csv) (Nov 25, code chat; the owner: "is local brain logging a
# back up of the .md files and such included in the context im archiving" -> "yes, add it"; "i want it to archive .md .txt files and any other file that ai chat uses to pass back and forth"; then "can we do a /update command that
# can pull the files it missed from context i archived already").
#   /archive <paste>        as before, and every hand-off/notes/plan file the paste names (C:\LocalAI\Panel\GUIDE.md, Handoff/x.yaml, talk-kc.txt...)
#                           that exists is copied to Library\Archive\_files\<Topic>\<chat file name>\ (folders kept, e.g. Panel\GUIDE.md).
#   /update  or  /archive update [topic]
#                           goes back over chats already archived and copies the files they name that are not backed up yet.
#                           Files copied then are today's version, not the version from the day of the chat; the list says when.
# The saved chat gets a "Files backed up" list at its end (rewritten each time). _files starts with "_", so the call list skips it,
# and it is added to LIB_SKIP_DIRS so the copies don't fill the Archive search with duplicates. Never copied: Keys\, panel-config/remote/nodes.json, names with secret/token/password/key/cookie.
# Builds on 90g/90h: wraps archive_save, Handler.archive_reply and Handler.chat, never edits them.
import shutil as _shutil, threading as _threading

AFILES_DIR = J(ARCHIVE_DIR, '_files')
AFILES_MARK = '<!-- archive-files: backed-up files, rewritten by /update -->'
AFILES_EXT = ('.md', '.txt', '.yaml', '.yml', '.json', '.jsonl', '.csv')      # what chats hand each other: hand-offs, notes, talk files, plans
AFILES_RE = re.compile(r'(?i)(?<![\w.\\/~-])((?:[a-z]:[\\/]|/[a-z]/|\\\\)?(?:[\w.~-]+[\\/])*[\w~-][\w.~-]*\.(?:md|txt|ya?ml|jsonl?|csv))(?![\w])')
AFILES_SECRET = re.compile(r'(?i)(^|[\\/])(panel-config|remote|nodes)\.json$|secret|token|passw|credential|api[-_ ]?key|private[-_ ]?key|\.env\b|cookie')
AFILES_UPDATE_RE = re.compile(r'^\s*/(?:archive\s+)?update\b[ \t]*([^\n]*)\s*$', re.I)
AFILES_SKIP = re.compile(r'(?i)(^|[\\/])(Keys|_DELETE_THIS|dl|ComfyUI|Vectors|node_modules|\.git|__pycache__|worktrees)([\\/]|$)')
AFILES_MAX_FILES, AFILES_MAX_BYTES = 60, 5 * 2**20
AFILES_LAST = _threading.local()
LIB_SKIP_DIRS.add('_files')


def afiles_names():
    """bare file name -> the shallowest file of that name in the folders chats talk about (None when two tie)"""
    found = {}
    for sub, deep in (('', False), ('Panel', True), ('Handoff', True), ('Neuron', True), ('Tools', True), ('Agents', True), ('Docs', True),
                      (J('Library', 'Projects'), False)):
        base = J(ROOT, sub) if sub else ROOT
        if not os.path.isdir(base): continue
        for d, dirs, fs in os.walk(base):
            rel = os.path.relpath(d, ROOT)
            dirs[:] = [x for x in dirs if not AFILES_SKIP.search(J(rel, x)) and not x.startswith('.')] if deep else []
            for fn in fs:
                if fn.lower().endswith(AFILES_EXT):
                    found.setdefault(fn.lower(), []).append(J(d, fn))
    out = {}
    for k, ps in found.items():
        ps.sort(key=lambda p: p.count(os.sep))
        out[k] = ps[0] if len(ps) == 1 or ps[0].count(os.sep) < ps[1].count(os.sep) else None
    return out


def afiles_find(text):
    """-> ([(name as written, real path)], [names not found]) for the files the text names"""
    names, hits, missing, seen = None, [], [], set()
    for m in AFILES_RE.finditer(text or ''):
        w = m.group(1).rstrip('.')
        p = w
        if re.match(r'(?i)^/[a-z]/', p): p = p[1].upper() + ':\\' + p[3:]
        p = p.replace('/', '\\') if os.sep == '\\' else p.replace('\\', '/')
        if re.match(r'(?i)^[a-z]:', p) or os.path.isabs(p):
            cand = p
        elif re.search(r'[\\/]', p):
            cand = J(ROOT, p.lstrip('.\\/'))
        else:
            if names is None: names = afiles_names()
            cand = names.get(p.lower())
        if not cand:
            if w.lower() not in seen: seen.add(w.lower()); missing.append(w)
            continue
        cand = os.path.normpath(cand)
        if cand.lower() in seen: continue
        seen.add(cand.lower()); seen.add(w.lower())
        if AFILES_SKIP.search(cand) or AFILES_SECRET.search(cand) or cand.lower().startswith(os.path.normpath(ARCHIVE_DIR).lower() + os.sep):
            continue                                              # never Keys\, never the archive's own files
        if os.path.isfile(cand): hits.append((w, cand))
        else: missing.append(w)
    return hits[:AFILES_MAX_FILES], missing


def afiles_target(chat_path, src):
    topic = os.path.basename(os.path.dirname(chat_path))
    stem = os.path.splitext(os.path.basename(chat_path))[0]
    root = os.path.normpath(ROOT)
    if src.lower().startswith(root.lower() + os.sep): rel = os.path.relpath(src, root)
    else: rel = J('_outside', os.path.basename(src))
    return J(AFILES_DIR, topic, stem, rel)


def afiles_backup(chat_path):
    """copies the files the saved chat names (those not copied yet); rewrites its list -> (new copies, already there, missing)"""
    with open(chat_path, encoding='utf-8', errors='replace') as f: md = f.read()
    body, _, old = md.partition('\n' + AFILES_MARK)
    hits, missing = afiles_find(body)
    rows, new, have = [], 0, 0
    for w, src in hits:
        dst = afiles_target(chat_path, src)
        if os.path.exists(dst):
            have += 1
            when = (re.search(r'(?m)^- .*?%s \(.*?copied ([^)]+)\)' % re.escape(os.path.relpath(dst, ARCHIVE_DIR)), old) or [None, ''])[1]
        else:
            try:
                if os.path.getsize(src) > AFILES_MAX_BYTES: missing.append(w + ' (too big)'); continue
                os.makedirs(os.path.dirname(dst), exist_ok=True); _shutil.copy2(src, dst); new += 1
                when = time.strftime('%Y-%m-%d %H:%M')
            except OSError as e:
                plog('archive files: could not copy %s (%r)' % (src, e)); missing.append(w + ' (could not copy)'); continue
        rows.append('- %s -> %s (%d KB, copied %s)' % (src, os.path.relpath(dst, ARCHIVE_DIR), max(1, os.path.getsize(dst) // 1024), when or '?'))
    if rows or missing:
        sec = ['', AFILES_MARK, '', '## Files backed up', '',
               'Copies of the files this chat names, in Library\\Archive. A copy is the file as it was on the day it was copied.', '']
        sec += rows or ['- (none found)']
        if missing: sec += ['', 'Named but not found: ' + ', '.join(missing[:40])]
        text = body.rstrip('\n') + '\n' + '\n'.join(sec) + '\n'
        if text != md:
            with open(chat_path, 'w', encoding='utf-8', newline='') as f: f.write(text)
    return new, have, missing


def afiles_chats(topic=''):
    if not os.path.isdir(ARCHIVE_DIR): return []
    out = []
    for t in sorted(os.listdir(ARCHIVE_DIR), key=str.lower):
        d = J(ARCHIVE_DIR, t)
        if not os.path.isdir(d) or t.startswith(('_', '.')) or (topic and t.lower() != topic.lower()): continue
        out += [J(d, fn) for fn in sorted(os.listdir(d)) if fn.endswith('.md')]
    return out


_archive_save_before_files = archive_save
def archive_save(text, hint=''):
    r = _archive_save_before_files(text, hint)
    try: AFILES_LAST.res = afiles_backup(r[3])
    except Exception as e:
        plog('archive files failed: %r' % e); AFILES_LAST.res = None
    return r


_archive_reply_before_files = Handler.archive_reply
def archive_files_reply(self, text):
    res = getattr(AFILES_LAST, 'res', None); AFILES_LAST.res = None
    if res and text.startswith('Archived under'):
        new, have, missing = res
        if new or have: text += '\n\nBacked up %d file(s) it names into `Archive\\_files`.' % (new + have)
        if missing: text += ' Named but not found: %s.' % ', '.join(missing[:8])
    return _archive_reply_before_files(self, text)


_chat_before_files = Handler.chat
def archive_files_chat(self, b):
    msgs = b.get('messages') or []
    last = next((m.get('content', '') for m in reversed(msgs) if m.get('role') == 'user'), '') or ''
    m = AFILES_UPDATE_RE.match(last)
    if not (m and is_owner()): return _chat_before_files(self, b)
    topic = m.group(1).strip()
    chats = afiles_chats(topic)
    if not chats:
        return self.archive_reply('No archived chats%s to update.' % (' under "%s"' % topic if topic else ''))
    new = have = 0; touched = []; miss = {}
    for p in chats:
        try: n, h, ms = afiles_backup(p)
        except Exception as e: plog('archive update: %s failed (%r)' % (p, e)); continue
        new += n; have += h
        if n: touched.append('%s (%d)' % (os.path.relpath(p, ARCHIVE_DIR), n))
        for x in ms: miss[x] = 1
    plog('archive update: %d chats, %d new copies' % (len(chats), new))
    msg = 'Checked %d archived chat(s)%s. Copied %d new file(s); %d were already backed up.' % (
        len(chats), ' under "%s"' % topic if topic else '', new, have)
    if touched: msg += '\n\nNew copies for:\n' + '\n'.join('- ' + t for t in touched[:30])
    if miss: msg += '\n\nNamed but not found (moved, deleted or a name only): ' + ', '.join(list(miss)[:20])
    msg += '\n\nCopies are in `Library\\Archive\\_files`, and each chat file lists its copies at the end. Files copied now are today\'s version.'
    return self.archive_reply(msg)


Handler.archive_reply = archive_files_reply
Handler.chat = archive_files_chat

# claude_export_to_library.py - claude.ai data export -> the Local-Brain library "Claude-Chats" (Nov 25, side session)
# claude.ai chats (the Chat tab, not Claude Code) live on Anthropic's side, so the cache-keeper mod can't save them.
# Instead: Settings -> Privacy -> Export data on claude.ai mails a zip with conversations.json. This turns every chat in it
# into one readable Markdown file in C:\LocalAI\Library\Claude-Chats, so ask_brain.py and the panel's chat can search them.
# Keeps what was said (your messages, Claude's answers, names of attached files); leaves out thinking and tool calls.
# Safe to run again on a newer export: each chat is matched by its id and its file replaced (also when the chat was renamed).
#   python claude_export_to_library.py <export.zip | conversations.json> [more...] [--out <folder>]
#   no arguments: the newest data-*.zip in Downloads
import glob, json, os, re, sys, zipfile

OUT = r'C:\LocalAI\Library\Claude-Chats'


def safe(name):
    return (re.sub(r'[^A-Za-z0-9 _-]', '', name).strip()[:70] or 'chat').replace(' ', '_')


def msg_text(m):
    """the visible text of one message: text blocks only (no thinking, tool_use, tool_result); older exports have 'text'"""
    parts = []
    for c in m.get('content') or []:
        if isinstance(c, dict) and c.get('type') == 'text' and str(c.get('text') or '').strip():
            parts.append(str(c['text']).strip())
    if not parts and str(m.get('text') or '').strip():
        parts.append(str(m['text']).strip())
    names = [str(a.get('file_name') or '').strip() for a in (m.get('attachments') or []) + (m.get('files') or [])
             if isinstance(a, dict)]
    names = [n for n in dict.fromkeys(names) if n]
    t = '\n\n'.join(parts)
    if names: t = '(attached: %s)\n\n%s' % (', '.join(names), t)
    return t.strip()


def conv_md(c, projects):
    uid = str(c.get('uuid') or '')
    msgs = c.get('chat_messages') or []
    first = next((msg_text(m) for m in msgs if m.get('sender') == 'human'), '')
    title = str(c.get('name') or '').strip() or first[:60] or 'chat'
    made = str(c.get('created_at') or '')[:10]
    upd = str(c.get('updated_at') or '')[:16].replace('T', ' ')
    proj = projects.get(str((c.get('project') or {}).get('uuid') if isinstance(c.get('project'), dict) else c.get('project_uuid') or ''), '')
    out = ['# %s' % title, '',
           'Claude chat (claude.ai), started %s, last message %s%s; id %s' % (made or '?', upd or '?', ', project %s' % proj if proj else '', uid), '']
    n = 0
    for m in msgs:
        t = msg_text(m)
        if not t: continue
        when = str(m.get('created_at') or '')[11:16]
        out += ['## %s (%s)' % ('Owner' if m.get('sender') == 'human' else 'Claude', when), '', t, '']
        n += 1
    return made or 'undated', title, uid, '\n'.join(out), n


def load_exports(path):
    """-> (conversations, {project uuid: name}) from a zip, a conversations.json or a folder holding one"""
    convs, projects = [], {}
    def take(name, raw):
        d = json.loads(raw)
        base = os.path.basename(name).lower()
        if base.startswith('projects') and isinstance(d, list):
            for p in d:
                if isinstance(p, dict) and p.get('uuid'): projects[str(p['uuid'])] = str(p.get('name') or '')
        elif base.startswith('conversations'):
            convs.extend(x for x in (d if isinstance(d, list) else [d]) if isinstance(x, dict))
    if os.path.isdir(path):
        for f in glob.glob(os.path.join(path, '**', '*.json'), recursive=True):
            with open(f, encoding='utf-8') as fh: take(f, fh.read())
    elif path.lower().endswith('.zip'):
        with zipfile.ZipFile(path) as z:
            for i in z.infolist():
                if i.filename.lower().endswith('.json'): take(i.filename, z.read(i).decode('utf-8', 'replace'))
    else:
        with open(path, encoding='utf-8') as fh: take(path, fh.read())
    return convs, projects


def existing():
    """chat id -> its current file (by the id in the header line)"""
    m = {}
    for f in glob.glob(os.path.join(OUT, '*.md')):
        try:
            with open(f, encoding='utf-8') as fh: head = fh.read(600)
        except OSError: continue
        k = re.search(r'; id ([0-9a-f-]{8,})', head)
        if k: m[k.group(1)] = f
    return m


def main():
    global OUT
    args = sys.argv[1:]
    if '--out' in args: i = args.index('--out'); OUT = args[i + 1]; del args[i:i + 2]
    if not args:
        zips = sorted(glob.glob(os.path.join(os.path.expanduser('~'), 'Downloads', 'data-*.zip')), key=os.path.getmtime)
        if not zips: print('No export given and no data-*.zip in Downloads. Export your data on claude.ai first.'); return 1
        args = [zips[-1]]; print('Using', zips[-1])
    os.makedirs(OUT, exist_ok=True)
    known = existing(); added = replaced = same = empty = 0
    for src in args:
        convs, projects = load_exports(src)
        for c in convs:
            made, title, uid, md, n = conv_md(c, projects)
            if n == 0: empty += 1; continue
            new = os.path.join(OUT, '%s %s %s.md' % (made, safe(title), uid[:8] or 'noid'))
            old = known.get(uid)
            if old:
                with open(old, encoding='utf-8') as fh: was = fh.read()
                if was == md: same += 1; continue
                if md.count('\n## ') < was.count('\n## '): same += 1; continue      # never swap in a shorter copy
                if os.path.normcase(old) != os.path.normcase(new): os.remove(old)   # the chat was renamed
                replaced += 1
            else:
                added += 1
            with open(new, 'w', encoding='utf-8', newline='') as f: f.write(md)
            known[uid] = new
    lj = os.path.join(OUT, 'library.json')
    if not os.path.exists(lj):
        with open(lj, 'w', encoding='utf-8') as f:
            json.dump({'links': [], 'title': 'Claude chats', 'about': 'My claude.ai chats (data export), one file each, messages only.'}, f, indent=1)
    print('%d new, %d updated, %d unchanged, %d empty skipped -> %s' % (added, replaced, same, empty, OUT))
    return 0


if __name__ == '__main__':
    sys.exit(main())

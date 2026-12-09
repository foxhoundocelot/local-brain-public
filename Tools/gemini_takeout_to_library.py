# gemini_takeout_to_library.py - Google Takeout (Gemini) -> a Local-Brain library (Nov 24, code chat)
# Turns each Gemini conversation in a Takeout zip into a readable Markdown file in C:\LocalAI\Library\Gemini-History, so the chat
# AI finds them like any other library (word search before it answers). The model's hidden "thoughts" are left out.
# Handles "Gemini in Workspace\Conversation History\*.txt" (JSON) and the "My Activity\Gemini Apps\MyActivity.json" export.
# Nov 24: also a .jsonl copied from the Gemini web page (one chat per line: {"id", "title", "messages": [{"role", "content"}]}),
# e.g. Downloads\gemini_chats_2026-11-24.jsonl. Its "You said" / "Gemini said" / "Show code" labels and doubled prompts are cleaned up.
#   python gemini_takeout_to_library.py <takeout.zip | chats.jsonl> [more...] [--out <folder>]
import ast, html, json, os, re, sys, zipfile

OUT = r'C:\LocalAI\Library\Gemini-History'


def text_of(v):
    """system_turn.text is a string holding a Python-style list of {'data': ...} pieces"""
    if isinstance(v, list): return '\n'.join(text_of(x) for x in v)
    if isinstance(v, dict): return str(v.get('data') or v.get('text') or '')
    s = str(v or '')
    if s.startswith('[{'):
        try: return text_of(ast.literal_eval(s))
        except (ValueError, SyntaxError): pass
    return s


def safe(name):
    return (re.sub(r'[^A-Za-z0-9 _-]', '', name).strip()[:70] or 'conversation').replace(' ', '_')


def workspace_conv(raw, fname):
    d = json.loads(raw)
    title = d.get('title') or ''
    turns = d.get('conversation_turns') or []
    first = next((t['user_turn'].get('prompt', '') for t in turns if 'user_turn' in t), '')
    title = title or first[:60] or fname
    when = str(d.get('creation_time') or (turns[0].get('user_turn') or {}).get('turn_last_modified', '') if turns else '')[:10]
    out = ['# %s' % title, '', 'Gemini conversation, %s (Google Takeout, Gemini in Workspace)' % (when or 'date unknown'), '']
    for t in turns:
        if 'user_turn' in t: out += ['## Me', '', str(t['user_turn'].get('prompt') or '').strip(), '']
        elif 'system_turn' in t: out += ['## Gemini', '', text_of(t['system_turn'].get('text')).strip(), '']
    return when, title, '\n'.join(out)


def _clean(role, text):
    t = str(text or '').replace('\r\n', '\n').strip()
    if role == 'user':
        pre = ''
        m = re.search(r'(?m)^You said\s*', t)
        if m: pre, t = t[:m.start()].strip(), t[m.end():]   # an attached file's name comes before "You said"
        h = t.split('\n\n', 1)                              # the page shows the prompt twice ("X\n\nX")
        if len(h) == 2 and h[0].strip() and h[1].strip().startswith(h[0].strip()[:80].rstrip('…�').rstrip()): t = h[1].strip()
        if pre: t = '(attached: %s)\n\n%s' % (re.sub(r'\s*\n\s*', ' / ', pre), t.strip())
    else:
        t = re.sub(r'^(Show code\s*)?(Show thinking\s*)?Gemini said\s*', '', t)
    return t.strip()


def jsonl_convs(path):
    """chats copied from the Gemini web page: one JSON object per line"""
    out = []
    with open(path, encoding='utf-8') as f:
        for n, line in enumerate(f, 1):
            if not line.strip(): continue
            try: d = json.loads(line)
            except ValueError as e: print('skipped line %d: %s' % (n, e)); continue
            msgs = d.get('messages') or []
            if isinstance(msgs, str): msgs = ast.literal_eval(msgs)
            first = next((_clean('user', m.get('content')) for m in msgs if m.get('role') == 'user'), '')
            title = str(d.get('title') or '').strip()
            if not title or re.fullmatch(r'chat_\d+', title): title = first[:60] or 'conversation'
            md = ['# %s' % title, '', 'Gemini conversation (copied from the Gemini web page, %s; id %s)' % (os.path.basename(path), str(d.get('id') or '?')[:40]), '']
            for m in msgs:
                t = _clean(m.get('role'), m.get('content'))
                if t: md += ['## Me' if m.get('role') == 'user' else '## Gemini', '', t, '']
            key = (re.match(r'[0-9a-f]{8,}', str(d.get('id') or '')) or [''])[0]
            out.append(('undated', title, '\n'.join(md), key))
    return out


def _by_id():
    """chat id -> its file, for chats imported from a .jsonl before (a re-export replaces them instead of adding a copy)"""
    m = {}
    for f in os.listdir(OUT):
        if not f.endswith('.md'): continue
        try:
            with open(os.path.join(OUT, f), encoding='utf-8') as fh: head = fh.read(400)
        except OSError: continue
        k = re.search(r'; id ([0-9a-f]{8,})', head)
        if k: m[k.group(1)] = os.path.join(OUT, f)
    return m


def write_docs(docs):
    n = 0; known = None
    for doc in docs:
        when, title, md = doc[:3]; key = doc[3] if len(doc) > 3 else ''
        if key:
            if known is None: known = _by_id()
            old = known.get(key)
            if old:
                with open(old, encoding='utf-8') as fh: was = fh.read()
                if md.count('## Gemini') >= was.count('## Gemini'):          # never swap in a copy with fewer answers
                    with open(old, 'w', encoding='utf-8') as f: f.write(md)
                    n += 1
                continue
        p = os.path.join(OUT, '%s %s.md' % (when or 'undated', safe(title)))
        k = 2
        while os.path.exists(p) and open(p, encoding='utf-8').read() != md: p = os.path.join(OUT, '%s %s (%d).md' % (when or 'undated', safe(title), k)); k += 1
        with open(p, 'w', encoding='utf-8') as f: f.write(md)
        n += 1
    return n


def activity(raw):
    """My Activity JSON: [{title, time, subtitles, safeHtmlItem: [{html}]}...] - one entry per prompt and answer"""
    items = json.loads(raw); out = []
    for it in items:
        if 'gemini' not in str(it.get('header', '') + it.get('title', '')).lower() and not it.get('safeHtmlItem'): continue
        q = re.sub(r'^Prompted\s+', '', str(it.get('title') or '')).strip()
        a = ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', x.get('html', ''))) for x in it.get('safeHtmlItem') or [])
        when = str(it.get('time') or '')[:10]
        out.append((when, q[:60], '# %s\n\nGemini, %s (Google Takeout, My Activity)\n\n## Me\n\n%s\n\n## Gemini\n\n%s\n' % (q[:80], when, q, re.sub(r'\s+', ' ', a).strip())))
    return out


def main():
    global OUT
    args = sys.argv[1:]
    if '--out' in args: i = args.index('--out'); OUT = args[i + 1]; del args[i:i + 2]
    os.makedirs(OUT, exist_ok=True); n = 0
    for zp in args:
        if zp.lower().endswith('.jsonl'):
            n += write_docs(jsonl_convs(zp)); continue
        z = zipfile.ZipFile(zp)
        for i in z.infolist():
            fn = i.filename
            try:
                if '/Conversation History/' in fn and fn.endswith('.txt'):
                    when, title, md = workspace_conv(z.read(i).decode('utf-8', 'replace'), os.path.basename(fn))
                    docs = [(when, title, md)]
                elif re.search(r'Gemini Apps/.*\.json$', fn): docs = activity(z.read(i).decode('utf-8', 'replace'))
                else: continue
            except (ValueError, KeyError) as e:
                print('skipped %s: %s' % (fn, e)); continue
            n += write_docs(docs)
    lj = os.path.join(OUT, 'library.json')
    if not os.path.exists(lj):
        with open(lj, 'w', encoding='utf-8') as f: json.dump({'links': [], 'title': 'Gemini history', 'about': 'My old Gemini conversations (Google Takeout), one file each.'}, f, indent=1)
    print('%d conversation file(s) in %s' % (n, OUT))


if __name__ == '__main__':
    main()

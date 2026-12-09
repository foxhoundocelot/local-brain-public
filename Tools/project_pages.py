# project_pages.py - one page per project, built from all its chats (Nov 25, code chat; Panel/PLAN-project-pages.md step 3)
# Reads Library\Projects\projects.json (made by project_scan.py, checked by Owner) and about.json (one line per project saying what it
# is). For each chat of a project the local chat AI (M40, free) pulls out ONLY the facts the chat ties to that project. Notes are cached
# per chat (Library\Projects\_notes). The page is then put together without the AI rewriting it (v1 let the AI rewrite the whole page
# each round: it ran out of room and cut sections off): bullets go under their heading, repeats are dropped, and every line keeps the
# chat it came from in [brackets]. The AI only writes the short summary at the top. "## My notes" is Owner's and is kept as it was.
#   python C:\LocalAI\Tools\project_pages.py Robot            one project
#   python C:\LocalAI\Tools\project_pages.py --all [--min 2]   every project with at least 2 chats, biggest first
#   python C:\LocalAI\Tools\project_pages.py Robot --fresh    forget the cached notes for it and read the chats again
import argparse, hashlib, json, os, re, sys, time, urllib.request

LIB = r'C:\LocalAI\Library'
OUT = os.path.join(LIB, 'Projects')
NOTES = os.path.join(OUT, '_notes')
LLM = 'http://127.0.0.1:8080/v1/chat/completions'
SECTIONS = ['What it is', 'Parts and hardware', 'Decisions', 'Where I left off', 'Open questions']
PROMPT_V = 'v2'          # cached notes from another prompt version are read again


def ask(msgs, max_tokens):
    body = json.dumps({'messages': msgs, 'max_tokens': max_tokens, 'temperature': 0.1}).encode('utf-8')
    req = urllib.request.Request(LLM, body, {'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=max(300, max_tokens // 3)) as r: d = json.loads(r.read().decode('utf-8'))
    return re.sub(r'(?s)<think>.*?</think>', '', d['choices'][0]['message']['content'] or '').strip()


def safe(n): return re.sub(r'[^A-Za-z0-9 ()&_-]', '', n).strip() or 'project'


def chat_text(path, cap=9000):
    with open(path, encoding='utf-8', errors='replace') as f: t = f.read()
    m = re.match(r'# (.+)', t); title = m.group(1).strip() if m else os.path.basename(path)[:-3]
    t = re.sub(r'(?m)^(Gemini conversation|Claude Code session).*$', '', t)
    if len(t) > cap: t = t[:cap * 2 // 3] + '\n\n[... middle left out ...]\n\n' + t[-cap // 3:]
    return title, t


def extract(project, also, about, title, text):
    names = ', '.join([project] + list(also))
    msgs = [{'role': 'system', 'content':
             'You take notes about ONE project from an old chat of Owner\'s.\nThe project: %s.%s\n'
             'Rules:\n- Only facts this chat clearly ties to that project. A chat is often mostly about something else (another device, '
             'a workstation, a game, a general question): do NOT describe that other thing as %s, leave it out.\n'
             '- Short factual bullets ("- ...") under these headings, only headings that have something: %s.\n'
             '- Names, numbers, part numbers, sizes, prices and decisions matter most. "Where I left off" = what was being done or '
             'planned at the end of the chat.\n- If the chat has nothing about this project, reply exactly: NOTHING'
             % (names, (' What it is: ' + about) if about else '', project, ', '.join('## ' + s for s in SECTIONS))},
            {'role': 'user', 'content': 'Chat "%s":\n\n%s' % (title, text)}]
    a = ask(msgs, 500)
    return '' if a.strip().upper().startswith('NOTHING') else a


def bullets(notes):
    """-> {section: [bullet text]} from the AI's notes"""
    out, cur = {}, None
    for l in notes.splitlines():
        h = re.match(r'\s*#+\s*(.+?)\s*:?\s*$', l)
        if h:
            name = h.group(1).strip('* ').lower()
            cur = next((s for s in SECTIONS if s.lower() in name or name in s.lower()), None); continue
        b = re.match(r'\s*[-*]\s+(.+)', l)
        if b and cur: out.setdefault(cur, []).append(b.group(1).replace('**', '').strip())
    return out


def norm(s): return re.sub(r'[^a-z0-9]+', ' ', s.lower()).strip()[:90]


STOPW = set('a an and the of to in on for with is are was its it his her this that by as at from or be uses using use'.split())
def words(s): return {w for w in norm(s + ' ').split() if w not in STOPW and len(w) > 1}
def same(a, b):
    """near-duplicate: most of the shorter line's words are in the other one"""
    if not a or not b: return False
    return len(a & b) / min(len(a), len(b)) >= 0.7


def summary(project, what, left):
    msgs = [{'role': 'system', 'content': 'Write a short summary (3-6 sentences, plain words) of the project "%s" from these notes. Only what '
                                          'the notes say. No headings, no bullets.' % project},
            {'role': 'user', 'content': 'What it is:\n%s\n\nWhere it was left:\n%s' % ('\n'.join(what)[:5000], '\n'.join(left)[:2500])}]
    try: return ask(msgs, 350)
    except Exception as e: return '(summary failed: %s)' % e


def build(project, info, about, fresh=False):
    os.makedirs(NOTES, exist_ok=True)
    nfile = os.path.join(NOTES, safe(project) + '.json')
    cache = {} if fresh or not os.path.exists(nfile) else json.load(open(nfile, encoding='utf-8'))
    chats = info.get('chats', []); also = info.get('also', [])
    t0 = time.time(); got = []
    for i, f in enumerate(chats, 1):
        p = os.path.join(LIB, f)
        if not os.path.exists(p): continue
        title, text = chat_text(p)
        key = PROMPT_V + hashlib.sha1((text + about).encode('utf-8', 'replace')).hexdigest()[:12]
        if cache.get(f, {}).get('key') != key:
            try: n = extract(project, also, about, title, text)
            except Exception as e: print('  %s: AI error %s' % (f, e), flush=True); continue
            cache[f] = {'key': key, 'title': title, 'notes': n}
            json.dump(cache, open(nfile, 'w', encoding='utf-8'), indent=0)
        n = cache[f]['notes']
        print('  %d/%d %-60s %s' % (i, len(chats), title[:60], ('%d lines' % n.count('\n- ')) if n else 'nothing about %s' % project), flush=True)
        if n: got.append((f, title, bullets(n)))
    sec = {s: [] for s in SECTIONS}; seen = {s: [] for s in SECTIONS}; aw = words(about)
    for f, title, bs in got:
        short = re.sub(r'\s+', ' ', title)[:50]
        for s, items in bs.items():
            for b in items:
                w = words(b)
                if not w or (s == 'What it is' and len(w) > 3 and len(w & aw) / len(w) >= 0.6): continue   # the about.json line said back
                j = next((j for j, x in enumerate(seen[s]) if same(w, x)), None)
                if j is not None:                                 # same fact from another chat: one line, all sources
                    if short not in sec[s][j][1]: sec[s][j][1].append(short)
                    if len(b) > len(sec[s][j][0]): sec[s][j][0] = b; seen[s][j] = w
                    continue
                seen[s].append(w); sec[s].append([b, [short]])
    pfile = os.path.join(OUT, safe(project) + '.md')
    mine = ''
    if os.path.exists(pfile):
        m = re.search(r'(?ms)^## My notes\s*\n(.*?)(?=^## |\Z)', open(pfile, encoding='utf-8').read())
        mine = m.group(1).strip() if m else ''
        if mine.startswith('(yours'): mine = ''
    summ = summary(project, [b for b, _ in sec['What it is']], [b for b, _ in sec['Where I left off']]) if got else ''
    parts = ['# %s' % project, '']
    if also: parts += ['Also called: %s' % ', '.join(also), '']
    parts += ['Built %s by project_pages.py from %d of %d chats (local AI). Each line ends with the chat(s) it came from; the '
              'files are under Sources.' % (time.strftime('%Y-%m-%d %H:%M'), len(got), len(chats)), '', '## Summary', '', summ, '']
    for s in SECTIONS:
        if sec[s]: parts += ['## %s' % s, ''] + ['- %s [%s]' % (b, '; '.join(src)) for b, src in sec[s]] + ['']
    parts += ['## My notes', '', mine or '(yours - the builder never changes this section)', '', '## Sources', '']
    parts += ['- %s (`%s`)' % (t, f) for f, t, _ in got]
    with open(pfile, 'w', encoding='utf-8', newline='') as fh: fh.write('\n'.join(parts) + '\n')
    print('%s: %d of %d chats had notes, %d lines, page %s (%.0f s)' % (project, len(got), len(chats), sum(len(v) for v in sec.values()), pfile, time.time() - t0), flush=True)
    return pfile


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('project', nargs='?'); ap.add_argument('--all', action='store_true'); ap.add_argument('--min', type=int, default=2)
    ap.add_argument('--fresh', action='store_true')
    a = ap.parse_args()
    pj = json.load(open(os.path.join(OUT, 'projects.json'), encoding='utf-8'))['projects']
    ab = os.path.join(OUT, 'about.json'); about = json.load(open(ab, encoding='utf-8')) if os.path.exists(ab) else {}
    if a.all: todo = [k for k, v in pj.items() if len(v['chats']) >= a.min]
    elif a.project:
        k = next((k for k in pj if k.lower() == a.project.lower()), None)
        if not k: sys.exit('No project "%s" in projects.json' % a.project)
        todo = [k]
    else: sys.exit('project_pages.py <Project> | --all')
    lj = os.path.join(OUT, 'library.json')
    if not os.path.exists(lj):
        json.dump({'links': [], 'title': 'Projects', 'about': 'One page per project, built from all of Owner\'s chats. Read these first.'}, open(lj, 'w', encoding='utf-8'), indent=1)
    for k in todo:
        print('== %s (%d chats)' % (k, len(pj[k]['chats'])), flush=True)
        build(k, pj[k], str(about.get(k) or ''), a.fresh)


if __name__ == '__main__':
    main()

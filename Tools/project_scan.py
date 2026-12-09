# project_scan.py - which project is each old chat about? (Nov 25, code chat; Panel/PLAN-project-pages.md step 2)
# The local chat AI (M40, free) reads each chat's title + opening and names the project(s) it belongs to. Results are cached per file,
# so a stopped scan picks up where it left off. Then the names are grouped and written to Library\Projects\projects.json plus a short
# list (projects-list.txt) for Owner to check. Library\Projectsliases.json (if there) merges names by hand. No project page is written here.
#   python C:\LocalAI\Tools\project_scan.py [--limit 10] [--lib Gemini-History --lib Claude-History] [--group-only]
import argparse, json, os, re, sys, time, urllib.request
from collections import Counter, defaultdict

LIB = r'C:\LocalAI\Library'
OUT = os.path.join(LIB, 'Projects')
CACHE = os.path.join(OUT, 'scan-cache.json')
LLM = 'http://127.0.0.1:8080/v1/chat/completions'

SYS = ("You index Owner's old AI chats. Given one chat's title and opening, reply with ONLY a JSON object: "
       '{"topic": "<4-8 words: what this chat is about>", "project": "<the bigger ongoing thing it is part of, or empty>"}\n'
       "project = a named robot, game, card game, PC/server build, AI cluster, business or shop project that THIS chat itself "
       "names or plainly describes (the name the chat itself uses for it, not a generic word like 'the robot' or 'the game' unless that is all it says). If the chat does not say "
       "what bigger thing it is for, project is empty - do not guess. One-off questions, repairs of random devices, recipes, homework, parties, music, general how-to -> project \"\".")


def post(body, timeout=180):
    timeout = max(timeout, body.get('max_tokens', 0) // 5)        # long answers (the grouping) need more time: ~14 tokens a second
    req = urllib.request.Request(LLM, json.dumps(body).encode('utf-8'), {'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r: return json.loads(r.read().decode('utf-8'))


def ask(msgs, max_tokens=120):
    r = post({'messages': msgs, 'max_tokens': max_tokens, 'temperature': 0.1})
    t = r['choices'][0]['message']['content'] or ''
    return re.sub(r'(?s)<think>.*?</think>', '', t).strip()


def opening(path, n=1800):
    with open(path, encoding='utf-8', errors='replace') as f: t = f.read()
    m = re.match(r'# (.+)', t)
    title = m.group(1) if m else os.path.basename(path)
    body = re.sub(r'(?m)^Gemini conversation.*$', '', t.split('\n', 1)[1] if '\n' in t else '')
    body = re.sub(r'\n{3,}', '\n\n', body).strip()
    pics = t.count('## Gemini') == 0 and 'Gemini conversation' in t
    return title.strip(), body[:n], pics


def tag(title, body, known):
    k = ', '.join(known[:60]) or '(none yet)'
    msgs = [{'role': 'system', 'content': SYS},
            {'role': 'user', 'content': 'Title: %s\n\n%s\n\nJSON object only:' % (title, body)}]
    a = ask(msgs)
    m = re.search(r'\{.*?\}', a, re.S)
    try: d = json.loads(m.group(0)) if m else {}
    except ValueError: d = {}
    p = str(d.get('project') or '').strip()[:40]
    return str(d.get('topic') or '').strip()[:80], ([p] if p and p.lower() not in ('none', 'n/a', 'null') else [])


def group(cache):
    """merge spellings of one project ("Robot", "Robot Robot", "Robot Brain") with one AI call over the name list"""
    cnt = Counter(n for v in cache.values() for n in v.get('projects', []))
    names = [n for n, _ in cnt.most_common()]
    if not names: return {}, cnt
    listing = '\n'.join('%s (%d)' % (n, cnt[n]) for n in names)
    msgs = [{'role': 'system', 'content': 'You merge duplicate project names. Reply with ONLY a JSON object mapping every input name to its '
                                          'main name (the clearest, most used spelling). Names for the same project map to the same main name. '
                                          '(e.g. "Robot", "Robot Robot", "the robot" if it is clearly the same robot). Different projects keep different names. Do not invent new names.'},
            {'role': 'user', 'content': listing + '\n\nJSON object only:'}]
    try:
        a = ask(msgs, max_tokens=min(4000, 30 * len(names) + 200))
        mp = json.loads(re.search(r'\{.*\}', a, re.S).group(0))
    except Exception as e:
        print('(grouping by the AI failed: %s - names kept as they are)' % e); mp = {}
    return {n: str(mp.get(n) or n).strip() for n in names}, cnt


def load_aliases():
    p = os.path.join(OUT, 'aliases.json')
    if not os.path.exists(p): return None
    a = json.load(open(p, encoding='utf-8')); a.pop('_about', None)
    return a


def write_out(cache):
    al = load_aliases()
    if al is not None:                                     # names merged by hand (aliases.json) - the AI grouping times out on ~180 names
        files = al.pop('_files', {}) or {}
        cache = {f: dict(v, projects=files[f] if f in files else [al.get(n, n) for n in v.get('projects', []) if al.get(n, n)]) for f, v in cache.items()}
        mp = {}
    else: mp, cnt = group(cache)
    proj = defaultdict(lambda: {'also': set(), 'chats': []})
    for f, v in sorted(cache.items()):
        for n in v.get('projects', []):
            main = mp.get(n, n); proj[main]['chats'].append(f)
            if n != main: proj[main]['also'].add(n)
    data = {k: {'also': sorted(v['also']), 'chats': sorted(set(v['chats']))} for k, v in proj.items()}
    order = sorted(data, key=lambda k: -len(data[k]['chats']))
    pics = sorted(f for f, v in cache.items() if v.get('pictures_only'))
    none = sorted(f for f, v in cache.items() if not v.get('projects'))
    with open(os.path.join(OUT, 'projects.json'), 'w', encoding='utf-8') as f:
        json.dump({'checked_by_owner': False, 'projects': {k: data[k] for k in order}, 'no_project': none, 'pictures_only': pics}, f, indent=1)
    lines = ['Projects found in %d chats (%s). Check: merge names that are one project, drop ones you do not care about, add missing ones.' %
             (len(cache), time.strftime('%Y-%m-%d %H:%M')), '']
    for k in order:
        d = data[k]
        ex = [re.sub(r'^(undated|\d{4}-\d\d-\d\d)\s+', '', os.path.basename(c))[:-3] for c in d['chats'][:3]]
        lines.append('%-28s %3d chats   %s%s' % (k, len(d['chats']), ' | '.join(ex), ('   (also: %s)' % ', '.join(d['also'])) if d['also'] else ''))
    lines += ['', 'No project (one-off questions): %d chats.  Picture-only chats (no text answers): %d.' % (len(none), len(pics))]
    with open(os.path.join(OUT, 'projects-list.txt'), 'w', encoding='utf-8') as f: f.write('\n'.join(lines) + '\n')
    print('\n'.join(lines))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--lib', action='append'); ap.add_argument('--limit', type=int, default=0); ap.add_argument('--group-only', action='store_true')
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    cache = json.load(open(CACHE, encoding='utf-8')) if os.path.exists(CACHE) else {}
    if not a.group_only:
        files = []
        for lib in a.lib or ['Gemini-History', 'Claude-History']:
            d = os.path.join(LIB, lib)
            files += [os.path.join(lib, f) for f in sorted(os.listdir(d)) if f.endswith('.md')]
        todo = [f for f in files if f not in cache]
        print('%d chats, %d already done, %d to read' % (len(files), len(files) - len(todo), len(todo)), flush=True)
        if a.limit: todo = todo[:a.limit]
        t0 = time.time()
        for i, f in enumerate(todo, 1):
            title, body, pics = opening(os.path.join(LIB, f))
            known = [n for n, _ in Counter(n for v in cache.values() for n in v.get('projects', [])).most_common()]
            try: topic, names = tag(title, body, known)
            except Exception as e: print('  %s: AI error %s - skipped for now' % (f, e), flush=True); time.sleep(5); continue
            cache[f] = {'title': title, 'topic': topic, 'projects': names, 'pictures_only': pics}
            print('%4d/%d  %-50s | %-40s -> %s' % (i, len(todo), title[:50], topic[:40], ', '.join(names) or '-'), flush=True)
            if i % 10 == 0 or i == len(todo):
                with open(CACHE, 'w', encoding='utf-8') as fh: json.dump(cache, fh, indent=0)
        print('read %d chats in %.0f s' % (len(todo), time.time() - t0), flush=True)
    write_out(cache)


if __name__ == '__main__':
    main()

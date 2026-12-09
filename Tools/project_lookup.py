# project_lookup.py - "ask the project page first" (Nov 25, code chat; Panel/PLAN-project-pages.md step 4).
# When a question names a project (its page name, or a name from Library\Projects\aliases.json), the best part of that project's page
# (Library\Projects\<Project>.md, built by project_pages.py) goes to the AI before any chat passages. Pages can be 60k characters, so
# only a slice goes in: the summary, the owner's own notes, then the lines that share the most words with the question
# ("Where I left off" and "Decisions" lines win ties), in page order, up to the budget.
# Used by Tools\ask_brain.py and the Local-Brain chat (Panel\parts\90i_project_pages.py).
#   python C:\LocalAI\Tools\project_lookup.py "what battery did we pick for robot?"     (prints what would go in)
import json, os, re, sys

PROJ = r'C:\LocalAI\Library\Projects'
STOP = set('the a an and or of to for in on at is are was were be it this that what which who how why when where did do does we i my '
           'me you with from about our pick picked use used have has had can could should would will any some all one not no so as by '
           'project page tell show'.split())


def _load(p, d):
    try:
        with open(p, encoding='utf-8') as f: return json.load(f)
    except (OSError, ValueError): return d


def page_file(project):
    return os.path.join(PROJ, re.sub(r'[^A-Za-z0-9 ()&_-]', '', project).strip() + '.md')


def names(proj_dir=None):
    """{lower-case name: project} for every project that has a page: its own name plus its aliases"""
    d = proj_dir or PROJ
    pages = {f[:-3] for f in os.listdir(d) if f.endswith('.md')} if os.path.isdir(d) else set()
    out = {p.lower(): p for p in pages}
    for alias, main in _load(os.path.join(d, 'aliases.json'), {}).items():
        if alias.startswith('_') or not isinstance(main, str) or main not in pages: continue
        if len(alias) >= 4 or alias.isupper(): out.setdefault(alias.lower(), main)   # "KC" is a real short name; "bb" style noise is not
    return out


def match(q, proj_dir=None, most=2):
    """projects the question names, longest name first, at most `most`"""
    low, found = (q or '').lower(), []
    for n, p in sorted(names(proj_dir).items(), key=lambda x: -len(x[0])):
        if p in found: continue
        if re.search(r'(?<![a-z0-9])%s(?![a-z0-9])' % re.escape(n), low): found.append(p)
        if len(found) >= most: break
    return found


def _words(s): return {w for w in re.findall(r'[a-z0-9]+', s.lower()) if w not in STOP and len(w) > 1}


def excerpt(project, q, budget=6000, proj_dir=None):
    """the slice of that project's page that fits the budget (characters), or ''"""
    p = os.path.join(proj_dir, os.path.basename(page_file(project))) if proj_dir else page_file(project)
    try:
        with open(p, encoding='utf-8', errors='replace') as f: t = f.read()
    except OSError: return ''
    secs, cur = {}, None
    order = []
    for l in t.splitlines():
        h = re.match(r'## (.+)', l)
        if h: cur = h.group(1).strip(); order.append(cur); secs[cur] = []; continue
        if cur and l.strip(): secs[cur].append(l)
    head = '# %s (project page, Library\\Projects\\%s)' % (project, os.path.basename(p))
    summ = '\n'.join(secs.get('Summary', []))
    mine = '\n'.join(x for x in secs.get('My notes', []) if not x.startswith('(yours'))
    fixed = head + '\n\nSummary: ' + summ + (('\n\nThe owner\'s own notes (trust these most):\n' + mine) if mine else '')
    room = budget - len(fixed)
    qw = _words(q) - _words(project)
    cand = []
    for si, s in enumerate(order):
        if s in ('Summary', 'My notes', 'Sources'): continue
        for li, l in enumerate(secs[s]):
            body = re.sub(r'\s*\[[^\]]*\]\s*$', '', l)                       # the [chat titles] at the end do not count as words
            score = len(qw & _words(body)) * 10 + (2 if s in ('Where I left off', 'Decisions') else 0) + (1 if s == 'What it is' else 0)
            cand.append((score, si, li, s, l))
    keep = []
    for score, si, li, s, l in sorted(cand, key=lambda c: (-c[0], c[1], c[2])):
        if len(l) + 1 > room: continue
        keep.append((si, li, s, l)); room -= len(l) + 1
        if room < 80: break
    out, last = [fixed], None
    for si, li, s, l in sorted(keep):
        if s != last: out.append('\n## ' + s); last = s
        out.append(l)
    return '\n'.join(out)


def context(q, budget=6000, proj_dir=None):
    """(text, [projects]) for a question: the page slices of the projects it names, sharing the budget"""
    ps = match(q, proj_dir)
    if not ps: return '', []
    each = budget // len(ps)
    return '\n\n'.join(x for x in (excerpt(p, q, each, proj_dir) for p in ps) if x), ps


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'): sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    t, ps = context(' '.join(sys.argv[1:]))
    print(('Projects: %s (%d characters)\n\n%s' % (', '.join(ps), len(t), t)) if ps else 'No project named in that question.')

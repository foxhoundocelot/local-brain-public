# docs_index.py - a lookup table of every hand-off, plan, brief, notes and talk file, by project (Nov 25, side session)
# the owner: "a look up table that Claude can ask the local AI 'where were we on KC Battle Buddies' and it can point it at the
# files that cost the least tokens". Writes Library\Archive\DOCS-INDEX.md: one line per file, grouped by project, newest
# first, each with its size in tokens (about), so a session opens the smallest file that answers the question.
# The files stay where they are (other chats point at those paths); this only lists them.
# Project names come from Library\Projects\aliases.json (the same hand-merged names project_scan.py uses); a file no name
# matches goes under "Other". Library\Archive\docs-projects.json can pin a file (or a name pattern) to a project by hand:
#   {"HANDOFF-kc-game-*": "Battle Buddies", "Panel/*": "Local-Brain"}
#   python C:\LocalAI\Tools\docs_index.py                    rebuild DOCS-INDEX.md
#   python C:\LocalAI\Tools\docs_index.py --where "kc battle buddies"   the rows for one project, cheapest useful first
import fnmatch, glob, json, os, re, sys, time

ROOT = r'C:\LocalAI'
ARCHIVE = os.path.join(ROOT, 'Library', 'Archive')
OUT = os.path.join(ARCHIVE, 'DOCS-INDEX.md')
ALIASES = os.path.join(ROOT, 'Library', 'Projects', 'aliases.json')
PINS = os.path.join(ARCHIVE, 'docs-projects.json')
EXT = ('.md', '.txt', '.yaml', '.yml')
# (folder, recursive): where the hand-offs, plans and notes live. Library, Keys, Old and project code are left out.
WHERE = [('', False), ('Handoff', True), ('Panel', False), ('Docs', True), ('Neuron', False)]
SKIP = re.compile(r'(?i)(^|[\\/])(Keys|Old|_DELETE_THIS|node_modules|__pycache__|\.git|\.claude)([\\/]|$)|-Log\.txt$|Log\.txt$')
# Local-Brain's own folders: a file there with no other project name is about Local-Brain
HOME = {'Panel': 'Local-Brain', 'Neuron': 'Local-Brain'}
WEAK = {'Local-Brain': 0.33}
PATHS = re.compile(r"""(?i)[a-z]:\\[^\s`'"|)]*|\\\\[^\s`'"|)]+""")
KINDS = [('handoff', r'(?i)hand-?off|^SESSION-HANDOFF|OVERNIGHT-REPORT'), ('notes', r'(?i)^notes[-_ ]'), ('talk', r'(?i)^talk[-_ ]'),
         ('plan', r'(?i)^PLAN|[-_]PLAN|^Cleanup-Plan|TODO'), ('brief', r'(?i)BRIEF|WORKORDER|SPEC'), ('audit', r'(?i)AUDIT'),
         ('guide', r'(?i)GUIDE|README|READ-ME|PROTOCOL|^CLAUDE|^AGENTS|^GEMINI|HARDWARE'), ('log', r'(?i)DEVLOG|done')]
# "where were we": the newest hand-off answers it best, then notes / talk files, then plans; guides and logs last
ORDER = {'handoff': 0, 'notes': 1, 'talk': 1, 'plan': 2, 'brief': 3, 'audit': 3, 'other': 4, 'guide': 5, 'log': 6}


def files():
    seen = set()
    for sub, deep in WHERE:
        base = os.path.join(ROOT, sub)
        pat = os.path.join(base, '**', '*') if deep else os.path.join(base, '*')
        for p in glob.glob(pat, recursive=deep):
            rel = os.path.relpath(p, ROOT)
            if not p.lower().endswith(EXT) or not os.path.isfile(p) or SKIP.search(rel) or rel.lower() in seen: continue
            seen.add(rel.lower()); yield p, rel


def kind_of(name):
    return next((k for k, rx in KINDS if re.search(rx, name)), 'other')


def head_of(p, n=2500):
    try:
        with open(p, encoding='utf-8', errors='replace') as f: return f.read(n)
    except OSError: return ''


def title_summary(p, text):
    name = os.path.splitext(os.path.basename(p))[0]
    if p.lower().endswith(('.yaml', '.yml')):          # a /session-handoff file: its own fields say it best
        g = lambda k: (re.search(r'(?m)^%s:\s*>?\s*(.*)$' % k, text) or [None, ''])[1].strip()
        goal = g('goal') or (re.search(r'(?ms)^goal:\s*>\s*\n\s+(.+?)$', text) or [None, ''])[1].strip()
        nxt = (re.search(r'(?ms)^next_steps:\s*\n\s*-\s*(.+?)$', text) or [None, ''])[1].strip()
        return g('topic') or name, ' '.join(x for x in ['%s.' % goal if goal else '', 'Status: %s.' % g('status') if g('status') else '',
                                                        'Next: %s' % nxt if nxt else ''] if x)
    t = (re.search(r'(?m)^#\s+(.+)$', text) or [None, ''])[1].strip() or name
    body = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith(('#', '---', '```', '|', '<', 'rem ', '@')) or s == t: continue
        body.append(s.lstrip('-*> ').strip())
        if sum(len(b) for b in body) > 220: break
    return t, ' '.join(body)


def load_names():
    """[(alias lowercased, main name)], longest alias first so 'KC Battle Buddies' wins over 'KC'"""
    try:
        with open(ALIASES, encoding='utf-8') as f: a = json.load(f)
    except (OSError, ValueError): a = {}
    pairs = {}
    for k, v in a.items():
        if k.startswith('_') or not isinstance(v, str) or not v.strip(): continue
        pairs[k.lower()] = v; pairs[v.lower()] = v
    for k, v in HOME.items(): pairs.setdefault(v.lower(), v)
    return sorted(pairs.items(), key=lambda kv: -len(kv[0]))


FIRST_PINS = {
    '_about': 'File name pattern -> project, for files the automatic guess gets wrong (Nov 25). Edit freely; '
              'then run python C:\\LocalAI\\Tools\\docs_index.py (or /archive scan in the Local-Brain chat).',
    'Cleanup-Plan-*': 'Local-Brain', 'panel done.txt': 'Local-Brain', 'GEMINI.md': 'Local-Brain', 'talk-code.txt': 'Local-Brain',
    'AUDIT-pipeline-*': 'Local-Brain', 'SPEC-pipeline-*': 'Local-Brain', 'PAINTING-PROBLEM-*': 'Local-Brain',
    'notes-paint-compare.txt': 'Local-Brain', '*pipeline-audit*': 'Local-Brain',
    'talk-creator.txt': 'Battle Buddies', 'talk-game.txt': 'Battle Buddies', 'HANDOFF-humans-faces.md': 'Battle Buddies',
    'Handoff/gemini/*': 'Battle Buddies',
}


def load_pins():
    if not os.path.exists(PINS):                       # first run: write the starting pins so the owner can edit them
        try:
            os.makedirs(ARCHIVE, exist_ok=True)
            with open(PINS, 'w', encoding='utf-8', newline='') as f: json.dump(FIRST_PINS, f, indent=1)
        except OSError: return {k: v for k, v in FIRST_PINS.items() if not k.startswith('_')}
    try:
        with open(PINS, encoding='utf-8') as f: return {k: v for k, v in json.load(f).items() if not k.startswith('_')}
    except (OSError, ValueError): return {}


def norm(s):
    return ' ' + re.sub(r'[^a-z0-9]+', ' ', s.lower()) + ' '


def project_of(rel, text, names, pins):
    r = rel.replace('\\', '/')
    for pat, proj in pins.items():
        if fnmatch.fnmatch(r.lower(), pat.lower()) or fnmatch.fnmatch(os.path.basename(r).lower(), pat.lower()): return proj
    hay_name = norm(r)
    for alias, proj in names:                          # the file name says it best
        if len(alias) >= 3 and norm(alias) in hay_name: return proj
    if r.split('/')[0] in HOME: return HOME[r.split('/')[0]]   # Panel\, Neuron\: Local-Brain's own docs, whatever they mention
    # else the name the opening mentions most. Paths (C:\LocalAI\..., \PC\share) are left out: they name the folder,
    # not the project. Local-Brain counts a third: project files mention the cluster as background.
    hay = norm(PATHS.sub(' ', text[:2500]))
    hits = {}
    for alias, proj in names:
        if len(alias) >= 4:
            n = hay.count(norm(alias))
            if n: hits[proj] = hits.get(proj, 0) + n * len(alias) * (WEAK.get(proj, 1))
    if hits: return max(hits, key=hits.get)
    return HOME.get(r.split('/')[0], 'Other')


def date_of(p, rel):
    m = re.search(r'(20\d\d)[-_]?(\d\d)[-_]?(\d\d)', os.path.basename(rel))
    if m: return '%s-%s-%s' % m.groups()
    return time.strftime('%Y-%m-%d', time.localtime(os.path.getmtime(p)))


def scan():
    names, pins = load_names(), load_pins()
    rows = []
    for p, rel in files():
        text = head_of(p)
        title, summary = title_summary(p, text)
        rows.append({'project': project_of(rel, text, names, pins), 'date': date_of(p, rel), 'kind': kind_of(os.path.basename(rel)),
                     'tokens': max(1, os.path.getsize(p) // 4), 'title': title[:80], 'summary': summary[:240], 'file': rel})
    return rows


def sort_key(r):
    return (ORDER.get(r['kind'], 4), [-ord(c) for c in r['date']], r['tokens'])


def write(rows):
    os.makedirs(ARCHIVE, exist_ok=True)
    by = {}
    for r in rows: by.setdefault(r['project'], []).append(r)
    out = ['# Docs lookup table', '',
           'Every hand-off, plan, brief, notes and talk file in C:\\LocalAI, by project (built %s by Tools\\docs_index.py).' % time.strftime('%Y-%m-%d %H:%M'),
           'Per line: date | kind | ~tokens | title | summary | file (relative to C:\\LocalAI). Within a project: hand-offs first, newest first.',
           'Open the smallest file that answers the question. Archived chats are in INDEX.md next to this file.', '']
    for proj in sorted(by, key=lambda k: (k == 'Other', k.lower())):
        out += ['## %s (%d)' % (proj, len(by[proj])), '']
        out += ['- %s | %s | ~%s | %s | %s | %s' % (r['date'], r['kind'], r['tokens'], r['title'], r['summary'] or '-', r['file'])
                for r in sorted(by[proj], key=sort_key)]
        out.append('')
    with open(OUT, 'w', encoding='utf-8', newline='') as f: f.write('\n'.join(out))
    return len(rows), len(by)


def resolve(q):
    """a project name as typed ('kc battle buddies', 'the robot') -> its main name, or None"""
    nq = norm(q)
    for alias, proj in load_names():
        if norm(alias).strip() == nq.strip(): return proj
    for alias, proj in load_names():
        if len(alias) >= 3 and norm(alias) in nq: return proj
    return None


def archived_chats(proj):
    """this project's lines from the /archive call list (INDEX.md)"""
    try:
        with open(os.path.join(ARCHIVE, 'INDEX.md'), encoding='utf-8') as f: text = f.read()
    except OSError: return []
    out, cur = [], None
    for line in text.splitlines():
        if line.startswith('## '): cur = resolve(re.sub(r'\s*\(\d+\)\s*$', '', line[3:])) or line[3:]
        elif line.startswith('- ') and cur == proj: out.append(line)
    return out


def where(q, limit=12):
    rows = scan(); write(rows)
    proj = resolve(q)
    if not proj: return 'No project matches "%s". Known: %s' % (q, ', '.join(sorted({r['project'] for r in rows})))
    mine = sorted((r for r in rows if r['project'] == proj), key=sort_key)
    out = ['Project: %s (%d files, %d archived chats). Cheapest useful first: newest hand-off, then notes, then plans.' % (proj, len(mine), len(archived_chats(proj))), '']
    for r in mine[:limit]:
        out.append('- %s | %s | ~%s tok | %s | %s\n    C:\\LocalAI\\%s' % (r['date'], r['kind'], r['tokens'], r['title'], r['summary'] or '-', r['file']))
    if len(mine) > limit: out.append('  ... %d more in Library\\Archive\\DOCS-INDEX.md' % (len(mine) - limit))
    chats = archived_chats(proj)
    if chats: out += ['', 'Archived chats (Library\\Archive):'] + chats[:6]
    return '\n'.join(out)


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'): sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    if len(sys.argv) > 2 and sys.argv[1] == '--where': print(where(' '.join(sys.argv[2:])))
    else:
        n, p = write(scan()); print('%d files in %d projects -> %s' % (n, p, OUT))

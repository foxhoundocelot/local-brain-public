"""gen_tables.py - writes the generated reference tables (docs/src/_gen-*.md) from the scrubbed trees.
python tools/gen_tables.py <pub_dir> <ref-live.json> <staged-list.txt>"""
import os, sys, json, re
PUB, REF, STAGED = sys.argv[1], sys.argv[2], sys.argv[3]
SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src')
ref = json.load(open(REF, encoding='utf-8'))
def esc(t): return str(t).replace('|', '\\|').replace('\n', ' ')
def w(name, text): open(os.path.join(SRC, name), 'w', encoding='utf-8', newline='\n').write(text)
def short(t, n=230):
    t = re.sub(r'\s+', ' ', t).strip()
    t = re.sub(r'^\S+\.py - ', '', t)
    return (t[:n].rsplit(' ', 1)[0] + ' ...') if len(t) > n else t

# parts
rows = ['| Part | Lines | What it does (from its own header) |', '|---|---|---|']
for p in ref['parts']: rows.append('| `%s` | %d | %s |' % (p['file'], p['lines'], esc(short(p['about'])) or '-'))
w('_gen-parts.md', '\n'.join(rows) + '\n')
# routes
def tbl(items, head):
    r = ['| ' + ' | '.join(head) + ' |', '|' + '---|' * len(head)]
    for it in items: r.append('| ' + ' | '.join('`%s`' % esc(x) if i < len(it) - 1 else esc(os.path.basename(x)) for i, x in enumerate(it)) + ' |')
    return '\n'.join(r) + '\n'
w('_gen-routes.md', tbl([r for r in ref['routes'] if r[0] != '*'], ['Method', 'Path', 'Defined in']))
w('_gen-door.md', tbl(ref['door'], ['Method', 'Path', 'Defined in']))
w('_gen-runner.md', tbl(ref['runner'], ['Tool', 'Defined in']))
w('_gen-chat-tools.md', tbl(ref['chat_tools'], ['Chat tool', 'Defined in']))
w('_gen-phone-ops.md', tbl(ref['phone_ops'], ['Op', 'Defined in']))
cfg = ref['cfg']
w('_gen-cfg.md', ', '.join('`%s`' % c for c in cfg) + '\n')
w('_gen-neuron-actions.md', ', '.join('`%s`' % a for a in ref['neuron_actions']) + '\n')
# staged
live_parts = set(os.listdir(os.path.join(PUB, 'live', 'Panel', 'parts')))
rows = ['| Branch | Commits | Size | New part files | What it is (last commit) |', '|---|---|---|---|---|']
for ln in open(STAGED, encoding='utf-8'):
    b, n, stat, subj = (ln.rstrip('\n').split('\t') + ['', '', '', ''])[:4]
    pdir = os.path.join(PUB, b, 'Panel', 'parts')
    new = sorted(set(os.listdir(pdir)) - live_parts) if os.path.isdir(pdir) else []
    new = [x for x in new if x.endswith('.py')]
    m = re.search(r'(\d+) files? changed(?:, (\d+) insertions?\(\+\))?', stat)
    size = '%s files, +%s' % (m.group(1), m.group(2) or 0) if m else '-'
    rows.append('| `staged/%s` | %s | %s | %s | %s |' % (b, n, size, ', '.join('`%s`' % x for x in new) or '-', esc(short(subj, 200))))
w('_gen-staged.md', '\n'.join(rows) + '\n')
print('tables written:', len(ref['parts']), 'parts,', len(ref['routes']), 'routes')

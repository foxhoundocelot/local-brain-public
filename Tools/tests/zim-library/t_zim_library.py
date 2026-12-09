# t_zim_library.py - Nov 30, zim-library chat. Tests the ZIM libraries in Panel/parts/40_chat_workspaces_library.py without the running
# panel: only the library section of the part is loaded, into a throw-away Library folder. Needs a Python with libzim (the reference
# venv) and a small .zim (default: the NHS medicines one, 15 MB). The embedding model is NOT used (meaning search is stubbed off).
#   python t_zim_library.py [path\to\some.zim]
import hashlib, json, math, os, re, subprocess, sys, tempfile, threading, time
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
PART = os.path.join(REPO, 'Panel', 'parts', '40_chat_workspaces_library.py')
ZIM = sys.argv[1] if len(sys.argv) > 1 else r'D:\LocalAI-Data\Reference\nhs.uk_en_medicines_2026-09b.zim'
ok = bad = 0
def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1; print('  ok   ' + name)
    else: bad += 1; print('  FAIL ' + name + ('  (' + str(extra) + ')' if extra else ''))
if not os.path.isfile(ZIM): print('No test .zim at %s' % ZIM); sys.exit(2)

ROOT = tempfile.mkdtemp(prefix='zimlib_')
J = os.path.join
def load_json(p, d):
    try: return json.load(open(p, encoding='utf-8'))
    except Exception: return d
def save_json(p, d): json.dump(d, open(p, 'w', encoding='utf-8'))
LOG = []
src = open(PART, encoding='utf-8').read()
a, b = src.index("LIB_DIR = J(ROOT, 'Library')"), src.index('# ---- v42: transcripts')
G = {'__name__': 'zimlib', 'os': os, 're': re, 'time': time, 'json': json, 'math': math, 'hashlib': hashlib, 'threading': threading,
     'subprocess': subprocess, 'J': J, 'ROOT': ROOT, 'TOOLS': J(REPO, 'Tools'), 'WIN': os.name == 'nt', 'NOWIN': 0x08000000 if os.name == 'nt' else 0,
     'load_json': load_json, 'save_json': save_json, 'plog': LOG.append, 'site': lambda k, d=None: d, 'shutil': None,
     'EMBED_DIMS': 256, 'EMBED_PORT': 1, 'port_open': lambda p: False, 'NOPROXY_OPEN': None,
     'owner_rename': lambda t: t}      # Dec 4: lib_search passes its passages through owner_rename (defined outside this slice)
exec(compile(src[a:b], PART, 'exec'), G)
G['lib_action'] = None
L = G['LIB_DIR']

print('1. a library that is only a .zim (library.json "zim")')
os.makedirs(J(L, 'Medical')); save_json(J(L, 'Medical', 'library.json'), {'links': [], 'zim': ZIM})
t0 = time.time(); hits = G['lib_search']('Medical', 'ibuprofen side effects'); dt = time.time() - t0
check('passages come back', len(hits) >= 3, len(hits))
check('they come from the .zim', hits and all(h['by'] == 'zim' for h in hits), [h['by'] for h in hits])
check('the best one is about ibuprofen', hits and 'ibuprofen' in (hits[0]['file'] + hits[0]['text']).lower(), hits and hits[0]['file'])
check('side effects are in the results', any('side effect' in h['text'].lower() for h in hits))
check('same shape as file hits', hits and set(hits[0]) == {'file', 'part', 'score', 'text', 'by'}, hits and sorted(hits[0]))
check('within the budget', sum(len(h['text']) for h in hits) <= 14000)
check('passages are cut like files (<= 2,400 chars)', all(len(h['text']) <= 2400 for h in hits), max(len(h['text']) for h in hits) if hits else 0)
check('fast enough (%.2f s)' % dt, dt < 5, dt)
for h in hits[:3]: print('       %s, part %d, score %s: %s' % (h['file'], h['part'], h['score'], h['text'][:90].replace('\n', ' ')))
ctx = G['lib_context']('Medical', 'ibuprofen side effects')
check('lib_context gives the chat a passage block', ctx.startswith('Passages from') and 'NHS' in ctx and 'ibuprofen' in ctx.lower(), ctx[:120])
check('a question the .zim has nothing on gives nothing, not an error', G['lib_search']('Medical', 'xqzzyv blorptang') == [], LOG[-1:])

print('2. a library with its own notes plus a linked .zim')
os.makedirs(J(L, 'Mixed')); save_json(J(L, 'Mixed', 'library.json'), {'links': [ZIM]})
open(J(L, 'Mixed', 'my-notes.md'), 'w').write('# Ibuprofen\n\nMy own note: ibuprofen side effects I had were a sore stomach. Take it with food.\n')
check('the .zim is not read as a file', all(not f.lower().endswith('.zim') for f in G['lib_files']('Mixed')))
check('zim_list finds the linked .zim', G['zim_list']('Mixed') == [ZIM], G['zim_list']('Mixed'))
hits = G['lib_search']('Mixed', 'ibuprofen side effects')
check('both kinds come back', {h['by'] for h in hits} >= {'words', 'zim'}, [h['by'] for h in hits])
check('the own note is first', hits and hits[0]['file'] == 'my-notes.md', hits and hits[0]['file'])

print('3. trouble does not break the library')
save_json(J(L, 'Mixed', 'library.json'), {'links': [ZIM + '.missing']})
check('a missing .zim is skipped', [h['by'] for h in G['lib_search']('Mixed', 'ibuprofen side effects')] == ['words'])
save_json(J(L, 'Mixed', 'library.json'), {'links': [ZIM], 'zim_python': J(ROOT, 'no-python.exe')})
G['site'] = lambda k, d=None: J(ROOT, 'no-python.exe') if k == 'reference.zim_python' else d
real = G['zim_python']; G['zim_python'] = lambda n=None: None
hits = G['lib_search']('Mixed', 'ibuprofen side effects'); G['zim_python'] = real
check('no libzim Python: the file hits still come back', [h['by'] for h in hits] == ['words'], hits)
check('... and the log says why', any('libzim' in x for x in LOG), LOG[-1:])

print('4. the helper on its own')
res = G['zim_run']('Medical', ['get', '--zim', ZIM, '--path', 'www.nhs.uk/medicines/paracetamol-for-adults/', '--path', 'no/such/page'])
check('get reads an article by path, skips a bad one', len(res['articles']) == 1 and 'paracetamol' in res['articles'][0]['text'].lower(), res)
res = G['zim_run']('Medical', ['info', '--zim', ZIM])
check('info: articles + full-text index', res['articles'] > 100 and res['fulltext'] is True, res)

print('5. the summary table (meaning search for mid-size .zims)')
G['zim_sum_start']('Medical')
f = G['zim_sum_file']('Medical', ZIM); p = G['ZIM_BUILD'].get(f)
check('a build starts in the background', p is not None)
if p: p.wait(600)
chunks = G['zim_sum_chunks']('Medical')
check('the table is built (%d articles)' % len(chunks), len(chunks) > 100)
check('entries are title + first paragraph', chunks and chunks[0]['text'].count('\n') >= 1 and chunks[0]['zimsum'] and chunks[0]['path'])
G['zim_sum_start']('Medical')
check('it is not built twice', G['ZIM_BUILD'][f] is p)
G['ZIM_SUM_MAX'] = 10; G['ZIM_BUILD'].clear(); G['zim_sum_start']('Medical')            # file exists: nothing happens
check('an existing table is kept', not G['ZIM_BUILD'])
save_json(J(L, 'Mixed', 'library.json'), {'links': [ZIM]}); G['zim_sum_start']('Mixed')
p2 = G['ZIM_BUILD'].get(G['zim_sum_file']('Mixed', ZIM)); p2 and p2.wait(120)
check('a .zim over the limit gets a .skip note instead', os.path.isfile(G['zim_sum_file']('Mixed', ZIM) + '.skip') and not os.path.isfile(G['zim_sum_file']('Mixed', ZIM)))
G['ZIM_SUM_MAX'] = 100000

print('6. meaning search over the summary table (a fake embedding model: hashed word counts)')
import array
def fake_embed(texts, query=False, timeout=60):
    out = []
    for t in texts:
        v = [0.0] * 256
        for w in G['lib_words'](t): v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 256] += 1.0
        nrm = math.sqrt(sum(x * x for x in v)) or 1.0; out.append(array.array('f', [x / nrm for x in v]))
    return out
G['embed'] = fake_embed
G['vec_index_lib']('Medical', budget_s=120)
st = G['VEC_STATE']['Medical']
check('the summaries get vectors (%d of %d)' % (st['done'], st['total']), st['done'] >= len(chunks) and st['done'] == st['total'], st)
top = G['vec_rank']('Medical', 'aciclovir cold sores', G['zim_sum_chunks']('Medical'))
check('meaning rank of the table finds the article', top and 'aciclovir' in top[0][1]['path'], top[:1] and top[0][1]['path'])
CALLS = []; real_run = G['zim_run']
G['zim_run'] = lambda n, args, timeout=30: (CALLS.append(args[0]), real_run(n, args, timeout))[1]
hits = G['zim_search']('Medical', 'medicine for cold sores and shingles')
G['zim_run'] = real_run
check('a search still comes back with the table in use', hits and all(h['by'] == 'zim' for h in hits), CALLS)
check('helper calls are a search, then a get only for extra articles', CALLS[:1] == ['search'] and set(CALLS) <= {'search', 'get'}, CALLS)
print('       helper calls: %s; best: %s' % (CALLS, hits and hits[0]['file']))

print('\n%d ok, %d failed' % (ok, bad))
import shutil; shutil.rmtree(ROOT, ignore_errors=True)
sys.exit(1 if bad else 0)

# t_parity.py - modular-core: with no style saved (studio), the branch must show what the live code shows. Loads the parts of two
# Panel folders (default: the live C:\LocalAI\Panel and this branch's Panel), each in its own throw-away LOCALAI_ROOT in demo mode
# with an existing owner account, and compares: hidden nav pages, extension routes, page scripts, Board Room seats, owner id.
#   python t_parity.py [live Panel folder] [branch Panel folder]
import os, sys, json, subprocess, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
args = [a for a in sys.argv[1:] if not a.startswith('--')]
LIVE = os.path.abspath(args[0] if args else r'C:\LocalAI\Panel')
MINE = os.path.abspath(args[1] if len(args) > 1 else os.path.join(HERE, '..', '..', '..', 'Panel'))
PROBE = r'''
import os, sys, json
panel, root = sys.argv[1], sys.argv[2]
os.environ['LOCALAI_ROOT'] = root
for d in ('Panel', 'Neuron/Neuron', 'Old/settings', 'Keys', 'Brain'): os.makedirs(os.path.join(root, d), exist_ok=True)
json.dump({'first_run_done': True, 'owner': {'name': 'Pat', 'account': 'Pat'}}, open(os.path.join(root, 'Panel', 'site.json'), 'w'))
json.dump({'pat': {'name': 'Pat', 'owner': True}}, open(os.path.join(root, 'Brain', 'users.json'), 'w'))
sys.argv = [os.path.join(panel, 'panel.py'), '--demo', '--port', '8398']
sys.path.insert(0, panel)
ns = {'__file__': os.path.join(panel, 'panel.py'), '__name__': 'parity'}
import io, contextlib
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    for f in sorted(os.listdir(os.path.join(panel, 'parts'))):
        if f.endswith('.py') and f < '95_':
            p = os.path.join(panel, 'parts', f); exec(compile(open(p, encoding='utf-8').read(), p, 'exec'), ns)
E = ns['EXT']
out = {'hidden': sorted(ns['navuse_state']()['hidden']), 'routes': sorted('%s %s' % k for k in E['routes']),
       'prefix': sorted('%s %s' % (m, p) for m, p, f in E['prefix']), 'scripts': sorted(s.split('?')[0] for s in E['scripts']),
       'seats': list(ns['ROOM_ORDER']), 'owner': ns['OWNER_ID'], 'bg': len(E['bg'])}
print('JSON' + json.dumps(out))
'''
def probe(panel):
    root = tempfile.mkdtemp(prefix='lbpar_')
    r = subprocess.run([sys.executable, '-c', PROBE, panel, root], capture_output=True, text=True, timeout=300)
    line = [l for l in r.stdout.splitlines() if l.startswith('JSON')]
    if not line: print(r.stdout[-2000:], r.stderr[-3000:]); sys.exit(2)
    return json.loads(line[-1][4:])
a, b = probe(LIVE), probe(MINE)
ok = bad = 0
def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1; print('ok  ', name)
    else: bad += 1; print('FAIL', name, extra)
NEW_ROUTES = {'GET /api/e/style', 'POST /api/e/style', 'GET /api/e/plans', 'POST /api/e/plans',      # phase 1
              'GET /api/e/mcp_tools', 'POST /api/e/mcp_call',
              'GET /api/e/pipelines', 'POST /api/e/pipelines',                                     # phase 4
              'GET /api/x/heartbeat', 'POST /api/x/heartbeat',                                     # Dec 8: service heartbeat (94j)
              'GET /api/x/activity',
              'GET /api/x/staff', 'POST /api/x/staff', 'GET /api/x/staff/file', 'GET /api/x/staff/avatar', 'GET /x/staff.js',   # Dec 8: Staff tab (94s, 94sa)
              'GET /api/x/simple', 'POST /api/x/simple', 'GET /x/simple.js', 'GET /x/simple.css',                             # Dec 8: Simple mode (94t)
              'GET /api/x/dendrites', 'POST /api/x/dendrites', 'GET /x/dendrites.js'}                                         # Dec 8: Dendrites (94n)                                                               # Dec 8: what runs on each PC (89zzzzzza)
NEW_BG = {0, 1}          # Dec 8: 89zzzzzza_activity adds one background loop (the hub's process scan)
NEW_SCRIPTS = {'/ui/style.js', '/ui/pipelines.js', '/x/staff.js', '/x/simple.js', '/x/dendrites.js'}
NEW_SEATS = {'haiku'}     # Dec 8: Dendrites adds a Haiku seat after Sonnet (94n)
check('same hidden pages', a['hidden'] == b['hidden'], (a['hidden'], b['hidden']))
check('every live route is still there', set(a['routes']) <= set(b['routes']), set(a['routes']) - set(b['routes']))
check('only the expected new routes', set(b['routes']) - set(a['routes']) <= NEW_ROUTES | set(os.environ.get('PARITY_NEW_ROUTES', '').split()), set(b['routes']) - set(a['routes']))
check('same prefix routes', set(a['prefix']) <= set(b['prefix']), set(a['prefix']) ^ set(b['prefix']))
check('every live page script still loads', set(a['scripts']) <= set(b['scripts']), set(a['scripts']) - set(b['scripts']))
check('only the expected new page scripts', set(b['scripts']) - set(a['scripts']) <= NEW_SCRIPTS | set(os.environ.get('PARITY_NEW_SCRIPTS', '').split()), set(b['scripts']) - set(a['scripts']))
check('same Board Room seats in the same order (plus the expected new ones)', [x for x in a['seats'] if x not in NEW_SEATS] == [x for x in b['seats'] if x not in NEW_SEATS] and set(b['seats']) - set(a['seats']) <= NEW_SEATS, (a['seats'], b['seats']))
check('same background loops (plus the expected new ones)', b['bg'] - a['bg'] in NEW_BG, (a['bg'], b['bg']))
check('branch finds the existing owner account', b['owner'] == 'pat', b['owner'])
print('%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)

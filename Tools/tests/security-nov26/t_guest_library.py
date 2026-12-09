# t_guest_library.py - Dec 1 2026 security check: Guest / other workspaces must not get the owner's own libraries (Archive,
# Claude-History, ...) through the chat's library choice, and a Neuron window's library list shows only the shared ones.
# Loads the panel parts into a throw-away root (lbtest), with three fake libraries. No network, no model.
#   python Tools\tests\security-nov26\t_guest_library.py
import io, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'stack-fixes'))
from lbtest import load
ok = bad = 0
def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1; print('  ok   ' + name)
    else: bad += 1; print('  FAIL ' + name + ('  (' + str(extra)[:300] + ')' if extra else ''))

def prepare(root):
    lib = os.path.join(root, 'Library')
    for n, conf in (('Private-Notes', {'links': [], 'title': 'mine'}), ('Ref-Pack', None), ('Family-Recipes', {'links': [], 'shared': True}),
                    ('Shared-Str', {'links': [], 'shared': 'yes'})):
        os.makedirs(os.path.join(lib, n))
        open(os.path.join(lib, n, 'note.md'), 'w').write('%s note about the zorbleflax pump\n' % n)
        if conf is not None: json.dump(conf, open(os.path.join(lib, n, 'library.json'), 'w'))

ns = load(prepare=prepare)
lib_shared, Handler = ns['lib_shared'], ns['Handler']
print('== which libraries are shared')
check('library made in Local-Brain (has library.json) is owner-only', lib_shared('Private-Notes') is False)
check('downloaded reference pack (no library.json) is open to all', lib_shared('Ref-Pack') is True)
check('library.json "shared": true opens it', lib_shared('Family-Recipes') is True)
check('"shared" must be exactly true (a string does not count)', lib_shared('Shared-Str') is False)
check('a library that does not exist is not shared', lib_shared('Nope') is False)
check('a path trick is not shared', lib_shared('..\\..\\Panel') is False)
check('guest list = shared ones only', sorted(ns['lib_names_for'](False)) == ['Family-Recipes', 'Ref-Pack'], ns['lib_names_for'](False))
check('owner list = all', len(ns['lib_names_for'](True)) == 4)


class Stop(BaseException): pass
CALLS = []
ns['lib_context'] = lambda n, q, budget=14000: CALLS.append(n) or 'LIBRARY %s' % n
def _stop(*a, **k): raise Stop()
ns['web_context'] = _stop                                   # the step after the library search: stop there (no model call)
ns['CFG']['online'] = True; ns['CFG']['chat_context'] = False

def run_chat(user, library):
    CALLS.clear()
    h = Handler.__new__(Handler)
    h.wfile = io.BytesIO(); h.request_version = 'HTTP/1.1'; h.requestline = 'POST /api/chat HTTP/1.1'; h.command = 'POST'
    h.client_address = ('127.0.0.1', 5); h._headers_buffer = []; h.no_paid = False
    ns['USER_TL'].id = user
    b = {'messages': [{'role': 'user', 'content': 'tell me about the zorbleflax pump'}], 'library': library, 'web': 'always',
         'cluster': False, 'memory': False, 'past': False, 'status': True}
    try: h.chat(b)
    except Stop: pass
    return list(CALLS), h.wfile.getvalue().decode('utf-8', 'replace')

print('== the chat')
calls, out = run_chat('guest', 'Private-Notes')
check('guest asking for an owner-only library: not searched', calls == [], calls)
check('guest is told it was not searched', 'owner\'s own: not searched' in out, out[-300:])
calls, _ = run_chat('guest', 'Ref-Pack')
check('guest can still use a reference pack', calls == ['Ref-Pack'], calls)
calls, _ = run_chat('guest', 'Family-Recipes')
check('guest can use a library marked shared', calls == ['Family-Recipes'], calls)
calls, _ = run_chat(ns['OWNER_ID'], 'Private-Notes')
check('owner still gets their own library', calls == ['Private-Notes'], calls)

print('== the library list')
def get_lib(nui):
    h = Handler.__new__(Handler); got = {}
    h.path = '/api/library'; h.command = 'GET'; h.client_address = ('192.168.1.50' if nui else '127.0.0.1', 5); h._nui = nui
    h.headers = {'Host': '127.0.0.1:8190'}
    h.send = lambda code, body=None, *a, **k: got.update(code=code, body=body)
    h.gate = lambda *a, **k: True
    h.do_GET()
    return got
g = get_lib('node-1')
names = [x.get('name') for x in (g.get('body') or {}).get('libraries', [])]
check('Neuron window list: shared ones only, no folders', sorted(names) == ['Family-Recipes', 'Ref-Pack'] and 'folder' not in json.dumps(g.get('body')), g)
g = get_lib(None)
names = [x.get('name') for x in (g.get('body') or {}).get('libraries', [])]
check('this PC: full list as before', len(names) == 4 and 'folder' in json.dumps(g.get('body')), names)
print('\n%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)

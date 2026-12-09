# t_chat_chain.py - Dec 1 2026: the panel parts wrap Handler methods in a chain (_x_before_y = Handler.chat; Handler.chat =
# my_chat). Two parts using the same saved name make the chain loop forever (90j and 90r both used _chat_before_files: every
# chat crashed with RecursionError). Checks every saved name is unique and that a chat really gets through the whole chain.
#   python Tools\tests\stack-fixes\t_chat_chain.py
import collections, io, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from lbtest import load
PARTS = os.path.join(HERE, '..', '..', '..', 'Panel', 'parts')
ok = bad = 0
def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1; print('  ok   ' + name)
    else: bad += 1; print('  FAIL ' + name + ('  (' + str(extra)[:400] + ')' if extra else ''))

seen = collections.defaultdict(list)
for f in sorted(os.listdir(PARTS)):
    if not f.endswith('.py'): continue
    for m in re.finditer(r'(?m)^(_\w+)\s*=\s*(Handler\.\w+)\s*$', open(os.path.join(PARTS, f), encoding='utf-8').read()):
        seen[m.group(1)].append('%s (%s)' % (f, m.group(2)))
dups = {k: v for k, v in seen.items() if len(v) > 1}
check('every saved Handler method name is used by one part only (%d wrappers)' % len(seen), not dups, dups)

ns = load()
class Stop(BaseException): pass
def _stop(*a, **k): raise Stop()
ns['web_context'] = _stop; ns['CFG']['online'] = True; ns['CFG']['chat_context'] = False
H = ns['Handler']
for who in (ns['OWNER_ID'], 'guest'):
    h = H.__new__(H)
    h.wfile = io.BytesIO(); h.request_version = 'HTTP/1.1'; h.requestline = 'POST /api/chat HTTP/1.1'; h.command = 'POST'
    h.client_address = ('127.0.0.1', 1); h._headers_buffer = []; h.no_paid = False
    ns['USER_TL'].id = who
    try:
        h.chat({'messages': [{'role': 'user', 'content': 'hello there'}], 'web': 'always', 'cluster': False, 'memory': False, 'past': False})
        res = 'returned early'
    except Stop: res = 'reached the web step'
    except RecursionError: res = 'LOOPS (RecursionError)'
    check('a %s chat goes through the whole chain' % ('owner' if who == ns['OWNER_ID'] else who), res == 'reached the web step', res)
print('\n%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)

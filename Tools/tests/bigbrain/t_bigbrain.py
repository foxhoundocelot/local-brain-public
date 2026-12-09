# t_bigbrain.py - Nov 29 (big-brain-120b branch). Tests Panel/parts/89zr_bigbrain.py without the panel: stubbed Claude,
# web search and handler. Checks: this-PC-only, the daily Claude cap, a failed call not counting, Offline mode, and that
# the page reader refuses addresses on this PC / home network / tailnet.
import os, re, sys, threading, time, urllib.parse
HERE = os.path.dirname(os.path.abspath(__file__))
PART = os.path.join(HERE, '..', '..', '..', 'Panel', 'parts', '89zr_bigbrain.py')
ok = bad = 0
def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1; print('  ok   ' + name)
    else: bad += 1; print('  FAIL ' + name + ('  (' + str(extra) + ')' if extra else ''))
def raises(fn, *a):
    try: fn(*a); return None
    except Exception as e: return e

CALLS, ROUTES = [], {}
CFG = {'online': True}
G = {'__name__': 'bb', 're': re, 'time': time, 'threading': threading, 'urllib': urllib, 'CFG': CFG,
     'CLAUDE_MAIN': 'sonnet-id', 'CLAUDE_FAST': 'haiku-id', 'plog': lambda *a: None, 'usage_add': lambda *a, **k: None,
     '_is_loop': lambda ip: ip in ('127.0.0.1', '::1'), 'claude_ready': lambda: True, 'may_go_online': lambda w: True,
     'web_search': lambda q, n: ([{'title': 't', 'url': 'https://x', 'snippet': 's'}], 'Bing'), 'web_page_text': lambda u: 'page ' + u,
     'ext_route': lambda m, p, fn: ROUTES.__setitem__(p, fn),
     # Dec 1: the Thoth button code at the end of the part uses the panel's path helpers
     'J': os.path.join, 'ROOT': HERE, 'HERE': HERE, 'ext_page_script': lambda u: None}
SITEV = {'owner.nick': 'Nick'}      # A94: the prompt's name comes from site.json (owner.nick, else owner.name)
G['site'] = lambda p, d=None: SITEV.get(p, d)
G['owner_name'] = lambda: 'Owner Name'
def fake_claude(msgs, model=None, max_tokens=0, timeout=0):
    CALLS.append(model)
    if 'boom' in msgs[-1]['content']: raise RuntimeError('down')
    return 'answer'
G['claude_once'] = fake_claude
exec(compile(open(PART, encoding='utf-8').read(), PART, 'exec'), G)
class H:
    def __init__(self, ip): self.client_address = (ip, 1)
here, lan = H('127.0.0.1'), H('192.168.1.20')

print('== routes')
BB_ROUTES = [r for r in sorted(ROUTES) if r.startswith('/api/bigbrain/')]       # Dec 1: the Thoth button routes are owner-checked (t_thoth_button.py)
check('three tool routes', BB_ROUTES == ['/api/bigbrain/ask_claude', '/api/bigbrain/page', '/api/bigbrain/web'], sorted(ROUTES))
print('== this PC only')
for p in BB_ROUTES: check(p + ' refuses another PC', isinstance(raises(ROUTES[p], lan, {'question': 'x', 'q': 'x', 'url': 'https://example.com'}), PermissionError))
print('== ask_claude')
CFG['bigbrain_claude_daily'] = 2
r = ROUTES['/api/bigbrain/ask_claude'](here, {'question': 'hi'})
check('answers with sonnet by default', r['answer'] == 'answer' and r['model'] == 'sonnet-id' and r['left_today'] == 1, r)
check('opus on request', ROUTES['/api/bigbrain/ask_claude'](here, {'question': 'hi', 'model': 'opus'})['model'] == 'claude-opus-5-5')
e = raises(ROUTES['/api/bigbrain/ask_claude'], here, {'question': 'hi'})
check('daily cap stops the third', e is not None and 'used its 2' in str(e), e)
G['BB_ASK'].update(n=0)
check('failed call raises', raises(ROUTES['/api/bigbrain/ask_claude'], here, {'question': 'boom'}) is not None)
check('failed call does not count', G['BB_ASK']['n'] == 0, G['BB_ASK'])
check('empty question refused', raises(ROUTES['/api/bigbrain/ask_claude'], here, {'question': ' '}) is not None)
G['claude_ready'] = lambda: None
check('no key / not hybrid refused', 'Hybrid' in str(raises(ROUTES['/api/bigbrain/ask_claude'], here, {'question': 'hi'})))
check('prompt names the owner by owner.nick', "on Nick's home AI cluster" in G['bb_system']())
SITEV.clear(); check('... else owner.name', "on Owner Name's home AI cluster" in G['bb_system']() and '%s' not in G['bb_system']())
print('== web')
check('web search answers', ROUTES['/api/bigbrain/web'](here, {'q': 'x'})['engine'] == 'Bing')
CFG['online'] = False
check('web off in Offline mode', 'Offline' in str(raises(ROUTES['/api/bigbrain/web'], here, {'q': 'x'})))
check('page off in Offline mode', 'Offline' in str(raises(ROUTES['/api/bigbrain/page'], here, {'url': 'https://example.com'})))
CFG['online'] = True
print('== page reader refuses private addresses')
for u in ('http://127.0.0.1:8190/api/status', 'http://localhost:8086/', 'http://192.168.1.5/', 'http://100.64.0.11:8443/',
          'https://hub-pc.tail0.ts.net:8443/', 'file:///C:/LocalAI/CLAUDE.md', 'ftp://example.com/'):
    check('refuses ' + u, raises(ROUTES['/api/bigbrain/page'], here, {'url': u}) is not None)
check('reads a public page', ROUTES['/api/bigbrain/page'](here, {'url': 'https://example.com/'})['text'].startswith('page https://example.com'))
print('\n%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)

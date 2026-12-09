# t_gate.py - the big brain page's sign-in (Dec 1 2026 security check). Runs bigbrain_ui.py on spare ports with a fake
# owner PIN file and a fake chat AI, so it never touches the real page, the real PIN or the real chat AI.
#   python Tools\tests\bigbrain\t_gate.py
import hashlib, http.client, json, os, socket, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
BB = os.path.normpath(os.path.join(HERE, '..', '..', 'BigBrain'))
sys.path.insert(0, BB)


def free_port():
    s = socket.socket(); s.bind(('127.0.0.1', 0)); p = s.getsockname()[1]; s.close(); return p


UI, FAKE_SMALL, FAKE_BIG = free_port(), free_port(), free_port()
SEEN = {}


class Fake(BaseHTTPRequestHandler):                       # stands in for llama-server: /health ok, everything else echoes headers
    def log_message(self, *a): pass
    def _ok(self):
        SEEN['headers'] = {k.lower(): v for k, v in self.headers.items()}
        n = int(self.headers.get('Content-Length') or 0)
        if n: self.rfile.read(n)
        b = json.dumps({'fake': True, 'path': self.path}).encode()
        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
    do_GET = do_POST = _ok


fake = ThreadingHTTPServer(('127.0.0.1', FAKE_SMALL), Fake); threading.Thread(target=fake.serve_forever, daemon=True).start()

tmp = tempfile.mkdtemp(prefix='bbgate-')
users = os.path.join(tmp, 'users.json')
with open(users, 'w', encoding='utf-8') as f:
    json.dump({'owner': {'owner': True, 'salt': 'abc', 'pin': hashlib.sha256(b'lb-ws:abc:4321').hexdigest()}}, f)
env = dict(os.environ, BB_UI_PORT=str(UI), BB_SMALL_PORT=str(FAKE_SMALL), BB_PORT=str(FAKE_BIG), BB_USERS_FILE=users, BIGBRAIN_IDLE_MIN='0')
proc = subprocess.Popen([sys.executable, os.path.join(BB, 'bigbrain_ui.py')], cwd=BB, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

FAILS = []


def check(name, cond, extra=''):
    print(('PASS ' if cond else 'FAIL ') + name + (('  (' + extra + ')') if extra and not cond else ''))
    if not cond: FAILS.append(name)


def req(method, path, headers=None, body=None):
    c = http.client.HTTPConnection('127.0.0.1', UI, timeout=20)
    h = {'Host': '127.0.0.1:%d' % UI}; h.update(headers or {})
    data = json.dumps(body).encode() if body is not None else None
    if data is not None: h['Content-Type'] = 'application/json'
    c.request(method, path, body=data, headers=h); r = c.getresponse(); out = (r.status, dict(r.getheaders()), r.read()); c.close(); return out


TS = {'Host': 'desktop-x.tail0.ts.net:8443', 'X-Forwarded-For': '100.64.0.11', 'X-Forwarded-Proto': 'https', 'Tailscale-User-Login': 'someone'}


def ts(ip, **kw):
    h = dict(TS); h['X-Forwarded-For'] = ip; h.update(kw); return h


try:
    for _ in range(50):
        try: socket.create_connection(('127.0.0.1', UI), 0.3).close(); break
        except OSError: time.sleep(0.2)

    # this PC's own browser: no sign-in
    st, _, b = req('GET', '/lb/api/state')
    check('this PC: /lb/api/state works without sign-in', st == 200, str(st))
    st, _, b = req('GET', '/props')
    check('this PC: chat AI pass-through works', st == 200 and b'"fake": true' in b, '%s %r' % (st, b[:80]))

    # Tailscale serve callers must sign in, on every kind of path
    st, _, b = req('GET', '/lb/api/side', ts('100.64.0.11'))
    check('Tailscale: /lb/api/side refused before sign-in', st == 401, str(st))
    st, _, b = req('GET', '/lb/api/read?kind=memory&name=x', ts('100.64.0.11'))
    check('Tailscale: /lb/api/read refused before sign-in', st == 401, str(st))
    st, _, b = req('GET', '/', ts('100.64.0.11', **{'Sec-Fetch-Mode': 'navigate'}))
    check('Tailscale: the page shows the PIN sign-in', st == 200 and b'owner PIN' in b, str(st))
    SEEN.clear()
    st, _, b = req('POST', '/v1/chat/completions', ts('100.64.0.11', **{'Sec-Fetch-Mode': 'cors', 'Origin': 'https://desktop-x.tail0.ts.net:8443'}), {'messages': []})
    check('Tailscale: chat / tool calls refused before sign-in', st == 401 and not SEEN, '%s seen=%s' % (st, bool(SEEN)))
    st, _, b = req('POST', '/lb/api/start', ts('100.64.0.11'))
    check('Tailscale: Start button refused before sign-in', st == 401, str(st))
    st, _, b = req('GET', '/tools', ts('100.64.0.11', **{'Sec-Fetch-Mode': 'cors'}))
    check('Tailscale: /tools refused before sign-in', st == 401, str(st))

    # loopback Host but proxy headers, or a foreign Host (DNS rebinding): treated as not this PC
    st, _, _ = req('GET', '/lb/api/state', {'X-Forwarded-For': '100.64.0.12'})
    check('loopback Host + X-Forwarded-For: must sign in', st == 401, str(st))
    st, _, _ = req('GET', '/lb/api/side', {'Host': 'evil.example:%d' % UI})
    check('DNS rebinding Host: must sign in', st == 401, str(st))

    # other web pages refused even for this PC
    st, _, _ = req('POST', '/lb/api/stop', {'Origin': 'http://evil.example'})
    check('other web page (Origin): refused', st == 403, str(st))
    st, _, _ = req('POST', '/v1/chat/completions', {'Sec-Fetch-Site': 'cross-site', 'Sec-Fetch-Mode': 'cors'}, {'messages': []})
    check('other web page (Sec-Fetch-Site): refused', st == 403, str(st))

    # wrong PINs: 5 from one caller locks it out
    codes = [req('POST', '/lb/login', ts('100.64.0.13'), {'pin': '0000'})[0] for _ in range(6)]
    check('5 wrong PINs, then locked out (429)', codes[:5] == [403] * 5 and codes[5] == 429, str(codes))
    st, _, _ = req('POST', '/lb/login', ts('100.64.0.13'), {'pin': '4321'})
    check('locked-out caller cannot sign in even with the right PIN', st == 429, str(st))

    # right PIN from another caller: cookie, then access; the cookie is not passed on to the chat AI
    st, hd, b = req('POST', '/lb/login', ts('100.64.0.14'), {'pin': '4321'})
    ck = hd.get('Set-Cookie') or ''
    check('right PIN: signed in with an HttpOnly, SameSite=Strict, Secure cookie',
          st == 200 and 'HttpOnly' in ck and 'SameSite=Strict' in ck and 'Secure' in ck, '%s %s' % (st, ck))
    tok = ck.split(';')[0]
    st, _, _ = req('GET', '/lb/api/side', ts('100.64.0.14', Cookie=tok))
    check('signed in: /lb/api/side works', st == 200, str(st))
    SEEN.clear()
    st, _, b = req('POST', '/v1/chat/completions', ts('100.64.0.14', Cookie=tok, Origin='https://desktop-x.tail0.ts.net:8443'), {'messages': []})
    check('signed in: chat goes through to the chat AI', st == 200 and b'"fake": true' in b, str(st))
    check('the sign-in cookie is not passed on to the chat AI', 'cookie' not in SEEN.get('headers', {}), str(SEEN.get('headers')))
    st, _, _ = req('GET', '/lb/api/side', ts('100.64.0.14', Cookie='bb_s=' + 'A' * 43))
    check('a made-up cookie does not work', st == 401, str(st))

    # all callers together: 20 wrong PINs locks everyone (they all arrive through 127.0.0.1)
    codes = [req('POST', '/lb/login', ts('100.71.0.%d' % i), {'pin': '1111'})[0] for i in range(20)]
    st, _, _ = req('POST', '/lb/login', ts('100.64.0.15'), {'pin': '4321'})
    check('20 wrong PINs from many callers: everyone locked out', st == 429, '%s last=%s' % (codes[-3:], st))

    # skills_mcp: PC-control runner jobs are refused from the chat (refused before any task file is written)
    import skills_mcp as sm
    for tool in ('node_run', 'node_admin', 'node_files', 'agent_task', 'pchelp', 'new_signing_key', 'glia', 'blendjob', 'restart_panel', 'service'):
        try: sm.t_lb_task({'tool': tool, 'args': {'node': 'hub', 'script': 'Get-Date'}}); ok = False
        except ValueError as e: ok = sm.OWNER in str(e)
        check('lb_task refuses %s' % tool, ok)
finally:
    proc.terminate()
    try: proc.wait(10)
    except Exception: proc.kill()
    fake.shutdown()

print('\n%d failed' % len(FAILS) if FAILS else '\nALL PASSED')
sys.exit(1 if FAILS else 0)

# Fix 2 tests: start a throw-away demo panel (temp folder, LAN on, owner PIN 2468) from the worktree on port 8390 and knock on its door.
import os, sys, json, time, hashlib, subprocess, tempfile, http.client, socket
PANEL = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'Panel')
PY = sys.argv[2] if len(sys.argv) > 2 else r'C:\LocalAI\ComfyUI\.venv\Scripts\pythonw.exe'
LANIP = sys.argv[3] if len(sys.argv) > 3 else '192.168.1.134'
PORT = 8390
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''), flush=True)
root = tempfile.mkdtemp(prefix='lbt2_')
for d in ('Panel', 'Brain/Users', 'Neuron/Neuron', 'Keys'): os.makedirs(os.path.join(root, d), exist_ok=True)
json.dump({'lan': True, 'mode': 'offline'}, open(os.path.join(root, 'Panel', 'panel-config.json'), 'w'))
salt = 'TESTSALT'
json.dump({'owner': {'name': 'Owner', 'owner': True, 'salt': salt, 'pin': hashlib.sha256(('lb-ws:%s:%s' % (salt, '2468')).encode()).hexdigest()}},
          open(os.path.join(root, 'Brain', 'users.json'), 'w'))
log = open(os.path.join(root, 'panel-test.log'), 'w')
env = dict(os.environ, LOCALAI_ROOT=root, PYTHONIOENCODING='utf-8')
proc = subprocess.Popen([PY, os.path.join(PANEL, 'panel.py'), '--demo', '--port', str(PORT)], cwd=PANEL, env=env, stdout=log, stderr=subprocess.STDOUT)
def req(host, method, path, headers=None, body=None, hosthdr=None):
    c = http.client.HTTPConnection(host, PORT, timeout=15)
    h = {'Host': hosthdr or '%s:%d' % (host, PORT)}; h.update(headers or {})
    c.putrequest(method, path, skip_host=True)
    data = body.encode() if isinstance(body, str) else body
    if data is not None: h['Content-Length'] = str(len(data))
    for k, v in h.items(): c.putheader(k, v)
    c.endheaders(data)
    r = c.getresponse(); b = r.read(); c.close()
    return r.status, b, r
try:
    for _ in range(80):
        try:
            if req('127.0.0.1', 'GET', '/api/state')[0] == 200: break
        except OSError: pass
        if proc.poll() is not None: break
        time.sleep(0.5)
    L = '127.0.0.1'
    ok('this PC: GET /api/state', req(L, 'GET', '/api/state')[0] == 200)
    ok('this PC: start page', req(L, 'GET', '/')[0] == 200)
    ok('this PC: script-style POST (no Origin) passes the door', req(L, 'POST', '/api/nope', {'Content-Type': 'application/json'}, '{}')[0] not in (401, 403))
    ok('this PC: page POST with own Origin passes', req(L, 'POST', '/api/nope', {'Origin': 'http://127.0.0.1:%d' % PORT, 'Content-Type': 'application/json'}, '{}')[0] not in (401, 403))
    ok('this PC: Origin localhost passes', req(L, 'POST', '/api/nope', {'Origin': 'http://localhost:%d' % PORT}, '{}')[0] not in (401, 403))
    ok('A1: evil site on the same port -> 403', req(L, 'POST', '/api/nope', {'Origin': 'http://evil.example:%d' % PORT, 'Content-Type': 'text/plain'}, '{}')[0] == 403)
    ok('A1: Origin null -> 403', req(L, 'POST', '/api/nope', {'Origin': 'null'}, '{}')[0] == 403)
    ok('A1: https origin -> 403', req(L, 'POST', '/api/nope', {'Origin': 'https://127.0.0.1:%d' % PORT}, '{}')[0] == 403)
    ok('A1: DNS rebinding Host -> 403', req(L, 'GET', '/api/state', hosthdr='evil.example:%d' % PORT)[0] == 403)
    ok('A1: rebinding with our name as first label -> 403 from this PC', req(L, 'GET', '/api/state', hosthdr='%s.evil.example:%d' % (socket.gethostname().lower(), PORT))[0] == 403)
    ok('A1: cross-site fetch GET -> 403', req(L, 'GET', '/api/state', {'Sec-Fetch-Site': 'cross-site', 'Sec-Fetch-Mode': 'no-cors'})[0] == 403)
    ok('A1: same-site (e.g. ComfyUI page) POST -> 403', req(L, 'POST', '/api/nope', {'Sec-Fetch-Site': 'same-site'}, '{}')[0] == 403)
    ok('a link from another site opens the start page', req(L, 'GET', '/', {'Sec-Fetch-Site': 'cross-site', 'Sec-Fetch-Mode': 'navigate'})[0] == 200)
    ok('own page fetch (same-origin) passes', req(L, 'GET', '/api/state', {'Sec-Fetch-Site': 'same-origin', 'Sec-Fetch-Mode': 'cors'})[0] == 200)
    ok('A71: chat_tool propose_task -> refused', req(L, 'GET', '/api/chat_tool?tool=propose_task&goal=x')[0] == 404)
    ok('A71: chat_tool make -> refused', req(L, 'GET', '/api/chat_tool?tool=make&text=x')[0] == 404)
    ok('A71: chat_tool queue_status (localbrain_mcp) -> 200', req(L, 'GET', '/api/chat_tool?tool=queue_status')[0] == 200)
    ok('A71: chat_tool from a browser (img tag) -> 403', req(L, 'GET', '/api/chat_tool?tool=queue_status', {'Sec-Fetch-Site': 'cross-site'})[0] == 403)
    # another PC (the Dell's own LAN address counts as another PC)
    N = LANIP
    s, b, _ = req(N, 'GET', '/api/state'); ok('LAN: GET /api/state without sign-in -> 401', s == 401, s)
    s, b, _ = req(N, 'GET', '/'); ok('LAN: start page shows the sign-in', s == 200 and b'Local-Brain sign in' in b)
    ok('LAN: POST without sign-in -> 401', req(N, 'POST', '/api/users', {'Content-Type': 'application/json'}, '{"action":"create","name":"x","pin":"1111"}')[0] == 401)
    ok('LAN: chat_tool from another PC -> 401/403', req(N, 'GET', '/api/chat_tool?tool=queue_status')[0] in (401, 403))
    ok('LAN: evil Origin even when signed out -> 403', req(N, 'POST', '/api/login', {'Origin': 'http://evil.example:%d' % PORT}, '{"pin":"2468"}')[0] == 403)
    s, b, r = req(N, 'POST', '/api/login', {'Content-Type': 'application/json', 'Origin': 'http://%s:%d' % (N, PORT)}, '{"pin":"2468"}')
    ck = (r.getheader('Set-Cookie') or '').split(';')[0]
    ok('LAN: right PIN -> cookie', s == 200 and ck.startswith('lb_s=') and 'HttpOnly' in (r.getheader('Set-Cookie') or '') and 'SameSite=Strict' in r.getheader('Set-Cookie'), s)
    ok('LAN: signed in -> GET /api/state 200', req(N, 'GET', '/api/state', {'Cookie': ck})[0] == 200)
    ok('LAN: signed in -> POST passes the door', req(N, 'POST', '/api/nope', {'Cookie': ck, 'Origin': 'http://%s:%d' % (N, PORT)}, '{}')[0] not in (401, 403))
    ok('LAN: forged cookie -> 401', req(N, 'GET', '/api/state', {'Cookie': 'lb_s=forged'})[0] == 401)
    sess = json.load(open(os.path.join(root, 'Panel', 'lan-sessions.json')))
    ok('LAN: only a hash of the cookie is saved', ck[5:] not in json.dumps(sess) and len(sess) == 1)
    codes = [req(N, 'POST', '/api/login', {'Content-Type': 'application/json'}, '{"pin":"0000"}')[0] for _ in range(5)]
    ok('LAN: wrong PINs -> 403 x5', codes == [403] * 5, codes)
    s = req(N, 'POST', '/api/login', {'Content-Type': 'application/json'}, '{"pin":"2468"}')[0]
    ok('LAN: then locked out even with the right PIN -> 429', s == 429, s)
    ok('LAN: the existing cookie still works during the lock-out', req(N, 'GET', '/api/state', {'Cookie': ck})[0] == 200)
finally:
    proc.terminate()
    try: proc.wait(10)
    except Exception: proc.kill()
    log.close()
    errs = [l for l in open(os.path.join(root, 'panel-test.log'), encoding='utf-8', errors='replace') if 'Traceback' in l or 'Error' in l]
    print('panel log error lines: %d' % len(errs)); [print('  ' + l.rstrip()[:200]) for l in errs[:8]]
print('\n%d/%d passed' % (sum(R), len(R)))

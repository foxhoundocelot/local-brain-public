# t_screens.py - tests for Local-Brain Screens (Panel\parts\94sc_screens.py, Dec 9 2026). The panel parts load in demo mode
# with a temp LOCALAI_ROOT; a FAKE gateway (a tiny moonlight-web-stream stand-in that records what reaches it) and a FAKE
# Neuron (answers the signed 'screens' commands) stand in for the real programs. Nothing touches a real PC, card or port
# below 8400. Usage: python Tools\tests\screens\t_screens.py
import os, sys, json, time, socket, threading, base64, hashlib, re, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
FAILS = []
def check(ok, what, extra=''):
    print(('PASS ' if ok else 'FAIL ') + what + ('' if ok else '  ' + str(extra)[:400]))
    if not ok: FAILS.append(what)

# ---- the fake gateway: records every request; /api/pair streams {"Pin":"1234"} then {"Paired":...}
SEEN = []
GW = {'hosts': {}, 'admin': None, 'paired': set()}
class FakeGW(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def log_message(self, *a): pass
    def _send(self, code, obj, ctype='application/json'):
        b = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        self.send_response(code); self.send_header('Content-Type', ctype); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
    def _auth(self):
        secret = [k for k in self.headers.keys() if k.lower().startswith('x-lb-')]
        return secret and self.headers.get(secret[0]) == 'lb-hub' and GW['admin']
    def _rec(self, body=b''):
        SEEN.append({'method': self.command, 'path': self.path, 'headers': {k.lower(): v for k, v in self.headers.items()}, 'body': body})
    def do_GET(self):
        self._rec()
        p = self.path.split('?')[0]
        if p == '/stream.html': return self._send(200, b'<html>stream page</html>', 'text/html')
        if p == '/ws-echo' and 'websocket' in (self.headers.get('Upgrade') or '').lower():
            self.send_response(101); self.send_header('Upgrade', 'websocket'); self.send_header('Connection', 'Upgrade'); self.end_headers(); self.wfile.flush()
            self.close_connection = True
            try:
                while True:
                    d = self.rfile.read1(4096) if hasattr(self.rfile, 'read1') else self.connection.recv(4096)
                    if not d: break
                    self.wfile.write(b'echo:' + d); self.wfile.flush()
            except OSError: pass
            return
        if not self._auth(): return self._send(401, {'error': 'unauthorized'})
        if p == '/api/user': return self._send(200, {'name': 'lb-hub'})
        if p == '/api/hosts': return self._send(200, {'hosts': [{'host_id': i, 'name': 'pc', 'paired': 'Paired' if i in GW['paired'] else 'NotPaired'} for i in GW['hosts']]})
        if p == '/api/host':
            hid = int(self.path.split('host_id=')[1]); return self._send(200, {'host': {'host_id': hid, 'address': GW['hosts'][hid], 'paired': 'Paired' if hid in GW['paired'] else 'NotPaired'}})
        if p == '/api/apps': return self._send(200, {'apps': [{'app_id': 7, 'title': 'Steam Big Picture'}, {'app_id': 3, 'title': 'Desktop'}]})
        return self._send(200, {'ok': True, 'path': p})
    def do_POST(self):
        n = int(self.headers.get('Content-Length') or 0); body = self.rfile.read(n) if n else b''
        self._rec(body)
        p = self.path.split('?')[0]
        if p == '/api/login':
            j = json.loads(body or b'{}')
            if GW['admin'] is None: GW['admin'] = j.get('password'); return self._send(200, {})
            return self._send(200 if j.get('password') == GW['admin'] else 401, {})
        if not self._auth(): return self._send(401, {'error': 'unauthorized'})
        if p == '/api/host':
            j = json.loads(body); hid = len(GW['hosts']) + 1; GW['hosts'][hid] = j['address']
            return self._send(200, {'host': {'host_id': hid, 'address': j['address'], 'paired': 'NotPaired'}})
        if p == '/api/pair':
            hid = json.loads(body)['host_id']
            self.send_response(200); self.send_header('Content-Type', 'application/x-ndjson'); self.send_header('Transfer-Encoding', 'chunked'); self.end_headers()
            def chunk(s): self.wfile.write(b'%x\r\n%s\r\n' % (len(s), s)); self.wfile.flush()
            chunk(b'{"Pin":"4321"}\n')
            t0 = time.time()
            while time.time() - t0 < 20 and not NEURON['typed']: time.sleep(0.1)
            if NEURON['typed'] == '4321': GW['paired'].add(hid); chunk(b'{"Paired":{"host_id":%d}}\n' % hid)
            else: chunk(b'"PairError"\n')
            chunk(b''); return
        return self._send(200, {'ok': True, 'path': p})
    do_DELETE = do_GET

gw = ThreadingHTTPServer(('127.0.0.1', 0), FakeGW); gw.daemon_threads = True
threading.Thread(target=gw.serve_forever, daemon=True).start()
os.environ['LB_SC_FAKE_GW'] = str(gw.server_address[1])

import lbtest
lbtest.PANEL = os.path.join(HERE, '..', '..', '..', 'Panel')
ns = lbtest.load()
ns['save_json'](ns['CFG_FILE'], ns['CFG'])

# ---- a fake Neuron PC (and one that claims to be the hub itself)
NID, HUBNID = 'node-test-0001', 'node-test-hub0'
NEURON = {'typed': '', 'cmds': []}
def beat(nid, name, ip, screens):
    ns['NODES'][nid] = {'beat': {'name': name, 'id': nid, 'actions': [], 'neuron': '2.16.0'}, 'ip': ip, 't': time.time(), 'results': []}
    ns['SC']['beats'][nid] = dict(ns['sc_beat_clean'](screens), t=time.time())
saved = ns['nodes_saved'](); saved[NID] = {'name': 'TESTPC', 'approved': True}; saved[HUBNID] = {'name': socket.gethostname().upper(), 'approved': True}
beat(NID, 'TESTPC', '192.168.1.50', {'v': '1.0', 'sunshine': 'ready', 'firewall': 'locked'})
beat(HUBNID, socket.gethostname().upper(), '192.168.1.10', {'v': '1.0', 'sunshine': 'ready'})
def fake_neuron():
    while True:
        try: _fake_neuron_once()
        except Exception as e: print('fake neuron error: %r' % e)
def _fake_neuron_once():
    if True:
        time.sleep(0.1)
        with ns['NODE_LOCK']: cmds = ns['NODE_CMDS'].pop(NID, [])
        for c in cmds:
            NEURON['cmds'].append(c)
            body = json.loads(c['args']['signed']['body'])
            ok = c['action'] == 'screens' and body.get('k') == 'screens' and body.get('node') == NID and bool(c['args']['signed'].get('sig'))
            if ok and body.get('op') == 'pair': NEURON['typed'] = body.get('pin')
            ns['NODE_RUN_RESULTS'][c['cmd']] = {'ok': ok, 'note': 'fake ' + str(body.get('op')), 'out': ''}
threading.Thread(target=fake_neuron, daemon=True).start()

DOOR = ns['SC_DOOR_PORT']
def door(path, cookie='', src='127.0.0.1', method='GET', body=b'', extra=''):
    s = socket.create_connection(('127.0.0.1', DOOR), timeout=10, source_address=(src, 0))
    req = '%s %s HTTP/1.1\r\nHost: x\r\n%s%sContent-Length: %d\r\n\r\n' % (method, path, ('Cookie: %s\r\n' % cookie) if cookie else '', extra, len(body))
    s.sendall(req.encode() + body)
    out = b''
    while True:
        d = s.recv(65536)
        if not d: break
        out += d
    s.close()
    head, _, rest = out.partition(b'\r\n\r\n')
    code = int(head.split(b' ')[1]) if head else 0
    return code, head.decode('latin-1'), rest

# 1. off by default: no ticket, the door says off
check(ns['CFG'].get('screens_on') is False, 'Screens is off by default (public build too)')
try: ns['sc_open'](NID, 'owner', 'test'); check(False, 'no ticket while off')
except RuntimeError as e: check('switched off' in str(e), 'no ticket while off', e)

ns['sc_switch'](True); time.sleep(0.5)
check(ns['sc_door_up'](), 'door opens when switched on')
check(GW['admin'] is not None and GW['admin'] == ns['SC_KEYS']['admin_pw'], 'the gateway\'s one admin was made with the hub\'s own password')

# 2. the PCs list
pcs = {p['id']: p for p in ns['sc_pcs']()}
check(pcs.get(HUBNID, {}).get('state') != 'hub' and pcs.get(HUBNID, {}).get('hub') is True, 'the hub\'s own PC is offered by default (Owner Dec 9), tagged hub', pcs.get(HUBNID))
ns['_sc_api_post'](type('H', (), {'client_address': ('127.0.0.1', 1)})(), {'action': 'hub_off'})
pcs = {p['id']: p for p in ns['sc_pcs']()}
check(pcs.get(HUBNID, {}).get('state') == 'hub', 'switch off: the hub\'s own PC shows as "hub" (not shared)', pcs.get(HUBNID))
check(pcs.get(NID, {}).get('state') == 'pair', 'a ready PC that was never linked says "pair"', pcs.get(NID))
try: ns['sc_open'](HUBNID, 'owner', 'test'); check(False, 'the hub PC is refused')
except RuntimeError as e: check('switched off' in str(e), 'switch off: the hub PC is refused in code', e)
ns['_sc_api_post'](type('H', (), {'client_address': ('127.0.0.1', 1)})(), {'action': 'hub_on'})
check(ns['CFG'].get('screens_hub_screen') is True, 'switch back on: the hub\'s own screen is offered again')

# 3. first open links: add host + pair via a SIGNED command + pick the Desktop app
t = ns['sc_open'](NID, 'owner', 'test')
check(NEURON['typed'] == '4321', 'the gateway\'s PIN went to the PC in a signed screens command', NEURON)
h = ns['CFG']['screens_hosts'].get(NID) or {}
check(h.get('app_id') == 3 and h.get('addr') == '192.168.1.50', 'linked: Desktop app picked, address kept', h)
check(t['path'].startswith('/lb-open?t=') and t['port'] == DOOR, 'a ticket comes back as a door path', t)
admin_calls = [x for x in SEEN if x['path'].startswith('/api/host') or x['path'].startswith('/api/pair')]
check(admin_calls and all(x['headers'].get(ns['SC_KEYS']['header'].lower()) == 'lb-hub' for x in admin_calls), 'hub admin calls carry the secret header')

# 4. the door
code, head, _ = door('/stream.html')
check(code == 403, 'no cookie: refused', head[:80])
code, head, _ = door(t['path'])
ck = re.search(r'Set-Cookie: (lbsc=[^;]+)', head)
check(code == 302 and 'Location: /stream.html?hostId=1&appId=3' in head and ck, 'ticket -> cookie + redirect to the stream page', head)
check('HttpOnly' in head and 'SameSite=Strict' in head, 'cookie is HttpOnly + SameSite=Strict')
code, head, _ = door(t['path'])
check(code == 410, 'a ticket works once', code)
cookie = ck.group(1)
SEEN.clear()
code, head, body = door('/stream.html?hostId=1&appId=3', cookie + '; mlSession=evil', extra='Authorization: Bearer evil\r\nX-Forwarded-User: admin\r\n%s: admin\r\nOrigin: http://evil.example\r\n' % ns['SC_KEYS']['header'])
check(code == 200 and b'stream page' in body, 'with the cookie: the stream page comes through', head[:80])
r = SEEN[-1]['headers'] if SEEN else {}
check(r.get(ns['SC_KEYS']['header'].lower()) == 'lb-hub', 'the door adds the secret header as lb-hub', r)
check('cookie' not in r and 'authorization' not in r and 'x-forwarded-user' not in r, 'cookies, auth and forwarded-user never reach the gateway', r)
check(r.get('origin', '').startswith('http://127.0.0.1:'), 'origin is rewritten to the gateway\'s own', r)
check(r.get('connection', '').lower() == 'close', 'plain requests are one per connection (no smuggling a second one)', r)
for m, p in (('POST', '/api/login'), ('POST', '/api/pair'), ('POST', '/api/host'), ('DELETE', '/api/host?host_id=1'), ('GET', '/api/users'), ('GET', '/admin.html'), ('POST', '/api/role'), ('POST', '/api/user')):
    code, _, _ = door(p, cookie, method=m, body=b'{}' if m == 'POST' else b'')
    check(code == 403, 'blocked for viewers: %s %s' % (m, p), code)
code, _, body = door('/api/host/stream/webrtc', cookie, method='POST', body=b'{"host_id":1}')
check(code == 200, 'the stream API itself is allowed (POST /api/host/stream/webrtc)', body[:80])
code, _, _ = door('/stream.html', cookie, src='127.0.0.2')
check(code == 403, 'the cookie works only from the address that used the ticket')
code, _, _ = door('/x', cookie, method='POST', body=b'', extra='Transfer-Encoding: chunked\r\n')
check(code == 400, 'chunked request bodies are refused')
# Codex review fixes
for p in ('/api/%6Cogin', '/api/%70air', '/API/LOGIN', '/x/../api/login', '//api/login', '/api/pair;x', '/admin.html/.', '/api/./login'):
    code, _, _ = door(p, cookie, method='POST', body=b'{}')
    check(code == 403, 'encoded / odd path refused: %s' % p, code)
SEEN.clear()
code, _, _ = door('/api/host/stream/webrtc', cookie, method='POST', body=b'{}', extra='Content-Length: 99\r\n')
check(code == 400 and not SEEN, 'two Content-Length headers: refused, nothing reaches the gateway', code)
code, _, _ = door('/api/host/stream/webrtc', cookie, method='POST', body=b'{}', extra='Connection: close, X-Hop\r\nX-Hop: 1\r\n')
r = SEEN[-1]['headers'] if SEEN else {}
check(code == 200 and 'x-hop' not in r, 'headers the client names in Connection are dropped', r)
SEEN.clear()
code, _, _ = door('/api/host/stream/webrtc', cookie, method='POST', body=b'{}', extra='Connection: close, Content-Length\r\n')
check(code == 400 and not SEEN, 'Content-Length named as hop-by-hop: refused, nothing reaches the gateway', code)
# websocket through the door
s = socket.create_connection(('127.0.0.1', DOOR), timeout=10)
s.sendall(('GET /ws-echo HTTP/1.1\r\nHost: x\r\nCookie: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: x\r\nSec-WebSocket-Version: 13\r\n\r\n' % cookie).encode())
hd = s.recv(4096)
s.sendall(b'hello'); time.sleep(0.3); got = s.recv(4096)
check(hd.startswith(b'HTTP/1.1 101') and b'echo:hello' in (hd + got), 'websocket upgrade passes both ways', hd[:60] + got[:40])
check(any(x['live'] for x in ns['sc_session_sum']()), 'an open websocket counts as a live session')
check(ns['sc_busy'](), 'a live session is listed for the safe-restart check', ns['sc_busy']())

# hub screen switched off after a ticket was made: the ticket is void (Codex review 4)
with ns['SC']['lock']: ns['SC']['tickets']['hubtickettesttoken0123456789'] = {'nid': HUBNID, 'host_id': 1, 'app_id': 3, 'who': 'owner', 'where': 'test', 'exp': time.time() + 60}
with ns['SC']['lock']: ns['SC']['tickets']['hubtickettesttoken9876543210'] = {'nid': HUBNID, 'host_id': 1, 'app_id': 3, 'who': 'owner', 'where': 'test', 'exp': time.time() + 60}
ns['CFG']['screens_hub_screen'] = False                                   # switched off without the panel button: checked at the door
code, _, _ = door('/lb-open?t=hubtickettesttoken0123456789', src='127.0.0.3')
check(code == 410, 'hub screen off: an old hub ticket no longer opens a session', code)
ns['CFG']['screens_hub_screen'] = True
ns['_sc_api_post'](type('H', (), {'client_address': ('127.0.0.1', 1)})(), {'action': 'hub_off'})
check('hubtickettesttoken9876543210' not in ns['SC']['tickets'], 'the panel switch voids unused hub tickets')
ns['_sc_api_post'](type('H', (), {'client_address': ('127.0.0.1', 1)})(), {'action': 'hub_on'})

# 5. stop all
n = ns['sc_stop_all']('test')
time.sleep(0.3)
try: s.sendall(b'more'); late = s.recv(4096)
except OSError: late = b''
check(n >= 1 and late in (b'',), 'stop all ends the session and cuts the open socket', (n, late))
code, _, _ = door('/stream.html', cookie)
check(code == 403, 'after stop all the old cookie is dead', code)

# 6. phone / Brainstem ops
pd = ns['phone_data']()
pd['devices']['dev1'] = {'name': 'Owner phone', 'v': 2, 'pub': 'PUBKEY-1'}
pd['devices']['kiosk'] = {'name': 'Kiosk', 'v': 2, 'pub': 'PUBKEY-2', 'view_only': True}
def pd_save(): ns['save_json'](ns['PHONE_FILE'], pd)
pd_save()
r = ns['phone_op']('dev1', 'sc_list', {})
check(r.get('on') is True and r.get('can_open') is False and any(p['id'] == NID for p in r.get('pcs', [])), 'sc_list works for a paired device, can_open false by default', r)
r = ns['phone_op']('dev1', 'sc_open', {'node': NID})
check('may not open' in (r.get('error') or ''), 'sc_open refused until the owner allows the device on the hub', r)
ns['CFG']['screens_devices'] = {'dev1': ns['sc_dev_fp'](pd['devices']['dev1']), 'kiosk': ns['sc_dev_fp'](pd['devices']['kiosk'])}
r = ns['phone_op']('dev1', 'sc_open', {'node': NID})
check(str(r.get('path', '')).startswith('/lb-open?t='), 'allowed device gets a ticket', r)
r = ns['phone_op']('kiosk', 'sc_open', {'node': NID})
check('may not open' in (r.get('error') or ''), 'a view-only status panel (kiosk) never opens a screen', r)
pd['devices']['dev1']['pub'] = 'PUBKEY-CHANGED'; pd_save()
r = ns['phone_op']('dev1', 'sc_open', {'node': NID})
check('may not open' in (r.get('error') or ''), 'a device whose key changed loses the permission', r)
check('sc_open' in ns['PHONE_CHANGES'], 'sc_open is a "change" op (look-only devices away from home are refused it)')
r = ns['phone_op']('dev1', 'hello', {})
check(isinstance(r, dict), 'other phone ops still pass through')

# 7. the address check
ok = ns['sc_ip_ok']
check(all(ok(x) for x in ('127.0.0.1', '192.168.1.20', '10.1.2.3', '172.20.0.5', '100.101.102.103', '::1', '::ffff:192.168.1.9')), 'home, Tailscale and this PC are let in')
check(not any(ok(x) for x in ('8.8.8.8', '172.32.0.1', '100.128.0.1', '2001:db8::1', 'fe80::1', '', 'nonsense')), 'internet and odd addresses are refused')

# 8. switched off: door closed
ns['sc_switch'](False); time.sleep(0.3)
try: socket.create_connection(('127.0.0.1', DOOR), timeout=2).close(); closed = False
except OSError: closed = True
check(closed and not ns['sc_door_up'](), 'switching off closes the door')

print('')
print('%d failed' % len(FAILS) if FAILS else 'ALL PASSED')
sys.exit(1 if FAILS else 0)

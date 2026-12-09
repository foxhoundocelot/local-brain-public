# Nov 25: full panel over Tailscale only (site.json panel.away = tailscale) + off-site Neuron support.
# Tests the gate / bind logic with fake requests, then (on a PC that has both a home and a Tailscale address) with real
# connections to a throwaway test server on port 8399: home address refused, Tailscale address gets the PIN page.
# Run: python Tools\tests\remote-access\t_tailnet_gate.py   (LB_WT = the worktree to test; default: this file's own tree)
import os, sys, json, socket, threading, http.client, hashlib, time, ast, re
HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.environ.get('LB_WT', os.path.abspath(os.path.join(HERE, '..', '..', '..')))
sys.path.insert(0, os.path.join(WT, 'Tools', 'tests', 'stack-fixes'))
import lbtest
lbtest.PANEL = os.path.join(WT, 'Panel')
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
ns = lbtest.load()
CFG, PORT = ns['CFG'], ns['PORT']
def away(on): ns['site_set']('panel.away', 'tailscale' if on else 'off')

# ---- the pieces
dk = ns['door_kind']
ok('this PC is loop', dk('127.0.0.1', '127.0.0.1') == 'loop')
ok('Tailscale caller on the Tailscale address is tailnet', dk('100.64.0.19', '100.64.0.10') == 'tailnet')
ok('home caller is net', dk('192.168.1.50', '192.168.1.134') == 'net')
ok('a faked 100.x source arriving on the home address is NOT tailnet', dk('100.64.0.19', '192.168.1.134') == 'net')
ok('100.128.x (outside 100.64/10) is not Tailscale', dk('100.128.0.5', '100.64.0.10') == 'net')
ok('internet caller is net', dk('8.8.8.8', '192.168.1.134') == 'net')
CFG['lan'] = False; away(False)
ok('default: listens on 127.0.0.1 only', ns['panel_bind_host']() == '127.0.0.1')
ok('default: Tailscale refused', not ns['door_open_for']('tailnet'))
away(True)
ok('away on: listens on 0.0.0.0', ns['panel_bind_host']() == '0.0.0.0')
ok('away on: Tailscale may sign in', ns['door_open_for']('tailnet'))
ok('away on: home network still refused', not ns['door_open_for']('net'))
CFG['lan'] = True
ok('LAN use on: home network may sign in (as before)', ns['door_open_for']('net'))
CFG['lan'] = False
hok = ns['panel_host_ok']
ok('Host desktop name ok for a Tailscale caller', hok('%s:%d' % (socket.gethostname().lower(), PORT), True, True, '100.64.0.10'))
ok('Host MagicDNS name ok', hok('%s.tail1234.ts.net:%d' % (socket.gethostname().lower(), PORT), True, True, '100.64.0.10'))
ok('Host = the 100.x it came in on ok', hok('100.64.0.10:%d' % PORT, True, True, '100.64.0.10'))
ok('Host evil.com refused', not hok('evil.com:%d' % PORT, True, True, '100.64.0.10'))
ok('Host wrong port refused', not hok('100.64.0.10:8193', True, True, '100.64.0.10'))
ok('names not allowed -> refused (LAN off, not tailnet)', not hok('%s:%d' % (socket.gethostname().lower(), PORT), True, False, '192.168.1.134'))
ok('old call style (2 args) unchanged: LAN off refuses names', not hok('%s:%d' % (socket.gethostname().lower(), PORT), True))

# ---- the whole gate, with fake requests
H = ns['Handler']
class Conn:
    def __init__(self, local): self.local = local
    def getsockname(self): return (self.local, PORT)
def req(method, path, client, local, headers):
    h = H.__new__(H); h.client_address = (client, 50000); h.connection = Conn(local); h.headers = headers; h.out = None
    def send(code, body, ctype='application/json'): h.out = (code, body)
    h.send = send
    return h.gate(method, path), h.out
def T(client, local, host, path='/', method='GET', extra=None):
    hd = {'Host': host}; hd.update(extra or {}); return req(method, path, client, local, hd)
hub = '%s:%d' % (socket.gethostname().lower(), PORT)
away(False)
g, out = T('100.64.0.19', '100.64.0.10', hub)
ok('away off: Tailscale caller refused (403)', not g and out[0] == 403, out and out[1])
away(True)
g, out = T('100.64.0.19', '100.64.0.10', hub)
ok('away on: Tailscale caller gets the PIN page', not g and out[0] == 200 and b'owner PIN' in out[1])
g, out = T('100.64.0.19', '100.64.0.10', hub, '/api/state')
ok('away on: API without sign-in -> 401 login', not g and out[0] == 401)
g, out = T('100.64.0.19', '100.64.0.10', hub, '/api/login', 'POST')
ok('away on: the PIN sign-in itself goes through', g)
g, out = T('192.168.1.50', '192.168.1.134', '192.168.1.134:%d' % PORT)
ok('away on: home-network PC refused (403)', not g and out[0] == 403, out and out[1])
g, out = T('192.168.1.50', '192.168.1.134', hub)
ok('away on: home-network PC with the hub name refused (403)', not g and out[0] == 403)
g, out = T('100.64.0.19', '192.168.1.134', hub)
ok('away on: faked 100.x on the home address refused', not g and out[0] == 403)
g, out = T('203.0.113.9', '192.168.1.134', hub)
ok('away on: internet address refused', not g and out[0] == 403)
g, out = T('100.64.0.19', '100.64.0.10', hub, '/api/state', 'GET', {'Origin': 'http://evil.com:%d' % PORT})
ok('away on: another site\'s page refused', not g and out[0] == 403)
tok = 'test-token-123'
ns['LAN_SESS'][hashlib.sha256(tok.encode()).hexdigest()] = {'exp': time.time() + 60}
g, out = T('100.64.0.19', '100.64.0.10', hub, '/api/state', 'GET', {'Cookie': 'lb_s=' + tok})
ok('away on: signed-in Tailscale phone gets in', g)
g, out = T('100.64.0.19', '100.64.0.10', hub, '/api/state', 'POST', {'Cookie': 'lb_s=' + tok, 'Origin': 'http://' + hub})
ok('away on: signed-in phone, its own page (Origin = hub name) gets in', g)
g, out = T('192.168.1.50', '192.168.1.134', hub, '/api/state', 'GET', {'Cookie': 'lb_s=' + tok})
ok('away on: a stolen cookie from the home network is still refused', not g and out[0] == 403)
g, out = T('127.0.0.1', '127.0.0.1', '127.0.0.1:%d' % PORT, '/api/state')
ok('this PC still needs no sign-in', g)

# ---- the switch (POST /api/panel_away): this PC only
def sw(client, on, extra=None):
    h = H.__new__(H); h.client_address = (client, 1); hd = {'Host': '127.0.0.1:%d' % PORT}; hd.update(extra or {}); h.headers = hd
    h._nui = None; h.out = None; h.body = lambda: {'on': on}
    h.send = lambda code, body, ctype='application/json': setattr(h, 'out', (code, body)); h.panel_away_set(); return h.out
away(False)
o = sw('100.64.0.19', True)
ok('switch refused from a Tailscale device', o[0] == 403 and not ns['panel_away_on']())
o = sw('127.0.0.1', True, {'Origin': 'http://127.0.0.1:%d' % PORT})
ok('switch refused from a web page', o[0] == 403 and not ns['panel_away_on']())
o = sw('127.0.0.1', True)
ok('switch from this PC turns it on and says restart', o[0] == 200 and ns['panel_away_on']() and o[1]['restart_needed'], o[1].get('message'))
o = sw('127.0.0.1', False)
ok('switch off works', o[0] == 200 and not ns['panel_away_on']())
ok('saved in site.json', json.load(open(os.path.join(ns['_ROOT'], 'Panel', 'site.json'), encoding='utf-8')).get('panel', {}).get('away') == 'off'
   if os.path.isfile(os.path.join(ns['_ROOT'], 'Panel', 'site.json')) else ns['site']('panel.away') == 'off')

# ---- hub.json names and the Tailscale access rules
ns['ts_status'] = lambda: {'ip': '100.64.0.10', 'dns': 'hub-pc.tail1234.ts.net.'}
names = ns['hub_json_names']()
ok('hub.json: PC name first, then Tailscale address and MagicDNS name', names == [socket.gethostname().lower(), '100.64.0.10', 'hub-pc.tail1234.ts.net'], names)
ns['ts_status'] = lambda: {'ip': '', 'dns': ''}
ok('hub.json: no Tailscale -> just the name', ns['hub_json_names']() == [socket.gethostname().lower()])
acl = json.loads(ns['ts_acl']('100.64.0.10'))
ok('ACL: members -> hub 8190,8191,8193', acl['acls'][0] == {'action': 'accept', 'src': ['autogroup:member'], 'dst': ['local-brain-hub:%d,%d,%d' % (PORT, PORT + 1, ns['PHONE_PORT'])]}, acl['acls'][0])
ok('ACL: hub -> Neuron engine ports', acl['acls'][1] == {'action': 'accept', 'src': ['local-brain-hub'], 'dst': ['*:1234,8080,8188']})

# ---- Neuron 2.11
src = open(os.path.join(WT, 'Neuron', 'Neuron', 'neuron.py'), encoding='utf-8').read()
ok('Neuron version is 2.11.0', "VERSION = '2.11.0'" in src)
ok('Neuron reads up to 6 hub names', "isinstance(x, str)][:6]" in src)
fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == 'via_tailscale')
nn = {}; exec(compile(ast.Module([fn], []), 'neuron.py', 'exec'), nn)
ok('Neuron via_tailscale', nn['via_tailscale']('100.64.0.10') and nn['via_tailscale']('100.64.0.20') and not nn['via_tailscale']('100.128.0.1')
   and not nn['via_tailscale']('192.168.1.134') and not nn['via_tailscale']('hub-pc'))

# ---- real connections (needs this PC to have a home and a Tailscale address; skipped otherwise)
def my_ips():
    try: return {x[4][0] for x in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError: return set()
ips = my_ips(); ts_ip = next((i for i in ips if ns['_is_ts'](i)), ''); home = next((i for i in ips if i.startswith(('192.168.', '10.'))), '')
if ts_ip and home:
    away(True); CFG['lan'] = False
    srv = ns['ThreadingHTTPServer'](('0.0.0.0', PORT), H); srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    def get(src, dst, host):
        c = http.client.HTTPConnection(dst, PORT, timeout=5, source_address=(src, 0))
        c.putrequest('GET', '/', skip_host=True); c.putheader('Host', host); c.endheaders(); r = c.getresponse(); b = r.read(); c.close(); return r.status, b
    try:
        st, b = get(ts_ip, ts_ip, '%s:%d' % (ts_ip, PORT))
        ok('real: Tailscale address -> PIN page (%s)' % ts_ip, st == 200 and b'owner PIN' in b, st)
        st, b = get(home, home, '%s:%d' % (home, PORT))
        ok('real: home address -> refused (%s)' % home, st == 403, st)
        st, b = get('127.0.0.1', '127.0.0.1', '127.0.0.1:%d' % PORT)
        ok('real: this PC -> the panel, no sign-in', st == 200 and b'owner PIN' not in b, st)
    finally: srv.shutdown(); srv.server_close()
else: print('SKIP real connections (this PC has no home + Tailscale address pair)')
print('\n%d/%d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)

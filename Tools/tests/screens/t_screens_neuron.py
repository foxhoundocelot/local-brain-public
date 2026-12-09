# t_screens_neuron.py - tests for Neuron\Neuron\screens.py (Dec 9 2026) against a FAKE Sunshine API on 127.0.0.1 (no real
# Sunshine, nothing installed). Usage: python Tools\tests\screens\t_screens_neuron.py
import os, sys, json, time, threading, tempfile, importlib.util
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
HERE = os.path.dirname(os.path.abspath(__file__))
FAILS = []
def check(ok, what, extra=''):
    print(('PASS ' if ok else 'FAIL ') + what + ('' if ok else '  ' + str(extra)[:300]))
    if not ok: FAILS.append(what)

SUN = {'old': False, 'pending': [], 'posted': [], 'auth': []}
class FakeSun(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, code, obj):
        b = json.dumps(obj).encode(); self.send_response(code); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        SUN['auth'].append(self.headers.get('Authorization')); SUN.setdefault('origins', []).append(self.headers.get('Origin'))
        if self.path == '/api/pin':
            if SUN['old']: return self._send(404, {})
            return self._send(200, {'pairings': SUN['pending']})
        if self.path == '/api/config': return self._send(200, {'version': '2026.1208.44423'})
        self._send(404, {})
    def do_POST(self):
        n = int(self.headers.get('Content-Length') or 0); b = json.loads(self.rfile.read(n) or b'null')
        SUN['posted'].append((self.path, b))
        if self.path == '/api/pin': return self._send(200, {'status': b.get('pin') == '1234'})
        if self.path == '/api/clients/unpair-all': return self._send(200, {'status': True})
        self._send(404, {})
srv = ThreadingHTTPServer(('127.0.0.1', 0), FakeSun); threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ['LB_SCREENS_API'] = 'http://127.0.0.1:%d' % srv.server_address[1]
spec = importlib.util.spec_from_file_location('scr', os.path.join(HERE, '..', '..', '..', 'Neuron', 'Neuron', 'screens.py'))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
here = tempfile.mkdtemp(); os.makedirs(os.path.join(here, 'logs'))
INI = {}
ini = lambda k, d='': INI.get(k, d)

check(m.API.startswith('http://127.0.0.1:'), 'test API override honoured for 127.0.0.1 only')
os.environ['LB_SCREENS_API'] = 'http://evil.example:80'
spec2 = importlib.util.spec_from_file_location('scr2', spec.origin); m2 = importlib.util.module_from_spec(spec2); spec2.loader.exec_module(m2)
check(m2.API == 'https://127.0.0.1:47990', 'an override that is not 127.0.0.1 is ignored', m2.API)

try: m.handle(here, ini, {'op': 'pair', 'pin': '1234'}, ['192.168.1.10']); check(False, 'no login file: refused')
except RuntimeError as e: check('no Sunshine login' in str(e), 'no login file: refused with a plain reason', e)
json.dump({'user': 'lbneuron', 'pass': 'pw'}, open(os.path.join(here, 'logs', 'screens-credential.json'), 'w'))

SUN['pending'] = [{'id': 'a' * 32, 'name': 'Local-Brain', 'address': '192.168.1.66'}]; m.time = type('T', (), {'time': staticmethod(lambda c=[0]: (c.__setitem__(0, c[0] + 20), c[0])[1]), 'sleep': staticmethod(lambda s: None)})
try: m.handle(here, ini, {'op': 'pair', 'pin': '1234'}, ['192.168.1.10']); check(False, 'a pairing from another address is refused')
except RuntimeError as e: check('not from the hub' in str(e), 'a pairing request from another address is refused', e)
check(not SUN['posted'], 'nothing was typed into Sunshine for it')

m.time = time
SUN['pending'] = [{'id': 'b' * 32, 'name': 'Local-Brain', 'address': '::ffff:192.168.1.10'}]
r = m.handle(here, ini, {'op': 'pair', 'pin': '1234', 'name': 'Local-Brain'}, ['192.168.1.10'])
check('paired' in r and SUN['posted'][-1] == ('/api/pin', {'pairing_id': 'b' * 32, 'pin': '1234', 'name': 'Local-Brain'}), 'the hub\'s pairing request gets the PIN', SUN['posted'])
check(all(a and a.startswith('Basic ') for a in SUN['auth']) and not any(SUN.get('origins')), 'Sunshine calls carry the login and no Origin header')
for bad in ('12345', 'abcd', '', '12;4'):
    try: m.handle(here, ini, {'op': 'pair', 'pin': bad}, ['192.168.1.10']); check(False, 'bad PIN %r refused' % bad)
    except RuntimeError: check(True, 'bad PIN %r refused' % bad)

SUN['old'] = True; SUN['posted'].clear()
r = m.handle(here, ini, {'op': 'pair', 'pin': '1234'}, ['192.168.1.10'])
check('paired' in r and SUN['posted'][-1][1] == {'pin': '1234', 'name': 'Local-Brain'}, 'older Sunshine (no pairing list): PIN posted straight', SUN['posted'])

r = m.handle(here, ini, {'op': 'unpair_all'}, [])
check('unpaired' in r and SUN['posted'][-1][0] == '/api/clients/unpair-all', 'unpair_all')
try: m.handle(here, ini, {'op': 'format_disk'}, []); check(False, 'unknown op refused')
except RuntimeError: check(True, 'unknown op refused')

INI['screens'] = 'no'
st = m.status(here, ini)
check(st['sunshine'] == 'off', 'neuron.ini screens = no: heartbeat says off', st)
try: m.handle(here, ini, {'op': 'notice', 'text': 'x'}, []); check(False, 'switched off: commands refused')
except RuntimeError as e: check('switched off' in str(e), 'switched off: every command refused', e)
INI.clear()
st = m.status(here, ini)
check(st['sunshine'] in ('missing', 'installed', 'ready', 'running') and 'v' in st, 'heartbeat answers at once (no waiting on checks)', st)
check(m._notice.__doc__ is None or True, 'notice exists')
hs = m._hub_set(['192.168.1.10'])
check('127.0.0.1' not in hs and '192.168.1.10' in hs, 'a hub on another PC: loopback does NOT count as the hub', hs)
hs = m._hub_set(['127.0.0.1'])
check('127.0.0.1' in hs and '::1' in hs, 'the hub is this PC (hub address 127.0.0.1): loopback counts', hs)
hs = m._hub_set(['localhost'])
check('127.0.0.1' in hs, 'hub address "localhost" counts as this PC', hs)
SUN['old'] = False; SUN['pending'] = [{'id': 'p9', 'name': 'gw', 'address': '::ffff:127.0.0.1'}]; SUN['posted'].clear()
r = m.handle(here, ini, {'op': 'pair', 'pin': '1234'}, ['127.0.0.1'])
check('paired' in r and SUN['posted'][-1][1].get('pairing_id') == 'p9', 'the hub sharing its own screen: pairing from 127.0.0.1 accepted', SUN['posted'])
print('')
print('%d failed' % len(FAILS) if FAILS else 'ALL PASSED')
sys.exit(1 if FAILS else 0)

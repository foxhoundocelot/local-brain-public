# t_thoth_button.py - Thoth on / off button in the Local-Brain chat (parts\89zr_bigbrain.py + ui\x_thoth.js, Dec 1 2026).
# Demo panel parts in a temp folder, a fake Thoth /health on a spare port, Popen faked: no GPU, no real service is touched.
import os, sys, json, time, threading, subprocess
from http.server import BaseHTTPRequestHandler, HTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'stack-fixes'))
from lbtest import load
ok = bad = 0
def check(name, cond):
    global ok, bad
    if cond: ok += 1
    else: bad += 1; print('FAIL', name)
ns = load()
CODE = {'v': 200}
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(CODE['v']); self.send_header('Content-Type', 'application/json'); self.end_headers()
        self.wfile.write(json.dumps({'status': 'ok' if CODE['v'] == 200 else 'loading model'}).encode())
    def log_message(self, *a): pass
srv = HTTPServer(('127.0.0.1', 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
calls = []
class FakeP:
    def __init__(self, args, **kw): calls.append(args)
subprocess.Popen = FakeP
st = lambda: ns['thoth_state']()['state']
def reset(): ns['THOTH']['asked'] = ''; ns['THOTH']['t'] = 0.0

print('== routes')
check('state route', ('GET', '/api/thoth/state') in ns['EXT']['routes'])
check('switch route', ('POST', '/api/thoth/switch') in ns['EXT']['routes'])
check('page script', '/x/thoth.js' in ns['EXT']['scripts'])
js = os.path.join(ns['HERE'], 'ui', 'x_thoth.js')
check('x_thoth.js exists', os.path.isfile(js))
check('x_thoth.js calls both routes', all(x in open(js, encoding='utf-8').read() for x in ('/api/thoth/state', '/api/thoth/switch')))

print('== state')
ns['THOTH_PORT'] = 9                                     # nothing listens there
check('off when nothing answers', st() == 'off')
os.makedirs(os.path.join(ns['_ROOT'], 'BigBrain'), exist_ok=True)
aw = os.path.join(ns['_ROOT'], 'BigBrain', 'away.json')
json.dump({'state': 'away'}, open(aw, 'w')); check('away when it lent the P40 out', st() == 'away')
json.dump({'state': 'off'}, open(aw, 'w')); check('off again', st() == 'off')
ns['THOTH_PORT'] = srv.server_address[1]
CODE['v'] = 200; check('on when /health is ok', st() == 'on')
CODE['v'] = 503; check('loading while the model loads', st() == 'loading')

print('== switch')
ns['is_owner'] = lambda: True
CODE['v'] = 200; reset()
check('on + turn on: already on, no start', 'already on' in ns['thoth_switch'](None, {'on': True})['message'] and not calls)
m = ns['thoth_switch'](None, {'on': False})
check('turn off runs bigbrain.py stop-later', calls and calls[-1][-1] == 'stop-later' and calls[-1][-2].endswith('bigbrain.py'))
check('turn off message', 'Stopping Thoth' in m['message'])
check('stopping while it still answers', st() == 'stopping')
ns['THOTH_PORT'] = 9; check('off once the port is gone', st() == 'off')
n = len(calls); check('off + turn off: already off, no call', 'already off' in ns['thoth_switch'](None, {'on': False})['message'] and len(calls) == n)
reset(); m = ns['thoth_switch'](None, {'on': True})
check('turn on runs bigbrain.py start', calls[-1][-1] == 'start')
check('loading right after start (port not open yet)', st() == 'loading')
ns['THOTH']['t'] = time.time() - 200; check('off again if it never came up', st() == 'off')
ns['is_owner'] = lambda: False
try: ns['thoth_switch'](None, {'on': True}); check('guest refused', False)
except PermissionError: check('guest refused', True)
print('%d ok, %d failed' % (ok, bad)); sys.exit(1 if bad else 0)

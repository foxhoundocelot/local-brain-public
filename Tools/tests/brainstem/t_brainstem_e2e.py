# t_brainstem_e2e.py - end-to-end test of Brainstem (Dec 5-6 2026): the hub's REAL phone door code (87b + 88) and the
# Brainstem part (94b), run with stubs for the rest of the panel, against the REAL Brainstem client, on test port 18193
# (never the real door). Standard library only. Usage: python Tools\tests\brainstem\t_brainstem_e2e.py [parts dir] [app dir]
import os, sys, json, time, threading, tempfile, base64, hashlib, hmac, random, re, importlib.util, socket, struct
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
_HERE = os.path.dirname(os.path.abspath(__file__)); _ROOT = os.path.abspath(os.path.join(_HERE, '..', '..', '..'))
PARTS = sys.argv[1] if len(sys.argv) > 1 else os.path.join(_ROOT, 'Panel', 'parts')
BSDIR = sys.argv[2] if len(sys.argv) > 2 else os.path.join(_ROOT, 'Brainstem')
TEST_PORT = 18193
tmp = tempfile.mkdtemp(); os.environ['HOME'] = tmp; os.environ['LOCALAPPDATA'] = tmp; os.environ['BRAINSTEM_TEST'] = '1'
os.makedirs(os.path.join(tmp, 'Keys')); os.makedirs(os.path.join(tmp, 'rooms'))
open(os.path.join(tmp, 'rooms', 'demo.jsonl'), 'w').close()


def _prime(bits):                       # a test-only RSA key (Miller-Rabin)
    while True:
        n = int.from_bytes(os.urandom(bits // 8), 'big') | (1 << bits - 1) | 1
        if any(n % q == 0 for q in (3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)): continue
        d, r = n - 1, 0
        while d % 2 == 0: d //= 2; r += 1
        for _ in range(24):
            x = pow(random.randrange(2, n - 2), d, n)
            if x in (1, n - 1): continue
            for _ in range(r - 1):
                x = pow(x, 2, n)
                if x == n - 1: break
            else: break
        else: return n
while True:
    _p, _q = _prime(1024), _prime(1024); RSA_N = _p * _q; RSA_E = 65537
    try: RSA_D = pow(RSA_E, -1, (_p - 1) * (_q - 1)); break
    except ValueError: pass
_DI = bytes.fromhex('3031300d060960864801650304020105000420')
def rsa_sign(data):
    kl = (RSA_N.bit_length() + 7) // 8; t = _DI + hashlib.sha256(data).digest()
    em = b'\x00\x01' + b'\xff' * (kl - len(t) - 3) + b'\x00' + t
    return base64.b64encode(pow(int.from_bytes(em, 'big'), RSA_D, RSA_N).to_bytes(kl, 'big')).decode()


LOG = []
def save_json(p, d): open(p, 'w').write(json.dumps(d))
def load_json(p, dflt):
    try: return json.load(open(p))
    except Exception: return dflt
TASKS = [{'id': 't1', 'agent': 'runner', 'goal': 'Add a fire type to the demo game notes', 'status': 'proposed', 'created': 'now', 'by': 'chat'},
         {'id': 't2', 'agent': 'devcoder', 'goal': 'Fix the jump', 'status': 'done', 'project': 'demo-game',
          'proposals': [{'n': 1, 'path': 'Assets/Jump.cs', 'old': 'a', 'new': 'b', 'diff': '-a\n+b', 'state': 'waiting', 'at': 'now'}]},
         {'id': 't3', 'agent': 'runner', 'goal': 'x' * 7000, 'status': 'proposed', 'created': 'now', 'by': 'chat'}]
RT_LOCK = threading.RLock()
def new_ask(aid, tool, what):
    return {'id': aid, 'room': 'demo', 'seat': 'claude', 'name': 'Claude', 'tool': tool, 'what': what, 'where': r'D:\Projects\Demo', 'kind': 'file',
            'ts': '20:30:00', 'ev': threading.Event(), 'answer': None}
RT = {'asks': {'a1': new_ask('a1', 'Edit', r'D:\Projects\Demo\Assets\Jump.cs'), 'a2': new_ask('a2', 'Bash', 'dotnet build Demo.sln')}}
ROOM = {'id': 'demo', 'tools': False, 'workdir': r'D:\Projects\Demo'}
g = dict(__name__='panel', threading=threading, time=time, os=os, json=json, base64=base64, hashlib=hashlib, hmac=hmac, random=random, re=re,
         socket=socket, struct=struct, sys=sys, DEMO=False, ROOT=tmp, PORT=8190, J=os.path.join, PANEL_DIR=tmp, CFG={'phone_on': False},
         site=lambda k, d=None: d, load_json=load_json, save_json=save_json, CFG_FILE=os.path.join(tmp, 'cfg.json'), RemoteHandler=None,
         plog=LOG.append, rlog_remote=LOG.append, alog=LOG.append, hub_addresses=lambda: ['127.0.0.1'], pair_code=lambda: '123 456',
         hub_name=lambda: 'HUB-TEST', LB_VERSION='50.0', sign_bytes=rsa_sign,
         sign_pub=lambda: {'n': base64.b64encode(RSA_N.to_bytes(256, 'big')).decode(), 'e': RSA_E},
         BaseHTTPRequestHandler=BaseHTTPRequestHandler, ThreadingHTTPServer=ThreadingHTTPServer, hybrid=lambda: False,
         remote_status=lambda: {'cpu': 12, 'gpus': [{'name': 'GPU-A', 'temp': '<img src=x onerror=alert(1)>', 'util': 5}]},
         node_list=lambda: [{'name': 'PC-2', 'online': True, 'usable': True, 'busy': 0, 'hw': {'gpus': [{'name': 'GPU-B', 'temp': 50, 'junk': 1}]}}],
         cb_state=lambda: {'board': [{'chat': 'demo-chat', 'pc': 'pc-2', 'holds': ['pc-2:gpu-b'], 'status': 'live'}, {'chat': 'x', 'status': 'idle'}]},
         queue_jobs=lambda: [{'name': 'orc', 'stage': 'shape', 'pct': 40}], queue_paused=lambda: False, AGENT={'running': None},
         tasks_load=lambda: TASKS, agent_load=lambda a: {'name': a.title()}, task_get=lambda i: next((t for t in TASKS if t['id'] == i), None),
         agents_post=lambda b: (next(t for t in TASKS if t['id'] == b['id']).update(status='approved' if b['action'] == 'allow' else 'denied'), {'message': 'Allowed.'})[1],
         CODER_ID='devcoder', RT=RT, RT_LOCK=RT_LOCK, rt_asks_view=lambda: [], ROOMS={}, room_dir=lambda: os.path.join(tmp, 'rooms'),
         room_get=lambda r: ROOM, room_board_post=lambda R, act, b: R.update(tools=b['on']), _is_loop=lambda ip: ip in ('127.0.0.1', '::1'),
         ext_route=lambda *a: None)
def code_apply(tid, n, skip=False):
    p = TASKS[1]['proposals'][0]; p['state'] = 'skipped' if skip else 'applied'; return {'message': 'Applied to Assets/Jump.cs'}
g['code_apply'] = code_apply
for f in ('87b_phone_crypto.py', '88_phone.py', '94b_brainstem.py'):
    exec(compile(open(os.path.join(PARTS, f), encoding='utf-8').read(), f, 'exec'), g)
srv = ThreadingHTTPServer(('127.0.0.1', TEST_PORT), g['PhoneHandler']); srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start(); g['PHONE']['srv'] = srv

spec = importlib.util.spec_from_file_location('brainstem', os.path.join(BSDIR, 'brainstem.py')); bs = importlib.util.module_from_spec(spec); spec.loader.exec_module(bs)
ok = 0
def check(cond, what):
    global ok
    if not cond: print('FAIL:', what); sys.exit(1)
    ok += 1; print('ok  ', what)

# the client's pair() aims at port 8193: send it to this test's door instead (never the real hub's)
_orig = bs._post
bs._post = lambda url, body, t: _orig(url.replace(':8193/', ':%d/' % TEST_PORT), body, t)

class H:                                                       # a request to the local API
    def __init__(s, ip='127.0.0.1', hdr=None, key=True, host='127.0.0.1:8190', nui=False):
        s.client_address = (ip, 1); s.headers = dict(hdr or {}); s.headers.setdefault('Host', host)
        if key: s.headers['X-LB-Local'] = g['BS_LOCAL_KEY']
        if nui: s._nui = True
def api(b, **kw): return g['bs_api_post'](H(**kw), b)

code = g['phone_code_new']('x')['code']
try: bs.HUB.pair('127.0.0.1', 'ZZZZ-ZZZZ', 'Brainstem laptop'); check(False, 'wrong code refused')
except bs.HubError as e: check('said no' in str(e) and not os.path.exists(bs.CONF_FILE), 'wrong code refused, nothing saved')
c = bs.HUB.pair('127.0.0.1', code, 'Brainstem laptop')
check(c['device'].startswith('q') and c['hub'] == 'HUB-TEST', 'pairing (v2, hub MAC checked)')
c = bs.conf_load(); c['port'] = TEST_PORT; bs.conf_save(c); did = c['device']
check(os.path.isfile(os.path.join(tmp, 'Keys', 'brainstem_local.key')) and len(g['BS_LOCAL_KEY']) == 64, 'hub made its local key in Keys')
dev = g['phone_data']()['devices'][did]
check(dev['name'] == 'Brainstem laptop' and 'key' not in dev and dev.get('pub'), 'hub keeps only the public key')
h = bs.HUB.call('bs_hello')
check(h['device'] == 'Brainstem laptop' and h['can_approve'] is False and h['pin_set'] is False, 'signed hello + encrypted call; look only at first')
o = bs.HUB.call('bs_overview')
check(o['waiting'] == 5 and o['waiting_kinds'] == {'room': 2, 'task': 2, 'change': 1}, 'overview counts what waits')
check(o['status']['gpus'][0]['temp'] is None and o['nodes'][0]['gpus'] == [{'name': 'GPU-B', 'temp': 50.0, 'util': None, 'watts': None}], 'overview: only numbers from the PCs (B6)')
w = bs.HUB.call('bs_waiting')['waiting']
check(all('what' not in x and x['answers'] == [] for x in w) and all(x.get('h') for x in w), 'look-only device sees no bodies (M1)')
r = bs.HUB.call('bs_answer', {'kind': 'room', 'id': 'a1', 'h': w[0]['h'], 'answer': 'once'})
check('may look but not answer' in r['error'] and RT['asks']['a1']['answer'] is None, 'answer refused before approve')
check(any('REFUSED an answer' in str(x) for x in LOG), 'refused attempt logged (M5)')
r = bs.HUB.call('bs_room_tools', {'room': 'demo', 'on': True})
check('error' in r and ROOM['tools'] is False, 'Tools switch refused before approve')

# local API (B3, B4)
for kw, why in ((dict(ip='100.1.2.3'), 'another address'), (dict(hdr={'Origin': 'http://evil'}), 'a web page (Origin)'),
                (dict(hdr={'Sec-Fetch-Site': 'same-origin'}), 'a web page (Sec-Fetch-Site)'), (dict(host='evil.example:8190'), 'a rebound name (Host)'),
                (dict(key=False), 'no local key'), (dict(nui=True), 'a Neuron relay')):
    try: api({'device': did, 'approve': True}, **kw); check(False, why)
    except PermissionError: pass
    try: g['bs_api_get'](H(**kw), {}); check(False, why + ' GET')
    except PermissionError: check(True, 'local API refuses %s (POST and GET)' % why)
d0 = g['phone_data'](); d0['devices']['p1'] = {'name': 'old phone', 'key': 'x'}; d0['devices']['q9'] = {'name': 'gone', 'v': 2, 'pub': 'AA', 'revoked': True}
save_json(g['PHONE_FILE'], d0)
for bad in ('p1', 'q9'):
    try: api({'device': bad, 'approve': True}); check(False, 'v1/revoked')
    except ValueError: pass
check(True, 'a v1 or revoked device cannot be put on the approve list')
check(api({'device': did, 'approve': True})['approve'] is True and g['CFG']['brainstem_approve'][did] == g['bs_fp'](dev), 'approve list holds the key fingerprint')
check(len([x for x in g['bs_api_get'](H(), {})['devices'] if x['approve']]) == 1, 'local API lists the device as approved')

w = bs.HUB.call('bs_waiting')['waiting']; W = {x['kind'] + x['id']: x for x in w}
check(W['rooma1']['what'].endswith('Jump.cs') and W['rooma1']['answers'] == ['once', 'deny'], 'approver sees bodies; "session" hidden by default')
check(W['taskt3']['cut'] is True and W['taskt3']['answers'] == ['deny'], 'a cut item can only be refused')
r = bs.HUB.call('bs_answer', {'kind': 'room', 'id': 'a1', 'h': W['rooma1']['h'], 'answer': 'once'})
check('No approve PIN is set' in r['error'], 'no PIN set = nothing approved remotely (B1)')
check(api({'action': 'pin', 'pin': '482916'})['pin_set'] is True, 'PIN set through the local API')
r = bs.HUB.call('bs_answer', {'kind': 'room', 'id': 'a1', 'h': W['rooma1']['h'], 'answer': 'once'})
check('Type your approve PIN' in r['error'] and RT['asks']['a1']['answer'] is None, 'Allow without the PIN refused')
r = bs.HUB.call('bs_answer', {'kind': 'room', 'id': 'a1', 'h': W['rooma1']['h'], 'answer': 'session', 'pin': '482916'})
check('session' in r['error'] and RT['asks']['a1']['answer'] is None, '"session" refused remotely by default')
r = bs.HUB.call('bs_answer', {'kind': 'room', 'id': 'a1', 'h': 'f' * 32, 'answer': 'once', 'pin': '482916'})
check('changed since you looked' in r['error'] and RT['asks']['a1']['answer'] is None, 'wrong digest refused (B2)')
r = bs.HUB.call('bs_answer', {'kind': 'room', 'id': 'a1', 'answer': 'once'})
check('changed since you looked' in r['error'], 'missing digest refused (B2)')
RT['asks']['a1']['what'] += ' && del *'                         # the same id now names something else
r = bs.HUB.call('bs_answer', {'kind': 'room', 'id': 'a1', 'h': W['rooma1']['h'], 'answer': 'once', 'pin': '482916'})
check('changed since you looked' in r['error'] and RT['asks']['a1']['answer'] is None, 'a changed ask under the same id is refused (B2)')
RT['asks']['a1']['what'] = RT['asks']['a1']['what'][:-len(' && del *')]
r = bs.HUB.call('bs_answer', {'kind': 'room', 'id': 'a1', 'h': W['rooma1']['h'], 'answer': 'once', 'pin': '482916'})
check(r.get('message') == 'Allowed once.' and RT['asks']['a1']['answer'] == 'once' and RT['asks']['a1']['ev'].is_set(), 'room ask allowed once with PIN + digest: the seat is released')
r = bs.HUB.call('bs_answer', {'kind': 'room', 'id': 'a1', 'h': W['rooma1']['h'], 'answer': 'deny'})
check('no longer waiting' in r['error'], 'a second answer to the same ask is refused')
r = bs.HUB.call('bs_answer', {'kind': 'task', 'id': 't1', 'h': W['taskt1']['h'], 'answer': 'allow'})
check(TASKS[0]['status'] == 'approved', 'agent task allowed without retyping the PIN (unlocked 10 min)')
r = bs.HUB.call('bs_answer', {'kind': 'change', 'id': 't2/1', 'h': W['changet2/1']['h'], 'answer': 'apply'})
check(TASKS[1]['proposals'][0]['state'] == 'applied', 'coder change applied on the hub')
r = bs.HUB.call('bs_answer', {'kind': 'task', 'id': 't3', 'h': W['taskt3']['h'], 'answer': 'allow'})
check('error' in r and TASKS[2]['status'] == 'proposed', 'a cut task cannot be allowed remotely')
RT['asks']['a3'] = new_ask('a3', 'Bash', 'y' * 2000)                # 90x cuts what a seat runs at 2000: treat it as cut (Fable R1)
w3 = {x['id']: x for x in bs.HUB.call('bs_waiting')['waiting']}['a3']
r = bs.HUB.call('bs_answer', {'kind': 'room', 'id': 'a3', 'h': w3['h'], 'answer': 'once'})
check(w3['cut'] is True and w3['answers'] == ['deny'] and 'error' in r and RT['asks']['a3']['answer'] is None, 'a 2000-character room ask can only be refused')
del RT['asks']['a3']
r = bs.HUB.call('bs_answer', {'kind': 'task', 'id': 't1', 'answer': 'rm -rf'})
check(r['error'] == 'Unknown answer.', 'unknown answer refused')
check(any('brainstem Brainstem laptop answered room a1: once' in str(x) for x in LOG), 'answers logged with the device name')
check(bs.HUB.call('bs_answer', 'not a dict').get('error'), 'bad args answered with an error, not a crash (M4)')

# Tools (B1, M2)
r = bs.HUB.call('bs_room_tools', {'room': 'demo', 'on': True, 'pin': '482916'})
check('off' in r['error'] and ROOM['tools'] is False, 'Tools ON from away refused by default')
api({'action': 'tools_on', 'on': True})
r = bs.HUB.call('bs_room_tools', {'room': 'nope', 'on': True})
check(r['error'] == 'No such Board Room.', 'unknown room refused (no new rooms from away)')
ROOM['workdir'] = os.path.join(tmp, 'Keys')
r = bs.HUB.call('bs_room_tools', {'room': 'demo', 'on': True})
check('only from the hub' in r['error'] and ROOM['tools'] is False, 'Tools ON refused for a Local-Brain folder')
ROOM['workdir'] = r'D:\Projects\Demo'
r = bs.HUB.call('bs_room_tools', {'room': 'demo', 'on': True})
check(ROOM['tools'] is True, 'Tools ON once the hub allows it')
r = bs.HUB.call('bs_room_tools', {'room': 'demo', 'on': False})
check(ROOM['tools'] is False, 'Tools OFF')

# wrong PINs: 5 take the right away
g['BS']['unlock'].clear()
for i in range(4):
    r = bs.HUB.call('bs_answer', {'kind': 'room', 'id': 'a2', 'h': W['rooma2']['h'], 'answer': 'once', 'pin': '000000'})
check('Wrong PIN (4 of 5' in r['error'], 'wrong PINs counted')
r = bs.HUB.call('bs_answer', {'kind': 'room', 'id': 'a2', 'h': W['rooma2']['h'], 'answer': 'once', 'pin': '000000'})
check('no longer answer' in r['error'] and did not in g['CFG']['brainstem_approve'] and RT['asks']['a2']['answer'] is None, '5 wrong PINs remove the approve right')
api({'device': did, 'approve': True})

# key fingerprint (B3)
d0 = g['phone_data'](); real = d0['devices'][did]['pub']; d0['devices'][did]['pub'] = base64.b64encode(b'\x04' + b'\x01' * 64).decode(); save_json(g['PHONE_FILE'], d0)
check(g['bs_may_approve'](did) is False, 'an approve entry whose key changed is refused')
d0['devices'][did]['pub'] = real; save_json(g['PHONE_FILE'], d0)

# look-only away (B5): 88's door checks PHONE_CHANGES before phone_op
g['phone_where'] = lambda ip: 'tailscale'; g['phone_away_mode'] = lambda: 'tailscale'
d0 = g['phone_data'](); d0['devices'][did]['look_only'] = True; save_json(g['PHONE_FILE'], d0)
r = bs.HUB.call('bs_answer', {'kind': 'room', 'id': 'a2', 'h': W['rooma2']['h'], 'answer': 'deny'})
check('look-only' in r['error'] and RT['asks']['a2']['answer'] is None, 'look-only device away from home is refused bs_answer')
r = bs.HUB.call('bs_room_tools', {'room': 'demo', 'on': False})
check('look-only' in r['error'], 'look-only device away from home is refused bs_room_tools')
check('waiting' in bs.HUB.call('bs_waiting'), 'look-only device away can still look')
g['phone_where'] = lambda ip: 'home'

check(bs.HUB.call('nonsense_op') == {'error': 'unknown request'}, 'unknown ops fall through to the phone door (refused)')
# replay and tampering
ses = bs.HUB.ses; n = ses['ctr'] + 1; ses['ctr'] = n + 5
sealed = bs.aead_seal(ses['c2s'], bs.lb2_nonce(n), json.dumps({'op': 'bs_hello', 'args': {}}).encode(), ses['sid'].encode())
body = {'sid': ses['sid'], 'n': n, 'c': base64.b64encode(sealed).decode()}
url = 'http://127.0.0.1:%d/lb2' % TEST_PORT
st1, _ = _orig(url, body, 5); st2, _ = _orig(url, body, 5)
check(st1 == 200 and st2 == 401, 'a replayed request is refused')
check(_orig(url, dict(body, n=n + 1), 5)[0] == 401, 'a request with a changed counter is refused')
sealed2 = bs.aead_seal(ses['c2s'], bs.lb2_nonce(n + 2), json.dumps({'op': 'bs_hello', 'args': {}}).encode(), ses['sid'].encode())
check(_orig(url, {'sid': ses['sid'], 'n': n + 2, 'c': base64.b64encode(bytes([sealed2[0] ^ 1]) + sealed2[1:]).decode()}, 5)[0] == 401, 'a request with a changed byte is refused')
# revoke
d0 = g['phone_data'](); d0['devices'][did]['revoked'] = True; save_json(g['PHONE_FILE'], d0)
try: bs.HUB.call('bs_hello'); check(False, 'revoked')
except bs.HubError as e: check('revoked' in str(e), 'revoke cuts Brainstem off')
g['bs_prune'](); check(did not in g['CFG']['brainstem_approve'], 'a revoked device drops off the approve list')
print('\nALL %d CHECKS PASSED' % ok)

# Phone hub-side tests (worktree code, temp folders): pairing without the code on the wire (A50), raw names (A52), old app still
# pairs, wrong MAC refused, hello replay key (A65), address order (A58), v1 door off (A51).
import os, sys, json, time, base64, socket
HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.environ.get('LB_WT') or os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
sys.path.insert(0, os.path.join(WT, 'Tools', 'tests', 'stack-fixes'))
import lbtest
lbtest.PANEL = os.path.join(WT, 'Panel')
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
def raises(fn, word=''):
    try: fn(); return False
    except Exception as e: return word.lower() in str(e).lower()
ns = lbtest.load()
ns['phone_where'] = lambda ip: 'home'
ns['rlog_remote'] = lambda m: None
def phone_key():
    k, H = ns['ecdh_new'](); return base64.b64encode(ns['p256_raw'](H)).decode()
def new_code(): return ns['phone_code_new']('Pixel')['code'].replace('-', '')
# A50: the next app sends no code, only the MAC
code = new_code(); pub = phone_key(); nm = 'Galaxy S23+'
r = ns['phone_pair2']({'name': nm, 'pub': pub, 'mac': ns['_pair_mac'](code, 'lb2-pair', nm, pub)}, '192.168.1.50')
ok('A50: pairs with no code on the wire (hub finds it by the MAC)', r.get('device', '').startswith('q'))
ok('A52: a name with + pairs (stored cleaned)', ns['phone_data']()['devices'][r['device']]['name'] == 'Galaxy S23')
ok('the code is used up', code not in ns['PHONE']['codes'])
# app 2.7.0 still sends the code (and MACs the raw name)
code = new_code(); pub = phone_key(); nm = 'Pixel 8 (work)'
r = ns['phone_pair2']({'code': code, 'name': nm, 'pub': pub, 'mac': ns['_pair_mac'](code, 'lb2-pair', nm, pub)}, '192.168.1.51')
ok('the current app (sends the code) still pairs, also with ( ) in the name', r.get('device'))
# wrong MAC, unknown code
code = new_code(); pub = phone_key()
ok('a wrong MAC is refused', raises(lambda: ns['phone_pair2']({'name': 'x', 'pub': pub, 'mac': '00' * 32}, '192.168.1.52'), 'wrong or too old'))
ok('a MAC made with another code is refused', raises(lambda: ns['phone_pair2']({'name': 'x', 'pub': pub, 'mac': ns['_pair_mac']('ZZZZ9999', 'lb2-pair', 'x', pub)}, '192.168.1.52'), 'wrong'))
# A58: home first, Docker 172 after, Tailscale last
orig = socket.getaddrinfo
socket.getaddrinfo = lambda *a, **k: [(0, 0, 0, '', (ip, 0)) for ip in ('100.64.0.10', '172.25.80.1', '192.168.1.134', '10.0.0.5', '127.0.0.1')]
try: order = ns['hub_addresses']()
finally: socket.getaddrinfo = orig
ok('A58: address order 192.168 / 10 / 172 / Tailscale', order == ['192.168.1.134', '10.0.0.5', '172.25.80.1', '100.64.0.10'], order)
# A51: v1 off by default
ok('A51: the old v1 pairing is off unless phone_v1 is set', not ns['CFG'].get('phone_v1', False))
# A65: source check
src = open(os.path.join(WT, 'Panel', 'parts', '88_phone.py'), encoding='utf-8').read()
ok('A65: replay key is the signed content, not the signature bytes', "hashlib.sha256(t1.encode('utf-8')).hexdigest()" in src)
print('\n%d/%d passed' % (sum(R), len(R)))

# t_pin_lockout.py - Dec 1 2026 security check: wrong workspace PINs are counted in user_bind (node door, Neuron windows,
# panel, phone), not only on /api/login, so the owner PIN can't be guessed through the node door. Panel parts in a throw-away
# root (lbtest); no network.
#   python Tools\tests\security-nov26\t_pin_lockout.py
import json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'stack-fixes'))
from lbtest import load
ok = bad = 0
def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1; print('  ok   ' + name)
    else: bad += 1; print('  FAIL ' + name + ('  (' + str(extra)[:300] + ')' if extra else ''))

ns = load()
H = ns['pin_hash']
users = {ns['OWNER_ID']: {'name': 'Owner', 'owner': True, 'salt': 's1', 'pin': H('482913', 's1')},
         'kid': {'name': 'Kid', 'salt': 's2', 'pin': H('1111', 's2')}}
ns['save_json'](ns['USERS_FILE'], users)
TL, bind = ns['USER_TL'], ns['user_bind']

def try_bind(caller, uid, pin):
    TL.caller = caller
    try: bind(uid, pin); return 'ok'
    except PermissionError as e: return 'locked' if 'Too many' in str(e) else 'wrong'

print('== one helper PC guessing the owner PIN (node door: caller = that PC)')
r = [try_bind('192.168.1.40', '', '%04d' % i) for i in range(6)]
check('5 wrong, then locked', r[:5] == ['wrong'] * 5 and r[5] == 'locked', r)
check('locked caller is refused even with the right PIN', try_bind('192.168.1.40', '', '482913') == 'locked')
check('another PC is not locked by it', try_bind('192.168.1.41', '', '482913') == 'ok')
check('this PC (127.0.0.1) is never locked', all(try_bind('127.0.0.1', '', '0000') == 'wrong' for _ in range(8)) and try_bind('127.0.0.1', '', '482913') == 'ok')
check('another account is not locked by it', try_bind('192.168.1.40', 'kid', '1111') == 'ok')
check('Guest needs no PIN and is never locked', try_bind('192.168.1.40', 'guest', '') == 'ok')

print('== many PCs together (20 wrong per account)')
ns['PIN_FAILS'].clear()
for i in range(20): try_bind('10.0.0.%d' % (i // 4), '', '9%03d' % i)        # 4 tries each, so no single PC hits 5
check('after 20 wrong from 5 PCs, a fresh PC is locked too', try_bind('10.0.9.9', '', '482913') == 'locked')
check('this PC still gets in', try_bind('127.0.0.1', '', '482913') == 'ok')

print('== lockout runs out; a right PIN clears that caller\'s count')
ns['PIN_FAILS'].clear()
for _ in range(5): try_bind('192.168.1.50', '', '0000')
for k in list(ns['PIN_FAILS']): ns['PIN_FAILS'][k][1] = time.time() - 1 if ns['PIN_FAILS'][k][1] else 0
check('after the 15 min the right PIN works', try_bind('192.168.1.50', '', '482913') == 'ok')
for _ in range(4): try_bind('192.168.1.51', '', '0000')
try_bind('192.168.1.51', '', '482913')
check('4 wrong + right resets: 4 more wrong do not lock', [try_bind('192.168.1.51', '', '0000') for _ in range(4)] == ['wrong'] * 4)

print('== LAN sign-in shares the count')
ns['PIN_FAILS'].clear(); ns['LAN_FAILS'].clear()
for i in range(5): try_bind('192.168.1.60', '', '%04d' % i)                 # guessed through the node door first
h = ns['Handler'].__new__(ns['Handler']); got = {}
h.client_address = ('192.168.1.60', 5); h.body = lambda: {'pin': '482913'}
h.send = lambda code, body=None, *a, **k: got.update(code=code, body=body)
h.lan_login()
check('LAN sign-in from that PC is refused while locked', got.get('code') == 429, got)
ns['PIN_FAILS'].clear(); ns['LAN_FAILS'].clear()
for i in range(5):
    h.body = lambda: {'pin': '0000'}; h.lan_login()
check('5 wrong LAN sign-ins lock the node door too (right PIN refused)', try_bind('192.168.1.60', '', '482913') == 'locked', ns['PIN_FAILS'])
print('\n%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)

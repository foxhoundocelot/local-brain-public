"""Tests for the kiosk remote (Panel/parts/88r_kiosk_remote.py) with a stub panel namespace. No network.
   python Tools\\tests\\kiosk_remote\\t_kiosk_remote.py"""
import base64, hashlib, hmac, io, json, os, random, re, sys, tempfile, threading, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
PART = os.path.join(REPO, 'Panel', 'parts', '88r_kiosk_remote.py')


def load(tmp):
    routes, door, scripts, log = {}, {}, [], []
    def load_json(p, d):
        try:
            with open(p, encoding='utf-8') as f: return json.load(f)
        except (OSError, ValueError): return d
    def save_json(p, d):
        with open(p, 'w', encoding='utf-8') as f: json.dump(d, f)
    devices = {'k1': {'name': 'Wall', 'view_only': True}, 'p1': {'name': 'Phone'}, 'k2': {'name': 'Old', 'view_only': True, 'revoked': True}}
    PANEL = {'cmds': {}, 'seen': {}}
    sent = []
    def panel_cmd(did, cmd, args):
        sent.append((did, cmd, args)); PANEL['cmds'].setdefault(did, []).append({'cmd': cmd, 'args': args}); return {'message': 'queued %s' % cmd}
    def panel_poll(did, a):
        PANEL['seen'][did] = {'t': time.time(), 'app': '2.7.45', 'page': 'status'}; return {'cmds': PANEL['cmds'].pop(did, []), 'every_s': 15}
    def phone_op(did, op, a):
        assert op == 'sensors'; return {'pcs': [{'id': 'hub', 'name': 'DELL', 'online': True}, {'id': 'z440', 'name': 'Z440', 'online': False}]}
    ns = dict(__name__='panel', os=os, re=re, json=json, time=time, threading=threading, base64=base64, hashlib=hashlib, hmac=hmac, random=random,
              J=os.path.join, PANEL_DIR=tmp, HERE=os.path.join(REPO, 'Panel'), CFG={'nodes_on': True}, NODE_PORT=8191,
              load_json=load_json, save_json=save_json, plog=log.append, rlog_remote=log.append, hub_name=lambda: 'HUB',
              hub_addresses=lambda: ['100.64.0.17', '192.168.1.134'], qr_svg=lambda t: '<svg>%s</svg>' % t,
              phone_data=lambda: {'devices': devices}, PANEL=PANEL, PHONE_LOCK=threading.Lock(), panel_cmd=panel_cmd, panel_poll=panel_poll,
              phone_op=phone_op, ext_route=lambda m, p, f: routes.__setitem__((m, p), f), ext_door_route=lambda m, p, f: door.__setitem__((m, p), f),
              ext_page_script=scripts.append)
    with open(PART, encoding='utf-8') as f: exec(compile(f.read(), PART, 'exec'), ns)
    ns.update(_routes=routes, _door=door, _scripts=scripts, _log=log, _sent=sent, _devices=devices)
    return ns


class FakeDoor:
    """enough of NodeDoor for the routes: send(), send_response/header/end_headers, rfile, wfile, headers, client_address"""
    def __init__(self, ip, body=None, headers=None):
        raw = json.dumps(body).encode() if body is not None else b''
        self.client_address = (ip, 5555); self.rfile = io.BytesIO(raw); self.wfile = io.BytesIO()
        self.headers = dict({'Content-Length': str(len(raw))}, **(headers or {})); self.code = None; self.out = None; self.hdrs = {}
    def send(self, code, body): self.code, self.out = code, body
    def send_response(self, c): self.code = c
    def send_header(self, k, v): self.hdrs[k] = v
    def end_headers(self): pass


class KioskRemote(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.ns = load(self.tmp.name)
        self.get = self.ns['_door'][('GET', '/neuron/x/kremote')]; self.post = self.ns['_door'][('POST', '/neuron/x/kremote')]
    def tearDown(self): self.tmp.cleanup()
    def call(self, body, ip='192.168.1.50', tok=None):
        h = FakeDoor(ip, body, {'X-KR-Token': tok} if tok else {}); self.post(h); return h.code, h.out
    def pair(self):
        c = self.ns['kr_code_new']('Tab')
        code, out = self.call({'action': 'pair', 'code': c['code'], 'name': 'My tablet'})
        self.assertEqual(code, 200, out); return out['token']

    def test_code_and_link(self):
        c = self.ns['kr_code_new']('')
        self.assertRegex(c['code'], r'^[A-Z2-9]{4}-[A-Z2-9]{4}$')
        self.assertTrue(c['url'].startswith('http://192.168.1.134:8191/neuron/x/kremote'))       # LAN address, never the 100.x one
        self.assertIn('?pair=', c['link']); self.assertIn('<svg>', c['qr'])

    def test_pair_once_and_token_hash_only(self):
        c = self.ns['kr_code_new']('Tab')
        code, out = self.call({'action': 'pair', 'code': c['code'].lower(), 'name': 'My <b>tablet</b>'})
        self.assertEqual(code, 200); tok = out['token']
        saved = open(os.path.join(self.tmp.name, 'kiosk-remote.json')).read()
        self.assertNotIn(tok, saved); self.assertIn(hashlib.sha256(tok.encode()).hexdigest(), saved)
        self.assertIn('My btablet', saved)                                                       # name cleaned
        code, out = self.call({'action': 'pair', 'code': c['code']}); self.assertEqual(code, 403)  # a code works once

    def test_wrong_codes_lock_out(self):
        for _ in range(5): self.assertEqual(self.call({'action': 'pair', 'code': 'AAAA-AAAA'})[0], 403)
        c = self.ns['kr_code_new']('')
        code, out = self.call({'action': 'pair', 'code': c['code']}); self.assertEqual(code, 403); self.assertIn('Too many', out['error'])

    def test_home_network_only(self):
        for ip in ('100.64.0.18', '8.8.8.8', '169.254.1.1'):
            h = FakeDoor(ip); self.get(h); self.assertEqual(h.code, 403, ip)
            c = self.ns['kr_code_new']('')
            self.assertEqual(self.call({'action': 'pair', 'code': c['code']}, ip=ip)[0], 403, ip)
        h = FakeDoor('192.168.1.50'); self.get(h); self.assertEqual(h.code, 200)
        self.assertIn('frame-ancestors', h.hdrs['Content-Security-Policy'])
        self.assertIn(b'Kiosk Remote', h.wfile.getvalue())

    def test_needs_token(self):
        code, out = self.call({'action': 'state'}); self.assertEqual(code, 401); self.assertTrue(out['pair'])
        code, out = self.call({'action': 'state'}, tok='nope'); self.assertEqual(code, 401)

    def test_state_lists_only_live_panels(self):
        tok = self.pair()
        code, st = self.call({'action': 'state'}, tok=tok)
        self.assertEqual(code, 200); self.assertEqual([b['id'] for b in st['boards']], ['k1'])
        self.assertEqual(st['me'], 'My tablet'); self.assertEqual(st['night'], 'auto')

    def test_commands(self):
        tok = self.pair(); ns = self.ns
        self.assertEqual(self.call({'action': 'cmd', 'board': 'k1', 'cmd': 'screen_off'}, tok=tok)[0], 200)
        self.assertEqual(ns['_sent'][-1], ('k1', 'screen_off', {}))
        self.assertEqual(self.call({'action': 'cmd', 'board': 'k1', 'cmd': 'page', 'args': {'page': 'queue'}}, tok=tok)[0], 200)
        self.assertEqual(self.call({'action': 'cmd', 'board': 'k1', 'cmd': 'page', 'args': {'page': 'settings'}}, tok=tok)[0], 400)
        self.assertEqual(self.call({'action': 'cmd', 'board': 'p1', 'cmd': 'reload'}, tok=tok)[0], 400)      # a phone is no panel
        self.assertEqual(self.call({'action': 'cmd', 'board': 'k2', 'cmd': 'reload'}, tok=tok)[0], 400)      # revoked
        self.assertEqual(self.call({'action': 'cmd', 'board': 'k1', 'cmd': 'shell'}, tok=tok)[0], 400)
        for c in ('hush', 'dismiss'):
            self.assertEqual(self.call({'action': 'cmd', 'board': 'k1', 'cmd': c}, tok=tok)[0], 200)
        self.assertEqual([x['cmd'] for x in ns['PANEL']['cmds']['k1']][-2:], ['hush', 'dismiss'])

    def test_tabs(self):
        tok = self.pair()
        bad = self.call({'action': 'tab_save', 'tab': {'name': 'Empty'}}, tok=tok); self.assertEqual(bad[0], 400)
        code, r = self.call({'action': 'tab_save', 'tab': {'name': 'Render <farm>', 'pcs': ['z440', '../x', 5], 'blocks': ['Glia jobs', '<img>'], 'gpu': 1}}, tok=tok)
        self.assertEqual(code, 200, r); t = r['tab']
        self.assertEqual(t['name'], 'Render farm'); self.assertEqual(t['pcs'], ['z440']); self.assertEqual(t['blocks'], ['Glia jobs', 'img']); self.assertTrue(t['gpu'])
        self.assertRegex(t['id'], r'^t[0-9a-f]{8}$')
        # show it: tab command needs a real tab, and replaces a waiting page command
        self.assertEqual(self.call({'action': 'cmd', 'board': 'k1', 'cmd': 'tab', 'args': {'id': 'tdeadbeef'}}, tok=tok)[0], 400)
        self.call({'action': 'cmd', 'board': 'k1', 'cmd': 'page', 'args': {'page': 'queue'}}, tok=tok)
        self.assertEqual(self.call({'action': 'cmd', 'board': 'k1', 'cmd': 'tab', 'args': {'id': t['id']}}, tok=tok)[0], 200)
        self.assertEqual([x['cmd'] for x in self.ns['PANEL']['cmds']['k1']], ['tab'])
        # rotation keeps only real pages; deleting the tab takes it out of the rotation
        code, r = self.call({'action': 'set', 'cycle': {'secs': 3, 'pages': ['status', 'tab:' + t['id'], 'tab:nope', 'settings', 'status']}}, tok=tok)
        self.assertEqual(r['cycle'], {'secs': 10, 'pages': ['status', 'tab:' + t['id']]})
        code, r = self.call({'action': 'tab_del', 'id': t['id']}, tok=tok)
        self.assertEqual(r['tabs'], []); self.assertEqual(r['cycle']['pages'], ['status'])
        for i in range(12): self.call({'action': 'tab_save', 'tab': {'name': 'T%d' % i, 'week': True}}, tok=tok)
        self.assertEqual(self.call({'action': 'tab_save', 'tab': {'name': 'one too many', 'week': True}}, tok=tok)[0], 400)

    def test_settings_validation(self):
        tok = self.pair()
        self.assertEqual(self.call({'action': 'set', 'bright': 5}, tok=tok)[1]['bright'], 1.0)
        self.assertEqual(self.call({'action': 'set', 'bright': 0}, tok=tok)[1]['bright'], 0.03)
        self.assertEqual(self.call({'action': 'set', 'night': 'maybe'}, tok=tok)[0], 400)
        self.assertEqual(self.call({'action': 'set', 'night': 'on'}, tok=tok)[1]['night'], 'on')

    def test_poll_carries_settings_and_speeds_up(self):
        ns = self.ns
        r = ns['panel_poll']('k1', {'status': {'watch': 'tabc', 'blocks': ['Sleep', 3, 'Asset queue']}})
        self.assertEqual(r['every_s'], 15); self.assertIn('kr', r)
        self.assertEqual(ns['PANEL']['seen']['k1']['blocks'], ['Sleep', 'Asset queue']); self.assertEqual(ns['PANEL']['seen']['k1']['watch'], 'tabc')
        tok = self.pair(); self.call({'action': 'state'}, tok=tok)
        self.assertEqual(ns['panel_poll']('k1', {})['every_s'], 2)
        ns['KR']['active'] = time.time() - 200
        self.assertEqual(ns['panel_poll']('k1', {})['every_s'], 15)

    def test_pcs_for_wizard(self):
        tok = self.pair(); code, r = self.call({'action': 'pcs'}, tok=tok)
        self.assertEqual([p['id'] for p in r['pcs']], ['hub', 'z440'])

    def test_hub_card_and_revoke(self):
        tok = self.pair(); api = self.ns['_routes'][('POST', '/api/x/kiosk-remote')]
        class H:
            def __init__(s, ok): s.ok = ok
            def local_only(s): return s.ok
        with self.assertRaises(PermissionError): api(H(False), {'action': 'code'})
        st = self.ns['_routes'][('GET', '/api/x/kiosk-remote')](H(True), {})
        rid = st['remotes'][0]['id']
        api(H(True), {'action': 'revoke', 'id': rid})
        self.assertEqual(self.call({'action': 'state'}, tok=tok)[0], 401)
        self.assertIn('/x/kremote.js', self.ns['_scripts'])

    def test_bad_bodies(self):
        h = FakeDoor('192.168.1.50'); h.headers['Content-Length'] = '0'; self.post(h); self.assertEqual(h.code, 413)
        h = FakeDoor('192.168.1.50', [1, 2]); self.post(h); self.assertEqual(h.code, 400)


if __name__ == '__main__':
    unittest.main(verbosity=2)

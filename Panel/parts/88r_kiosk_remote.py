# 88r_kiosk_remote.py - Dec 9 2026: the kiosk remote. A tablet (or any browser on the home Wi-Fi) drives the wall status panel:
# which page it shows, screen on/off, brightness, night mode, page rotation, reload, app update, "close the pop-up", and the
# owner's own WATCH TABS (a page that shows only the PCs and tiles he picked, big).
# Owner's ask (Dec 9): "a panel for an android tablet i can use to control the kiosk ... matching ui ... add tabs to the kiosk".
#
# How it fits:
#  - The tablet page is served by the NODE DOOR (port 8191, already open to the home network for Neurons):
#      GET  /neuron/x/kremote          the remote page (LCARS, same look as the kiosk; old Chrome friendly)
#      POST /neuron/x/kremote          its JSON API. Every call but "pair" needs the header X-KR-Token.
#    No new port, no PIN-less panel access. Home network only (private IPv4, never Tailscale / internet).
#  - Pairing: the hub makes a one-time 8-character code (Neurons > Phone app > "Add a kiosk remote", or
#    Tools\Kiosk-Remote-Pair.bat). The tablet types it once (or scans the QR) and gets a random token, kept in its browser.
#    The hub keeps only the token's SHA-256. Revoke on the same card. 5 wrong codes from one address = 15 minutes locked.
#    The token rides in a custom header (never a cookie), so another web page cannot send commands with it (no CORS answer).
#  - Commands reach the board the same way as before: queued for the board's own encrypted 15 s poll (panel_poll, 88_phone).
#    While a remote is open the hub tells the board to poll every 2 s (every_s), so a tap shows on the wall in about 2 s.
#  - Settings (watch tabs, rotation, brightness, night override) live in Panel\kiosk-remote.json and ride on every panel_poll
#    answer as r['kr'], so a rebooted board gets them back by itself.
# What a remote can do is a FIXED list (KR_CMDS + the settings below). No free text reaches the board except tab names
# (cleaned, 30 chars), no shell, no files, no other hub API.
import ipaddress as _kr_ip

KR_FILE = J(PANEL_DIR, 'kiosk-remote.json')
KR_LOCK = threading.Lock()
KR = {'codes': {}, 'fails': {}, 'active': 0.0}            # code -> {until, name}; ip -> [n, until]; last remote call
KR_CMDS = ('reload', 'screen_on', 'screen_off', 'update', 'page', 'tab', 'hush', 'dismiss')
KR_PAGES = ('status', 'queue', 'assets')
KR_FAST_S, KR_FAST_FOR = 2, 90                              # board polls every 2 s while a remote was used in the last 90 s
KR_MAX_TABS = 12


def kr_data():
    d = load_json(KR_FILE, {})
    if not isinstance(d, dict): d = {}
    d.setdefault('remotes', {}); d.setdefault('tabs', []); d.setdefault('cycle', {'secs': 0, 'pages': []})
    d.setdefault('bright', 1.0); d.setdefault('night', 'auto')
    return d
def kr_save(d): save_json(KR_FILE, d)
def kr_public(d=None):
    """what the board gets on every poll (and the remote shows): tabs, rotation, brightness, night override"""
    d = d or kr_data()
    return {'tabs': d['tabs'], 'cycle': d['cycle'], 'bright': d['bright'], 'night': d['night']}

def kr_home(ip):
    """home network only: a private IPv4 address that is not Tailscale (100.64/10), loopback for this PC's own tests"""
    try: a = _kr_ip.ip_address(str(ip or '').split('%')[0])
    except ValueError: return False
    if a.version == 6 and a.ipv4_mapped: a = a.ipv4_mapped
    if a.is_loopback: return True
    return a.version == 4 and a.is_private and a not in _kr_ip.ip_network('100.64.0.0/10') and not a.is_link_local

def kr_code_new(name=''):
    alpha = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    code = ''.join(random.SystemRandom().choice(alpha) for _ in range(8))
    nm = re.sub(r'[^\w .\'-]', '', str(name or ''))[:40].strip() or 'Kiosk remote'
    with KR_LOCK:
        KR['codes'] = {c: v for c, v in KR['codes'].items() if v['until'] > time.time()}
        KR['codes'][code] = {'until': time.time() + 600, 'name': nm}
    lan = [a for a in hub_addresses() if not str(a).startswith('100.')]
    url = 'http://%s:%d/neuron/x/kremote' % (lan[0] if lan else '127.0.0.1', NODE_PORT)
    link = url + '?pair=' + code
    try: qr = qr_svg(link)
    except Exception: qr = ''
    return {'code': code[:4] + '-' + code[4:], 'minutes': 10, 'url': url, 'link': link, 'qr': qr, 'name': nm}

def kr_pair(code, name, ip):
    if not kr_home(ip): raise PermissionError('The kiosk remote works on the home Wi-Fi only.')
    with KR_LOCK:
        f = KR['fails'].get(ip)
        if f and f[1] > time.time(): raise PermissionError('Too many wrong codes: try again in %d min.' % (int(f[1] - time.time()) // 60 + 1))
        c = re.sub(r'[^A-Z0-9]', '', str(code or '').upper())
        v = KR['codes'].get(c)
        if not v or v['until'] < time.time():
            f = KR['fails'].get(ip) or [0, 0.0]; f[0] += 1
            if f[0] >= 5: f = [0, time.time() + 900]
            KR['fails'][ip] = f
            raise PermissionError('That code is wrong or too old: make a new one on the hub (Neurons > Phone app > Add a kiosk remote).')
        KR['codes'].pop(c, None); KR['fails'].pop(ip, None)
        tok = base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip('=')
        rid = 'r%d' % int(time.time() * 1000)
        d = kr_data()
        d['remotes'][rid] = {'name': (re.sub(r'[^\w .\'-]', '', str(name or ''))[:40].strip() or v['name']), 'hash': hashlib.sha256(tok.encode()).hexdigest(),
                             'created': time.strftime('%Y-%m-%d %H:%M'), 'last_ip': ip, 'last_used': ''}
        kr_save(d)
    rlog_remote('kiosk remote paired: %s (%s) from %s' % (d['remotes'][rid]['name'], rid, ip))
    return {'token': tok, 'id': rid, 'hub': hub_name()}

def kr_who(token, ip):
    """the remote's id for a token, or None"""
    if not token: return None
    hh = hashlib.sha256(str(token).encode()).hexdigest()
    for rid, r in kr_data()['remotes'].items():
        if hmac.compare_digest(str(r.get('hash', '')), hh):
            if r.get('last_ip') != ip or time.time() - float(r.get('last_t') or 0) > 300:
                with KR_LOCK:                                 # fresh copy under the lock: never write back an old tab list
                    d = kr_data(); x = d['remotes'].get(rid)
                    if x:
                        x['last_ip'] = ip; x['last_used'] = time.strftime('%Y-%m-%d %H:%M'); x['last_t'] = time.time()
                        try: kr_save(d)
                        except OSError: pass
            return rid
    return None

def kr_boards():
    devs = phone_data()['devices']
    out = []
    for k, v in devs.items():
        if not v.get('view_only') or v.get('revoked'): continue
        s = PANEL['seen'].get(k) or {}
        out.append({'id': k, 'name': v.get('name') or 'Status panel', 'online': bool(s.get('t')) and time.time() - s['t'] < 45,
                    'ago': int(time.time() - s['t']) if s.get('t') else None, 'app': s.get('app'), 'page': s.get('page'), 'screen': s.get('screen'),
                    'watch': s.get('watch') or '', 'blocks': s.get('blocks') or [], 'specs': s.get('specs') or '',
                    'waiting': [c['cmd'] for c in PANEL['cmds'].get(k, [])]})
    return out

_KR_ID = re.compile(r'^[A-Za-z0-9_.:-]{1,40}$')
def kr_clean_tab(t, d):
    if not isinstance(t, dict): raise ValueError('A tab is an object.')
    name = re.sub(r'[^\w .,&()\'+-]', '', str(t.get('name') or ''))[:30].strip()
    if not name: raise ValueError('Give the tab a name.')
    tid = str(t.get('id') or '')
    if not re.match(r'^t[0-9a-f]{8}$', tid): tid = 't' + os.urandom(4).hex()
    pcs = [str(x)[:40] for x in (t.get('pcs') or []) if isinstance(x, str) and _KR_ID.match(x)][:24]
    blocks = [re.sub(r'[^\w .,&()\'+:-]', '', str(x))[:40].strip() for x in (t.get('blocks') or []) if isinstance(x, str)][:30]
    blocks = [b for b in blocks if b]
    out = {'id': tid, 'name': name, 'pcs': pcs, 'blocks': blocks, 'gpu': bool(t.get('gpu')), 'week': bool(t.get('week'))}
    if not (pcs or blocks or out['gpu'] or out['week']): raise ValueError('Pick at least one PC or tile for the tab.')
    return out
def kr_clean_cycle(c, d):
    if not isinstance(c, dict): raise ValueError('Rotation is an object.')
    try: secs = int(c.get('secs') or 0)
    except (TypeError, ValueError): secs = 0
    if secs: secs = max(10, min(3600, secs))
    ids = {t['id'] for t in d['tabs']}
    pages = []
    for p in (c.get('pages') or [])[:30]:
        p = str(p)
        if p in KR_PAGES or (p.startswith('tab:') and p[4:] in ids):
            if p not in pages: pages.append(p)
    return {'secs': secs, 'pages': pages}

def kr_queue(did, cmd, args):
    """the new one-shot commands (tab, hush, dismiss) go into the same waiting list panel_cmd uses"""
    r = phone_data()['devices'].get(did)
    if not r or r.get('revoked') or not r.get('view_only'): raise RuntimeError('That is not a status panel.')
    with PHONE_LOCK:
        q = [x for x in PANEL['cmds'].get(did, []) if x['cmd'] != cmd and not (cmd in ('tab', 'page') and x['cmd'] in ('tab', 'page'))][-9:]
        q.append({'id': base64.urlsafe_b64encode(os.urandom(6)).decode(), 'cmd': cmd, 'args': args, 't': time.time()}); PANEL['cmds'][did] = q
    rlog_remote('status panel %s (%s): queued %s %s' % (r.get('name'), did, cmd, args or ''))
    return {'message': 'Sent to %s.' % r.get('name')}

def kr_api(b, rid, ip):
    a = str(b.get('action') or 'state')
    with KR_LOCK: KR['active'] = time.time()
    if a == 'state':
        d = kr_data()
        return dict(kr_public(d), boards=kr_boards(), hub=hub_name(), me=(d['remotes'].get(rid) or {}).get('name', ''), fast=KR_FAST_S, now=time.time())
    if a == 'cmd':
        did = str(b.get('board') or ''); cmd = str(b.get('cmd') or ''); args = b.get('args') if isinstance(b.get('args'), dict) else {}
        if cmd not in KR_CMDS: raise ValueError('Unknown command.')
        if did not in {x['id'] for x in kr_boards()}: raise ValueError('No such status panel.')
        if cmd == 'tab':
            tid = str(args.get('id') or '')
            if tid not in {t['id'] for t in kr_data()['tabs']}: raise ValueError('No such tab.')
            return kr_queue(did, 'tab', {'id': tid})
        if cmd in ('hush', 'dismiss'): return kr_queue(did, cmd, {})
        if cmd == 'page':
            if args.get('page') not in KR_PAGES: raise ValueError('Unknown page.')
            with PHONE_LOCK: PANEL['cmds'][did] = [x for x in PANEL['cmds'].get(did, []) if x['cmd'] != 'tab']
            return panel_cmd(did, 'page', {'page': args['page']})
        return panel_cmd(did, cmd, {})                    # reload / screen / update (88q: silent ADB install when it is on)
    with KR_LOCK:
        d = kr_data()
        if a == 'set':
            if 'bright' in b:
                try: d['bright'] = round(max(0.03, min(1.0, float(b.get('bright')))), 2)
                except (TypeError, ValueError): raise ValueError('Brightness is 0.03 to 1.')
            if 'night' in b:
                if b.get('night') not in ('auto', 'on', 'off'): raise ValueError('Night is auto, on or off.')
                d['night'] = b['night']
            if 'cycle' in b: d['cycle'] = kr_clean_cycle(b.get('cycle'), d)
            kr_save(d); return dict(kr_public(d), message='Saved: the panel takes it within a few seconds.')
        if a == 'tab_save':
            t = kr_clean_tab(b.get('tab'), d)
            i = next((k for k, x in enumerate(d['tabs']) if x['id'] == t['id']), None)
            if i is None:
                if len(d['tabs']) >= KR_MAX_TABS: raise ValueError('At most %d tabs: delete one first.' % KR_MAX_TABS)
                d['tabs'].append(t)
            else: d['tabs'][i] = t
            kr_save(d); return dict(kr_public(d), tab=t, message='Tab "%s" saved.' % t['name'])
        if a == 'tab_del':
            tid = str(b.get('id') or '')
            d['tabs'] = [x for x in d['tabs'] if x['id'] != tid]
            d['cycle']['pages'] = [p for p in d['cycle'].get('pages', []) if p != 'tab:' + tid]
            kr_save(d); return dict(kr_public(d), message='Tab deleted.')
        if a == 'tab_move':
            tid = str(b.get('id') or ''); step = -1 if b.get('dir') == 'up' else 1
            i = next((k for k, x in enumerate(d['tabs']) if x['id'] == tid), None)
            if i is not None and 0 <= i + step < len(d['tabs']):
                d['tabs'][i], d['tabs'][i + step] = d['tabs'][i + step], d['tabs'][i]; kr_save(d)
            return kr_public(d)
    if a == 'pcs':                                          # names for the tab wizard
        try: r = remote_sensors_pcs()
        except Exception: r = []
        return {'pcs': r}
    raise ValueError('Unknown request.')

def remote_sensors_pcs():
    """[{id, name, online}] for the tab wizard, from the same answer the board's dashboard uses (phone op 'sensors')"""
    r = phone_op('', 'sensors', {'points': 1})
    return [{'id': str(p.get('id')), 'name': str(p.get('name') or p.get('id')), 'online': bool(p.get('online'))} for p in (r.get('pcs') or [])]


# ---- the node door routes (home network)
KR_PAGE_FILE = J(HERE, 'ui', 'kremote.html')
def _kr_reply(h, code, body):
    h.send(code, body)
def kr_door_get(h):
    ip = h.client_address[0]
    if not kr_home(ip): return _kr_reply(h, 403, {'error': 'home network only'})
    try:
        with open(KR_PAGE_FILE, 'rb') as f: data = f.read()
    except OSError: return _kr_reply(h, 404, {'error': 'remote page missing'})
    h.send_response(200); h.send_header('Content-Type', 'text/html; charset=utf-8'); h.send_header('Content-Length', str(len(data)))
    h.send_header('Cache-Control', 'no-store'); h.send_header('X-Frame-Options', 'DENY'); h.send_header('Referrer-Policy', 'no-referrer')
    h.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'")
    h.end_headers(); h.wfile.write(data)
def kr_door_post(h):
    ip = h.client_address[0]
    if not kr_home(ip): return _kr_reply(h, 403, {'error': 'The kiosk remote works on the home Wi-Fi only.'})
    try: n = int(h.headers.get('Content-Length') or 0)
    except ValueError: n = -1
    if n <= 0 or n > 65536: return _kr_reply(h, 413, {'error': 'too big'})
    try:
        b = json.loads(h.rfile.read(n).decode('utf-8'))
        if not isinstance(b, dict): raise ValueError('not an object')
    except Exception: return _kr_reply(h, 400, {'error': 'bad request'})
    try:
        if b.get('action') == 'pair': return _kr_reply(h, 200, kr_pair(b.get('code'), b.get('name'), ip))
        rid = kr_who(h.headers.get('X-KR-Token'), ip)
        if not rid: return _kr_reply(h, 401, {'error': 'This tablet is not paired (or was revoked). Make a code on the hub: Neurons > Phone app > Add a kiosk remote.', 'pair': True})
        return _kr_reply(h, 200, kr_api(b, rid, ip))
    except PermissionError as e: return _kr_reply(h, 403, {'error': str(e)[:300]})
    except (ValueError, RuntimeError) as e: return _kr_reply(h, 400, {'error': str(e)[:300]})
    except Exception as e:
        plog('kiosk remote error: %r' % e); return _kr_reply(h, 500, {'error': 'hub error'})
ext_door_route('GET', '/neuron/x/kremote', kr_door_get)
ext_door_route('POST', '/neuron/x/kremote', kr_door_post)


# ---- the board side: settings + fast polling ride on panel_poll; what the board reports (watch tab, its tile names) is kept
_KR_PREV_POLL = panel_poll
def panel_poll(did, a):
    r = _KR_PREV_POLL(did, a)
    st = a.get('status') if isinstance(a.get('status'), dict) else {}
    seen = PANEL['seen'].get(did)
    if seen is not None:
        seen['watch'] = str(st.get('watch') or '')[:40]
        bl = st.get('blocks') if isinstance(st.get('blocks'), list) else []
        seen['blocks'] = [str(x)[:40] for x in bl if isinstance(x, str)][:40]
    try: r['kr'] = kr_public()
    except Exception as e: plog('kiosk remote: settings for the board failed: %r' % e)
    if time.time() - KR['active'] < KR_FAST_FOR: r['every_s'] = KR_FAST_S
    return r


# ---- the hub's own page: "Add a kiosk remote" + the paired remotes (Neurons > Phone app card, ui\x_kremote.js)
def kr_hub_api(h, b):
    if not h.local_only(): raise PermissionError('Only on the hub.')
    a = str(b.get('action') or '')
    if a == 'code': return kr_code_new(b.get('name'))
    if a == 'revoke':
        with KR_LOCK:
            d = kr_data(); r = d['remotes'].pop(str(b.get('id') or ''), None); kr_save(d)
        rlog_remote('kiosk remote revoked: %s' % ((r or {}).get('name')))
        return dict(kr_hub_state(), message='%s can no longer control the panel.' % (r or {}).get('name', 'That remote'))
    return kr_hub_state()
def kr_hub_state():
    d = kr_data()
    return {'remotes': [{'id': k, 'name': v.get('name'), 'created': v.get('created'), 'last_used': v.get('last_used'), 'last_ip': v.get('last_ip')}
                        for k, v in d['remotes'].items()], 'tabs': d['tabs'], 'door_on': bool(CFG.get('nodes_on')), 'port': NODE_PORT}
ext_route('GET', '/api/x/kiosk-remote', lambda h, q: kr_hub_state())
ext_route('POST', '/api/x/kiosk-remote', kr_hub_api)
ext_route('GET', '/x/kremote.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_kremote.js')))
ext_page_script('/x/kremote.js')

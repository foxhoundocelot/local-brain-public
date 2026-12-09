# 94sc_screens.py - Screens: Parsec-style remote desktop for the cluster PCs (Dec 9 2026, thread "Build remote desktop into
# Local-Brain"). Loads after 94b_brainstem.py (it adds phone ops the same way).
#
# What it is: tap a PC on the Screens tab (panel, phone app or Brainstem), and that PC's screen opens live in a browser
# window, with mouse, keyboard, touch and gamepads. Nothing is written from scratch:
#   - Sunshine (free, GPL-3) runs on each Neuron PC and encodes the screen on THAT PC's own card (NVENC / QuickSync / AMD,
#     CPU if there is no card). Set up once per PC with Neuron\Screens-Setup-This-PC.bat (Neuron's screens.py talks to it).
#   - moonlight-web-stream (free, GPL-3, version pinned in Panel\screens-pins.json) runs HERE on the hub as the "gateway":
#     it acts as a Moonlight client for every PC and passes the stream on to the browser over WebRTC. It never decodes or
#     re-encodes video, so it uses CPU only. Installed by Tools\Screens-Setup.bat into C:\LocalAI\Screens\gateway\.
#   - This part: the gateway's keeper, the Screens door, tickets, pairing, the log, the kill switch, the tab and phone ops.
#
# Security (never open to the internet):
#   - The gateway listens on 127.0.0.1 only. It trusts ONE login header whose NAME is a 32-byte random secret kept in
#     Keys\screens.json, so a program or model on this PC that can reach 127.0.0.1 still can't drive it. Its own sign-in page
#     and admin pages are never reachable from outside (the door refuses them). No public STUN / TURN servers.
#   - The Screens door (port PORT+4, 8194 normally) is the only way in. It answers only home-network (10/8, 172.16/12,
#     192.168/16) and Tailscale (100.64/10) addresses, never anything else, even if a router port were forwarded.
#     It needs a session cookie that only a one-use ticket (60 s) can make, and the cookie works only from the address that
#     used the ticket. Tickets come from: the panel (its own front door: this PC or a signed-in PC), or the phone door's
#     encrypted, signed link (phone app, Brainstem) for devices the owner allowed on the hub (Tools\Screens-Setup.bat).
#   - Pairing a PC is a SIGNED Neuron command (kind 'screens', same key and replay rules as run_ps). A PC pairs only with
#     the hub's gateway, and Sunshine's own web page on each PC answers only that PC itself (127.0.0.1).
#   - The hub's OWN screen: shared like any other PC (Owner, Dec 9: "use the Dell", the GTX 1660 issue goes away with his
#     migration). One switch, CFG screens_hub_screen (Screens tab), takes it out again; sc_hub_blocked() checks it everywhere.
#   - Stop all: closes every stream at once (panel, kiosk, phone, Tools\Screens-Setup.bat). Every session is logged to
#     Logs\screens.log and the panel log; the PC itself shows a "someone is viewing this screen" notice.
import ipaddress as _sc_ip, socket as _sc_sock, ssl as _sc_ssl, secrets as _sc_secrets
SC_VERSION = '1.0'
SC_DIR = J(ROOT, 'Screens')
SC_GW_DIR = J(SC_DIR, 'gateway')
SC_KEY_FILE = J(ROOT, 'Keys', 'screens.json')
SC_TLS_DIR = J(ROOT, 'Keys', 'screens-tls')
SC_LOG_FILE = J(LOGS, 'screens.log')
SC_PINS_FILE = J(PANEL_DIR, 'screens-pins.json')
SC_DOOR_PORT = PORT + 4                          # plain http: this PC (a secure page anyway) and the home network
SC_GW_PORT = PORT + 5                            # the gateway, 127.0.0.1 only
SC_TLS_PORT = PORT + 6                           # https with Tailscale's own certificate for the hub's MagicDNS name (only if made)
SC_RTC_PORTS = (40100, 40160)                     # UDP for WebRTC media (Tools\Screens-Setup.bat opens them to home + Tailscale)
SC_TICKET_S = 60
SC_SESSION_MAX_S = 8 * 3600
SC_IDLE_S = 30 * 60
SC_HEAD_MAX = 32768
SC_USER = 'lb-hub'
CFG.setdefault('screens_on', False)               # the whole feature; off in a fresh install (public build too)
CFG.setdefault('screens_hub_screen', True)         # the hub's own screen is offered too (False = never, refused in code)
CFG.setdefault('screens_hosts', {})               # node id -> {host_id, app_id, addr, name, paired_at}
if not isinstance(CFG.get('screens_devices'), dict): CFG['screens_devices'] = {}      # phone / Brainstem id -> key fingerprint
SC_PRIVATE = [_sc_ip.ip_network(n) for n in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '100.64.0.0/10', '127.0.0.0/8')]
SC = {'lock': threading.RLock(), 'tickets': {}, 'sessions': {}, 'socks': set(), 'door': None, 'door_tls': None, 'door_err': '', 'tls': False, 'tls_host': '',
      'gw': None, 'gw_err': '', 'gw_restarts': [], 'beats': {}, 'setup': {}, 'started': False}


# ---------------------------------------------------------------- small helpers
def sc_log(line):
    msg = 'screens: ' + str(line)
    plog(msg)
    try:
        os.makedirs(LOGS, exist_ok=True)
        with open(SC_LOG_FILE, 'a', encoding='utf-8') as f: f.write('%s  %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), line))
    except OSError: pass


def sc_keys():
    """Keys\\screens.json: {header, admin_pw, local}. Made once; never sent anywhere, never shown."""
    try:
        k = load_json(SC_KEY_FILE, {}) or {}
        if all(len(str(k.get(x) or '')) >= 32 for x in ('header', 'admin_pw', 'local')): return k
    except Exception: k = {}
    k = {'header': 'X-LB-' + os.urandom(16).hex(), 'admin_pw': _sc_secrets.token_urlsafe(32), 'local': os.urandom(32).hex()}
    try:
        os.makedirs(os.path.dirname(SC_KEY_FILE), exist_ok=True); save_json(SC_KEY_FILE, k)
    except OSError as e: plog('screens: could not write %s (%s)' % (SC_KEY_FILE, e))
    return k
SC_KEYS = sc_keys()


def sc_ip_ok(ip):
    """home network, Tailscale or this PC; nothing else (not even with a forwarded router port)"""
    try: a = _sc_ip.ip_address(str(ip or '').split('%')[0])
    except ValueError: return False
    if getattr(a, 'ipv4_mapped', None): a = a.ipv4_mapped
    if a.version == 6: return a.is_loopback
    return any(a in n for n in SC_PRIVATE)


def sc_is_hub(nid, live=None):
    """the hub's own PC (its Neuron runs on this same machine)"""
    live = live if live is not None else (NODES.get(nid) or {})
    name = str((live.get('beat') or {}).get('name') or '').upper()
    if name and name == (socket.gethostname() or '').upper(): return True
    ip = str(live.get('ip') or '')
    if ip.startswith('127.') or ip == '::1': return True
    try: return bool(ip) and ip in (hub_addresses() or [])
    except Exception: return False


def sc_hub_blocked(nid, live=None):
    """True when this is the hub's own PC and the owner switched its screen off (Screens tab)"""
    return (not CFG.get('screens_hub_screen', True)) and sc_is_hub(nid, live)


def sc_beat_clean(s):
    if not isinstance(s, dict): return None
    st = s.get('sunshine') if s.get('sunshine') in ('missing', 'installed', 'running', 'ready', 'off', 'error') else 'error'
    return {'v': re.sub(r'[^\w.-]', '', str(s.get('v') or ''))[:12], 'sunshine': st, 'version': re.sub(r'[^\w.+-]', '', str(s.get('version') or ''))[:30],
            'firewall': s.get('firewall') if s.get('firewall') in ('locked', 'open', 'unknown') else 'unknown',
            'note': re.sub(r'[\x00-\x1f]', ' ', str(s.get('note') or ''))[:200], 'os': 'linux' if s.get('os') == 'linux' else 'windows'}


_node_beat_before_screens = node_beat
def node_beat(ip, b):
    """keeps the 'screens' part of each heartbeat (node_clean drops fields it does not know)"""
    try:
        nid = str((b or {}).get('id') or '')
        if re.match(r'^[\w-]{4,64}$', nid):
            c = sc_beat_clean((b or {}).get('screens'))
            with SC['lock']:
                if c: SC['beats'][nid] = dict(c, t=time.time())
                else: SC['beats'].pop(nid, None)
    except Exception as e: plog('screens: heartbeat part skipped (%r)' % e)
    return _node_beat_before_screens(ip, b)


# ---------------------------------------------------------------- the PCs
def sc_pcs():
    """every accepted Neuron with what Screens can do on it, in plain words"""
    out = []
    with NODE_LOCK: items = [(nid, dict(live)) for nid, live in NODES.items()]
    saved = nodes_saved()
    hosts = CFG.get('screens_hosts') or {}
    for nid, live in items:
        if not (saved.get(nid) or {}).get('approved'): continue
        beat = live.get('beat') or {}
        on = node_online(live)
        sb = SC['beats'].get(nid)
        h = hosts.get(nid) or {}
        hub = sc_is_hub(nid, live)
        if hub and not CFG.get('screens_hub_screen', True): state, say = 'hub', 'This is the hub itself. Sharing its screen is switched off (Screens tab).'
        elif not on: state, say = 'offline', 'Offline.'
        elif not sb: state, say = 'old', 'Needs the Neuron update with Screens (it comes by itself when the PC is idle).'
        elif sb['sunshine'] == 'off': state, say = 'off', 'Screens is switched off on this PC (neuron.ini: screens = no).'
        elif sb['sunshine'] == 'missing': state, say = 'setup', 'Not set up yet: on that PC, double-click Screens-Setup-This-PC.bat in the Neuron folder.'
        elif sb['sunshine'] in ('installed', 'error'): state, say = 'setup', 'Sunshine is installed but not ready: ' + (sb['note'] or 'run Screens-Setup-This-PC.bat on that PC again.')
        elif not h.get('host_id'): state, say = 'pair', 'Ready to connect: press Connect once to link it to the hub.'
        else: state, say = 'ready', 'Ready.'
        viewers = sum(1 for s in SC['sessions'].values() if s['nid'] == nid)
        out.append({'id': nid, 'name': node_label(nid) if 'node_label' in globals() else beat.get('name', nid), 'pc': beat.get('name', ''),
                    'state': state, 'say': say, 'viewers': viewers, 'firewall': (sb or {}).get('firewall', ''), 'sunshine': (sb or {}).get('version', ''),
                    'setup': SC['setup'].get(nid), 'hub': bool(hub)})
    return sorted(out, key=lambda x: (x['state'] == 'hub', x['state'] == 'offline', x['name'].lower()))


# ---------------------------------------------------------------- the gateway (moonlight-web-stream, 127.0.0.1 only)
def sc_gw_exe():
    names = ('web-server.exe', 'moonlight-web.exe', 'web-server') if WIN else ('web-server', 'moonlight-web')
    for d, dirs, files in os.walk(SC_GW_DIR):
        if d[len(SC_GW_DIR):].count(os.sep) > 2: dirs[:] = []; continue
        for n in names:
            if n in files: return J(d, n)
    return ''


def sc_fake_gw():
    """tests only: LB_SC_FAKE_GW=<port> points the door at a fake gateway (honoured in --demo only)"""
    v = os.environ.get('LB_SC_FAKE_GW', '')
    return int(v) if DEMO and v.isdigit() else 0


def sc_gw_port(): return sc_fake_gw() or SC_GW_PORT


def sc_gw_config(exe):
    """the gateway's server\\config.json, rewritten on every start (so a hand edit can't open it up)"""
    home = os.path.dirname(exe)
    cfg = {'webrtc': {'ice_servers': [], 'port_range': {'min': SC_RTC_PORTS[0], 'max': SC_RTC_PORTS[1]}, 'include_loopback_candidates': True},
           'web_server': {'bind_address': '127.0.0.1:%d' % SC_GW_PORT, 'url_path_prefix': '', 'session_cookie_secure': False,
                          'first_login_create_admin': True, 'first_login_assign_global_hosts': True,
                          'forwarded_header': {'username_header': SC_KEYS['header'], 'auto_create_missing_user': False, 'ignore_case': False}},
           'moonlight': {'pair_device_name': 'Local-Brain'}}
    os.makedirs(J(home, 'server'), exist_ok=True)
    save_json(J(home, 'server', 'config.json'), cfg)
    return home


def sc_gw_alive():
    p = SC.get('gw')
    if sc_fake_gw(): return True
    return bool(p) and p.poll() is None


def sc_gw_start():
    with SC['lock']:
        if sc_fake_gw() or (sc_gw_alive() and SC.get('admin_ok')):
            if not SC.get('admin_ok'):
                try: sc_gw_admin_ready(); SC['admin_ok'] = True
                except Exception as e: SC['gw_err'] = 'The gateway does not let the hub in: %s' % e; return False
            return True
        if sc_gw_alive(): return True
        exe = sc_gw_exe()
        if not exe: SC['gw_err'] = 'The gateway is not installed yet: run Tools\\Screens-Setup.bat on the hub, option 1.'; return False
        now_t = time.time()
        SC['gw_restarts'] = [t for t in SC['gw_restarts'] if now_t - t < 600]
        if len(SC['gw_restarts']) >= 3: SC['gw_err'] = 'The gateway stopped 3 times in 10 minutes; not starting it again until you press Start.'; return False
        SC['gw_restarts'].append(now_t)
        try:
            home = sc_gw_config(exe)
            env = dict(os.environ, CUDA_VISIBLE_DEVICES='-1')          # it decodes nothing, but never let it near a card (GTX 1660 rule)
            logf = open(J(LOGS, 'screens-gateway.log'), 'ab')
            SC['gw'] = subprocess.Popen([exe, '--config-path', J(home, 'server', 'config.json'), 'run'], cwd=home, env=env, stdin=subprocess.DEVNULL,
                                        stdout=logf, stderr=subprocess.STDOUT, creationflags=NOWIN)
            SC['gw_err'] = ''
            sc_log('gateway started (pid %d, 127.0.0.1:%d)' % (SC['gw'].pid, SC_GW_PORT))
        except Exception as e:
            SC['gw_err'] = 'The gateway did not start: %s' % e; sc_log(SC['gw_err']); return False
    last = 'no answer'
    for _ in range(40):                                                # first start: make its one admin (lb-hub) while nobody else can reach it
        time.sleep(0.25)
        try: sc_gw_admin_ready(); SC['admin_ok'] = True; return True
        except Exception as e: last = e
    SC['gw_err'] = 'The gateway started but does not let the hub in (%s). See Logs\\screens-gateway.log.' % last
    return False


def sc_gw_stop(why=''):
    with SC['lock']:
        p = SC.get('gw'); SC['gw'] = None; SC['admin_ok'] = False
    if p and p.poll() is None:
        try:
            if WIN: subprocess.run(['taskkill', '/T', '/F', '/PID', str(p.pid)], capture_output=True, timeout=20, creationflags=NOWIN)
            else: p.terminate(); p.wait(10)
        except Exception as e: plog('screens: gateway stop: %r' % e)
        sc_log('gateway stopped%s' % (' (%s)' % why if why else ''))


def sc_gw_req(method, path, body=None, timeout=20, stream=False):
    """a call to the gateway's API as its admin (the secret header); only from this part"""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request('http://127.0.0.1:%d%s' % (sc_gw_port(), path), data=data, method=method,
                                 headers={'Content-Type': 'application/json', SC_KEYS['header']: SC_USER})
    r = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=timeout)
    if stream: return r
    with r: raw = r.read()
    try: return json.loads(raw.decode('utf-8') or 'null')
    except ValueError: return raw.decode('utf-8', 'replace')


def sc_gw_admin_ready():
    """the gateway's first sign-in makes its admin; we do it once, from here, with a password nobody else knows"""
    try: return sc_gw_req('GET', '/api/user', timeout=5)
    except urllib.error.HTTPError as e:
        if e.code not in (401, 403, 404): raise
    req = urllib.request.Request('http://127.0.0.1:%d/api/login' % sc_gw_port(), method='POST', headers={'Content-Type': 'application/json'},
                                 data=json.dumps({'name': SC_USER, 'password': SC_KEYS['admin_pw']}).encode())
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=5) as r: r.read()
    sc_log('gateway: admin %s made' % SC_USER)
    return sc_gw_req('GET', '/api/user', timeout=5)


# ---------------------------------------------------------------- signed commands to a PC's Neuron (screens.py there)
def sc_node_cmd(nid, op, args=None, wait=60):
    with NODE_LOCK:
        live = NODES.get(nid)
        if not node_online(live): raise RuntimeError('%s is offline.' % node_label(nid))
        if not nodes_saved().get(nid, {}).get('approved'): raise RuntimeError('%s is not accepted on the Neurons page.' % node_label(nid))
        b = live.get('beat') or {}
    cid = _cid('r')
    body = dict(args or {}, k='screens', cid=cid, node=str(b.get('id') or nid), exp=int(time.time()) + 300, op=str(op))
    with NODE_LOCK: NODE_CMDS.setdefault(nid, []).append({'cmd': cid, 'action': 'screens', 'args': {'signed': signed(body)}})
    t0 = time.time()
    while time.time() - t0 < wait:
        r = NODE_RUN_RESULTS.pop(cid, None)
        if r: return r
        time.sleep(0.5)
    return {'ok': False, 'pending': True, 'note': 'No answer from %s after %d s.' % (node_label(nid), wait)}


# ---------------------------------------------------------------- linking a PC (add it to the gateway + pair, once)
def _sc_setup_step(nid, step, ok=None, note=''):
    SC['setup'][nid] = {'step': step, 'ok': ok, 'note': str(note)[:300], 'at': time.strftime('%H:%M:%S'), 't': time.time()}


def sc_link(nid):
    """add the PC to the gateway, pair it (the hub sends the gateway's PIN to the PC's Sunshine, signed), find its Desktop app"""
    with NODE_LOCK: live = dict(NODES.get(nid) or {})
    if not live: raise RuntimeError('No such PC.')
    if sc_hub_blocked(nid, live): raise RuntimeError('Sharing the hub\'s own screen is switched off (Screens tab).')
    sb = SC['beats'].get(nid) or {}
    if sb.get('sunshine') != 'ready': raise RuntimeError('Sunshine is not ready on %s yet (run Screens-Setup-This-PC.bat there).' % node_label(nid))
    if not sc_gw_start(): raise RuntimeError(SC['gw_err'] or 'The gateway is not running.')
    addr = str(live.get('ip') or '')
    if not sc_ip_ok(addr): raise RuntimeError('%s is at %s, which is not a home-network or Tailscale address.' % (node_label(nid), addr))
    _sc_setup_step(nid, 'adding the PC to the gateway')
    hosts = (sc_gw_req('GET', '/api/hosts') or {}).get('hosts') or []
    host_id = None
    for h in hosts:
        try:
            d = (sc_gw_req('GET', '/api/host?host_id=%d' % int(h['host_id'])) or {}).get('host') or {}
            if d.get('address') == addr: host_id = int(h['host_id']); break
        except Exception: continue
    if host_id is None: host_id = int(((sc_gw_req('POST', '/api/host', {'address': addr, 'http_port': None}) or {}).get('host') or {})['host_id'])
    detail = (sc_gw_req('GET', '/api/host?host_id=%d' % host_id) or {}).get('host') or {}
    if detail.get('paired') != 'Paired':
        _sc_setup_step(nid, 'pairing (the hub gives %s the code, signed)' % node_label(nid))
        r = sc_gw_req('POST', '/api/pair', {'host_id': host_id}, timeout=90, stream=True)
        try:
            first = json.loads(r.readline().decode('utf-8') or 'null')
            pin = str((first or {}).get('Pin') or '') if isinstance(first, dict) else ''
            if not re.match(r'^\d{4}$', pin): raise RuntimeError('the gateway gave no pairing code (%s)' % str(first)[:80])
            res = sc_node_cmd(nid, 'pair', {'pin': pin, 'name': 'Local-Brain'}, wait=60)
            if not res.get('ok'): raise RuntimeError('%s did not take the code: %s' % (node_label(nid), res.get('note') or res.get('out') or 'no answer'))
            second = json.loads(r.readline().decode('utf-8') or 'null')
        finally: r.close()
        if not (isinstance(second, dict) and 'Paired' in second): raise RuntimeError('pairing failed (%s)' % str(second)[:80])
    _sc_setup_step(nid, 'finding the desktop')
    apps = (sc_gw_req('GET', '/api/apps?host_id=%d' % host_id) or {}).get('apps') or []
    app = next((a for a in apps if str(a.get('title', '')).lower() == 'desktop'), apps[0] if apps else None)
    if not app: raise RuntimeError('%s offers nothing to stream (its Sunshine has no "Desktop" app).' % node_label(nid))
    hosts = dict(CFG.get('screens_hosts') or {})
    hosts[nid] = {'host_id': host_id, 'app_id': int(app['app_id']), 'addr': addr, 'name': node_label(nid), 'paired_at': time.strftime('%Y-%m-%d %H:%M')}
    CFG['screens_hosts'] = hosts; save_json(CFG_FILE, CFG)
    _sc_setup_step(nid, 'linked', True)
    sc_log('%s linked (gateway host %d, app %s)' % (node_label(nid), host_id, app.get('title')))
    return hosts[nid]


def sc_forget(nid):
    h = (CFG.get('screens_hosts') or {}).get(nid)
    hosts = {k: v for k, v in (CFG.get('screens_hosts') or {}).items() if k != nid}
    CFG['screens_hosts'] = hosts; save_json(CFG_FILE, CFG)
    if h and sc_gw_alive():
        try: sc_gw_req('DELETE', '/api/host?host_id=%d' % int(h['host_id']))
        except Exception as e: plog('screens: forget %s: %r' % (nid, e))
    try: sc_node_cmd(nid, 'unpair_all', wait=20)
    except Exception: pass
    sc_end(nid=nid, why='PC forgotten')
    sc_log('%s forgotten (unpaired)' % node_label(nid))


# ---------------------------------------------------------------- tickets and sessions
def sc_open(nid, who, where, link_wait=True):
    """a one-use ticket for one PC; returns how to open it (the caller adds its own address for the hub).
    link_wait=False (phone / Brainstem, whose calls time out after 25 s): a PC that still has to be linked is linked in the
    background and the caller is told to try again in a moment."""
    if not CFG.get('screens_on'): raise RuntimeError('Screens is switched off (panel: Screens tab, or Tools\\Screens-Setup.bat).')
    with NODE_LOCK: live = dict(NODES.get(nid) or {})
    if not live: raise RuntimeError('No such PC.')
    if sc_hub_blocked(nid, live): raise RuntimeError('Sharing the hub\'s own screen is switched off (Screens tab).')
    if not node_online(live): raise RuntimeError('%s is offline.' % node_label(nid))
    if not sc_door_up(): raise RuntimeError(SC['door_err'] or 'The Screens door is not open.')
    h = (CFG.get('screens_hosts') or {}).get(nid)
    if not h or h.get('addr') != live.get('ip'):                       # first time, or the PC got a new address
        if not link_wait:
            cur = SC['setup'].get(nid) or {}
            if not (cur.get('ok') is None and time.time() - cur.get('t', 0) < 120):        # not already linking
                def work():
                    try: sc_link(nid)
                    except Exception as e: _sc_setup_step(nid, 'stopped', False, e); sc_log('link %s failed: %s' % (nid, e))
                _sc_setup_step(nid, 'starting'); threading.Thread(target=work, daemon=True).start()
            raise RuntimeError('Linking %s to the hub for the first time: try again in about 20 seconds.' % node_label(nid))
        h = sc_link(nid)
    if not sc_gw_start(): raise RuntimeError(SC['gw_err'] or 'The gateway is not running.')
    tok = _sc_secrets.token_urlsafe(32)
    with SC['lock']:
        t = time.time()
        for k in [k for k, v in SC['tickets'].items() if v['exp'] < t]: SC['tickets'].pop(k, None)
        SC['tickets'][tok] = {'nid': nid, 'host_id': int(h['host_id']), 'app_id': int(h['app_id']), 'who': str(who)[:60], 'where': str(where)[:30], 'exp': t + SC_TICKET_S}
    sc_log('ticket for %s made for %s (%s)' % (node_label(nid), who, where))
    return {'port': SC_DOOR_PORT, 'tls_port': SC_TLS_PORT if SC['tls'] else None, 'tls_host': SC['tls_host'] if SC['tls'] else '',
            'path': '/lb-open?t=' + tok, 'pc': node_label(nid)}


def sc_end(sid=None, nid=None, why=''):
    with SC['lock']:
        gone = [k for k, s in SC['sessions'].items() if (sid is None or k == sid) and (nid is None or s['nid'] == nid)]
        for k in gone: SC['sessions'].pop(k, None)
        socks = [x for x in SC['socks'] if x[0] in gone]
    for _sid, s in socks:
        try: s.close()
        except OSError: pass
    for k in gone: sc_log('session %s ended%s' % (k[:6], ' (%s)' % why if why else ''))
    return len(gone)


def sc_stop_all(why='Stop all pressed'):
    """the kill switch: every session and ticket gone, every stream cut (the gateway restarts, which drops WebRTC too)"""
    with SC['lock']: SC['tickets'].clear()
    n = sc_end(why=why)
    with SC['lock']:
        socks = list(SC['socks']); SC['socks'].clear()
    for _sid, s in socks:
        try: s.close()
        except OSError: pass
    if sc_gw_alive() and not sc_fake_gw():
        sc_gw_stop('stop all')
        SC['gw_restarts'] = []
        if CFG.get('screens_on'): threading.Thread(target=sc_gw_start, daemon=True).start()
    sc_log('STOP ALL: %d session(s) ended (%s)' % (n, why))
    return n


def sc_session_sum():
    t = time.time()
    with SC['lock']:
        return [{'id': k[:6], 'pc': node_label(s['nid']), 'who': s['who'], 'where': s['where'], 'from': s['ip'],
                 'mins': int((t - s['at']) // 60), 'live': any(x[0] == k for x in SC['socks'])} for k, s in SC['sessions'].items()]


def sc_prune():
    t = time.time(); gone = []
    with SC['lock']:
        for k in [k for k, v in SC['tickets'].items() if v['exp'] < t]: SC['tickets'].pop(k, None)
        for k, s in list(SC['sessions'].items()):
            busy = any(x[0] == k for x in SC['socks'])
            if t - s['at'] > SC_SESSION_MAX_S or (not busy and t - s['last'] > SC_IDLE_S): gone.append(k)
    for k in gone: sc_end(sid=k, why='idle or 8-hour limit')


# ---------------------------------------------------------------- the Screens door (a small checked reverse proxy)
_SC_PATH_OK = re.compile(r'^/[A-Za-z0-9._~/-]*$')
def sc_path_ok(target):
    """only plain paths go through: no %-encoding, no '..', no '//', no backslash or ';' (Codex review 2); the query
    after '?' is passed as is but may not hold a line break"""
    p, _, q = str(target or '').partition('?')
    if not _SC_PATH_OK.match(p) or '//' in p or '/../' in p + '/' or '/./' in p + '/': return False
    return not any(c in q for c in '\r\n\x00 ')


def sc_deny(method, path):
    """gateway pages a viewer must never reach: sign-in, users, roles, adding / pairing PCs, the admin page.
    The door only calls this after sc_path_ok, so the path here is already plain; compared lower-case anyway."""
    if not sc_path_ok(path): return True
    p = path.split('?', 1)[0].rstrip('/').lower() or '/'
    if p in ('/api/login', '/api/logout', '/api/users', '/api/roles', '/admin.html', '/admin'): return True
    if p.startswith('/api/pair') or p.startswith('/api/role') or p.startswith('/api/admin'): return True
    if p in ('/api/host', '/api/user', '/api/user/default', '/api/role/default') and method != 'GET': return True
    if p.startswith('/api/user') and method != 'GET': return True
    return False


def _sc_cookie(headers):
    for line in headers.get('cookie', []):
        for part in line.split(';'):
            k, _, v = part.strip().partition('=')
            if k == 'lbsc': return v.strip()
    return ''


def _sc_send(conn, code, text, extra=()):
    body = text.encode('utf-8') if isinstance(text, str) else text
    reason = {200: 'OK', 302: 'Found', 400: 'Bad Request', 403: 'Forbidden', 404: 'Not Found', 410: 'Gone', 503: 'Service Unavailable'}.get(code, 'Error')
    head = ['HTTP/1.1 %d %s' % (code, reason), 'Content-Type: text/html; charset=utf-8', 'Content-Length: %d' % len(body), 'Cache-Control: no-store',
            'Connection: close', 'X-Frame-Options: SAMEORIGIN', 'Referrer-Policy: no-referrer'] + list(extra)
    try: conn.sendall(('\r\n'.join(head) + '\r\n\r\n').encode('latin-1') + body)
    except OSError: pass


def _sc_page(title, msg):
    return ('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Screens</title>'
            '<body style="background:#000;color:#ddd;font:17px Segoe UI,sans-serif;display:flex;min-height:90vh;align-items:center;justify-content:center">'
            '<div style="max-width:420px;border:1px solid #444;border-radius:10px;padding:22px"><h2 style="color:#f90;margin-top:0">%s</h2><p>%s</p></div>' % (title, msg))


def _sc_read_head(conn):
    buf = b''
    while b'\r\n\r\n' not in buf:
        chunk = conn.recv(4096)
        if not chunk: return None, b''
        buf += chunk
        if len(buf) > SC_HEAD_MAX: return None, b''
    head, rest = buf.split(b'\r\n\r\n', 1)
    return head.decode('latin-1'), rest


def _sc_pipe(src, dst):
    try:
        while True:
            d = src.recv(65536)
            if not d: break
            dst.sendall(d)
    except OSError: pass
    finally:
        for s in (src, dst):
            try: s.shutdown(_sc_sock.SHUT_RDWR)
            except OSError: pass


def sc_door_handle(conn, addr, tls=False):
    ip = addr[0]
    try:
        conn.settimeout(30)
        if not sc_ip_ok(ip):                                       # never anything outside home + Tailscale
            sc_probe_log(ip, 'outside address'); return
        if tls:
            try: conn = SC['tls_ctx'].wrap_socket(conn, server_side=True)
            except (OSError, _sc_ssl.SSLError): return
        head, rest = _sc_read_head(conn)
        if not head: return
        lines = head.split('\r\n')
        try: method, target, ver = lines[0].split(' ', 2)
        except ValueError: return _sc_send(conn, 400, _sc_page('Screens', 'Bad request.'))
        hdrs = {}
        for ln in lines[1:]:
            k, _, v = ln.partition(':')
            hdrs.setdefault(k.strip().lower(), []).append(v.strip())
        if not CFG.get('screens_on'): return _sc_send(conn, 403, _sc_page('Screens is off', 'Switch it on in Local-Brain (Screens tab).'))
        path = target.split('?', 1)[0]
        if path == '/lb-open':
            q = urllib.parse.parse_qs(target.split('?', 1)[1] if '?' in target else '')
            tok = (q.get('t') or [''])[0]
            with SC['lock']:
                tk = SC['tickets'].pop(tok, None) if tok else None
            if tk and sc_hub_blocked(tk['nid']): tk = None              # hub screen switched off after the ticket was made (Codex review 4)
            if not tk or tk['exp'] < time.time():
                sc_probe_log(ip, 'used or old ticket')
                return _sc_send(conn, 410, _sc_page('That link was used already', 'Each Screens link works once, for one minute. Go back and press Connect again.'))
            sid = _sc_secrets.token_urlsafe(32)
            t = time.time()
            with SC['lock']: SC['sessions'][sid] = dict(tk, ip=ip, at=t, last=t)
            sc_log('session %s: %s on %s from %s (%s)' % (sid[:6], tk['who'], node_label(tk['nid']), ip, tk['where']))
            threading.Thread(target=_sc_notice, args=(tk['nid'], tk['who'], tk['where']), daemon=True).start()
            ck = 'lbsc=%s; Path=/; HttpOnly; SameSite=Strict; Max-Age=%d%s' % (sid, SC_SESSION_MAX_S, '; Secure' if tls else '')
            return _sc_send(conn, 302, '', ['Location: /stream.html?hostId=%d&appId=%d' % (tk['host_id'], tk['app_id']), 'Set-Cookie: ' + ck])
        sid = _sc_cookie(hdrs)
        with SC['lock']:
            s = SC['sessions'].get(sid) if sid else None
            if s and s['ip'] != ip: s = None
            if s: s['last'] = time.time()
        if not s:
            return _sc_send(conn, 403, _sc_page('Open Screens from Local-Brain', 'Use the Screens tab in Local-Brain, the phone app or Brainstem, and press Connect.'))
        if not target.startswith('/') or sc_deny(method.upper(), target):
            sc_probe_log(ip, 'blocked %s %s' % (method, path[:60])); return _sc_send(conn, 403, _sc_page('Screens', 'Not allowed.'))
        te = ','.join(hdrs.get('transfer-encoding', [])).lower()
        if te and te != 'identity': return _sc_send(conn, 400, _sc_page('Screens', 'Not supported.'))
        upgrade = 'websocket' in ','.join(hdrs.get('upgrade', [])).lower()
        cls = [x.strip() for v in hdrs.get('content-length', []) for x in v.split(',')]
        if len(cls) > 1 or (cls and not cls[0].isdigit()):                 # duplicate / odd lengths: refused (Codex review 3)
            return _sc_send(conn, 400, _sc_page('Screens', 'Bad request.'))
        clen = int(cls[0]) if cls else 0
        if clen < 0 or clen > 4 * 1048576: return _sc_send(conn, 400, _sc_page('Screens', 'Too big.'))
        # rebuild the request: never pass on cookies, auth or anything that looks like the secret header; add our own
        drop = {'cookie', 'authorization', 'host', 'connection', 'proxy-connection', 'keep-alive', 'te', 'trailer', SC_KEYS['header'].lower(), 'origin', 'referer'}
        named = {x.strip().lower() for v in hdrs.get('connection', []) for x in v.split(',') if x.strip()}
        if 'content-length' in named or 'host' in named or any(n.startswith('sec-websocket') for n in named):
            return _sc_send(conn, 400, _sc_page('Screens', 'Bad request.'))     # would change where the body ends: refused (Codex re-check 3)
        drop |= {n for n in named if n != 'upgrade'}                          # the rest of what the client named as hop-by-hop
        if upgrade: drop.discard('upgrade')
        out = ['%s %s HTTP/1.1' % (method, target), 'Host: 127.0.0.1:%d' % sc_gw_port()]
        for ln in lines[1:]:
            k = ln.partition(':')[0].strip().lower()
            if k in drop or k.startswith('x-forwarded') or k.startswith('x-lb-') or k.startswith('proxy-'): continue
            out.append(ln)
        if 'origin' in hdrs: out.append('Origin: http://127.0.0.1:%d' % sc_gw_port())
        out.append('%s: %s' % (SC_KEYS['header'], SC_USER))
        out.append('Connection: Upgrade' if upgrade else 'Connection: close')
        body = rest[:clen] if not upgrade else rest
        try:
            back = _sc_sock.create_connection(('127.0.0.1', sc_gw_port()), timeout=10)
        except OSError:
            return _sc_send(conn, 503, _sc_page('Screens', 'The gateway is not answering. Try again in a few seconds.'))
        try:
            back.sendall(('\r\n'.join(out) + '\r\n\r\n').encode('latin-1') + body)
            if not upgrade:
                left = clen - len(body)
                while left > 0:
                    d = conn.recv(min(65536, left))
                    if not d: break
                    back.sendall(d); left -= len(d)
            conn.settimeout(None); back.settimeout(None)
            key = (sid, conn)
            with SC['lock']:
                if sid not in SC['sessions']: return
                SC['socks'].add(key)
            try:
                if upgrade:
                    t1 = threading.Thread(target=_sc_pipe, args=(conn, back), daemon=True); t1.start()
                    _sc_pipe(back, conn); t1.join(5)
                else: _sc_pipe(back, conn)                         # the answer; the client's extra bytes (if any) are never sent
            finally:
                with SC['lock']:
                    SC['socks'].discard(key)
                    if sid in SC['sessions']: SC['sessions'][sid]['last'] = time.time()
        finally:
            try: back.close()
            except OSError: pass
    except Exception as e:
        plog('screens door: %r' % e)
    finally:
        try: conn.close()
        except OSError: pass


_SC_PROBES = {}
def sc_probe_log(ip, why):
    k = (ip, why); t = time.time()
    if t - _SC_PROBES.get(k, 0) > 60:
        _SC_PROBES[k] = t; sc_log('door refused %s: %s' % (ip, why))


def sc_door_up():
    return SC['door'] is not None


def _sc_listen(port):
    srv = _sc_sock.socket(_sc_sock.AF_INET, _sc_sock.SOCK_STREAM)
    if not WIN: srv.setsockopt(_sc_sock.SOL_SOCKET, _sc_sock.SO_REUSEADDR, 1)
    srv.bind(('0.0.0.0', port)); srv.listen(64)
    return srv


def _sc_accept_loop(srv, key, tls):
    while SC[key] is srv:
        try: c, a = srv.accept()
        except OSError: break
        threading.Thread(target=sc_door_handle, args=(c, a, tls), daemon=True).start()


def sc_door_start():
    """the plain door (8194) always; the https door (8196) too when Tools\\Screens-Setup.bat made a Tailscale certificate"""
    with SC['lock']:
        if SC['door'] is not None: return True
        try: srv = _sc_listen(SC_DOOR_PORT)
        except OSError as e:
            SC['door_err'] = 'The Screens door (port %d) could not open: %s' % (SC_DOOR_PORT, e); sc_log(SC['door_err']); return False
        SC['door'] = srv; SC['door_err'] = ''
        cert, key, hostf = J(SC_TLS_DIR, 'cert.pem'), J(SC_TLS_DIR, 'key.pem'), J(SC_TLS_DIR, 'host.txt')
        SC['tls'] = False; SC['tls_host'] = ''; tsrv = None
        if os.path.isfile(cert) and os.path.isfile(key):
            try:
                ctx = _sc_ssl.SSLContext(_sc_ssl.PROTOCOL_TLS_SERVER); ctx.minimum_version = _sc_ssl.TLSVersion.TLSv1_2
                ctx.load_cert_chain(cert, key); SC['tls_ctx'] = ctx
                host = re.sub(r'[^A-Za-z0-9.-]', '', open(hostf, encoding='utf-8').read().strip())[:120] if os.path.isfile(hostf) else ''
                tsrv = _sc_listen(SC_TLS_PORT)
                SC['door_tls'] = tsrv; SC['tls'] = True; SC['tls_host'] = host
            except Exception as e: sc_log('https door not opened (%s); plain http only' % e)
    threading.Thread(target=_sc_accept_loop, args=(srv, 'door', False), daemon=True, name='screens-door').start()
    if tsrv: threading.Thread(target=_sc_accept_loop, args=(tsrv, 'door_tls', True), daemon=True, name='screens-door-tls').start()
    sc_log('door open on port %d%s (home network + Tailscale only)' % (SC_DOOR_PORT, ', https on %d for %s' % (SC_TLS_PORT, SC['tls_host'] or '?') if tsrv else ''))
    return True


def sc_door_stop():
    with SC['lock']:
        srvs = [SC['door'], SC['door_tls']]; SC['door'] = None; SC['door_tls'] = None; SC['tls'] = False
    for srv in srvs:
        if srv:
            try: srv.shutdown(_sc_sock.SHUT_RDWR)            # wakes the accept() that waits on it (Linux keeps it listening otherwise)
            except OSError: pass
            try: srv.close()
            except OSError: pass
    if any(srvs): sc_log('door closed')


def _sc_notice(nid, who, where):
    try: sc_node_cmd(nid, 'notice', {'text': '%s is viewing this screen (from %s) through Local-Brain Screens.' % (who, where)}, wait=20)
    except Exception: pass


def sc_switch(on):
    CFG['screens_on'] = bool(on); save_json(CFG_FILE, CFG)
    if on:
        sc_door_start(); threading.Thread(target=sc_gw_start, daemon=True).start()
    else:
        sc_stop_all('Screens switched off'); sc_door_stop(); sc_gw_stop('switched off')
    sc_log('Screens switched %s' % ('ON' if on else 'off'))


def sc_loop():
    if CFG.get('screens_on'):
        sc_door_start()
        sc_gw_start()
    while True:
        time.sleep(10)
        try:
            sc_prune()
            if CFG.get('screens_on'):
                if not sc_door_up(): sc_door_start()
                if not sc_gw_alive() and sc_gw_exe(): sc_gw_start()
        except Exception as e: plog('screens loop: %r' % e)


def sc_busy():
    return ['Screens: %s on %s (%s)' % (s['who'], s['pc'], s['where']) for s in sc_session_sum() if s['live']]


# ---------------------------------------------------------------- phone app + Brainstem (the phone door's encrypted link)
def sc_dev_fp(rec): return hashlib.sha256(str((rec or {}).get('pub') or '').encode('utf-8')).hexdigest()
def sc_dev_may(did):
    rec = phone_data()['devices'].get(did) or {}
    if not did or not rec or rec.get('v') != 2 or rec.get('revoked') or rec.get('view_only') or not rec.get('pub'): return False
    want = (CFG.get('screens_devices') or {}).get(did)
    return bool(want) and hmac.compare_digest(str(want), sc_dev_fp(rec))


def sc_state(for_dev=None):
    return {'on': bool(CFG.get('screens_on')), 'hub_screen': bool(CFG.get('screens_hub_screen', True)), 'version': SC_VERSION, 'door': sc_door_up(), 'door_port': SC_DOOR_PORT,
            'tls_port': SC_TLS_PORT if SC['tls'] else None, 'tls_host': SC['tls_host'] if SC['tls'] else '',
            'door_err': SC['door_err'], 'gateway': {'installed': bool(sc_gw_exe()) or bool(sc_fake_gw()), 'running': sc_gw_alive(), 'error': SC['gw_err']},
            'pcs': sc_pcs(), 'sessions': sc_session_sum(), 'can_open': True if for_dev is None else sc_dev_may(for_dev)}


_phone_op_before_screens = phone_op
def phone_op(did, op, a):
    if op in ('sc_list', 'sc_open'):
        try:
            if op == 'sc_list':
                st = sc_state(did)
                return {'on': st['on'], 'can_open': st['can_open'], 'port': st['door_port'], 'tls_port': st['tls_port'], 'tls_host': st['tls_host'],
                        'pcs': [{k: p[k] for k in ('id', 'name', 'state', 'say', 'viewers')} for p in st['pcs']]}
            if not sc_dev_may(did):
                return {'error': 'This device may not open Screens. On the hub: Tools\\Screens-Setup.bat > Allow a phone or laptop.'}
            name = str((phone_data()['devices'].get(did) or {}).get('name') or 'phone')[:40]
            return sc_open(str((a or {}).get('node') or '')[:64], name, 'phone/Brainstem', link_wait=False)
        except Exception as e:
            return {'error': str(e)[:300]}
    return _phone_op_before_screens(did, op, a)


PHONE_CHANGES = tuple(PHONE_CHANGES) + ('sc_open',)      # a look-only device away from home can't open a screen


# ---------------------------------------------------------------- the panel (its own front door) and the local admin program
def _sc_api_get(h, q):
    return sc_state()


def _sc_api_post(h, b):
    b = b if isinstance(b, dict) else {}
    act = str(b.get('action') or '')
    nid = str(b.get('node') or '')[:64]
    if act in ('on', 'off'): sc_switch(act == 'on'); return {'ok': True, 'on': CFG['screens_on']}
    if act in ('hub_on', 'hub_off'):
        CFG['screens_hub_screen'] = (act == 'hub_on'); save_json(CFG_FILE, CFG)
        sc_log('the hub\'s own screen: %s (panel)' % ('offered' if act == 'hub_on' else 'switched off'))
        if act == 'hub_off':                                                # end any open view of the hub right away
            with SC['lock']:                                                 # and void its unused tickets (Codex review 4)
                for tok in [k for k, tk in SC['tickets'].items() if sc_is_hub(tk['nid'])]: SC['tickets'].pop(tok, None)
            for tid, ss in list(SC['sessions'].items()):
                if sc_is_hub(ss['nid']): sc_end(tid, why='the hub\'s screen was switched off')
        return {'ok': True, 'hub_screen': CFG['screens_hub_screen']}
    if act == 'open':
        r = sc_open(nid, 'owner', 'panel' if _is_loop(h.client_address[0]) else 'panel at %s' % h.client_address[0])
        return dict(r, ok=True)
    if act == 'link':
        _sc_setup_step(nid, 'starting')
        def work():
            try: sc_link(nid)
            except Exception as e: _sc_setup_step(nid, 'stopped', False, e); sc_log('link %s failed: %s' % (nid, e))
        threading.Thread(target=work, daemon=True).start()
        return {'ok': True, 'message': 'Linking it now (about 10 seconds).'}
    if act == 'forget': sc_forget(nid); return {'ok': True}
    if act == 'end': return {'ok': True, 'ended': sc_end(nid=nid or None, why='ended from the panel')}
    if act == 'stop_all': return {'ok': True, 'ended': sc_stop_all('Stop all on the panel'), 'message': 'Every screen is closed.'}
    if act == 'gw_start': SC['gw_restarts'] = []; ok = sc_gw_start(); return {'ok': ok, 'message': 'Gateway running.' if ok else SC['gw_err']}
    if act == 'gw_stop': sc_stop_all('gateway stopped on the panel'); sc_gw_stop('panel'); return {'ok': True}
    raise ValueError('Unknown action.')


def _sc_local_program(h):
    port = h.server.server_address[1] if getattr(h, 'server', None) else PORT
    host = str(h.headers.get('Host') or '').lower()
    return (_is_loop(h.client_address[0]) and not getattr(h, '_nui', None) and h.headers.get('Origin') is None
            and h.headers.get('Sec-Fetch-Site') is None and host in ('127.0.0.1:%d' % port, 'localhost:%d' % port)
            and hmac.compare_digest(str(h.headers.get('X-LB-Local') or '').encode(), SC_KEYS['local'].encode()))


def _sc_admin_get(h, q):
    if not _sc_local_program(h): raise PermissionError('Only Tools\\Screens-Setup.bat on this PC can read this.')
    return {'on': bool(CFG.get('screens_on')), 'gateway': sc_state()['gateway'], 'tls': SC['tls'], 'tls_host': SC['tls_host'], 'door_port': SC_DOOR_PORT,
            'tls_port': SC_TLS_PORT, 'gw_dir': SC_GW_DIR, 'tls_dir': SC_TLS_DIR, 'rtc_ports': list(SC_RTC_PORTS),
            'devices': [{'id': k, 'name': v.get('name', ''), 'allowed': sc_dev_may(k), 'last_used': v.get('last_used', '')}
                        for k, v in sorted(phone_data()['devices'].items()) if v.get('v') == 2 and not v.get('revoked') and not v.get('view_only')]}


def _sc_admin_post(h, b):
    if not _sc_local_program(h): raise PermissionError('Only Tools\\Screens-Setup.bat on this PC can change this.')
    b = b if isinstance(b, dict) else {}; act = b.get('action')
    if act == 'allow':
        did = str(b.get('device') or '')[:40]; rec = phone_data()['devices'].get(did) or {}
        if not rec or rec.get('v') != 2 or rec.get('revoked') or rec.get('view_only') or not rec.get('pub'): raise ValueError('No such paired phone or laptop.')
        allow = {k: v for k, v in (CFG.get('screens_devices') or {}).items() if k != did}
        if b.get('allow') is True: allow[did] = sc_dev_fp(rec)
        CFG['screens_devices'] = allow; save_json(CFG_FILE, CFG)
        sc_log('%s %s open Screens (set on the hub)' % (rec.get('name') or did, 'MAY now' if did in allow else 'may no longer'))
        return {'ok': True, 'allowed': did in allow}
    if act in ('on', 'off'): sc_switch(act == 'on'); return {'ok': True, 'on': CFG['screens_on']}
    if act == 'stop_all': return {'ok': True, 'ended': sc_stop_all('Stop all from Tools\\Screens-Setup.bat')}
    if act == 'restart':                                           # after a gateway install / a new HTTPS certificate
        sc_stop_all('restart for new files'); sc_gw_stop('restart'); sc_door_stop(); SC['gw_restarts'] = []
        if CFG.get('screens_on'): sc_door_start(); sc_gw_start()
        return {'ok': True, 'gateway': sc_gw_alive(), 'tls': SC['tls'], 'error': SC['gw_err'] or SC['door_err']}
    raise ValueError('Unknown action.')


ext_route('GET', '/api/x/screens', _sc_api_get)
ext_route('POST', '/api/x/screens', _sc_api_post)
ext_route('GET', '/api/x/screens/admin', _sc_admin_get)
ext_route('POST', '/api/x/screens/admin', _sc_admin_post)
ext_route('GET', '/x/screens.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_screens.js')))
ext_page_script('/x/screens.js')
ext_busy_check(sc_busy)
ext_background(sc_loop)

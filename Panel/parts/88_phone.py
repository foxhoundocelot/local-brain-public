# ----------------------------------------------------------------------------- the phone app's door (no VPS needed)
# Port PORT+3 (8193 normally), OFF until the owner turns on "Phone app" (Neurons page). A phone pairs ONCE on the home Wi-Fi:
# the hub shows an 8-character code (10 minutes), the app sends it, and the hub hands the phone its own 256-bit key. From then
# on every request and every answer is ENCRYPTED and AUTHENTICATED with that key (ChaCha20-Poly1305, RFC 8439), carries a
# time and a one-time id (no replays), and names the device. Nothing else is accepted on this port. So the phone can reach
# the hub from outside the house through a forwarded router port, or through Tailscale, without a VPS and without TLS
# certificates: someone in between sees only noise, and cannot make a request the hub will take.
# What the phone can do: the same short list as the remote door (status, queue, recent assets, chat). Never: settings, keys,
# files, the task runner, services.
import struct as _st
PHONE_PORT = PORT + 3
PHONE_FILE = J(PANEL_DIR, 'phone.json')            # {'devices': {id: {name, key (base64), created, last_used, last_ip, day, today}}}
PHONE = {'srv': None, 'error': '', 'codes': {}, 'seen': {}, 'fails': {}, 'sessions': {}, 'hellos': {}}
# F11-S (v2, "lb2"): the rebuilt app makes its OWN key inside the phone's security chip (behind fingerprint / PIN) and gives
# the hub only the public half at pairing. Every session starts with a signed handshake (phone: ECDSA P-256, hub: its RSA
# key that the phone pinned) and fresh ECDH keys, then ChaCha20-Poly1305 with a counter. Old v1 phones keep working, but
# only on the home network, and the Neurons page asks for them to be paired again.
PHONE_SESSION_S = 1800
def site_set(path, value):
    """site_set('phone.away', 'tailscale'): sets one key in site.json and saves it"""
    v = SITE; ks = path.split('.')
    for k in ks[:-1]:
        if not isinstance(v.get(k), dict): v[k] = {}
        v = v[k]
    v[ks[-1]] = value; site_save()
PHONE_LOCK = threading.RLock()
CFG.setdefault('phone_on', False)


# ---- ChaCha20-Poly1305 (RFC 8439), standard library only. Small messages (chat, status), so pure Python is fast enough.
def _rotl(v, c): return ((v << c) & 0xffffffff) | (v >> (32 - c))
def _qr(s, a, b, c, d):
    s[a] = (s[a] + s[b]) & 0xffffffff; s[d] = _rotl(s[d] ^ s[a], 16)
    s[c] = (s[c] + s[d]) & 0xffffffff; s[b] = _rotl(s[b] ^ s[c], 12)
    s[a] = (s[a] + s[b]) & 0xffffffff; s[d] = _rotl(s[d] ^ s[a], 8)
    s[c] = (s[c] + s[d]) & 0xffffffff; s[b] = _rotl(s[b] ^ s[c], 7)
def _cc_block(key, counter, nonce):
    st = [0x61707865, 0x3320646e, 0x79622d32, 0x6b206574] + list(_st.unpack('<8L', key)) + [counter & 0xffffffff] + list(_st.unpack('<3L', nonce))
    w = st[:]
    for _ in range(10):
        _qr(w, 0, 4, 8, 12); _qr(w, 1, 5, 9, 13); _qr(w, 2, 6, 10, 14); _qr(w, 3, 7, 11, 15)
        _qr(w, 0, 5, 10, 15); _qr(w, 1, 6, 11, 12); _qr(w, 2, 7, 8, 13); _qr(w, 3, 4, 9, 14)
    return _st.pack('<16L', *[(w[i] + st[i]) & 0xffffffff for i in range(16)])
def chacha20(key, counter, nonce, data):
    out = bytearray()
    for i in range(0, len(data), 64):
        ks = _cc_block(key, counter + i // 64, nonce); blk = data[i:i + 64]
        out += bytes(x ^ y for x, y in zip(blk, ks))
    return bytes(out)
def poly1305(key, msg):
    r = int.from_bytes(key[:16], 'little') & 0x0ffffffc0ffffffc0ffffffc0fffffff; s = int.from_bytes(key[16:], 'little'); p = (1 << 130) - 5; acc = 0
    for i in range(0, len(msg), 16):
        n = int.from_bytes(msg[i:i + 16] + b'\x01', 'little'); acc = ((acc + n) * r) % p
    return ((acc + s) & ((1 << 128) - 1)).to_bytes(16, 'little')
def _pad16(b): return b'\x00' * ((16 - len(b) % 16) % 16)
def aead_seal(key, nonce, plain, aad=b''):
    otk = _cc_block(key, 0, nonce)[:32]; ct = chacha20(key, 1, nonce, plain)
    mac = poly1305(otk, aad + _pad16(aad) + ct + _pad16(ct) + _st.pack('<QQ', len(aad), len(ct)))
    return ct + mac
def aead_open(key, nonce, sealed, aad=b''):
    if len(sealed) < 16: raise ValueError('too short')
    ct, tag = sealed[:-16], sealed[-16:]
    otk = _cc_block(key, 0, nonce)[:32]
    if not hmac.compare_digest(poly1305(otk, aad + _pad16(aad) + ct + _pad16(ct) + _st.pack('<QQ', len(aad), len(ct))), tag): raise ValueError('bad tag')
    return chacha20(key, 1, nonce, ct)


# ---- devices and pairing
def phone_data():
    d = load_json(PHONE_FILE, {}) or {}; d.setdefault('devices', {}); return d
def phone_code_new(name, panel=False):
    """the owner presses "Add a phone": an 8-character code, good for 10 minutes and one phone.
    panel=True (Dec 6, "Add a status panel"): the device paired with this code is VIEW-ONLY (PANEL_OPS) and may pair with a
    key that needs no screen lock. Only the hub decides this (the code's flag), never the device."""
    alpha = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    code = ''.join(random.SystemRandom().choice(alpha) for _ in range(8))
    with PHONE_LOCK:
        PHONE['codes'] = {c: v for c, v in PHONE['codes'].items() if v['until'] > time.time()}
        PHONE['codes'][code] = {'name': re.sub(r'[^\w .\'-]', '', str(name or ''))[:40].strip() or ('Status panel' if panel else 'My phone'),
                                'until': time.time() + 600, 'panel': bool(panel)}
    return {'code': code[:4] + '-' + code[4:], 'minutes': 10, 'panel': bool(panel), 'addresses': hub_addresses(), 'port': PHONE_PORT, 'on': bool(PHONE['srv']), 'hub_code': pair_code()}
def _private_ip(ip):
    try:
        import ipaddress
        a = ipaddress.ip_address(ip); return a.is_private or a.is_loopback
    except ValueError: return False
def phone_pair(code, name, ip):
    if not _private_ip(ip): raise PermissionError('pairing only works on the home network')
    c = re.sub(r'[^A-Z0-9]', '', str(code or '').upper())
    with PHONE_LOCK:
        v = PHONE['codes'].pop(c, None)
        if not v or v['until'] < time.time(): raise PermissionError('that code is wrong or too old: make a new one on the hub')
        if v.get('panel'): raise PermissionError('status panels need the new app (2.7.8 or newer)')      # Fable Dec 6 #3
        key = os.urandom(32); did = 'p%d' % int(time.time() * 1000)
        d = phone_data(); d['devices'][did] = {'name': str(name or v['name'])[:40] or v['name'], 'key': base64.b64encode(key).decode(), 'created': time.strftime('%Y-%m-%d %H:%M'),
                                              'last_used': '', 'last_ip': ip, 'day': '', 'today': 0}
        save_json(PHONE_FILE, d)
    rlog_remote('phone paired: %s (%s) from %s' % (d['devices'][did]['name'], did, ip))
    return {'device': did, 'key': base64.b64encode(key).decode(), 'hub': hub_name(), 'hub_code': pair_code(), 'port': PHONE_PORT}


def phone_where(ip):
    """home (LAN), tailscale (100.64.0.0/10) or internet"""
    try:
        import ipaddress
        a = ipaddress.ip_address(ip)
        if a in ipaddress.ip_network('100.64.0.0/10'): return 'tailscale'
        return 'home' if (a.is_private or a.is_loopback) else 'internet'
    except ValueError: return 'internet'
def phone_away_mode(): return str(site('phone.away', 'off') or 'off')          # off | tailscale | any
def phone_may_enter(ip):
    w = phone_where(ip); m = phone_away_mode()
    if w == 'home': return True, w
    if w == 'tailscale' and m in ('tailscale', 'any'): return True, w
    if w == 'internet' and m == 'any': return True, w
    return False, w
def _pair_mac(code, *parts): return hmac.new(code.encode(), '|'.join(str(x) for x in parts).encode('utf-8'), hashlib.sha256).hexdigest()
def phone_pair2(b, ip):
    """v2 pairing (home network only). The code from the hub proves both sides: the phone MACs its public key with it,
    the hub MACs its own public key back, so someone else on the Wi-Fi cannot slip their key in."""
    if phone_where(ip) != 'home': raise PermissionError('pairing only works on the home network')
    raw_name = str(b.get('name') or '')
    name = re.sub(r'[^\w .\'-]', '', raw_name)[:40].strip()
    pub_b64 = str(b.get('pub') or ''); mac = str(b.get('mac') or '')
    def mac_ok(code):        # audit A52: the phone MACs the name as typed; older hubs cleaned it first, so "Galaxy S23+" never paired
        return any(hmac.compare_digest(_pair_mac(code, 'lb2-pair', nm, pub_b64), mac) for nm in {raw_name.strip(), raw_name, name})
    with PHONE_LOCK:
        live = {k: x for k, x in PHONE['codes'].items() if x['until'] >= time.time()}
        sent = re.sub(r'[^A-Z0-9]', '', str(b.get('code') or '').upper())
        if sent:             # app 2.7.0 still sends the code itself (audit A50: in plain sight on the Wi-Fi); the next app sends only the MAC
            c = sent if sent in live and mac_ok(sent) else None
        else:                # audit A50: no code on the wire - find the live code whose MAC matches (there are only a few)
            c = next((k for k in live if mac_ok(k)), None)
        if not c: raise PermissionError('that code is wrong or too old: make a new one on the hub')
        v = live[c]
        lock = b.get('lock', True) is not False
        if not lock and not v.get('panel'):          # Dec 6: a key with no screen lock is only taken with a status-panel code (view-only)
            raise PermissionError('this device has no screen lock: set one, or on the hub use "Add a status panel" (view only) for it')
        try: pt = p256_point(base64.b64decode(pub_b64))
        except Exception: raise PermissionError('the phone sent a key the hub cannot use')
        PHONE['codes'].pop(c, None)
        did = 'q%d' % int(time.time() * 1000)
        d = phone_data(); d['devices'][did] = {'name': name or v['name'], 'v': 2, 'pub': base64.b64encode(p256_raw(pt)).decode(),
                                              'created': time.strftime('%Y-%m-%d %H:%M'), 'last_used': '', 'last_ip': ip, 'last_where': 'home',
                                              'lock': lock and not v.get('panel'), 'view_only': bool(v.get('panel')), 'day': '', 'today': 0}
        save_json(PHONE_FILE, d)
        v['paired'] = did; PHONE['last_paired'] = {'id': did, 'at': time.time()}
    rlog_remote('%s paired (v2): %s (%s) from %s%s' % ('status panel' if v.get('panel') else 'phone', d['devices'][did]['name'], did, ip, '' if lock else ', no screen lock'))
    hp = sign_pub()
    res = {'device': did, 'hub': hub_name(), 'view_only': bool(v.get('panel')), 'hub_n': hp['n'], 'hub_e': hp['e'], 'hub_code': pair_code(), 'port': PHONE_PORT,
           'home': hub_addresses(), 'away': str(site('phone.away_addr', '') or ''), 'session_s': PHONE_SESSION_S}
    res['mac'] = _pair_mac(c, 'lb2-hub', did, res['hub_n'], res['hub_e'])
    return res
def phone_hello(b, ip):
    """one round trip: the phone signs (device, its fresh ECDH key, time); the hub checks it with the stored public key,
    answers with its own fresh ECDH key + a session id, signed with the hub key. Both sides derive two session keys."""
    did = str(b.get('d') or '')[:40]; e_b64 = str(b.get('e') or ''); t = str(b.get('t') or '')
    rec = phone_data()['devices'].get(did)
    if not rec or rec.get('v') != 2: raise ValueError('unknown device')
    if rec.get('revoked'): raise ValueError('revoked')
    if rec.get('view_only') and phone_where(ip) != 'home': raise ValueError('status panels work on the home network only')     # Fable Dec 6 #1
    try: ts = float(t)
    except ValueError: raise ValueError('time')
    if abs(time.time() - ts) > 300: raise ValueError('clock off by more than 5 minutes')
    t1 = 'lb2-hello|%s|%s|%s' % (did, e_b64, t)
    sig = base64.b64decode(str(b.get('s') or ''))
    if not ecdsa_verify(p256_point(base64.b64decode(rec['pub'])), t1.encode(), sig): raise ValueError('bad signature')
    with PHONE_LOCK:                                          # the same signed hello is never taken twice
        now_t = time.time(); PHONE['hellos'] = {k: v for k, v in PHONE['hellos'].items() if v > now_t - 900}
        hk = hashlib.sha256(t1.encode('utf-8')).hexdigest()           # audit A65: (device, its fresh key, time), not the malleable signature
        if hk in PHONE['hellos']: raise ValueError('replayed')
        PHONE['hellos'][hk] = now_t
    pe = p256_point(base64.b64decode(e_b64)); k, H = ecdh_new(); shared = ecdh_shared(k, pe)
    sid = base64.urlsafe_b64encode(os.urandom(15)).decode(); h_b64 = base64.b64encode(p256_raw(H)).decode()
    t2 = '%s|%s|%s' % (t1, h_b64, sid)
    keys = hkdf(shared, hashlib.sha256(t2.encode()).digest(), b'lb2 session keys', 64)
    with PHONE_LOCK:
        PHONE['sessions'] = {k2: v for k2, v in PHONE['sessions'].items() if v['exp'] > time.time()}
        PHONE['sessions'][sid] = {'did': did, 'c2s': keys[:32], 's2c': keys[32:], 'ctr': 0, 'exp': time.time() + PHONE_SESSION_S}
    return {'h': h_b64, 'sid': sid, 'sig': sign_bytes(t2.encode()), 'exp': PHONE_SESSION_S}
def phone_touch(did, ip):
    with PHONE_LOCK:
        PHONE['fails'].pop(ip, None)
        d = phone_data(); r = d['devices'].get(did)
        # audit A57: at most once a minute per phone (it was every request: thumbnails, 10 s polls), and never let it kill the request
        if r and (time.time() - float(r.get('last_t') or 0) > 60 or r.get('last_ip') != ip):
            r['last_used'] = time.strftime('%Y-%m-%d %H:%M'); r['last_ip'] = ip; r['last_where'] = phone_where(ip); r['last_t'] = time.time()
            try: save_json(PHONE_FILE, d)
            except OSError as e: plog('phone: could not note last use (%s)' % e)
PHONE_CHANGES = ('queue_pause', 'queue_resume', 'queue_add', 'chat', 'review')
# Dec 6: a status panel (view_only, paired with "Add a status panel") may ONLY do these; everything else is refused before
# phone_op runs, so ops other parts add later stay closed to panels unless they are listed here.
PANEL_OPS = ('hello', 'status', 'sensors', 'gwork', 'glia', 'queue', 'qpic', 'assets', 'thumb', 'routes', 'app', 'app_chunk', 'panel_poll')
# The hub's remote control for a panel: commands wait here and ride back on the panel's own encrypted poll (panel_poll), so the
# panel listens on no port and takes orders only inside a session the hub signed. Fixed list, no free-form commands.
PANEL_CMDS = ('reload', 'screen_on', 'screen_off', 'update', 'page')
PANEL_PAGES = ('status', 'queue', 'assets')
PANEL = {'cmds': {}, 'seen': {}}                  # did -> [{id, cmd, args, t}] waiting; did -> {status..., t} last poll
def panel_poll(did, a):
    st = a.get('status') if isinstance(a.get('status'), dict) else {}
    keep = {k: (str(st.get(k))[:40] if st.get(k) is not None else None) for k in ('app', 'page', 'screen', 'battery', 'charging', 'up_s')}
    keep['specs'] = str(st.get('specs') or '')[:200]                  # Dec 6: model, Android, screen, cores, memory (shown on Neurons)
    with PHONE_LOCK:
        PANEL['seen'][did] = dict(keep, t=time.time())
        cmds = PANEL['cmds'].pop(did, [])
    for c in cmds: rlog_remote('status panel %s: sent %s' % (did, c['cmd']))
    return {'cmds': cmds, 'every_s': 15}
def panel_cmd(did, cmd, args):
    d = phone_data(); r = d['devices'].get(did)
    if not r or r.get('revoked') or not r.get('view_only'): raise RuntimeError('That is not a status panel.')
    if cmd not in PANEL_CMDS: raise RuntimeError('Unknown panel command.')
    a = {}
    if cmd == 'page':
        if args.get('page') not in PANEL_PAGES: raise RuntimeError('Page must be one of: %s.' % ', '.join(PANEL_PAGES))
        a['page'] = args['page']
    with PHONE_LOCK:
        q = [x for x in PANEL['cmds'].get(did, []) if x['cmd'] != cmd][-9:]           # one of each kind waiting at a time
        q.append({'id': base64.urlsafe_b64encode(os.urandom(6)).decode(), 'cmd': cmd, 'args': a, 't': time.time()}); PANEL['cmds'][did] = q
    rlog_remote('status panel %s (%s): queued %s %s' % (r.get('name'), did, cmd, a or ''))
    return {'message': 'Sent to %s: it picks it up within 15 seconds.' % r.get('name')}


# ---- what the phone may do
def _phone_chat(question_msgs, effort, where='auto'):
    """runs the hub's chat and collects the whole answer (the phone gets it in one encrypted piece).
    where: auto = Local first (climbs by effort), local = this cluster only, free = free hosted models only, paid = paid only."""
    if where in ('free', 'paid'): return _phone_hosted(question_msgs, effort, where)
    import io as _io
    h = RemoteHandler.__new__(RemoteHandler)
    h.wfile = _io.BytesIO(); h.request_version = 'HTTP/1.0'; h.requestline = 'POST /phone'; h.command = 'POST'; h.client_address = ('phone', 0)
    h.no_paid = not CFG.get('remote_paid'); USER_TL.id = OWNER_ID
    h.chat({'kind': 'escalate' if where != 'local' else 'local', 'messages': question_msgs, 'effort': effort, 'memory': True, 'library': '', 'past': False, 'web': 'off'})
    raw = h.wfile.getvalue().decode('utf-8', 'replace')
    body = raw.split('\r\n\r\n', 1)[-1]
    return re.sub('\x1e[^\x1f]*\x1f', '', body).strip()
def _phone_hosted(msgs, effort, where):
    """free or paid hosted models only, best first for this question and effort; the first that answers wins"""
    if not online_now(): return '[Local-Brain is in Offline mode, so online models are off. Pick Local or Auto.]'
    if where == 'paid':
        if not CFG.get('remote_paid'): return '[Paid models are not allowed for the phone. On the hub: Neurons > Remote door > allow paid.]'
        if not hybrid(): return '[Paid models only run in Hybrid mode (hub, top right).]'
    level = effort if effort in ('light', 'medium', 'hard') else difficulty(msgs)[0]
    free, paid = tier_chains(msgs, level); chain = free if where == 'free' else paid
    if not chain: return '[No %s online model has a key saved on the hub yet.]' % where
    errs = []
    for pr, c in chain:
        try:
            ans = chat_once(msgs, pr, c, timeout=300, max_tokens=3000)
            usage_add('local', 'answered_' + where)
            return '%s\n\n[Answered by %s, %s (%s, %s effort).]' % (ans, pr['name'], c['model'], where, level)
        except RuntimeError as e: errs.append('%s: %s' % (pr['name'], str(e)[:80]))
    return '[None of the %s models answered: %s]' % (where, ' | '.join(errs))
def phone_op(did, op, a):
    if op == 'status': return dict(remote_status(), hub=hub_name())
    if op == 'queue':                                      # a short version of each job (the full one is too big for a phone)
        def short(j):
            cl = j.get('claude') or {}
            o = {k: j.get(k) for k in ('name', 'set', 'desc', 'stage', 'failed', 'pct', 'where', 'approved', 'note', 'redos', 'seq', 'done_at', 'character')}
            o.update(needs_review=(j.get('needs_review') or '')[:220], score=cl.get('score'), verdict=cl.get('verdict'), pics=[x['name'] for x in (j.get('pics') or [])][:12])
            return o
        return {'jobs': [short(j) for j in queue_jobs()], 'paused': queue_paused()}
    if op == 'queue_pause': open(J(QUEUE, 'PAUSED'), 'w').close(); return {'message': 'Queue paused.'}
    if op == 'queue_resume':
        if os.path.isfile(J(QUEUE, 'PAUSED')): os.remove(J(QUEUE, 'PAUSED'))
        return {'message': 'Queue resumed.'}
    if op == 'assets': return {'assets': remote_assets()}
    if op == 'review':                                     # F11: approve, or redo from a step, like the hub's Jobs list
        act = a.get('action') if a.get('action') in ('approve', 'redo') else ''
        if not act: return {'error': 'approve or redo'}
        return review_asset({'name': a.get('name'), 'action': act, 'what': a.get('what'), 'note': str(a.get('note') or '')[:400]})
    if op == 'qpic':                                       # one picture of a queue job (its list is in the queue answer), sent small
        nm = re.sub(r'[^A-Za-z0-9_-]', '_', str(a.get('name') or '')); want = os.path.basename(str(a.get('pic') or ''))
        job = next((j for j in queue_jobs() if j['name'] == nm), None)
        if not job or not want: return {'error': 'no such picture'}
        for d in (J(QUEUE, 'State', nm), job.get('folder') or ''):
            try: names = os.listdir(d)
            except OSError: continue
            if want in names and want.lower().endswith(('.png', '.jpg', '.jpeg', '.webp')):
                try:
                    from PIL import Image
                    import io
                    im = Image.open(J(d, want)).convert('RGB'); im.thumbnail((int(a.get('size') or 360),) * 2); buf = io.BytesIO(); im.save(buf, 'JPEG', quality=82)
                    return {'type': 'image/jpeg', 'data': base64.b64encode(buf.getvalue()).decode()}
                except Exception as e: return {'error': 'could not read the picture (%s)' % str(e)[:60]}
        return {'error': 'no such picture'}
    if op == 'thumb':
        t = remote_thumb(str(a.get('set') or ''), str(a.get('name') or ''))
        return {'type': t[1], 'data': base64.b64encode(t[0]).decode()} if t else {'error': 'no such asset'}
    if op in ('queue_add', 'chat'):
        if not phone_count(did): return {'error': 'Daily limit for this phone reached.'}
        if op == 'queue_add': return {'message': queue_add({k: a.get(k) for k in ('name', 'height', 'desc', 'set', 'view', 'style')})}
        msgs = [{'role': m['role'], 'content': m['content'][:20000]} for m in (a.get('messages') or [])[-40:]
                if isinstance(m, dict) and m.get('role') in ('user', 'assistant') and isinstance(m.get('content'), str)]
        if not msgs or msgs[-1]['role'] != 'user': return {'error': 'no question'}
        return {'answer': _phone_chat(msgs, a.get('effort') if a.get('effort') in ('auto', 'light', 'medium', 'hard') else 'auto',
                                      a.get('where') if a.get('where') in ('auto', 'local', 'free', 'paid') else 'auto')}
    if op == 'app':                                        # F11: the newest app the hub has (C:\LocalAI\Android\Local-Brain.apk + app.json)
        i = phone_app_info(_phone_lite(did))
        if a.get('code'):
            with PHONE_LOCK:
                d = phone_data(); r = d['devices'].get(did)
                if r and r.get('app') != str(a.get('name') or ''): r['app'] = str(a.get('name') or '')[:20]; save_json(PHONE_FILE, d)
        return {k: v for k, v in i.items() if k != 'path'} if i else {'code': 0}
    if op == 'app_chunk':
        i = phone_app_info(_phone_lite(did)); n = int(a.get('i') or 0)
        if not i or n < 0 or n >= i['chunks']: return {'error': 'no such piece'}
        with open(i['path'], 'rb') as f: f.seek(n * APP_CHUNK); data = f.read(APP_CHUNK)
        return {'i': n, 'data': base64.b64encode(data).decode()}
    if op == 'search':                                     # F11b: the phone model's web search goes through the hub when it can (steadier)
        res, engine = web_search(str(a.get('q') or '')[:300], 5)
        page = ''
        for r in res[:3]:
            try: page = web_page_text(r['url'])[:3500]
            except Exception: page = ''
            if page: page_url = r['url']; break
        return {'results': res, 'engine': engine, 'page': page, 'page_url': page_url if page else ''}
    if op == 'routes':
        return {'online': online_now(), 'hybrid': hybrid(), 'paid_ok': bool(CFG.get('remote_paid')) and hybrid(),
                'free_n': len(tier_chains([{'role': 'user', 'content': 'hi'}], 'medium')[0]) if online_now() else 0}
    if op == 'hello': return {'hub': hub_name(), 'version': LB_VERSION, 'device': (phone_data()['devices'].get(did) or {}).get('name'),
                              'home': [x for x in hub_addresses() if not x.startswith('100.')], 'away': str(site('phone.away_addr', '') or ''), 'away_mode': phone_away_mode()}
    return {'error': 'unknown request'}
APP_CHUNK = 96 * 1024
APP_CACHE = {}
def _phone_lite(did):
    """Dec 6: status panels get Local-Brain-lite.apk (no phone-AI libraries, so it also installs on 32-bit Android) when the hub has it"""
    return bool((phone_data()['devices'].get(did) or {}).get('view_only'))
def phone_app_info(lite=False):
    """{code, name, size, sha256, chunks} for the phone app on this hub, or None. app.json is written when the APK is built."""
    apk = J(ROOT, 'Android', 'Local-Brain.apk'); meta = load_json(J(ROOT, 'Android', 'app.json'), None)
    if lite and os.path.isfile(J(ROOT, 'Android', 'Local-Brain-lite.apk')) and os.path.isfile(J(ROOT, 'Android', 'app-lite.json')):   # Fable Dec 6 #8: own version file
        apk = J(ROOT, 'Android', 'Local-Brain-lite.apk'); meta = load_json(J(ROOT, 'Android', 'app-lite.json'), None)
    if not os.path.isfile(apk) or not isinstance(meta, dict) or not meta.get('code'): return None
    key = (apk, os.path.getmtime(apk), os.path.getsize(apk))
    if APP_CACHE.get(apk, {}).get('key') != key:
        with open(apk, 'rb') as f: sha = hashlib.sha256(f.read()).hexdigest()
        APP_CACHE[apk] = {'key': key, 'sha': sha}
    size = key[2]
    return {'code': int(meta['code']), 'name': str(meta.get('name') or ''), 'notes': str(meta.get('notes') or '')[:400], 'size': size,
            'sha256': APP_CACHE[apk]['sha'], 'chunks': (size + APP_CHUNK - 1) // APP_CHUNK, 'path': apk}
def phone_count(did):
    with PHONE_LOCK:
        d = phone_data(); rec = d['devices'].get(did)
        if not rec: return False
        day = time.strftime('%Y-%m-%d')
        if rec.get('day') != day: rec['day'], rec['today'] = day, 0
        if rec['today'] >= int(CFG.get('remote_daily') or 200): return False
        rec['today'] += 1; save_json(PHONE_FILE, d); return True


class PhoneHandler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'
    def log_message(self, *a): pass
    def send(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store'); self.end_headers(); self.wfile.write(data)
    def body(self, limit=300000):
        try: n = int(self.headers.get('Content-Length') or 0)
        except ValueError: n = -1
        if self.path.split('?')[0] == '/lb2': limit = 3000000          # audit A62: long chats did not fit in 300 KB once encrypted
        if n > limit: self._too_big = True
        if n <= 0 or n > limit: raise ValueError('size')
        return json.loads(self.rfile.read(n).decode('utf-8'))
    def do_GET(self):
        if self.path.split('?')[0] == '/hello': return self.send(200, {'app': 'local-brain', 'proto': 'lb1', 'hub': hub_name(), 'port': PHONE_PORT})
        self.send(404, {'error': 'not found'})
    def do_POST(self):
        ip = self.client_address[0]; p = self.path.split('?')[0]
        with PHONE_LOCK:
            f = PHONE['fails'].get(ip)
            if f and f[1] > time.time(): return self.send(429, {'error': 'locked for 15 minutes'})
        try: b = self.body()
        except Exception:
            if getattr(self, '_too_big', False): return self.send(413, {'error': 'too big: start a new chat (or send less at once)'})
            return self.send(400, {'error': 'bad request'})
        ok_in, where = phone_may_enter(ip)
        if not ok_in:
            self._fail(ip, 'away access is off (%s)' % where); return self.send(403, {'error': 'away-from-home access is off on the hub'})
        if p == '/pair2':
            try: return self.send(200, phone_pair2(b, ip))
            except PermissionError as e: self._fail(ip, 'pair: %s' % e); return self.send(403, {'error': str(e)})
        if p == '/hello2':
            try: r = phone_hello(b, ip)
            except Exception as e: self._fail(ip, 'hello refused (%s)' % str(e)[:60]); return self.send(401, {'error': 'refused'})
            phone_touch(str(b.get('d')), ip); return self.send(200, r)
        if p == '/lb2': return self._lb2(b, ip, where)
        if p in ('/pair', '/lb1') and not CFG.get('phone_v1', False):       # audit A51: v1 handed out a raw key for any live code
            return self.send(403, {'error': 'old app: update Local-Brain on the phone (2.7 or newer)'})
        if p == '/pair':
            if where != 'home': return self.send(403, {'error': 'old app: update Local-Brain on the phone'})
            try: return self.send(200, phone_pair(b.get('code'), b.get('name'), ip))
            except PermissionError as e: self._fail(ip, 'pair: %s' % e); return self.send(403, {'error': str(e)})
        if p != '/lb1': return self.send(404, {'error': 'not found'})
        if where != 'home': return self.send(403, {'error': 'old app: away access needs the new app'})
        did = str(b.get('d') or '')[:40]; rec = phone_data()['devices'].get(did)
        try:
            if not rec or rec.get('v') == 2 or rec.get('revoked'): raise ValueError('unknown device')
            key = base64.b64decode(rec['key']); nonce = base64.b64decode(b.get('n') or '')
            if len(nonce) != 12: raise ValueError('nonce')
            req = json.loads(aead_open(key, nonce, base64.b64decode(b.get('c') or ''), did.encode()))
            now_t = time.time(); rid = str(req.get('id') or '')[:40]
            if abs(now_t - float(req.get('ts') or 0)) > 300: raise ValueError('clock off by more than 5 minutes')
            with PHONE_LOCK:
                PHONE['seen'] = {k: v for k, v in PHONE['seen'].items() if v > now_t - 900}
                if not rid or rid in PHONE['seen']: raise ValueError('replayed')
                PHONE['seen'][rid] = now_t
        except Exception as e:
            self._fail(ip, 'refused (%s)' % str(e)[:60]); return self.send(401, {'error': 'refused'})
        with PHONE_LOCK:
            PHONE['fails'].pop(ip, None)
            d = phone_data(); r = d['devices'].get(did)
            if r: r['last_used'] = time.strftime('%Y-%m-%d %H:%M'); r['last_ip'] = ip; save_json(PHONE_FILE, d)
        op = str(req.get('op') or '')
        rlog_remote('phone %s (%s) %s' % (rec.get('name'), ip, op))
        try: res = phone_op(did, op, req.get('args') if isinstance(req.get('args'), dict) else {})
        except Exception as e: plog('phone door error: %r' % e); res = {'error': 'hub error'}
        n2 = os.urandom(12)
        out = aead_seal(key, n2, json.dumps({'id': rid, 'ts': time.time(), 'res': res}).encode('utf-8'), (did + '/r').encode())
        return self.send(200, {'n': base64.b64encode(n2).decode(), 'c': base64.b64encode(out).decode()})
    def _lb2(self, b, ip, where):
        sid = str(b.get('sid') or '')[:40]
        with PHONE_LOCK: ses = PHONE['sessions'].get(sid)
        if not ses or ses['exp'] < time.time(): return self.send(401, {'error': 'session'})       # the app makes a new one
        rec = phone_data()['devices'].get(ses['did'])
        if not rec or rec.get('revoked'):
            with PHONE_LOCK: PHONE['sessions'].pop(sid, None)
            return self.send(401, {'error': 'revoked'})
        try:
            ctr = int(b.get('n'))
            req = json.loads(aead_open(ses['c2s'], lb2_nonce(ctr), base64.b64decode(b.get('c') or ''), sid.encode()))
            with PHONE_LOCK:                                                # each counter is taken once. The phone sends several at once (thumbnails),
                seen = ses.setdefault('seen', set())                       # so they may arrive out of order: accept any unseen one within 256 of the
                if ctr < 1 or ctr in seen or ctr <= ses['ctr'] - 256: raise ValueError('replayed')     # highest, refuse everything older or repeated
                seen.add(ctr); ses['ctr'] = max(ses['ctr'], ctr)
                if len(seen) > 600: ses['seen'] = {c for c in seen if c > ses['ctr'] - 256}
        except Exception as e:
            self._fail(ip, 'refused (%s)' % str(e)[:60]); return self.send(401, {'error': 'refused'})
        did = ses['did']; phone_touch(did, ip)
        op = str(req.get('op') or '')
        if op not in ('panel_poll', 'vidpeek'): rlog_remote('phone %s (%s, %s) %s' % (rec.get('name'), ip, where, op))        # Fable Dec 6 #6: 15 s polls
        if where != 'home' and rec.get('look_only') and op in PHONE_CHANGES: res = {'error': 'This phone is look-only away from home (hub: Neurons > Phone app).'}
        elif rec.get('view_only') and where != 'home': res = {'error': 'Status panels work on the home network only.'}
        elif rec.get('view_only') and op not in PANEL_OPS: res = {'error': 'This is a view-only status panel.'}
        elif op == 'panel_poll': res = panel_poll(did, req.get('args') if isinstance(req.get('args'), dict) else {}) if rec.get('view_only') else {'error': 'not a status panel'}
        else:
            try: res = phone_op(did, op, req.get('args') if isinstance(req.get('args'), dict) else {})
            except RuntimeError as e: res = {'error': str(e)[:300]}                       # a plain "can't do that" from the hub: show it
            except Exception as e: plog('phone door error: %r' % e); res = {'error': 'hub error'}
        if op == 'hello' and isinstance(res, dict):
            res['where'] = where
            if rec.get('view_only'): res.pop('away', None); res.pop('away_mode', None)      # Fable Dec 6 #5
        out = aead_seal(ses['s2c'], lb2_nonce(ctr), json.dumps({'n': ctr, 'res': res}).encode('utf-8'), (sid + '/r').encode())
        return self.send(200, {'c': base64.b64encode(out).decode()})
    def _fail(self, ip, why):
        with PHONE_LOCK:
            f = PHONE['fails'].get(ip); n = (f[0] if f else 0) + 1
            PHONE['fails'][ip] = [n, time.time() + 900 if n >= 5 else 0]
        rlog_remote('phone door: %s from %s%s' % (why, ip, ' - LOCKED for 15 minutes' if n >= 5 else ''))
    do_PUT = do_DELETE = do_PATCH = lambda self: self.send(404, {'error': 'not found'})


def phone_start():
    with PHONE_LOCK:
        if PHONE['srv']: return
        try:
            srv = ThreadingHTTPServer(('0.0.0.0', PHONE_PORT), PhoneHandler); srv.daemon_threads = True
            threading.Thread(target=srv.serve_forever, daemon=True).start(); PHONE.update(srv=srv, error='')
            plog('phone door open on port %d (paired phones only, every request encrypted)' % PHONE_PORT)
        except OSError as e: PHONE['error'] = str(e); plog('phone door: %s' % e)
def phone_stop():
    with PHONE_LOCK: srv, PHONE['srv'] = PHONE['srv'], None
    if srv: threading.Thread(target=lambda: (srv.shutdown(), srv.server_close()), daemon=True).start(); plog('phone door closed')
def phone_state():
    d = phone_data()
    return {'on': bool(CFG.get('phone_on')), 'open': bool(PHONE['srv']), 'error': PHONE['error'], 'port': PHONE_PORT, 'addresses': hub_addresses(), 'hub_code': pair_code(),
            'away': phone_away_mode(), 'away_addr': str(site('phone.away_addr', '') or ''),
            'app_on_hub': (phone_app_info() or {}).get('name', ''),
            'locked': [{'ip': ip, 'minutes': int((f[1] - time.time()) // 60) + 1} for ip, f in list(PHONE['fails'].items()) if f[1] > time.time()],
            'devices': [{'id': k, 'name': v.get('name'), 'created': v.get('created'), 'last_used': v.get('last_used'), 'last_ip': v.get('last_ip'),
                         'last_where': v.get('last_where', ''), 'v': v.get('v', 1), 'app': v.get('app', ''), 'look_only': bool(v.get('look_only')), 'lock': v.get('lock'),
                         'view_only': bool(v.get('view_only')), 'panel': PANEL['seen'].get(k), 'waiting': [c['cmd'] for c in PANEL['cmds'].get(k, [])]}
                        for k, v in d['devices'].items() if not v.get('revoked')]}
def _phone_api(h, b):
    a = b.get('action')
    if a == 'on':
        CFG['phone_on'] = bool(b.get('on')); save_json(CFG_FILE, CFG)
        (phone_start if CFG['phone_on'] else phone_stop)(); return dict(phone_state(), message='Phone app %s.' % ('on' if CFG['phone_on'] else 'off'))
    if a == 'code':
        if not PHONE['srv']: raise RuntimeError('Turn the phone app on first.')
        return phone_code_new(b.get('name'), bool(b.get('panel')))
    if a == 'panel_cmd':
        return dict(phone_state(), **panel_cmd(str(b.get('id') or ''), str(b.get('cmd') or ''), b.get('args') if isinstance(b.get('args'), dict) else {}))
    if a in ('remove', 'revoke'):
        did = str(b.get('id') or '')
        with PHONE_LOCK:
            d = phone_data(); r = d['devices'].pop(did, None); save_json(PHONE_FILE, d)
            PHONE['sessions'] = {k: v for k, v in PHONE['sessions'].items() if v['did'] != did}     # cut off at once, mid-session too
            PANEL['cmds'].pop(did, None); PANEL['seen'].pop(did, None)
        rlog_remote('phone revoked: %s (%s)' % ((r or {}).get('name'), did))
        return dict(phone_state(), message='%s can no longer reach this hub.' % (r or {}).get('name', 'That phone'))
    if a == 'unlock':
        with PHONE_LOCK: PHONE['fails'].pop(str(b.get('ip') or ''), None)
        return dict(phone_state(), message='Unlocked.')
    if a == 'revoke_all':
        with PHONE_LOCK:
            d = phone_data(); n = len(d['devices']); d['devices'] = {}; save_json(PHONE_FILE, d); PHONE['sessions'] = {}; PANEL['cmds'] = {}; PANEL['seen'] = {}
        return dict(phone_state(), message='All %d phone(s) removed.' % n)
    if a == 'away':
        m = str(b.get('mode') or 'off')
        if m not in ('off', 'tailscale', 'any'): raise RuntimeError('Unknown away mode.')
        site_set('phone.away', m); return dict(phone_state(), message={'off': 'Phones work on the home Wi-Fi only.', 'tailscale': 'Phones also work away from home through Tailscale.',
                                                                        'any': 'Phones also work from the whole internet (router port). Tailscale is safer.'}[m])
    if a == 'look_only':
        with PHONE_LOCK:
            d = phone_data(); r = d['devices'].get(str(b.get('id') or ''))
            if not r: raise RuntimeError('No such phone.')
            r['look_only'] = bool(b.get('on')); save_json(PHONE_FILE, d)
        return phone_state()
    raise RuntimeError('Unknown action.')
ext_route('GET', '/api/e/phone', lambda h, q: phone_state())
ext_route('POST', '/api/e/phone', _phone_api)
if CFG.get('phone_on') and (not DEMO or '--nodes' in sys.argv): phone_start()

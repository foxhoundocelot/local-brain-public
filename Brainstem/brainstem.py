# brainstem.py - Brainstem, the off-site controller for Local-Brain (Dec 5 2026).
#
# A remote control for the Local-Brain hub, for a laptop at home or away. Not a Neuron: it does no work for the cluster.
# It talks to the hub through the hub's phone door (port 8193) with the phone app's v2 protocol:
#   - pairing once, on the home Wi-Fi, with the 8-character code from the hub (Neurons page > Phone app > Add a phone)
#   - its own P-256 key, made here; the private half is locked with Windows (DPAPI) to this Windows user and never sent
#   - every session starts with a signed handshake (the hub's RSA key is pinned at pairing) and fresh ECDH keys
#   - every request and answer is encrypted and authenticated (ChaCha20-Poly1305) and numbered (no replays)
# Away from home it reaches the hub over Tailscale (the hub's MagicDNS name or 100.x address), same as the phone.
#
# The window is a page served by this program on 127.0.0.1 only, opened in Edge's app mode (no address bar). The page needs
# a random key made at each start, so another web page or program cannot drive Brainstem.
#
# Python standard library only (runs on the embeddable Python that Neuron uses). No settings or keys of the hub ever
# come here; the hub decides what this device may do (look, or look and answer).
import base64, ctypes, hashlib, hmac, json, os, re, secrets, socket, struct, sys, threading, time, urllib.error, urllib.request
import webbrowser, subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = '1.2.0'
HERE = os.path.dirname(os.path.abspath(__file__))
WIN = os.name == 'nt'
DATA = os.path.join(os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'Brainstem') if WIN else os.path.join(os.path.expanduser('~'), '.brainstem')
UI_PORT = int(os.environ.get('BRAINSTEM_PORT') or 8196)


# =============================================================================== crypto (same as the hub: 87b/88 parts)
P256_P = 0xffffffff00000001000000000000000000000000ffffffffffffffffffffffff
P256_A = P256_P - 3
P256_B = 0x5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604b
P256_N = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
P256_G = (0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296, 0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5)


def _inv(a, m=P256_P): return pow(a, m - 2, m)
def _on_curve(pt):
    x, y = pt
    return 0 <= x < P256_P and 0 <= y < P256_P and (y * y - (x * x * x + P256_A * x + P256_B)) % P256_P == 0
def _jd(P):
    if P is None: return None
    X, Y, Z = P; p = P256_P
    if Y == 0: return None
    S = 4 * X * Y * Y % p; Z2 = Z * Z % p; M = 3 * (X - Z2) * (X + Z2) % p
    X3 = (M * M - 2 * S) % p; return (X3, (M * (S - X3) - 8 * Y * Y * Y * Y) % p, 2 * Y * Z % p)
def _ja(P, Q):
    if P is None: return Q
    if Q is None: return P
    p = P256_P; X1, Y1, Z1 = P; X2, Y2, Z2 = Q
    Z1s, Z2s = Z1 * Z1 % p, Z2 * Z2 % p
    U1, U2 = X1 * Z2s % p, X2 * Z1s % p; S1, S2 = Y1 * Z2s * Z2 % p, Y2 * Z1s * Z1 % p
    if U1 == U2: return _jd(P) if S1 == S2 else None
    H = (U2 - U1) % p; R = (S2 - S1) % p; H2 = H * H % p; H3 = H * H2 % p
    X3 = (R * R - H3 - 2 * U1 * H2) % p
    return (X3, (R * (U1 * H2 - X3) - S1 * H3) % p, H * Z1 * Z2 % p)
def _aff(P):
    if P is None: return None
    X, Y, Z = P; zi = _inv(Z); zi2 = zi * zi % P256_P
    return (X * zi2 % P256_P, Y * zi2 * zi % P256_P)
def p256_mul(k, pt):
    k %= P256_N
    if k == 0 or pt is None: return None
    R, Q = None, (pt[0], pt[1], 1)
    while k:
        if k & 1: R = _ja(R, Q)
        Q = _jd(Q); k >>= 1
    return _aff(R)
def p256_raw(pt): return b'\x04' + pt[0].to_bytes(32, 'big') + pt[1].to_bytes(32, 'big')
def p256_point(data):
    if len(data) != 65 or data[0] != 4: raise ValueError('not a P-256 public key')
    pt = (int.from_bytes(data[1:33], 'big'), int.from_bytes(data[33:], 'big'))
    if not _on_curve(pt): raise ValueError('point is not on the curve')
    return pt
def p256_new():
    while True:
        k = int.from_bytes(os.urandom(32), 'big')
        if 1 <= k < P256_N: return k, p256_mul(k, P256_G)
def _der_int(v):
    b = v.to_bytes((v.bit_length() + 7) // 8 or 1, 'big')
    if b[0] & 0x80: b = b'\x00' + b
    return b'\x02' + bytes([len(b)]) + b
def ecdsa_sign(k_priv, msg):
    """P-256 ECDSA SHA-256, DER (what the hub's ecdsa_verify reads). Nonce from RFC 6979-style HMAC of key + hash + fresh random."""
    e = int.from_bytes(hashlib.sha256(msg).digest(), 'big')
    while True:
        seed = hmac.new(k_priv.to_bytes(32, 'big'), hashlib.sha256(msg).digest() + os.urandom(32), hashlib.sha256).digest()
        k = int.from_bytes(seed, 'big') % P256_N
        if not k: continue
        r = p256_mul(k, P256_G)[0] % P256_N
        if not r: continue
        s = _inv(k, P256_N) * (e + r * k_priv) % P256_N
        if not s: continue
        body = _der_int(r) + _der_int(s)
        return b'\x30' + bytes([len(body)]) + body
def hkdf(ikm, salt, info, n):
    prk = hmac.new(salt or b'\x00' * 32, ikm, hashlib.sha256).digest(); out, t, i = b'', b'', 1
    while len(out) < n:
        t = hmac.new(prk, t + info + bytes([i]), hashlib.sha256).digest(); out += t; i += 1
    return out[:n]
def lb2_nonce(counter): return b'\x00\x00\x00\x00' + int(counter).to_bytes(8, 'big')
_DIGEST_SHA256 = bytes.fromhex('3031300d060960864801650304020105000420')
def rsa_verify(n_b64, e, data, sig_b64):
    n = int.from_bytes(base64.b64decode(n_b64), 'big'); kl = (n.bit_length() + 7) // 8
    s = int.from_bytes(base64.b64decode(sig_b64), 'big')
    t = _DIGEST_SHA256 + hashlib.sha256(data).digest()
    return s < n and hmac.compare_digest(pow(s, int(e), n).to_bytes(kl, 'big'), b'\x00\x01' + b'\xff' * (kl - len(t) - 3) + b'\x00' + t)


def _rotl(v, c): return ((v << c) & 0xffffffff) | (v >> (32 - c))
def _qr(s, a, b, c, d):
    s[a] = (s[a] + s[b]) & 0xffffffff; s[d] = _rotl(s[d] ^ s[a], 16)
    s[c] = (s[c] + s[d]) & 0xffffffff; s[b] = _rotl(s[b] ^ s[c], 12)
    s[a] = (s[a] + s[b]) & 0xffffffff; s[d] = _rotl(s[d] ^ s[a], 8)
    s[c] = (s[c] + s[d]) & 0xffffffff; s[b] = _rotl(s[b] ^ s[c], 7)
def _cc_block(key, counter, nonce):
    st = [0x61707865, 0x3320646e, 0x79622d32, 0x6b206574] + list(struct.unpack('<8L', key)) + [counter & 0xffffffff] + list(struct.unpack('<3L', nonce))
    w = st[:]
    for _ in range(10):
        _qr(w, 0, 4, 8, 12); _qr(w, 1, 5, 9, 13); _qr(w, 2, 6, 10, 14); _qr(w, 3, 7, 11, 15)
        _qr(w, 0, 5, 10, 15); _qr(w, 1, 6, 11, 12); _qr(w, 2, 7, 8, 13); _qr(w, 3, 4, 9, 14)
    return struct.pack('<16L', *[(w[i] + st[i]) & 0xffffffff for i in range(16)])
def chacha20(key, counter, nonce, data):
    out = bytearray()
    for i in range(0, len(data), 64):
        ks = _cc_block(key, counter + i // 64, nonce); blk = data[i:i + 64]
        out += bytes(x ^ y for x, y in zip(blk, ks))
    return bytes(out)
def poly1305(key, msg):
    r = int.from_bytes(key[:16], 'little') & 0x0ffffffc0ffffffc0ffffffc0fffffff; s = int.from_bytes(key[16:], 'little'); p = (1 << 130) - 5; acc = 0
    for i in range(0, len(msg), 16):
        acc = ((acc + int.from_bytes(msg[i:i + 16] + b'\x01', 'little')) * r) % p
    return ((acc + s) & ((1 << 128) - 1)).to_bytes(16, 'little')
def _pad16(b): return b'\x00' * ((16 - len(b) % 16) % 16)
def aead_seal(key, nonce, plain, aad=b''):
    otk = _cc_block(key, 0, nonce)[:32]; ct = chacha20(key, 1, nonce, plain)
    return ct + poly1305(otk, aad + _pad16(aad) + ct + _pad16(ct) + struct.pack('<QQ', len(aad), len(ct)))
def aead_open(key, nonce, sealed, aad=b''):
    if len(sealed) < 16: raise ValueError('too short')
    ct, tag = sealed[:-16], sealed[-16:]
    otk = _cc_block(key, 0, nonce)[:32]
    if not hmac.compare_digest(poly1305(otk, aad + _pad16(aad) + ct + _pad16(ct) + struct.pack('<QQ', len(aad), len(ct))), tag): raise ValueError('bad tag')
    return chacha20(key, 1, nonce, ct)


# =============================================================================== the key, locked to this Windows user
class _Blob(ctypes.Structure):
    _fields_ = [('cbData', ctypes.c_uint32), ('pbData', ctypes.POINTER(ctypes.c_char))]
def _dpapi(data, protect):
    if not WIN: return data                       # tests on other systems only; the real app is Windows
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(data, len(data))
    src = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))); dst = _Blob()
    entropy = b'Brainstem key v1'; ebuf = ctypes.create_string_buffer(entropy, len(entropy))
    ent = _Blob(len(entropy), ctypes.cast(ebuf, ctypes.POINTER(ctypes.c_char)))
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), None if not protect else 'Brainstem', ctypes.byref(ent), None, None, 0x1, ctypes.byref(dst)):
        raise OSError('Windows could not %s the Brainstem key (DPAPI)' % ('lock' if protect else 'unlock'))
    try: return ctypes.string_at(dst.pbData, dst.cbData)
    finally: kernel32.LocalFree(dst.pbData)


CONF_FILE = os.path.join(DATA, 'brainstem.json')
def conf_load():
    try:
        with open(CONF_FILE, encoding='utf-8') as f: return json.load(f)
    except (OSError, ValueError): return {}
def conf_save(c):
    os.makedirs(DATA, exist_ok=True)
    tmp = CONF_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f: json.dump(c, f, indent=1)
    os.replace(tmp, CONF_FILE)
def key_private(c):
    return int.from_bytes(_dpapi(base64.b64decode(c['key']), False), 'big')


# =============================================================================== the link to the hub
class HubError(Exception): pass


def _post(url, body, timeout):
    data = json.dumps(body).encode('utf-8')
    req = urllib.request.Request(url, data=data, headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r: return r.status, json.loads(r.read().decode('utf-8') or '{}')
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read().decode('utf-8') or '{}')
        except ValueError: return e.code, {'error': 'HTTP %d' % e.code}


def _clean_addr(a):
    a = str(a or '').strip()
    a = re.sub(r'^https?://', '', a, flags=re.I).split('/')[0]
    if a.count(':') == 1: a = a.split(':')[0]                    # a typed port is ignored: the door's port comes from the hub
    return a if re.match(r'^[A-Za-z0-9.\-]{1,200}$', a) else ''


class Hub:
    def __init__(self):
        self.lock = threading.RLock(); self.ses = None; self.last_addr = ''; self.last_error = ''; self.last_ok = 0

    # ---- pairing (home Wi-Fi only; the hub refuses it from anywhere else)
    def pair(self, addr, code, name):
        if not WIN and not os.environ.get('BRAINSTEM_TEST'):
            raise HubError('Brainstem keeps its key locked with Windows; on this system it would be stored unprotected, so pairing is off.')
        addr = _clean_addr(addr)
        if not addr: raise HubError('Type the hub PC\'s name or address (the name Windows shows for it, or its address on the Wi-Fi).')
        code_n = re.sub(r'[^A-Z0-9]', '', str(code or '').upper())
        if len(code_n) != 8: raise HubError('The code has 8 letters and numbers (like ABCD-2345). Make one on the hub: Neurons page > Phone app > Add a phone.')
        name = re.sub(r'[^\w .\'-]', '', str(name or ''))[:40].strip() or ('Brainstem ' + (socket.gethostname() or 'laptop'))[:40]
        k, pub = p256_new(); pub_b64 = base64.b64encode(p256_raw(pub)).decode()
        mac = hmac.new(code_n.encode(), ('lb2-pair|%s|%s' % (name, pub_b64)).encode('utf-8'), hashlib.sha256).hexdigest()
        port = 8193
        try:
            st, res = _post('http://%s:%d/pair2' % (addr, port), {'name': name, 'pub': pub_b64, 'mac': mac, 'lock': True}, 30)
        except OSError as e: raise HubError('No answer from %s on port %d (%s). Is the phone door on (Neurons page > Phone app), and are you on the home Wi-Fi?' % (addr, port, e))
        if st != 200: raise HubError('The hub said no: %s' % res.get('error', 'HTTP %d' % st))
        want = hmac.new(code_n.encode(), ('lb2-hub|%s|%s|%s' % (res.get('device'), res.get('hub_n'), res.get('hub_e'))).encode('utf-8'), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(want, str(res.get('mac') or '')):
            raise HubError('The answer did not prove it knows the code: this is not your hub (or the code was mistyped). Nothing was saved.')
        addrs = [addr] + [_clean_addr(x) for x in (res.get('home') or [])] + [_clean_addr(res.get('away'))]
        c = {'device': res['device'], 'name': name, 'hub': res.get('hub') or addr, 'hub_n': res['hub_n'], 'hub_e': res['hub_e'],
             'hub_code': res.get('hub_code', ''), 'port': int(res.get('port') or port), 'addrs': [a for i, a in enumerate(addrs) if a and a not in addrs[:i]],
             'key': base64.b64encode(_dpapi(k.to_bytes(32, 'big'), True)).decode(), 'paired': time.strftime('%Y-%m-%d %H:%M'), 'v': 1}
        conf_save(c)
        with self.lock: self.ses = None
        return c

    def addresses(self, c):
        extra = [_clean_addr(x) for x in (c.get('extra_addrs') or [])]
        out = [self.last_addr] if self.last_addr else []
        for a in extra + list(c.get('addrs') or []):
            if a and a not in out: out.append(a)
        return out

    # ---- a session: one signed hello, then two keys
    def _hello(self, c):
        priv = key_private(c); errs = []
        for addr in self.addresses(c):
            ek, E = p256_new(); e_b64 = base64.b64encode(p256_raw(E)).decode(); t = str(int(time.time()))
            t1 = 'lb2-hello|%s|%s|%s' % (c['device'], e_b64, t)
            sig = base64.b64encode(ecdsa_sign(priv, t1.encode('utf-8'))).decode()
            try: st, r = _post('http://%s:%d/hello2' % (addr, c['port']), {'d': c['device'], 'e': e_b64, 't': t, 's': sig}, 8)
            except OSError as e: errs.append('%s: %s' % (addr, str(getattr(e, 'reason', e))[:60])); continue
            if st != 200:
                errs.append('%s: %s' % (addr, r.get('error', st)) + (' (check this laptop\'s date and clock, and that it is still paired on the hub)' if st == 401 else '')); continue
            t2 = '%s|%s|%s' % (t1, r.get('h'), r.get('sid'))
            if not rsa_verify(c['hub_n'], c['hub_e'], t2.encode('utf-8'), r.get('sig') or ''):
                errs.append('%s: answered, but not with your hub\'s key (ignored)' % addr); continue
            shared = p256_mul(ek, p256_point(base64.b64decode(r['h'])))
            keys = hkdf(shared[0].to_bytes(32, 'big'), hashlib.sha256(t2.encode('utf-8')).digest(), b'lb2 session keys', 64)
            self.last_addr = addr
            return {'addr': addr, 'sid': r['sid'], 'c2s': keys[:32], 's2c': keys[32:], 'ctr': 0, 'exp': time.time() + float(r.get('exp') or 1800) - 60}
        raise HubError('Could not reach the hub. Tried: ' + ('; '.join(errs) or 'no address saved') +
                       '. Away from home: is Tailscale on and signed in on this laptop?')

    def call(self, op, args=None, timeout=25):
        c = conf_load()
        if not c.get('device'): raise HubError('Not paired yet: Settings > Pair with the hub.')
        for attempt in (1, 2):
            with self.lock:
                if not self.ses or self.ses['exp'] < time.time(): self.ses = self._hello(c)
                ses = self.ses; ses['ctr'] += 1; n = ses['ctr']
            body = json.dumps({'op': op, 'args': args or {}}).encode('utf-8')
            sealed = aead_seal(ses['c2s'], lb2_nonce(n), body, ses['sid'].encode())
            try: st, r = _post('http://%s:%d/lb2' % (ses['addr'], c['port']), {'sid': ses['sid'], 'n': n, 'c': base64.b64encode(sealed).decode()}, timeout)
            except OSError as e:
                with self.lock:
                    if self.ses is ses: self.ses = None; self.last_addr = ''
                reason = getattr(e, 'reason', e)
                never_sent = isinstance(reason, (ConnectionRefusedError, socket.gaierror)) or 'refused' in str(reason).lower()
                if op in OPS_DO and not never_sent:            # it may have run on the hub: never send a change twice
                    self.last_error = 'No answer in time from the hub. It may or may not have arrived: look again before pressing again.'
                    raise HubError(self.last_error)
                if attempt == 1: continue
                self.last_error = 'lost the hub (%s)' % str(reason)[:80]; raise HubError(self.last_error)
            if st == 401:
                with self.lock:
                    if self.ses is ses: self.ses = None
                if r.get('error') == 'revoked': raise HubError('This Brainstem was revoked on the hub. Pair it again (Settings).')
                if attempt == 1: continue
            if st != 200: self.last_error = r.get('error') or 'HTTP %d' % st; raise HubError(self.last_error)
            out = json.loads(aead_open(ses['s2c'], lb2_nonce(n), base64.b64decode(r['c']), (ses['sid'] + '/r').encode()))
            if out.get('n') != n: raise HubError('answer out of order')
            self.last_error = ''; self.last_ok = time.time()
            return out.get('res')
        raise HubError('the hub did not take the session')


HUB = Hub()
OPS_LOOK = {'bs_hello', 'bs_overview', 'bs_waiting', 'status', 'queue', 'room', 'routes', 'hello', 'sc_list'}
OPS_DO = {'bs_answer', 'bs_room_tools', 'room_do', 'chat', 'queue_pause', 'queue_resume'}       # sc_open goes only through /screen below
OP_TIMEOUT = {'chat': 330, 'room_do': 60}


# =============================================================================== the window (127.0.0.1 only)
TOKEN = secrets.token_urlsafe(24)
NONCE = secrets.token_urlsafe(18)


class UI(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'
    def log_message(self, *a): pass
    def send(self, code, body, ctype='application/json'):
        data = body if isinstance(body, bytes) else json.dumps(body).encode('utf-8')
        self.send_response(code); self.send_header('Content-Type', ctype); self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store'); self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'nonce-%s'; img-src 'self' data:" % NONCE)
        self.end_headers(); self.wfile.write(data)
    def _ok_caller(self):
        host = (self.headers.get('Host') or '').lower()                 # no DNS rebinding: only our own address
        if host not in ('127.0.0.1:%d' % self.server.server_port, 'localhost:%d' % self.server.server_port): return False
        o = self.headers.get('Origin')
        if o is not None and o.lower() not in ('http://127.0.0.1:%d' % self.server.server_port, 'http://localhost:%d' % self.server.server_port): return False
        return self.client_address[0] in ('127.0.0.1', '::1')
    def do_GET(self):
        if not self._ok_caller(): return self.send(403, {'error': 'refused'})
        p = self.path.split('?')[0]
        if p == '/' + TOKEN or p == '/' + TOKEN + '/':
            with open(os.path.join(HERE, 'brainstem.html'), 'rb') as f: html = f.read()
            return self.send(200, html.replace(b'{{TOKEN}}', TOKEN.encode()).replace(b'{{NONCE}}', NONCE.encode()), 'text/html; charset=utf-8')
        if p == '/icon.ico' and os.path.isfile(os.path.join(HERE, 'brainstem.ico')):
            with open(os.path.join(HERE, 'brainstem.ico'), 'rb') as f: return self.send(200, f.read(), 'image/x-icon')
        self.send(404, {'error': 'not found'})
    def do_POST(self):
        if not self._ok_caller(): return self.send(403, {'error': 'refused'})
        p = self.path.split('?')[0]
        if not p.startswith('/api/') or not hmac.compare_digest(p[5:5 + len(TOKEN)].encode('utf-8', 'replace'), TOKEN.encode()): return self.send(403, {'error': 'refused'})
        what = p[5 + len(TOKEN):].strip('/')
        try:
            n = int(self.headers.get('Content-Length') or 0)
            b = json.loads(self.rfile.read(n).decode('utf-8')) if 0 < n < 2000000 else {}
        except ValueError: return self.send(400, {'error': 'bad request'})
        try:
            if what == 'state':
                c = conf_load()
                return self.send(200, {'paired': bool(c.get('device')), 'name': c.get('name', ''), 'hub': c.get('hub', ''), 'hub_code': c.get('hub_code', ''),
                                       'addrs': HUB.addresses(c) if c else [], 'extra_addrs': c.get('extra_addrs', []), 'last_addr': HUB.last_addr,
                                       'last_error': HUB.last_error, 'version': VERSION, 'paired_at': c.get('paired', ''), 'pc': socket.gethostname()})
            if what == 'pair':
                c = HUB.pair(b.get('hub'), b.get('code'), b.get('name'))
                return self.send(200, {'ok': True, 'hub': c['hub'], 'hub_code': c['hub_code']})
            if what == 'addrs':
                c = conf_load()
                if not c: raise HubError('Pair first.')
                c['extra_addrs'] = [a for a in (_clean_addr(x) for x in (b.get('addrs') or [])) if a][:6]; conf_save(c)
                return self.send(200, {'ok': True})
            if what == 'quit':
                threading.Thread(target=lambda: (time.sleep(0.3), os._exit(0)), daemon=True).start(); return self.send(200, {'ok': True})
            if what == 'forget':
                if os.path.isfile(CONF_FILE): os.remove(CONF_FILE)
                HUB.ses = None; return self.send(200, {'ok': True})
            if what == 'screen':                                          # Dec 9: Screens - a one-use link from the hub, opened here
                res = HUB.call('sc_open', {'node': str(b.get('node') or '')[:64]}, 30)
                if res.get('error'): return self.send(200, {'error': res['error']})
                path = str(res.get('path') or '')
                if not re.match(r'^/lb-open\?t=[A-Za-z0-9_-]{20,}$', path): return self.send(200, {'error': 'the hub sent no usable Screens link'})
                tls_host = re.sub(r'[^A-Za-z0-9.-]', '', str(res.get('tls_host') or ''))
                if tls_host and res.get('tls_port'): url = 'https://%s:%d%s' % (tls_host, int(res['tls_port']), path)
                else: url = 'http://%s:%d%s' % (HUB.last_addr, int(res.get('port') or 8194), path)
                open_screen(url)
                return self.send(200, {'ok': True, 'pc': res.get('pc', '')})
            if what == 'op':
                op = str(b.get('op') or '')
                if op not in OPS_LOOK | OPS_DO: return self.send(400, {'error': 'not an op Brainstem sends'})
                res = HUB.call(op, b.get('args') if isinstance(b.get('args'), dict) else {}, OP_TIMEOUT.get(op, 25))
                return self.send(200, {'res': res, 'via': HUB.last_addr})
        except HubError as e: return self.send(200, {'error': str(e), 'offline': True})
        except Exception as e: return self.send(200, {'error': 'Brainstem error: %s' % str(e)[:200]})
        self.send(404, {'error': 'not found'})


def open_screen(url):
    """Dec 9: a PC's screen in its own big Edge window (own profile, so the viewer's cookie stays apart from Brainstem's)"""
    if WIN:
        for exe in (os.path.join(os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)'), r'Microsoft\Edge\Application\msedge.exe'),
                    os.path.join(os.environ.get('ProgramFiles', r'C:\Program Files'), r'Microsoft\Edge\Application\msedge.exe')):
            if os.path.isfile(exe):
                subprocess.Popen([exe, '--app=' + url, '--user-data-dir=' + os.path.join(DATA, 'screens'), '--start-maximized', '--no-first-run'],
                                 creationflags=0x08000000); return
    webbrowser.open(url)


def open_window(url):
    if WIN:
        for exe in (os.path.join(os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)'), r'Microsoft\Edge\Application\msedge.exe'),
                    os.path.join(os.environ.get('ProgramFiles', r'C:\Program Files'), r'Microsoft\Edge\Application\msedge.exe')):
            if os.path.isfile(exe):
                prof = os.path.join(DATA, 'window')
                subprocess.Popen([exe, '--app=' + url, '--user-data-dir=' + prof, '--window-size=1280,860', '--no-first-run'],
                                 creationflags=0x08000000); return
    webbrowser.open(url)


def main():
    os.makedirs(DATA, exist_ok=True)
    run_file = os.path.join(DATA, 'running.json')
    try:                                                           # already running: open its window again
        old = json.load(open(run_file, encoding='utf-8'))
        req = urllib.request.Request('http://127.0.0.1:%d/api/%s/state' % (int(old['port']), old['token']), data=b'{}',
                                     headers={'Content-Type': 'application/json'}, method='POST')
        with urllib.request.urlopen(req, timeout=2) as r:
            if json.loads(r.read().decode('utf-8')).get('version'):
                open_window('http://127.0.0.1:%d/%s' % (int(old['port']), old['token'])); return
    except (OSError, ValueError, KeyError, TypeError): pass
    try: os.remove(run_file)                                       # left over from a crash, or another program has that port
    except OSError: pass
    srv = None
    for port in range(UI_PORT, UI_PORT + 20):
        try: srv = ThreadingHTTPServer(('127.0.0.1', port), UI); break
        except OSError: continue
    if not srv: print('No free port for the Brainstem window.'); return
    srv.daemon_threads = True
    with open(run_file, 'w', encoding='utf-8') as f: json.dump({'port': srv.server_port, 'token': TOKEN, 'pid': os.getpid()}, f)
    url = 'http://127.0.0.1:%d/%s' % (srv.server_port, TOKEN)
    print('Brainstem %s on %s' % (VERSION, url.split('/' + TOKEN)[0]))
    if '--no-window' not in sys.argv: open_window(url)
    try: srv.serve_forever()
    except KeyboardInterrupt: pass
    finally:
        try: os.remove(run_file)
        except OSError: pass


if __name__ == '__main__':
    main()

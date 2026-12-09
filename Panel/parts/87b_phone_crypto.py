# ----------------------------------------------------------------------------- phone door v2 crypto (block F11-S)
# Standard library only. NIST P-256 for two jobs:
#   - ECDSA verify: the phone signs with its own key, made inside the phone's security chip (Android Keystore) and never
#     copyable. The hub keeps only the PUBLIC half, so nothing taken from the hub can pretend to be the phone.
#   - ECDH: a fresh key pair on both sides for every session, so a key that leaks later cannot open recorded traffic.
# HKDF-SHA256 (RFC 5869) turns the ECDH secret into the two session keys (phone->hub and hub->phone).
# The hub signs its half of the handshake with its existing RSA key (sign_bytes), which the phone pinned at pairing.
import hashlib as _h2, hmac as _hm2, os as _os2

P256_P = 0xffffffff00000001000000000000000000000000ffffffffffffffffffffffff
P256_A = P256_P - 3
P256_B = 0x5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604b
P256_N = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
P256_G = (0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296, 0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5)


def _p_inv(a, m=P256_P): return pow(a, m - 2, m)
def p256_on_curve(pt):
    if pt is None: return False
    x, y = pt
    return 0 <= x < P256_P and 0 <= y < P256_P and (y * y - (x * x * x + P256_A * x + P256_B)) % P256_P == 0
# Jacobian coordinates (X, Y, Z): x = X/Z^2, y = Y/Z^3. None = the point at infinity.
def _j_double(P):
    if P is None: return None
    X, Y, Z = P; p = P256_P
    if Y == 0: return None
    S = 4 * X * Y * Y % p; Z2 = Z * Z % p
    M = 3 * (X - Z2) * (X + Z2) % p                                     # a = -3
    X3 = (M * M - 2 * S) % p; Y3 = (M * (S - X3) - 8 * Y * Y * Y * Y) % p; Z3 = 2 * Y * Z % p
    return (X3, Y3, Z3)
def _j_add(P, Q):
    if P is None: return Q
    if Q is None: return P
    p = P256_P; X1, Y1, Z1 = P; X2, Y2, Z2 = Q
    Z1s, Z2s = Z1 * Z1 % p, Z2 * Z2 % p
    U1, U2 = X1 * Z2s % p, X2 * Z1s % p; S1, S2 = Y1 * Z2s * Z2 % p, Y2 * Z1s * Z1 % p
    if U1 == U2: return _j_double(P) if S1 == S2 else None
    H = (U2 - U1) % p; R = (S2 - S1) % p; H2 = H * H % p; H3 = H * H2 % p
    X3 = (R * R - H3 - 2 * U1 * H2) % p; Y3 = (R * (U1 * H2 - X3) - S1 * H3) % p; Z3 = H * Z1 * Z2 % p
    return (X3, Y3, Z3)
def _j_affine(P):
    if P is None: return None
    X, Y, Z = P; zi = _p_inv(Z); zi2 = zi * zi % P256_P
    return (X * zi2 % P256_P, Y * zi2 * zi % P256_P)
def p256_mul(k, pt):
    """k * pt (affine in, affine out). Plain double-and-add: fine for a hub answering a few phones."""
    k %= P256_N
    if k == 0 or pt is None: return None
    R, Q = None, (pt[0], pt[1], 1)
    while k:
        if k & 1: R = _j_add(R, Q)
        Q = _j_double(Q); k >>= 1
    return _j_affine(R)
def p256_add(a, b): return _j_affine(_j_add(None if a is None else (a[0], a[1], 1), None if b is None else (b[0], b[1], 1)))


# ---- encodings
_SPKI_P256 = bytes.fromhex('3059301306072a8648ce3d020106082a8648ce3d030107034200')   # the fixed start of an X.509 P-256 public key
def p256_raw(pt): return b'\x04' + pt[0].to_bytes(32, 'big') + pt[1].to_bytes(32, 'big')
def p256_point(data):
    """a P-256 public key from 65 raw bytes (04 x y) or the 91-byte X.509 form Android's getEncoded() gives; checked on the curve"""
    if len(data) == 91 and data[:26] == _SPKI_P256: data = data[26:]
    if len(data) != 65 or data[0] != 4: raise ValueError('not a P-256 public key')
    pt = (int.from_bytes(data[1:33], 'big'), int.from_bytes(data[33:], 'big'))
    if not p256_on_curve(pt): raise ValueError('point is not on the curve')
    return pt
def _der_ints(sig):
    """(r, s) from a DER ECDSA signature (what Java's SHA256withECDSA gives)"""
    def read(b, i):
        if b[i] != 0x02: raise ValueError('der')
        n = b[i + 1]
        if n & 0x80 or n == 0 or n > 33: raise ValueError('der')
        return int.from_bytes(b[i + 2:i + 2 + n], 'big'), i + 2 + n
    if len(sig) < 8 or sig[0] != 0x30 or sig[1] != len(sig) - 2: raise ValueError('der')
    r, i = read(sig, 2); s, i = read(sig, i)
    if i != len(sig): raise ValueError('der')
    return r, s
def ecdsa_verify(pub, msg, sig):
    """True if sig (DER) is a valid P-256 ECDSA SHA-256 signature of msg by pub (point)"""
    try: r, s = _der_ints(sig)
    except (ValueError, IndexError): return False
    if not (1 <= r < P256_N and 1 <= s < P256_N): return False
    e = int.from_bytes(_h2.sha256(msg).digest(), 'big'); w = _p_inv(s, P256_N)
    pt = p256_add(p256_mul(e * w % P256_N, P256_G), p256_mul(r * w % P256_N, pub))
    return pt is not None and pt[0] % P256_N == r
def ecdh_new():
    """a fresh ECDH key pair: (secret int, public point)"""
    while True:
        k = int.from_bytes(_os2.urandom(32), 'big')
        if 1 <= k < P256_N: return k, p256_mul(k, P256_G)
def ecdh_shared(k, pub):
    pt = p256_mul(k, pub)
    if pt is None: raise ValueError('bad shared point')
    return pt[0].to_bytes(32, 'big')
def hkdf(ikm, salt, info, n):
    prk = _hm2.new(salt or b'\x00' * 32, ikm, _h2.sha256).digest(); out, t, i = b'', b'', 1
    while len(out) < n:
        t = _hm2.new(prk, t + info + bytes([i]), _h2.sha256).digest(); out += t; i += 1
    return out[:n]
def lb2_nonce(counter): return b'\x00\x00\x00\x00' + int(counter).to_bytes(8, 'big')

# release.py - makes a signed Local-Brain release (block E7). Runs on the maker's PC only; uses Python's standard library.
#
#   python release.py keygen                      makes the release key once: Keys\release-key.json (PRIVATE, never shipped,
#                                                 never in the repo) and Panel\release_pub.json (public, ships with the app)
#   python release.py build <setup folder> <out folder> --version 50.1 --notes "what changed" [--min-from 50.0]
#                                                 -> Local-Brain-50.1.zip, manifest.json, manifest.sig in <out folder>
# Then publish those three files as a GitHub release under exampleuser/Local-Brain (Build-Release.ps1 prints the command).
import base64, hashlib, json, math, os, random, sys, time, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('LOCALAI_ROOT') or os.path.dirname(HERE)
KEY = os.path.join(ROOT, 'Keys', 'release-key.json')
PUB = os.path.join(ROOT, 'Panel', 'release_pub.json')
DIGEST = bytes.fromhex('3031300d060960864801650304020105000420')


def _is_prime(n, rounds=40):
    if n < 2: return False
    for p in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
        if n % p == 0: return n == p
    d, r = n - 1, 0
    while d % 2 == 0: d //= 2; r += 1
    rnd = random.SystemRandom()
    for _ in range(rounds):
        x = pow(rnd.randrange(2, n - 2), d, n)
        if x in (1, n - 1): continue
        for _ in range(r - 1):
            x = pow(x, 2, n)
            if x == n - 1: break
        else: return False
    return True


def keygen():
    if os.path.isfile(KEY): print('the release key already exists:', KEY); return
    rnd = random.SystemRandom(); e = 65537
    def prime(bits):
        while True:
            c = rnd.getrandbits(bits) | (3 << (bits - 2)) | 1
            if _is_prime(c): return c
    while True:
        p, q = prime(1536), prime(1536); phi = (p - 1) * (q - 1)
        if p != q and math.gcd(e, phi) == 1 and (p * q).bit_length() == 3072: break
    n = p * q; d = pow(e, -1, phi)
    os.makedirs(os.path.dirname(KEY), exist_ok=True)
    with open(KEY, 'w', encoding='utf-8') as f: json.dump({'n': '%x' % n, 'e': e, 'd': '%x' % d, 'made': time.strftime('%Y-%m-%d %H:%M')}, f)
    nb = n.to_bytes((n.bit_length() + 7) // 8, 'big')
    with open(PUB, 'w', encoding='utf-8') as f:
        json.dump({'v': 1, 'alg': 'RSA-3072 PKCS1 v1.5 SHA-256', 'n': base64.b64encode(nb).decode(), 'e': e, 'id': hashlib.sha256(nb).hexdigest()[:16]}, f, indent=1)
    print('made the release key. PRIVATE (keep it, back it up, never upload it):', KEY)
    print('public half (ships with the app):', PUB)


def sign(data):
    k = json.load(open(KEY, encoding='utf-8')); n, d = int(k['n'], 16), int(k['d'], 16); kl = (n.bit_length() + 7) // 8
    t = DIGEST + hashlib.sha256(data).digest()
    em = b'\x00\x01' + b'\xff' * (kl - len(t) - 3) + b'\x00' + t
    return base64.b64encode(pow(int.from_bytes(em, 'big'), d, n).to_bytes(kl, 'big')).decode()


def build(src, out, version, notes, min_from):
    if not os.path.isfile(KEY): raise SystemExit('no release key: run  python release.py keygen  first')
    if not os.path.isfile(os.path.join(src, 'Setup.bat')): raise SystemExit('%s is not a setup folder (no Setup.bat): run Build-Setup-Folder.ps1 first' % src)
    os.makedirs(out, exist_ok=True)
    zname = 'Local-Brain-%s.zip' % version; zpath = os.path.join(out, zname); files = {}
    with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED) as z:
        for r, _, fs in os.walk(src):
            for f in sorted(fs):
                p = os.path.join(r, f); rel = os.path.relpath(p, src).replace('\\', '/')
                data = open(p, 'rb').read(); files[rel] = hashlib.sha256(data).hexdigest()
                zi = zipfile.ZipInfo(rel, (2020, 1, 1, 0, 0, 0)); zi.compress_type = zipfile.ZIP_DEFLATED; z.writestr(zi, data)
    man = {'name': 'Local-Brain', 'version': version, 'min_from': min_from, 'notes': notes, 'made': time.strftime('%Y-%m-%d %H:%M'),
           'zip': zname, 'zip_sha256': hashlib.sha256(open(zpath, 'rb').read()).hexdigest(), 'files': files}
    body = json.dumps(man, sort_keys=True, separators=(',', ':')).encode('utf-8')
    with open(os.path.join(out, 'manifest.json'), 'wb') as f: f.write(body)
    with open(os.path.join(out, 'manifest.sig'), 'w', encoding='utf-8') as f: f.write(sign(body))
    print('release %s: %s (%d files), manifest.json, manifest.sig in %s' % (version, zname, len(files), out))


if __name__ == '__main__':
    a = sys.argv[1:]
    opt = lambda k, d='': a[a.index(k) + 1] if k in a and a.index(k) + 1 < len(a) else d
    if a[:1] == ['keygen']: keygen()
    elif a[:1] == ['build'] and len(a) >= 3: build(a[1], a[2], opt('--version') or sys.exit('give --version'), opt('--notes'), opt('--min-from', '50.0'))
    else: print(__doc__ if __doc__ else open(__file__).read().split('\nimport')[0])

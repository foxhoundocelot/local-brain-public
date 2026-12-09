"""scrub_check.py - the one privacy check for anything that leaves this hub: the setup folder, a release zip, the public repo.

    python scrub_check.py <folder or .zip> [--site <site.json>] [--max 60]

Exit 0 = clean, 1 = something private was found (each hit: file, line, what), 2 = it could not run.

It holds no names itself (so it can ship and be public). The names come from THIS hub's own site.json at run time:
every PC under "pcs", hub.host, owner.name / owner.account, every share host under "storage", plus
release.private_words (extra words, e.g. a nickname). release.allow_words / release.allow_emails are let through.
Fixed rules on top: private LAN addresses, Tailscale addresses and *.ts.net names, \\\\host\\share paths,
C:\\Users\\<name>, e-mail addresses, API keys / private keys, private file names, anything from Brain\\.
Keys are never printed in full.
"""
import io, json, os, re, sys, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('LOCALAI_ROOT') or os.path.dirname(HERE)
BS = '\\'

KEY_RX = re.compile(r'sk-ant-[\w-]{10,}|sk-or-v1-[0-9a-f]{20,}|sk-proj-[\w-]{20,}|nvapi-[\w-]{20,}|gsk_\w{20,}|csk-\w{20,}|AIza[\w-]{30,}'
                    r'|AQ\.Ab8[\w-]{10,}|ghp_\w{20,}|github_pat_\w{20,}|hf_[A-Za-z0-9]{30,}|BSA[\w-]{25,}|tsk_[\w-]{20,}'
                    r'|-----BEGIN [A-Z ]*PRIVATE KEY')
DENY_NAME = re.compile(r'^(site|panel-config|nodes|users|hub_pub|hub|sign-key|signing|release-key|hub-sign-key|tokens-log|usage|usage-models|inventory'
                       r'|harness|make-jobs|model-watch|scorecards|transcripts|selftest|power-sweep|dispatch-test|nav-use|remote|admin-helpers'
                       r'|backup-status)\.json$|^neuron\.ini$|^keypass\.txt$|\.(log|key|pem|pfx|p12|jks|keystore)$', re.I)
SKIP_EXT = {'.zip', '.ico', '.png', '.jpg', '.jpeg', '.gif', '.webp', '.exe', '.dll', '.pyd', '.wav', '.mp3', '.ogg', '.glb', '.fbx',
            '.pdf', '.ttf', '.woff', '.woff2'}
# private IPv4 ranges (a whole address; prefixes like "192.168." in code are fine). Network / broadcast addresses are fine.
LAN_RX = re.compile(r'(?<![\d.])(10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})(?![\d.])')
LAN_OK = {'10.254.254.254'}      # the usual "which address would I use" trick (a UDP socket is connected, no packet is sent)
TS_RX = re.compile(r'(?<![\d.])100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}(?![\d.])')
TS_OK = {'100.64.0.0', '100.100.100.100', '100.101.102.103', '100.127.255.255'}
TSNAME_RX = re.compile(r'\b([a-z0-9-]+)\.ts\.net\b', re.I)
TSNAME_OK = {'example', 'tailnet', 'your-tailnet', 'tail-scale', 'yourname'}
UNC_RX = re.compile(r'(?<![\w\\:.}\)%/$>])(?:\\\\){1,2}([A-Za-z][\w-]{2,})(?:\\){1,2}[\w$]')
UNC_OK = {'LOCALHOST', 'STORAGE-PC', 'PC-NAME', 'HUB-PC', 'SERVER', 'HOST', 'COMPUTERNAME', 'WSL', 'WSL$', 'TSCLIENT'}
HOME_RX = re.compile(r'[A-Za-z]:(?:\\){1,2}Users(?:\\){1,2}([\w. -]+?)(?=\\|/|\'|"|\s|$)', re.I)
HOME_OK = {'public', 'default', 'all users', 'you', 'yourname', 'your-name', 'name', 'user', 'username', '<you>', '<name>'}
MAIL_RX = re.compile(r'[\w.+-]+@([\w-]+\.)+[A-Za-z]{2,}')
PLACEHOLDER = 'PROJECT' + '-EMAIL'      # Local-Brain-Setup's LICENSE / README / Install-Hub until the project e-mail exists
MAIL_OK_DOMAINS =('example.com', 'example.org', 'example.net', 'example.invalid', 'users.noreply.github.com', 'anthropic.com')


def load_site(path):
    try:
        with open(path, encoding='utf-8-sig') as f: return json.load(f)
    except Exception: return {}


def private_words(site):
    """the names that identify THIS cluster and its owner, from site.json"""
    w = set()
    for pc in (site.get('pcs') or {}): w.add(str(pc))
    for k in ('host',): w.add(str((site.get('hub') or {}).get(k) or ''))
    for k in ('name', 'account'): w.add(str((site.get('owner') or {}).get(k) or ''))
    def walk(v):
        if isinstance(v, str):
            m = re.match(r'^(?:\\\\|//)([^\\/]+)', v) or re.match(r'^https?://([^:/]+)', v)
            if m: w.add(m.group(1))
        elif isinstance(v, list):
            for x in v: walk(x)
        elif isinstance(v, dict):
            for x in v.values(): walk(x)
    walk(site.get('storage') or {})
    for x in ((site.get('release') or {}).get('private_words') or []): w.add(str(x))
    allow = {str(x).lower() for x in ((site.get('release') or {}).get('allow_words') or [])}
    generic = {'localhost', '127.0.0.1', 'storage-pc', 'pc-name', 'hub-pc', ''}
    return sorted({x.strip() for x in w if len(x.strip()) >= 4 and x.strip().lower() not in allow | generic}, key=len, reverse=True)


def word_rx(words):
    if not words: return None
    return re.compile('(?<![A-Za-z0-9])(' + '|'.join(re.escape(x) for x in words) + ')(?![A-Za-z0-9])', re.I)


def mask(s): return s[:6] + '...' if len(s) > 6 else s


def check_text(rel, text, wrx, allow_mail):
    hits = []
    for n, line in enumerate(text.splitlines(), 1):
        def add(kind, what): hits.append('%s:%d  %s: %s' % (rel, n, kind, what))
        # Dec 4 (modular-core): embedded files (url(data:...;base64,...), e.g. a font in a look's CSS) are not keys
        keyline = re.sub(r'data:[\w./+-]+;base64,[A-Za-z0-9+/=]+', 'data:', line)
        for m in KEY_RX.finditer(keyline): add('looks like a key', mask(m.group(0)))
        if PLACEHOLDER in line: add('placeholder not filled in', '<%s> (the project e-mail goes there)' % PLACEHOLDER)
        if wrx:
            for m in wrx.finditer(line): add('names this cluster / its owner', m.group(1))
        for m in LAN_RX.finditer(line):
            ip = m.group(1)
            if not ip.endswith(('.0', '.255')) and ip not in LAN_OK: add('LAN address', ip)
        for m in TS_RX.finditer(line):
            if m.group(0) not in TS_OK: add('Tailscale address', m.group(0))
        for m in TSNAME_RX.finditer(line):
            if m.group(1).lower() not in TSNAME_OK: add('Tailscale name', m.group(0))
        for m in UNC_RX.finditer(line):
            if m.group(1).upper() not in UNC_OK and not m.group(1).startswith('$'): add('share path', m.group(0))
        for m in HOME_RX.finditer(line):
            nm = m.group(1).strip().lower()
            if nm not in HOME_OK and not nm.startswith(('$', '%', '{', '<')): add('a user folder', m.group(0))
        for m in MAIL_RX.finditer(line):
            a = m.group(0).lower()
            if a.split('@', 1)[1].endswith(MAIL_OK_DOMAINS) or a in allow_mail: continue
            if re.match(r'^[\w.-]+@\d', a) or a.endswith(('.png', '.jpg', '.js', '.py')): continue      # pkg@1.2, file@2x.png
            add('e-mail address', m.group(0))
    return hits


def files_of(target):
    """(relative path, bytes) for every file in a folder or zip"""
    if os.path.isfile(target) and target.lower().endswith('.zip'):
        with zipfile.ZipFile(target) as z:
            for n in z.namelist():
                if not n.endswith('/'): yield n, z.read(n)         # inner zips (embedded Python) are binaries: name check only
        return
    if os.path.isfile(target):
        with open(target, 'rb') as fh: yield os.path.basename(target), fh.read()
        return
    for r, dirs, fs in os.walk(target):
        dirs[:] = [d for d in dirs if d != '.git']
        for f in fs:
            p = os.path.join(r, f)
            with open(p, 'rb') as fh: yield os.path.relpath(p, target).replace(BS, '/'), fh.read()


def scan(target, site_path=None):
    site = load_site(site_path or os.path.join(ROOT, 'Panel', 'site.json'))
    words = private_words(site)
    wrx = word_rx(words)
    allow_mail = {str(x).lower() for x in ((site.get('release') or {}).get('allow_emails') or [])}
    hits = []
    for rel, data in files_of(target):
        parts = rel.split('/')
        if 'Brain' in parts[:-1]: hits.append('%s  from Brain\\' % rel)
        if DENY_NAME.search(parts[-1]): hits.append('%s  private file' % rel)
        if os.path.splitext(rel)[1].lower() in SKIP_EXT or b'\x00' in data[:4096]: continue
        hits += check_text(rel, data.decode('utf-8', 'ignore'), wrx, allow_mail)
    return hits, words


def main(a):
    if not a or a[0] in ('-h', '--help'): print(__doc__); return 2
    target = a[0]
    opt = lambda k, d=None: a[a.index(k) + 1] if k in a and a.index(k) + 1 < len(a) else d
    if not os.path.exists(target): print('scrub_check: %s does not exist' % target); return 2
    if opt('--site') and not os.path.isfile(opt('--site')): print('scrub_check: no site.json at %s' % opt('--site')); return 2
    hits, words = scan(target, opt('--site'))
    if not words: print('scrub_check: WARNING - no site.json names found, only the fixed rules were used.')
    if hits:
        mx = int(opt('--max', '60'))
        print('scrub_check: REFUSED - %d private thing(s) in %s:' % (len(hits), target))
        for h in hits[:mx]: print('  ' + h)
        if len(hits) > mx: print('  ... and %d more' % (len(hits) - mx))
        return 1
    print('scrub_check: clean (%s; %d names from site.json checked).' % (target, len(words)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

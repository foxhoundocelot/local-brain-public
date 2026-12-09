# bigbrain_ui.py - Thoth's own front end: a sidebar (skills, agent roles, memory notes, hand-offs, the Callosum
# board, quick prompts) beside the 120B's normal llama.cpp chat page. Plain Python 3, no packages.
#
#   python bigbrain_ui.py            serves http://127.0.0.1:8087 (bigbrain.py start runs it; Tailscale serve points here)
#
# "/" is the sidebar page; it shows the chat page (/index.html) in a frame. Every other path is passed through to
# llama-server on 127.0.0.1:8086 untouched (streaming answers included), so the frame is on the same address and the
# sidebar's "Use in chat" can type into the chat box. /lb/api/... are the sidebar's own read-only calls; they read the same
# folders as skills_mcp.py and refuse the same secret files. Nov 29 2026 (Claude, big-brain-120b branch).
# Dec 1 2026: anything but this PC's own browser (e.g. Tailscale serve on 8443) must sign in with the owner PIN first.
import base64, datetime, glob, hashlib, hmac, http.client, json, os, re, subprocess, sys, threading, time, urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import skills_mcp as sm                                          # skills(), memories(), read(), SECRET, ROOT

PORT = int(os.environ.get('BB_UI_PORT', '8087'))
MEDIA = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp', '.mp4': 'video/mp4', '.webm': 'video/webm',
         '.mp3': 'audio/mpeg', '.flac': 'audio/flac', '.wav': 'audio/wav'}
SMALL = ('127.0.0.1', int(os.environ.get('BB_SMALL_PORT', '8080')))     # Local-Brain's chat AI on the M40: Minerva
LLAMA = ('127.0.0.1', int(os.environ.get('BB_PORT', '8086')))
HANDOFF = os.path.join(sm.ROOT, 'Handoff')
BOARD = os.path.join(sm.ROOT, 'Callosum', 'chats')
HOP = {'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization', 'te', 'trailers', 'transfer-encoding', 'upgrade'}
QUICK = ['Where are we on <project>? Use find_notes and the newest hand-off.',
         'What is on the Callosum board right now, and is any PC free for a test?',
         'Search the web for <topic> and give me the links.',
         'Check this with Claude (ask_claude) before you answer: <question>',
         'Which skill fits this job, and what does it say to do first? <job>']


def handoffs():
    files = [p for p in glob.glob(os.path.join(HANDOFF, '*.yaml')) + glob.glob(os.path.join(HANDOFF, '*.md')) if not sm.SECRET.search(p)]
    files.sort(key=os.path.getmtime, reverse=True)
    return [{'name': os.path.basename(p), 'when': time.strftime('%b %d %H:%M', time.localtime(os.path.getmtime(p)))} for p in files[:25]]


def board():
    out, now = [], datetime.datetime.now().astimezone()
    for p in sorted(glob.glob(os.path.join(BOARD, '*.json'))):
        try:
            with open(p, encoding='utf-8-sig') as f: d = json.load(f)
        except Exception: continue
        holds = d.get('holds') or []
        try: until = datetime.datetime.fromisoformat(str(d.get('done_by')))
        except Exception: until = None
        live = bool(holds) and until is not None and until + datetime.timedelta(minutes=15) > now
        if not live and (not until or now - until > datetime.timedelta(hours=24)): continue
        out.append({'chat': d.get('chat') or os.path.basename(p)[:-5], 'doing': str(d.get('doing') or '')[:160], 'holds': holds,
                    'until': until.strftime('%H:%M') if until else '', 'live': live})
    out.sort(key=lambda x: not x['live'])
    return out


def claude_live():
    """True when Local-Brain has Thoth's routes (89zr_bigbrain.py): asking Claude works"""
    try:
        req = urllib.request.Request('http://127.0.0.1:8190/api/bigbrain/web', data=b'{}', headers={'Content-Type': 'application/json'})
        urllib.request.urlopen(req, timeout=3); return True
    except urllib.error.HTTPError as e: return e.code != 404
    except Exception: return False


def made():
    """newest Studio jobs (pictures, video, music, sfx) and voice lines, newest first"""
    out = []
    try:
        with urllib.request.urlopen('http://127.0.0.1:8190/api/studio', timeout=10) as r: jobs = json.loads(r.read().decode('utf-8', 'replace')).get('jobs') or []
    except Exception: jobs = []
    for j in jobs[:10]:
        link = sm.lb_link(j.get('url') or '')
        out.append({'kind': j.get('kind'), 'status': j.get('status'), 'prompt': (j.get('prompt') or '')[:160], 'node': j.get('node') or '',
                    'link': link, 'when': (j.get('added') or '')[5:16]})
    vdir = os.path.join(sm.MADE, 'Voice')
    for f in sorted(glob.glob(os.path.join(vdir, '*.wav')), reverse=True)[:5]:
        n = os.path.basename(f)
        out.append({'kind': 'voice', 'status': 'done', 'prompt': n[16:-4].replace('_', ' '), 'node': 'Dell',
                    'link': '/lb/made?f=' + urllib.parse.quote('Voice/' + n), 'when': '%s-%s %s:%s' % (n[4:6], n[6:8], n[9:11], n[11:13])})
    return sorted(out, key=lambda x: x['when'], reverse=True)[:12]


# ---- Nov 29: on / off / away state, Start and Free-the-P40 buttons, and the idle unload (no chat for IDLE_MIN minutes)
BB_PY = os.path.join(HERE, 'bigbrain.py')
AWAY = os.path.join(sm.ROOT, 'BigBrain', 'away.json')
IDLE_MIN = float(os.environ.get('BIGBRAIN_IDLE_MIN', '120'))      # 0 = never unload by itself
ACT = {'t': time.time(), 'tokens': None, 'starting': 0.0}


def away_read():
    try:
        with open(AWAY, encoding='utf-8') as f: return json.load(f)
    except (OSError, ValueError): return {}


def away_write(**kw):
    d = away_read(); d.update(kw); d['at'] = time.strftime('%Y-%m-%d %H:%M:%S')
    with open(AWAY + '.tmp', 'w', encoding='utf-8', newline='') as f: json.dump(d, f, indent=1)
    os.replace(AWAY + '.tmp', AWAY)


def llama_state():
    try:
        with urllib.request.urlopen('http://%s:%d/health' % LLAMA, timeout=3) as r: return 'running' if r.status == 200 else 'loading'
    except urllib.error.HTTPError as e: return 'loading' if e.code == 503 else 'stopped'
    except Exception: return 'loading' if time.time() - ACT['starting'] < 900 else 'stopped'


def run_bb(*args):
    flags = 0x00000008 | 0x00000200 | 0x08000000
    try: subprocess.Popen([sys.executable, BB_PY] + list(args), cwd=HERE, creationflags=flags | 0x01000000, close_fds=True)
    except OSError: subprocess.Popen([sys.executable, BB_PY] + list(args), cwd=HERE, creationflags=flags, close_fds=True)


def small_up():
    try:
        with urllib.request.urlopen('http://%s:%d/health' % SMALL, timeout=3) as r: return r.status == 200
    except Exception: return False


SMALL_INFO = {'t': 0, 'name': '', 'prompt': ''}
SMALL_TOOLS = ('skills_', 'local-brain_')          # what Minerva gets on this page (= Thoth's tools)


def small_info():
    if time.time() - SMALL_INFO['t'] > 300:
        try:
            with urllib.request.urlopen('http://%s:%d/props' % SMALL, timeout=5) as r: d = json.loads(r.read())
            SMALL_INFO['name'] = os.path.basename(str(d.get('model_alias') or d.get('model_path') or '').replace(chr(92), '/')).replace('.gguf', '')
        except Exception: pass
        try: SMALL_INFO['prompt'] = sm.system_prompt('small')
        except Exception: pass
        SMALL_INFO['t'] = time.time()
    return SMALL_INFO


def target():
    """Thoth while it runs, else Minerva (Local-Brain's chat AI), else Thoth's address (-> the off page)"""
    if llama_state() == 'running': return LLAMA
    return SMALL if small_up() else LLAMA


def bb_state():
    st = llama_state(); a = away_read()
    left = max(0, round(IDLE_MIN - (time.time() - ACT['t']) / 60)) if IDLE_MIN and st == 'running' else None
    su = small_up()
    return {'llama': st, 'away': a.get('state') or '', 'why': a.get('why') or '', 'since': a.get('since') or '', 'back_at': a.get('back_at') or '',
            'idle_min': IDLE_MIN, 'idle_left': left, 'brain': 'big' if st == 'running' else ('small' if su else 'none'),
            'small': su, 'small_name': small_info()['name'] if su else ''}


def tokens_total():
    try:
        with urllib.request.urlopen('http://%s:%d/metrics' % LLAMA, timeout=5) as r: m = r.read().decode('utf-8', 'replace')
        return sum(float(x) for x in re.findall(r'^llamacpp:(?:prompt_tokens_total|tokens_predicted_total)\s+([\d.e+]+)', m, re.M))
    except Exception: return None


def idle_watch():
    """no chat for IDLE_MIN minutes: unload, so the P40 and the asset queue get the card back"""
    while True:
        time.sleep(60)
        try:
            if not IDLE_MIN or llama_state() != 'running' or away_read().get('state') in ('away', 'coming back'): ACT['t'] = time.time(); ACT['tokens'] = None; continue
            t = tokens_total()
            if t is not None and t != ACT['tokens']:
                if ACT['tokens'] is not None: ACT['t'] = time.time()
                ACT['tokens'] = t
            if time.time() - ACT['t'] > IDLE_MIN * 60:
                run_bb('stop'); time.sleep(5)
                away_write(state='unloaded', why='no chat for %d minutes, so the P40 went back to the asset queue' % IDLE_MIN, since=time.strftime('%H:%M'))
                ACT['t'] = time.time()
        except Exception: pass


OFF_PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<style>body{margin:0;height:100vh;display:grid;place-items:center;background:#0e0e0f;color:#e6e6e6;font:15px/1.5 system-ui,sans-serif;text-align:center}
button{font:inherit;color:#e6e6e6;background:#1f1f23;border:1px solid #c9a86a;border-radius:10px;padding:10px 18px;cursor:pointer;margin-top:14px}
.dim{color:#9a9aa2;font-size:13px;max-width:420px}</style>
<div><h3 id=t>Both brains are off</h3><div class=dim>Local-Brain's chat AI (Minerva) is not answering - it may be restarting.</div><div class=dim id=d></div><button id=b>Start Thoth</button><div class=dim id=n></div></div>
<script>
const $=s=>document.querySelector(s);
async function tick(){const s=await fetch('/lb/api/state').then(r=>r.json()).catch(()=>null); if(!s) return;
 if(s.llama==='running'){location.reload();return}
 if(s.llama==='loading'){$('#t').textContent='Loading Thoth...';$('#d').textContent='About 1-3 minutes (longer if the model left memory). The page opens by itself.';$('#b').style.display='none';return}
 if(s.away==='away'){$('#t').textContent='Thoth lent the P40 out';$('#d').textContent=(s.why||'')+' (since '+s.since+'). It comes back by itself when that is done.';$('#b').textContent='Come back now'}
 else if(s.away==='coming back'){$('#t').textContent='Thoth is coming back';$('#d').textContent='Waiting for the P40 to be free.';$('#b').style.display='none'}
 else if(s.away==='unloaded'){$('#d').textContent=s.why+' (at '+s.since+').'}}
$('#b').onclick=async()=>{$('#b').disabled=true;const r=await fetch('/lb/api/start',{method:'POST'}).then(r=>r.json()).catch(e=>({error:String(e)}));$('#n').textContent=r.error||r.message||'';setTimeout(tick,1500)};
tick();setInterval(tick,10000);
</script>"""


def side():
    rows = sm.skills()
    return {'skills': [{'name': n, 'kind': k, 'about': w[:300]} for n, k, w, _ in rows if k != 'agent role'],
            'agents': [{'name': n, 'kind': k, 'about': w[:300]} for n, k, w, _ in rows if k == 'agent role'],
            'memory': [{'name': n, 'about': w[:300]} for n, _, w, _ in sm.memories()],
            'handoffs': handoffs(), 'board': board(), 'quick': QUICK, 'made': made(),
            'claude': {'live': claude_live(), 'per_day': 20}, 'at': time.strftime('%H:%M'), 'bb': bb_state()}


def read_one(kind, name):
    if kind == 'skill': return sm.read(sm.find(name, sm.skills())[3])
    if kind == 'memory': return sm.read(sm.find(name, sm.memories())[3])
    if kind == 'handoff':
        n = os.path.basename(name or '')
        if n != name or not n.endswith(('.yaml', '.md')): raise ValueError('Unknown hand-off.')
        return sm.read(os.path.join(HANDOFF, n))
    raise ValueError('Unknown kind.')


# ---- Dec 1 2026 (security check): sign-in. Tailscale serve forwards 8443 here, and every path reaches the chat AI, whose
# tools can queue Local-Brain runner jobs. So anything that is not this PC's own browser must sign in with the owner PIN
# (the same PIN as Local-Brain's LAN / Tailscale sign-in, checked the same way, 5 wrong tries = 15 min lockout).
USERS_FILE = os.environ.get('BB_USERS_FILE') or os.path.join(sm.ROOT, 'Brain', 'users.json')     # env: tests only


def _owner_id():
    """Dec 8 (public build): the owner's account id like the panel's _ws_owner_guess - site.json owner.id, else the one account
    users.json marks as the owner, else 'owner'"""
    try:
        with open(os.path.join(sm.ROOT, 'Panel', 'site.json'), encoding='utf-8-sig') as f: v = (json.load(f).get('owner') or {}).get('id')
    except (OSError, ValueError, AttributeError): v = None
    if v: return re.sub(r'[^a-z0-9_-]', '', str(v).lower())[:30] or 'owner'
    try:
        with open(USERS_FILE, encoding='utf-8-sig') as f: u = json.load(f)
        own = [k for k, x in u.items() if isinstance(x, dict) and x.get('owner')] if isinstance(u, dict) else []
        if len(own) == 1: return own[0]
    except (OSError, ValueError): pass
    return 'owner'


OWNER_ID = os.environ.get('BB_OWNER_ID') or _owner_id()     # env: tests only
SESS, FAILS, GATE_LOCK = {}, {}, threading.Lock()
SESS_DAYS = 7
FWD = ('x-forwarded-for', 'x-forwarded-host', 'x-forwarded-proto', 'forwarded', 'tailscale-user-login', 'tailscale-user-name',
       'tailscale-funnel-request')
LOGIN_HTML = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Thoth - sign in</title>
<style>body{margin:0;height:100vh;display:grid;place-items:center;background:#0e0e0f;color:#e6e6e6;font:15px/1.5 system-ui,sans-serif;text-align:center}
input,button{font:inherit;color:#e6e6e6;background:#1f1f23;border:1px solid #c9a86a;border-radius:10px;padding:10px 14px;margin-top:12px}
input{width:11em;text-align:center;letter-spacing:.2em}.dim{color:#9a9aa2;font-size:13px;max-width:420px;min-height:1.5em}</style>
<form id=f><h3>Thoth</h3><div class=dim>Type the owner PIN (the same one as Local-Brain's sign-in).</div>
<input id=p type=password inputmode=numeric autocomplete=current-password autofocus><br><button>Sign in</button><div class=dim id=m></div></form>
<script>
document.getElementById('f').onsubmit=async e=>{e.preventDefault();const m=document.getElementById('m');m.textContent='';
 const r=await fetch('/lb/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({pin:document.getElementById('p').value})})
  .then(r=>r.json()).catch(e=>({error:String(e)}));
 if(r.ok) location.reload(); else m.textContent=r.error||'Sign-in failed.'};
</script>"""


def pin_hash(pin, salt): return hashlib.sha256(('lb-ws:%s:%s' % (salt, pin)).encode()).hexdigest()     # = Local-Brain's pin_hash


def owner_pin():
    try:
        with open(USERS_FILE, encoding='utf-8-sig') as f: o = (json.load(f) or {}).get(OWNER_ID) or {}
    except (OSError, ValueError, AttributeError): return None
    return o if o.get('pin') and not o.get('pin_lost') else None


def is_this_pc(h):
    """this PC's own browser on http://127.0.0.1:<port>: loopback address, a loopback Host and no proxy / Tailscale headers.
    Tailscale serve keeps the .ts.net Host and adds X-Forwarded-* and Tailscale-User-*; a DNS-rebinding page has its own Host."""
    if h.client_address[0] not in ('127.0.0.1', '::1'): return False
    if (h.headers.get('Host') or '').lower() not in ('127.0.0.1:%d' % PORT, 'localhost:%d' % PORT, '[::1]:%d' % PORT): return False
    return not any(h.headers.get(k) is not None for k in FWD)


def caller_key(h):
    return (h.headers.get('X-Forwarded-For') or h.client_address[0]).split(',')[0].strip()[:64] or '?'


def signed_in(h):
    m = re.search(r'(?:^|;\s*)bb_s=([A-Za-z0-9_-]{20,})', h.headers.get('Cookie') or '')
    if not m: return False
    k = hashlib.sha256(m.group(1).encode()).hexdigest()
    with GATE_LOCK:
        exp = SESS.get(k)
        if exp and exp < time.time(): SESS.pop(k, None); exp = None
    return bool(exp)


def login_try(h, pin):
    """-> (code, body, cookie or None)"""
    key, now = caller_key(h), time.time()
    with GATE_LOCK:
        for d in (FAILS.get(key), FAILS.get('*')):
            if d and d[1] > now: return 429, {'error': 'Too many wrong PINs: try again in %d min.' % (int(d[1] - now) // 60 + 1)}, None
    o = owner_pin()
    if not o: return 403, {'error': 'No owner PIN is set: set it on the hub (Local-Brain, Users page) first.'}, None
    if not hmac.compare_digest(pin_hash(str(pin or ''), o.get('salt', '')), str(o['pin'])):
        with GATE_LOCK:
            for k2, limit in ((key, 5), ('*', 20)):               # per caller, and all callers together (they all come via 127.0.0.1)
                d = FAILS.get(k2) or [0, 0.0]
                if d[1] and d[1] <= now: d = [0, 0.0]
                d[0] += 1
                if d[0] >= limit: d = [0, now + 900]
                FAILS[k2] = d
        print('Thoth sign-in: wrong PIN from %s' % key, flush=True)
        return 403, {'error': 'Wrong PIN.'}, None
    tok = base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip('=')
    with GATE_LOCK:
        FAILS.pop(key, None)
        for k2 in [k2 for k2, e in SESS.items() if e < now]: del SESS[k2]
        SESS[hashlib.sha256(tok.encode()).hexdigest()] = now + SESS_DAYS * 86400
    secure = '; Secure' if (h.headers.get('X-Forwarded-Proto') or '').lower() == 'https' else ''
    print('Thoth sign-in: %s signed in for %d days' % (key, SESS_DAYS), flush=True)
    return 200, {'ok': True}, 'bb_s=%s; Path=/; Max-Age=%d; HttpOnly; SameSite=Strict%s' % (tok, SESS_DAYS * 86400, secure)


class H(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'                                  # close after each answer: streamed answers need no length

    def log_message(self, *a): pass

    def reply(self, code, body, ctype='application/json'):
        if not isinstance(body, bytes): body = json.dumps(body).encode()
        self.send_response(code); self.send_header('Content-Type', ctype); self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store'); self.end_headers(); self.wfile.write(body)

    def gate(self):
        """True = go on. Other web pages are refused for everyone; anything but this PC's own browser must be signed in."""
        path = urllib.parse.urlparse(self.path).path
        o = self.headers.get('Origin')
        if o is not None and urllib.parse.urlparse(o).netloc.lower() != (self.headers.get('Host') or '').lower():
            self.reply(403, {'error': 'Refused: another web page cannot use Thoth.'}); return False
        sfs = (self.headers.get('Sec-Fetch-Site') or '').lower()
        nav = self.command == 'GET' and path == '/' and (self.headers.get('Sec-Fetch-Mode') or '').lower() == 'navigate'
        if sfs in ('cross-site', 'same-site') and not nav:
            self.reply(403, {'error': 'Refused: another web page cannot use Thoth.'}); return False
        if is_this_pc(self) or signed_in(self): return True
        if self.command == 'POST' and path == '/lb/login': return True
        if self.command == 'GET' and (self.headers.get('Sec-Fetch-Mode') or 'navigate').lower() == 'navigate' and not path.startswith('/lb/api/'):
            self.reply(200, LOGIN_HTML.encode(), 'text/html; charset=utf-8')
        else: self.reply(401, {'error': 'Sign in first: open Thoth page and type the owner PIN.', 'login': True})
        return False

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if not self.gate(): return
        if u.path == '/':
            with open(os.path.join(HERE, 'bigbrain_ui.html'), 'rb') as f: return self.reply(200, f.read(), 'text/html; charset=utf-8')
        if u.path == '/lb/api/side':
            try: return self.reply(200, side())
            except Exception as e: return self.reply(500, {'error': str(e)})
        if u.path == '/lb/api/read':
            q = urllib.parse.parse_qs(u.query)
            try: return self.reply(200, {'text': sm.cut(read_one((q.get('kind') or [''])[0], (q.get('name') or [''])[0]))})
            except Exception as e: return self.reply(400, {'error': str(e)})
        if u.path == '/lb/api/state': return self.reply(200, bb_state())
        if u.path == '/lb/card':                     # a finished TCG card picture, through the panel's /api/cards/png
            try:
                with urllib.request.urlopen('http://127.0.0.1:8190/api/cards/png?' + u.query, timeout=30) as r: return self.reply(200, r.read(), 'image/png')
            except Exception: return self.reply(404, {'error': 'no card picture'})
        if u.path == '/lb/made':                     # a finished Studio / voice file, through the panel's /api/made (Assets\Made only)
            f = (urllib.parse.parse_qs(u.query).get('f') or [''])[0]
            ext = os.path.splitext(f)[1].lower()
            if ext not in MEDIA: return self.reply(404, {'error': 'not a media file'})
            try:
                with urllib.request.urlopen('http://127.0.0.1:8190/api/made?f=' + urllib.parse.quote(f), timeout=60) as r: data = r.read()
            except Exception: return self.reply(404, {'error': 'not found'})
            return self.reply(200, data, MEDIA[ext])
        self.proxy()

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        if not self.gate(): return
        if u.path == '/lb/login':
            n = int(self.headers.get('Content-Length') or 0)
            try: pin = json.loads(self.rfile.read(min(n, 4096)) or b'{}').get('pin')
            except (ValueError, AttributeError): pin = None
            code, body, cookie = login_try(self, pin)
            data = json.dumps(body).encode()
            self.send_response(code); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(data)))
            if cookie: self.send_header('Set-Cookie', cookie)
            self.send_header('Cache-Control', 'no-store'); self.end_headers(); self.wfile.write(data); return
        if u.path in ('/lb/api/start', '/lb/api/stop'):
            o = self.headers.get('Origin')
            if o and urllib.parse.urlparse(o).netloc != self.headers.get('Host'): return self.reply(403, {'error': 'not from this page'})
            st = llama_state()
            if u.path == '/lb/api/start':
                if st != 'stopped': return self.reply(200, {'message': 'It is already %s.' % st})
                ACT['starting'] = time.time(); ACT['t'] = time.time(); run_bb('start')
                return self.reply(200, {'message': 'Starting. About 1-3 minutes; it checks the Callosum board and frees the P40 first.'})
            if st == 'stopped': return self.reply(200, {'message': 'It is already off.'})
            run_bb('stop'); return self.reply(200, {'message': 'Stopping: the P40 and the asset queue get the card back.'})
        ACT['t'] = time.time()                       # a chat message through this page counts as use
        self.proxy()
    def do_PUT(self):
        if self.gate(): self.proxy()
    def do_DELETE(self):
        if self.gate(): self.proxy()
    def do_OPTIONS(self):
        if self.gate(): self.proxy()

    def proxy(self):
        n = int(self.headers.get('Content-Length') or 0)
        body = self.rfile.read(n) if n else None
        to = target()
        hdrs = {k: v for k, v in self.headers.items() if k.lower() not in HOP and k.lower() not in ('host', 'cookie')}
        hdrs['Host'] = '%s:%d' % to
        if 'Origin' in hdrs: hdrs['Origin'] = 'http://%s:%d' % to           # llama-server allows its own address
        if to == SMALL and self.command == 'GET' and urllib.parse.urlparse(self.path).path == '/props':
            return self.small_props(hdrs)
        if to == SMALL and self.command == 'GET' and urllib.parse.urlparse(self.path).path == '/tools':
            return self.small_tools(hdrs)
        try:
            c = http.client.HTTPConnection(*to, timeout=3600)
            c.request(self.command, self.path, body=body, headers=hdrs)
            r = c.getresponse()
        except OSError:
            return self.reply(502, OFF_PAGE.encode(), 'text/html; charset=utf-8')
        self.send_response(r.status, r.reason)
        for k, v in r.getheaders():
            if k.lower() not in HOP and k.lower() != 'content-length': self.send_header(k, v)
        self.send_header('Connection', 'close'); self.end_headers()
        try:
            while True:
                chunk = r.read1(65536)
                if not chunk: break
                self.wfile.write(chunk); self.wfile.flush()
        except (BrokenPipeError, ConnectionError): pass
        finally: c.close()

    def small_tools(self, hdrs):
        """Minerva gets the same tools as Thoth (skills + local-brain). Its own page keeps all of them, but the Windows
        desktop and Blender tools are ~7.5k tokens of its 16k context: with them the house rules + tools filled it after a few steps."""
        hdrs = {k: v for k, v in hdrs.items() if k.lower() != 'accept-encoding'}
        try:
            c = http.client.HTTPConnection(*SMALL, timeout=30); c.request('GET', self.path, headers=hdrs); r = c.getresponse(); d = json.loads(r.read())
        except Exception: return self.reply(502, {'error': 'Minerva is not answering'})
        if isinstance(d, list): d = [t for t in d if str(t.get('tool') or '').startswith(SMALL_TOOLS)]
        return self.reply(200, json.dumps(d).encode())

    def small_props(self, hdrs):
        """Minerva's /props with Thoth's house rules + skills as its default system message"""
        hdrs = {k: v for k, v in hdrs.items() if k.lower() != 'accept-encoding'}
        try:
            c = http.client.HTTPConnection(*SMALL, timeout=30); c.request('GET', self.path, headers=hdrs); r = c.getresponse(); d = json.loads(r.read())
        except Exception: return self.reply(502, OFF_PAGE.encode(), 'text/html; charset=utf-8')
        ui = d.get('ui_settings') if isinstance(d.get('ui_settings'), dict) else {}
        if not ui.get('systemMessage') and small_info()['prompt']: ui['systemMessage'] = small_info()['prompt']
        d['ui_settings'] = ui
        return self.reply(200, json.dumps(d).encode())


if __name__ == '__main__':
    threading.Thread(target=idle_watch, daemon=True).start()
    srv = ThreadingHTTPServer(('127.0.0.1', PORT), H); srv.daemon_threads = True
    print('Thoth UI on http://127.0.0.1:%d (chat on %s:%d)' % (PORT, LLAMA[0], LLAMA[1]), flush=True)
    srv.serve_forever()

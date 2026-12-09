# ----------------------------------------------------------------------------- web server
# Audit A1/A16/A71 (Nov 22): the front door. Every request (GET and POST) goes through Handler.gate():
#  - the Host header must be this panel (127.0.0.1 / localhost, plus this PC's own name and addresses when LAN use is on):
#    stops "DNS rebinding", where a web page renames its own site to point at 127.0.0.1;
#  - an Origin header, when there is one, must be this panel exactly (the old check compared only the port, so
#    http://any-site:8190 could drive the panel from the owner's browser);
#  - browsers mark requests that come from another site (Sec-Fetch-Site: cross-site / same-site): refused, except simply
#    opening the panel's start page from a link;
#  - with LAN use on, another PC must sign in once with the owner PIN (POST /api/login, cookie for 7 days, 5 wrong PINs
#    = 15 minutes locked out). This PC (127.0.0.1) never needs to sign in. Scripts on this PC that call the panel
#    (Run-Queue, Rollback-Update, localbrain_mcp) send no Origin and keep working.
#  - Nov 25 (Tailscale only): site.json panel.away = "tailscale" lets Tailscale devices in (same PIN sign-in) while the home
#    network and the internet stay refused unless LAN use is on. A Tailscale device = its address is in 100.64.0.0/10 AND it
#    came in on this PC's own Tailscale address (so a home-network PC cannot pass by faking a 100.x source). The panel then
#    listens on 0.0.0.0 (needs a restart); the firewall rule (Tools\Phone-Full-Panel-On.bat) lets in 100.64.0.0/10 only.
import http.cookies, ipaddress
PANEL_BOUND = {'host': ''}                                  # the address the panel listens on (set by main)
LAN_SESS_FILE = J(PANEL_DIR, 'lan-sessions.json')         # only hashes of the cookies, never the cookies themselves
LAN_LOCK = threading.Lock()
LAN_SESS, LAN_FAILS = {}, {}
_ls = load_json(LAN_SESS_FILE, {})
if isinstance(_ls, dict): LAN_SESS.update({k: v for k, v in _ls.items() if isinstance(v, dict) and float(v.get('exp') or 0) > time.time()})
CHAT_TOOLS_RO = ('cluster_status', 'node_detail', 'queue_status', 'recent_log', 'services_status', 'storage_status', 'usage_today')
def _is_loop(ip): return ip == '::1' or str(ip).startswith('127.')
TS_NET = ipaddress.ip_network('100.64.0.0/10')
def _is_ts(ip):
    try: return ipaddress.ip_address(str(ip or '').split('%')[0]) in TS_NET
    except ValueError: return False
def panel_away_on():
    """Nov 25: the full panel for Tailscale devices (site.json panel.away = tailscale; Tools\\Phone-Full-Panel-On.bat sets it)"""
    return str(site('panel.away', 'off') or 'off').lower() == 'tailscale'
def door_kind(client_ip, local_ip):
    """'loop' = this PC; 'tailnet' = a Tailscale device that came in on this PC's own Tailscale address; 'net' = anything else"""
    if _is_loop(client_ip): return 'loop'
    if _is_ts(client_ip) and _is_ts(local_ip): return 'tailnet'
    return 'net'
def door_open_for(kind):
    """may this kind of caller use the panel at all (before the PIN sign-in)?"""
    return kind == 'loop' or bool(CFG.get('lan')) or (kind == 'tailnet' and panel_away_on())
def panel_bind_host(): return '0.0.0.0' if (CFG.get('lan') or panel_away_on()) else '127.0.0.1'
def panel_host_ok(netloc, remote, names=None, local=''):
    """is this Host (or Origin's host:port) our own panel? names: may this caller use the PC's names and addresses
    (default: LAN use on); local: the address the request came in on (a Tailscale device may type the hub's 100.x address)"""
    try:
        s = urllib.parse.urlsplit('//' + str(netloc)); name = (s.hostname or '').lower(); port = s.port or 80
    except ValueError: return False
    if port != PORT: return False
    if name in ('127.0.0.1', 'localhost', '::1'): return True
    if names is None: names = bool(CFG.get('lan'))
    if not names: return False
    if local and name == str(local).lower(): return True
    hn = (socket.gethostname() or '').lower()
    if name in (hn, hn + '.local'): return True
    try:
        if name in hub_addresses(): return True
    except Exception: pass
    return bool(remote and hn and name.split('.')[0] == hn)     # e.g. the Tailscale name desktop-x.tailnet.ts.net (another PC must sign in anyway)
LOGIN_HTML = b'''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Local-Brain sign in</title>
<style>body{background:#000;color:#ddd;font:16px Bahnschrift,Segoe UI,sans-serif;display:flex;min-height:100vh;align-items:center;justify-content:center;margin:0}
.b{border:1px solid #444;border-radius:8px;padding:24px 28px;max-width:340px}h1{font-size:20px;margin:0 0 10px;color:#f90}input,button{font:inherit;padding:8px 10px;border-radius:5px;border:1px solid #555;background:#111;color:#eee}
button{background:#f90;color:#000;border:0;margin-left:6px;cursor:pointer}#m{margin-top:10px;color:#e88;min-height:1.2em}</style></head>
<body><div class="b"><h1>Local-Brain</h1><p>This PC is not the hub. Type the owner PIN once to use Local-Brain from here (you stay signed in for 7 days).</p>
<form id="f"><input id="p" type="password" inputmode="numeric" autocomplete="current-password" placeholder="PIN" autofocus><button>Sign in</button></form><div id="m"></div></div>
<script>document.getElementById('f').onsubmit=async e=>{e.preventDefault();const r=await fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({pin:document.getElementById('p').value})});
const j=await r.json().catch(()=>({}));if(r.ok)location.reload();else document.getElementById('m').textContent=j.error||('HTTP '+r.status);};</script></body></html>'''
class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'
    def log_message(self, *a): pass
    def send(self, code, body, ctype='application/json'):
        if not isinstance(body, (bytes, bytearray)): body = json.dumps(body).encode()
        self.send_response(code); self.send_header('Content-Type', ctype); self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store'); self.end_headers(); self.wfile.write(body)
    def body(self):
        n = int(self.headers.get('Content-Length') or 0)
        try: return json.loads(self.rfile.read(n).decode('utf-8') or '{}') if n else {}
        except ValueError: return {}
    def lan_signed_in(self):
        c = http.cookies.SimpleCookie()
        try: c.load(self.headers.get('Cookie') or '')
        except http.cookies.CookieError: return False
        tok = c['lb_s'].value if 'lb_s' in c else ''
        if not tok: return False
        with LAN_LOCK: s = LAN_SESS.get(hashlib.sha256(tok.encode()).hexdigest())
        return bool(s and float(s.get('exp') or 0) > time.time())
    def gate(self, method, path):
        """audit A1/A16: True when this request may go on; otherwise the refusal has been sent (see the notes above Handler)"""
        if getattr(self, '_nui', None): return True               # a Neuron window's relay: checked by the node door (90a)
        try: local = self.connection.getsockname()[0]
        except (AttributeError, OSError, IndexError, TypeError): local = ''
        kind = door_kind(self.client_address[0], local)
        remote = kind != 'loop'
        names = bool(CFG.get('lan')) or (kind == 'tailnet' and panel_away_on())
        host = self.headers.get('Host')
        if (host is None and remote) or (host is not None and not panel_host_ok(host, remote, names, local)):
            self.send(403, {'error': 'Refused: that address is not this Local-Brain.'}); return False
        org = self.headers.get('Origin')
        if org is not None:
            o = urllib.parse.urlsplit(org)
            if o.scheme != 'http' or not panel_host_ok(o.netloc, remote, names, local):
                self.send(403, {'error': 'Refused: another web page cannot use Local-Brain.'}); return False
        sfs = (self.headers.get('Sec-Fetch-Site') or '').lower()
        if sfs in ('cross-site', 'same-site') and not (method == 'GET' and path in ('/', '/index.html') and (self.headers.get('Sec-Fetch-Mode') or '').lower() == 'navigate'):
            self.send(403, {'error': 'Refused: another web page cannot use Local-Brain.'}); return False
        if remote:
            if not door_open_for(kind):
                self.send(403, {'error': 'Only this PC%s can use Local-Brain (LAN use is off).' % (' and Tailscale devices' if panel_away_on() else '')}); return False
            if path == '/api/login' and method == 'POST': return True
            if not self.lan_signed_in():
                if method == 'GET' and not path.startswith('/api/'): self.send(200, LOGIN_HTML, 'text/html; charset=utf-8')
                else: self.send(401, {'error': 'Sign in first: open Local-Brain\'s page on this PC and type the owner PIN.', 'login': True})
                return False
        return True
    def local_only(self):
        """anything that changes the PC: only through the front door (this PC, or a signed-in PC when LAN use is on)"""
        return self.gate('POST', urllib.parse.urlparse(self.path).path)
    def lan_login(self):
        ip = self.client_address[0]
        if _is_loop(ip): return self.send(200, {'ok': True, 'message': 'This PC never needs to sign in.'})
        with LAN_LOCK:
            f = LAN_FAILS.get(ip)
            if f and f[1] > time.time(): return self.send(429, {'error': 'Too many wrong PINs from this PC: try again in %d min.' % (int(f[1] - time.time()) // 60 + 1)})
        b = self.body(); o = users_load().get(OWNER_ID) or {}
        if not o.get('pin'): return self.send(403, {'error': 'Set an owner PIN on the Dell first (Users page), then sign in here.'})
        left = pin_locked(OWNER_ID, ip)                                   # Dec 1: the same count as the node door and Neuron windows
        if left: return self.send(429, {'error': 'Too many wrong PINs: try again in %d min.' % left})
        if not hmac.compare_digest(pin_hash(str(b.get('pin') or ''), o.get('salt', '')), o['pin']):
            pin_failed(OWNER_ID, ip)
            with LAN_LOCK:
                f = LAN_FAILS.get(ip) or [0, 0.0]; f[0] += 1
                if f[0] >= 5: f = [0, time.time() + 900]
                LAN_FAILS[ip] = f
            plog('LAN sign-in: wrong PIN from %s' % ip); return self.send(403, {'error': 'Wrong PIN.'})
        tok = base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip('=')
        with LAN_LOCK:
            LAN_FAILS.pop(ip, None); t = time.time()
            for k in [k for k, v in LAN_SESS.items() if float(v.get('exp') or 0) < t]: del LAN_SESS[k]
            LAN_SESS[hashlib.sha256(tok.encode()).hexdigest()] = {'exp': t + 7 * 86400, 'ip': ip, 'at': time.strftime('%Y-%m-%d %H:%M')}
            snap = dict(LAN_SESS)
        try: save_json(LAN_SESS_FILE, snap)
        except OSError as e: plog('LAN sign-in: could not save the sign-ins (%s); they last until a restart' % e)
        plog('LAN sign-in: %s signed in for 7 days' % ip)
        body = json.dumps({'ok': True}).encode()
        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(body)))
        self.send_header('Set-Cookie', 'lb_s=%s; Path=/; Max-Age=604800; HttpOnly; SameSite=Strict' % tok)
        self.send_header('Cache-Control', 'no-store'); self.end_headers(); self.wfile.write(body)

    def panel_away_set(self):
        """POST /api/panel_away {"on": true|false}: Tools\\Phone-Full-Panel-On/Off.bat. This PC only, never a web page or a relay."""
        if (not _is_loop(self.client_address[0]) or getattr(self, '_nui', None) or self.headers.get('Origin') is not None
                or self.headers.get('Sec-Fetch-Site') is not None):
            return self.send(403, {'error': 'Only a program on this PC can switch this.'})
        on = bool(self.body().get('on'))
        site_set('panel.away', 'tailscale' if on else 'off')
        plog('full panel over Tailscale switched %s' % ('ON' if on else 'off'))
        need = panel_bind_host() != PANEL_BOUND.get('host')
        return self.send(200, {'ok': True, 'on': on, 'bound': PANEL_BOUND.get('host'), 'restart_needed': need,
                               'message': ('Tailscale devices can use the full panel (owner PIN).' if on else 'Only this PC (and LAN, if LAN use is on).')
                                          + (' Takes effect after the next Local-Brain restart.' if need else '')})

    def do_GET(self):
        u = urllib.parse.urlparse(self.path); q = urllib.parse.parse_qs(u.query); g = lambda k, d='': (q.get(k) or [d])[0]
        if not self.gate('GET', u.path): return
        if ext_raw_handle(self, 'GET', u): return                      # Nov 22: raw routes (the ComfyUI tab), after the gate
        USER_TL.id = OWNER_ID; USER_TL.proj = None; USER_TL.caller = self.client_address[0]      # Dec 1: for the PIN lockout
        if ext_handle(self, 'GET', u, q): return                       # E3: extension routes first (lb_extras, plugins)
        if u.path.startswith(('/api/chats', '/api/memory')):          # v38: which workspace
            try: user_bind(g('user'), g('pin')); proj_bind(g('project'))      # F1: and which project
            except PermissionError as e: return self.send(403, {'error': str(e)})
        try:
            if u.path == '/api/agents': return self.send(200, agents_state())
            if u.path == '/api/reference': return self.send(200, {'servers': ref_books()})
            if u.path == '/api/users': return self.send(200, {'users': users_public(), 'brain': dict(BRAIN), 'ws_paid': bool(CFG.get('ws_paid'))})
            if u.path in ('/', '/index.html'):
                with open(J(HERE, 'panel.html'), 'rb') as f: return self.send(200, ext_page(f.read()), 'text/html; charset=utf-8')
            if u.path == '/api/state': return self.send(200, state())
            if u.path == '/api/presets': return self.send(200, presets_with_nodes())
            if u.path == '/api/nodes': return self.send(200, nodes_state())
            if u.path == '/api/dispatch': return self.send(200, dispatch_state())
            if u.path == '/api/remote': return self.send(200, remote_state())
            if u.path == '/api/vision': return self.send(200, vision_state())
            if u.path == '/api/aitools': return self.send(200, aitools_state())
            if u.path == '/api/difficulty':
                lv, sc, why = difficulty([{'role': 'user', 'content': g('text')}]); return self.send(200, {'level': lv, 'score': sc, 'why': why})
            if u.path == '/api/log': return self.send(200, {'text': svc_log(g('name'), int(g('lines', '150')))})
            if u.path == '/api/image/status': return self.send(200, img_status(g('id')))
            if u.path == '/api/files/list': return self.send(200, xfer_list())               # v31: pushed files
            if u.path == '/api/cards/types': return self.send(200, maker_types())          # v30: card maker
            if u.path == '/api/cards/list': return self.send(200, maker_list())
            if u.path == '/api/cards/spec': return self.send(200, maker_spec(g('id')))      # v32d
            if u.path == '/api/cards/png':
                c = next((x for x in maker_load()['cards'] if x['id'] == g('id')), None)
                f = (c or {}).get('png') or ''
                if not f or not os.path.isfile(f) or not os.path.abspath(f).lower().startswith(os.path.abspath(MAKER_DIR).lower()): return self.send(404, {'error': 'no picture'})
                with open(f, 'rb') as fh: return self.send(200, fh.read(), 'image/png')
            if u.path == '/api/make/status':
                return self.send(200, {'jobs': [{k: v for k, v in j.items() if k != 'say'} for j in list(MAKE_JOBS.values())[-4:]]})
            if u.path == '/manifest.webmanifest':      # v29z5: makes Local-Brain installable as an app (its own taskbar icon)
                return self.send(200, json.dumps({'name': 'Local-Brain', 'short_name': 'Local-Brain', 'start_url': '/', 'scope': '/', 'display': 'standalone',
                                                  'background_color': '#141c26', 'theme_color': '#141c26',
                                                  'icons': [{'src': '/icon-%d.png' % n, 'sizes': '%dx%d' % (n, n), 'type': 'image/png', 'purpose': 'any'} for n in (192, 512)]}).encode(),
                                 'application/manifest+json')
            if u.path in ('/icon-192.png', '/icon-512.png'):
                f = J(PANEL_DIR, 'panel-' + u.path.strip('/'))
                if not os.path.isfile(f): return self.send(404, {'error': 'no icon'})
                with open(f, 'rb') as fh: return self.send(200, fh.read(), 'image/png')
            if u.path == '/favicon.ico':
                ico = J(PANEL_DIR, 'panel.ico')
                if not os.path.isfile(ico): return self.send(404, {'error': 'no icon yet'})
                with open(ico, 'rb') as f: return self.send(200, f.read(), 'image/x-icon')
            if u.path == '/api/queue/jobs': return self.send(200, {'jobs': queue_jobs(), 'characters': list(CHAR_JOBS.values())})
            if u.path == '/api/tokens': return self.send(200, tokens_report())
            if u.path == '/api/night': return self.send(200, night_state())
            if u.path == '/api/library':                                 # Dec 1 2026: a Neuron window sees only the shared ones
                if getattr(self, '_nui', None): return self.send(200, {'libraries': [{'name': n} for n in lib_names_for(False)], 'root': ''})
                return self.send(200, lib_state())
            if u.path == '/api/transcripts': return self.send(200, trans_state())
            if u.path == '/api/studio': return self.send(200, make_state())
            if u.path == '/api/inventory': return self.send(200, inv_state())
            if u.path == '/api/modelwatch': return self.send(200, watch_state())
            if u.path == '/api/made':                              # v44: a finished Studio file, for the players
                f = os.path.abspath(J(MADE_DIR, urllib.parse.unquote(dict(urllib.parse.parse_qsl(u.query)).get('f', ''))))
                if not inside(f, MADE_DIR) or not os.path.isfile(f): return self.send(404, {'error': 'not found'})
                mt = {'.mp4': 'video/mp4', '.webm': 'video/webm', '.mp3': 'audio/mpeg', '.flac': 'audio/flac', '.wav': 'audio/wav'}.get(os.path.splitext(f)[1].lower(), 'application/octet-stream')
                with open(f, 'rb') as fh: return self.send(200, fh.read(), mt)
            if u.path == '/api/chat_tool':                    # v34: the read-only chat tools, for localbrain_mcp.py (the chat AI's own page)
                # audit A71: only a program on this PC (never a browser page, a Neuron window or another PC), and only the read-only
                # status tools localbrain_mcp.py uses - CHAT_TOOLS has since grown tasks, pictures, the browser and files
                if (not _is_loop(self.client_address[0]) or getattr(self, '_nui', None) or self.headers.get('Origin') is not None
                        or self.headers.get('Sec-Fetch-Site') is not None):
                    return self.send(403, {'error': 'Only programs on this PC can use the chat tools.'})
                name = g('tool'); args = {k: v[0] for k, v in q.items() if k != 'tool'}
                if name not in CHAT_TOOLS or name not in CHAT_TOOLS_RO: return self.send(404, {'error': 'no such tool'})
                return self.send(200, {'text': call_chat_tool(name, args, {}, None)})
            if u.path == '/api/cluster_context': return self.send(200, {'text': cluster_context(), 'chars': len(cluster_context())})
            if u.path == '/api/chats': return self.send(200, {'chats': chats_list()})
            if u.path == '/api/memory': return self.send(200, {'text': mem_text(), 'facts': len(mem_facts()), 'file': mem_paths()[1], 'user': user_name()})
            if u.path == '/api/backup': return self.send(200, backup_status())
            if u.path == '/api/selftest': return self.send(200, {'running': ST['running'], 'results': ST['results'] or load_json(J(PANEL_DIR, 'selftest.json'), {}).get('results', []),
                                                                 'at': ST['at'] or load_json(J(PANEL_DIR, 'selftest.json'), {}).get('at', '')})
            if u.path == '/api/reviews': return self.send(200, {'reviews': load_json(J(QUEUE, 'reviews.json'), [])[-100:]})
            if u.path == '/api/chats/search':
                words = [w for w in g('q').lower().split() if w]; res = []
                for c in chats_list():      # plain text match, newest first: every word must appear somewhere in the chat
                    full = load_json(chat_file(c['id']), {}); texts = [c['title']] + [m.get('content', '') for m in full.get('messages', [])]
                    low = '\n'.join(texts).lower()
                    if not words or not all(w in low for w in words): continue
                    hit = next((t for t in texts if words[0] in t.lower()), ''); i = hit.lower().find(words[0])
                    res.append({**c, 'snippet': ('…' if i > 40 else '') + ' '.join(hit[max(0, i - 40):i + 120].split())})
                return self.send(200, {'chats': res[:100]})
            if u.path == '/api/chats/get':
                c = load_json(chat_file(g('id')), None)
                return self.send(200, c) if isinstance(c, dict) else self.send(404, {'error': 'not found'})
            if u.path == '/api/night/result':
                p = os.path.abspath(J(NIGHT_OUT, os.path.basename(g('name'))))
                if not os.path.isfile(p): return self.send(404, {'error': 'not found'})
                return self.send(200, {'name': os.path.basename(p), 'text': night_read(p, 400000)})
            if u.path == '/api/concept':      # a job this copy of the panel never saw: it was lost in a panel restart
                return self.send(200, {'job': CONCEPT_JOBS.get(re.sub(r'[^A-Za-z0-9_-]', '_', g('name'))) or
                                       {'status': 'failed', 'lost': True, 'error': 'Local-Brain restarted during this step; it runs again on the next pass'}})
            if u.path == '/api/views':
                nm = re.sub(r'[^A-Za-z0-9_-]', '_', (urllib.parse.parse_qs(u.query).get('name') or [''])[0])
                return self.send(200, {'pack': viewpack_state(), 'job': VIEW_JOBS.get(nm) if (nm in VIEW_JOBS or not nm) else {'status': 'lost', 'error': 'Local-Brain restarted during this step'}, 'engines': views_engines(),
                                       'gemini_back_at': time.strftime('%H:%M', time.localtime(GEM['pics_out_until'])) if time.time() < GEM['pics_out_until'] else ''})
            if u.path == '/api/models':
                return self.send(200, {'disk': models_on_disk(), 'downloads': list(DOWNLOADS.values()), 'folders': list(MODEL_DIRS), 'viewpack': viewpack_state(), 'suggested': suggested_llm(),
                                       'checkpoints': [c for c in comfy_choices('CheckpointLoaderSimple', 'ckpt_name') if 'hunyuan' not in c.lower()]})
            if u.path == '/api/comfyview':
                with urllib.request.urlopen(COMFY + '/view?' + u.query, timeout=20) as r:
                    return self.send(200, r.read(), r.headers.get('Content-Type', 'image/png'))
            if u.path == '/api/usage/models': return self.send(200, model_use_summary())   # v33: tokens per online model
            if u.path == '/api/doc':                               # v31f: a .md the chat wrote (Handoff\ or Docs\ only)
                kind, fn = g('kind'), os.path.basename(g('name'))
                d = DOC_DIRS.get(kind); path = J(d, fn) if d else ''
                if not d or not fn.lower().endswith('.md') or not os.path.isfile(path): return self.send(404, {'error': 'not found'})
                with open(path, 'rb') as f: data = f.read()
                self.send_response(200); self.send_header('Content-Type', 'text/markdown; charset=utf-8')
                self.send_header('Content-Disposition', 'attachment; filename="%s"' % fn); self.send_header('Content-Length', str(len(data)))
                self.send_header('Cache-Control', 'no-store'); self.end_headers(); self.wfile.write(data); return
            if u.path == '/api/file':
                p = os.path.abspath(g('path'))
                if not inside(p, ROOT) or not p.lower().endswith(('.png', '.jpg', '.jpeg', '.webp')) or not os.path.isfile(p):
                    return self.send(404, {'error': 'not found'})
                with open(p, 'rb') as f: return self.send(200, f.read(), 'image/' + ('png' if p.lower().endswith('.png') else 'jpeg'))
            if u.path == '/demo.png' and DEMO:
                with open(J(HERE, 'demo.png'), 'rb') as f: return self.send(200, f.read(), 'image/png')
            self.send(404, {'error': 'not found'})
        except (BrokenPipeError, ConnectionError): pass
        except Exception as e:
            try: self.send(500, {'error': str(e)})
            except OSError: pass

    def _raw_only(self, method):
        """Nov 22: PUT / DELETE exist only for raw routes (the ComfyUI tab), behind the same front door"""
        u = urllib.parse.urlparse(self.path)
        if not self.gate(method, u.path): return
        if not ext_raw_handle(self, method, u): self.send(405, {'error': 'Not allowed.'})
    def do_PUT(self): self._raw_only('PUT')
    def do_DELETE(self): self._raw_only('DELETE')
    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        if not self.local_only(): return
        if u.path == '/api/login': return self.lan_login()            # audit A16: another PC signs in with the owner PIN
        if u.path == '/api/panel_away': return self.panel_away_set()  # Nov 25: full panel over Tailscale (this PC only)
        if ext_raw_handle(self, 'POST', u): return                     # Nov 22: raw routes get the body untouched (ComfyUI uploads)
        if u.path == '/api/files/upload':                     # v31: raw file body, streamed to disk (not JSON)
            try: return self.send(200, xfer_upload(self, urllib.parse.parse_qs(u.query)))
            except Exception as e: return self.send(400, {'error': str(e)[:300]})
        b = self.body()
        USER_TL.id = OWNER_ID; USER_TL.proj = None; USER_TL.caller = self.client_address[0]      # Dec 1: for the PIN lockout
        if ext_handle(self, 'POST', u, b): return                      # E3: extension routes first
        if u.path == '/api/chat' or u.path.startswith(('/api/chats', '/api/memory')):          # v38: which workspace
            try: user_bind(b.get('user'), b.get('pin')); proj_bind(b.get('project'))      # F1: and which project
            except PermissionError as e: return self.send(403, {'error': str(e)})
        try:
            if u.path == '/api/agents': return self.send(200, agents_post(b))            # v39
            if u.path == '/api/users':                             # v38: accounts (this page is on the Dell, so it may change any of them)
                a = b.get('action')
                if a == 'create': return self.send(200, user_create(b.get('name'), b.get('pin')))
                if a == 'pin': return self.send(200, user_set(b.get('id'), pin=b.get('pin')))
                if a == 'paid': return self.send(200, user_set(b.get('id'), paid=b.get('on')))
                if a == 'delete': return self.send(200, user_set(b.get('id'), delete=True))
                if a == 'skills_get': return self.send(200, {'skills': user_skills(user_id_norm(b.get('id')) or OWNER_ID)})
                if a == 'skills': return self.send(200, user_skills_set(b.get('id'), b.get('text')))
                if a == 'ws_paid': CFG['ws_paid'] = bool(b.get('on')); save_json(CFG_FILE, CFG); return self.send(200, {'message': 'Saved.'})
                if a == 'sync': brain_sync(); return self.send(200, {'message': ('Brain copied to %s.' % BRAIN['remote']) if BRAIN['ok'] else BRAIN['error'], 'brain': dict(BRAIN)})
                raise RuntimeError('Unknown account action.')
            if u.path == '/api/service':
                name, act = b.get('name'), b.get('action')
                if name not in SERVICES and name != 'runner': raise RuntimeError('Unknown service.')
                if name == 'vision' and act in ('stop', 'start', 'restart'):
                    CFG['vision_auto'] = act != 'stop'; save_json(CFG_FILE, CFG); VISION['unloaded_at'] = 0.0
                msg = svc_stop(name) if act == 'stop' else svc_start(name)
                if act == 'restart': svc_stop(name); time.sleep(2); msg = svc_start(name)
                return self.send(200, {'message': msg})
            if u.path == '/api/workspace':
                if b.get('action') == 'read': return self.send(200, work_read(b.get('path')))
                if b.get('action') == 'delete': return self.send(200, work_delete(b.get('path')))
                raise RuntimeError('Unknown workspace action.')
            if u.path == '/api/scorecard': return self.send(200, scorecard_run())
            if u.path == '/api/cards/preview': return self.send(200, maker_row(str(b.get('kind') or ''), b.get('spec') or {}, False))    # v30
            if u.path == '/api/cards/make': return self.send(200, maker_make(str(b.get('kind') or ''), b.get('spec') or {}))
            if u.path == '/api/cards/edit': return self.send(200, maker_edit(str(b.get('id') or ''), b.get('spec') or {}))   # v32d
            if u.path == '/api/cards/action': return self.send(200, maker_action(str(b.get('id') or ''), str(b.get('action') or ''), str(b.get('note') or '')))
            if u.path == '/api/vision':
                act = b.get('action')
                if act == 'install': return self.send(200, vision_install())
                if act == 'ask': return self.send(200, vision_ask(str(b.get('path') or ''), str(b.get('question') or 'Describe this picture.'), int(b.get('max_tokens') or 500)))
                if act in ('auto_on', 'auto_off'): CFG['vision_auto'] = act == 'auto_on'; save_json(CFG_FILE, CFG); return self.send(200, vision_state())
                raise RuntimeError('Unknown vision action.')
            if u.path == '/api/start-all':
                return self.send(200, {'message': start_everything()})
            if u.path == '/api/stop-all':
                return self.send(200, {'message': stop_everything()})
            if u.path == '/api/mode':
                m = b.get('mode') if b.get('mode') in ('offline', 'free', 'hybrid') else ('hybrid' if b.get('online') else 'offline')
                CFG['mode'] = m; CFG['online'] = m != 'offline'; save_json(CFG_FILE, CFG)
                plog('mode: ' + m)
                return self.send(200, {'mode': m, 'online': CFG['online'], 'message': {'offline': 'Offline mode: nothing leaves this PC.', 'free': 'Free online mode: only free services are used.', 'hybrid': 'Hybrid mode: free services plus your subscriptions.'}[m]})
            if u.path == '/api/image': return self.send(200, img_start(b))
            if u.path == '/api/image/cancel':
                try: http_json(COMFY + '/interrupt', {}, timeout=5)
                except Exception: pass
                return self.send(200, {'message': 'Asked ComfyUI to stop the current picture.'})
            if u.path == '/api/comfy/free':
                http_json(COMFY + '/free', {'unload_models': True, 'free_memory': True}, timeout=10)
                return self.send(200, {'message': _sn('ComfyUI released its models from the ⟨PIC⟩.')})
            if u.path == '/api/remote':
                a = b.get('action')
                if a == 'settings':
                    if 'bind' in b:
                        bind = str(b.get('bind') or '').strip() or '127.0.0.1'
                        if not remote_bind_ok(bind) or bind == '0.0.0.0': raise RuntimeError('Give one address of this PC (the tunnel address), like 10.8.0.3. Not 0.0.0.0.')
                        CFG['remote_bind'] = bind
                    if 'paid' in b: CFG['remote_paid'] = bool(b['paid'])
                    if 'daily' in b: CFG['remote_daily'] = max(1, min(5000, int(b.get('daily') or 200)))
                    if 'on' in b: CFG['remote_on'] = bool(b['on'])
                    save_json(CFG_FILE, CFG)
                    remote_stop()
                    if CFG.get('remote_on'): time.sleep(0.5); remote_start()
                    return self.send(200, {'message': ('Remote door open on %s:%d.' % (CFG['remote_bind'], REMOTE_PORT)) if REMOTE['srv'] else ('Remote door off.' if not CFG.get('remote_on') else 'Remote door could not open: ' + REMOTE['error'])})
                if a == 'add':
                    did, key = remote_add_device(b.get('name'))
                    return self.send(200, {'message': 'Device added.', 'key': key, 'id': did})
                if a == 'revoke':
                    with REMOTE_LOCK:
                        d = remote_data(); rec = d['devices'].pop(str(b.get('id') or ''), None); save_json(REMOTE_FILE, d)
                    if not rec: raise RuntimeError('No such device.')
                    rlog_remote('device revoked: %s' % rec.get('name'))
                    return self.send(200, {'message': '%s can no longer get in.' % rec.get('name')})
                raise RuntimeError('Unknown action.')
            if u.path == '/api/nodes':
                a, nid = b.get('action'), str(b.get('id') or '')
                if a == 'settings':
                    for k in ('nodes_on', 'nodes_ask', 'node_judge', 'node_spare', 'node_busy', 'node_busy_medium', 'neuron_auto_update'):
                        if k in b: CFG[k] = bool(b[k])
                    save_json(CFG_FILE, CFG); return self.send(200, {'message': 'Saved.'})
                if a == 'score_all': return self.send(200, {'message': node_score_all()})
                if a == 'update_all':
                    with NODE_LOCK: ids = [k for k, r in nodes_saved().items() if r.get('approved')]
                    NODE_UPDATE_NOW.update(ids); pk = neuron_bundle()
                    return self.send(200, {'message': 'Every Neuron updates to %s as soon as it is idle (within a few seconds if it is). Each restarts itself.' % (pk['version'] or '?')})
                if a == 'dispatch': return self.send(200, {'message': dispatch_run(bool(b.get('with_hosted')), 1.0, 'buddies' if b.get('tasks') == 'buddies' else 'mixed')})
                with NODE_LOCK: rec = nodes_saved().get(nid)
                if rec is None: raise RuntimeError('No such node.')
                if a == 'approve':
                    pc = ((NODES.get(nid) or {}).get('beat') or {}).get('pair') or {}           # E4: the code on the PC's own screen
                    if pc.get('code') and pc['code'] != pair_code() and not b.get('force'):
                        raise RuntimeError('%s shows pairing code %s, but this hub\'s code is %s. It is talking to a different hub (or something is in between): not accepted.' % (rec.get('name'), pc['code'], pair_code()))
                    with NODE_LOCK: rec['approved'] = True; nodes_flush(True)
                    return self.send(200, {'message': '%s can now take work.' % rec.get('name')})
                if a == 'block':
                    with NODE_LOCK: rec['approved'] = False; nodes_flush(True)
                    return self.send(200, {'message': '%s gets no work until you accept it again.' % rec.get('name')})
                if a == 'forget':
                    with NODE_LOCK: nodes_saved().pop(nid, None); NODES.pop(nid, None); NODE_CMDS.pop(nid, None); nodes_flush(True)
                    return self.send(200, {'message': 'Forgotten. If it is still running it will show up again as new.'})
                if a == 'cmd': return self.send(200, {'message': node_cmd(nid, str(b.get('cmd') or ''), b.get('args') if isinstance(b.get('args'), dict) else {})})
                if a == 'test':
                    t0 = time.time(); ans, name, _, tm = node_chat_once([{'role': 'user', 'content': 'Say hello in five words.'}], nid, max_tokens=60, timeout=120, model=b.get('model'))
                    st = NODE_STATS.get(nid, {})
                    return self.send(200, {'message': '%s (%s) answered in %.1f s%s: %s' % (name, tm, time.time() - t0, (' (%s tok/s)' % st['tps']) if st.get('tps') else '', ans.strip()[:200])})
                if a == 'score': return self.send(200, {'message': node_score_run(nid)})
                raise RuntimeError('Unknown action.')
            if u.path == '/api/queue/add': return self.send(200, {'message': queue_add(b)})
            if u.path == '/api/queue/pause':
                p = J(QUEUE, 'PAUSED')
                if b.get('paused'): open(p, 'w').close()
                elif os.path.isfile(p): os.remove(p)
                return self.send(200, {'paused': bool(b.get('paused'))})
            if u.path == '/api/character': return self.send(200, character_start(b))
            if u.path == '/api/selfcheck':                    # v34b: picture self-check switch and how many redraws
                if 'on' in b: CFG['picture_selfcheck'] = bool(b['on'])
                if 'redos' in b: CFG['picture_redos'] = max(0, min(3, int(b['redos'])))
                save_json(CFG_FILE, CFG)
                return self.send(200, {'message': 'Saved.'})
            if u.path == '/api/chat_ai':                     # v34: cluster awareness / tools switches and the context size per Tesla mode
                for k_in, k_cfg in (('context', 'chat_context'), ('tools', 'chat_tools')):
                    if k_in in b: CFG[k_cfg] = bool(b[k_in])
                msg = []
                for k in ('ctx_m40', 'ctx_both'):
                    if k in b:
                        try: v = int(b[k])
                        except (TypeError, ValueError): return self.send(400, {'error': 'Context size must be a number.'})
                        if v not in CTX_CHOICES: return self.send(400, {'error': 'Pick one of the listed context sizes.'})
                        if CFG.get(k) != v: CFG[k] = v; msg.append(k)
                save_json(CFG_FILE, CFG)
                return self.send(200, {'message': 'Saved.' + (' The new context size is used the next time the chat AI loads (press "Load this model").' if msg else '')})
            if u.path == '/api/llm/load':
                if b.get('model'): CFG['llm_model'] = b['model']
                if b.get('device') in ('auto', 'M40', 'both'):
                    CFG['llm_device'] = b['device']
                    if b['device'] == 'M40' and GPU['target'] == 'both': GPU['target'] = CFG['gpu_target'] = 'M40'; threading.Thread(target=lambda: (time.sleep(8), svc_start('comfy')), daemon=True).start()
                    if b['device'] == 'both': GPU['target'] = CFG['gpu_target'] = 'both'; svc_stop('comfy'); time.sleep(4)
                swap_why('llama', 'you chose %s on the chat page' % CFG.get('llm_model')); save_json(CFG_FILE, CFG); svc_stop('llama'); time.sleep(2)
                swap_why('llama', 'you chose %s on the chat page' % CFG.get('llm_model'))
                return self.send(200, {'message': svc_start('llama') + ' Loading a model takes about a minute.'})
            if u.path == '/api/download': return self.send(200, download_start(b))
            if u.path == '/api/download/cancel':
                j = DOWNLOADS.get(b.get('name'))
                if j and j['status'] == 'downloading': j['status'] = 'cancelled'
                return self.send(200, {'message': 'Cancelled.'})
            if u.path == '/api/check-picture': return self.send(200, check_picture(str(b.get('path') or ''), b.get('kind') or 'prop', b.get('view') or 'front'))
            if u.path == '/api/make': return self.send(200, make_start(b))
            if u.path == '/api/unity': return self.send(200, unity_ask(b))
            if u.path == '/api/night/add': return self.send(200, night_add(b))
            if u.path == '/api/library': return self.send(200, lib_action(b))
            if u.path == '/api/transcripts': return self.send(200, trans_action(b))
            if u.path == '/api/studio': return self.send(200, make_action(b))
            if u.path == '/api/inventory': return self.send(200, inv_scan())
            if u.path == '/api/modelwatch': return self.send(200, watch_scan())
            if u.path == '/api/nodefiles': return self.send(200, nodefiles_post(b))
            if u.path == '/api/chats/save': return self.send(200, chat_save(b))
            if u.path == '/api/memory':
                if 'text' in b: mem_write(str(b['text'])); return self.send(200, {'message': 'Memory saved (%d facts).' % len(mem_facts())})
                new = mem_add(b.get('facts') or [])
                return self.send(200, {'message': ('Saved to memory: ' + '; '.join(new)) if new else 'Already in memory.', 'added': new})
            if u.path == '/api/backup':
                a = b.get('action')
                if a == 'set':
                    new = {}                    # check everything first: a bad value must not leave half the settings changed
                    try:
                        if 'target' in b:
                            if not isinstance(b['target'], (str, type(None))): raise ValueError
                            new['backup_target'] = (b['target'] or '').strip()
                        if 'hour' in b: new['backup_hour'] = max(0, min(23, int(float(b.get('hour') or 0))))
                        if 'on' in b: new['backup_on'] = bool(b.get('on'))
                        if 'keep' in b: new['backup_keep'] = max(1, min(60, int(float(b.get('keep') or BACKUP_KEEP))))
                        if 'skip' in b:
                            sk = b.get('skip') or []
                            if isinstance(sk, str): sk = sk.replace(';', '\n').splitlines()
                            if not isinstance(sk, list) or not all(isinstance(x, str) for x in sk): raise ValueError
                            new['backup_skip'] = [x.strip() for x in sk if x.strip()][:50]
                    except (TypeError, ValueError, OverflowError):
                        return self.send(400, {'error': 'Backup settings not saved: the hour and the keep count must be numbers, the location and the leave-out list text.'})
                    CFG.update(new); save_json(CFG_FILE, CFG); return self.send(200, {'message': 'Backup settings saved.'})
                if a == 'test': return self.send(200, backup_test())
                if a == 'now':
                    if BK['running'] or BK_LOCK.locked(): raise RuntimeError('A backup is already running.')
                    threading.Thread(target=backup_bg, daemon=True).start()
                    return self.send(200, {'message': 'Backup started.'})
                raise RuntimeError('Unknown backup action.')
            if u.path == '/api/selftest':
                if ST['running']: raise RuntimeError('The self-test is already running.')
                threading.Thread(target=selftest_run, args=(b.get('deep', True),), daemon=True).start()
                return self.send(200, {'message': 'Self-test started (about a minute).'})
            if u.path == '/api/review': return self.send(200, review_asset(b))
            if u.path == '/api/websearch':
                if 'brave_key' in b: CFG['brave_key'] = str(b.get('brave_key') or '').strip(); save_json(CFG_FILE, CFG)
                if b.get('test'):
                    if not CFG.get('online'): raise RuntimeError('Web search needs Free or Hybrid mode.')
                    hits, engine = web_search(str(b.get('test')))
                    return self.send(200, {'message': ('%s found %d results.' % (engine, len(hits))) if hits else 'No results: every search service refused or failed (see the panel log).', 'hits': hits})
                return self.send(200, {'message': 'Saved.'})
            if u.path == '/api/token-prices':
                cur = dict(CFG.get('token_prices') or {})
                for k in ('in', 'out', 'in2', 'out2', 'watts', 'kwh', 'pic', 'mesh', 'gpu_watts'):
                    if k in b:
                        try: cur[k] = max(0.0, float(b[k]))
                        except (TypeError, ValueError): raise RuntimeError('%s must be a number.' % k)
                for k in ('label', 'label2'):
                    if k in b: cur[k] = str(b[k])[:80]
                CFG['token_prices'] = cur; save_json(CFG_FILE, CFG); return self.send(200, {'message': 'Prices saved.'})
            if u.path == '/api/memory/extract':
                new = mem_extract(b.get('messages') or [])
                return self.send(200, {'added': new, 'message': ('Saved %d new facts to memory.' % len(new)) if new else 'Nothing new worth remembering in this chat.'})
            if u.path == '/api/chats/rename':
                c = load_json(chat_file(b.get('id')), None)
                if not isinstance(c, dict): raise RuntimeError('No such chat.')
                c['title'] = ' '.join(str(b.get('title') or '').split())[:70] or c['title']; save_json(chat_file(b.get('id')), c)
                return self.send(200, {'message': 'Renamed.'})
            if u.path == '/api/chats/delete':
                f = chat_file(b.get('id'))
                if os.path.isfile(f):
                    os.makedirs(J(chat_dir(), '_deleted'), exist_ok=True); shutil.move(f, J(chat_dir(), '_deleted', os.path.basename(f)))
                return self.send(200, {'message': 'Chat deleted (a copy is kept in Chats\\_deleted).'})
            if u.path == '/api/night/remove':
                jobs = [j for j in night_jobs() if not (j['id'] == b.get('id') and j['status'] != 'running')]; night_save(jobs)
                return self.send(200, {'message': 'Removed.'})
            if u.path == '/api/night/run':
                night_update(str(b.get('id')), run_now=True, status='waiting'); return self.send(200, {'message': 'It starts as soon as the chat AI is free.'})
            if u.path == '/api/night/stop': NIGHT['stop'] = True; return self.send(200, {'message': 'Stopping after the current step.'})
            if u.path == '/api/night/settings':
                if b.get('when') in ('idle', 'night', 'manual'): CFG['night_when'] = b['when']
                for k in ('from', 'to'):
                    if str(b.get(k, '')).isdigit() and 0 <= int(b[k]) <= 23: CFG['night_' + k] = int(b[k])
                save_json(CFG_FILE, CFG); return self.send(200, {'message': 'Saved.'})
            if u.path == '/api/night/note':
                nm = re.sub(r'[^A-Za-z0-9 _-]', '', str(b.get('name') or 'note'))[:50].strip() or 'note'; txt = str(b.get('text') or '').strip()
                if not txt: raise RuntimeError('The note is empty.')
                with open(J(NIGHT_NOTES, nm + '.md'), 'w', encoding='utf-8') as f: f.write(txt + '\n')
                return self.send(200, {'message': 'Saved %s.md in the notes.' % nm})
            if u.path == '/api/restart-panel': return self.send(200, {'message': restart_when_idle()})      # v45: waits for jobs in progress
            if u.path == '/api/quit':
                said = stop_everything() if not DEMO else 'demo'
                plog('quit from the app: ' + said)
                if not DEMO: threading.Timer(1.5, lambda: os._exit(0)).start()
                return self.send(200, {'message': 'Local-Brain and the AI programs are shutting down. Close this window. Double-click Local-Brain to start again.'})
            if u.path == '/api/views': return self.send(200, views_start(b))
            if u.path == '/api/concept':
                nm = re.sub(r'[^A-Za-z0-9_-]', '_', str(b.get('name') or ''))
                cur = CONCEPT_JOBS.get(nm)
                if not (cur and cur['status'] not in ('done', 'failed')):
                    threading.Thread(target=concept_make, args=(nm, str(b.get('ref') or ''), str(b.get('desc') or ''), str(b.get('style') or ''), str(b.get('view') or 'front'), bool(b.get('hero'))), daemon=True).start()
                    time.sleep(0.3)
                return self.send(200, CONCEPT_JOBS.get(nm) or {'name': nm, 'status': 'starting'})
            if u.path == '/api/viewpack': return self.send(200, viewpack_start())
            if u.path == '/api/style': return self.send(200, style_save(b))
            if u.path == '/api/style/delete': return self.send(200, style_delete(str(b.get('id') or '')))
            if u.path == '/api/style/reset': return self.send(200, style_reset())
            if u.path == '/api/make/approve':
                job = MAKE_JOBS.get(b.get('id'))
                if not job or job['status'] != 'review': raise RuntimeError('That list is not waiting for approval.')
                keep = set(b.get('names') or [x['name'] for x in job['plan']])
                job['plan'] = [x for x in job['plan'] if x['name'] in keep]
                threading.Thread(target=make_queue, args=(job, job['say']), daemon=True).start()
                return self.send(200, {'message': 'Queueing %d assets.' % len(job['plan'])})
            if u.path == '/api/p40fast':
                with open(P40_FAST_FILE, 'w', encoding='utf-8') as f: f.write('on' if b.get('on') else 'off')
                st = p40fast_state()
                return self.send(200, {'message': 'P40 fast pictures %s%s.' % ('on' if st['on'] else 'off', '' if st['lora'] or not st['on'] else
                                                       _sn(', but there is no Lightning file in ComfyUI\\models\\loras yet, so the ⟨PIC⟩ keeps the full model'))})
            if u.path == '/api/pichelp':
                CFG['node_pictures'] = bool(b.get('on')); save_json(CFG_FILE, CFG)
                return self.send(200, {'message': 'Pictures on other PCs %s.' % ('on' if CFG['node_pictures'] else 'off')})
            if u.path == '/api/claude':
                for k in ('claude_judge', 'claude_review', 'review_backlog', 'review_retry_cutoff'):
                    if k in b: CFG[k] = bool(b[k])
                save_json(CFG_FILE, CFG); return self.send(200, {'message': 'Saved.'})
            if u.path == '/api/provider':
                pr, c = provider(b.get('id'))
                if 'key' in b: c['key'] = (b.get('key') or '').strip()
                if b.get('model'): c['model'] = b['model']
                save_json(CFG_FILE, CFG)
                return self.send(200, {'message': 'Saved.', 'models': provider_models(b['id']) if b.get('list') else None})
            if u.path == '/api/chat':
                CHAT_LIVE[0] += 1
                try: return self.chat(b)
                finally: CHAT_LIVE[0] -= 1
            self.send(404, {'error': 'not found'})
        except RuntimeError as e: self.send(400, {'error': str(e)})
        except (BrokenPipeError, ConnectionError): pass
        except Exception as e:
            plog('error in %s: %r' % (u.path, e))
            try: self.send(500, {'error': str(e)})
            except OSError: pass

    def stream_hosted(self, pr, c, msgs, out):
        """streams one hosted answer. Raises RuntimeError if the service fails before saying anything (so the caller
        can try the next one); returns True once an answer has been written."""
        body = {'model': c['model'], 'messages': msgs, 'stream': True, 'max_tokens': 2048, 'stream_options': {'include_usage': True}}
        t0 = time.time(); said = []; usage = None; down = 0; up = 0; real_model = None
        for attempt in (0, 1):
            data = json.dumps(body).encode(); up += len(data)
            req = urllib.request.Request(pr['base'] + '/chat/completions', data=data,
                                         headers=prov_headers(pr, c, {'Content-Type': 'application/json'}))
            try:
                with urllib.request.urlopen(req, timeout=300) as r:
                    for raw in r:
                        down += len(raw)
                        line = raw.decode('utf-8', 'replace').strip()
                        if not line.startswith('data:') or line[5:].strip() == '[DONE]': continue
                        try: d = json.loads(line[5:])
                        except ValueError: continue
                        if not isinstance(d, dict): continue
                        if d.get('usage'): usage = d['usage']
                        if isinstance(d.get('model'), str) and d['model']: real_model = d['model']      # v33: the model that really answered (Switchyard routes)
                        try: delta = d['choices'][0].get('delta', {}).get('content')
                        except (KeyError, IndexError, AttributeError, TypeError): continue
                        if delta: said.append(delta); out(delta)
                break
            except urllib.error.HTTPError as e:
                if e.code == 400 and attempt == 0 and not said and 'stream_options' in body:
                    del body['stream_options']; continue           # this service does not know the token-count option: ask again without it
                why = {401: 'the key was refused', 403: 'the key was refused', 402: 'the balance is used up', 404: 'that model is not available on your key',
                       429: 'the free limit was reached'}.get(e.code, 'error %d' % e.code)
                if said: out('\n[%s stopped part-way: %s]' % (pr['name'], why)); break
                raise RuntimeError(why + '.')
            except OSError as e:
                if said: out('\n[%s lost the connection]' % pr['name']); break
                raise RuntimeError('could not be reached.')
        if not said: raise RuntimeError('gave an empty answer.')
        count_usage(pr['id'], 'requests', time.time() - t0, usage, msgs, ''.join(said), up, down, model=real_model or c['model'])
        return True

    def chat_escalate(self, msgs, out, effort='auto'):
        """Local first, in tiers: local -> free hosted -> paid (Hybrid). The effort level decides where it starts and how
        far it may climb; every step's answer is judged before the next tier is tried."""
        if effort in ('light', 'medium', 'hard'): level, why_lvl = effort, 'set by you'
        else:
            chat_st(out, 'Rating how hard this is')
            level, score, reasons = difficulty(msgs); why_lvl = 'auto, score %d: %s' % (score, '; '.join(reasons))
        free, paid = tier_chains(msgs, level)
        if getattr(self, 'no_paid', False): paid = []          # the remote door: paid models only if you allowed them for remote use
        out('[Effort: %s (%s)]\n' % (level.capitalize(), why_lvl)); usage_add('local', 'level_' + level)
        trail, best = [], ''
        def judged(text, rules_only=False, by=None):
            chat_st(out, 'Checking the answer' + ('' if rules_only else ' with a second model'))
            return esc_judge_rules(msgs, text) if rules_only else esc_judge(msgs, text, by)
        # tier 1: local (not for hard)
        if level != 'hard':
            spare = ''
            busy = node_busy_ok(msgs, level)
            if not busy: out('[Minerva is answering first...]\n'); chat_st(out, 'Minerva is writing an answer (shown when checked)')
            if busy:          # Minerva is busy: a Neuron takes this one (judged the same way)
                try:
                    chat_st(out, 'Minerva is busy: asking a Neuron node')
                    local, spare, snid, _m = node_chat_once(msgs, max_tokens=2048, timeout=600)
                    out('[Minerva is busy, so Neuron %s (%s) answered.]\n' % (spare, _m.split('/')[-1]))
                    ok, why, who = judged(local, rules_only=(level == 'light'), by='node:' + snid)
                    best = local or best
                    if ok or not online_now() or (level == 'light' and not free):
                        usage_add('local', 'kept_local')
                        out('\n' + (local or '(no answer)') + '\n\n[Answered by Neuron %s - %s]' % (spare, ('checked by %s: %s' % (who, why)) if ok else 'flagged (%s), kept' % why)); return
                    trail.append('Neuron %s: %s' % (spare, why)); usage_add('local', 'escalated'); spare = 'skip'
                except RuntimeError as e: out('[%s. Waiting for Minerva instead.]\n' % e); spare = ''
            if spare != 'skip':
                try: local = chat_once(msgs, None, None, timeout=900, max_tokens=2048)
                except RuntimeError as e:
                    local, ok, why, who = '', False, str(e), 'rules'
                    if CFG.get('node_spare') and chat_nodes_ready():      # the Dell's chat AI is down or restarting: a Neuron node stands in
                        try:
                            local, spare, snid, _m = node_chat_once(msgs, max_tokens=2048, timeout=600)
                            out('[Minerva is not running, so Neuron %s answered.]\n' % spare)
                            ok, why, who = judged(local, rules_only=(level == 'light'), by='node:' + snid)
                        except RuntimeError as e2: why = '%s; %s' % (why, e2)
                else: ok, why, who = judged(local, rules_only=(level == 'light'))
                best = local or best
                if ok or not online_now() or (level == 'light' and not free):
                    usage_add('local', 'kept_local')
                    note = 'checked by %s: %s' % (who, why) if ok else 'flagged (%s), but %s' % (why, 'Offline mode keeps it local' if not online_now() else 'Light effort stays local')
                    out('\n' + (local or '(no answer)') + '\n\n[Answered %s - %s]' % (('by Neuron %s' % spare) if spare else 'locally', note)); return
                trail.append('local: %s' % why); usage_add('local', 'escalated')
        elif not online_now():
            out('[Hard effort needs the hosted models, but this is Offline mode: Minerva answers.]\n\n')
            try: out(chat_once(msgs, None, None, timeout=900, max_tokens=3000))
            except RuntimeError as e: out('[%s]' % e)
            return
        # tier 2: free hosted (judged unless it is the last tier)
        last_tier = level == 'light' or not paid
        for pr, c in free:
            out('[%s - trying %s (free)...]\n' % (' | '.join(trail) or 'Hard effort', pr['name'])); chat_st(out, 'Asking %s (free)' % pr['name'])
            if last_tier:
                try:
                    if self.stream_hosted(pr, c, msgs, out):
                        usage_add('local', 'answered_free'); out('\n\n[Answered by %s, %s (free).]' % (pr['name'], c['model'])); return
                except RuntimeError as e: out('[%s: %s]\n' % (pr['name'], e)); continue
            try: ans = chat_once(msgs, pr, c, timeout=300, max_tokens=3000)
            except RuntimeError as e: out('[%s: %s]\n' % (pr['name'], e)); continue
            ok, why, who = judged(ans, by=pr['id'])
            if ok:
                usage_add('local', 'answered_free'); out('\n' + ans + '\n\n[Answered by %s, %s (free) - checked by %s: %s]' % (pr['name'], c['model'], who, why)); return
            best = ans or best; trail.append('%s: %s' % (pr['name'], why)); break        # one free try, then up to paid
        # tier 3: paid (Hybrid only)
        for pr, c in paid:
            out('[%s - asking %s (paid)...]\n\n' % (' | '.join(trail), pr['name'])); chat_st(out, 'Asking %s (paid)' % pr['name'])
            try:
                if self.stream_hosted(pr, c, msgs, out):
                    usage_add('local', 'answered_paid'); out('\n\n[Answered by %s, %s (paid, Hybrid mode).]' % (pr['name'], c['model'])); return
            except RuntimeError as e: out('[%s: %s]\n' % (pr['name'], e))
        out('\n[No higher tier could answer%s, so here is the best answer so far:]\n\n%s' % ('' if hybrid() else ' (paid models only run in Hybrid mode)', best or '(no answer)'))

    def chat_switchyard(self, msgs, out):
        """sends the message through Switchyard. Returns False (so Local first answers) when it cannot run."""
        if not svc_running('switchyard'):
            chat_st(out, 'Starting Switchyard')
            msg = svc_start('switchyard'); t0 = time.time()
            while time.time() - t0 < 25 and not svc_running('switchyard'): time.sleep(1)
            if not svc_running('switchyard'):
                out('[Switchyard is not running (%s). Local first answers instead.]\n\n' % msg.rstrip('.')); return False
        model = 'smart' if CFG.get('online') else 'fast'
        pr = {'id': 'switchyard', 'name': 'Switchyard', 'base': 'http://127.0.0.1:%d/v1' % SY_PORT}; chat_st(out, 'Routing through Switchyard (%s)' % model)
        try:
            if self.stream_hosted(pr, {'key': 'local', 'model': model}, msgs, out):
                out('\n\n[Routed by Switchyard, profile "%s".]' % model); return True
        except RuntimeError as e:
            out('[Switchyard %s Local first answers instead.]\n\n' % e)
        return False

    def stream_node(self, msgs, out, nid=None, model=None):
        """streams one answer from a Neuron node. Returns the node's name; raises RuntimeError before anything is said."""
        chat_st(out, 'Finding a ready Neuron node' if not nid else 'Checking the Neuron node is ready')
        ready = chat_nodes_ready(True) if nid else chat_nodes_wait()
        if nid: ready = [x for x in ready if x[0] == nid]
        if not ready: raise RuntimeError('no Neuron node is ready to chat')
        nid, name, role = ready[0]
        why = 'you picked it'
        if model not in role['models']: model, why = node_pick_model(nid, role, msgs)
        self.node_model = (model, why)
        chat_st(out, 'Asking Neuron %s (%s): it is reading the prompt' % (name, str(model).split('/')[-1]))
        with NODE_LOCK: NODE_BUSY[nid] = NODE_BUSY.get(nid, 0) + 1; NODE_GIVEN[nid] = time.time()
        t0 = time.time(); first = None; said = []; usage = None; ok = False
        try:
            req = urllib.request.Request(node_url(nid, role), headers={'Content-Type': 'application/json', 'User-Agent': 'Local-Brain'},
                                         data=json.dumps({'model': model, 'messages': msgs, 'stream': True, 'max_tokens': 2048,
                                                          'stream_options': {'include_usage': True}}).encode())
            try:
                node_probe(nid, role)
                with NODE_OPENER.open(req, timeout=60) as r:
                    for raw in r:
                        line = raw.decode('utf-8', 'replace').strip()
                        if not line.startswith('data:') or line[5:].strip() == '[DONE]': continue
                        try: d = json.loads(line[5:])
                        except ValueError: continue
                        if not isinstance(d, dict): continue
                        if d.get('usage'): usage = d['usage']
                        try: delta = d['choices'][0].get('delta', {}).get('content')
                        except (KeyError, IndexError, AttributeError, TypeError): continue
                        if delta:
                            if first is None: first = time.time()
                            said.append(delta); out(delta)
                            if len(said) % 8 == 0 and time.time() - first > 0.5:          # live tok/s on its card while it writes
                                NODE_STATS.setdefault(nid, {})['tps_now'] = round(len(said) / (time.time() - first), 1)
            except (OSError, ValueError) as e:
                if said: out('\n[Neuron %s lost the connection part-way]' % name); ok = True; return name
                if node_conn_failed(e): node_unreach(nid, e); raise RuntimeError('Neuron %s could not be reached (%s)' % (name, clean_err(e)))
                raise RuntimeError('Neuron %s did not answer (%s)' % (name, clean_err(e)))
            if not said: raise RuntimeError('Neuron %s gave an empty answer' % name)
            ok = True; return name
        finally:
            NODE_STATS.setdefault(nid, {}).pop('tps_now', None)
            if first:                                            # time to first word: network + queue + model warm-up + reading the prompt
                with NODE_LOCK:
                    NODE_STATS[nid]['ttft'] = round(first - t0, 2)
                    rec = nodes_saved().get(nid)
                    if rec is not None: rec['ttft'] = NODE_STATS[nid]['ttft']
            toks = (usage or {}).get('completion_tokens') or len(said)
            node_done(nid, ok, toks, time.time() - (first or t0), (usage or {}).get('prompt_tokens') or msg_chars(msgs) // 4, model)

    def chat_node(self, msgs, out, nid, model=None):
        try:
            name = self.stream_node(msgs, out, nid, model)
            m, why = getattr(self, 'node_model', (model, ''))
            out('\n\n[Answered by Neuron %s, %s%s.]' % (name, m, (' (' + why + ')') if why and why != 'you picked it' else ''))
        except RuntimeError as e:
            out('[%s. Is the node switched on and linked? See the Neurons page.]' % str(e).capitalize())

    def stream_local(self, msgs, out, temp=0.7, tools=None, tool_choice=None, max_tokens=None):
        """one streamed answer from Minerva. Text goes to the page as it comes. Returns (text, tool_calls):
        tool_calls are put together from the stream's pieces (index -> id, name, arguments) when tools were offered."""
        body = {'messages': msgs, 'stream': True, 'temperature': temp}
        if tools: body['tools'] = tools
        if tool_choice: body['tool_choice'] = tool_choice
        if max_tokens: body['max_tokens'] = max_tokens
        req = urllib.request.Request(LLAMA + '/v1/chat/completions', headers={'Content-Type': 'application/json'}, data=json.dumps(body).encode())
        t0 = time.time(); first = None; said = []; usage = None; timings = {}; calls = {}
        local_busy_add(1)
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                for raw in r:
                    line = raw.decode('utf-8', 'replace').strip()
                    if not line.startswith('data:'): continue
                    data = line[5:].strip()
                    if data == '[DONE]': break
                    try: d = json.loads(data)
                    except ValueError: continue
                    if not isinstance(d, dict): continue
                    if d.get('usage'): usage = d['usage']
                    if d.get('timings'): timings = d['timings']
                    try: delta = d['choices'][0].get('delta') or {}
                    except (KeyError, IndexError, AttributeError, TypeError): continue
                    for tc in delta.get('tool_calls') or []:
                        if not isinstance(tc, dict): continue
                        k = tc.get('index', len(calls)); c = calls.setdefault(k, {'id': '', 'name': '', 'arguments': ''})
                        if tc.get('id'): c['id'] = tc['id']
                        f = tc.get('function') or {}
                        if f.get('name'): c['name'] += f['name']
                        if f.get('arguments'): c['arguments'] += f['arguments']
                    piece = delta.get('content')
                    if piece and not said and not piece.strip(): continue            # no blank lines before the answer starts
                    if piece and not said and piece.lstrip().startswith('</think>'):  # a thinking model with thinking switched off can leave this behind
                        piece = piece.lstrip()[8:].lstrip()
                        if not piece: continue
                    if piece:
                        if first is None: first = time.time()
                        said.append(piece); out(piece)
        finally: local_busy_add(-1)
        if timings.get('predicted_n') and not usage: usage = {'prompt_tokens': timings.get('prompt_n'), 'completion_tokens': timings.get('predicted_n')}
        tout = count_usage('local', 'chats', time.time() - t0, usage, msgs, ''.join(said), 0, 0)
        # speed: the chat program's own figure when it gives one, else pieces received over the time they took
        note_speed(tout if usage else len(said), time.time() - (first or t0), timings.get('predicted_per_second'))
        return ''.join(said), [calls[k] for k in sorted(calls)]

    def local_tool_loop(self, msgs, out, temp, ctx, rounds=4, max_calls=8):
        """v34: Minerva may call the read-only CHAT_TOOLS. Each round streams; when the model asks for tools they run,
        their results go back in, and it carries on. At most 4 rounds and 8 calls, then it must answer with what it has."""
        work = list(msgs); used = []; spec = chat_tools_spec()
        st = lambda t: chat_st(out, t)
        for rnd in range(rounds + 1):
            last = rnd == rounds or len(used) >= max_calls
            st('Minerva is reading the prompt' if rnd == 0 else 'Minerva is reading the results')
            try:
                text, calls = self.stream_local(work, out, temp, spec, 'none' if last else None)
            except urllib.error.HTTPError as e:
                if rnd == 0 and e.code in (400, 500, 501):   # e.g. a chat program started without tool support: answer without tools
                    plog('chat tools refused by the chat AI (%s), answering without tools' % e.code)
                    self.stream_local(msgs, out, temp); return
                raise
            calls = [c for c in calls if c.get('name')]
            if not calls or last: break
            work.append({'role': 'assistant', 'content': text or '', 'tool_calls': [
                {'id': c['id'] or 'call_%d_%d' % (rnd, i), 'type': 'function', 'function': {'name': c['name'], 'arguments': c['arguments'] or '{}'}}
                for i, c in enumerate(calls)]})
            for i, c in enumerate(calls):
                if len(used) >= max_calls: res = json.dumps({'error': 'tool limit reached; answer with what you have'})
                else:
                    try: a = json.loads(c['arguments'] or '{}')
                    except ValueError: a = c['arguments']
                    st('Checking %s' % CHAT_TOOL_SAY.get(c['name'], c['name']) + (' (%s)' % a.get('name') if isinstance(a, dict) and a.get('name') else ''))
                    res = call_chat_tool(c['name'], a, ctx)
                    used.append(c['name'] + ('(%s)' % a.get('name') if isinstance(a, dict) and a.get('name') else ''))
                work.append({'role': 'tool', 'tool_call_id': c['id'] or 'call_%d_%d' % (rnd, i), 'content': res})
            if text and not text.endswith('\n'): out('\n\n')
        if used: out('\n\n[Checked: %s]' % ', '.join(used))
        for tid in (ctx.get('proposed') or []) if isinstance(ctx, dict) else []: out('\x1eallow:%s\x1f' % tid)     # v47: inline Allow / Deny

    def chat(self, b):
        """streams the answer back as plain text, a piece at a time"""
        msgs = b.get('messages') or []
        if not is_owner():                         # v38: other workspaces: no tools, no paid services unless allowed, Guest keeps nothing
            b['tools'] = picreq_others_tools()          # H1: other workspaces get the tool loop for the picture tool only (89m_picreq.py)
            if cur_user() == GUEST_ID: b['memory'] = True; b['past'] = False; b['chat_id'] = None
            if not user_may_pay(): self.no_paid = True
            if b.get('library') and not lib_shared(b['library']):      # Dec 1 2026: the owner's own libraries stay the owner's
                plog('chat: workspace %s asked for library %r - refused (owner only)' % (cur_user(), str(b['library'])[:60]))
                b['_lib_refused'] = str(b['library'])[:60]; b['library'] = ''
        full = [m for m in msgs if m.get('role') in ('user', 'assistant')]       # v34: the whole chat, for chat_lookup
        eng_ctx = chat_engine_ctx(b); fit = {}
        try: msgs = chat_fit(msgs, b.get('chat_id'), b.get('kind') not in ('gemini',), eng_ctx, fit)
        except Exception as e: plog('chat history fit failed: %s' % e)
        saved = []
        last = next((m.get('content', '') for m in reversed(msgs) if m.get('role') == 'user'), '')
        # v31e: the reply starts right away, so the page can show each step while it happens
        self.send_response(200); self.send_header('Content-Type', 'text/plain; charset=utf-8'); self.send_header('Cache-Control', 'no-store'); self.end_headers()
        def out(text):
            self.wfile.write(text.encode('utf-8')); self.wfile.flush()
        if b.get('status'):
            def _st(t): out('\x1e' + t.replace('\x1e', ' ').replace('\x1f', ' ') + '\x1f')
            out.status = _st
        st = lambda t: chat_st(out, t)
        mm = REMEMBER.match(last or '')
        if mm and b.get('memory', True): st('Saving to memory')
        if mm and b.get('memory', True):
            try: saved = fx_remember([mm.group(1).strip().rstrip('.')])      # F3: a project chat saves to the project's memory
            except Exception as e: plog('memory save failed: %s' % e)
        q = ' '.join(m.get('content', '') for m in msgs[-3:] if m.get('role') == 'user')[-2000:]
        parts = [m['content'] for m in msgs if m.get('role') == 'system']      # the summary of a long chat
        if b.get('memory', True): st('Reading memory'); parts.insert(0, mem_context())
        try:                                                                    # v43: the skills profile always goes along (it keeps answers short)
            learned = skills_learn(last)
            if learned: st('Noted: you know %s' % learned)
            sk = skills_context()
            if sk: parts.insert(0, sk)
        except Exception as e: plog('skills profile failed: %r' % e)
        fx_chat_parts(b, q, last, parts, st)                                    # Block F: project, job skill, artifacts, local-only lock
        if b.get('_stop'): return out(b['_stop'])                               # account limits (daily cap, hours, allowed choices)
        if b.get('cluster', True) and CFG.get('chat_context', True) and b.get('kind') != 'gemini':      # v34: what the AI knows about the cluster
            st('Reading the cluster')
            try: parts.insert(0, cluster_context(**chat_who(b)))
            except Exception as e: plog('cluster context failed: %s' % e)
        if fit.get('older') and msgs:                                            # v34: look back through the trimmed part of this chat
            st('Looking back through this chat')
            try: parts.append(recall_context(fit['older'], q))
            except Exception as e: plog('chat look-back failed: %s' % e)
        if b.get('_lib_refused'): st('The library "%s" is the owner\'s own: not searched' % b['_lib_refused'])
        if b.get('library') and msgs:
            st('Searching the library "%s"' % b['library'])
            try: parts.append(lib_context(b['library'], q))
            except Exception as e: plog('library search failed: %s' % e)
        if b.get('past') and msgs:
            st('Searching past chats')
            try: parts.append(past_context(q, b.get('chat_id')))
            except Exception as e: plog('past chat search failed: %s' % e)
        web_hits, web_note = [], ''
        want_web = b.get('web') == 'always' or (b.get('web') == 'auto' and WEB_ASK.search(last or ''))
        if want_web and not CFG.get('online') and not local_web_url(): web_note = '[Web search is off in Offline mode.]\n\n'
        elif want_web and msgs:
            try:
                wq = re.sub(r'(?i)^\s*(please\s+)?(search (the )?(web|internet|online)( for)?|look up|google)\s*', '', last or '')[:300] or q
                st(('Searching the web: %s' if CFG.get('online') else 'Searching the local web (Offline mode): %s') % wq[:80])
                ctxw, web_hits = web_context(re.sub(r'(?i)^\s*(please\s+)?(search (the )?(web|internet|online)( for)?|look up|google)\s*', '', last or '')[:300] or q)
                if ctxw: parts.append(ctxw); st('Reading %d web result%s' % (len(web_hits), '' if len(web_hits) == 1 else 's'))
                else: web_note = ('[The web search found nothing, so this answer is from the model alone.]\n\n' if CFG.get('online') else
                                  '[Offline mode: the local web found nothing, so this answer is from the model alone.]\n\n')
            except Exception as e: plog('web search failed: %s' % e); web_note = '[The web search failed: %s]\n\n' % str(e)[:120]
        adv = ADVISOR_RE.match(last or '')                                    # v45: /adviser <question>
        if adv:
            q2 = adv.group(1).strip() or next((m.get('content', '') for m in reversed(msgs[:-1]) if m.get('role') == 'user'), '')
            for m in reversed(msgs):
                if m.get('role') == 'user': m['content'] = q2; break
            last = q2
            if not user_may_pay(): out('[The adviser uses Claude, a paid service, and this account is not allowed paid services (Users page). Answered by the local model alone.]\n\n')
            elif not claude_ready(): out('[The adviser needs Hybrid mode and a Claude key (Chat page). Answered by the local model alone.]\n\n')
            elif not q2.strip(): out('[Type the question after /adviser.]\n\n')
            else:
                st('Asking the adviser (%s)' % (CFG.get('advisor_model') or 'claude-opus-5-5'))
                try:
                    plan, amodel = advisor_ask([m for m in msgs[:-1]], q2)
                    parts.append('An adviser (%s, a stronger model) read this question and wrote the plan below. Follow it, check it against what you know, '
                                 'and write the full answer yourself, in your own words. Do not mention the adviser unless asked.\n\n%s' % (amodel, plan))
                    out('[Adviser: %s planned it (%d words); the local model wrote the answer.]\n\n' % (amodel, len(plan.split())))
                    plog('adviser: %s planned "%s" (%d words) for %s' % (amodel, q2[:60], len(plan.split()), user_name()))
                except Exception as e: out('[The adviser could not answer (%s), so this is the local model alone.]\n\n' % str(e)[:160])
        parts.append('Local-Brain can save .md files and handoffs from this chat. If the user wants one, tell them to ask: '
                     '"make a handoff for <model or chat>" or "save this as a .md". Handoffs go to C:\\LocalAI\\Handoff, other .md files to C:\\LocalAI\\Docs.')
        parts = [x for x in parts if x]
        msgs = ([{'role': 'system', 'content': '\n\n---\n\n'.join(parts)}] if parts else []) + [m for m in msgs if m.get('role') != 'system']
        if b.get('status'): out('\x1ectx:%d/%d\x1f' % (msg_chars(msgs) // 3.8, eng_ctx))       # v34: the page's "context used" meter
        if fit.get('first_trim'):
            out('[This chat is now longer than the model can hold. Older parts are summarised, pinned as notes, and looked up when needed. Nothing is deleted.]\n\n')
        if saved: out('[Saved to memory: %s]\n\n' % saved[0])
        if web_note: out(web_note)
        if not mm and is_owner():                  # v38: saving files and queueing assets from chat: the owner only
            try:
                if doc_write(b, msgs, last, out): return
                if chat_make(b, last, out): return
            except Exception as e: out('[Could not plan that: %s]\n' % e); return
        try:
            if b.get('kind') == 'gemini' and getattr(self, 'no_paid', False): return out(_sn('[Gemini Pro is only for ⟨ACCOUNT⟩\'s workspace.]'))
            if b.get('kind') == 'gemini':
                sysm = '\n\n'.join(m['content'] for m in msgs if m['role'] == 'system')
                convo = '\n\n'.join(('User: ' if m['role'] == 'user' else 'You: ') + m['content'] for m in msgs if m['role'] != 'system')
                convo = convo[-60000:]
                st('Running Gemini on the command line (agy)')
                text, _ = gemini_run('Answer the last user message in this conversation. Do not run shell commands or change files.\n\n' +
                                     ('Background:\n' + sysm + '\n\n' if sysm else '') + convo)
                return out(text)
            if b.get('kind') == 'node':
                pid = str(b.get('preset') or '')        # node:<id>:<n>  (n = which of the node's models)
                nid = b.get('node') or pid[5:].rsplit(':', 1)[0]
                model = b.get('model')
                if not model and pid.count(':') == 2 and not pid.endswith(':auto'):
                    r = next((x[2] for x in chat_nodes_ready(True) if x[0] == nid), None)
                    try: model = r['models'][int(pid.rsplit(':', 1)[1])] if r else None
                    except (ValueError, IndexError): model = None
                return self.chat_node(msgs, out, nid, model)
            if b.get('kind') == 'switchyard':
                if self.chat_switchyard(msgs, out): return
                b['kind'] = 'escalate'
            if b.get('kind') == 'escalate':
                return self.chat_escalate(msgs, out, str(b.get('effort') or 'auto'))
            if b.get('kind') == 'auto' and not CFG.get('online'):
                out('[Offline mode, so Minerva answers.]\n')
            elif b.get('kind') in ('openai', 'auto'):
                if b.get('kind') == 'openai':
                    if not CFG.get('online'): return out('[Online mode is off. Click Go online (top right) first.]')
                    pr, c = provider(b.get('preset'))
                    if pr.get('paid') and not hybrid(): return out('[' + NEED_HYBRID + ']')
                    if pr.get('paid') and getattr(self, 'no_paid', False): return out(_sn('[Paid services are only for ⟨ACCOUNT⟩\'s workspace. Ask him to allow them for yours.]'))
                    if not c.get('key') or not c.get('model'): return out('[Paste your API key and pick a model above first.]')
                    chain = [(pr, c)]
                else:
                    kind = route(msgs); chain = hosted_ready(ROUTES[kind]['order'])
                    if DEMO: return out('Demo answer from the Auto chain.\n\n[Routed as %s: %s]' % (kind, ROUTES[kind]['why']))
                for i, (pr, c) in enumerate(chain):
                    st('Asking %s (%s)' % (pr['name'], c.get('model') or 'its default model'))
                    try:
                        if self.stream_hosted(pr, c, msgs, out):
                            if b.get('kind') == 'auto': out('\n\n[Answered by %s, %s. Routed as %s: %s]' % (pr['name'], c['model'], kind, ROUTES[kind]['why']))
                            return
                    except RuntimeError as e:
                        last = i == len(chain) - 1 and b.get('kind') == 'openai'
                        out('[%s: %s%s]\n' % (pr['name'], e, '' if last else ' Trying the next one.'))
                if b.get('kind') == 'openai': return
                out('[%s]\n' % ('Using Minerva.' if chain else 'No hosted service has a key saved yet, so Minerva answers.'))
            if fx_answer(self, b, msgs, out, st): return                        # F8: "Check answers" on: writer + checker loop
            if DEMO:
                for w in ('This is the demo chat AI. Your message was: ' + msgs[-1]['content']).split(' '):
                    out(w + ' '); time.sleep(0.05)
                return
            if node_busy_ok(msgs):
                try:
                    out('[Minerva is busy with another answer, so a Neuron node takes this one.]\n\n'); st('Finding a free Neuron node')
                    name = self.stream_node(msgs, out); out('\n\n[Answered by Neuron %s, %s, while Minerva was busy.]' % (name, self.node_model[0])); return
                except RuntimeError as e: out('[%s. Waiting for Minerva instead.]\n\n' % e)
            temp = float(b.get('temperature') or 0.7)
            if b.get('tools', True) and CFG.get('chat_tools', True):
                self.local_tool_loop(msgs, out, temp, {'full': full, 'chat_id': b.get('chat_id')})
            else:
                st('Minerva is reading the prompt')
                self.stream_local(msgs, out, temp)
        except (BrokenPipeError, ConnectionError): pass
        except urllib.error.HTTPError as e:                  # v34: the chat program answered, but refused (too long for its context, bad request)
            try: why = e.read().decode('utf-8', 'replace')[:300]
            except Exception: why = ''
            out('\n[Minerva refused the request (%d): %s]' % (e.code, why or e.reason))
        except urllib.error.URLError:
            if CFG.get('node_spare') and chat_nodes_ready():
                try:
                    out('[Minerva is not running right now, so a Neuron node answers.]\n\n')
                    name = self.stream_node(msgs, out); out('\n\n[Answered by Neuron %s, %s, standing in for Minerva.]' % (name, self.node_model[0])); return
                except RuntimeError as e: out('[%s.]\n' % e)
            out('\n[Minerva is not running. Start it on the Services page - loading takes about a minute.]')
        except Exception as e:
            out('\n[Stopped: %s]' % e)
        finally:
            if web_hits:
                try: out('\n\nSources:\n' + '\n'.join('[%d] %s - %s' % (i + 1, h['title'][:90], h['url']) for i, h in enumerate(web_hits) if h.get('text')))
                except (BrokenPipeError, ConnectionError): pass



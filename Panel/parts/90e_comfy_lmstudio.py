# 90e_comfy_lmstudio.py - Nov 22: two tabs that open the real tools from inside Local-Brain.
#
# ComfyUI tab: the Dell's own ComfyUI (127.0.0.1:8188) through Local-Brain at /comfy/ - every request and the live-progress
# websocket are passed through, so it works from a signed-in PC too (ComfyUI itself only listens on the Dell). It sits
# behind the same front door as everything else (this PC, or a PC signed in with the OWNER PIN), so only the owner gets it:
# ComfyUI can run any workflow and custom node, which is full control of the Dell. It shares the cards with the asset queue.
#
# LM Studio tab: LM Studio has no web page (port 1234 is an API), so this is a control page: every PC's LM Studio, which
# models it has and which are loaded, load / unload (through the signed lms commands, never while the PC holds queue or
# picture work; the tag-team model is handed back through the tag team so its state stays right), and a short test chat
# with a model that is already loaded (never a "just in time" load of a big model behind your back).
import http.client, select

COMFY_HOST, COMFY_PORT = '127.0.0.1', 8188
_HOP = {'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization', 'te', 'trailers', 'transfer-encoding', 'upgrade',
        'host', 'origin', 'referer', 'cookie', 'content-length', 'accept-encoding'}


def comfy_proxy(h, method, u):
    """GET/POST/PUT/DELETE /comfy/<path> -> ComfyUI /<path>; the websocket /comfy/ws is tunnelled as raw bytes"""
    if u.path == '/comfy':                                             # the app needs the trailing slash for its relative paths
        h.send_response(302); h.send_header('Location', '/comfy/'); h.send_header('Content-Length', '0'); h.end_headers(); return True
    sub = u.path[len('/comfy'):] or '/'
    target = sub + (('?' + u.query) if u.query else '')
    if (h.headers.get('Upgrade') or '').lower() == 'websocket': return comfy_ws(h, target)
    n = int(h.headers.get('Content-Length') or 0)
    if n > 512 * 1048576: h.send(413, {'error': 'too big'}); return True
    body = h.rfile.read(n) if n else None
    hdr = {k: v for k, v in h.headers.items() if k.lower() not in _HOP}
    hdr['Host'] = '%s:%d' % (COMFY_HOST, COMFY_PORT)
    if h.headers.get('Origin'): hdr['Origin'] = 'http://%s:%d' % (COMFY_HOST, COMFY_PORT)   # ComfyUI refuses a foreign Origin
    c = http.client.HTTPConnection(COMFY_HOST, COMFY_PORT, timeout=300)
    try:
        try: c.request(method, target, body=body, headers=hdr)
        except OSError: h.send(502, {'error': 'ComfyUI on the Dell is not running (Services page).'}); return True
        r = c.getresponse()
        h.send_response(r.status)
        for k, v in r.getheaders():
            kl = k.lower()
            if kl in ('connection', 'keep-alive', 'transfer-encoding', 'content-length'): continue
            if kl == 'location' and v.startswith('/'): v = '/comfy' + v
            h.send_header(k, v)
        size = r.getheader('Content-Length')
        if size: h.send_header('Content-Length', size)
        h.send_header('Connection', 'close'); h.end_headers()
        while True:
            chunk = r.read(65536)
            if not chunk: break
            h.wfile.write(chunk)
    finally:
        c.close()
    h.close_connection = True
    return True


def comfy_ws(h, target):
    """passes the websocket through byte for byte: the handshake goes to ComfyUI with its own Host / Origin, then both
    directions are copied until one side closes"""
    up = socket.create_connection((COMFY_HOST, COMFY_PORT), 10)
    lines = ['GET %s HTTP/1.1' % target]
    for k, v in h.headers.items():
        kl = k.lower()
        if kl in ('host', 'origin', 'cookie', 'referer'): continue
        lines.append('%s: %s' % (k, v))
    lines += ['Host: %s:%d' % (COMFY_HOST, COMFY_PORT), 'Origin: http://%s:%d' % (COMFY_HOST, COMFY_PORT)]
    up.sendall(('\r\n'.join(lines) + '\r\n\r\n').encode('latin-1'))
    down = h.connection
    h.close_connection = True
    try:
        down.settimeout(None); up.settimeout(None)
        while True:
            r, _, x = select.select([down, up], [], [down, up], 300)
            if x: break
            if not r:
                continue                                            # quiet for 5 minutes: keep waiting (ComfyUI pings now and then)
            done = False
            for s in r:
                data = s.recv(65536)
                if not data: done = True; break
                (up if s is down else down).sendall(data)
            if done: break
    except OSError: pass
    finally:
        try: up.close()
        except OSError: pass
    return True


ext_raw_route('/comfy/', comfy_proxy)


# ----------------------------------------------------------------------------- LM Studio control page
LMS_PS_LOAD = r"""$lms = Join-Path $env:USERPROFILE '.lmstudio\bin\lms.exe'
if (-not (Test-Path $lms)) { 'LMS_MISSING'; exit 1 }
$o = & $lms load '__MODEL__' -y 2>&1 | Out-String
$ps = & $lms ps 2>&1 | Out-String
if ($ps -match [regex]::Escape('__MODEL__')) { 'LMS_OK' } else { 'LMS_FAIL ' + $o }"""
LMS_PS_UNLOAD = r"""$lms = Join-Path $env:USERPROFILE '.lmstudio\bin\lms.exe'
if (-not (Test-Path $lms)) { 'LMS_MISSING'; exit 1 }
$o = & $lms unload '__MODEL__' 2>&1 | Out-String
'LMS_DONE ' + $o"""
LMS_ID_RE = re.compile(r'^[\w./:@-]{1,160}$')


def lms_pcs():
    """[(nid, name, ip, port)] online PCs whose Neuron reports an LM Studio chat role"""
    out = []
    with NODE_LOCK:
        for nid, live in NODES.items():
            if not node_online(live): continue
            b = live.get('beat') or {}
            for r in b.get('roles') or []:
                if r.get('engine') == 'lmstudio' and live.get('ip'):
                    out.append((nid, b.get('name') or nid[:8], live['ip'], int(r.get('port') or 1234))); break
    return out


def lms_models(ip, port):
    req = urllib.request.Request('http://%s:%d/api/v0/models' % (ip, port), headers={'User-Agent': 'Local-Brain'})
    with urllib.request.urlopen(req, timeout=4) as f: d = json.loads(f.read().decode('utf-8', 'replace'))
    return [{'id': m.get('id'), 'state': m.get('state'), 'type': m.get('type'), 'quant': m.get('quantization'),
             'ctx': m.get('max_context_length'), 'arch': m.get('arch')} for m in d.get('data') or [] if m.get('id')]


def lms_view():
    rows, ths = [], []
    def one(nid, name, ip, port):
        row = {'pc': name, 'ip': ip, 'port': port, 'models': [], 'error': '', 'busy': '', 'tagteam': ''}
        try: row['models'] = lms_models(ip, port)
        except Exception as e: row['error'] = 'LM Studio is not answering on port %d (%s)' % (port, str(e)[:80])
        try: row['busy'] = tt_pc_busy(name)
        except Exception: pass
        try: row['tagteam'] = (tt_state(name) or {}).get('mode') or ''
        except Exception: pass
        with NODE_LOCK: hw = ((NODES.get(nid) or {}).get('beat') or {}).get('hw') or {}
        row['gpus'] = [{'name': g.get('name'), 'mem': g.get('mem'), 'mem_total': g.get('mem_total'), 'util': g.get('util')} for g in hw.get('gpus') or []]
        rows.append(row)
    for p in lms_pcs():
        t = threading.Thread(target=one, args=p, daemon=True); t.start(); ths.append(t)
    for t in ths: t.join(6)
    return {'pcs': sorted(rows, key=lambda r: r['pc'])}


def lms_post(h, b):
    act, pc, model = str(b.get('action') or ''), str(b.get('pc') or ''), str(b.get('model') or '')
    p = next((x for x in lms_pcs() if x[1].upper() == pc.upper()), None)
    if not p: return {'_status': 404, 'error': '%s has no LM Studio online.' % pc}
    nid, name, ip, port = p
    known = {m['id']: m for m in lms_models(ip, port)}
    if not LMS_ID_RE.match(model) or model not in known: return {'_status': 400, 'error': 'That model is not on %s.' % name}
    if act == 'load':
        why = tt_pc_busy(name)
        if why: return {'_status': 409, 'error': 'Not now: %s is busy (%s). Loading a model takes memory its cards need for that.' % (name, why)}
        r = node_run(name, LMS_PS_LOAD.replace('__MODEL__', model), 600, 630)
        out = str(r.get('out') or r.get('note') or '')
        plog('LM Studio page: load %s on %s - %s' % (model, name, out[-120:]))
        if 'LMS_OK' not in out: return {'_status': 500, 'error': 'Could not load it: %s' % out[-300:]}
        return {'ok': True, 'message': '%s is loaded on %s.' % (model, name)}
    if act == 'unload':
        if model == 'tagteam':                                       # the tag team's own model: hand it back through the tag team
            tt_exit(name, 'unloaded from the LM Studio page'); return {'ok': True, 'message': 'Tag-team model handed back on %s.' % name}
        r = node_run(name, LMS_PS_UNLOAD.replace('__MODEL__', model), 120, 150)
        plog('LM Studio page: unload %s on %s' % (model, name))
        return {'ok': True, 'message': '%s unloaded on %s.' % (model, name), 'out': str(r.get('out') or '')[-200:]}
    if act == 'chat':
        if known[model].get('state') != 'loaded': return {'_status': 409, 'error': 'Load %s first: a test chat never loads a model by itself.' % model}
        text = str(b.get('text') or '').strip()[:4000]
        if not text: return {'_status': 400, 'error': 'Type something.'}
        body = json.dumps({'model': model, 'messages': [{'role': 'user', 'content': text}], 'max_tokens': int(b.get('max_tokens') or 400), 'stream': False}).encode()
        req = urllib.request.Request('http://%s:%d/v1/chat/completions' % (ip, port), data=body, headers={'Content-Type': 'application/json', 'User-Agent': 'Local-Brain'})
        t0 = time.time()
        with urllib.request.urlopen(req, timeout=180) as f: d = json.loads(f.read().decode('utf-8', 'replace'))
        ans = ((d.get('choices') or [{}])[0].get('message') or {}).get('content') or ''
        u = d.get('usage') or {}
        secs = time.time() - t0
        return {'ok': True, 'answer': ans, 'seconds': round(secs, 1), 'tokens': u.get('completion_tokens'),
                'tps': round((u.get('completion_tokens') or 0) / secs, 1) if secs else None}
    return {'_status': 400, 'error': 'Unknown action.'}


ext_route('GET', '/api/x/lms', lambda h, q: lms_view())
ext_route('POST', '/api/x/lms', lms_post)
ext_route('GET', '/x/tools_tabs.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_tools_tabs.js')))
ext_page_script('/x/tools_tabs.js')

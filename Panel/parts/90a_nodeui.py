# ----------------------------------------------------------------------------- H2: the hub's Chat page inside every Neuron / Cortex window
# A Neuron's Chat tab shows Local-Brain's own Chat page (?embed=chat&node=1). The Neuron's window talks to its own PC only
# (127.0.0.1:8196); Neuron relays each request here, on the node door (home network, port 8191), as one POST:
#   POST /neuron/x/panel   {"method": "GET"|"POST", "path": "/api/...?query", "body": {...}}
# Only an accepted, online Neuron (node_caller: same IP, X-Neuron-Id) gets in, and only for the paths below. The request then
# runs through the panel's own Handler with the Neuron's real IP as the caller, so anything that checks the address itself
# (PC help on the hub, for one) still refuses. The workspace and its PIN are checked by the panel as always (user_bind).
# Named 90a so it loads after 90_web.py (Handler) and before 95 (main). Design: Panel\BUILD-BRIEF-H2.md. Rules: nothing here may change the hub's settings, models, services, queue or accounts.
NUI_GET_PREFIX = ('/h/', '/f/', '/g/', '/x/', '/ui/')           # the page's own script and style files
# audit A81: '/api/f/connectors' is not on this list any more (its command lines can hold API keys)
NUI_GET = {'/','/index.html', '/favicon.ico', '/manifest.webmanifest', '/icon-192.png', '/icon-512.png', '/lb_extras.js',
           '/api/state', '/api/nodes', '/api/users', '/api/presets', '/api/models', '/api/reference', '/api/tokens', '/api/usage/models',
           '/api/library', '/api/chats', '/api/chats/get', '/api/chats/search', '/api/difficulty',
           '/api/f/skills', '/api/f/models', '/api/f/limits', '/api/f/checker', '/api/f/projects', '/api/f/project',
           '/api/f/artifact', '/api/f/artifact/raw', '/api/e/nav', '/api/e/site', '/api/e/features', '/api/e/plugins',
           '/api/g/pchelp', '/api/g/pchelp/shot', '/api/g/browser', '/api/g/browser/frame', '/api/g/blendhelp', '/api/g/picreq/notes',
           '/api/x/harness', '/api/x/shape3d', '/api/files/list'}
NUI_POST = {'/api/chat', '/api/chats/save', '/api/chats/rename', '/api/chats/delete', '/api/memory/extract', '/api/e/nav',
            '/api/f/artifact', '/api/g/pchelp'}
NUI_POST_ACTIONS = {'/api/g/pchelp': ('ask', 'stop_task'), '/api/f/artifact': ('save',), '/api/e/nav': ('open',)}
NUI_STAT = {'calls': 0, 'refused': 0, 'last': ''}


CFG.setdefault('nui_browser', False)


def nui_allowed(method, path, body):
    p = urllib.parse.urlparse(path).path
    if '..' in p or '\\' in p: return False
    # audit A13 (Nov 23): the hub's built-in browser may be signed in to the owner's accounts, and these GETs carry no PIN, so
    # anyone at any accepted Neuron PC could watch it live. Off unless the owner switches nui_browser on.
    if p in ('/api/g/browser', '/api/g/browser/frame') and not CFG.get('nui_browser', False): return False
    if method == 'GET': return p in NUI_GET or (p.startswith(NUI_GET_PREFIX) and not p.startswith('/api/'))
    if method != 'POST' or p not in NUI_POST or not isinstance(body, dict): return False
    acts = NUI_POST_ACTIONS.get(p)
    return acts is None or body.get('action') in acts


def nui_door(door):
    """POST /neuron/x/panel on the node door: one panel request for a Neuron's Chat tab"""
    import io, http.client
    nid = node_caller(door.client_address[0], door.headers.get('X-Neuron-Id'))      # PermissionError -> 400 from the door
    try: n = int(door.headers.get('Content-Length') or 0)
    except ValueError: n = -1
    if n <= 0 or n > 8 * 1048576: return door.send(413, {'error': 'too big'})
    req = json.loads(door.body_bytes(n).decode('utf-8'))
    if not isinstance(req, dict): raise ValueError('not an object')
    method = str(req.get('method') or 'GET').upper(); path = str(req.get('path') or '/')[:2000]; body = req.get('body')
    if not path.startswith('/'): path = '/' + path
    NUI_STAT['calls'] += 1; NUI_STAT['last'] = '%s %s %s' % (node_label(nid), method, path.split('?')[0][:60])
    if not nui_allowed(method, path, body):
        NUI_STAT['refused'] += 1
        return door.send(403, {'error': 'Not available from a Neuron window. Use Local-Brain on %s for that.' % (socket.gethostname() or 'the hub').upper()})
    h = Handler.__new__(Handler)
    for k in ('wfile', 'client_address', 'request_version', 'server', 'send_response', 'send_header', 'end_headers'):
        setattr(h, k, getattr(door, k))
    hdr = http.client.HTTPMessage(); data = b''
    if method == 'POST':
        data = json.dumps(body).encode('utf-8'); hdr['Content-Type'] = 'application/json'
    hdr['Content-Length'] = str(len(data))                 # no Origin, no Host: the browser's headers never reach the panel
    h.headers = hdr; h.rfile = io.BytesIO(data); h.command = method; h.path = path; h._nui = nid
    try:
        (Handler.do_GET if method == 'GET' else Handler.do_POST)(h)
    except (BrokenPipeError, ConnectionError): pass
    return ('DONE',)


_local_only_before_nui = Handler.local_only
def nui_local_only(self):
    """a relayed Neuron request already passed node_caller and the allow-list above; everything else as before"""
    if getattr(self, '_nui', None): return True
    return _local_only_before_nui(self)
Handler.local_only = nui_local_only

ext_door_route('POST', '/neuron/x/panel', nui_door)

# ----------------------------------------------------------------------------- extension points (block E3)
# The one official way to add things to Local-Brain without editing the other parts: lb_extras and every plugin use these.
#   ext_route('GET'|'POST', '/api/x/thing', fn)        fn(handler, args) -> dict, bytes, ('FILE', path) or None (= not mine, fall through)
#                                                   GET args = the query string (dict of lists); POST args = the JSON body
#   ext_route(..., prefix=True)                         matches every path that starts with the given text
#   ext_door_route('POST', '/neuron/x/put', fn)         the same, on the node door (port 8191, home network): fn(handler) does its own reply
#   ext_runner_tool('x_name', fn)                       a task file with "tool": "x_name" calls fn(request dict) -> dict
#   ext_busy_check(fn)                                  fn() -> list of plain-words jobs; a safe restart waits while it lists any
#   ext_page_script('/x/thing.js')                      a <script> tag added to the panel page
#   ext_background(fn)                                  a loop started with the panel's own loops (not in --demo)
# New features use these and never grow Handler's if-chain.
#   ext_mcp_tool('name', {'description', 'schema', 'fn'})   a tool for Tools\localbrain_mcp.py (fn(args dict) -> text); api 2
#   ext_pipeline_step('kind', fn, spec)                 a step type for user pipelines (Pipelines\<id>\pipeline.json); api 2
EXT = {'routes': {}, 'prefix': [], 'door': {}, 'runner': {}, 'busy': [], 'scripts': [], 'bg': [], 'raw': [], 'mcp': {}, 'steps': {}}
EXT_API = 2                 # Dec 4 (modular-core): api 2 adds mcp_tool, room_command, room_preset, pipeline_step. api 1 plugins still load.


def ext_route(method, path, fn, prefix=False):
    method = method.upper()
    if prefix: EXT['prefix'].append((method, path, fn))
    else: EXT['routes'][(method, path)] = fn
def ext_door_route(method, path, fn): EXT['door'][(method.upper(), path)] = fn
def ext_raw_route(prefix, fn):
    """Nov 22: a path prefix whose requests are handed over untouched - any method, body not read, after the front-door
    gate (this PC, or a PC signed in with the owner PIN). fn(h, method, u) writes its own answer and returns True.
    For the ComfyUI tab (a reverse proxy, websocket included)."""
    if (prefix, fn) not in EXT['raw']: EXT['raw'].append((prefix, fn))
def ext_raw_handle(h, method, u):
    for prefix, fn in EXT['raw']:
        if u.path == prefix.rstrip('/') or u.path.startswith(prefix):
            try: return bool(fn(h, method, u))
            except Exception as e:
                try: h.send(502, {'error': str(e)[:300]})
                except Exception: pass
                return True
    return False
def ext_runner_tool(name, fn): EXT['runner'][name] = fn
def ext_busy_check(fn):
    if fn not in EXT['busy']: EXT['busy'].append(fn)
def ext_page_script(url):
    if url not in EXT['scripts']: EXT['scripts'].append(url)
def ext_background(fn):
    if fn not in EXT['bg']: EXT['bg'].append(fn)


def ext_mcp_tool(name, spec, by=''):
    """Dec 4 (api 2): an MCP tool served through Local-Brain. The MCP server (Tools\\localbrain_mcp.py) lists these next to its own
    tools and calls them through POST /api/e/mcp_call; a name its own tools already use is left out there."""
    n = str(name or '').strip().lower()
    if not re.match(r'^[a-z][a-z0-9_]{2,40}$', n): raise ValueError('an MCP tool name is a-z, 0-9 and _ (3 to 41 characters)')
    s = spec or {}
    if not callable(s.get('fn')): raise ValueError('an MCP tool needs fn(args) -> text')
    if n in EXT['mcp'] and EXT['mcp'][n]['by'] != by: raise ValueError('the MCP tool %s is taken' % n)
    schema = s.get('schema') or {'type': 'object', 'properties': {}}
    EXT['mcp'][n] = {'description': str(s.get('description') or n)[:1000], 'schema': schema, 'fn': s['fn'], 'by': by}
def ext_mcp_list(): return [{'name': n, 'description': t['description'], 'inputSchema': t['schema'], 'by': t['by']} for n, t in sorted(EXT['mcp'].items())]
def ext_mcp_call(name, args):
    t = EXT['mcp'].get(str(name or ''))
    if not t: raise ValueError('no such tool: %s' % name)
    out = t['fn'](args if isinstance(args, dict) else {})
    return out if isinstance(out, str) else json.dumps(out, indent=1, default=str)
def ext_pipeline_step(kind, fn, spec=None, by=''):
    """Dec 4 (api 2): a step type for user pipelines. fn(step dict, ctx) -> {'out': text, 'files': [...]}; spec says its fields"""
    k = str(kind or '').strip().lower()
    if not re.match(r'^[a-z][a-z0-9_]{1,30}$', k): raise ValueError('a step kind is a-z, 0-9 and _')
    if not callable(fn): raise ValueError('a step needs fn(step, ctx)')
    if k in EXT['steps'] and EXT['steps'][k]['by'] != by: raise ValueError('the step kind %s is taken' % k)
    EXT['steps'][k] = {'fn': fn, 'spec': dict(spec or {}), 'by': by}
def _ext_mcp_get(h, q):
    return {'tools': ext_mcp_list(), 'addons': sorted(k for k, v in (globals().get('PLUGINS') or {}).items() if v.get('loaded'))}
def _ext_mcp_post(h, b):
    if not h.local_only(): raise PermissionError('MCP tools run for this PC only.')
    return {'text': ext_mcp_call((b or {}).get('name'), (b or {}).get('arguments'))}


def ext_find(method, path):
    fn = EXT['routes'].get((method, path))
    if fn: return [fn]
    return [f for m, p, f in EXT['prefix'] if m == method and path.startswith(p)]


def ext_reply(h, r):
    """turns what a route function returned into an answer; False if it returned None (not handled)"""
    if r is None: return False
    if isinstance(r, tuple) and r[:1] == ('DONE',): return True             # F2: the route wrote its own answer (own headers)
    if isinstance(r, tuple) and len(r) == 2 and r[0] == 'FILE':
        ext = os.path.splitext(r[1])[1].lower()
        ct = {'.png': 'image/png', '.webp': 'image/webp', '.bmp': 'image/bmp', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.js': 'text/javascript; charset=utf-8',
              '.css': 'text/css; charset=utf-8', '.html': 'text/html; charset=utf-8', '.json': 'application/json', '.svg': 'image/svg+xml'}.get(ext, 'application/octet-stream')
        with open(r[1], 'rb') as f: h.send(200, f.read(), ct)
        return True
    if isinstance(r, tuple) and len(r) == 3 and r[0] == 'RAW':        # ('RAW', bytes, content type)
        h.send(200, r[1], r[2]); return True
    if isinstance(r, dict) and r.get('_status'):
        code = r.pop('_status'); h.send(code, r); return True
    h.send(200, r)
    return True


def ext_handle(h, method, u, args):
    """called first by Handler; True when an extension answered"""
    for fn in ext_find(method, u.path):
        try:
            if ext_reply(h, fn(h, args)): return True
        except PermissionError as e: h.send(403, {'error': str(e)[:300]}); return True
        except Exception as e: h.send(400, {'error': str(e)[:300]}); return True
    return False


def ext_page(html):
    """the panel page with every extension's <script> tag added before </body>"""
    html = _snb(html)                                           # E1: this install's hub / owner / storage names
    # Dec 4 (modular-core): the owner's account id for the page scripts (window.LB_OWNER_ID), never written in them
    # (in <head>, so the page's own inline scripts already see it)
    oid = re.sub(r'[^a-z0-9_-]', '', str(globals().get('OWNER_ID') or 'owner'))
    # and the look a window gets before it picks one: site.json ui.look, else Plain dark on an install that saved a style, else ''
    # (a hub from before the styles keeps the new look) - h_shell.js
    lk = str(site('ui.look') or ('dark' if site('install.profile') in ('solo', 'home', 'studio') else ''))
    lk = lk if lk in ('dark', 'light', 'new', 'redoubt', 'synthwave', 'classic') else ''
    own = b'<script>window.LB_OWNER_ID="' + oid.encode() + b'";window.LB_LOOK_DEFAULT="' + lk.encode() + b'";</script>'
    html = html.replace(b'<head>', b'<head>' + own, 1) if b'<head>' in html else own + html
    if not EXT['scripts']: return html
    tags = b''.join(b'<script src="' + s.encode() + b'"></script>' for s in EXT['scripts'])
    return html.replace(b'</body>', tags + b'</body>') if b'</body>' in html else html + tags


def ext_busy():
    out = []
    for fn in list(EXT['busy']):
        try: out += list(fn() or [])
        except Exception as e: plog('busy check %r failed: %r' % (getattr(fn, '__name__', fn), e))
    return out


ext_route('GET', '/api/e/mcp_tools', _ext_mcp_get)          # Dec 4 (api 2): read by Tools\localbrain_mcp.py
ext_route('POST', '/api/e/mcp_call', _ext_mcp_post)

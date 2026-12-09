# ----------------------------------------------------------------------------- Nov 29: Thoth (gpt-oss-120b) asks Claude and searches the web
# The owner asked for it: "add web search ... and can we have it ask the claude that's linked to its api ... or ask for assistance".
# Tools\BigBrain\skills_mcp.py (the 120B's skills server, on this PC) calls these. The Claude key stays in the panel: the
# 120B only gets the answer. Every Claude call is counted on the Usage page (chat_once does that) and the "Local only" lock
# and Offline mode are respected (web_search / chat_once are wrapped by 89f_models.py).
#   POST /api/bigbrain/ask_claude {question, context?, model?: sonnet | opus | haiku}   -> {answer, model, left_today}
#   POST /api/bigbrain/web        {q, n?}                                                 -> {results: [{title, url, snippet}], engine}
#   POST /api/bigbrain/page       {url}                                                   -> {text}
# This PC only (127.0.0.1), not a signed-in PC. Daily cap on Claude calls: CFG bigbrain_claude_daily (default 20).
BB_MODELS = {'sonnet': CLAUDE_MAIN, 'opus': 'claude-opus-5-5', 'haiku': CLAUDE_FAST}
CFG.setdefault('bigbrain_claude_daily', 20)
BB_ASK = {'day': '', 'n': 0}
BB_LOCK = threading.Lock()
# A94: the owner's name comes from site.json (owner.nick, else owner.name), not the code; bb_system() fills in the %s
BB_SYSTEM = ('You are Claude, consulted by a local model (gpt-oss-120b, called Thoth) on %s\'s home AI cluster (hub: a Dell, '
             'everything in C:\\LocalAI). It asks you for help, a second opinion or a check of its own answer. Reply to it directly: the '
             'facts that matter (numbers, names, commands exactly), the best approach, what to watch out for. Say plainly where you '
             'think it is wrong. Keep it under about 400 words unless the question needs more.')


def bb_owner():
    return str(site('owner.nick') or '').strip() or owner_name()


def bb_system():
    return BB_SYSTEM % bb_owner()


def _bb_here(h):
    if not _is_loop(h.client_address[0]): raise PermissionError('Thoth\'s tools answer on this PC only.')


def bb_public_url(url):
    """refuses addresses on this PC, the home network or the tailnet (the 120B must not read the panel through the page tool)"""
    import ipaddress, socket
    u = urllib.parse.urlparse(str(url or '').strip())
    if u.scheme not in ('http', 'https') or not u.hostname: raise RuntimeError('Give a full web address (https://...).')
    host = u.hostname.lower()
    if host == 'localhost' or host.endswith(('.local', '.lan', '.ts.net', '.internal', '.home')): raise RuntimeError('Only public web pages.')
    try: addrs = {a[4][0] for a in socket.getaddrinfo(host, u.port or (443 if u.scheme == 'https' else 80))}
    except OSError: raise RuntimeError('Could not find %s.' % host)
    for a in addrs:
        ip = ipaddress.ip_address(a.split('%')[0])
        if not ip.is_global or ip in ipaddress.ip_network('100.64.0.0/10'): raise RuntimeError('Only public web pages.')
    return u.geturl()


def bb_ask_claude(h, b):
    _bb_here(h)
    q = str(b.get('question') or '').strip()
    if not q: raise RuntimeError('Give a question.')
    if not claude_ready(): raise RuntimeError('Claude needs Hybrid mode and a Claude key on the Chat page.')
    cap = int(CFG.get('bigbrain_claude_daily') or 0); day = time.strftime('%Y-%m-%d')
    with BB_LOCK:
        if BB_ASK['day'] != day: BB_ASK.update(day=day, n=0)
        if BB_ASK['n'] >= cap:
            raise RuntimeError('Thoth has used its %d Claude questions for today. Work it out without Claude, or tell %s.' % (cap, bb_owner()))
        BB_ASK['n'] += 1
    model = BB_MODELS.get(str(b.get('model') or 'sonnet').strip().lower(), CLAUDE_MAIN)
    ctx = str(b.get('context') or '').strip()[:16000]
    msgs = [{'role': 'system', 'content': bb_system()},
            {'role': 'user', 'content': ('What the local model has so far:\n' + ctx + '\n\n' if ctx else '') + 'Its question:\n' + q[:8000]}]
    try: ans = claude_once(msgs, model=model, max_tokens=1500, timeout=240)
    except Exception:
        with BB_LOCK: BB_ASK['n'] = max(0, BB_ASK['n'] - 1)            # a failed call does not use up the day
        raise
    plog('Thoth asked Claude (%s): %s' % (model, q[:80]))
    return {'answer': ans, 'model': model, 'left_today': max(0, cap - BB_ASK['n'])}


def bb_web(h, b):
    _bb_here(h)
    if not CFG.get('online'): raise RuntimeError('Web search is off: Local-Brain is in Offline mode.')
    q = str(b.get('q') or '').strip()
    if not q: raise RuntimeError('Give something to search for.')
    res, engine = web_search(q, max(1, min(10, int(b.get('n') or 6))))
    usage_add('web', 'searches', 0)
    return {'results': res, 'engine': engine}


def bb_page(h, b):
    _bb_here(h)
    if not CFG.get('online'): raise RuntimeError('Reading web pages is off: Local-Brain is in Offline mode.')
    may_go_online('reading a web page')
    return {'text': web_page_text(bb_public_url(b.get('url')))[:20000]}


ext_route('POST', '/api/bigbrain/ask_claude', bb_ask_claude)
ext_route('POST', '/api/bigbrain/web', bb_web)
ext_route('POST', '/api/bigbrain/page', bb_page)


# ----------------------------------------------------------------------------- Dec 1: Thoth on / off button in the Local-Brain chat
# The owner asked for a button in the chat window that frees the Dell (stops Thoth = gpt-oss-120b on the P40, resumes the
# asset queue, releases its Callosum hold) and starts it again. ui\x_thoth.js draws it; bigbrain.py does the work.
#   GET  /api/thoth/state            -> {state: on | loading | stopping | away | off, page}
#   POST /api/thoth/switch {on: bool} -> {message}        owner only
THOTH_PY = J(ROOT, 'Tools', 'BigBrain', 'bigbrain.py')
THOTH = {'asked': '', 't': 0.0}
THOTH_PORT = 8086


def _thoth_health():
    """'on' (answering), 'loading' (llama-server up, model still loading) or 'off' (nothing on the port)"""
    try:
        with urllib.request.urlopen('http://127.0.0.1:%d/health' % THOTH_PORT, timeout=2) as r:
            return 'on' if r.status == 200 else 'loading'
    except urllib.error.HTTPError as e: return 'loading' if e.code == 503 else 'off'
    except Exception: return 'off'


def thoth_state(h=None, q=None):
    st = _thoth_health(); age = time.time() - THOTH['t']
    if THOTH['asked'] == 'on' and st == 'off' and age < 90: st = 'loading'          # bigbrain.py is still starting llama-server
    if THOTH['asked'] == 'off' and st != 'off' and age < 240: st = 'stopping'      # stop-later lets an answer finish first
    if st == 'off':
        try:
            with open(J(ROOT, 'BigBrain', 'away.json'), encoding='utf-8') as f: aw = json.load(f).get('state')
            if aw in ('away', 'coming back'): st = 'away'
        except (OSError, ValueError): pass
    return {'state': st, 'page': 'http://127.0.0.1:8087'}


def thoth_switch(h, b):
    if not is_owner(): raise PermissionError('Only the owner can start or stop Thoth.')
    on = bool((b or {}).get('on'))
    st = thoth_state()['state']
    if on and st in ('on', 'loading'): return {'message': 'Thoth is already %s.' % ('on' if st == 'on' else 'loading')}
    if not on and st in ('off', 'away'): return {'message': 'Thoth is already off: the P40 and the asset queue are free.'}
    exe = sys.executable.replace('pythonw.exe', 'python.exe')
    subprocess.Popen([exe, THOTH_PY, 'start' if on else 'stop-later'], cwd=os.path.dirname(THOTH_PY),
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x00000008 | 0x00000200 | NOWIN)
    THOTH['asked'] = 'on' if on else 'off'; THOTH['t'] = time.time()
    plog('Thoth %s from the chat page' % ('started' if on else 'stopped'))
    if on: return {'message': 'Starting Thoth: about 1-3 minutes. It checks the Callosum board, pauses the asset queue and takes the P40.'}
    return {'message': 'Stopping Thoth (lets an answer in progress finish): the P40 and the asset queue get the card back.'}


ext_route('GET', '/api/thoth/state', thoth_state)
ext_route('POST', '/api/thoth/switch', thoth_switch)
ext_route('GET', '/x/thoth.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_thoth.js')))
ext_page_script('/x/thoth.js')

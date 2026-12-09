# ----------------------------------------------------------------------------- install style + connect your plans (Dec 4, modular-core)
# One Local-Brain, three sizes. site.json install.profile picks which pages show:
#   solo   = one PC: Chat, Board Rooms, Library / archive / hand-offs, Models, Agents and the one-PC extras
#   home   = solo + helper PCs on the home network (Neurons, Files, Status) and a storage PC or NAS share
#   studio = home + the studio tools (Make, Asset queue, Cards, 3D engines, Jobs farm, Night shift) and the add-on packs
# No style saved = studio, so a cluster from before Dec 4 that never picked one keeps every page. Hidden means hidden only: the
# routes, loops and saved files stay, and switching back shows the pages again (Features page, "How big is your setup").
#   GET  /api/e/style   {'style', 'styles', 'hidden'}
#   POST /api/e/style   {'style': 'solo' | 'home' | 'studio'}                                           (owner, this PC)
#   GET  /api/e/plans   the plans the Board Room seats run on: installed?, which seats, how to connect
#   POST /api/e/plans   {'action': 'login', 'id'}  opens that plan's sign-in in its own window          (owner, this PC)
#                       {'action': 'show_all', 'on'}  list every Board Room seat, set up here or not
# Page side: ui\style.js.
ST_STYLES = ('solo', 'home', 'studio')
ST_INFO = {'solo': 'One PC: chat with local and online AIs, Board Rooms, your library and hand-offs.',
           'home': 'One PC plus helper PCs on your home network (Neurons) and a storage PC or NAS share.',
           'studio': 'Everything: per-card holds, the Jobs farm, the asset queue and the add-on packs.'}
ST_HOME_PAGES = ['neurons', 'files', 'status']                                     # shown from home up
ST_STUDIO_PAGES = ['make', 'queue', 'cards', 'engines3d', 'jobs', 'night']         # studio only


def install_style():
    s = site('install.profile')
    return s if s in ST_STYLES else 'studio'


def style_at_least(s):
    """style_at_least('home') -> True on home and studio"""
    return ST_STYLES.index(install_style()) >= ST_STYLES.index(s)


def style_pages_hidden():
    s = install_style()
    return (ST_HOME_PAGES + ST_STUDIO_PAGES) if s == 'solo' else list(ST_STUDIO_PAGES) if s == 'home' else []


def style_state():
    return {'style': install_style(), 'saved': site('install.profile') in ST_STYLES, 'hidden': style_pages_hidden(),
            'styles': [{'id': s, 'what': ST_INFO[s]} for s in ST_STYLES]}


def style_set(b):
    s = str((b or {}).get('style') or '')
    if s not in ST_STYLES: raise RuntimeError('Pick solo, home or studio.')
    SITE.setdefault('install', {})['profile'] = s; site_save()
    return dict(style_state(), message='Saved: %s. The page list changes when the page reloads.' % s)


# ----- connect your plans: the subscriptions the Board Room seats run on (no API keys, no per-token bill) -----
ST_PLANS = [
    {'id': 'claude', 'name': 'Claude plan', 'cmd': 'claude', 'seats': 'Claude, Fable, Opus, Sonnet',
     'how': 'Install Claude Code (powershell: irm https://claude.ai/install.ps1 | iex), then click Sign in.'},
    {'id': 'agy', 'name': 'Google AI plan (Antigravity)', 'cmd': 'agy', 'seats': 'Gemini, Carbon, Hydrogen, Orchestrator, Agy Opus, Agy Sonnet',
     'how': 'Install Antigravity and sign in once in its own window; the agy command comes with it.'},
    {'id': 'codex', 'name': 'ChatGPT plan (Codex)', 'cmd': 'codex', 'seats': 'GPT',
     'how': 'Install the codex command (npm install --prefix <Local-Brain>\\agents @openai/codex), then click Sign in.'},
]


def _st_plan_exe(pid):
    try:
        if pid == 'claude': return claude_code_exe() or ''
        if pid == 'agy': return agy_path() or ''
        if pid == 'codex': return rt_bin('codex') or ''
    except Exception: pass
    return ''


def plans_state():
    rows = [{'id': p['id'], 'name': p['name'], 'seats': p['seats'], 'how': p['how'], 'installed': bool(_st_plan_exe(p['id'])),
             'login': p['id'] in ('claude', 'codex')} for p in ST_PLANS]
    return {'plans': rows, 'show_all': bool(CFG.get('room_show_all_seats')), 'mode': CFG.get('mode', 'offline'),
            'note': 'Board Room seats on a plan you have not installed are left out of the seat list. They run in Hybrid mode only.'}


def plans_post(b):
    a = (b or {}).get('action')
    if a == 'show_all':
        CFG['room_show_all_seats'] = bool(b.get('on')); save_json(CFG_FILE, CFG)
        return dict(plans_state(), message='Every seat is listed.' if CFG['room_show_all_seats'] else 'Only seats set up here are listed.')
    if a == 'login':
        pid = str(b.get('id') or ''); exe = _st_plan_exe(pid)
        if pid not in ('claude', 'codex'): raise RuntimeError('That plan signs in from its own app.')
        if not exe: raise RuntimeError('Not installed on this PC yet.')
        if DEMO or not WIN: return {'message': 'Demo: the sign-in window would open now.'}
        bat = J(TOOLS, 'Room-Claude-Login.bat')
        if pid == 'claude' and os.path.isfile(bat): subprocess.Popen(['cmd', '/c', 'start', '', bat], cwd=TOOLS)
        else: subprocess.Popen(['cmd', '/c', 'start', '', 'cmd', '/k', exe, *(['login'] if pid == 'codex' else [])], cwd=ROOT)
        return {'message': 'The sign-in opened in its own window: follow it there, then come back.'}
    raise RuntimeError('Unknown action.')


def _st_route(fn_get, fn_post):
    def get(h, q): return fn_get()
    def post(h, b):
        if not e_owner_only(h): raise PermissionError('Only on this PC (or signed in as the owner).')
        return fn_post(b)
    return get, post


_st_g, _st_p = _st_route(style_state, style_set)
ext_route('GET', '/api/e/style', _st_g)
ext_route('POST', '/api/e/style', _st_p)
_st_g, _st_p = _st_route(plans_state, plans_post)
ext_route('GET', '/api/e/plans', _st_g)
ext_route('POST', '/api/e/plans', _st_p)
ext_page_script('/ui/style.js?v=' + LB_VERSION)

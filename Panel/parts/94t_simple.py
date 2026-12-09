# 94t_simple.py - Simple mode (Dec 8 2026): one switch that gives the whole panel a short, plain-word look.
# Powerful tools the average person can use: with the switch on, the page list is a handful of plain words, the text and
# buttons are bigger, and the hardware strip is folded into one "System: all good / busy / needs attention" pill.
# Nothing is removed. Switch it off and the panel is exactly as before. Every page stays reachable (address ending in
# #page=<page>, or the switch).
#
# How it is stored (the same pattern as the looks, ui\h_shell.js + 05_ext.py):
#   per window      localStorage 'lbSimple' = '1' | '0'      (a window that chose keeps its choice)
#   per install     site.json  ui.simple = true | false       (what a window gets before it chooses)
#   never chosen    ON for a fresh install (first run not finished, no features or setup size saved yet), else OFF.
#                   A fresh install's ON is written to site.json the first time the page is served, so finishing the
#                   first-run questions does not flip it back.
#
#   GET  /api/x/simple    {'on', 'saved', 'fresh', 'nav', 'names'}
#   POST /api/x/simple    {'on': true | false}          (this PC, or a signed-in PC: the usual front door)
#   page: ui\x_simple.js + ui\x_simple.css. This part edits no other part: it wraps ext_page to hand the page its settings.
#
# Writes: site.json ui.simple only. Never Keys\, panel-config.json, remote.json, nodes.json, users.json.

# The short page list, in order. 'page' is the page's id in the nav; 'name' is what the button says in Simple mode;
# 'what' is the line under its tile on the Home page. A page that is not installed or is switched off (Features, setup
# size) is skipped, so the list is never longer than this. 'home' is Simple mode's own page.
SIMPLE_NAV = [
    {'page': 'home', 'name': 'Home', 'what': 'Start here. See how things are going.'},
    {'page': 'chat', 'name': 'Chat', 'what': 'Ask a question, or get something written.'},
    {'page': 'staff', 'name': 'Staff', 'what': 'Your AI helpers: give them jobs and read their reports.'},
    {'page': 'make', 'name': 'Make things', 'what': 'Describe something and have it made.'},
    {'page': 'pictures', 'name': 'Pictures', 'what': 'Pictures from a description.'},
    {'page': 'files', 'name': 'Files', 'what': 'Find and open your files.'},
    {'page': 'models', 'name': 'AI brains', 'what': 'The AI brains on this PC: add, swap or switch one on.'},
    {'page': 'library', 'name': 'Library', 'what': 'Your documents and reference books.'},
    {'page': 'about', 'name': 'Help', 'what': 'What Local-Brain is, and where to read more.'},
]
# Plain words for page names, used on the nav buttons while Simple mode is on (and nowhere else). Pages outside the short
# list are in here too, because a page opened by its address shows its button until you leave it.
SIMPLE_NAMES = {
    'neurons': 'Computers', 'room': 'Meetings', 'models': 'AI brains', 'services': 'Engines', 'status': 'What is running',
    'queue': 'Waiting list', 'tokens': 'Word count log', 'aitools': 'AI programs', 'night': 'Overnight work',
    'handoffs': 'Notes between chats', 'features': 'Switch things on or off', 'plugins': 'Add-ons', 'users': 'People',
    'pchelp': 'PC helper', 'skills': 'Skills', 'memory': 'What it remembers',
}
SIMPLE_NAMES.update({x['page']: x['name'] for x in SIMPLE_NAV})


def simple_fresh():
    """a brand-new install: the first-run questions are not finished and nothing was picked yet"""
    # Neon review B1: Install-Hub.ps1 always writes install.profile (solo / home / studio), so it is not a sign of use
    return not site('first_run_done') and site('features') is None


def simple_saved():
    v = site('ui.simple')
    return v if isinstance(v, bool) else None


def simple_default():
    """what a window that never chose gets"""
    v = simple_saved()
    return simple_fresh() if v is None else v


def simple_state():
    return {'on': simple_default(), 'saved': simple_saved() is not None, 'fresh': simple_fresh(),
            'nav': [dict(x) for x in SIMPLE_NAV], 'names': dict(SIMPLE_NAMES)}


def simple_set(on):
    ui = SITE.get('ui')
    if not isinstance(ui, dict): ui = SITE['ui'] = {}
    ui['simple'] = bool(on); site_save()
    return dict(simple_state(), message='Simple mode is on.' if on else 'Simple mode is off. The full panel is back.')


def _simple_get(h, q): return simple_state()
def _simple_post(h, b):
    if not e_owner_only(h): raise PermissionError('Only on this PC (or signed in as the owner). This window still remembers your choice.')
    on = (b or {}).get('on')
    if not isinstance(on, bool): raise RuntimeError('Send on: true or false.')
    return simple_set(on)


def simple_page_head():
    """the <script> that tells the page its settings before anything draws (no flash of the full panel)"""
    if simple_saved() is None and simple_fresh():
        try: simple_set(True)          # keep a fresh install's ON once the first-run questions are done
        except Exception as e: plog('simple mode: could not save the default: %r' % e)
    st = simple_state()
    js = json.dumps({'on': st['on'], 'nav': st['nav'], 'names': st['names']}).replace('</', '<\\/')
    return b'<script>window.LB_SIMPLE=' + js.encode('utf-8') + b';</script>'


_simple_ext_page = ext_page
def ext_page(html):
    html = _simple_ext_page(html)
    try: tag = simple_page_head()
    except Exception as e:
        plog('simple mode: %r' % e); return html
    return html.replace(b'<head>', b'<head>' + tag, 1) if b'<head>' in html else tag + html


ext_route('GET', '/api/x/simple', _simple_get)
ext_route('POST', '/api/x/simple', _simple_post)
ext_route('GET', '/x/simple.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_simple.js')))
ext_route('GET', '/x/simple.css', lambda h, q: ('FILE', J(HERE, 'ui', 'x_simple.css')))
ext_page_script('/x/simple.js?v=1')

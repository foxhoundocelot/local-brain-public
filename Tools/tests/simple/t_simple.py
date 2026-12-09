# t_simple.py - Simple mode (parts\94t_simple.py + ui\x_simple.js + ui\x_simple.css, Dec 8 2026).
# Demo panel parts in a temp folder: no model, no GPU, no network. The page side is checked by reading the two ui files.
import os, sys, json, re
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'stack-fixes'))
from lbtest import load
ok = bad = 0
def check(name, cond):
    global ok, bad
    if cond: ok += 1
    else: bad += 1; print('FAIL', name)
def refused(fn, exc=(ValueError, RuntimeError)):
    try: fn(); return False
    except PermissionError: return exc is PermissionError
    except exc: return True
ns = load()
ROOT = ns['_ROOT']; J = os.path.join; HERE = ns['HERE']
PRIVATE = [J(ROOT, 'Panel', n) for n in ('panel-config.json', 'remote.json', 'nodes.json', 'users.json')] + [J(ROOT, 'Old', 'settings', n) for n in ('panel-config.json', 'remote.json', 'nodes.json', 'users.json')]
def snap():
    out = {}
    for p in PRIVATE: out[p] = (os.path.getmtime(p), os.path.getsize(p)) if os.path.isfile(p) else None
    out['keys'] = sorted((dp, tuple(sorted(fs))) for dp, dn, fs in os.walk(J(ROOT, 'Keys')))
    return out
def tree():
    out = set()
    for dp, dn, fs in os.walk(ROOT): out.update(os.path.relpath(J(dp, f), ROOT).replace(os.sep, '/') for f in fs)
    return out
BEFORE = snap(); FILES0 = tree()
SITE = ns['SITE']
def site_file(): return json.load(open(ns['SITE_FILE'], encoding='utf-8'))
class H(object):                                   # a request: from this PC (front door open) or from somewhere else
    def __init__(self, local=True): self.local = local
    def local_only(self): return self.local
JS = open(J(HERE, 'ui', 'x_simple.js'), encoding='utf-8').read()
CSS = open(J(HERE, 'ui', 'x_simple.css'), encoding='utf-8').read()
PART = open(J(HERE, 'parts', '94t_simple.py'), encoding='utf-8').read()

print('== plumbing')
parts = sorted(f for f in os.listdir(J(HERE, 'parts')) if f.endswith('.py'))
check('the part is 94t_simple.py: after Staff, before 95 (and so loaded by lbtest)', '94t_simple.py' in parts and parts.index('94s_staff.py') < parts.index('94t_simple.py') < parts.index('95_remote_dispatch_main.py') and '94t_simple.py' < '95_')
R = ns['EXT']['routes']
check('GET and POST /api/x/simple are registered', ('GET', '/api/x/simple') in R and ('POST', '/api/x/simple') in R)
check('the page script and the stylesheet have routes', ('GET', '/x/simple.js') in R and ('GET', '/x/simple.css') in R)
check('the script is added to the page once', sum(1 for s in ns['EXT']['scripts'] if s.split('?')[0] == '/x/simple.js') == 1)
r = R[('GET', '/x/simple.js')](None, {})
check('the script route serves ui\\x_simple.js', r[0] == 'FILE' and os.path.isfile(r[1]) and r[1].replace('\\', '/').endswith('ui/x_simple.js'))
r = R[('GET', '/x/simple.css')](None, {})
check('the stylesheet route serves ui\\x_simple.css', r[0] == 'FILE' and os.path.isfile(r[1]) and r[1].replace('\\', '/').endswith('ui/x_simple.css'))
check('Staff and room scripts are still registered (nothing was displaced)', '/x/staff.js' in ns['EXT']['scripts'] and '/x/room.js' in ns['EXT']['scripts'])
check('the part defines no Handler and edits no other part (only wraps ext_page)', 'class Handler' not in PART and re.findall(r'^def (\w+)', PART, re.M).count('ext_page') == 1 and '_simple_ext_page = ext_page' in PART)

print('== the short list and the plain names')
NAV = ns['SIMPLE_NAV']; NAMES = ns['SIMPLE_NAMES']
pages = [x['page'] for x in NAV]
check('the short list has 6 to 9 destinations', 6 <= len(NAV) <= 9)
check('it starts with Home and has Chat, Staff, Make, Files and Help', pages[0] == 'home' and all(p in pages for p in ('chat', 'staff', 'make', 'files', 'about')))
check('no page is listed twice', len(set(pages)) == len(pages))
check('every destination has a plain name and a one-line description', all(x.get('name') and x.get('what') and len(x['name']) <= 24 and len(x['what']) <= 80 for x in NAV))
check('the names use plain words (no jargon)', not any(re.search(r'neuron|node|token|gpu|llm|seat|agent|pipeline|cluster|comfy', x['name'] + ' ' + x['what'], re.I) for x in NAV))
check('the rename map says Neurons = Computers and Board Rooms = Meetings', NAMES.get('neurons') == 'Computers' and NAMES.get('room') == 'Meetings')
check('every listed page is in the rename map with its name', all(NAMES.get(x['page']) == x['name'] for x in NAV))
check('the Agents button is not renamed (the panel rewrites its text with a count)', 'agents' not in NAMES)
check('page ids in the map are plain ids', all(re.match(r'^[a-z0-9_-]{2,30}$', k) for k in NAMES))
html = open(J(HERE, 'panel.html'), encoding='utf-8').read()
ui_src = html + ''.join(open(J(HERE, 'ui', f), encoding='utf-8').read() for f in os.listdir(J(HERE, 'ui')) if f.endswith('.js'))
known = set(re.findall(r'data-page="([a-z0-9_-]+)"', ui_src)) | set(re.findall(r"dataset\.page = '([a-z0-9_-]+)'", ui_src)) | set(re.findall(r"addPage\('([a-z0-9_-]+)'", ui_src))
check('every listed or renamed page exists in the panel', all(p in known for p in set(pages) | set(NAMES)))

def private_words_for_test(here):
    """Neon review B6: the private words come from this hub's own site.json at run time (Tools\\scrub_check.py), never from the test itself"""
    import importlib.util
    tools = os.path.abspath(J(here, '..', 'Tools'))
    try:
        spec = importlib.util.spec_from_file_location('scrub_check_t', J(tools, 'scrub_check.py')); sc = importlib.util.module_from_spec(spec); spec.loader.exec_module(sc)
    except Exception: return ['examplepc', 'jane doe']
    d = os.path.abspath(here)
    for _ in range(6):                                     # the live Panel\\site.json, also when the test runs in a worktree under .claude\\worktrees
        p = J(d, 'site.json') if os.path.basename(d).lower() == 'panel' else J(d, 'Panel', 'site.json')
        if os.path.isfile(p):
            w = [x.lower() for x in sc.private_words(sc.load_site(p)) if len(x) >= 3]
            if w: return w
        d = os.path.dirname(d)
    return ['examplepc', 'jane doe']
PRIV = private_words_for_test(HERE)
check('no house names or PC names in the part or the page files (words from this hub\'s site.json)', not [w for w in PRIV if re.search(r'(?<![a-z0-9])%s(?![a-z0-9])' % re.escape(w), (PART + JS + CSS).lower())] and 'desktop-' not in (PART + JS + CSS).lower())

print('== the default: off on an install in use, on for a fresh one')
SITE.pop('ui', None); SITE.pop('first_run_done', None); SITE.pop('features', None); SITE.pop('install', None)
check('fresh install (first run not done, nothing picked): default is ON', ns['simple_fresh']() is True and ns['simple_default']() is True)
st = ns['simple_state']()
check('the state says on, fresh and not saved', st['on'] is True and st['fresh'] is True and st['saved'] is False)
SITE['first_run_done'] = True
check('an install that finished first run: default is OFF', ns['simple_fresh']() is False and ns['simple_default']() is False)
SITE.pop('first_run_done'); SITE['features'] = {'chat': True}
check('an install with features picked: default is OFF', ns['simple_default']() is False)
SITE.pop('features'); SITE['install'] = {'profile': 'home'}
check('a setup size alone (Install-Hub writes it) still counts as fresh: default is ON', ns['simple_default']() is True)
SITE.pop('install'); SITE['first_run_done'] = False; SITE['install'] = {'profile': 'solo'}
check('the exact site.json a fresh public install gets from Install-Hub.ps1 (first_run_done false, install.profile solo, no features): ON', ns['simple_fresh']() is True and ns['simple_default']() is True)
SITE.pop('first_run_done')
SITE.pop('install'); SITE['first_run_done'] = True; SITE['features'] = {'chat': True, 'staff': True}
check('an install in use, never chose: state is off and not saved', ns['simple_state']()['on'] is False and ns['simple_state']()['saved'] is False)
SITE['ui'] = {'simple': 'yes'}
check('a damaged saved value counts as not saved', ns['simple_saved']() is None and ns['simple_default']() is False)
SITE.pop('ui')

print('== the switch is stored (site.json ui.simple) and survives')
post = R[('POST', '/api/x/simple')]; get = R[('GET', '/api/x/simple')]
r = post(H(), {'on': True})
check('switching on answers on and saved', r['on'] is True and r['saved'] is True and 'on' in r['message'])
check('it is written to site.json as ui.simple = true', site_file().get('ui', {}).get('simple') is True)
check('GET reads it back', get(H(), {})['on'] is True)
SITE['ui']['look'] = 'light'
r = post(H(), {'on': False})
check('switching off answers off and stays saved', r['on'] is False and r['saved'] is True and 'full panel' in r['message'])
check('it is written as ui.simple = false, and other ui settings are kept', site_file()['ui'].get('simple') is False and site_file()['ui'].get('look') == 'light')
SITE['ui'].pop('look'); ns['site_save']()
check('a saved OFF wins over "fresh install"', (SITE.pop('first_run_done'), SITE.pop('features'), ns['simple_fresh'](), ns['simple_default']())[2:] == (True, False))
SITE['first_run_done'] = True
check('a saved ON wins on an install in use', (post(H(), {'on': True}), ns['simple_default']())[1] is True)
check('a request from somewhere else may not change the install', refused(lambda: post(H(False), {'on': False}), PermissionError) and ns['simple_default']() is True)
check('on must be true or false', refused(lambda: post(H(), {'on': 'yes'})) and refused(lambda: post(H(), {})) and refused(lambda: post(H(), None)))
check('reading needs no sign-in', get(H(False), {})['on'] is True)
check('the answer carries the list and the names', get(H(), {})['nav'] == NAV and get(H(), {})['names'] == NAMES)
check('the answer is a copy (changing it does not change the list)', (get(H(), {})['nav'][0].update(name='x'), NAV[0]['name'])[1] == 'Home')

print('== the page gets its settings before it draws')
page = ns['ext_page'](b'<html><head><title>t</title></head><body></body></html>')
m = re.search(rb'<script>window\.LB_SIMPLE=(\{.*?\});</script>', page)
check('the page head carries window.LB_SIMPLE', bool(m) and page.index(b'LB_SIMPLE') < page.index(b'<title>'))
cfg = json.loads(m.group(1).decode()) if m else {}
check('with on, the list and the names', cfg.get('on') is True and [x['page'] for x in cfg.get('nav', [])] == pages and cfg.get('names', {}).get('neurons') == 'Computers')
check('the look default is still handed over (ext_page was wrapped, not replaced)', b'LB_LOOK_DEFAULT' in page and b'LB_OWNER_ID' in page)
check('the page script tag is added, with the others', b'<script src="/x/simple.js' in page and b'<script src="/x/staff.js"' in page)
post(H(), {'on': False})
check('after switching off the page says off', b'window.LB_SIMPLE={"on": false' in ns['ext_page'](b'<html><head></head><body></body></html>'))
real = ns['ext_page'](open(J(HERE, 'panel.html'), 'rb').read())
check('the real panel page gets exactly one settings script and one script tag', real.count(b'window.LB_SIMPLE=') == 1 and real.count(b'/x/simple.js') == 1)
SITE.pop('ui'); SITE.pop('first_run_done'); SITE.pop('features', None); ns['site_save']()
page = ns['ext_page'](b'<html><head></head><body></body></html>')
check('a fresh install: the first page served says ON', b'window.LB_SIMPLE={"on": true' in page)
check('and that ON is written down, so finishing first run does not flip it', site_file().get('ui', {}).get('simple') is True)
SITE['first_run_done'] = True; SITE['features'] = {'chat': True}
check('after first run is finished it is still ON', ns['simple_default']() is True and b'window.LB_SIMPLE={"on": true' in ns['ext_page'](b'<html><head></head><body></body></html>'))
SITE.pop('ui'); ns['site_save']()
page = ns['ext_page'](b'<html><head></head><body></body></html>')
check('an install in use that never chose: the page says OFF and nothing is written', b'window.LB_SIMPLE={"on": false' in page and 'ui' not in site_file())
keep = SITE.get('ui'); SITE['ui'] = {'simple': True}; hold = dict(NAV[1]); NAV[1]['what'] = '</script><script>alert(1)</script>'
page = ns['ext_page'](b'<html><head></head><body></body></html>')
check('text in the settings cannot close the script tag', page.count(b'</script>') == 2 + len(ns['EXT']['scripts']) and b'<\\/script>' in page)
NAV[1].clear(); NAV[1].update(hold); SITE.pop('ui')

print('== the stylesheet: everything under the one body class')
rules = re.findall(r'([^{}]+)\{([^{}]*)\}', re.sub(r'/\*.*?\*/', '', CSS, flags=re.S).replace('@media (min-width:901px){', '').replace('@media (prefers-reduced-motion:reduce){', ''))
sels = [(s.strip(), body) for sel, body in rules for s in sel.split(',')]
check('the stylesheet parsed into rules', len(sels) > 40)
outside = [s for s, b in sels if 'body.lbSimple' not in s]
check('rules outside body.lbSimple only style the switch, the pill and the settings card',
      bool(outside) and all(re.match(r'^(#lbsBox|#lbsToggle|#lbsPill|#lbsMode|#lbsCard)', s) for s in outside))
strip = [(s, b) for s, b in sels if '#strip' in s]
check('the hardware strip is hidden only under body.lbSimple', bool(strip) and all(s.startswith('body.lbSimple') for s, b in strip) and any('visibility:hidden' in b and 'height:0' in b for s, b in strip))
check('and comes back when the pill is opened (body.lbsStrip)', any(':not(.lbsStrip)' in s for s, b in strip))
check('with the switch off the pill is not shown', any(s == '#lbsPill' and 'display:none' in b for s, b in sels) and any(s == 'body.lbSimple #lbsPill' and 'inline-flex' in b for s, b in sels))
check('pages outside the short list are hidden from the list, not removed, and the open page always shows',
      any(s == 'body.lbSimple nav > button[data-page]:not(.lbsKeep):not([aria-current="page"])' and 'display:none' in b for s, b in sels))
check('a button hidden by Features or the setup size is never shown again by Simple mode', not any(re.search(r'\[hidden\]\)?\s*$', s) is None and 'lbsKeep' in s and re.search(r'display:(block|flex)', b) and ':not([hidden])' not in s for s, b in sels))
check('the dense parts of the list are folded away (groups, counters, mode keys, PC rail)', all(any(s == 'body.lbSimple ' + x and 'display:none' in b for s, b in sels) for x in ('nav > .lbGrp', '#lbCount', '#lbMode', '#lbRail')))
check('bigger list buttons', any(s == 'body.lbSimple nav > button[data-page]' and 'font-size:19px' in b and 'min-height:50px' in b for s, b in sels))
check('bigger pages', any(s == 'body.lbSimple main > section' and 'zoom:1.1' in b for s, b in sels))
check('Staff tech names are forced off under the class, and its switch is put away', any(s == 'body.lbSimple #stWrap .stTech' and 'display:none!important' in b for s, b in sels) and any(s == 'body.lbSimple #stWrap .stTog' and 'display:none!important' in b for s, b in sels))
check('Staff still has the things being hidden (.stTech, .stTog)', '.stTech' in open(J(HERE, 'ui', 'x_staff.js'), encoding='utf-8').read() and 'stTog' in open(J(HERE, 'ui', 'x_staff.js'), encoding='utf-8').read())
check('no look is named in the stylesheet except the folded-MORE fix (works with every look)', not re.search(r'lb-redoubt|lb-plain|lb-synth', CSS) and CSS.count('html.lb-shell') == 1)
check('the three states have a colour each', all(('data-s="%s"' % k) in CSS for k in ('good', 'busy', 'bad')))
check('the switch shows keyboard focus', '#lbsToggle:focus-visible' in CSS)
check('the order of the short list is set for 10 places', all(('data-lbs-i="%d"' % i) in CSS for i in range(10)))

print('== the page script')
check('one body class', "classList.toggle('lbSimple', on)" in JS)
check('kept per window in localStorage lbSimple', "const KEY = 'lbSimple'" in JS and 'localStorage.setItem(KEY' in JS and 'localStorage.getItem(KEY)' in JS)
check('a window that chose wins; otherwise the install default', "stored === '1' ? true : stored === '0' ? false : !!(C && C.on)" in JS)
check('the choice is also sent to the install', "fetch('/api/x/simple', {method: 'POST'" in JS and 'JSON.stringify({on: v})' in JS)
check('the switch is a real button with role switch and a label', '<button type="button" id="lbsToggle" role="switch" aria-checked="false"' in JS and '<span>Simple mode</span>' in JS and "setAttribute('aria-checked'" in JS)
check('the same switch is a labelled checkbox on the Features page', '<label class="lbsCk"><input type="checkbox" id="lbsCk"' in JS and "$e('features')" in JS)
check('the pill says System: all good / busy / needs attention', all(w in JS for w in ("'all good'", "'busy'", "'needs attention'", "'System: ' + h.word")))
check('the pill is a button that opens the hardware cards', 'id="lbsPill" aria-expanded="false" aria-controls="strip"' in JS)
check('names are put back when the switch goes off', 'b.dataset.lbsWas = b.textContent' in JS and 'b.textContent = b.dataset.lbsWas' in JS)
check('a button with something inside it is not renamed', '!b.children.length' in JS)
check('Home is in the list only while the switch is on (off = the full panel\'s own list)', 'n.removeChild(homeBtn)' in JS and 'if (on) n.insertBefore(b' in JS)
check('the first-run page is always kept', "p === 'firstrun'" in JS)
check('pages open from the address (#page=models)', 'hashchange' in JS and '(?:page=)?' in JS)
check('the chat-only window is left alone', "if (embed) return" in JS)
check('nothing is built from page text without escaping', all('${esc(' in l or '${need ?' in l or '${tiles.map' in l or '${on ?' in l or '[data-mode="${b.dataset.m}"]' in l for l in JS.splitlines() if '${' in l))
check('the Local / Free / Hybrid switch is in Simple mode (owner\'s call, Neon review B2)', all(x in JS for x in ('id="lbsMode"', 'data-m="offline"', 'data-m="free"', 'data-m="hybrid"', '#strip [data-mode='))
      and 'body.lbSimple #lbsMode{display:inline-flex' in CSS and re.search(r'(?m)^#lbsMode\{display:none\}', CSS))
check('"Take a look" on Home opens the Staff Inbox', "window.lbStaff.go('inbox')" in JS and 'data-box="inbox"' in JS)
check('AI brains is in the short list', any(x['page'] == 'models' and x['name'] == 'AI brains' for x in NAV))
check('no handler is written into the HTML', not re.search(r'\son[a-z]+="', JS))
check('Home lists only pages that are there and not switched off', 'usable(x.page)' in JS and '!b.hidden' in JS)
check('the lists are not copied into the script (one map, in the part)', 'Computers' not in JS and 'Meetings' not in JS)
check('only its own route is called', set(re.findall(r"fetch\('([^']+)'", JS)) == {'/api/x/simple'})

print('== Staff and features are as they were')
check('Staff is still on and its page is not hidden', ns['staff_feature_on']() is True and 'staff' not in ns['features_pages_hidden']())
check('the feature list is unchanged by this part (no simple row needed)', not any(f['id'] == 'simple' for f in json.load(open(J(HERE, 'features.json'), encoding='utf-8'))['features']))
check('the Staff tech-names setting itself is not touched', 'staff_prefs' not in PART and 'staff' not in re.sub(r'#.*|\'[^\']*\'', '', PART).lower())

print('== nothing private was touched')
AFTER = snap()
check('Keys\\ was never written', AFTER['keys'] == BEFORE['keys'])
check('panel-config.json, remote.json, nodes.json and users.json were never written', all(AFTER[p] == BEFORE[p] for p in PRIVATE))
check('no new file anywhere under the root (site.json is the only store)', tree() == FILES0)
check('the part writes through site_save only', 'save_json' not in PART and 'open(' not in PART and PART.count('site_save()') == 1)
print('%d ok, %d failed' % (ok, bad)); sys.exit(1 if bad else 0)

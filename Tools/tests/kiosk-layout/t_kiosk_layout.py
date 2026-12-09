# Kiosk layout 2.7.44 (Android\src\assets\app.html), Dec 8: no Services tile, the queue = next 5 + big pictures of finished
# assets, the video checker window beside "Closest to finished", the PC name in the GPU tiles' top-right corner.
# Uses t_kiosk_app.py's stand-in LB bridge + hub. python t_kiosk_layout.py  (KL_SHOTS=<folder> for the screenshots)
import base64, glob, io, json, os, pathlib, sys, tempfile
from playwright.sync_api import sync_playwright
HERE = pathlib.Path(__file__).resolve().parent
APP = HERE.parents[2] / 'Android' / 'src' / 'assets' / 'app.html'
SRC = (HERE.parent / 'kiosk-panel' / 't_kiosk_app.py').read_text(encoding='utf-8')
MOCK = SRC.split("MOCK = r'''", 1)[1].split("'''", 1)[0]
def sub(old, new):
    global MOCK
    assert old in MOCK, old; MOCK = MOCK.replace(old, new)
sub("const xo = localStorage.getItem('mockXs');", "window.RES = RES; const q0 = RES.qpic; RES.qpic = a => window.PICS && window.PICS[a.name] ? {type: 'image/jpeg', data: window.PICS[a.name]} : q0; RES.vidpeek = a => window.VIDOFF ? {off: true} : {type: 'image/jpeg', data: window.FRAME || '', name: 'kz50-video', step: 'checking from 2:30', at: '2:4' + (Date.now() % 10)}; RES.panel_poll.vidpeek = window.VIDM || null; RES.panel_poll.needs_you = {on: true, name: 'Owner', n: 0, items: [], sounds: window.BOOTSND || {}}; RES.sound = {slot: 'boot', type: 'audio/wav', data: 'Qk9PVA=='}; const xo = localStorage.getItem('mockXs');")
sub("reply(id, RES[op] || {error: 'unknown request'});",
    "reply(id, typeof RES[op] === 'function' ? RES[op](typeof a === 'string' ? JSON.parse(a || '{}') : (a || {})) : RES[op] || {error: 'unknown request'});")
sub("pics: i === 2 ? ['a.png', 'b.png'] : []", "pics: i === 2 || (i >= 14 && i < 22) ? ['a.png', 'b.png'] : []")
sub("name: 'kc_prop_' + i,", "name: (window.NAMES && NAMES[i]) || 'kc_prop_' + i,")

# real pictures for the screenshot: finished assets from C:\LocalAI\Assets, a saved game picture for the video window
def b64jpg(p, size):
    from PIL import Image
    im = Image.open(p).convert('RGB'); im.thumbnail((size, size)); b = io.BytesIO(); im.save(b, 'JPEG', quality=80); return base64.b64encode(b.getvalue()).decode()
pics = sorted(glob.glob(r'C:\LocalAI\Assets\*\*\*_concept.png') + glob.glob(r'C:\LocalAI\Assets\*\*\*_picture.png'), key=os.path.getmtime, reverse=True)[:8]
frames = sorted(glob.glob(r'C:\LocalAI\Claude-Tasks\*\video\frames\f_000100.jpg'))
PICS = {pathlib.Path(p).parent.name: b64jpg(p, 320) for p in pics}
FRAME = b64jpg(frames[0], 360) if frames else None
names = [None] * 26
for k, n in enumerate(PICS): names[21 - k] = n
INIT = 'window.NAMES = %s; window.PICS = %s; window.FRAME = %s;' % (json.dumps(names), json.dumps(PICS), json.dumps(FRAME))
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
tmp = pathlib.Path(tempfile.mkdtemp(prefix='lb_kl_'))
html = APP.read_text(encoding='utf-8'); i = html.index('<script>')
(tmp / 'app.html').write_text(html[:i] + MOCK + html[i:], encoding='utf-8')
url = (tmp / 'app.html').as_uri()
OUT = os.environ.get('KL_SHOTS') or str(HERE)
VID = {'name': 'kz50-video', 'step': 'checking from 2:30', 'at': '2:41', 'len': '14:05'}
errs = []
with sync_playwright() as p:
    try: b = p.chromium.launch(channel='msedge')
    except Exception: b = p.chromium.launch()
    def page(w, h, vid=None):
        c = b.new_context(viewport={'width': w, 'height': h}); pg = c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.add_init_script(INIT)
        pg.add_init_script('(' + json.dumps(vid) + ' && (window.VIDM = ' + json.dumps(vid) + '))')
        pg.goto(url + '?kc=1&hv=1')
        pg.wait_for_timeout(2600); pg.evaluate('panelPoll()'); pg.wait_for_timeout(2600); return c, pg
    for (w, h) in ((1920, 1080), (1280, 800)):
        c, pg = page(w, h, VID)
        side = pg.inner_text('#dSide')
        ok('%dx%d: no "Services on" tile' % (w, h), 'Services on' not in side)
        q = pg.query_selector('#dSide .qg')
        lines = q.query_selector_all('.ln') if q else []
        ok('%dx%d: the queue lists exactly the next 5, numbered' % (w, h), len(lines) == 5 and lines[0].inner_text().startswith('1.') and lines[4].inner_text().startswith('5.'), [x.inner_text()[:30] for x in lines])
        ok('%dx%d: "+N more in line"' % (w, h), q and '+' in q.inner_text() and 'more in line' in q.inner_text())
        figs = q.query_selector_all('.dn figure') if q else []
        dnb = q.query_selector('.dn').bounding_box() if q and q.query_selector('.dn') else None
        vis = [f for f in figs if dnb and f.bounding_box() and f.bounding_box()['height'] > 20 and f.bounding_box()['y'] + f.bounding_box()['height'] <= dnb['y'] + dnb['height'] + 1]
        imgs = [f.query_selector('img') for f in vis]
        loaded = [im for im in imgs if im and pg.evaluate('im => im.complete && im.naturalWidth > 0', im)]
        bw = vis[0].bounding_box()['width'] if vis else 0
        ok('%dx%d: "Just finished" pictures, big (old one was 5.5em ~ %d px), at least 4 whole ones showing, pictures loaded (a small, very full screen may leave them out rather than cut a tile)' % (w, h, 5.5 * 16),
           (w < 1900 and len(vis) == 0 and pg.evaluate("getComputedStyle(document.querySelector('#dSide .dn')).display") == 'none') or 'Just finished' in q.inner_text() and len(vis) >= 4 and bw >= 5.5 * pg.evaluate("parseFloat(getComputedStyle(document.getElementById('dash')).fontSize)") * 1.3 and len(loaded) == len(vis),
           {'whole': len(vis), 'w': bw, 'loaded': len(loaded)})
        v = pg.query_selector('#dVid')
        ok('%dx%d: a checker runs: the video window sits in the "Closest to finished" row' % (w, h), v is not None and pg.evaluate("v => !!v.closest('#dAst')", v))
        src1 = pg.evaluate("document.getElementById('dVidImg') && document.getElementById('dVidImg').src.slice(0, 30)")
        ok('%dx%d: its picture is filled and the caption names the run' % (w, h), src1 and src1.startswith('data:image/jpeg') and 'kz50-video' in pg.inner_text('#dVid'), (src1, v and pg.inner_text('#dVid')))
        # GPU tiles: the PC name in the top-right corner, not in the numbers
        bad = pg.evaluate("""() => [...document.querySelectorAll('#dGpu .gu')].map(g => { const r = g.getBoundingClientRect(), t = g.querySelector('.tg').getBoundingClientRect(),
            s = g.querySelector('.sd').getBoundingClientRect(), n = g.querySelector('.nm').getBoundingClientRect();
            return {pc: g.querySelector('.tg').textContent, right: Math.round(r.right - t.right), top: Math.round(t.top - r.top), below: t.bottom <= s.top + 1, apart: t.left >= n.right - 1, inside: t.right <= r.right && t.left >= r.left}; })
            .filter(x => x.right > 14 || x.top > 10 || !x.below || !x.apart || !x.inside)""")
        ok('%dx%d: every GPU tile has its PC name in the top-right corner, clear of the card name and the numbers' % (w, h), bad == [], bad)
        fit = pg.evaluate("[document.scrollingElement.scrollHeight - innerHeight, document.scrollingElement.scrollWidth - innerWidth]")
        print('   font size on the board: %s px, thumbnail rows: %s' % (pg.evaluate("getComputedStyle(document.getElementById('dash')).getPropertyValue('--f')"), round(dnb['height'] / vis[0].bounding_box()['height']) if vis else 0))
        ok('%dx%d: the dashboard fits one screen' % (w, h), fit[0] <= 0 and fit[1] <= 0, fit)
        ok('%dx%d: Needs You tile still there' % (w, h), pg.query_selector('#dNY') is not None or 'NEEDS YOU' not in html)
        if w == 1920:
            pg.screenshot(path=os.path.join(OUT, 'kiosk-2.7.44-1920x1080.png'))
            pg.wait_for_timeout(2300)
            ok('the window updates every 2 s (a new picture asked for)', pg.evaluate("CALLS.filter(x => x[0] === 'request' && x[1] === 'vidpeek').length") >= 2)
            pg.evaluate('window.VIDOFF = true'); pg.wait_for_timeout(2300)
            ok('the checker ends: the window goes away', pg.query_selector('#dVid') is None)
            pg.evaluate('RES.panel_poll.vidpeek = null; window.VIDOFF = false'); pg.evaluate('panelPoll()'); pg.wait_for_timeout(1500)
            n0 = pg.evaluate("CALLS.filter(x => x[0] === 'request' && x[1] === 'vidpeek').length"); pg.wait_for_timeout(4200)
            ok('no checker: no window and no picture requests', pg.query_selector('#dVid') is None and pg.evaluate("CALLS.filter(x => x[0] === 'request' && x[1] === 'vidpeek').length") == n0)
            pg.screenshot(path=os.path.join(OUT, 'kiosk-2.7.44-no-checker-1920x1080.png'))
        else:
            pg.screenshot(path=os.path.join(OUT, 'kiosk-2.7.44-1280x800.png'))
        c.close()
    # 2.7.44 boot line: once, after the first answer from the hub; the made-ahead boot.wav when the hub has one, else the hub voice
    def boot(sounds, voice):
        c = b.new_context(viewport={'width': 1920, 'height': 1080}); pg = c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.add_init_script(INIT + 'window.BOOTSND = %s;' % json.dumps(sounds))
        pg.add_init_script("localStorage.setItem('voice', JSON.stringify(%s))" % json.dumps(voice))
        pg.goto(url + '?kc=1&hv=1'); pg.wait_for_timeout(1500); pg.evaluate('panelPoll()'); pg.wait_for_timeout(1500); pg.evaluate('panelPoll()'); pg.wait_for_timeout(1200)
        k = pg.evaluate('CALLS'); c.close(); return k
    k = boot({'boot': ['boot.wav', 5]}, {'on': True, 'from': '03:00', 'to': '03:01', 'cpu': 99, 'gpu': 99})
    ok('boot: the made-ahead boot.wav is played once, the hub voice is not asked', [x[1] for x in k if x[0] == 'clip'].count('Qk9PVA==') == 1 and not any(x[0] == 'voicetext' and 'monitor online' in x[1] for x in k), [x[:2] for x in k if x[0] in ('clip', 'voicetext')])
    k = boot({}, {'on': True, 'from': '03:00', 'to': '03:01', 'cpu': 99, 'gpu': 99})
    ok('boot: no boot.wav on the hub: Local-Brain voice says it, once', [x[1] for x in k if x[0] == 'voicetext'].count('{"text":"Local Brain monitor online. Sync initiated."}') == 1, [x for x in k if x[0] == 'voicetext'])
    k = boot({'boot': ['boot.wav', 5]}, {'on': True, 'from': '00:00', 'to': '23:59', 'cpu': 99, 'gpu': 99})
    ok('boot: quiet hours / sleep window: silent', not any(x[0] in ('clip', 'voicetext', 'say') for x in k), k[-3:])
    k = boot({'boot': ['boot.wav', 5]}, {'on': False, 'from': '03:00', 'to': '03:01', 'cpu': 99, 'gpu': 99})
    ok('boot: voice switched off: silent', not any(x[0] in ('clip', 'voicetext', 'say') for x in k))
    # an older hub (no vidpeek in the poll): no window, no errors
    c, pg = page(1920, 1080, None)
    ok('older hub: no window', pg.query_selector('#dVid') is None)
    c.close()
    b.close()
ok('no page errors', not errs, errs[:3])
print('\n%d/%d pass' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)

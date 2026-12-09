# Needs You on the kiosk (Android\src\assets\app.html 2.7.43), Dec 8: the tile, the pop-up, Got it, clearing, the spoken nudge
# (Local-Brain's voice, no Android beep), night = visual only, the sound slots. Uses t_kiosk_app.py's stand-in LB bridge + hub.
import json, os, re, sys, tempfile, pathlib
from playwright.sync_api import sync_playwright
HERE = pathlib.Path(__file__).resolve().parent
APP = HERE.parents[2] / 'Android' / 'src' / 'assets' / 'app.html'
SRC = (HERE.parent / 'kiosk-panel' / 't_kiosk_app.py').read_text(encoding='utf-8')
MOCK = SRC.split("MOCK = r'''", 1)[1].split("'''", 1)[0]
hook = "const xo = localStorage.getItem('mockXs');"
assert hook in MOCK
MOCK = MOCK.replace(hook, "const nyo = localStorage.getItem('mockNY'); if (nyo) RES.panel_poll.needs_you = JSON.parse(nyo); window.RES = RES;\n  RES.sound = {slot: 'needs_you', type: 'audio/wav', data: 'TENBUlM='};\n  " + hook)
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
tmp = pathlib.Path(tempfile.mkdtemp(prefix='lb_ny_'))
html = APP.read_text(encoding='utf-8'); i = html.index('<script>')
(tmp / 'app.html').write_text(html[:i] + '<script>' + MOCK.strip()[len('<script>'):] if False else html[:i] + MOCK + html[i:], encoding='utf-8')
url = (tmp / 'app.html').as_uri()
ITEMS = [{'id': 'room:a1', 'src': 'agy', 'title': 'Gemini wants to use run_command', 'where': 'Local-Brain > Board Room kc-lore', 'since': 0, 'age_s': 420},
         {'id': 'Claude:abc', 'src': 'Claude', 'title': 'Claude wants to run a command', 'where': 'Claude on Dell, folder LocalAI', 'since': 0, 'age_s': 12}]
def NY(items, **k): return dict({'on': True, 'name': 'Owner', 'n': len(items), 'items': items, 'sounds': {}}, **k)
OUT = os.environ.get('NY_SHOTS') or str(HERE)
errs = []
with sync_playwright() as p:
    try: b = p.chromium.launch(channel='msedge')
    except Exception: b = p.chromium.launch()
    def page(ny, q='', w=1920, h=1080):
        c = b.new_context(viewport={'width': w, 'height': h}); pg = c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.add_init_script('localStorage.setItem("mockNY", %s)' % json.dumps(json.dumps(ny)))
        pg.goto(url + '?kc=1&hv=1' + q); pg.wait_for_timeout(2600); return c, pg
    def poll(pg, ny):
        pg.evaluate('ny => { RES.panel_poll.needs_you = ny; }', ny); pg.evaluate('panelPoll()'); pg.wait_for_timeout(500)
    # 1. nothing waits
    c, pg = page(NY([]))
    ok('1: the tile says All clear when nothing waits', 'All clear' in pg.inner_text('#dNY'), pg.inner_text('#dNY') if pg.query_selector('#dNY') else 'no tile')
    ok('1: no pop-up', pg.query_selector('#nyPop') is None)
    calls = pg.evaluate('CALLS'); nb = sum(1 for x in calls if x[0] == 'voicetext' and 'monitor online' in x[1])   # 2.7.44: the start-up line is not a Needs You sound
    ok('1: no sound, no voice (the 2.7.44 start-up line aside)', sum(1 for x in calls if x[0] == 'clip') == nb and not any(x[0] == 'voicetext' and 'monitor online' not in x[1] for x in calls), calls)
    # 2. two things wait (new): pop-up + sound + one spoken line in Local-Brain's voice
    pg.evaluate('CALLS.length = 0'); poll(pg, NY(ITEMS)); pg.wait_for_timeout(600)
    pop = pg.inner_text('#nyPop') if pg.query_selector('#nyPop') else ''
    ok('2: a pop-up: NEEDS YOU, who, what, where', all(x in pop for x in ('NEEDS YOU', 'Claude', 'Claude wants to run a command', 'Answer it: Claude on Dell, folder LocalAI', '+1 more waiting')), pop.replace('\n', ' | '))
    tile = pg.inner_text('#dNY'); ok('2: the tile lists both with "2 waiting"', '2 waiting' in tile.lower() and 'Gemini wants to use run_command' in tile and 'Board Room kc-lore' in tile, tile.replace('\n', ' | '))
    calls = pg.evaluate('CALLS'); clips = [x for x in calls if x[0] == 'clip']; vt = [x[1] for x in calls if x[0] == 'voicetext']
    ok('2: one spoken line, his name first', vt == ['{"text":"Owner, Claude needs your approval. 2 things are waiting."}'], vt)
    ok('2: the needs_you sound then the voice, and never the Android beep (tone flag off)', len(clips) == 2 and all(x[2] is False for x in clips), [(x[1][:10], x[2]) for x in clips])
    ok('2: no Android voice fallback used', not any(x[0] == 'say' for x in calls))
    flash = pg.evaluate("getComputedStyle(document.getElementById('nyPop')).animationName"); ok('2: the frame flashes (LCARS amber/red)', flash == 'nyFlash', flash)
    fit = pg.evaluate("[document.scrollingElement.scrollHeight - innerHeight, document.scrollingElement.scrollWidth - innerWidth]")
    ok('2: the dashboard still fits one screen with the tile', fit[0] <= 0 and fit[1] <= 0, fit)
    pg.screenshot(path=os.path.join(OUT, 'needs-you-popup-1920x1080.png'))
    # 3. the same items on the next poll: no second line (10-minute rule), pop-up stays
    pg.evaluate('CALLS.length = 0'); poll(pg, NY(ITEMS))
    ok('3: no repeat within 10 minutes', not any(x[0] == 'voicetext' for x in pg.evaluate('CALLS')))
    pg.evaluate('NYSAID = Date.now() - 601000'); pg.evaluate('CALLS.length = 0'); poll(pg, NY(ITEMS)); pg.wait_for_timeout(400)
    ok('3: still waiting after 10 minutes: one nudge again', len([x for x in pg.evaluate('CALLS') if x[0] == 'voicetext']) == 1)
    # 4. Got it: pop-up away, tile keeps them
    pg.click('#nyOk'); pg.wait_for_timeout(200); poll(pg, NY(ITEMS))
    ok('4: Got it closes the pop-up and it stays closed', pg.query_selector('#nyPop') is None)
    ok('4: the tile still lists them', '2 waiting' in pg.inner_text('#dNY').lower())
    pg.screenshot(path=os.path.join(OUT, 'needs-you-tile-1920x1080.png'))
    # 5. a new one after Got it pops up again; answering everything clears all
    poll(pg, NY(ITEMS + [{'id': 'task:t1', 'src': 'Local-Brain', 'title': 'Coder task waits for Allow', 'where': 'Local-Brain > Agents page', 'age_s': 3}]))
    ok('5: a NEW item pops up again', 'Coder task waits for Allow' in (pg.inner_text('#nyPop') if pg.query_selector('#nyPop') else ''))
    pg.click('#nyOk'); pg.wait_for_timeout(150); again = [dict(i) for i in ITEMS]; again[1]['since'] = 99
    poll(pg, NY(again)); ok('5: review #3: Claude asks again in the same window (new since) after Got it: pops up again', 'Claude wants to run a command' in (pg.inner_text('#nyPop') if pg.query_selector('#nyPop') else ''))
    poll(pg, NY([]))
    ok('5: all answered: pop-up gone, tile All clear', pg.query_selector('#nyPop') is None and 'All clear' in pg.inner_text('#dNY'))
    poll(pg, NY(ITEMS[:1], on=False)); ok('5: switched off on the hub: no tile, no pop-up', pg.query_selector('#dNY') is None or not pg.inner_text('#dNY').strip(), '')
    c.close()
    # 6. asleep (his sleep plan): visual only, steady and dim; screen not woken
    c, pg = page(NY([]), '&sl=1'); pg.evaluate("panelScreen(false)"); pg.evaluate('CALLS.length = 0'); poll(pg, NY(ITEMS)); pg.wait_for_timeout(500)
    calls = pg.evaluate('CALLS')
    ok('6: asleep: the pop-up is there', pg.query_selector('#nyPop') is not None)
    ok('6: asleep: no sound, no voice', not any(x[0] in ('clip', 'say', 'voicetext') for x in calls), [x[0] for x in calls])
    ok('6: asleep: the dark screen is not woken', ['screen', True] not in calls)
    ok('6: asleep: steady, no flashing', pg.evaluate("getComputedStyle(document.getElementById('nyPop')).animationName") == 'none')
    c.close()
    # 7. sound slots from the hub (his LCARS pack): the hub's file is played instead of the built-in tone
    c, pg = page(NY([])); pg.evaluate('CALLS.length = 0'); poll(pg, NY(ITEMS[1:], sounds={'needs_you': ['needs_you.wav', 123]})); pg.wait_for_timeout(500)
    calls = pg.evaluate('CALLS'); clips = [x for x in calls if x[0] == 'clip']
    ok("7: the hub's needs_you file is fetched and played", ['request', 'sound'] in calls and clips and clips[0][1] == 'TENBUlM=', [x[1][:12] for x in clips])
    pg.evaluate('CALLS.length = 0'); pg.evaluate("lbSpeak('Warning: test.')"); pg.wait_for_timeout(400); calls = pg.evaluate('CALLS')
    ok('7: other warnings: a soft chime clip first, never the Android beep', [x[2] for x in calls if x[0] == 'clip'] == [False, False], [x for x in calls if x[0] == 'clip'][:0])
    pg.evaluate("RES.voice = undefined"); pg.evaluate('CALLS.length = 0'); pg.evaluate("lbSpeak('Warning: no hub voice.')"); pg.wait_for_timeout(1400); calls = pg.evaluate('CALLS')
    sy = [x for x in calls if x[0] == 'say']
    ok('7: review #4: no hub voice: chime clip first, then Android voice without its beep', [x[0] for x in calls if x[0] in ('clip', 'say')] == ['clip', 'say'], [x[0] for x in calls])
    c.close()
    # 8. smaller screen: still fits
    c, pg = page(NY(ITEMS), '', 1280, 800); pg.wait_for_timeout(500)
    fit = pg.evaluate("[document.scrollingElement.scrollHeight - innerHeight, document.scrollingElement.scrollWidth - innerWidth]")
    ok('8: 1280x800: dashboard fits, pop-up on screen', fit[0] <= 0 and fit[1] <= 0 and pg.query_selector('#nyPop') is not None, fit)
    box = pg.evaluate("(() => { const r = document.getElementById('nyPop').getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; })()")
    ok('8: pop-up fully inside the screen', box[0] >= 0 and box[1] >= 0 and box[2] <= 1280 and box[3] <= 800, box)
    pg.screenshot(path=os.path.join(OUT, 'needs-you-popup-1280x800.png')); c.close()
    b.close()
ok('no page errors', not errs, errs[:3])
print('%d passed, %d failed' % (sum(R), len(R) - sum(R))); sys.exit(0 if all(R) else 1)

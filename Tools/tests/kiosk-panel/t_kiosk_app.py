import re
# Kiosk / status panel app test (Dec 6): opens Android\src\assets\app.html in a browser with a stand-in LB bridge (no phone, no hub)
# A: a fresh install (no screen lock) asks "phone or status panel" first; the panel path shows no PIN / fingerprint step.
# B: the pre-configured kiosk build (kiosk.json) pairs by itself as a status panel, opens the Cluster screen full-screen, ONLINE bar.
# C: a paired panel restarted goes straight to the dashboard.
import json, os, sys, tempfile, pathlib
from playwright.sync_api import sync_playwright
HERE = pathlib.Path(__file__).resolve().parent
APP = HERE.parents[2] / 'Android' / 'src' / 'assets' / 'app.html'
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
MOCK = r'''<script>
(function(){
  const q = new URLSearchParams(location.search), st = JSON.parse(localStorage.getItem('mockSt') || 'null') || {paired: false, kiosk: false, view_only: false, setup: {}, hub: '', hub_code: ''};
  const save = () => localStorage.setItem('mockSt', JSON.stringify(st)); window.CALLS = [];
  const reply = (id, r) => setTimeout(() => window.lbReply(id, r), 20);
  const H = (n, f) => Array.from({length: 30}, (_, i) => f(i));
  const gpu = (name, t, u, w, lim, m, mt, fan) => ({name, temp: (q.get('ra') && /3070/.test(name)) ? 96 : t, util: u, watts: w, limit: lim, mem: m, mem_total: mt, fan});
  const gh = g => ({temp: H(30, i => g.temp - 3 + i % 5), util: H(30, i => Math.max(0, g.util - 20 + (i * 7) % 40)), watts: H(30, i => g.watts), mem: H(30, i => 50)});
  const mk = (id, name, online, now) => ({id, name, online, now, hist: {cpu: H(30, i => (now.cpu || 0) + (i * 3) % 20), ct: H(30, i => (now.cpu_temp || 55) + i % 4), ram: H(30, i => 40 + i % 10), g: (now.gpus || []).map(gh)}});
  const disks = (...a) => a.map(([d, f, t]) => ({d, free: f, total: t}));
  const PCS = [
    mk('hub', 'HUB-PC', true, {time: q.get('nyhub') ? new Date().toLocaleTimeString('en-GB', {timeZone: 'America/New_York', hour12: false}) : (() => { const d = new Date(Date.now() - 3600000); return [d.getHours(), d.getMinutes(), d.getSeconds()].map(x => String(x).padStart(2, '0')).join(':'); })(), cpu: 34, cpus: [{name: 'Xeon E5-2680 v2 #1', temp: 61, load: 40, watts: 71}, {name: 'Xeon E5-2680 v2 #2', temp: 58, load: 28, watts: 64}], ram_used: 88.2, ram_total: 128,
      gpus: [gpu('Tesla P40', 71, 98, 211, 250, 21800, 24576, null), gpu('Tesla M40', 55, 40, 95, 250, 9100, 12288, null), gpu('NVIDIA GeForce GTX 1660 SUPER', 44, 3, 14, 125, 900, 6144, 35)], net_down: 2400000, net_up: 180000}),
    mk('n1', 'Z440 Cortex', true, {cpu: 12, cpu_temp: 49, cpu_name: 'Xeon E5-1650 v4', ram_used: 21.4, ram_total: 64, uptime_h: 77, gpus: [gpu('Quadro P2000', 41, 5, 22, 75, 1200, 5120, 30)], disks: disks(['C:', 120, 476], ['D:', 1400, 3726], ['E:', 80, 1863], ['F:', 2900, 7452]), net_down: 120000, net_up: 4500000}),
    mk('n2', 'AM5', true, {cpu: 61, cpu_temp: 78, cpu_name: 'Ryzen 7 7700X', ram_used: 30.2, ram_total: 64, uptime_h: 12, gpus: [gpu('NVIDIA GeForce RTX 5060', 66, 95, 141, 145, 7400, 8192, 55), gpu('NVIDIA GeForce RTX 2060 SUPER', 62, 88, 160, 175, 6100, 8192, 60)], disks: disks(['C:', 600, 1863], ['D:', 33, 931])}),
    mk('n3', 'MSI GE76', true, {cpu: 22, cpu_temp: 71, cpu_name: 'Core i7-11800H', ram_used: 18.1, ram_total: 32, uptime_h: 5, battery: 100, gpus: [gpu('NVIDIA GeForce RTX 3070 Laptop GPU', 58, 30, 60, 130, 3000, 8192, null)], disks: disks(['C:', 210, 953])}),
    mk('n4', 'MSI Thin', true, {cpu: 8, cpu_temp: 52, cpu_name: 'Core i5-12450H', ram_used: 9.8, ram_total: 16, uptime_h: 140, battery: 64, on_battery: true, gpus: [gpu('NVIDIA GeForce RTX 2050', 45, 0, 5, 45, 200, 4096, null)], disks: disks(['C:', 300, 476])}),
    mk('n5', 'Shop laptop', true, {cpu: 4, cpu_temp: 45, cpu_name: 'Core i7-8650U', ram_used: 6.1, ram_total: 16, uptime_h: 300, battery: 90, gpus: [{name: 'Intel(R) UHD Graphics 620', util: 12, mem: 310, mem_total: null, temp: null, watts: null, limit: null, fan: null, src: 'counters'}], disks: disks(['C:', 90, 238])}),
    mk('n6', 'Surface', false, {}),
    mk('n7', 'Pixel 7', true, {cpu: 15, cpu_temp: 38, ram_used: 5.2, ram_total: 8, battery: 77, phone: true, gpus: []}),
  ];
  const nPc = +(q.get('pcs') || PCS.length);
  const JOBS = Array.from({length: 26}, (_, i) => ({name: 'kc_prop_' + i, set: 'KCInterior', stage: i < 3 ? 'build' : i < 14 ? 'waiting' : i < 22 ? 'done' : 'shape', pct: i < 3 ? 60 + i * 9 : null, where: i < 3 ? 'am5:5060' : '', seq: i,
    pics: i === 2 ? ['a.png', 'b.png'] : [], failed: i === 23, approved: i > 18 && i < 22, needs_review: i === 15 ? 'Needs review 12:00: odd shape' : '', done_at: i, score: i === 16 ? 7 : null}));
  const DAYS = Array.from({length: 7}, (_, i) => { const d = new Date(Date.now() - 3600000 + i * 86400000); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); });
  const pad = x => String(x).padStart(2, '0'), lt = d => d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()) + 'T' + pad(d.getHours()) + ':' + pad(d.getMinutes());
  const T0 = new Date(); T0.setMinutes(Math.floor(T0.getMinutes() / 15) * 15, 0, 0);
  const M15 = {time: Array.from({length: 12}, (_, i) => lt(new Date(+T0 + i * 900000))), precipitation: [0, 0, 0.3, 0.5, 0, 0, 0, 0, 0, 0, 0, 0], weather_code: [2, 2, 61, 61, 3, 3, 3, 3, 3, 3, 3, 3]};
  const HR = {time: Array.from({length: 18}, (_, i) => lt(new Date(+T0 + (i + 1) * 3600000))), precipitation_probability: Array(18).fill(10), weather_code: Array(18).fill(3), temperature_2m: Array.from({length: 18}, (_, i) => 41 - i), wind_gusts_10m: Array(18).fill(36)};
  const WXR = {minutely_15: M15, hourly: HR, current: {time: lt(T0), precipitation: 0, temperature_2m: 41.3, apparent_temperature: 36, relative_humidity_2m: 70, weather_code: 2, wind_speed_10m: 9, is_day: 1}, daily_units: {temperature_2m_max: '°F'},
    daily: {time: DAYS, weather_code: [0, 2, 3, 61, 71, 95, 45], temperature_2m_max: [45, 47, 44, 50, 33, 58, 40], temperature_2m_min: [30, 32, 35, 41, 25, 44, 31], precipitation_probability_max: [0, 10, 20, 80, 60, 90, 5], sunrise: DAYS.map(d => d + 'T07:05'), sunset: DAYS.map(d => d + 'T16:42')}};
  const PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg==';
  const RES = {hello: {hub: 'DESKTOP-HUB', version: 'x'}, status: {hub: 'HUB-PC', services: ['Panel', 'Node door', 'Phone door', 'ComfyUI', 'Chat AI (M40)', 'BigBrain (P40)', 'Blender MCP', 'Queue runner', 'Glia', 'Tailscale'].map((n, i) => ({name: n, up: i !== 5}))},
    sensors: {pcs: PCS.slice(0, nPc)}, gwork: {pcs: {n2: {work: [{what: 'build', name: 'kc_prop_2', step: 'Blender build', pct: 78, mins: 3}], tagteam: 'normal'}, n1: {work: [{what: 'picture', name: 'kc_prop_1', pct: 40, est: true}]}}, hub: {work: [{what: 'shape', name: 'kc_prop_0', step: '3D shape', pct: 61, mins: 5}]}},
    glia: {on: true, kwh: 0.14, today: {parts: 31, wh: 840, usd: 0.12}, jobs: [{id: 'g1', title: 'Render KC rift turntable', status: 'running', n: 40, counts: {done: 22, failed: 1}, pct: 55, wh: 300}, {id: 'g2', title: 'Bake lightmaps', status: 'queued', n: 8, counts: {}, wh: 0}],
      pcs: [{name: 'AM5', online: true, running: [1]}, {name: 'Z440', online: true, running: []}, {name: 'MSI GE76', online: true, why: 'gaming'}, {name: 'Surface', online: false, why: 'offline'}]},
    xstatus: q.get('oldhub') ? undefined : {pcs: [{id: 'hub', cards: [{name: 'Tesla P40', use: 'pictures + 3D (ComfyUI), 1 running'}], board: [{chat: 'kc-build-dec6', holds: ['dell:runner'], doing: 'kz49 deploy', panel_job: false}], jobs: [{kind: '3D shape', name: 'kc_prop_0', pct: 61, est: false, step: 'Hunyuan3D', model: 'hy3d-2.1', card: 1, mins: 5, left_min: 3}]},
      {id: 'n2', board: [{chat: 'kc-build-dec6', holds: ['am5:unity', 'am5:5060'], doing: 'Unity build KC', panel_job: false}], jobs: [{kind: 'Unity build', name: 'KC kz49', pct: 40, est: true, mins: 12, left_min: 18}, {kind: 'Blender build', name: 'kc_prop_2', pct: 78}]},
      {id: 'n4', paused: 'paused: gaming', jobs: []}]},
    voice: q.get('hv') ? {type: 'audio/wav', data: 'UklGRg=='} : undefined, gfeed: q.get('gf') ? {on: true, pkgs: [{item: 'Anker USB-C Cable', carrier: 'Amazon', num: 'TBA123456789012', status: 'shipped', arriving: 'Tuesday, December 9', t: Date.now()}, {item: '', from: 'UPS', carrier: 'UPS', num: '1Z999AA10123456784', status: 'out for delivery', arriving: 'Today by 7:00 PM', t: Date.now()}], mail: [{from: 'Hub Sender', subject: 'Hub mail subject', t: Date.now() - 600000}], cal: [{title: 'Hub event', begin: Date.now() + 5 * 3600000, end: Date.now() + 6 * 3600000, all_day: false, where: ''}], mail_err: '', cal_err: ''} : undefined, extras: {hub_up_h: 167.5, backup: {last: '2026-12-06 13:53', ok: true, error: '', zip_mb: 27861, mirrored: 1512, free_gb: 338}, sync: {line: '12-05 11:59:49  pass done: 1 asset(s) copied to N:\Generated', at: Date.now() / 1000 - 7200}, drops: {n3: {t: Date.now() / 1000 - 3600, n24: 3}}, mailbox: {up: true, waiting: 2, last: 'kcp_10_suv.txt', last_at: Date.now() / 1000 - 900, secs: 66, code: 0, limit: q.get('gemok') ? 'Gemini quota used up' : '', reset_at: q.get('gemok') ? Date.now() / 1000 + 4 * 3600 : 0}}, drives: {pc: 'STORAGE-PC', node: 'n1', cluster: 'F', drives: [{letter: 'E', label: 'Asset Mirror', mode: 'rw'}, {letter: 'D', label: 'Movies', mode: 'ro'}], hub_disks: [{d: 'C:', free: 343, total: 930}, {d: 'D:', free: 71, total: 223}]}, runner: {busy: 'DESKTOP: kz50-build (unity_build)', last: 'kz49-build ok', waiting: 2, lanes: [{lane: 'HUB-PC', busy: 'kz50-build (unity_build)', secs: 754, last: ''}]}, usage: {today: {out: 12345, in: 54321, tps: 17.2}, week: {out: 476953, in: 753256}, saved_today: 0.42, hosted_today: {}, all: {out: 660000, in: 1850000, tps: 15.5}, savings: {since: '2026-11-07', today: {net: 0}, week: {net: 62.89}, all: {net: 218.99, net_premium: 235.57, tokens_out: 750227, tokens_in: 1904907, tokens_usd: 0.40, steps: 13512, jobs: 376, pictures_usd: 48.56, node_pics: 838, node_pics_usd: 33.52, meshes: 577, meshes_usd: 173.10, power_usd: 3.06}}, agy: q.get('noagy') ? null : {gemini_5h: 91, gemini_5h_reset: '2026-12-07T10:45:13Z', gemini_wk: 79, gemini_wk_reset: '2026-12-12T21:54:58Z', tp_5h: null, tp_5h_disabled: true, tp_5h_reset: '', tp_wk: 0, tp_wk_disabled: false, tp_wk_reset: '2026-12-10T10:37:17Z', at: '01:24'}, plans: q.get('noagy') ? null : {at: Date.now() / 1000, claude: {ok: true, items: [{label: 'This week', used: 58, resets: 'Tuesday 4:00 AM'}, {label: 'Fable', used: 61, resets: 'Tuesday 4:00 AM'}]}, gemini: q.get('gemok') ? {ok: true, items: [{label: 'Current usage', used: 100, resets: 'at 3:23 AM'}, {label: 'Weekly limit', used: 40, resets: 'Dec 9 at 7:23 AM'}]} : {ok: false, error: 'not signed in: run Usage-Browser-Signin.bat'}}}, queue: {jobs: JOBS, paused: false}, qpic: {type: 'image/png', data: PNG}, assets: {assets: []}, panel_poll: {cmds: [], every_s: 15, sched: q.get('sl') ? {label: 'Work', shifts: [{kind: 'work', title: 'Work', date: DAYS[1], start: '14:00', end: '22:30', all_day: false, begin_ms: Date.now() + 86400000}], sleep: null, windows: [{bed_ms: Date.now() - 3600000, wake_ms: Date.now() + 3600000, shift: 'x'}], asleep: q.get('sl') === '1'} : undefined}, app: {code: 0}};
  const xo = localStorage.getItem('mockXs'); if (xo) RES.xstatus = JSON.parse(xo);     // Dec 8: Tools/tests/activity/t_activity_ui.py puts its own xstatus here
  const base = {
    settings: () => JSON.stringify(Object.assign({secure: false, wifi: true, vpn: false, tailscale: false, version: '2.7.10', port: 8193, home: [], away: '', strongbox: false}, st)),
    setSetup: s => { st.setup = JSON.parse(s || '{}'); save(); }, takeLink: () => '', forget: () => { Object.assign(st, {paired: false, kiosk: false, view_only: false, setup: {}}); save(); },
    kioskConfig: () => q.get('kc') ? JSON.stringify({hub: '192.168.1.134', port: 8193, code: 'ABCD2345', name: 'Kiosk', wx: q.get('nowx') ? undefined : {name: 'Springfield, IL', lat: 39.8, lon: -89.64}}) : '',
    say: (t, tone) => { CALLS.push(['say', t]); return '{"voice":true}'; },
    playClip: (d, tone) => { CALLS.push(['clip', d, tone]); return true; },
    netInfo: () => JSON.stringify(q.get('ip') === 'none' ? {wifi: false, eth: false, ip: ''} : {wifi: true, eth: false, ip: q.get('ip') || '192.168.1.52'}), openWifiSettings: () => CALLS.push(['wifi']),
    calendar: () => JSON.stringify(q.get('noacc') ? {access: false} : {access: true, events: [{title: 'Dentist', begin: Date.now() + 3 * 3600000, end: Date.now() + 4 * 3600000, all_day: false, where: 'Main St', color: '#33AA77'}, {title: 'Trash day', begin: Date.UTC(2026, 11, 8), end: Date.UTC(2026, 11, 9), all_day: true, where: '', color: '#AA3377'}]}),
    askCalendar: () => CALLS.push(['askCalendar']), openMailAccess: () => CALLS.push(['openMailAccess']),
    mail: () => JSON.stringify(q.get('noacc') ? {access: false, gmail: true} : {access: true, gmail: true, list: [{from: 'Alice', subject: 'Parts shipped', t: Date.now() - 300000}, {from: 'eBay', subject: 'Your item sold', t: Date.now() - 7200000}, {from: 'Bob', subject: 'Lunch?', t: Date.now() - 90000000}, {from: 'Old', subject: 'old one', t: 0}]}),
    weather: (la, lo, id) => { CALLS.push(['weather', la, lo]); reply(id, WXR); }, geocode: (n, id) => reply(id, {results: [{name: 'Peoria', admin1: 'Illinois', latitude: 40.69, longitude: -89.59}]}),
    pairPanel: (h, p, c, n, id) => { CALLS.push(['pairPanel', h, p, c, n]); Object.assign(st, {paired: true, kiosk: true, view_only: true, hub: 'DESKTOP-HUB', hub_code: '123456'}); save(); reply(id, {ok: true, hub: 'DESKTOP-HUB'}); },
    pair: (h, p, c, n, id) => { CALLS.push(['pair']); reply(id, {error: 'phone pairing used'}); },
    request: (op, a, away, id) => { CALLS.push(['request', op]); if (op === 'voice') CALLS.push(['voicetext', String(a)]); reply(id, RES[op] || {error: 'unknown request'}); },
    discover: id => reply(id, {error: 'no hub found'}), checkUpdate: id => reply(id, {newer: false, mine: '2.7.10'}),
    screen: on => CALLS.push(['screen', on]), fullscreen: () => CALLS.push(['fullscreen']), panelStatus: () => '{"battery": 90}',
  };
  window.LB = new Proxy(base, {get: (o, k) => k in o ? o[k] : (...a) => { CALLS.push(['other', String(k)]); return ''; }});
})();
</script>'''
tmp = pathlib.Path(tempfile.mkdtemp(prefix='lb_kiosk_'))
html = APP.read_text(encoding='utf-8')
i = html.index('<script>'); (tmp / 'app.html').write_text(html[:i] + MOCK + html[i:], encoding='utf-8')
url = (tmp / 'app.html').as_uri()
errs = []
with sync_playwright() as p:
    try: b = p.chromium.launch(channel='msedge')
    except Exception: b = p.chromium.launch()
    def page():
        c = b.new_context(viewport={'width': 800, 'height': 1280}); pg = c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e) + ' @ ' + (e.stack or '')[:300])); return c, pg
    # A: fresh normal install
    c, pg = page(); pg.goto(url); pg.wait_for_timeout(700)
    body = pg.inner_text('body')
    ok('A: a fresh install asks phone or status panel first', 'What is this device?' in body, body[:120])
    pg.click('#mPanel'); pg.wait_for_timeout(400); body = pg.inner_text('#main')
    ok('A: the panel path shows only the Pair step', 'Pair with your hub' in body and 'Check the hub' not in body, body[:200])
    ok('A: no PIN / fingerprint / unlock text on the panel path', not any(w in body.lower() for w in ('unlock with', 'screen lock', 'your fingerprint')), body[:300])
    c.close()
    # B: pre-configured kiosk build, first start
    c, pg = page(); pg.goto(url + '?kc=1'); pg.wait_for_timeout(1500)
    calls = pg.evaluate('CALLS'); body = pg.inner_text('body')
    pc = [x for x in calls if x[0] == 'pairPanel']
    ok('B: pairs by itself as a status panel with the built-in code', pc and pc[0][1:4] == ['192.168.1.134', 8193, 'ABCD2345'], pc)
    ok('B: never uses the phone pairing', not any(x[0] == 'pair' for x in calls))
    ok('B: opens on the Cluster screen', pg.evaluate('tab') == 'status')
    ok('B: full-screen and screen kept on', ['fullscreen'] in calls and ['screen', True] in calls)
    ok('B: polls the hub as a panel', ['request', 'panel_poll'] in calls)
    ok('B: the bar says ONLINE', 'ONLINE' in pg.inner_text('#panelBar'), pg.inner_text('#panelBar'))
    ok('B: no chat / room tabs, no unlock text', pg.is_hidden('nav button[data-t="chat"]') and pg.is_hidden('nav button[data-t="room"]') and 'unlock' not in body.lower())
    pg.screenshot(path=str(HERE / 'kiosk-first-start.png'))
    # C: restart of the paired panel (same storage)
    pg.reload(); pg.wait_for_timeout(1200); calls = pg.evaluate('CALLS')
    ok('C: a paired panel restarts straight on the dashboard, no new pairing', pg.evaluate('tab') == 'status' and not any(x[0] == 'pairPanel' for x in calls))
    c.close()
    # D: the dense kiosk dashboard: one screen, no scrolling, at the 27-inch size and smaller ones
    FIT = """(() => { const d = document.getElementById('dash'); if (!d) return {dash: false};
      const pcs = [...document.querySelectorAll('#dPcs > .pc:not(.drv):not(.use):not(.sav)')], side = document.getElementById('dSide');
      return {dash: true, scroll: document.scrollingElement.scrollHeight - innerHeight, wscroll: document.scrollingElement.scrollWidth - innerWidth,
        f: parseFloat(getComputedStyle(d).fontSize), cols: getComputedStyle(document.getElementById('dPcs')).gridTemplateColumns.split(' ').length, tiles: pcs.length,
        over: pcs.filter(e => e.scrollHeight > e.clientHeight + 1 || e.scrollWidth > e.clientWidth + 1).length,
        bottom: Math.max(...pcs.map(e => e.getBoundingClientRect().bottom), side.getBoundingClientRect().bottom) - innerHeight,
        clock: (document.getElementById('dClock') || {}).innerText || '', clockRight: document.getElementById('dClock').getBoundingClientRect().right > innerWidth * 0.8,
        wxDays: document.querySelectorAll('#dWeek .wk .ww').length, weekBoxes: document.querySelectorAll('#dWeek .wk').length, asset: (document.querySelector('#dSide .ast') || {}).innerText || '', img: !!(document.getElementById('dAstImg') || {}).src,
        nav: getComputedStyle(document.getElementById('nav')).display, text: document.body.innerText}; })()"""
    for (w, h, extra, name) in [(1920, 1080, '', '1920x1080'), (1280, 800, '', '1280x800'), (2560, 1440, '', '2560x1440'), (1920, 1080, '&pcs=3', '1920x1080 3 PCs')]:
        c = b.new_context(viewport={'width': w, 'height': h}); pg = c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e) + ' @ ' + (e.stack or '')[:300]))
        pg.goto(url + '?kc=1' + extra); pg.wait_for_timeout(2500)
        r = pg.evaluate(FIT)
        ok('D %s: dashboard on' % name, r.get('dash'), r.get('dash'))
        if not r.get('dash'): c.close(); continue
        ok('D %s: no scrolling (down or across)' % name, r['scroll'] <= 0 and r['wscroll'] <= 0 and r['bottom'] <= 1, (r['scroll'], r['wscroll'], r['bottom']))
        ok('D %s: no tile cut off' % name, r['over'] == 0, r['over'])
        ok('D %s: every PC has a tile' % name, r['tiles'] == (3 if '3' in extra else 8), r['tiles'])
        mn = 7 if '1280' in name else 8   # Dec 7: the 27" board is 1920x1080; a 1280x800 screen now carries 4 more tiles
        ok('D %s: text size readable (>= %s px)' % (name, mn), r['f'] >= mn, '%s px, %s columns' % (r['f'], r['cols']))
        ok('D %s: clock and date top right' % name, r['clockRight'] and ':' in r['clock'] and '2026' in r['clock'], r['clock'].replace('\n', ' | '))
        ok('D %s: 7-day weather' % name, r['wxDays'] == 7, r['wxDays'])
        wa = pg.evaluate("[...document.querySelectorAll('#dSide .wxA')].map(e => e.innerText)")
        ok('D %s: weather heads-up (rain soon, freezing, wind)' % name, any('Rain starting' in x for x in wa) and any('Freezing' in x for x in wa) and any('gusts' in x for x in wa), wa)
        ok('D %s: closest asset with picture' % name, 'kc_prop_2' in r['asset'] and r['img'], r['asset'][:80])
        if not extra: ok('D %s: granular stats (cards, VRAM, disks, CPUs, net, jobs)' % name, all(x in r['text'] for x in ('P40', 'RTX 5060', 'VRAM', 'D: 33/931', 'Xeon E5-2680 v2 #2', 'MB/s', 'Blender build', 'battery 64%', 'offline')), '')
        ok('D %s: menu hidden until the top bar is tapped' % name, r['nav'] == 'none')
        if name == '1920x1080':
            pg.click('#dTtl'); pg.wait_for_timeout(200)
            ok('D: tapping the title shows the menu', pg.evaluate("getComputedStyle(document.getElementById('nav')).display") != 'none')
            pg.evaluate("document.body.classList.remove('navon')")
        pg.screenshot(path=str(HERE / ('kiosk-dash-%s.png' % name.replace(' ', '-')))); c.close()
    # F: calendar + Gmail tiles: shown with data, and a way to allow them when not yet allowed
    c = b.new_context(viewport={'width': 1920, 'height': 1080}); pg = c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(url + '?kc=1'); pg.wait_for_timeout(1800); side = pg.inner_text('#dSide')
    wk = pg.inner_text('#dWeek')
    ok('F: 7-day strip lists events and days off', 'Dentist' in wk and 'Trash day' in wk and 'Off work' in wk and pg.evaluate("document.querySelectorAll('#dWeek .wk').length") == 7, wk[:300])
    ok('F: strip boxes inside the screen, text about 2x the dash text', pg.evaluate("(() => { const fw = parseFloat(getComputedStyle(document.getElementById('dWeek')).fontSize), fd = parseFloat(getComputedStyle(document.getElementById('dPcs')).fontSize); return [...document.querySelectorAll('#dWeek .wk')].every(b => b.getBoundingClientRect().bottom <= innerHeight + 1) && fw >= 1.7 * fd; })()"), pg.evaluate("[getComputedStyle(document.getElementById('dWeek')).fontSize, getComputedStyle(document.getElementById('dPcs')).fontSize]"))
    ok('F: Gmail tile shows the last 3 only', 'Parts shipped' in side and 'Lunch?' in side and 'old one' not in side)
    ok('F: still fits one screen', pg.evaluate("document.scrollingElement.scrollHeight <= innerHeight") and pg.evaluate("[...document.querySelectorAll('#dPcs > .pc:not(.drv):not(.use):not(.sav)')].every(e => e.scrollHeight <= e.clientHeight + 1)"))
    c.close()
    c = b.new_context(viewport={'width': 1920, 'height': 1080}); pg = c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(url + '?kc=1&noacc=1'); pg.wait_for_timeout(1800)
    pg.click('[data-act="mail"]'); calls = pg.evaluate('CALLS')
    ok('F: not allowed yet: tapping opens notification access', ['openMailAccess'] in calls)
    pg.screenshot(path=str(HERE / 'kiosk-dash-not-signed-in.png')); c.close()
    # G: spoken warnings: hot parts speak once (not every refresh), red bar, quiet hours silence, test voice
    c = b.new_context(viewport={'width': 1920, 'height': 1080}); pg = c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.add_init_script("localStorage.setItem('voice', JSON.stringify({on: true, from: '03:00', to: '03:01', cpu: 75, gpu: 70}))")
    pg.goto(url + '?kc=1'); pg.wait_for_timeout(1800); pg.evaluate("drawDash()"); pg.wait_for_timeout(800)
    says = [x[1] for x in pg.evaluate('CALLS') if x[0] == 'say' and not x[1].startswith('Local Brain monitor')]
    ok('G: over-temp is spoken, once', len(says) == 1 and 'over-temperature' in says[0] and 'AM5' in says[0], says)
    ok('G: red warning bar on the dashboard', 'Surface is offline' in pg.inner_text('#dWarn') and '1 asset job failed' in pg.inner_text('#dWarn'), pg.inner_text('#dWarn')[:200])
    ok('G: still fits one screen', pg.evaluate("document.scrollingElement.scrollHeight <= innerHeight"))
    pg.evaluate("localStorage.setItem('voice', JSON.stringify({on: true, from: '00:00', to: '23:59', cpu: 75, gpu: 70})); ALR.hot = {}; drawDash()"); pg.wait_for_timeout(800)
    ok('G: quiet hours: nothing spoken', len([x for x in pg.evaluate('CALLS') if x[0] == 'say' and not x[1].startswith('Local Brain monitor')]) == 1 and 'quiet hours' in pg.inner_text('#dWarn'))
    pg.evaluate("localStorage.setItem('voice', JSON.stringify({on: false, from: '00:00', to: '23:59', cpu: 75, gpu: 70, cpuCrit: 77, gpuCrit: 99})); panelScreen(false); drawDash()"); pg.wait_for_timeout(1800)   # 2.7.43: the Android voice waits for the soft chime (~0.9 s)
    cs = [x[1] for x in pg.evaluate('CALLS') if x[0] == 'say' and not x[1].startswith('Local Brain monitor')]
    ok('G: critical breaks through quiet hours and voice-off, once, and wakes the screen', len(cs) == 2 and cs[1].startswith('Critical') and 'AM5' in cs[1] and pg.evaluate("PANEL_SCREEN") == 'on', cs[-1:])
    pg.evaluate("drawDash()"); pg.wait_for_timeout(800)
    ok('G: critical is not repeated every refresh', len([x for x in pg.evaluate('CALLS') if x[0] == 'say' and not x[1].startswith('Local Brain monitor')]) == 2)
    pg.evaluate("show('settings')"); pg.wait_for_timeout(300); pg.click('#vTest'); pg.wait_for_timeout(1400)
    ok('G: Test voice speaks even in quiet hours', any(x[0] == 'say' and 'test' in x[1] for x in pg.evaluate('CALLS')))
    pg.evaluate("show('status')"); pg.wait_for_timeout(900); pg.screenshot(path=str(HERE / 'kiosk-dash-warning.png')); c.close()
    # H: what each PC is doing (the hub's Status page) inside its own tile; an old hub without it keeps the old job lines
    c = b.new_context(viewport={'width': 1920, 'height': 1080}); pg = c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(url + '?kc=1'); pg.wait_for_timeout(1800); t = pg.inner_text('#dPcs')
    ok('H: Unity build, holds and job details in the PC tiles', all(x in t for x in ('Unity build KC kz49', 'am5:unity', '3D shape kc_prop_0', 'hy3d-2.1', '~18 min left', 'paused: gaming', 'pictures + 3D')), '')
    ok('H: still one tile per PC and one screen', pg.evaluate("document.querySelectorAll('#dPcs > .pc:not(.drv):not(.use):not(.sav)').length") == 8 and pg.evaluate("document.scrollingElement.scrollHeight <= innerHeight"))
    pg.screenshot(path=str(HERE / 'kiosk-dash-jobs.png')); c.close()
    c = b.new_context(viewport={'width': 1920, 'height': 1080}); pg = c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(url + '?kc=1&oldhub=1'); pg.wait_for_timeout(1800)
    ok('H: old hub (no xstatus): job lines from gwork still show', 'Blender build' in pg.inner_text('#dPcs')); c.close()
    # E: no weather place yet: the tile says where to set it, and Settings sets it
    c = b.new_context(viewport={'width': 1920, 'height': 1080}); pg = c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(url + '?kc=1&nowx=1'); pg.wait_for_timeout(1800)
    ok('E: no place yet: the weather tile says where to set it', 'Weather place' in pg.inner_text('#dSide'))
    pg.evaluate("show('settings')"); pg.wait_for_timeout(300); pg.fill('#wxIn', 'Peoria'); pg.click('#wxGo'); pg.wait_for_timeout(500)
    ok('E: Settings sets the weather place', 'Peoria, Illinois' in pg.inner_text('#wxSt') and any(x[0] == 'weather' for x in pg.evaluate('CALLS')), pg.inner_text('#wxSt'))
    pg.evaluate("show('status')"); pg.wait_for_timeout(800)
    ok('E: dashboard then shows 7 days', pg.evaluate("document.querySelectorAll('#dWeek .ww').length") == 7)
    pg.evaluate("show('settings')"); pg.wait_for_timeout(300); pg.fill('#shIn', 'Test Ship'); pg.click('#shGo'); pg.evaluate("show('status')"); pg.wait_for_timeout(800)
    ok('E: the ship name is a setting and shows on the ship', 'TEST SHIP' in pg.inner_html('#dShip'))
    shown = pg.inner_text('#dClock').split(chr(10))[0]; import datetime; want = (datetime.datetime.now() - datetime.timedelta(hours=1)).strftime('%I:%M').lstrip('0')
    ok('E: the clock follows the hub (board an hour off)', shown.startswith(want), (shown, want))
    c.close()
    # I: offline on the dashboard: a big bar says what the board sees and has a remote-friendly Wi-Fi button
    for ip, want in (('192.168.1.52', 'hub does not answer'), ('10.0.0.7', 'different network'), ('none', 'not on any Wi-Fi')):
        c = b.new_context(viewport={'width': 1920, 'height': 1080}); pg = c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(url + '?kc=1&ip=' + ip); pg.wait_for_timeout(1500); pg.evaluate("panelBar(false, 'Cannot reach the hub.')"); pg.wait_for_timeout(200)
        ok('I %s: offline bar shows on the dashboard and says why' % ip, pg.is_visible('#panelBar') and want in pg.inner_text('#panelBar'), pg.inner_text('#panelBar'))
        if ip == 'none':
            ok('I: Wi-Fi button has the remote focus and opens settings', pg.evaluate("document.activeElement.textContent") == 'Open Wi-Fi settings' and (pg.keyboard.press('Enter') or True) and any(x[0] == 'wifi' for x in pg.evaluate('CALLS')))
            pg.screenshot(path=str(HERE / 'kiosk-dash-offline.png'))
            pg.evaluate("panelBar(true, 'ok')"); ok('I: back online: the bar hides again', not pg.is_visible('#panelBar'))
        c.close()
    # J: Local-Brain's own voice: the hub's clip plays; an old hub without it falls back to the board's Android voice
    for hv in ('1', ''):
        c = b.new_context(viewport={'width': 1920, 'height': 1080}); pg = c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(url + '?kc=1&hv=' + hv); pg.wait_for_timeout(1500); pg.evaluate("CALLS.length = 0; voiceSay('Warning: test.', true)"); pg.wait_for_timeout(1400)
        k = [x[0] for x in pg.evaluate('CALLS')]
        if hv: ok('J: hub voice clip plays, Android voice stays quiet', 'clip' in k and 'say' not in k and ['request', 'voice'] in pg.evaluate('CALLS'), k)
        else: ok('J: hub without a voice: the board speaks itself (after the soft chime clip, 2.7.43)', 'say' in k and k.count('clip') <= 1 and k.index('say') > k.index('clip'), k)
        c.close()
    # K: night mode follows the hub's "asleep", not the board's own clock (2.7.29: the board went dim right after start)
    for sl, want in (('0', False), ('1', True)):
        c = b.new_context(viewport={'width': 1920, 'height': 1080}); pg = c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(url + '?kc=1&sl=' + sl); pg.wait_for_timeout(1800)
        ok('K: night mode %s when the hub says asleep=%s' % ('on' if want else 'off', want), pg.evaluate("document.body.classList.contains('night')") == want)
        c.close()
    # L: a board on UTC+8 next to an Eastern hub shows the hub's date and weekday (2.7.30: it said Monday on a Sunday evening)
    c = b.new_context(viewport={'width': 1920, 'height': 1080}, timezone_id='Asia/Shanghai'); pg = c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(url + '?kc=1&nyhub=1'); pg.wait_for_timeout(1800); txt = pg.inner_text('#dClock')
    want = pg.evaluate("new Date().toLocaleDateString('en-US', {timeZone: 'America/New_York', weekday: 'long'})")
    ok('L: UTC+8 board shows the hub weekday (%s)' % want, want.lower() in txt.lower() or want[:3].lower() in txt.lower(), txt)
    ev = pg.evaluate("new Date(Date.now() + 3 * 3600000).toLocaleTimeString('en-US', {timeZone: 'America/New_York', hour: 'numeric', minute: '2-digit'})")
    ok('L: calendar times in the hub zone too (%s)' % ev, ev.replace(' ', ' ') in pg.inner_text('#dWeek').replace(' ', ' ') or ev in pg.inner_text('#dWeek'), pg.inner_text('#dWeek').replace(chr(10),' | ')[:300])
    c.close()
    # M: Gmail + Calendar read on the hub (no Google account on the board)
    c = b.new_context(viewport={'width': 1920, 'height': 1080}); pg = c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(url + '?kc=1&noacc=1&gf=1'); pg.wait_for_timeout(2200); t = pg.inner_text('#dSide')
    ok('M: hub Gmail shows without a board account', 'Hub mail subject' in t and 'Sign in to Gmail' not in t, t[-300:])
    ok('M: hub calendar events merged in', 'Hub event' in pg.inner_text('#dWeek'))
    pg.screenshot(path=str(HERE / 'kiosk-dash-hubmail.png')); c.close()
    # N: the week strip shows the work shift in 12-hour time and "Off work" on other days; the top bar has one cluster power number + tokens
    c = b.new_context(viewport={'width': 1920, 'height': 1080}); pg = c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(url + '?kc=1&sl=0'); pg.wait_for_timeout(2200)
    bx = pg.evaluate("[...document.querySelectorAll('#dWeek .wk')].map(b => b.innerText)")
    ok('N: tomorrow says Work 2:00 PM-10:30 PM, today says Off work', 'Work 2:00 PM' in bx[1] and '10:30 PM' in bx[1] and 'Off work' in bx[0], bx[:2])
    sm = pg.inner_text('#dSum')
    ok('N: top bar: one estimated cluster power number and the token summary', 'cluster' in sm and 'tokens today' in sm and '12.3k' in sm and 'saved $218.99' in sm, sm)
    sv = pg.evaluate("(() => { const e = document.querySelector('#dSum .sav'); if (!e) return null; const c = getComputedStyle(e); return [e.innerText, c.color, c.fontWeight]; })()")
    ok('N: saved $ is green and bold', sv and 'saved $218.99' in sv[0] and sv[1] == 'rgb(51, 255, 102)' and int(sv[2]) >= 700, sv)
    wj = pg.evaluate("(() => { const e = document.querySelectorAll('#dWeek .wk')[1].querySelector('.wj.on'); return e.scrollWidth <= e.clientWidth + 1 && e.getBoundingClientRect().bottom <= e.closest('.wk').getBoundingClientRect().bottom; })()")
    ok('N: the work shift is shown whole (not cut off)', wj)
    dr = pg.evaluate("[...document.querySelectorAll('#dPcs .drv .dr')].map(e => e.innerText.replace(/\s+/g, ' '))")
    ok('O: drives tile: Cluster drive then Asset drive on top, every drive tagged with its PC, hub drives included', len(dr) >= 8 and 'Cluster drive' in dr[0] and '(F:)' in dr[0] and 'Asset drive' in dr[1] and 'Asset Mirror' in dr[1] and 'Z440 Cortex' in dr[0] and any('DESKTOP' in x and '(C:)' in x for x in dr), dr[:4])
    ok('O: drives tile fits on screen', pg.evaluate("(() => { const e = document.querySelector('#dPcs .drv'); const r = e.getBoundingClientRect(); return r.bottom <= innerHeight && e.scrollHeight <= e.clientHeight + 1; })()"))
    rn = pg.inner_text('#dSide')
    ok('O: task runner tile says what it is doing', 'TASK RUNNER' in rn.upper() and 'kz50-build' in rn and '12 min' in rn and '2 waiting' in rn.lower(), rn.replace(chr(10),' | ')[:400])
    gs = pg.evaluate("[...document.querySelectorAll('#dGpu .gu')].map(e => e.innerText.replace(/\s+/g, ' '))")
    ok('P: GPU strip: one tile per card with temperature and its PC', len(gs) >= 8 and any('P40' in x and '71' in x and 'HUB-PC' in x for x in gs) and any('5060' in x and 'AM5' in x for x in gs), gs[:3])
    sd = pg.inner_text('#dSide').lower()
    ig = [x for x in gs if 'UHD' in x]
    ok('P: Intel iGPU (Task Manager counters only): die temp from the CPU, load, no watts', ig and '45°' in ig[0] and 'die' in ig[0] and '12% load' in ig[0] and ' W' not in ig[0], ig)
    hv = pg.evaluate("(() => { const a = document.querySelector('#dPcs .pc2 .sav'), b = document.querySelector('#dPcs .pc2 .use'), w = document.getElementById('dPcs').clientWidth; if (!a || !b) return null; const x = a.getBoundingClientRect(), y = b.getBoundingClientRect(); return {same_row: Math.abs(x.top - y.top) < 2, left: x.left < y.left, a: x.width / w, b: y.width / w, over: [a, b].filter(e => e.scrollHeight > e.clientHeight + 1 || e.scrollWidth > e.clientWidth + 1).length}; })()")
    ok('P: Saved + AI usage are half tiles side by side in one row, nothing cut off (Dec 8)', hv and hv['same_row'] and hv['left'] and 0.4 < hv['a'] < 0.55 and 0.4 < hv['b'] < 0.55 and hv['over'] == 0, hv)
    ok('P: GPU tiles about twice as tall as before (2.7.44: measured in text lines, the PC name moved up into the name line)', pg.evaluate("document.querySelector('#dGpu .gu').getBoundingClientRect().height / parseFloat(getComputedStyle(document.getElementById('dash')).fontSize)") >= 6, pg.evaluate("document.querySelector('#dGpu .gu').getBoundingClientRect().height"))
    ok('P: backups tile: nightly backup + asset sync', 'backups' in sd and 'nightly backup' in sd and 'asset sync' in sd, sd[:200])
    ok('P: hub uptime and a flaky PC shown on the PC tiles', 'up 7 d' in pg.inner_text('#dPcs') or 'up 167' in pg.inner_text('#dPcs'), '')
    ok('P: no red alert when nothing is critical', not pg.evaluate("document.body.classList.contains('redalert')"))
    sm2 = pg.inner_text('#dSum')
    us = pg.inner_text('#dPcs .use')
    ok('R: AI usage tile: Claude 5-hour session ring, week 42% left, Fable 39%, Antigravity 5-hour rings with resets', '5-hour session' in us and 'This week' in us and '42%' in us and '39%' in us and 'Gemini 5-hour' in us and 'resets Mon' in us, us.replace(chr(10), ' | ')[:300])
    rc = pg.evaluate("[...document.querySelectorAll('#dPcs .use .dn')].map(e => e.style.getPropertyValue('--pc'))")
    ok('R: usage rings coloured (Claude week amber, AGY 3P week red)', rc[1:2] == ['#ffbb33'] and '#ff3344' in rc, rc)
    sv = pg.inner_text('#dPcs .sav')
    ok('R: saved tile: $218.99 total, $62.89 week, 3D models $173.10, electricity -$3.06, 15.5 tok/s', all(x in sv for x in ('$218.99', '$62.89', '$173.10', '-$3.06', '15.5')), sv.replace(chr(10), ' | ')[:300])
    pg.screenshot(path=str(HERE / 'kiosk-dash-week.png')); c.close()
    c = b.new_context(viewport={'width': 1920, 'height': 1080}); pg = c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(url + '?kc=1&ra=1&gf=1'); pg.wait_for_timeout(2600)
    ok('Q: red alert: panel flashes and the bar names the part', pg.evaluate("document.body.classList.contains('redalert')") and 'RED ALERT' in pg.inner_text('#dWarn').upper() and '3070' in pg.inner_text('#dWarn'), pg.inner_text('#dWarn'))
    pk = pg.inner_text('#dSide')
    ok('Q: packages tile: Amazon arriving day + UPS out for delivery', 'Anker USB-C Cable' in pk and 'Tuesday, December 9' in pk and 'Out for delivery' in pk and '1Z999AA10123456784' in pk, pk[-400:])
    pg.screenshot(path=str(HERE / 'kiosk-dash-redalert.png')); c.close()

    c = b.new_context(viewport={'width': 1920, 'height': 1080}); pg = c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(url + '?kc=1&noagy=1'); pg.wait_for_timeout(2200)
    ok('R: no agy / plans on the hub: no usage tile, token summary still there', pg.evaluate("!document.querySelector('#dPcs .use')") and 'tokens today' in pg.inner_text('#dSum')); c.close()
    c = b.new_context(viewport={'width': 1920, 'height': 1080}); pg = c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(url + '?kc=1&gemok=1&hv=1'); pg.wait_for_timeout(2600); sd = pg.inner_text('#dSide'); us = pg.inner_text('#dPcs .use')
    ok('S: Gemini rings in the AI usage tile beside Claude + Antigravity: 5-hour limit reached + reset, week 60% left; not in the side column',
       'GEMINI' in us.upper() and 'limit reached' in us.lower() and '3:23 AM' in us and '60%' in us and 'CLAUDE' in us.upper() and 'ANTIGRAVITY' in us.upper() and '5-hour limit reached' not in sd.lower(), us.replace(chr(10), ' | ')[:400])
    pg.screenshot(path=str(HERE / 'kiosk-dash-gemini.png'))
    ok('U: Gemini mailbox strip in the side column: running, 2 waiting, last question, limit reached with back-at time',
       'GEMINI MAILBOX' in sd.upper() and 'RUNNING' in sd.upper() and '2 waiting' in sd and 'kcp_10_suv' in sd and 'limit reached: back at' in sd.lower(), sd[:500].replace(chr(10), ' | '))
    pg.evaluate("CALLS.length = 0; if (!SCHED) SCHED = {label: 'Work'}; wakeAlarm({id: 'tw', shift: '2026-12-07 14:00'})"); pg.wait_for_timeout(1500)
    cl = pg.evaluate('CALLS'); clips = [x for x in cl if x[0] == 'clip']; vt = ' '.join(x[1] for x in cl if x[0] == 'voicetext')
    ok('T: wake alarm: a light trill (WAV, no beep tone), then the voice says "The time is h:mm AM/PM", no alarm sound',
       clips and clips[0][1].startswith('UklGR') and all(x[2] is False for x in clips) and re.search(r'The time is \d{1,2}:\d\d (AM|PM)', vt) is not None
       and not any(x[0] == 'other' and x[1] == 'alarm' for x in cl) and pg.evaluate("!!document.getElementById('wakeUp')"), str([x[:1] + [str(y)[:40] for y in x[1:]] for x in cl])[:400])
    pg.evaluate("document.getElementById('wkUp').click()"); c.close()
    b.close()
ok('no page errors', not errs, errs)
print('\n%d/%d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)

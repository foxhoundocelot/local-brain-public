"""diagrams.py - draws the Local-Brain brief diagrams as SVG (dev log palette) and PNG copies.
python diagrams.py <out_dir>   (PNG needs Playwright; SVGs are written either way)"""
import os, sys, html
OUT = sys.argv[1] if len(sys.argv) > 1 else 'images'
os.makedirs(OUT, exist_ok=True)
C = {  # fill, stroke, text
 'hub': ('#fff4dc', '#e8a317', '#5a3a00'), 'node': ('#eaf2ff', '#3d7bd9', '#0f2e66'), 'store': ('#e9f8f0', '#2e9e6a', '#0d4a2f'),
 'phone': ('#f6ecfb', '#b04fc7', '#4d1560'), 'ext': ('#f1f1f4', '#8a8f9c', '#2b2d31'), 'dark': ('#2b2d31', '#2b2d31', '#ffffff'),
 'red': ('#fff1f1', '#d33', '#6b0d0d'), 'code': ('#0f1320', '#8b7cf6', '#d6dbe8'), 'staged': ('#fff7e6', '#e8a317', '#5a3a00'),
}
FONT = "Inter, 'DejaVu Sans', 'Segoe UI', sans-serif"
class D:
    def __init__(s, w, h, title=None):
        s.w, s.h, s.el = w, h, []
        s.el.append('<rect width="%d" height="%d" fill="#ffffff"/>' % (w, h))
        if title: s.text(20, 30, title, 17, '#1d1d1f', 700, anchor='start')
    def text(s, x, y, t, size=12, color='#1d1d1f', weight=400, anchor='middle', italic=False):
        s.el.append('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="%s" font-weight="%s" text-anchor="%s"%s>%s</text>'
                    % (x, y, FONT, size, color, weight, anchor, ' font-style="italic"' if italic else '', html.escape(t)))
    def box(s, x, y, w, h, title, lines=(), kind='node', r=10, tsize=13, lsize=10.5, dash=False):
        f, st, tc = C[kind]
        s.el.append('<rect x="%s" y="%s" width="%s" height="%s" rx="%s" fill="%s" stroke="%s" stroke-width="2"%s/>'
                    % (x, y, w, h, r, f, st, ' stroke-dasharray="6 4"' if dash else ''))
        cy = y + 20 if lines else y + h / 2 + tsize / 3
        s.text(x + w / 2, cy, title, tsize, tc, 700)
        for i, ln in enumerate(lines): s.text(x + w / 2, y + 20 + (i + 1) * (lsize + 4), ln, lsize, tc)
        return (x, y, w, h)
    def badge(s, x, y, n):
        s.el.append('<circle cx="%s" cy="%s" r="11" fill="#e8264f" stroke="#fff" stroke-width="2"/>' % (x, y))
        s.text(x, y + 4, str(n), 11, '#fff', 700)
    def arrow(s, x1, y1, x2, y2, label='', color='#55595f', dash=False, both=False, lx=None, ly=None, lsize=10):
        mid = 'url(#ah)'
        s.el.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="1.8"%s marker-end="%s"%s/>'
                    % (x1, y1, x2, y2, color, ' stroke-dasharray="5 4"' if dash else '', mid, ' marker-start="url(#ah2)"' if both else ''))
        if label:
            s.label((lx if lx is not None else (x1 + x2) / 2), (ly if ly is not None else (y1 + y2) / 2 - 5), label, lsize)
    def path(s, d, color='#55595f', dash=False, label='', lx=0, ly=0):
        s.el.append('<path d="%s" fill="none" stroke="%s" stroke-width="1.8"%s marker-end="url(#ah)"/>' % (d, color, ' stroke-dasharray="5 4"' if dash else ''))
        if label: s.label(lx, ly, label)
    def label(s, x, y, t, size=10):
        w = len(t) * size * 0.56 + 10
        s.el.append('<rect x="%s" y="%s" width="%s" height="%s" rx="4" fill="#ffffff" fill-opacity="0.92"/>' % (x - w / 2, y - size, w, size + 5))
        s.text(x, y, t, size, '#444', 600)
    def svg(s):
        defs = ('<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
                '<path d="M0,0 L10,5 L0,10 z" fill="#55595f"/></marker>'
                '<marker id="ah2" viewBox="0 0 10 10" refX="1" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
                '<path d="M10,0 L0,5 L10,10 z" fill="#55595f"/></marker></defs>')
        return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d">%s%s</svg>'
                % (s.w, s.h, s.w, s.h, defs, ''.join(s.el)))
    def save(s, name):
        open(os.path.join(OUT, name + '.svg'), 'w', encoding='utf-8').write(s.svg()); DONE.append(name)
DONE = []

# 1 ---------------------------------------------------------------- the cluster map
d = D(1100, 660, 'The cluster: one hub, helper PCs, phones and a wall panel')
d.box(400, 230, 300, 170, 'HUB PC  (Local-Brain)', ['panel :8190 (this PC / PIN)', 'node door :8191 (home network)', 'remote :8192 · phone door :8193',
      'ComfyUI :8188 · chat AI :8080', 'big card 24 GB: pictures, 3D, big chat', 'small card 12 GB: chat AI'], 'hub', tsize=15, lsize=11)
nodes = [(40, 70, 'AM5 PC', ['best card: pictures, paint, 3D', '2nd card: chat, shapes']), (40, 240, 'Gaming laptop', ['pictures, paint', 'home at night only']),
         (40, 410, 'Thin laptop', ['vision model, Blender', 'heat-capped']), (790, 70, 'STORAGE PC  (Cortex)', ['cluster share N:', 'Unity builds + tests, backups']),
         (790, 240, 'Shop + ARM laptops', ['Blender CPU builds', 'small night jobs']), (790, 410, 'Robot Brain board', ['utility node'])]
for x, y, t, l in nodes:
    k = 'store' if 'Cortex' in t else 'node'
    d.box(x, y, 280, 92, t, l + ['Neuron app :8195'], k)
for x, y, t, l in nodes:
    if x < 400: d.arrow(x + 280, y + 46, 400, 315, '', '#3d7bd9')
    else: d.arrow(x, y + 46, 700, 315, '', '#3d7bd9')
d.label(375, 200, 'heartbeat every few s')
d.box(330, 540, 200, 80, 'Phones', ['phone app, paired once', 'encrypted door :8193'], 'phone')
d.box(565, 540, 200, 80, 'Wall panel', ['view-only status panel', 'home Wi-Fi only'], 'phone')
d.box(800, 540, 260, 80, 'Off-site laptop', ['Brainstem controller', 'over Tailscale only'], 'phone')
d.box(40, 545, 250, 70, 'Online AI (optional)', ['Free tier keys · Hybrid paid plans'], 'ext', dash=True)
d.arrow(430, 540, 500, 400, '', '#b04fc7'); d.arrow(665, 540, 600, 400, '', '#b04fc7'); d.arrow(810, 540, 690, 400, '', '#b04fc7', dash=True)
d.arrow(290, 560, 410, 400, '', '#8a8f9c', dash=True); d.label(165, 535, 'only when the tier allows')
d.text(550, 648, 'Solid lines: home network. Dashed: Tailscale or internet. Nothing is opened to the open internet.', 11, '#555', italic=True)
d.save('cluster-map')

# 2 ---------------------------------------------------------------- inside the hub
d = D(1100, 700, 'Inside the hub: one Python process, many numbered parts')
d.box(30, 60, 250, 70, 'panel.py (the loader)', ['runs every Panel\\parts\\*.py in name order', 'in ONE shared namespace'], 'dark', lsize=10)
layers = [('00-05  core + extension points', 'config, logging, JSON files, ext_route / ext_runner_tool ...'),
          ('10-25  hardware, services, pictures, asset queue', 'GPU/CPU readers, ComfyUI, llama.cpp, Run-Queue.ps1'),
          ('30-60  chat, models, library, agents, runner', 'routing Local -> Free -> Hybrid, RAG, tools, Claude-Tasks mailbox'),
          ('70-89  Neurons, phone, Studio, cards, Glia, Callosum', 'heartbeat door, signed commands, GPU slots, the board'),
          ('90  web server + pages', 'Handler.gate(): Host/Origin checks, PIN sign-in, /api routes'),
          ('92-94  pipelines, add-ons, plugins, update gate', 'user pipelines, Panel\\plugins\\*, kiosk ops, no-interrupt updates'),
          ('95  remote door, dispatch, main()', 'starts the servers and background loops')]
for i, (t, s) in enumerate(layers):
    d.box(30, 150 + i * 72, 520, 62, t, [s], 'hub', tsize=12, lsize=10)
d.arrow(155, 130, 155, 150)
d.text(290, 670, 'A later part can call, wrap or replace anything an earlier part defined.', 11, '#555', italic=True)
srv = [(620, 60, 'Panel :8190', ['the web page + /api', 'this PC; LAN/Tailscale with PIN']), (870, 60, 'Node door :8191', ['/neuron/beat, /neuron/x/*', 'home network'] ),
       (620, 170, 'Remote door :8192', ['device keys, fixed op list', 'off by default']), (870, 170, 'Phone door :8193', ['ChaCha20-Poly1305', 'paired phones only'])]
for x, y, t, l in srv: d.box(x, y, 220, 85, t, l, 'node')
ext = [(620, 300, 'ComfyUI :8188', ['pictures + 3D on the big card']), (870, 300, 'llama.cpp :8080', ['the local chat AI']),
       (620, 400, 'Run-Queue.ps1', ['asset queue, Queue\\State']), (870, 400, 'Claude-Tasks\\in -> out', ['runner mailbox, one lane per PC']),
       (620, 500, 'Callosum\\chats\\*.json', ['who holds which PC / card']), (870, 500, 'Kiwix :8194 · MCP', ['offline books, tools for AIs'])]
for x, y, t, l in ext: d.box(x, y, 220, 75, t, l, 'ext')
d.arrow(550, 330, 620, 110, '', '#3d7bd9'); d.arrow(550, 400, 620, 340, '', '#8a8f9c'); d.arrow(550, 470, 620, 430, '', '#8a8f9c')
d.box(620, 600, 470, 70, 'Files on disk are the database', ['panel-config.json, site.json, nodes.json, phone.json ... (private, never shipped)'], 'red', lsize=10)
d.save('hub-architecture')

# 3 ---------------------------------------------------------------- heartbeat + signed commands
d = D(1000, 560, 'How a Neuron and the hub talk: the heartbeat')
d.box(60, 60, 260, 70, 'Neuron (helper PC)', ['calls out; nothing listens for the hub'], 'node')
d.box(680, 60, 260, 70, 'Hub: node door :8191', ['answers; never calls the Neuron'], 'hub')
d.el.append('<line x1="190" y1="130" x2="190" y2="530" stroke="#3d7bd9" stroke-dasharray="4 4"/><line x1="810" y1="130" x2="810" y2="530" stroke="#e8a317" stroke-dasharray="4 4"/>')
steps = [(170, 'POST /neuron/beat  {id, name, profile, hw: gpus/temps/watts, actions, results}', 1, True),
         (225, 'reply {cmds: [{cmd, action, args, csig}], update?, handoff_send?}', 2, False),
         (290, 'Neuron checks csig: RSA PKCS#1 v1.5 over SHA-256, its own id, expiry, unseen cmd id', 3, None),
         (350, 'runs the allowed action (PowerShell job, engine call, pack download ...)', 4, None),
         (410, 'next POST /neuron/beat carries {results: [...]} ; big files: POST /neuron/x/put', 5, True),
         (470, 'hub logs results, frees the card claim, updates Status + the board', 6, False)]
for y, t, n, right in steps:
    if right is True: d.arrow(190, y, 810, y, t, '#3d7bd9', lx=500, ly=y - 6)
    elif right is False: d.arrow(810, y, 190, y, t, '#e8a317', lx=500, ly=y - 6)
    else:
        x = 200 if n in (3, 4) else 600
        d.box(200, y - 22, 560, 36, t, [], 'ext', tsize=11)
    d.badge(170 if right is not False else 830, y - 4, n)
d.text(500, 548, 'Works through NAT and Tailscale with no open ports on the helper PCs. The private key never leaves the hub.', 11, '#555', italic=True)
d.save('heartbeat')

# 4 ---------------------------------------------------------------- runner mailbox
d = D(1000, 420, 'The runner: a mailbox on disk for AI chats and scripts')
d.box(30, 70, 200, 80, 'A Claude chat / script', ['writes a .json request'], 'phone')
d.box(290, 70, 200, 80, 'Claude-Tasks\\in\\', ['{"tool": "node_run", ...}', 'size must hold still'], 'ext')
d.box(550, 70, 200, 80, 'in\\running\\', ['os.replace = atomic', 'never runs twice'], 'hub')
d.box(790, 70, 180, 80, 'out\\<same name>', ['the answer'], 'store')
d.arrow(230, 110, 290, 110); d.arrow(490, 110, 550, 110); d.arrow(750, 110, 790, 110)
d.path('M 880 150 C 880 230, 130 230, 130 155', '#2e9e6a', True, 'the chat reads the answer', 500, 222)
for i, t in enumerate(['lane: hub', 'lane: AM5-PC', 'lane: STORAGE-PC', 'lane: GAMING-LAPTOP', 'free lane (quick reads)']):
    d.box(60 + i * 182, 270, 168, 50, t, [], 'node' if i < 4 else 'store', tsize=11)
d.text(500, 350, 'One lane per PC: jobs for the same PC wait their turn, different PCs run side by side.', 11, '#555', italic=True)
d.text(500, 372, 'A job cut off by a restart goes to in\\failed\\ with a note, and is never re-run blindly.', 11, '#555', italic=True)
d.arrow(650, 150, 650, 268, '', '#e8a317', dash=True)
d.save('runner')

# 5 ---------------------------------------------------------------- asset pipeline
d = D(1100, 330, 'The asset queue: one sentence in, a game-ready model out')
st = [('Plan', 'sentence -> asset list'), ('Picture', 'Qwen-Image / Lightning'), ('Cut-out', 'background removed'), ('Check', 'vision model vs concept'),
      ('Views', 'back + side pictures'), ('3D shape', 'Hunyuan / TRELLIS / TripoSG'), ('Blender', 'clean, mesh, voxels, rig'), ('Paint', '6-view texture'), ('Assets\\', 'synced to storage')]
for i, (t, s) in enumerate(st):
    x = 20 + i * 120
    d.box(x, 90, 108, 80, t, [s], 'hub' if i < 8 else 'store', tsize=12, lsize=9)
    if i: d.arrow(x - 12, 130, x, 130)
d.path('M 386 175 C 386 240, 92 240, 92 175', '#d33', True, 'fail: redraw up to 3x', 240, 238)
d.text(550, 290, 'Each step takes any free card on any PC (GPU slots + per-card claims), so pictures, shapes and paint run in parallel.', 11, '#555', italic=True)
d.save('asset-pipeline')

# 6 ---------------------------------------------------------------- tiers
d = D(1000, 330, 'Which AI answers: tiers and "Local first"')
d.box(40, 80, 260, 120, 'LOCAL', ['the hub chat AI + Neuron models', 'nothing leaves the house', 'works offline'], 'store', tsize=16, lsize=11)
d.box(370, 80, 260, 120, 'FREE', ['free online keys (your own)', 'web search', 'nothing billed'], 'node', tsize=16, lsize=11)
d.box(700, 80, 260, 120, 'HYBRID', ['paid plans: Claude, Gemini Pro', 'only when cheaper tiers fail', 'only if the switch allows'], 'phone', tsize=16, lsize=11)
d.arrow(300, 140, 370, 140, 'check failed', '#55595f', ly=128); d.arrow(630, 140, 700, 140, 'check failed', '#55595f', ly=128)
d.text(500, 245, 'Every answer is checked (empty, refused, or a second model rejects it) before the next tier is tried.', 11, '#555', italic=True)
d.text(500, 268, '"Local only" blocks every online call, download and outside connector.', 11, '#555', italic=True)
d.save('tiers')

# 7 ---------------------------------------------------------------- callosum
d = D(1000, 400, 'The Callosum board: who holds which PC or card')
for i, (c, h) in enumerate([('kc-build (a chat)', 'storage:unity until 15:45'), ('asset queue', 'hub:p40 until 14:10'), ('video check', 'am5:5060 until 14:30')]):
    d.box(40, 70 + i * 90, 260, 70, c, ['holds ' + h], 'phone')
    d.arrow(300, 105 + i * 90, 400, 200)
d.box(400, 150, 240, 100, 'Callosum\\chats\\', ['one JSON file per chat or job', 'no two writers share a file', 'stale = end time + 15 min'], 'hub')
d.box(720, 70, 250, 90, 'card_hold() wrapper', ['a job asks for a card;', 'a live hold = wait its turn'], 'code')
d.box(720, 210, 250, 90, 'update gate', ['waits only for holds on', 'the hub\'s own parts'], 'code')
d.arrow(640, 180, 720, 115); d.arrow(640, 220, 720, 255)
d.text(500, 375, 'python Tools\\callosum.py claim my-chat am5:5060 --doing "walk test" --mins 25', 12, '#2b2d31')
d.save('callosum')

# 8 ---------------------------------------------------------------- update gate
d = D(1000, 360, 'Updates that never interrupt work: the update gate')
st = [('New code', 'merge, copy or release'), ('Compile + smoke', 'a broken update never goes in'), ('Wait at the gate', 'hub mid-job? holds? your hold?'),
      ('New copy starts', 'old copy keeps serving'), ('Hand-over', 'under a second; node jobs carried over')]
for i, (t, s) in enumerate(st):
    x = 25 + i * 195
    d.box(x, 90, 175, 90, t, [s], 'hub' if i != 1 else 'red', tsize=13, lsize=10)
    if i: d.arrow(x - 20, 135, x, 135)
d.box(220, 230, 560, 70, 'The strip at the top of the panel', ['shows what it waits for · Restart now · Cancel · Hold 2 h'], 'ext')
d.save('update-gate')

# 9 ---------------------------------------------------------------- simple house picture (for everyone)
d = D(1000, 520, 'Local-Brain in one picture')
d.box(370, 170, 260, 150, 'The brain PC', ['runs the control panel', 'and the big AI programs', 'hands out the work'], 'hub', tsize=18, lsize=12)
for i, t in enumerate(['Helper PC', 'Helper laptop', 'Storage PC']):
    d.box(60, 60 + i * 140, 220, 100, t, ['does the jobs it is', 'good at, reports in'], 'store' if 'Storage' in t else 'node', tsize=15, lsize=11)
    d.arrow(280, 110 + i * 140, 370, 245)
for i, t in enumerate(['Your phone', 'Wall screen', 'Your browser']):
    d.box(720, 60 + i * 140, 220, 100, t, ['look, ask, approve'] if i != 1 else ['shows everything', 'look only'], 'phone', tsize=15, lsize=11)
    d.arrow(720, 110 + i * 140, 630, 245)
d.text(500, 490, 'Everything stays in your house unless you switch on the online helpers.', 13, '#555', italic=True)
d.save('simple-house')

# 10 --------------------------------------------------------------- staged map
d = D(1100, 640, 'Staged on December 8 (built and tested on branches, not live yet)')
groups = [('Cluster scheduling', ['k8s-round1 / round2: auto-restart, any PC that fits', 'per-part-holds: book parts of a PC', 'no-1660 + vision-to-thin: retire a card', 'gate-ignore-adobe, update menu']),
          ('Work that is not AI (Glia)', ['render farm, transcode, Unity CI', 'drive health, backup verify', 'code checks, game servers', 'non-ai-workloads = all of them']),
          ('AI staff + planning', ['staff, staff-2, staff-process: hire AI staff', 'dendrites: plans branch to best seats', 'triage-and-taste: nightly self-check', 'ai-router: which AI has room']),
          ('Screens + wall panel', ['screens: remote desktop for every PC', 'needs-you: alerts when you must click', 'kiosk-layout-2744, kiosk-remote, drives-by-pc', 'video-eye: local video checking']),
          ('Gemini + 3D', ['gemini-bridge: review desk + Blender bridge', 'gemini-api: Gemini API as a brain', 'blender-paint, props-and-oom', 'eyes-qwen3vl, schedule-crop']),
          ('Add-ons (plugins)', ['plugin-inbox, lore-room', 'foliage-recolor, voxel-twin', 'unity-test-loop', ''])]
for i, (t, l) in enumerate(groups):
    x = 30 + (i % 3) * 355; y = 70 + (i // 3) * 280
    d.box(x, y, 330, 250, t, [], 'staged', tsize=15)
    for j, ln in enumerate(l): d.text(x + 165, y + 70 + j * 40, ln, 11.5, '#5a3a00')
d.save('staged-map')

def png_all():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print('no playwright: SVG only'); return
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(device_scale_factor=2)
        for n in DONE:
            svg = open(os.path.join(OUT, n + '.svg'), encoding='utf-8').read()
            import re
            w, h = map(int, re.search(r'viewBox="0 0 (\d+) (\d+)"', svg).groups())
            pg.set_viewport_size({'width': w, 'height': h}); pg.set_content('<html><body style="margin:0">' + svg + '</body></html>')
            pg.screenshot(path=os.path.join(OUT, n + '.png'), clip={'x': 0, 'y': 0, 'width': w, 'height': h})
        b.close()
png_all()
print('diagrams:', ', '.join(DONE))

# localbrain_mcp.py - Local-Brain's own MCP server: gives the local chat AI (or any MCP client) a few safe buttons
# that run the pipeline's existing tools. Nothing here clicks around the screen; every action goes through
# Local-Brain's task runner (Claude-Tasks\in -> out), which only runs the approved Blender scripts and Unity steps.
#
#   python localbrain_mcp.py            (started by llama.cpp from C:\LocalAI\mcp.json - you don't run it by hand)
#
# Tools: queue_status, list_assets, rig_model, render_previews, test_room, look_at_picture, test_and_check
# v1.1: cluster_status, node_detail, queue_detail, services_status, storage_status, recent_log, usage_today (read-only, from Local-Brain)
# v1.3 (Nov 27): pc_status (read-only, every client).
# v1.2 (Nov 26, Glia Phase 1): glia_status, glia_recipes, callosum_board (read-only) for every client; glia_submit, glia_cancel,
#   glia_retry only when started for Claude Code (LB_MCP_CLIENT=claude, set by Tools\Setup-Claude-MCP.bat), so the local chat AI
#   (llama.cpp, C:\LocalAI\mcp.json) can look but not queue work on the cluster.
# v1.4 (Dec 4): voxel plans - voxel_plan_context, voxel_check_plan (every client); voxel_build_plan (LB_MCP_CLIENT=claude only).
#   Antigravity writes a plan for the voxel parts-and-plans kit itself; Local-Brain's runner tool "voxplan" checks and builds it.
# v1.5 (Dec 8): watch_video, video_eye_status (every client) - the local video eye (Tools\video_eye.py) watches a video on this
#   PC's best free card and answers. Nothing leaves the PC. It books the card on the Callosum board while it runs.
# No extra packages needed: plain Python 3, MCP over stdin/stdout (one JSON message per line).
import json, os, sys, time, glob, urllib.request, urllib.parse

ROOT = os.environ.get('LOCALAI_ROOT', r'C:\LocalAI')
TASK_IN, TASK_OUT = os.path.join(ROOT, 'Claude-Tasks', 'in'), os.path.join(ROOT, 'Claude-Tasks', 'out')
QUEUE, ASSETS = os.path.join(ROOT, 'Queue'), os.path.join(ROOT, 'Assets')
WORK = os.path.join(ROOT, 'Workspace')
CALL_LOG = os.path.join(ROOT, 'Logs', 'tool-calls.jsonl')     # every tool call, shown on Local-Brain's AI tools page


def log_call(tool, args, ok, text, secs):
    try:
        rec = {'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'server': 'local-brain', 'tool': tool, 'args': json.dumps(args)[:300],
               'ok': ok, 'result': (text or '')[:300], 'secs': round(secs, 1)}
        with open(CALL_LOG, 'a', encoding='utf-8') as f: f.write(json.dumps(rec) + '\n')
    except Exception: pass        # the one folder the chat AI may write files in
PANEL = os.environ.get('LB_PANEL', 'http://127.0.0.1:8190')      # v1.2: a test hub on another port
VERSION = '1.5'


def inside(path):
    try: return os.path.commonpath([os.path.abspath(path).lower(), os.path.abspath(ROOT).lower()]) == os.path.abspath(ROOT).lower()
    except ValueError: return False


def find_file(p, exts, pref=('_rigged', '_textured', '_game', ''), skip=()):
    """accepts a full path, or an asset name like 'sticky_icky' (looked up under Assets)"""
    p = (p or '').strip().strip('"')
    if p and os.path.isfile(p):
        if not inside(p): raise ValueError('Only files inside %s can be used.' % ROOT)
        return os.path.abspath(p)
    name = os.path.splitext(os.path.basename(p))[0].lower()
    hits = []
    for e in exts:
        hits += glob.glob(os.path.join(ASSETS, '*', name, '*' + e))
    hits = sorted(set(h for h in hits if not any(s in os.path.basename(h).lower() for s in skip)))
    if not hits: raise ValueError('Could not find a %s file for "%s" under %s.' % ('/'.join(exts), p, ASSETS))
    hits.sort(key=lambda h: next(i for i, s in enumerate(pref) if s in os.path.basename(h).lower()))
    return hits[0]


def runner(req, minutes):
    """drops a request for Local-Brain's task runner and waits for its answer"""
    tag = 'mcp-%s-%d' % (req.get('tool', 'x'), int(time.time() * 1000) % 100000000)
    os.makedirs(TASK_IN, exist_ok=True)
    tmp = os.path.join(TASK_IN, tag + '.tmp')
    with open(tmp, 'w', encoding='utf-8') as f: json.dump(req, f)
    os.replace(tmp, os.path.join(TASK_IN, tag + '.json'))
    out = os.path.join(TASK_OUT, tag + '.json'); t0 = time.time()
    while time.time() - t0 < minutes * 60:
        if os.path.isfile(out):
            time.sleep(0.5)
            with open(out, encoding='utf-8') as f: res = json.load(f)
            res['_tag'] = tag
            return res
        time.sleep(2)
    raise RuntimeError('Local-Brain did not answer within %d minutes. Is it running, with the task runner on (Services page)?' % minutes)


def panel(path, body=None, timeout=330):
    req = urllib.request.Request(PANEL + path, data=None if body is None else json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r: return json.loads(r.read().decode('utf-8', 'replace') or 'null')
    except urllib.error.HTTPError as e:
        try: msg = json.loads(e.read().decode('utf-8', 'replace')).get('error')
        except Exception: msg = None
        raise RuntimeError(msg or 'Local-Brain refused: HTTP %d' % e.code)
    except OSError: raise RuntimeError('Local-Brain is not running (start it with the Local-Brain shortcut).')


def shots_for(tag):
    return sorted(glob.glob(os.path.join(TASK_OUT, tag + '-unity-*.png')))


def in_work(rel):
    """a path inside the Workspace folder only (no .., no other drives, no links out)"""
    os.makedirs(WORK, exist_ok=True)
    full = os.path.realpath(os.path.join(WORK, (rel or '').strip().strip('"').lstrip('\\/')))
    base = os.path.realpath(WORK)
    if os.path.commonpath([full.lower(), base.lower()]) != base.lower(): raise ValueError('Only files inside %s can be used.' % WORK)
    return full


# ----------------------------------------------------------------------------- the tools
def t_queue_status(a):
    log = os.path.join(QUEUE, 'Queue-Log.txt')
    try:
        with open(log, encoding='utf-8', errors='replace') as f: lines = f.read().splitlines()
    except OSError: lines = []
    lines = [l for l in lines if l[:2].isdigit()][-int(a.get('lines') or 20):]
    paused = False
    try:
        with open(os.path.join(QUEUE, 'PAUSED'), encoding='utf-8', errors='replace') as f: paused = not f.read(20).strip().lower().startswith('off')
    except OSError: pass
    return ('Queue is PAUSED.\n' if paused else '') + '\n'.join(lines)


def t_list_assets(a):
    want = (a.get('set') or '').lower(); out = []
    for s in sorted(os.listdir(ASSETS)) if os.path.isdir(ASSETS) else []:
        if want and s.lower() != want: continue
        d = os.path.join(ASSETS, s)
        if not os.path.isdir(d): continue
        names = sorted(n for n in os.listdir(d) if os.path.isdir(os.path.join(d, n)))
        out.append('%s: %s' % (s, ', '.join(names) or '(empty)'))
    return '\n'.join(out) or 'No assets found.'


def t_rig_model(a):
    src = find_file(a.get('model'), ['_textured.glb', '_game.glb', '.glb'], ('_textured', '_game', ''), ('_rigged', '_voxels'))
    kind = (a.get('kind') or 'creature').lower()
    base = os.path.join(os.path.dirname(src), os.path.basename(src).split('_textured')[0].split('_game')[0].replace('.glb', '') + '_rigged')
    if kind.startswith('human') or kind == 'character':
        script, args = 'h3d_rig.py', [src, base]
    else:
        script, args = 'h3d_rig_creature.py', [src, base] + ([str(float(a['height_m']))] if a.get('height_m') else [])
    r = runner({'tool': 'blender', 'script': script, 'args': args}, 20)
    if not r.get('ok'): raise RuntimeError('Rigging failed: %s' % (r.get('error') or '\n'.join(r.get('lines') or [])[-800:]))
    return 'Rigged with %s.\n%s\nFiles: %s.glb and %s.fbx' % (script, '\n'.join(l for l in (r.get('lines') or []) if l.startswith('h3d_'))[-600:], base, base)


def t_render_previews(a):
    src = find_file(a.get('model'), ['_textured.glb', '_rigged.glb', '_game.glb', '.glb'], ('_textured', '_rigged', '_game', ''), ('_voxels',))
    prefix = os.path.join(TASK_OUT, 'mcp-preview-%s-%d' % (os.path.splitext(os.path.basename(src))[0], int(time.time()) % 100000))
    r = runner({'tool': 'blender', 'script': 'h3d_render.py', 'args': [src, prefix, '-90,0,90,180']}, 15)
    if not r.get('ok'): raise RuntimeError('Render failed: %s' % (r.get('error') or r.get('output_tail', '')[-600:]))
    pics = sorted(glob.glob(prefix + '_*.png'))
    return 'Preview pictures (front -90, side 0, back 90, other side 180):\n' + '\n'.join(pics)


def t_test_room(a):
    fbx = find_file(a.get('model'), ['_rigged.fbx', '_organic_rigged.fbx', '.fbx'])
    r = runner({'tool': 'unity_testscene', 'fbx': fbx}, 15)
    if not r.get('ok'): raise RuntimeError('Unity test room failed: %s' % (r.get('error') or ''))
    keep = {k: r.get(k) for k in ('character', 'creature', 'avatar_humanoid', 'idle_clip', 'height_m', 'room', 'notes')}
    shots = shots_for(r['_tag'])
    return 'Test room built in Unity.\n%s\nScreenshots:\n%s' % (json.dumps(keep, indent=1), '\n'.join(shots) or '(none)')


LOOK_DEFAULT = ('You are checking a game asset. Describe in 3-5 short sentences what you see, then list any clear problems: '
                'missing or broken parts, wrong colours, grey/untextured areas, holes, faces or eyes on the wrong side, '
                'wrong size next to the room, floating or sunk into the floor. End with VERDICT: OK or VERDICT: PROBLEM.')


def t_look_at_picture(a):
    p = (a.get('path') or '').strip().strip('"')
    if not os.path.isfile(p) or not inside(p): raise ValueError('Picture not found inside %s: %s' % (ROOT, p))
    r = panel('/api/vision', {'action': 'ask', 'path': p, 'question': a.get('question') or LOOK_DEFAULT, 'max_tokens': 500})
    return '%s\n(vision checker on the GTX 1660, %s s)' % (r.get('answer', ''), r.get('seconds'))


def _eye():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import video_eye
    return video_eye


def t_watch_video(a):
    eye = _eye()
    p = (a.get('path') or '').strip().strip('"')
    if not os.path.isfile(p) or not inside(p): raise ValueError('Video not found inside %s: %s' % (ROOT, p))
    try:
        r = eye.ask(p, a.get('question') or 'What happens in this video? List anything that looks wrong or broken, with the second it happens.',
                    float(a.get('start') or 0), float(a['length']) if a.get('length') else None, float(a.get('fps') or 1),
                    model_id=a.get('model') or None, keep=bool(a.get('keep')))
    except eye.EyeError as e:
        raise RuntimeError(str(e))
    return '%s\n(local video eye: %s on the %s, %d pictures at %s a second, %s s)' % (r['answer'], r['model'], r['card'], r['frames'], r['fps'], r['seconds'])


def t_video_eye_status(a):
    return _eye().status_text()


def t_test_and_check(a):
    fbx = find_file(a.get('model'), ['_rigged.fbx', '_organic_rigged.fbx', '.fbx'])
    r = runner({'tool': 'unity_testscene', 'fbx': fbx}, 15)
    if not r.get('ok'): raise RuntimeError('Unity test room failed: %s' % (r.get('error') or ''))
    shots = shots_for(r['_tag'])
    pick = [s for s in shots if s.endswith('-character.png')] or [s for s in shots if s.endswith('-door.png')] or shots[:1]
    lines = ['Test room built: height %s m, %s, idle clip %s.' % (r.get('height_m'), 'creature rig' if r.get('creature') else
             ('Humanoid' if r.get('avatar_humanoid') else 'rig'), 'yes' if r.get('idle_clip') else 'no')]
    for n in r.get('notes') or []: lines.append('Unity note: %s' % n)
    for s in pick[:2]:
        try:
            v = panel('/api/vision', {'action': 'ask', 'path': s, 'question': LOOK_DEFAULT, 'max_tokens': 500})
            lines.append('Looked at %s:\n%s' % (os.path.basename(s), v.get('answer', '')))
        except Exception as e:
            lines.append('Could not look at %s: %s' % (os.path.basename(s), e))
    lines.append('All screenshots:\n' + '\n'.join(shots))
    return '\n'.join(lines)


def t_ws_list(a):
    d = in_work(a.get('folder') or '')
    if not os.path.isdir(d): return 'No such folder in the Workspace.'
    rows = []
    for n in sorted(os.listdir(d)):
        f = os.path.join(d, n)
        rows.append(('[folder] ' + n) if os.path.isdir(f) else '%s  (%d KB)' % (n, os.path.getsize(f) // 1024))
    return 'Workspace\\%s:\n%s' % (os.path.relpath(d, WORK).replace('.', '', 1) if d != os.path.realpath(WORK) else '', '\n'.join(rows) or '(empty)')


def t_ws_read(a):
    f = in_work(a.get('file'))
    if not os.path.isfile(f): raise ValueError('No such file in the Workspace.')
    if os.path.getsize(f) > 200000: raise ValueError('File is too big to read here (over 200 KB).')
    with open(f, encoding='utf-8', errors='replace') as h: return h.read()


def t_ws_write(a):
    f = in_work(a.get('file'))
    if os.path.splitext(f)[1].lower() in ('.exe', '.bat', '.cmd', '.ps1', '.vbs', '.js', '.msi', '.dll', '.reg', '.lnk', '.scr'):
        raise ValueError('Program and script files cannot be written.')
    os.makedirs(os.path.dirname(f), exist_ok=True)
    with open(f, 'a' if a.get('append') else 'w', encoding='utf-8') as h: h.write(str(a.get('text') or ''))
    return 'Saved %s (%d characters).' % (os.path.relpath(f, WORK), len(str(a.get('text') or '')))


def t_ws_copy_in(a):
    src = (a.get('source') or '').strip().strip('"')
    if not os.path.isfile(src) or not inside(src): raise ValueError('Source must be an existing file inside %s.' % ROOT)
    dst = in_work(a.get('to') or os.path.basename(src))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    import shutil; shutil.copyfile(src, dst)
    return 'Copied to Workspace\\%s' % os.path.relpath(dst, WORK)


def cluster_tool(name):
    """v34: the read-only cluster tools live in Local-Brain itself (panel.py CHAT_TOOLS); this asks it over its local web port"""
    def f(a):
        q = urllib.parse.urlencode(dict({k: str(v) for k, v in (a or {}).items() if k != 'tool'}, tool=name))
        return panel('/api/chat_tool?' + q, timeout=30).get('text', '')
    return f


S = lambda **props: {'type': 'object', 'properties': props, 'required': [k for k, v in props.items() if v.pop('_req', False)]}
TOOLS = [
    ('queue_status', 'Shows the last lines of the asset queue log (what is being built, what finished or failed).',
     S(lines={'type': 'integer', 'description': 'how many lines, default 20'}), t_queue_status),
    ('list_assets', 'Lists finished assets by set (folders under C:\\LocalAI\\Assets).',
     S(set={'type': 'string', 'description': 'optional set name, e.g. BattleBuddies'}), t_list_assets),
    ('rig_model', 'Adds a skeleton and skin weights to a finished model. kind=creature (simple 4-bone rig with an idle bounce) or humanoid (21-bone Unity Humanoid). Writes <name>_rigged.glb/.fbx next to it.',
     S(model={'type': 'string', 'description': 'asset name (e.g. sticky_icky) or full path to a .glb', '_req': True},
       kind={'type': 'string', 'enum': ['creature', 'humanoid'], 'description': 'default creature'},
       height_m={'type': 'number', 'description': 'optional real height in metres (creatures)'}), t_rig_model),
    ('render_previews', 'Renders a model from front, both sides and back as pictures (about a minute, CPU). Returns the picture paths.',
     S(model={'type': 'string', 'description': 'asset name or full path to a .glb', '_req': True}), t_render_previews),
    ('test_room', 'Puts a rigged model (.fbx) into the Unity test room (a small store with props) and takes screenshots. About 30-60 s.',
     S(model={'type': 'string', 'description': 'asset name or full path to a rigged .fbx', '_req': True}), t_test_room),
    ('look_at_picture', 'Has the vision checker (small vision model on the GTX 1660) look at a picture and answer a question about it. Use it to judge renders and test-room screenshots.',
     S(path={'type': 'string', 'description': 'full path of a .png/.jpg inside C:\\LocalAI', '_req': True},
       question={'type': 'string', 'description': 'optional; default asks for problems and a VERDICT'}), t_look_at_picture),
    ('watch_video', 'Local video eye: a video-capable AI on this PC (Qwen3.8 27B on the best free card) watches a video, or part of it, and answers '
     'a question about it. Nothing leaves the PC. Times in the answer count from "start". About 1 minute to load, then about 1 minute per 30 s of video '
     'at 1 picture a second. Long videos are thinned to at most 60 pictures: ask about a part (start/length) for detail.',
     S(path={'type': 'string', 'description': 'full path of a video (.mp4/.mkv/.webm...) inside C:\\LocalAI', '_req': True},
       question={'type': 'string', 'description': 'what to look for; default: what happens and anything that looks broken, with seconds'},
       start={'type': 'number', 'description': 'seconds into the video to start (default 0)'},
       length={'type': 'number', 'description': 'seconds to watch (default: to the end)'},
       fps={'type': 'number', 'description': 'pictures a second to look at (default 1; 2-4 for quick things in a short part)'},
       keep={'type': 'boolean', 'description': 'keep the model loaded for more questions (it unloads itself after 20 idle minutes)'}), t_watch_video),
    ('video_eye_status', 'Local video eye: which video models are downloaded, which card it would use and how much memory is free, is it loaded.',
     S(), t_video_eye_status),
    ('test_and_check', 'All in one: puts a rigged model in the Unity test room, then has the vision checker judge the screenshots. Returns Unity facts, the verdict and the screenshot paths.',
     S(model={'type': 'string', 'description': 'asset name or full path to a rigged .fbx', '_req': True}), t_test_and_check),
    ('workspace_list', 'Lists files in C:\\LocalAI\\Workspace (the only folder you may write in).',
     S(folder={'type': 'string', 'description': 'optional sub-folder'}), t_ws_list),
    ('workspace_read', 'Reads a text file from the Workspace.',
     S(file={'type': 'string', 'description': 'path inside the Workspace, e.g. notes/plan.txt', '_req': True}), t_ws_read),
    ('workspace_write', 'Writes (or appends to) a text file in the Workspace. Program/script files are not allowed.',
     S(file={'type': 'string', '_req': True}, text={'type': 'string', '_req': True}, append={'type': 'boolean'}), t_ws_write),
    ('workspace_copy_in', 'Copies a file from anywhere in C:\\LocalAI (an asset, a picture) into the Workspace so you can work on the copy.',
     S(source={'type': 'string', 'description': 'full path inside C:\\LocalAI', '_req': True}, to={'type': 'string', 'description': 'optional name in the Workspace'}), t_ws_copy_in),
]
TOOLS += [            # v34: read-only cluster tools (answered by Local-Brain; nothing is changed)
    ('cluster_status', 'Every PC in the cluster right now: the hub\'s cards, each Neuron PC (online, busy, cards, temperatures), the asset queue.', S(), cluster_tool('cluster_status')),
    ('node_detail', 'Full detail on one Neuron PC by name: cards, memory, disks, models it has, speed, problems.',
     S(name={'type': 'string', 'description': 'the PC\'s name, e.g. "MSI GE76", "5060", "Surface", "Z440"', '_req': True}), cluster_tool('node_detail')),
    ('queue_detail', 'The asset queue in detail: paused or not, the job and step being worked on, jobs waiting, failed jobs, the last finished ones.',
     S(limit={'type': 'integer', 'description': 'how many waiting jobs to list (default 10)'}), cluster_tool('queue_status')),
    ('services_status', 'Which programs on the hub are running: ComfyUI, the chat AI, the queue, the vision checker and the rest.', S(), cluster_tool('services_status')),
    ('storage_status', 'Drives and volumes on the Z440 storage server (from Cortex): space used, drive health warnings.', S(), cluster_tool('storage_status')),
    ('recent_log', 'The last lines of a log: panel (Local-Brain), queue (asset queue), or runner (build tools).',
     S(which={'type': 'string', 'enum': ['panel', 'queue', 'runner'], '_req': True}, lines={'type': 'integer', 'description': 'at most 40'}), cluster_tool('recent_log')),
    ('usage_today', 'Today\'s numbers: tokens written, pictures made, electricity cost and money saved by working at home.', S(), cluster_tool('usage_today')),
]


# ----------------------------------------------------------------------------- v1.2: Glia jobs (non-AI work on the cluster) + the Callosum board
CLAUDE = os.environ.get('LB_MCP_CLIENT', '').lower() == 'claude'


def _glia(body):
    """changes go through Local-Brain's task runner (Claude-Tasks, like rig_model): no workspace PIN needed, and Glia tasks
    never wait behind a long runner job (Nov 27: a direct POST was refused once the owner's PIN was set)"""
    r = runner(dict(body, tool='glia', by='claude' if CLAUDE else 'mcp'), 2)
    if not r.get('ok'): raise RuntimeError(r.get('error') or 'Local-Brain refused')
    return r


def t_glia_status(a):
    s = panel('/api/x/glia?short=1', timeout=30)
    lines = ['Glia jobs: %s. Today: %s parts, %.3f kWh, $%.4f.' % ('handing out' if s.get('on') else 'OFF', (s.get('today') or {}).get('parts', 0),
             ((s.get('today') or {}).get('wh', 0) or 0) / 1000.0, (s.get('today') or {}).get('usd', 0) or 0)]
    if s.get('error'): lines.append('Problem: ' + s['error'])
    for j in (s.get('jobs') or [])[:int(a.get('limit') or 15)]:
        c = j.get('counts') or {}
        lines.append('- %s  %s [%s] %s  parts %s/%s done%s  %s%%  %.1f Wh $%.4f%s' % (
            j['id'], j['title'], j['kind'], j['status'], c.get('done', 0), j.get('n'), (', %s failed' % c['failed']) if c.get('failed') else '',
            j.get('pct') if j.get('pct') is not None else '--', j.get('wh') or 0, j.get('usd') or 0, ('  out: ' + j['out']) if j.get('out') else ''))
        for p in j.get('parts') or []:
            lines.append('    %s %s on %s %s%% %s %s' % (p['name'], p['state'], p.get('pc') or '-', p.get('pct') if p.get('pct') is not None else '--',
                                                    p.get('step') or '', ('(' + p['note'] + ')') if p.get('note') else ''))
    lines.append('PCs:')
    for p in s.get('pcs') or []:
        lines.append('- %s: %s; tools %s; %s' % (p['name'], 'running %d part(s)' % len(p['running']) if p.get('running') else (p.get('why') or 'free'),
                                                 ', '.join(p.get('tools') or []) or 'none', ('%s W / %s A' % (p['w'], p['a'])) if p.get('w') is not None else 'offline'))
    return '\n'.join(lines)


def t_glia_recipes(a):
    r = panel('/api/x/glia?short=1', timeout=30)
    out = []
    for x in r.get('recipes') or []:
        ps = ', '.join('%s (%s%s)' % (k, v.get('type'), ', default %s' % v['default'] if 'default' in v else '') for k, v in (x.get('params') or {}).items())
        out.append('- %s: %s. Needs: %s. Heat: %s. Split: %s. Params: %s. %s' % (x['kind'], (x.get('about') or x.get('title') or '').rstrip('.'), ', '.join(x.get('needs') or []) or 'nothing',
                                                                                x.get('heat'), (x.get('split') or {}).get('by'), ps or 'none', x.get('note') or ''))
    return '\n'.join(out) or 'No recipes.'


def t_glia_submit(a):
    b = {'action': 'submit', 'kind': a.get('kind'), 'params': a.get('params') or {}, 'title': a.get('title') or ''}
    if a.get('items'): b['items'] = a['items']
    r = _glia(b)
    return 'Queued job %s (%s, %s parts%s). Check it with glia_status.' % (r.get('job'), r.get('kind'), r.get('parts'), ', Blender %s' % r['blender'] if r.get('blender') else '')


def t_glia_cancel(a):
    r = _glia({'action': 'cancel', 'job': a.get('job'), 'part': a.get('part')})
    return 'Cancelled %s part(s); stopped %s on their PCs.' % (r.get('cancelled'), r.get('stopped_on_pcs'))


def t_glia_retry(a):
    r = _glia({'action': 'retry', 'job': a.get('job'), 'part': a.get('part')})
    return 'Queued %s part(s) again.' % r.get('queued_again')


def t_callosum(a):
    s = panel('/api/x/callosum', timeout=30)
    if s.get('problem'): return 'Callosum board problem: ' + s['problem']
    rows = ['- %s [%s] holds %s until %s: %s%s' % (e['chat'], e['status'], ', '.join(e.get('holds') or []) or 'nothing', e.get('done_by') or '-', e.get('doing') or '',
                                                  ' (Local-Brain job)' if e.get('panel_job') else '') for e in s.get('board') or [] if e.get('status') != 'idle']
    return 'Callosum board (who holds which PC / card; stale = counts as free):\n' + ('\n'.join(rows) or 'Nobody holds anything.')


def t_pc_status(a):
    return panel('/api/x/status?text=1', timeout=30).get('text', '')


TOOLS += [
    ('glia_status', 'Glia jobs (non-AI work spread over the cluster PCs: renders, encodes, compiles, chores): the queue with each part\'s PC and progress, '
     'energy and cost, and each PC\'s lane (free, or why it takes no work: paused, hot, on battery, outside its hours, held on the board).',
     S(limit={'type': 'integer', 'description': 'how many jobs to list, newest first (default 15)'}), t_glia_status),
    ('glia_recipes', 'The Glia job kinds there are (Panel\\glia\\recipes), with their settings, what each needs and how it is split.', S(), t_glia_recipes),
    ('pc_status', 'Which PC is doing what right now: every job on every PC with its model, card, percent (real or estimated), time so far and about how long is left; what each card is used for; who holds the PC on the board.', S(), t_pc_status),
    ('callosum_board', 'The Callosum board: which Claude chat or Local-Brain job holds which PC or card right now, until when. Check it before using a cluster PC.', S(), t_callosum),
]
if CLAUDE:
    TOOLS += [
        ('glia_submit', 'Queues a Glia job on the cluster. kind = a recipe from glia_recipes; params = its settings; items = one part each for recipes split by '
         'items: [{"name": "goat", "inputs": ["C:\\\\LocalAI\\\\...\\\\file.fbx"], "args": ["file.fbx", "out"]}]. Output lands in N:\\Glia\\<job>\\<part>. '
         'Render farm: kind "blender-render", params {"scene": a .blend inside C:\\LocalAI or N:\\Glia\\inputs, or "test"; "start", "end", '
         '"chunk" (frames per part), "device": "cpu" or "gpu", "audio": optional music file}: frames in <job>\\frames, the mp4 in <job>\\video.',
         S(kind={'type': 'string', '_req': True}, params={'type': 'object', 'description': 'recipe settings, e.g. {"seconds": 30, "parts": 2}'},
           items={'type': 'array', 'items': {'type': 'object'}, 'description': 'for split-by-items recipes'},
           title={'type': 'string', 'description': 'optional job name'}), t_glia_submit),
        ('glia_cancel', 'Cancels a Glia job (job = its id) or one part (part = its id); running parts are stopped on their PC.',
         S(job={'type': 'string'}, part={'type': 'string'}), t_glia_cancel),
        ('glia_retry', 'Queues the failed or cancelled parts of a Glia job (or one part) again.', S(job={'type': 'string'}, part={'type': 'string'}), t_glia_retry),
    ]


# ----------------------------------------------------------------------------- v1.4: voxel plans (parts-and-plans kit on the Z440)
def _vp_plan(a):
    p = a.get('plan')
    if isinstance(p, str):
        try: p = json.loads(p)
        except ValueError as e: raise ValueError('plan is not valid JSON: %s' % e)
    if not isinstance(p, dict): raise ValueError('plan must be a JSON object')
    return p


def t_voxel_context(a):
    r = runner({'tool': 'voxplan', 'action': 'context', 'request': str(a.get('request') or ''), 'parts': a.get('parts', True) is not False}, 5)
    if r.get('error'): raise RuntimeError(r['error'])
    return 'RULES:\n%s\n\nREQUEST AND WHAT YOU CAN USE:\n%s' % (r.get('system', ''), r.get('user', ''))


def t_voxel_check(a):
    r = runner({'tool': 'voxplan', 'action': 'check', 'plan': _vp_plan(a)}, 3)
    if r.get('error'): raise RuntimeError(r['error'])
    return 'Plan OK - nothing to fix. Build it with voxel_build_plan.' if r.get('ok') else 'Fix these, then check again:\n' + '\n'.join('- ' + x for x in r.get('problems') or [])


def t_voxel_build(a):
    r = runner({'tool': 'voxplan', 'action': 'build', 'plan': _vp_plan(a), 'writer': 'antigravity'}, 12)
    if r.get('error'): raise RuntimeError(r['error'])
    if r.get('problems'): return 'Not built - fix these first:\n' + '\n'.join('- ' + x for x in r['problems'])
    return 'Built: %s (QA %s)\n%s\nSheet (look at it with look_at_picture): %s\nModel: %s' % (
        r.get('id'), r.get('status'), '\n'.join(r.get('qa') or []), r.get('sheet') or '(none)', r.get('vox'))


TOOLS += [
    ('voxel_plan_context', 'Voxel parts-and-plans kit: everything needed to write a build plan for a request - the rules, catalogue matches (finder), '
     'the builders and the parts with their settings, and example plans. Read this first, then write ONE plan as JSON.',
     S(request={'type': 'string', 'description': 'what to make, e.g. "a black 1930s hearse"', '_req': True},
       parts={'type': 'boolean', 'description': 'offer part plans too (default true)'}), t_voxel_context),
    ('voxel_check_plan', 'Checks a voxel build plan without building it. Answers in plain sentences what to fix (names, ranges, sockets, sizes).',
     S(plan={'type': 'object', 'description': 'the plan JSON', '_req': True}), t_voxel_check),
]
if CLAUDE:
    TOOLS += [
        ('voxel_build_plan', 'Builds a checked voxel plan with the kit on the Z440 (CPU, a few seconds), runs the kit\'s QA and makes a sheet next to a '
         'real voxel person. Returns QA, the sheet picture path and the .vox path. A QA FAIL means change the plan and build again.',
         S(plan={'type': 'object', 'description': 'the plan JSON', '_req': True}), t_voxel_build),
    ]
BY_NAME = {t[0]: t for t in TOOLS}


# ----------------------------------------------------------------------------- tools from add-ons and plugins (Dec 4, Plugin API 2)
# An add-on registers a tool in the panel (api.mcp_tool); it is listed here next to the tools above and called through the panel.
# The panel not running = no add-on tools (the built-in ones above still list). A name the tools above use is left out.
ADDON_NAMES = set()
# built-in tools that need an add-on in the panel: left out of the list when the panel says that add-on is not loaded
NEEDS_ADDON = {'voxel_plan_context': 'voxel-studio', 'voxel_check_plan': 'voxel-studio', 'voxel_build_plan': 'voxel-studio'}
ADDONS_LOADED = [None]                                       # None = not asked yet / panel not running: list everything


def addon_tools():
    try: info = panel('/api/e/mcp_tools', timeout=4) or {}
    except Exception: return []
    got = info.get('tools') or []
    if isinstance(info.get('addons'), list): ADDONS_LOADED[0] = set(info['addons'])
    out = []
    for t in got:
        n = str(t.get('name') or '')
        if not n or n in BY_NAME: continue
        ADDON_NAMES.add(n)
        out.append({'name': n, 'description': str(t.get('description') or n), 'inputSchema': t.get('inputSchema') or {'type': 'object', 'properties': {}}})
    return out


def addon_call_entry(name):
    return (name, '', {}, lambda a: str((panel('/api/e/mcp_call', {'name': name, 'arguments': a}) or {}).get('text', '')))


# ----------------------------------------------------------------------------- MCP over stdio
def send(msg):
    sys.stdout.write(json.dumps(msg) + '\n'); sys.stdout.flush()


def handle(m):
    mid, method = m.get('id'), m.get('method')
    if method == 'initialize':
        ver = (m.get('params') or {}).get('protocolVersion') or '2025-06-18'
        return {'protocolVersion': ver, 'capabilities': {'tools': {'listChanged': False}},
                'serverInfo': {'name': 'local-brain', 'version': VERSION},
                'instructions': 'Tools for the owner\'s local asset pipeline and cluster (Local-Brain on the hub). Prefer test_and_check to judge a rigged model. '
                                'Non-AI work for the cluster PCs goes through the glia_* tools; check callosum_board before using a cluster PC.'}
    if method == 'ping': return {}
    if method == 'tools/list':
        extra = addon_tools(); have = ADDONS_LOADED[0]
        own = [t for t in TOOLS if have is None or NEEDS_ADDON.get(t[0], '') in ('',) or NEEDS_ADDON[t[0]] in have]
        return {'tools': [{'name': n, 'description': d, 'inputSchema': s} for n, d, s, _ in own] + extra}
    if method == 'tools/call':
        p = m.get('params') or {}; t = BY_NAME.get(p.get('name'))
        if not t and p.get('name') not in ADDON_NAMES: addon_tools()            # called before tools/list in this run
        if not t and p.get('name') in ADDON_NAMES: t = addon_call_entry(p.get('name'))
        if not t: return {'content': [{'type': 'text', 'text': 'Unknown tool: %s' % p.get('name')}], 'isError': True}
        t0 = time.time(); args = p.get('arguments') or {}
        try: text = t[3](args)
        except Exception as e:
            log_call(t[0], args, False, 'Error: %s' % e, time.time() - t0)
            return {'content': [{'type': 'text', 'text': 'Error: %s' % e}], 'isError': True}
        log_call(t[0], args, True, text, time.time() - t0)
        return {'content': [{'type': 'text', 'text': text}], 'isError': False}
    if mid is not None: raise LookupError(method)
    return None


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line: continue
        try: m = json.loads(line)
        except ValueError: continue
        if 'id' not in m: continue                          # notifications (initialized, cancelled) need no answer
        try:
            res = handle(m)
            send({'jsonrpc': '2.0', 'id': m['id'], 'result': res})
        except LookupError:
            send({'jsonrpc': '2.0', 'id': m['id'], 'error': {'code': -32601, 'message': 'Method not found: %s' % m.get('method')}})
        except Exception as e:
            send({'jsonrpc': '2.0', 'id': m['id'], 'error': {'code': -32603, 'message': str(e)}})


if __name__ == '__main__':
    main()

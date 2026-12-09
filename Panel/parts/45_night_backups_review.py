# ----------------------------------------------------------------------------- Night shift: a to-do list for Minerva
# Jobs run one after another on Minerva (free, offline) while the PC is otherwise idle, at night, or when
# asked. Each job is a small agent: it plans, works through the parts, keeps a running summary, then checks its work.
# Results are Markdown files in NightShift\Results. Lore notes in NightShift\Notes can be given to any job.
NIGHT_DIR = J(ROOT, 'NightShift'); NIGHT_NOTES, NIGHT_OUT = J(NIGHT_DIR, 'Notes'), J(NIGHT_DIR, 'Results')
NIGHT_FILE = J(NIGHT_DIR, 'jobs.json')
for _d in (NIGHT_NOTES, NIGHT_OUT): os.makedirs(_d, exist_ok=True)
NIGHT = {'busy': '', 'stop': False}
NIGHT_KINDS = {
    'write':      'Write (lore, story, a design doc)',
    'storyboard': 'Storyboard (scenes and shots)',
    'review':     'Review files (code or text) and list the problems',
    'assets':     'Plan assets and put them in the queue',
    'ask':        'One long answer'}
NIGHT_PARTS = {'short': 3, 'medium': 6, 'long': 12}
def night_jobs():
    with LOCK: return load_json(NIGHT_FILE, [])
def night_save(jobs):
    with LOCK: save_json(NIGHT_FILE, jobs)
def night_update(jid, **kw):
    with LOCK:
        jobs = load_json(NIGHT_FILE, [])
        for j in jobs:
            if j['id'] == jid: j.update(kw)
        save_json(NIGHT_FILE, jobs)
def night_log(jid, msg):
    plog('night %s: %s' % (jid, msg))
    with LOCK:
        jobs = load_json(NIGHT_FILE, [])
        for j in jobs:
            if j['id'] == jid: j.setdefault('log', []).append('%s  %s' % (time.strftime('%m-%d %H:%M'), msg)); j['log'] = j['log'][-40:]
        save_json(NIGHT_FILE, jobs)
def night_add(body):
    kind = body.get('kind') if body.get('kind') in NIGHT_KINDS else 'write'
    brief = (body.get('brief') or '').strip(); title = (body.get('title') or '').strip()[:80]
    if not brief: raise RuntimeError('Say what the job should do.')
    files = [f.strip().strip('"') for f in (body.get('files') or '').splitlines() if f.strip()]
    if kind == 'review' and not files: raise RuntimeError('A review needs at least one file (full path, one per line).')
    for f in files:
        if not os.path.isfile(f): raise RuntimeError('File not found: %s' % f)
    jid = time.strftime('%m%d-%H%M%S')
    job = {'id': jid, 'title': title or brief[:60], 'kind': kind, 'brief': brief, 'notes': bool(body.get('notes', True)), 'files': files,
           'length': body.get('length') if body.get('length') in NIGHT_PARTS else 'medium', 'style': body.get('style') or '',
           'status': 'waiting', 'run_now': bool(body.get('run_now')), 'log': [], 'out': '', 'added': time.strftime('%Y-%m-%d %H:%M'),
           'library': body.get('library') if body.get('library') in lib_list() else '',
           'size': 'small' if body.get('size') == 'small' else ''}
    with LOCK:
        jobs = load_json(NIGHT_FILE, []); jobs.append(job); save_json(NIGHT_FILE, jobs)
    return {'message': 'Added to the night shift.' + (' It starts as soon as the chat AI is free.' if job['run_now'] else ''), 'job': job}
def night_when(): return CFG.get('night_when') if CFG.get('night_when') in ('idle', 'night', 'manual') else 'idle'
def night_allowed(job):
    if job.get('run_now'): return True
    w = night_when()
    if w == 'manual': return False
    if w == 'night':
        h = time.localtime().tm_hour
        return h >= int(CFG.get('night_from', 22)) or h < int(CFG.get('night_to', 7))
    return image_work_waiting() == 0            # idle: whenever no pictures or 3D shapes are waiting
def night_notes(limit=16000):
    parts = []
    for fn in sorted(os.listdir(NIGHT_NOTES)):
        if fn.lower().endswith(('.txt', '.md')):
            try:
                with open(J(NIGHT_NOTES, fn), encoding='utf-8', errors='replace') as f: parts.append('## %s\n%s' % (fn, f.read().strip()))
            except OSError: pass
    text = '\n\n'.join(parts)
    return text[:limit] + ('\n[notes cut short here]' if len(text) > limit else '')
def night_read(path, limit=200000):
    with open(path, encoding='utf-8', errors='replace') as f: return f.read(limit)

def night_run(job, lane='local'):
    jid = job['id']; say = lambda m: night_log(jid, m)
    def ask(system, user, max_tokens=1800):
        if NIGHT['stop']: raise RuntimeError('stopped by you')
        msgs = [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]
        if lane.startswith('hosted:'):              # a free online service (Gemini and the like): one step, else this PC
            try:
                pr, c = provider(lane[7:])
                try: return chat_once(msgs, pr, c, timeout=600, max_tokens=max_tokens).strip()
                except RuntimeError as e:
                    if 'instruction' not in str(e).lower() and 'system' not in str(e).lower(): raise
                    # some models (Gemma on Google AI Studio) take no system instruction: fold it into the message
                    return chat_once([{'role': 'user', 'content': system + '\n\n' + user}], pr, c, timeout=600, max_tokens=max_tokens).strip()
            except RuntimeError as e:
                NIGHT.setdefault('bad', {})[lane] = time.time()          # no new jobs for this service for an hour
                say('%s could not answer (%s) - this step goes to this PC' % (night_lane_name(lane), str(e)[:140]))
        elif lane != 'local':                       # a Neuron: sized to fit its context, else this PC
            try:
                with NODE_LOCK: role = node_chat_role(NODES.get(lane) or {}) or {}
                ctx_t = int(role.get('ctx') or 8192); room = ctx_t - msg_chars(msgs) // 3 - 300
                if room < 600: raise RuntimeError('the notes are too long for its %d-token memory' % ctx_t)
                return node_chat_once(msgs, nid=lane, max_tokens=min(max_tokens, room), timeout=3600)[0].strip()
            except RuntimeError as e: say('%s could not answer (%s) - this step goes to this PC' % (night_lane_name(lane), str(e)[:140]))
        for attempt in range(3):
            try:
                NIGHT['in_call'] = True
                return chat_once(msgs, None, None, timeout=3600, max_tokens=max_tokens).strip()
            except RuntimeError as e:
                NIGHT['in_call'] = False
                if ('not running' in str(e) or 'Could not reach' in str(e)) and attempt < 2:
                    say('the chat AI is not running (or is moving between cards), waiting for it'); time.sleep(90); continue
                raise
            finally:
                NIGHT['in_call'] = False
    notes = night_notes() if job.get('notes') else ''
    if mem_facts(): notes = mem_context() + ('\n\n' + notes if notes else '')
    lib = job.get('library') or ''
    if lib:     # the library: passages that match the brief go in once, and each part also looks up its own topic below
        notes = (notes + '\n\n' if notes else '') + lib_context(lib, job['brief'], 9000)
    ctx = ('\n\nBackground notes from the author (stay consistent with them):\n' + notes) if notes else ''
    def part_ctx(topic):
        return ctx + (('\n\nMore from the library about this part:\n' + lib_context(lib, topic, 5000)) if lib and topic else '')
    brief = job['brief']; parts = NIGHT_PARTS.get(job.get('length'), 6)
    out = ['# ' + job['title'], '', '_Night shift, %s. Written by Minerva. Brief: %s_' % (time.strftime('%Y-%m-%d'), brief.replace('\n', ' ')), '']
    if job['kind'] in ('write', 'storyboard'):
        board = job['kind'] == 'storyboard'
        what = 'scenes' if board else 'sections'
        say('planning %d %s' % (parts, what))
        plan = ask('You plan long-form %s for a game developer. Reply with ONLY a JSON array of %d objects: {"title": short title, "goal": one sentence on what happens or what it covers}.'
                   % ('storyboards' if board else 'writing', parts), 'Brief: %s%s' % (brief, ctx), 1200)
        try: plan = [x for x in find_json(plan, '[') if isinstance(x, dict) and x.get('title')][:parts]
        except RuntimeError: plan = []
        if not plan: plan = [{'title': 'Part %d' % (i + 1), 'goal': ''} for i in range(parts)]
        out += ['## Plan', ''] + ['%d. **%s** - %s' % (i + 1, x['title'], x.get('goal', '')) for i, x in enumerate(plan)] + ['']
        summary = []
        for i, sec in enumerate(plan):
            b_ = '%s: %s %d of %d' % (job['title'], what[:-1], i + 1, len(plan)); night_set_busy(lane, b_); say(b_)
            if board:
                sys_p = ('You write game storyboards. For the scene given, write: a two-line scene summary, then numbered shots. Each shot: camera '
                         '(angle and move), what we see, dialogue or sound, and an art note for the artist. Stay consistent with earlier scenes.')
            else:
                sys_p = ('You are a careful writer helping a game developer build their world. Write the requested section in clear, vivid prose, '
                         'about 600 to 900 words. Stay consistent with the plan, the summary of earlier sections and the notes. No preamble.')
            text = ask(sys_p, 'Brief: %s\nWhole plan: %s\nSo far: %s\n\nNow write %s %d: %s - %s%s' % (
                brief, '; '.join(x['title'] for x in plan), ' '.join(summary[-6:]) or '(this is the first)',
                what[:-1], i + 1, sec['title'], sec.get('goal', ''), part_ctx(sec['title'] + ' ' + sec.get('goal', ''))), 2200)
            out += ['## %d. %s' % (i + 1, sec['title']), '', text, '']
            summary.append('%d) %s' % (i + 1, ask('Summarise in two sentences, keeping names and facts.', text, 200)))
            night_update(jid, progress='%d/%d' % (i + 1, len(plan)))
        say('checking for contradictions')
        check = ask('You are an editor. List contradictions, loose ends and anything that clashes with the notes, as short bullet points. '
                    'If there are none, say so.', 'Summaries of each part:\n%s%s' % ('\n'.join(summary), ctx), 900)
        out += ['## Editor\'s notes (from the second read)', '', check, '']
    elif job['kind'] == 'review':
        found = []
        for path in job['files']:
            text = night_read(path); chunks = [text[i:i + 12000] for i in range(0, len(text), 12000)] or ['']
            for k, ch in enumerate(chunks):
                b_ = '%s: %s part %d of %d' % (job['title'], os.path.basename(path), k + 1, len(chunks)); night_set_busy(lane, b_); say(b_)
                r = ask('You review files for a game developer. List real problems only (bugs, mistakes, unclear parts, risky code), each with the '
                        'line or passage it is about and a suggested fix. Be specific and brief. Focus: %s' % brief,
                        'File %s, part %d of %d:\n%s' % (os.path.basename(path), k + 1, len(chunks), ch), 1800)
                found.append('### %s (part %d)\n\n%s' % (os.path.basename(path), k + 1, r))
        out += found
        say('writing the summary')
        out += ['## Summary', '', ask('Merge these review notes into a short prioritised list: most serious first.', '\n\n'.join(found)[:24000], 1200), '']
    elif job['kind'] == 'assets':
        say('planning the assets')
        m = make_start({'text': brief + ((' Background: ' + notes[:3000]) if notes else ''), 'style': job.get('style'), 'limit': min(12, 4 * parts // 3 + 2)})
        while MAKE_JOBS[m['id']]['status'] not in ('done', 'failed', 'review'): time.sleep(5)
        mj = MAKE_JOBS[m['id']]
        out += ['## Planned and queued', ''] + ['- **%s** (%s, %.2f m): %s - %s' % (x['name'], x['type'], x['height_m'], x['desc'], x['state']) for x in mj['plan']] + ['', '## Log', ''] + mj['log']
        if mj['status'] == 'failed': raise RuntimeError(mj['error'])
    else:
        night_set_busy(lane, job['title']); say('writing')
        out += [ask('You are a thoughtful assistant to a game developer. Give a thorough, well organised answer.', brief + ctx, 3500)]
    name = '%s %s.md' % (time.strftime('%Y-%m-%d'), re.sub(r'[^A-Za-z0-9 _-]', '', job['title'])[:60].strip() or jid)
    with open(J(NIGHT_OUT, name), 'w', encoding='utf-8') as f: f.write('\n'.join(out) + '\n')
    return name

# Lanes (v29n): night jobs run side by side, one per "lane": each free online service with a key (Gemini and the like,
# Free or Hybrid mode, never the paid ones), this PC's chat AI, and every Neuron that is free for chat. A job stays on its
# lane from start to finish; a step its lane can't answer goes to this PC. Slow PCs (under NIGHT_SLOW_TPS, the Surface)
# only take one-answer jobs. Switches in panel-config.json: night_hosted, night_nodes (both on by default).
NIGHT_SLOW_TPS = 12
NIGHT_HOSTED = ('google', 'nvidia', 'openrouter', 'groq', 'cerebras')       # free services only
NIGHT.setdefault('lanes', {})
CFG.setdefault('night_hosted', True); CFG.setdefault('night_nodes', True)
CFG.setdefault('night_small_nodes', site_pcs('small_jobs'))     # E1: from site.json      # PCs that get the small jobs (by computer name), whatever their speed
def night_is_small_pc(nid, tps=0.0):
    with NODE_LOCK: nm = (((NODES.get(nid) or {}).get('beat') or {}).get('name') or '').upper()
    return nm in [str(x).upper() for x in (CFG.get('night_small_nodes') or [])] or 0 < tps < NIGHT_SLOW_TPS
def night_lane_name(lane):
    if lane == 'local': return 'this PC'
    if lane.startswith('hosted:'):
        try: return provider(lane[7:])[0].get('name') or lane[7:]
        except RuntimeError: return lane[7:]
    return node_label(lane)
def night_set_busy(lane, text):
    if text: NIGHT['lanes'][lane] = text
    else: NIGHT['lanes'].pop(lane, None)
    NIGHT['busy'] = ' | '.join('%s (%s)' % (t, night_lane_name(l)) for l, t in list(NIGHT['lanes'].items()))
def night_lanes_free():
    """[(lane, speed)] free lanes, best writers first"""
    out = []
    if CFG.get('night_hosted', True) and CFG.get('online') and CFG.get('mode') in ('free', 'hybrid'):
        for pr, c in hosted_ready(NIGHT_HOSTED):
            ln = 'hosted:' + pr['id']
            if time.time() - NIGHT.get('bad', {}).get(ln, 0) < 3600: continue    # it failed in the last hour
            if not pr.get('paid') and ln not in NIGHT['lanes']: out.append((ln, 999))
    if svc_running('llama') and 'local' not in NIGHT['lanes']: out.append(('local', 99))
    if CFG.get('night_nodes', True):
        nodes = []
        try: pics_waiting = bool(CFG.get('node_pictures', True) and pic_jobs_open())
        except Exception: pics_waiting = False
        for nid, name, role in chat_nodes_ready():
            if nid in NIGHT['lanes']: continue
            with NODE_LOCK: roles = ((NODES.get(nid) or {}).get('beat') or {}).get('roles', [])
            if pics_waiting and any(x.get('engine') == 'comfyui' for x in roles): continue     # pictures first on PCs that draw
            with NODE_LOCK: tps = float((nodes_saved().get(nid) or {}).get('tps') or 0)
            if night_is_small_pc(nid, tps): tps = min(tps or 1.0, NIGHT_SLOW_TPS - 0.1)      # counts as a slow lane: small jobs only
            nodes.append((nid, tps))
        out += sorted(nodes, key=lambda x: -x[1])
    return out
def night_fits(job, speed, slow_online=False):
    """small jobs (size 'small': flavor text, name lists, proofreading) belong to the slow PCs (the Surface): those PCs
    take nothing else, and the fast lanes leave small jobs alone while a slow PC is online to take them"""
    small = job.get('size') == 'small'
    if speed < NIGHT_SLOW_TPS: return small
    return not (small and slow_online)
def night_slow_online():
    """is a small-jobs PC online (busy or not)? then the fast lanes leave the small jobs for it"""
    if not CFG.get('night_nodes', True): return False
    with NODE_LOCK:
        saved = nodes_saved(); ids = [nid for nid, live in NODES.items() if (saved.get(nid) or {}).get('approved') and node_online(live)]
    for nid in ids:
        with NODE_LOCK: tps = float((saved.get(nid) or {}).get('tps') or 0)
        if night_is_small_pc(nid, tps): return True
    return False
def night_work(job, lane):
    t0 = time.time(); who = night_lane_name(lane)
    try:
        name = night_run(job, lane)
        night_update(job['id'], status='done', out=name, finished=time.strftime('%Y-%m-%d %H:%M'), minutes=round((time.time() - t0) / 60))
        night_log(job['id'], 'done in %d min on %s: %s' % (round((time.time() - t0) / 60), who, name))
    except Exception as e:
        night_update(job['id'], status='failed' if not NIGHT['stop'] else 'waiting', error=str(e)[:300])
        night_log(job['id'], ('stopped: ' if NIGHT['stop'] else 'failed: ') + str(e)[:300])
    finally:
        night_set_busy(lane, '')
def night_loop():
    # a job left 'running' by a restart of Local-Brain goes back in line
    try:
        for j in night_jobs():
            if j.get('status') == 'running':
                night_update(j['id'], status='waiting', run_now=True); night_log(j['id'], 'Local-Brain restarted during this job - starting it again')
    except Exception as e: plog('night shift: %s' % e)
    while True:
        time.sleep(20)
        try:
            if NIGHT['stop']:
                if NIGHT['lanes']: continue                  # let the lanes finish their current step first
                NIGHT['stop'] = False
            slow = night_slow_online()
            for lane, speed in night_lanes_free():
                job = next((j for j in night_jobs() if j['status'] == 'waiting' and night_allowed(j) and night_fits(j, speed, slow)), None)
                if not job: continue
                night_update(job['id'], status='running', started=time.strftime('%Y-%m-%d %H:%M'), run_now=False, lane=night_lane_name(lane))
                night_set_busy(lane, job['title']); night_log(job['id'], 'given to %s' % night_lane_name(lane))
                threading.Thread(target=night_work, args=(job, lane), daemon=True).start()
        except Exception as e:
            plog('night shift loop: %s' % e)

def night_state():
    res = []
    for fn in sorted(os.listdir(NIGHT_OUT), reverse=True)[:60]:
        if fn.lower().endswith('.md'):
            st = os.stat(J(NIGHT_OUT, fn)); res.append({'name': fn, 'kb': round(st.st_size / 1024, 1), 'when': time.strftime('%Y-%m-%d %H:%M', time.localtime(st.st_mtime))})
    notes = [fn for fn in sorted(os.listdir(NIGHT_NOTES)) if fn.lower().endswith(('.txt', '.md'))]
    return {'jobs': night_jobs()[-50:], 'results': res, 'notes': notes, 'busy': NIGHT['busy'], 'when': night_when(),
            'from': CFG.get('night_from', 22), 'to': CFG.get('night_to', 7), 'kinds': NIGHT_KINDS, 'folder': NIGHT_DIR,
            'allowed_now': night_allowed({}) if night_when() != 'manual' else False, 'libraries': lib_list()}

# ----------------------------------------------------------------------------- backups: nightly zip + mirror to a folder or network share
# Every night: a dated zip of everything small and hand-made (settings, scripts, chats, memory, libraries, night shift,
# job list, styles, concept art) - the last few are kept (Backups card, default BACKUP_KEEP) - plus a mirror of the finished
# assets and the per-job pictures (copied when new or changed, never deleted). The target comes from the Backups card, or
# from Panel\backup-target.txt written by Connect-Backup-Drive.bat. Status: Panel\backup-status.json.
# What keeps the zip small: pictures / video / sound under Claude-Tasks go to the mirror (copied once, when new) instead
# of being zipped again every night; things that can be downloaded again are left out (BACKUP_ZIP skips, git clones with a
# remote under Library\, worktrees, big program/model files under Tools and Panel); the keep count is a setting; and old
# zips are removed BEFORE a new one is written, but only when that really makes the new one fit (backup_make_room).
# Anything left out for its size, and any mirror copy that failed, is counted in the status and shown on the card.
BACKUP_STATUS = J(PANEL_DIR, 'backup-status.json')
BACKUP_KEEP = 7                     # default; the Backups card can set 1-60 (CFG backup_keep)
BACKUP_MARGIN_GB = 20               # spare room to leave on the share (or 10% of a smaller drive, see _backup_margin)
BACKUP_FILE_MAX = 200 * 2**20       # one file bigger than this is never zipped
BACKUP_BIN_EXT = ('.gguf', '.safetensors', '.ckpt', '.pt', '.pth', '.onnx', '.bin', '.zim', '.iso', '.msi', '.exe', '.dll',
                  '.whl', '.7z', '.zip', '.tar', '.gz')
BACKUP_BIN_MAX = 20 * 2**20         # ...and one of these downloaded program / model / archive types bigger than this,
BACKUP_BIN_IN = ('Tools', 'Panel')  # but only in these folders: elsewhere a .zip or .safetensors can be the user's own work
BK = {'running': False, 'step': ''}
BK_LOCK = threading.Lock()          # one backup at a time (nightly thread and "Back up now"); BK['running'] is for the card
BACKUP_ZIP = [          # (folder under the LocalAI folder, folders inside it to leave out; names compared without case)
    ('Panel', ('output', '__pycache__', 'demo_root', 'downloads', 'voice-cache')),
    ('Tools', ('LibreHardwareMonitor', '__pycache__', 'Ghidra', 'ffmpeg', 'whisper', 'Kiwix', 'aria2', 'release-public')),
    ('Queue', ('State',)), ('Chats', ()), ('Memory', ()), ('Library', ()), ('NightShift', ()), ('Handoff', ()), ('Extras', ()),
    ('Styles', ()), ('Claude-Tasks', ('in',))]
BACKUP_SKIP_ANY = ('__pycache__', '.git', '.wt')   # caches, git history and git worktrees, at any depth (lower case)
BACKUP_CLONES_IN = ('Library',)     # a folder here that is a git clone with a remote is a downloaded code library: skip
BACKUP_MEDIA_EXT = ('.jpg', '.jpeg', '.png', '.webp', '.gif', '.bmp', '.mp4', '.mkv', '.webm', '.avi', '.mov', '.wav', '.mp3', '.ogg', '.flac')
BACKUP_MEDIA_TO_MIRROR = ('Claude-Tasks',)   # media here is mirrored (copied once) instead of zipped every night
BACKUP_MIRROR = [('Assets', 'Assets', None), (J('Queue', 'State'), 'Queue-State', None),
                 ('Claude-Tasks', 'Claude-Tasks-Media', BACKUP_MEDIA_EXT)]     # (from, to on the share, only these file types)
BACKUP_ZIP_RE = re.compile(r'LocalAI-\d{4}-\d\d-\d\d_\d{4}\.zip')            # the zips this code writes; nothing else is ever removed
def backup_keep():
    try: return max(1, min(60, int(CFG.get('backup_keep') or BACKUP_KEEP)))
    except (TypeError, ValueError): return BACKUP_KEEP
def backup_skip_list():
    """CFG backup_skip as typed, in the user's order: a list, or one string with lines / ';'. Anything else counts as empty."""
    v = CFG.get('backup_skip')
    if isinstance(v, str): v = v.replace(';', '\n').splitlines()
    return [x.strip() for x in v if isinstance(x, str) and x.strip()] if isinstance(v, (list, tuple)) else []
def backup_skip_extra(root=None):
    """backup_skip_list as a set of lower-case a/b/c paths under the LocalAI folder. Takes \\ or /, a top folder name
    ("Chats"), and a full path into the LocalAI folder (the folder part is cut off). A path somewhere else is ignored."""
    base = os.path.normpath(root or ROOT).replace('\\', '/').rstrip('/').lower(); out = set()
    for x in backup_skip_list():
        p = os.path.normpath(x.replace('\\', '/')).replace('\\', '/').lower()
        if p.startswith(base + '/'): p = p[len(base) + 1:]
        elif p == base or p.startswith('//') or re.match(r'[a-z]:', p): continue
        p = p.strip('/')
        if p and p != '.' and not p.startswith('..'): out.add(p)
    return out
def _backup_skipped(rel, extra):
    """True when rel (a path under the LocalAI folder) or a folder above it is in the leave-out set from backup_skip_extra"""
    p = rel.replace('\\', '/').strip('/').lower().split('/')
    return any('/'.join(p[:i]) in extra for i in range(1, len(p) + 1))
def _backup_is_clone(dp):
    """True when the folder dp (which holds a .git) was downloaded: .git is a file (worktree / submodule), or .git\\config
    names a remote url. A repo with no remote was made here by hand and is backed up (without its .git)."""
    g = J(dp, '.git')
    if os.path.isfile(g): return True
    try:
        with open(J(g, 'config'), encoding='utf-8', errors='replace') as f: lines = f.read(400000).splitlines()
    except OSError: return False
    sec = ''
    for ln in lines:
        ln = ln.strip()
        if ln.startswith('['): sec = ln.lower()
        elif sec.startswith('[remote') and re.match(r'url\s*=\s*\S', ln, re.I): return True
    return False
def backup_files(root=None, big=None):
    """every file the nightly zip takes: yields (full path, name in the zip, bytes). Also used by backup_plan (dry run).
    big: a list that gets (name in the zip, bytes) for every file left out because of its size."""
    root = root or ROOT; extra = backup_skip_extra(root)
    for top, skip in BACKUP_ZIP:
        base = J(root, top); skip = tuple(s.lower() for s in skip)
        if not os.path.isdir(base) or (extra and _backup_skipped(top, extra)): continue
        media_out = top in BACKUP_MEDIA_TO_MIRROR; bin_out = top in BACKUP_BIN_IN
        for dp, dns, fns in os.walk(base):
            rel = os.path.relpath(dp, base)
            if top in BACKUP_CLONES_IN and rel != '.' and any(x.lower() == '.git' for x in dns + fns) and _backup_is_clone(dp): dns[:] = []; continue
            keep = []
            for d in dns:
                if (rel == '.' and d.lower() in skip) or d.lower() in BACKUP_SKIP_ANY: continue
                if extra and _backup_skipped(os.path.relpath(J(dp, d), root), extra): continue
                keep.append(d)
            dns[:] = keep
            for fn in fns:
                low = fn.lower()
                if low == '.git' or low.endswith(('.part', '.tmp')) or (media_out and low.endswith(BACKUP_MEDIA_EXT)): continue
                fp = J(dp, fn)
                try: sz = os.path.getsize(fp)
                except OSError: continue
                if sz > BACKUP_FILE_MAX or (bin_out and sz > BACKUP_BIN_MAX and low.endswith(BACKUP_BIN_EXT)):
                    if big is not None: big.append((os.path.relpath(fp, root), sz))
                    continue
                yield fp, os.path.relpath(fp, root), sz
    try: names = sorted(os.listdir(root))
    except OSError: names = []
    for fn in names:
        fp = J(root, fn)
        if os.path.isfile(fp) and fn.lower().endswith(('.md', '.json', '.txt')):
            try: yield fp, fn, os.path.getsize(fp)
            except OSError: pass
def backup_plan(root=None, top=12):
    """dry run: what tonight's zip would hold (files, MB before compression, biggest folders). Nothing is written."""
    n = b = 0; by = {}; left = []
    for fp, arc, sz in backup_files(root, left):
        n += 1; b += sz; k = os.sep.join(arc.split(os.sep)[:2]) if os.sep in arc else '(top files)'
        by[k] = by.get(k, 0) + sz
    big = sorted(by.items(), key=lambda kv: -kv[1])[:top]
    return {'files': n, 'raw_mb': round(b / 2**20, 1), 'biggest': [[k, round(v / 2**20, 1)] for k, v in big], 'keep': backup_keep(),
            'skipped_big': len(left), 'skipped_big_names': ['%s (%d MB)' % (a, s // 2**20) for a, s in left[:20]]}
def _backup_zips(daily):
    try: return sorted(f for f in os.listdir(daily) if BACKUP_ZIP_RE.fullmatch(f))
    except OSError: return []
def _backup_free(path):
    """free bytes on the drive or share holding path; None when it cannot say"""
    try: return shutil.disk_usage(path).free
    except OSError: return None
def _backup_margin(path):
    """bytes to leave spare there: BACKUP_MARGIN_GB, or 10% of the drive when that is less (USB stick, small disk)"""
    try: return min(BACKUP_MARGIN_GB * 2**30, shutil.disk_usage(path).total // 10)
    except OSError: return BACKUP_MARGIN_GB * 2**30
def _backup_long(p, nt=None):
    """Windows only: a full path longer than about 240 characters needs the \\\\?\\ prefix (\\\\?\\UNC\\ for a share)"""
    if not (os.name == 'nt' if nt is None else nt) or len(p) < 240 or p.startswith('\\\\?\\'): return p
    p = os.path.normpath(p.replace('/', '\\'))
    if p.startswith('\\\\'): return '\\\\?\\UNC\\' + p[2:]
    return '\\\\?\\' + p if re.match(r'[A-Za-z]:\\', p) else p
def backup_make_room(daily, need_bytes, free_fn=None, margin=None):
    """before zipping: drop the oldest zips (never the newest one) until need + the spare margin fits, or at least the zip
    itself when the margin is out of reach. Nothing is removed unless removing can get there, and it stops as soon as a
    removal frees nothing (quota, recycle bin, snapshots). Raises only when the zip itself cannot fit. Returns removed names."""
    free_fn = free_fn or (lambda: _backup_free(daily)); gone = []
    free = free_fn()
    if free is None: return gone                    # the share cannot say how much is free: just try, as before
    if margin is None: margin = _backup_margin(daily)
    old = []
    for z in _backup_zips(daily)[:-1]:
        try: old.append((z, os.path.getsize(J(daily, z))))
        except OSError: pass
    can = free + sum(s for _, s in old)
    goal = need_bytes + margin if can >= need_bytes + margin else need_bytes
    if free < goal <= can:
        for z, _ in old:
            try: os.remove(J(daily, z))
            except OSError: break
            gone.append(z); now = free_fn()
            if now is None or now <= free: break
            free = now
            if free >= goal: break
    if free < need_bytes:
        raise RuntimeError('Not enough room on the backup share: need about %.1f GB, %.1f GB free%s. Free space there, or leave more out '
                           '(Backups card).' % (need_bytes / 2**30, free / 2**30, ' after removing %d old zip(s)' % len(gone) if gone else ''))
    return gone
def backup_target():
    t = (CFG.get('backup_target') or '').strip()
    if not t:
        try:
            with open(J(PANEL_DIR, 'backup-target.txt'), encoding='utf-8-sig') as f: t = f.read().strip()
        except OSError: t = ''
    return t
def backup_status(): return dict(load_json(BACKUP_STATUS, {}), running=BK['running'], step=BK['step'], target=backup_target(),
                                 hour=int(CFG.get('backup_hour', 13)), on=CFG.get('backup_on', True), keep=backup_keep(), skip=backup_skip_list())
def backup_note(**kw):
    st = load_json(BACKUP_STATUS, {}); st.update(kw); save_json(BACKUP_STATUS, st)
def backup_test(target=None):
    t = target or backup_target()
    if not t: raise RuntimeError('No backup location yet. Run Connect-Backup-Drive.bat, or type a folder or \\\\PC\\Share path on the Backups card.')
    try:
        os.makedirs(t, exist_ok=True)
        probe = J(t, '_local-brain-test.txt')
        with open(probe, 'w') as f: f.write(time.strftime('%Y-%m-%d %H:%M:%S'))
        os.remove(probe)
    except OSError as e:
        raise RuntimeError(_sn('Cannot write to %s (%s). Is ⟨THESTORE⟩ on and awake, and was Connect-Backup-Drive.bat run as you?') % (t, e.strerror or e))
    free = _backup_free(t); free = None if free is None else round(free / 2**30, 1)
    backup_note(tested=time.strftime('%Y-%m-%d %H:%M'), test_ok=True, test_error='', free_gb=free)
    return {'message': 'Local-Brain can write to %s%s.' % (t, '' if free is None else ' (%s GB free)' % free), 'free_gb': free}
def backup_run(why='by hand'):
    if not BK_LOCK.acquire(False): raise RuntimeError('A backup is already running.')
    BK['running'] = True; t0 = time.time()
    try:
        t = backup_target(); backup_test(t)
        daily = J(t, 'daily'); os.makedirs(daily, exist_ok=True)
        for f in os.listdir(daily):                    # a half zip left by a power cut or a killed panel
            if f.startswith('LocalAI-') and f.endswith('.zip.part'):
                try: os.remove(J(daily, f))
                except OSError: pass
        BK['step'] = 'listing what to back up'
        big = []; todo = list(backup_files(big=big)); raw = sum(x[2] for x in todo)
        BK['step'] = 'making room on the share'
        margin = _backup_margin(t)
        pruned = backup_make_room(daily, raw, margin=margin)          # raw size = the most the zip can be
        name = 'LocalAI-%s.zip' % time.strftime('%Y-%m-%d_%H%M'); tmp = J(daily, name + '.part'); files = 0
        BK['step'] = 'zipping settings, chats, memory and scripts'
        try:
            with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as z:
                for fp, arc, sz in todo:
                    try: z.write(fp, arc); files += 1
                    except OSError: pass
            os.replace(tmp, J(daily, name))
        except BaseException:
            try: os.remove(tmp)                       # never leave a half zip eating the share
            except OSError: pass
            raise
        for old in _backup_zips(daily)[:-backup_keep()]:
            try: os.remove(J(daily, old)); pruned.append(old)
            except OSError: pass
        copied = errs = 0; short = bad = ''; extra = backup_skip_extra()
        room = _backup_free(t); room = float('inf') if room is None else room - margin     # the mirror never eats the spare margin
        for src_rel, dst_rel, only in BACKUP_MIRROR:
            if extra and _backup_skipped(src_rel, extra): continue
            BK['step'] = 'copying new and changed files from %s' % src_rel
            src, dst = J(ROOT, src_rel), J(t, 'mirror', dst_rel)
            skip = tuple(s.lower() for s in dict(BACKUP_ZIP).get(src_rel, ()))      # what the zip leaves out here, the mirror does too
            for dp, dns, fns in os.walk(src):
                dns[:] = [d for d in dns if d.lower() not in BACKUP_SKIP_ANY and not (dp == src and d.lower() in skip)
                          and not (extra and _backup_skipped(os.path.relpath(J(dp, d), ROOT), extra))]
                fns = [fn for fn in fns if not only or fn.lower().endswith(only)]
                if not fns: continue
                rel = os.path.relpath(dp, src); out = dst if rel == '.' else J(dst, rel); have = {}; made = False
                try:                                   # one listing per folder instead of two round trips per file
                    with os.scandir(_backup_long(out)) as it:
                        for e in it:
                            try: sb = e.stat(); have[os.path.normcase(e.name)] = (sb.st_size, sb.st_mtime)
                            except OSError: pass
                    made = True
                except OSError: pass
                for fn in fns:
                    a = J(dp, fn)
                    try:
                        sa = os.stat(a); sb = have.get(os.path.normcase(fn))
                        if sb and sb[0] == sa.st_size and sb[1] >= sa.st_mtime - 2: continue
                        if sa.st_size > room: short = short or a; continue
                        if not made: os.makedirs(_backup_long(out), exist_ok=True); made = True
                        shutil.copy2(a, _backup_long(J(out, fn))); copied += 1; room -= sa.st_size
                    except OSError: errs += 1; bad = bad or a
        size = round(os.path.getsize(J(daily, name)) / 2**20, 1)
        free = _backup_free(t); low = free is not None and free < margin; free = None if free is None else round(free / 2**30, 1)
        msg = 'Backed up %d files (%s MB zip) and copied %d new or changed asset and task-media files to %s in %d s.' % (files, size, copied, t, time.time() - t0)
        if pruned: msg += ' Removed %d old zip%s.' % (len(pruned), '' if len(pruned) == 1 else 's')
        if big: msg += ' Left out %d big file%s (first: %s).' % (len(big), '' if len(big) == 1 else 's', big[0][0])
        if short: msg += ' The share is nearly full: some new asset/media files were NOT copied (first: %s).' % os.path.relpath(short, ROOT)
        if errs: msg += ' %d asset/media file%s could NOT be copied (first: %s).' % (errs, '' if errs == 1 else 's', os.path.relpath(bad, ROOT))
        if low: msg += ' The backup location is getting full.'
        backup_note(last=time.strftime('%Y-%m-%d %H:%M'), last_day=time.strftime('%Y-%m-%d'), ok=True, error='', zip=name, zip_mb=size,
                    files=files, raw_mb=round(raw / 2**20, 1), mirrored=copied, seconds=int(time.time() - t0), why=why, pruned=pruned,
                    kept=len(_backup_zips(daily)), free_gb=free, mirror_full=bool(short), low_room=low, mirror_errors=errs,
                    mirror_error_first=os.path.relpath(bad, ROOT) if bad else '', skipped_big=len(big),
                    skipped_big_names=['%s (%d MB)' % (a, s // 2**20) for a, s in big[:20]])
        plog('backup: ' + msg); return {'message': msg}
    except Exception as e:
        backup_note(last_try=time.strftime('%Y-%m-%d %H:%M'), ok=False, error=str(e)); plog('backup failed: %s' % e); raise
    finally:
        BK['running'] = False; BK['step'] = ''; BK_LOCK.release()
def backup_bg():
    try: backup_run('by hand')
    except Exception: pass          # the error is in backup-status.json and shown on the card
def backup_loop():
    """once a day after the chosen hour; a missed day (PC off, backup location asleep or unplugged) is tried again every 30 minutes"""
    time.sleep(120); last_try = 0
    while True:
        try:
            st = load_json(BACKUP_STATUS, {})
            due = (CFG.get('backup_on', True) and backup_target() and st.get('last_day') != time.strftime('%Y-%m-%d')
                   and int(time.strftime('%H')) >= int(CFG.get('backup_hour', 13)) and time.time() - last_try > 1800)
            if due:
                last_try = time.time()
                try: backup_run('nightly')
                except Exception: pass
        except Exception as e: plog('backup check failed: %s' % e)
        time.sleep(60)

# ----------------------------------------------------------------------------- Claude Sonnet reviews each finished asset
# When the queue finishes an asset (build.done) and it has no claude_review.json yet, Local-Brain renders the game mesh
# (front and three-quarter) and the voxels (front) with Blender, then shows Sonnet the picture plus those renders and
# the job line. Sonnet answers with a score, keep / redo, the problems it sees and a one-line note ready for a Redo.
# Saved as claude_review.json in the asset's folder and shown on its Asset queue card. Your Approve / Redo stays the
# decision: the review only advises. About 2 cents an asset. Hybrid mode only; switch: claude_review.
CLAUDE_REVIEW = {'busy': '', 'done': 0, 'last': '', 'error': ''}
def review_model(job):
    """v49: the file the player actually sees: the rigged textured model, else the game mesh, else the textured one.
    Nov 27 (step 13): _game before _textured - Unity's WorldProps loads <name>_game.fbx for props (else _textured)."""
    f, n = job['folder'], job['name']
    for x in (n + '_organic_rigged.glb', n + '_rigged.glb', n + '_game.glb', n + '_textured.glb', n + '_organic.glb'):
        if os.path.isfile(J(f, x)): return J(f, x)
    return ''
def _mt(p):
    try: return os.path.getmtime(p)
    except OSError: return 0
def review_work_time(job, d):
    """Nov 22 audit fix: when the asset last changed - the newest of build.done, mv.done (6-view repaint) and the model file
    itself (a rig remake from the runner/MCP rewrites it). Was build.done alone, so a repaint of an asset built more than
    7 days ago was never reviewed again although mv_mark had cleared its review and its hold."""
    return max(_mt(J(d, 'build.done')), _mt(J(d, 'mv.done')), _mt(review_model(job)))
def review_stale(job, d):
    """Nov 22: the review on file is older than the model it judged (repaint, re-rig, rebuild) - review it again"""
    rv = J(d, 'claude_review.json')
    return os.path.isfile(rv) and _mt(review_model(job)) > _mt(rv) + 60
def approval_stale(job, d):
    """Nov 27 (step 13, audit S18; the owner: a repaint sends an approved asset BACK TO REVIEW): the asset changed after it was
    approved - a 6-view repaint (mv.done), a rebuild (build.done) or a rewritten model (re-rig from the runner / MCP)."""
    a = J(d, 'approved.txt')
    if not os.path.isfile(a) and job.get('folder'): a = J(job['folder'], 'approved.txt')
    # changes from before this went live don't count (approval_reset_since, set on the loop's first pass), like the paint's from_now
    return os.path.isfile(a) and review_work_time(job, d) > max(_mt(a) + 60, float(CFG.get('approval_reset_since') or 0))
def review_invalidate(job, d, why):
    """Nov 27 (step 13, audit S18): the one way to send an asset back to review. The approval (State and asset folder) moves to
    its State folder's old/<time> folder, the old Claude review goes too, and needs_review.txt holds it (Sync-Assets skips it) until the
    fresh Claude review decides or you approve it again. Returns True when something was undone."""
    old = J(d, 'old', time.strftime('%Y%m%d-%H%M%S')); done = False
    for base, tag in ((d, ''), (job.get('folder') or '', 'asset_')):
        if not base or not os.path.isdir(base): continue
        for fn in ('approved.txt', 'claude_review.json', 'claude_review.tries', 'claude_review.failed'):
            f = J(base, fn)
            if not os.path.isfile(f): continue
            try:
                if fn == 'approved.txt' or not tag:
                    os.makedirs(old, exist_ok=True); shutil.move(f, J(old, tag + fn))
                else: os.remove(f)
                done = done or fn == 'approved.txt'
            except OSError as e: plog('review reset of %s: could not move %s (%s)' % (job['name'], fn, e))
    if done:
        set_needs_review(job, d, ['changed after it was approved (%s) - look again' % why])
        plog('%s goes back to review: %s after it was approved' % (job['name'], why))
    return done
def approval_why(job, d):
    a = J(d, 'approved.txt')
    if not os.path.isfile(a) and job.get('folder'): a = J(job['folder'], 'approved.txt')
    ta = _mt(a) + 60
    if _mt(J(d, 'mv.done')) > ta: return 'repainted'
    if _mt(J(d, 'build.done')) > ta: return 'rebuilt'
    return 'model file rewritten (re-rig?)'
def mesh_check_stale(job, d):
    """Nov 22: mesh_check.json is missing or older than the model - re-run it (a repaint kept the old 'unpainted' warning)"""
    return _mt(J(d, 'mesh_check.json')) < _mt(review_model(job))
def claude_review_renders(job, d):
    """v49: front, side, back, side of the model the player sees (was: the game mesh, front + three-quarter)"""
    blender = find_blender(); src = review_model(job)
    if not blender or not src: return []
    azs = (-90, 0, 90, 180); want = [J(d, 'review_model_%d.png' % a) for a in azs]
    if not all(os.path.isfile(w) and os.path.getmtime(w) >= os.path.getmtime(src) for w in want):
        try: run_logged([blender, '-b', '--factory-startup', '--python', J(TOOLS, 'h3d_render.py'), '--', src, J(d, 'review_model'), ','.join(str(a) for a in azs)], TOOLS, 600)
        except Exception as e: plog('review render failed for %s: %s' % (job['name'], e))
    fresh = [w for w in want if os.path.isfile(w) and os.path.getmtime(w) >= os.path.getmtime(src)]
    if len(fresh) < len(want):      # Nov 22: never show Claude the previous model's renders as "the finished model"
        raise RuntimeError('review renders of %s are missing or older than the model (render failed?)' % os.path.basename(src))
    return fresh
def mesh_check(job, d):
    """v49: Tools\\h3d_mesh_check.py on the model the player sees - flat card, stray objects, floor slab, black speckle,
    skeleton not matching the body, T-pose. No AI, a few seconds. Saved as mesh_check.json."""
    blender = find_blender(); src = review_model(job)
    if not blender or not src or not os.path.isfile(J(TOOLS, 'h3d_mesh_check.py')): return None
    kind = 'character' if '_organic' in src or re.search(r'(?i)\b(character|citizen|person|man|woman|kid|npc|figure|clerk)\b', job.get('desc', '')) else ''
    args = [blender, '-b', '--factory-startup', '--python', J(TOOLS, 'h3d_mesh_check.py'), '--', src] + ([kind] if kind else [])
    cut = J(d, 'cut.png')
    if os.path.isfile(cut): args += [cut] if kind else ['auto', cut]
    code, out = run_logged(args, TOOLS, 300)
    line = next((l for l in out.splitlines() if l.startswith('MESHCHECK ')), '')
    try: r = json.loads(line[10:])
    except ValueError: return None
    r['at'] = time.strftime('%Y-%m-%d %H:%M'); r['model'] = os.path.basename(src)
    save_json(J(d, 'mesh_check.json'), r)
    return r
REVIEW_HARD = ('face_on_back', 'half_painted', 'texture_misaligned', 'flat_card', 'wrong_subject', 'floor_slab', 'extra_or_missing_limbs', 't_pose', 'skeleton_mismatch')
def set_needs_review(job, d, reasons):
    """v49: needs_review.txt in the State folder and the asset folder holds an asset back (Sync-Assets skips it) until Approve"""
    for dst in (d, job['folder']):
        if not os.path.isdir(dst): continue
        f = J(dst, 'needs_review.txt')
        if reasons:
            with open(f, 'w', encoding='utf-8') as fh: fh.write('Needs review %s: %s\n' % (time.strftime('%Y-%m-%d %H:%M'), '; '.join(reasons)[:600]))
        elif os.path.isfile(f): os.remove(f)
import pipeline_qa as PQ      # Dec 8: shared pipeline checks (Panel\pipeline_qa.py): JSON out of an answer, cut-off answers
def claude_review_one(job):
    d = J(QUEUE, 'State', job['name'])
    mc = mesh_check(job, d) if mesh_check_stale(job, d) else load_json(J(d, 'mesh_check.json'), None)
    pics = [x for x in [J(d, v + '.png') for v in ('cut', 'back', 'left', 'right')] if os.path.isfile(x)] + claude_review_renders(job, d)
    if not pics: raise RuntimeError('nothing to look at')
    labels = {'cut.png': 'the picture the 3D shape was made from (front)', 'back.png': 'the drawn back view', 'left.png': 'the drawn left view', 'right.png': 'the drawn right view',
              'review_model_-90.png': 'the finished model, front', 'review_model_0.png': 'the finished model, side',
              'review_model_90.png': 'the finished model, BACK', 'review_model_180.png': 'the finished model, other side'}
    geo = ''
    if mc and (mc.get('fails') or mc.get('warnings')):
        st = mc.get('stats') or {}
        geo = (' A geometry check of the file already found: %s. Confirm or dismiss these in your answer.'
               % '; '.join('%s (%s)' % (k, st.get(k + '_why', '')) for k in (mc.get('fails') or []) + (mc.get('warnings') or [])))
    parts = [{'type': 'text', 'text':
              'You review game assets made by an automatic pipeline (picture -> AI 3D shape -> cleanup -> game mesh + voxels). '
              'The job was: name "%s", set "%s", %s m tall, "%s". The pictures follow, in this order: %s. '
              'Judge the 3D results against the picture and the job: missing or melted parts, holes, wrong colours or colours on the wrong side, '
              'stray bits, wrong proportions, anything a player would notice. Look hard at the BACK and side renders: a face or eyes painted on the back of '
              'the head, half of the model unpainted or smeared, texture seams through the face, colours that do not match the drawn back view. '
              'Be honest and specific; do not praise.%s Answer ONLY with JSON: '
              '{"score": 1-10, "verdict": "keep" or "redo picture" or "redo shape", "problems": ["short, specific", ...], '
              '"note": "one sentence to add to the prompt if it is redone, or empty", '
              '"checks": {"face_on_back": true/false, "half_painted": true/false, "texture_misaligned": true/false, "flat_card": true/false, '
              '"wrong_subject": true/false, "floor_slab": true/false, "extra_or_missing_limbs": true/false, "t_pose": true/false}}'
              % (job['name'], job['set'], job['height'], job['desc'], '; '.join(labels.get(os.path.basename(x), os.path.basename(x)) for x in pics), geo)}]
    for x in pics:
        with open(x, 'rb') as f: parts.append({'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,' + base64.b64encode(f.read()).decode()}})
    t0 = time.time()
    model = CFG.get('review_model_hero', 'claude-opus-5-5') if job['name'].startswith('hero') else CLAUDE_MAIN
    msgs = [{'role': 'user', 'content': parts}]
    v, why = PQ.extract(claude_once(msgs, model, 2500, 300), 'verdict', 'review')       # v49c: 1200 cut long answers off mid-JSON
    if v is None and CFG.get('review_retry_cutoff'):      # Dec 8 (pipeline_qa, off by default): one more ask, JSON only
        v, why = PQ.extract(claude_once(msgs + [{'role': 'user', 'content': PQ.retry_note(why, 'review')}], model, 2500, 300), 'verdict', 'review')
    if not isinstance(v, dict): raise RuntimeError('Claude did not answer with a review: %s' % why)
    try: score = max(1, min(10, int(v.get('score') or 0)))
    except (TypeError, ValueError): score = None
    checks = {k: bool(x) for k, x in (v.get('checks') or {}).items() if k in REVIEW_HARD}
    hard = ['%s (Claude)' % k for k, x in checks.items() if x] + ['%s: %s' % (k, ((mc or {}).get('stats') or {}).get(k + '_why', '')) for k in ((mc or {}).get('fails') or [])]
    if str(v.get('verdict') or '').startswith('redo') and not hard: hard = ['Claude says %s' % v.get('verdict')]
    # Nov 22 (audit S16): a front / view whose "is it still the same creature" check never ran is held for a person to look at
    ms = load_json(J(d, 'match_state.json'), {}) or {}
    hard += ['concept match not checked (%s)' % k for k, x in sorted(ms.items()) if isinstance(x, dict) and not x.get('checked')]
    rev = {'v': 2, 'by': 'Claude Opus' if 'opus' in model else 'Claude Sonnet', 'model': model, 'checks': checks, 'mesh': mc, 'needs_review': hard, 'at': time.strftime('%Y-%m-%d %H:%M'), 'seconds': round(time.time() - t0),
           'score': score, 'verdict': str(v.get('verdict') or '')[:20], 'problems': [str(x)[:200] for x in (v.get('problems') or [])[:8]],
           'note': str(v.get('note') or '')[:300], 'looked_at': [os.path.basename(x) for x in pics]}
    for dst in (d, job['folder']):
        if os.path.isdir(dst): save_json(J(dst, 'claude_review.json'), rev)
    if not os.path.isfile(J(d, 'approved.txt')): set_needs_review(job, d, hard)
    usage_add('claude', 'asset_reviews')
    return rev
def claude_review_loop():
    """every 2 minutes: review finished assets that have no review yet (one at a time, oldest first)"""
    try:      # v25 sent 'temperature', which Claude 5.5 refuses; give assets that failed only because of that a fresh start
        for nm in os.listdir(J(QUEUE, 'State')):
            f = J(QUEUE, 'State', nm, 'claude_review.failed')
            if os.path.isfile(f) and any(w in open(f, encoding='utf-8', errors='replace').read() for w in ('temperature', 'did not answer with a list', 'list was not readable')):
                for x in ('claude_review.failed', 'claude_review.tries'):
                    try: os.remove(J(QUEUE, 'State', nm, x))
                    except OSError: pass
    except OSError: pass
    if not CFG.get('v49c_rerender'):           # v49c, once: rigged models reviewed from renders that came out tiny (bone shapes in the frame)
        try:
            for nm in os.listdir(J(QUEUE, 'State')):
                d = J(QUEUE, 'State', nm); r = load_json(J(d, 'claude_review.json'), None)
                if not isinstance(r, dict) or r.get('v') != 2 or '_rigged' not in str((r.get('mesh') or {}).get('model', '')): continue
                job = next((j for j in queue_jobs() if j['name'] == nm), None)
                for dd in (d, job['folder'] if job else ''):
                    for fn in ['claude_review.json'] + ['review_model_%d.png' % a for a in (-90, 0, 90, 180)]:     # needs_review.txt stays until the new review
                        if dd and os.path.isfile(J(dd, fn)):
                            try: os.remove(J(dd, fn))
                            except OSError: pass
                plog('review of %s will be redone with framed renders' % nm)
        except OSError: pass
        CFG['v49c_rerender'] = True; save_json(CFG_FILE, CFG)
    if not CFG.get('approval_reset_since'):    # Nov 27 (step 13): approvals are undone only by changes made from now on
        CFG['approval_reset_since'] = time.time(); save_json(CFG_FILE, CFG)
    while True:
        time.sleep(120)
        try:
            backlog = bool(CFG.get('review_backlog')); checked = 0
            for job in queue_jobs():                # v49: the free geometry check runs on every finished asset, key or not
                d = J(QUEUE, 'State', job['name'])
                if job['stage'] != 'done' or not os.path.isdir(job['folder']): continue
                if not review_model(job): continue      # v49d: 2D-only jobs (card pictures) have no model to check
                if approval_stale(job, d):              # Nov 27 (step 13): repaint / re-rig / rebuild after Approve -> back to review
                    try: review_invalidate(job, d, approval_why(job, d))
                    except Exception as e: plog('review reset of %s failed: %s' % (job['name'], e))
                if not mesh_check_stale(job, d): continue          # Nov 22: re-check when the model changed, not only when missing
                if not backlog and time.time() - review_work_time(job, d) > 7 * 86400: continue
                if checked >= 6: break                  # a few per pass, so the back catalogue doesn't hold the CPU for long
                checked += 1
                try:
                    r = mesh_check(job, d)
                    if r and r.get('fails') and not os.path.isfile(J(d, 'approved.txt')) and not os.path.isfile(J(d, 'claude_review.json')):
                        set_needs_review(job, d, ['%s: %s' % (k, r['stats'].get(k + '_why', '')) for k in r['fails']])
                    if r: plog('geometry check %s: %s' % (job['name'], ', '.join(r.get('fails') or []) or 'ok'))
                except Exception as e: plog('geometry check of %s failed: %s' % (job['name'], e))
            if not CFG.get('claude_review', True) or not claude_ready(): continue
            left = 0
            for job in queue_jobs():
                d = J(QUEUE, 'State', job['name'])
                old = os.path.isfile(J(d, 'claude_review.json')) and (load_json(J(d, 'claude_review.json'), {}) or {}).get('v', 1) < 2
                if job['stage'] != 'done' or os.path.isfile(J(d, 'claude_review.failed')): continue
                if not os.path.isdir(job['folder']) or not review_model(job): continue      # v49d: no 3D model (card pictures): nothing to judge
                if os.path.isfile(J(d, 'claude_review.json')) and not (backlog and old) and not review_stale(job, d): continue
                if time.time() - review_work_time(job, d) < 60: continue
                if not backlog and time.time() - review_work_time(job, d) > 7 * 86400: continue          # only new work (Nov 22: incl. repaints), unless the backlog switch is on
                left += 1
                CLAUDE_REVIEW['busy'] = job['name']
                try:
                    r = claude_review_one(job); CLAUDE_REVIEW['done'] += 1; CLAUDE_REVIEW['last'] = '%s: %s/10, %s' % (job['name'], r['score'], r['verdict'])
                    plog('Claude review %s: %s/10, %s - %s' % (job['name'], r['score'], r['verdict'], '; '.join(r['problems'][:3])[:300]))
                except Exception as e:
                    CLAUDE_REVIEW['error'] = '%s: %s' % (job['name'], str(e)[:200]); plog('Claude review of %s failed: %s' % (job['name'], e))
                    n = 0
                    try: n = int(open(J(d, 'claude_review.tries')).read() or 0)
                    except (OSError, ValueError): pass
                    with open(J(d, 'claude_review.tries'), 'w') as fh: fh.write(str(n + 1))
                    if n + 1 >= 3:
                        with open(J(d, 'claude_review.failed'), 'w') as fh: fh.write(str(e)[:300])
                finally: CLAUDE_REVIEW['busy'] = ''
                break                                   # one asset per pass (every 2 minutes)
            if backlog and not left: CFG['review_backlog'] = False; save_json(CFG_FILE, CFG); plog('review backlog finished')
        except Exception as e: plog('Claude review loop: %s' % e)

# ----------------------------------------------------------------------------- review of finished assets: approve, or redo with a note
# Redo moves the files of the step you pick (and every step after it) into Queue\State\<name>\old\<time>\, writes your note
# to note.txt (the queue adds it to the picture prompt, Gemini's redraw and views) and counts up redo.txt (the queue
# then uses a new seed, so the picture or shape really changes). The queue rebuilds it on its next pass.
REVIEW_STEPS = {
    'picture': ('cut.png', 'picture.png', 'picjob.json', 'picture.claim', 'remote.png', 'remote.failed', 'shapejob.json', 'shape.claim', 'shape.failed', 'concept_render.png', 'back.png', 'left.png', 'right.png', 'views.failed', 'check.txt', 'raw.glb', 'clean.glb', 'build.done'),
    'views':   ('back.png', 'left.png', 'right.png', 'views.failed', 'build.done'),
    'shape':   ('raw.glb', 'shapejob.json', 'shape.claim', 'shape.failed', 'clean.glb', 'build.done'),
    'build':   ('build.done',)}
def review_asset(b):
    name = re.sub(r'[^A-Za-z0-9_-]', '_', str(b.get('name') or '')); d = J(QUEUE, 'State', name)
    if not name or not os.path.isdir(d): raise RuntimeError('No queue job called %s.' % name)
    job = next((j for j in queue_jobs() if j['name'] == name), None)
    folder = job['folder'] if job else ''
    log = load_json(J(QUEUE, 'reviews.json'), [])
    act = b.get('action'); note = ' '.join(str(b.get('note') or '').split())[:400]
    if act == 'approve':
        for f in (J(d, 'approved.txt'), J(folder, 'approved.txt') if folder and os.path.isdir(folder) else None):
            if f:
                with open(f, 'w', encoding='utf-8') as fh: fh.write('Approved %s%s\n' % (time.strftime('%Y-%m-%d %H:%M'), (': ' + note) if note else ''))
        for f in (J(d, 'needs_review.txt'), J(folder, 'needs_review.txt') if folder else ''):
            if f and os.path.isfile(f): os.remove(f)
        log.append({'name': name, 'action': 'approve', 'note': note, 'at': time.strftime('%Y-%m-%d %H:%M')}); save_json(J(QUEUE, 'reviews.json'), log[-500:])
        return {'message': '%s approved.' % name}
    what = b.get('what') if b.get('what') in REVIEW_STEPS else 'picture'
    old = J(d, 'old', time.strftime('%Y%m%d-%H%M%S')); moved = 0
    for fn in REVIEW_STEPS[what] + ('approved.txt', 'fails.txt', 'claude_review.json', 'claude_review.tries', 'claude_review.failed', 'mesh_check.json', 'needs_review.txt',
                                   'engine_tries.txt', 'node_fails.json', 'pictries.txt', 'mv.fails'):      # Nov 22 (audit K6): a Redo starts with fresh counters
        if os.path.isfile(J(d, fn)):
            os.makedirs(old, exist_ok=True); shutil.move(J(d, fn), J(old, fn)); moved += 1
    if note:
        with open(J(d, 'note.txt'), 'w', encoding='utf-8') as fh: fh.write(note)
    if what in ('picture', 'shape'):
        try: n = int(open(J(d, 'redo.txt')).read().split()[0])
        except (OSError, ValueError, IndexError): n = 0
        with open(J(d, 'redo.txt'), 'w') as fh: fh.write(str(n + 1))
    for fn in ('approved.txt', 'needs_review.txt'):
        if folder and os.path.isfile(J(folder, fn)): os.remove(J(folder, fn))
    CONCEPT_JOBS.pop(name, None); VIEW_JOBS.pop(name, None)
    log.append({'name': name, 'action': 'redo', 'what': what, 'note': note, 'at': time.strftime('%Y-%m-%d %H:%M')}); save_json(J(QUEUE, 'reviews.json'), log[-500:])
    label = {'picture': 'from a new picture', 'views': 'with new back and side views', 'shape': 'from a new 3D shape', 'build': 'with the current build tools'}[what]
    return {'message': '%s will be rebuilt %s on the queue\'s next pass%s.' % (name, label, ' (old files kept in its State\\old folder)' if moved else '')}
def review_note(d):
    try:
        with open(J(d, 'note.txt'), encoding='utf-8') as f: return ' '.join(f.read().split())[:400]
    except OSError: return ''

# ----------------------------------------------------------------------------- experiments the task runner can run while the cards are idle
BENCH_PROMPT = ('Write a detailed, 450-word scene for a game design document: a small friendly creature made from an old handheld '
                'games console wakes up in a dusty gas station at night and explores it. Describe what it sees, hears and does.')
def llama_ready(minutes=6):
    t0 = time.time()
    while time.time() - t0 < minutes * 60:
        try:
            if http_json(LLAMA + '/health', timeout=5).get('status') == 'ok': return True
        except Exception: pass
        time.sleep(4)
    return False
def llm_bench_once(max_tokens=600):
    t0 = time.time()
    r = http_json(LLAMA + '/v1/chat/completions', {'messages': [{'role': 'user', 'content': BENCH_PROMPT}], 'max_tokens': max_tokens, 'temperature': 0.7, 'stream': False}, timeout=900)
    tm = r.get('timings') or {}; u = r.get('usage') or {}
    n = tm.get('predicted_n') or u.get('completion_tokens') or 0
    return {'tok_s': round(tm.get('predicted_per_second') or (n / max(0.1, time.time() - t0)), 2), 'tokens': n,
            'prompt_tok_s': round(tm.get('prompt_per_second') or 0, 1), 'seconds': round(time.time() - t0, 1)}
def llm_bench(devices=('M40', 'both'), runs=2):
    """speed of the loaded chat model on the M40 alone and on both Teslas. Holds the Tesla switch; puts everything back."""
    prev = GPU['target']; prev_dev = CFG.get('llm_device'); GPU['hold'] = True; out = {'model': CFG.get('llm_model'), 'runs': [], 'setting_was': prev_dev}
    CFG['llm_device'] = 'auto'           # so the chat AI follows GPU['target'] during the test
    try:
        for dev in devices:
            if GPU['target'] != dev: gpu_switch(dev, 'speed test')
            if not llama_ready(): out['runs'].append({'device': dev, 'error': 'the chat AI did not come up'}); continue
            line = next((l for l in reversed(tail(J(PLOGS, 'panel.log'), 60).splitlines()) if 'chat AI:' in l), '')
            res = [llm_bench_once() for _ in range(runs)]
            out['runs'].append({'device': dev, 'cards': list(LIVE.get('llm_on') or []), 'start_line': line[16:], 'results': res,
                                'avg_tok_s': round(sum(x['tok_s'] for x in res) / len(res), 2)})
            plog('speed test %s: %s tok/s' % (dev, out['runs'][-1]['avg_tok_s']))
    finally:
        if GPU['target'] != prev: gpu_switch(prev, 'speed test finished')
        CFG['llm_device'] = prev_dev; save_json(CFG_FILE, CFG)
        GPU['hold'] = False
        if prev == 'M40' and not svc_running('comfy'): svc_start('comfy')
    return out
def local_try(name, what='views', keys=('back', 'left', 'right'), best=True, prompt_extra=''):
    """the views model on this PC drawing what Gemini would draw, saved in the job's State folder under local_try, for comparing.
    Never touches the job's real pictures."""
    name = re.sub(r'[^A-Za-z0-9_-]', '_', str(name or '')); d = J(QUEUE, 'State', name); outd = J(d, 'local_try'); os.makedirs(outd, exist_ok=True)
    if not viewpack_state()['ready']: raise RuntimeError('The views pack is not installed.')
    need_p40('local try for %s' % name)
    for _ in range(90):                      # ComfyUI may still be starting (after a Tesla switch, say)
        if port_open(8188): break
        time.sleep(2)
    else: raise RuntimeError('ComfyUI did not come up within 3 minutes.')
    os.makedirs(J(COMFY_DIR, 'input'), exist_ok=True); made = []; t00 = time.time()
    if what == 'concept':
        ref = next((J(d, f) for f in os.listdir(d) if f.startswith('concept.')), None)
        if not ref: raise RuntimeError('No concept art copied for %s yet.' % name)
        job = next((j for j in queue_jobs() if j['name'] == name), {}); st = style_get('buddies') or {}
        side = job.get('view') == 'side'
        src = 'lb_try_%s_concept.png' % name; to_png(ref, J(COMFY_DIR, 'input', src))
        pw, ph = png_size(J(COMFY_DIR, 'input', src)); k = (1024 * 1024 / float(pw * ph)) ** 0.5
        w, h = max(256, int(round(pw * k / 16)) * 16), max(256, int(round(ph * k / 16)) * 16)
        for i, view in enumerate(('seen from directly in front, facing the viewer',) if not side else ('a straight side profile',)):
            prompt = ('Redraw the creature as a smooth 3D cartoon character render, %s, full body, plain white background, no scenery, no frame, no text. '
                      'Keep its design and colours. What it is: %s. %s %s' % (view, job.get('desc', name), st.get('look', ''), prompt_extra))
            t0 = time.time(); cid = comfy_submit(wf_views(src, w, h, 'back', 4321 + i, 'try/%s_concept' % name, best, prompt))
            f = comfy_wait(cid, 120); shutil.copyfile(f, J(outd, 'front_local.png')); made.append({'file': 'front_local.png', 'minutes': round((time.time() - t0) / 60, 1)})
    else:
        front = J(d, 'cut.png')
        if not os.path.isfile(front): raise RuntimeError('No front picture (cut.png) for %s yet.' % name)
        src = 'lb_try_%s.png' % name; shutil.copyfile(front, J(COMFY_DIR, 'input', src))
        pw, ph = png_size(front); k = (1024 * 1024 / float(pw * ph)) ** 0.5
        w, h = max(256, int(round(pw * k / 16)) * 16), max(256, int(round(ph * k / 16)) * 16)
        for key in keys:
            t0 = time.time(); cid = comfy_submit(wf_views(src, w, h, key, 777, 'try/%s_%s' % (name, key), best))
            f = comfy_wait(cid, 240 if best else 90); shutil.copyfile(f, J(outd, key + '_local.png'))
            made.append({'file': key + '_local.png', 'minutes': round((time.time() - t0) / 60, 1)})
    plog('local try %s (%s): %s' % (name, what, ', '.join(m['file'] for m in made)))
    return {'folder': outd, 'made': made, 'minutes': round((time.time() - t00) / 60, 1)}

# ----------------------------------------------------------------------------- side views painted over a render of the real 3D shape
# For creatures whose side views the picture models get wrong (they turn the face towards the camera): Blender renders the
# finished shape from the side as plain grey clay, and the views model paints that render using the front picture for the
# colours. The camera cannot drift and no part can move, because the shape is already fixed.
PAINT_PROMPT = ('Picture 1 is an unpainted grey clay model of the creature in Picture 2, seen from its %s. '
                'Paint the clay model in Picture 1 with the colours, materials and smooth 3D cartoon render style of Picture 2. '
                'Keep the exact shape, outline, size, position and camera angle of Picture 1: do not turn the model, do not redraw it, '
                'do not add, remove or move any part. Nothing stays grey. Plain pure white background, no floor, no shadow, no text. %s')
PAINT_SIDE = {'left': 'left side', 'right': 'right side', 'back': 'back', 'front': 'front'}
def wf_paint(shape, ref, size, seed, prefix, best, prompt):
    wf = wf_views(shape, size, size, 'back', seed, prefix, best, prompt)
    wf["31"] = {"class_type": "LoadImage", "inputs": {"image": ref}}
    wf["32"] = {"class_type": "ImageScale", "inputs": {"image": ["31", 0], "upscale_method": "lanczos", "width": size, "height": size, "crop": "disabled"}}
    for n in ("5", "6"): wf[n]["inputs"]["image2"] = ["32", 0]
    return wf
def side_paint(name, keys=('left', 'right'), best=False, note='', apply=False, seed=0):
    """renders the job's clean.glb (in its State folder) from each side as clay, has the views model paint it from the front picture, and saves
    <key>_paint.png (+ the clay clay_<key>.png) in the State folder under local_try. apply=True also copies them in as the job's
    left.png / right.png and marks the asset for a rebuild."""
    name = re.sub(r'[^A-Za-z0-9_-]', '_', str(name or '')); d = J(QUEUE, 'State', name); outd = J(d, 'local_try'); os.makedirs(outd, exist_ok=True)
    keys = [k for k in keys if k in PAINT_SIDE]
    if not keys: raise RuntimeError('No views asked for (left, right, back or front).')
    shape, front = J(d, 'clean.glb'), J(d, 'cut.png')
    if not os.path.isfile(shape): raise RuntimeError('%s has no 3D shape yet (Queue\\State\\%s\\clean.glb): this needs the shape built first.' % (name, name))
    if not os.path.isfile(front): raise RuntimeError('No front picture (cut.png) for %s yet.' % name)
    if not viewpack_state()['ready']: raise RuntimeError('The views pack is not installed (Models page).')
    blender = find_blender()
    if not blender: raise RuntimeError('Blender was not found.')
    code, out = run_logged([blender, '-b', '--factory-startup', '--python-exit-code', '1', '--python', J(TOOLS, 'h3d_sideref.py'), '--',
                            shape, J(outd, 'clay'), ','.join(keys), '1024'], TOOLS, 1800)
    refs = {k: J(outd, 'clay_%s.png' % k) for k in keys}
    if code != 0 or not all(os.path.isfile(f) for f in refs.values()):
        raise RuntimeError('Blender could not render the shape: %s' % out[-600:])
    need_p40('side paint for %s' % name)
    for _ in range(90):
        if port_open(8188): break
        time.sleep(2)
    else: raise RuntimeError('ComfyUI did not come up within 3 minutes.')
    os.makedirs(J(COMFY_DIR, 'input'), exist_ok=True); made = []; t00 = time.time()
    ref = 'lb_paint_%s_front.png' % name; shutil.copyfile(front, J(COMFY_DIR, 'input', ref))
    for i, k in enumerate(keys):
        src = 'lb_paint_%s_%s.png' % (name, k); shutil.copyfile(refs[k], J(COMFY_DIR, 'input', src))
        t0 = time.time(); prompt = (PAINT_PROMPT % (PAINT_SIDE[k], note)).strip()
        cid = comfy_submit(wf_paint(src, ref, 1024, (seed or 5150) + i, 'paint/%s_%s' % (name, k), best, prompt))
        f = comfy_wait(cid, 240 if best else 90); shutil.copyfile(f, J(outd, k + '_paint.png')); usage_add('local', 'pictures')
        made.append({'file': k + '_paint.png', 'clay': 'clay_%s.png' % k, 'minutes': round((time.time() - t0) / 60, 1)})
        plog('side paint %s: saved %s_paint.png in %d min' % (name, k, round((time.time() - t0) / 60)))
    res = {'folder': outd, 'made': made, 'minutes': round((time.time() - t00) / 60, 1), 'applied': False}
    if apply:
        for k in keys:
            if k in ('left', 'right', 'back'): shutil.copyfile(J(outd, k + '_paint.png'), J(d, k + '.png'))
        for f in ('build.done',):
            try: os.remove(J(d, f))
            except OSError: pass
        res['applied'] = True
    return res


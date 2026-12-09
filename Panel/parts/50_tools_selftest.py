# ----------------------------------------------------------------------------- AI tools page: router scoreboard, workspace, tool calls, scorecards
WORK_DIR = J(ROOT, 'Workspace'); CALL_LOG = J(LOGS, 'tool-calls.jsonl'); SCORE_FILE = J(PANEL_DIR, 'scorecards.json')
def router_days(n=14):
    u = load_json(USAGE_FILE, {}); out = []
    for day in sorted(u)[-n:]:
        loc = (u.get(day) or {}).get('local') or {}
        if loc.get('kept_local') or loc.get('escalated') or loc.get('answered_free') or loc.get('answered_paid'):
            out.append({'day': day, 'kept': loc.get('kept_local', 0), 'escalated': loc.get('escalated', 0), 'free': loc.get('answered_free', 0),
                        'paid': loc.get('answered_paid', 0), 'light': loc.get('level_light', 0), 'medium': loc.get('level_medium', 0), 'hard': loc.get('level_hard', 0)})
    return out
def work_list():
    out = []
    if os.path.isdir(WORK_DIR):
        for r, ds, fs in os.walk(WORK_DIR):
            for f in fs:
                full = J(r, f)
                try: st = os.stat(full)
                except OSError: continue
                out.append({'path': os.path.relpath(full, WORK_DIR), 'kb': max(1, st.st_size // 1024), 'when': time.strftime('%Y-%m-%d %H:%M', time.localtime(st.st_mtime))})
    return sorted(out, key=lambda x: x['when'], reverse=True)[:300]
def work_path(rel):
    full = os.path.realpath(J(WORK_DIR, str(rel or '').lstrip('\\/')))
    if not inside(full, WORK_DIR) or not os.path.isfile(full): raise RuntimeError('No such file in the Workspace.')
    return full
def work_read(rel):
    full = work_path(rel)
    if os.path.getsize(full) > 300000: return {'text': '(too big to show here: open it from %s)' % full}
    with open(full, encoding='utf-8', errors='replace') as f: return {'text': f.read()}
def work_delete(rel):
    full = work_path(rel); os.remove(full); plog('workspace: deleted %s' % rel)
    return {'message': 'Deleted %s.' % rel}
def tool_calls(n=150):
    try:
        with open(CALL_LOG, encoding='utf-8', errors='replace') as f: lines = f.readlines()[-n:]
    except OSError: return []
    out = []
    for l in reversed(lines):
        try: out.append(json.loads(l))
        except ValueError: pass
    return out

SCORE_TESTS = [
    ('JSON', 'Reply with ONLY this JSON filled in, nothing else: {"name": "<a name for a 0.9 m venus flytrap creature>", "height_m": <its height as a number>}',
     lambda a: isinstance(find_json(a, '{').get('height_m'), (int, float))),
    ('Maths', 'What is 17 * 23? Answer with the number only.', lambda a: re.sub(r'[^0-9]', '', a.strip())[:3] == '391'),
    ('Follow a list rule', 'List exactly three prop names for a cyberpunk street, one per line, no numbers, no other text.',
     lambda a: len([l for l in a.strip().splitlines() if l.strip()]) == 3),
    ('Code', 'Write a Python function called add that returns the sum of two numbers. Put it in a code block.',
     lambda a: '```' in a and 'def add' in a),
    ('Pick the right tool', 'You can call these tools: queue_status(), rig_model(model), test_room(model), look_at_picture(path). '
     'Which ONE call puts the asset sticky_icky into the Unity test room? Answer only as JSON: {"tool": "...", "args": {...}}',
     lambda a: (lambda v: v.get('tool') == 'test_room' and 'sticky' in json.dumps(v.get('args', {})).lower())(find_json(a, '{'))),
    ('Pick a cluster tool (v34)', 'You can call these tools: cluster_status(), node_detail(name), queue_status(limit), services_status(), storage_status(), '
     'recent_log(which), usage_today(). Which ONE call tells you how hot the MSI laptop\'s graphics card is? Answer only as JSON: {"tool": "...", "args": {...}}',
     lambda a: (lambda v: v.get('tool') == 'node_detail' and 'msi' in json.dumps(v.get('args', {})).lower())(find_json(a, '{'))),
    ('Pick a log (v34)', 'You can call these tools: cluster_status(), queue_status(limit), recent_log(which: panel, queue or runner), usage_today(). '
     'The last asset build failed. Which ONE call shows why? Answer only as JSON: {"tool": "...", "args": {...}}',
     lambda a: (lambda v: v.get('tool') in ('recent_log', 'queue_status') and ('queue' in json.dumps(v.get('args', {})).lower() or v.get('tool') == 'queue_status'))(find_json(a, '{'))),
]
SCORE = {'running': False, 'model': '', 'done': 0, 'error': ''}
def scorecard_run():
    if SCORE['running']: raise RuntimeError('A scorecard run is already going.')
    if not svc_running('llama'): raise RuntimeError('The chat AI is not running (Services page).')
    model = CFG.get('llm_model') or (llm_models() or ['?'])[0]
    SCORE.update(running=True, model=model, done=0, error='')
    def work():
        res, t00 = [], time.time()
        try:
            for name, prompt, check in SCORE_TESTS:
                t0 = time.time()
                try: a = chat_once([{'role': 'user', 'content': prompt}], None, None, timeout=600, max_tokens=400); ok = bool(check(a))
                except Exception as e: a, ok = 'error: %s' % e, False
                res.append({'name': name, 'ok': ok, 'secs': round(time.time() - t0, 1), 'answer': a[:300]}); SCORE['done'] += 1
            cards = load_json(SCORE_FILE, {})
            cards[model] = {'at': time.strftime('%Y-%m-%d %H:%M'), 'passed': sum(r['ok'] for r in res), 'total': len(res),
                            'seconds': round(time.time() - t00, 1), 'tps': LIVE.get('tps'), 'on': '+'.join(LIVE.get('llm_on') or []), 'results': res}
            save_json(SCORE_FILE, cards); plog('scorecard %s: %d/%d' % (model, cards[model]['passed'], len(res)))
        except Exception as e: SCORE['error'] = str(e)
        finally: SCORE['running'] = False
    threading.Thread(target=work, daemon=True).start()
    return {'message': _sn('Testing %s with %d prompts. A few minutes on the ⟨CHAT⟩.') % (model, len(SCORE_TESTS))}
def aitools_state():
    return {'router': router_days(), 'workspace': work_list(), 'calls': tool_calls(), 'scorecards': {k: v for k, v in load_json(SCORE_FILE, {}).items() if not k.startswith('node|')}, 'score': dict(SCORE),
            'vision': vision_state(), 'switchyard': {'installed': bool(sy_exe()), 'up': svc_running('switchyard')}, 'model': CFG.get('llm_model', '')}

# ----------------------------------------------------------------------------- self-test: is every part still working?
ST = {'running': False, 'results': [], 'at': ''}
def selftest_run(deep=True):
    if ST['running']: raise RuntimeError('The self-test is already running.')
    ST.update(running=True, results=[], at=time.strftime('%Y-%m-%d %H:%M'))
    def add(name, ok, text): ST['results'].append({'name': name, 'ok': ok, 'text': text})
    def check(name, fn):
        try:
            r = fn(); add(name, r[0], r[1])
        except Exception as e: add(name, False, str(e)[:300])
    def drv():
        out = run([SMI, '--query-gpu=name,driver_version,memory.total', '--format=csv,noheader'], 20) if SMI else ''
        if DEMO: out = 'Tesla P40, 551.61, 24576 MiB\nTesla M40, 551.61, 12288 MiB\nNVIDIA GeForce GTX 1660 SUPER, 551.61, 6144 MiB'
        rows = [r.split(', ') for r in out.strip().splitlines() if r.strip()]
        if not rows: return False, 'nvidia-smi gave no answer: the NVIDIA driver is missing or broken.'
        ver = rows[0][1]; names = ', '.join(r[0] for r in rows)
        want = {(e.get('name'), e.get('index')) for e in (_role_entry(r) for r in ('pictures', 'chat', 'small')) if e}     # E2: the cards the roles were given
        pin = site('hub.driver') or ''                                  # optional: a driver version the owner keeps on purpose
        if len(rows) < len(want): return False, 'Only %d card(s) seen (%s), %d expected from the card roles. After a driver change, reinstall %s.' % (len(rows), names, len(want), pin or 'the NVIDIA driver')
        ok = not pin or ver.startswith(pin)
        return ok, 'Driver %s%s. Cards: %s' % (ver, '' if ok else ' (expected %s: Windows Update may have replaced it)' % pin, names)
    def chat():
        if not (svc_running('llama') or DEMO): return False, 'The chat AI is not running (Services page).'
        t0 = time.time(); ans = 'OK' if DEMO else chat_once([{'role': 'user', 'content': 'Reply with the single word OK.'}], None, None, timeout=180, max_tokens=8)
        return bool(ans.strip()), 'Answered "%s" in %.0f s with %s.' % (ans.strip()[:30], time.time() - t0, CFG.get('llm_model') or 'the default model')
    def comfy():
        if DEMO: return True, 'ComfyUI answers (demo).'
        if not port_open(8188):
            return (GPU.get('target') == 'both'), (_sn('ComfyUI is off because the chat AI is using both cards (normal).') if GPU.get('target') == 'both' else 'ComfyUI is not running (Services page).')
        info = http_json(COMFY + '/system_stats', timeout=10); dev = ', '.join(d.get('name', '')[:40] for d in info.get('devices', []))
        nodes = http_json(COMFY + '/object_info', timeout=30)
        need = ['EmptyLatentHunyuan3Dv2', 'VoxelToMesh', 'SaveGLB', 'ImageOnlyCheckpointLoader']
        miss = [n for n in need if n not in nodes]
        models = glob.glob(J(COMFY_DIR, 'models', 'diffusion_models', 'qwen_image*')) + glob.glob(J(COMFY_DIR, 'models', 'checkpoints', 'hunyuan_3d*'))
        return not miss and len(models) >= 2, 'Running on %s. %s Models found: %d.' % (dev or 'unknown card', ('Missing nodes: ' + ', '.join(miss) + '.') if miss else 'All 3D nodes present.', len(models))
    def blender():
        exe = find_blender()
        if DEMO: return True, 'Blender 4.x found (demo).'
        if not exe: return False, 'Blender is not installed where Local-Brain looks (Program Files\\Blender Foundation).'
        out = run([exe, '-b', '--factory-startup', '--python-expr', 'import bpy; print("BPYOK", bpy.app.version_string)'], 120)
        m = re.search(r'BPYOK (\S+)', out)
        return bool(m), ('Blender %s starts headless.' % m.group(1)) if m else 'Blender did not start headless.'
    def unity():
        exe = find_unity()
        if DEMO: return True, 'Unity 6000.6.8f1 found, licence file present (demo).'
        if not exe: return False, 'Unity is not installed through Unity Hub.'
        lic = [p for p in (r'C:\ProgramData\Unity\Unity_lic.ulf', J(os.environ.get('LOCALAPPDATA', ''), 'Unity', 'licenses')) if os.path.exists(p)]
        return bool(lic), 'Unity %s found. %s' % (os.path.basename(os.path.dirname(os.path.dirname(exe))), 'Licence present.' if lic else 'No licence found: open Unity Hub and add the free Personal licence.')
    def gem():
        if not hybrid(): return True, 'Not in Hybrid mode, so Gemini is not used (not a fault).'
        if DEMO: return True, 'Gemini answers (demo).'
        if not agy_path(): return False, 'The Antigravity CLI (agy) is not installed.'
        t0 = time.time(); text, _ = gemini_run('Reply with the single word OK. Do not run shell commands.')
        pics = 'pictures available' if gemini_pics_ready() else 'picture allowance used up for now'
        return 'ok' in text.lower(), 'Answered in %.0f s; %s.' % (time.time() - t0, pics)
    def bk():
        if not backup_target(): return False, 'No backup location set yet (Backups card).'
        r = backup_test(); st = load_json(BACKUP_STATUS, {})
        return True, r['message'] + (' Last backup %s.' % st['last'] if st.get('last') else ' No backup made yet.')
    def disk():
        bad, parts = False, []
        for drive in sorted({'C:\\', os.path.splitdrive(ROOT)[0] + '\\'} | set(site('storage.check_drives', []) or [])) if WIN else ('/',):     # E1: Windows' drive and the one Local-Brain is on
            if os.path.exists(drive):
                free = shutil.disk_usage(drive).free / 2**30; parts.append('%s %.0f GB free' % (drive[:2], free)); bad = bad or free < 20
        return not bad, ', '.join(parts) + ('. Under 20 GB free: make room before big downloads or long batches.' if bad else '.')
    def logs():
        t = tail(J(PLOGS, 'panel.log'), 400); errs = [l for l in t.splitlines() if re.search(r'failed|error|Traceback', l, re.I)]
        return len(errs) < 5, ('%d problem lines in the panel log recently%s' % (len(errs), (': last one "' + errs[-1].strip()[:140] + '"') if errs else '.'))
    def neurons():
        ns = node_list(); on = [n for n in ns if n['online']]
        if not NODE_DOOR['tcp']: return False, 'The node door (port %d) is not open: %s' % (NODE_PORT, NODE_DOOR['error'] or 'see panel.log')
        fw = node_fw_ok()
        return fw is not False, 'Node door open on port %d. %d of %d node(s) online%s.%s' % (NODE_PORT, len(on), len(ns), (': ' + ', '.join(n['name'] for n in on)) if on else '',
                                                                                          '' if fw is not False else ' No firewall rule yet: run Tools\\Install-NodeDoor.bat once (as admin).')
    try:
        for name, fn in (('NVIDIA driver and Teslas', drv), ('Neurons (other PCs)', neurons), ('Chat AI', chat), ('ComfyUI (pictures and 3D)', comfy), ('Blender', blender),
                         ('Unity', unity), ('Gemini', gem), ('Backup location', bk), ('Free disk space', disk), ('Recent errors', logs)):
            if not deep and name in ('Chat AI', 'Blender', 'Gemini'): continue
            check(name, fn)
        good = sum(1 for r in ST['results'] if r['ok'])
        plog('self-test: %d of %d fine' % (good, len(ST['results'])))
        save_json(J(PANEL_DIR, 'selftest.json'), {'at': ST['at'], 'results': ST['results']})
    finally:
        ST['running'] = False

# ----------------------------------------------------------------------------- queue assets from the chat
# "make 5 props for the bodega back room" in a chat -> the Make planner writes a list (review mode) and shows it in the
# chat; "queue it" (or yes / go ahead) queues it with the style picked on the Make page.
CHAT_MAKE_RE = re.compile(r'^\s*(?:please\s+|can you\s+|could you\s+)?(?:make|queue|build|create|generate)\b.{0,200}?\b(?:assets?|props?|creatures?|buddies|characters?|npcs?|3d models?|models? for)\b', re.I | re.S)
CHAT_YES_RE = re.compile(r'^\s*(?:yes|yep|yeah|sure|ok|okay|go ahead|do it|queue (?:it|them|those)|approve|sounds good)\b[\s.!]*$', re.I)
CHAT_MAKE = {}          # chat id -> Make job id waiting for "queue it"
def chat_st(out, text):
    """v31e: a live status line for the chat page ("Searching the web...", "Asking Neuron MSI..."). Only sent when the page
    asked for it (body status: true), as \x1e text \x1f, which the page shows above the answer and leaves out of the saved chat."""
    f = getattr(out, 'status', None)
    if f:
        try: f(str(text)[:160])
        except Exception: pass

# ----------------------------------------------------------------------------- v31f: .md files and handoffs from the chat
# "make a handoff for the Z440 chat", "write that up as a .md", "save this as a markdown file": the chat AI writes a clean
# Markdown file from the conversation (a handoff follows HANDOFF_GUIDE, so a model with NO memory of this chat can pick
# the work up), saves it in Handoff\ or Docs\, and the chat shows it with a download link.
DOC_RE = re.compile(r'(?:\b(?:make|write|create|draft|give|do|need|want|prep|prepare|build)\b.{0,60}?\bhand[ -]?offs?\b)'
                    r'|(?:^\s*(?:a\s+|the\s+)?hand[ -]?off\b)'
                    r'|(?:\b(?:make|write|create|draft|save|put|turn|export|give)\b.{0,80}?(?:\.md\b|\bmd (?:file|doc)|\bmarkdown (?:file|doc(?:ument)?)\b|\b(?:as|into|in|to) (?:an? )?(?:md|markdown)\b))', re.I | re.S)
HANDOFF_WORD = re.compile(r'\bhand[ -]?offs?\b', re.I)
DOC_DIRS = {'handoff': J(ROOT, 'Handoff'), 'doc': J(ROOT, 'Docs')}
for _d in DOC_DIRS.values(): os.makedirs(_d, exist_ok=True)
HANDOFF_GUIDE = _sn("""You are writing a HANDOFF: a Markdown file that another AI model will read with NO memory of this conversation.
It must let that model carry on the work alone. Write ONLY facts that appear in the conversation.
Never invent paths, device names, commands, results, numbers or things that were "confirmed" or "done".
If something is unknown, write "Unknown - ask ⟨OWNER⟩". "Done so far" lists only what the user said is already done;
if nothing was, write "Nothing yet". Status is "not started" unless the chat says otherwise.
⟨OWNER⟩'s PCs run Windows 10/11 unless the chat says otherwise: use PowerShell, Task Scheduler and Windows paths, not cron or Linux paths.
Plain, short sentences. No chatter before or after the file.

Use exactly this layout:

# Handoff: <short title>
**For:** <the model or chat it is for, e.g. "⟨THESTORE⟩ chat (Claude)" or "any model">
**From:** Local-Brain chat on ⟨THEHUB⟩, <date>
**Status:** <one line: done / in progress / blocked>

## Goal
What ⟨OWNER⟩ wants, in 1-3 sentences.

## Where things are
- PCs, drives, folders, files, ports, apps involved (exact paths and names from the chat).

## Done so far
- What already works or was already tried, with results.

## What to do next
1. Numbered steps, in order, each one concrete enough to act on.

## Rules
- Things the next model must NOT do or must ask about first (from the chat), plus: do not wipe drives, do not change apps or settings without asking.

## How to check it worked
- The command, page or file that proves each step is done.

## Report back
- Exactly what to paste back to ⟨OWNER⟩ or to this chat when finished.
""")
DOC_GUIDE = """Write a clean Markdown (.md) document of what the user asked for, from the conversation. Never invent paths, results or numbers;
write "Unknown" where the chat does not say.
Start with a single "# Title" line. Use ## headings, short paragraphs, - bullet lists, numbered steps for procedures and
fenced code blocks (```) for commands, code and paths. Only facts from the conversation; no chatter before or after the document."""
def doc_target(text):
    m = re.search(r'\bfor\s+(?:the\s+)?([A-Za-z0-9][\w .\-]{1,40}?)(?:[.,!?:;]|\s+(?:about|on|with|so|to|that|please|thanks)\b|$)', text or '', re.I)
    t = re.sub(r'(?i)\s+(please|thanks|thank you)$', '', m.group(1).strip()) if m else ''
    return '' if t.lower() in ('me', 'it', 'this', 'that', 'us', 'later', 'now') else t
def doc_clean(text):
    text = re.sub(r'(?is)<think>.*?</think>', '', text or '').strip()
    m = re.match(r'(?s)^```(?:markdown|md)?\s*\n(.*)\n```\s*$', text)
    return (m.group(1) if m else text).strip() + '\n'
def doc_name(md, kind):
    m = re.search(r'(?m)^#\s+(?:Handoff:\s*)?(.+)$', md)
    s = re.sub(r'[^A-Za-z0-9]+', '-', (m.group(1) if m else kind)).strip('-')[:50] or kind
    return '%s%s-%s.md' % ('HANDOFF-' if kind == 'handoff' else '', s, time.strftime('%Y%m%d-%H%M'))
def doc_check(md, source):
    """paths, drives, devices and IDs in the file that never appear in the chat: the writer may have made them up.
    (Commands are not flagged on their own - only the paths and IDs inside them.)"""
    src = (source or '').lower(); seen, odd = set(), []
    pats = (r'([A-Za-z]:\\[^\s`*,;)"\']*)', r'(/(?:dev|home|var|etc|usr|opt|mnt|tmp)/[^\s`*,;)"\']+)', r'\b([A-Z0-9]{6,12})\b')
    for k_, pat in enumerate(pats):
        for m in re.finditer(pat, md):
            t = m.group(1).strip().rstrip('.:\\')
            if k_ == 2 and not (re.search(r'\d', t) and re.search(r'[A-Z]', t)): continue
            k = t.lower()
            if k in seen or len(k) < 3: continue
            seen.add(k)
            if k not in src and k + '\\' not in src: odd.append(t)
    return odd[:15]

def doc_write(b, msgs, last, out):
    """True when the last message asked for a .md file or a handoff, and it has been written"""
    if not DOC_RE.search(last or '') or b.get('docs') is False: return False
    kind = 'handoff' if HANDOFF_WORD.search(last) else 'doc'
    target = doc_target(last) if kind == 'handoff' else ''
    convo = [m for m in msgs if m.get('role') in ('user', 'assistant')]
    sysm = '\n\n'.join(m['content'] for m in msgs if m.get('role') == 'system')
    guide = HANDOFF_GUIDE if kind == 'handoff' else DOC_GUIDE
    ask = [{'role': 'system', 'content': guide + ('\n\nBackground the user has saved:\n' + sysm[:6000] if sysm else '')}] + convo[-30:-1] + [
        {'role': 'user', 'content': '%s\n\nToday is %s.%s Write the file now.' % (last, time.strftime('%Y-%m-%d'),
                                    (' It is for: %s.' % target) if target else '')}]
    chat_st(out, 'Writing the %s%s' % ('handoff' if kind == 'handoff' else '.md file', (' for ' + target) if target else ''))
    md, who = '', ''
    try:
        if b.get('kind') == 'openai':
            pr, c = provider(b.get('preset'))
            if not c.get('key') or not c.get('model'): raise RuntimeError('that service has no key or model picked yet')
            md, who = chat_once(ask, pr, c, timeout=300, max_tokens=4000), pr['name']
        elif b.get('kind') == 'node':
            pid = str(b.get('preset') or ''); nid = b.get('node') or pid[5:].rsplit(':', 1)[0]
            md, name, _nid, model = node_chat_once(ask, nid=nid, max_tokens=4000, timeout=600); who = 'Neuron %s (%s)' % (name, model.split('/')[-1])
        else:
            try: md, who = chat_once(ask, None, None, timeout=900, max_tokens=4000), 'Minerva'
            except RuntimeError as e:
                if not chat_nodes_ready(): raise
                chat_st(out, 'Minerva is not running: asking a Neuron node')
                md, name, _nid, model = node_chat_once(ask, max_tokens=4000, timeout=600); who = 'Neuron %s (%s)' % (name, model.split('/')[-1])
    except RuntimeError as e:
        out('[Could not write the %s: %s]' % ('handoff' if kind == 'handoff' else 'file', e)); return True
    md = doc_clean(md)
    chat_st(out, 'Checking the file against the chat')
    # only this chat's own messages count as proof: past-chat snippets in the background can hold an older AI's guesses
    odd = doc_check(md, '\n'.join(m.get('content', '') for m in convo) + '\n' + time.strftime('%Y-%m-%d'))
    if odd:
        md += ('\n## Check before using\nThese were not in the chat, so the writer may have guessed them. '
               'Confirm or fix them before acting:\n' + ''.join('- `%s`\n' % x for x in odd))
    if len(md) < 40: out('[The AI gave an empty file, so nothing was saved. Try again or pick another model.]'); return True
    chat_st(out, 'Saving the file')
    fn = doc_name(md, kind); path = J(DOC_DIRS[kind], fn)
    with open(path, 'w', encoding='utf-8') as f: f.write(md)
    plog('Docs: %s wrote %s (%d characters)' % (who, path, len(md)))
    out(md + '\n\n[Saved as %s - written by %s.]\n\x1edoc:%s/%s\x1f' % (path, who, kind, fn) if getattr(out, 'status', None) else
        md + '\n\n[Saved as %s - written by %s.]' % (path, who))
    return True

STUDIO_RE = re.compile(r'\b(sound|sounds|sfx|noise|foley|music|song|songs|beat|beats|instrumental|track|tune|jingle|video|videos|clip|animation|footage)\b', re.I)
def chat_make(b, last, out):
    """True when this message was a make request (or a yes to one) and has been answered"""
    cid = b.get('chat_id') or 'new'
    if cid not in CHAT_MAKE and 'new' in CHAT_MAKE: CHAT_MAKE[cid] = CHAT_MAKE.pop('new')     # the chat got its id after the first answer
    pending = MAKE_JOBS.get(CHAT_MAKE.get(cid, ''))
    if pending and pending['status'] == 'review' and CHAT_YES_RE.match(last or ''):
        chat_st(out, 'Adding the assets to the queue')
        threading.Thread(target=make_queue, args=(pending, pending['say']), daemon=True).start()
        CHAT_MAKE.pop(cid, None)
        out('Queued %d asset%s in the %s style. The Asset queue page shows their progress.' % (len(pending['plan']), '' if len(pending['plan']) == 1 else 's', pending.get('style_name') or 'default'))
        return True
    if not CHAT_MAKE_RE.match(last or '') or not b.get('queue_ok', True): return False
    if STUDIO_RE.search(last or ''): return False        # v44: sounds, music and video go to the Studio (the chat AI's "make" tool), not the 3D asset planner
    job = make_start({'text': last, 'style': b.get('style') or '', 'review': True})
    chat_st(out, 'Planning the asset list with %s' % ('Gemini Pro' if CFG.get('mode') == 'hybrid' else 'the planner'))
    out('Planning that with %s… ' % ('Gemini Pro' if CFG.get('mode') == 'hybrid' else 'the planner'))
    t0 = time.time()
    while MAKE_JOBS[job['id']]['status'] == 'planning' and time.time() - t0 < 900: time.sleep(2)
    j = MAKE_JOBS[job['id']]
    if j['status'] != 'review': out('\n\nThe plan did not work out: %s' % (j.get('error') or j['status'])); return True
    CHAT_MAKE[cid] = j['id']
    out('\n\nHere is the list (style: %s):\n\n' % (j.get('style_name') or 'none picked on the Make page'))
    for it in j['plan']: out('- %s (%s, %s m, set %s): %s\n' % (it['name'], it['type'], it['height_m'], it['set'], it['desc']))
    out('\nSay "queue it" to add these to the asset queue, or ask for a different list.')
    return True


# ----------------------------------------------------------------------------- v34: context size, recall from this chat, pinned notes, transcripts
_CTX = {'at': 0.0, 'n': None}
def llm_ctx():
    """the chat AI's context per conversation, in tokens, as the running chat program reports it (16384 if unknown)"""
    if DEMO: return CFG.get('ctx_demo', 32768)
    if _CTX['n'] and time.time() - _CTX['at'] < 60: return _CTX['n']
    n = None
    try:
        p = http_json(LLAMA + '/props', timeout=3)
        n = ((p.get('default_generation_settings') or {}).get('n_ctx')) or p.get('n_ctx')
    except Exception: pass
    n = int(n) if n else (LIVE.get('ctx') or 16384)
    _CTX.update(at=time.time(), n=n)
    return n
def keep_chars(ctx_tokens):
    """about 45% of the context for the newest messages (the rest is for the background, tools and the answer); 3.8 characters a token"""
    return int(max(8192, ctx_tokens) * 0.45 * 3.8)
def msgs_index(ms):
    """a word index over one conversation's messages, one passage per question and its answer (like chat_index)"""
    chunks, df, i = [], {}, 0
    while i < len(ms):
        piece = str(ms[i].get('content') or ''); who = ms[i].get('role'); n = i + 1
        if who == 'user' and i + 1 < len(ms) and ms[i + 1].get('role') == 'assistant':
            piece = 'User: ' + piece + '\nAssistant: ' + str(ms[i + 1].get('content') or ''); i += 2
        else:
            piece = ('User: ' if who == 'user' else 'Assistant: ') + piece; i += 1
        for k in range(0, max(1, len(piece)), 2000):       # long messages split so one passage never eats the budget
            part = piece[k:k + 2000]
            ws = lib_words(part); tf = {}
            for w in ws: tf[w] = tf.get(w, 0) + 1
            for w in tf: df[w] = df.get(w, 0) + 1
            chunks.append({'n': n, 'text': part, 'tf': tf, 'len': max(1, len(ws))})
    return {'chunks': chunks, 'df': df, 'avg': sum(c['len'] for c in chunks) / max(1, len(chunks))}
def recall_context(older, query, budget=4000):
    hits = bm25_top(msgs_index(older), query, k=5, budget=budget, min_score=1.0)
    if not hits: return ''
    hits.sort(key=lambda h: h[1]['n'])
    return ('Earlier in this conversation (word for word; these messages are older than what you can see below):\n\n' +
            '\n\n'.join('[message %d]\n%s' % (ch['n'], ch['text']) for sc, ch in hits))
def notes_merge(old, new, cap=40):
    seen, out = set(), []
    for x in list(old or []) + list(new or []):
        x = ' '.join(str(x).split())[:240]
        k = re.sub(r'[^a-z0-9]', '', x.lower())
        if x and k not in seen: seen.add(k); out.append(x)
    return out[-cap:]
TRANS_DIR = J(CHAT_DIR, 'Transcripts'); os.makedirs(TRANS_DIR, exist_ok=True)      # The owner's; trans_dir() picks the workspace's (v38)
def transcript_append(c, msgs):
    """appends the messages not yet written to the chat's readable .md transcript (never rewrites it)"""
    try:
        fn = c.get('transcript')
        if not fn:
            title = re.sub(r'[^A-Za-z0-9 _-]', '', c.get('title') or 'Chat').strip()[:50] or 'Chat'
            fn = '%s %s (%s).md' % (str(c.get('created') or time.strftime('%Y-%m-%d'))[:10], title, c['id'][-6:])
            c['transcript'] = fn; c['transcript_n'] = 0
            with open(J(trans_dir(), fn), 'a', encoding='utf-8') as f:
                f.write('# %s\n\nChat %s, started %s. Written by Local-Brain as the chat goes; every message, nothing left out.\n\n' % (c.get('title') or 'Chat', c['id'], c.get('created', '')))
        start = int(c.get('transcript_n') or 0)
        if len(msgs) <= start: return
        with open(J(trans_dir(), fn), 'a', encoding='utf-8') as f:
            for m in msgs[start:]:
                f.write('**%s** (%s)\n\n%s\n\n---\n\n' % (user_name() if m['role'] == 'user' else 'AI', time.strftime('%Y-%m-%d %H:%M'), m['content']))
        c['transcript_n'] = len(msgs)
    except Exception as e: plog('chat transcript failed: %r' % e)

# ----------------------------------------------------------------------------- v34b: model swaps (what is loading where, and for which job)
# Every time a model is loaded, unloaded or moved between cards (the chat AI, the vision checker, ComfyUI, a Tesla
# switch, the asset queue moving ComfyUI between its picture and 3D models, a Neuron loading a model) it is shown in
# the swap bar under the top strip and on the Services page, and written to panel.log and Logs\panel\swaps.log.
SWAPS = {'now': {}, 'log': []}
SWAP_LOCK = threading.Lock()
SWAP_WHY = {}                 # service -> (why, when): set just before svc_start / svc_stop so the entry says what it is for
SWAP_FILE = J(PLOGS, 'swaps.log')
def swap_why(name, why): SWAP_WHY[name] = (str(why or '')[:160], time.time())
def swap_reason(name, default):
    w = SWAP_WHY.pop(name, None)
    return w[0] if w and w[0] and time.time() - w[1] < 900 else default
def _swap_write(line):
    plog(line)
    try:
        with open(SWAP_FILE, 'a', encoding='utf-8') as f: f.write('%s  %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), line))
    except OSError: pass
def swap_begin(what, why, where='Dell'):
    sid = 's%d%03d' % (time.time() * 1000, random.randint(0, 999))
    e = {'id': sid, 'what': str(what)[:160], 'why': str(why or '')[:160], 'where': where, 'start': time.time(), 'at': time.strftime('%H:%M:%S')}
    with SWAP_LOCK: SWAPS['now'][sid] = e
    _swap_write('model swap started on %s: %s - for %s' % (where, e['what'], e['why'] or 'no reason given'))
    return sid
def swap_end(sid, result='done'):
    with SWAP_LOCK: e = SWAPS['now'].pop(sid, None)
    if not e: return
    e = dict(e, secs=int(time.time() - e['start']), result=result, end=time.strftime('%H:%M:%S'))
    with SWAP_LOCK: SWAPS['log'].insert(0, e); del SWAPS['log'][40:]
    _swap_write('model swap %s on %s after %d s: %s - for %s' % ('finished' if result == 'done' else result, e['where'], e['secs'], e['what'], e['why'] or 'no reason given'))
def swap_event(what, why, where='Dell'):
    """something that happens at once (an unload): one entry, no waiting"""
    e = {'id': 'e%d' % (time.time() * 1000), 'what': str(what)[:160], 'why': str(why or '')[:160], 'where': where, 'start': time.time(),
         'at': time.strftime('%H:%M:%S'), 'end': time.strftime('%H:%M:%S'), 'secs': 0, 'result': 'done'}
    with SWAP_LOCK: SWAPS['log'].insert(0, e); del SWAPS['log'][40:]
    _swap_write('model swap on %s: %s - for %s' % (where, e['what'], e['why'] or 'no reason given'))
def swap_state():
    with SWAP_LOCK:
        now_l = [dict(e, secs=int(time.time() - e['start'])) for e in SWAPS['now'].values()]
        return {'now': sorted(now_l, key=lambda e: e['start']), 'recent': [dict(e) for e in SWAPS['log'][:15]]}
def _swap_service_what(name):
    if name == 'llama':
        cards = '+'.join(LIVE.get('llm_on') or []) or 'system RAM'
        return 'Chat AI: loading %s on %s (context %s)' % (CFG.get('llm_model') or 'the default model', cards, LIVE.get('ctx') or '?')
    if name == 'vision': return _sn('Vision checker: loading Qwen3-VL on the ⟨SMALL⟩')
    if name == 'comfy': return _sn('ComfyUI: starting on the ⟨PIC⟩ (pictures and 3D)')
    return ''
def _swap_ready(name):
    try:
        if name == 'llama': return http_json(LLAMA + '/health', timeout=3).get('status') == 'ok'
        if name == 'vision': return http_json('http://127.0.0.1:%d/health' % VISION_PORT, timeout=3).get('status') == 'ok'
        if name == 'comfy': return port_open(8188)
    except Exception: return False
    return True
def swap_service_started(name):
    """called by svc_start right after it starts llama / vision / comfy: the entry stays open until the model answers"""
    what = _swap_service_what(name)
    if not what: return
    sid = swap_begin(what, swap_reason(name, 'started from the panel'))
    def wait():
        t0 = time.time()
        while time.time() - t0 < 900:
            p = PROCS.get(name)
            if p is not None and p.poll() is not None: return swap_end(sid, 'failed (the program stopped)')
            if _swap_ready(name): return swap_end(sid)
            time.sleep(3)
        swap_end(sid, 'timed out')
    threading.Thread(target=wait, daemon=True).start()
def swap_service_stopping(name):
    if name not in ('llama', 'vision', 'comfy'): return
    try: up = svc_running(name)
    except Exception: up = False
    if not up: return
    what = {'llama': 'Chat AI: unloading %s from %s' % (CFG.get('llm_model') or 'its model', '+'.join(LIVE.get('llm_on') or []) or 'the cards'),
            'vision': _sn('Vision checker: unloading from the ⟨SMALL⟩'), 'comfy': _sn('ComfyUI: stopping (the ⟨PIC⟩ is freed)')}[name]
    swap_event(what, swap_reason(name, 'stopped from the panel'))
STEP_MODEL = {'picture': 'Qwen-Image (pictures)', 'cut': 'BiRefNet (cut-outs)', 'views': 'Qwen-Image-Edit (back and side views)', 'shape': 'Hunyuan3D 2.1 (3D shapes)'}
_SWAP_SEEN = {'queue_model': None, 'roles': {}}
def swap_loop():
    """watches what nobody tells the panel about directly: the asset queue changing ComfyUI's model, Neurons loading models"""
    while True:
        time.sleep(4)
        try:
            q = None if DEMO else queue_now()
            m = STEP_MODEL.get((q or {}).get('step'))
            if m and m != _SWAP_SEEN['queue_model']:
                if _SWAP_SEEN['queue_model'] is not None:
                    swap_event(_sn('ComfyUI on the ⟨PIC⟩: %s replaces %s') % (m, _SWAP_SEEN['queue_model']), 'the asset queue: %s (%s step)' % (q['name'], q['step']))
                _SWAP_SEEN['queue_model'] = m
            seen = _SWAP_SEEN['roles']
            for nid, live in list(NODES.items()):
                if time.time() - live.get('t', 0) > NODE_OFFLINE_S: continue
                b = live.get('beat') or {}
                for r in b.get('roles') or []:
                    key = '%s|%s' % (nid, r.get('role')); st = str(r.get('state') or '').lower()
                    prev = seen.get(key)
                    loading = 'load' in st
                    if loading and not (prev or {}).get('sid'):
                        model = ((r.get('models') or [''])[0]) if isinstance(r.get('models'), list) else ''
                        seen[key] = {'sid': swap_begin('%s: loading %s' % (r.get('engine') or 'model', model or 'a model'), 'its %s role' % r.get('role'), node_label(nid))}
                    elif not loading and (prev or {}).get('sid'):
                        swap_end(prev['sid'], 'done' if st in ('ready', 'busy', 'on', 'idle', 'up') else st or 'done'); seen[key] = {}
                    elif key not in seen: seen[key] = {}
        except Exception as e:
            plog('swap watch failed: %r' % e)

# ----------------------------------------------------------------------------- v34b: picture self-check (a second model checks every picture against what was asked)
# After a picture is made on the Pictures page, or drawn for the asset queue, another model looks at it next to the
# prompt (and the reference picture when there is one) and says whether it shows what was asked. Local first (the vision
# checker on the GTX 1660), then the free online check (Google AI Studio) in Free/Hybrid mode. In Hybrid mode a "no"
# goes to Gemini Pro for a second opinion before anything is redrawn, so a small model can't throw away a good picture.
CFG.setdefault('picture_selfcheck', True)       # check pictures against their prompt
CFG.setdefault('picture_redos', 1)              # Pictures page: how many times a picture that fails is drawn again
PIC_MATCH_Q = ('You check AI-made pictures. The picture was made from this request:\n"%s"\n%s'
           'Answer ONLY with JSON: {"score": 1-10 (how well the picture shows what was asked: 10 = everything, 5 = the main subject but '
           'important details wrong or missing, 1 = something else entirely), "missing": ["each thing asked for that is not in the picture"], '
           '"wrong": ["each thing in the picture that contradicts the request: wrong colour, wrong count, wrong kind of thing"], '
           '%s"notes": "the most important problem in one short sentence, or empty"}')
MATCH_PASS = 6
def _match_question(prompt, ref):
    refbit = ('The FIRST picture is the reference; the SECOND is the one to check. It must show the same subject (same design, '
              'colours and parts) as the reference.\n' if ref else '')
    return PIC_MATCH_Q % (str(prompt)[:900].replace('"', "'"), refbit, '"matches_reference": true/false, ' if ref else '')
def _match_verdict(v, by, seconds):
    try: score = int(round(float(v.get('score'))))
    except (TypeError, ValueError): score = None
    if score is None: return None
    miss = [str(x)[:80] for x in (v.get('missing') or []) if str(x).strip()][:6]
    wrong = [str(x)[:80] for x in (v.get('wrong') or []) if str(x).strip()][:6]
    ref_ok = v.get('matches_reference')
    ok = score >= MATCH_PASS and ref_ok is not False
    return {'checked': True, 'ok': ok, 'score': score, 'missing': miss, 'wrong': wrong, 'matches_reference': ref_ok,
            'notes': str(v.get('notes') or '')[:200], 'by': by, 'seconds': round(seconds, 1)}
def match_local(path, prompt, ref=None):
    if not vision_files(): raise RuntimeError('the vision checker is not installed')
    t0 = time.time()
    a = vision_ask(path, _match_question(prompt, ref), 400, extra=[ref] if ref else None)['answer']
    v = find_json(a, '{')
    r = _match_verdict(v, _sn('Qwen3-VL on the ⟨SMALL⟩ (local)'), time.time() - t0) if isinstance(v, dict) else None
    if not r: raise RuntimeError('the vision checker\'s answer could not be read: ' + a[:120])
    return r
def match_online(path, prompt, ref=None):
    if not CFG.get('online'): raise RuntimeError('offline mode')
    pr, c = vision_provider()
    if not pr: raise RuntimeError('no key saved for the picture-check service')
    def img(p):
        with open(p, 'rb') as f: return {'type': 'image_url', 'image_url': {'url': 'data:%s;base64,%s' % ('image/jpeg' if p.lower().endswith(('.jpg', '.jpeg')) else 'image/png', base64.b64encode(f.read()).decode())}}
    content = ([img(ref)] if ref else []) + [img(path), {'type': 'text', 'text': _match_question(prompt, ref)}]
    t0 = time.time(); model = CFG.get('vision_model') or c.get('model')
    ans = chat_once([{'role': 'user', 'content': content}], pr, dict(c, model=model), timeout=120, max_tokens=500)
    v = find_json(ans, '{')
    r = _match_verdict(v, '%s (free online)' % model, time.time() - t0) if isinstance(v, dict) else None
    if not r: raise RuntimeError('the online check\'s answer could not be read')
    usage_add(pr['id'], 'picture_checks')
    return r
def match_gemini_pro(path, prompt, ref=None):
    q = ('Look at the picture %s%s. %s' % (path, (' and compare it with the reference picture %s' % ref) if ref else '', _match_question(prompt, ref)))
    t0 = time.time(); v = gemini_json(q, '{', 4)
    r = _match_verdict(v, 'Gemini Pro (second opinion)', time.time() - t0) if isinstance(v, dict) else None
    if not r: raise RuntimeError('Gemini Pro\'s answer could not be read')
    usage_add('gemini', 'picture_checks')
    return r
def picture_match(path, prompt, ref=None):
    """does this picture show what the prompt (and reference) asked for? Never raises: a check that can't run comes
    back as checked=False, and whoever asked carries on as before."""
    if not CFG.get('picture_selfcheck', True): return {'checked': False, 'why': 'the picture self-check is switched off'}
    if not prompt or not path or not os.path.isfile(path): return {'checked': False, 'why': 'no prompt or no picture'}
    if ref and not (inside(ref, ROOT) and os.path.isfile(ref)): ref = None
    tried, first = [], None
    for name, fn in (('local', match_local), ('online', match_online)):
        try: first = fn(path, prompt, ref); break
        except Exception as e: tried.append('%s: %s' % (name, str(e)[:100]))
    if not first: return {'checked': False, 'why': '; '.join(tried)}
    if not first['ok'] and CFG.get('mode') == 'hybrid' and gemini_ready() and CFG.get('gemini_check', True):
        try:
            second = match_gemini_pro(path, prompt, ref)
            second['first'] = {k: first[k] for k in ('by', 'score', 'missing', 'wrong', 'notes')}
            return second
        except Exception as e: first['second_opinion'] = 'Gemini Pro could not check it: %s' % str(e)[:120]
    return first
def match_text(r):
    """one line for logs and the page"""
    if not r or not r.get('checked'): return 'not checked (%s)' % ((r or {}).get('why') or 'no reason')
    bits = ['%d/10' % r['score'], 'passed' if r['ok'] else 'FAILED']
    if r.get('missing'): bits.append('missing: ' + ', '.join(r['missing']))
    if r.get('wrong'): bits.append('wrong: ' + ', '.join(r['wrong']))
    if r.get('matches_reference') is False: bits.append('does not match the reference')
    return '%s - %s' % (r['by'], '; '.join(bits))
def match_fix_prompt(prompt, r):
    """the prompt for a redraw: the original, plus what the check said was missing or wrong"""
    add = []
    if r.get('missing'): add.append('It must clearly show: ' + ', '.join(r['missing']) + '.')
    if r.get('wrong'): add.append('Avoid: ' + ', '.join(r['wrong']) + '.')
    return (prompt + ' ' + ' '.join(add)).strip()
def comfy_file_copy(url, dest):
    """saves a ComfyUI result (an /api/comfyview?... address) inside C:\\LocalAI so the checkers can read it"""
    q = url.split('?', 1)[1] if '?' in url else ''
    with urllib.request.urlopen(COMFY + '/view?' + q, timeout=30) as r: data = r.read()
    with open(dest, 'wb') as f: f.write(data)
    return dest
def img_selfcheck(job):
    """runs after a Pictures-page job has its pictures: check, and redraw (up to picture_redos times) when it fails"""
    try:
        files = [f for f in job['files'] if '_cut' not in f] or job['files']
        f0 = files[0]
        if f0.startswith('/api/file?path='): path = urllib.parse.unquote(f0.split('=', 1)[1])
        elif f0.startswith('/api/comfyview?'): path = comfy_file_copy(f0, J(POUT, 'check-%s-%d.png' % (job['id'], job.get('tries', 0))))
        else: path = ''
        ref = (job.get('body') or {}).get('reference') or None
        r = picture_match(path, job['prompt'], ref)
        r['text'] = match_text(r); r['try'] = job.get('tries', 0) + 1
        job.setdefault('checks', []).append(r)
        plog('picture check %s (try %d): %s' % (job['id'], r['try'], r['text']))
        if r.get('checked') and not r['ok'] and job.get('tries', 0) < int(CFG.get('picture_redos', 1)) and not job.get('cancelled'):
            job['rejected'] = job.get('rejected', []) + job['files']
            job['tries'] = job.get('tries', 0) + 1
            body = dict(job['body'], prompt=match_fix_prompt(job['prompt'], r), seed=0)
            job['fixed_prompt'] = body['prompt']
            old_files = job['files']; job.update(files=[], checked_files=None)
            try: img_start(body, redo_of=job)          # same job: the page keeps polling it and sees the redraw
            except Exception as e:
                job.update(status='done', files=old_files, checked_files=old_files, check_note='could not redraw: %s' % str(e)[:200])
            return
        job['status'] = 'done'
    except Exception as e:
        plog('picture check %s failed: %r' % (job.get('id'), e))
        job.setdefault('checks', []).append({'checked': False, 'why': str(e)[:200], 'text': 'not checked (%s)' % str(e)[:120]})
        job['status'] = 'done'

# ----------------------------------------------------------------------------- restart the panel itself (loads updates)
BOOT = str(int(time.time()))
CHAT_LIVE = [0]          # v45: chat answers being written right now
def busy_jobs():
    """v45: work inside this panel that a restart would cut off (the asset queue, ComfyUI and the chat AI are separate programs and keep running)"""
    b = []
    if MAKE['running']: b.append('%d Studio job%s' % (len(MAKE['running']), '' if len(MAKE['running']) == 1 else 's'))
    if TRANS.get('running'): b.append('a transcript')
    if AGENT.get('running'): b.append('an agent task')
    if EDIT_WAIT: b.append('a picture redraw on a node')
    if NIGHT.get('busy'): b.append('the night shift (%s)' % str(NIGHT['busy'])[:40])
    if CHAT_LIVE[0] > 0: b.append('%d chat answer%s' % (CHAT_LIVE[0], '' if CHAT_LIVE[0] == 1 else 's'))
    b += runner_busy_list()                                 # Nov 23: runner lanes - a restart waits for every lane
    try:                                                    # audit A10: these are inside the panel too
        if BK.get('running'): b.append('a backup (%s)' % (BK.get('step') or 'zipping'))
        if globals().get('DISPATCH', {}).get('running'): b.append('the dispatch test')
        if globals().get('UPDATE', {}).get('busy'): b.append('an update (%s)' % str(UPDATE['busy'])[:40])
    except Exception: pass
    return b + ext_busy()                                   # E3: plugins' and lb_extras' own jobs
RESTART_WAIT = {'since': 0, 'for': ''}
def restart_when_idle(max_wait=1800):
    """v45: restarts once nothing inside the panel is mid-job (at most max_wait seconds of waiting, then it restarts anyway)"""
    if RESTART_WAIT['since']: return 'A restart is already waiting for: %s.' % (RESTART_WAIT['for'] or 'nothing')
    def go():
        t0 = time.time(); RESTART_WAIT['since'] = t0; said = ''
        try:
            while time.time() - t0 < max_wait:
                b = busy_jobs()
                if not b: break
                RESTART_WAIT['for'] = ', '.join(b)
                if RESTART_WAIT['for'] != said: plog('restart waits for: %s' % RESTART_WAIT['for']); said = RESTART_WAIT['for']
                time.sleep(5)
            else: plog('restart: waited %d min, restarting anyway (%s)' % (max_wait // 60, RESTART_WAIT['for']))
        finally: RESTART_WAIT.update(since=0, **{'for': ''})
        restart_self(1.0)
    threading.Thread(target=go, daemon=True).start()
    b = busy_jobs()
    return 'Restarting when %s %s done.' % (', '.join(b), 'is' if len(b) == 1 else 'are') if b else 'Restarting now.'
def restart_self(delay=1.0):
    """starts a fresh copy of the panel (through Start-Panel.ps1, so the AI programs are left as they are) and quits"""
    if DEMO: return 'Demo: would restart.'
    # audit A15 (Nov 23): every part must compile BEFORE this copy quits - a half-saved or broken part used to leave the hub down
    # with nothing to start it again. Refused restarts keep this copy running and say which file is broken.
    bad = []
    pd = J(HERE, 'parts')
    for f in sorted(os.listdir(pd)) if os.path.isdir(pd) else []:
        if not f.endswith('.py'): continue
        try:
            with open(J(pd, f), encoding='utf-8') as fh: compile(fh.read(), J(pd, f), 'exec')
        except (SyntaxError, ValueError, UnicodeDecodeError, OSError) as e: bad.append('%s (%s)' % (f, str(e)[:120]))
    if bad:
        plog('RESTART REFUSED - these parts do not compile, so Local-Brain keeps running as it is: %s' % '; '.join(bad))
        return 'Not restarted: %s does not compile (see panel.log). Fix it, then restart again.' % bad[0].split(' ')[0]
    # the new copy is started straight from this Python (no PowerShell in between) and waits for the port to free up
    exe = sys.executable
    if exe.lower().endswith('python.exe') and os.path.isfile(exe[:-10] + 'pythonw.exe'): exe = exe[:-10] + 'pythonw.exe'
    args = [exe, os.path.abspath(__file__), '--restarted'] + [a for a in sys.argv[1:] if a not in ('--restarted',)]
    kw = dict(cwd=HERE, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    if WIN:
        try: subprocess.Popen(args, creationflags=0x00000008 | 0x00000200 | 0x01000000, **kw)      # detached, own group, out of any job
        except OSError: subprocess.Popen(args, creationflags=0x00000008 | 0x00000200, **kw)
    else: subprocess.Popen(args, start_new_session=True, **kw)
    plog('restarting the panel')
    threading.Timer(delay, lambda: os._exit(0)).start()
    return 'Restarting Local-Brain. The window reconnects by itself in about 10 seconds.'

# ----------------------------------------------------------------------------- task runner: approved build tools, run on request
# Claude (in the cloud) can read and write files here but cannot run programs. It drops a small request file in
# Claude-Tasks\in and this runner carries it out - but ONLY these tools, and only on files inside C:\LocalAI.
TASK_IN, TASK_OUT = J(ROOT, 'Claude-Tasks', 'in'), J(ROOT, 'Claude-Tasks', 'out')
for d in (TASK_IN, J(TASK_IN, 'done'), TASK_OUT): os.makedirs(d, exist_ok=True)
BLENDER_TOOLS = ('h3d_clean.py', 'h3d_gamemesh.py', 'h3d_voxelize.py', 'h3d_rig.py', 'h3d_rig_creature.py', 'h3d_texmesh.py', 'h3d_render.py', 'h3d_sideref.py', 'h3d_rig_limbs.py')
RUNNER = {'busy': '', 'last': ''}
# Nov 23 runner lanes (the owner's rule): ONE runner per PC - the Dell's own work in the hub lane, node_run / node_admin /
# node_files in the lane of the PC they target - so jobs for different PCs run side by side and jobs for the same PC
# keep their order. Only tasks that can't interfere run right away next to anything ('free'): status reads, Neuron file
# reads/lists/searches, and a node_run the chat marks "shared": true with a timeout of 60 s or less (log/chunk reads).
# CFG runner_lanes = false puts it back to the single runner.
RUNNER_LOCK = threading.Lock()
RUNNER_LANES = {}                    # lane -> {'busy': text, 'since': t, 'last': text}
RUNNER_TAKEN = set()                 # request files a lane has picked up (never run twice)
RUNNER_FREE_MAX = 4                  # free tasks at once
# Dec 8 (the owner: "if a pc can only do one at a time limit it to 1 but if it can do 2 or 3 at a time add that info into the
# runner"): Unity builds get extra slots on a PC. The PC's own lane 'pc:<NAME>' is slot 1, 'pc:<NAME>#u2' / '#u3' are slots
# 2 and 3; each holds one job. How many a PC has: runner_unity_slots (cores, RAM, free disk from its Glia capability check;
# CFG runner_unity_slots = {"<PC>": n, "*": n} overrides; unknown PC = 1; the hub = 1). Rules: two builds of the SAME project
# never run together (Unity locks the folder; a project on a UNC path or a CFG runner_shared_drives letter is locked
# cluster-wide), any other job still takes the whole PC, and a waiting job that needs the whole PC stops later Unity builds
# from starting ahead of it. With 1 slot everything is exactly as before.
RUNNER_UNITY_MAX = 3                 # Unity builds at once on one PC, at the very most
RUNNER_UNITY = {}                    # running request tag -> its Unity project key ('' = Unity, project unknown; None = not Unity)
# Dec 8 (per-part bookings, the owner: "don't let chats hold an entire PC, just parts of it"): a node_run for another PC may say
# which parts of that PC it uses: "uses": ["cpu"], ["3060"], ["unity", "igpu"] (part names as on the Callosum board, with or
# without "<pc>:"). Such a job shares the PC with other jobs whose parts it does not need: cpu has runner_cpu_shares (default 2)
# shares, unity the PC's Unity slots, every other part 1. A job without "uses" takes the whole PC, exactly as before; a Unity
# build without "uses" counts as using the unity part only (the Unity slots above). A job that names its parts also waits
# while a chat holds one of them live on the Callosum board (the request's own "chat" does not count). At most
# RUNNER_UNITY_MAX jobs at once on one PC.
RUNNER_PARTS = {}                    # running request tag -> (parts, Unity key): parts None = the whole PC
RUNNER_WAIT = {}                     # waiting request tag -> why (a part job blocked by a chat's hold), for the status
RUNNER_PART_RE = re.compile(r'^[a-z0-9._-]{1,24}$')
RUNNER_UNITY_RE = re.compile(r'(?i)unity(\.exe)?\b')
RUNNER_PROJ_RE = re.compile(r'''(?i)-projectPath\s+("[^"]+"|'[^']+'|\S+)''')
# audit A9 (Nov 27): more pure reads join the free lane, so they never wait behind an hour-long Blender / node_run / backup
# in the hub lane. Long jobs stay where they were: one at a time per PC lane.
RUNNER_FREE_TOOLS = ('node_status', 'agent_status', 'download_status', 'power_sweep_status', 'websearch', 'claude_code_status', 'runner_status',
                     'cards_made', 'pc_status', 'callosum', 'handoffs')
RUNNER_READ_ONLY = {'vision': lambda r: r.get('action') == 'state', 'inventory': lambda r: r.get('action') != 'scan',
                    'model_watch': lambda r: r.get('action') != 'scan', 'make': lambda r: not r.get('action'),
                    'transcripts': lambda r: not r.get('action'),
                    'blendjob': lambda r: r.get('action') == 'state' or not r.get('jobs'), 'blendhelp': lambda r: str(r.get('action') or 'state') == 'state',
                    'cards': lambda r: 'job' not in r and 'chat_card' not in r, 'triposg': lambda r: str(r.get('action') or 'state') == 'state',
                    'shape3d': lambda r: str(r.get('action') or 'state') == 'state', 'pchelp': lambda r: str(r.get('action') or 'status') == 'status'}
RUNNER_NODE_TOOLS = ('node_run', 'node_admin', 'node_files')
def runner_hub_lane(): return 'pc:' + (socket.gethostname() or 'HUB').upper()
def runner_lane(req):
    """'free' = can't interfere, runs at once; 'pc:<NAME>' = that PC's line (the hub's own work: the hub's name)"""
    if not isinstance(req, dict): return runner_hub_lane()
    tool = req.get('tool')
    if tool in RUNNER_FREE_TOOLS: return 'free'
    if tool in RUNNER_READ_ONLY and RUNNER_READ_ONLY[tool](req): return 'free'
    if tool in RUNNER_NODE_TOOLS:
        if tool == 'node_run' and node_is_hub(req.get('node')): return runner_hub_lane()      # Nov 27: the hub's own scripts, never free
        if tool == 'node_files' and str(req.get('op') or '') in ('read', 'list', 'search'): return 'free'
        try: t = int(req.get('timeout') or 120)
        except (TypeError, ValueError): t = 120
        if tool == 'node_run' and req.get('shared') is True and t <= 60: return 'free'
        try: return 'pc:' + admin_pc(req.get('node'))
        except Exception: return 'pc:' + str(req.get('node') or '?').upper()
    return runner_hub_lane()
def runner_unity_key(pc, path):
    """one name for a Unity project folder: '<PC>|c:\\path' on a PC's own drive, the bare path (locked cluster-wide) on a UNC
    path or a shared drive letter, '' when it is not a full path"""
    import ntpath
    p = str(path or '').strip().strip('"\'').strip().replace('/', '\\')
    if not p or '$' in p or '%' in p: return ''
    p = ntpath.normpath(p).rstrip('\\').casefold()
    if p.startswith('\\\\'): return p
    if not re.match(r'[a-z]:', p): return ''
    shared = CFG.get('runner_shared_drives') or []
    if isinstance(shared, str): shared = [shared]
    if p[0] in [str(d).strip().casefold()[:1] for d in shared if str(d).strip()]: return p
    return '%s|%s' % (str(pc or '').upper(), p)
def runner_unity_info(req, lane=None):
    """None = not a Unity build (takes the whole PC, as always); '' = a Unity build whose project is not known (also the whole
    PC); else the project key. Only a node_run for another PC: "unity_project": "<path>" says it outright, "unity_project":
    false switches it off, else the script is read for Unity ... -projectPath <path>."""
    if not isinstance(req, dict) or req.get('tool') != 'node_run' or node_is_hub(req.get('node')): return None
    lane = str(lane or runner_lane(req)).split('#')[0]                # callers holding RUNNER_LOCK pass the lane (runner_lane may take NODE_LOCK)
    if not lane.startswith('pc:') or lane == runner_hub_lane(): return None
    pc = lane[3:]; up = req.get('unity_project')
    if up is False: return None
    if isinstance(up, str): return runner_unity_key(pc, up)
    script = str(req.get('script') or '')
    found = RUNNER_PROJ_RE.findall(script) if RUNNER_UNITY_RE.search(script) else []
    if not found: return '' if up is True else None
    keys = set()
    for tok in found:
        tok = tok.strip().strip('"\'').strip() if tok[:1] in '"\'' else tok.strip().rstrip(';')
        m = re.match(r'\$\{?(\w+)\}?$', tok)
        if m:                                                        # -projectPath $proj: one plain $proj = '...' line, or unknown
            var = re.escape(m.group(1))
            sets = len(re.findall(r'(?i)\$' + var + r'\s*=(?!=)', script))
            lit = re.findall(r'(?i)\$' + var + r'''\s*=\s*(?:"([^"\r\n]*)"|'([^'\r\n]*)')\s*(?:;|\r?\n|$)''', script)
            if sets != 1 or len(lit) != 1: return ''
            tok = lit[0][0] or lit[0][1]
        k = runner_unity_key(pc, tok)
        if not k: return ''
        keys.add(k)
    return keys.pop() if len(keys) == 1 else ''                      # two different projects in one script: unknown
def runner_unity_slots(pc):
    """(how many Unity builds this PC runs at once, why): the smallest of RAM (4 GB for Windows, 8 GB a build), CPU (3 cores /
    6 threads a build) and free disk (15 GB a build), between 1 and 3. Unknown = 1."""
    pc = str(pc or '').upper()
    if pc.startswith('PC:'): pc = pc[3:]
    if 'pc:' + pc == runner_hub_lane(): return 1, 'the hub: always 1'
    ov = CFG.get('runner_unity_slots')
    if isinstance(ov, dict):
        hit = [v for k, v in ov.items() if str(k).upper() == pc] or [v for k, v in ov.items() if str(k) == '*']
        try:
            if hit and not isinstance(hit[0], bool): return max(1, min(RUNNER_UNITY_MAX, int(hit[0]))), 'set in the config (runner_unity_slots)'
        except (TypeError, ValueError): pass
    caps = (globals().get('GL') or {}).get('caps') or {}
    try: c = caps.get(pc) or next((v for k, v in list(caps.items()) if str(k).upper() == pc), None) or {}
    except Exception: c = {}
    num = lambda k: c.get(k) if isinstance(c, dict) and isinstance(c.get(k), (int, float)) and not isinstance(c.get(k), bool) else None
    cores, threads, ram, free = num('cores'), num('threads'), num('ram_gb'), num('free_gb')
    if None in (cores, threads, ram, free): return 1, 'no capability check yet' if not c else 'capability check incomplete'
    by = {'RAM': int(ram + 1 - 4) // 8, 'CPU': min(int(cores) // 3, int(threads) // 6), 'disk': int(free) // 15}
    n = max(1, min(RUNNER_UNITY_MAX, min(by.values())))
    low = min(by.values())
    return n, ('%d GB RAM, %d cores / %d threads, %d GB free' % (ram, cores, threads, free)) + (
        '' if low >= RUNNER_UNITY_MAX else ': held back by ' + ' and '.join(k for k, v in by.items() if v == low))
def runner_uses(req):
    """Dec 8: the parts a node_run for another PC says it uses (a frozenset of part names), or None = not said: the whole PC"""
    if not isinstance(req, dict) or req.get('tool') != 'node_run' or node_is_hub(req.get('node')): return None
    u = req.get('uses')
    if isinstance(u, str): u = [x for x in re.split(r'[\s,]+', u) if x]
    if not isinstance(u, list) or not u: return None
    out = set()
    for x in u:
        x = str(x or '').strip().lower()
        x = re.sub(r'#[1-9]$', '', x.split(':', 1)[1] if ':' in x else x)
        if not RUNNER_PART_RE.match(x): return None                 # "*", "all", junk: the whole PC
        out.add(x)
    return frozenset(out) or None
def runner_part_cap(pc, part):
    """how many jobs may use this part of a PC at once (Unity: the PC's Unity slots)"""
    if part == 'unity': return runner_unity_slots(pc)[0]
    if part == 'cpu':
        try: return max(1, min(RUNNER_UNITY_MAX, int(CFG.get('runner_cpu_shares', 2))))
        except (TypeError, ValueError): return 2
    return 1
def runner_job_parts(req, lane=None):
    """(parts, Unity key) of a request: parts None = it needs the whole PC. A Unity build without "uses" = {'unity'} (when its
    project is known); with "uses" its parts plus unity; a Unity build whose project is not known always takes the whole PC."""
    key = runner_unity_info(req, lane)
    uses = runner_uses(req)
    if uses is None: return (frozenset(['unity']) if key else None), key
    if key is not None or 'unity' in uses:
        if not key: return None, key
        uses = uses | {'unity'}
    return uses, key
def runner_lane_parts(lane):
    """(parts, Unity key) of the job running in a lane (RUNNER_LOCK held by the caller); an unreadable request = the whole PC"""
    st = RUNNER_LANES.get(lane) or {}
    if not st.get('busy'): return None, None
    tag = st.get('tag') or str(st['busy']).rsplit(' (', 1)[0]
    if tag in RUNNER_PARTS: return RUNNER_PARTS[tag]
    req = load_json(J(RUNNER_DIR_RUN, tag + '.json'), None)
    if not isinstance(req, dict): return None, None
    try: got = runner_job_parts(req, lane)
    except Exception: got = (None, None)
    RUNNER_PARTS[tag] = got
    return got
def runner_parts_now():
    """{PC: [parts of each running job that named them, ...]} for the Callosum board (lb-runner)"""
    out = {}
    with RUNNER_LOCK:
        for k, v in sorted(RUNNER_LANES.items()):
            if not k.startswith('pc:') or not v.get('busy') or k.split('#')[0] == runner_hub_lane(): continue
            try: parts, _ = runner_lane_parts(k)
            except Exception: continue
            if parts: out.setdefault(k[3:].split('#')[0], []).append(sorted(parts))
    return out
def runner_pc_lanes(pc):
    """every lane of one PC: its own lane (Unity slot 1) and the extra Unity slots"""
    pc = str(pc or '')
    base = 'pc:' + (pc[3:] if pc[:3].lower() == 'pc:' else pc).split('#')[0].upper()
    return [base] + ['%s#u%d' % (base, i) for i in range(2, RUNNER_UNITY_MAX + 1)]
def runner_pc_busy(pc):
    """what runs on this PC right now, every slot: [{'lane', 'busy', 'since', 'tag'}] (empty = idle)"""
    with RUNNER_LOCK:
        return [{'lane': l, 'busy': st['busy'], 'since': st.get('since') or 0, 'tag': st.get('tag') or ''}
                for l in runner_pc_lanes(pc) for st in [RUNNER_LANES.get(l) or {}] if st.get('busy')]
def runner_lane_job(lane):
    """(tag, Unity info) of the job in a lane, read from its request in in\\running\\ (RUNNER_LOCK held by the caller). A request
    that can't be read counts as "needs the whole PC"."""
    st = RUNNER_LANES.get(lane) or {}
    if not st.get('busy'): return '', None
    tag = st.get('tag') or str(st['busy']).rsplit(' (', 1)[0]
    if tag in RUNNER_UNITY: return tag, RUNNER_UNITY[tag]
    req = load_json(J(RUNNER_DIR_RUN, tag + '.json'), None)
    if not isinstance(req, dict): return tag, None                   # gone or unreadable: not remembered, it may be mid-move
    try: info = runner_unity_info(req, lane)
    except Exception: info = None
    RUNNER_UNITY[tag] = info
    return tag, info
def runner_admit(req, lane, held, held_proj):
    """the lane a request for a PC may start in now, or None = it waits (RUNNER_LOCK held by the caller). held = PCs where a job
    waits for the whole PC (nothing later starts there in this pass); held_proj = (PC, project) a build waits for.
    Dec 8: a job that names its parts ("uses") shares the PC with jobs that use other parts (runner_job_parts)."""
    base = lane
    if base in held: return None
    pc = base[3:]; lanes = runner_pc_lanes(pc)
    busy = [l for l in lanes if (RUNNER_LANES.get(l) or {}).get('busy')]
    hub = base == runner_hub_lane()
    try: declared = not hub and runner_uses(req) is not None
    except Exception: declared = False
    try: parts, key = runner_job_parts(req, base)
    except Exception: parts, key = None, None
    n = 1 if hub or not key else runner_unity_slots(pc)[0]
    if hub or not parts or (not declared and n <= 1):                # needs the whole PC: every slot idle (1 slot = the old rule)
        if busy: held.add(base); return None
        return base
    running = [runner_lane_parts(l)[0] for l in busy]
    if any(not p for p in running): held.add(base); return None     # a whole-PC job runs there
    for part in sorted(parts):
        if sum(1 for q in running if part in q) >= runner_part_cap(pc, part):
            if not declared: held.add(base)                          # a Unity build without "uses": the PC is full for builds
            return None
    if key:
        if (base, key) in held_proj: return None
        for l, st in RUNNER_LANES.items():                           # the same project already builds (a shared one: on any PC)
            if l.startswith('pc:') and st.get('busy') and runner_lane_parts(l)[1] == key: held_proj.add((base, key)); return None
    tag = str((req or {}).get('_tag') or '')
    if declared:                                                     # a chat's live hold on one of these parts (not the asker's own)
        chk = globals().get('cb_part_blocker')
        why = ''
        if chk:
            for part in sorted(parts):
                try: why = chk(pc, part, str(req.get('chat') or req.get('by') or ''), sum(1 for q in running if part in q), runner_part_cap(pc, part))
                except Exception: why = ''
                if why: break
        if why:
            if tag: RUNNER_WAIT[tag] = why
            return None
        if tag: RUNNER_WAIT.pop(tag, None)
    first = next((l for l in lanes[:n] if l not in busy), None)
    if first or not declared and not any(q != frozenset(['unity']) for q in running): return first
    return next((l for l in lanes if l not in busy), None)            # part jobs may use any of the PC's lanes
def runner_mark(lane, tag, tool):
    with RUNNER_LOCK:
        st = RUNNER_LANES.setdefault(lane, {'busy': '', 'since': 0, 'last': ''})
        txt = '%s (%s)' % (tag, tool)
        if lane == 'free': st.setdefault('jobs', {})[tag] = txt; st['busy'] = ', '.join(st['jobs'].values())
        else: st['busy'] = txt; st['tag'] = tag
        st['since'] = time.time()
        RUNNER['busy'] = '; '.join('%s: %s' % (k[3:] if k.startswith('pc:') else k, v['busy']) for k, v in RUNNER_LANES.items() if v['busy'])
def runner_unmark(lane, tag, last):
    with RUNNER_LOCK:
        st = RUNNER_LANES.setdefault(lane, {'busy': '', 'since': 0, 'last': ''})
        if lane == 'free': st.setdefault('jobs', {}).pop(tag, None); st['busy'] = ', '.join(st['jobs'].values())
        else:
            if st.get('tag', tag) == tag: RUNNER_UNITY.pop(tag, None); RUNNER_PARTS.pop(tag, None)
            st['busy'] = ''; st['tag'] = ''
        st['last'] = last
        RUNNER['busy'] = '; '.join('%s: %s' % (k[3:] if k.startswith('pc:') else k, v['busy']) for k, v in RUNNER_LANES.items() if v['busy'])
        RUNNER['last'] = last
def runner_busy_list():
    with RUNNER_LOCK:
        return ['runner %s: %s' % (k[3:] if k.startswith('pc:') else k, v['busy']) for k, v in RUNNER_LANES.items() if v['busy']]
def runner_state():
    with RUNNER_LOCK:
        out = {'lanes_on': bool(CFG.get('runner_lanes', True)), 'busy': RUNNER['busy'], 'last': RUNNER['last'],
               'lanes': [{'lane': k[3:] if k.startswith('pc:') else k, 'busy': v['busy'], 'secs': round(time.time() - v['since']) if v['busy'] else 0, 'last': v['last']}
                         for k, v in sorted(RUNNER_LANES.items())]}
        run = {}                                                     # Dec 8: Unity builds running now, by PC
        for k, v in sorted(RUNNER_LANES.items()):
            if not k.startswith('pc:') or not v.get('busy'): continue
            try: tag, info = runner_lane_job(k)
            except Exception: continue
            if info is not None: run.setdefault(k[3:].split('#')[0], []).append({'tag': tag, 'project': info, 'lane': k[3:]})
    try: pcs = {str(k).upper() for k, c in list(((globals().get('GL') or {}).get('caps') or {}).items()) if isinstance(c, dict) and c.get('cores')}
    except Exception: pcs = set()
    out['unity'] = {}
    for pc in sorted(pcs | set(run)):
        try: n, why = runner_unity_slots(pc)
        except Exception as e: n, why = 1, 'error: %s' % str(e)[:80]
        out['unity'][pc] = {'slots': n, 'why': why, 'running': run.get(pc, [])}
    with RUNNER_LOCK:                                                # Dec 8: jobs that named their parts and wait for a chat's hold
        for t in [t for t in RUNNER_WAIT if not os.path.isfile(J(TASK_IN, t + '.json'))]: RUNNER_WAIT.pop(t, None)
        out['waiting_parts'] = dict(RUNNER_WAIT)
    return out
def rlog(msg):
    line = '%s  %s' % (time.strftime('%m-%d %H:%M:%S'), msg)
    try:
        with open(J(PLOGS, 'runner.log'), 'a', encoding='utf-8') as f: f.write(line + '\n')
    except OSError: pass

def find_blender():
    c = glob.glob(J(os.environ.get('ProgramFiles', r'C:\Program Files'), 'Blender Foundation', '*', 'blender.exe'))
    return sorted(c)[-1] if c else None
def find_unity():
    c = glob.glob(J(os.environ.get('ProgramFiles', r'C:\Program Files'), 'Unity', 'Hub', 'Editor', '*', 'Editor', 'Unity.exe'))
    return sorted(c)[-1] if c else None
def safe_args(args):
    out = []
    for a in args:
        a = str(a)
        if re.search(r'[\\/]|^[A-Za-z]:', a) and not inside(a, ROOT): raise RuntimeError('Path outside %s is not allowed: %s' % (ROOT, a))
        if '"' in a or '\n' in a: raise RuntimeError('Odd characters in an argument.')
        out.append(a)
    return out
def run_logged(args, cwd, timeout):
    r = subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout,
                       creationflags=(NOWIN | 0x4000) if WIN else 0, stdin=subprocess.DEVNULL)      # 0x4000 = below-normal priority: other work on the PC comes first
    return r.returncode, ((r.stdout or '') + (r.stderr or ''))

UNITY_CS = r"""// LocalAICheck.cs - written by the LocalAI panel. Imports one model as a Humanoid character and reports what Unity makes of it.
using System; using System.IO; using System.Linq; using System.Text; using UnityEditor; using UnityEditor.SceneManagement; using UnityEngine;
public static class LocalAICheck {
    static string Arg(string name) { var a = Environment.GetCommandLineArgs(); int i = Array.IndexOf(a, name); return i >= 0 && i + 1 < a.Length ? a[i + 1] : null; }
    static string Q(string s) { return "\"" + (s ?? "").Replace("\\", "\\\\").Replace("\"", "'").Replace("\n", " ").Replace("\r", "") + "\""; }
    public static void Run() {
        string asset = Arg("-checkAsset"), report = Arg("-checkReport"), shot = Arg("-checkShot");
        var sb = new StringBuilder("{"); int code = 0;
        try {
            AssetDatabase.Refresh();
            var imp = AssetImporter.GetAtPath(asset) as ModelImporter;
            if (imp == null) throw new Exception("Unity did not import " + asset + " as a model.");
            string texDir = Path.GetDirectoryName(asset).Replace("\\", "/") + "/Textures";
            Directory.CreateDirectory(texDir);
            bool extracted = imp.ExtractTextures(texDir);
            AssetDatabase.Refresh();
            imp.animationType = ModelImporterAnimationType.Human;
            imp.avatarSetup = ModelImporterAvatarSetup.CreateFromThisModel;
            imp.SaveAndReimport();
            var avatar = AssetDatabase.LoadAllAssetsAtPath(asset).OfType<Avatar>().FirstOrDefault();
            var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(asset);
            EditorSceneManager.NewScene(NewSceneSetup.DefaultGameObjects, NewSceneMode.Single);
            var go = (GameObject)UnityEngine.Object.Instantiate(prefab);
            var rends = go.GetComponentsInChildren<Renderer>();
            var b = rends.Length > 0 ? rends[0].bounds : new Bounds(); foreach (var r in rends) b.Encapsulate(r.bounds);
            var smr = go.GetComponentsInChildren<SkinnedMeshRenderer>();
            // a skinned renderer's own bounds are padded; measure the real surface instead
            bool first = true;
            foreach (var s in smr) {
                var baked = new Mesh(); s.BakeMesh(baked, true);
                var m4 = s.transform.localToWorldMatrix;      // BakeMesh(.., true) gives points in the renderer's own scaled space (an FBX from Blender carries a x100 scale)
                foreach (var v in baked.vertices) { var w = m4.MultiplyPoint3x4(v); if (first) { b = new Bounds(w, Vector3.zero); first = false; } else b.Encapsulate(w); }
            }
            var mats = rends.SelectMany(r => r.sharedMaterials).Where(m => m != null).ToArray();
            int verts = go.GetComponentsInChildren<MeshFilter>().Sum(m => m.sharedMesh ? m.sharedMesh.vertexCount : 0) + smr.Sum(s => s.sharedMesh ? s.sharedMesh.vertexCount : 0);
            sb.Append("\"ok\":true,\"unity\":" + Q(Application.unityVersion));
            sb.Append(",\"avatar_found\":" + (avatar != null ? "true" : "false"));
            sb.Append(",\"avatar_valid\":" + (avatar != null && avatar.isValid ? "true" : "false"));
            sb.Append(",\"avatar_humanoid\":" + (avatar != null && avatar.isHuman ? "true" : "false"));
            sb.Append(",\"height_m\":" + b.size.y.ToString("0.###", System.Globalization.CultureInfo.InvariantCulture));
            sb.Append(",\"width_m\":" + b.size.x.ToString("0.###", System.Globalization.CultureInfo.InvariantCulture));
            sb.Append(",\"feet_y\":" + b.min.y.ToString("0.###", System.Globalization.CultureInfo.InvariantCulture));
            sb.Append(",\"skinned_meshes\":" + smr.Length + ",\"bones\":" + (smr.Length > 0 ? smr[0].bones.Length : 0) + ",\"vertices\":" + verts);
            sb.Append(",\"materials\":" + mats.Length + ",\"materials_with_texture\":" + mats.Count(m => m.mainTexture != null) + ",\"textures_extracted\":" + (extracted ? "true" : "false"));
            if (!string.IsNullOrEmpty(shot)) {
                var camGo = new GameObject("CheckCam"); var cam = camGo.AddComponent<Camera>();
                cam.orthographic = true; cam.orthographicSize = Mathf.Max(b.size.y, b.size.x) * 0.56f; cam.clearFlags = CameraClearFlags.SolidColor; cam.backgroundColor = Color.white;
                var sun = GameObject.Find("Directional Light");
                RenderSettings.ambientMode = UnityEngine.Rendering.AmbientMode.Flat; RenderSettings.ambientLight = new Color(0.55f, 0.55f, 0.55f);
                var tex = new Texture2D(1536, 768, TextureFormat.RGB24, false);
                for (int i = 0; i < 2; i++) {
                    Vector3 dir = i == 0 ? Vector3.forward : Vector3.back;
                    cam.transform.position = b.center + dir * (b.size.magnitude * 2 + 1); cam.transform.LookAt(b.center);
                    if (sun != null) { sun.transform.rotation = cam.transform.rotation * Quaternion.Euler(25f, 20f, 0f); var li = sun.GetComponent<Light>(); if (li != null) li.intensity = 0.8f; }
                    cam.nearClipPlane = 0.01f; cam.farClipPlane = b.size.magnitude * 6 + 10;
                    cam.rect = new Rect(0, 0, 1, 1); cam.aspect = 1f;
                    var half = new RenderTexture(768, 768, 24); cam.targetTexture = half; cam.Render();
                    RenderTexture.active = half; tex.ReadPixels(new Rect(0, 0, 768, 768), i * 768, 0); RenderTexture.active = null; cam.targetTexture = null;
                }
                tex.Apply(); File.WriteAllBytes(shot, tex.EncodeToPNG());
                sb.Append(",\"screenshot\":" + Q(shot));
            }
        } catch (Exception e) { sb.Append((sb.Length > 1 ? "," : "") + "\"ok\":false,\"error\":" + Q(e.GetType().Name + ": " + e.Message)); code = 1; }
        sb.Append("}");
        try { File.WriteAllText(report, sb.ToString()); } catch (Exception) { }
        EditorApplication.Exit(code);
    }
}
"""

def unity_check(fbx, tag):
    if not inside(fbx, ROOT) or not os.path.isfile(fbx) or not fbx.lower().endswith('.fbx'): raise RuntimeError('Give an .fbx file inside %s.' % ROOT)
    unity = find_unity()
    if not unity: raise RuntimeError('Unity was not found under Program Files\\Unity\\Hub\\Editor.')
    proj = J(ROOT, 'UnityCheck'); log = J(PLOGS, 'unity-%s.log' % tag); notes = []
    if not os.path.isdir(J(proj, 'Assets')):
        rlog('creating the Unity test project (first time only, several minutes)')
        code, out = run_logged([unity, '-batchmode', '-quit', '-createProject', proj, '-logFile', J(PLOGS, 'unity-create.log')], ROOT, 1800)
        if not os.path.isdir(J(proj, 'Assets')): raise RuntimeError('Unity could not create the test project (exit %s). See Logs\\panel\\unity-create.log - it may need you to sign in to Unity Hub once.' % code)
        notes.append('created the test project')
    os.makedirs(J(proj, 'Assets', 'Editor'), exist_ok=True)
    with open(J(proj, 'Assets', 'Editor', 'LocalAICheck.cs'), 'w', encoding='utf-8') as f: f.write(UNITY_CS)
    inc = J(proj, 'Assets', 'Incoming'); shutil.rmtree(inc, ignore_errors=True); os.makedirs(inc)
    name = re.sub(r'[^A-Za-z0-9_-]', '_', os.path.splitext(os.path.basename(fbx))[0]) + '.fbx'
    shutil.copyfile(fbx, J(inc, name))
    report, shot = J(TASK_OUT, tag + '-unity.json'), J(TASK_OUT, tag + '-unity.png')
    for f in (report, shot):
        if os.path.exists(f): os.remove(f)
    code, out = run_logged([unity, '-batchmode', '-projectPath', proj, '-executeMethod', 'LocalAICheck.Run', '-checkAsset', 'Assets/Incoming/' + name,
                            '-checkReport', report, '-checkShot', shot, '-logFile', log], ROOT, 1800)
    rep = load_json(report, None)
    if rep is None:
        errs = [l for l in tail(log, 400).splitlines() if 'error' in l.lower()][-8:]
        raise RuntimeError('Unity ran (exit %s) but wrote no report. Last errors in its log: %s' % (code, ' | '.join(errs) or 'none found'))
    rep['notes'] = notes; rep['unity_log'] = log
    return rep

def unity_testscene(fbx, tag):
    """builds C:\\LocalAI\\UnityTest: a scene with a floor and the character set up to walk around (scripts come from
    Tools\\Unity, so Claude can improve them without a panel restart). The user opens it with Open-Character-Test.bat."""
    if not inside(fbx, ROOT) or not os.path.isfile(fbx) or not fbx.lower().endswith('.fbx'): raise RuntimeError('Give an .fbx file inside %s.' % ROOT)
    unity = find_unity()
    if not unity: raise RuntimeError('Unity was not found under Program Files\\Unity\\Hub\\Editor.')
    src = J(TOOLS, 'Unity')
    if not os.path.isfile(J(src, 'Editor', 'LocalAITestScene.cs')): raise RuntimeError('The test-scene scripts are missing from %s.' % src)
    proj = J(ROOT, 'UnityTest'); log = J(PLOGS, 'unity-%s.log' % tag); notes = []
    if os.path.isfile(J(proj, 'Temp', 'UnityLockfile')):
        try: os.remove(J(proj, 'Temp', 'UnityLockfile'))
        except OSError: raise RuntimeError('The test project is open in Unity. Close that Unity window and ask again.')
    if not os.path.isdir(J(proj, 'Assets')):
        rlog('creating the Unity walk-test project (first time only, several minutes)')
        code, out = run_logged([unity, '-batchmode', '-quit', '-createProject', proj, '-logFile', J(PLOGS, 'unity-create-test.log')], ROOT, 1800)
        if not os.path.isdir(J(proj, 'Assets')): raise RuntimeError('Unity could not create the project (exit %s). See Logs\\panel\\unity-create-test.log.' % code)
        notes.append('created the project')
    for sub, dst in (('Editor', J(proj, 'Assets', 'Editor')), ('Runtime', J(proj, 'Assets', 'Scripts'))):
        os.makedirs(dst, exist_ok=True)
        for f in glob.glob(J(src, sub, '*.cs')): shutil.copyfile(f, J(dst, os.path.basename(f)))
    chars = J(proj, 'Assets', 'Characters'); os.makedirs(chars, exist_ok=True)
    name = re.sub(r'[^A-Za-z0-9_-]', '_', os.path.splitext(os.path.basename(fbx))[0]) + '.fbx'
    shutil.copyfile(fbx, J(chars, name))
    report = J(TASK_OUT, tag + '-unity.json')
    if os.path.exists(report): os.remove(report)
    code, out = run_logged([unity, '-batchmode', '-projectPath', proj, '-executeMethod', 'LocalAITestScene.Build', '-testAsset', 'Assets/Characters/' + name,
                            '-testReport', report, '-logFile', log], ROOT, 1800)
    rep = load_json(report, None)
    if rep is None:
        errs = [l.strip() for l in tail(log, 600, 200000).splitlines() if 'error CS' in l or 'Exception' in l or 'another Unity instance' in l.lower()]
        raise RuntimeError('Unity ran (exit %s) but built no scene. From its log: %s' % (code, ' | '.join(list(dict.fromkeys(errs))[:8]) or 'no errors found'))
    rep['notes'] = notes; rep['unity_log'] = log; rep['project'] = proj
    return rep

# ----------------------------------------------------------------------------- the Plans inbox: Claude plans, Sonnet does the long part
# Claude (in a chat) writes a plan and drops {"tool": "sonnet", "plan": "...", "files": [...]} into Claude-Tasks\in\.
# Local-Brain sends the plan plus the listed files to Claude Sonnet on the plan's API credits (Hybrid mode + key) and
# writes the answer to Claude-Tasks\out\<name>.md. Files Sonnet makes come back as === FILE: path === blocks and are
# written ONLY under Workspace\plans\<name>\ (never over real project files); Claude reviews them and copies what is good.
# Never read: Local-Brain's config (the keys), anything with "secret", "token", ".env" or "key" in its name.
PLAN_DIR = J(WORK_DIR, 'plans')
PLAN_READ_MAX, PLAN_READ_TOTAL = 250 * 1024, 600 * 1024
PLAN_SYSTEM = (_sn('You carry out a work plan written by Claude for ⟨OWNER⟩\'s home AI setup (Windows PCs, PowerShell, Python, Unity C#, Blender). '
               'Follow the plan exactly; do not add features it does not ask for. When you create or change a file, give its COMPLETE new '
               'content in a block that starts with a line "=== FILE: relative/path.ext ===" and ends with a line "=== END ===". '
               'After the files, give a short list of what you did and anything you were unsure of. Never invent file contents you were not shown.'))
def plan_read_ok(path):
    full = os.path.realpath(path)
    low = os.path.basename(full).lower()
    # audit R6: the Keys folder, settings backups and keystores by place / type; "key" only as a word (donkey.fbx is fine)
    if re.search(r'[\\/](keys|old[\\/]settings)[\\/]', full.lower()) or low.endswith(('.p12', '.pfx', '.jks', '.keystore', '.pem')): return False
    if any(w in low for w in ('secret', 'token', '.env', 'password', 'keypass', 'apikey', 'api_key')) or re.search(r'(^|[^a-z])key([^a-z]|$)', low) \
            or low in ('panel-config.json', 'remote.json', 'nodes.json', 'phone.json', 'neuron.ini', 'hub_pub.json'): return False
    return any(inside(full, r) for r in [ROOT] + list(site('storage.extra_project_roots', []) or [])) and os.path.isfile(full)     # E1
def plan_run(req, tag):
    if not claude_ready(): raise RuntimeError('Sonnet needs Hybrid mode and the Claude key on the Chat page.')
    plan = str(req.get('plan') or '').strip()
    if len(plan) < 20: raise RuntimeError('No plan given.')
    name = re.sub(r'[^\w-]', '_', str(req.get('name') or tag))[:60]
    parts, total, skipped = [], 0, []
    for f in (req.get('files') or [])[:40]:
        f = str(f)
        if not plan_read_ok(f): skipped.append(f + ' (not allowed or missing)'); continue
        size = os.path.getsize(f)
        if size > PLAN_READ_MAX or total + size > PLAN_READ_TOTAL: skipped.append(f + ' (too big)'); continue
        with open(f, encoding='utf-8', errors='replace') as fh: parts.append('=== SHOWN FILE: %s ===\n%s\n=== END ===' % (f, fh.read()))
        total += size
    model = req.get('model') if req.get('model') in ('claude-sonnet-5-5', 'claude-haiku-5-5', 'claude-opus-5-5') else CLAUDE_MAIN
    msgs = [{'role': 'system', 'content': PLAN_SYSTEM}, {'role': 'user', 'content': 'PLAN:\n' + plan + ('\n\nFILES:\n' + '\n\n'.join(parts) if parts else '')}]
    t0 = time.time()
    ans = claude_once(msgs, model=model, max_tokens=max(1000, min(32000, int(req.get('max_tokens') or 16000))), timeout=900)
    secs = round(time.time() - t0)
    files = re.findall(r'^=== FILE: (.+?) ===\r?\n(.*?)^=== END ===', ans, re.S | re.M)
    out_dir = J(PLAN_DIR, name); written = []
    for rel, body in files[:60]:
        rel = rel.strip().replace('\\', '/').lstrip('/')
        if not rel or '..' in rel.split('/') or ':' in rel: continue
        dest = os.path.realpath(J(out_dir, *rel.split('/')))
        if not inside(dest, out_dir): continue
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, 'w', encoding='utf-8', newline='') as fh: fh.write(body)
        written.append(dest)
    with open(J(TASK_OUT, name + '.md'), 'w', encoding='utf-8') as fh: fh.write(ans)
    plog('Plans: %s done by %s in %d s (%d file(s) in %s)' % (name, model, secs, len(written), out_dir if written else '-'))
    return {'model': model, 'seconds': secs, 'answer_file': J(TASK_OUT, name + '.md'), 'files': written, 'skipped': skipped,
            'answer_tail': ans[-2500:]}

RUNNER_OUT_SUFFIXES = ('.json', '-unity.json', '-unity.png', '.md')
def runner_clear_old(tag):
    """Nov 22 (audit S19): a request name used again (they are often time-of-day based: mvs-0100, town91) found the
    previous run's out/<tag>.json already there, so a chat polling out/ read yesterday's answer at once - one source of
    "the file landed as the old copy". The old answer files move to out/old/ before the task runs."""
    old = [J(TASK_OUT, tag + x) for x in RUNNER_OUT_SUFFIXES if os.path.isfile(J(TASK_OUT, tag + x))]
    if not old: return
    dst = J(TASK_OUT, 'old', time.strftime('%Y%m%d-%H%M%S')); os.makedirs(dst, exist_ok=True)
    for p in old:
        try: shutil.move(p, J(dst, os.path.basename(p)))
        except OSError as e: rlog('could not move the old answer %s: %s' % (p, e))
    rlog('%s: an earlier answer with this name moved to out/old/%s' % (tag, os.path.basename(dst)))
# Nov 27 (the owner: "the job runner can't reach the Dell from another chat"): the hub is not a Neuron, so node_run for it
# failed with "No Neuron called <the hub's PC name>". Now node_run with node "hub" / "dell" / this PC's name runs the PowerShell
# here, the same way a Neuron does: in the hub lane (one at a time with Blender, backups, selftest), as the normal user
# (refused if Local-Brain itself runs as admin), every script in Logs\panel\hub-commands.log and a start / finish line in
# panel.log. GPUs: a script sees none (CUDA_VISIBLE_DEVICES=-1) unless the request says "p40": true. Then, before it starts
# (house rule 7: one big model on the P40 at a time), it is refused while another chat holds dell:p40 on the Callosum board
# (the chat named in "chat" may hold it itself), while Local-Brain's own P40 work runs (P40 picture slot, asset queue,
# ComfyUI jobs) or while the chat AI is loaded on the P40. While it runs it holds dell:p40 on the board (lb-runner) and the
# P40 picture slot waits.
HUB_NAMES = ('hub', 'dell', 'this', 'local', 'local-brain')
HUB_RUN = {'lock': threading.Lock(), 'job': None}          # the hub script running now: {cid, chat, p40, tag, since}
def node_is_hub(who):
    w = str(who or '').strip().lower()
    return bool(w) and (w in HUB_NAMES or w == (socket.gethostname() or '').lower())
def hub_elevated():
    if not WIN: return hasattr(os, 'geteuid') and os.geteuid() == 0
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception: return False
def hub_p40_why(chat=''):
    """'' when a hub script may use the P40 now, else who or what has it"""
    f = globals().get('cb_chat_holder')
    e = f('dell:p40') if f else None
    if e and str(e.get('chat') or '') != str(chat or ''):
        return '%s holds dell:p40 on the Callosum board (%s%s). Ask that chat, or wait until it lets go.' % (
            e.get('chat'), e.get('doing') or 'no note', ', until %s' % e['done_by'] if e.get('done_by') else '')
    if 'P40' in (LIVE.get('llm_on') or []): return 'the chat AI is loaded on the P40 (one big model on the P40 at a time).'
    f = globals().get('cb_panel_holds')
    if f:
        try:
            for k, (holds, doing) in f().items():
                if k != 'lb-runner' and 'dell:p40' in holds: return 'Local-Brain uses the P40 now (%s).' % (doing or k)
        except Exception as ex: rlog('hub run: could not read Local-Brain\'s own P40 work: %r' % ex)
    return ''
def hub_p40_job():
    """the running hub script that holds the P40, or None"""
    with HUB_RUN['lock']:
        j = HUB_RUN['job']
        return dict(j) if j and j.get('p40') else None
def hub_run(req, tag=''):
    script = str(req.get('script') or '')
    if not script.strip(): raise RuntimeError('No script given.')
    if len(script) > 20000: raise RuntimeError('The script is too long (20,000 characters at most).')
    hub = (socket.gethostname() or 'HUB').upper()
    if hub_elevated(): raise RuntimeError('Local-Brain runs as admin on %s, so it refuses hub scripts (they run only as the normal user).' % hub)
    chat, p40 = str(req.get('chat') or req.get('by') or '')[:60], req.get('p40') is True
    try: timeout = max(5, min(3600, int(req.get('timeout') or 120)))
    except (TypeError, ValueError): timeout = 120
    if p40:
        why = hub_p40_why(chat)
        if why:
            plog('hub command for %s refused: the P40 is busy - %s' % (chat or tag or '?', why))
            return {'ok': False, 'refused': True, 'node': hub, 'error': 'Not run: the P40 is busy. ' + why}
    cid = _cid('h')
    with HUB_RUN['lock']:
        if HUB_RUN['job']: raise RuntimeError('Another hub script is running (%s). Send it again later.' % HUB_RUN['job']['cid'])
        HUB_RUN['job'] = {'cid': cid, 'chat': chat, 'p40': p40, 'tag': tag, 'since': time.time()}
    if p40 and not DEMO and globals().get('cb_post_tick'): threading.Thread(target=cb_post_tick, daemon=True).start()     # the board hold now, not in 30 s
    t0 = time.time()
    try:
        os.makedirs(PLOGS, exist_ok=True); lf = J(PLOGS, 'hub-commands.log'); log_rotate(lf)
        try:
            with open(lf, 'a', encoding='utf-8') as fh:
                fh.write('==== %s  %s  %s  for %s  (up to %d s, %s)\n%s\n' % (time.strftime('%m-%d %H:%M:%S'), cid, tag, chat or '?', timeout, 'P40' if p40 else 'no GPU', script))
        except OSError: pass
        plog('hub command %s -> %s: PowerShell, %d characters, up to %d s, %s, for %s' % (cid, hub, len(script), timeout, 'P40' if p40 else 'no GPU', chat or tag or '?'))
        d = J(PLOGS, '_hubcmd'); os.makedirs(d, exist_ok=True)
        ps1 = J(d, re.sub(r'[^\w-]', '', cid) + '.ps1')
        with open(ps1, 'w', encoding='utf-8-sig') as fh:
            fh.write("$ProgressPreference='SilentlyContinue'; try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch { }\r\n" + script)
        env = dict(os.environ)
        if not p40: env['CUDA_VISIBLE_DEVICES'] = '-1'
        try:
            pr = subprocess.Popen(['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', ps1], stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, creationflags=NOWIN, cwd=os.path.expanduser('~'), encoding='utf-8', errors='replace',
                                  stdin=subprocess.DEVNULL, env=env)
            try:
                so, se = pr.communicate(timeout=timeout)
                out, code = ((so or '') + (('\n[stderr]\n' + se) if (se or '').strip() else '')).strip(), pr.returncode
            except subprocess.TimeoutExpired:
                try: subprocess.run(['taskkill', '/T', '/F', '/PID', str(pr.pid)], capture_output=True, timeout=30, creationflags=NOWIN)
                except Exception as ex: plog('hub command %s: could not stop it: %r' % (cid, ex))
                try: so, se = pr.communicate(timeout=30)
                except Exception: so, se = '', ''
                out, code = ('%s\n[stopped after %d s, with everything it started]' % ((so or '').strip(), timeout)).strip(), -1
        finally:
            try: os.remove(ps1)
            except OSError: pass
        last = out.splitlines()[-1] if out else ''
        plog('hub command %s finished: exit %s in %.0f s' % (cid, code, time.time() - t0))
        return {'ok': code == 0, 'note': ('exit %s: %s' % (code, last))[:300], 'out': out[-16000:], 'code': code, 'secs': round(time.time() - t0, 1),
                'cid': cid, 'node': hub, 'at': now(), 'gpu': 'P40 allowed' if p40 else 'none (CUDA_VISIBLE_DEVICES=-1; send "p40": true to use the P40)'}
    finally:
        with HUB_RUN['lock']: HUB_RUN['job'] = None
def run_task(path, lane=None):
    tag = os.path.splitext(os.path.basename(path))[0]; t0 = time.time(); res = {'request': tag}
    lane = lane or runner_hub_lane(); res['lane'] = lane[3:] if lane.startswith('pc:') else lane
    try:
        with open(path, 'rb') as fh: res['request_sha1'] = hashlib.sha1(fh.read()).hexdigest()[:12]     # Nov 22: which request this answers
    except OSError: pass
    runner_clear_old(tag)
    try:
        req = load_json(path, None)
        if not isinstance(req, dict): raise RuntimeError('The request file is not valid JSON.')
        tool = req.get('tool'); runner_mark(lane, tag, tool); rlog('start %s [%s]: %s' % (tag, res['lane'], json.dumps(req)[:300]))
        if tool in EXT['runner']:                                      # E3: runner tools added by extensions
            r = EXT['runner'][tool](req)
            if isinstance(r, dict): res.update(r); res.setdefault('ok', 'error' not in r)
            else: res.update(ok=True, result=r)
        elif tool == 'blender':
            script = req.get('script')
            if script not in BLENDER_TOOLS or not os.path.isfile(J(TOOLS, script)): raise RuntimeError('Not an approved tool: %s' % script)
            args = safe_args(req.get('args') or [])
            blender = find_blender()
            if not blender: raise RuntimeError('Blender was not found.')
            code, out = run_logged([blender, '-b', '--factory-startup', '--python-exit-code', '1', '--python', J(TOOLS, script), '--'] + args, TOOLS, 3600)
            res.update(ok=code == 0, exit=code, lines=[l for l in out.splitlines() if l.startswith('h3d_') or 'Error' in l or 'Traceback' in l][-40:], output_tail=out[-3000:])
        elif tool == 'unity_check':
            vision_hold(True)
            try: res.update(unity_check(str(req.get('fbx') or ''), tag))
            finally: vision_hold(False)
        elif tool == 'unity_testscene':
            vision_hold(True)
            try: res.update(unity_testscene(str(req.get('fbx') or ''), tag))
            finally: vision_hold(False)
        elif tool == 'dispatch_test':
            res.update(ok=True, message=dispatch_run(bool(req.get('with_hosted')), float(req.get('gap') or 1.0), str(req.get('tasks') or 'mixed')))
        elif tool == 'download':           # v34b: a list of files (manifest .json inside C:\\LocalAI) fetched in the background by Tools\\Get-Files.ps1
            mf = str(req.get('manifest') or '')
            if not (inside(mf, ROOT) and mf.lower().endswith('.json') and os.path.isfile(mf)): raise RuntimeError('Give the full path of a manifest .json inside %s.' % ROOT)
            spec, err = ps_script_cmd('Get-Files.ps1', ['-Manifest', mf])
            if err: raise RuntimeError(err)
            args, cwd, env = spec
            subprocess.Popen(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NOWIN)
            plog('downloads started from %s' % mf)
            res.update(ok=True, note='started in the background', log=mf[:-5] + '.log', status=mf[:-5] + '.status.json')
        elif tool == 'download_status':
            mf = str(req.get('manifest') or '')
            res.update(ok=True, status=load_json(mf[:-5] + '.status.json', None), log=tail(mf[:-5] + '.log', 15) if os.path.isfile(mf[:-5] + '.log') else '')
        elif tool == 'runner_status':     # Nov 23: what each runner lane is doing
            res.update(ok=True, **runner_state())
        elif tool == 'scorecard':
            res.update(ok=True, **scorecard_run())
        elif tool == 'vision':
            if req.get('action') == 'install': res.update(ok=True, **vision_install())
            elif req.get('action') == 'state': res.update(ok=True, **vision_state())
            else: res.update(ok=True, **vision_ask(str(req.get('path') or ''), str(req.get('question') or 'Describe this picture.'), int(req.get('max_tokens') or 500)))
        elif tool == 'restart_panel':
            own = 'runner %s:' % res['lane']                     # its own lane is busy with this very request: not "waiting for"
            res.update(ok=True, note='the panel restarts as soon as nothing is mid-job', waiting_for=[b for b in busy_jobs() if not b.startswith(own)]); RUNNER['restart'] = True      # v45: never cuts a job off
        elif tool == 'node_run':          # v29w: signed PowerShell on one Neuron, as that PC's normal user
            if node_is_hub(req.get('node')): res.update(hub_run(req, tag))      # Nov 27: node "hub" / "dell" / this PC's name = the hub itself
            else: res.update(node_run(req.get('node'), req.get('script'), req.get('timeout') or 120, req.get('wait') or 0))
        elif tool == 'node_admin':        # v29w: one allow-listed admin action through that PC's admin helper
            res.update(node_admin(req.get('node'), str(req.get('action') or ''), req.get('args'), req.get('wait') or 60))
        elif tool == 'reskin':            # v33f: restyle a CC0 pack's textures on the free editing GPUs (background job)
            res.update(reskin_start(tag, req.get('src') or '', req.get('out') or '', req.get('strength', 1.0), req.get('limit', 400)))
        elif tool == 'cards_build':       # v29z: KC TCG batch on this PC + vision review
            res.update(ok=True, **cards_build(req.get('batch'), req.get('from') or '', tuple(req.get('only') or ()), req.get('check', True) is not False, req.get('recipe') or ''))
        elif tool == 'cards_make':        # v30: one card through the card maker (same as the Cards page's Make button)
            res.update(ok=True, **maker_make(str(req.get('kind') or ''), req.get('spec') or {}))
        elif tool == 'cards_made':
            res.update(ok=True, **maker_list())
        elif tool == 'power_sweep':       # v29x
            if req.get('stop'): SWEEP['stop'] = True; res.update(ok=True, note='stopping after the current test picture (limits get put back)')
            else: res.update(ok=True, **sweep_start(req.get('cards')))
        elif tool == 'power_sweep_status':
            res.update(ok=True, running=SWEEP['running'], card=SWEEP['card'], log=SWEEP['log'][-60:], error=SWEEP['error'], results=load_json(SWEEP_FILE, {'runs': []}).get('runs', [])[-6:])
        elif tool == 'agent_task':        # v39: add a task for an agent (Claude tests agents this way). allow=true runs it without the Allow button
            res.update(ok=True, **agents_post({'action': 'add', 'agent': req.get('agent') or 'runner', 'goal': req.get('goal'), 'case': req.get('case'), 'allow': bool(req.get('allow'))}))
        elif tool == 'node_files':        # v48: a signed files command (set_access, search, read, list, work) for one Neuron
            r = node_files(req.get('node'), str(req.get('op') or ''), req.get('args') if isinstance(req.get('args'), dict) else {}, int(req.get('wait') or 60))
            res.update(ok='error' not in r, result=r)
        elif tool == 'model_watch':       # v47b: look for new model releases now (action=scan) or read the list
            res.update(ok=True, **(watch_scan() if req.get('action') == 'scan' else watch_state()))
        elif tool == 'inventory':         # v46: scan (action=scan) or read the model inventory
            res.update(ok=True, **(inv_scan() if req.get('action') == 'scan' else inv_state()))
        elif tool == 'claude_code_status':  # v46
            res.update(ok=True, **claude_code_status())
        elif tool == 'make':              # v44: Studio jobs (add / state)
            res.update(ok=True, **(make_action(req) if req.get('action') else make_state()))
        elif tool == 'transcripts':       # v42: install / queue / state for the transcript worker
            res.update(ok=True, **(trans_action(req) if req.get('action') else trans_state()))
        elif tool == 'agent_status':
            t = task_get(req.get('id')) if req.get('id') else None
            res.update(ok=True, task=t, running=AGENT['running'], recent=[{k: x.get(k) for k in ('id', 'agent', 'status', 'goal', 'result', 'secs', 'answered_by', 'check')} for x in tasks_load()[-8:]],
                       ghidra=bool(ghidra_info()), sevenzip=bool(seven_zip()))
        elif tool == 'node_status':
            res.update(ok=True, admin=admin_state(), key=sign_pub()['id'], package=neuron_bundle()['version'], auto_update=bool(CFG.get('neuron_auto_update')),
                       neurons=[{'name': node_label(n['id']), 'pc': n['name'], 'online': n['online'], 'neuron': n.get('neuron', ''), 'upd': (n.get('upd') or {}).get('state', '')} for n in node_list()])
        elif tool == 'node_update':       # v29w: auto-update on/off, or update named Neurons now
            if 'auto' in req: CFG['neuron_auto_update'] = bool(req.get('auto')); save_json(CFG_FILE, CFG)
            ids = [node_find(w)[0] for w in (req.get('nodes') or [])]
            with NODE_LOCK: NODE_UPDATE_NOW.update(ids)
            res.update(ok=True, auto_update=bool(CFG.get('neuron_auto_update')), updating=[node_label(i) for i in ids], package=neuron_bundle()['version'])
        elif tool == 'service':
            # restart a stuck background program (the asset queue after a script update, say). Not the panel itself.
            nm, how = req.get('name'), req.get('action') or 'restart'
            if nm not in ('queue', 'comfy', 'llama', 'mailbox', 'gpuwatch', 'vision', 'switchyard', 'assetsync', 'reference', 'embed'): raise RuntimeError('Not a service the runner may touch: %s' % nm)
            msgs = []
            if how in ('stop', 'restart'): msgs.append(svc_stop(nm)); time.sleep(3)
            if how in ('start', 'restart'): msgs.append(svc_start(nm))
            res.update(ok=True, messages=msgs)
        elif tool == 'sonnet':
            res.update(ok=True, **plan_run(req, tag))
        elif tool == 'websearch':
            ctx, hits = web_context(str(req.get('q') or 'test'))
            res.update(ok=bool(hits), engine=hits and 'see context', hits=[{k: h.get(k) for k in ('title', 'url', 'error')} for h in hits], context=ctx[:4000])
        elif tool == 'review':
            res.update(ok=True, **review_asset(req))
        elif tool == 'review_settings':           # v49: {"tool":"review_settings","review_backlog":true} - the asset review switches
            for k in ('claude_review', 'review_backlog'):
                if k in req: CFG[k] = bool(req[k])
            save_json(CFG_FILE, CFG)
            res.update(ok=True, claude_review=bool(CFG.get('claude_review', True)), review_backlog=bool(CFG.get('review_backlog')), **CLAUDE_REVIEW)
        elif tool == 'llm_bench':
            res.update(ok=True, **llm_bench(tuple(req.get('devices') or ('M40', 'both')), int(req.get('runs') or 2)))
        elif tool == 'local_try':
            res.update(ok=True, **local_try(req.get('name'), req.get('what') or 'views', tuple(req.get('keys') or ('back', 'left', 'right')), req.get('quality', 'best') == 'best', str(req.get('note') or '')))
        elif tool == 'side_paint':
            res.update(ok=True, **side_paint(req.get('name'), tuple(req.get('keys') or ('left', 'right')), req.get('quality') == 'best',
                                             str(req.get('note') or '')[:600], bool(req.get('apply')), int(req.get('seed') or 0)))
        elif tool == 'selftest':
            selftest_run(bool(req.get('deep', True))); res.update(ok=all(r['ok'] for r in ST['results']), results=ST['results'])
        elif tool == 'backup':
            res.update(ok=True, **(backup_test() if req.get('action') == 'test' else backup_run('task runner')))
        elif tool == 'views':
            j = views_make(req.get('name'), tuple(req.get('keys') or ('back', 'left', 'right')), req.get('quality') == 'best', bool(req.get('redo')), req.get('kind') or 'character')
            res.update(ok=j['status'] == 'done', error=j['error'], made=j['made'], lines=j['log'])
            if not res['error']: del res['error']
        else:
            raise RuntimeError('Unknown tool: %s. Allowed: blender (%s), unity_check, unity_testscene, views, side_paint, vision, scorecard, dispatch_test, service, selftest, backup, restart_panel, node_run, node_admin, node_status, node_update, power_sweep, power_sweep_status, cards_build.' % (tool, ', '.join(BLENDER_TOOLS)))
    except subprocess.TimeoutExpired: res.update(ok=False, error='It ran past the time limit and was stopped.')
    except Exception as e: res.update(ok=False, error=str(e))
    res['seconds'] = round(time.time() - t0, 1)
    # audit A8 / R4: the answer is always written (odd data is turned into text) and the request always leaves in\
    try: save_json(J(TASK_OUT, tag + '.json'), res)
    except Exception as e:
        try:
            with open(J(TASK_OUT, tag + '.json'), 'w', encoding='utf-8') as fh: json.dump(res, fh, indent=1, default=str)
        except Exception as e2: rlog('%s: the answer could not be saved: %r / %r' % (tag, e, e2))
    for dst in ('done', 'failed'):
        try: os.makedirs(J(TASK_IN, dst), exist_ok=True); os.replace(path, J(TASK_IN, dst, os.path.basename(path))); break
        except OSError as e: rlog('%s: could not move the request to %s\\ (%s)' % (tag, dst, e))
    last = '%s: %s in %d s' % (tag, 'ok' if res.get('ok') else 'failed - ' + str(res.get('error', 'see output'))[:120], res['seconds'])
    runner_unmark(lane, tag, last)
    rlog('done [%s] %s' % (res['lane'], last))
    if RUNNER.pop('restart', False): restart_when_idle()

RUNNER_SEEN, RUNNER_SEEN_T = {}, {}
RUNNER_DIR_RUN = J(TASK_IN, 'running')
def runner_take(f):
    """audit A8 / R4 / R5: a request moves to in\\running\\ BEFORE it runs, so it can never be picked up twice (not after a crash
    of the runner, not after a restart). Returns the new path, or None if it could not be moved (then it waits)."""
    try:
        os.makedirs(RUNNER_DIR_RUN, exist_ok=True)
        dst = J(RUNNER_DIR_RUN, os.path.basename(f)); os.replace(f, dst); return dst
    except OSError as e:
        if RUNNER_SEEN_T.get('mv:' + f, 0) < time.time() - 300: rlog('could not take %s (%s): it waits' % (os.path.basename(f), e)); RUNNER_SEEN_T['mv:' + f] = time.time()
        return None
def runner_recover():
    """at start: requests still in in\\running\\ were cut off by a restart or a crash. They are NOT run again (a Neuron may still
    be running the first one); they go to in\\failed\\ with an answer that says so."""
    for f in glob.glob(J(RUNNER_DIR_RUN, '*.json')):
        tag = os.path.splitext(os.path.basename(f))[0]
        try:
            save_json(J(TASK_OUT, tag + '.json'), {'request': tag, 'ok': False, 'cut_off': True,
                      'error': 'Cut off by a Local-Brain restart (or crash) while it ran. Not run again on purpose: check its PC, then send it again if needed.'})
            os.makedirs(J(TASK_IN, 'failed'), exist_ok=True); os.replace(f, J(TASK_IN, 'failed', os.path.basename(f)))
            rlog('%s was cut off by a restart: moved to in\\failed\\ (not run again)' % tag)
        except Exception as e: rlog('could not tidy %s: %r' % (tag, e))
def runner_go(f, lane):
    try: run_task(f, lane)
    except Exception as e: rlog('runner error in lane %s: %r' % (lane, e)); runner_unmark(lane, os.path.splitext(os.path.basename(f))[0], 'crashed: %r' % e)
    finally:
        with RUNNER_LOCK: RUNNER_TAKEN.discard(f)
def runner_pass():
    """one look through Claude-Tasks\\in: starts every request whose lane (or Unity slot) is free, oldest first"""
    held = set()                                        # lanes found busy in this pass: later files for them wait too
    held_proj = set()                                   # Dec 8: (PC lane, Unity project) a build waits for: later builds of it wait too
    for f in sorted(glob.glob(J(TASK_IN, '*.json')), key=os.path.getmtime):
        if f in RUNNER_TAKEN: continue                   # a lane is running it
        if time.time() - os.path.getmtime(f) < 2: continue            # still arriving
        # Nov 22 (audit S19): a copied file can carry an old time, so also require a stable size and valid JSON
        # (a half-written request used to be run, fail as "not valid JSON" and be moved to done\ - lost)
        try: sz = os.path.getsize(f)
        except OSError: continue
        if RUNNER_SEEN.get(f) != sz: RUNNER_SEEN[f] = sz; continue
        try:
            with open(f, encoding='utf-8-sig') as fh: json.load(fh)
        except (OSError, ValueError):
            if time.time() - RUNNER_SEEN_T.setdefault(f, time.time()) < 60: continue      # give it a minute to finish
        if not CFG.get('runner_lanes', True):            # the old single runner
            RUNNER_SEEN.pop(f, None); RUNNER_SEEN_T.pop(f, None)
            nf = runner_take(f)
            if nf: run_task(nf)
            continue
        req = load_json(f, None); lane = base = runner_lane(req)
        if isinstance(req, dict): req['_tag'] = os.path.splitext(os.path.basename(f))[0]      # Dec 8: for RUNNER_WAIT (not saved)
        with RUNNER_LOCK:
            if lane == 'free':
                if len((RUNNER_LANES.get(lane) or {}).get('jobs') or {}) >= RUNNER_FREE_MAX: held.add(lane); continue
            else:
                lane = runner_admit(req, base, held, held_proj)      # Dec 8: the PC's lane, or a free Unity slot on it
                if not lane: continue                                # that PC is busy: this file waits its turn (order kept)
        nf = runner_take(f)
        if not nf: held.add(base); continue
        with RUNNER_LOCK: RUNNER_TAKEN.add(nf); RUNNER_WAIT.pop(os.path.splitext(os.path.basename(f))[0], None)
        RUNNER_SEEN.pop(f, None); RUNNER_SEEN_T.pop(f, None)
        runner_mark(lane, os.path.splitext(os.path.basename(f))[0], (req or {}).get('tool') if isinstance(req, dict) else '?')
        threading.Thread(target=runner_go, args=(nf, lane), daemon=True, name='runner ' + lane).start()
def runner_loop():
    runner_recover()
    while True:
        try:
            if CFG.get('runner', True): runner_pass()
        except Exception as e: rlog('runner error: %r' % e)
        time.sleep(2)

# ----------------------------------------------------------------------------- the page's one status call
def auto_state():
    pr, c = hosted_with_key(); vp, vc = vision_provider()
    chain = hosted_ready()
    return {'planner_online': (pr['name'] + ', ' + c['model'] + (' (then %d more as backup)' % (len(chain) - 1) if len(chain) > 1 else '')) if pr else '', 'vision': (vp['name'] + ', ' + vc['model']) if vp else '',
            'chain': [pr2['name'] for pr2, _ in chain], 'gemini_tool': bool(DEMO or agy_path()), 'picture_check': bool(CFG.get('picture_check', True))}
def state():
    with LOCK:
        hw = dict(HW); hist = list(HIST)
    q = comfy_queue()
    busy = None
    if q and q['running']:
        busy = {'step': COMFY_PROG['value'], 'steps': COMFY_PROG['max'], 'pending': q['pending']}
    paused = queue_paused()
    last_q = ''
    for line in reversed(tail(J(QUEUE, 'Queue-Log.txt'), 30).splitlines()):
        if re.match(r'\d\d-\d\d \d\d:\d\d:\d\d  \S', line): last_q = line.strip(); break
    if DEMO:
        busy = {'step': int(time.time() / 2) % 30, 'steps': 30, 'pending': 2}; last_q = '11-10 13:26:07  bodega_clerk_tpose: 3D shape (Hunyuan, ~12-17 min)'
    return {'hw': hw, 'hist': hist, 'services': svc_state(), 'comfy': {'queue': q, 'busy': busy}, 'online': bool(CFG.get('online')), 'mode': CFG.get('mode'),
            'queue': {'paused': paused, 'last': last_q}, 'demo': DEMO, 'auto': auto_state(), 'usage': usage_summary(), 'providers': providers_state(),
            'live': dict(LIVE), 'boot': BOOT, 'web': {'brave': bool(CFG.get('brave_key'))}, 'cortex': cortex_now(), 'pichelp': pic_state(), 'claude': {'ready': bool(claude_ready()), 'judge': bool(CFG.get('claude_judge', True)), 'review': bool(CFG.get('claude_review', True)), 'backlog': bool(CFG.get('review_backlog')), 'retry_cutoff': bool(CFG.get('review_retry_cutoff')), **CLAUDE_REVIEW}, 'night_busy': NIGHT['busy'], 'gpu': {'device': llm_device(), 'target': GPU['target'], 'note': GPU['note'], 'switching': GPU['switching']}, 'ctx': {'now': llm_ctx(), 'm40': ctx_for(False), 'both': ctx_for(True), 'choices': CTX_CHOICES}, 'swaps': swap_state(), 'runner': runner_state(), 'good_at': GOOD_AT, 'brain': dict(BRAIN), 'agents': {'waiting': sum(1 for t in tasks_load() if t['status'] == 'proposed'), 'running': AGENT['running']}, 'selfcheck': {'on': bool(CFG.get('picture_selfcheck', True)), 'redos': int(CFG.get('picture_redos', 1))}, 'chat_ai': {'context': bool(CFG.get('chat_context', True)), 'tools': bool(CFG.get('chat_tools', True))}, 'views_ready': viewpack_state()['ready'], 'styles': styles(), 'llm': {'models': llm_models() or (['Qwen3-30B-A3B-Instruct-2507-Q4_K_M.gguf'] if DEMO else []),
                    'current': CFG.get('llm_model') or '', 'device': CFG.get('llm_device', 'M40')}}


# ----------------------------------------------------------------------------- remote door: Local-Brain from the phone (design: NEURON-SPEC.md section 10)
# A third small web server, port 8192, OFF by default. Every call needs a device key (made on the Neurons page; only its
# SHA-256 is kept). It can do a fixed list of things: status, the queue (look, add, pause, resume), recent assets, chat.
# Never: the task runner, services, settings, keys, files, models, MCP tools. It listens on CFG['remote_bind'] (127.0.0.1
# until a VPS tunnel address is set), never on the router. TLS is the VPS's job, in front of it.
REMOTE_PORT = PORT + 2        # 8192 normally
REMOTE_FILE = J(PANEL_DIR, 'remote.json')          # {'devices': {id: {name, hash, created, last_used, last_ip, day, today}}}
REMOTE_LOG = J(LOGS, 'remote.log')
REMOTE = {'srv': None, 'error': '', 'fails': {}}
REMOTE_LOCK = threading.RLock()
for _k, _v in (('remote_on', False), ('remote_bind', '127.0.0.1'), ('remote_paid', False), ('remote_daily', 200)): CFG.setdefault(_k, _v)

def rlog_remote(msg):
    try:
        with open(REMOTE_LOG, 'a', encoding='utf-8') as f: f.write('%s  %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), msg))
    except OSError: pass
def remote_data():
    d = load_json(REMOTE_FILE, {}) or {}
    d.setdefault('devices', {}); return d
def remote_key_norm(k): return re.sub(r'[^A-Z2-7]', '', str(k or '').upper())
def remote_hash(k): return hashlib.sha256(('local-brain-remote:' + remote_key_norm(k)).encode()).hexdigest()
def remote_add_device(name):
    name = re.sub(r'[^\w .\'-]', '', str(name or ''))[:40].strip() or 'My phone'
    raw = base64.b32encode(os.urandom(20)).decode().rstrip('=')          # 32 characters, 160 bits
    key = '-'.join(raw[i:i + 4] for i in range(0, len(raw), 4))
    did = 'd%d' % int(time.time() * 1000)
    with REMOTE_LOCK:
        d = remote_data(); d['devices'][did] = {'name': name, 'hash': remote_hash(key), 'created': time.strftime('%Y-%m-%d %H:%M'), 'last_used': '', 'last_ip': '', 'day': '', 'today': 0}
        save_json(REMOTE_FILE, d)
    rlog_remote('device added: %s (%s)' % (name, did))
    return did, key
def remote_check(key, ip):
    """returns (device id, record) or raises PermissionError. 5 wrong keys from one address = locked out for 15 minutes."""
    with REMOTE_LOCK:
        f = REMOTE['fails'].get(ip)
        if f and f[1] > time.time(): raise PermissionError('locked')
        h = remote_hash(key) if key else ''
        d = remote_data()
        for did, rec in d['devices'].items():
            if h and hmac.compare_digest(rec.get('hash', ''), h):
                REMOTE['fails'].pop(ip, None)
                rec['last_used'] = time.strftime('%Y-%m-%d %H:%M'); rec['last_ip'] = ip
                save_json(REMOTE_FILE, d); return did, rec
        if not key: raise PermissionError('no key')              # no key at all is not a guess: it does not count towards the lockout
        n = (f[0] if f else 0) + 1
        REMOTE['fails'][ip] = [n, time.time() + 900 if n >= 5 else 0]
        if n >= 5: rlog_remote('LOCKED OUT %s for 15 minutes after %d wrong keys' % (ip, n))
    raise PermissionError('bad key')
def remote_count(did):
    """per-device daily limit for chat and queue additions"""
    with REMOTE_LOCK:
        d = remote_data(); rec = d['devices'].get(did)
        if not rec: return False
        day = time.strftime('%Y-%m-%d')
        if rec.get('day') != day: rec['day'], rec['today'] = day, 0
        if rec['today'] >= int(CFG.get('remote_daily') or 200): return False
        rec['today'] += 1; save_json(REMOTE_FILE, d); return True

def remote_status():
    s = state()
    hw = s.get('hw') or {}
    return {'hub': (socket.gethostname() or '').upper(), 'time': hw.get('time', ''), 'mode': s.get('mode'),
            'gpus': [{'name': g.get('name'), 'temp': g.get('temp'), 'util': g.get('util'), 'watts': g.get('watts')} for g in hw.get('gpus') or []],
            'cpu': hw.get('cpu_pct'), 'ram_used': hw.get('ram_used'), 'ram_total': hw.get('ram_total'),
            'services': [{'name': x.get('title') or x.get('name'), 'up': bool(x.get('running') or x.get('up'))} for x in (s.get('services') or []) if isinstance(x, dict)],
            'busy': (s.get('comfy') or {}).get('busy'), 'queue': s.get('queue'), 'tps': (s.get('live') or {}).get('tps'),
            'neurons': [{'name': n['name'], 'online': n['online'], 'usable': n['usable']} for n in node_list()]}
def remote_assets(n=20):
    out = []
    try:
        for st in os.listdir(ASSETS):
            sd = J(ASSETS, st)
            if not os.path.isdir(sd): continue
            for nm in os.listdir(sd):
                d = J(sd, nm)
                if os.path.isdir(d): out.append((os.path.getmtime(d), st, nm))
    except OSError: pass
    out.sort(reverse=True)
    return [{'set': st, 'name': nm, 'time': time.strftime('%Y-%m-%d %H:%M', time.localtime(t))} for t, st, nm in out[:n]]
def remote_thumb(aset, name):
    # names are matched against the real folders, never joined into a path from what was asked
    sets = [x for x in os.listdir(ASSETS) if os.path.isdir(J(ASSETS, x))] if os.path.isdir(ASSETS) else []
    if aset not in sets: return None
    names = [x for x in os.listdir(J(ASSETS, aset)) if os.path.isdir(J(ASSETS, aset, x))]
    if name not in names: return None
    d = J(ASSETS, aset, name)
    for suf in ('_picture.png', '_cut.png', '_concept.png', '_left.png'):
        f = J(d, name + suf)
        if os.path.isfile(f):
            try:
                from PIL import Image          # ComfyUI's Python has Pillow: send a small JPEG to the phone
                import io
                im = Image.open(f).convert('RGB'); im.thumbnail((320, 320)); b = io.BytesIO(); im.save(b, 'JPEG', quality=80)
                return b.getvalue(), 'image/jpeg'
            except Exception:
                with open(f, 'rb') as fh: return fh.read(), 'image/png'
    return None

class RemoteHandler(Handler):
    """the remote door. Inherits only the chat machinery from Handler; its own GET/POST know a fixed list of paths."""
    no_paid = True
    def deny(self, code, why):
        rlog_remote('%s %s %s -> %d %s' % (self.client_address[0], self.command, self.path.split('?')[0][:80], code, why))
        return self.send(code, {'error': why})
    def auth(self):
        a = self.headers.get('Authorization') or ''
        key = a[7:] if a.lower().startswith('bearer ') else ''
        try: self.did, self.rec = remote_check(key, self.client_address[0]); return True
        except PermissionError as e:
            self.deny(429 if str(e) == 'locked' else 401, 'Too many wrong keys: wait 15 minutes.' if str(e) == 'locked' else 'A device key is needed.'); return False
    def do_GET(self):
        p = urllib.parse.urlparse(self.path).path
        try:
            if p in ('/remote', '/remote/'):          # the phone page holds no data; it asks for the key before it shows anything
                with open(J(HERE, 'remote.html'), 'rb') as f: return self.send(200, f.read(), 'text/html; charset=utf-8')
            if p == '/remote/icon':
                with open(J(HERE, 'panel.ico'), 'rb') as f: return self.send(200, f.read(), 'image/x-icon')
            if not p.startswith('/remote/'): return self.deny(404, 'not found')
            if not self.auth(): return
            rlog_remote('%s %s GET %s' % (self.client_address[0], self.rec.get('name'), p[:80]))
            if p == '/remote/ping': return self.send(200, {'hub': (socket.gethostname() or '').upper(), 'v': 1, 'device': self.rec.get('name')})
            if p == '/remote/status': return self.send(200, remote_status())
            if p == '/remote/queue':
                return self.send(200, {'jobs': queue_jobs(), 'paused': queue_paused(), 'log': tail(J(QUEUE, 'Queue-Log.txt'), 30).splitlines()[-30:]})
            if p == '/remote/assets': return self.send(200, {'assets': remote_assets()})
            m = re.match(r'^/remote/assets/([^/]{1,80})/([^/]{1,80})/thumb$', p)
            if m:
                t = remote_thumb(urllib.parse.unquote(m.group(1)), urllib.parse.unquote(m.group(2)))
                return self.send(200, t[0], t[1]) if t else self.deny(404, 'no such asset')
            return self.deny(404, 'not found')
        except (BrokenPipeError, ConnectionError): pass
        except Exception as e: plog('remote door error: %r' % e); self.send(500, {'error': 'hub error'})
    def do_POST(self):
        p = urllib.parse.urlparse(self.path).path
        if p not in ('/remote/queue', '/remote/chat'): return self.deny(404, 'not found')
        if not self.auth(): return
        try: n = int(self.headers.get('Content-Length') or 0)
        except ValueError: n = -1
        if n < 0 or n > 200000: return self.deny(413, 'too big')
        b = self.body()
        rlog_remote('%s %s POST %s %s' % (self.client_address[0], self.rec.get('name'), p, b.get('action', '') if isinstance(b, dict) else ''))
        try:
            if p == '/remote/queue':
                a = b.get('action')
                if a == 'pause': open(J(QUEUE, 'PAUSED'), 'w').close(); return self.send(200, {'message': 'Queue paused.'})
                if a == 'resume':
                    if os.path.isfile(J(QUEUE, 'PAUSED')): os.remove(J(QUEUE, 'PAUSED'))
                    return self.send(200, {'message': 'Queue resumed.'})
                if a == 'add':
                    if not remote_count(self.did): return self.deny(429, 'Daily limit for this device reached.')
                    return self.send(200, {'message': queue_add({k: b.get(k) for k in ('name', 'height', 'desc', 'set', 'view', 'style')})})
                return self.deny(400, 'unknown action')
            # chat: the normal Local first path, with paid models only if you allowed them for remote use
            msgs = [{'role': m['role'], 'content': m['content'][:20000]} for m in (b.get('messages') or [])[-40:]
                    if isinstance(m, dict) and m.get('role') in ('user', 'assistant') and isinstance(m.get('content'), str)]
            if not msgs or msgs[-1]['role'] != 'user': return self.deny(400, 'no question')
            if not remote_count(self.did): return self.deny(429, 'Daily limit for this device reached.')
            self.no_paid = not CFG.get('remote_paid')
            effort = b.get('effort') if b.get('effort') in ('auto', 'light', 'medium', 'hard') else 'auto'
            return self.chat({'kind': 'escalate', 'messages': msgs, 'effort': effort, 'memory': True, 'library': '', 'past': False, 'web': 'off'})
        except (BrokenPipeError, ConnectionError): pass
        except RuntimeError as e: return self.send(400, {'error': str(e)})
        except Exception as e: plog('remote door error: %r' % e); return self.send(500, {'error': 'hub error'})
    do_PUT = do_DELETE = do_PATCH = lambda self: self.send(404, {'error': 'not found'})

def remote_bind_ok(addr):
    return bool(re.match(r'^(\d{1,3}\.){3}\d{1,3}$', addr or '')) and all(0 <= int(x) <= 255 for x in addr.split('.'))
def remote_start():
    with REMOTE_LOCK:
        if REMOTE['srv']: return
        bind = CFG.get('remote_bind') or '127.0.0.1'
        if not remote_bind_ok(bind) or bind == '0.0.0.0': bind = '127.0.0.1'          # never all addresses: only the tunnel's
        try:
            srv = ThreadingHTTPServer((bind, REMOTE_PORT), RemoteHandler); srv.daemon_threads = True
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            REMOTE['srv'] = srv; REMOTE['error'] = ''; plog('remote door open on %s:%d (device keys needed)' % (bind, REMOTE_PORT))
        except OSError as e:
            REMOTE['error'] = 'could not open %s:%d: %s' % (bind, REMOTE_PORT, e); plog('remote door: %s' % REMOTE['error'])
def remote_stop():
    with REMOTE_LOCK:
        srv, REMOTE['srv'] = REMOTE['srv'], None
    if srv:
        threading.Thread(target=lambda: (srv.shutdown(), srv.server_close()), daemon=True).start(); plog('remote door closed')
def remote_state():
    d = remote_data()
    return {'on': bool(CFG.get('remote_on')), 'open': bool(REMOTE['srv']), 'error': REMOTE['error'], 'bind': CFG.get('remote_bind') or '127.0.0.1', 'port': REMOTE_PORT,
            'paid': bool(CFG.get('remote_paid')), 'daily': int(CFG.get('remote_daily') or 200),
            'devices': [{'id': k, 'name': v.get('name'), 'created': v.get('created'), 'last_used': v.get('last_used'), 'last_ip': v.get('last_ip'),
                         'today': v.get('today', 0) if v.get('day') == time.strftime('%Y-%m-%d') else 0} for k, v in d['devices'].items()],
            'log': tail(REMOTE_LOG, 20).splitlines()[-20:]}

# ----------------------------------------------------------------------------- dispatch test: queue mixed tasks, see where each one went
# Runs the real Local first routing (the same code a chat or the phone uses) on a batch of tasks sent a second apart, like
# work arriving in a queue, and records who answered each one: this PC's chat AI, which Neuron and model, or a hosted
# service. Then it checks the result against the rules: light work spreads to Neurons while this PC is busy, hard work waits
# for the big model here, nothing gets lost. Neurons page button, or the runner tool {"tool": "dispatch_test"}.
DISPATCH_FILE = J(PANEL_DIR, 'dispatch-test.json')
DISPATCH = {'running': False, 'done': 0, 'total': 0, 'started': ''}
DISPATCH_TASKS = [
    ('light', 'In one short sentence: what is the capital of Japan?'),
    ('light', 'Give me three name ideas for a pet robot. Just the names.'),
    ('medium', 'In three short sentences, explain why game engines use a fixed timestep for physics.'),
    ('light', 'What is 15% of 80? Answer with the number only.'),
    ('code', 'Write a short Python function that reverses the words in a sentence. Code only, no explanation.'),
    ('light', 'Translate "good morning, friend" into Spanish.'),
    ('medium', 'In four sentences, compare voxel and polygon art styles for an indie game.'),
    ('hard', 'Design the architecture for multiplayer netcode in a co-op voxel city builder: compare the trade-offs of lockstep and server-authoritative step by step. Keep it under 200 words.'),
    ('light', 'Name two colours that go well with teal.'),
    ('code', 'Write a C# Unity method that rotates a GameObject slowly around the Y axis. Code only.'),
    ('light', 'Is a tomato a fruit? Yes or no, then one reason.'),
    ('medium', 'In three sentences, explain what a Neuron node does for Local-Brain.'),
]
def buddy_tasks():
    """the real-world set: the kind of work the Battle Buddies game actually needs, built from the creatures in
    Assets\\BattleBuddies (each folder's info.txt description). Taglines are light, field-guide entries medium,
    Unity scripts code, the battle balance design hard."""
    root = J(ASSETS, 'BattleBuddies'); cs = []
    for d in sorted(glob.glob(J(root, '*'))):
        inf = J(d, 'info.txt'); name = os.path.basename(d)
        if name.startswith('_') or not os.path.isfile(inf): continue
        try: txt = open(inf, encoding='utf-8', errors='replace').read()
        except OSError: continue
        m = re.search(r'Description:\s*(.+)', txt)
        desc = (m.group(1).strip() if m else name.replace('_', ' '))[:300]
        nice = ' '.join(w.capitalize() for w in name.split('_'))
        cs.append((name, nice, desc))
    if not cs: raise RuntimeError('No creatures with an info.txt found in %s.' % root)
    light = [('light', 'Write a one-line tagline (under 15 words) for %s, a creature in the game KC Battle Buddies. It is: %s. Tagline only.' % (n, d), c) for c, n, d in cs]
    med = [('medium', 'Write a three-sentence field-guide entry for %s, a creature in KC Battle Buddies: what it is, how it behaves, and one quirk. It is: %s.' % (n, d), c) for c, n, d in cs[:4]]
    code = [('code', 'Write a short Unity C# MonoBehaviour for %s that plays its Animator states "Idle", "Walk" and "Happy": Walk while it moves, Happy for 2 seconds when a public method Cheer() is called, Idle otherwise. Code only.' % cs[i][1], cs[i][0]) for i in range(min(2, len(cs)))]
    hard = [('hard', 'Design a battle balance for these KC Battle Buddies creatures: %s. Give each one a type and a role, a simple rock-paper-scissors type chart, and explain step by step why no creature dominates. Keep it under 300 words.' % '; '.join('%s (%s)' % (n, d[:80]) for _, n, d in cs), 'all')]
    out = []; li, mi = iter(light), iter(med)
    for i in range(len(light)):                      # interleave like a real work session: mostly light, some heavier ones
        out.append(next(li))
        if i == 1 and code: out.append(code[0])
        if i == 2: out.append(hard[0])
        if i % 2 == 1: x = next(mi, None); x and out.append(x)
        if i == 5 and len(code) > 1: out.append(code[1])
    out += list(mi)
    return out
def buddy_save(rows):
    """keeps what the real-world run wrote, so it is useful work and not only a test: Assets\\BattleBuddies\\_writeups\\"""
    d = J(ASSETS, 'BattleBuddies', '_writeups'); os.makedirs(d, exist_ok=True)
    f = J(d, 'dispatch-%s.md' % time.strftime('%Y%m%d-%H%M'))
    with open(f, 'w', encoding='utf-8') as fh:
        fh.write('# Battle Buddies real-world dispatch run, %s\n\n' % time.strftime('%Y-%m-%d %H:%M'))
        for r in rows:
            fh.write('## %d. %s - %s (%s)\n\n*%s, %s s%s*\n\n%s\n\n' % (r['n'], r.get('creature', ''), r.get('level') or r['kind'], r['kind'], r.get('who', '?'),
                     r.get('secs', '?'), (', ' + r['model']) if r.get('model') else '', r.get('full') or r.get('answer') or '(no answer)'))
    return f
class _DispatchSelf:
    """stands in for a web request so the real chat code can run from a background thread"""
    no_paid = True
    stream_hosted = Handler.stream_hosted
def dispatch_one(i, kind, prompt, gap, rec, with_hosted):
    time.sleep(i * gap)                     # arrive one after another, like queued work
    _TL.offline = not with_hosted
    msgs = [{'role': 'user', 'content': prompt}]
    out = []; t0 = time.time()
    rec.update(sent=time.strftime('%H:%M:%S'), busy_at_send=local_busy())
    try: Handler.chat_escalate(_DispatchSelf(), msgs, out.append, 'auto')
    except Exception as e: out.append('\n[failed: %s]' % e)
    text = ''.join(out); secs = round(time.time() - t0, 1)
    m = re.search(r'\[Effort: (\w+)', text); level = (m.group(1).lower() if m else '?')
    who, model = 'nobody', ''
    nm = re.search(r'Neuron ([\w.-]+) \(([^)]+)\) answered|Answered by Neuron ([\w.-]+)', text)
    if re.search(r'\[Answered locally', text) or (level == 'hard' and not with_hosted and 'Offline mode: Minerva answers' in text): who = 'this PC'
    if nm: who, model = 'Neuron ' + (nm.group(1) or nm.group(3)), (nm.group(2) or '')
    hm = re.search(r'\[Answered by ([^,\]]+), ([^ ]+) \((free|paid)', text)
    if hm and not nm: who, model = '%s (%s)' % (hm.group(1), hm.group(3)), hm.group(2)
    if who == 'nobody' and '[failed' not in text and len(text) > 40 and level == 'hard': who = 'this PC'
    tried = sorted(set(re.findall(r'Neuron ([\w.-]+) (?:could not be reached|did not answer)', text)))
    answer = re.sub(r'\[[^\[\]]*(?:\[[^\]]*\][^\[\]]*)*\]\s*', '', text).strip()
    if rec.get('creature'): rec['full'] = answer[:6000]
    rec.update(level=level, who=who, model=model, tried=tried, secs=secs, chars=len(answer), answer=answer[:220], ok=bool(answer), done=time.strftime('%H:%M:%S'))
    DISPATCH['done'] += 1
def dispatch_check(rows):
    """the rules the routing is meant to follow, checked against what happened"""
    checks = []
    def add(name, ok, why): checks.append({'name': name, 'ok': bool(ok), 'why': why})
    nodes = chat_nodes_ready()
    add('Every task got an answer', all(r.get('ok') for r in rows), '%d of %d answered' % (sum(1 for r in rows if r.get('ok')), len(rows)))
    hard = [r for r in rows if r.get('level') == 'hard']
    add('Hard work stays with the big model (never a Neuron)', all(not r['who'].startswith('Neuron') for r in hard), ', '.join(r['who'] for r in hard) or 'no hard task')
    lb = [r for r in rows if r.get('level') == 'light' and r.get('busy_at_send')]
    if nodes:
        add('Light work spreads to Neurons while this PC is busy', lb and any(r['who'].startswith('Neuron') for r in lb),
            '%d of %d busy-time light tasks went to a Neuron' % (sum(1 for r in lb if r['who'].startswith('Neuron')), len(lb)))
        used = sorted({r['who'] for r in rows if r['who'].startswith('Neuron')})
        add('More than one machine did work', len({r['who'] for r in rows if r.get('ok')}) > 1, ', '.join(sorted({r['who'] for r in rows})))
        failed = {t for r in rows for t in (r.get('tried') or [])}
        want = [n[1] for n in nodes if n[1] not in failed]
        add('Every ready Neuron got some work', all(('Neuron ' + w) in used for w in want), 'used: %s; ready: %s' % (', '.join(used) or 'none', ', '.join(want) or 'none'))
    else: add('Neurons available', False, 'No Neuron was ready, so everything went to this PC.')
    bad = sorted({t for r in rows for t in (r.get('tried') or [])})
    add('Every Neuron answered when asked', not bad, ('failed at least once: %s (the work went to another machine, but each failure cost time; see the card for why)' % ', '.join(bad)) if bad else 'yes')
    if not CFG.get('node_busy'): add('Busy routing switched on', False, 'The Neurons page switch "send light questions to a node" is off.')
    return checks
def dispatch_run(with_hosted=False, gap=1.0, tasks='mixed'):
    """tasks: 'mixed' (12 short general tasks) or 'buddies' (the real-world set from the Battle Buddies assets)"""
    if DISPATCH['running']: raise RuntimeError('A dispatch test is already running.')
    if tasks == 'buddies': rows = [{'n': i + 1, 'kind': k, 'prompt': p, 'creature': c} for i, (k, p, c) in enumerate(buddy_tasks())]
    else: rows = [{'n': i + 1, 'kind': k, 'prompt': p} for i, (k, p) in enumerate(DISPATCH_TASKS)]
    DISPATCH.update(running=True, done=0, total=len(rows), started=time.strftime('%Y-%m-%d %H:%M:%S'), rows=rows)
    def work():
        t0 = time.time()
        th = [threading.Thread(target=dispatch_one, args=(i, r['kind'], r['prompt'], gap, r, with_hosted), daemon=True) for i, r in enumerate(rows)]
        for t in th: t.start()
        end = time.time() + 480 + gap * len(rows)                 # one stuck task must not hold the whole test
        for t in th: t.join(max(1, end - time.time()))
        for r in rows:
            if 'done' not in r: r.update(who='nobody (still working after 8 min)', ok=False, level=r.get('level') or r['kind'], secs=round(time.time() - t0, 1))
        by = {}
        for r in rows: by[r.get('who', '?')] = by.get(r.get('who', '?'), 0) + 1
        saved = ''
        if tasks == 'buddies':
            try: saved = buddy_save(rows)
            except OSError as e: plog('dispatch: could not save the write-ups: %s' % e)
        for r in rows: r.pop('full', None)
        res = {'at': DISPATCH['started'], 'seconds': round(time.time() - t0, 1), 'with_hosted': with_hosted, 'tasks': tasks, 'saved': saved, 'rows': rows, 'by': by,
               'nodes_ready': [n[1] for n in chat_nodes_ready()], 'checks': dispatch_check(rows)}
        res['passed'] = all(c['ok'] for c in res['checks'])
        save_json(DISPATCH_FILE, res)
        plog('dispatch test: %d tasks in %.0f s, %s; %s' % (len(rows), res['seconds'], ', '.join('%s %d' % kv for kv in by.items()), 'all checks passed' if res['passed'] else 'some checks failed'))
        DISPATCH['running'] = False
    threading.Thread(target=work, daemon=True).start()
    return 'Dispatch test started: %d %stasks, one every %.0f s%s. Watch the Neurons page; it takes a few minutes.' % (len(rows), 'Battle Buddies ' if tasks == 'buddies' else '', gap, '' if with_hosted else ', local machines only (no hosted services)')
def dispatch_state():
    return {'running': DISPATCH['running'], 'done': DISPATCH['done'], 'total': DISPATCH['total'], 'last': load_json(DISPATCH_FILE, {}),
            'live': DISPATCH.get('rows') if DISPATCH['running'] else None}

def main():
    plog('panel starting%s - root %s' % (' (demo)' if DEMO else '', ROOT))
    for fn in (hw_loop, scan_loop, comfy_ws_loop, runner_loop, gpu_loop, night_loop, backup_loop, vision_loop, claude_review_loop, pic_helper_loop, cortex_watch_loop, maker_loop, swap_loop, brain_loop, agent_loop, vec_loop, trans_loop, make_loop, inv_loop, watch_loop):
        if DEMO and fn not in (hw_loop, agent_loop) and not (fn is pic_helper_loop and '--nodes' in sys.argv): continue
        threading.Thread(target=fn, daemon=True).start()
    if not DEMO:
        for fn in EXT['bg']: threading.Thread(target=fn, daemon=True).start()       # E3: extensions' own loops
    if '--start-all' in sys.argv and not DEMO: threading.Thread(target=start_all_when_ready, daemon=True).start()
    if not DEMO or '--nodes' in sys.argv: node_door_start()
    if CFG.get('remote_on'): remote_start()
    host = panel_bind_host()                                  # Nov 25: 0.0.0.0 for LAN use or Tailscale (the gate in 90_web.py decides who gets in)
    srv = None
    for _ in range(40 if '--restarted' in sys.argv else 1):      # a restart waits for the old copy to let go of the port
        try: srv = ThreadingHTTPServer((host, PORT), Handler); break
        except OSError: time.sleep(0.5)
    if srv is None:
        plog('port %d is in use - the panel is probably already running' % PORT); return
    srv.daemon_threads = True; PANEL_BOUND['host'] = host
    plog('serving http://127.0.0.1:%d%s' % (PORT, ' (LAN use on: other PCs sign in with the PIN)' if CFG.get('lan') else
                                             ' (also Tailscale devices, with the PIN)' if host != '127.0.0.1' else ''))
    try: srv.serve_forever()
    except KeyboardInterrupt: pass


try:                                     # v48c: additions kept in their own file (see lb_extras.py), so two chats can work on the panel
    import lb_extras; lb_extras.setup(globals())
except Exception as e: plog('lb_extras: %r' % e)


if __name__ == '__main__':
    main()

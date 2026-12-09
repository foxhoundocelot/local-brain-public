# ----------------------------------------------------------------------------- hardware
HW = {'gpus': [], 'cpus': [], 'cpu_pct': None, 'ram_used': None, 'ram_total': None, 'time': '', 'cpu_source': ''}
HIST = deque(maxlen=150)          # one entry per sample: {'g': [[temp, util, watts], ...], 'c': cpu %}

def read_gpus():
    if DEMO:
        t = time.time(); busy = 0.5 + 0.5 * __import__('math').sin(t / 9)
        return [{'index': 0, 'name': 'GeForce GTX 1660 SUPER', 'temp': 41, 'watts': 22.0, 'limit': 127.0, 'util': 6, 'mem': 812, 'mem_total': 6144, 'fan': 34},
                {'index': 1, 'name': 'Tesla P40', 'temp': int(52 + 14 * busy), 'watts': round(60 + 150 * busy, 1), 'limit': 212.0, 'util': int(100 * busy), 'mem': 21340, 'mem_total': 24576, 'fan': None},
                {'index': 2, 'name': 'Tesla M40', 'temp': 47, 'watts': 61.5, 'limit': 233.0, 'util': 12, 'mem': 11020, 'mem_total': 12288, 'fan': None}]
    if not SMI: return []
    out = run([SMI, '--query-gpu=index,name,temperature.gpu,power.draw,power.limit,utilization.gpu,memory.used,memory.total,fan.speed',
               '--format=csv,noheader,nounits'], 10)
    gpus = []
    for line in out.strip().splitlines():
        p = [x.strip() for x in line.split(',')]
        if len(p) < 9: continue
        def num(s, cast=float):
            try: return cast(float(s))
            except ValueError: return None
        gpus.append({'index': num(p[0], int), 'name': p[1].replace('NVIDIA ', ''), 'temp': num(p[2], int), 'watts': num(p[3]), 'limit': num(p[4]),
                     'util': num(p[5], int), 'mem': num(p[6], int), 'mem_total': num(p[7], int), 'fan': num(p[8], int)})
    return gpus

_cpu_prev = [None]
def read_cpu_ram():
    """overall CPU % and RAM (GB) straight from Windows, no helper program needed"""
    if DEMO: return 14 + 10 * random.random(), 23.4, 63.9
    if not WIN: return None, None, None
    import ctypes
    from ctypes import wintypes
    idle, kern, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
    ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user))
    v = lambda ft: (ft.dwHighDateTime << 32) | ft.dwLowDateTime
    cur = (v(idle), v(kern) + v(user)); pct = None
    if _cpu_prev[0]:
        di, dt = cur[0] - _cpu_prev[0][0], cur[1] - _cpu_prev[0][1]
        if dt > 0: pct = max(0.0, min(100.0, 100.0 * (dt - di) / dt))
    _cpu_prev[0] = cur
    class MS(ctypes.Structure):
        _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in
                   ('ullTotalPhys', 'ullAvailPhys', 'ullTotalPageFile', 'ullAvailPageFile', 'ullTotalVirtual', 'ullAvailVirtual', 'ullAvailExtendedVirtual')]
    m = MS(); m.dwLength = ctypes.sizeof(MS); ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return pct, (m.ullTotalPhys - m.ullAvailPhys) / 2**30, m.ullTotalPhys / 2**30

LHM_DIR = J(TOOLS, 'LibreHardwareMonitor')
# read_cpu_sensors(): replaced by the faster copy in 90b_speed.py (this first copy was never called; removed Dec 2)

def hw_loop():
    n = 0
    while True:
        try:
            gpus = read_gpus(); pct, used, total = read_cpu_ram(); nd, nu = read_net()
            cpus, note = (HW['cpus'], HW['cpu_source']) if n % 2 else read_cpu_sensors()
            with LOCK:
                HW.update(gpus=gpus, cpus=cpus, cpu_source=note, time=now(), net_down=nd, net_up=nu,
                          cpu_pct=None if pct is None else round(pct, 1),
                          ram_used=None if used is None else round(used, 1), ram_total=None if total is None else round(total, 1))
                HIST.append({'g': [[g['temp'], g['util'], g['watts'], round(g['mem'] / g['mem_total'] * 100, 1) if g.get('mem_total') else None] for g in gpus], 'c': HW['cpu_pct'],
                             'r': round(used / total * 100, 1) if used is not None and total else None, 'x': [c.get('load') for c in (cpus or [])],
                             'n': [None if nd is None else int(nd), None if nu is None else int(nu)]})
        except Exception as e: plog('hardware read failed: %r' % e)
        n += 1
        if n % 300 == 5: lhm_tidy()
        try:                                   # audit A7: these save tokens-log.json; a locked file used to end this loop for good
            if not DEMO: read_llama_metrics()
        except Exception as e: plog('chat speed read failed: %r' % e)
        try: step_timer()
        except Exception as e: plog('step timer failed: %r' % e)
        time.sleep(2)

# ----------------------------------------------------------------------------- services the panel starts, stops and watches

# ----- E2: the hub's cards by ROLE, not by name. pictures = ComfyUI / 3D (the biggest card), chat = Minerva (the next
# one), small = vision checker, embeddings, whisper (a card under 8 GB). One card holds every role; no NVIDIA card = no local
# chat (chat goes to the Neurons, then the online chain). Worked out from a scan at first start and saved in site.json
# (gpu_roles), so the owner can change it; "Scan again" on the Services page redoes it. The old names stay as role ids inside
# the code: 'P40' = the pictures card, 'M40' = the chat card, '1660' = the small card (llm_device 'M40' = chat card only,
# 'both' = chat + pictures cards).
ROLE_OF_TOKEN = {'P40': 'pictures', 'M40': 'chat', '1660': 'small'}
def _card_short(name): return re.sub(r'^(NVIDIA |Tesla |GeForce |Quadro )+', '', str(name or '')).replace('NVIDIA ', '').strip()
def gpu_roles_scan(gpus=None, save=True):
    """assigns the three roles from the cards nvidia-smi sees -> {'pictures': {...}, 'chat': {...}, 'small': {...} or None}"""
    gpus = [g for g in (gpus if gpus is not None else (HW.get('gpus') or read_gpus())) if g.get('mem_total')]
    card = lambda g: {'name': g['name'], 'index': g['index'], 'mem_gb': round(g['mem_total'] / 1024, 1)} if g else None
    big = sorted([g for g in gpus if g['mem_total'] >= 7800], key=lambda g: (-g['mem_total'], g['index']))
    small = sorted([g for g in gpus if g['mem_total'] < 7800], key=lambda g: (g['mem_total'], g['index']))
    if not gpus: roles = {'pictures': None, 'chat': None, 'small': None}
    elif len(gpus) == 1: roles = {k: card(gpus[0]) for k in ('pictures', 'chat', 'small')}
    elif not big: roles = {'pictures': card(small[-1]), 'chat': card(small[-1]), 'small': card(small[0])}
    else:
        pic = big[0]; chat = big[1] if len(big) > 1 else big[0]
        roles = {'pictures': card(pic), 'chat': card(chat), 'small': card(small[0]) if small else None}
    roles['scanned'] = time.strftime('%Y-%m-%d %H:%M')
    if save:
        SITE['gpu_roles'] = roles; site_save(); plog('card roles: %s' % ', '.join('%s = %s' % (k, (v or {}).get('name', 'none')) for k, v in roles.items() if k != 'scanned'))
    return roles
def _role_entry(role):
    v = site('gpu_roles.' + role)
    if isinstance(v, str): return {'name': v}                    # written by hand: a part of the card's name, e.g. "P40"
    return v if isinstance(v, dict) else None
def gpu_role(role):
    """the card (live entry from HW) that has this role, or None"""
    role = ROLE_OF_TOKEN.get(role, role); e = _role_entry(role)
    if not e: return None
    gs = HW.get('gpus') or []
    if 'index' in e:
        g = next((g for g in gs if g.get('index') == e['index'] and _card_short(e['name']).lower() in str(g.get('name')).lower()), None)
        if g: return g
    return next((g for g in gs if _card_short(e['name']).lower() in str(g.get('name')).lower()), None)
def card_is(name, role):
    """does a card name (from nvidia-smi or llama.cpp's device list) belong to the card with this role?"""
    e = _role_entry(ROLE_OF_TOKEN.get(role, role))
    return bool(e) and bool(re.search(r'(?<![\w])%s(?![\w])' % re.escape(_card_short(e['name']).lower()), str(name or '').lower()))
def roles_shared():
    """True when the chat AI and the pictures share one card (they take turns: the card swap moves them)"""
    a, b = _role_entry('chat'), _role_entry('pictures')
    return bool(a and b and a.get('name') == b.get('name') and a.get('index') == b.get('index'))
def role_mem_gb(role, default=0):
    e = _role_entry(ROLE_OF_TOKEN.get(role, role)) or {}
    g = gpu_role(role)
    return round(g['mem_total'] / 1024, 1) if g and g.get('mem_total') else e.get('mem_gb') or default
def old_tesla(name):
    """Tesla P- / M- / K-series: compute-only cards that need full precision and no async allocator in ComfyUI"""
    return bool(re.search(r'Tesla [KMP]\d', str(name or '')))
# Dec 8 (crash-check chat): BLOCKED CARDS. The Dell's GTX 1660 SUPER sits on a bad riser: compute on it has blue-screened the Dell
# (0x116 on Nov 20, Nov 24 and Dec 8, the last one from the vision checker). A blocked card is hidden from every program the panel
# starts: CUDA_VISIBLE_DEVICES then lists only the other cards, by UUID (so it survives cards moving slots), whatever a caller asked
# for. The list = LB_BLOCKED_CARDS in the machine environment (Panel\Block-1660.bat sets it; read from the registry, so a panel
# restart sees it without a reboot) + this process's environment + site.json hub.blocked_cards. Entries are parts of a card's
# name, e.g. "1660". Nothing blocked = the old behaviour (every card visible).
_CARDS_CACHE = {'at': 0.0, 'cards': []}
_ENV_KEY = r'SYSTEM\CurrentControlSet\Control\Session Manager\Environment'
def machine_env(name):
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _ENV_KEY) as k: return str(winreg.QueryValueEx(k, name)[0] or '')
    except Exception: return ''
def blocked_tokens():
    toks = machine_env('LB_BLOCKED_CARDS').split(',') + str(os.environ.get('LB_BLOCKED_CARDS', '')).split(',')
    v = site('hub.blocked_cards', None)
    toks += v if isinstance(v, list) else str(v or '').split(',')
    return sorted({str(t).strip().lower() for t in toks if str(t).strip()})
def card_blocked(name, toks=None):
    n = str(name or '').lower()
    return any(re.search(r'(?<![\w])%s(?![\w])' % re.escape(t), n) for t in (blocked_tokens() if toks is None else toks))
def cuda_cards(max_age=60):
    """[{'index', 'name', 'uuid'}] in PCI order (nvidia-smi's own order), cached a minute"""
    if time.time() - _CARDS_CACHE['at'] < max_age and _CARDS_CACHE['cards']: return _CARDS_CACHE['cards']
    cards = []
    if DEMO: cards = [{'index': i, 'name': n, 'uuid': 'GPU-demo-%d' % i} for i, n in enumerate(('GeForce GTX 1660 SUPER', 'Tesla P40', 'Tesla M40'))]
    elif SMI:
        for line in run([SMI, '--query-gpu=index,name,uuid', '--format=csv,noheader'], 10).splitlines():
            p = [x.strip() for x in line.split(',')]
            if len(p) >= 3 and p[0].isdigit() and p[2].startswith('GPU-'): cards.append({'index': int(p[0]), 'name': p[1], 'uuid': p[2]})
    _CARDS_CACHE.update(at=time.time(), cards=cards)
    return cards
def index_blocked(idx):
    """is the card with this nvidia-smi index a blocked one? (unknown index on a PC with blocks -> True, to be safe)"""
    toks = blocked_tokens()
    if not toks: return False
    c = next((c for c in cuda_cards() if str(c['index']) == str(idx).strip()), None)
    return True if c is None else card_blocked(c['name'], toks)
def cuda_env(env=None, want=None):
    """the environment for a CUDA program: want None = every allowed card, '-1' = none, or nvidia-smi index(es) to allow.
    Never shows a blocked card. Use this instead of popping CUDA_VISIBLE_DEVICES / CUDA_DEVICE_ORDER."""
    env = dict(os.environ if env is None else env)
    toks = blocked_tokens()
    if want is not None and str(want).strip() == '-1':
        env['CUDA_VISIBLE_DEVICES'] = '-1'; return env
    if not toks:
        if want is None: env.pop('CUDA_VISIBLE_DEVICES', None); env.pop('CUDA_DEVICE_ORDER', None)
        else: env['CUDA_DEVICE_ORDER'] = 'PCI_BUS_ID'; env['CUDA_VISIBLE_DEVICES'] = ','.join(str(x).strip() for x in (want if isinstance(want, (list, tuple)) else [want]))
        return env
    cards = cuda_cards()
    env['CUDA_DEVICE_ORDER'] = 'PCI_BUS_ID'
    if not cards:                                     # nvidia-smi did not answer: keep the machine-wide mask Block-1660.bat set, else no cards
        env['CUDA_VISIBLE_DEVICES'] = machine_env('CUDA_VISIBLE_DEVICES') or '-1'; return env
    ok = [c for c in cards if not card_blocked(c['name'], toks)]
    if want is not None:
        w = {str(x).strip() for x in (want if isinstance(want, (list, tuple)) else str(want).split(','))}
        ok = [c for c in ok if str(c['index']) in w]
    env['CUDA_VISIBLE_DEVICES'] = ','.join(c['uuid'] for c in ok) or '-1'
    return env
if not site("gpu_roles"):
    try: gpu_roles_scan()
    except Exception as e: plog('card roles: scan failed: %r' % e)

def llm_models(): return sorted(os.path.basename(p) for p in glob.glob(J(LLM_DIR, '*.gguf')))

def comfy_cmd():
    py = J(COMFY_DIR, '.venv', 'Scripts', 'python.exe')
    if not os.path.isfile(py): return None, 'ComfyUI is not installed in %s (run Setup-ComfyUI).' % COMFY_DIR
    card = gpu_role('pictures')                                     # E2: the pictures card, whatever it is
    if not card: return None, 'There is no graphics card for pictures on this PC (Services page: Scan again). Pictures go to the Neurons.'
    idx = card['index']
    if index_blocked(idx): return None, 'The pictures card (%s) is a blocked card (Block-1660.bat / site.json hub.blocked_cards): ComfyUI does not start on it.' % card.get('name')
    env = cuda_env(dict(os.environ, PYTHONUNBUFFERED='1'), [idx])      # Dec 8: never a blocked card
    args = [py, 'main.py', '--listen', '127.0.0.1', '--port', '8188']
    if old_tesla(card.get('name')): args += ['--force-fp32', '--disable-cuda-malloc']   # Tesla P40 / M40: full precision, TCC mode
    return (args, COMFY_DIR, env), None

def gguf_info(path):
    """layer count and whether it is a mixture-of-experts model, read from the .gguf file's header; Dec 1 (vscode-coder):
    also what one token of context costs on the card (attention layers x KV heads x key+value length, f16)"""
    import struct as _st
    out = {'layers': None, 'moe': False, 'kv_heads': None, 'k_len': None, 'v_len': None, 'attn_every': None}
    try:
        with open(path, 'rb') as f:
            if f.read(4) != b'GGUF': return out
            ver, = _st.unpack('<I', f.read(4)); _, nkv = _st.unpack('<QQ', f.read(16))
            sizes = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
            def rstr(): n, = _st.unpack('<Q', f.read(8)); return f.read(n)
            def rval(t):
                if t == 8: return rstr()
                if t == 9:
                    it, n = _st.unpack('<IQ', f.read(12))
                    if it in sizes: f.seek(sizes[it] * n, 1)
                    else:
                        for _ in range(n): rval(it)
                    return None
                b = f.read(sizes[t])
                return _st.unpack({1: '<B', 2: '<H', 4: '<I', 8: '<Q'}[len(b)], b)[0] if t not in (6, 12) else None
            for _ in range(min(nkv, 4096)):
                k = rstr().decode('utf-8', 'replace'); t, = _st.unpack('<I', f.read(4)); v = rval(t)
                if k.endswith('.block_count'): out['layers'] = v
                if k.endswith('.expert_count') and v: out['moe'] = True
                for end, key in (('.attention.head_count_kv', 'kv_heads'), ('.attention.key_length', 'k_len'),
                                 ('.attention.value_length', 'v_len'), ('.full_attention_interval', 'attn_every')):
                    if k.endswith(end) and isinstance(v, int) and v > 0: out[key] = v
    except Exception: pass
    return out


def kv_gb_per_16k(info):
    """card memory for 16k tokens of context. From the header when it says enough (hybrid models such as Qwen3.5/3.6 keep
    a KV cache on only every 4th layer: ~0.3 GB per 16k instead of 1.5); otherwise the old Qwen3-30B-A3B estimate."""
    L, h, kl = info.get('layers'), info.get('kv_heads'), info.get('k_len')
    if not (L and h and kl): return 1.5
    attn = L // (info.get('attn_every') or 1) or L
    return attn * h * (kl + (info.get('v_len') or kl)) * 2 * 16384 / 2**30

def fit_args(path, vram_gb, ctx=16384):
    """how much of the model stays on the card(s): a mixture-of-experts model keeps the experts of some layers in system
    RAM (only a few experts run per word, so that costs little speed); a normal model puts whole layers in RAM.
    v34: ctx is the context size; anything over 16k needs extra card memory (about 1.5 GB per 16k tokens for
    Qwen3-30B-A3B, an estimate), which comes off the room left for the model. Dec 1: the cost per 16k is read from the
    model's header (kv_gb_per_16k), so a hybrid model keeps more of itself on the card at big context sizes."""
    size = os.path.getsize(path) / 2**30; info = gguf_info(path); L = info['layers'] or 48
    room = vram_gb * 0.80 - 0.6                    # leave space for the context and the card's own needs
    room -= max(0, ctx - 16384) / 16384 * kv_gb_per_16k(info)
    if size <= room: return []
    if info['moe']:
        shared = size * 0.07                       # attention and other always-used parts stay on the card
        frac = max(0.0, min(1.0, (room - shared) / max(size - shared, 0.1)))
        return ['--n-cpu-moe', str(min(L, int(math.ceil(L * (1 - frac))) + 1))]
    return ['-ngl', str(max(0, int(L * room / size)))]

# ----------------------------------------------------------------------------- which Tesla the chat AI uses
# Automatic (the default): the chat AI lives on the M40 while pictures or 3D shapes are waiting; after 10 minutes with
# none, ComfyUI is stopped and the chat AI moves onto both Teslas (only when the model is too big for the M40 alone).
# New picture work moves it straight back. Manual: "M40" or "both" from the Models page, never changed by the panel.
GPU = {'target': 'both' if CFG.get('llm_device') == 'both' or (CFG.get('llm_device') == 'auto' and CFG.get('gpu_target') == 'both') else 'M40',
       'idle_since': None, 'note': '', 'switching': ''}       # remembered, so a panel restart knows where the chat AI is
GPU_LOCK = threading.Lock()
GPU_IDLE_MIN = 10
def llm_device(): return CFG.get('llm_device') if CFG.get('llm_device') in ('auto', 'M40', 'both') else 'auto'
CTX_CHOICES = (8192, 16384, 24576, 32768, 49152, 65536, 98304, 131072, 196608, 262144)   # Dec 1: up to Qwen3.6's own 262k
def ctx_for(both):
    """v34: the chat AI's context size (tokens) for the M40 alone or for both Teslas, from panel-config.json (ctx_m40, ctx_both)"""
    k, d = ('ctx_both', 32768) if both else ('ctx_m40', 16384)
    try: v = int(CFG.get(k) or d)
    except (TypeError, ValueError): v = d
    return min(CTX_CHOICES, key=lambda c: abs(c - v))
def queue_paused():
    """Queue\\PAUSED pauses the queue, unless it starts with "off" (how Claude resumes it: it can write files, not delete them)"""
    try:
        with open(J(QUEUE, 'PAUSED'), encoding='utf-8', errors='replace') as f: return not f.read(20).strip().lower().startswith('off')
    except OSError: return False
def image_work_waiting():
    n = 0
    if not queue_paused():
        n += sum(1 for j in queue_jobs() if j['stage'] != 'done' and not j['failed'])
    n += sum(1 for j in IMG_JOBS.values() if j.get('status') in ('waiting', 'drawing') and j.get('kind') != 'gemini')
    n += sum(1 for j in VIEW_JOBS.values() if j.get('status') not in ('done', 'failed') and j.get('engine') == 'local')
    n += sum(1 for j in CONCEPT_JOBS.values() if j.get('status') not in ('done', 'failed'))
    # runner tools that use ComfyUI between prompts (side paint, views, local try) count as picture work too
    # Nov 18 (Claude): side_paint2 was missing, so the 10-minute idle switch stopped ComfyUI 23 s after side paint 2 had started it
    if any('(%s)' % t in (RUNNER.get('busy') or '') for t in ('side_paint', 'side_paint2', 'views', 'local_try', 'review')): n += 1
    return n
def model_needs_both():
    models = llm_models()
    if not models: return False
    if roles_shared(): return True                     # E2: one card - the chat AI takes the card whenever pictures leave it
    if not _role_entry('pictures') or not _role_entry('chat'): return False
    m = CFG.get('llm_model') if CFG.get('llm_model') in models else models[0]
    return bool(fit_args(J(LLM_DIR, m), role_mem_gb('chat', 12), ctx_for(False)))
def gpu_switch(target, why):
    """move the chat AI between the M40 alone and both Teslas (ComfyUI is stopped while it uses both)"""
    with GPU_LOCK:
        if GPU['target'] == target: return
        GPU['switching'] = 'moving the chat AI to %s' % (_sn('both cards') if target == 'both' else _sn('the ⟨CHAT⟩'))
        plog(_sn('Chat AI card switch to %s: %s') % (target, why))
        sw = swap_begin(_sn('Chat AI card switch: moving the chat AI to %s') % (_sn('both cards (ComfyUI stops)') if target == 'both' else _sn('the ⟨CHAT⟩ (the ⟨PIC⟩ goes back to pictures)')), why)
        for n in ('llama', 'comfy'): swap_why(n, _sn('Chat AI card switch: ') + str(why))
        try:
            w = _sn('Chat AI card switch: ') + str(why)
            if target == 'both':
                svc_stop('comfy'); time.sleep(5)
                GPU['target'] = 'both'; swap_why('llama', w); svc_stop('llama'); time.sleep(3); swap_why('llama', w); svc_start('llama')
            else:
                GPU['target'] = 'M40'; swap_why('llama', w); svc_stop('llama'); time.sleep(3); swap_why('llama', w); svc_start('llama'); swap_why('comfy', w); svc_start('comfy')
            CFG['gpu_target'] = target; save_json(CFG_FILE, CFG)
            GPU['note'] = '%s %s (%s)' % (time.strftime('%H:%M'), _sn('Chat AI on both cards') if target == 'both' else _sn('Chat AI on the ⟨CHAT⟩, the ⟨PIC⟩ back on pictures'), why)
        finally:
            GPU['switching'] = ''; swap_end(sw)
def need_p40(why):
    """call before sending picture work to ComfyUI: if the chat AI has the P40, hand it back and wait for ComfyUI"""
    if GPU['target'] != 'both' or DEMO: return
    gpu_switch('M40', why)
    for _ in range(90):
        if port_open(8188): return
        time.sleep(2)
def gpu_loop():
    while True:
        time.sleep(30)
        try:
            if GPU.get('hold'): continue           # a speed test has the cards
            if llm_device() != 'auto':
                if GPU['target'] == 'both' and not port_open(8188) and llm_device() == 'M40': GPU['target'] = 'M40'
                continue
            waiting = image_work_waiting()
            if waiting:
                GPU['idle_since'] = None
                if GPU['target'] == 'both': gpu_switch('M40', '%d picture job%s waiting' % (waiting, '' if waiting == 1 else 's'))
                continue
            if GPU['idle_since'] is None: GPU['idle_since'] = time.time()
            idle = (time.time() - GPU['idle_since']) / 60
            cq = comfy_queue()                     # a paused queue can still be finishing a picture: never take the P40 while ComfyUI has work
            if cq and (cq['running'] or cq['pending']): GPU['idle_since'] = time.time(); continue
            if (GPU['target'] == 'M40' and idle >= GPU_IDLE_MIN and model_needs_both() and svc_running('llama')
                    and not LIVE.get('tps_now') and not COMFY_PROG.get('max') and not NIGHT.get('in_call')):
                gpu_switch('both', 'no pictures queued for %d minutes' % GPU_IDLE_MIN)
        except Exception as e:
            plog(_sn('Chat AI card switch check failed: %s') % e)

def llama_devices(exe):
    """v46d: llama.cpp's card list. Newer builds print it to stderr, so read both, with no CUDA_VISIBLE_DEVICES mask in the way."""
    env = cuda_env()                                  # Dec 8: the same mask the launches use, so CUDAn names match (blocked cards hidden)
    try:
        r = subprocess.run([exe, '--list-devices'], capture_output=True, text=True, timeout=30, env=env, creationflags=NOWIN)
        listing = (r.stdout or '') + (r.stderr or '')
    except (OSError, subprocess.SubprocessError): listing = ''
    return dict(re.findall(r'(CUDA\d+)\s*:\s*(.+?)\s*\(', listing))
def llama_cmd():
    exe = J(LLAMA_DIR, 'llama-server.exe'); models = llm_models()
    if not os.path.isfile(exe): return None, 'The chat AI is not installed in %s (run Setup-LocalAI).' % LLAMA_DIR
    if not models: return None, 'No .gguf chat model found in %s.' % LLM_DIR
    model = CFG.get('llm_model') if CFG.get('llm_model') in models else models[0]
    devs = llama_devices(exe)
    if not _role_entry('chat'): return None, 'This PC has no NVIDIA card for Minerva, so chat goes to the Neurons and then the online services.'
    hits = lambda role: [d for d, nm in sorted(devs.items()) if card_is(nm, role)]          # E2: by role, not by name
    p40 = (hits('pictures') or [None])[0]
    m40 = next((d for d in hits('chat') if d != p40), None) or (hits('chat') or [None])[0]     # two cards of the same model: the other one
    shared = roles_shared()
    if shared: p40 = None                                # one card: "both" means the chat AI has the whole card
    args = [exe, '-m', J(LLM_DIR, model), '-c', 'CTX', '--host', '127.0.0.1', '--port', '8080', '-ngl', '99', '--jinja', '--metrics']
    env = dict(os.environ, DISABLE_TELEMETRY='true', BLENDER_MCP_DISABLE_TELEMETRY='true', MCP_DISABLE_TELEMETRY='true', UV_OFFLINE='1')
    env = cuda_env(env)                               # Dec 8: blocked cards hidden (was: mask popped)
    if os.path.isfile(J(ROOT, 'mcp.json')): args += ['--mcp-servers-config', J(ROOT, 'mcp.json')]
    dev = llm_device(); dev = GPU['target'] if dev == 'auto' else dev
    both = dev == 'both' and p40 and m40 and not port_open(8188)
    ctx = ctx_for(bool(both)); args[args.index('CTX')] = str(ctx); LIVE['ctx'] = ctx     # v34: context size per Tesla mode
    cm, pm = role_mem_gb('chat', 12), role_mem_gb('pictures', 24)
    if shared and dev != 'both' and port_open(8188):     # E2: one card and ComfyUI has it: chat runs on the processor until the pictures are done
        fit = []; args = args[:args.index('-ngl')] + ['-ngl', '0'] + args[args.index('-ngl') + 2:]; m40 = None
    else: fit = fit_args(J(LLM_DIR, model), (cm + pm) if both else cm, ctx)
    if '-ngl' in fit: args = args[:args.index('-ngl')] + args[args.index('-ngl') + 2:]
    if both: args += ['--device', '%s,%s' % (p40, m40), '--tensor-split', '%g,%g' % (pm, cm)] + fit
    elif m40: args += ['--device', m40] + fit                  # the part that does not fit the chat card runs from system RAM
    elif shared: args += ['--device', 'none']
    plog('chat AI: %s, context %d, %s' % (model, ctx, ' '.join(fit) or 'fits on the card'))
    LIVE['llm_on'] = ['P40', 'M40'] if both else ['M40'] if m40 else ['P40'] if p40 else []
    return (args, LLAMA_DIR, env), None

def ps_script_cmd(script, extra=()):
    path = J(TOOLS, script)
    if not os.path.isfile(path): return None, '%s is missing from %s.' % (script, TOOLS)
    return (['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', path] + list(extra), TOOLS, dict(os.environ)), None

SERVICES = {
 'comfy':   {'title': 'ComfyUI',        'what': _sn('Pictures and 3D shapes, on the ⟨PIC⟩'), 'port': 8188, 'cmd': comfy_cmd, 'log': J(PLOGS, 'comfy.log')},
 'llama':   {'title': 'Minerva (local chat AI)',  'what': _sn('llama.cpp, on the ⟨CHAT⟩'),              'port': 8080, 'cmd': llama_cmd, 'log': J(PLOGS, 'llama.log')},
 'queue':   {'title': 'Asset queue',    'what': 'Builds queued assets end to end',          'match': r'Run-Queue\.ps1', 'cmd': lambda: ps_script_cmd('Run-Queue.ps1', ['-Watch']), 'log': J(QUEUE, 'Queue-Log.txt')},
 'mailbox': {'title': 'Gemini mailbox', 'what': 'Lets Claude ask Gemini on this PC',        'match': r'Gemini-Mailbox\.ps1', 'cmd': lambda: ps_script_cmd('Gemini-Mailbox.ps1'), 'log': J(ROOT, 'Ask-Gemini', 'Mailbox-Log.txt')},
 'gpuwatch': {'title': 'GPU-Watch log', 'what': 'Second-by-second record for crash checks', 'match': r'GPU-Watch(-v2)?\.ps1', 'cmd': lambda: ps_script_cmd('GPU-Watch.ps1'), 'log': J(LOGS, 'GPU-Watch-Log.csv')},
 'assetsync': {'title': 'Asset sync', 'what': 'Copies finished assets to the storage folder (%s)' % (' or '.join(site('storage.asset_sync') if isinstance(site('storage.asset_sync'), list) else [site('storage.asset_sync') or 'not set up'])), 'match': r'Sync-Assets\.ps1', 'cmd': lambda: ps_script_cmd('Sync-Assets.ps1', ['-Watch']), 'log': J(LOGS, 'Asset-Sync-Log.txt')},
}
def blender_cmd():
    exe = find_blender(); auto = J(TOOLS, 'blender_mcp_autostart.py')
    if not exe: return None, 'Blender was not found.'
    return ([exe] + (['--python', auto] if os.path.isfile(auto) else []), TOOLS, dict(os.environ)), None
SERVICES['blender'] = {'title': 'Blender (for Gemini and the chat AI)', 'what': 'Opens Blender with its tool link switched on. Only needed for hands-on Blender work',
                       'match': r'blender\.exe.*blender_mcp_autostart', 'cmd': blender_cmd, 'log': J(PLOGS, 'blender-console.log')}
START_ORDER = ('hwmon', 'gpuwatch', 'llama', 'comfy', 'queue', 'mailbox', 'assetsync', 'reference', 'embed')       # Blender is left out: it opens a window, start it when you need it
# LibreHardwareMonitor (CPU temperatures, fans, power). It needs administrator rights, so Local-Brain cannot simply
# launch it: Install-HardwareLog-AutoStart.bat (run once) registers a Windows task that is allowed to, and
# Local-Brain starts that task. "Running" = its sensor log was written in the last minute.
LHM_TASK = 'LocalAI-HardwareMonitor'
# lhm_newest(): see 90b_speed.py (one directory pass, remembered; this first copy was never called; removed Dec 2)
def lhm_alive():
    f = lhm_newest()
    return bool(f) and time.time() - os.path.getmtime(f) < 60
def lhm_start():
    if lhm_alive(): return 'Hardware monitor is already running.'
    if not os.path.isfile(J(LHM_DIR, 'LibreHardwareMonitor.exe')): return 'The hardware monitor is not installed (run C:\\LocalAI\\Tools\\Setup-HardwareLog.ps1).'
    if LHM_TASK not in run(['schtasks', '/query', '/tn', LHM_TASK], 15):
        msg = 'Double-click C:\\LocalAI\\Tools\\Install-HardwareLog-AutoStart.bat once (it asks for admin), so Local-Brain is allowed to start the hardware monitor.'
        SVC_NOTE['hwmon'] = msg; return msg
    run(['schtasks', '/run', '/tn', LHM_TASK], 20); SVC_NOTE['hwmon'] = ''
    plog('asked Windows to start the hardware monitor task')
    return 'Starting the hardware monitor.'
def lhm_stop():
    run(['schtasks', '/end', '/tn', LHM_TASK], 20)
    return 'Asked Windows to stop the hardware monitor. If it is still running, close it from its tray icon.'
# lhm_tidy(): see 90b_speed.py (keeps the last hour; this first copy was never called; removed Dec 2)
SERVICES['hwmon'] = {'title': 'Hardware monitor', 'what': 'LibreHardwareMonitor: CPU temperatures, load and power for the tiles at the top',
                     'alive': lhm_alive, 'start': lhm_start, 'stop': lhm_stop, 'log': J(PLOGS, 'panel.log')}
# ----------------------------------------------------------------------------- vision checker (Dec 8: on the vision PC, not the 1660)
# Picture questions (picture checks, the schedule reader, PC help, board pictures...) go to the VISION PC first: a Neuron with
# LM Studio (CFG vision_pc, default site.json cluster.vision_pc or cluster.eyes_pc = the MSI Thin) and its model vision_pc_model
# (Qwen3-VL 8B). While it answers, Local-Brain holds <pc>:lmstudio on the Callosum board (lb-vision); a chat that holds it makes
# the request wait for it (plain error), it is never pushed aside.
# This PC's own small vision server (Qwen3-VL 4B, llama.cpp, port 8081) is only a fallback, and only on the card set in
# vision_card ('off' by default; 'pictures' or 'chat' to allow the P40 / M40). A blocked card (cuda_env above) is refused.
# On its card it steps aside by itself:
#   - unloads when the card has less than VISION_LOW_MB free for 10 s (Unity or Blender want the memory)
#   - steps aside before the task runner starts Unity, if memory is tight
#   - loads again once there is room for it plus a margin for a full minute (and not within 2 min of an unload)
# Stopping it on the Services page switches the automatic loading off; starting it there switches it back on.
VISION_DIR = J(LLM_DIR, 'vision'); VISION_PORT = 8081; VISION_LOW_MB = 400; VISION_MARGIN_MB = 400
VISION_PACK = [
    {'name': 'Qwen3VL-4B-Instruct-Q4_K_M.gguf', 'gb': 2.5, 'what': 'the vision checker',
     'url': 'https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF/resolve/main/Qwen3VL-4B-Instruct-Q4_K_M.gguf'},
    {'name': 'mmproj-Qwen3VL-4B-Instruct-F16.gguf', 'gb': 0.8, 'what': 'its picture reader',
     'url': 'https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF/resolve/main/mmproj-Qwen3VL-4B-Instruct-F16.gguf'}]
VISION = {'state': 'off', 'note': '', 'low_since': None, 'room_since': None, 'unloaded_at': 0.0, 'hold': False, 'dev': None, 'checks': 0, 'last': '',
          'pc_busy': 0, 'pc_error': '', 'pc_last_ok': 0.0}
CFG.setdefault('vision_pc', site('cluster.vision_pc', '') or site('cluster.eyes_pc', '') or '')
CFG.setdefault('vision_pc_model', 'qwen/qwen3-vl-8b')
CFG.setdefault('vision_card', 'off')                 # this PC's own vision server: 'off' | 'pictures' | 'chat' | 'small' (never a blocked card)
VISION_PC_SIDE = 2048                                # longest side sent to the vision PC (a schedule strip or a contact sheet stays readable)
def vision_files():
    m, mm = (J(VISION_DIR, f['name']) for f in VISION_PACK)
    return (m, mm) if os.path.isfile(m) and os.path.isfile(mm) else None
def vision_local_role():
    """the card role this PC's own vision server may use, or None (off, unknown, or the blocked small card)"""
    r = str(CFG.get('vision_card') or 'off').lower()
    r = ROLE_OF_TOKEN.get(r.upper(), r) if r.upper() in ROLE_OF_TOKEN else r
    if r not in ('pictures', 'chat', 'small'): return None
    if r == 'small' and not CFG.get('vision_small_ok'): return None      # Codex review Dec 8: the small card only when the owner opts in, even unblocked
    e = _role_entry(r) or {}
    if card_blocked(e.get('name')): return None          # a blocked card (Block-1660.bat / site.json hub.blocked_cards): never
    return r
def vision_available():
    """True when a picture question has somewhere to go: the vision PC is set, or a local card + the files"""
    return bool(DEMO or CFG.get('vision_pc') or (vision_local_role() and vision_files()))
def vision_need_mb():
    f = vision_files()
    return (sum(os.path.getsize(x) for x in f) / 2**20 + 700) if f else 4100
def gpu_1660():
    """the card this PC's own vision server uses (name kept from before E2), or None when there is none"""
    r = vision_local_role()
    return gpu_role(r) if r else None
def vision_free_mb():
    g = gpu_1660()
    return None if not g or g.get('mem') is None or not g.get('mem_total') else g['mem_total'] - g['mem']
def vision_cmd():
    exe = J(LLAMA_DIR, 'llama-server.exe'); f = vision_files(); r = vision_local_role()
    if not r: return None, ('This PC\'s own vision checker is off (vision_card); pictures go to the vision PC %s.' % (CFG.get('vision_pc') or '(none set)'))
    if not os.path.isfile(exe): return None, 'llama.cpp is not installed in %s.' % LLAMA_DIR
    if not f: return None, 'The vision checker is not downloaded yet (Models page, or ask Claude).'
    if r == 'pictures':
        why = hub_p40_why('lb-vision') if 'hub_p40_why' in globals() else ''
        if why: return None, 'The pictures card is taken: ' + why
    devs = llama_devices(exe)
    VISION['dev'] = next((d for d, nm in devs.items() if card_is(nm, r) and not card_blocked(nm)), None)
    if not VISION['dev']: return None, 'llama.cpp does not see the %s (or it is the blocked small card).' % role_label(r)
    args = [exe, '-m', f[0], '--mmproj', f[1], '-c', '4096', '-np', '1', '-ngl', '99', '--device', VISION['dev'],
            '--host', '127.0.0.1', '--port', str(VISION_PORT), '--jinja']
    env = cuda_env()                                  # Dec 8: blocked cards hidden
    return (args, LLAMA_DIR, env), None
SERVICES['vision'] = {'title': 'Vision checker (this PC)', 'what': 'Fallback only: Qwen3-VL 4B on the card set in vision_card (off by default). Picture questions go to the vision PC first. Never on the small card',
                      'port': VISION_PORT, 'cmd': vision_cmd, 'log': J(PLOGS, 'vision-console.log')}
SY_DIR, SY_PORT = J(ROOT, 'Switchyard'), 4100        # Switchyard router service (code further down, near chat_once)
SERVICES['switchyard'] = {'title': 'Switchyard router (test)', 'what': "NVIDIA's open-source model router, used by the chat choice of the same name. Off unless you use it",
                          'port': SY_PORT, 'cmd': lambda: sy_cmd(), 'log': J(PLOGS, 'switchyard-console.log')}
# v40: the reference library (Kiwix) as a service: offline encyclopaedias and manuals from C:\LocalAI\Reference\Archives
REF_DIR = site('storage.reference_dir') or J(ROOT, 'Reference')      # E5: the storage location's Reference folder when one is set
def ref_cmd():
    kd = J(REF_DIR, 'kiwix-tools'); serve, manage = J(kd, 'kiwix-serve.exe'), J(kd, 'kiwix-manage.exe')
    if not os.path.isfile(serve): return None, 'The reference library is not set up (run Panel\\Get-Reference-Archives.bat).'
    zims = sorted(glob.glob(J(REF_DIR, 'Archives', '**', '*.zim'), recursive=True))
    if not zims: return None, 'No reference books yet (%s is empty): pick packs on the Library page.' % J(REF_DIR, 'Archives')
    lib = J(REF_DIR, 'library.xml')
    try:
        if os.path.isfile(lib): os.remove(lib)
        for z in zims: subprocess.run([manage, lib, 'add', z], capture_output=True, timeout=120, creationflags=NOWIN)
    except Exception as e: return None, 'Could not list the books: %s' % e
    return ([serve, '--library', '--port=8095', lib], REF_DIR, dict(os.environ)), None
SERVICES['reference'] = {'title': 'Reference library', 'what': 'Offline encyclopaedias and manuals (Kiwix) for you and the AI: http://this-PC:8095',
                         'port': 8095, 'cmd': ref_cmd, 'log': J(PLOGS, 'reference-console.log')}
# v41: meaning search. A small embedding model (Qwen3-Embedding-0.6B) on the M40 since Nov 24 (or the CPU) turns library passages into vectors
EMBED_DIR, EMBED_PORT, EMBED_DIMS = J(LLM_DIR, 'embed'), 8083, 256
def embed_files(): return sorted(glob.glob(J(EMBED_DIR, '*.gguf')))
def embed_cmd():
    exe = J(LLAMA_DIR, 'llama-server.exe'); f = embed_files()
    if not os.path.isfile(exe): return None, 'llama.cpp is not installed.'
    if not f: return None, 'No embedding model in %s.' % EMBED_DIR
    # Nov 24: on the M40 (the chat card) by default, smaller batches so it fits beside the chat model (~1.2 GB measured). It ran on the
    # GTX 1660 SUPER before; embedding a big library there crashed the Dell twice on Nov 24 (0x116, the 1660's riser). embed_card:
    # 'chat' (default) | 'small' (the 1660 - only once the riser is fixed) | 'cpu'. A card with less than EMBED_NEED_MIB free -> the CPU.
    args = [exe, '-m', f[0], '--embedding', '--pooling', 'last', '--host', '127.0.0.1', '--port', str(EMBED_PORT),
            '-c', '4096', '-b', '1024', '-ub', '1024', '--parallel', '2']
    env = cuda_env()                                  # Dec 8: blocked cards hidden
    try:      # the device list goes to stderr in newer llama.cpp builds, so read both
        r = subprocess.run([exe, '--list-devices'], capture_output=True, text=True, timeout=30, env=env, creationflags=NOWIN)
        listing = (r.stdout or '') + (r.stderr or '')
    except (OSError, subprocess.SubprocessError): listing = ''
    devs, free = {}, {}
    for d, nm, fr in re.findall(r'(CUDA\d+)\s*:\s*(.+?)\s*\((?:\d+\s*MiB,\s*(\d+)\s*MiB free)?', listing):
        devs[d] = nm; free[d] = int(fr) if fr else None
    want = str(CFG.get('embed_card') or 'chat')
    dev = None if want == 'cpu' else next((d for d, nm in devs.items() if card_is(nm, want)), None)
    why = ''
    if dev and free.get(dev) is not None and free[dev] < EMBED_NEED_MIB: why = ' (%s has only %d MiB free)' % (devs[dev], free[dev]); dev = None
    args += ['--device', dev, '-ngl', '99'] if dev else ['-ngl', '0']
    plog('meaning search: devices %s -> %s%s' % (devs or 'none listed', '%s (%s)' % (dev, devs[dev]) if dev else 'the CPU', why))
    return (args, LLAMA_DIR, env), None
CFG.setdefault('embed_card', 'chat')
EMBED_NEED_MIB = 1400
SERVICES['embed'] = {'title': 'Meaning search', 'what': 'Small embedding model (on the chat card, beside the chat AI) so library search finds passages by meaning, not only by the same words',
                     'port': EMBED_PORT, 'cmd': embed_cmd, 'log': J(PLOGS, 'embed-console.log')}
def vision_unload(why):
    if svc_running('vision'): swap_why('vision', why); svc_stop('vision'); plog('vision checker unloaded: ' + why)
    VISION.update(state='stepped aside', note=why, unloaded_at=time.time(), low_since=None, room_since=None)
def vision_loop():
    while True:
        time.sleep(5)
        try:
            if DEMO: continue
            if not vision_local_role():                  # Dec 8: no local card allowed: never load here, and unload one that is running
                if svc_running('vision') or (PROCS.get('vision') is not None and PROCS['vision'].poll() is None):
                    vision_unload('this PC\'s own vision checker is off (vision_card), and never on the small card')
                VISION.update(state='on the vision PC' if CFG.get('vision_pc') else 'off', note=VISION.get('pc_error') or '')
                continue
            if not vision_files(): VISION['state'] = 'not installed'; continue
            free = vision_free_mb(); up = svc_running('vision'); t = time.time()
            if free is None: continue
            if VISION['hold']:
                if up: vision_unload('the task runner is using Unity on the %s' % role_label(vision_local_role()))
                continue
            if up:
                VISION['room_since'] = None
                if VISION['state'] != 'ready': VISION.update(state='ready', note='')
                if free < VISION_LOW_MB:
                    VISION['low_since'] = VISION['low_since'] or t
                    if t - VISION['low_since'] >= 10:
                        vision_unload('the %s ran short of memory (%d MB free) - something else needed it' % (role_label(vision_local_role()), free))
                else: VISION['low_since'] = None
                continue
            if not CFG.get('vision_auto', True): VISION.update(state='off', note='switched off on the Services page'); continue
            if PROCS.get('vision') is not None and PROCS['vision'].poll() is None: VISION['state'] = 'loading'; continue
            if CFG.get('vision_pc'): VISION.update(state='on the vision PC', note=''); continue    # the local one loads only when a question needs it
            if free >= vision_need_mb() + VISION_MARGIN_MB and t - VISION['unloaded_at'] >= 120:
                VISION['room_since'] = VISION['room_since'] or t
                if t - VISION['room_since'] >= 60:
                    swap_why('vision', 'the %s has room again: ready for picture checks' % role_label(vision_local_role()))
                    msg = svc_start('vision'); VISION.update(state='loading', note='', room_since=None); plog('vision checker: ' + msg)
            else:
                VISION['room_since'] = None
                if VISION['state'] not in ('stepped aside',): VISION.update(state='waiting for room', note='%d MB free on the %s, needs about %d' % (free, role_label(vision_local_role()), vision_need_mb() + VISION_MARGIN_MB))
        except Exception as e:
            plog('vision checker watch failed: %r' % e)
def vision_hold(on):
    """the task runner calls this around Unity work: the checker steps aside only if the card is tight"""
    if not on: VISION['hold'] = False; return
    free = vision_free_mb()
    if svc_running('vision') and free is not None and free < 2000:
        VISION['hold'] = True; vision_unload('making room for Unity')
def vision_state():
    f = vision_files(); g = gpu_1660()
    files = [{'name': x['name'], 'gb': x['gb'], 'have': os.path.isfile(J(VISION_DIR, x['name'])), 'status': (DOWNLOADS.get(x['name']) or {}).get('status', ''),
              'done': (DOWNLOADS.get(x['name']) or {}).get('done', 0), 'total': (DOWNLOADS.get(x['name']) or {}).get('total', 0),
              'error': (DOWNLOADS.get(x['name']) or {}).get('error', '')} for x in VISION_PACK]
    return {'installed': bool(f), 'up': svc_running('vision'), 'auto': CFG.get('vision_auto', True), 'state': VISION['state'], 'note': VISION['note'],
            'free_mb': vision_free_mb(), 'need_mb': round(vision_need_mb()), 'card': g and g.get('name'), 'checks': VISION['checks'], 'last': VISION['last'], 'files': files,
            'pc': CFG.get('vision_pc') or '', 'pc_model': CFG.get('vision_pc_model') or '', 'pc_ready': bool(vision_pc_node()), 'pc_error': VISION.get('pc_error') or '',
            'local_card': vision_local_role() or 'off', 'blocked_cards': blocked_tokens()}
def vision_install():
    if vision_files(): return {'message': 'The vision checker is already downloaded.'}
    n = 0
    for x in VISION_PACK:
        if os.path.isfile(J(VISION_DIR, x['name'])) or (DOWNLOADS.get(x['name']) or {}).get('status') == 'downloading': continue
        download_start({'url': x['url'], 'folder': _sn('Vision checker (⟨SMALL⟩)')}); n += 1
    return {'message': _sn('Downloading %d file%s (about 3.3 GB). It loads onto the ⟨SMALL⟩ by itself once done.') % (n, '' if n == 1 else 's')}
def vision_pc_res():
    """the Callosum name of the vision PC's LM Studio, e.g. thin:lmstudio"""
    pc = CFG.get('vision_pc') or ''
    f = globals().get('cb_pc')
    return '%s:lmstudio' % (f(pc) if f else re.sub(r'^desktop-', '', str(pc).lower()))
def vision_pc_node():
    """(node id, chat role, PC name) of the vision PC when it is online and its LM Studio answers, else None"""
    want = str(CFG.get('vision_pc') or '').lower()
    if not want or 'NODES' not in globals(): return None
    with NODE_LOCK:
        for nid, live in NODES.items():
            b = (live or {}).get('beat') or {}
            if str(b.get('name', '')).lower() == want and node_online(live):
                role = node_chat_role(live)
                if role: return nid, role, b.get('name', '')
    return None
def _vision_img(p, side=VISION_PC_SIDE):
    """one picture as a data URL; bigger than side px -> shrunk (sharp enough for printed text at 2048)"""
    try:
        from PIL import Image
        import io as _vio
        im = Image.open(p)
        if max(im.size) > side or im.mode not in ('RGB', 'L'):
            im = im.convert('RGB'); im.thumbnail((side, side), Image.LANCZOS); b = _vio.BytesIO(); im.save(b, 'JPEG', quality=92)
            return {'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + base64.b64encode(b.getvalue()).decode()}}
    except Exception: pass
    with open(p, 'rb') as f: b64 = base64.b64encode(f.read()).decode()
    return {'type': 'image_url', 'image_url': {'url': 'data:%s;base64,%s' % ('image/jpeg' if p.lower().endswith(('.jpg', '.jpeg')) else 'image/png', b64)}}
def vision_pc_ask(pics, question, max_tokens=500, timeout=600):
    """one answer from the vision PC (LM Studio) -> {'answer', 'seconds', 'by'}. Raises RuntimeError in plain words."""
    pc = CFG.get('vision_pc') or ''
    if not pc: raise RuntimeError('No vision PC is set (vision_pc).')
    f = globals().get('cb_chat_holder')
    e = f(vision_pc_res()) if f else None
    if e: raise RuntimeError('%s holds %s on the Callosum board (%s, until %s): the picture question waits for it.' % (e.get('chat'), vision_pc_res(), e.get('doing') or 'no note', e.get('done_by') or '?'))
    n = vision_pc_node()
    if not n: raise RuntimeError('The vision PC %s is off, asleep or its LM Studio is not ready (Neurons page).' % pc)
    nid, role, name = n
    model = str(CFG.get('vision_pc_model') or '')
    if model and role.get('models') and model not in role['models']:
        raise RuntimeError('%s does not have the vision model %s in LM Studio.' % (name, model))
    body = {'model': model, 'messages': [{'role': 'user', 'content': [_vision_img(p) for p in pics] + [{'type': 'text', 'text': question}]}],
            'max_tokens': int(max_tokens), 'temperature': 0.1, 'stream': False, 'chat_template_kwargs': {'enable_thinking': False}}
    with NODE_LOCK: NODE_BUSY[nid] = NODE_BUSY.get(nid, 0) + 1; NODE_GIVEN[nid] = time.time()
    VISION['pc_busy'] = VISION.get('pc_busy', 0) + 1
    t0 = time.time()
    try:
        node_probe(nid, role)
        req = urllib.request.Request(node_url(nid, role), headers={'Content-Type': 'application/json', 'User-Agent': 'Local-Brain'}, data=json.dumps(body).encode())
        with NODE_OPENER.open(req, timeout=timeout) as r: d = json.loads(r.read().decode('utf-8', 'replace'))
        ans = ((d.get('choices') or [{}])[0].get('message') or {}).get('content') or ''
        if not isinstance(ans, str) or not ans.strip(): raise ValueError('empty answer')
    except Exception as e:
        node_done(nid, False)
        if node_conn_failed(e): node_unreach(nid, e); VISION['pc_error'] = '%s could not be reached: %s' % (name, clean_err(e))
        else: VISION['pc_error'] = '%s could not answer: %s' % (name, clean_err(e))
        raise RuntimeError(VISION['pc_error'])
    finally: VISION['pc_busy'] = max(0, VISION.get('pc_busy', 1) - 1)
    u = d.get('usage') or {}
    node_done(nid, True, u.get('completion_tokens') or len(ans) // 4, time.time() - t0, u.get('prompt_tokens') or 0, model)
    VISION['pc_error'] = ''; VISION['pc_last_ok'] = time.time()
    return {'answer': ans.strip(), 'seconds': round(time.time() - t0, 1), 'by': '%s (%s)' % (name, model)}
def vision_ask(path, question, max_tokens=500, wait=150, extra=None):
    """asks about one picture (a file inside C:\\LocalAI): the vision PC first, then this PC's own vision server only on an allowed
    card (vision_card; never the small card). Plain-words error when neither can answer."""
    if not inside(path, ROOT) or not os.path.isfile(path): raise RuntimeError('Picture not found inside %s: %s' % (ROOT, path))
    pics = [p for p in (extra or []) if p and os.path.isfile(p)] + [path]
    tried = []
    if CFG.get('vision_pc'):
        try:
            r = vision_pc_ask(pics, question, max_tokens)
            VISION['checks'] += 1; VISION['last'] = '%s: %s' % (os.path.basename(path), r['answer'][:120])
            try: usage_add('local', 'vision_checks', r['seconds'])
            except Exception: pass
            return dict(r, picture=path)
        except RuntimeError as e: tried.append(str(e))
    r = vision_local_role()
    if not r: raise RuntimeError(' '.join(tried) or 'No vision checker: set the vision PC (vision_pc) or a card for this PC\'s own one (vision_card).')
    if not vision_files(): raise RuntimeError(' '.join(tried + ['This PC\'s own vision checker is not downloaded.']))
    if not svc_running('vision'):
        free = vision_free_mb()
        if VISION['hold'] or (free is not None and free < vision_need_mb() + 300):
            raise RuntimeError(' '.join(tried + ['The %s is busy right now (%s MB free, needs about %d).' % (role_label(r), free, vision_need_mb())]))
        if not (PROCS.get('vision') is not None and PROCS['vision'].poll() is None):
            swap_why('vision', 'a picture check'); msg = svc_start('vision')
            if PROCS.get('vision') is None or PROCS['vision'].poll() is not None: raise RuntimeError(' '.join(tried + [str(msg)]))
        t0 = time.time()
        while time.time() - t0 < wait and not svc_running('vision'): time.sleep(2)
    for _ in range(60):                       # the port opens before the model has finished loading
        try:
            if http_json('http://127.0.0.1:%d/health' % VISION_PORT, timeout=5).get('status') == 'ok': break
        except Exception: pass
        time.sleep(2)
    def img(p):                                # v34b: more than one picture (a reference first, then the one to check)
        with open(p, 'rb') as f: b64 = base64.b64encode(f.read()).decode()
        return {'type': 'image_url', 'image_url': {'url': 'data:%s;base64,%s' % ('image/jpeg' if p.lower().endswith(('.jpg', '.jpeg')) else 'image/png', b64)}}
    t0 = time.time()
    r = http_json('http://127.0.0.1:%d/v1/chat/completions' % VISION_PORT,
                  {'messages': [{'role': 'user', 'content': [img(p) for p in pics] + [{'type': 'text', 'text': question}]}],
                   'temperature': 0.2, 'max_tokens': int(max_tokens)}, timeout=300)
    ans = ((r.get('choices') or [{}])[0].get('message') or {}).get('content') or ''
    VISION['checks'] += 1; VISION['last'] = '%s: %s' % (os.path.basename(path), ans.strip()[:120])
    try: usage_add('local', 'vision_checks', time.time() - t0)
    except Exception: pass
    return {'answer': ans.strip(), 'seconds': round(time.time() - t0, 1), 'picture': path, 'by': 'this PC (%s)' % role_label(r)}

def start_everything():
    # while the chat AI holds both Teslas, ComfyUI stays off (the switch starts it again when pictures are waiting)
    return ' '.join(svc_start(n) for n in START_ORDER if not (n == 'comfy' and GPU['target'] == 'both'))
def stop_everything():
    return ' '.join(svc_stop(n) for n in ('queue', 'mailbox', 'comfy', 'llama', 'vision', 'switchyard', 'gpuwatch', 'assetsync'))
def start_all_when_ready():
    """--start-all: wait for the first look at what is already running (so nothing is started twice), then start the rest"""
    for _ in range(60):
        if SCAN.get('scanned') or not WIN: break
        time.sleep(0.5)
    plog('start-all: ' + start_everything())
PROCS = {}                      # name -> Popen started by the panel
SVC_BREAKAWAY = 0x01000000 if WIN else 0     # CREATE_BREAKAWAY_FROM_JOB
SCAN = {'cmdlines': '', 'pids': {}}
SVC_NOTE = {}                   # name -> last message (errors, "started outside the panel")
DEMO_UP = {'comfy': True, 'llama': True, 'queue': True, 'mailbox': False, 'gpuwatch': True}

def scan_loop():
    """every few seconds: which helper scripts are running (also ones started outside the panel)"""
    while True:
      try:                                     # audit A14: one bad pass must not end the scan for good
        if WIN and not DEMO:
            out = powershell("Get-CimInstance Win32_Process -Filter \"Name='powershell.exe' OR Name='python.exe' OR Name='llama-server.exe' OR Name='blender.exe'\" | "
                             "ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }", 30)
            pids = {}
            for name, s in SERVICES.items():
                if 'match' in s:
                    pids[name] = [int(l.split('\t')[0]) for l in out.splitlines() if '\t' in l and re.search(s['match'], l) and 'Get-CimInstance' not in l]
            with LOCK: SCAN.update(cmdlines=out, pids=pids, scanned=True)
      except Exception as e: plog('process scan failed: %r' % e)
      time.sleep(6)

def svc_running(name):
    if DEMO: return DEMO_UP.get(name, False)
    s = SERVICES[name]; p = PROCS.get(name)
    if 'alive' in s: return s['alive']()
    if 'port' in s: return port_open(s['port'])
    return bool(SCAN['pids'].get(name)) or (p is not None and p.poll() is None)

def svc_state():
    out = [{'name': 'runner', 'title': 'Claude task runner', 'up': bool(CFG.get('runner', True)), 'starting': False, 'owned': True,
            'what': 'Runs approved build tools (Blender scripts, Unity check) when Claude asks',
            'note': ('Working on ' + RUNNER['busy']) if RUNNER['busy'] else ('Last: ' + RUNNER['last']) if RUNNER['last'] else ''}]
    return svc_state_ext() + out
def svc_state_ext():
    out = []
    for name, s in SERVICES.items():
        p = PROCS.get(name); mine = p is not None and p.poll() is None
        up = svc_running(name)
        starting = mine and not up and 'port' in s
        out.append({'name': name, 'title': s['title'], 'what': s['what'], 'up': up, 'starting': starting,
                    'owned': mine or DEMO, 'note': SVC_NOTE.get(name, '')})
    return out

def svc_start(name):
    if name == 'runner': CFG['runner'] = True; save_json(CFG_FILE, CFG); return 'The task runner is on.'
    if DEMO: DEMO_UP[name] = True; return 'Started (demo).'
    if 'start' in SERVICES[name]: return SERVICES[name]['start']()
    if name == 'comfy' and GPU['target'] == 'both' and not GPU['switching']:
        threading.Thread(target=gpu_switch, args=('M40', 'ComfyUI started by hand'), daemon=True).start()
        return _sn('The chat AI is using the ⟨PIC⟩: moving it back to the ⟨CHAT⟩, then starting ComfyUI (about a minute).')
    if svc_running(name): return '%s is already running.' % SERVICES[name]['title']
    spec, err = SERVICES[name]['cmd']()
    if err: SVC_NOTE[name] = err; return err
    args, cwd, env = spec
    logf = J(PLOGS, name + '.log') if name in ('comfy', 'llama') else J(PLOGS, name + '-console.log')
    log_rotate(logf)                           # audit A17: gpuwatch-console.log had reached 70 MB
    with open(logf, 'ab') as f:
        f.write(('\n===== started by the panel %s =====\n' % time.strftime('%Y-%m-%d %H:%M:%S')).encode())
        # Dec 8: out of any job (CREATE_BREAKAWAY_FROM_JOB), like the panel's own restarts. On Dec 5 GPU-Watch and the asset sync
        # sat in the job of a program that had started the panel; when that program updated itself, Windows ended them too
        try: PROCS[name] = subprocess.Popen(args, cwd=cwd, env=env, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=NOWIN | SVC_BREAKAWAY)
        except OSError:                        # the job does not allow leaving it: start it the old way
            PROCS[name] = subprocess.Popen(args, cwd=cwd, env=env, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=NOWIN)
    SVC_NOTE[name] = ''
    plog('started %s (pid %d)' % (name, PROCS[name].pid))
    if name in ('llama', 'vision', 'comfy'): swap_service_started(name)       # v34b: the swap bar
    return 'Starting %s.' % SERVICES[name]['title']

def pids_on_port(port):
    pids = set()
    for line in run(['netstat', '-ano', '-p', 'TCP'], 15).splitlines():
        p = line.split()
        if len(p) >= 5 and p[1].endswith(':%d' % port) and p[3] == 'LISTENING' and p[4].isdigit(): pids.add(int(p[4]))
    return pids

def svc_stop(name):
    if name == 'runner': CFG['runner'] = False; save_json(CFG_FILE, CFG); return 'The task runner is off. Requests wait until you start it again.'
    if DEMO: DEMO_UP[name] = False; return 'Stopped (demo).'
    try: swap_service_stopping(name)                                       # v34b: the swap bar
    except Exception as e: plog('swap note failed: %r' % e)
    s = SERVICES[name]; pids = set()
    if 'stop' in s: return s['stop']()
    p = PROCS.pop(name, None)
    if p is not None and p.poll() is None: pids.add(p.pid)
    if 'port' in s: pids |= pids_on_port(s['port'])
    pids |= set(SCAN['pids'].get(name, []))
    pids.discard(os.getpid())
    for pid in pids: run(['taskkill', '/PID', str(pid), '/T', '/F'], 15)
    with LOCK: SCAN['pids'][name] = []
    plog('stopped %s (pids %s)' % (name, sorted(pids)))
    return ('Stopped %s.' % s['title']) if pids else ('%s was not running.' % s['title'])

def svc_log(name, lines=150):
    if name == 'panel': return tail(J(PLOGS, 'panel.log'), lines)
    if name == 'runner': return tail(J(PLOGS, 'runner.log'), lines) or 'No requests yet.'
    s = SERVICES.get(name)
    if not s: return ''
    if DEMO:
        return '\n'.join('%s  [%s] demo output line %d' % (now(), name, i) for i in range(1, 30))
    text = tail(s['log'], lines)
    if name in ('comfy', 'llama') and not text.strip() and svc_running(name):
        return ('%s is running, but it was started outside the panel, so its output went to its own window.\n'
                'Stop it and start it again from here to see its output in this box.') % s['title']
    return text


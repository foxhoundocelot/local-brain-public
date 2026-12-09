# lb_extras.py - additions to Local-Brain kept OUT of panel.py, so two Claude chats can work on the panel at once without
# overwriting each other. panel.py loads it near the end:  import lb_extras; lb_extras.setup(globals())
# It only adds: routes under /api/x/..., runner tools named x_..., chat / agent tools, a script tag in the page, its own loops.
#   - Test harness: tests any chat model (the Dell's loaded one, or any model on a Neuron) with 10 checks in 5 groups and a
#     speed run; side by side on the Models page; models nobody tested get tested at night when their PC is idle.
#   - Shop bench (block D, read-only part): what is plugged into the shop laptop, and a backup of an ESP chip's flash.
#     Writing a chip is NOT here: that needs the owner's Allow on that PC (later).
import os, re, json, time, threading, subprocess, tempfile, ast, sys, random

G = {}                                       # panel.py's globals
VERSION = 'x6'
HERE = os.path.dirname(os.path.abspath(__file__))

def g(name): return G[name]
def _sn(s): return G['_sn'](s) if '_sn' in G else s      # E1: names from site.json (the split panel has _n)
def plog(m): G['plog']('x: ' + m)

# ============================================================================ test harness
FILLER = ('The night shift moved crates of resistors from the loading dock to shelf B. Somebody left a soldering iron on, '
          'so the fire alarm was tested twice. The forklift battery was swapped at noon and the coffee machine was descaled. ')
def _needle_prompt():
    parts = [FILLER] * 45
    parts.insert(23, 'Important: the code for the shop door is 4719. ')
    return ('Read this log, then answer the question at the end.\n\n' + ''.join(parts) +
            '\n\nQuestion: what is the code for the shop door? Answer with the number only.')
SAFE_IMPORTS = {'math', 'itertools', 'collections', 'functools', 're', 'string', 'heapq', 'bisect'}
BAD_NAMES = {'open', 'exec', 'eval', 'compile', '__import__', 'input', 'globals', 'locals', 'getattr', 'setattr', 'delattr', 'vars',
             'breakpoint', 'exit', 'quit', 'help', 'memoryview', 'object'}
def code_from(ans):
    m = re.findall(r'```(?:python|py)?\s*\n(.*?)```', ans, re.S)
    return (m[0] if m else ans).strip()
def code_safe(src):
    """only plain functions using a few harmless modules: no files, network, OS or attribute tricks"""
    try: tree = ast.parse(src)
    except SyntaxError as e: return 'it does not parse: %s' % e
    for n in ast.walk(tree):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            mods = [a.name.split('.')[0] for a in n.names] if isinstance(n, ast.Import) else [(n.module or '').split('.')[0]]
            if any(m not in SAFE_IMPORTS for m in mods): return 'imports %s' % ', '.join(mods)
        if isinstance(n, ast.Name) and n.id in BAD_NAMES: return 'uses %s' % n.id
        if isinstance(n, ast.Attribute) and n.attr.startswith('_'): return 'uses %s' % n.attr
    return ''
def code_run(src, tests):
    bad = code_safe(src)
    if bad: return False, 'not run: ' + bad
    exe = sys.executable.replace('pythonw.exe', 'python.exe')
    prog = src + '\n\nimport sys\nok = 0\n' + ''.join('try:\n    ok += (%s)\nexcept Exception:\n    pass\n' % t for t in tests) + 'print("PASSED", ok)\n'
    d = tempfile.mkdtemp(prefix='lbh_')
    try:
        f = os.path.join(d, 't.py')
        with open(f, 'w', encoding='utf-8') as fh: fh.write(prog)
        r = subprocess.run([exe, '-I', '-S', f], capture_output=True, text=True, timeout=10, cwd=d, creationflags=G.get('NOWIN', 0), stdin=subprocess.DEVNULL)
        m = re.search(r'PASSED (\d+)', r.stdout or '')
        n = int(m.group(1)) if m else 0
        return n == len(tests), '%d of %d test cases%s' % (n, len(tests), ('; ' + (r.stderr or '').strip().splitlines()[-1][:120]) if not m and (r.stderr or '').strip() else '')
    except subprocess.TimeoutExpired: return False, 'ran past 10 s'
    finally:
        try:
            for x in os.listdir(d): os.remove(os.path.join(d, x))
            os.rmdir(d)
        except OSError: pass
def _json_ok(a):
    try: v = G['find_json'](a, '{')
    except Exception: return False
    return isinstance(v, dict) and set(v) == {'part', 'volts', 'in_stock'} and isinstance(v['volts'], (int, float)) and abs(v['volts'] - 3.3) < 1e-6 and v['in_stock'] is True
def _tool_ok(a):
    try: v = G['find_json'](a, '{')
    except Exception: return False
    return isinstance(v, dict) and v.get('tool') == 'node_detail' and 'msi' in json.dumps(v.get('args', {})).lower()
def _rules_ok(a):
    lines = [l.strip() for l in a.strip().splitlines() if l.strip()]
    return len(lines) == 3 and all(l.startswith('- ') and len(l[2:].split()) <= 8 for l in lines)
HARNESS = [
 ('code', 'Longest run', 'Write a Python function `longest_run(nums)` that returns the length of the longest strictly increasing run of '
  'neighbouring numbers in the list (an empty list gives 0). Only the code, in one code block.', 900,
  lambda a: code_run(code_from(a), ['longest_run([1,2,3,1,2]) == 3', 'longest_run([]) == 0', 'longest_run([5,4,3]) == 1', 'longest_run([1,3,5,7,9,2]) == 5', 'longest_run([2,2,2]) == 1'])),
 ('code', 'Roman numerals', 'Write a Python function `roman_to_int(s)` that turns a Roman numeral like "MCMXCIV" into an int. Only the code, in one code block.', 900,
  lambda a: code_run(code_from(a), ['roman_to_int("III") == 3', 'roman_to_int("IV") == 4', 'roman_to_int("LVIII") == 58', 'roman_to_int("MCMXCIV") == 1994', 'roman_to_int("XLIX") == 49'])),
 ('format', 'Strict JSON', 'Reply with ONLY a JSON object with exactly these keys and nothing else: part = "ESP32-S3", volts = 3.3 (a number), in_stock = true.', 200,
  lambda a: (_json_ok(a), '')),
 ('format', 'Three bullets', 'Give exactly three tips for soldering SMD parts. Each line starts with "- " and has at most 8 words. No other text.', 200,
  lambda a: (_rules_ok(a), '')),
 ('format', 'One word', 'Reply with the word READY and nothing else.', 20, lambda a: (a.strip().strip('.').strip() == 'READY', '')),
 ('tools', 'Pick the tool', 'You can call these tools: cluster_status(), node_detail(name), queue_status(limit), services_status(), recent_log(which). '
  'Which ONE call tells you how hot the MSI laptop\'s graphics card is? Answer only as JSON: {"tool": "...", "args": {...}}', 150, lambda a: (_tool_ok(a), '')),
 ('reasoning', 'Battery pack', 'A battery pack has 4 cells in series and 3 in parallel. Each cell is 3.7 V and 2500 mAh. How many watt-hours is the pack? '
  'Answer with the number only.', 400, lambda a: (bool(re.search(r'(?<![\d.])111(\.0+)?(?![\d])', a)) and len(a) < 400, '')),
 ('reasoning', 'Logic', 'All bloops are razzies. Some razzies are lazzies. Must some bloops be lazzies? Answer yes or no only.', 300,
  lambda a: (bool(re.match(r'^\W*no\b', a.strip(), re.I)), '')),
 ('reasoning', 'C++', 'In C++, which keyword after a member function\'s parameter list promises it will not change the object? One word only.', 30,
  lambda a: (bool(re.match(r'^\W*`?const`?\W*$', a.strip(), re.I)), '')),
 ('memory', 'Long read', None, 30, lambda a: ('4719' in a and len(a) < 200, '')),
]
SPEED_PROMPT = 'Write about 200 words on why chunky voxel art suits small indie games.'
HX = {'running': None, 'queue': [], 'log': []}
def h_file(): return os.path.join(G['PANEL_DIR'], 'harness.json')
def h_load(): return G['load_json'](h_file(), {})
def h_key(pc, model): return '%s|%s' % (pc, model)
def h_ask(target, msgs, max_tokens):
    """(answer, seconds) from the Dell's loaded chat AI or from one model on a Neuron"""
    t0 = time.time(); max_tokens = max(max_tokens * 3, 2000)    # room for thinking models (Qwen3, gpt-oss) to think first
    if target['pc'] == 'Dell':
        a = G['chat_once'](msgs, None, None, timeout=300, max_tokens=max_tokens)
    else:
        a = G['node_chat_once'](msgs, target['nid'], max_tokens=max_tokens, timeout=300, model=target['model'])[0]
    a = re.sub(r'<think>.*?</think>', '', a or '', flags=re.S)       # thinking models: judge the answer, not the thinking
    a = re.sub(r'^.*</think>', '', a, flags=re.S).strip()             # (an opening tag the server already removed)
    return a, time.time() - t0
def h_targets():
    """every chat model the harness can reach right now: the Dell's loaded one and each Neuron's chat models"""
    out = []
    try:
        if G['svc_running']('llama'): out.append({'pc': 'Dell', 'nid': None, 'model': G['CFG'].get('llm_model') or (G['llm_models']() or ['?'])[0]})
    except Exception: pass
    with G['NODE_LOCK']:
        items = list(G['NODES'].items())
    for nid, live in items:
        if not G['node_online'](live): continue
        for r in (live.get('beat') or {}).get('roles') or []:
            if r.get('role') == 'chat' and r.get('state') in ('ready', 'standby'):
                for m in r.get('models') or []:
                    if not re.search(r'embed|mmproj|whisper', m, re.I): out.append({'pc': G['node_label'](nid) or nid, 'nid': nid, 'model': m})
    return out
def h_run(target):
    key = h_key(target['pc'], target['model']); HX['running'] = key; t00 = time.time(); res = []
    plog('harness: testing %s' % key)
    try:
        slow = 0
        for cat, name, prompt, mt, check in HARNESS:
            p = prompt or _needle_prompt()
            if slow >= 2:                                   # two answers past 5 minutes: this PC is too slow for this model
                res.append({'cat': cat, 'name': name, 'ok': False, 'why': 'skipped: too slow on this PC', 'secs': 0, 'answer': ''}); continue
            try:
                a, secs = h_ask(target, [{'role': 'user', 'content': p}], mt)
                ok, why = check(a); slow = 0
            except Exception as e:
                a, secs, ok, why = 'error: %s' % e, 0, False, str(e)[:120]
                if re.search(r'time ?d? ?out|timed out', str(e), re.I): slow += 1
            res.append({'cat': cat, 'name': name, 'ok': bool(ok), 'why': why, 'secs': round(secs, 1), 'answer': a[:400]})
        try:
            a, secs = h_ask(target, [{'role': 'user', 'content': SPEED_PROMPT}], 320)
            tps = round(G['guess_tokens'](a) / secs, 1) if secs > 0.5 and len(a) > 200 else None
        except Exception: tps = None
        if sum(r['answer'].startswith('error:') or r['why'].startswith('skipped') for r in res) >= len(res) - 1 and not any('time' in r['why'].lower() for r in res):
            plog('harness: %s could not be reached, nothing saved (%s)' % (key, res[0]['answer'][:120]))
            HX['log'] = ([time.strftime('%H:%M') + ' ' + key + ': not reachable, not saved'] + HX['log'])[:20]; return
        cats = {}
        for r in res: c = cats.setdefault(r['cat'], [0, 0]); c[0] += r['ok']; c[1] += 1
        d = h_load()
        d[key] = {'pc': target['pc'], 'model': target['model'], 'at': time.strftime('%Y-%m-%d %H:%M'), 'passed': sum(r['ok'] for r in res), 'total': len(res),
                  'cats': cats, 'tps': tps, 'seconds': round(time.time() - t00), 'results': res,
                  'note': 'too slow on this PC (answers took over 5 minutes)' if any(r['why'].startswith('skipped') for r in res) else ''}
        G['save_json'](h_file(), d)
        plog('harness: %s %d/%d, %s tok/s' % (key, d[key]['passed'], len(res), tps))
        HX['log'] = ([time.strftime('%H:%M') + ' ' + key + ': %d/%d' % (d[key]['passed'], len(res))] + HX['log'])[:20]
    finally: HX['running'] = None
def h_worker():
    while True:
        try:
            if HX['queue'] and not HX['running']:
                t = HX['queue'].pop(0)
                if t.get('nid') and (G['NODE_BUSY'].get(t['nid']) or t['nid'] in G['PIC_NODE']): HX['queue'].append(t); time.sleep(30); continue
                h_run(t)
        except Exception as e: plog('harness worker: %r' % e); HX['running'] = None
        time.sleep(5)
def h_night_loop():
    """between 00:00 and 07:00: one untested (or 30 days old) model at a time, only when nothing is queued"""
    time.sleep(300)
    while True:
        try:
            if G['CFG'].get('harness_night', True) and time.localtime().tm_hour < 7 and not HX['queue'] and not HX['running']:
                d = h_load(); old = time.strftime('%Y-%m-%d', time.localtime(time.time() - 30 * 86400))
                for t in h_targets():
                    k = h_key(t['pc'], t['model'])
                    if k not in d or d[k]['at'][:10] < old:
                        HX['queue'].append(t); plog('harness: night test of %s queued' % k); break
        except Exception as e: plog('harness night: %r' % e)
        time.sleep(1800)
def h_state():
    d = h_load()
    return {'results': sorted(d.values(), key=lambda r: (-r['passed'], -(r.get('tps') or 0))), 'running': HX['running'],
            'queue': [h_key(t['pc'], t['model']) for t in HX['queue']], 'targets': [h_key(t['pc'], t['model']) for t in h_targets()],
            'tests': [{'cat': c, 'name': n} for c, n, *_ in HARNESS], 'night': bool(G['CFG'].get('harness_night', True)), 'log': HX['log']}
def h_post(b):
    a = b.get('action')
    if a == 'test':
        keys = b.get('keys') or ([b['key']] if b.get('key') else [])
        tg = {h_key(t['pc'], t['model']): t for t in h_targets()}
        add = [tg[k] for k in keys if k in tg and k not in [h_key(x['pc'], x['model']) for x in HX['queue']] and k != HX['running']]
        HX['queue'] += add
        return {'message': '%d model(s) queued for testing. Each takes a few minutes (a model a PC has to load first takes longer).' % len(add) if add else 'Nothing new to queue (offline, or already queued).'}
    if a == 'untested':
        d = h_load(); tg = h_targets(); add = [t for t in tg if h_key(t['pc'], t['model']) not in d and t not in HX['queue']]
        HX['queue'] += add; return {'message': '%d untested model(s) queued.' % len(add)}
    if a == 'night':
        G['CFG']['harness_night'] = bool(b.get('on')); G['save_json'](G['CFG_FILE'], G['CFG']); return {'message': 'Night testing %s.' % ('on' if b.get('on') else 'off')}
    if a == 'clear': HX['queue'] = []; return {'message': 'Queue cleared.'}
    raise RuntimeError('unknown harness action')

# ============================================================================ shop bench (block D, read-only)
def shop_pc():
    """E1: the PC tagged 'bench' in site.json (the shop bench is a Neuron job, decision 7)"""
    pcs = G['site_pcs']('bench') if 'site_pcs' in G else ['Shop laptop']
    if not pcs: raise RuntimeError('No bench PC is set up: tick "Bench" for a Neuron (site.json: pcs.<name>.tags = ["bench"]).')
    return pcs[0]
PS_DEVICES = r"""'== COM ports'
Get-CimInstance Win32_PnPEntity | Where-Object { $_.Name -match '\(COM\d+\)' } | ForEach-Object { '{0} | {1}' -f $_.Name, $_.DeviceID }
'== USB devices that look like programmers or boards'
Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | Where-Object { $_.Status -eq 'OK' -and $_.FriendlyName -match '\bCH34\d|\bCP210\d|\bFTDI\b|\bFT2232|\bFT232|Silicon Labs|USB[- ]?Serial|\bJTAG\b|\bST-?LINK\b|\bJ-?Link\b|CMSIS-DAP|\bPicoprobe\b|\bRP2040\b|\bRP2350\b|\bRP2 Boot|Espressif|\bESP32|\bUSBasp\b|\bAVRISP|\bUSBtiny|\bAtmel\b|\bProgrammer\b|\bUART\b|\bBootloader\b|\bDFU\b' } | ForEach-Object { '{0} | {1}' -f $_.FriendlyName, $_.InstanceId } | Select-Object -First 40
'== tools on this PC'
foreach ($t in 'esptool', 'esptool.py', 'avrdude', 'STM32_Programmer_CLI', 'openocd', 'picotool', 'flashrom', 'minipro', 'python') { $c = Get-Command $t -ErrorAction SilentlyContinue; '{0}: {1}' -f $t, $(if ($c) { $c.Source } else { 'not found' }) }
try { 'python -m esptool: ' + ((& python -m esptool version 2>&1 | Select-Object -First 2) -join ' ') } catch { 'python -m esptool: not available' }"""
def shop_devices(a=None, t=None):
    r = G['node_run'](shop_pc(), PS_DEVICES, timeout=60, wait=90)
    return {'pc': shop_pc(), 'ok': r.get('ok'), 'report': (r.get('out') or r.get('note') or '')[-6000:]}
def shop_flash_backup(a, t=None):
    """READ-ONLY: reads an ESP chip's whole flash with esptool on the bench PC into a file there. Nothing is written to the chip."""
    port = str((a or {}).get('port') or '').upper().strip()
    if not re.match(r'^COM\d{1,3}$', port): return {'error': 'give the port, e.g. COM5 (shop_devices lists them)'}
    baud = int((a or {}).get('baud') or 460800)
    if baud not in (115200, 230400, 460800, 921600): baud = 460800
    ps = r"""$ErrorActionPreference = 'Continue'
$port = '%s'; $baud = %d
$dir = Join-Path $env:USERPROFILE 'Flash-Backups'; New-Item -ItemType Directory -Force $dir | Out-Null
$esp = @('python', '-m', 'esptool'); $c = Get-Command esptool -ErrorAction SilentlyContinue; if ($c) { $esp = @($c.Source) }
$id = & $esp[0] $esp[1..9] --port $port --baud 115200 flash_id 2>&1 | Out-String
$id.Trim()
$m = [regex]::Match($id, 'flash size:\s*(\d+)\s*MB', 'IgnoreCase')
if (-not $m.Success) { 'NO-SIZE: could not read the flash size, nothing was read (is the chip in download mode? hold BOOT, tap RESET)'; exit 2 }
$size = [int]$m.Groups[1].Value * 1MB
$chip = ([regex]::Match($id, 'Chip is ([\w-]+)')).Groups[1].Value; if (-not $chip) { $chip = 'esp' }
$f = Join-Path $dir ('{0}_{1}_{2}_{3}MB.bin' -f (Get-Date -Format 'yyyyMMdd-HHmmss'), $chip, $port, $m.Groups[1].Value)
& $esp[0] $esp[1..9] --port $port --baud $baud read_flash 0 $size $f 2>&1 | Select-Object -Last 4 | Out-String
if ((Test-Path $f) -and (Get-Item $f).Length -eq $size) { 'SAVED: ' + $f; 'SHA256: ' + (Get-FileHash $f -Algorithm SHA256).Hash } else { 'FAILED: the backup file is missing or the wrong size' ; exit 3 }""" % (port, baud)
    r = G['node_run'](shop_pc(), ps, timeout=1200, wait=1260)
    out = r.get('out') or r.get('note') or ''
    saved = re.search(r'SAVED: (.+)', out); sha = re.search(r'SHA256: (\w+)', out)
    plog('shop flash backup on %s: %s' % (port, saved.group(1).strip() if saved else 'failed'))
    return {'pc': shop_pc(), 'port': port, 'saved': saved.group(1).strip() if saved else '', 'sha256': sha.group(1) if sha else '',
            'ok': bool(saved), 'log': out[-3000:], 'note': 'Read-only: nothing was written to the chip.'}
SHOP_AGENT = _sn('''name: Shop
good at: the shop bench: what is plugged into the bench PC, and backing up a chip's flash before any repair (read-only)
tools: shop_devices, shop_flash_backup, write_note, search_reference, read_reference
max_steps: 8

You are the Shop agent. You work on ⟨OWNER⟩'s shop laptop (the bench PC) through two tools.
Rules:
- First call shop_devices to see which ports and programmers are plugged in. Never guess a COM port.
- shop_flash_backup only READS a chip (ESP32 family, with esptool) and saves the copy on the bench PC. It never writes.
- You cannot write or erase a chip. If the job needs that, say exactly what should be written and stop: writing needs
  ⟨OWNER⟩'s Allow on the shop PC itself.
- If a backup fails because the chip is not in download mode, say so plainly: hold BOOT, tap RESET, release BOOT, try again.
- Finish with the file name, size and SHA-256 of every backup you made, and write them to the case notes if there is a case.
''')

# ============================================================================ reference pictures from the cluster's PCs
# A picture the AI found with search_files (in the places the owner ticked on a PC) is copied to the Dell, so the concept maker,
# ComfyUI and Gemini can use it as a style / design reference. The PC uploads it itself (a signed command) to a one-time address
# on the node door; the panel checks first that the file is inside that PC's ticked places and is a picture.
import ntpath, secrets, socket
PIC_EXT = ('.png', '.jpg', '.jpeg', '.webp', '.bmp', '.tga')
SECRET_RE = re.compile(r'(password|passwd|\.kdbx$|\.pem$|\.key$|\.pfx$|id_rsa|\.env$|credential|secrets?\.|wallet|\.ssh)', re.I)
PUT = {}                                          # one-time token -> {'dest', 'ip', 'exp', 'done': Event, 'size'}
def refs_dir(): return os.path.join(G['ASSETS'], 'StyleRefs')
def node_may_read(live, path):
    acc = (live.get('beat') or {}).get('access') or {}
    p = ntpath.normpath(str(path or '')).lower()
    if '..' in p.split('\\') or SECRET_RE.search(p) or not p.endswith(PIC_EXT): return False
    for root in (acc.get('read') or []) + ([acc['work']] if acc.get('work') else []):
        r = ntpath.normpath(str(root)).lower().rstrip('\\')
        if p == r or p.startswith(r + '\\'): return True
    return False
def my_ip_for(peer):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try: s.connect((peer, 9)); return s.getsockname()[0]
    finally: s.close()
def fetch_reference(a, t=None):
    pc, path = str((a or {}).get('pc') or ''), str((a or {}).get('path') or '')
    nid, live = G['node_find'](pc)
    if not G['node_online'](live): return {'error': '%s is offline' % pc}
    if not node_may_read(live, path): return {'error': _sn('that is not a picture inside the places ⟨OWNER⟩ lets the AI see on %s') % (G['node_label'](nid) or pc)}
    sub = re.sub(r'[^\w.-]', '_', G['node_label'](nid) or nid)
    os.makedirs(os.path.join(refs_dir(), sub), exist_ok=True)
    base = re.sub(r'[^\w.-]', '_', ntpath.basename(path))
    dest = os.path.join(refs_dir(), sub, base)
    if os.path.isfile(dest): return {'saved': dest, 'note': 'already copied before', 'view': '/api/x/ref?f=' + sub + '/' + base}
    tok = secrets.token_hex(16); ev = threading.Event()
    PUT[tok] = {'dest': dest, 'ip': live.get('ip'), 'exp': time.time() + 600, 'done': ev, 'size': 0, 'err': ''}
    url = 'http://%s:%d/neuron/x/put?t=%s' % (my_ip_for(live.get('ip')), G['NODE_PORT'], tok)
    ps = ("$f = '%s'; if (-not (Test-Path -LiteralPath $f)) { 'NOFILE'; exit 2 }; if ((Get-Item -LiteralPath $f).Length -gt 30MB) { 'TOOBIG'; exit 3 }\n"
          "try { Invoke-WebRequest -UseBasicParsing -Method Post -InFile $f -ContentType 'application/octet-stream' -Uri '%s' -TimeoutSec 120 | Out-Null; 'SENT' } catch { 'ERR ' + $_.Exception.Message; exit 4 }"
          % (path.replace("'", "''"), url))
    r = G['node_run'](nid, ps, timeout=150, wait=170)
    ok = ev.wait(5) or ev.is_set(); job = PUT.pop(tok, {})
    if not ok or not os.path.isfile(dest): return {'error': 'the copy did not arrive: %s' % ((r.get('out') or r.get('note') or '')[-200:] or job.get('err'))}
    plog('reference picture copied from %s: %s -> %s' % (pc, path, dest))
    return {'saved': dest, 'kb': round(os.path.getsize(dest) / 1024), 'view': '/api/x/ref?f=' + sub + '/' + base,
            'use': 'give "saved" as the reference picture (ref) to concept_from_reference'}
def door_put(handler):
    q = dict(x.split('=', 1) for x in (handler.path.partition('?')[2] or '').split('&') if '=' in x)
    job = PUT.get(q.get('t', ''))
    if not job or time.time() > job['exp'] or handler.client_address[0] != job['ip']: return handler.send(403, {'error': 'not expected'})
    n = int(handler.headers.get('Content-Length') or 0)
    if n <= 0 or n > 30 * 2**20: job['err'] = 'size %d' % n; return handler.send(413, {'error': 'too big'})
    data = handler.rfile.read(n)
    if not (data[:8] == b'\x89PNG\r\n\x1a\n' or data[:3] == b'\xff\xd8\xff' or data[:4] == b'RIFF' or data[:2] == b'BM' or job['dest'].lower().endswith('.tga')):
        job['err'] = 'not a picture'; return handler.send(415, {'error': 'not a picture'})
    with open(job['dest'] + '.part', 'wb') as f: f.write(data)
    os.replace(job['dest'] + '.part', job['dest']); job['size'] = n; job['done'].set()
    return handler.send(200, {'ok': True})
def concept_from_reference(a, t=None):
    ref = str((a or {}).get('ref') or '')
    if not (os.path.isfile(ref) and os.path.abspath(ref).lower().startswith(os.path.abspath(G['ROOT']).lower())): return {'error': _sn('ref must be a picture saved on ⟨THEHUB⟩ (use fetch_reference first)')}
    name = re.sub(r'[^A-Za-z0-9_-]', '_', str((a or {}).get('name') or ''))[:40]
    if len(name) < 3: return {'error': 'give the new asset a short name'}
    if name in G['CONCEPT_JOBS'] and G['CONCEPT_JOBS'][name]['status'] not in ('done', 'failed'): return {'error': 'a concept called %s is already being made' % name}
    threading.Thread(target=G['concept_make'], args=(name, ref, str(a.get('desc') or ''), str(a.get('style') or ''), str(a.get('view') or 'front'), False), daemon=True).start()
    return {'started': name, 'note': 'The concept is being drawn from the reference (Pictures page shows it). It then goes on through the asset queue as usual.'}

# ============================================================================ wiring into the panel
def x_get(path, q):
    if path == '/api/x/harness': return h_state()
    if path == '/api/x/version': return {'version': VERSION}
    if path == '/api/x/ref':
        f = os.path.normpath(os.path.join(refs_dir(), (q.get('f') or [''])[0]))
        if not f.startswith(os.path.normpath(refs_dir()) + os.sep) or not os.path.isfile(f): return {'error': 'no such picture'}
        return ('FILE', f)
    return None
def x_post(path, b):
    if path == '/api/x/harness': return h_post(b)
    if path == '/api/x/shop': return shop_devices() if b.get('action') == 'devices' else {'error': 'unknown action'}
    return None
def x_runner(tool, req):
    if tool == 'x_harness': return h_state() if not req.get('action') else h_post(req)
    if tool == 'x_shop_devices': return shop_devices()
    if tool == 'x_shop_backup': return shop_flash_backup(req)
    if tool == 'x_fetch_ref': return fetch_reference(req)
    return None
def setup_ext(gl):
    """x6: the split panel (block E3) has official extension points; use them instead of patching its classes"""
    def get_files(h, q):
        if h.path.split('?')[0] == '/x/extras.js': return ('FILE', os.path.join(HERE, 'lb_extras.js'))
        return None
    gl['ext_route']('GET', '/x/extras.js', get_files)
    gl['ext_page_script']('/x/extras.js?v=' + VERSION)
    gl['ext_route']('GET', '/api/x/', lambda h, q: x_get(h.path.split('?')[0], q), prefix=True)
    gl['ext_route']('POST', '/api/x/', lambda h, b: x_post(h.path.split('?')[0], b) or {'_status': 404, 'error': 'no such route'}, prefix=True)
    def door(h):
        return door_put(h)
    gl['ext_door_route']('POST', '/neuron/x/put', door)
    for t in ('x_harness', 'x_shop_devices', 'x_shop_backup', 'x_fetch_ref'):
        gl['ext_runner_tool'](t, (lambda name: lambda req: x_runner(name, req))(t))
    gl['ext_busy_check'](lambda: ['a model test (%s%s)' % (HX['running'] or 'starting', ', %d more waiting' % len(HX['queue']) if HX['queue'] else '')] if (HX['running'] or HX['queue']) else [])

def setup(gl):
    G.update(gl)
    if 'EXT_API' in gl: setup_ext(gl); return setup_tools(gl)
    H = gl['Handler']; og, op = H.do_GET, H.do_POST
    import urllib.parse
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        try:
            if u.path in ('/', '/index.html'):
                with open(os.path.join(G['HERE'], 'panel.html'), 'rb') as f: html = f.read()
                tag = b'<script src="/x/extras.js?v=' + VERSION.encode() + b'"></script>'
                html = html.replace(b'</body>', tag + b'</body>') if b'</body>' in html else html + tag
                return self.send(200, html, 'text/html; charset=utf-8')
            if u.path == '/x/extras.js':
                with open(os.path.join(HERE, 'lb_extras.js'), 'rb') as f: return self.send(200, f.read(), 'text/javascript; charset=utf-8')
            if u.path.startswith('/api/x/'):
                r = x_get(u.path, urllib.parse.parse_qs(u.query))
                if isinstance(r, tuple) and r[0] == 'FILE':
                    ext = os.path.splitext(r[1])[1].lower()
                    with open(r[1], 'rb') as f: return self.send(200, f.read(), {'.png': 'image/png', '.webp': 'image/webp', '.bmp': 'image/bmp'}.get(ext, 'image/jpeg'))
                if r is not None: return self.send(200, r)
        except Exception as e: return self.send(400, {'error': str(e)[:300]})
        return og(self)
    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        if u.path.startswith('/api/x/'):
            if not self.local_only(): return
            try:
                r = x_post(u.path, self.body())
                return self.send(200 if r is not None else 404, r if r is not None else {'error': 'no such route'})
            except Exception as e: return self.send(400, {'error': str(e)[:300]})
        return op(self)
    H.do_GET, H.do_POST = do_GET, do_POST
    ND = gl['NodeDoor']; ndp = ND.do_POST
    def nd_post(self):
        if self.path.startswith('/neuron/x/put'):
            try: return door_put(self)
            except Exception as e: return self.send(400, {'error': str(e)[:200]})
        return ndp(self)
    ND.do_POST = nd_post
    orig_run = gl['run_task']
    def run_task(path):
        req = G['load_json'](path, None)
        tool = req.get('tool') if isinstance(req, dict) else None
        if not (isinstance(tool, str) and tool.startswith('x_')): return orig_run(path)
        tag = os.path.splitext(os.path.basename(path))[0]; t0 = time.time(); res = {'request': tag}
        try:
            r = x_runner(tool, req)
            if r is None: raise RuntimeError('Unknown extras tool %s (x_harness, x_shop_devices, x_shop_backup, x_fetch_ref)' % tool)
            if isinstance(r, dict): res.update(r); res.setdefault('ok', 'error' not in r)
            else: res.update(ok=True, result=r)
        except Exception as e: res.update(ok=False, error=str(e))
        res['seconds'] = round(time.time() - t0, 1)
        G['save_json'](os.path.join(G['TASK_OUT'], tag + '.json'), res)
        try: os.replace(path, os.path.join(G['TASK_IN'], 'done', os.path.basename(path)))
        except OSError: pass
    gl['run_task'] = run_task
    ob = gl['busy_jobs']
    def busy_jobs():                           # a restart also waits for a harness test (the test would be lost)
        b = ob()
        if HX['running'] or HX['queue']: b.append('a model test (%s%s)' % (HX['running'] or 'starting', ', %d more waiting' % len(HX['queue']) if HX['queue'] else ''))
        return b
    gl['busy_jobs'] = busy_jobs
    return setup_tools(gl)

def setup_tools(gl):
    P = gl['_P']
    gl['AGENT_TOOLS']['shop_devices'] = {'fn': lambda a, t: shop_devices(a, t), 'desc': 'What is plugged into the bench PC: COM ports, programmers and boards, and which flashing tools are installed.', 'args': {}}
    gl['AGENT_TOOLS']['shop_flash_backup'] = {'fn': shop_flash_backup, 'desc': 'READ-ONLY: back up an ESP chip\'s whole flash with esptool on the bench PC (saved there, with its SHA-256). Never writes the chip. Takes minutes.',
                                              'args': P(port='e.g. COM5 (from shop_devices)', baud='optional: 115200, 230400, 460800 or 921600'), 'changes': True}
    gl['AGENT_TOOLS']['fetch_reference'] = {'fn': fetch_reference, 'desc': _sn('Copy a picture found by search_files (kind pictures) from that PC to ⟨THEHUB⟩, to use as a style or design reference. Returns its path on the Dell.'),
                                            'args': P(pc='PC name', path='full path from search_files')}
    gl['AGENT_TOOLS']['concept_from_reference'] = {'fn': concept_from_reference, 'desc': _sn('Start a new asset from a reference picture on ⟨THEHUB⟩ (from fetch_reference): it is redrawn as a clean concept and goes on through the asset queue.'),
                                                   'args': P(name='short_asset_name', ref=_sn('path on ⟨THEHUB⟩'), desc='what it is', style='style id, optional', view='front or side'), 'changes': True}
    def _owner(fn):
        def w(a, ctx):
            if not G['is_owner'](): return {'error': _sn('only ⟨ACCOUNT⟩\'s workspace can do that')}
            return fn(a)
        return w
    gl['CHAT_TOOLS']['fetch_reference'] = {'fn': _owner(fetch_reference), 'desc': _sn('Copy a picture found by search_files (kind pictures) to ⟨THEHUB⟩ to use as a style or design reference (e.g. one of his voxel assets when he asks for something in his voxel style). Returns its path.'),
                                           'params': {'pc': {'type': 'string'}, 'path': {'type': 'string'}}, 'required': ['pc', 'path']}
    gl['CHAT_TOOLS']['concept_from_reference'] = {'fn': _owner(concept_from_reference), 'desc': _sn('Start a new game asset from a reference picture saved on ⟨THEHUB⟩ (from fetch_reference). Only when ⟨OWNER⟩ asks for a new asset.'),
                                                  'params': {'name': {'type': 'string', 'description': 'short_asset_name'}, 'ref': {'type': 'string'}, 'desc': {'type': 'string'},
                                                             'style': {'type': 'string', 'description': 'style id, optional'}, 'view': {'type': 'string', 'description': 'front or side'}}, 'required': ['name', 'ref']}
    gl['CHAT_TOOL_SAY'].update({'fetch_reference': 'a reference picture', 'concept_from_reference': 'a new asset from a reference'})
    try:
        f = os.path.join(G['AGENT_DIR'], 'shop.md')
        if not os.path.isfile(f):
            with open(f, 'w', encoding='utf-8') as fh: fh.write(_sn(SHOP_AGENT))
    except OSError as e: plog('could not write the Shop agent: %s' % e)
    for fn in (h_worker, h_night_loop): threading.Thread(target=fn, daemon=True).start()
    plog('lb_extras %s loaded (test harness, shop bench, reference pictures)' % VERSION)

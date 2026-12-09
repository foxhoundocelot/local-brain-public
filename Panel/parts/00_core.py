# panel.py - Local-Brain: the LocalAI control panel for the Dell T5610.
# One program that starts and watches ComfyUI, the chat AI, the asset queue and the Gemini mailbox, shows every
# card's and CPU's load and temperature, and gives one place to prompt the image models and the chat models.
# It serves a single page on http://127.0.0.1:8190 ; Start-Panel.bat opens that page in its own window.
#
# Uses only Python's standard library (works offline, nothing to install). If Pillow is present (it is in
# ComfyUI's Python) it is used to convert Gemini's JPG pictures to PNG.
#
#   python panel.py            normal
#   python panel.py --demo     simulated hardware and services (for testing the page on any computer)
import math, os, sys, json, time, threading, subprocess, socket, struct, base64, hashlib, hmac, random, re, csv, glob, shutil, zipfile
import urllib.request, urllib.parse, urllib.error
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from collections import deque

DEMO = '--demo' in sys.argv
WIN = os.name == 'nt'
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('LOCALAI_ROOT') or (os.path.dirname(HERE) if os.path.basename(HERE).lower() == 'panel' and WIN else r'C:\LocalAI' if WIN else os.path.join(HERE, 'demo_root'))     # E1: the folder above Panel
J = os.path.join
TOOLS, QUEUE, LOGS, ASSETS = J(ROOT, 'Tools'), J(ROOT, 'Queue'), J(ROOT, 'Logs'), J(ROOT, 'Assets')
COMFY_DIR, LLAMA_DIR, LLM_DIR = J(ROOT, 'ComfyUI'), J(ROOT, 'llama.cpp'), J(ROOT, 'models')
PANEL_DIR = J(ROOT, 'Panel')
PLOGS, POUT = J(LOGS, 'panel'), J(PANEL_DIR, 'output')
CFG_FILE, PRESET_FILE, USAGE_FILE = J(PANEL_DIR, 'panel-config.json'), J(PANEL_DIR, 'presets.json'), J(PANEL_DIR, 'usage.json')
COMFY, LLAMA = 'http://127.0.0.1:8188', 'http://127.0.0.1:8080'
def argv_value(name, default=None):
    """E3: '--port 8290' style options"""
    if name in sys.argv:
        i = sys.argv.index(name)
        if i + 1 < len(sys.argv): return sys.argv[i + 1]
    return default
PORT = int(argv_value('--port', 8190))      # E3/E5: a second (test) hub on the same PC uses another port pair: --port 8290 -> 8291, 8292
for d in (PANEL_DIR, PLOGS, POUT, J(QUEUE, 'Inbox'), J(QUEUE, 'State')):
    os.makedirs(d, exist_ok=True)

NOWIN = 0x08000000 if WIN else 0          # CREATE_NO_WINDOW: helper programs never flash a console window
LOCK = threading.RLock()


def now(): return time.strftime('%H:%M:%S')
def log_rotate(path, max_mb=20):
    """audit A17: a log over max_mb becomes <name>.old (the previous .old is dropped), so logs on C: stop growing forever"""
    try:
        if os.path.getsize(path) > max_mb * 1048576: os.replace(path, path + '.old')
    except OSError: pass
_PLOG_N = [0]
def plog(msg):
    line = '%s  %s' % (time.strftime('%m-%d %H:%M:%S'), msg)
    print(line, flush=True)
    _PLOG_N[0] += 1
    if _PLOG_N[0] % 500 == 1: log_rotate(J(PLOGS, 'panel.log'))
    try:
        with open(J(PLOGS, 'panel.log'), 'a', encoding='utf-8') as f: f.write(line + '\n')
    except OSError: pass


def load_json(path, default):
    try:
        with open(path, encoding='utf-8-sig') as f: return json.load(f)
    except (OSError, ValueError): return default
_JSON_TEXT = {}                 # path -> ((mtime_ns, size, file id), text): see load_json_cached
def load_json_cached(path, default):
    """load_json for small files read on every status poll (presets.json, usage.json). Dec 2: the file is opened again only when
    its time, size or file id changed (save_json swaps in a new file, so a save is seen at once); every call parses its own copy,
    so a caller that changes what it got changes nothing for the next one"""
    try:
        st = os.stat(path); key = (st.st_mtime_ns, st.st_size, st.st_ino)
        hit = _JSON_TEXT.get(path)
        if hit and hit[0] == key: return json.loads(hit[1])
        with open(path, encoding='utf-8-sig') as f: text = f.read()
        v = json.loads(text)
    except (OSError, ValueError): return default
    _JSON_TEXT[path] = (key, text)
    return v
_BK_LAST = {}
BACKED_UP = ('panel-config.json', 'presets.json', 'styles.json', 'site.json', 'users.json', 'nodes.json')
def json_file_ok(path):
    """audit A4: True only for a file that holds real JSON (not empty, not the all-zero bytes a crash leaves behind)"""
    try:
        with open(path, 'rb') as f: raw = f.read()
        if not raw.strip(b'\x00 \r\n\t'): return False
        json.loads(raw.decode('utf-8-sig')); return True
    except (OSError, ValueError): return False
def settings_backup(path):
    """copies a settings file into Old\\settings before it is changed (at most every 10 minutes per file, newest 30 kept).
    A file that is empty or not JSON is never backed up, so a crash-damaged file can't push the good copies out (Nov 18)."""
    try:
        name = os.path.basename(path)
        if name not in BACKED_UP or not os.path.isfile(path): return
        if time.time() - _BK_LAST.get(name, 0) < 600: return
        if not json_file_ok(path):
            plog('settings backup: %s is empty or not valid JSON - NOT backed up' % name); return
        _BK_LAST[name] = time.time()
        d = os.path.join(ROOT, 'Old', 'settings')
        os.makedirs(d, exist_ok=True)
        shutil.copyfile(path, os.path.join(d, '%s.%s' % (name, time.strftime('%Y%m%d-%H%M%S'))))
        olds = sorted(f for f in os.listdir(d) if f.startswith(name + '.'))
        for f in olds[:-30]: os.remove(os.path.join(d, f))
    except Exception: pass
def settings_restore(path):
    """audit A4: a settings file that exists but is empty or broken is moved aside (Old\\settings\\<name>.broken-<time>) and the
    newest backup that is real JSON is put back. Returns the backup's time stamp, or '' when there was nothing good to restore."""
    name = os.path.basename(path); d = os.path.join(ROOT, 'Old', 'settings')
    if not os.path.isfile(path) or json_file_ok(path): return ''
    os.makedirs(d, exist_ok=True)
    stem, ext = os.path.splitext(name)
    try: os.replace(path, os.path.join(d, '%s.broken-%s%s' % (stem, time.strftime('%Y%m%d-%H%M%S'), ext)))
    except OSError: pass
    good = [f for f in sorted(os.listdir(d), reverse=True) if f.startswith(name + '.') and json_file_ok(os.path.join(d, f))] if os.path.isdir(d) else []
    if not good:
        plog('SETTINGS: %s was damaged and there is no good backup in Old\\settings - starting from defaults' % name); return ''
    shutil.copyfile(os.path.join(d, good[0]), path)
    plog('SETTINGS: %s was damaged (crash?) - restored the backup from %s; changes made after that are lost' % (name, good[0][len(name) + 1:]))
    return good[0][len(name) + 1:]
_SAVE_LOCKS = {}; _SAVE_LOCKS_LOCK = threading.Lock()
def _save_lock(path):
    with _SAVE_LOCKS_LOCK: return _SAVE_LOCKS.setdefault(os.path.abspath(path).lower(), threading.Lock())
def save_json(path, data):
    """audit A2/A11: one writer per file at a time, a temp name of its own, and the bytes forced to disk BEFORE the rename,
    so a crash leaves either the old file or the new one - never the zero-byte file of Nov 18."""
    with _save_lock(path):
        try: text = json.dumps(data, indent=1)
        except RuntimeError: time.sleep(0.05); text = json.dumps(data, indent=1)     # another thread changed the dict mid-dump: once more
        settings_backup(path)
        tmp = '%s.%d-%d.tmp' % (path, os.getpid(), threading.get_ident())
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(text); f.flush(); os.fsync(f.fileno())
        for i in range(5):                                   # Windows refuses the swap while a reader has the file open: wait a moment
            try: os.replace(tmp, path); return
            except PermissionError:
                if i == 4:
                    try: os.remove(tmp)
                    except OSError: pass
                    raise
                time.sleep(0.1 * (i + 1))


# ----- site.json (block E1): facts about THIS install - who owns it, which PC is the hub, the other PCs and their jobs, where
# storage lives. panel-config.json stays the owner's switches. Every default here is EMPTY, never one cluster's value: a
# feature with nothing set up says so and switches itself off. Tools\Make-Site-Json.py writes the file for an existing cluster.
SITE_FILE = J(PANEL_DIR, 'site.json')
SITE = load_json(SITE_FILE, {})
if not isinstance(SITE, dict): SITE = {}
def site(path, default=None):
    """site('storage.asset_sync') -> the value, or default when the file or the key is missing"""
    v = SITE
    for k in path.split('.'):
        if not isinstance(v, dict) or k not in v: return default
        v = v[k]
    return v
def site_save():
    SITE['version'] = SITE.get('version') or 1
    save_json(SITE_FILE, SITE)
def site_pcs(tag):
    """computer names (upper case) of the PCs given a job tag in site.json, e.g. site_pcs('shapes')"""
    return [h.upper() for h, p in (site('pcs', {}) or {}).items() if tag in ((p or {}).get('tags') or [])]
def pc_nick(host):
    p = (site('pcs', {}) or {}).get((host or '').upper()) or (site('pcs', {}) or {}).get(host or '') or {}
    return p.get('nick') or host or ''
def hub_name(): return site('hub.name') or 'this PC'
def owner_name(): return site('owner.name') or site('owner.account') or 'the owner'
def owner_account(): return site('owner.account') or 'Owner'
ROLE_DEFAULT = {'pictures': 'pictures card', 'chat': 'chat card', 'small': 'small card'}
def role_label(role):
    """E2: the short name of the card with this role (e.g. "P40"), from site.json's gpu_roles"""
    v = site('gpu_roles.' + role)
    n = v.get('name') if isinstance(v, dict) else v if isinstance(v, str) else ''
    n = re.sub(r'^(NVIDIA |Tesla |GeForce |Quadro )+', '', n or '').strip()
    return n or ROLE_DEFAULT.get(role, role)
def _site_words():
    hn, sn = site('hub.name'), storage_name()
    return (('⟨THEHUB⟩', ('the ' + hn) if hn else 'this PC'), ('⟨HUB⟩', hn or 'this PC'),
            ('⟨THESTORE⟩', ('the ' + sn) if site_pcs('storage') else 'the storage folder'), ('⟨STORE⟩', sn),
            ('⟨OWNER⟩', owner_name()), ('⟨ACCOUNT⟩', owner_account()),
            ('⟨PIC⟩', role_label('pictures')), ('⟨CHAT⟩', role_label('chat')), ('⟨SMALL⟩', role_label('small')),
            ('⟨BRAIN⟩', ' or '.join(site('storage.brain_mirror', []) or []) or 'a storage folder (not set up yet)'))
def _sn(s):
    """E1: user-visible text and AI prompts name this install's hub, owner and storage PC (from site.json), not one cluster's"""
    if isinstance(s, str) and '⟨' in s:
        for k, v in _site_words(): s = s.replace(k, v)
    return s
def _snb(b):
    if b'\xe2\x9f\xa8' in b: return _sn(b.decode('utf-8')).encode('utf-8')
    return b
def storage_name():
    """what to call the place backups and finished assets go: the storage PC's nickname, or this PC"""
    s = site_pcs('storage')
    return pc_nick(s[0]) if s else hub_name()

CFG = {'online': False, 'lan': False, 'llm_device': 'M40'}
CFG_DAMAGED = os.path.isfile(CFG_FILE) and not json_file_ok(CFG_FILE)
CFG_RESTORED = settings_restore(CFG_FILE)          # audit A4: a crash-damaged config is put back from the newest good backup, loudly
CFG_LOST = CFG_DAMAGED and not CFG_RESTORED        # damaged and nothing good to restore: running on defaults
CFG.update(load_json(CFG_FILE, {}))
# Three modes. offline: nothing leaves the PC. free: only services that cost nothing (free API keys) are used.
# hybrid: free services plus the paid subscriptions (Gemini through the Antigravity tool, paid API balances).
# 'online' stays in the config as "anything but offline", because most checks only need to know that.
if CFG.get('mode') not in ('offline', 'free', 'hybrid'): CFG['mode'] = 'hybrid' if CFG.get('online') else 'offline'
CFG['online'] = CFG['mode'] != 'offline'
if not CFG.get('gpu_auto_set'): CFG['llm_device'] = 'auto'; CFG['gpu_auto_set'] = True
def hybrid(): return CFG.get('mode') == 'hybrid' and not getattr(_TL, 'offline', False)
_TL = threading.local()             # per-request switches (the dispatch test runs the real routing offline without changing the mode)
def online_now(): return bool(CFG.get('online')) and not getattr(_TL, 'offline', False)
NEED_HYBRID = 'This uses a paid subscription, so it is only available in Hybrid mode (top right).' 

# ----------------------------------------------------------------------------- setups (presets)
DEFAULT_PRESETS = {
 "image": [
  {"id": "qwen", "name": "Qwen-Image 2512", "where": "offline", "kind": "qwen", "note": "Best at following the prompt. About 27 minutes on the P40.",
   "width": 1024, "height": 1024, "steps": 30, "cfg": 4.0, "negative": "blurry, low quality, text, watermark"},
  {"id": "qwen-asset", "name": "Qwen-Image, game asset on white", "where": "offline", "kind": "qwen", "note": "Single object, straight-on, pure white background - the input the 3D step wants.",
   "width": 1024, "height": 1024, "steps": 30, "cfg": 4.0, "cut": True,
   "prefix": "a single {prompt}, straight-on front view, centered, whole object visible, pure white background, no ground, no shadow, no text",
   "negative": "people, ground, floor, shadow, text, watermark, cropped, multiple objects"},
  {"id": "sdxl", "name": "SDXL base 1.0", "where": "offline", "kind": "sdxl", "checkpoint": "sd_xl_base_1.0.safetensors", "note": "Fast (about 2 minutes). Looser with prompts than Qwen.",
   "width": 1024, "height": 1024, "steps": 25, "cfg": 7.0, "negative": "blurry, low quality, text, watermark"},
  {"id": "sdxl-cyber", "name": "SDXL, cyberpunk voxel style", "where": "offline", "kind": "sdxl", "checkpoint": "sd_xl_base_1.0.safetensors", "note": "Your locked-in neon voxel look.",
   "width": 1024, "height": 1024, "steps": 25, "cfg": 7.0,
   "prefix": "isometric voxel cyberpunk {prompt} at night, neon signs, glowing windows, detailed voxel art, game asset",
   "negative": "blurry, photo, realistic, text, watermark"},
  {"id": "gemini-img", "name": "Gemini picture", "where": "online", "kind": "gemini", "note": "Drawn by Gemini over the internet. About 3 minutes. Can copy a reference picture."}
 ],
 "chat": [
  {"id": "local", "name": "Minerva", "where": "offline", "kind": "llama", "note": "Runs on the Tesla M40. Private and free."},
  {"id": "auto", "name": "Auto: best free model available", "where": "online", "kind": "auto",
   "note": "Picks the service that suits each message (quick question, long request, code) and moves to the next when one is out of free requests or down. Ends with Minerva."},
  {"id": "escalate", "name": "Local first: local, then free, then paid", "where": "offline", "kind": "escalate",
   "note": "Climbs only when it has to: Minerva, then a free hosted model, then a paid one (Hybrid mode only). Each answer is checked before going up. The Effort switch sets where it starts: Light stays local, Medium climbs, Hard starts at the free hosted models. Auto rates the message with the cheat sheet (Panel\\difficulty.json)."},
  {"id": "switchyard", "name": "Switchyard router (NVIDIA, test)", "where": "offline", "kind": "switchyard",
   "note": "NVIDIA's open-source router decides per message between Minerva (weak) and your best hosted model (strong). Needs Install-Switchyard.bat run once. If it is not running, Local first answers instead."},
  {"id": "gemini", "name": "Gemini", "where": "online", "kind": "gemini", "note": "Google Gemini through the Antigravity tool. Slow to start (a few seconds to minutes)."},
  {"id": "nvidia", "name": "NVIDIA Nemotron 3 Ultra (hosted)", "where": "online", "kind": "openai", "base": "https://integrate.api.nvidia.com/v1",
   "default_model": "nvidia/nemotron-3-ultra-550b-a55b",
   "keys_page": "https://build.nvidia.com", "note": "NVIDIA's free hosted catalog (build.nvidia.com). Needs your own API key; free use is rate-limited."},
  {"id": "openrouter", "name": "OpenRouter (free and paid models)", "where": "online", "kind": "openai", "base": "https://openrouter.ai/api/v1",
   "default_model": "nvidia/nemotron-3-ultra-550b-a55b:free", "keys_page": "https://openrouter.ai/keys", "usage_url": "https://openrouter.ai/api/v1/key",
   "note": "One key for many models. Names ending in :free cost nothing but have a daily limit; others spend your credits."},
  {"id": "groq", "name": "Groq (free tier)", "where": "online", "kind": "openai", "base": "https://api.groq.com/openai/v1", "keys_page": "https://console.groq.com/keys",
   "note": "Very fast open models. Free key with per-minute and per-day limits. Load the list and pick a model."},
  {"id": "cerebras", "name": "Cerebras (free tier)", "where": "online", "kind": "openai", "base": "https://api.cerebras.ai/v1", "keys_page": "https://cloud.cerebras.ai",
   "note": "Very fast open models. Free key with daily limits. Load the list and pick a model."},
  {"id": "google", "name": "Google AI Studio (Gemini API, free tier)", "where": "online", "kind": "openai", "base": "https://generativelanguage.googleapis.com/v1beta/openai",
   "keys_page": "https://aistudio.google.com/apikey", "note": "Gemini models through an API key - much quicker to answer than the Antigravity route. Free tier with daily limits."},
  {"id": "claude", "name": "Claude (your plan's API credits)", "where": "online", "kind": "openai", "base": "https://api.anthropic.com/v1", "paid": True,
   "default_model": "claude-sonnet-5-5", "keys_page": "https://console.anthropic.com/settings/keys",
   "note": "Claude through an API key from the Console organization linked to your Claude plan: the plan's monthly API credits pay for it (they reset monthly and do not roll over). Keep auto-reload off in the Console so it never charges your card. Models: claude-sonnet-5-5 (default), claude-haiku-5-5 (cheapest), claude-opus-5-5 (strongest)."},
  {"id": "gemini_api", "name": "Gemini API (your Pro plan's $10 credits)", "where": "online", "kind": "openai", "base": "https://generativelanguage.googleapis.com/v1beta/openai", "paid": True,
   "default_model": "gemini-3.8-flash", "keys_page": "https://aistudio.google.com/apikey",
   "note": "Gemini through the $10 of API credits that come with your Google AI Pro plan each month (separate from your Antigravity limit). Paid: used only in Hybrid mode or when you pick it. Local-Brain stops by itself at your monthly budget (Paid services page); also set a spend cap in AI Studio. Use a key from the billed project, not your free Google AI Studio key."},
  {"id": "deepseek", "name": "DeepSeek (paid, cheap)", "where": "online", "kind": "openai", "base": "https://api.deepseek.com/v1", "paid": True,
   "keys_page": "https://platform.deepseek.com", "note": "Pay per use from a prepaid balance, no subscription. Not free. Only used when you pick it, or last in Auto."}
 ]
}
if not os.path.isfile(PRESET_FILE): save_json(PRESET_FILE, DEFAULT_PRESETS)
def presets():
    p = load_json_cached(PRESET_FILE, DEFAULT_PRESETS)
    for k in ('image', 'chat'):
        p.setdefault(k, DEFAULT_PRESETS[k])
        have = {x.get('id') for x in p[k]}
        p[k] += [d for d in DEFAULT_PRESETS[k] if d['id'] not in have]      # setups added in newer versions of the panel
    return p

# ----------------------------------------------------------------------------- usage counters (what the panel itself sent)
LIVE = {'tps': None, 'tps_at': '', 'tps_tokens': 0, 'tps_now': 0, 'llm_on': ['M40'], 'step_secs': None, 'step_at': 0}        # last measured speed of Minerva
TOKLOG_FILE = J(PANEL_DIR, 'tokens-log.json')      # tokens Minerva wrote, per hour: {'last': counters, 'days': {date: {hour: {out, in, secs}}}}
def tok_log(out, tin, secs):
    if out <= 0 and tin <= 0: return
    with LOCK:
        t = load_json(TOKLOG_FILE, {}); days = t.setdefault('days', {})
        h = days.setdefault(time.strftime('%Y-%m-%d'), {}).setdefault(time.strftime('%H'), {'out': 0, 'in': 0, 'secs': 0})
        h['out'] += int(out); h['in'] += int(tin); h['secs'] = round(h['secs'] + max(0.0, secs), 2)
        for old in sorted(days)[:-120]: del days[old]
        save_json(TOKLOG_FILE, t)
def node_tok_log(nid, name, model, out, tin, secs):
    """tokens a Neuron node wrote for Local-Brain, by day and hour, plus all-time per model (Token log page, "Whole house")"""
    if out <= 0 and tin <= 0: return
    with LOCK:
        t = load_json(TOKLOG_FILE, {}); n = t.setdefault('nodes', {}).setdefault(nid, {}); n['name'] = name
        h = n.setdefault('days', {}).setdefault(time.strftime('%Y-%m-%d'), {}).setdefault(time.strftime('%H'), {'out': 0, 'in': 0, 'secs': 0})
        h['out'] += int(out); h['in'] += int(tin); h['secs'] = round(h['secs'] + max(0.0, secs), 2)
        m = n.setdefault('models', {}).setdefault(model or '?', {'out': 0, 'in': 0, 'secs': 0, 'answers': 0})
        m['out'] += int(out); m['in'] += int(tin); m['secs'] = round(m['secs'] + max(0.0, secs), 2); m['answers'] += 1
        for old in sorted(n['days'])[:-120]: del n['days'][old]
        save_json(TOKLOG_FILE, t)
def node_pic_log(node, secs):
    """a picture a Neuron drew for the queue: per node and day, count and minutes (Token log page: savings and "Pictures on the Neurons")"""
    with LOCK:
        t = load_json(TOKLOG_FILE, {}); n = t.setdefault('nodepics', {}).setdefault(node or '?', {})
        d = n.setdefault(time.strftime('%Y-%m-%d'), {'pics': 0, 'secs': 0.0})
        d['pics'] += 1; d['secs'] = round(d['secs'] + max(0.0, min(float(secs or 0), 7200.0)), 1)
        for old in sorted(n)[:-400]: del n[old]
        save_json(TOKLOG_FILE, t)
def node_pics_backfill():
    """first time only: count the pictures Neurons drew before this was logged, from the "Pictures: X drew Y in N min" lines in panel.log"""
    with LOCK:
        t = load_json(TOKLOG_FILE, {})
        if 'nodepics' in t: return t
        np_ = t['nodepics'] = {}; yr = time.strftime('%Y')
        try:
            with open(J(PLOGS, 'panel.log'), encoding='utf-8', errors='replace') as f:
                for line in f:
                    m = re.match(r'^(\d\d)-(\d\d) \d\d:\d\d:\d\d  Pictures: (.+?) drew (\S+)(?: in ([\d.]+) min)? \(\d+ KB\)\s*$', line)
                    if not m: continue
                    d = np_.setdefault(m.group(3), {}).setdefault('%s-%s-%s' % (yr, m.group(1), m.group(2)), {'pics': 0, 'secs': 0.0})
                    d['pics'] += 1; d['secs'] = round(d['secs'] + float(m.group(5) or 0) * 60, 1)
        except OSError: pass
        save_json(TOKLOG_FILE, t); return t
def tok_last(vals=None):
    with LOCK:
        t = load_json(TOKLOG_FILE, {})
        if vals is None: return t.get('last') or {}
        t['last'] = vals; t.setdefault('days', {}); save_json(TOKLOG_FILE, t)
_met = {'t': 0.0, 'idle': 0}
_stp = {'v': 0, 't': 0.0, 'pid': None}
def step_timer():
    """seconds per step on the picture card, from the step counter ComfyUI reports (read every 2 s, averaged over the
    steps seen since the last change, so a slow 55-second step and a fast one both read right)"""
    v, pid, t = COMFY_PROG.get('value') or 0, COMFY_PROG.get('prompt_id'), time.time()
    if pid != _stp['pid'] or v < _stp['v']: _stp.update(v=v, t=t, pid=pid); return
    if v > _stp['v']:
        if _stp['t'] and _stp['v'] > 0: LIVE.update(step_secs=round((t - _stp['t']) / (v - _stp['v']), 1), step_at=t)
        _stp.update(v=v, t=t)
def read_llama_metrics():
    """the chat program's own counters (needs its --metrics switch): covers every program that uses Minerva,
    not only this panel. The program counts from zero each time it starts, so the differences are what gets logged."""
    try:
        with urllib.request.urlopen(LLAMA + '/metrics', timeout=3) as r: text = r.read().decode('utf-8', 'replace')
    except Exception:
        LIVE.update(metrics=False, tps_now=0); return
    m = dict(re.findall(r'^llamacpp:(\w+)\s+([0-9.eE+-]+)\s*$', text, re.M))
    try: out, tin, secs = int(float(m['tokens_predicted_total'])), int(float(m.get('prompt_tokens_total', 0))), float(m.get('tokens_predicted_seconds_total', 0))
    except (KeyError, ValueError): return
    t = time.time()
    if not LIVE.get('metrics'):                      # first reading since the panel (or the chat AI) started
        last = tok_last()
        if not last or out < last.get('out', 0): last = {'out': 0, 'in': 0, 'secs': 0.0}     # the chat AI was restarted: its count began again
        _met.update(last, t=t)
    if out < _met.get('out', 0): _met.update(out=0, **{'in': 0}, secs=0.0)
    d_out, d_in, d_secs = out - _met.get('out', 0), tin - _met.get('in', 0), secs - _met.get('secs', 0.0)
    if d_out > 0 or d_in > 0:
        tok_log(d_out, d_in, d_secs); tok_last({'out': out, 'in': tin, 'secs': secs})
    if d_out > 0:
        now_tps = d_out / d_secs if d_secs > 0.05 else d_out / max(0.5, t - _met['t'])
        LIVE.update(tps=round(now_tps, 1), tps_now=round(now_tps, 1), tps_at=time.strftime('%H:%M:%S'), tps_tokens=d_out); _met['idle'] = 0
    else:
        _met['idle'] += 1
        if _met['idle'] >= 2: LIVE['tps_now'] = 0
    _met.update({'out': out, 'in': tin, 'secs': secs, 't': t})
    LIVE.update(metrics=True, all_out=out, all_in=tin)
TOKEN_PRICES = {'in': 0.09, 'out': 0.30, 'label': 'Qwen3 30B hosted (OpenRouter, Nov 2026)', 'in2': 3.0, 'out2': 15.0, 'label2': 'a premium hosted model',
                'watts': 300, 'kwh': 0.15, 'pic': 0.04, 'mesh': 0.30, 'gpu_watts': 250, 'node_gpu_watts': 160}
# ----- picture and 3D work on the P40, counted from ComfyUI's own step counter (every job, whoever sent it: queue, panel, runner)
STEPS = {'acc': {'steps': 0, 'jobs': 0, 'secs': 0.0}, 'pid': None, 'v': 0, 't': 0.0, 'seen': 0, 'flushed': 0.0}
def steps_note(kind, pid=None, value=0):
    """kind: 'progress' (a step finished) or 'done' (a job ended). Kept in memory, written to tokens-log.json once a minute."""
    now_t = time.time()
    with LOCK:
        if kind == 'progress':
            if pid != STEPS['pid'] or value < STEPS['v']: STEPS.update(pid=pid, v=0, t=now_t, seen=0)
            d = value - STEPS['v']
            if d > 0:
                STEPS['acc']['steps'] += d; STEPS['acc']['secs'] += min(600.0, now_t - STEPS['t']) if STEPS['t'] else 0.0; STEPS['seen'] += d
                STEPS.update(v=value, t=now_t)
        elif kind == 'done':
            if STEPS['seen'] > 0: STEPS['acc']['jobs'] += 1
            STEPS.update(pid=None, v=0, t=0.0, seen=0)
    if kind == 'done' or now_t - STEPS['flushed'] > 60: steps_flush()
def steps_flush():
    with LOCK:
        a = STEPS['acc']; STEPS['flushed'] = time.time()
        if not (a['steps'] or a['jobs']): return
        t = load_json(TOKLOG_FILE, {}); d = t.setdefault('steps', {}).setdefault(time.strftime('%Y-%m-%d'), {'steps': 0, 'jobs': 0, 'secs': 0.0})
        d['steps'] += a['steps']; d['jobs'] += a['jobs']; d['secs'] = round(d['secs'] + a['secs'], 1)
        for old in sorted(t['steps'])[:-400]: del t['steps'][old]
        save_json(TOKLOG_FILE, t); STEPS['acc'] = {'steps': 0, 'jobs': 0, 'secs': 0.0}
_MESH = {'at': 0.0, 'days': {}}
def mesh_days():
    """finished 3D models per day (Assets\\<set>\\<name>\\<name>_game.glb), checked at most every 5 minutes"""
    if time.time() - _MESH['at'] < 300: return _MESH['days']
    days = {}
    for f in glob.glob(J(ASSETS, '*', '*', '*_game.glb')):
        try: d = time.strftime('%Y-%m-%d', time.localtime(os.path.getmtime(f)))
        except OSError: continue
        days[d] = days.get(d, 0) + 1
    _MESH.update(at=time.time(), days=days); return days
def token_prices(): return dict(TOKEN_PRICES, **(CFG.get('token_prices') or {}))
def tokens_report():
    t = node_pics_backfill(); days = t.get('days') or {}
    npics = t.get('nodepics') or {}
    if DEMO and not days:
        rnd = random.Random(7)
        for back in range(9):
            d = time.strftime('%Y-%m-%d', time.localtime(time.time() - back * 86400))
            days[d] = {'%02d' % h: {'out': rnd.randint(300, 9000), 'in': rnd.randint(500, 20000), 'secs': 0} for h in rnd.sample(range(9, 24), rnd.randint(2, 8))}
            for h in days[d].values(): h['secs'] = round(h['out'] / rnd.uniform(17, 24), 1)
    def tot(hours):
        o = sum(h.get('out', 0) for h in hours); s = sum(h.get('secs', 0) for h in hours)
        return {'out': o, 'in': sum(h.get('in', 0) for h in hours), 'secs': round(s, 1), 'tps': round(o / s, 1) if s > 0.5 else None}
    today = time.strftime('%Y-%m-%d'); th = days.get(today, {})
    every = [h for d in days.values() for h in d.values()]
    week = [h for d in sorted(days)[-7:] for h in days[d].values()]
    pr = token_prices()
    def worth(t):
        return {'cheap': round(t['in'] / 1e6 * pr['in'] + t['out'] / 1e6 * pr['out'], 4), 'premium': round(t['in'] / 1e6 * pr['in2'] + t['out'] / 1e6 * pr['out2'], 4),
                'power': round(t['secs'] / 3600 * pr['watts'] / 1000 * pr['kwh'], 4)}
    T, W, A = tot(th.values()), tot(week), tot(every)
    # ----- money saved by doing the work at home (estimate): tokens (this PC + Neurons), picture/3D jobs, finished 3D models, minus electricity
    sd = dict(t.get('steps') or {})
    if DEMO and not sd:
        rnd2 = random.Random(3)
        for back in range(9): sd[time.strftime('%Y-%m-%d', time.localtime(time.time() - back * 86400))] = {'steps': rnd2.randint(60, 900), 'jobs': rnd2.randint(2, 30), 'secs': rnd2.randint(600, 9000)}
    md = mesh_days()
    def saved(day_keys):
        tk = [h for d in day_keys for h in days.get(d, {}).values()] + [h for n in (t.get('nodes') or {}).values() for d in day_keys for h in (n.get('days') or {}).get(d, {}).values()]
        tin, tout, tsecs = sum(h.get('in', 0) for h in tk), sum(h.get('out', 0) for h in tk), sum(h.get('secs', 0) for h in tk)
        st = [sd[d] for d in day_keys if d in sd]
        steps, jobs, gsecs = sum(x.get('steps', 0) for x in st), sum(x.get('jobs', 0) for x in st), sum(x.get('secs', 0) for x in st)
        meshes = sum(md.get(d, 0) for d in day_keys)
        np_ = [n[d] for n in npics.values() for d in day_keys if d in n]
        npc, nsecs = sum(x.get('pics', 0) for x in np_), sum(x.get('secs', 0) for x in np_)
        tok_cheap = tin / 1e6 * pr['in'] + tout / 1e6 * pr['out']; tok_prem = tin / 1e6 * pr['in2'] + tout / 1e6 * pr['out2']
        pics = (jobs + npc) * pr['pic']; mesh = meshes * pr['mesh']
        power = tsecs / 3600 * pr['watts'] / 1000 * pr['kwh'] + gsecs / 3600 * pr['gpu_watts'] / 1000 * pr['kwh'] + nsecs / 3600 * pr.get('node_gpu_watts', 160) / 1000 * pr['kwh']
        return {'tokens_in': tin, 'tokens_out': tout, 'steps': steps, 'jobs': jobs, 'gpu_hours': round(gsecs / 3600, 1), 'meshes': meshes,
                'node_pics': npc, 'node_pic_hours': round(nsecs / 3600, 1), 'node_pics_usd': round(npc * pr['pic'], 4),
                'tokens_usd': round(tok_cheap, 4), 'tokens_usd_premium': round(tok_prem, 4), 'pictures_usd': round(pics, 4), 'meshes_usd': round(mesh, 4),
                'power_usd': round(power, 4), 'net': round(tok_cheap + pics + mesh - power, 4), 'net_premium': round(tok_prem + pics + mesh - power, 4)}
    alld = sorted(set(days) | set(sd) | set(md) | {d for n in (t.get('nodes') or {}).values() for d in (n.get('days') or {})} | {d for n in npics.values() for d in n})
    savings = {'today': saved([today]), 'week': saved(sorted(alld)[-7:] if alld else []), 'all': saved(alld), 'since': alld[0] if alld else None}
    nodes = []
    for nid, n in (t.get('nodes') or {}).items():
        nd = n.get('days') or {}
        nodes.append({'id': nid, 'name': n.get('name') or nid[:8], 'today': tot(nd.get(today, {}).values()), 'week': tot([h for d in sorted(nd)[-7:] for h in nd[d].values()]),
                      'all': tot([h for d in nd.values() for h in d.values()]),
                      'models': sorted([dict(tot([v]), model=k, answers=v.get('answers', 0)) for k, v in (n.get('models') or {}).items()], key=lambda x: -x['out'])})
    nodes.sort(key=lambda x: -x['all']['out'])
    house = {k: tot([dict(out=x[k]['out'], secs=x[k]['secs'], **{'in': x[k]['in']}) for x in [{'today': T, 'week': W, 'all': A}] + nodes]) for k in ('today', 'week', 'all')}
    for k in house: house[k]['worth'] = worth(house[k])
    wk = sorted({d for n in npics.values() for d in n})[-7:]
    def pc(n, keys):
        x = [n[d] for d in keys if d in n]; c, s = sum(v.get('pics', 0) for v in x), sum(v.get('secs', 0) for v in x)
        return {'pics': c, 'mins': round(s / 60 / c, 1) if c and s else None}
    node_pics = sorted([{'name': nm, 'today': pc(n, [today]), 'week': pc(n, wk), 'all': pc(n, list(n))} for nm, n in npics.items()], key=lambda x: -x['all']['pics'])
    return {'nodes': nodes, 'house': house, 'savings': savings, 'node_pics': node_pics,
            'today': dict(T, worth=worth(T)), 'week': dict(W, worth=worth(W)), 'all': dict(A, worth=worth(A)), 'prices': pr, 'first_day': min(days) if days else None,
            'hours': [dict(tot([th['%02d' % i]]) if '%02d' % i in th else {'out': 0, 'in': 0, 'secs': 0, 'tps': None}, hour=i) for i in range(24)],
            'days': [dict(tot(days[d].values()), day=d, busiest=max(days[d], key=lambda k: days[d][k].get('out', 0)) if days[d] else None) for d in sorted(days, reverse=True)[:60]],
            'source': 'the chat program itself, so every app that uses Minerva is counted' if LIVE.get('metrics') else
                      'chats sent from Local-Brain only, until Minerva is restarted once (Services page)', 'now': time.strftime('%H:%M'),
            'sweep': sweep_latest()}

def usage_add(who, kind, seconds=0.0, **more):
    """more: tokens_in, tokens_out, tokens_guessed, bytes_up, bytes_down - added to the day's totals"""
    with LOCK:
        u = load_json(USAGE_FILE, {})
        day = time.strftime('%Y-%m-%d')
        d = u.setdefault(day, {}).setdefault(who, {})
        d[kind] = d.get(kind, 0) + 1
        d['seconds'] = round(d.get('seconds', 0) + seconds, 1)
        for k, v in more.items():
            if v: d[k] = d.get(k, 0) + int(v)
        for old in sorted(u)[:-60]: del u[old]
        save_json(USAGE_FILE, u)
MODEL_USE_FILE = J(PANEL_DIR, 'usage-models.json')   # v33: online models, per day: {day: {"service|model": {n, in, out, guessed, secs}}}
def model_use_add(who, model, tin=0, tout=0, guessed=False, secs=0.0):
    """books one online request against the exact model that answered (tokens from the service, or a guess)"""
    model = str(model or '?').strip()[:120] or '?'
    with LOCK:
        u = load_json(MODEL_USE_FILE, {})
        d = u.setdefault(time.strftime('%Y-%m-%d'), {}).setdefault('%s|%s' % (who, model), {})
        d['n'] = d.get('n', 0) + 1
        d['in'] = d.get('in', 0) + int(tin or 0); d['out'] = d.get('out', 0) + int(tout or 0)
        if guessed: d['guessed'] = d.get('guessed', 0) + int(tin or 0) + int(tout or 0)
        d['secs'] = round(d.get('secs', 0) + float(secs or 0), 1)
        for old in sorted(u)[:-90]: del u[old]
        save_json(MODEL_USE_FILE, u)
def model_use_summary():
    """rows per online model: today, last 7 days, last 30 days (requests and tokens), busiest first"""
    u = load_json(MODEL_USE_FILE, {}); days = sorted(u); today = time.strftime('%Y-%m-%d')
    names = {x['id']: x.get('name', x['id']) for x in presets()['chat']}; names.update(gemini='Gemini (Antigravity)', switchyard='Switchyard')
    rows = {}
    import datetime
    t0 = datetime.date.today()
    for day in reversed(days):
        try: i = (t0 - datetime.date.fromisoformat(day)).days       # calendar days ago, not "recorded days ago"
        except ValueError: continue
        for key, v in u[day].items():
            who, _, model = key.partition('|')
            r = rows.setdefault(key, {'service': names.get(who, who), 'who': who, 'model': model, 'last': day,
                                      'today': {'n': 0, 'tok': 0}, 'week': {'n': 0, 'tok': 0}, 'month': {'n': 0, 'tok': 0}, 'all': {'n': 0, 'tok': 0, 'in': 0, 'out': 0, 'guessed': 0}})
            tok = int(v.get('in', 0)) + int(v.get('out', 0))
            spans = ['all'] + (['month'] if i < 30 else []) + (['week'] if i < 7 else []) + (['today'] if day == today else [])
            for sp in spans: r[sp]['n'] += int(v.get('n', 0)); r[sp]['tok'] += tok
            r['all']['in'] += int(v.get('in', 0)); r['all']['out'] += int(v.get('out', 0)); r['all']['guessed'] += int(v.get('guessed', 0))
    out = sorted(rows.values(), key=lambda r: (-r['month']['tok'], -r['all']['tok']))
    return {'rows': out, 'since': days[0] if days else None,
            'total': {sp: {'n': sum(r[sp]['n'] for r in out), 'tok': sum(r[sp]['tok'] for r in out)} for sp in ('today', 'week', 'month', 'all')}}
def usage_summary():
    u = load_json_cached(USAGE_FILE, {})
    today = time.strftime('%Y-%m-%d'); week = sorted(u)[-7:]
    out = {}
    for who in ['gemini', 'local'] + [x['id'] for x in presets()['chat'] if x.get('kind') == 'openai']:
        t = u.get(today, {}).get(who, {})
        w = {}
        for day in week:
            for k, v in u.get(day, {}).get(who, {}).items(): w[k] = round(w.get(k, 0) + v, 1)
        out[who] = {'today': t, 'week': w}
    return out

# ----------------------------------------------------------------------------- small helpers
def guess_tokens(text):
    return max(1, len(text or '') // 4)          # rough rule of thumb, only used when a service does not report its count
def msg_chars(messages):
    n = 0
    for m in messages:
        c = m.get('content')
        n += len(c) if isinstance(c, str) else sum(len(x.get('text', '')) for x in c if isinstance(x, dict)) if isinstance(c, list) else 0
    return n
def count_usage(who, kind, seconds, usage, messages, answer, up, down, model=None):
    """books one answer: token counts from the service when it reports them, a rough guess otherwise"""
    u = usage or {}
    tin, tout = u.get('prompt_tokens'), u.get('completion_tokens')
    guessed = tin is None or tout is None
    if tin is None: tin = msg_chars(messages) // 4
    if tout is None: tout = guess_tokens(answer)
    usage_add(who, kind, seconds, tokens_in=tin, tokens_out=tout, tokens_guessed=(tin + tout) if guessed else 0, bytes_up=up, bytes_down=down)
    if who != 'local' and model: model_use_add(who, model, tin, tout, guessed, seconds)
    if who == 'local' and not LIVE.get('metrics'): tok_log(tout, tin, seconds)
    return tout
def note_speed(tokens, seconds, tps=None):
    if tps is None and tokens and seconds > 0.2: tps = tokens / seconds
    if tps: LIVE.update(tps=round(float(tps), 1), tps_at=time.strftime('%H:%M:%S'), tps_tokens=int(tokens or 0))

_net_prev = [None]
def read_net():
    """whole-PC network traffic in bytes per second (down, up), from Windows' own interface counters"""
    if DEMO:
        t = time.time(); b = max(0.0, __import__('math').sin(t / 7))
        return 2000 + 900000 * b * b, 1500 + 40000 * b
    if not WIN: return None, None
    cur = None
    for line in run(['netstat', '-e'], 8).splitlines():
        f = line.split()
        if len(f) >= 3 and f[-1].isdigit() and f[-2].isdigit(): cur = (int(f[-2]), int(f[-1]), time.time()); break
    prev, _net_prev[0] = _net_prev[0], cur
    if not cur or not prev or cur[2] <= prev[2]: return None, None
    d, u, dt = cur[0] - prev[0], cur[1] - prev[1], cur[2] - prev[2]
    if d < 0 or u < 0: return None, None            # the counter wrapped or was reset
    return d / dt, u / dt

def http_json(url, data=None, timeout=8):
    req = urllib.request.Request(url, data=None if data is None else json.dumps(data).encode(),
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r: return json.loads(r.read().decode('utf-8', 'replace') or 'null')
def port_open(port):
    s = socket.socket(); s.settimeout(0.4)
    try: s.connect(('127.0.0.1', port)); return True
    except OSError: return False
    finally: s.close()
def run(args, timeout=20):
    try:      # audit A14: errors='replace' - one odd character in a program's output (PowerShell writes OEM code page) must not throw
        return subprocess.run(args, capture_output=True, text=True, errors='replace', timeout=timeout, creationflags=NOWIN).stdout
    except (OSError, subprocess.SubprocessError, ValueError): return ''
def powershell(script, timeout=25):
    return run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', script], timeout)
def tail(path, lines=120, max_bytes=60000):
    try:
        with open(path, 'rb') as f:
            f.seek(0, 2); size = f.tell(); f.seek(max(0, size - max_bytes))
            text = f.read().decode('utf-8', 'replace')
    except OSError: return ''
    return '\n'.join(text.replace('\r', '').split('\n')[-lines:])
def find_first(paths):
    for p in paths:
        if p and os.path.isfile(p): return p
    return None
def inside(path, base):
    try: return os.path.commonpath([os.path.abspath(path), os.path.abspath(base)]) == os.path.abspath(base)
    except ValueError: return False

SMI = find_first([J(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'nvidia-smi.exe'),
                  J(os.environ.get('ProgramFiles', r'C:\Program Files'), 'NVIDIA Corporation', 'NVSMI', 'nvidia-smi.exe')]) if WIN else shutil.which('nvidia-smi')


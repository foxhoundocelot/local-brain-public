# 89zzzzz_glia.py - GLIA: non-AI job lanes on the cluster (Glia Phase 1, Nov 26 2026, glia-core chat; plan: Glia-Plan.md in the
# owner's hand-offs). Glial cells do the brain's non-thinking work: compiles, renders, encodes, chores.
#
#   - Recipes: Panel\glia\recipes\<kind>.json (see Panel\glia\README.md). A recipe picks a RUNNER inside Tools\Glia-Worker.ps1
#     and fills its checked parameters; it never carries a command line. Adding a kind on an existing runner = a new file.
#   - Capabilities: the hub asks each accepted Neuron (signed node_run, like the Blender check in 89n) for cores, RAM, its
#     Glia folder and which tools it has (Blender, ffmpeg, 7-Zip, FASTBuild, Unity). Kept in C:\LocalAI\Glia\caps.json, again
#     after 24 h or on Refresh. No Neuron update needed.
#   - Queue + dispatch: a job is split into parts; a free PC takes one part. Same rules as the Blender builds (89n bh_free):
#     online, not paused (a "pause_when" program like Unity / Steam / Blender running), not on battery, under its heat limit
#     (blend_limits: max_temp / resume / rest_s, shared with the builds), under its Glia max_jobs (default 1), inside its
#     allowed hours (glia_hours, the GE76 nights only), not held by a chat on the Callosum board (<pc>:glia, <pc>:cpu, <pc>:*).
#     heat "cpu" parts and Blender builds / script jobs count together (one heavy CPU job per PC). The Dell takes no Glia work.
#     A part that fails is tried once more on another PC. Results: <cluster share>\Glia\<job>\<part>\ (site.json cluster.glia_out),
#     or C:\LocalAI\Glia\out\ when the share can't be reached.
#   - Power: PC draw while a part runs = idle W + CPU W x CPU load + the cards' own reported watts (glia_watts table per PC,
#     estimates until measured), shown in W and A (120 V); energy and cost (glia_kwh, 14c) per part and per job, written to
#     Logs\glia-jobs.jsonl and to tokens-log.json ("glia": per day) for the Usage numbers.
#   - Shown: Jobs page under CLUSTER (ui\x_glia.js), the phone's Cluster tab (ops glia / glia_do), the Callosum board (lb-glia),
#     each PC's Cluster work line. Runner tool {"tool":"glia"} and Tools\localbrain_mcp.py (glia_* tools) for Claude chats.
#   - Phase 2 (Nov 27, glia-render chat): Blender render farm on this same dispatch. Split "frames" = one part per chunk of frames
#     (runner blender-render), the frames land flat in <job>\frames\, and a JOIN part (recipe "join": runner ffmpeg-stitch, needs
#     ffmpeg) waits until every chunk is done, then stitches <job>\video\<title>.mp4 (music muxed in). One Blender version per job
#     (major.minor, "auto" = the one most PCs have), one device per job (cpu / gpu; GPU only on the cards glia_gpu allows, not held on
#     the board). Input files: "file" params, sent through the node door (/neuron/g/glfile, cached per PC by name+size+date) or
#     copied from the cluster share (only PCs whose capability check reached the share take those parts).
GLIA_DIR = J(ROOT, 'Glia')
GLIA_RECIPES = J(HERE, 'glia', 'recipes')
GLIA_STATE = J(GLIA_DIR, 'state.json')
GLIA_CAPS = J(GLIA_DIR, 'caps.json')
GLIA_PACKS = J(GLIA_DIR, 'packs')
GLIA_LOG = J(LOGS, 'glia-jobs.jsonl')
GLIA_RUNNERS = ('test-hello', 'blender-script', 'blender-render', 'ffmpeg-stitch')   # must match the switch in Tools\Glia-Worker.ps1
# Dec 8 (glia-plugins): more runners without touching the worker's switch: Tools\Glia-Runners\<runner>.ps1 defines
# Run-Plugin($jj, $out) and returns an exit code; every Tools\Glia-Runners\<runner>.* file travels in the pack (tools\runners\).
# A part may add job.json fields for its runner: GLIA_PACK_HOOKS[runner] = fn(part, job, jj, zipfile, pc).
GLIA_PLUGIN_DIR = J(TOOLS, 'Glia-Runners')
if not os.path.isdir(GLIA_PLUGIN_DIR) and os.path.isdir(J(HERE, '..', 'Tools', 'Glia-Runners')):   # tests / smoke: a throw-away root
    GLIA_PLUGIN_DIR = os.path.abspath(J(HERE, '..', 'Tools', 'Glia-Runners'))
GLIA_PACK_HOOKS = globals().setdefault('GLIA_PACK_HOOKS', {})


def glia_runner_names():
    """the built-in runners + every plugin runner file in Tools\\Glia-Runners"""
    extra = []
    for f in sorted(glob.glob(J(GLIA_PLUGIN_DIR, '*.ps1'))):
        n = os.path.splitext(os.path.basename(f))[0]
        if re.match(r'^[a-z0-9][a-z0-9-]{0,40}$', n) and n not in GLIA_RUNNERS: extra.append(n)
    return tuple(GLIA_RUNNERS) + tuple(extra)


GLIA_MAX_PARTS = 60
# PC -> card name words Glia GPU parts may use (the rest stay for chat / pictures); change on the Jobs page (Limits and power)
# repo split (Nov 30): this cluster's PCs live in site.json (cluster.glia_gpu / glia_watts / glia_hours / glia_out), not in the code
GLIA_GPU = {str(k).upper(): str(v) for k, v in (site('cluster.glia_gpu') or {}).items()}
GLIA_TOOLS = ('blender', 'ffmpeg', '7zip', 'fbuild', 'unity')
GLIA_HEATS = ('light', 'cpu', 'gpu')
GLIA_CAPS_MAX_AGE = 24 * 3600
GLIA_MAX_INPUT = 400 * 1048576
GLIA_KEEP_DONE = 60                                              # finished jobs kept on the page
# PC -> (idle W, extra W at 100 % CPU): estimates from the CPUs in HARDWARE-AND-CLUSTER.md; change on the Jobs page
GLIA_WATTS = {str(k).upper(): tuple(v)[:2] for k, v in (site('cluster.glia_watts') or {}).items() if isinstance(v, (list, tuple)) and len(v) >= 2}
GLIA_WATTS_GUESS = (40, 65)
GLIA_HOURS = {str(k).upper(): str(v) for k, v in (site('cluster.glia_hours') or {}).items()}     # night-shift-only PCs
CFG.setdefault('glia_on', True)
GL = {'lock': threading.RLock(), 'jobs': {}, 'parts': {}, 'tokens': {}, 'caps': {}, 'probing': set(), 'error': '', 'last': '',
      'dirty': False, 'bl_end': {}}


# ---------------------------------------------------------------- settings
def glia_kwh():
    try: return float(CFG.get('glia_kwh') or 0.14)
    except (TypeError, ValueError): return 0.14


def glia_out_cfg(): return str(CFG.get('glia_out') or site('cluster.glia_out') or J(ROOT, 'Glia', 'out'))


def glia_max_jobs(pc):
    try: return max(1, min(8, int(((CFG.get('glia_limits') or {}).get(str(pc).upper()) or {}).get('max_jobs') or 1)))
    except (TypeError, ValueError): return 1


def glia_hours(pc):
    m = dict(GLIA_HOURS, **{str(k).upper(): v for k, v in (CFG.get('glia_hours') or {}).items()})
    return str(m.get(str(pc).upper()) or '')


def glia_in_hours(pc, t=None):
    """'' = any time; '22-07' = from 22:00 to 07:00 (over midnight); '9-17' = day only"""
    mt = re.match(r'^\s*(\d{1,2})\s*-\s*(\d{1,2})\s*$', glia_hours(pc))
    if not mt: return True
    a, b = int(mt.group(1)) % 24, int(mt.group(2)) % 24
    cur = time.localtime(t or time.time()).tm_hour
    if a == b: return True
    return a <= cur < b if a < b else (cur >= a or cur < b)


def glia_watts_of(pc):
    w = (CFG.get('glia_watts') or {}).get(str(pc).upper())
    if isinstance(w, (list, tuple)) and len(w) == 2:
        try: return float(w[0]), float(w[1])
        except (TypeError, ValueError): pass
    return tuple(float(x) for x in GLIA_WATTS.get(str(pc).upper(), GLIA_WATTS_GUESS))


def glia_reported_watts(hw):
    """Neuron 2.14+: the PC's own watts from its heartbeat (rest of the PC + CPU + cards), or None for an older Neuron"""
    pw = (hw or {}).get('power')
    if not isinstance(pw, dict): return None
    try: w = float(pw.get('watts'))
    except (TypeError, ValueError): return None
    return round(w, 1) if 0 < w < 5000 else None


def glia_pc_power(pc, hw):
    """(watts now, 'reported' | 'guess'): what the PC reports itself, else the GLIA_WATTS / Jobs-page guess"""
    w = glia_reported_watts(hw)
    if w is not None: return w, 'reported'
    return glia_guess_watts(pc, hw), 'guess'


def glia_pc_watts(pc, hw):
    """the PC's draw now: its own report (Neuron 2.14+), else the guess"""
    return glia_pc_power(pc, hw)[0]


def glia_guess_watts(pc, hw):
    """the PC's draw now (guess, for PCs that don't report): idle + CPU part x load + what its cards report"""
    idle, cpu_w = glia_watts_of(pc)
    try: load = max(0.0, min(100.0, float(hw.get('cpu') or 0))) / 100.0
    except (TypeError, ValueError): load = 0.0
    gw = 0.0
    for g in hw.get('gpus') or []:
        try: gw += float(g.get('watts') or 0)
        except (TypeError, ValueError): pass
    return round(idle + cpu_w * load + gw, 1)


def glia_amps(w): return None if w is None else round(float(w) / 120.0, 2)


def glia_gpu_cards(pc):
    """card name words this PC's Glia GPU parts may use ([] = no GPU parts here)"""
    pc = str(pc).upper()
    m = dict(GLIA_GPU, **{str(k).upper(): v for k, v in (CFG.get('glia_gpu') or {}).items()})
    return [w for w in re.split(r'[\s,]+', str(m.get(pc) or '').lower()) if w]


def glia_card_res(pc, hw):
    """board names (am5:5060 ...) of this PC's cards that Glia may use, from the heartbeat's card list"""
    words = glia_gpu_cards(pc)
    out = []
    try:
        short = cb_pc(pc)
        for i, g in enumerate(hw.get('gpus') or []):
            if any(w in str(g.get('name') or '').lower() for w in words): out.append('%s:%s' % (short, cb_card_name(g.get('name'), i)))
    except NameError: pass
    return out


def glia_cards_free(nid, pc, hw=None):
    """Dec 3 (part holds): (words, board names, why) - the allowed cards of this PC a new GPU part may take NOW. A card is
    out while a chat holds it on the board, while Local-Brain runs a picture / shape / paint on it, or while another Glia GPU
    part renders on it; the PC's other allowed cards stay usable (before: one busy card closed the whole PC). The render picks
    its cards by word (GLIA_GPUS), so a word that also names a busy card is left out. why = the reason when nothing is free."""
    if hw is None:
        with NODE_LOCK: hw = ((NODES.get(nid) or {}).get('beat') or {}).get('hw') or {}
    words = glia_gpu_cards(pc)
    try: short = cb_pc(pc)
    except NameError: return words, [], ''
    cards = [(i, '%s:%s' % (short, cb_card_name(g.get('name'), i)), str(g.get('name') or '').lower())
             for i, g in enumerate(hw.get('gpus') or []) if any(w in str(g.get('name') or '').lower() for w in words)]
    taken = set()
    for p in glia_running_on(pc, 'gpu'):
        taken |= set(p.get('cards') or [c[1] for c in cards])          # a part from before this change renders on all of them
    with NODE_LOCK: pic = (((NODES.get(nid) or {}).get('beat') or {}).get('pic') or {})
    busy, board_why, job_why = set(), '', ''
    for i, res, nm in cards:
        e = cb_chat_holder(res)
        h = card_held(nid, i)
        if e: busy.add(i); board_why = board_why or '%s holds %s on the board' % (e['chat'], res)
        elif res in taken: busy.add(i); job_why = job_why or 'its GPU is busy (%s: another Glia part)' % res
        elif h and not h.get('tt'): busy.add(i); job_why = job_why or 'its GPU is busy (%s: %s)' % (res, h.get('name') or 'a GPU job')
        elif i == 0 and pic.get('job'): busy.add(i); job_why = job_why or 'its GPU is busy (%s: %s)' % (res, pic.get('name') or 'a picture')
    okw = [w for w in words if not any(w in nm for i, _r, nm in cards if i in busy)]
    free = [res for i, res, nm in cards if i not in busy and any(w in nm for w in okw)]
    return okw, free, '' if free else (board_why or job_why)


# ---------------------------------------------------------------- recipes
def glia_recipes():
    """{kind: recipe} from Panel\\glia\\recipes\\*.json; a broken file is listed in GL['error'] and left out"""
    out, bad = {}, []
    for f in sorted(glob.glob(J(GLIA_RECIPES, '*.json'))):
        r = load_json(f, None)
        kind = os.path.splitext(os.path.basename(f))[0]
        if not isinstance(r, dict) or r.get('runner') not in glia_runner_names() or not re.match(r'^[a-z0-9][a-z0-9-]{0,40}$', kind):
            bad.append(os.path.basename(f)); continue
        r = dict(r, kind=kind)
        r['needs'] = [t for t in (r.get('needs') or []) if t in GLIA_TOOLS]
        r['heat'] = r.get('heat') if r.get('heat') in GLIA_HEATS else 'cpu'
        r['params'] = r.get('params') if isinstance(r.get('params'), dict) else {}
        r['split'] = r.get('split') if isinstance(r.get('split'), dict) else {'by': 'none'}
        out[kind] = r
    GL['recipe_error'] = 'recipes not used (bad file or unknown runner): %s' % ', '.join(bad) if bad else ''
    return out


def _glia_param(name, spec, v):
    t = spec.get('type') or 'text'
    lbl = spec.get('label') or name
    if v is None or v == '': v = spec.get('default')
    if t == 'int':
        try: v = int(v)
        except (TypeError, ValueError): raise RuntimeError('%s must be a whole number' % lbl)
        lo, hi = spec.get('min'), spec.get('max')
        if (lo is not None and v < lo) or (hi is not None and v > hi): raise RuntimeError('%s must be %s to %s' % (lbl, lo, hi))
        return v
    if v is None: raise RuntimeError('%s is needed' % lbl)
    v = str(v).strip()
    if t == 'choice':
        if v not in [str(c) for c in spec.get('choices') or []]: raise RuntimeError('%s: pick one of %s' % (lbl, ', '.join(map(str, spec.get('choices') or []))))
        return v
    if t == 'script':
        if not re.match(spec.get('pattern') or r'^h3d_[A-Za-z0-9_]+\.py$', v) or not os.path.isfile(J(TOOLS, v)):
            raise RuntimeError('%s: %s is not an approved script in Tools' % (lbl, v))
        return v
    if t == 'file':
        if v == '' and spec.get('optional'): return ''
        if v.lower() in [str(a).lower() for a in spec.get('allow') or []]: return v.lower()
        return glia_file_path(v, spec, lbl)
    if re.search(r'[\\/:"\n\r`$;&|<>]', v) or len(v) > 120: raise RuntimeError('%s: plain words only' % lbl)
    if spec.get('pattern') and not re.match(spec['pattern'], v): raise RuntimeError('%s: %s does not fit' % (lbl, v))
    return v


def glia_share_root():
    """the cluster share the Glia folder sits on (\\\\PC\\share)"""
    return os.path.dirname(glia_out_cfg().rstrip('\\/'))


def glia_file_path(v, spec, lbl):
    """a file param: a file inside C:\\LocalAI (sent through the node door) or in <share>\\Glia\\inputs (N:\\Glia\\inputs, copied by
    the PC itself); the right type (ext) and readable by the plan rules"""
    v = v.strip().strip('"')
    if re.match(r'^[Nn]:[\\/]', v): v = glia_share_root() + '\\' + v[3:]
    full = os.path.abspath(v)
    ext = [str(e).lower() for e in spec.get('ext') or []]
    if ext and os.path.splitext(full)[1].lower() not in ext: raise RuntimeError('%s: must be a %s file' % (lbl, ' / '.join(ext)))
    share_in = os.path.abspath(J(glia_out_cfg(), 'inputs'))
    if not (inside(full, ROOT) or inside(full, share_in)): raise RuntimeError('%s: put the file inside C:\\LocalAI or in N:\\Glia\\inputs' % lbl)
    if not os.path.isfile(full) or not plan_read_ok(full): raise RuntimeError('%s: file not allowed or missing: %s' % (lbl, full))
    return full


def glia_file_rec(key, path, spec, max_mb):
    """what a part needs to fetch a file: pack mode (from the hub) or share mode (the PC copies it); cache name = name+size+date"""
    st = os.stat(path)
    share = inside(os.path.abspath(path), os.path.abspath(J(glia_out_cfg(), 'inputs')))
    if not share and st.st_size > min(GLIA_MAX_INPUT, int(max_mb or 400) * 1048576):
        raise RuntimeError('%s is %d MB: over %d MB, put it in N:\\Glia\\inputs instead' % (os.path.basename(path), st.st_size // 1048576, min(400, int(max_mb or 400))))
    base, ext = os.path.splitext(os.path.basename(path))
    return {'key': key, 'name': os.path.basename(path), 'mode': 'share' if share else 'pack', 'path': path, 'size': st.st_size,
            'cache': '%s-%d-%d%s' % (re.sub(r'[^A-Za-z0-9_-]', '_', base)[:40], st.st_size, int(st.st_mtime), ext.lower()), 'use': spec.get('use') or 'parts'}


def _glia_item(rec, it, n):
    name = re.sub(r'[^A-Za-z0-9_-]', '_', str(it.get('name') or 'part%02d' % n))[:60]
    lim = rec.get('inputs') or {}
    ins, total = [], 0
    files = it.get('inputs') or []
    if len(files) > int(lim.get('max_files', 20) or 0): raise RuntimeError('%s: at most %s input files' % (name, lim.get('max_files', 20)))
    for f in files:
        f = os.path.abspath(str(f))
        if not inside(f, ROOT) or not os.path.isfile(f) or not plan_read_ok(f): raise RuntimeError('%s: input not allowed or missing: %s' % (name, f))
        total += os.path.getsize(f); ins.append(f)
    if total > min(GLIA_MAX_INPUT, int(lim.get('max_mb', 400) or 400) * 1048576): raise RuntimeError('%s: inputs are too big' % name)
    args = [str(a) for a in (it.get('args') or [])][:20]
    for a in args:
        if re.search(r'[\\/:"\n\r`$;&|<>]', a): raise RuntimeError('%s: args must be plain names or numbers: %s' % (name, a))
    return name, ins, args


# ---------------------------------------------------------------- state on disk (jobs survive a restart; results still land)
def glia_dirty(): GL['dirty'] = True


def glia_save(force=False):
    if not (GL['dirty'] or force): return
    with GL['lock']:
        data = json.loads(json.dumps({'jobs': GL['jobs'], 'parts': GL['parts']}))
        GL['dirty'] = False
    try: os.makedirs(GLIA_DIR, exist_ok=True); save_json(GLIA_STATE, data)
    except Exception as e: GL['error'] = 'saving the Glia queue: %s' % str(e)[:160]


def glia_load():
    d = load_json(GLIA_STATE, None) or {}
    with GL['lock']:
        GL['jobs'] = d.get('jobs') if isinstance(d.get('jobs'), dict) else {}
        GL['parts'] = d.get('parts') if isinstance(d.get('parts'), dict) else {}
        GL['tokens'] = {}
        for pid, p in GL['parts'].items():
            if p.get('state') == 'sending': p.update(state='queued', pc='', nid='', token='')      # never started: hand it out again
            if p.get('state') == 'running' and p.get('token'): GL['tokens'][p['token']] = pid
        c = load_json(GLIA_CAPS, None)
        GL['caps'] = c if isinstance(c, dict) else {}


glia_load()


# ---------------------------------------------------------------- capability check
GLIA_CAPS_PS = r'''
$base = if ((Test-Path 'D:\') -and ((Get-PSDrive D -ErrorAction SilentlyContinue).Free -gt 20GB)) { 'D:\LocalAI-Glia' } else { "$env:SystemDrive\LocalAI-Glia" }
function FindTool($names, $paths) { foreach ($n in $names) { $c = Get-Command $n -ErrorAction SilentlyContinue | Select-Object -First 1; if ($c) { return $c.Source } }; foreach ($p in $paths) { if ($p -and (Test-Path $p)) { return $p } }; return '' }
$ff = FindTool @('ffmpeg.exe') @("$base\tools\ffmpeg\bin\ffmpeg.exe", 'C:\ffmpeg\bin\ffmpeg.exe', "$env:ProgramFiles\ffmpeg\bin\ffmpeg.exe")
$sz = FindTool @('7z.exe') @("$env:ProgramFiles\7-Zip\7z.exe", "${env:ProgramFiles(x86)}\7-Zip\7z.exe")
$fb = FindTool @('FBuild.exe') @("$base\tools\fastbuild\FBuild.exe", "$env:ProgramFiles\FASTBuild\FBuild.exe")
$un = @(); foreach ($r in @("$env:ProgramFiles\Unity\Hub\Editor", 'D:\Unity\Hub\Editor', 'D:\Program Files\Unity\Hub\Editor')) { if (Test-Path $r) { $un += @(Get-ChildItem $r -Directory -ErrorAction SilentlyContinue | Where-Object { Test-Path (Join-Path $_.FullName 'Editor\Unity.exe') } | ForEach-Object { $_.Name }) } }
$bls = @(); foreach ($r in @("$env:ProgramFiles\Blender Foundation", 'D:\LocalAI-Blender', "$env:SystemDrive\LocalAI-Blender")) { if (Test-Path $r) { $bls += @(Get-ChildItem $r -Recurse -Depth 2 -Filter blender.exe -ErrorAction SilentlyContinue | Where-Object { $_.FullName -notmatch '\\work\\' } | Select-Object -First 4 | ForEach-Object { $v = ''; try { $l = (& $_.FullName --version 2>$null | Select-Object -First 1); if ($l -match 'Blender (\d+\.\d+\.\d+)') { $v = $Matches[1] } } catch { }; [ordered]@{ path = $_.FullName; ver = $v } }) } }
$bl = if ($bls.Count) { $bls[0].path } else { '' }
$share = $false; try { $share = [bool](Test-Path '__SHARE__') } catch { }
$cpu = @(Get-CimInstance Win32_Processor)
$cores = ($cpu | Measure-Object NumberOfCores -Sum).Sum; $thr = ($cpu | Measure-Object NumberOfLogicalProcessors -Sum).Sum
$ram = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
$free = 0; try { $free = [math]::Round((Get-PSDrive ($base.Substring(0,1))).Free / 1GB) } catch { }
[ordered]@{ base = $base; free_gb = $free; cores = $cores; threads = $thr; ram_gb = $ram; cpu = "$($cpu[0].Name)".Trim(); ffmpeg = $ff; sevenzip = $sz; fbuild = $fb; unity = @($un); blender = $bl; blenders = @($bls); share = $share; ps = $PSVersionTable.PSVersion.ToString() } | ConvertTo-Json -Compress -Depth 4
'''


def glia_names():
    """[(nid, PC name)] accepted Neurons (not the hub), in glia_pcs order when that is set"""
    want = [str(x).upper() for x in (CFG.get('glia_pcs') or [])]
    hub = (socket.gethostname() or '').upper()
    with NODE_LOCK:
        saved = nodes_saved()
        all_ = [(nid, str((live.get('beat') or {}).get('name') or '').upper()) for nid, live in NODES.items() if (saved.get(nid) or {}).get('approved')]
    all_ = [x for x in all_ if x[1] and x[1] != hub]
    try: all_ = [x for x in all_ if not node_is_phone(x[0])]          # Nov 27: a lent phone answers chat only, it runs no commands
    except NameError: pass
    if want: return sorted([x for x in all_ if x[1] in want], key=lambda x: want.index(x[1]))
    return sorted(all_, key=lambda x: x[1])


def glia_probe(pc):
    pc = str(pc).upper()
    with GL['lock']:
        if pc in GL['probing']: return GL['caps'].get(pc)
        GL['probing'].add(pc)
        rec = dict(GL['caps'].get(pc) or {}, name=pc, checked=time.time(), at=now())
    try:
        d = _bh_json_out(node_run(pc, GLIA_CAPS_PS.replace('__SHARE__', _ps_q(glia_out_cfg())), 150, 170))
        rec.update({k: d.get(k) for k in ('base', 'free_gb', 'cores', 'threads', 'ram_gb', 'cpu', 'ffmpeg', 'sevenzip', 'fbuild', 'blender', 'ps')})
        bl = d.get('blenders')
        bl = bl if isinstance(bl, list) else [bl] if isinstance(bl, dict) else []
        rec['blenders'] = [{'path': str(b.get('path')), 'ver': str(b.get('ver') or '')} for b in bl if isinstance(b, dict) and b.get('path')][:8]
        rec['share'] = bool(d.get('share'))
        u = d.get('unity')
        rec['unity'] = [str(x) for x in u][:8] if isinstance(u, list) else ([str(u)] if u else [])
        rec.update(state='ok', note='')
    except Exception as e:
        rec.update(state='offline' if 'offline' in str(e).lower() else 'error', note=str(e)[:200])
    with GL['lock']:
        GL['caps'][pc] = rec; GL['probing'].discard(pc)
        caps = json.loads(json.dumps(GL['caps']))
    try: os.makedirs(GLIA_DIR, exist_ok=True); save_json(GLIA_CAPS, caps)
    except Exception as e: GL['error'] = 'saving caps: %s' % str(e)[:120]
    return rec


def glia_tools(pc):
    """the tools a PC has: from its capability check, plus Blender when the Blender helper says it is ready"""
    pc = str(pc).upper()
    c = GL['caps'].get(pc) or {}
    have = set()
    if c.get('blender') or (BH['pcs'].get(pc) or {}).get('state') == 'ready': have.add('blender')
    if c.get('ffmpeg'): have.add('ffmpeg')
    if c.get('sevenzip'): have.add('7zip')
    if c.get('fbuild'): have.add('fbuild')
    if c.get('unity'): have.add('unity')
    return have


def _glia_mm(v):
    m = re.search(r'(\d+)\.(\d+)', str(v or ''))
    return '%s.%s' % m.groups() if m else ''


def glia_blenders(pc):
    """[(path, '5.2')] the Blenders this PC has: its capability check, the Blender helper's ready one, or the path's name"""
    pc = str(pc).upper()
    c = GL['caps'].get(pc) or {}
    out = [(str(b['path']), _glia_mm(b.get('ver')) or _glia_mm(b['path'])) for b in c.get('blenders') or [] if isinstance(b, dict) and b.get('path')]
    bh = BH['pcs'].get(pc) or {}
    if bh.get('state') == 'ready' and bh.get('blender') and all(p.lower() != str(bh['blender']).lower() for p, _ in out):
        out.append((str(bh['blender']), _glia_mm(bh.get('version')) or _glia_mm(bh['blender'])))
    if not out and c.get('blender'): out.append((str(c['blender']), _glia_mm(c['blender'])))
    return out


def glia_blender_vers(pc): return sorted({v for _, v in glia_blenders(pc) if v})


def glia_blender(pc, want=''):
    """the Blender to use on this PC (of version want = '5.2' when given): the Blender helper's ready one first"""
    bs = [b for b in glia_blenders(pc) if not want or b[1] == want]
    b = BH['pcs'].get(str(pc).upper()) or {}
    if b.get('state') == 'ready' and b.get('blender') and any(p.lower() == str(b['blender']).lower() for p, _ in bs): return b['blender']
    return bs[0][0] if bs else ''


def glia_pick_ver():
    """'auto' Blender version for a job: the major.minor most PCs have (a tie goes to the newer one)"""
    cnt = {}
    for nid, name in glia_names():
        for v in glia_blender_vers(name): cnt[v] = cnt.get(v, 0) + 1
    if not cnt: return ''
    return max(cnt, key=lambda v: (cnt[v], tuple(int(x) for x in v.split('.'))))


def glia_caps_due():
    """online PCs whose capability check is missing or a day old: checked one at a time in the background"""
    if GL['probing']: return
    for nid, name in glia_names():
        with NODE_LOCK: live = NODES.get(nid)
        if not node_online(live): continue
        c = GL['caps'].get(name) or {}
        age = time.time() - float(c.get('checked') or 0)
        if (c.get('state') != 'ok' and age > 600) or age > GLIA_CAPS_MAX_AGE:
            _bh_thread(glia_probe, name); return


# ---------------------------------------------------------------- submit
def glia_submit(req, by='page'):
    recs = glia_recipes()
    kind = str(req.get('kind') or '')
    rec = recs.get(kind)
    if not rec: raise RuntimeError('No recipe called %s (have: %s)' % (kind, ', '.join(sorted(recs)) or 'none'))
    raw = req.get('params') if isinstance(req.get('params'), dict) else {}
    params = {k: _glia_param(k, spec, raw.get(k)) for k, spec in rec['params'].items()}
    split = (rec.get('split') or {}).get('by') or 'none'
    items = []
    if split == 'items':
        its = req.get('items') or []
        if not isinstance(its, list) or not its or len(its) > 60: raise RuntimeError('Give 1 to 60 items (one part each).')
        for n, it in enumerate(its): items.append(_glia_item(rec, it if isinstance(it, dict) else {}, n + 1))
        names = [i[0].lower() for i in items]
        if len(set(names)) != len(names): raise RuntimeError('Two items have the same name (names become folders).')
    elif split == 'count':
        n = int(params.get((rec.get('split') or {}).get('param') or 'parts') or 1)
        items = [('part%02d' % (i + 1), [], []) for i in range(max(1, min(60, n)))]
    elif split == 'frames':
        sp = rec.get('split') or {}
        fs, fe, ch = (int(params.get(sp.get(k) or k) or 0) for k in ('start', 'end', 'chunk'))
        if fe < fs: raise RuntimeError('The last frame comes before the first one.')
        nfr = fe - fs + 1
        ch = max(1, ch, -(-nfr // GLIA_MAX_PARTS))                       # never more than 60 chunks: bigger chunks instead
        items = [('f%04d-%04d' % (a, min(fe, a + ch - 1)), [], [str(a), str(min(fe, a + ch - 1))]) for a in range(fs, fe + 1, ch)]
    else:
        items = [('part01', [], [])]
    files = {}
    for k, spec in rec['params'].items():
        if spec.get('type') == 'file' and params.get(k) and params[k] not in [str(a).lower() for a in spec.get('allow') or []]:
            files[k] = glia_file_rec(k, params[k], spec, (rec.get('inputs') or {}).get('max_mb', 400))
    ver = ''
    if 'blender' in rec['needs'] and 'version' in params:
        ver = glia_pick_ver() if str(params['version']).lower() == 'auto' else _glia_mm(params['version'])
    heat = 'gpu' if params.get('device') == 'gpu' else rec['heat']
    jn = rec.get('join') if isinstance(rec.get('join'), dict) else None
    if jn and (jn.get('runner') not in glia_runner_names() or (jn.get('param') and str(params.get(jn['param'], 'yes')) != 'yes')): jn = None
    t = time.time()
    jid = 'g%s-%s' % (time.strftime('%m%d-%H%M%S'), secrets.token_hex(2))
    title = re.sub(r'[\x00-\x1f]', '', str(req.get('title') or rec.get('title') or kind))[:80]
    try: tmo = max(2, min(24 * 60, int(rec.get('timeout_min') or 60)))
    except (TypeError, ValueError): tmo = 60
    job = {'id': jid, 'kind': kind, 'title': title, 'runner': rec['runner'], 'heat': heat, 'needs': rec['needs'],
           'timeout_min': tmo, 'params': params, 'by': str(by)[:20], 'created': t, 'at': time.strftime('%Y-%m-%d %H:%M'), 'out': '', 'cancelled': False,
           'split': split, 'files': files, 'blender_ver': ver, 'test_scene': params.get('scene') == 'test'}
    if split == 'frames': job['frames'] = [fs, fe]
    share_parts = any(f['mode'] == 'share' and f['use'] != 'join' for f in files.values())
    def blank(pid, i, name, ins, args, **kw):
        return dict({'id': pid, 'job': jid, 'idx': i, 'name': name, 'inputs': ins, 'args': args, 'state': 'queued',
                     'pc': '', 'nid': '', 'token': '', 'tries': [], 'pct': None, 'step': '', 'log': '', 'note': '',
                     'added': t, 'start': 0.0, 'end': 0.0, 'wh': 0.0, 'wh_before': 0.0, 'w': None, 'last_pt': 0.0}, **kw)
    with GL['lock']:
        GL['jobs'][jid] = job
        for i, (name, ins, args) in enumerate(items):
            pid = '%s-%02d' % (jid, i + 1)
            GL['parts'][pid] = blank(pid, i, name, ins, args, need_share=share_parts,
                                     **({'frames': [int(args[0]), int(args[1])]} if split == 'frames' else {}))
        if jn:
            i = len(items); pid = '%s-%02d' % (jid, i + 1)
            try: jt = max(2, min(24 * 60, int(jn.get('timeout_min') or tmo)))
            except (TypeError, ValueError): jt = tmo
            GL['parts'][pid] = blank(pid, i, re.sub(r'[^A-Za-z0-9_-]', '_', str(jn.get('name') or 'join'))[:30], [], [], state='waiting', role='join',
                                     runner=jn['runner'], needs=[x for x in jn.get('needs') or [] if x in GLIA_TOOLS],
                                     heat=jn.get('heat') if jn.get('heat') in GLIA_HEATS else 'cpu', timeout_min=jt,
                                     note='waits until every chunk is done')
        glia_dirty()
    glia_save(True)
    n = len(items) + (1 if jn else 0)
    plog('Glia: job %s (%s, %d parts%s) queued by %s' % (jid, kind, n, ', Blender %s' % ver if ver else '', by))
    out = {'job': jid, 'parts': n, 'kind': kind}
    if ver: out['blender'] = ver
    return out


def glia_part_job(p):
    """the job as this part sees it: a join part brings its own runner / needs / heat / timeout"""
    job = GL['jobs'].get(p.get('job')) or {}
    out = dict(job, need_share=bool(p.get('need_share')))
    if p.get('role') == 'join':
        out.update(runner=p.get('runner') or job.get('runner'), needs=list(p.get('needs') or []), heat=p.get('heat') or 'cpu',
                   timeout_min=p.get('timeout_min') or job.get('timeout_min', 60), blender_ver='')
    return out


def _glia_heat(p): return glia_part_job(p).get('heat')


def glia_join_check(jid):
    """every chunk done -> the waiting join part (stitch) is queued; it needs the share when the frames are on it"""
    with GL['lock']:
        ps = [p for p in GL['parts'].values() if p['job'] == jid]
        joins = [p for p in ps if p.get('role') == 'join' and p['state'] == 'waiting']
        if not joins or not all(p['state'] == 'done' for p in ps if p.get('role') != 'join'): return 0
        job = GL['jobs'].get(jid) or {}
        share = str(job.get('out') or '').startswith('\\\\') or any(f.get('mode') == 'share' and f.get('use') == 'join' for f in (job.get('files') or {}).values())
        for p in joins: p.update(state='queued', note='every chunk is in: next a PC with %s' % ', '.join(p.get('needs') or ['its tools']), added=time.time(), need_share=share)
        glia_dirty()
    plog('Glia: %s - every chunk done, join queued' % jid)
    return len(joins)


# ---------------------------------------------------------------- who may take a part
GLIA_OWN_PAUSE_S = 400     # the Neuron's engine cool-down after blender.exe closes (resume_after_min, 5 min) + a margin


def glia_paused(beat, pc=''):
    """a Neuron that stopped taking work (a pause_when program such as Unity / Steam / Blender is running): its roles say 'paused'.
    Nov 27 (live test): not the engine's cool-down after that program closed: nothing is running then, and a Glia Blender chunk
    itself starts that cool-down, so the PC sat out the next part (the stitch) for 5 min. The Neuron (2.12) sends no role note in
    its heartbeat, so the cool-down can't be told from the note: a PC that finished a Glia Blender part in the last
    GLIA_OWN_PAUSE_S counts as not paused (Glia only sends a part to a PC that was not paused). A note, when a Neuron sends one,
    still decides: "Starts again ..." = cool-down, anything else (e.g. "Stopped to free the GPU: Unity.exe ...") = paused."""
    hit = [r or {} for r in (beat.get('roles') or []) if (r or {}).get('state') == 'paused'
           and not str((r or {}).get('note') or '').startswith('Starts again')]
    if not hit: return False
    if pc and all(not r.get('note') for r in hit) and time.time() - GL['bl_end'].get(pc, 0) < GLIA_OWN_PAUSE_S: return False
    return True


def glia_running_on(pc, heat=None):
    with GL['lock']:
        return [p for p in GL['parts'].values() if p['state'] in ('sending', 'running') and p['pc'] == pc
                and (heat is None or _glia_heat(p) == heat)]


def glia_heavy_pcs():
    with GL['lock']:
        return {p['pc'] for p in GL['parts'].values() if p['state'] in ('sending', 'running') and _glia_heat(p) in ('cpu', 'gpu')}


def glia_board_holder(pc, needs=(), heat=None, hw=None):
    try:
        short = cb_pc(pc)
        gpu = ['%s:gpu' % short] if heat == 'gpu' else []          # Dec 3: the cards themselves are checked one by one (glia_cards_free)
        for res in ['%s:glia' % short, '%s:cpu' % short] + (['%s:blender' % short] if 'blender' in needs else []) + gpu:
            e = cb_chat_holder(res)
            if e: return '%s holds %s on the board' % (e['chat'], res)
    except NameError: pass
    return ''


def glia_pc_why(nid, name, job=None):
    """'' = this PC may take a part (of this job) now, else the reason in plain words"""
    with NODE_LOCK:
        live = NODES.get(nid)
        if not node_online(live): return 'offline'
        b = live.get('beat') or {}
    hw = b.get('hw') or {}
    if glia_paused(b, name): return 'paused (a program it pauses for is running)'
    if hw.get('on_battery'): return 'on battery'
    if not glia_in_hours(name): return 'outside its hours (%s)' % glia_hours(name)
    if not bh_heat_ok(name, hw): return 'cooling down / resting after a job'
    mine = glia_running_on(name)
    if len(mine) >= glia_max_jobs(name): return 'at its Glia limit (%d)' % glia_max_jobs(name)
    held = glia_board_holder(name, (job or {}).get('needs') or (), (job or {}).get('heat'), hw)
    if held: return held
    if (GL['caps'].get(name) or {}).get('state') != 'ok': return 'capability check not done yet'
    if job is None: return ''
    miss = [t for t in job.get('needs') or [] if t not in glia_tools(name)]
    if miss: return 'has no %s' % ', '.join(miss)
    if job.get('need_share') and not (GL['caps'].get(name) or {}).get('share'): return 'cannot reach the cluster share'
    want = job.get('blender_ver') if 'blender' in (job.get('needs') or []) else ''
    if want and want not in glia_blender_vers(name): return 'has Blender %s, job needs %s' % ('/'.join(glia_blender_vers(name)) or '?', want)
    heat = job.get('heat') or 'cpu'
    if heat == 'gpu' and not glia_card_res(name, hw): return 'no card Glia may use for GPU parts'
    try: cpu = float(hw.get('cpu') or 0)
    except (TypeError, ValueError): cpu = 0.0
    try: ram_free = float(hw.get('ram_total') or 0) - float(hw.get('ram_used') or 0)
    except (TypeError, ValueError): ram_free = 0.0
    gpu_job = pc_busy(nid)
    if heat == 'gpu':                                 # Dec 3 (part holds): only when no allowed card is free, not when any card works
        _w, free_cards, why = glia_cards_free(nid, name, hw)
        if not free_cards: return why or 'its GPU is busy'
    if heat in ('cpu', 'gpu') and (name in _bh_busy_pcs_before_glia() or glia_running_on(name, 'cpu')): return 'already has a heavy CPU job'
    if not mine:                                      # its load is not ours: someone / something else is using it
        if gpu_job and (cpu > 40 or ram_free < 6): return 'busy with a GPU job and not enough room'
        if cpu > (60 if heat == 'light' else BH_CPU_BUSY): return 'CPU busy (%d %%)' % cpu
    return ''


# ---------------------------------------------------------------- the pack, start and cancel scripts
def glia_pack(part, job, token, pc=''):
    """job = glia_part_job(part). Small: big input files come through /neuron/g/glfile or from the share (job.json 'files')"""
    os.makedirs(GLIA_PACKS, exist_ok=True)
    path = J(GLIA_PACKS, token + '.zip')
    runner = job['runner']
    jj = {'job': job['id'], 'name': part['name'], 'runner': runner, 'params': job['params'], 'args': part['args'], 'title': job.get('title') or ''}
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.write(J(TOOLS, 'Glia-Worker.ps1'), 'tools/Glia-Worker.ps1')
        if runner == 'blender-script':
            for f in sorted(glob.glob(J(TOOLS, 'h3d_*.py'))): z.write(f, 'tools/' + os.path.basename(f))
        if runner == 'blender-render':
            for f in ('glia_render_setup.py', 'glia_test_scene.py'): z.write(J(TOOLS, f), 'tools/' + f)
            jj.update(frames=part.get('frames'), test_scene=bool(job.get('test_scene')), blender_ver=job.get('blender_ver') or '',
                      gpus=(part.get('card_words') or glia_gpu_cards(pc)) if job.get('heat') == 'gpu' else [])
        if runner == 'ffmpeg-stitch':
            fdir = J(glia_job_dir(job), 'frames')
            jj.update(frames=job.get('frames'), frames_dir=fdir if fdir.startswith('\\\\') else '')
            if not jj['frames_dir']:                                      # the share was down: the frames travel in the pack
                for f in sorted(glob.glob(J(fdir, 'frame_*.png'))): z.write(f, 'in/frames/' + os.path.basename(f), zipfile.ZIP_STORED)
        if runner not in GLIA_RUNNERS:                                    # a plugin runner: its files ride along
            for f in sorted(glob.glob(J(GLIA_PLUGIN_DIR, runner + '.*'))):
                if os.path.isfile(f): z.write(f, 'tools/runners/' + os.path.basename(f))
        use = 'join' if part.get('role') == 'join' else 'parts'
        jj['files'] = [dict({k: f[k] for k in ('key', 'name', 'mode', 'size', 'cache')}, **({'src': f['path']} if f['mode'] == 'share' else {}))
                       for f in (job.get('files') or {}).values() if f.get('use', 'parts') == use]
        for f in part['inputs']: z.write(f, 'in/' + os.path.basename(f))
        hook = GLIA_PACK_HOOKS.get(runner)                               # after 'files': a hook may read or add to them
        if hook: hook(part, job, jj, z, pc)
        z.writestr('job.json', json.dumps(jj))
    return path


def glia_start_ps(base, token, hub, blender='', threads=0, ffmpeg=''):
    url = 'http://%s:%d' % (hub, PORT + 1)
    return r'''
$ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue'
$work = Join-Path '__BASE__' 'work\gl-__TOKEN__'
if (Test-Path $work) { Remove-Item $work -Recurse -Force }
New-Item -ItemType Directory -Force -Path $work | Out-Null
$zip = Join-Path $work 'pack.zip'
Invoke-WebRequest -Uri '__URL__/neuron/g/glpack?t=__TOKEN__' -OutFile $zip -UseBasicParsing -TimeoutSec 300
Expand-Archive -Path $zip -DestinationPath $work -Force; Remove-Item $zip -Force
$w = Join-Path $work 'tools\Glia-Worker.ps1'
$a = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + $w + '" -Work "' + $work + '" -Up "__URL__/neuron/g/glres?t=__TOKEN__" -Prog "__URL__/neuron/g/glprog?t=__TOKEN__" -Token "__TOKEN__" -Blender "__BLENDER__" -Threads __THREADS__ -Ffmpeg "__FFMPEG__"'
$p = Start-Process powershell.exe -ArgumentList $a -WindowStyle Hidden -PassThru
"started: worker pid $($p.Id)"
'''.replace('__BASE__', _ps_q(base)).replace('__TOKEN__', token).replace('__URL__', url).replace('__BLENDER__', _ps_q(blender)).replace('__THREADS__', str(int(threads or 0))).replace('__FFMPEG__', _ps_q(ffmpeg))


def glia_cancel_ps(base, token):
    return r'''
$w = Join-Path '__BASE__' 'work\gl-__TOKEN__'; $f = Join-Path $w 'worker.pid'
if (Test-Path $f) { $id = [int](Get-Content $f -TotalCount 1); & taskkill.exe /T /F /PID $id 2>&1 | Out-Null; Start-Sleep 2; Remove-Item $w -Recurse -Force -ErrorAction SilentlyContinue; "stopped worker $id" } else { 'no worker running' }
'''.replace('__BASE__', _ps_q(base)).replace('__TOKEN__', token)


# ---------------------------------------------------------------- hand out, finish
def glia_claim(pid, nid, name):
    token = secrets.token_hex(12)
    with GL['lock']: gpu = _glia_heat(GL['parts'][pid]) == 'gpu'
    words, cards, _why = glia_cards_free(nid, name) if gpu else ([], [], '')      # Dec 3: the part takes the cards that are free now
    with GL['lock']:
        p = GL['parts'][pid]
        p.update(state='sending', pc=name, nid=nid, token=token, start=time.time(), end=0.0, pct=None, step='sending the pack', log='', note='',
                 wh=0.0, w=None, last_pt=time.time(), cards=cards, card_words=words if cards else [])
        GL['tokens'][token] = pid
        glia_dirty()
    return token


def glia_handout(pid, token):
    with GL['lock']:
        p = GL['parts'].get(pid); job = GL['jobs'].get((p or {}).get('job'))
        if not p or not job or p.get('token') != token: return
        name, nid = p['pc'], p['nid']
    try:
        caps = GL['caps'].get(name) or {}
        if not caps.get('base'): raise RuntimeError('no Glia folder known for %s (capability check)' % name)
        pj = glia_part_job(p)
        pack = glia_pack(p, pj, token, name)
        with GL['lock']: p['pack'] = pack
        plug = pj['runner'] not in GLIA_RUNNERS                          # Dec 8: plugin runners get the tools their recipe needs
        blender = glia_blender(name, pj.get('blender_ver') or '') if pj['runner'] in ('blender-script', 'blender-render') or (plug and 'blender' in (pj.get('needs') or [])) else ''
        ffmpeg = (caps.get('ffmpeg') or '') if pj['runner'] == 'ffmpeg-stitch' or (plug and 'ffmpeg' in (pj.get('needs') or [])) else ''
        r = node_run(name, glia_start_ps(caps['base'], token, _bh_my_ip(NODES[nid]['ip']), blender, bh_limits(name)['threads'], ffmpeg), 300, 330)
        if not r.get('ok'): raise RuntimeError((r.get('out') or r.get('note') or r.get('error') or 'no answer')[-300:])
        with GL['lock']:
            if p.get('token') == token and p['state'] == 'sending': p.update(state='running', step='started'); glia_dirty()
        plog('Glia: %s is running %s / %s' % (name, job['id'], p['name']))
    except Exception as e:
        glia_finish(pid, token, False, 'could not start on %s: %s' % (name, e))


def _glia_rm(path):
    try:
        if path and os.path.isfile(path): os.remove(path)
    except OSError: pass


def glia_finish(pid, token, ok, note):
    """a part ended (result in, failed, timed out): retry once on another PC, or mark it done / failed; log energy and cost"""
    with GL['lock']:
        p = GL['parts'].get(pid)
        if not p or not token or p.get('token') != token: return
        GL['tokens'].pop(token, None)
        job = GL['jobs'].get(p['job']) or {}
        pc = p['pc']; secs = time.time() - (p.get('start') or time.time())
        p['tries'] = (p.get('tries') or []) + [pc]
        _glia_rm(p.pop('pack', ''))
        BH['last_end'][pc] = time.time()                 # rest_s after a Glia part too (shared with the Blender builds)
        if 'blender' in (glia_part_job(p).get('needs') or []): GL['bl_end'][pc] = time.time()      # its cool-down is ours (glia_paused)
        wh = round(p.get('wh') or 0.0, 2); usd = round(wh / 1000.0 * glia_kwh(), 4)
        retry = not ok and not job.get('cancelled') and len(p['tries']) < 2
        rec = {'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'job': p['job'], 'part': p['name'], 'kind': job.get('kind'), 'pc': pc, 'ok': bool(ok),
               'secs': round(secs), 'wh': wh, 'usd': usd, 'note': str(note)[:300], 'retry': retry}
        total_wh = round((p.get('wh_before') or 0) + wh, 2)
        if retry:
            p.update(state='queued', pc='', nid='', token='', note='failed on %s (%s) - trying another PC' % (pc, str(note)[:160]), step='', pct=None,
                     wh_before=total_wh, wh=0.0, w=None)
        else:
            p.update(state='done' if ok else 'failed', end=time.time(), note=str(note)[:300], pct=100 if ok else p.get('pct'), w=None, token='',
                     secs=round(secs), wh=total_wh, wh_before=0.0, usd=round(total_wh / 1000.0 * glia_kwh(), 4))
        glia_dirty()
    glia_usage_add(rec)
    plog('Glia: %s / %s %s on %s in %d s%s' % (rec['job'], rec['part'], 'done' if ok else 'FAILED', pc, secs, '' if ok else ': ' + str(note)[:200]))
    if ok: glia_join_check(rec['job'])


def glia_usage_add(rec):
    try:
        os.makedirs(os.path.dirname(GLIA_LOG), exist_ok=True)
        with open(GLIA_LOG, 'a', encoding='utf-8') as f: f.write(json.dumps(rec) + '\n')
    except OSError: pass
    try:
        with LOCK:
            t = load_json(TOKLOG_FILE, {})
            d = t.setdefault('glia', {}).setdefault(rec['at'][:10], {'parts': 0, 'ok': 0, 'failed': 0, 'secs': 0, 'wh': 0.0, 'usd': 0.0})
            d['parts'] += 1; d['ok' if rec['ok'] else 'failed'] += 1
            d['secs'] += int(rec['secs']); d['wh'] = round(d['wh'] + rec['wh'], 2); d['usd'] = round(d['usd'] + rec['usd'], 4)
            for old in sorted(t['glia'])[:-400]: del t['glia'][old]
            save_json(TOKLOG_FILE, t)
    except Exception as e: GL['error'] = 'usage log: %s' % str(e)[:120]


def glia_out_root():
    """the cluster share (N:\\Glia) when it answers, else C:\\LocalAI\\Glia\\out"""
    want = glia_out_cfg()
    try:
        parent = os.path.dirname(want.rstrip('\\/')) or want
        if os.path.isdir(parent):
            os.makedirs(want, exist_ok=True); return want
    except OSError: pass
    d = J(GLIA_DIR, 'out'); os.makedirs(d, exist_ok=True); return d


def glia_job_dir(job):
    if job.get('out') and os.path.isdir(os.path.dirname(job['out'])): return job['out']
    d = J(glia_out_root(), '%s-%s' % (job['id'], job['kind']))
    with GL['lock']: job['out'] = d; glia_dirty()
    return d


# ---------------------------------------------------------------- the loop
def glia_watch():
    nowt = time.time()
    with GL['lock']: run = [(pid, dict(p)) for pid, p in GL['parts'].items() if p['state'] in ('sending', 'running')]
    for pid, p in run:
        job = glia_part_job(p)
        with NODE_LOCK: live = NODES.get(p['nid'])
        gone = not node_online(live) and nowt - (live or {}).get('t', 0) > 600
        late = nowt - (p.get('start') or nowt) > job.get('timeout_min', 60) * 60
        stuck = p['state'] == 'sending' and nowt - (p.get('start') or nowt) > 420
        if gone or late or stuck:
            glia_finish(pid, p['token'], False, '%s went offline' % p['pc'] if gone else 'no answer from the start script' if stuck
                        else 'no result after %d min' % job.get('timeout_min', 60))


def glia_power_tick():
    """adds each running part's share of its PC's draw since the last tick"""
    nowt = time.time()
    with GL['lock']: run = [p for p in GL['parts'].values() if p['state'] == 'running']
    per_pc = {}
    for p in run: per_pc.setdefault(p['pc'], []).append(p)
    for pc, ps in per_pc.items():
        with NODE_LOCK: live = NODES.get(ps[0]['nid']) or {}
        w = glia_pc_watts(pc, (live.get('beat') or {}).get('hw') or {})
        with GL['lock']:
            for p in ps:
                dt = max(0.0, min(600.0, nowt - (p.get('last_pt') or nowt)))      # a stalled panel books at most 10 min
                p['wh'] = round((p.get('wh') or 0.0) + w / len(ps) * dt / 3600.0, 3); p['w'] = w; p['last_pt'] = nowt


def glia_dispatch():
    """hands queued parts to free PCs: least Glia work first, then most threads; a part goes back to a PC it failed on only when
    there is no other PC"""
    with GL['lock']:
        queued = sorted([p for p in GL['parts'].values() if p['state'] == 'queued' and not (GL['jobs'].get(p['job']) or {}).get('cancelled')],
                        key=lambda p: (GL['jobs'].get(p['job'], {}).get('created', 0), p['idx']))
    if not queued: return 0
    names = glia_names()
    several = len(names) > 1
    thr = lambda n: -int((GL['caps'].get(n[1]) or {}).get('threads') or 0)
    given = 0
    for nid, name in sorted(names, key=lambda n: (len(glia_running_on(n[1])), thr(n))):
        while queued:
            pick = None
            for p in queued:
                if several and name in (p.get('tries') or []): continue
                if glia_pc_why(nid, name, glia_part_job(p)): continue
                pick = p; break
            if not pick: break
            queued.remove(pick)
            token = glia_claim(pick['id'], nid, name)
            _bh_thread(glia_handout, pick['id'], token); given += 1
    return given


def glia_tick():
    if not CFG.get('nodes_on') or not CFG.get('glia_on', True): return
    glia_watch()
    glia_power_tick()
    glia_caps_due()
    glia_dispatch()
    glia_trim()
    glia_save()


def glia_trim():
    """keeps the last GLIA_KEEP_DONE finished jobs"""
    fin = sorted([j for j in list(GL['jobs'].values()) if glia_job_status(j['id'])[0] in ('done', 'failed', 'partial', 'cancelled')], key=lambda j: j['created'])
    if len(fin) <= GLIA_KEEP_DONE: return
    with GL['lock']:
        for j in fin[:-GLIA_KEEP_DONE]:
            GL['jobs'].pop(j['id'], None)
            for pid in [k for k, p in GL['parts'].items() if p['job'] == j['id']]: GL['parts'].pop(pid, None)
        glia_dirty()


def glia_loop():
    time.sleep(40)
    while True:
        try: glia_tick()
        except Exception as e: GL['error'] = str(e)[:200]; plog('Glia: %s' % e)
        time.sleep(10)


ext_background(glia_loop)


def _glia_busy():
    with GL['lock']: r = sum(1 for p in GL['parts'].values() if p['state'] in ('sending', 'running'))
    return ['Glia jobs (%d parts running on other PCs)' % r] if r else []


ext_busy_check(_glia_busy)


# ---------------------------------------------------------------- actions: cancel, retry, clear, settings
def glia_cancel(job_id=None, part_id=None):
    kill = []
    with GL['lock']:
        if part_id: ps = [GL['parts'][part_id]] if part_id in GL['parts'] else []
        else: ps = [p for p in GL['parts'].values() if p['job'] == job_id]
        if job_id in GL['jobs'] and not part_id: GL['jobs'][job_id]['cancelled'] = True
        n = 0
        for p in ps:
            if p['state'] in ('queued', 'waiting'): p.update(state='cancelled', note='cancelled', end=time.time()); n += 1
            elif p['state'] in ('sending', 'running'):
                kill.append((p['pc'], (GL['caps'].get(p['pc']) or {}).get('base'), p['token']))
                GL['tokens'].pop(p['token'], None); _glia_rm(p.pop('pack', ''))
                p.update(state='cancelled', note='cancelled while running on %s' % p['pc'], end=time.time(), token='', w=None); n += 1
                BH['last_end'][p['pc']] = time.time()
                if 'blender' in (glia_part_job(p).get('needs') or []): GL['bl_end'][p['pc']] = time.time()
        glia_dirty()
    for pc, base, token in kill:
        if base: _bh_thread(lambda pc=pc, base=base, token=token: node_run(pc, glia_cancel_ps(base, token), 60, 80))
    glia_save(True)
    return {'cancelled': n, 'stopped_on_pcs': len(kill)}


def glia_retry(job_id=None, part_id=None):
    n = 0
    with GL['lock']:
        if part_id in GL['parts']: job_id = GL['parts'][part_id]['job']
        if job_id in GL['jobs']: GL['jobs'][job_id]['cancelled'] = False
        for p in GL['parts'].values():
            if (part_id and p['id'] == part_id) or (not part_id and p['job'] == job_id):
                if p['state'] in ('failed', 'cancelled'):
                    join = p.get('role') == 'join'
                    p.update(state='waiting' if join else 'queued', pc='', nid='', token='', tries=[], note='waits until every chunk is done' if join else 'queued again',
                             pct=None, step='', end=0.0, wh=0.0, wh_before=0.0); n += 1
        glia_dirty()
    if job_id: glia_join_check(job_id)
    glia_save(True)
    return {'queued_again': n}


def glia_clear():
    """removes finished jobs from the list (their output folders stay)"""
    fin = [jid for jid in list(GL['jobs']) if glia_job_status(jid)[0] in ('done', 'failed', 'partial', 'cancelled')]
    with GL['lock']:
        for jid in fin:
            GL['jobs'].pop(jid, None)
            for pid in [k for k, p in GL['parts'].items() if p['job'] == jid]: GL['parts'].pop(pid, None)
        glia_dirty()
    glia_save(True)
    return {'cleared': len(fin)}


def glia_settings(b):
    pc = str(b.get('pc') or '').upper()[:40]
    if not pc: raise RuntimeError('which PC?')
    if 'max_jobs' in b:
        lim = dict(CFG.get('glia_limits') or {}); lim[pc] = {'max_jobs': max(1, min(8, int(b.get('max_jobs') or 1)))}; CFG['glia_limits'] = lim
    if 'hours' in b:
        h = str(b.get('hours') or '').strip()
        if h and not re.match(r'^\d{1,2}-\d{1,2}$', h): raise RuntimeError('hours look like 22-07, or empty for any time')
        hrs = dict(CFG.get('glia_hours') or {}); hrs[pc] = h; CFG['glia_hours'] = hrs
    if 'gpus' in b:
        g = str(b.get('gpus') or '').strip()
        if not re.match(r'^[A-Za-z0-9 ,]{0,60}$', g): raise RuntimeError('GPU cards: words like 5060, 3060 (empty = no GPU parts)')
        gg = dict(CFG.get('glia_gpu') or {}); gg[pc] = g; CFG['glia_gpu'] = gg
    if 'idle_w' in b or 'cpu_w' in b:
        idle, cpu = glia_watts_of(pc)
        w = dict(CFG.get('glia_watts') or {})
        w[pc] = [max(0.0, min(2000.0, float(b.get('idle_w', idle)))), max(0.0, min(2000.0, float(b.get('cpu_w', cpu))))]; CFG['glia_watts'] = w
    save_json(CFG_FILE, CFG)
    return {'saved': pc}


# ---------------------------------------------------------------- state for the page / runner / phone / MCP
def glia_job_status(jid):
    with GL['lock']: ps = [p for p in GL['parts'].values() if p['job'] == jid]
    c = {}
    for p in ps: c[p['state']] = c.get(p['state'], 0) + 1
    n = len(ps)
    if c.get('running') or c.get('sending'): s = 'running'
    elif c.get('queued'): s = 'queued'
    elif c.get('waiting') and not (c.get('failed') or c.get('cancelled')): s = 'queued'
    elif n and c.get('done') == n: s = 'done'
    elif n and c.get('cancelled') == n: s = 'cancelled'
    elif c.get('done'): s = 'partial'
    elif c.get('failed'): s = 'failed'
    else: s = 'cancelled' if n else 'empty'
    return s, c


def glia_sens(nid, points=40):
    """CPU %, the busiest card's use % and the cards' watts for the last points samples (89i_sensors)"""
    try:
        with SENS_LOCK: h = list(SENS.get(nid) or [])[-points:]
    except NameError: return {}
    return {'cpu': [s.get('cpu') for s in h], 'gpu': [max([g[1] or 0 for g in s.get('g') or []] or [None]) for s in h],
            'gw': [round(sum((g[2] or 0) for g in s.get('g') or []), 1) for s in h]}


def glia_state(short=False):
    recs = glia_recipes()
    with GL['lock']:
        jobs = [dict(j) for j in sorted(GL['jobs'].values(), key=lambda j: -j['created'])]
        parts = [dict(p) for p in GL['parts'].values()]
    by_job = {}
    for p in parts: by_job.setdefault(p['job'], []).append(p)
    out_jobs = []
    for j in jobs:
        ps = sorted(by_job.get(j['id'], []), key=lambda p: p['idx'])
        st, cnt = glia_job_status(j['id'])
        whs = lambda p: (p.get('wh') or 0) + (p.get('wh_before') or 0)
        wh = round(sum(whs(p) for p in ps), 2)
        pct = [p.get('pct') if p['state'] in ('running', 'sending') else 100 if p['state'] == 'done' else 0 for p in ps]
        pct = [x for x in pct if x is not None]
        jj = {'id': j['id'], 'kind': j['kind'], 'title': j['title'], 'status': st, 'counts': cnt, 'at': j['at'], 'created': j['created'], 'by': j['by'],
              'out': j.get('out') or '', 'heat': j.get('heat'), 'wh': wh, 'usd': round(wh / 1000.0 * glia_kwh(), 4),
              'pct': round(sum(pct) / len(ps)) if ps and pct else None, 'n': len(ps), 'frames': j.get('frames'), 'blender': j.get('blender_ver') or ''}
        if not short or st in ('running', 'queued'):
            jj['parts'] = [{'id': p['id'], 'name': p['name'], 'state': p['state'], 'pc': p['pc'], 'pct': p.get('pct'), 'step': p.get('step'), 'role': p.get('role') or '',
                            'note': p.get('note'), 'mins': round(((p.get('end') or time.time()) - p['start']) / 60, 1) if p.get('start') else None,
                            'w': p.get('w'), 'a': glia_amps(p.get('w')), 'wh': round(whs(p), 2), 'tries': p.get('tries'),
                            'log': '' if short else p.get('log') or ''} for p in ps]
        out_jobs.append(jj)
    pcs = []
    for nid, name in glia_names():
        with NODE_LOCK: live = NODES.get(nid) or {}
        b = live.get('beat') or {}; hw = b.get('hw') or {}
        online = node_online(live)
        c = GL['caps'].get(name) or {}
        w, w_src = glia_pc_power(name, hw) if online else (None, '')
        mine = glia_running_on(name)
        row = {'name': name, 'online': online, 'why': glia_pc_why(nid, name) if online else 'offline', 'cpu': hw.get('cpu'), 'temp': hw.get('cpu_temp'),
               'gpus': [{'name': g.get('name'), 'util': g.get('util'), 'watts': g.get('watts')} for g in hw.get('gpus') or []],
               'w': w, 'a': glia_amps(w), 'w_src': w_src, 'ac': hw.get('ac'), 'running': [p['id'] for p in mine], 'max_jobs': glia_max_jobs(name), 'hours': glia_hours(name),
               'watts': list(glia_watts_of(name)), 'tools': sorted(glia_tools(name)), 'threads': c.get('threads') or hw.get('threads'),
               'cores': c.get('cores'), 'ram_gb': c.get('ram_gb'), 'caps_state': c.get('state') or 'not checked', 'caps_at': c.get('at') or '',
               'caps_note': c.get('note') or '', 'unity': c.get('unity') or [], 'probing': name in GL['probing'], 'ff_state': (GL.get('ff_state') or {}).get(name, ''),
               'blender_vers': glia_blender_vers(name), 'share': bool(c.get('share')), 'gpus_allowed': ', '.join(glia_gpu_cards(name))}
        if not short: row['hist'] = glia_sens(nid)
        pcs.append(row)
    tday = (load_json(TOKLOG_FILE, {}).get('glia') or {}).get(time.strftime('%Y-%m-%d')) or {}
    return {'on': bool(CFG.get('glia_on', True)), 'nodes_on': bool(CFG.get('nodes_on')), 'kwh': glia_kwh(), 'out_root': glia_out_cfg(),
            'recipes': [{k: r.get(k) for k in ('kind', 'title', 'about', 'params', 'needs', 'heat', 'split', 'note', 'inputs')} for r in recs.values()],
            'jobs': out_jobs, 'pcs': pcs, 'today': tday, 'usage': glia_usage_totals(), 'error': ' / '.join(x for x in (GL['error'], GL.get('recipe_error')) if x), 'at': now()}


# ---------------------------------------------------------------- Install ffmpeg on a PC (Nov 27, the owner: "get ffmpeg on the other systems that can
# handle it; every PC working, not waiting"). The Dell keeps BtbN's builds, checked against BtbN's published SHA-256, in
# D:\LocalAI-Tools\ffmpeg (glia_ffmpeg_dir): ffmpeg-master-latest-win64-gpl.zip and -winarm64-gpl.zip + checksums.sha256.
# "Install ffmpeg" sends a signed command: the PC picks its own build (x64 / ARM64), downloads it from the node door
# (/neuron/g/glff, the right PC + a one-time token), checks the SHA-256 again, unpacks it to <Glia folder>\tools\ffmpeg
# (where the capability check looks) and the hub checks that PC's tools again. Nothing from the internet on the PCs.
GLIA_FF_ARCH = {'win64': 'ffmpeg-master-latest-win64-gpl.zip', 'winarm64': 'ffmpeg-master-latest-winarm64-gpl.zip'}
GL.setdefault('ff', {})                                   # token -> {'pc', 'nid', 't'};  GL['ff_state'][pc] = note
GL.setdefault('ff_state', {})


def glia_ffmpeg_dir(): return str(CFG.get('glia_ffmpeg_dir') or r'D:\LocalAI-Tools\ffmpeg')


def glia_ffmpeg_builds():
    """{arch: {'path', 'sha256', 'size'}} for the builds the Dell has whose checksum line is in checksums.sha256"""
    d = glia_ffmpeg_dir(); sums = {}
    try:
        with open(J(d, 'checksums.sha256'), encoding='utf-8', errors='replace') as f:
            for ln in f:
                p = ln.split()
                if len(p) == 2 and re.fullmatch(r'[0-9a-f]{64}', p[0]): sums[p[1].lstrip('*')] = p[0]
    except OSError: return {}
    out = {}
    for arch, fn in GLIA_FF_ARCH.items():
        path = J(d, fn)
        if os.path.isfile(path) and fn in sums: out[arch] = {'path': path, 'sha256': sums[fn], 'size': os.path.getsize(path)}
    return out


GLIA_FF_PS = r"""
$ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue'
$base = '__BASE__'
$arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
$tag = if ($arch -eq 'ARM64') { 'winarm64' } else { 'win64' }
$want = if ($tag -eq 'winarm64') { '__SUM_ARM__' } else { '__SUM_X64__' }
if (-not $want) { throw "the Dell has no checked ffmpeg build for $tag" }
$tools = Join-Path $base 'tools'; New-Item -ItemType Directory -Force -Path $tools | Out-Null
$zip = Join-Path $tools ('ffmpeg-' + $tag + '.zip')
Invoke-WebRequest -Uri ('__URL__/neuron/g/glff?t=__TOKEN__&arch=' + $tag) -OutFile $zip -UseBasicParsing -TimeoutSec 1200
$h = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
if ($h -ne $want) { Remove-Item $zip -Force; throw "checksum does not match ($h) - nothing installed" }
$tmp = Join-Path $tools 'ffmpeg-unpack'; if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
Expand-Archive -Path $zip -DestinationPath $tmp -Force
$inner = Get-ChildItem $tmp -Directory | Select-Object -First 1
$dest = Join-Path $tools 'ffmpeg'; if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
Move-Item $inner.FullName $dest
Remove-Item $tmp -Recurse -Force; Remove-Item $zip -Force
"OK $tag " + (& (Join-Path $dest 'bin\ffmpeg.exe') -version | Select-Object -First 1)
"""


def glia_ffmpeg_install(pc):
    """installs ffmpeg on one PC from the Dell's checked copy (runs in a thread; the page shows GL['ff_state'][pc])"""
    pc = str(pc or '').upper()
    nid = next((n for n, name in glia_names() if name == pc), None)
    if not nid: raise RuntimeError('%s is not an accepted Neuron' % pc)
    base = (GL['caps'].get(pc) or {}).get('base')
    if not base: raise RuntimeError('no Glia folder known for %s yet: press "Check PCs\' tools" first' % pc)
    b = glia_ffmpeg_builds()
    if not b: raise RuntimeError('the Dell has no checked ffmpeg build in %s' % glia_ffmpeg_dir())
    if GL['ff_state'].get(pc, '').startswith('installing'): return {'note': 'already installing on %s' % pc}
    token = secrets.token_hex(12)
    with GL['lock']: GL['ff'][token] = {'pc': pc, 'nid': nid, 't': time.time()}
    GL['ff_state'][pc] = 'installing (since %s)' % now()
    def go():
        try:
            ps = GLIA_FF_PS.replace('__BASE__', _ps_q(base)).replace('__TOKEN__', token).replace('__URL__', 'http://%s:%d' % (_bh_my_ip(NODES[nid]['ip']), PORT + 1))
            ps = ps.replace('__SUM_ARM__', (b.get('winarm64') or {}).get('sha256', '')).replace('__SUM_X64__', (b.get('win64') or {}).get('sha256', ''))
            r = node_run(pc, ps, 1500, 1560)
            out = (r.get('out') or r.get('note') or r.get('error') or '').strip()
            GL['ff_state'][pc] = ('installed %s: ' % now() + out.splitlines()[-1][:120]) if r.get('ok') and 'OK ' in out else 'failed %s: %s' % (now(), out[-200:])
            plog('Glia: ffmpeg on %s - %s' % (pc, GL['ff_state'][pc]))
        except Exception as e:
            GL['ff_state'][pc] = 'failed %s: %s' % (now(), str(e)[:200])
        finally:
            with GL['lock']: GL['ff'].pop(token, None)
            glia_probe(pc)                                   # the tools line on the page picks it up
    _bh_thread(go)
    return {'note': 'installing ffmpeg on %s (a few minutes)' % pc}


def _r_glff(h):
    q = urllib.parse.parse_qs(h.path.partition('?')[2])
    token = (q.get('t') or [''])[0][:40]; arch = (q.get('arch') or [''])[0]
    with GL['lock']: rec = GL['ff'].get(token)
    if not rec: return h.send(403, {'error': 'no such install'})
    with NODE_LOCK: ip = (NODES.get(rec['nid']) or {}).get('ip')
    if h.client_address[0] != ip: return h.send(403, {'error': 'not your install'})
    b = glia_ffmpeg_builds().get(arch)
    if not b: return h.send(404, {'error': 'no build for %s' % arch})
    h.send_response(200); h.send_header('Content-Type', 'application/zip'); h.send_header('Content-Length', str(b['size'])); h.send_header('Cache-Control', 'no-store'); h.end_headers()
    with open(b['path'], 'rb') as f: shutil.copyfileobj(f, h.wfile, 1048576)


ext_door_route('GET', '/neuron/g/glff', _r_glff)


def glia_action(b, by='page'):
    a = str(b.get('action') or 'state')
    if a == 'state': return dict(glia_state(bool(b.get('short'))), ok=True)
    if a == 'recipes': return {'ok': True, 'recipes': glia_state(True)['recipes']}
    if a == 'caps':
        if b.get('refresh'):
            for nid, name in glia_names(): _bh_thread(glia_probe, name)
            return {'ok': True, 'note': 'checking every PC now (about a minute)'}
        return {'ok': True, 'caps': GL['caps']}
    if a == 'submit': return dict(glia_submit(b, by), ok=True)
    if a == 'cancel': return dict(glia_cancel(b.get('job'), b.get('part')), ok=True)
    if a == 'retry': return dict(glia_retry(b.get('job'), b.get('part')), ok=True)
    if a == 'clear': return dict(glia_clear(), ok=True)
    if a == 'on': CFG['glia_on'] = bool(b.get('on')); save_json(CFG_FILE, CFG); return {'ok': True, 'on': CFG['glia_on']}
    if a == 'settings': return dict(glia_settings(b), ok=True)
    if a == 'install_ffmpeg': return dict(glia_ffmpeg_install(b.get('pc')), ok=True)
    raise RuntimeError('unknown Glia action: %s' % a)


def _r_glia_get(h, q):
    """read-only, like the Callosum board: no workspace / PIN needed (Nov 27: with a family member's PIN set the page could not load)"""
    return glia_state((q.get('short') or [''])[0] == '1')


def _r_glia_post(h, b):
    _f_bind(h, b, True)
    if str(b.get('action') or 'state') not in ('state', 'recipes') and not is_owner(): return {'_status': 403, 'error': 'only the owner can change Glia jobs'}
    try: return glia_action(b, str(b.get('by') or 'page')[:20])
    except Exception as e: return {'ok': False, 'error': str(e)[:300]}


ext_route('GET', '/api/x/glia', _r_glia_get)
ext_route('POST', '/api/x/glia', _r_glia_post)
ext_route('GET', '/x/glia.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_glia.js')))
ext_page_script('/x/glia.js')


def _glia_runner(req):
    """Claude-Tasks: {"tool":"glia","action":"state|recipes|caps|submit|cancel|retry|clear", ...}"""
    try: return glia_action(req, str(req.get('by') or 'runner')[:20])
    except Exception as e: return {'ok': False, 'error': str(e)[:300]}


ext_runner_tool('glia', _glia_runner)
# every Glia action is quick hub bookkeeping (the slow parts run in their own threads), so it never waits behind a long runner task
RUNNER_READ_ONLY['glia'] = lambda r: True


# ---------------------------------------------------------------- node door: pack, progress, result
def _glia_rec(h):
    q = urllib.parse.parse_qs(h.path.partition('?')[2])
    token = (q.get('t') or [''])[0][:40]
    with GL['lock']:
        pid = GL['tokens'].get(token); p = GL['parts'].get(pid) if pid else None
    if not p: raise PermissionError('no such job')
    with NODE_LOCK: ip = (NODES.get(p['nid']) or {}).get('ip')
    if h.client_address[0] != ip: raise PermissionError('not your job')
    return token, pid, p, q


def _r_glpack(h):
    try: token, pid, p, q = _glia_rec(h)
    except PermissionError as e: return h.send(403, {'error': str(e)})
    path = p.get('pack')
    if not path or not os.path.isfile(path): return h.send(404, {'error': 'no pack'})
    n = os.path.getsize(path)
    h.send_response(200); h.send_header('Content-Type', 'application/zip'); h.send_header('Content-Length', str(n)); h.send_header('Cache-Control', 'no-store'); h.end_headers()
    with open(path, 'rb') as f: shutil.copyfileobj(f, h.wfile, 1048576)


def _r_glprog(h):
    try: token, pid, p, q = _glia_rec(h)
    except PermissionError as e: return h.send(403, {'error': str(e)})
    if h.headers.get('X-Glia-Token') != token: return h.send(403, {'error': 'bad token'})
    n = min(int(h.headers.get('Content-Length') or 0), 8000)
    body = h.rfile.read(n).decode('utf-8', 'replace') if n > 0 else ''
    try: pct = int((q.get('pct') or ['-1'])[0])
    except ValueError: pct = -1
    with GL['lock']:
        if p.get('token') == token:
            if p['state'] == 'sending': p['state'] = 'running'
            p['pct'] = max(0, min(100, pct)) if pct >= 0 else None
            p['step'] = (q.get('step') or [''])[0][:120]
            p['log'] = re.sub(r'[\x00-\x08\x0b-\x1f]', '', body)[-2000:]
    return h.send(200, {'ok': True})


def _r_glres(h):
    try: token, pid, p, q = _glia_rec(h)
    except PermissionError as e: return h.send(403, {'error': str(e)})
    if h.headers.get('X-Glia-Token') != token: return h.send(403, {'error': 'bad token'})
    n = int(h.headers.get('Content-Length') or 0)
    if n <= 0 or n > 2048 * 1048576: return h.send(413, {'error': 'too big'})
    data = h.rfile.read(n)
    ok = (q.get('ok') or ['0'])[0] == '1'; why = (q.get('why') or [''])[0][:2000]
    job = GL['jobs'].get(p['job']) or {}
    note = 'ok'
    try:
        dest = os.path.abspath(J(glia_job_dir(job), p['name']))
        os.makedirs(dest, exist_ok=True)
        outd = os.path.abspath(J(glia_job_dir(job), 'frames')) if job.get('split') == 'frames' and p.get('role') != 'join' else dest
        os.makedirs(outd, exist_ok=True)
        if ok:
            files = 0
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if z.testzip() is not None: raise ValueError('the result zip is damaged')
                for m in z.infolist():
                    parts = _bh_safe_member(m.filename)
                    if not parts or m.is_dir() or m.filename.endswith(('/', '\\')): continue
                    if parts == ['job.log']: target = J(dest, '_job.log')
                    elif parts[0] == 'out' and len(parts) > 1: target = os.path.abspath(J(outd, *parts[1:]))
                    else: continue
                    if not inside(target, dest) and not inside(target, outd): continue
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    with z.open(m) as src, open(target + '.part', 'wb') as out: shutil.copyfileobj(src, out)
                    os.replace(target + '.part', target); files += parts != ['job.log']       # the log is not a result file
            note = '%d files in %s' % (files, outd)
            glia_finish(pid, token, True, note)
        else:
            text = data.decode('utf-8', 'replace')
            with open(J(dest, '_job.log'), 'w', encoding='utf-8') as f: f.write((why + '\n\n' + text)[-60000:])
            with GL['lock']: p['log'] = text[-2000:]
            glia_finish(pid, token, False, (why or text)[:300]); note = 'failed'
    except Exception as e:
        glia_finish(pid, token, False, 'the result from %s could not be used: %s' % (p['pc'], e)); note = 'bad result'
    return h.send(200, {'ok': True, 'note': note})


def _r_glfile(h):
    """one input file of the job (pack mode) for the PC running a part of it: ?t=<token>&f=<param name>"""
    try: token, pid, p, q = _glia_rec(h)
    except PermissionError as e: return h.send(403, {'error': str(e)})
    if h.headers.get('X-Glia-Token') != token: return h.send(403, {'error': 'bad token'})
    f = ((GL['jobs'].get(p['job']) or {}).get('files') or {}).get((q.get('f') or [''])[0])
    if not f or f.get('mode') != 'pack' or not os.path.isfile(f.get('path') or ''): return h.send(404, {'error': 'no such file'})
    n = os.path.getsize(f['path'])
    h.send_response(200); h.send_header('Content-Type', 'application/octet-stream'); h.send_header('Content-Length', str(n)); h.send_header('Cache-Control', 'no-store'); h.end_headers()
    with open(f['path'], 'rb') as src: shutil.copyfileobj(src, h.wfile, 1048576)


ext_door_route('GET', '/neuron/g/glpack', _r_glpack)
ext_door_route('GET', '/neuron/g/glfile', _r_glfile)
ext_door_route('POST', '/neuron/g/glprog', _r_glprog)
ext_door_route('POST', '/neuron/g/glres', _r_glres)


# ---------------------------------------------------------------- shared rules with the Blender builds, the board and Cluster
_bh_busy_pcs_before_glia = bh_busy_pcs
def bh_busy_pcs():
    """a PC running a heavy Glia part gets no Blender build / script job on top (and the other way round in glia_pc_why)"""
    return _bh_busy_pcs_before_glia() | glia_heavy_pcs()


_cb_panel_holds_before_glia = cb_panel_holds
def cb_panel_holds():
    out = _cb_panel_holds_before_glia()
    holds, doing = [], []
    with GL['lock']:
        run = [(p, glia_part_job(p)) for p in GL['parts'].values() if p['state'] in ('sending', 'running')]
    for p, j in run:
        s = cb_pc(p['pc'])
        holds += ['%s:glia' % s] + (['%s:cpu' % s] if j.get('heat') in ('cpu', 'gpu') else [])
        if j.get('heat') == 'gpu':
            with NODE_LOCK: hw = ((NODES.get(p['nid']) or {}).get('beat') or {}).get('hw') or {}
            holds += p.get('cards') or glia_card_res(p['pc'], hw)          # Dec 3: only the cards this part renders on
        doing.append('Glia %s %s on %s' % (j.get('kind') or '?', p['name'], s))
    out['lb-glia'] = (list(dict.fromkeys(holds)), '; '.join(doing))
    return out


_cluster_summary_before_glia = cluster_summary
def cluster_summary():
    data = _cluster_summary_before_glia()
    try:
        with GL['lock']:
            run = [(dict(p), GL['jobs'].get(p['job']) or {}) for p in GL['parts'].values() if p['state'] in ('sending', 'running')]
        for n in data.get('nodes') or []:
            pc = str(n.get('pc') or '').upper()
            for p, j in run:
                if p['pc'] == pc:
                    n.setdefault('work', []).append({'what': 'glia', 'name': '%s %s' % (j.get('kind') or 'job', p['name']), 'step': p.get('step') or 'Glia job',
                                                     'pct': p.get('pct'), 'est': False, 'mins': round((time.time() - (p.get('start') or time.time())) / 60, 1)})
    except Exception as e: plog('Glia cluster work: %s' % e)
    return data


def glia_usage_totals():
    """Glia's energy and cost from tokens-log.json ("glia": per day): today, the last 7 days, all, and since when"""
    g = load_json(TOKLOG_FILE, {}).get('glia') or {}
    days = sorted(g)
    def tot(keys): return {k: round(sum((g[d] or {}).get(k, 0) for d in keys), 4) for k in ('parts', 'ok', 'failed', 'secs', 'wh', 'usd')}
    return {'today': tot([d for d in days if d == time.strftime('%Y-%m-%d')]), 'week': tot(days[-7:]), 'all': tot(days),
            'since': days[0] if days else '', 'kwh': glia_kwh()}


_tokens_report_before_glia = tokens_report
def tokens_report():
    r = _tokens_report_before_glia()
    try:
        if isinstance(r, dict): r['glia'] = glia_usage_totals()
    except Exception as e: plog('Glia usage: %s' % e)
    return r


# ---------------------------------------------------------------- phone (Cluster tab): read, and cancel / retry when allowed
_phone_op_before_glia = phone_op
def phone_op(did, op, a):
    if op == 'glia':
        s = glia_state(True)
        return {'jobs': s['jobs'][:20], 'pcs': [{k: p.get(k) for k in ('name', 'online', 'why', 'w', 'a', 'running', 'cpu')} for p in s['pcs']],
                'today': s['today'], 'kwh': s['kwh'], 'on': s['on']}
    if op == 'glia_do':
        act = a.get('action') if a.get('action') in ('cancel', 'retry') else ''
        if not act: return {'error': 'cancel or retry'}
        try: return glia_action({'action': act, 'job': str(a.get('job') or '')[:40] or None, 'part': str(a.get('part') or '')[:50] or None}, 'phone')
        except Exception as e: return {'error': str(e)[:200]}
    return _phone_op_before_glia(did, op, a)


PHONE_CHANGES = tuple(PHONE_CHANGES) + ('glia_do',)

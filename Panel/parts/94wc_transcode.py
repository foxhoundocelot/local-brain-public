# 94wc_transcode.py - "Convert files": video, texture and 3D LOD batches on the Glia dispatch (glia-transcode branch, Dec 8).
# Workload id 'transcode' (94w_workloads.py). Three Glia recipes in Panel\glia\recipes, four plugin runners in Tools\Glia-Runners:
#   video-encode      split by count: each part = one time chunk (runner ffmpeg-chunk: -ss / -t, H.264 / H.265 / AV1, CRF, speed),
#                     then the join part (runner ffmpeg-concat: concat demuxer, stream copy) makes <job>\video\<title>.mp4|mkv.
#                     The hub measures the length with ffprobe when it has one (duration_ms), else every PC measures it itself.
#   texture-compress  split by items (made here from the picked pictures / folder, up to 60 parts): PNG / JPG -> KTX2 (toktx or
#                     basisu), BC7 DDS (texconv or compressonatorcli), WebP (cwebp or ffmpeg's libwebp). The runner finds the tools
#                     on the PC and skips a format it has no tool for, with a plain message.
#   mesh-lod          split by items, one model per part: Blender headless (mesh-lod.py) saves LOD0 + decimated .glb copies.
# Texture tools and ffmpeg encoders are not Glia capabilities (GLIA_TOOLS stays as it is): tc_probe_tools() asks a PC with a small
# signed node_run (like Glia's own check) and keeps the answer in <root>\Glia\tc-tools.json. glia_pc_why is wrapped so a part is
# not handed to a PC known to lack its tool (unknown = allowed; the runner then says so and Glia tries another PC).
# Page: "Convert files" card on the Jobs page (ui\x_transcode.js: Video / Textures / 3D LODs tabs, file picker, dropdowns, the exact
# command of every part and which PCs can take it, before anything is sent). Runner tool {"tool":"transcode","action":
# "tools|plan|start|status"}. GET /api/x/transcode (read only), POST /api/x/transcode (owner: browse, plan, start, tools refresh).
TC_VIDEO_EXT = ('.mp4', '.mov', '.mkv', '.avi', '.webm', '.m4v', '.mpg', '.mpeg', '.wmv', '.flv', '.ts', '.mts', '.m2ts')
TC_IMAGE_EXT = ('.png', '.jpg', '.jpeg')
TC_MESH_EXT = ('.glb', '.fbx', '.obj')
TC_TABS = {'video': 'video-encode', 'textures': 'texture-compress', 'lods': 'mesh-lod'}
TC_KINDS = tuple(TC_TABS.values())
TC_TOOLS_FILE = J(GLIA_DIR, 'tc-tools.json')
TC_TEX_TOOLS = {'ktx2': ('toktx', 'basisu'), 'bc7': ('texconv', 'compressonator'), 'webp': ('cwebp', 'ffmpeg_webp')}
TC_TEX_NAMES = {'ktx2': 'KTX2 (toktx or basisu)', 'bc7': 'BC7 DDS (texconv or compressonatorcli)', 'webp': 'WebP (cwebp, or ffmpeg with libwebp)'}
TC_CODEC_ENC = {'h264': ('libx264',), 'h265': ('libx265',), 'av1': ('libsvtav1', 'libaom-av1')}
TC_MAX_TEX = 1200                     # 60 parts x 20 pictures
TC_MAX_LIST = 400
TC = {'lock': threading.RLock(), 'tools': {}, 'probing': set(), 'dur': {}}
TC['tools'] = (lambda d: d if isinstance(d, dict) else {})(load_json(TC_TOOLS_FILE, None))


# ---------------------------------------------------------------- the runner files (Tools\Glia-Runners) must be there
TC_RUNNER_FILES = ('ffmpeg-chunk.ps1', 'ffmpeg-concat.ps1', 'texture-compress.ps1', 'mesh-lod.ps1', 'mesh-lod.py')


def tc_runners_missing(): return [f for f in TC_RUNNER_FILES if not os.path.isfile(J(GLIA_PLUGIN_DIR, f))]


# Without Tools\Glia-Runners (a Panel folder copied alone: smoke.py's throw-away root, an old setup) Glia would list the three convert
# recipes as broken. Only in THAT case they are left out of Glia's error line quietly (ok() and the card name the missing runner
# files instead). With the runner files there, a broken convert recipe still shows (agy review 6).
tc_recipes_before_tc = glia_recipes
def glia_recipes():
    out = tc_recipes_before_tc()
    err = str(GL.get('recipe_error') or '')
    if err and ': ' in err and tc_runners_missing():
        mine = {k + '.json' for k in TC_KINDS}
        bad = [b for b in err.split(': ', 1)[1].split(', ') if b and b not in mine]
        GL['recipe_error'] = err.split(': ', 1)[0] + ': ' + ', '.join(bad) if bad else ''
    return out


# ---------------------------------------------------------------- the hub's own ffprobe (only to measure a video's length)
def tc_hub_ffprobe():
    for p in (CFG.get('tc_ffprobe'), shutil.which('ffprobe'), J(glia_ffmpeg_dir(), 'bin', 'ffprobe.exe'), J(TOOLS, 'ffmpeg', 'bin', 'ffprobe.exe')):
        if p and os.path.isfile(str(p)): return str(p)
    ff = shutil.which('ffmpeg')
    if ff:
        p = J(os.path.dirname(ff), 'ffprobe.exe' if WIN else 'ffprobe')
        if os.path.isfile(p): return p
    return ''


def tc_duration_ms(path):
    """the video's length in ms from the hub's ffprobe, or 0 (no ffprobe / unreadable: each PC measures it itself)"""
    fp = tc_hub_ffprobe()
    if not fp: return 0
    try: key = '%s|%d|%d' % (os.path.abspath(path), os.path.getsize(path), int(os.path.getmtime(path)))
    except OSError: return 0
    if key in TC['dur']: return TC['dur'][key]
    try:
        r = subprocess.run([fp, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path], capture_output=True, text=True,
                           timeout=30, creationflags=NOWIN)
        v = float((r.stdout or '').strip().splitlines()[0])
        ms = int(v * 1000) if 0 < v < 86400 else 0
    except Exception: ms = 0
    if len(TC['dur']) > 200: TC['dur'].clear()
    TC['dur'][key] = ms
    return ms


# ---------------------------------------------------------------- texture tools / ffmpeg encoders on each PC (own small check)
TC_TOOLS_PS = r'''
$base = if ((Test-Path 'D:\') -and ((Get-PSDrive D -ErrorAction SilentlyContinue).Free -gt 20GB)) { 'D:\LocalAI-Glia' } else { "$env:SystemDrive\LocalAI-Glia" }
$pf = $env:ProgramFiles
function T($names, $paths) { foreach ($n in $names) { $c = Get-Command $n -ErrorAction SilentlyContinue | Select-Object -First 1; if ($c) { return $c.Source } }; foreach ($p in $paths) { $h = @(Get-ChildItem -Path $p -ErrorAction SilentlyContinue | Select-Object -First 1); if ($h.Count) { return $h[0].FullName } }; return '' }
$ff = T @('ffmpeg.exe') @("$base\tools\ffmpeg\bin\ffmpeg.exe", 'C:\ffmpeg\bin\ffmpeg.exe', "$pf\ffmpeg\bin\ffmpeg.exe")
$enc = @(); if ($ff) { try { $e = (& $ff -hide_banner -encoders 2>$null | Out-String); foreach ($n in @('libx264', 'libx265', 'libsvtav1', 'libaom-av1', 'libwebp')) { if ($e -match [regex]::Escape($n)) { $enc += $n } } } catch { } }
[ordered]@{ toktx = (T @('toktx.exe') @("$base\tools\ktx\bin\toktx.exe", "$pf\KTX-Software\bin\toktx.exe")); basisu = (T @('basisu.exe') @("$base\tools\basisu\basisu.exe", "$base\tools\basisu\bin\basisu.exe")); texconv = (T @('texconv.exe') @("$base\tools\texconv\texconv.exe", "$base\tools\directxtex\texconv.exe")); compressonator = (T @('compressonatorcli.exe') @("$base\tools\compressonator\compressonatorcli.exe", "$pf\Compressonator*\bin\CLI\compressonatorcli.exe", "$pf\Compressonator*\compressonatorcli.exe")); cwebp = (T @('cwebp.exe') @("$base\tools\libwebp\bin\cwebp.exe", "$base\tools\cwebp\cwebp.exe")); ffmpeg = $ff; enc = @($enc) } | ConvertTo-Json -Compress
'''


def tc_probe_tools(pc):
    """asks one PC which texture tools and ffmpeg encoders it has -> its record (kept in tc-tools.json)"""
    pc = str(pc).upper()
    with TC['lock']:
        if pc in TC['probing']: return TC['tools'].get(pc)
        TC['probing'].add(pc)
    rec = {'name': pc, 'checked': time.time(), 'at': time.strftime('%Y-%m-%d %H:%M')}
    try:
        d = _bh_json_out(node_run(pc, TC_TOOLS_PS, 90, 110))
        for k in ('toktx', 'basisu', 'texconv', 'compressonator', 'cwebp', 'ffmpeg'): rec[k] = str(d.get(k) or '')[:260]
        enc = d.get('enc'); enc = enc if isinstance(enc, list) else [enc] if enc else []
        rec['enc'] = [str(e) for e in enc if str(e) in ('libx264', 'libx265', 'libsvtav1', 'libaom-av1', 'libwebp')]
        rec['ffmpeg_webp'] = 'libwebp' in rec['enc']
        rec.update(state='ok', note='')
    except Exception as e:
        rec.update(state='offline' if 'offline' in str(e).lower() else 'error', note=str(e)[:200])
        old = TC['tools'].get(pc) or {}
        if old.get('state') == 'ok': rec = dict(old, note='last check failed: %s' % str(e)[:160])       # keep what we knew
    with TC['lock']:
        TC['tools'][pc] = rec; TC['probing'].discard(pc)
        data = json.loads(json.dumps(TC['tools']))
    try: os.makedirs(GLIA_DIR, exist_ok=True); save_json(TC_TOOLS_FILE, data)
    except Exception as e: plog('Convert files: saving tc-tools.json: %s' % e)
    return rec


def tc_tex_can(pc, fmt):
    """True / False when the PC's check knows, None = not checked yet"""
    t = TC['tools'].get(str(pc).upper()) or {}
    if t.get('state') != 'ok': return None
    if fmt == 'all': return any(tc_tex_can(pc, f) for f in TC_TEX_TOOLS)
    return any(bool(t.get(k)) for k in TC_TEX_TOOLS.get(fmt, ()))


def tc_codec_can(pc, codec):
    t = TC['tools'].get(str(pc).upper()) or {}
    if t.get('state') != 'ok' or not t.get('ffmpeg'): return None
    return any(e in (t.get('enc') or []) for e in TC_CODEC_ENC.get(codec, ()))


def tc_missing(pc, job):
    """'' or why this PC can't do this convert part (only what its check KNOWS it lacks)"""
    kind = (job or {}).get('kind'); p = (job or {}).get('params') or {}
    if kind == 'texture-compress':
        fmt = str(p.get('format') or 'ktx2')
        if tc_tex_can(pc, fmt) is False:
            return 'has no texture tool' if fmt == 'all' else 'has no %s' % TC_TEX_NAMES.get(fmt, fmt)
    if kind == 'video-encode' and (job or {}).get('runner') == 'ffmpeg-chunk':
        codec = str(p.get('codec') or 'h264')
        if codec != 'h264' and tc_codec_can(pc, codec) is False: return "its ffmpeg has no %s encoder" % codec.upper()
    return ''


# wraps Glia's "may this PC take this part": the convert kinds also skip a PC whose check says it lacks the tool
tc_pc_why_before_tc = glia_pc_why
def glia_pc_why(nid, name, job=None):
    why = tc_pc_why_before_tc(nid, name, job)
    if why or not job or job.get('kind') not in TC_KINDS: return why
    return tc_missing(name, job)


# ---------------------------------------------------------------- pack hooks (job.json fields for the plugin runners)
def tc_hook_chunk(part, job, jj, z, pc):
    p = job.get('params') or {}
    jj['ffmpeg'] = str((GL['caps'].get(str(pc).upper()) or {}).get('ffmpeg') or '')
    jj['chunk'] = {'index': int(part.get('idx') or 0), 'count': max(1, int(p.get('parts') or 1)), 'duration_ms': int(p.get('duration_ms') or 0)}


def tc_hook_concat(part, job, jj, z, pc):
    """the chunks in order: from the cluster share when the job folder is on it, else they ride in the pack (in\\chunks\\)"""
    jj['ffmpeg'] = str((GL['caps'].get(str(pc).upper()) or {}).get('ffmpeg') or '')
    d = glia_job_dir(GL['jobs'].get(job.get('id')) or job)
    with GL['lock']:
        chunks = sorted([dict(x) for x in GL['parts'].values() if x.get('job') == job.get('id') and x.get('role') != 'join'], key=lambda x: x['idx'])
    share = str(d).startswith('\\\\')
    out = []
    for c in chunks:
        f = J(d, c['name'], 'chunk.mkv')
        if share: out.append({'name': c['name'], 'src': f})
        else:
            if not os.path.isfile(f): raise RuntimeError('chunk %s is missing on the hub (%s)' % (c['name'], f))
            z.write(f, 'in/chunks/%s.mkv' % c['name'], zipfile.ZIP_STORED); out.append({'name': c['name'], 'src': ''})
    jj['chunks'] = out


def tc_hook_tex(part, job, jj, z, pc):
    jj['ffmpeg'] = str((GL['caps'].get(str(pc).upper()) or {}).get('ffmpeg') or '')


def tc_hook_lod(part, job, jj, z, pc):
    jj['blender'] = glia_blender(pc) or ''


GLIA_PACK_HOOKS['ffmpeg-chunk'] = tc_hook_chunk
GLIA_PACK_HOOKS['ffmpeg-concat'] = tc_hook_concat
GLIA_PACK_HOOKS['texture-compress'] = tc_hook_tex
GLIA_PACK_HOOKS['mesh-lod'] = tc_hook_lod


# ---------------------------------------------------------------- picking files
def tc_name_ok(path):
    """the same name rules as plan_read_ok (no keys / secrets / configs), for files in the share's inputs too"""
    low = os.path.basename(path).lower()
    if re.search(r'[\\/](keys|old[\\/]settings)[\\/]', os.path.realpath(path).lower() + os.sep): return False
    if any(w in low for w in ('secret', 'token', '.env', 'password', 'keypass', 'apikey', 'api_key')) or re.search(r'(^|[^a-z])key([^a-z]|$)', low): return False
    return low not in ('panel-config.json', 'remote.json', 'nodes.json', 'phone.json', 'neuron.ini', 'hub_pub.json')


def tc_share_inputs(): return os.path.abspath(J(glia_out_cfg(), 'inputs'))


def tc_where(tab):
    """'inside <root>' (+ ' or <share>\\inputs' for videos) in plain words, for the messages"""
    return 'inside %s%s' % (ROOT, (' or %s' % tc_share_inputs()) if tab == 'video' else '')


def tc_roots(tab):
    out = [{'name': 'Local-Brain folder', 'path': ROOT}]
    try:
        if tab == 'video' and os.path.isdir(tc_share_inputs()): out.append({'name': 'Glia inputs on the cluster share', 'path': tc_share_inputs()})
    except OSError: pass
    return out


def tc_exts(tab): return {'video': TC_VIDEO_EXT, 'textures': TC_IMAGE_EXT, 'lods': TC_MESH_EXT}.get(tab, ())


def tc_browse(path, tab):
    """folders and the right kind of files under C:\\LocalAI (and N:\\Glia\\inputs for videos); nothing secret is listed"""
    tab = tab if tab in TC_TABS else 'video'
    roots = tc_roots(tab)
    path = str(path or '').strip().strip('"')
    if not path: return {'path': '', 'parent': '', 'roots': roots, 'dirs': [r['path'] for r in roots], 'files': []}
    full = os.path.abspath(path)
    root = next((r['path'] for r in roots if inside(full, r['path'])), None)
    if not root or not os.path.isdir(full) or not tc_name_ok(J(full, 'x')): raise RuntimeError('pick a folder %s' % tc_where(tab))
    dirs, files = [], []
    try: names = sorted(os.listdir(full), key=str.lower)
    except OSError as e: raise RuntimeError('cannot open %s: %s' % (full, e))
    ext = tc_exts(tab)
    for n in names:
        if n.startswith(('.', '$')) or n.lower() in ('keys', '_delete_this', 'node_modules', '__pycache__'): continue
        p = J(full, n)
        if os.path.isdir(p):
            if len(dirs) < TC_MAX_LIST: dirs.append(n)
        elif os.path.splitext(n)[1].lower() in ext and tc_name_ok(p) and len(files) < TC_MAX_LIST:
            try: files.append({'name': n, 'mb': round(os.path.getsize(p) / 1048576.0, 2)})
            except OSError: pass
    parent = os.path.dirname(full) if os.path.abspath(full) != os.path.abspath(root) else ''
    return {'path': full, 'parent': parent, 'roots': roots, 'dirs': dirs, 'files': files}


def tc_pick_files(tab, paths):
    """the picked files (a folder = its files of that kind, not sub-folders) -> sorted list of full paths, checked"""
    ext = tc_exts(tab); out = []
    if isinstance(paths, str): paths = [paths]
    for raw in (paths or [])[:TC_MAX_TEX]:
        p = os.path.abspath(str(raw or '').strip().strip('"'))
        if not str(raw or '').strip(): continue
        if not inside(p, ROOT): raise RuntimeError('%s: put the files %s' % (p, tc_where(tab)))
        if os.path.isdir(p):
            for n in sorted(os.listdir(p), key=str.lower):
                f = J(p, n)
                if os.path.isfile(f) and os.path.splitext(n)[1].lower() in ext and plan_read_ok(f): out.append(f)
        elif os.path.splitext(p)[1].lower() not in ext: raise RuntimeError('%s is not a %s file' % (os.path.basename(p), ' / '.join(ext)))
        elif not plan_read_ok(p): raise RuntimeError('%s: file not allowed or missing' % p)
        else: out.append(p)
    out = list(dict.fromkeys(out))
    if not out: raise RuntimeError('pick at least one %s file' % ' / '.join(e.lstrip('.') for e in ext))
    if len(out) > TC_MAX_TEX: raise RuntimeError('at most %d files in one job' % TC_MAX_TEX)
    return out


def _tc_safe(n): return re.sub(r'[^A-Za-z0-9_-]', '_', str(n))[:50] or 'file'


def tc_items(tab, files):
    """Glia items: one model per part; pictures one per part, or several per part when there are more than 60"""
    items, seen = [], set()
    def uniq(n):
        b, k = n, 2
        while n.lower() in seen: n = '%s_%d' % (b[:46], k); k += 1
        seen.add(n.lower()); return n
    if tab == 'lods':
        if len(files) > GLIA_MAX_PARTS: raise RuntimeError('at most %d models in one job' % GLIA_MAX_PARTS)
        for f in files:
            ins = [f]
            mtl = os.path.splitext(f)[0] + '.mtl'
            if f.lower().endswith('.obj') and os.path.isfile(mtl) and plan_read_ok(mtl): ins.append(mtl)
            items.append({'name': uniq(_tc_safe(os.path.splitext(os.path.basename(f))[0])), 'inputs': ins})
        return items
    per = max(1, -(-len(files) // GLIA_MAX_PARTS))
    groups = []                      # [(names in it, files)]: a file goes to the first group that has room and no file of its name
    for f in files:
        b = os.path.basename(f).lower()
        g = next((g for g in groups if len(g[1]) < per and b not in g[0]), None)
        if g is None: g = (set(), []); groups.append(g)
        g[0].add(b); g[1].append(f)
    if len(groups) > GLIA_MAX_PARTS: raise RuntimeError('too many pictures with the same names: at most %d parts (pick fewer folders)' % GLIA_MAX_PARTS)
    for i, (_n, grp) in enumerate(groups):
        nm = _tc_safe(os.path.splitext(os.path.basename(grp[0]))[0]) if per == 1 else 'tex%02d' % (i + 1)
        items.append({'name': uniq(nm), 'inputs': grp})
    return items


# ---------------------------------------------------------------- the request -> a Glia job (and the commands it will run)
def _tc_choice(v, choices, default):
    v = str(v if v is not None else '').strip().lower()
    return v if v in choices else default


def tc_build(req):
    """{tab, files|file, options} -> the Glia submit request (kind, params, items, title), checked; raises in plain words"""
    tab = str(req.get('tab') or '').lower()
    if tab not in TC_TABS: raise RuntimeError('pick Video, Textures or 3D LODs')
    rec = glia_recipes().get(TC_TABS[tab])
    if not rec:
        miss = tc_runners_missing()
        raise RuntimeError('the %s recipe is not usable: %s' % (TC_TABS[tab], ('runner files missing in Tools\\Glia-Runners: ' + ', '.join(miss)) if miss
                                                                  else 'its file in Panel\\glia\\recipes is missing or broken'))
    o = req.get('options') if isinstance(req.get('options'), dict) else {}
    title = re.sub(r'[\x00-\x1f]', '', str(req.get('title') or ''))[:80]
    if tab == 'video':
        f = req.get('file') or (req.get('files') or [''])[0]
        v = glia_file_path(str(f or ''), rec['params']['video'], 'Video')
        codec = _tc_choice(o.get('codec'), ('h264', 'h265', 'av1'), 'h264')
        try: crf = int(o.get('crf') if o.get('crf') not in (None, '') else (30 if codec == 'av1' else 23))
        except (TypeError, ValueError): raise RuntimeError('Quality (CRF) must be a whole number')
        top = 63 if codec == 'av1' else 51
        if not 0 <= crf <= top: raise RuntimeError('Quality (CRF) for %s must be 0 to %d' % (codec.upper(), top))
        try: parts = int(o.get('parts')) if o.get('parts') not in (None, '') else 4
        except (TypeError, ValueError): raise RuntimeError('Chunks must be a whole number')
        if not 1 <= parts <= GLIA_MAX_PARTS: raise RuntimeError('Chunks must be 1 to %d' % GLIA_MAX_PARTS)
        params = {'video': v, 'parts': parts, 'codec': codec, 'crf': crf, 'preset': _tc_choice(o.get('preset'), ('fast', 'medium', 'slow'), 'medium'),
                  'height': _tc_choice(o.get('height'), ('keep', '2160', '1440', '1080', '720', '480'), 'keep'),
                  'audio': _tc_choice(o.get('audio'), ('aac', 'none'), 'aac'), 'container': _tc_choice(o.get('container'), ('mp4', 'mkv'), 'mp4'),
                  'duration_ms': int(req.get('duration_ms') or 0) if req.get('duration_ms') is not None else tc_duration_ms(v),
                  'join': 'no' if str(o.get('join') or 'yes').lower() == 'no' else 'yes'}
        return {'kind': 'video-encode', 'params': params, 'title': title or 'Convert %s' % os.path.splitext(os.path.basename(v))[0][:60], 'files': [v]}
    files = tc_pick_files(tab, req.get('files') or ([req['file']] if req.get('file') else []))
    if tab == 'textures':
        params = {'format': _tc_choice(o.get('format'), ('ktx2', 'bc7', 'webp', 'all'), 'ktx2'), 'quality': _tc_choice(o.get('quality'), ('small', 'balanced', 'best'), 'balanced'),
                  'mips': _tc_choice(o.get('mips'), ('yes', 'no'), 'yes'), 'color': _tc_choice(o.get('color'), ('color', 'data'), 'color')}
        return {'kind': 'texture-compress', 'params': params, 'items': tc_items(tab, files), 'files': files,
                'title': title or 'Textures to %s (%d)' % (params['format'].upper(), len(files))}
    choices = [str(c) for c in rec['params']['ratios'].get('choices') or []]
    ratios = str(o.get('ratios') or rec['params']['ratios'].get('default') or '0.5,0.25,0.1')
    if ratios not in choices: raise RuntimeError('LOD sizes: pick one of %s' % ', '.join(choices))
    return {'kind': 'mesh-lod', 'params': {'ratios': ratios}, 'items': tc_items(tab, files), 'files': files,
            'title': title or 'LODs of %d model%s' % (len(files), '' if len(files) == 1 else 's')}


def tc_video_args(params, idx, dur_ms):
    """the ffmpeg arguments one chunk runs (the same as Tools\\Glia-Runners\\ffmpeg-chunk.ps1 builds)"""
    n = max(1, int(params.get('parts') or 1)); last = idx == n - 1
    if dur_ms:
        st = '%.3f' % (dur_ms / 1000.0 * idx / n); ln = '%.3f' % (dur_ms / 1000.0 / n)
    else: st, ln = '<%d/%d of the length>' % (idx, n), '<1/%d of the length>' % n
    a = ['-hide_banner', '-nostdin', '-y', '-ss', st, '-i', '"%s"' % os.path.basename(params.get('video') or 'video')]
    if not last: a += ['-t', ln]
    a += ['-map', '0:v:0'] + (['-an'] if params.get('audio') == 'none' else ['-map', '0:a:0?', '-c:a', 'aac', '-b:a', '160k']) + ['-sn', '-dn']
    pre = params.get('preset') or 'medium'; crf = str(params.get('crf'))
    if params.get('codec') == 'h265': a += ['-c:v', 'libx265', '-preset', pre, '-crf', crf, '-pix_fmt', 'yuv420p', '-x265-params', 'log-level=error']
    elif params.get('codec') == 'av1': a += ['-c:v', 'libsvtav1', '-preset', {'fast': '10', 'medium': '8', 'slow': '5'}[pre], '-crf', crf, '-pix_fmt', 'yuv420p']
    else: a += ['-c:v', 'libx264', '-preset', pre, '-crf', crf, '-pix_fmt', 'yuv420p']
    if str(params.get('height')).isdigit(): a += ['-vf', 'scale=-2:min(%s\\,ih)' % params['height']]
    return a + ['-max_muxing_queue_size', '1024', '"chunk.mkv"']


def tc_tex_cmds(params, src):
    """[(tool, command)] the runner tries for one picture, first tool first (texture-compress.ps1)"""
    q, mips, data = params.get('quality'), params.get('mips') != 'no', params.get('color') == 'data'
    b = re.sub(r'[^A-Za-z0-9_.-]', '_', os.path.splitext(os.path.basename(src))[0]); s = '"%s"' % os.path.basename(src)     # the runner's file name rule
    fmts = ['ktx2', 'bc7', 'webp'] if params.get('format') == 'all' else [params.get('format')]
    out = []
    for f in fmts:
        if f == 'ktx2':
            enc = {'small': '--encode etc1s --clevel 2 --qlevel 128', 'best': '--encode uastc --uastc_quality 3 --zcmp 19'}.get(q, '--encode uastc --uastc_quality 2 --zcmp 18')
            out.append(('toktx', 'toktx --t2 %s%s --assign_oetf %s "%s.ktx2" %s' % (enc, ' --genmipmap' if mips else '', 'linear' if data else 'srgb', b, s)))
            enc = {'best': '-uastc -uastc_level 3', 'balanced': '-uastc -uastc_level 2'}.get(q, '-q 128')
            out.append(('basisu', 'basisu -ktx2 %s%s%s -output_path out %s' % (enc, ' -mipmap' if mips else '', ' -linear' if data else '', s)))
        elif f == 'bc7':
            bc = {'small': ' -bc q', 'best': ' -bc x'}.get(q, '')
            out.append(('texconv', 'texconv -nologo -y -f %s -m %s%s -o out %s' % ('BC7_UNORM' if data else 'BC7_UNORM_SRGB', '0' if mips else '1', bc, s)))
            out.append(('compressonatorcli', 'compressonatorcli -fd BC7 -Quality %s%s %s "%s.dds"' % ({'small': '0.05', 'best': '0.6'}.get(q, '0.2'), ' -miplevels 12' if mips else '', s, b)))
        elif f == 'webp':
            wq = {'small': '70', 'best': '95'}.get(q, '85')
            out.append(('cwebp', 'cwebp -quiet %s%s %s -o "%s.webp"' % ('-lossless' if data else '-q ' + wq, ' -m 6' if q == 'best' else '', s, b)))
            out.append(('ffmpeg', 'ffmpeg -hide_banner -nostdin -y -i %s -frames:v 1 -c:v libwebp %s "%s.webp"' % (s, '-lossless 1' if data else '-lossless 0 -quality ' + wq, b)))
    return out


def tc_commands(job):
    """[{part, files, cmd, alt}] the exact command every part runs (alt = the fallback tool when the first is missing)"""
    p = job['params']; out = []
    if job['kind'] == 'video-encode':
        dur = int(p.get('duration_ms') or 0)
        for i in range(int(p['parts'])):
            out.append({'part': 'part%02d' % (i + 1), 'files': [os.path.basename(p['video'])], 'cmd': 'ffmpeg ' + ' '.join(tc_video_args(p, i, dur)), 'alt': ''})
        if p.get('join') == 'yes':
            jn = re.sub(r'\s+', '_', re.sub(r'[^A-Za-z0-9 _-]', '', job.get('title') or '').strip()) or '<job>'
            out.append({'part': 'video (join)', 'files': ['every chunk.mkv, in order'], 'alt': '',
                        'cmd': 'ffmpeg -hide_banner -nostdin -y -f concat -safe 0 -i "chunks.txt" -map 0 -c copy%s "%s.%s"' % (
                            (' -movflags +faststart' + (' -tag:v hvc1' if p.get('codec') == 'h265' else '')) if p.get('container') == 'mp4' else '', jn, p.get('container'))})
        return out
    for it in job['items']:
        names = [os.path.basename(f) for f in it['inputs']]
        if job['kind'] == 'mesh-lod':
            out.append({'part': it['name'], 'files': names, 'alt': '',
                        'cmd': 'blender -b --factory-startup --python-exit-code 2 --python "mesh-lod.py" -- "%s" "out" %s' % (names[0], p['ratios'])})
        else:
            cm = tc_tex_cmds(p, it['inputs'][0])
            first = [c for i, c in enumerate(cm) if i % 2 == 0]; alt = [c for i, c in enumerate(cm) if i % 2 == 1]
            out.append({'part': it['name'], 'files': names, 'cmd': '\n'.join(c[1] for c in first), 'alt': '\n'.join(c[1] for c in alt),
                        'note': 'the same for each of the %d pictures' % len(names) if len(names) > 1 else ''})
    return out


def tc_pcs_for(job):
    """every helper PC: can it take this job's parts (now / later / never) and why"""
    rec = glia_recipes().get(job['kind']) or {}
    share = job['kind'] == 'video-encode' and inside(os.path.abspath(job['params'].get('video') or ''), tc_share_inputs())
    fake = {'kind': job['kind'], 'params': job['params'], 'needs': rec.get('needs') or [], 'heat': rec.get('heat') or 'cpu', 'need_share': share,
            'runner': rec.get('runner'), 'blender_ver': ''}
    out = []
    for nid, name in glia_names():
        tools = sorted(glia_tools(name))
        miss = [t for t in fake['needs'] if t not in tools] if (GL['caps'].get(name) or {}).get('state') == 'ok' else []
        never = ('has no %s' % ', '.join(miss)) if miss else tc_missing(name, fake)
        if not never and share and (GL['caps'].get(name) or {}).get('state') == 'ok' and not (GL['caps'].get(name) or {}).get('share'): never = 'cannot reach the cluster share'
        why = never or glia_pc_why(nid, name, fake)
        t = TC['tools'].get(name) or {}
        out.append({'name': name, 'state': 'no' if never else ('now' if not why else 'later'), 'why': why, 'tools': tools,
                    'tex': [k for k in ('toktx', 'basisu', 'texconv', 'compressonator', 'cwebp') if t.get(k)] + (['ffmpeg-webp'] if t.get('ffmpeg_webp') else []),
                    'enc': t.get('enc') or [], 'checked': t.get('at') or ''})
    return out


def tc_plan(req):
    """what WOULD run: the Glia job, every part's command, the PCs that can take it. Nothing is sent."""
    job = tc_build(req)
    cmds = tc_commands(job)
    pcs = tc_pcs_for(job)
    notes = []
    if job['kind'] == 'video-encode':
        notes.append('Length measured on the hub: %.1f s.' % (job['params']['duration_ms'] / 1000.0) if job['params']['duration_ms']
                     else 'The hub has no ffprobe: each PC measures the length itself before it cuts its chunk.')
        if inside(os.path.abspath(job['params']['video']), tc_share_inputs()): notes.append('The video is on the cluster share: only PCs that reach it take a chunk.')
    if job['kind'] == 'texture-compress': notes.append('A PC uses the first tool it has (the second line is the fallback); a format with no tool there is skipped with a message.')
    if not any(p['state'] != 'no' for p in pcs): notes.append('No helper PC can take this yet: see "why" in the list.')
    return {'kind': job['kind'], 'title': job['title'], 'params': {k: v for k, v in job['params'].items()}, 'parts': len(cmds), 'commands': cmds,
            'pcs': pcs, 'notes': notes, 'files': len(job.get('files') or [])}


def tc_start(req, by='page'):
    job = tc_build(req)
    sub = {'kind': job['kind'], 'params': job['params'], 'title': job['title']}
    if job.get('items'): sub['items'] = job['items']
    r = glia_submit(sub, by)
    plog('Convert files: %s (%s, %d parts) by %s' % (r['job'], job['kind'], r['parts'], by))
    return dict(r, title=job['title'], text='%s: %d parts queued on Glia (job %s)' % (job['title'], r['parts'], r['job']))


# ---------------------------------------------------------------- status, tools, the workload entry
def tc_job_files(jid, cap=200):
    job = GL['jobs'].get(jid) or {}
    d = job.get('out') or ''
    out = []
    if d and os.path.isdir(d):
        for base, dirs, files in os.walk(d):
            for f in sorted(files):
                if f == '_job.log' or f.endswith('.part'): continue
                out.append(J(base, f))
                if len(out) >= cap: return out
    return out


def tc_job_status(jid):
    jid = str(jid or '')
    job = GL['jobs'].get(jid)
    if not job: return {'state': 'failed', 'text': 'no Glia job called %s (finished jobs are cleared after a while)' % jid, 'files': []}
    s, c = glia_job_status(jid)
    st = {'running': 'running', 'queued': 'queued', 'done': 'done'}.get(s, 'failed')
    n = sum(c.values())
    text = '%s: %s (%d of %d parts done%s)' % (job.get('title') or jid, s, c.get('done', 0), n, ', %d failed' % c['failed'] if c.get('failed') else '')
    if s == 'partial': text += ': some parts failed, Retry on the Jobs page'
    files = tc_job_files(jid) if st in ('done', 'failed') else []
    return {'state': st, 'text': text, 'files': files, 'kind': job.get('kind'), 'out': job.get('out') or '', 'glia': s}


def tc_tools_state():
    pcs = []
    for nid, name in glia_names():
        with NODE_LOCK: live = NODES.get(nid) or {}
        t = TC['tools'].get(name) or {}
        pcs.append({'name': name, 'online': node_online(live), 'tools': sorted(glia_tools(name)), 'caps': (GL['caps'].get(name) or {}).get('state') or 'not checked',
                    'tex': {k: bool(t.get(k)) for k in ('toktx', 'basisu', 'texconv', 'compressonator', 'cwebp', 'ffmpeg_webp')},
                    'enc': t.get('enc') or [], 'checked': t.get('at') or '', 'state': t.get('state') or 'not checked', 'note': t.get('note') or '',
                    'probing': name in TC['probing'], 'formats': {f: tc_tex_can(name, f) for f in TC_TEX_TOOLS}})
    return pcs


def tc_refresh(pcs=None):
    """checks Glia's tools and the texture tools / encoders of every (or the named) PC, in the background"""
    names = [n for _nid, n in glia_names() if not pcs or n in [str(x).upper() for x in pcs]]
    def go(n):
        try: glia_probe(n)
        finally: tc_probe_tools(n)
    for n in names: _bh_thread(go, n)
    return {'note': 'checking %d PC%s now (about a minute)' % (len(names), '' if len(names) == 1 else 's'), 'pcs': names}


def tc_state():
    ok, why = tc_wl_ok()
    with GL['lock']: mine = [j for j in GL['jobs'].values() if j.get('kind') in TC_KINDS]
    jobs = []
    for j in sorted(mine, key=lambda j: -j['created'])[:15]:
        s, c = glia_job_status(j['id'])
        jobs.append({'id': j['id'], 'kind': j['kind'], 'title': j['title'], 'status': s, 'counts': c, 'at': j['at'], 'out': j.get('out') or ''})
    return {'ok': True, 'ready': ok, 'why': why, 'pcs': tc_tools_state(), 'jobs': jobs, 'hub_ffprobe': bool(tc_hub_ffprobe()),
            'root': ROOT, 'share_inputs': tc_share_inputs(),
            'recipes': {k: (glia_recipes().get(v) or {}).get('params') for k, v in TC_TABS.items()}, 'tabs': TC_TABS, 'at': now()}


def tc_wl_ok():
    miss = tc_runners_missing()
    if miss: return False, 'the converter files are missing from Tools\\Glia-Runners: %s (update Local-Brain)' % ', '.join(miss)
    names = glia_names()
    if not names: return False, 'no helper PCs (Neurons) are accepted yet'
    ff = [n for _i, n in names if 'ffmpeg' in glia_tools(n)]
    bl = [n for _i, n in names if 'blender' in glia_tools(n)]
    tex = [n for _i, n in names if tc_tex_can(n, 'all')]
    if not ff and not bl and not tex:
        return False, 'no PC has ffmpeg, Blender or a texture converter yet: Jobs page > Check PCs\' tools (and Check texture tools), then Install ffmpeg on a PC'
    parts = []
    if ff: parts.append('videos / WebP on %s (ffmpeg)' % ', '.join(ff))
    else: parts.append('no PC has ffmpeg (videos need it)')
    if bl: parts.append('3D LODs on %s (Blender)' % ', '.join(bl))
    else: parts.append('no PC has Blender (3D LODs need it)')
    parts.append('textures on %s' % ', '.join(tex) if tex else 'texture tools: press Check texture tools')
    return True, '; '.join(parts)


def tc_parse_goal(goal):
    """a plain goal ('convert C:\\LocalAI\\x\\clip.mov to h265 720p', 'LODs of ...\\tree.glb', 'ktx2 for C:\\LocalAI\\Assets\\Tex')
    -> a tc_build request. The path is the longest piece starting at a drive letter that exists."""
    g = str(goal or '')
    def norm(c):                       # N:\ = the cluster share (like Glia's file check); only the root and the share's inputs count
        c = c.strip().strip('"').rstrip('.')
        if re.match(r'^[Nn]:[\\/]', c): c = glia_share_root() + '\\' + c[3:]
        full = os.path.abspath(c)
        if not (inside(full, ROOT) or inside(full, tc_share_inputs())) or not tc_name_ok(full): return ''
        return full if os.path.exists(full) else ''
    paths = [x for x in (norm(m.group(1)) for m in re.finditer(r'"((?:[A-Za-z]:|\\\\)[^"]+)"', g)) if x]
    if not paths:
        for m in re.finditer(r'[A-Za-z]:\\|\\\\', g):
            rest = g[m.start():]
            cuts = [i for i, ch in enumerate(rest) if ch in ' \t,;'] + [len(rest)]
            hit = ''
            for c in cuts: hit = norm(rest[:c]) or hit
            if hit: paths.append(hit)
    if not paths: raise RuntimeError('say which file or folder to convert (a full path %s)' % tc_where('video'))
    low = g.lower()
    p0 = paths[0]; ext = os.path.splitext(p0)[1].lower()
    if os.path.isdir(p0):
        if not inside(p0, ROOT): raise RuntimeError('a folder of pictures or models must be %s' % tc_where('textures'))
        names = [n.lower() for n in os.listdir(p0)]
        tab = 'lods' if ('lod' in low or not any(n.endswith(TC_IMAGE_EXT) for n in names)) and any(n.endswith(TC_MESH_EXT) for n in names) else 'textures'
    elif ext in TC_VIDEO_EXT: tab = 'video'
    elif ext in TC_MESH_EXT: tab = 'lods'
    elif ext in TC_IMAGE_EXT: tab = 'textures'
    else: raise RuntimeError('%s: not a video, picture or model this can convert' % os.path.basename(p0))
    o = {}
    if tab == 'video':
        o['codec'] = 'av1' if 'av1' in low else 'h265' if re.search(r'h\.?265|hevc|x265', low) else 'h264'
        m = re.search(r'\b(2160|1440|1080|720|480)p?\b', low)
        if m: o['height'] = m.group(1)
        if re.search(r'no (sound|audio)|mute|silent', low): o['audio'] = 'none'
        if 'mkv' in low: o['container'] = 'mkv'
        n = max(2, min(8, len([1 for _i, nm in glia_names() if 'ffmpeg' in glia_tools(nm)]) * 2))
        o['parts'] = n
        return {'tab': tab, 'file': p0, 'options': o}
    if tab == 'textures':
        o['format'] = 'all' if re.search(r'\ball formats\b|\bevery format', low) else 'bc7' if re.search(r'bc7|dds', low) else 'webp' if 'webp' in low else 'ktx2'
        if re.search(r'normal|roughness|data map', low): o['color'] = 'data'
    return {'tab': tab, 'files': paths, 'options': o}


def tc_wl_start(goal, by):
    r = tc_start(tc_parse_goal(goal), str(by or 'staff')[:20])
    return {'id': r['job'], 'text': r['text']}


workload_add({'id': 'transcode', 'name': 'Media Converter', 'kind': 'transcode',
              'what': 'Converts videos (H.264 / H.265 / AV1, split over the PCs), compresses textures (KTX2 / BC7 / WebP) and makes 3D LODs with Blender.',
              'ok': tc_wl_ok, 'start': tc_wl_start, 'status': tc_job_status})


# ---------------------------------------------------------------- actions, routes, runner tool
def tc_action(b, by='page'):
    a = str(b.get('action') or 'state')
    if a == 'state': return tc_state()
    if a == 'tools':
        if b.get('refresh'): return dict(tc_refresh(b.get('pcs')), ok=True)
        ok, why = tc_wl_ok()
        return {'ok': True, 'ready': ok, 'why': why, 'pcs': tc_tools_state()}
    if a == 'plan': return dict(tc_plan(b), ok=True)
    if a == 'start':
        if b.get('goal') and not b.get('tab'): return dict(tc_wl_start(b['goal'], by), ok=True)
        return dict(tc_start(b, by), ok=True)
    if a == 'status': return dict(tc_job_status(b.get('job')), ok=True)
    if a == 'browse': return dict(tc_browse(b.get('path'), str(b.get('tab') or 'video')), ok=True)
    raise RuntimeError('unknown transcode action: %s (tools, plan, start, status)' % a)


def _tc_get(h, q):
    """read only: which PCs have which tools, the recent convert jobs (no file names from disk)"""
    try: return tc_state()
    except Exception as e: return {'ok': False, 'error': str(e)[:300]}


def _tc_post(h, b):
    _f_bind(h, b, True)
    if str(b.get('action') or 'state') not in ('state', 'tools') or b.get('refresh'):
        if not is_owner(): return {'_status': 403, 'error': 'only the owner can convert files'}
    try: return tc_action(b, str(b.get('by') or 'page')[:20])
    except Exception as e: return {'ok': False, 'error': str(e)[:300]}


def _tc_runner(req):
    """Claude-Tasks: {"tool":"transcode","action":"tools|plan|start|status", ...} (start: tab + file(s) + options, or a goal)"""
    if str(req.get('action') or '') == 'browse': return {'ok': False, 'error': 'browse is for the page; give full paths instead'}
    try: return tc_action(req, str(req.get('by') or 'runner')[:20])
    except Exception as e: return {'ok': False, 'error': str(e)[:300]}


ext_route('GET', '/api/x/transcode', _tc_get)
ext_route('POST', '/api/x/transcode', _tc_post)
ext_route('GET', '/x/transcode.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_transcode.js')))
ext_page_script('/x/transcode.js')
ext_runner_tool('transcode', _tc_runner)
RUNNER_READ_ONLY['transcode'] = lambda r: str(r.get('action') or 'state') != 'start' and not r.get('refresh')

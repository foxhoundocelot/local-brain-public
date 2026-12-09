# Foliage recolour (Dec 8 2026): repaints trees, bushes and plants you already have (painted .glb files, e.g. from Tripo) in new
# colours - leaves one colour, wood / trunks another - with the shading kept. No credits, no GPU, no new models: it changes only the
# paint picture inside each .glb and saves a copy (the originals are never changed). Before/after pictures for every model.
# Wraps another chat's tool recolor.py (tools\, unchanged but for keeping see-through parts): greens (hue 55-200) -> the leaf colour, browns (0-55) -> the wood colour.
import os, re, glob, json, time, threading, subprocess, sys

PID = 'foliage-recolor'
PRESETS = [   # name, leaf hue, wood hue (degrees on the colour wheel)
    ('Autumn orange', 28, 25), ('Red maple', 5, 20), ('Golden', 48, 28), ('Pink blossom', 330, 15), ('Purple', 275, 30),
    ('Teal', 170, 25), ('Alien orange on blue wood', 28, 215), ('Frost blue', 195, 210)]
SET_RE = re.compile(r'^[A-Za-z0-9 _-]{1,40}$')


def setup(api):
    S = {'job': None, 'lock': threading.Lock(), 'libs': None}

    def root():
        c = api.cfg()
        if c.get('root'): return c['root']
        d = os.path.dirname(api.file('plugin.json'))
        for _ in range(4):
            d = os.path.dirname(d)
            if os.path.isdir(os.path.join(d, 'Panel')): return d
        return os.environ.get('LOCALAI_ROOT') or d

    def out_dir(): return api.cfg().get('out') or os.path.join(root(), 'Assets', 'Recolored')
    def _ok(py):
        try: return subprocess.run([py, '-c', 'import numpy, PIL'], capture_output=True, timeout=30, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).returncode == 0
        except Exception: return False

    def python():
        """the set Python, else the first one found that has numpy + Pillow (Local-Brain's own, the PATH one, a LocalAI-Tools venv)"""
        if api.cfg().get('python'): return api.cfg()['python']
        if S.get('py'): return S['py']
        import shutil as _sh
        venvs = []   # glob does not expand a ?: drive, so walk the letters
        for dl in 'CDEFGH':
            venvs += sorted(glob.glob(os.path.join(dl + ':' + os.sep, 'LocalAI-Tools', 'venv*', 'Scripts', 'python.exe')))
        cands = [sys.executable, _sh.which('python') or ''] + venvs
        S['py'] = next((c for c in cands if c and os.path.isfile(c) and _ok(c)), sys.executable)
        return S['py']

    def has_libs():
        if S['libs'] is None: S['libs'] = _ok(python())
        return S['libs']

    def folders():
        """folders under Assets that hold .glb files (where trees and bushes usually are first)"""
        base = api.cfg().get('model_root') or os.path.join(root(), 'Assets')
        out = []
        if os.path.isdir(base):
            for dp, dns, fs in os.walk(base):
                dns[:] = [d for d in dns if not d.startswith(('.', '_')) and os.path.join(dp, d) != out_dir()]
                n = len([f for f in fs if f.lower().endswith('.glb')])
                if n: out.append({'folder': dp, 'count': n, 'plants': bool(re.search(r'tree|bush|foliage|plant|flower|grass|hedge', dp, re.I))})
                if len(out) > 400: break
        out.sort(key=lambda x: (not x['plants'], x['folder'].lower()))
        return out[:200]

    def glbs(folder, pick=None):
        if not os.path.isdir(folder): raise ValueError('That folder does not exist.')
        fs = sorted(f for f in os.listdir(folder) if f.lower().endswith('.glb'))
        if pick: fs = [f for f in fs if f in set(pick)]
        return fs

    def run(cmd, log):
        """one model; a model that takes over 5 minutes fails alone, the batch goes on"""
        with open(log, 'a', encoding='utf-8', errors='replace') as lf:
            try: p = subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT, timeout=300, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0))
            except (subprocess.TimeoutExpired, OSError) as e: lf.write('\n%s: %r\n' % (os.path.basename(cmd[-4] if len(cmd) > 4 else cmd[-1]), e)); return -1
        return p.returncode

    def worker(J):
        log = os.path.join(J['out'], 'recolor-log.txt')
        try:
            os.makedirs(J['out'], exist_ok=True)
            for i, f in enumerate(J['files']):
                if J.get('stop'): break
                J['step'] = 'Repainting %s (%d of %d)' % (f, i + 1, len(J['files']))
                src = os.path.join(J['folder'], f); base = os.path.splitext(f)[0] + '_' + J['suffix']
                dst = os.path.join(J['out'], base + '.glb'); pic = os.path.join(J['out'], base + '_before_after.png')
                ok = run([python(), api.file(os.path.join('tools', 'recolor.py')), src, dst, str(J['leaf']), str(J['wood'])], log) == 0 and os.path.isfile(dst)
                if ok: run([python(), api.file(os.path.join('tools', 'swatch.py')), src, dst, pic], log)
                J['done'].append({'file': f, 'ok': ok, 'glb': dst if ok else '', 'pic': pic if ok and os.path.isfile(pic) else ''})
            J['state'] = 'done' if any(x['ok'] for x in J['done']) else 'failed'
            J['step'] = '%d of %d repainted' % (len([x for x in J['done'] if x['ok']]), len(J['files']))
            api.log('foliage recolour %s: %s' % (J['set'], J['step']))
        except Exception as e:
            J['state'] = 'failed'; J['step'] = str(e)[:300]
        J['ended'] = time.strftime('%H:%M:%S')

    def start(b):
        folder = str(b.get('folder') or '').strip().strip('"')
        files = glbs(folder, b.get('files') or None)
        if not files: raise ValueError('No .glb models in that folder (or none ticked).')
        try: leaf, wood = float(b.get('leaf')) % 360, float(b.get('wood')) % 360
        except (TypeError, ValueError): raise ValueError('Pick a leaf colour and a wood colour.')
        name = str(b.get('set') or 'recolour').strip()
        if not SET_RE.match(name): raise ValueError('Name: letters, numbers, spaces, - and _ only.')
        suffix = re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_')[:24] or 'recolour'
        if not has_libs(): raise ValueError('The Python running Local-Brain has no numpy / Pillow. Set a Python that has them in Settings below.')
        with S['lock']:
            if S['job'] and S['job']['state'] == 'running': raise ValueError('A recolour is running. Wait for it.')
            S['job'] = J = {'set': name, 'suffix': suffix, 'folder': folder, 'files': files, 'leaf': leaf, 'wood': wood, 'out': os.path.join(out_dir(), suffix),
                            'state': 'running', 'step': 'Starting', 'done': [], 'started': time.strftime('%H:%M:%S')}
        threading.Thread(target=worker, args=(J,), daemon=True, name='foliage recolour').start()
        return {'message': 'Repainting %d model%s as "%s".' % (len(files), '' if len(files) == 1 else 's', name)}

    def sets():
        out = []
        for d in sorted(glob.glob(os.path.join(out_dir(), '*')), key=os.path.getmtime, reverse=True)[:40]:
            if os.path.isdir(d):
                out.append({'name': os.path.basename(d), 'folder': d, 'models': len(glob.glob(os.path.join(d, '*.glb'))),
                            'pics': [os.path.basename(p) for p in sorted(glob.glob(os.path.join(d, '*_before_after.png')))[:12]]})
        return out

    def state(): return {'libs': has_libs(), 'out': out_dir(), 'presets': [{'name': n, 'leaf': l, 'wood': w} for n, l, w in PRESETS], 'job': S['job'], 'sets': sets()}

    def r_file(h, q):
        p = os.path.realpath(str(q.get('p') or '')); base = os.path.realpath(out_dir())
        if not p.startswith(base + os.sep) or not p.lower().endswith(('.png', '.txt', '.glb')) or not os.path.isfile(p): raise PermissionError('not a recolour file')
        return ('FILE', p)

    def r_post(h, b):
        a = str((b or {}).get('action') or '')
        if a == 'start': return start(b)
        if a == 'stop':
            if S['job'] and S['job']['state'] == 'running': S['job']['stop'] = True; return {'message': 'Stopping after this model.'}
            return {'message': 'Nothing is running.'}
        if a == 'settings':
            c = api.cfg()
            for k in ('python', 'out', 'model_root'):
                v = str(b.get(k) or '').strip().strip('"')
                if v: c[k] = v
                elif b.get(k) == '': c.pop(k, None)
            api.save_cfg(); S['libs'] = None; S.pop('py', None); return {'message': 'Saved.'}
        raise ValueError('unknown action')

    api.route('GET', '/api/p/%s/state' % PID, lambda h, q: state())
    api.route('GET', '/api/p/%s/folders' % PID, lambda h, q: {'folders': folders()})
    api.route('GET', '/api/p/%s/models' % PID, lambda h, q: {'files': glbs(str(q.get('folder') or ''))})
    api.route('GET', '/api/p/%s/file' % PID, r_file)
    api.route('POST', '/api/p/%s/do' % PID, r_post)
    api.runner_tool('recolor', lambda req: start(req) if (req or {}).get('action', 'start') == 'start' else state())
    api.agent_tool('recolor', {'fn': lambda a, t: start(a), 'changes': True,
                               'desc': 'Repaint every .glb in a folder (trees, bushes) with a new leaf and wood colour; saves copies, free, no credits.',
                               'args': {'folder': 'folder of .glb files', 'leaf': 'leaf hue 0-360', 'wood': 'wood hue 0-360', 'set': 'a short name for this colour set'}})
    api.agent_tool('state', {'fn': lambda a, t: state(), 'desc': 'Foliage recolour: colour presets, the job running now and the colour sets made.', 'args': {}})
    api.busy_check(lambda: ['repainting foliage'] if S['job'] and S['job']['state'] == 'running' else [])
    api.page_script('/p/%s/page.js' % PID)
    api.nav_page('recolor', 'Recolour plants')
    api._fr = {'start': start, 'state': state, 'job': lambda: S['job'], 'S': S}

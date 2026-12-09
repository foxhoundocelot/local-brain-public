# Voxel twin (Dec 8 2026): turns any painted 3D model (.glb / .fbx) into a voxel twin - a .vox for voxel games and MagicaVoxel,
# an .obj, and a before/after picture - with Blender on this hub. Free: no credits, no GPU (Blender runs on the CPU, no window).
# Wraps another chat's voxel tools of Dec 8 (tools\twin_sample.py in Blender, tools\twin_style.py = the locked fine style:
# sampled 128 cubes tall, halved to 64, 24 colours).
import os, re, glob, json, time, shutil, threading, subprocess, sys

PID = 'voxel-twin'
NAME_RE = re.compile(r'^[A-Za-z0-9_-]{1,40}$')
MODEL_EXT = ('.glb', '.gltf', '.fbx')


def setup(api):
    S = {'job': None, 'lock': threading.Lock(), 'pil': None}

    def root():
        c = api.cfg()
        if c.get('root'): return c['root']
        d = os.path.dirname(api.file('plugin.json'))
        for _ in range(4):
            d = os.path.dirname(d)
            if os.path.isdir(os.path.join(d, 'Panel')): return d
        return os.environ.get('LOCALAI_ROOT') or d

    def out_dir(): return api.cfg().get('out') or os.path.join(root(), 'Assets', 'VoxelTwins')
    def python(): return api.cfg().get('python') or sys.executable

    def blender():
        b = api.cfg().get('blender') or api.site('tools.blender', '')
        if b and os.path.isfile(b): return b
        found = sorted(glob.glob(r'C:\Program Files\Blender Foundation\Blender*\blender.exe')) + sorted(glob.glob(r'D:\*\Blender*\blender.exe'))
        return found[-1] if found else ''

    def has_pil():
        if S['pil'] is None:
            try: S['pil'] = subprocess.run([python(), '-c', 'import PIL'], capture_output=True, timeout=30, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).returncode == 0
            except Exception: S['pil'] = False
        return S['pil']

    def model_roots():
        r = api.cfg().get('model_folders') or [os.path.join(root(), 'Assets')]
        return [x for x in r if os.path.isdir(x)]

    def models():
        out = []
        for base in model_roots():
            for dp, dns, fs in os.walk(base):
                dns[:] = [d for d in dns if not d.startswith(('.', '_')) and d.lower() not in ('voxeltwins', 'old', 'backup')]
                for f in fs:
                    if f.lower().endswith(MODEL_EXT): out.append(os.path.join(dp, f))
                if len(out) > 600: break
        out.sort(key=lambda p: -os.path.getmtime(p))
        return out[:300]

    def twins():
        res = []
        for f in sorted(glob.glob(os.path.join(out_dir(), '*', '*_before_after.png')), key=os.path.getmtime, reverse=True)[:60]:
            d = os.path.dirname(f); n = os.path.basename(f)[:-len('_before_after.png')]
            res.append({'name': n, 'folder': d, 'vox': os.path.isfile(os.path.join(d, n + '_twin.vox')), 'when': time.strftime('%Y-%m-%d %H:%M', time.localtime(os.path.getmtime(f)))})
        return res

    def run_cmd(cmd, log, timeout):
        with open(log, 'a', encoding='utf-8', errors='replace') as lf:
            lf.write('\n> ' + ' '.join('"%s"' % c if ' ' in c else c for c in cmd) + '\n'); lf.flush()
            p = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0))
            try: p.wait(timeout=timeout)
            except subprocess.TimeoutExpired: p.kill(); return -9
        return p.returncode

    def board(args):
        cp = api.cfg().get('callosum') or os.path.join(root(), 'Tools', 'callosum.py')
        if not os.path.isfile(cp): return 0
        try: return subprocess.run([python(), cp] + args, capture_output=True, timeout=30, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).returncode
        except Exception: return 0

    def hub_board():
        """this PC's name on the Callosum board, the way the panel names it (site.json cluster.callosum_names, else the PC name)"""
        import socket
        pc = (socket.gethostname() or '').upper()
        names = {str(k).upper(): v for k, v in (api.site('cluster.callosum_names', None) or {}).items()}
        return names.get(pc) or re.sub(r'[^a-z0-9]', '', re.sub(r'^desktop-', '', pc.lower())) or 'hub'

    def worker(J):
        hold = api.cfg().get('board_part') or hub_board() + ':blender'
        try:
            if board(['claim', 'lb-voxeltwin', hold, '--doing', 'voxel twin %s' % J['name'], '--mins', '20']) == 2:
                J['note'] = 'Waiting: someone else is using %s.' % hold
                for _ in range(60):
                    time.sleep(30)
                    if board(['claim', 'lb-voxeltwin', hold, '--doing', 'voxel twin %s' % J['name'], '--mins', '20']) != 2: break
                else: raise RuntimeError('%s stayed busy for 30 minutes' % hold)
            d = J['folder']; os.makedirs(d, exist_ok=True); log = os.path.join(d, 'twin-log.txt')
            grid, front = os.path.join(d, J['name'] + '_grid.json'), os.path.join(d, J['name'] + '_front.png')
            J['step'] = 'Blender is cutting the model into cubes (1-3 minutes)'
            cmd = [blender(), '-b', '--factory-startup', '--python', api.file(os.path.join('tools', 'twin_sample.py')), '--', J['model'], grid, str(J['tall']), front]
            if J.get('texture'): cmd.append(J['texture'])
            if run_cmd(cmd, log, 900) != 0 or not os.path.isfile(grid):
                try: flat = 'ZeroDivisionError' in open(log, encoding='utf-8', errors='replace').read()
                except OSError: flat = False
                raise RuntimeError('This model is flat (no height), so it cannot become a voxel twin.' if flat else 'Blender could not cut it (see twin-log.txt)')
            J['step'] = 'Making the voxel twin'
            if run_cmd([python(), api.file(os.path.join('tools', 'twin_style.py')), grid, front, d, J['name'], str(J['colours']), '1' if J['halve'] else '0'], log, 300) != 0:
                try: why = [l for l in open(log, encoding='utf-8', errors='replace').read().splitlines() if l.startswith('TOO BIG')]
                except OSError: why = []
                raise RuntimeError(why[-1][8:] if why else 'the voxel step failed (see twin-log.txt)')
            os.remove(grid)
            J['state'] = 'done'; J['step'] = 'Done'
            api.log('voxel twin %s made in %s' % (J['name'], d))
        except Exception as e:
            J['state'] = 'failed'; J['step'] = str(e)[:300]; api.log('voxel twin %s failed: %s' % (J['name'], e))
        finally:
            board(['release', 'lb-voxeltwin'])
            J['ended'] = time.strftime('%H:%M:%S')

    def start(b):
        model = str(b.get('model') or '').strip().strip('"')
        if not model.lower().endswith(MODEL_EXT) or not os.path.isfile(model): raise ValueError('Pick a painted model file (.glb, .gltf or .fbx).')
        name = str(b.get('name') or os.path.splitext(os.path.basename(model))[0]).strip()
        name = re.sub(r'[^A-Za-z0-9_-]+', '_', name)[:40].strip('_') or 'model'
        tex = str(b.get('texture') or '').strip().strip('"')
        if tex and not (tex.lower().endswith(('.png', '.jpg', '.jpeg')) and os.path.isfile(tex)): raise ValueError('The paint picture must be a .png or .jpg file.')
        size = str(b.get('size') or 'fine')
        tall, halve = {'fine': (128, True), 'chunky': (64, True), 'retro': (32, True)}.get(size, (128, True))
        colours = max(4, min(64, int(b.get('colours') or 24)))
        if not blender(): raise ValueError('Blender is not installed on this PC (or set its path in the settings below).')
        if not has_pil(): raise ValueError('The Python that runs Local-Brain has no Pillow (picture library). Set a Python that has it in the settings below.')
        with S['lock']:
            if S['job'] and S['job']['state'] == 'running': raise ValueError('A twin is being made right now. Wait for it.')
            S['job'] = J = {'name': name, 'model': model, 'texture': tex, 'tall': tall, 'halve': halve, 'colours': colours, 'state': 'running',
                            'step': 'Starting', 'note': '', 'folder': os.path.join(out_dir(), name), 'started': time.strftime('%H:%M:%S')}
        threading.Thread(target=worker, args=(J,), daemon=True, name='voxel twin').start()
        return {'message': 'Making a voxel twin of %s.' % name}

    def state():
        return {'blender': blender(), 'pil': has_pil(), 'out': out_dir(), 'folders': model_roots(), 'job': S['job'], 'twins': twins()}

    def r_file(h, q):
        p = os.path.realpath(str(q.get('p') or ''))
        base = os.path.realpath(out_dir())
        if not p.startswith(base + os.sep) or not p.lower().endswith(('.png', '.vox', '.obj', '.mtl', '.txt')) or not os.path.isfile(p): raise PermissionError('not a voxel twin file')
        return ('FILE', p)

    def r_post(h, b):
        a = str((b or {}).get('action') or '')
        if a == 'start': return start(b)
        if a == 'settings':
            c = api.cfg()
            for k in ('blender', 'python', 'out'):
                v = str(b.get(k) or '').strip().strip('"')
                if v and k in ('blender', 'python') and not (os.path.basename(v).lower() == k + '.exe' and os.path.isfile(v)):
                    raise ValueError('%s: give the full path of %s.exe' % (k.title(), k))
                if v and k == 'out':
                    v = os.path.realpath(v); r = os.path.realpath(root())
                    if not v.lower().startswith(r.lower() + os.sep): raise ValueError('The output folder must be inside %s.' % r)
                if v: c[k] = v
                elif k in c and b.get(k) == '': c.pop(k)
            api.save_cfg(); S['pil'] = None; return {'message': 'Saved.'}
        raise ValueError('unknown action')

    api.route('GET', '/api/p/%s/state' % PID, lambda h, q: state())
    api.route('GET', '/api/p/%s/models' % PID, lambda h, q: {'models': models()})
    api.route('GET', '/api/p/%s/file' % PID, r_file)
    api.route('POST', '/api/p/%s/do' % PID, r_post)
    api.runner_tool('make', lambda req: start(req) if (req or {}).get('action', 'start') == 'start' else state())
    api.agent_tool('make', {'fn': lambda a, t: start(a), 'changes': True, 'desc': 'Make a voxel twin (.vox + .obj) of a painted model file with Blender on the hub. Free.',
                            'args': {'model': 'full path of the .glb / .fbx', 'name': 'short name', 'size': 'fine, chunky or retro'}})
    api.agent_tool('state', {'fn': lambda a, t: state(), 'desc': 'Voxel twin: the job running now and the twins made so far.', 'args': {}})
    api.busy_check(lambda: ['making a voxel twin'] if S['job'] and S['job']['state'] == 'running' else [])
    api.page_script('/p/%s/page.js' % PID)
    api.nav_page('voxeltwin', 'Voxel twin')
    api._vt = {'start': start, 'state': state, 'job': lambda: S['job'], 'S': S}

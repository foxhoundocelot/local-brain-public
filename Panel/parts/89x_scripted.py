# 89x_scripted.py - SCRIPTED PROPS, the hard-surface track (Nov 20, Claude)
# Boxy props (lockers, crates, pallets, dispensers, benches) come out of image-to-3D soft and melted, with the front design
# ghosted onto the back. They are built instead by a Blender script in Tools\scripted\<name>.py (real boxes, square corners,
# flat cartoon colours, AO baked), which writes <out>\<NAME>_game.glb/.fbx/_albedo.png + preview_0..3.png.
# Runner: {"tool":"scripted","script":"rprop_storage_locker"} (optional "args": ["1.8"], "set": "RutherfordProps")
#   -> C:\LocalAI\Assets\<set>\<script without _vN>\ + previews copied to Claude-Tasks\out\scripted_<script>\
# Runs Blender on this PC's CPU only (the scripts bake and preview with Cycles on the CPU - nothing on the GPUs).
SCRIPTED_DIR = J(TOOLS, 'scripted')


def _scripted_runner(req):
    name = re.sub(r'[^A-Za-z0-9_-]', '', str(req.get('script') or ''))
    path = J(SCRIPTED_DIR, name + '.py')
    if not name or not os.path.isfile(path): raise RuntimeError('No script Tools\\scripted\\%s.py' % name)
    st = re.sub(r'[^A-Za-z0-9_ -]', '', str(req.get('set') or 'RutherfordProps')) or 'RutherfordProps'
    out = J(ROOT, 'Assets', st, name + '_v3' if not re.search(r'_v\d+$', name) else name)
    os.makedirs(out, exist_ok=True)
    args = safe_args([str(a) for a in (req.get('args') or [])])
    b = find_blender()
    if not b: raise RuntimeError('Blender was not found.')
    t0 = time.time()
    code, txt = run_logged([b, '-b', '--factory-startup', '--python-exit-code', '1', '--python', path, '--', out] + args, SCRIPTED_DIR, 1800)
    lines = [l for l in txt.splitlines() if l.startswith('scripted:') or 'Error' in l or 'Traceback' in l]
    chk = J(ROOT, 'Claude-Tasks', 'out', 'scripted_' + name); os.makedirs(chk, exist_ok=True)
    for f in glob.glob(J(out, 'preview_*.png')): shutil.copyfile(f, J(chk, os.path.basename(f)))
    plog('scripted prop %s: %s in %d s (%s)' % (name, 'built' if code == 0 else 'FAILED', time.time() - t0, ' | '.join(lines[-3:])[:200]))
    return {'ok': code == 0, 'out': out, 'check': chk, 'lines': lines[-20:], 'tail': '' if code == 0 else txt[-2000:]}


ext_runner_tool('scripted', _scripted_runner)

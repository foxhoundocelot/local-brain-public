# 89y_relief.py - the SHAPE METHOD for painted walls and box props (Nov 25, code chat; Handoff\WORKORDER-code-chat-relief-in-localbrain.md)
# Depth comes from named shapes at fixed depths read off the painting (Fable's relief_redo.py / prop_shapes.py, spec
# Handoff\SPEC-building-depthmaps-v1.md) instead of a depth-map picture. The work is done by Tools\relief_run.py in its own venv.
# Runner:
#   {"tool":"relief","skin":"town_hall","side":"front"}           side = front/back/left/right/all; "patch": true = windows only;
#        -> Assets\Code\town_art\new\art_<skin>_<side>.json + .recipe.json + .overlay.jpg   "force": true = allow a shop-like name
#   {"tool":"propshapes","recipe":"<path>\prop_<name>.recipe.json"}    optional "atlas"; -> Assets\Code\prop_art\new\prop_<name>.json
#   {"tool":"relief","action":"install","skin":"town_hall","side":"all"}   new\ -> live, the live file kept as .bak
#        a face Fable's relief_check.py failed is refused unless "force": true (every build is checked; see <base>.sheet.jpg)
#   {"tool":"propshapes","action":"install","name":"cash_wrap"}
# Nothing is written over a live file without "install".
# CPU only, a few seconds per face.
RELIEF_PY = site('relief.python', r'D:\LocalAI-Tools\venv-relief\Scripts\python.exe')
RELIEF_RUN = J(TOOLS, 'relief_run.py')


def _relief_call(args):
    if not os.path.isfile(RELIEF_PY): raise RuntimeError('The relief Python is missing: %s (see the top of Tools\\relief_run.py)' % RELIEF_PY)
    t0 = time.time()
    code, txt = run_logged([RELIEF_PY, RELIEF_RUN] + args, TOOLS, 900)
    res = None
    for line in reversed(txt.strip().splitlines()):
        try: res = json.loads(line); break
        except ValueError: continue
    if not isinstance(res, dict): res = {'ok': False, 'error': 'relief_run.py gave no answer', 'tail': txt[-2000:]}
    res.setdefault('ok', code == 0)
    plog('relief %s: %s in %d s' % (' '.join(args[:3]), 'ok' if res.get('ok') else 'FAILED: %s' % str(res.get('error'))[:150], time.time() - t0))
    return res


def _relief_runner(req):
    skin = re.sub(r'[^A-Za-z0-9_-]', '', str(req.get('skin') or ''))
    side = str(req.get('side') or 'all').lower()
    if not skin: raise RuntimeError('Give "skin" (art_<skin>_<side> in Assets\\Code\\town_art).')
    if req.get('action') == 'install': return _relief_call(['install', 'relief', skin, side] + (['--force'] if req.get('force') else []))
    return _relief_call(['relief', skin, side] + (['--patch'] if req.get('patch') else []) + (['--force'] if req.get('force') else []))


def _propshapes_runner(req):
    if req.get('action') == 'install':
        name = re.sub(r'[^A-Za-z0-9_-]', '', str(req.get('name') or ''))
        if not name: raise RuntimeError('Give "name" (prop_<name>.json).')
        return _relief_call(['install', 'propshapes', name])
    args = safe_args([str(req.get('recipe') or '')] + ([str(req['atlas'])] if req.get('atlas') else []))
    return _relief_call(['propshapes'] + args)


ext_runner_tool('relief', _relief_runner)
ext_runner_tool('propshapes', _propshapes_runner)

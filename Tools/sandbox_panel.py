# sandbox_panel.py - runs a Local-Brain panel from a code folder in a sandbox: its own data folder (LOCALAI_ROOT), demo mode
# (stand-in seats and jobs, no model, no GPU, no cluster PC), its own port. The live panel, its data and the cluster are not touched.
#   python sandbox_panel.py [solo|home|studio] [--port 8391] [--panel <Panel folder>] [--root D:\LB-Sandbox]
# The data folder is <root>\<style>; its site.json gets the style and first_run_done the first time.
import os, sys, json, subprocess
HERE = os.path.dirname(os.path.abspath(__file__))
args = [a for a in sys.argv[1:] if not a.startswith('--')]
def opt(n, d):
    return sys.argv[sys.argv.index(n) + 1] if n in sys.argv and sys.argv.index(n) + 1 < len(sys.argv) else d
STYLE = args[0] if args else 'solo'
if STYLE not in ('solo', 'home', 'studio'): sys.exit('style: solo, home or studio')
PORT = int(opt('--port', {'solo': 8391, 'home': 8392, 'studio': 8393}[STYLE]))
PANEL = os.path.abspath(opt('--panel', os.path.join(HERE, '..', 'Panel')))
ROOT = os.path.join(opt('--root', r'D:\LB-Sandbox'), STYLE)
def _inside(p, top):
    p, top = os.path.normcase(os.path.abspath(p)), os.path.normcase(os.path.abspath(top))
    try: return os.path.commonpath([p, top]) == top
    except ValueError: return False                    # different drives
for _top in (r'C:\LocalAI', os.path.join(HERE, '..')):
    if _inside(ROOT, _top): sys.exit('refusing: %s is inside a Local-Brain folder (%s); a sandbox lives elsewhere, e.g. D:\\LB-Sandbox' % (ROOT, _top))
for d in ('Panel', 'Neuron/Neuron', 'Old/settings', 'Keys', 'Brain'): os.makedirs(os.path.join(ROOT, d), exist_ok=True)
sp = os.path.join(ROOT, 'Panel', 'site.json')
if not os.path.isfile(sp):
    json.dump({'version': 1, 'first_run_done': True, 'install': {'profile': STYLE}, 'owner': {'name': 'Tester', 'account': 'Tester'},
               'hub': {'name': 'Sandbox PC'}}, open(sp, 'w', encoding='utf-8'), indent=1)
env = dict(os.environ, LOCALAI_ROOT=ROOT)
print('Sandbox Local-Brain (%s) on http://127.0.0.1:%d  code: %s  data: %s' % (STYLE, PORT, PANEL, ROOT), flush=True)
sys.exit(subprocess.call([sys.executable, os.path.join(PANEL, 'panel.py'), '--demo', '--port', str(PORT)], env=env, cwd=PANEL))

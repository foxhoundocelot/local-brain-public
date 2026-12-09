# Dec 9: other apps' background helpers (Adobe Creative Cloud's node.exe js/main.js, any node.exe inside an app folder under
# Program Files) are always-on services, never hub work, so they cannot hold the update gate. A Node.js install's node.exe
# running a script, and Python scripts, are still jobs. Run: python Tools/tests/activity/t_app_helpers.py
import os, sys, importlib.util as u
HERE = os.path.dirname(os.path.abspath(__file__)); B = chr(92)
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
def w(p): return p.replace('/', B)
for f in ('Tools/activity.py', 'Neuron/Neuron/activity.py'):
    s = u.spec_from_file_location('a', os.path.join(HERE, '..', '..', '..', f)); m = u.module_from_spec(s); s.loader.exec_module(m)
    d = lambda n, c, e: m.describe(n, w(c), (), w(e))
    adobe = d('node.exe', '"C:/Program Files/Adobe/Adobe Creative Cloud Experience/libs/node.exe" "C:/Program Files/Adobe/Adobe Creative Cloud Experience/js/main.js"',
              'C:/Program Files/Adobe/Adobe Creative Cloud Experience/libs/node.exe')
    ok(f + ': Adobe CC helper is a service', adobe['role'] == 'service' and 'Adobe' in adobe['label'], adobe)
    app = d('node.exe', '"C:/Program Files (x86)/Vendor/bin/node.exe" helper.js', 'C:/Program Files (x86)/Vendor/bin/node.exe')
    ok(f + ': node.exe inside an app folder is a service', app['role'] == 'service', app)
    real = d('node.exe', '"C:/Program Files/nodejs/node.exe" C:/work/build.js', 'C:/Program Files/nodejs/node.exe')
    ok(f + ': a Node.js script is still a job', real['role'] == 'job', real)
    py = d('python.exe', 'python C:/LocalAI/Tools/am5seq.py', 'C:/Program Files/Python311/python.exe')
    ok(f + ': a Python script is still a job', py['role'] == 'job', py)
    v = m.view([{'pid': 20900, 'ppid': 20888, 'name': 'node.exe', 'cmd': w(adobe and '"C:/Program Files/Adobe/Adobe Creative Cloud Experience/libs/node.exe" "C:/Program Files/Adobe/Adobe Creative Cloud Experience/js/main.js"'),
                 'exe': w('C:/Program Files/Adobe/Adobe Creative Cloud Experience/libs/node.exe'), 'start': 0, 'seen': 0}], now=10 ** 6)
    ok(f + ': view() puts it on the always-on line, no jobs', not v['jobs'] and any('Adobe' in x for x in v['services']), v)
print('%d/%d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)

# Video checker preview (Panel\parts\94p_vidpeek.py), Dec 8, kiosk 2.7.44. Worktree code, temp folders, no hub needed.
# python t_vidpeek.py
import os, sys, base64, io, time, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.environ.get('LB_WT', os.path.abspath(os.path.join(HERE, '..', '..', '..')))
sys.path.insert(0, os.path.join(WT, 'Tools', 'tests', 'stack-fixes'))
import lbtest
lbtest.PANEL = os.path.join(WT, 'Panel')
from PIL import Image
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
ns = lbtest.load()
VP, ACT = ns['VP'], ns['ACT']
def fresh(): VP.update(at=0.0, hit=None)

# ---- the folder argument
f = ns['vp_folder']
ok('folder after the script', f(r'python C:\x\kc_video_check.py C:\runs\kz50 --no-gemini') == r'C:\runs\kz50')
ok('flags with values are skipped', f(r'python -u "C:\a b\kc_video_check.py" --vision local --vision-url http://x:8080/v1 "D:\runs\my run" --grid 8x6') == r'D:\runs\my run')
ok('no folder = empty', f(r'python kc_video_check.py --no-gemini') == '' and f('python other.py C:\\x') == '')

# ---- a fake recording: 60 s at 10 pictures a second
tmp = tempfile.mkdtemp(prefix='lb_vp_'); run = os.path.join(tmp, 'kz99'); vd = os.path.join(run, 'video'); os.makedirs(os.path.join(vd, 'frames')); os.makedirs(os.path.join(vd, 'clips'))
with open(os.path.join(vd, 'frames.csv'), 'w', newline='') as fh:
    fh.write('frame,real,worst_dt\n')
    for n in range(600):
        fh.write('%d,%.2f,0.1\n' % (n, 100 + n / 10))
for n in range(0, 600, 10):          # only every 10th picture saved: the part must use the one next to it
    Image.new('RGB', (1280, 720), (n % 255, 80, 160)).save(os.path.join(vd, 'frames', 'f_%06d.jpg' % n), quality=85)

ACT['procs'] = []; fresh()
ok('no checker running: nothing in the poll', ns['vp_info']() is None)
ok('  ...and the picture op says off', ns['vp_frame']({}) == {'off': True})
ACT['procs'] = [{'pid': 9, 'name': 'python.exe', 'since': time.time() - 30, 'cmd': 'python kc_video_check.py relative\\folder'}]; fresh()
ok('a relative folder is not guessed', ns['vp_info']() is None)
ACT['procs'] = [{'pid': 10, 'name': 'python.exe', 'since': time.time() - 30, 'cmd': 'python C:\\LocalAI\\Tools\\Unity\\Helpers\\KCVideo\\kc_video_check.py "%s" --no-gemini' % run}]; fresh()
i = ns['vp_info']()
ok('a running checker is seen: name of its run, the local-checks step', i and i['name'] == 'kz99' and i['step'] == 'local checks' and i['len'] == '0:59', i)
r = ns['vp_frame']({'size': 360})
im = Image.open(io.BytesIO(base64.b64decode(r.get('data', '')))) if r.get('data') else None
ok('the picture comes made small (max 360 px), as a JPEG', im is not None and max(im.size) <= 360 and r['type'] == 'image/jpeg', im and im.size)
ok('  size is capped at 480 even when more is asked', max(Image.open(io.BytesIO(base64.b64decode(ns['vp_frame']({'size': 5000})['data']))).size) <= 480)
open(os.path.join(vd, 'clips', 'clip_002_0030s.mp4'), 'wb').close()
fresh(); i = ns['vp_info']()
ok('a clip being checked: "checking from 0:30" and the moment shown is inside that clip', i['step'] == 'checking from 0:30' and 30 <= int(i['at'].split(':')[1]) + 60 * int(i['at'].split(':')[0]) <= 60, i)
time.sleep(0.05); open(os.path.join(vd, 'clips', 'slow_00_0012s_x4.mp4'), 'wb').close()
fresh(); i = ns['vp_info']()
ok('a slow-motion clip: "slow motion at 0:12", within its 6 s', i['step'] == 'slow motion at 0:12' and 12 <= int(i['at'].split(':')[1]) <= 18, i)
t1 = ns['vp_now'](vd, 59.9, now=time.time()); t2 = ns['vp_now'](vd, 59.9, now=time.time() + 2)
ok('the window moves on between two asks (slow playback)', t2[0] != t1[0], (t1, t2))
VP['at'] = time.time(); ACT['procs'] = []
ok('the process list is read at most every 5 s', ns['vp_info']() is not None)
fresh(); ok('  ...then the checker is gone: off', ns['vp_info']() is None)

# ---- the door
ok("'vidpeek' is a panel op (view-only boards may use it)", 'vidpeek' in ns['PANEL_OPS'])
ACT['procs'] = [{'pid': 10, 'name': 'python.exe', 'since': time.time(), 'cmd': 'python kc_video_check.py "%s"' % run}]; fresh()
ok('phone_op vidpeek answers with a picture', 'data' in ns['phone_op']('dev', 'vidpeek', {'size': 200}))
pp = ns['panel_poll']('dev', {})
ok('every panel poll says whether a checker runs', pp.get('vidpeek', {}).get('name') == 'kz99', pp.get('vidpeek'))
ok('  ...and still carries Needs You', 'needs_you' in pp)
os.remove(os.path.join(vd, 'frames.csv')); fresh()
ok('frames.csv gone (folder cleaned): off, no error', ns['vp_info']() is None and ns['vp_frame']({}) == {'off': True})
print('\n%d/%d pass' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)

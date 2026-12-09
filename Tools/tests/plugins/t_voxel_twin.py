# t_voxel_twin.py - the Voxel twin plug-in (Panel\plugins\voxel-twin): a fake Blender (writes a cube grid like twin_sample.py does)
# feeds the real tools\twin_style.py; checks the .vox / .obj / picture, the routes, the refusals and the file route's fence.
import os, sys, json, time, tempfile, struct
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from fakeapi import load_plugin, Checker
check = Checker()
PLUG = os.path.join(HERE, '..', '..', '..', 'Panel', 'plugins', 'voxel-twin')

root = tempfile.mkdtemp(prefix='vt_')
os.makedirs(os.path.join(root, 'Panel')); os.makedirs(os.path.join(root, 'Assets', 'Buddies')); os.makedirs(os.path.join(root, 'Tools'))
model = os.path.join(root, 'Assets', 'Buddies', 'bandy.glb'); open(model, 'wb').write(b'glTF')
fake = os.path.join(root, 'fake_blender.py')
open(fake, 'w').write(r'''
import sys, json
from PIL import Image
a = sys.argv[sys.argv.index('--') + 1:]
src, dst, N = a[0], a[1], int(a[2])
vox = []
for x in range(N // 2):
    for y in range(N):
        for z in range(N // 4):
            if (x - N // 4) ** 2 + (z - N // 8) ** 2 < (N // 5) ** 2: vox.append([x, y, z, 200 if y > N // 2 else 40, 120, (x * 7) % 255])
json.dump({'size': [N // 2, N, N // 4], 'vox': vox}, open(dst, 'w'))
if len(a) > 3: Image.new('RGBA', (400, 400), (90, 160, 90, 255)).save(a[3])
print('fake blender', src, len(vox))
''')
blender = os.path.join(root, 'blender.cmd')
open(blender, 'w').write('@"%s" "%s" %%*\n' % (sys.executable, fake))
open(os.path.join(root, 'Tools', 'callosum.py'), 'w').write('import sys, os\nopen(os.path.join(os.path.dirname(__file__), "board.log"), "a").write(" ".join(sys.argv[1:]) + "\\n")\n')

api, meta, ns = load_plugin(PLUG, cfg={'root': root, 'blender': blender})
V = api._vt
print('== setup')
check('public api 2', meta['public'] is True and meta['api'] == 2)
check('routes, tools, tab, busy', all(('GET', '/api/p/voxel-twin/' + r) in api.routes for r in ('state', 'models', 'file')) and 'p_voxel-twin_make' in api.runner
      and 'p_voxel-twin_make' in api.agent and api.pages[0]['id'] == 'voxeltwin' and api.is_busy() == [])
st = api.call('GET', '/api/p/voxel-twin/state')
check('blender + pillow found', st['blender'] == blender and st['pil'] is True, st)
check('models listed from Assets', model in api.call('GET', '/api/p/voxel-twin/models')['models'])

print('== refusals')
for b, why in (({'model': os.path.join(root, 'x.txt')}, 'not a model'), ({'model': os.path.join(root, 'none.glb')}, 'missing file'),
               ({'model': model, 'texture': os.path.join(root, 'x.exe')}, 'bad paint picture')):
    try: api.call('POST', '/api/p/voxel-twin/do', dict(b, action='start')); check(why + ' refused', False)
    except ValueError: check(why + ' refused', True)

print('== make one')
r = api.call('POST', '/api/p/voxel-twin/do', {'action': 'start', 'model': model, 'name': 'Bandy the bat!', 'size': 'chunky', 'colours': 12})
check('started', 'Bandy_the_bat' in r['message'], r)
check('busy while making', api.is_busy() == ['making a voxel twin'])
try: api.call('POST', '/api/p/voxel-twin/do', {'action': 'start', 'model': model}); check('a second one waits', False)
except ValueError: check('a second one waits', True)
t0 = time.time()
while V['job']()['state'] == 'running' and time.time() - t0 < 120: time.sleep(0.3)
J = V['job'](); d = J['folder']
check('done', J['state'] == 'done', (J, open(os.path.join(d, 'twin-log.txt')).read() if os.path.isfile(os.path.join(d, 'twin-log.txt')) else ''))
vox = os.path.join(d, 'Bandy_the_bat_twin.vox')
raw = open(vox, 'rb').read() if os.path.isfile(vox) else b''
check('.vox is MagicaVoxel format', raw[:4] == b'VOX ' and b'SIZE' in raw and b'XYZI' in raw and b'RGBA' in raw)
if raw:
    i = raw.index(b'SIZE'); w, dpt, h = struct.unpack('<III', raw[i + 12:i + 24])
    check('halved: 64 sampled -> 32 tall', h == 32, (w, dpt, h))
obj = open(os.path.join(d, 'Bandy_the_bat_twin.obj')).read() if os.path.isfile(os.path.join(d, 'Bandy_the_bat_twin.obj')) else ''
check('.obj + .mtl written', obj.startswith('# voxel twin') and 'mtllib Bandy_the_bat_twin.mtl' in obj and os.path.isfile(os.path.join(d, 'Bandy_the_bat_twin.mtl')))
mtl = open(os.path.join(d, 'Bandy_the_bat_twin.mtl')).read().count('newmtl')
check('colours kept to the asked number', 0 < mtl <= 12, mtl)
check('before/after picture', os.path.isfile(os.path.join(d, 'Bandy_the_bat_before_after.png')))
check('grid file cleaned up', not os.path.isfile(os.path.join(d, 'Bandy_the_bat_grid.json')))
check('booked and released the hub on the board', 'claim lb-voxeltwin' in open(os.path.join(root, 'Tools', 'board.log')).read() and 'release lb-voxeltwin' in open(os.path.join(root, 'Tools', 'board.log')).read())
check('listed in twins', any(t['name'] == 'Bandy_the_bat' for t in api.call('GET', '/api/p/voxel-twin/state')['twins']))

print('== file fence')
check('serves the picture', api.call('GET', '/api/p/voxel-twin/file', {'p': os.path.join(d, 'Bandy_the_bat_before_after.png')})[0] == 'FILE')
for bad in (model, os.path.join(root, 'Tools', 'callosum.py'), os.path.join(d, '..', '..', 'Buddies', 'bandy.glb')):
    try: api.call('GET', '/api/p/voxel-twin/file', {'p': bad}); check('refused ' + os.path.basename(bad), False)
    except PermissionError: check('refused ' + os.path.basename(bad), True)

print('== no blender')
api2, _, _ = load_plugin(PLUG, cfg={'root': root, 'blender': os.path.join(root, 'nope.exe')})
api2._vt['S']['pil'] = True
ns2 = api2._vt
import glob as _g
if not _g.glob(r'C:\Program Files\Blender Foundation\Blender*\blender.exe'):
    try: api2.call('POST', '/api/p/voxel-twin/do', {'action': 'start', 'model': model}); check('says Blender is missing', False)
    except ValueError as e: check('says Blender is missing', 'Blender' in str(e))
else: check('(Blender installed here: missing-Blender case skipped)', True)

print('== settings refusals, a model too wide for .vox')
for b, why in (({'action': 'settings', 'blender': os.path.join(root, 'notepad.exe')}, 'not blender.exe'),
               ({'action': 'settings', 'out': tempfile.gettempdir()}, 'output outside the LocalAI folder')):
    try: api.call('POST', '/api/p/voxel-twin/do', b); check('refused: ' + why, False)
    except ValueError: check('refused: ' + why, True)
wide = os.path.join(root, 'wide_grid.json')
json.dump({'size': [300, 4, 4], 'vox': [[x, 0, 0, 200, 50, 50] for x in range(300)]}, open(wide, 'w'))
import subprocess as _sp
r = _sp.run([sys.executable, os.path.join(PLUG, 'tools', 'twin_style.py'), wide, '-', os.path.join(root, 'wide_out'), 'wide', '8', '0'], capture_output=True, text=True)
check('too wide: a plain message, not a crash', r.returncode == 1 and 'TOO BIG' in r.stdout and 'Traceback' not in r.stderr, (r.stdout, r.stderr[-300:]))

print('== staff job')
j = json.load(open(os.path.join(HERE, '..', '..', '..', 'Panel', 'staff', 'jobs.d', 'voxel-twin.json'), encoding='utf-8'))
check('job shape + tools exist', j['jobs'][0]['dept'] == 'art' and all(t in api.agent or t == 'write_note' for t in j['jobs'][0]['tools']))
check.done('t_voxel_twin')

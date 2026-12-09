# t_foliage_recolor.py - the Foliage recolour plug-in (Panel\plugins\foliage-recolor): a tiny made-up tree .glb (green leaves, brown
# trunk in its paint picture) is repainted by the real tools\recolor.py; checks the copy, the colours, the before/after picture, that
# the original is untouched, the refusals and the file fence. Temp folders, fake api.
import os, sys, io, json, time, tempfile, hashlib
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from fakeapi import load_plugin, Checker
check = Checker()
PLUG = os.path.join(HERE, '..', '..', '..', 'Panel', 'plugins', 'foliage-recolor')
import struct
class recolor:     # the two .glb helpers of recolor.py, here so this test runs on a Python without numpy too
    @staticmethod
    def read_glb(p):
        f = open(p, 'rb').read(); n = struct.unpack('<I', f[12:16])[0]; j = json.loads(f[20:20 + n])
        o = 20 + n; bl = struct.unpack('<I', f[o:o + 4])[0]; return j, f[o + 8:o + 8 + bl]
    @staticmethod
    def write_glb(p, j, b):
        js = json.dumps(j, separators=(',', ':')).encode(); js += b' ' * ((4 - len(js) % 4) % 4); b += b'\0' * ((4 - len(b) % 4) % 4)
        out = struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(b)) + struct.pack('<II', len(js), 0x4E4F534A) + js + struct.pack('<II', len(b), 0x004E4942) + b
        open(p, 'wb').write(out)
from PIL import Image

root = tempfile.mkdtemp(prefix='fr_')
trees = os.path.join(root, 'Assets', 'Foliage', 'Trees'); os.makedirs(trees); os.makedirs(os.path.join(root, 'Panel'))
def make_tree(p):
    im = Image.new('RGB', (64, 64), (60, 150, 50)); px = im.load()
    for x in range(64):
        for y in range(40, 64): px[x, y] = (110, 70, 35)
    bio = io.BytesIO(); im.save(bio, 'PNG'); data = bio.getvalue()
    j = {'asset': {'version': '2.0'}, 'buffers': [{'byteLength': len(data)}], 'bufferViews': [{'buffer': 0, 'byteOffset': 0, 'byteLength': len(data)}],
         'images': [{'bufferView': 0, 'mimeType': 'image/png'}]}
    recolor.write_glb(p, j, data)
for n in ('oak.glb', 'birch.glb'): make_tree(os.path.join(trees, n))
open(os.path.join(trees, 'notes.txt'), 'w').write('x')
before = hashlib.md5(open(os.path.join(trees, 'oak.glb'), 'rb').read()).hexdigest()

api, meta, ns = load_plugin(PLUG, cfg={'root': root})
F = api._fr
print('== setup')
check('public api 2', meta['public'] is True and meta['api'] == 2)
check('routes, tools, tab, busy', all(('GET', '/api/p/foliage-recolor/' + r) in api.routes for r in ('state', 'folders', 'models', 'file'))
      and 'p_foliage-recolor_recolor' in api.runner and 'p_foliage-recolor_recolor' in api.agent and api.pages[0]['id'] == 'recolor' and api.is_busy() == [])
st = api.call('GET', '/api/p/foliage-recolor/state')
check('numpy + pillow found, presets', st['libs'] is True and len(st['presets']) >= 6)
fl = api.call('GET', '/api/p/foliage-recolor/folders')['folders']
check('tree folder found and marked as plants', fl and fl[0]['folder'] == trees and fl[0]['plants'] and fl[0]['count'] == 2, fl)
check('models in a folder (only .glb)', api.call('GET', '/api/p/foliage-recolor/models', {'folder': trees})['files'] == ['birch.glb', 'oak.glb'])

print('== refusals')
for b, why in (({'folder': os.path.join(root, 'nope'), 'leaf': 1, 'wood': 2}, 'missing folder'), ({'folder': trees, 'leaf': 'x', 'wood': 2}, 'bad colour'),
               ({'folder': trees, 'leaf': 1, 'wood': 2, 'set': '../evil'}, 'bad name'), ({'folder': trees, 'leaf': 1, 'wood': 2, 'files': ['zzz.glb']}, 'nothing ticked')):
    try: api.call('POST', '/api/p/foliage-recolor/do', dict(b, action='start')); check(why + ' refused', False)
    except ValueError: check(why + ' refused', True)

print('== repaint')
r = api.call('POST', '/api/p/foliage-recolor/do', {'action': 'start', 'folder': trees, 'files': ['oak.glb'], 'leaf': 330, 'wood': 215, 'set': 'Pink blossom'})
check('started', 'Repainting 1 model' in r['message'])
check('busy while running', api.is_busy() == ['repainting foliage'])
t0 = time.time()
while F['job']()['state'] == 'running' and time.time() - t0 < 60: time.sleep(0.2)
J = F['job']()
check('done', J['state'] == 'done' and J['done'][0]['ok'], J)
out = os.path.join(root, 'Assets', 'Recolored', 'pink_blossom', 'oak_pink_blossom.glb')
check('copy saved in the set folder', os.path.isfile(out))
if os.path.isfile(out):
    j, b = recolor.read_glb(out); v = j['bufferViews'][0]
    im = Image.open(io.BytesIO(b[v['byteOffset']: v['byteOffset'] + v['byteLength']])).convert('RGB')
    lr, lg, lb = im.getpixel((10, 10)); wr, wg, wb = im.getpixel((10, 60))
    check('leaves are pink now (red + blue over green)', lr > lg and lb > lg, (lr, lg, lb))
    check('wood is blue now', wb > wr, (wr, wg, wb))
check('original untouched', hashlib.md5(open(os.path.join(trees, 'oak.glb'), 'rb').read()).hexdigest() == before)
check('before/after picture', os.path.isfile(J['done'][0]['pic']))
check('set listed', any(s['name'] == 'pink_blossom' and s['models'] == 1 for s in api.call('GET', '/api/p/foliage-recolor/state')['sets']))

print('== a leaf card with see-through parts')
cards = os.path.join(root, 'Assets', 'Foliage', 'Cards'); os.makedirs(cards)
im = Image.new('RGBA', (32, 32), (60, 150, 50, 255)); px = im.load()
for x in range(32):
    for y in range(16): px[x, y] = (0, 0, 0, 0)
bio = io.BytesIO(); im.save(bio, 'PNG'); data = bio.getvalue()
recolor.write_glb(os.path.join(cards, 'card.glb'), {'asset': {'version': '2.0'}, 'buffers': [{'byteLength': len(data)}],
                  'bufferViews': [{'buffer': 0, 'byteOffset': 0, 'byteLength': len(data)}], 'images': [{'bufferView': 0, 'mimeType': 'image/png'}]}, data)
api.call('POST', '/api/p/foliage-recolor/do', {'action': 'start', 'folder': cards, 'leaf': 330, 'wood': 215, 'set': 'Card test'})
t0 = time.time()
while F['job']()['state'] == 'running' and time.time() - t0 < 60: time.sleep(0.2)
cj, cb = recolor.read_glb(os.path.join(root, 'Assets', 'Recolored', 'card_test', 'card_card_test.glb')); v = cj['bufferViews'][0]
ci = Image.open(io.BytesIO(cb[v['byteOffset']: v['byteOffset'] + v['byteLength']]))
check('see-through parts stay see-through, the rest is repainted', ci.mode == 'RGBA' and ci.getpixel((5, 5))[3] == 0 and ci.getpixel((5, 25))[3] == 255
      and ci.getpixel((5, 25))[0] > ci.getpixel((5, 25))[1], (ci.mode, ci.getpixel((5, 5)), ci.getpixel((5, 25))))

print('== file fence')
check('serves the picture', api.call('GET', '/api/p/foliage-recolor/file', {'p': J['done'][0]['pic']})[0] == 'FILE')
for bad in (os.path.join(trees, 'oak.glb'), os.path.join(root, 'Assets', 'Recolored', '..', 'Foliage', 'Trees', 'notes.txt')):
    try: api.call('GET', '/api/p/foliage-recolor/file', {'p': bad}); check('refused ' + os.path.basename(bad), False)
    except PermissionError: check('refused ' + os.path.basename(bad), True)

print('== staff job')
jj = json.load(open(os.path.join(HERE, '..', '..', '..', 'Panel', 'staff', 'jobs.d', 'foliage-recolor.json'), encoding='utf-8'))
check('job shape + tools exist', jj['jobs'][0]['dept'] == 'art' and all(t in api.agent or t == 'write_note' for t in jj['jobs'][0]['tools']))
check.done('t_foliage_recolor')

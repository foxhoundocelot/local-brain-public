# t_snake_rig.py - Dec 3 (snake-rig chat). Blender on the CPU, about 1 minute. Needs a stretched-out long creature .glb.
#   1. h3d_rig_creature.py with the name in rig_snake.txt -> the snake rig: 22 joints, clips Idle / Slither / Coil / CoiledIdle, .fbx too
#   2. the same model NOT listed -> the old long-creature rig, unchanged (5 joints or fewer, one clip)
#   3. h3d_rig_limbs.py with the name in rig_snake.txt -> exit code 3 (spine only), so the queue goes on to h3d_rig_creature.py
#   4. Slither really moves the tail sideways (the glb's Slither keys are not all zero)
# Run: python t_snake_rig.py [model.glb]   (default: the painted uncoiled bytewyrm in Transfers\mvpaint)
import glob, json, os, struct, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
TOOLS = os.path.join(ROOT, 'Tools')
BL = sorted(glob.glob(r'C:\Program Files\Blender Foundation\*\blender.exe'))[-1]
model = sys.argv[1] if len(sys.argv) > 1 else (sorted(glob.glob(r'C:\LocalAI\Transfers\mvpaint\bytewyrm_v5_*\out\bytewyrm_v5_mv.glb')) or [''])[-1]
ok = bad = 0
def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1; print('  ok   ' + name)
    else: bad += 1; print('  FAIL ' + name + ('  (' + str(extra)[:300] + ')' if extra != '' else ''))
def glb(path):
    b = open(path, 'rb').read(); n = struct.unpack('<I', b[12:16])[0]; return json.loads(b[20:20 + n])
def run(script, dst, lists):
    env = dict(os.environ, RIG_LISTS=lists)
    r = subprocess.run([BL, '-b', '--factory-startup', '--python-exit-code', '1', '--python', os.path.join(TOOLS, script), '--', model, dst, '0.7'],
                       capture_output=True, text=True, env=env, timeout=900)
    return r.returncode, r.stdout + r.stderr
if not os.path.isfile(model): print('no model to test with (%s)' % model); sys.exit(1)
print('model: ' + model)
td = tempfile.mkdtemp(prefix='snake_'); lists = os.path.join(td, 'lists'); os.makedirs(lists)
open(os.path.join(lists, 'rig_snake.txt'), 'w').write('# test\ntestwyrm\n')
print('== 1. listed -> snake rig')
code, out = run('h3d_rig_creature.py', os.path.join(td, 'a', 'testwyrm_rigged'), lists)
check('exit 0', code == 0, out[-500:])
check('says it hands over to the snake rig', 'snake rig (h3d_rig_snake.py)' in out)
g = os.path.join(td, 'a', 'testwyrm_rigged.glb')
if os.path.isfile(g):
    j = glb(g); anims = {a['name']: a for a in j.get('animations', [])}
    check('22 joints (Root, Head, 20 spine)', len(j['skins'][0]['joints']) == 22, len(j['skins'][0]['joints']))
    check('four clips', set(anims) == {'Idle', 'Slither', 'Coil', 'CoiledIdle'}, list(anims))
    check('.fbx written', os.path.getsize(os.path.join(td, 'a', 'testwyrm_rigged.fbx')) > 100000)
    print('== 4. Slither moves')
    sl = anims.get('Slither'); bv = open(g, 'rb').read(); n = struct.unpack('<I', bv[12:16])[0]; binoff = 20 + n + 8
    moved = 0
    for ch in (sl or {}).get('channels', []):
        acc = j['accessors'][sl['samplers'][ch['sampler']]['output']]; vw = j['bufferViews'][acc['bufferView']]
        if acc['type'] != 'VEC4': continue
        off = binoff + vw.get('byteOffset', 0) + acc.get('byteOffset', 0)
        q = struct.unpack('<%df' % (4 * acc['count']), bv[off:off + 16 * acc['count']])
        zs = q[2::4]; moved += (max(zs) - min(zs)) > 0.05
    check('at least 15 bones turn by more than ~6 degrees in Slither', moved >= 15, moved)
else: check('glb written', False, out[-500:])
print('== 2. not listed -> old rig')
open(os.path.join(lists, 'rig_snake.txt'), 'w').write('somethingelse\n')
code, out = run('h3d_rig_creature.py', os.path.join(td, 'b', 'testwyrm_rigged'), lists)
check('exit 0', code == 0, out[-500:])
g = os.path.join(td, 'b', 'testwyrm_rigged.glb')
if os.path.isfile(g):
    j = glb(g); check('old long rig: 5 joints or fewer, one clip', len(j['skins'][0]['joints']) <= 5 and len(j.get('animations', [])) == 1, (len(j['skins'][0]['joints']), len(j.get('animations', []))))
print('== 3. limb rig steps aside')
open(os.path.join(lists, 'rig_snake.txt'), 'w').write('testwyrm\n')
code, out = run('h3d_rig_limbs.py', os.path.join(td, 'c', 'testwyrm_rigged'), lists)
check('h3d_rig_limbs exits 3 (spine only)', code == 3, (code, out[-300:]))
print('\n%d ok, %d failed' % (ok, bad)); sys.exit(1 if bad else 0)

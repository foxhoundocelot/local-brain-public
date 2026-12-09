# glia-transcode (Dec 8): parts\94wc_transcode.py ("Convert files") on the real panel functions, temp folders, fake PCs, node_run faked.
# Recipes on the plugin runners load, the workload entry (ok / start / status), the runner tool, the checked request (paths, codecs,
# CRF, choices), the preview (commands = what the .ps1 runners build, which PCs can take it), video chunks + the join (pack hooks:
# chunk index / count / length, chunks from the pack or the share), textures grouped into parts and kept off PCs known to lack the
# tool, 3D LODs with the .mtl, the picker never lists secrets or leaves C:\LocalAI, owner-only changes, the staff job file.
# Run: python Tools\tests\transcode\t_transcode.py
import os, sys, json, time, zipfile, shutil, glob
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
J = os.path.join
REPO = os.path.abspath(J(HERE, '..', '..', '..'))
RUNNERS = J(REPO, 'Tools', 'Glia-Runners')


def prep(root):          # the plugin runners and the worker, where the hub looks for them (TOOLS = <root>\Tools)
    os.makedirs(J(root, 'Tools', 'Glia-Runners'), exist_ok=True)
    for f in glob.glob(J(RUNNERS, '*')):
        if os.path.basename(f).split('.')[0] in ('ffmpeg-chunk', 'ffmpeg-concat', 'texture-compress', 'mesh-lod'): shutil.copy(f, J(root, 'Tools', 'Glia-Runners'))
    shutil.copy(J(REPO, 'Tools', 'Glia-Worker.ps1'), J(root, 'Tools', 'Glia-Worker.ps1'))


ns = load(prepare=prep); root = ns['_ROOT']
ns['DEMO'] = False
CFG, GL, NODES, TC = ns['CFG'], ns['GL'], ns['NODES'], ns['TC']
CFG['nodes_on'] = True
CFG['glia_out'] = J(root, 'share', 'Glia'); os.makedirs(J(root, 'share'))
ns['_bh_thread'] = lambda fn, *a: fn(*a)
ns['_bh_my_ip'] = lambda peer: '10.0.0.1'
RUNS = []
def fake_run(who, script, timeout=120, wait=150): RUNS.append((who, script)); return {'ok': True, 'out': 'started: worker pid 1234'}
ns['node_run'] = fake_run

ok('part loaded: routes, runner tool, page script', ('GET', '/api/x/transcode') in ns['EXT']['routes'] and ('POST', '/api/x/transcode') in ns['EXT']['routes']
   and 'transcode' in ns['EXT']['runner'] and '/x/transcode.js' in ns['EXT']['scripts'] and os.path.isfile(J(ns['HERE'], 'ui', 'x_transcode.js')))
recs = ns['glia_recipes']()
ok('the three recipes load on the plugin runners', {'video-encode', 'texture-compress', 'mesh-lod'} <= set(recs) and not GL.get('recipe_error'), GL.get('recipe_error'))
ok('recipes: video needs ffmpeg + a join on ffmpeg-concat; LODs need Blender; textures need no Glia tool',
   recs['video-encode']['needs'] == ['ffmpeg'] and recs['video-encode']['join']['runner'] == 'ffmpeg-concat' and recs['mesh-lod']['needs'] == ['blender'] and recs['texture-compress']['needs'] == [])
ok('GLIA_TOOLS and the worker switch untouched', ns['GLIA_TOOLS'] == ('blender', 'ffmpeg', '7zip', 'fbuild', 'unity') and ns['GLIA_RUNNERS'] == ('test-hello', 'blender-script', 'blender-render', 'ffmpeg-stitch'))
ok('pack hooks registered for the four runners', all(r in ns['GLIA_PACK_HOOKS'] for r in ('ffmpeg-chunk', 'ffmpeg-concat', 'texture-compress', 'mesh-lod')))
w = ns['workload_get']('transcode')
ok('workload entry: id transcode, kind transcode, name Media Converter, start + status', w and w['kind'] == 'transcode' and w['name'] == 'Media Converter' and callable(w['start']) and callable(w['status']))
okv, why = w['ok']()
ok('ok(): no helper PCs -> not ready, says why', not okv and 'no helper PCs' in why, why)

# ---- fake PCs: A has ffmpeg + Blender, B has nothing, C has ffmpeg only
def beat(name): return {'name': name, 'id': name, 'neuron': '2.14', 'hw': {'cpu': 5, 'cpu_temp': 50, 'ram_total': 32, 'ram_used': 8, 'gpus': [], 'threads': 12}, 'roles': [], 'actions': []}
for i, n in enumerate(('PC-A', 'PC-B', 'PC-C')): NODES['n%d' % (i + 1)] = {'beat': beat(n), 't': time.time(), 'ip': '10.0.0.%d' % (i + 2)}
ns['nodes_saved'] = lambda: {k: {'approved': True} for k in ('n1', 'n2', 'n3')}
for n in ('PC-A', 'PC-B', 'PC-C'): GL['caps'][n] = {'state': 'ok', 'base': 'D:\\LocalAI-Glia', 'threads': 8, 'share': False}
okv, why = w['ok']()
ok('ok(): PCs but no ffmpeg / Blender -> not ready, plain hint', not okv and 'ffmpeg, Blender' in why, why)
GL['caps']['PC-A'].update(ffmpeg='D:\\LocalAI-Glia\\tools\\ffmpeg\\bin\\ffmpeg.exe', blender='C:\\Blender\\blender.exe', blenders=[{'path': 'C:\\Blender\\blender.exe', 'ver': '5.2.0'}])
GL['caps']['PC-C'].update(ffmpeg='C:\\ffmpeg\\bin\\ffmpeg.exe')
okv, why = w['ok']()
ok('ok(): ready, names the PCs with ffmpeg and Blender', okv and 'PC-A' in why and 'PC-C' in why and 'Blender' in why, why)

# ---- files
def mk(rel, data=b'x' * 64):
    p = J(root, *rel.split('/')); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, 'wb').write(data); return p
vid = mk('Assets/Clips/my clip.mov')
outside = J(os.path.dirname(root), 'tc_outside_test.mp4'); open(outside, 'wb').write(b'x')
def bad(req, word):
    try: ns['tc_build'](req); return False
    except RuntimeError as e: return word in str(e)
ok('video outside C:\\LocalAI refused', bad({'tab': 'video', 'file': outside}, 'inside C:\\LocalAI'))
ok('not a video refused', bad({'tab': 'video', 'file': mk('Assets/Clips/notes.txt')}, 'must be a'))
ok('CRF over 51 refused for H.264, allowed up to 63 for AV1', bad({'tab': 'video', 'file': vid, 'options': {'codec': 'h264', 'crf': 55}}, '0 to 51')
   and ns['tc_build']({'tab': 'video', 'file': vid, 'options': {'codec': 'av1', 'crf': 55}})['params']['crf'] == 55)
ok('chunks 0 refused', bad({'tab': 'video', 'file': vid, 'options': {'parts': 0}}, '1 to 60'))
ok('unknown tab refused', bad({'tab': 'audio'}, 'pick Video'))
j = ns['tc_build']({'tab': 'video', 'file': vid, 'options': {'codec': 'rm -rf', 'preset': 'x; del', 'height': '999'}})
ok('odd dropdown values fall back to safe defaults', j['params']['codec'] == 'h264' and j['params']['preset'] == 'medium' and j['params']['height'] == 'keep')
ok('no ffprobe on the hub -> duration 0 (each PC measures)', j['params']['duration_ms'] == 0 or ns['tc_hub_ffprobe']())

# ---- preview
TC['tools']['PC-C'] = {'state': 'ok', 'ffmpeg': 'C:\\ffmpeg\\bin\\ffmpeg.exe', 'enc': ['libx264', 'libwebp'], 'ffmpeg_webp': True}
p = ns['tc_plan']({'tab': 'video', 'file': vid, 'options': {'codec': 'h265', 'parts': 3, 'height': '720', 'crf': 26}, 'duration_ms': 9000})
cm = p['commands']
ok('preview: 3 chunk commands + the join', p['parts'] == 4 and [c['part'] for c in cm] == ['part01', 'part02', 'part03', 'video (join)'], [c['part'] for c in cm])
ok('preview: chunk 2 starts at 3 s for 3 s, H.265 CRF 26, 720p; the last chunk runs to the end', '-ss 3.000' in cm[1]['cmd'] and '-t 3.000' in cm[1]['cmd'] and 'libx265' in cm[1]['cmd']
   and '-crf 26' in cm[1]['cmd'] and 'min(720\\,ih)' in cm[1]['cmd'] and '-t ' not in cm[2]['cmd'], cm[1]['cmd'])
ok('preview: the join is concat + stream copy, hvc1 tag for H.265 in mp4', '-f concat' in cm[3]['cmd'] and '-c copy' in cm[3]['cmd'] and 'hvc1' in cm[3]['cmd'])
pcs = {x['name']: x for x in p['pcs']}
ok('preview: PC-A can take it now, PC-B has no ffmpeg, PC-C\'s ffmpeg has no H.265', pcs['PC-A']['state'] == 'now' and pcs['PC-B']['state'] == 'no' and 'ffmpeg' in pcs['PC-B']['why']
   and pcs['PC-C']['state'] == 'no' and 'H265' in pcs['PC-C']['why'], {k: (v['state'], v['why']) for k, v in pcs.items()})
ps1 = {n: open(J(RUNNERS, n + '.ps1'), encoding='utf-8').read() for n in ('ffmpeg-chunk', 'ffmpeg-concat', 'texture-compress', 'mesh-lod')}
flags = [f for f in cm[1]['cmd'].split() if f.startswith('-') and not f[1:].replace('.', '').isdigit()]
ok('every flag the preview shows is one the chunk runner uses', all("'%s'" % f in ps1['ffmpeg-chunk'] for f in flags), [f for f in flags if "'%s'" % f not in ps1['ffmpeg-chunk']])
ok('the join preview flags are the concat runner\'s', all("'%s'" % f in ps1['ffmpeg-concat'] for f in ('-f', '-safe', '-map', '-c', '-movflags', '-tag:v')))
p0 = ns['tc_plan']({'tab': 'video', 'file': vid, 'duration_ms': 0})
ok('preview without a length says each PC measures it', any('measures the length' in n for n in p0['notes']) and '<1/4 of the length>' in p0['commands'][0]['cmd'])
ok('the preview sends nothing', not GL['jobs'] and not RUNS)

# ---- start a video, dispatch, pack hooks
r = ns['_tc_runner']({'tool': 'transcode', 'action': 'start', 'tab': 'video', 'file': vid, 'options': {'parts': 2}, 'duration_ms': 4000})
jid = r.get('job')
ok('runner start: a Glia job with 2 chunks + the join', r.get('ok') and r.get('parts') == 3 and GL['jobs'][jid]['kind'] == 'video-encode', r)
st = ns['tc_job_status'](jid)
ok('status: queued, plain text', st['state'] == 'queued' and '0 of 3 parts' in st['text'], st)
RUNS.clear()
ns['glia_dispatch']()
parts = sorted([x for x in GL['parts'].values() if x['job'] == jid], key=lambda x: x['idx'])
ok('dispatch: the chunks go only to the PCs with ffmpeg (A, C); the join waits', sorted(x['pc'] for x in parts[:2]) == ['PC-A', 'PC-C'] and parts[2]['state'] == 'waiting',
   [(x['pc'], x['state']) for x in parts])
z = zipfile.ZipFile(parts[1]['pack']); jj = json.loads(z.read('job.json')); names = z.namelist(); z.close()
ok('chunk pack: the runner rides along, chunk index / count / length, the PC\'s ffmpeg', 'tools/runners/ffmpeg-chunk.ps1' in names and jj['chunk'] == {'index': 1, 'count': 2, 'duration_ms': 4000}
   and jj['ffmpeg'].endswith('ffmpeg.exe') and jj['files'][0]['key'] == 'video', jj.get('chunk'))
ok('the start script passes no command line from the job', all('ffmpeg -' not in s for _w, s in RUNS))
ok('Callosum: running chunks hold <pc>:glia + <pc>:cpu (Glia\'s own part holds)', any('cpu' in h for h in ns['cb_panel_holds']().get('lb-glia', ([], ''))[0]))
d = ns['glia_job_dir'](GL['jobs'][jid])
for x in parts[:2]:
    os.makedirs(J(d, x['name']), exist_ok=True); open(J(d, x['name'], 'chunk.mkv'), 'wb').write(x['name'].encode() * 20)
    ns['glia_finish'](x['id'], x['token'], True, 'ok')
ok('every chunk done -> the join is queued', parts[2]['state'] == 'queued')
ns['glia_dispatch']()
ok('the join goes to a PC with ffmpeg', parts[2]['state'] == 'running' and parts[2]['pc'] in ('PC-A', 'PC-C'), (parts[2]['state'], parts[2]['pc']))
z = zipfile.ZipFile(parts[2]['pack']); jj = json.loads(z.read('job.json')); names = z.namelist()
ok('join pack: the chunks in order (from the pack: the share is a local folder here), concat runner', [c['name'] for c in jj['chunks']] == ['part01', 'part02']
   and all(c['src'] == '' for c in jj['chunks']) and 'in/chunks/part01.mkv' in names and 'tools/runners/ffmpeg-concat.ps1' in names and z.read('in/chunks/part02.mkv').startswith(b'part02'))
z.close()
_jd = ns['glia_job_dir']; ns['glia_job_dir'] = lambda job: '\\\\SHAREPC\\Cluster\\Glia\\' + job['id']
jj2 = {}; ns['tc_hook_concat'](parts[2], dict(GL['jobs'][jid]), jj2, None, 'PC-A'); ns['glia_job_dir'] = _jd
ok('join on the share: each chunk read from N:\\Glia\\<job>\\partNN\\chunk.mkv', jj2['chunks'][0]['src'] == '\\\\SHAREPC\\Cluster\\Glia\\%s\\part01\\chunk.mkv' % jid, jj2.get('chunks'))
os.makedirs(J(d, 'video'), exist_ok=True); open(J(d, 'video', 'Convert_my_clip.mp4'), 'wb').write(b'v')
ns['glia_finish'](parts[2]['id'], parts[2]['token'], True, 'ok')
st = ns['tc_job_status'](jid)
ok('status done: lists the files, not the logs', st['state'] == 'done' and any(f.endswith('Convert_my_clip.mp4') for f in st['files']) and not any(f.endswith('_job.log') for f in st['files']), st)
ok('status of an unknown job: failed, plain words', ns['tc_job_status']('g-nope')['state'] == 'failed')

# ---- textures
for n in ('brick.png', 'Brick.JPG', 'moss.jpeg', 'my_api_key.png', 'readme.txt'): mk('Assets/Tex/' + n)
files = ns['tc_pick_files']('textures', [J(root, 'Assets', 'Tex')])
ok('a folder -> its pictures, never secret-looking names or other types', sorted(os.path.basename(f) for f in files) == ['Brick.JPG', 'brick.png', 'moss.jpeg'], files)
its = ns['tc_items']('textures', files)
ok('one picture per part, names unique (brick / Brick)', len(its) == 3 and len({i['name'].lower() for i in its}) == 3, [i['name'] for i in its])
many = ['p%03d.png' % i for i in range(130)]
for n in many: mk('Assets/Many/' + n)
its = ns['tc_items']('textures', ns['tc_pick_files']('textures', [J(root, 'Assets', 'Many')]))
ok('130 pictures -> at most 60 parts of up to 20', len(its) <= 60 and max(len(i['inputs']) for i in its) <= 20 and sum(len(i['inputs']) for i in its) == 130, len(its))
ok('a picture outside C:\\LocalAI refused', bad({'tab': 'textures', 'files': [outside]}, 'put the files inside'))
probe = {'PC-A': '{"toktx":"C:\\\\KTX\\\\toktx.exe","basisu":"","texconv":"","compressonator":"","cwebp":"","ffmpeg":"x","enc":["libx264","libx265","libsvtav1","libwebp"]}',
         'PC-B': '{"toktx":"","basisu":"","texconv":"","compressonator":"","cwebp":"","ffmpeg":"","enc":[]}'}
ns['node_run'] = lambda who, script, timeout=120, wait=150: {'ok': True, 'out': 'noise\n' + probe[who]} if who in probe else (_ for _ in ()).throw(RuntimeError('PC-C is offline'))
for n in ('PC-A', 'PC-B'): ns['tc_probe_tools'](n)
ok('texture tools check: PC-A has KTX2 + WebP (ffmpeg libwebp), PC-B has none, saved to tc-tools.json', ns['tc_tex_can']('PC-A', 'ktx2') and ns['tc_tex_can']('PC-A', 'webp')
   and ns['tc_tex_can']('PC-B', 'ktx2') is False and os.path.isfile(J(root, 'Glia', 'tc-tools.json')))
ns['tc_probe_tools']('PC-C')
ok('a failed check keeps what was known before (PC-C still has its encoder list)', TC['tools']['PC-C'].get('enc') == ['libx264', 'libwebp'] and 'last check failed' in TC['tools']['PC-C'].get('note', ''))
ok('a PC never checked counts as unknown (allowed)', ns['tc_tex_can']('PC-Z', 'ktx2') is None)
ns['node_run'] = fake_run
GL['caps']['PC-A']['ffmpeg'] = ''; GL['caps']['PC-C']['ffmpeg'] = ''              # nothing else running on the PCs' slots matters for light checks
p = ns['tc_plan']({'tab': 'textures', 'files': [J(root, 'Assets', 'Tex')], 'options': {'format': 'ktx2', 'quality': 'best'}})
pcs = {x['name']: x for x in p['pcs']}
ok('texture preview: toktx first, basisu as the fallback; PC-B can\'t (no KTX2 tool)', 'toktx --t2 --encode uastc --uastc_quality 3' in p['commands'][0]['cmd'] and 'basisu -ktx2' in p['commands'][0]['alt']
   and pcs['PC-B']['state'] == 'no' and 'KTX2' in pcs['PC-B']['why'] and pcs['PC-A']['state'] in ('now', 'later'), {k: (v['state'], v['why']) for k, v in pcs.items()})
for f in ('--t2', '--encode', '--uastc_quality', '--zcmp', '--genmipmap', '--assign_oetf', '-ktx2', '-uastc_level', '-mipmap', '-output_path', '-nologo', '-bc', '-fd', '-Quality', '-miplevels', '-quiet', '-lossless', 'libwebp'):
    if f not in ps1['texture-compress']: ok('texture flag %s in the runner' % f, False)
p = ns['tc_plan']({'tab': 'textures', 'files': [J(root, 'Assets', 'Tex')], 'options': {'format': 'all', 'color': 'data'}})
ok('texture preview (all, data maps): linear KTX2, BC7_UNORM, lossless WebP', '--assign_oetf linear' in p['commands'][0]['cmd'] and 'BC7_UNORM ' in p['commands'][0]['cmd'] and '-lossless' in p['commands'][0]['cmd'])
for x in list(GL['parts'].values()):
    if x['state'] in ('running', 'sending'): ns['glia_finish'](x['id'], x['token'], True, 'ok')
r = ns['tc_start']({'tab': 'textures', 'files': [J(root, 'Assets', 'Tex')], 'options': {'format': 'ktx2'}}, 'test')
RUNS.clear(); ns['glia_dispatch']()
tparts = [x for x in GL['parts'].values() if x['job'] == r['job']]
ok('textures dispatch: never to PC-B (known: no KTX2 tool)', tparts and all(x['pc'] != 'PC-B' for x in tparts) and any(x['pc'] for x in tparts), [(x['pc'], x['state']) for x in tparts])
why = ns['glia_pc_why']('n2', 'PC-B', ns['glia_part_job'](tparts[0]))
ok('Glia says why for PC-B in plain words', 'KTX2' in why, why)
ok('other kinds are not touched by the wrap', ns['glia_pc_why']('n2', 'PC-B', {'kind': 'test-hello', 'needs': [], 'heat': 'light'}) == '')
x = next(x for x in tparts if x['pc'])
z = zipfile.ZipFile(x['pack']); names = z.namelist(); jj = json.loads(z.read('job.json')); z.close()
ok('texture pack: the picture in in\\, the runner, the params', any(n.startswith('in/') for n in names) and 'tools/runners/texture-compress.ps1' in names and jj['params']['format'] == 'ktx2')
ns['glia_cancel'](r['job'])

# ---- AV1 kept off a PC whose ffmpeg has no AV1 encoder
TC['tools']['PC-C'] = {'state': 'ok', 'ffmpeg': 'x', 'enc': ['libx264']}
ok('AV1: PC-C (no AV1 encoder) is skipped', 'AV1' in ns['tc_missing']('PC-C', {'kind': 'video-encode', 'runner': 'ffmpeg-chunk', 'params': {'codec': 'av1'}})
   and ns['tc_missing']('PC-C', {'kind': 'video-encode', 'runner': 'ffmpeg-concat', 'params': {'codec': 'av1'}}) == '')

# ---- 3D LODs
obj = mk('Assets/Models/tree.obj'); mk('Assets/Models/tree.mtl'); glb = mk('Assets/Models/rock.glb')
j = ns['tc_build']({'tab': 'lods', 'files': [obj, glb], 'options': {'ratios': '0.5,0.25'}})
ok('LODs: one model per part, the .obj brings its .mtl', [i['name'] for i in j['items']] == ['tree', 'rock'] and len(j['items'][0]['inputs']) == 2)
ok('LOD sizes outside the list refused', bad({'tab': 'lods', 'files': [glb], 'options': {'ratios': '0.9;calc'}}, 'pick one of'))
p = ns['tc_plan']({'tab': 'lods', 'files': [glb]})
pcs = {x['name']: x for x in p['pcs']}
ok('LOD preview: blender -b with mesh-lod.py and the sizes; only PC-A has Blender', 'blender -b --factory-startup' in p['commands'][0]['cmd'] and 'mesh-lod.py' in p['commands'][0]['cmd'] and '0.5,0.25,0.1' in p['commands'][0]['cmd']
   and pcs['PC-A']['state'] != 'no' and pcs['PC-B']['state'] == 'no' and pcs['PC-C']['state'] == 'no')
r = ns['tc_start']({'tab': 'lods', 'files': [glb]}, 'test'); ns['glia_dispatch']()
x = next(x for x in GL['parts'].values() if x['job'] == r['job'])
z = zipfile.ZipFile(x['pack']); jj = json.loads(z.read('job.json')); names = z.namelist(); z.close()
ok('LOD pack: on PC-A, the PC\'s Blender, mesh-lod.ps1 + mesh-lod.py ride along', x['pc'] == 'PC-A' and jj['blender'].endswith('blender.exe') and 'tools/runners/mesh-lod.py' in names and 'tools/runners/mesh-lod.ps1' in names)
for x in list(GL['parts'].values()):
    if x['state'] in ('running', 'sending'): ns['glia_finish'](x['id'], x['token'], True, 'ok')

# ---- goals (Staff / workloads start)
g = ns['tc_parse_goal']('please convert %s to h265 720p with no sound' % vid)
ok('goal: a path with a space, h265, 720p, no sound', g['tab'] == 'video' and g['file'] == vid and g['options']['codec'] == 'h265' and g['options']['height'] == '720' and g['options']['audio'] == 'none', g)
g = ns['tc_parse_goal']('bc7 dds for the textures in %s' % J(root, 'Assets', 'Tex'))
ok('goal: a folder of pictures -> textures, BC7', g['tab'] == 'textures' and g['options']['format'] == 'bc7')
ok('goal: a .glb -> LODs', ns['tc_parse_goal']('make lods of "%s"' % glb)['tab'] == 'lods')
try: ns['tc_parse_goal']('convert my holiday video'); gerr = ''
except RuntimeError as e: gerr = str(e)
ok('goal without a path: plain question back', 'which file' in gerr)
r = ns['workloads_action']({'action': 'start', 'id': 'transcode', 'goal': 'make lods of %s' % glb}, 'staff')
ok('workloads start (Staff): a Glia job id + text', r.get('ok') and r.get('id', '').startswith('g') and 'parts queued' in r.get('text', ''), r)
r2 = ns['workloads_action']({'action': 'status', 'id': 'transcode', 'job': r['id']})
ok('workloads status maps the Glia job', r2.get('ok') and r2.get('state') in ('queued', 'running'), r2)

# ---- runner tool
r = ns['_tc_runner']({'action': 'tools'})
ok('runner tools: every PC with Glia tools, texture formats, encoders', r.get('ok') and {p['name'] for p in r['pcs']} == {'PC-A', 'PC-B', 'PC-C'} and r['pcs'][0]['formats'].get('ktx2') is True)
r = ns['_tc_runner']({'action': 'plan', 'tab': 'video', 'file': vid})
ok('runner plan: commands + PCs, nothing queued', r.get('ok') and r['commands'] and r['pcs'])
ok('runner browse refused (full paths instead)', not ns['_tc_runner']({'action': 'browse', 'path': root}).get('ok'))
ok('runner: unknown action refused plainly', 'unknown transcode action' in ns['_tc_runner']({'action': 'nuke'}).get('error', ''))
ro = ns['RUNNER_READ_ONLY']['transcode']
ok('runner lanes: tools / plan / status read-only, start and refresh are writes', ro({'action': 'tools'}) and ro({'action': 'plan'}) and ro({'action': 'status'}) and not ro({'action': 'start'}) and not ro({'action': 'tools', 'refresh': True}))
RUNS.clear()
r = ns['_tc_runner']({'action': 'tools', 'refresh': True})
ok('tools refresh asks every PC (Glia check + texture check)', r.get('ok') and len(RUNS) == 6 and sum(1 for _w, s in RUNS if 'toktx' in s) == 3, len(RUNS))

# ---- picker + owner rules
mk('Keys/clip.mp4'); mk('Assets/Clips/secret.mp4')
b = ns['tc_browse'](J(root, 'Assets', 'Clips'), 'video')
ok('browse: lists videos, hides secret names and other types', [f['name'] for f in b['files']] == ['my clip.mov'], b['files'])
b = ns['tc_browse'](root, 'video')
ok('browse: the Keys folder is not listed', 'Keys' not in b['dirs'] and 'Assets' in b['dirs'])
try: ns['tc_browse'](J(root, 'Keys'), 'video'); kerr = ''
except RuntimeError as e: kerr = str(e)
ok('browse into Keys refused', 'pick a folder' in kerr)
try: ns['tc_browse'](os.path.dirname(root), 'video'); oerr = ''
except RuntimeError as e: oerr = str(e)
ok('browse outside C:\\LocalAI refused', 'pick a folder' in oerr)
ok('browse with no path: the places', ns['tc_browse']('', 'textures')['roots'][0]['path'] == ns['ROOT'])
_own = ns['is_owner']; ns['is_owner'] = lambda: False; ns['user_bind'] = lambda *a: None
ok('not the owner: start / plan / browse / refresh refused, state + tools allowed',
   all(ns['_tc_post'](None, {'action': a}).get('_status') == 403 for a in ('start', 'plan', 'browse')) and ns['_tc_post'](None, {'action': 'tools', 'refresh': True}).get('_status') == 403
   and ns['_tc_post'](None, {'action': 'tools'}).get('ok') and ns['_tc_post'](None, {'action': 'state'}).get('ok'))
ns['is_owner'] = _own
s = ns['_tc_get'](None, {})
ok('GET state: ready, PCs, recent conversion jobs, recipes for the tabs', s.get('ok') and s['pcs'] and s['jobs'] and set(s['recipes']) == {'video', 'textures', 'lods'})

# ---- staff job file
sj = json.load(open(J(REPO, 'Panel', 'staff', 'jobs.d', 'transcode.json'), encoding='utf-8'))
jb = sj['jobs'][0]
ok('staff job: Media Converter, workload transcode, transcode + workloads tools, proof in the playbook', jb['title'] == 'Media Converter' and jb['workload'] == 'transcode'
   and 'transcode' in jb['tools'] and 'workloads' in jb['tools'] and 'proof' in jb['playbook'].lower() and sj['departments'][0]['id'] == jb['dept'])
# ---- a hub without Tools\Glia-Runners (smoke's throw-away root): the convert recipes stay out of Glia's error line, ok() says why
mv = J(root, 'Tools', 'Glia-Runners-away'); os.rename(ns['GLIA_PLUGIN_DIR'], mv)
json.dump({'title': 'broken', 'runner': 'no-such-runner'}, open(J(ns['GLIA_RECIPES'], 'zz-broken-tc.json'), 'w'))
try:
    recs2 = ns['glia_recipes']()
    err = GL.get('recipe_error') or ''
    ok('runners missing: the convert recipes are left out quietly, another broken recipe is still reported',
       'video-encode' not in recs2 and 'video-encode.json' not in err and 'mesh-lod.json' not in err and 'zz-broken-tc.json' in err, err)
    okv, why = w['ok']()
    ok('runners missing: ok() is not ready and names the missing files', not okv and 'ffmpeg-chunk.ps1' in why and 'mesh-lod.py' in why, why)
    ok('runners missing: a convert request says so plainly', bad({'tab': 'video', 'file': vid}, 'runner files missing'))
finally:
    os.remove(J(ns['GLIA_RECIPES'], 'zz-broken-tc.json')); os.rename(mv, ns['GLIA_PLUGIN_DIR'])
ns['glia_recipes']()
ok('runners back: Glia\'s error line is clean again', not GL.get('recipe_error'), GL.get('recipe_error'))
bp = J(ns['GLIA_RECIPES'], 'mesh-lod.json'); keep = open(bp, encoding='utf-8').read()
try:
    open(bp, 'w', encoding='utf-8').write('{ broken')
    ns['glia_recipes']()
    ok('runner files there: a broken convert recipe IS shown in Glia\'s error line (agy 6)', 'mesh-lod.json' in (GL.get('recipe_error') or ''), GL.get('recipe_error'))
finally:
    open(bp, 'w', encoding='utf-8', newline='').write(keep)
ns['glia_recipes']()

# ---- agy review (Dec 8) follow-ups
for n in GL['caps']: GL['caps'][n]['state'] = 'ok'          # the refresh test above ran the real (faked) Glia check
# texture-only cluster: ready
_caps = {n: dict(GL['caps'][n]) for n in GL['caps']}
for n in GL['caps']: GL['caps'][n].pop('ffmpeg', None); GL['caps'][n].pop('blender', None); GL['caps'][n].pop('blenders', None)
_bh = dict(ns['BH']['pcs']); ns['BH']['pcs'].clear()
okv, why = w['ok']()
ok('ok(): only texture tools (no ffmpeg / Blender) -> ready, says textures', okv and 'textures on PC-A' in why, why)
_tt = dict(TC['tools']); TC['tools'].clear()
okv, why = w['ok']()
ok('ok(): no ffmpeg, Blender or texture tool -> not ready', not okv and 'texture converter' in why, why)
TC['tools'].update(_tt); ns['BH']['pcs'].update(_bh)
for n in _caps: GL['caps'][n] = _caps[n]
# same file names from two folders never share one part (they would both be in\<name>)
for d in ('A', 'B'):
    for k in range(70): mk('Assets/Dup%s/t%02d.png' % (d, k))
its = ns['tc_items']('textures', ns['tc_pick_files']('textures', [J(root, 'Assets', 'DupA'), J(root, 'Assets', 'DupB')]))
ok('140 pictures, 70 names twice: no part holds one name twice, all files kept, at most 60 parts',
   all(len({os.path.basename(f).lower() for f in i['inputs']}) == len(i['inputs']) for i in its) and sum(len(i['inputs']) for i in its) == 140 and len(its) <= 60, len(its))
# goals: never looked up outside the root / share, Keys refused, N:\ maps to the share
try: ns['tc_parse_goal']('convert %s' % J(root, 'Keys', 'clip.mp4')); e1 = ''
except RuntimeError as e: e1 = str(e)
try: ns['tc_parse_goal']('convert %s' % outside); e2 = ''
except RuntimeError as e: e2 = str(e)
ok('goal: a file in Keys or outside the root is not used (plain question back, no crash)', 'which file' in e1 and 'which file' in e2, (e1, e2))
shr = os.path.join(os.path.dirname(root), 'tc_share_test'); os.makedirs(J(shr, 'Glia', 'inputs'), exist_ok=True)
svid = J(shr, 'Glia', 'inputs', 'big.mp4'); open(svid, 'wb').write(b'v' * 50)
_out, _site = CFG['glia_out'], ns['site']
CFG['glia_out'] = J(shr, 'Glia')
ns['site'] = lambda path, default=None: [shr] if path == 'storage.extra_project_roots' else _site(path, default)
try:
    g = ns['tc_parse_goal']('convert N:\\Glia\\inputs\\big.mp4 to av1')
    ok('goal: N:\\Glia\\inputs\\... maps to the cluster share', g['tab'] == 'video' and os.path.abspath(g['file']) == os.path.abspath(svid) and g['options']['codec'] == 'av1', g)
    GL['caps']['PC-C'].update(share=True, ffmpeg='C:\\ffmpeg\\bin\\ffmpeg.exe'); GL['caps']['PC-A'].update(share=False, ffmpeg='C:\\ffmpeg\\bin\\ffmpeg.exe')
    p = ns['tc_plan']({'tab': 'video', 'file': svid, 'duration_ms': 1000})
    pcs = {x['name']: x for x in p['pcs']}
    ok('share video: the plan says so; a PC with ffmpeg that cannot reach the share can\'t take it', any('cluster share' in n for n in p['notes'])
       and pcs['PC-A']['state'] == 'no' and 'share' in pcs['PC-A']['why'], {k: (v['state'], v['why']) for k, v in pcs.items()})
    r = ns['tc_start']({'tab': 'video', 'file': svid, 'options': {'parts': 2}, 'duration_ms': 1000}, 'test')
    sp = [x for x in GL['parts'].values() if x['job'] == r['job'] and x.get('role') != 'join']
    ok('share video: chunk parts need the share, the file goes in share mode', all(x.get('need_share') for x in sp) and GL['jobs'][r['job']]['files']['video']['mode'] == 'share')
    ns['glia_cancel'](r['job'])
finally:
    CFG['glia_out'], ns['site'] = _out, _site
GL['caps']['PC-C']['share'] = False
try: ns['tc_browse'](J(root, 'Keys'), 'textures'); e3 = ''
except RuntimeError as e: e3 = str(e)
ok('messages name this hub\'s folder (not a fixed C:\\LocalAI)', root in e3, e3)
# partial / failed status
r = ns['tc_start']({'tab': 'lods', 'files': [obj, glb]}, 'test')
lp = sorted([x for x in GL['parts'].values() if x['job'] == r['job']], key=lambda x: x['idx'])
lp[0].update(state='done'); lp[1].update(state='failed')
st = ns['tc_job_status'](r['job'])
ok('status partial -> failed with "Retry"', st['state'] == 'failed' and 'Retry' in st['text'] and st['glia'] == 'partial', st)
lp[0].update(state='failed')
st = ns['tc_job_status'](r['job'])
ok('status all failed -> failed, counts in the text', st['state'] == 'failed' and '2 failed' in st['text'], st)
# a wrong PIN on a change is refused (like Glia's POST)
ns['user_bind'] = lambda *a: (_ for _ in ()).throw(PermissionError('Wrong PIN for the owner.'))
try: ns['_tc_post'](None, {'action': 'start'}); pin_ok = False
except PermissionError as e: pin_ok = 'PIN' in str(e)
ok('POST with a wrong PIN is refused (the page then asks for the PIN)', pin_ok)
js = open(J(REPO, 'Panel', 'ui', 'x_transcode.js'), encoding='utf-8').read()
ok('page: asks for the workspace PIN, drops an old plan on every change, Start works out a fresh plan',
   "prompt('This workspace has a PIN" in js and 'plan = null; planErr = \'\'; drawPlan(); if (files[tab].length)' in js and 'clearTimeout(timer); await preview();' in js)
ok('texture runner: basisu writes into its own temp folder, never straight into out', "-output_path', \"`\"$tmpd`\"\"" in ps1['texture-compress'] and '"bu-$tag"' in ps1['texture-compress'])
# the .ps1 runners parse (PowerShell's own parser) and mesh-lod.py compiles
import subprocess, py_compile
for n in ('ffmpeg-chunk', 'ffmpeg-concat', 'texture-compress', 'mesh-lod'):
    f = J(RUNNERS, n + '.ps1')
    pr = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command',
                         "$t=$null;$e=$null;[void][System.Management.Automation.Language.Parser]::ParseFile($env:TC_PS1,[ref]$t,[ref]$e);$e.Count"],
                        capture_output=True, text=True, timeout=120, env=dict(os.environ, TC_PS1=f))
    ok('%s.ps1 parses with no errors' % n, pr.stdout.strip() == '0', (pr.stdout + pr.stderr)[-200:])
try: py_compile.compile(J(RUNNERS, 'mesh-lod.py'), doraise=True); pyc = True
except py_compile.PyCompileError: pyc = False
mp = open(J(RUNNERS, 'mesh-lod.py'), encoding='utf-8').read()
ok('mesh-lod.py compiles, checks its arguments (3 needed, ratios between 0 and 1) and exits 2 on errors', pyc and 'len(a) < 3' in mp and '0.0 < v < 1.0' in mp and 'sys.exit(2)' in mp)
for n in ('ffmpeg-chunk', 'ffmpeg-concat', 'texture-compress', 'mesh-lod'):
    ok('%s.ps1 defines Run-Plugin and never runs Invoke-Expression' % n, 'function Run-Plugin($jj, $out)' in ps1[n] and 'Invoke-Expression' not in ps1[n] and 'iex ' not in ps1[n].lower())
print('%d/%d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)

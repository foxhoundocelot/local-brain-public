# Step 13 of the November audit (pipeline list), Nov 27: runs the real panel parts in a temp folder (demo mode, no GPU, no ComfyUI).
#  1 an approved asset goes back to review after a repaint / rebuild / re-rig (approval_stale, review_invalidate), only for
#    changes after approval_reset_since; the approval lands in State\<name>\old\<time>\ and needs_review.txt holds it
#  2 the review looks at the file the game uses (rigged > _game > _textured)
#  3 masks: Run-Queue's Add-MaskNodes on the real wf_picture(_fast).json, cut_to(mask=True), wf_views(mask=True), drop_mask
#  4 back / side views are judged against the concept art when there is one (view_ref), else the front
# Run: python Tools\tests\pipeline-step13\t_step13.py
import os, sys, time, json, re, subprocess, tempfile, shutil
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
ns = load(); root = ns['_ROOT']; J = os.path.join
LOG = []; ns['plog'] = lambda m: LOG.append(m)
QUEUE = ns['QUEUE']; CFG = ns['CFG']
PANEL = os.path.abspath(J(HERE, '..', '..', '..', 'Panel'))     # this checkout's code (ns['PANEL_DIR'] is the temp root)

def touch(p, t, text='x'):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f: f.write(text)
    os.utime(p, (t, t))
def asset(name, files, t0):
    d = J(QUEUE, 'State', name); f = J(root, 'Assets', 'Props', name)
    os.makedirs(d, exist_ok=True); os.makedirs(f, exist_ok=True)
    for rel, dt in files.items(): touch(J(f if rel.startswith('A:') else d, rel[2:] if rel.startswith('A:') else rel), t0 + dt)
    return {'name': name, 'folder': f, 'set': 'Props', 'stage': 'done', 'desc': '', 'height': 1}, d

T = time.time() - 3 * 86400
# ---- 2: which file the review looks at
job, d = asset('rprop_box', {'A:rprop_box_textured.glb': 0, 'A:rprop_box_game.glb': 0}, T)
ok('review picks _game over _textured (Unity loads _game for props)', ns['review_model'](job).endswith('rprop_box_game.glb'))
touch(J(job['folder'], 'rprop_box_rigged.glb'), T)
ok('a rigged model still comes first', ns['review_model'](job).endswith('rprop_box_rigged.glb'))
job2, _ = asset('rprop_tex', {'A:rprop_tex_textured.glb': 0}, T)
ok('no _game: _textured', ns['review_model'](job2).endswith('rprop_tex_textured.glb'))

# ---- 1: approval undone by a later change
CFG['approval_reset_since'] = T - 10
job, d = asset('base_kiln', {'build.done': 0, 'approved.txt': 100, 'A:approved.txt': 100, 'A:base_kiln_game.glb': 0,
                             'claude_review.json': 50, 'A:claude_review.json': 50}, T)
ok('approved and unchanged: approval stands', not ns['approval_stale'](job, d))
touch(J(d, 'mv.done'), T + 5000)
ok('repainted after Approve: approval is stale', ns['approval_stale'](job, d))
ok('reason says repainted', ns['approval_why'](job, d) == 'repainted', ns['approval_why'](job, d))
ok('review_invalidate reports it undid an approval', ns['review_invalidate'](job, d, ns['approval_why'](job, d)))
ok('approved.txt gone from State and the asset folder', not os.path.isfile(J(d, 'approved.txt')) and not os.path.isfile(J(job['folder'], 'approved.txt')))
olds = [J(dp, f) for dp, _, fs in os.walk(J(d, 'old')) for f in fs]
ok('approval and old review kept in State\\old\\<time>', any(x.endswith('approved.txt') for x in olds) and any(x.endswith('asset_approved.txt') for x in olds)
   and any(x.endswith('claude_review.json') for x in olds), [os.path.basename(x) for x in olds])
ok('old Claude review gone from both folders (so it is reviewed again)', not os.path.isfile(J(d, 'claude_review.json')) and not os.path.isfile(J(job['folder'], 'claude_review.json')))
nr = J(job['folder'], 'needs_review.txt')
ok('needs_review.txt holds it in State and the asset folder', os.path.isfile(J(d, 'needs_review.txt')) and os.path.isfile(nr) and 'repainted' in open(nr).read())
ok('panel log says why', any('base_kiln goes back to review: repainted' in m for m in LOG), LOG[-1:])
ok('second call: nothing left to undo', not ns['review_invalidate'](job, d, 'x') and not ns['approval_stale'](job, d))
# a re-rig (model file rewritten) and a rebuild
job, d = asset('base_dock', {'build.done': 0, 'approved.txt': 100, 'A:base_dock_rigged.glb': 0}, T)
os.utime(J(job['folder'], 'base_dock_rigged.glb'), (T + 900, T + 900))
ok('re-rig after Approve: stale, reason model file', ns['approval_stale'](job, d) and 'model' in ns['approval_why'](job, d))
job, d = asset('base_gate', {'build.done': 900, 'approved.txt': 100, 'A:base_gate_game.glb': 0}, T)
ok('rebuild after Approve: stale, reason rebuilt', ns['approval_stale'](job, d) and ns['approval_why'](job, d) == 'rebuilt')
# approval only in the asset folder
job, d = asset('base_arch', {'build.done': 0, 'A:approved.txt': 100, 'A:base_arch_game.glb': 0, 'mv.done': 900}, T)
ok('approval found in the asset folder only: still caught', ns['approval_stale'](job, d))
# changes from before go-live don't count
CFG['approval_reset_since'] = T + 10000
job, d = asset('base_old', {'build.done': 0, 'approved.txt': 100, 'A:base_old_game.glb': 0, 'mv.done': 5000}, T)
ok('repaint from before go-live (approval_reset_since): approval stands', not ns['approval_stale'](job, d))
os.utime(J(d, 'mv.done'), (T + 20000, T + 20000))
ok('repaint after go-live: stale', ns['approval_stale'](job, d))
CFG['approval_reset_since'] = 0
job, d = asset('base_slack', {'build.done': 0, 'approved.txt': 100, 'A:base_slack_game.glb': 30}, T)
ok('model written within a minute before Approve: approval stands', not ns['approval_stale'](job, d))

# ---- 4: views judged against the concept
d = J(QUEUE, 'State', 'buddy_lil'); os.makedirs(d, exist_ok=True)
front, back = J(d, 'cut.png'), J(d, 'back.png')
ok('no concept art: views compared to the front', ns['view_ref'](d, front, back) == {'ref': front, 'cand': back, 'allowed': ''})
touch(J(d, 'concept.jpg'), T); touch(J(d, 'concept_allowed.txt'), T, 'on real legs.')
ok('concept art: views compared to it, with the wanted change allowed', ns['view_ref'](d, front, back) == {'ref': J(d, 'concept.jpg'), 'cand': back, 'allowed': 'on real legs.'})
got = {}
def fake_match(ref, cand, label='', view_words='', allowed=''): got.update(ref=ref, cand=cand, label=label, view_words=view_words, allowed=allowed); return {'checked': True, 'same': True}
real_mc = ns['match_check']; ns['match_check'] = fake_match
src = open(J(PANEL, 'parts', '25_asset_queue_styles.py'), encoding='utf-8').read()
ok('all 3 view checks in views_make / views_sheet use view_ref', src.count("match_check(**view_ref(d, front, J(d, key + '.png')), label=name") == 3 and "match_check(front, J(d, key" not in src)
r = eval("match_check(**view_ref(d, front, J(d, key + '.png')), label=name, view_words='seen ' + GEM_VIEW.get(key, key))", ns, {'d': d, 'front': front, 'key': 'back', 'name': 'buddy_lil'})
ok('the call passes concept, view, name, words and the allowed change to match_check', got.get('ref', '').endswith('concept.jpg') and got.get('cand') == back
   and got.get('label') == 'buddy_lil' and got.get('allowed') == 'on real legs.' and got.get('view_words', '').startswith('seen '), got)
ns['match_check'] = real_mc
ok('concept_make writes concept_allowed.txt (code present)', "J(d, 'concept_allowed.txt')" in src)

# ---- 3: masks
wf = ns['wf_views']('x.png', 512, 512, 'back', 1, 'views/prop_cutting_board_back', mask=True)
ok('wf_views(mask=True) saves the mask with a name the "_cut" pickers skip', '26' in wf and ns['CUT_MASK_TAG'] in wf['26']['inputs']['filename_prefix']
   and '_cut' not in wf['26']['inputs']['filename_prefix'], wf.get('26'))
ok('wf_views default: no mask node (try / concept callers unchanged)', '26' not in ns['wf_views']('x.png', 512, 512, 'back', 1, 'views/a_back'))
seen = {}
ns['png_size'] = lambda p: (64, 64)
ns['comfy_submit'] = lambda w: (seen.update(wf=w), 'cid42')[1]
fake_out = J(root, 'comfy_out.png'); touch(fake_out, time.time())
ns['comfy_wait'] = lambda cid, minutes, want='_cut': fake_out
ns['save_cut_mask'] = lambda cid, out: seen.update(mask=(cid, out))
srcp = J(root, 'raw.png'); touch(srcp, time.time())
ns['cut_to'](srcp, J(d, 'left.png'), 'views/buddy_lil_left_node', mask=True)
ok('cut_to(mask=True): mask nodes in the workflow and saved next to left.png', '26' in seen['wf'] and seen.get('mask') == ('cid42', J(d, 'left.png')), seen.get('mask'))
seen.clear(); ns['cut_to'](srcp, J(d, 'x.png'), 'concept/x')
ok('cut_to default: no mask (other callers unchanged)', '26' not in seen['wf'] and 'mask' not in seen)
touch(J(d, 'back_mask.png'), T); ns['drop_mask'](back)
ok('drop_mask removes back_mask.png', not os.path.isfile(J(d, 'back_mask.png')))
ok('remote Blender pack carries the view masks', "'back_mask.png'" in open(J(PANEL, 'parts', '89n_blendhelp.py'), encoding='utf-8').read())

# Run-Queue's Add-MaskNodes, run by PowerShell on the real picture workflows
rq = open(J(PANEL, '..', 'Tools', 'Run-Queue.ps1'), encoding='utf-8-sig').read()
m = re.search(r'function Add-MaskNodes\(.*?\n}\n', rq.replace('\r\n', '\n'), re.S)
ok('Run-Queue has Add-MaskNodes', m)
qd = r'C:\LocalAI\Queue'
for wfn in ('wf_picture.json', 'wf_picture_fast.json'):
    src_wf = J(qd, wfn)
    if not (m and os.path.isfile(src_wf)): ok('%s found for the Add-MaskNodes test' % wfn, False); continue
    tmp = tempfile.mkdtemp(prefix='t13_'); ps = J(tmp, 't.ps1')
    with open(ps, 'w', encoding='utf-8') as f:
        f.write(m.group(0) + "\n$wf = (Get-Content '%s' -Raw).Replace('__NAME__', 'rprop_x')\n$o = Add-MaskNodes $wf 'queue/rprop_x_pmsk'\n"
                "$o2 = Add-MaskNodes $o 'queue/rprop_x_pmsk'\n[IO.File]::WriteAllText('%s', $o)\nif ($o2 -eq $o) { 'same' } else { 'changed' }\n" % (src_wf, J(tmp, 'o.json')))
    out = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ps], capture_output=True, text=True, timeout=60)
    try: w = json.load(open(J(tmp, 'o.json'), encoding='utf-8'))
    except Exception as e: w = {}
    ok('%s + Add-MaskNodes: valid JSON, mask of node 21 saved as queue/<name>_pmsk' % wfn,
       w.get('25', {}).get('inputs', {}).get('mask') == ['21', 0] and w.get('26', {}).get('inputs', {}).get('filename_prefix') == 'queue/rprop_x_pmsk'
       and w.get('24', {}).get('inputs', {}).get('filename_prefix') == 'queue/rprop_x_cut', out.stderr[:200])
    ok('%s: adding twice changes nothing' % wfn, out.stdout.strip() == 'same', out.stdout.strip())
    shutil.rmtree(tmp, ignore_errors=True)
ok('Draw-Picture copies a fresh mask or removes the old one', 'Add-MaskNodes $wf "queue/$($j.Name)_pmsk"' in rq and '_pmsk_*.png' in rq)

shutil.rmtree(root, ignore_errors=True)
print('\n%d/%d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)

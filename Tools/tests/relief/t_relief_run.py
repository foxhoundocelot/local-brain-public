# t_relief_run.py - Tools\relief_run.py (shape method) and the runner part Panel\parts\89y_relief.py.
# Builds a throw-away copy of the inputs in %TEMP% (nothing live is touched) and checks the outputs against Fable's round-2
# files byte for byte (walls: Handoff\depthmap-test\round3, re-baselined Nov 25 22:20 when Fable changed the old mode on purpose;
# cash wrap: round2), Fable's relief_check.py on every build, install (.bak kept, refused on a failed check) and the guards.
#   D:\LocalAI-Tools\venv-relief\Scripts\python.exe C:\LocalAI\Tools\tests\relief\t_relief_run.py
import filecmp, json, os, shutil, subprocess, sys, tempfile

LIVE = r'C:\LocalAI'
HERE_TOOLS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the Tools folder this test sits in (a branch tests its own copy)
R2 = os.path.join(LIVE, 'Handoff', 'depthmap-test', 'round2')
R3 = os.path.join(LIVE, 'Handoff', 'depthmap-test', 'round3')
ORIG = os.path.join(LIVE, 'Assets', 'Code', 'town_art', 'orig_nov25')
PY = r'D:\LocalAI-Tools\venv-relief\Scripts\python.exe'
fails = []


def check(name, ok, info=''):
    print('%-44s %s %s' % (name, 'ok' if ok else 'FAIL', info)); ok or fails.append(name)


def run(root, *a):
    r = subprocess.run([PY, os.path.join(root, 'Tools', 'relief_run.py')] + list(a), capture_output=True, text=True,
                       env=dict(os.environ, LOCALAI_ROOT=root))
    return json.loads(r.stdout.strip().splitlines()[-1])


root = tempfile.mkdtemp(prefix='relief_t_')
try:
    code = os.path.join(root, 'Assets', 'Code'); ta, pa, tl = (os.path.join(code, x) for x in ('town_art', 'prop_art', os.path.join('town_src', 'tools')))
    for d in (ta, pa, tl, os.path.join(root, 'Tools')): os.makedirs(d)
    for f in ('relief_redo.py', 'prop_shapes.py', 'relief_check.py'): shutil.copy(os.path.join(LIVE, 'Assets', 'Code', 'town_src', 'tools', f), tl)
    shutil.copy(os.path.join(HERE_TOOLS, 'relief_run.py'), os.path.join(root, 'Tools'))
    for sd in ('front', 'back', 'left', 'right'):
        # the old depth-map walls Fable works from: in town_art\orig_nov25 since the round-3 walls went live (Nov 25 21:57)
        shutil.copy(os.path.join(ORIG, 'art_town_hall_%s.json' % sd), ta)
        shutil.copy(os.path.join(LIVE, 'Assets', 'Code', 'town_art', 'art_town_hall_%s.png' % sd), ta)
    shutil.copy(os.path.join(R3, 'art_town_hall_front.extra.json'), ta)
    shutil.copy(os.path.join(LIVE, 'Assets', 'Code', 'prop_art', 'prop_shop_counter.png'), pa)
    shutil.copy(os.path.join(R2, 'prop_cash_wrap.recipe.json'), pa)

    r = run(root, 'relief', 'town_hall', 'all')
    check('relief town_hall all', r['ok'], [s.get('triangles') for s in r['sides']])
    for sd in ('front', 'back', 'left', 'right'):
        check('  %s = round3 town_hall_b' % sd, filecmp.cmp(os.path.join(ta, 'new', 'art_town_hall_%s.json' % sd), os.path.join(R3, 'art_town_hall_b_%s.json' % sd), False))
        c = [x for x in r['sides'] if x['side'] == sd][0].get('check') or {}
        check('  %s relief_check pass, with the texture' % sd, c.get('status') == 'pass' and c.get('texture') and 6 not in c.get('skipped', [6]), c)
        check('  %s sheet + check.json written' % sd, all(os.path.isfile(os.path.join(ta, 'new', 'art_town_hall_%s%s' % (sd, e))) for e in ('.sheet.jpg', '.check.json')))
        check('  %s overlay written' % sd, os.path.isfile(os.path.join(ta, 'new', 'art_town_hall_%s.overlay.jpg' % sd)))
    live_before = open(os.path.join(ta, 'art_town_hall_front.json'), 'rb').read()
    check('live wall untouched before install', live_before == open(os.path.join(ORIG, 'art_town_hall_front.json'), 'rb').read())

    r = run(root, 'propshapes', os.path.join(pa, 'prop_cash_wrap.recipe.json'), os.path.join(pa, 'prop_shop_counter.png'))
    check('propshapes cash_wrap', r['ok'], r.get('summary'))
    check('  = round2 prop_cash_wrap', filecmp.cmp(os.path.join(pa, 'new', 'prop_cash_wrap.json'), os.path.join(R2, 'prop_cash_wrap.json'), False))

    r = run(root, 'install', 'relief', 'town_hall', 'front')
    check('install relief front', r['ok'])
    check('  .bak = old live file', open(os.path.join(ta, 'art_town_hall_front.json.bak'), 'rb').read() == live_before)
    run(root, 'install', 'relief', 'town_hall', 'front')
    check('  second install keeps the first .bak', any(f.startswith('art_town_hall_front.json.bak-') for f in os.listdir(ta)))
    cj = os.path.join(ta, 'new', 'art_town_hall_back.check.json'); good = open(cj).read()
    open(cj, 'w').write(json.dumps({'ok': False, 'failed': [6], 'checks': []}))
    r = run(root, 'install', 'relief', 'town_hall', 'back')
    check('install refused when the check failed', not r['ok'] and 'relief_check failed' in r['installed'][0].get('error', ''), r['installed'][0].get('error'))
    r = run(root, 'install', 'relief', 'town_hall', 'back', '--force')
    check('  ...and goes in with --force', r['ok'] and 'force' in r['installed'][0].get('checked', ''), r['installed'][0].get('checked'))
    open(cj, 'w').write(good)

    # a live wall that is already shape-built (as the real town hall is now): redo reads the original in orig_nov25
    os.makedirs(os.path.join(ta, 'orig_nov25'), exist_ok=True)
    shutil.copy(os.path.join(ta, 'art_town_hall_left.json'), os.path.join(ta, 'orig_nov25', 'art_town_hall_left.json'))
    shutil.copy(os.path.join(R3, 'art_town_hall_b_left.json'), os.path.join(ta, 'art_town_hall_left.json'))
    r = run(root, 'relief', 'town_hall', 'left')
    check('shape-built live wall -> redo from orig_nov25', r['ok'] and 'orig_nov25' in r['sides'][0]['source']
          and filecmp.cmp(os.path.join(ta, 'new', 'art_town_hall_left.json'), os.path.join(R3, 'art_town_hall_b_left.json'), False), r['sides'][0].get('source'))
    os.remove(os.path.join(ta, 'orig_nov25', 'art_town_hall_left.json'))
    r = run(root, 'relief', 'town_hall', 'left')
    check('  ...and refused cleanly with no original', not r['ok'] and 'already shape-built' in r['sides'][0].get('error', ''), r['sides'][0].get('error'))
    # redo mode is on hold for everything but the town hall (Fable, Nov 25 22:45); with force, Fable's lost-windows guard speaks
    r = run(root, 'relief', 'office_block', 'front')
    check('redo on hold for other buildings', not r['ok'] and 'on hold' in r.get('error', ''), r.get('error', '')[:90])
    for ext in ('.json', '.png'): shutil.copy(os.path.join(LIVE, 'Assets', 'Code', 'town_art', 'art_apartments_front' + ext), ta)
    r = run(root, 'relief', 'apartments', 'front', '--force')
    s0 = r['sides'][0] if r.get('sides') else {}
    check("  forced: Fable's guard refuses, reason shown", not r['ok'] and 'windows' in s0.get('error', ''), s0.get('error', '')[:120])
    check('  ...and nothing written to new', not os.path.isfile(os.path.join(ta, 'new', 'art_apartments_front.json')))
    check('shop front refused', not run(root, 'relief', 'general_store', 'front')['ok'])
    check('bad side refused', not run(root, 'relief', 'town_hall', 'roof')['ok'])
    check('install with nothing new fails', not run(root, 'install', 'propshapes', 'no_such_prop')['ok'])

    # the staged runner part, loaded the way panel.py loads parts, with the few panel helpers it uses
    calls = {}
    g = {'site': lambda k, d=None: d, 'J': os.path.join, 'TOOLS': os.path.join(root, 'Tools'), 'os': os, 're': __import__('re'),
         'json': json, 'time': __import__('time'), 'plog': lambda m: calls.setdefault('log', []).append(m), 'safe_args': lambda a: a,
         'ext_runner_tool': lambda n, f: calls.__setitem__(n, f),
         'run_logged': lambda a, cwd, t: (lambda p: (p.returncode, p.stdout + p.stderr))(subprocess.run(a, cwd=cwd, capture_output=True, text=True, env=dict(os.environ, LOCALAI_ROOT=root)))}
    part = os.path.join(os.path.dirname(HERE_TOOLS), 'Panel', 'plugins', '3d-asset-pipeline', 'parts', '89y_relief.py')     # Dec 4: moved from Panel\staged to parts
    exec(compile(open(part, encoding='utf-8').read(), part, 'exec'), g)
    check('part registers relief + propshapes', 'relief' in calls and 'propshapes' in calls)
    r = calls['relief']({'tool': 'relief', 'skin': 'town_hall', 'side': 'right'})     # back was installed above (shape-built now)
    check('  runner relief right', r.get('ok') and r['sides'][0]['triangles'] == 1102, r['sides'][0].get('triangles'))
    r = calls['propshapes']({'tool': 'propshapes', 'recipe': os.path.join(pa, 'prop_cash_wrap.recipe.json'), 'atlas': os.path.join(pa, 'prop_shop_counter.png')})
    check('  runner propshapes', r.get('ok'), r.get('summary'))
    check('  runner install', calls['propshapes']({'action': 'install', 'name': 'cash_wrap'}).get('ok'))
finally:
    shutil.rmtree(root, ignore_errors=True)
print('ALL OK' if not fails else 'FAILED: %s' % ', '.join(fails))
sys.exit(1 if fails else 0)

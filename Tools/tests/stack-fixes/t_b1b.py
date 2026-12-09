# Batch 1b tests: blendjob fixes (worktree code on temp folders) + cluster_status reading old and new runner log lines
import os, sys, json, time, re, subprocess, importlib.util
HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.environ.get('LB_WT') or os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
sys.path.insert(0, os.path.join(WT, 'Tools', 'tests', 'stack-fixes'))
import lbtest
lbtest.PANEL = os.path.join(WT, 'Panel')
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
ns = lbtest.load(); root = ns['_ROOT']; J = os.path.join
os.makedirs(J(root, 'Tools'), exist_ok=True); open(J(root, 'Tools', 'h3d_part_cut.py'), 'w').write('#')
inp = J(root, 'Assets', 'a.fbx'); os.makedirs(os.path.dirname(inp), exist_ok=True); open(inp, 'w').write('x')
try:
    ns['sj_add']({'script': 'h3d_part_cut.py', 'out': J(root, 'Assets', 'out'), 'jobs': [{'name': 'goat', 'inputs': [inp]}, {'name': 'Goat', 'inputs': [inp]}]})
    ok('R8: duplicate job names refused', False)
except RuntimeError as e: ok('R8: duplicate job names refused', 'called' in str(e))
ok('R10: apostrophe doubled for PowerShell', ns['_ps_q'](r"D:\Robot Brain") == r"D:\Robot''s Brain")
ps = ns['sj_start_ps']({'base': r"D:\Robot Brain (m15)", 'blender': r"C:\B's\blender.exe", 'threads': 4}, 'abc123', '192.168.1.134')
ok('R10: start script has no lone apostrophe in the folder', "Robot''s" in ps and "B''s" in ps)
r = ns['_sj_runner']({'action': 'state'}); ok('blendjob state answers ok:true', r.get('ok') is True)
ok('R1: nothing queued -> not busy', ns['_sj_busy']() == [])
ns['SJ']['queue'].append({'name': 'x', 'batch': 'b', 'script': 'h3d_part_cut.py', 'inputs': [], 'args': [], 'out': J(root, 'o'), 'tries': [], 'added': time.time(), 'dell_ok': False})
ok('R1: a queued job makes the panel busy (restart waits)', any('Blender script jobs' in b for b in ns['busy_jobs']()), ns['busy_jobs']())
# R7: tried on every Blender PC, waiting > 30 min -> given up with a note
ns['SJ']['queue'].clear()
ns['bh_names'] = lambda: [('n1', 'PC1'), ('n2', 'PC2')]
ns['bh_free'] = lambda: []
ns['CFG']['nodes_on'] = True
ns['SJ']['queue'].append({'name': 'stuck', 'batch': 'b', 'script': 'h3d_part_cut.py', 'inputs': [], 'args': [], 'out': J(root, 'o'), 'tries': ['PC1', 'PC2'],
                          'added': time.time() - 4000, 'requeued': time.time() - 2000, 'dell_ok': False})
ns['sj_tick']()
ok('R7: a job every PC failed is given up with a note', not ns['SJ']['queue'] and ns['SJ']['done'] and 'every Blender PC' in ns['SJ']['done'][0]['note'])
# Script-Worker.ps1 parses (PowerShell parser only, nothing runs)
pw = os.path.join(WT, 'Tools', 'Script-Worker.ps1')
out = subprocess.run(['powershell', '-NoProfile', '-Command', "$e=$null; [System.Management.Automation.Language.Parser]::ParseFile('%s',[ref]$null,[ref]$e) | Out-Null; $e.Count" % pw],
                     capture_output=True, text=True, timeout=60).stdout.strip()
ok('R2/R9: Script-Worker.ps1 parses with 0 errors', out == '0', out)
# cluster_status.py: old and new runner log lines
spec = importlib.util.spec_from_file_location('cs', os.path.join(WT, 'Tools', 'cluster_status.py')); cs = importlib.util.module_from_spec(spec)
src = open(os.path.join(WT, 'Tools', 'cluster_status.py'), encoding='utf-8').read()
pat = re.search(r"m = re\.match\(r'(.*?)', line\)", src).group(1)
lines = ["11-23 03:10:01  start kittown69 [HUB-PC]: {\"tool\": \"unity_testscene\"}",
         "11-23 03:23:40  done [HUB-PC] kittown69: ok in 819 s",
         "11-22 16:02:33  done kittown48: ok in 534 s",
         "11-22 16:18:53  start pipeaudit-restart3: {\"tool\": \"restart_panel\"}"]
got = [re.match(pat, l).groups()[1:3] if re.match(pat, l) else None for l in lines]
ok('cluster_status: new start line -> task name without [lane]', got[0] == ('start', 'kittown69'), got[0])
ok('cluster_status: new done line -> same task name', got[1] == ('done', 'kittown69'), got[1])
ok('cluster_status: old lines still read', got[2] == ('done', 'kittown48') and got[3] == ('start', 'pipeaudit-restart3'), got[2:])
print('\n%d/%d passed' % (sum(R), len(R)))

# Small leftovers (Nov 26), worktree code on a temp demo panel: A89b (agent "model: hub:" says what really runs, "project:"
# is the coder's default), A103 (pinned pywinpty, no-deps), A22 (spec lists the node door's routes).
# Run: python Tools\tests\security-nov26\t_small.py
import os, sys, json
HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.normpath(os.path.join(HERE, '..', '..', '..'))
sys.path.insert(0, os.path.join(WT, 'Tools', 'tests', 'stack-fixes'))
import lbtest
lbtest.PANEL = os.path.join(WT, 'Panel')
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
ns = lbtest.load()
rungs = ns['agent_ladder']({'id': 'x', 'runs_on': 'dell', 'climb_to': 'none', 'model': 'hub:Qwen3-30B.gguf'})
lab = [r[2] for r in rungs if r[0] == 'dell']
ok('A89b: "model: hub:<file>" is named on the hub rung as not switched in', lab and 'Qwen3-30B.gguf' in lab[0] and 'not switched in' in lab[0], lab)
rungs = ns['agent_ladder']({'id': 'x', 'runs_on': 'dell', 'climb_to': 'none'})
ok('A89b: other agents keep the plain label', all('asks for' not in r[2] for r in rungs))
ns['agent_load'] = lambda aid: {'id': aid, 'project': 'kc-tcg'} if aid == 'coder' else None
seen = []
ns['proj_path'] = lambda slug: seen.append(slug) or os.path.join(ns['_ROOT'], 'nope', slug)
try: ns['coder_proj']({'agent': 'coder', 'goal': 'x'})
except RuntimeError: pass
ok('A89b: the agent file\'s "project:" is the coder\'s default project', seen == ['kc-tcg'], seen)
seen.clear()
try: ns['coder_proj']({'agent': 'coder', 'project': 'other'})
except RuntimeError: pass
ok('A89b: a task\'s own project still wins', seen == ['other'], seen)
ics = open(os.path.join(WT, 'Tools', 'Install-Code-Suite.ps1'), encoding='utf-8').read()
ok('A103: pywinpty pinned, wheel only, no dependencies', "'pywinpty==2.0.15'" in ics and '--no-deps' in ics and '--upgrade pywinpty' not in ics)
spec = open(os.path.join(WT, 'Neuron', 'NEURON-SPEC.md'), encoding='utf-8').read()
ok('A22: the spec no longer says the node door has two paths only', 'serves two paths and nothing else' not in spec and '/neuron/x/panel' in spec)
print('%d/%d passed' % (sum(R), len(R))); sys.exit(0 if all(R) else 1)

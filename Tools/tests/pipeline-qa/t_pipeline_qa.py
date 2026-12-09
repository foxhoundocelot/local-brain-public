# Shared pipeline checks (Dec 8): Panel\pipeline_qa.py on its own, the voxel plans loop using it, and the asset review hook
# (Panel\parts\45_night_backups_review.py claude_review_one) with a stand-in Claude: a cut-off review answer is named as cut off,
# and with "ask once more" switched on it asks once more and uses the second answer. The playtest Unity loop has no JSON
# answer to read (compile errors go back as tool results), so it has no hook.
# Run: python Tools\tests\pipeline-qa\t_pipeline_qa.py
import os, sys, json
HERE = os.path.dirname(os.path.abspath(__file__))
PANEL = os.path.normpath(os.path.join(HERE, '..', '..', '..', 'Panel'))
sys.path.insert(0, PANEL); sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
import pipeline_qa as PQ
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))

QA_FAIL = """QA Lamp (prop): FAIL  (1 fail, 1 warn)
  [FAIL] floating part: 48 voxels at x0-3
  [WARN] only 3 colours
  [INFO] 0.50 m footprint
built in 0.3 s
EXIT 1"""

print('== feedback note')
q = PQ.qa_lines(QA_FAIL)
ok('QA head + [FAIL] + [WARN] kept, [INFO] dropped', q[0].startswith('QA Lamp') and len(q) == 3 and not any('[INFO]' in x for x in q), q)
ok('failed findings without the mark', PQ.failed(q) == ['floating part: 48 voxels at x0-3'], PQ.failed(q))
f = PQ.feedback(PQ.failed(q), QA_FAIL, 'It failed: ')
ok('feedback names what failed', f == 'It failed: floating part: 48 voxels at x0-3', f)
ok('no findings: the end of the printout', 'KeyError' in PQ.feedback([], 'Traceback\nKeyError: kind'))
ok('nothing at all: says so', PQ.feedback([], '').endswith('no reason was printed'))
ok('capped length', len(PQ.feedback(['x' * 2000], '')) == 900)
ok('note required', PQ.note_problem({'note': 'all as asked'}) is None and 'has no "note"' in PQ.note_problem({'note': ' '}))
ok('note: other field and object word', PQ.note_problem({}, 'why', 'review').startswith('The review has no "why"'))

print('== cut-off detection')
cut = 'Working it out... {"plan": "prop", "base": {"w": 4}, "parts": [{"name": "pole"'
ok('cut-off answer detected', PQ.cut_off(cut))
ok('complete answer is not cut off', not PQ.cut_off('{"plan": "prop", "base": {"w": 4}}'))
ok('cut-off inside unclosed thinking does not count', not PQ.cut_off('<think>{"a": 1'))

print('== JSON extraction')
o, why = PQ.extract(cut, 'plan')
ok('cut off: no fragment handed back, the reason says cut off', o is None and 'cut off before the plan JSON ended' in why, why)
o, why = PQ.extract('Sure: {"plan": "prop", "base": {"w": 4}} done', 'plan')
ok('the object with the wanted field wins over its inner object', o and o.get('plan') == 'prop', o)
o, why = PQ.extract('a set {like this} in prose, then {"verdict": "keep", "score": 8}', 'verdict')
ok('braces in prose do not stop the search', o and o.get('verdict') == 'keep', (o, why))
o, why = PQ.extract('<think>{"verdict": "redo"}</think>```json\n{"verdict": "keep"}\n```', 'verdict')
ok('closed thinking is skipped, code fences are fine', o and o['verdict'] == 'keep', o)
o, why = PQ.extract('{"score": 3}', 'verdict')
ok('no object with the field: the first object', o == {'score': 3})
o, why = PQ.extract('{"verdict": keep}', 'verdict')
ok('unreadable JSON: says it does not parse', o is None and 'does not parse' in why, why)
o, why = PQ.extract('no json here')
ok('no JSON: says so', o is None and 'no JSON object' in why)
ok('retry note names the reason and the label', 'cut off' in PQ.retry_note('it was cut off', 'review') and 'review JSON only' in PQ.retry_note('x', 'review'))

print('== retry cap')
ok('from settings', PQ.rounds({'voxplan_rounds': 6}, 'voxplan_rounds', 4) == 6)
ok('missing: default', PQ.rounds({}, 'voxplan_rounds', 4) == 4)
ok('bad value: default', PQ.rounds({'voxplan_rounds': 'many'}, 'voxplan_rounds', 4) == 4)
ok('kept between 1 and 20', PQ.rounds({'k': 999}, 'k') == 20 and PQ.rounds({'k': -5}, 'k') == 1)

print('== asset review hook (the real panel parts, a stand-in Claude)')
from lbtest import load
ns = load(); ns['DEMO'] = False; root = ns['_ROOT']
job = {'name': 'prop_test', 'set': 'Test', 'height': 1.0, 'desc': 'a test prop', 'folder': os.path.join(root, 'Assets', 'Test', 'prop_test')}
d = os.path.join(ns['QUEUE'], 'State', job['name']); os.makedirs(d, exist_ok=True); os.makedirs(job['folder'], exist_ok=True)
open(os.path.join(d, 'cut.png'), 'wb').write(b'\x89PNG\r\n\x1a\n' + b'0' * 64)
ns['mesh_check_stale'] = lambda j, dd: False
ns['claude_review_renders'] = lambda j, dd: []
ns['usage_add'] = lambda *a, **k: None
GOOD = 'Here is my review: {"score": 4, "verdict": "redo shape", "problems": ["legs merge"], "note": "four separate legs", "checks": {"flat_card": false}}'
CUT = 'Looking closely at the back render {"score": 4, "verdict": "redo shape", "problems": ["legs merge", "the seat is a'
calls = []
def fake(answers):
    def claude_once(msgs, model, max_tokens, timeout):
        calls.append(msgs); return answers[min(len(calls) - 1, len(answers) - 1)]
    return claude_once
ns['claude_once'] = fake([GOOD]); calls.clear()
r = ns['claude_review_one'](job)
ok('a normal answer: same review as before', r['score'] == 4 and r['verdict'] == 'redo shape' and r['note'] == 'four separate legs' and len(calls) == 1, r.get('verdict'))
ns['CFG'].pop('review_retry_cutoff', None)
ns['claude_once'] = fake([CUT, GOOD]); calls.clear()
try: ns['claude_review_one'](job); err = ''
except RuntimeError as e: err = str(e)
ok('cut off, setting off (default): one ask, the error says cut off', 'cut off before the review JSON ended' in err and len(calls) == 1, err[:120])
ns['CFG']['review_retry_cutoff'] = True
ns['claude_once'] = fake([CUT, GOOD]); calls.clear()
r = ns['claude_review_one'](job)
ok('cut off, setting on: asks once more and uses that answer', r['verdict'] == 'redo shape' and len(calls) == 2, len(calls))
ok('the second ask says why and asks for JSON only', 'cut off' in str(calls[1][-1]['content']) and 'review JSON only' in str(calls[1][-1]['content']))
ns['claude_once'] = fake([CUT, CUT]); calls.clear()
try: ns['claude_review_one'](job); err = ''
except RuntimeError as e: err = str(e)
ok('cut off twice: stops after one retry (the loop counts it as a failed try)', err and len(calls) == 2, len(calls))
ok('setting in the panel state and the save route', "'review_retry_cutoff'" in open(os.path.join(PANEL, 'parts', '90_web.py'), encoding='utf-8').read()
   and "'retry_cutoff'" in open(os.path.join(PANEL, 'parts', '60_swaps_runner_plans.py'), encoding='utf-8').read()
   and 'data-cl="review_retry_cutoff"' in open(os.path.join(PANEL, 'panel.html'), encoding='utf-8').read())

print('== voxel plans use the shared module')
if 'vp_extract' in ns:
    ok('vp_extract = pipeline_qa.extract(..., "plan")', ns['vp_extract'](cut) == PQ.extract(cut, 'plan'))
    ok('vp_qa_lines = pipeline_qa.qa_lines', ns['vp_qa_lines'](QA_FAIL) == PQ.qa_lines(QA_FAIL))
else:
    src = open(os.path.join(PANEL, 'plugins', 'voxel-studio', 'parts', '89zt_voxplan.py'), encoding='utf-8').read()
    ok('voxel-studio calls the shared module', "PQ.extract(text, 'plan')" in src and 'PQ.qa_lines(text)' in src)
ok('the module has no PC names or fixed paths', not any(w in open(os.path.join(PANEL, 'pipeline_qa.py'), encoding='utf-8').read() for w in ('C:\\', 'DESKTOP-', 'LocalAI')))
ok('the public build copies it', "'pipeline_qa.py'" in open(os.path.join(PANEL, '..', 'Tools', 'Build-Setup-Folder.ps1'), encoding='utf-8-sig').read())

print('\n%d/%d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)

"""t_voxplan_loop.py - tests for the plan-writer loop in Panel\\plugins\\voxel-studio\\parts\\89zt_voxplan.py, without
Local-Brain running.
Two Dec 4 fixes found in the writer bake-off:
  1. a QA fail went back to the writer blank ("failed the kit's QA: " and nothing), because qa.format_report prints
     findings as "  [FAIL] ..." and the loop only kept lines starting with "FAIL";
  2. the plan's "note" was asked for but never required;
  3. an answer cut off mid-plan handed back the plan's inner "base" object as the plan ("plan: None is not a plan type").
The writer, the checker and the build are stand-ins here: nothing is built and no tokens are spent.

    python Tools\\tests\\voxplan\\t_voxplan_loop.py
"""
import os, sys, json, time, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PARTS = os.path.normpath(os.path.join(HERE, '..', '..', '..', 'Panel', 'plugins', 'voxel-studio', 'parts'))   # the add-on's parts (modular merge)
TMP = tempfile.mkdtemp(prefix='t_voxplan_loop_')
RESULTS = []

# what vox_plan.py prints for a failed build (copied from a real run: thoth b1 x_lamp, Dec 4)
QA_FAIL_TEXT = """QA StreetLamp_2050s (prop): FAIL  (1 fail, 0 warn)
  [FAIL] floating part: 48 voxels at x0-3 y36-39 z2-5
  [INFO] 0.50 m footprint, 2.50 m tall, 6 colours, surface noise 0.39, 232 voxels
  StreetLamp_2050s               4 x  40 x   8 voxels  (0.25 x 2.50 x 0.50 m)  136 faces
built in 0.3 s -> F:\\Cluster\\voxpipe-plans\\out\\VoxPlans_HD
EXIT 1"""
QA_PASS_TEXT = """QA StreetLamp_2050s (prop): PASS  (0 fail, 1 warn)
  [WARN] only 3 colours - looks flat; add shade/highlight tones
EXIT 0"""


def load():
    g = {'__name__': 'voxplan_loop_test', 'J': os.path.join, 'ROOT': TMP, 'HERE': PARTS, 'CFG': {}, 'os': os, 'json': json, 'time': time,
         'save_json': lambda p, o: json.dump(o, open(p, 'w', encoding='utf-8'), indent=1),
         'load_json': lambda p, d: json.load(open(p, encoding='utf-8')) if os.path.isfile(p) else d,
         'claude_ready': lambda: True, 'node_run': lambda *a, **k: {}, 'chat_once': None, 'claude_once': None,
         'ext_runner_tool': lambda n, f: None, 'ext_busy_check': lambda f: None, 'ext_route': lambda *a: None,
         'ext_page_script': lambda p: None, 'is_owner': lambda: True, 'plog': lambda *a: None,
         'site': lambda p, d=None: d}                              # site.json stand-in (the add-on reads its cluster from it)
    os.makedirs(os.path.join(TMP, 'Logs'), exist_ok=True)
    p = os.path.join(PARTS, '89zt_voxplan.py')
    exec(compile(open(p, encoding='utf-8').read(), p, 'exec'), g)
    return g


def test(fn):
    try: msg = fn(); ok = True
    except AssertionError as e: ok, msg = False, str(e)
    except Exception as e: ok, msg = False, '%s: %s' % (type(e).__name__, e)
    RESULTS.append(ok); print('%s  %-24s %s' % ('PASS' if ok else 'FAIL', fn.__name__, msg or ''), flush=True)


def t_qa_lines():
    g = load()
    q = g['vp_qa_lines'](QA_FAIL_TEXT)
    assert q[0].startswith('QA StreetLamp_2050s'), q
    assert '[FAIL] floating part: 48 voxels at x0-3 y36-39 z2-5' in q, q
    assert not any('[INFO]' in l for l in q), q
    return '%d lines kept: head + [FAIL]' % len(q)


def t_qa_problem_has_reason():
    g = load()
    p = g['vp_qa_problem']({'status': 'FAIL', 'qa': g['vp_qa_lines'](QA_FAIL_TEXT), 'text': QA_FAIL_TEXT})
    assert p.endswith('floating part: 48 voxels at x0-3 y36-39 z2-5'), p
    p2 = g['vp_qa_problem']({'status': 'FAIL', 'qa': [], 'text': 'Traceback ...\nKeyError: kind'})
    assert 'KeyError' in p2, p2
    return p[:80] + '...'


def t_note_required():
    g = load()
    assert g['vp_note_problem']({'note': 'all as asked'}) is None
    assert g['vp_note_problem']({'note': '  '}) and g['vp_note_problem']({})
    return 'missing or blank note is a problem'


# a real cut-off answer (minerva b3 p_cop round 3): the plan's "base" was handed back as if it were the plan
CUT_REPLY = """```json
{
  "plan": "parts",
  "name": "Police_Officer_1920s",
  "kind": "prop",
  "base": {
    "part": "base.blocks",
    "width_m": 0.75,
    "height_m": 1.75,
    "length_m": 0.75
  },
  "blocks": [
    {
      "part": "block.rbox",
      "at": [0, 0, 0],
      "size": [0.25, 0.25, 0.25],
      "colour": "black"""


def t_extract():
    g = load(); ex = g['vp_extract']
    p, why = ex(CUT_REPLY)
    assert p is None and 'cut off' in why, (p, why)
    p, why = ex('I will set the base to {"part": "base.blocks", "width_m": 1} and then:\n```json\n{"plan": "parts", "name": "A", "base": {"part": "base.blocks"}}\n```')
    assert p and p.get('name') == 'A', (p, why)
    p, why = ex('<think>maybe {"plan": "set"} ... no</think>{"plan": "config", "name": "B", "builder": "x"}')
    assert p and p['name'] == 'B', p
    p, why = ex('<think>working {"plan": "set", "name": "C"} and it never ends')
    assert p is None, p
    p, why = ex('use {x} and {"plan": "set", "name": "D", "place": []}')
    assert p and p['name'] == 'D', (p, why)
    p, why = ex('no json here')
    assert p is None and 'no JSON' in why
    return 'cut-off said as cut-off; plan object wins over fragments, braces in prose, closed thinking'


def run_loop(replies, builds):
    """vp_make with a stand-in writer (replies in order), checker (always OK) and build (results in order)"""
    g = load()
    sent = []
    def ask(writer, msgs):
        sent.append(msgs[-1]['content']); return replies.pop(0)
    g['vp_ask'] = ask
    g['vp_context'] = lambda request, parts=True: {'system': 'sys', 'user': 'make: ' + request, 'prompt_v': 3}
    g['vp_check'] = lambda plan, folder=None: []
    def build(plan, rid, on=None):
        st, text = builds.pop(0)
        return {'status': st, 'qa': g['vp_qa_lines'](text), 'sheet': '', 'text': text, 'on': 'msi', 'vox': ''}
    g['vp_build'] = build
    return g['vp_make']('a 2050s street lamp', writer='local'), sent


def t_loop_sends_qa_reason():
    plan = {'plan': 'parts', 'name': 'StreetLamp_2050s', 'kind': 'prop', 'note': 'all as asked'}
    rec, sent = run_loop([json.dumps(plan)] * 2, [('FAIL', QA_FAIL_TEXT), ('PASS', QA_PASS_TEXT)])
    assert rec['check'] and len(rec['rounds']) == 2, rec['rounds']
    assert 'floating part: 48 voxels' in sent[1], sent[1]
    return 'round 2 prompt carries the [FAIL] finding'


def t_loop_asks_for_note():
    plan = {'plan': 'parts', 'name': 'StreetLamp_2050s', 'kind': 'prop'}
    rec, sent = run_loop([json.dumps(plan), json.dumps(dict(plan, note='all as asked'))], [('PASS', QA_PASS_TEXT)])
    assert rec['check'] and len(rec['rounds']) == 2 and rec['note'] == 'all as asked', rec
    assert '"note"' in sent[1], sent[1]
    assert rec['rounds'][0]['built'] is None, 'no build is spent on a plan without a note'
    return 'round 1 without a note goes back before any build'


if __name__ == '__main__':
    for f in (t_qa_lines, t_qa_problem_has_reason, t_note_required, t_loop_sends_qa_reason, t_loop_asks_for_note, t_extract):
        test(f)
    print('%d/%d PASS' % (sum(RESULTS), len(RESULTS)))
    sys.exit(0 if all(RESULTS) else 1)

"""Tests for the nightly self-triage and the owner's-rules builder. No GPU, no network, no real keys, no real logs:
a temporary Local-Brain folder and a fake AI router."""
import datetime, json, os, shutil, sys, tempfile, types

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(os.path.dirname(HERE))
ok = bad = 0


def check(name, cond):
    global ok, bad
    if cond: ok += 1; print('ok  ', name)
    else: bad += 1; print('FAIL', name)


TMP = tempfile.mkdtemp(prefix='lb-triage-')
os.environ['LOCALAI_ROOT'] = TMP
os.environ['LB_OWNER_NAMES'] = 'Owner'
for d in ('Logs/panel', 'Claude-Tasks/in/failed', 'Keys', 'Library/Claude-History', 'Library/Gemini-History'):
    os.makedirs(os.path.join(TMP, d), exist_ok=True)
now = datetime.datetime.now()
old = now - datetime.timedelta(hours=40)
ts = lambda t: t.strftime('%m-%d %H:%M:%S')
with open(os.path.join(TMP, 'Logs/panel/panel.log'), 'w', encoding='utf-8') as f:
    f.write('%s  phone door error: AttributeError("x")\n' % ts(old))                       # outside the window
    for i in range(5): f.write('%s  phone door error: AttributeError("\'NoneType\' object has no attribute \'get\'") r%d\n' % (ts(now), 1000 + i))
    f.write('%s  all fine here\n' % ts(now))
    f.write('%s  starting a job\nTraceback (most recent call last):\n  File "x.py", line 3\nValueError: bad number\n' % ts(now))
    f.write('%s  upload failed api_key=SECRET123 again\n' % ts(now))
    f.write('%s  error posting {"token": "TOK456"} Authorization: Bearer sk-abcdefghijklmnop ?key=AIzaSyA1234567890abcdefghij pin=4321\n' % ts(now))
with open(os.path.join(TMP, 'Logs/panel/hub-commands.log'), 'w', encoding='utf-8') as f:
    f.write('==== %s  hub command failed: exit 4\n' % ts(now))
with open(os.path.join(TMP, 'Logs/panel/notimes.log'), 'w', encoding='utf-8') as f: f.write('error without a time\n')
with open(os.path.join(TMP, 'Claude-Tasks/in/failed/job1.json'), 'w') as f: f.write('{"task": "build", "error": "exit 2"}')
with open(os.path.join(TMP, 'Keys/secret.txt'), 'w') as f: f.write('NEVER')

sys.path.insert(0, os.path.join(TOOLS, 'triage')); sys.path.insert(0, os.path.join(TOOLS, 'taste'))
import nightly_triage as T
import importlib; importlib.reload(T)
SRC = {'sources': [{'id': 'panel', 'kind': 'log', 'path': 'Logs/panel/panel.log'},
                   {'id': 'failed', 'kind': 'folder', 'path': 'Claude-Tasks/in/failed'},
                   {'id': 'keys', 'kind': 'folder', 'path': 'Keys'},
                   {'id': 'hub', 'kind': 'log', 'path': 'Logs/panel/hub-commands.log'},
                   {'id': 'notimes', 'kind': 'log', 'path': 'Logs/panel/notimes.log'}]}

print('== collect and group')
ev, notes, since, _ = T.collect(24, SRC)
check('only lines inside the window', not any('AttributeError("x")' in e['text'] for e in ev))
check('the failed-task file is found', any(e['source'] == 'failed' for e in ev))
check('the Keys folder is never read', not any('NEVER' in e['text'] or e['source'] == 'keys' for e in ev))
check('a traceback is kept as its last line', any(e['text'] == 'Traceback: ValueError: bad number' for e in ev))
check('a key in a log line is hidden', any('<hidden>' in e['text'] for e in ev) and not any('SECRET123' in e['text'] for e in ev))
check('quoted tokens, Bearer, key= and pins are hidden too', not any(x in e['text'] for e in ev for x in ('TOK456', 'sk-abcdefghijklmnop', 'AIzaSyA1234567890', '4321')))
check('a log whose lines start with ==== still has times', any(e['source'] == 'hub' for e in ev))
check('a log with no times is named in the notes, not skipped silently', any('notimes.log' in n for n in notes))
gs = T.group(ev)
check('the same error with different ids is one group, counted', gs[0]['count'] == 5 and 'phone door' in gs[0]['example'])
check('groups are numbered for the AI', [g['n'] for g in gs] == list(range(1, len(gs) + 1)))


class FakeRouter(types.SimpleNamespace):
    class NoLane(Exception): pass
    def __init__(self, answers):
        super().__init__(); self.answers = list(answers); self.calls = []
    def config(self): return {'lanes': [{'id': 'local-chat', 'leaves_house': False}, {'id': 'groq', 'leaves_house': True}, {'id': 'am5-chat', 'leaves_house': False}]}
    def ask(self, job, prompt, **kw):
        self.calls.append((job, prompt, kw))
        a = self.answers.pop(0)
        if isinstance(a, Exception): raise a
        return {'text': a[1], 'lane': a[0]}


print('== rank and check')
R = FakeRouter([('local-chat', 'ITEM: FIX | G1 | phone door crashes on empty data\nCAUSE: a missing field\nNEXT: read the phone door handler\n'
                 'ITEM: WATCH | G99 | made up item\nCAUSE: x\nNEXT: y'),
                ('am5-chat', '1 KEEP')])
items, lane, why = T.rank(gs, R, False, say=lambda m: None)
Rn = FakeRouter([('local-chat', 'Nothing serious. ITEM: FIX | G1 | phone door crashes\nCAUSE: x\nNEXT: y')])
_i, _l, _w = T.rank(gs, Rn, False, say=lambda m: None)
check('an answer that starts with Nothing but has items is not read as nothing', _i and _i[0]['groups'] == [1])
Rn = FakeRouter([('local-chat', 'NOTHING')])
check('an exact NOTHING is nothing', T.rank(gs, Rn, False, say=lambda m: None)[0] == [])
check('local only: online lanes are left out', 'groq' in R.calls[0][2]['exclude'] and 'local-chat' not in R.calls[0][2]['exclude'])
check('house facts go into the prompt', 'HOUSE FACTS' in R.calls[0][1])
check('an item naming a group that does not exist is dropped', len(items) == 1 and items[0]['groups'] == [1] and items[0]['level'] == 'FIX')
kept, clane, note, dropped = T.check(items, gs, lane, R, False, say=lambda m: None)
check('the check goes to a different model', 'local-chat' in R.calls[1][2]['exclude'] and clane == 'am5-chat' and 'different model' in note)
R5 = FakeRouter([('am5-chat', 'I looked at it.')])
k5, _c, n5, _d = T.check(items, gs, 'local-chat', R5, False, say=lambda m: None)
check('no usable verdict: said so', 'not checked' in n5)
R5 = FakeRouter([('am5-chat', '2 KEEP')])
k5, _c, n5, _d = T.check(items, gs, 'local-chat', R5, False, say=lambda m: None)
check('an item the checker never mentions is marked not checked', k5[0].get('unchecked') and '1 not checked' in n5)
R2 = FakeRouter([FakeRouter.NoLane('none'), ('local-chat', '1 DROP the lines do not show it')])
kept, clane, note, dropped = T.check(items, gs, 'local-chat', R2, False, say=lambda m: None)
check('no other model: a fresh run of the same one, said plainly', 'fresh run of the same model' in note and kept == [] and len(dropped) == 1)

print('== the whole run, with no AI installed')
T.SOURCES = os.path.join(TMP, 'sources.json')
with open(T.SOURCES, 'w') as f: json.dump(SRC, f)
sys.modules['ai_router'] = None                 # import fails like on a PC without the router
res = T.run(24, say=lambda m: None)
md = open(os.path.join(TMP, 'Logs/triage/latest.md'), encoding='utf-8').read()
check('no AI: falls back to the most frequent groups, and says so', res['how'] == 'fallback' and 'not judged' in md and 'phone door' in md)
check('day file and json written', os.path.exists(os.path.join(TMP, 'Logs/triage/%s.json' % now.strftime('%Y-%m-%d'))))
del sys.modules['ai_router']

print('== owner\'s rules')
import build_taste as B
importlib.reload(B)
day = now.strftime('%Y-%m-%d')
with open(os.path.join(TMP, 'Library/Claude-History/%s Proj abc chat.md' % day), 'w', encoding='utf-8') as f:
    f.write('# chat\n\n## Owner (10:00)\n\nno dont write long replies, keep it short please\n\n## Claude (10:01)\n\nOK.\n\n'
            '## Owner (10:02)\n\n<relay from="coordinator"><cited author="user">always give me a bat file instead of commands</cited><note>do X</note></relay>\n\n'
            '## Owner (10:03)\n\nBase directory for this skill: C:\\x\nnever do this\n\n'
            '## Owner (10:04)\n\n<pasted_content id="1">You must never ever</pasted_content>\n\n'
            '## Where it runs automatically\n\nskill text that should never be read as the owner\n\n'
            '## Claude (10:05)\n\nHere is an example:\n```\n## Owner (09:00)\nalways push straight to main please\n```\n\n'
            '## Local Brain (10:06)\n\nyou should never stop the queue, I prefer it\n')
with open(os.path.join(TMP, 'Library/Gemini-History/%s q.md' % day), 'w', encoding='utf-8') as f:
    f.write('# q\n\n## Me\n\nI prefer plain words, stop using jargon\n\n## Gemini\n\nSure.\n')
msgs, files = B.collect(30, {})
texts = [m['text'] for m in msgs]
check('the owner\'s feedback is found in both libraries', 'no dont write long replies, keep it short please' in texts and 'I prefer plain words, stop using jargon' in texts)
check('the owner\'s words quoted in a relay count, the coordinator\'s note does not', 'always give me a bat file instead of commands' in texts and not any('do X' in t for t in texts))
check('skill text, pasted documents and section headings are not the owner', not any('Base directory' in t or 'never ever' in t or 'skill text' in t for t in texts))
check('Claude\'s turns are never read', not any(t == 'OK.' for t in texts))
check('a speaker line inside a code block does not make the owner speak', not any('push straight to main' in t for t in texts))
check('a speaker who is not listed as the owner is not read (multi-word names too)', not any('stop the queue' in t for t in texts))
part = msgs
ans = ('RULE: Keep replies short. | TOPIC: replies | PROOF: M%d "keep it short please"\n'
       'RULE: Invented rule. | TOPIC: x | PROOF: M%d "words the owner never wrote at all"\n'
       'RULE: Out of range. | TOPIC: x | PROOF: M99 "keep it short"\n'
       'RULE: Scattered words. | TOPIC: x | PROOF: M%d "i to a no it"\n'
       'RULE: No quote. | TOPIC: x | PROOF: M%d') % (texts.index('no dont write long replies, keep it short please') + 1, 1, 1, 1)
rules = B.parse_rules(ans, part)
check('a rule keeps its proof and source file', len(rules) == 1 and rules[0]['rule'] == 'Keep replies short.' and rules[0]['file'].endswith('chat.md'))
check('a made-up quote, scattered words, no quote or a message that does not exist: dropped', [r['rule'] for r in rules] == ['Keep replies short.'])
os.makedirs(B.OUT_DIR, exist_ok=True)
with open(B.NOT_RULES, 'w', encoding='utf-8') as f: f.write('# rules I do not want\nkeep replies short\n')
check('a rule the owner refused is never kept', B.refused('Keep replies short.') and not B.refused('Use bat files.'))
with open(B.NOT_RULES, 'a', encoding='utf-8') as f: f.write('no\n')
check('a tiny line in not-rules does not remove everything', not B.refused('Never push to main.'))
check('a file with an impossible date does not crash', B.chat_day(os.path.join(TMP, '2026-02-30 x.md')) is None)
_e = os.path.join(TMP, 'empty-lb'); os.makedirs(_e)
_keep = (B.LIBS, B.OUT_JSON, B.OUT_MD, B.STATE)
B.LIBS = [_e]; B.OUT_JSON, B.OUT_MD, B.STATE = (os.path.join(_e, n) for n in ('r.json', 'r.md', 's.json'))
R0 = FakeRouter([]); sys.modules['ai_router'] = R0
_r = B.build(30, say=lambda m: None)
check('a fresh install with no chats asks no AI and writes no rules', _r is None and R0.calls == [] and not os.path.exists(B.OUT_MD))
del sys.modules['ai_router']; B.LIBS, B.OUT_JSON, B.OUT_MD, B.STATE = _keep

ans2 = ans + '\nRULE: Give a .bat file. | TOPIC: tools | PROOF: M%d "give me a bat file"' % (texts.index('always give me a bat file instead of commands') + 1)
R3 = FakeRouter([('local-chat', ans2)] +[('local-chat', 'RULE: Always give a .bat file. | TOPIC: tools | COUNT: 2 | PROOF: "give me a bat file" | DATE: %s\n'
                                           'RULE: Made up in the merge. | TOPIC: x | COUNT: 9 | PROOF: "words nobody said" | DATE: x' % day),
                                          ('local-chat', 'GUESS: wants to do things himself, by double-click | BECAUSE: bat files, plain words')])
sys.modules['ai_router'] = R3
res = B.build(30, say=lambda m: None)
md = open(B.OUT_MD, encoding='utf-8').read()
check('three passes: extract (local only), merge, hidden', [c[0] for c in R3.calls] == ['bulk', 'long-text', 'deep'] and all('groq' in c[2]['exclude'] for c in R3.calls))
check('the rules file shows rules by topic with proof, and guesses apart', '## Tools' in md and 'Always give a .bat file.' in md and '## Guesses' in md)
check('a rule the merge invented (proof never seen) is dropped', 'Made up in the merge' not in md)
st = json.load(open(B.STATE, encoding='utf-8'))
check('the chats read are remembered', len(st['files']) == 2)
R4 = FakeRouter([]); sys.modules['ai_router'] = R4
B.build(30, say=lambda m: None)
check('a second run with no new chats asks no AI', R4.calls == [])
del sys.modules['ai_router']

shutil.rmtree(TMP, ignore_errors=True)
print('\n%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)

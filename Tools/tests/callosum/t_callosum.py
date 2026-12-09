# Corpus Callosum helper tests (Nov 26): Tools\callosum.py on a temp board folder. Claim / conflict / force, wildcards,
# stale after done_by + 15 min, overdue still counts, release / extend, messages never overwrite, broken files, bad names,
# and the command line's exit codes. Run: python Tools\tests\callosum\t_callosum.py
import os, sys, json, tempfile, datetime as dt, io, contextlib
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..'))
# Dec 8: callosum.py reads its part tables from <LOCALAI_ROOT>\Panel\site.json (cluster.callosum_parts); the tests give it
# a temp one with the table the code used to have
TABLE = {'cards': {'dell': ['p40', 'm40', '1660'], 'am5': ['5060', '2060s', 'igpu'], 'z440': ['m40'], 'msi': ['3060', 'igpu']},
         'services': {'dell': ['llama', 'comfyui', 'queue', 'runner'], 'am5': ['glia', 'lmstudio'], 'z440': ['glia'], 'msi': ['glia', 'lmstudio']},
         'unity_cards': {'am5': ['2060s', 'igpu', '5060'], 'msi': ['igpu', '3060'], 'dell': ['1660']},
         'open_pcs': ['thin', 'surface', 'shop', 'robot']}
_site_root = tempfile.mkdtemp(prefix='cbs_'); os.makedirs(os.path.join(_site_root, 'Panel'))
with open(os.path.join(_site_root, 'Panel', 'site.json'), 'w', encoding='utf-8') as _f: json.dump({'cluster': {'callosum_parts': TABLE}}, _f)
os.environ['LOCALAI_ROOT'] = _site_root
import callosum as C
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
root = tempfile.mkdtemp(prefix='cbt_')
J = os.path.join
now = C.now_dt()
def put(chat, holds, mins_from_now, doing='x'):
    """write a chat file directly with done_by = now + mins (negative = in the past)"""
    C.ensure(root)
    e = {'chat': chat, 'pc': 'pc1', 'doing': doing, 'holds': holds, 'since': C.iso(now), 'done_by': C.iso(now + dt.timedelta(minutes=mins_from_now)), 'note': ''}
    with open(J(root, 'chats', chat + '.json'), 'w', encoding='utf-8') as f: json.dump(e, f)
def cli(*a):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf): code = C.main(['--root', root] + list(a))
    return code, buf.getvalue()

# ---- claim and conflicts
good, e, conf = C.claim('kc-chat', ['z440:unity', 'AM5:5060'], 'walk test', mins=25, root=root)
ok('claim: written, names lower-cased', good and e['holds'] == ['z440:unity', 'am5:5060'] and os.path.isfile(J(root, 'chats', 'kc-chat.json')))
ok('claim: done_by about 25 min out', 24 <= C.board(root)[0]['mins_left'] <= 25)
good, e2, conf = C.claim('paint-chat', ['am5:5060'], 'paint', mins=10, root=root)
ok('conflict: refused, says who', not good and conf and conf[0]['chat'] == 'kc-chat' and not os.path.exists(J(root, 'chats', 'paint-chat.json')))
good, e2, conf = C.claim('paint-chat', ['am5:2060s'], 'paint', mins=10, root=root)
ok('other card on the same PC: fine', good and not conf)
good, _, conf = C.claim('kc-chat', ['am5:5060'], root=root)
ok('own hold again: no conflict with yourself', good and not conf)
good, e3, conf = C.claim('x-chat', ['am5:*'], root=root)
ok('wildcard am5:* clashes with a held am5 card', not good and {c['chat'] for c in conf} == {'kc-chat', 'paint-chat'})
good, e3, conf = C.claim('x-chat', ['am5:5060'], 'forced', mins=5, force=True, root=root)
ok('--force claims anyway and reports what it overrode', good and conf and e3['holds'] == ['am5:5060'])
ok('who_has lists both holders now', {x['chat'] for x in C.who_has('am5:5060', root)} == {'kc-chat', 'x-chat'})
ok('who_has exclude leaves yourself out', {x['chat'] for x in C.who_has('am5:5060', root, exclude='kc-chat')} == {'x-chat'})

# ---- adding a hold keeps the longer done_by; release
C.claim('kc-chat', ['z440:blender'], root=root)                     # no --mins: default 30, but the old 25-min claim is kept as is or longer
k = C.read_chat('kc-chat', root)
ok('adding a hold keeps the earlier holds', k['holds'] == ['z440:unity', 'am5:5060', 'z440:blender'])
ok('adding a hold keeps doing and since', k['doing'] == 'walk test' and k['since'])
C.release('kc-chat', ['am5:5060'], root=root)
k = C.read_chat('kc-chat', root)
ok('release one: the rest stay', k['holds'] == ['z440:unity', 'z440:blender'] and k['doing'] == 'walk test')
C.release('kc-chat', root=root)
k = C.read_chat('kc-chat', root)
ok('release all: idle, file kept', k['holds'] == [] and k['doing'] == 'idle' and C.status(k)[0] == 'idle')
ok('release of a chat with no file: None, nothing created', C.release('nobody', root=root) is None and not os.path.exists(J(root, 'chats', 'nobody.json')))

# ---- stale / overdue
put('old-chat', ['z440:m40'], -20)
put('late-chat', ['msi:3060'], -5)
b = {e['chat']: e for e in C.board(root)}
ok('done_by 20 min ago: stale', b['old-chat']['status'] == 'stale' and 'left behind' in b['old-chat']['why'])
ok('done_by 5 min ago: still live (overdue)', b['late-chat']['status'] == 'live' and 'overdue' in b['late-chat']['why'])
good, _, conf = C.claim('kc-chat', ['z440:m40'], mins=5, root=root)
ok('a stale hold does not block a claim', good and not conf)
good, _, conf = C.claim('kc-chat', ['msi:3060'], mins=5, root=root)
ok('an overdue hold still blocks', not good)
put('stale-me', ['dell:p40'], -30)
C.claim('stale-me', ['dell:m40'], mins=10, root=root)
ok('own stale holds are not carried into a new claim', C.read_chat('stale-me', root)['holds'] == ['dell:m40'])
put('nodate', ['dell:1660'], 0); p = J(root, 'chats', 'nodate.json'); d = json.load(open(p)); d['done_by'] = 'soon'; json.dump(d, open(p, 'w'))
ok('unreadable done_by: stale, does not block', C.status(C.read_chat('nodate', root))[0] == 'stale' and not C.who_has('dell:1660', root))

# ---- board order, broken file
open(J(root, 'chats', 'broken.json'), 'w').write('{not json')
b = C.board(root)
ok('broken file shows as broken, board still works', any(e['chat'] == 'broken' and e['status'] == 'broken' for e in b))
st = [e['status'] for e in b]
ok('order: live, stale, broken, idle', st == sorted(st, key=lambda s: {'live': 0, 'stale': 1, 'broken': 2, 'idle': 3}[s]), st)
C.post('lb-cards', ['am5:2060s'], 'picture x', now + dt.timedelta(minutes=10), root=root)
ok('lb-* files are marked as Local-Brain jobs', [e for e in C.board(root) if e['chat'] == 'lb-cards'][0]['panel_job'])

# ---- extend
C.claim('ext-chat', ['shop:printer'], mins=5, root=root)
C.extend('ext-chat', mins=60, root=root)
ok('extend pushes done_by out', 59 <= [e for e in C.board(root) if e['chat'] == 'ext-chat'][0]['mins_left'] <= 60)
try: C.extend('never-claimed', mins=5, root=root); ok('extend without a file raises', False)
except ValueError: ok('extend without a file raises', True)

# ---- names
for bad in ('../evil', 'a/b', 'C:\\x', '', 'A' * 60):
    try: C.chat_name(bad); ok('bad chat name refused: %r' % bad[:12], False)
    except ValueError: ok('bad chat name refused: %r' % bad[:12], True)
for bad in ('unity', 'z440', '../x:y', 'a:b/c'):
    try: C.hold_name(bad); ok('bad resource refused: %r' % bad, False)
    except ValueError: ok('bad resource refused: %r' % bad, True)
ok('unknown names are listed (allowed with a note)', C.unknown_names(['z440:unity', 'z440:gpu7', 'thin:anything']) == ['z440:gpu7'])
try: C.claim('kc-chat', ['z440:cpu'], until='25:99', root=root); ok('bad --until refused before writing', False)
except ValueError: ok('bad --until refused before writing', 'z440:cpu' not in C.read_chat('kc-chat', root)['holds'])

# ---- time
ref = now.replace(hour=23, minute=0, second=0, microsecond=0)
ok('HH:MM later today', C.parse_time('23:30', ref) == ref.replace(minute=30))
ok('HH:MM already gone by over an hour = tomorrow', C.parse_time('02:00', ref).day != ref.day)
ok('ISO with offset parses', C.parse_time('2026-11-22T15:28-05:00').utcoffset() == dt.timedelta(hours=-5))
ok('ISO without offset = local', C.parse_time('2026-11-22T15:28').tzinfo is not None)

# ---- messages
p1 = C.message('paint-chat', 'kc-chat', 'z440:unity', '10 min build', '16:00', root=root)
p2 = C.message('paint-chat', 'kc-chat', 'z440:unity', 'again', root=root)
ok('two messages in one minute: two files, none overwritten', p1 != p2 and os.path.isfile(p1) and os.path.isfile(p2))
m = C.inbox('kc-chat', root)
ok('inbox reads them with from / about / want', len(m) == 2 and m[0]['from'] == 'paint-chat' and m[0]['want'] == '10 min build')
ok('inbox --done moves them to read\\', C.inbox_done('kc-chat', root) == 2 and not C.inbox('kc-chat', root) and len(os.listdir(J(root, 'inbox', 'kc-chat', 'read'))) == 2)

# ---- command line
code, out = cli('check', 'msi:3060')
ok('cli check: taken -> exit 1 and says who', code == 1 and 'late-chat' in out, out.strip())
code, out = cli('check', 'dell:llama')
ok('cli check: free -> exit 0', code == 0 and 'free' in out)
code, out = cli('check', 'msi:3060', '--me', 'late-chat')
ok('cli check --me: own hold does not count', code == 0)
code, out = cli('claim', 'cli-chat', 'msi:3060', '--mins', '5')
ok('cli claim taken -> exit 2, nothing written, hint to message', code == 2 and 'message' in out and not os.path.exists(J(root, 'chats', 'cli-chat.json')))
code, out = cli('claim', 'cli-chat', 'dell:llama', '--until', '23:59', '--doing', 'model test')
ok('cli claim free -> exit 0', code == 0 and 'claimed' in out, out.strip())
code, out = cli('claim', '../bad', 'dell:llama')
ok('cli bad name -> exit 3, no traceback', code == 3 and 'error' in out)
code, out = cli('list')
ok('cli list shows live and stale and the stale hint', 'LIVE' in out and 'stale' in out and 'treat as free' in out)
code, out = cli('list', '--json')
ok('cli list --json is JSON', isinstance(json.loads(out), list))
code, out = cli('release', 'cli-chat')
ok('cli release', code == 0 and 'idle' in out)
code, out = cli('message', 'a-chat', 'b-chat', '--about', 'dell:p40', '--want', 'one picture')
code2, out2 = cli('inbox', 'b-chat', '--json')
ok('cli message + inbox --json', code == 0 and json.loads(out2)[0]['about'] == 'dell:p40')
# ---- Dec 3 (part holds): the same parts on every PC, the free view, the Unity card note
for f in os.listdir(J(root, 'chats')): os.remove(J(root, 'chats', f))
old_names = {'dell:p40', 'dell:m40', 'dell:1660', 'dell:llama', 'dell:comfyui', 'dell:queue', 'dell:runner', 'dell:blender', 'am5:5060', 'am5:2060s',
             'am5:lmstudio', 'z440:m40', 'z440:unity', 'z440:blender', 'z440:cpu', 'msi:3060', 'msi:lmstudio', 'panel-restart'}
ok('every old resource name is still known', old_names <= C.KNOWN, old_names - C.KNOWN)
ok('each PC has cpu, unity and blender; AM5 and MSI an igpu', all('%s:%s' % (pc, x) in C.KNOWN for pc in C.PARTS for x in ('cpu', 'unity', 'blender'))
   and 'am5:igpu' in C.KNOWN and 'msi:igpu' in C.KNOWN and not C.unknown_names(['am5:unity', 'am5:igpu', 'msi:unity']))
put('lb-cards', ['am5:5060'], 10, 'paint on the 5060')
good, e, conf = C.claim('kc-video', ['am5:unity', 'am5:2060s'], 'unity side build', mins=30, root=root)
ok('a Unity build on the 2060S beside a paint job on the 5060: no clash', good and not conf)
fr = {r['resource']: r for r in C.free('am5', root)}
ok('free am5: 5060, 2060s and unity held (by whom), igpu / cpu / blender free',
   not fr['am5:5060']['free'] and fr['am5:5060']['chat'] == 'lb-cards' and fr['am5:2060s']['chat'] == 'kc-video' and not fr['am5:unity']['free']
   and fr['am5:igpu']['free'] and fr['am5:cpu']['free'] and fr['am5:blender']['free'], fr)
put('odd-chat', ['am5:test'], 10)
ok('free: a held name outside the table is listed too', C.free('AM5', root)[-1]['resource'] == 'am5:test' and not C.free('am5', root)[-1]['free'])
put('stale-chat', ['am5:igpu'], -30)
ok('free: a stale hold counts as free', {r['resource']: r for r in C.free('am5', root)}['am5:igpu']['free'])
put('all-chat', ['z440:*'], 10, 'windows update')
ok('free: a live z440:* hold takes every part of the Z440', all(not r['free'] and r['chat'] == 'all-chat' for r in C.free('z440', root)) and C.free('z440', root))
ok('free: a PC with nothing held and no table entry gives no rows', C.free('thin', root) == [])
code, out = cli('free', 'am5')
ok('cli free am5: one line of free parts, one line per held part', code == 0 and 'AM5   free: igpu, cpu, blender, glia, lmstudio' in out and 'HELD am5:2060s' in out and 'kc-video' in out, out)
code, out = cli('free', '--json')
ok('cli free --json (no PC): every PC of the table', code == 0 and set(json.loads(out)) == set(C.PARTS))
ok('unity note: am5:unity alone asks for the card', len(C.unity_card_note(['am5:unity'])) == 1 and 'am5:igpu' in C.unity_card_note(['am5:unity'])[0])
ok('unity note: none with a card, the igpu, am5:* or a card already held; none on a one-card PC',
   not C.unity_card_note(['am5:unity', 'am5:2060s']) and not C.unity_card_note(['am5:unity', 'am5:igpu']) and not C.unity_card_note(['am5:unity', 'am5:*'])
   and not C.unity_card_note(['am5:unity'], ['am5:5060']) and not C.unity_card_note(['z440:unity']))
code, out = cli('claim', 'kc-b', 'msi:unity', '--mins', '5')
ok('cli claim msi:unity alone: claimed, with the note', code == 0 and 'does not say which card' in out and 'claimed: msi:unity' in out, out)
code, out = cli('claim', 'kc-c', 'dell:unity', 'dell:1660', '--mins', '5')
ok('cli claim dell:unity + dell:1660: no note', code == 0 and 'note:' not in out, out)
# ---- Dec 3: pick = the card for a Unity run is chosen from what is free
for f in os.listdir(J(root, 'chats')): os.remove(J(root, 'chats', f))
good, card, e, why = C.pick('kc-a', 'am5', 'walk test', mins=20, root=root)
ok('pick am5, all free: unity + the spare card (2060s), not the 5060', good and card == '2060s' and e['holds'] == ['am5:unity', 'am5:2060s'], (card, e, why))
good, card, e, why = C.pick('kc-b', 'am5', root=root)
ok('a second Unity run on the same PC is refused, nothing written', not good and 'am5:unity is held by kc-a' in why and not os.path.exists(J(root, 'chats', 'kc-b.json')), why)
C.release('kc-a', root=root); put('lb-tagteam', ['am5:2060s'], 10)
good, card, e, why = C.pick('kc-a', 'am5', mins=20, root=root)
ok('the 2060S is busy: the igpu is next', good and card == 'igpu' and e['holds'] == ['am5:unity', 'am5:igpu'], (card, why))
C.release('kc-a', root=root); put('lb-cards', ['am5:5060'], 10); put('x-chat', ['am5:igpu'], 10)
good, card, e, why = C.pick('kc-a', 'am5', root=root)
ok('every card held: nothing claimed, says so', not good and 'every card' in why and not (C.read_chat('kc-a', root) or {}).get('holds'), why)
good, card, e, why = C.pick('kc-a', 'am5', mins=5, root=root, want=['igpu', '2060s'])
ok('still nothing with an own order when those are held', not good)
for c in ('lb-cards', 'x-chat', 'lb-tagteam'): C.release(c, root=root)
good, card, e, why = C.pick('kc-a', 'am5', mins=5, root=root, want=['igpu', '2060s'])
ok('own order (--want igpu 2060s): the igpu first', good and card == 'igpu')
good, card, e, why = C.pick('kc-z', 'z440', mins=5, root=root)
ok('a PC with one card: z440:unity only', good and card == '' and e['holds'] == ['z440:unity'])
good, card, e, why = C.pick('kc-m', 'msi', mins=5, root=root)
ok('msi: the igpu before the 3060', good and card == 'igpu')
code, out = cli('pick', 'kc-d', 'dell', '--mins', '5', '--json')
ok('cli pick --json: dell gets the 1660', code == 0 and json.loads(out)['card'] == '1660' and json.loads(out)['holds'] == ['dell:unity', 'dell:1660'], out)
code, out = cli('pick', 'kc-e', 'dell', '--mins', '5')
ok('cli pick while taken: exit 2', code == 2 and 'Nothing claimed' in out, out)
ok('every Unity card is a real card of that PC', all(c in C.CARDS[pc] for pc, cs in C.UNITY_CARDS.items() for c in cs))
leftovers = [f for f in os.listdir(J(root, 'chats')) if '.tmp-' in f]
ok('no temp files left behind', not leftovers, leftovers)

# ---- Dec 8: a fresh install (no site.json, no table): empty tables, any name accepted without a note, claim / pick / release work
import importlib.util
os.environ['LOCALAI_ROOT'] = tempfile.mkdtemp(prefix='cbf_')
_sp = importlib.util.spec_from_file_location('callosum_fresh', os.path.join(HERE, '..', '..', 'callosum.py'))
F = importlib.util.module_from_spec(_sp); _sp.loader.exec_module(F)
froot = tempfile.mkdtemp(prefix='cbt_fresh_')
ok('fresh install: empty tables', F.CARDS == {} and F.PARTS == {} and F.UNITY_CARDS == {} and F.OPEN_PCS == set() and F.KNOWN == {'panel-restart'})
ok('fresh install: no unknown-name notes', F.unknown_names(['box1:gpu', 'box2:unity']) == [])
g1, e1, _ = F.claim('t-chat', ['box1:gpu'], 'x', mins=5, root=froot)
okp, card, e2, why = F.pick('t-chat2', 'box2', 'y', mins=5, root=froot)
ok('fresh install: claim and pick (unity only) work', g1 and okp and e2['holds'] == ['box2:unity'], (card, why))
F.release('t-chat', root=froot)
ok('fresh install: release works, free lists what is held', not F.read_chat('t-chat', froot)['holds'] and [r['resource'] for r in F.free('box2', froot)] == ['box2:unity'])

print('\n%d/%d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)

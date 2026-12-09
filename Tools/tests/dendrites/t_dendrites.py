# t_dendrites.py - Dendrites core (Panel\parts\94n_dendrites.py, Dec 8 2026).
# Demo panel parts in a temp folder: every lane is a stand-in, no model, no network, nothing real is touched.
import os, sys, json, time, threading
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'stack-fixes'))
from lbtest import load
ok = bad = 0
def check(name, cond):
    global ok, bad
    if cond: ok += 1
    else: bad += 1; print('FAIL', name)
def refused(fn, exc=(ValueError, RuntimeError, PermissionError)):
    try: fn(); return False
    except exc: return True

ns = load()
J = os.path.join; ROOT = ns['_ROOT']
ns['is_owner'] = lambda: True
ns['user_may_pay'] = lambda uid=None: True
ns['CFG']['dn_mock_delay'] = 0.02
post = lambda **b: ns['dn_api_post'](None, b)
get = lambda **q: ns['dn_api_get'](None, {k: [v] for k, v in q.items()})
def wait_plan(rid, pid, t=10):
    end = time.time() + t
    while time.time() < end:
        P = ns['dn_get'](rid, pid)
        if P['state'] not in ('running',): return P
        time.sleep(0.03)
    return ns['dn_get'](rid, pid)

print('== plumbing')
check('routes', ('GET', '/api/x/dendrites') in ns['EXT']['routes'] and ('POST', '/api/x/dendrites') in ns['EXT']['routes'])
check('the Update Gate asks Dendrites if it is busy', ns['dn_busy'] in ns['EXT']['busy'])
check('the Haiku seat is there for the easy Claude tier, right after Sonnet, only when named', 'haiku' in ns['ROOM_SEATS'] and ns['ROOM_SEATS']['haiku']['paid'] is True and
      list(ns['ROOM_ORDER']).index('haiku') == list(ns['ROOM_ORDER']).index('sonnet') + 1)
lj = J(ns['HERE'], 'dendrites', 'lanes.json')
check('lanes.json ships, loads, and only names seats (no PC names or paths)', os.path.isfile(lj) and all(s in ns['ROOM_SEATS'] for k in json.load(open(lj))['route'].values() for v in k.values() for s in v))
T = ns['dn_table']()
check('every lane has a family; Agy Opus is Claude family (the model, not the bill)', ns['dn_lane']('agy-opus', T)['family'] == 'claude' and ns['dn_lane']('agy-opus', T)['bill'] == 'google-plan')
check('every kind has all three levels', all(set(T['route'][k]) >= {'easy', 'medium', 'hard'} for k in ns['DN_KINDS']))

js = open(J(ns['HERE'], 'ui', 'x_dendrites.js'), encoding='utf-8').read()
check('the page script is served and registered', '/x/dendrites.js' in ns['EXT']['scripts'] and '/api/x/dendrites' in js)
import re as _re
loose = [m for m in _re.findall(r'\$\{([^}]*)\}', js) if not _re.match(r'\s*(esc|num)\(', m) and not any(k in m for k in ('esc(', 'num(', 'colr(', 'tree(', 'laneSel(', 'branchHtml(', 'planHtml(', 'acts.join', 'arms', 'who(', 'Math.round', 'W}', 'H}', '? ', "'"))]
loose = [m for m in loose if m.strip() not in ('W', 'H', 'lv', 'card', 'arms', 'sel')]
check('every value written into the page goes through esc / num (or is built from escaped parts)', not loose)
print('== plan fields and checks')
pc = ns['dn_plan_check']
good = {'goal': 'g', 'branches': [{'id': 'a', 'kind': 'code', 'level': 'easy', 'task': 't'}, {'id': 'b', 'kind': 'lore', 'level': 'hard', 'task': 't', 'needs': ['a']}]}
p, e = pc(good); check('a good plan passes', not e and [b['id'] for b in p['branches']] == ['a', 'b'])
check('unknown needs ids are refused', any('not in the plan' in x for x in pc({'goal': 'g', 'branches': [{'id': 'a', 'task': 't', 'needs': ['zz']}]})[1]))
check('a loop is refused', any('loop' in x for x in pc({'goal': 'g', 'branches': [{'id': 'a', 'task': 't', 'needs': ['b']}, {'id': 'b', 'task': 't', 'needs': ['c']}, {'id': 'c', 'task': 't', 'needs': ['a']}]})[1]))
check('waiting on itself is refused', any('itself' in x for x in pc({'goal': 'g', 'branches': [{'id': 'a', 'task': 't', 'needs': ['a']}]})[1]))
check('too many branches is refused', any('at most' in x for x in pc({'goal': 'g', 'branches': [{'id': str(i), 'task': 't'} for i in range(12)]}, 8)[1]))
check('a wrong kind is named', any('kind' in x for x in pc({'goal': 'g', 'branches': [{'id': 'a', 'task': 't', 'kind': 'dance'}]})[1]))
check('no level: worked out from the task text', pc({'goal': 'g', 'branches': [{'id': 'a', 'task': 'hi'}]})[0]['branches'][0]['level'] in ('easy', 'medium', 'hard'))
check('no goal / no branches refused', pc({'branches': []})[1] and pc('x')[1])

print('== routing (Thalamus)')
P0 = {'profile': 'balanced', 'budget': {'money_usd': 0, 'plan_calls': 30}, 'totals': {'plan_calls': 0}}
b = {'kind': 'code', 'level': 'easy', 'task': 't'}
r = ns['dn_route'](b, P0); check('easy code goes to the first free lane of its row (Minerva)', r['lane'] == 'minerva' and r['climb'])
r = ns['dn_route'](dict(b, level='hard'), P0); check('hard code goes to Opus', r['lane'] == 'opus')
r = ns['dn_route'](dict(b, level='medium'), dict(P0, profile='best')); check('profile Best starts one tier up', r['lane'] == 'opus')
r = ns['dn_route'](dict(b, kind='lore', level='medium'), dict(P0, profile='thrifty')); check('profile Thrifty puts local / free lanes first', ns['dn_lane'](r['lane'])['bill'] in ('local', 'free'))
_st = ns['room_seat_state']; ns['room_seat_state'] = lambda s: (False, 'off for the test') if s == 'minerva' else _st(s)
r = ns['dn_route'](b, P0); check('a lane that is off is skipped and the card says why', r['lane'] != 'minerva' and ['minerva', 'off for the test'] in r['skipped'])
ns['room_seat_state'] = _st
r = ns['dn_route'](dict(b, level='hard'), dict(P0, totals={'plan_calls': 30})); check('over the plan-call budget: plan seats are skipped ("skipped: budget")', not ns['dn_lane'](r['lane'])['plan'] and any('budget' in w for _, w in r['skipped']))
r = ns['dn_route'](dict(b, level='hard'), dict(P0, local_only=True)); check('local only: only lanes on this PC', ns['dn_lane'](r['lane'])['bill'] == 'local')
ns['room_paid'] = (lambda f: (lambda s: True if s == 'openrouter' else f(s)))(ns['room_paid'])
check('a lane that costs money is never used with the $0 budget', ns['dn_free']('openrouter', P0, T)[0] is False)
check('agent-mode seats (GPT through codex) are not branch lanes yet', ns['dn_free']('gpt', P0, T)[0] is False)
c, same = ns['dn_checker']({'lane': 'opus', 'level': 'hard'}, dict(P0, on_card=['opus']))
check('the checker is from another family than the worker', c and ns['dn_lane'](c)['family'] != 'claude' and same is False)
_inst = ns['room_seat_installed']; ns['room_seat_installed'] = lambda s: s == 'minerva'
c, same = ns['dn_checker']({'lane': 'minerva', 'level': 'easy'}, P0)
check('only one family here: a fresh same-family check, labelled so', c == 'minerva' and same is True)
ns['room_seat_installed'] = _inst

print('== Branch it -> plan card -> approve -> run -> report back')
R = ns['room_get']('war-room'); R['roles'] = {'agy-opus': 'lead architect: propose the design', 'gemini': 'critic'}; R['checked'] = ['minerva', 'gemini', 'agy-opus']
ns['room_add'](R, ns['OWNER_ID'], 'Let us build the night shop: UI code, a sign blurb, then a review.')
check('the lead is the preset\'s lead seat', ns['dn_lead'](R) == 'agy-opus')
r = post(action='branch', room='war-room')
P = r['plan']; pid = P['id']
check('Branch it makes a plan card with lanes, why, estimates and climb lanes', P['state'] == 'card' and len(P['branches']) == 3 and all(b['lane'] and b['why'] and b['estimate']['words'] for b in P['branches']))
check('the card lists the plan seats that approving names', isinstance(P['plan_seats'], list))
check('a line in the room says the card is ready', 'Plan card ready' in R['lines'][-1]['text'])
check('plan.json is on disk', os.path.isfile(J(ROOT, 'Chats', 'rooms', 'war-room.dendrites', pid, 'plan.json')))
check('Retry before Approve is not a thing; changing a lane is', refused(lambda: post(action='set', room='war-room', plan=pid, branch='9', lane='minerva')))
post(action='set', room='war-room', plan=pid, branch='2', lane='groq')
check('you can pick a lane by hand', next(b for b in get(room='war-room')['plans'][0]['branches'] if b['id'] == '2')['lane'] == 'groq')
check('dropping a branch another one waits on is refused', refused(lambda: post(action='set', room='war-room', plan=pid, branch='1', drop=True)))
post(action='profile', room='war-room', plan=pid, profile='thrifty')
check('the profile is set on the card', get(room='war-room')['plans'][0]['profile'] == 'thrifty')
post(action='approve', room='war-room', plan=pid)
check('approving twice is refused', refused(lambda: post(action='approve', room='war-room', plan=pid)))
P = wait_plan('war-room', pid)
check('the plan finished: every branch done', P['state'] == 'finished' and all(b['state'] == 'done' for b in P['branches']))
check('the review waited for the two it needs (its prompt had their results)', P['branches'][2]['tries'] == 1 and P['branches'][2]['result'])
check('every branch was checked by another family', all(b['checker'] and (ns['dn_lane'](b['checker'])['family'] != ns['dn_lane'](b['worked_by'])['family'] or b['same_family']) for b in P['branches']))
txt = [x['text'] for x in R['lines'] if x['from'] == 'room']
check('one line per branch came back into the room, then a finish line', sum(1 for t in txt if t.startswith('Dendrite ')) == 3 and any(t.startswith('Dendrites plan') and 'finished' in t for t in txt))
check('results are saved as files beside plan.json', all(os.path.isfile(J(ROOT, 'Chats', 'rooms', 'war-room.dendrites', pid, '%s.md' % b['id'])) for b in P['branches']))
check('tokens are counted per branch and per plan', P['totals']['tokens'] == sum(b['tokens'] for b in P['branches']) > 0)
check('nothing is left busy for the Update Gate', ns['dn_busy']() == [])

print('== failures, blocked branches, climbing, restarts')
plan = {'goal': 'fail test', 'branches': [{'id': '1', 'kind': 'code', 'level': 'easy', 'task': 'make it fail'}, {'id': '2', 'kind': 'review', 'level': 'easy', 'task': 'review', 'needs': ['1']},
                                           {'id': '3', 'kind': 'lore', 'level': 'easy', 'task': 'free branch'}]}
_ask = ns['dn_ask']
def flaky(P, seat, msgs):
    if 'make it fail' in msgs[-1]['content'] and 'PASS or REDO' not in msgs[0]['content']: return '', 0, 0.0
    return _ask(P, seat, msgs)
ns['dn_ask'] = flaky
r = post(action='branch', room='war-room', plan=plan); pid2 = r['plan']['id']
check('a plan you write yourself is checked the same way', r['plan']['by'] == 'you')
post(action='allow_climbs', room='war-room', plan=pid2, on=True)
post(action='approve', room='war-room', plan=pid2)
P2 = wait_plan('war-room', pid2)
b1, b2, b3 = P2['branches']
check('an empty answer climbs one tier, once, then fails', b1['climbed'] is True and b1['state'] in ('failed', 'needs_you'))
check('the branch that needs it is blocked (waiting on #1), never started on missing output', b2['state'] == 'blocked' and '#1' in b2['note'] and not b2['result'])
check('a branch with no needs still finished', b3['state'] == 'done')
check('the plan waits on you', P2['state'] == 'needs_you')
ns['dn_ask'] = _ask
post(action='retry', room='war-room', plan=pid2, branch='1')
P2 = wait_plan('war-room', pid2)
check('Retry runs it again and the blocked one goes on', P2['branches'][0]['state'] == 'done' and P2['branches'][1]['state'] == 'done' and P2['state'] == 'finished')

def redo(P, seat, msgs):
    if 'PASS or REDO' in msgs[0]['content']: return 'REDO\nmissing the ending', 10, 0.0
    return _ask(P, seat, msgs)
ns['dn_ask'] = redo
r = post(action='branch', room='war-room', plan={'goal': 'redo test', 'branches': [{'id': '1', 'kind': 'lore', 'level': 'easy', 'task': 'write'}]}); pid3 = r['plan']['id']
post(action='allow_climbs', room='war-room', plan=pid3, on=True)
post(action='approve', room='war-room', plan=pid3); P3 = wait_plan('war-room', pid3)
check('a REDO from the checker climbs once, a second REDO asks you', P3['branches'][0]['climbed'] and P3['branches'][0]['state'] == 'needs_you' and 'REDO' in P3['branches'][0]['verdict'])
check('the second try was told what the checker said', 'missing the ending' in (P3['branches'][0].get('redo_note') or ''))
post(action='skip', room='war-room', plan=pid3, branch='1'); P3 = wait_plan('war-room', pid3)
check('Skip ends it', P3['branches'][0]['state'] == 'skipped' and P3['state'] == 'finished')
ns['dn_ask'] = _ask

r = post(action='branch', room='war-room', plan={'goal': 'climb ask', 'branches': [{'id': '1', 'kind': 'code', 'level': 'easy', 'task': 'make it fail'}]}); pid4 = r['plan']['id']
up = r['plan']['branches'][0]['climb']
check('the climb lane is on the card before Approve', up and r['plan']['branches'][0]['climb_name'])
ns['dn_ask'] = flaky
post(action='approve', room='war-room', plan=pid4)
P4 = wait_plan('war-room', pid4)
check('a climb onto a plan seat that was not on the card asks first', ns['dn_lane'](up)['plan'] and up not in P4['on_card'] and P4['branches'][0]['state'] == 'needs_you' and P4['branches'][0].get('ask_climb') == up)
ns['dn_ask'] = _ask
post(action='climb_ok', room='war-room', plan=pid4, branch='1'); P4 = wait_plan('war-room', pid4)
check('... and runs there after your OK', P4['branches'][0]['lane'] == up and P4['branches'][0]['state'] == 'done')

r = post(action='branch', room='war-room', plan={'goal': 'restart', 'branches': [{'id': '1', 'kind': 'lore', 'level': 'easy', 'task': 'x'}]}); pid5 = r['plan']['id']
P5 = ns['dn_get']('war-room', pid5); P5['state'] = 'running'; P5['branches'][0]['state'] = 'working'; ns['dn_save'](P5)
ns['DN_PLANS'].pop(('war-room', pid5))
P5 = ns['dn_get']('war-room', pid5)
check('after a restart a branch that was mid-turn comes back as interrupted, never as done', P5['branches'][0]['state'] == 'interrupted')
ns['DN_PLANS'].pop(('war-room', pid5))
n = ns['dn_resume_all']()
P5 = wait_plan('war-room', pid5)
check('the plan picks up again by itself and re-runs it once', n >= 1 and P5['branches'][0]['state'] == 'done' and P5['branches'][0]['auto_retried'] is True)

r = post(action='branch', room='war-room', plan={'goal': 'cancel', 'branches': [{'id': '1', 'kind': 'lore', 'level': 'easy', 'task': 'x'}]}); pid6 = r['plan']['id']
post(action='cancel', room='war-room', plan=pid6)
check('Cancel before running: nothing runs', ns['dn_get']('war-room', pid6)['branches'][0]['state'] == 'cancelled')

print('== safety')
ns['is_owner'] = lambda: False
check('owner only', refused(lambda: post(action='branch', room='war-room')))
ns['is_owner'] = lambda: True
P = ns['dn_get']('war-room', pid)
check('branches never had tools (the throwaway room has tools off)', ns['room_get']('dn-' + pid).get('tools') is False)
check('the throwaway rooms write no files', not os.path.exists(J(ROOT, 'Chats', 'rooms', 'dn-%s.jsonl' % pid)))
src = open(J(ns['HERE'], 'parts', '94n_dendrites.py'), encoding='utf-8').read()
check('the part edits no room function (it only calls them)', not any(('_before = %s' % f) in src for f in ('room_ask', 'room_turn', 'room_say', 'room_get', 'room_seat_state')))
check('never touches private files', not any(x in src for x in ('panel-config.json', 'remote.json', 'nodes.json', 'Keys\\\\')))

print('== agy review fixes (Dec 8)')
ns['is_owner'] = lambda: False
check('B3: reading plans is owner only too', refused(lambda: get(room='war-room')))
ns['is_owner'] = lambda: True
R = ns['room_get']('lead-room')
with ns['ROOM_LOCK']: R['checked'] = ['gpt', 'minerva']; R['roles'] = {'gpt': 'lead architect'}
check('B1: the lead is never an agent-mode seat (gpt), even when its role says lead', ns['dn_lead'](R) == 'minerva')
with ns['ROOM_LOCK']: R['checked'] = ['gpt']
check('B1: no ticked seat can plan -> no lead (Branch it says so instead of starting an agent)', ns['dn_lead'](R) == '' and refused(lambda: post(action='branch', room='lead-room', goal='x')))
seen = []
_ra, _demo = ns['room_ask'], ns['DEMO']
def _spy(R2, seat, msgs):
    seen.append((R2['id'], R2.get('tools'), msgs[0]['content'][:80]))
    return json.dumps({'goal': 'g', 'branches': [{'id': '1', 'kind': 'lore', 'level': 'easy', 'task': 'write it'}]}), 50, 0.0
with ns['ROOM_LOCK']: R['checked'] = ['minerva']; R['tools'] = True
ns['room_add'](R, ns['OWNER_ID'], 'let us write the lore')
_ri, _rs = ns['room_seat_installed'], ns['room_seat_state']
ns['room_ask'] = _spy; ns['DEMO'] = False; ns['room_seat_installed'] = lambda s: True; ns['room_seat_state'] = lambda s: (True, '')
try: r = post(action='branch', room='lead-room')
finally: ns['room_ask'] = _ra; ns['DEMO'] = _demo; ns['room_seat_installed'] = _ri; ns['room_seat_state'] = _rs
check('B1: Branch it asks the lead in a throwaway room with tools OFF, even when the real room has tools on',
      seen and all(x[0].startswith('dn-plan-') and x[1] is False for x in seen) and r['plan']['branches'][0]['task'] == 'write it')
check('B1: the real room still has its tools setting (untouched)', R['tools'] is True)
r = post(action='branch', room='pay-room', plan={'goal': 'g', 'branches': [{'id': '1', 'kind': 'code', 'level': 'hard', 'task': 't'}]}); pid2 = r['plan']['id']
P = ns['dn_get']('pay-room', pid2); T = ns['dn_table']()
paid = [s for s in P['on_card'] if ns['dn_lane'](s, T)['plan']]
check('(setup) a hard code branch is on a plan seat', bool(paid))
P['on_card'] = [s for s in P['on_card'] if s not in paid]                 # as if the card you looked at had no plan seat
check('B4: Approve refuses when a plan seat is not on the card you saw, and shows it now', refused(lambda: post(action='approve', room='pay-room', plan=pid2))
      and ns['dn_get']('pay-room', pid2)['state'] == 'card' and set(paid) <= set(ns['dn_get']('pay-room', pid2)['on_card']))
post(action='approve', room='pay-room', plan=pid2); P = wait_plan('pay-room', pid2)
other = next((s for s in ns['ROOM_ORDER'] if s in ns['ROOM_SEATS'] and ns['dn_lane'](s, T)['plan'] and s not in P['on_card'] and not ns['ROOM_SEATS'][s].get('acp') and not ns['dn_money_lane'](s)), None)
check('B4: after Approve, a plan seat that was not on the card is not free (retry, checks, routing)', other is not None and (not ns['dn_free'](other, P, T)[0] and 'not on the card' in ns['dn_free'](other, P, T)[1]))
check('B4: ... but a climb may still ASK for it', other is not None and ns['dn_free'](other, P, T, asking=True)[0])
P['allow_climbs'] = True
check('Codex re-check: "Allow plan climbs" does not open unapproved plan seats to routing, retry or checks (only to climbs)', not ns['dn_free'](other, P, T)[0])
P['allow_climbs'] = False
print('%d ok, %d failed' % (ok, bad)); sys.exit(1 if bad else 0)

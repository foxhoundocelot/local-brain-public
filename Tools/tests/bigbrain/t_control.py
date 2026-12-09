# t_control.py - the big brain's Local-Brain control tools (lb_task, card tools) in Tools\BigBrain\skills_mcp.py. No runner, no PC used.
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'BigBrain'))
import skills_mcp as s
ok = bad = 0
def check(name, cond, info=''):
    global ok, bad
    if cond: ok += 1; print('ok  ', name)
    else: bad += 1; print('FAIL', name, info)
def raises(f, *a):
    try: f(*a)
    except Exception as e: return e
tmp = tempfile.mkdtemp(); s.TASK_IN, s.TASK_OUT = os.path.join(tmp, 'in'), os.path.join(tmp, 'out')
os.makedirs(s.TASK_IN); os.makedirs(s.TASK_OUT); s.WAIT_S = 0
print('== restarts stay with the owner')
for t in ('restart_panel', 'node_update', 'service', 'node_run', 'node_admin', 'node_files', 'agent_task', 'pchelp', 'glia', 'blendjob'):
    check(t + ' refused', s.OWNER in str(raises(s.t_lb_task, {'tool': t})))
check('bad tool name refused', raises(s.t_lb_task, {'tool': 'rm -rf'}) is not None)
check('args must be an object', raises(s.t_lb_task, {'tool': 'cards_made', 'args': '[1,2]'}) is not None)
print('== request file')
r = s.t_lb_task({'tool': 'cards_made', 'args': {'limit': 5}})
files = os.listdir(s.TASK_IN); req = json.load(open(os.path.join(s.TASK_IN, files[0]), encoding='utf-8'))
check('one request written, no .tmp left', len(files) == 1 and files[0].endswith('.json'), files)
check('request has the tool, args and who', req == {'limit': 5, 'tool': 'cards_made', 'by': 'big-brain-chat'}, req)
tag = files[0][:-5]
check('not done yet gives the tag', 'lb_task_result tag=' + tag in r, r)
json.dump({'ok': True, 'output': 'Saturday'}, open(os.path.join(s.TASK_OUT, tag + '.json'), 'w'))
check('result is read back', 'Saturday' in s.t_lb_task_result({'tag': tag}))
check('tag is a file name only', 'lb_task_result' in s.t_lb_task_result({'tag': '..\\..\\x'}))
print('== cards')
s.panel = lambda path, body, timeout=60: {'problems': ['fill in "Name"']} if not body['spec'].get('name') else {'problems': [], 'row': {'id': 'rexclaw', 'name': 'Rexclaw'}}
check('card with problems is not made', 'Not made' in s.t_card_make({'kind': 'creature', 'spec': {}}))
check('card make gives the id', 'card_status id=rexclaw' in s.t_card_make({'kind': 'creature', 'spec': {'name': 'Rexclaw'}}))
s.lb_get = lambda path, timeout=30: {'cards': [{'id': 'rexclaw', 'name': 'Rexclaw', 'state': 'ok', 'png': '/api/cards/png?id=rexclaw&t=1'}]}
check('built card shows as a picture', '![Rexclaw](/lb/card?id=rexclaw&t=1)' in s.t_card_status({'id': 'rexclaw'}))
check('unknown card', 'No card' in s.t_card_status({'id': 'nope'}))
s.lb_get = lambda path, timeout=30: {'cards': [{'id': 'newest', 'name': 'Newest', 'kind': 'creature', 'state': 'ok'}] + [{'id': 'old%d' % i, 'name': 'Old', 'kind': 'item', 'state': 'ok'} for i in range(20)]}
check('newest cards list starts with the newest', s.t_card_status({}).splitlines()[1].startswith('newest'))
print('== plain text and card art on a media PC')
check('fancy dash made plain', s.plain({'desc': 'A T\u2011rex \u201cbig\u201d'}) == {'desc': 'A T-rex "big"'})
pr = s.card_art_prompt('A cartoon creature character: a T-rex')
check('creature prompt: house style, whole body, no object face', '2D anime cartoon' in pr and 'whole body in view' in pr and 'formed in the object' not in pr, pr)
check('object prompt keeps the face rule', 'formed in the object' in s.card_art_prompt('A stapler'))
check('corrupted prompt is menacing', 'glowing red eyes' in s.card_art_prompt('A cartoon creature character: corrupted rex'))
q = tempfile.mkdtemp(); os.makedirs(os.path.join(q, 'Inbox')); s.QUEUE_DIR = q
job = os.path.join(q, 'Inbox', 'panel-20261129-204551-card-rexor.txt')
open(job, 'w').write('set = KC_CardArt\r\ncard_rexor | 1 | A cartoon creature character: a T-rex | front | 32 |  |  | card\r\n')
sent2 = []
s.panel = lambda path, body, timeout=60: sent2.append(body) or {'id': 'make-picture-1'}
check('queue running: nothing handed over', s.card_art_to_media_pc('rexor') == '' and not sent2)
open(os.path.join(q, 'PAUSED'), 'w').write('paused 2026-11-29 20:40 by big-brain-chat: gpt-oss-120b holds the P40.')
s.card_art_watch = lambda: None
note = s.card_art_to_media_pc('rexor')
check('paused by the big brain: Studio draws it', 'media PC' in note and sent2 and sent2[0]['kind'] == 'picture' and 'T-rex' in sent2[0]['prompt'], (note, sent2))
check('queue job set aside (not drawn twice)', not os.path.isfile(job) and os.path.isfile(job + '.by-big-brain'))
check('watch list has it', s.CARD_ART.get('rexor') == 'make-picture-1')
s.CARD_ART.clear()
open(os.path.join(q, 'PAUSED'), 'w').write('paused by kc-chat')
open(job, 'w').write('set = KC_CardArt\r\ncard_rexor | 1 | x y z | front | 32 |  |  | card\r\n')
check('paused by someone else: left alone', s.card_art_to_media_pc('rexor') == '')
print('== how-to is listed')
check('local-brain-control how-to', any(r[0] == 'local-brain-control' for r in s.skills()))
print('\n%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)

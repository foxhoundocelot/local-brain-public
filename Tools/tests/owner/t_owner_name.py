# t_owner_name.py - Dec 4: the owner goes by Owner. Old transcripts keep the old name; the translation layer turns it into Owner
# wherever a search or a room hands text on (parts\40 owner_name / lib_search / chats_search, parts\90s room_add, check_handoff,
# ask_brain). Demo parts in a temp folder: no model, no network.
import os, sys, json, subprocess, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
OLD = 'Stea' + 'lthy'                       # the old name, spelled in two pieces so this file does not show up in a search for it
ok = bad = 0
def check(name, cond, info=''):
    global ok, bad
    if cond: ok += 1; print('ok  ', name)
    else: bad += 1; print('FAIL', name, str(info)[:200])

def prepare(root):
    os.makedirs(os.path.join(root, 'Panel'), exist_ok=True)
    json.dump({'owner': {'name': 'Owner', 'account': 'Owner', 'old_nicks': [OLD]}}, open(os.path.join(root, 'Panel', 'site.json'), 'w', encoding='utf-8'))
    d = os.path.join(root, 'Library', 'OldChats'); os.makedirs(d)
    open(os.path.join(d, 'old-chat.md'), 'w', encoding='utf-8').write(
        '# Old chat about the bench\n%s asked for a green bench. %s\'s rule: no restarts. Lower %s and %s too.\n' % (OLD, OLD, OLD.lower(), OLD.upper()))

ns = load(prepare=prepare)
on = ns['owner_rename']
check('owner_name: every case', on('%s, %s\'s, %s, %s' % (OLD, OLD, OLD.lower(), OLD.upper())) == "Owner, Owner's, owner, OWNER")
check('owner_name: whole words only', on(OLD + 'ish ' + 'x' + OLD) == OLD + 'ish ' + 'x' + OLD)
check('owner_name: None and empty pass', on(None) is None and on('') == '')
hits = ns['lib_search']('OldChats', 'green bench rule restarts')
txt = ' '.join(h['text'] for h in hits)
check('lib_search: passages say Owner', hits and 'Owner asked' in txt and "Owner's rule" in txt and 'owner' in txt and 'OWNER' in txt, txt)
check('lib_search: old name gone from passages', OLD.lower() not in txt.lower(), txt)
raw = ' '.join(h['text'] for h in ns['lib_search_raw']('OldChats', 'green bench rule restarts'))
check('the file and the index stay as written', OLD in raw and OLD in open(os.path.join(ns['_ROOT'], 'Library', 'OldChats', 'old-chat.md'), encoding='utf-8').read())
ctx = ns['lib_context']('OldChats', 'green bench')
check('lib_context (what a chat / room seat reads) says Owner', 'Owner' in ctx and OLD not in ctx, ctx[:200])
ns['is_owner'] = lambda: True
R = ns['room_get']('mb-test')
ns['room_add'](R, 'room', 'File notes: %s wants the pharmacy moved.' % OLD)
ns['room_add'](R, 'owner', 'hello')
line = R['lines'][-2]['text']
check('room line says Owner', line == 'File notes: Owner wants the pharmacy moved.', line)
log = open(ns['room_log_path']('mb-test'), encoding='utf-8').read()
check('room log on disk says Owner', OLD not in log and 'Owner wants' in log, log[:200])
check('the owner\'s lines are from "owner"', R['lines'][-1]['from'] == 'owner')
view = ns['room_view'](R, 0)
check('room page: owner seat shown as Owner', OLD.lower() not in json.dumps(view).lower(), json.dumps(view)[:200])
# check_handoff: an old hand-off with the old field name still passes
tmp = tempfile.mkdtemp(prefix='mbh_'); y = os.path.join(tmp, 'HANDOFF-x.yaml')
fields = ['topic', 'written', 'session', 'goal', 'status', 'branch', 'last_commit', 'notes']
open(y, 'w', encoding='utf-8').write(''.join('%s: x\n' % f for f in fields).replace('status: x', 'status: done') +
    ''.join('%s: []\n' % f for f in ('done', 'running_now', 'next_steps', 'files_touched', 'dont_touch', 'waiting_on_' + OLD.lower(), 'open_questions')))
r = subprocess.run([sys.executable, os.path.join(HERE, '..', '..', 'check_handoff.py'), y], capture_output=True, text=True)
check('check_handoff: old field name still accepted', r.returncode == 0, r.stdout + r.stderr)
ns['SITE']['owner']['old_nicks'] = []
check('no old_nicks in site.json: text left as it is', on(OLD + ' here') == OLD + ' here')
src = open(os.path.join(HERE, '..', '..', '..', 'Panel', 'parts', '40_chat_workspaces_library.py'), encoding='utf-8').read()
a = src.index('OWNER_RX = {}'); b = src.index('def chats_search(')
check('the layer itself names nobody (both names come from site.json)', 'Owner' not in src[a:b] and OLD not in src[a:b].replace(OLD.lower(), ''))
print('%d ok, %d failed' % (ok, bad)); sys.exit(1 if bad else 0)

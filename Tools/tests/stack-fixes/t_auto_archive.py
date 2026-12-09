# Nov 25: Local-Brain files its own chats when they end (90k_auto_archive.py): new chat started, or an hour without a message.
# Real panel parts, temp LocalAI root, local AI faked.
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
ns = load(); root = ns['_ROOT']
lib = os.path.join(root, 'Library'); A = os.path.join(lib, 'Archive'); C = os.path.join(root, 'Chats'); os.makedirs(C, exist_ok=True)
for k, v in {'LIB_DIR': lib, 'ARCHIVE_DIR': A, 'AFILES_DIR': os.path.join(A, '_files'), 'CHAT_DIR': C,
             'AUTO_STATE': os.path.join(A, '_auto.json'), 'AUTO_OFF': os.path.join(A, '_auto-off')}.items(): ns[k] = v
ai = {'n': 0, 'topic': 'Robot', 'title': 'Shoulder gear talk'}
def fake_http(url, data=None, timeout=8):
    ai['n'] += 1; ai['last'] = data
    return {'choices': [{'message': {'content': json.dumps({'topic': ai['topic'], 'title': ai['title'], 'summary': 'Picked 40:1.', 'keywords': ['gear']})}}]}
ns['http_json'] = fake_http
T0 = time.mktime(time.strptime('2026-11-25 20:00:00', '%Y-%m-%d %H:%M:%S'))
fmt = lambda t: time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t))
def chat(cid, created, updated, msgs, title='Chat'):
    c = {'id': cid, 'title': title, 'created': fmt(created)[:16], 'updated': fmt(updated), 'model': 'qwen3', 'messages': msgs}
    json.dump(c, open(os.path.join(C, cid + '.json'), 'w', encoding='utf-8')); return c
talk = lambda n: [{'role': 'user', 'content': 'What gear ratio for the robot shoulder? ' * 3}, {'role': 'assistant', 'content': 'A 40:1 worm drive. ' * 10}] * n
files = lambda: sorted(os.path.join(dp, f) for dp, _, fs in os.walk(A) for f in fs if f.endswith('.md') and f != 'INDEX.md' and '_files' not in dp)

chat('a1', T0, T0 + 600, talk(2), 'robot gears')
ok('a chat still going (10 min ago, no newer chat) is left alone', ns['auto_pass'](T0 + 1200) is None and not files())
ok('an hour without a message: filed', ns['auto_pass'](T0 + 600 + 3601) == 'a1' and len(files()) == 1)
md = open(files()[0], encoding='utf-8').read()
ok('filed like /archive: topic folder, summary, the talk with who said what', os.sep + 'Robot' + os.sep in files()[0]
   and 'Summary: Picked 40:1.' in md and 'Owner: What gear ratio' in md and 'Local-Brain: A 40:1' in md and 'Local-Brain chat "robot gears"' in md)
ok('the call list has it', '## Robot (1)' in open(os.path.join(A, 'INDEX.md'), encoding='utf-8').read())
ok('nothing new: not filed again', ns['auto_pass'](T0 + 9000) is None and ai['n'] == 1)

chat('b1', T0 + 7000, T0 + 7100, talk(1), 'kc cards'); ai.update(topic='KC TCG', title='Card frame talk')
ok('still going: left alone', ns['auto_pass'](T0 + 7200) is None)
chat('b2', T0 + 7300, T0 + 7310, [{'role': 'user', 'content': 'hi'}], 'next')
ok('a new chat started after it: filed right away (no hour wait)', ns['auto_pass'](T0 + 7320) == 'b1' and len(files()) == 2)

chat('a1', T0, T0 + 20000, talk(4), 'robot gears'); ai.update(topic='Something Else', title='Shoulder gear talk part two')
ok('a chat that went on is filed again into the same file, same topic', ns['auto_pass'](T0 + 20000 + 3601) == 'a1' and len(files()) == 2,
   files())
md = open([f for f in files() if os.sep + 'Robot' + os.sep in f][0], encoding='utf-8').read()
ok('...with the new messages and the old topic kept', md.count('Owner: What gear ratio') == 4 and 'Topic: Robot' in md and 'Something Else' not in os.listdir(A))

chat('c1', T0, T0 + 10, [{'role': 'user', 'content': '/archive\n' + 'pasted chat text. ' * 50}, {'role': 'assistant', 'content': 'Archived under **Robot**: x'}], 'paste')
chat('c2', T0, T0 + 10, [{'role': 'user', 'content': '/archive'}, {'role': 'assistant', 'content': 'Ready to archive. Paste the whole chat as your next message.'},
                         {'role': 'user', 'content': 'pasted chat text. ' * 50}, {'role': 'assistant', 'content': 'Archived under **Robot**: y'}], 'paste2')
chat('c3', T0, T0 + 10, [{'role': 'user', 'content': 'hi'}, {'role': 'assistant', 'content': 'hello'}], 'tiny')
n_before = len(files()); calls = ai['n']
for _ in range(4): ns['auto_pass'](T0 + 90000)
ok('/archive paste chats and tiny chats are not filed (no doubles)', len(files()) == n_before and ai['n'] == calls, files())
st = json.load(open(os.path.join(A, '_auto.json'), encoding='utf-8'))
ok('they are remembered as skipped, so they are not re-checked each pass', all(st[c].get('skip') for c in ('c1', 'c2', 'c3')))

chat('d1', T0, T0 + 10, talk(1), 'later'); open(os.path.join(A, '_auto-off'), 'w').close()
ok('_auto-off stops it', ns['auto_pass'](T0 + 90000) is None)
os.remove(os.path.join(A, '_auto-off'))
ok('...and deleting it starts it again', ns['auto_pass'](T0 + 90000) == 'd1')
ok('the loop is registered as a panel background job', ns['auto_loop'] in ns['EXT']['bg'])
print('\n%d/%d passed' % (sum(R), len(R)))

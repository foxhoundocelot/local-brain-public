# Nov 25: /archive in the chat (90g_archive.py) on the real functions, with the local AI faked and a temp Library.
import io, json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
ns = load()
lib = tempfile.mkdtemp(prefix='lbtest-lib-')
ns['LIB_DIR'] = lib; ns['ARCHIVE_DIR'] = os.path.join(lib, 'Archive')
ai = {'reply': {'topic': 'Robot', 'title': 'Shoulder worm drive gear ratio', 'summary': 'Picked a 40:1 worm drive for the shoulders.', 'keywords': ['worm drive', 'shoulder']}, 'calls': 0, 'fail': False}
def fake_http(url, data=None, timeout=8):
    ai['calls'] += 1; ai['last'] = data
    if ai['fail']: raise OSError('llama down')
    return {'choices': [{'message': {'content': '<think>x</think>' + json.dumps(ai['reply'])}}]}
ns['http_json'] = fake_http
CHAT = 'You said: what ratio for the robot shoulder?\n\nGemini said: ' + 'A 40:1 worm drive holds the arm without power. ' * 20

class H:                                   # a stand-in request: just collects what the handler writes
    def __init__(s): s.buf = io.BytesIO(); s.wfile = s.buf; s.sent = None
    def send_response(s, c): s.sent = c
    def send_header(s, *a): pass
    def end_headers(s): pass
    archive_reply = ns['archive_reply']
    def text(s): return s.buf.getvalue().decode('utf-8')
passed = []
ns['_chat_before_archive'] = lambda self, b: passed.append(b) or self.archive_reply('AI ANSWER')
ns['is_owner'] = lambda: True
def send(msg, cid='c1', **kw):
    h = H(); b = dict({'chat_id': cid, 'messages': [{'role': 'user', 'content': msg}]}, **kw); ns['archive_chat'](h, b); return h.text(), b

t, _ = send('/archive\n' + CHAT)
files = [os.path.join(dp, f) for dp, _, fs in os.walk(ns['ARCHIVE_DIR']) for f in fs if f.endswith('.md') and f != 'INDEX.md']
ok('one message: saved in the topic folder', len(files) == 1 and os.sep + 'Robot' + os.sep in files[0], files)
md = open(files[0], encoding='utf-8').read()
ok('file has title, summary, keywords and the whole paste', md.startswith('# Shoulder worm drive gear ratio') and 'Summary: Picked a 40:1' in md and 'Keywords: worm drive, shoulder' in md and CHAT.strip()[-40:] in md)
ix = open(os.path.join(ns['ARCHIVE_DIR'], 'INDEX.md'), encoding='utf-8').read()
ok('call list has the topic and a line pointing at the file', '## Robot (1)' in ix and 'Robot/' in ix and 'Picked a 40:1' in ix, ix[-200:])
ok('the reply says where it went, the paste never reached the chat AI', 'Archived under **Robot**' in t and not passed, t[:120])

t, _ = send('/archive', cid='c2')
ok('"/archive" alone waits for the paste', 'Paste the whole chat' in t and not passed)
ai['reply'] = dict(ai['reply'], title='Elbow encoder wiring')
t, _ = send(CHAT, cid='c2')
ok('the next message in that chat is archived', 'Archived under **Robot**' in t and not passed and '## Robot (2)' in open(os.path.join(ns['ARCHIVE_DIR'], 'INDEX.md'), encoding='utf-8').read())
t, _ = send('hello there', cid='c2')
ok('the message after that is a normal chat again', t == 'AI ANSWER' and len(passed) == 1)

ai['reply'] = dict(ai['reply'], topic='robot', title='Hand servo choice')
send('/archive\n' + CHAT, cid='c3')
ok('same topic in another spelling joins the existing folder', sorted(os.listdir(ns['ARCHIVE_DIR'])) == ['Robot', 'INDEX.md', 'library.json'], os.listdir(ns['ARCHIVE_DIR']))

ai['reply'] = dict(ai['reply'], topic='Battle Buddies', title='Wrong pick')
send('/archive Garden\n' + CHAT, cid='c4')
ok('"/archive Garden" + paste: the topic he names wins', os.path.isdir(os.path.join(ns['ARCHIVE_DIR'], 'Garden')) and 'Garden' in ai['last']['messages'][0]['content'])

ai['fail'] = True
t, _ = send('/archive\n' + CHAT, cid='c5')
ok('local AI down: still saved (Unsorted), nothing lost', os.path.isdir(os.path.join(ns['ARCHIVE_DIR'], 'Unsorted')) and 'Archived under **Unsorted**' in t, t[:80])
ai['fail'] = False

t, _ = send('/archive\nshort', cid='c6')
ok('a short paste is not archived', 'Paste the whole chat' in t)

passed.clear()
t, b = send('what gear ratio did we pick for robot?', cid='c7')
ok('a question naming an archive topic searches the Archive with the index lines', passed and b.get('library') == 'Archive' and 'Shoulder worm drive' in b['messages'][0]['content'])
passed.clear()
t, b = send('what is the weather', cid='c8')
ok('other questions unchanged', passed and not b.get('library') and b['messages'][0]['role'] == 'user')
ns['is_owner'] = lambda: False; passed.clear()
t, b = send('/archive\n' + CHAT, cid='c9')
ok('other workspaces: /archive is not theirs (goes to the chat as text)', passed)
ns['is_owner'] = lambda: True
ai['reply'] = dict(ai['reply'], topic='SFC3', title='Akira import')
send("/archive\nlet's continue the SFC3 Unity project\n" + CHAT, cid='c10')
ok('a sentence on the first line is not a topic name (the AI picks SFC3)', os.path.isdir(os.path.join(ns['ARCHIVE_DIR'], 'SFC3'))
   and not any('continue' in d for d in os.listdir(ns['ARCHIVE_DIR'])), os.listdir(ns['ARCHIVE_DIR']))
send('/archive KC Battle Buddies\n' + CHAT, cid='c11')
ok('"/archive KC Battle Buddies" + paste: a short name is the topic', os.path.isdir(os.path.join(ns['ARCHIVE_DIR'], 'KC Battle Buddies')))
t, _ = send('/archive we are working on the KC TCG', cid='c12')
ok('"/archive <sentence>" alone waits without taking the sentence as the topic', 'Paste the whole chat' in t and 'topic:' not in t, t)
ok('the AI is told to use short project names, sub-projects apart', 'KC TCG' in ai['last']['messages'][0]['content'] and 'Never a sentence' in ai['last']['messages'][0]['content'])
print('\n%d/%d passed' % (sum(R), len(R)))

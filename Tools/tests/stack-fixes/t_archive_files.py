# Nov 25: /archive backs up the .md files a chat names, and /update does it for chats archived before (90j_archive_files.py).
# Real panel parts, a temp LocalAI root, the local AI faked.
import io, json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))

def prep(root):
    w = lambda rel, t: (os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True), open(os.path.join(root, rel), 'w', encoding='utf-8').write(t))
    w('CLAUDE.md', 'root claude rules'); w('Panel/GUIDE.md', 'guide v1'); w('Panel/DEVLOG.md', 'devlog')
    w('Handoff/HANDOFF-x-nov25.md', 'handoff x'); w('Keys/secret.md', 'SECRET'); w('Agents/runner.md', 'runner prompt')
    w('Panel/README.md', 'a'); w('Neuron/README.md', 'b')                  # two READMEs at the same depth: ambiguous
    w('Handoff/HANDOFF-kc-nov25.yaml', 'yaml handoff'); w('talk-kc.txt', 'talk'); w('Panel/plan-data.json', '{}')
    w('Panel/panel-config.json', 'SECRET'); w('Panel/api_token.txt', 'SECRET'); w('Tools/cards.csv', 'a,b')
ns = load(prepare=prep)
root = ns['_ROOT']
lib = os.path.join(root, 'Library'); A = os.path.join(lib, 'Archive')
ns['LIB_DIR'] = lib; ns['ARCHIVE_DIR'] = A; ns['AFILES_DIR'] = os.path.join(A, '_files')
outside = os.path.join(tempfile.mkdtemp(prefix='lbt_out_'), 'side-notes.md'); open(outside, 'w').write('outside notes')
ns['http_json'] = lambda url, data=None, timeout=8: {'choices': [{'message': {'content': json.dumps(
    {'topic': 'Local-Brain', 'title': 'Archive file backup', 'summary': 's', 'keywords': ['k']})}}]}
ns['is_owner'] = lambda: True
passed = []
ns['_chat_before_archive'] = lambda self, b: passed.append(b) or self.archive_reply('AI ANSWER')

class H:
    def __init__(s): s.buf = io.BytesIO(); s.wfile = s.buf
    def send_response(s, c): pass
    def send_header(s, *a): pass
    def end_headers(s): pass
    archive_reply = ns['archive_files_reply']
    def text(s): return s.buf.getvalue().decode('utf-8')
def send(msg, cid='c1'):
    h = H(); ns['archive_files_chat'](h, {'chat_id': cid, 'messages': [{'role': 'user', 'content': msg}]}); return h.text()

pad = ' filler words here.' * 20
CHAT = ('Read C:%sLocalAI%sPanel%sGUIDE.md and Panel/DEVLOG.md, then CLAUDE.md. See %s. Also runner.md, README.md, Keys\\secret.md, '
        'Panel\\GONE.md and %s. Hand-off: Handoff/HANDOFF-kc-nov25.yaml, talk in talk-kc.txt, data Panel\\plan-data.json, '
        'Tools/cards.csv. Not these: Panel\\panel-config.json, api_token.txt.%s') % ('\\', '\\', '\\', 'Handoff\\HANDOFF-x-nov25.md', outside, pad)
CHAT = CHAT.replace('C:\\LocalAI', root)                                   # absolute path into the temp root
t = send('/archive\n' + CHAT)
F = os.path.join(A, '_files', 'Local-Brain', '2026-11-25 Archive_file_backup'.replace('2026-11-25', __import__('time').strftime('%Y-%m-%d')))
have = lambda rel: os.path.isfile(os.path.join(F, rel))
ok('archive still works and the reply names the backup', 'Archived under **Local-Brain**' in t and 'Backed up' in t and not passed, t[-200:])
ok('absolute, forward-slash and backslash paths copied with folders kept',
   have(os.path.join('Panel', 'GUIDE.md')) and have(os.path.join('Panel', 'DEVLOG.md')) and have(os.path.join('Handoff', 'HANDOFF-x-nov25.md')))
ok('bare names: CLAUDE.md (root) and runner.md (Agents) found', have('CLAUDE.md') and have(os.path.join('Agents', 'runner.md')))
ok('file outside LocalAI goes to _outside', have(os.path.join('_outside', 'side-notes.md')))
ok('.yaml hand-off, .txt talk file, .json and .csv copied', have(os.path.join('Handoff', 'HANDOFF-kc-nov25.yaml')) and have('talk-kc.txt')
   and have(os.path.join('Panel', 'plan-data.json')) and have(os.path.join('Tools', 'cards.csv')))
ok('Keys, panel-config.json and token files never copied', not any('secret' in f or 'panel-config' in f or 'token' in f for _, _, fs in os.walk(A) for f in fs))
ok('ambiguous README.md not guessed', not have('README.md') and not have(os.path.join('Panel', 'README.md')))
chat = [os.path.join(A, 'Local-Brain', f) for f in os.listdir(os.path.join(A, 'Local-Brain'))][0]
md = open(chat, encoding='utf-8').read()
ok('chat file lists its copies and the missing ones', '## Files backed up' in md and 'GUIDE.md (1 KB, copied' in md and 'GONE.md' in md.split('## Files backed up')[1], md[-500:])
ix = open(os.path.join(A, 'INDEX.md'), encoding='utf-8').read()
ok('call list does not list _files', '_files' not in ix and '## Local-Brain (1)' in ix)
ok('_files kept out of the library search', '_files' in ns['LIB_SKIP_DIRS'] and not any('_files' in p for p in ns['lib_files']('Archive')), )

# an older chat archived before this feature: no backup section
old = os.path.join(A, 'Local-Brain', '2026-11-20 Old_chat.md')
open(old, 'w', encoding='utf-8').write('# Old chat\n\nTopic: Local-Brain\nSummary: old\n\n---\n\nWe edited Panel\\GUIDE.md and CLAUDE.md.\n')
open(os.path.join(root, 'Panel', 'GUIDE.md'), 'w').write('guide v2')
t = send('/update')
ok('/update copies the files old chats name', 'Copied 2 new' in t and os.path.isfile(os.path.join(A, '_files', 'Local-Brain', '2026-11-20 Old_chat', 'Panel', 'GUIDE.md')), t[:200])
ok('/update keeps copies already made (no overwrite with the newer file)',
   open(os.path.join(F, 'Panel', 'GUIDE.md')).read() == 'guide v1' and 'already backed up' in t)
t2 = send('/update')
md2 = open(chat, encoding='utf-8').read()
ok('running /update again copies nothing and the list is not doubled', 'Copied 0 new' in t2 and md2.count('## Files backed up') == 1 and md2 == open(chat, encoding='utf-8').read())
ok('/archive update Local-Brain works with a topic', 'Checked 2 archived chat(s) under "Local-Brain"' in send('/archive update Local-Brain'))
ok('unknown topic says so', 'No archived chats under "Nope"' in send('/update Nope'))
passed.clear(); send('please update the guide')
ok('normal messages still go to the chat', len(passed) == 1)
ns['is_owner'] = lambda: False; passed.clear(); send('/update')
ok('other workspaces: /update is not theirs', len(passed) == 1)
print('\n%d/%d passed' % (sum(R), len(R)))

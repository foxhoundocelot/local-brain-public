# t_lore_room.py - the Writers' Room add-on (Panel\plugins\lore-room): presets, the CANON room command (list, a file, a section,
# a big file cut with its section list), canon folders from packs and settings, the opening message, the file fence, the panel
# part that hands plug-ins api.room_say, and the staff job. Temp folders, fake api.
import os, sys, json, tempfile, re
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from fakeapi import load_plugin, Checker
check = Checker()
PLUG = os.path.join(HERE, '..', '..', '..', 'Panel', 'plugins', 'lore-room')

root = tempfile.mkdtemp(prefix='lr_'); os.makedirs(os.path.join(root, 'Panel'))
pack = os.path.join(root, 'Plugins', 'my-lore', 'canon'); os.makedirs(pack)
open(os.path.join(pack, 'WORLD-BIBLE.md'), 'w', encoding='utf-8').write(
    '# World bible\n\n## Realms\n- Locked: the sky realm floats.\n- Open: who rules it.\n\n## Villains\n- Locked: the Grey King lies.\n')
big = '# Big\n\n' + ''.join('## Part %d\n%s\n\n' % (i, 'word ' * 400) for i in range(12))
open(os.path.join(pack, 'big-canon.md'), 'w', encoding='utf-8').write(big)
extra = os.path.join(root, 'notes'); os.makedirs(extra); open(os.path.join(extra, 'side-story.txt'), 'w').write('Open: the side story.')
open(os.path.join(pack, 'secret.json'), 'w').write('{}')

api, meta, ns = load_plugin(PLUG, cfg={'root': root})
said = []
api.room_say = lambda R, text, doc='': said.append((text, doc))
L = api._lr
print('== setup')
check('public api 2 with its part', meta['public'] is True and meta['api'] == 2 and meta['parts'] == ['90x_room_say.py'])
check('two presets, known seats, brief fits', set(api.room_presets) == {'writers', 'writers-free'}
      and all(len(p['brief']) <= 600 and p['cap'] in (0, 2, 3, 5) and set(p['roles']) <= set(p['checked']) for p in api.room_presets.values()))
check('no game words in the public part', not re.search(r'\bKC\b|Nyx|Kitty|Owner|Owner|user', open(os.path.join(PLUG, 'plugin.py'), encoding='utf-8').read() + open(os.path.join(PLUG, 'page.js'), encoding='utf-8').read()))
check('CANON command, routes, tab, agent tool', 'CANON' in api.room_cmds and api.room_cmds['CANON']['help'] and ('GET', '/api/p/lore-room/state') in api.routes
      and api.pages[0]['id'] == 'writers' and 'p_lore-room_canon' in api.agent)
st = api.call('GET', '/api/p/lore-room/state')
names = [f['name'] for f in st['files']]
check('canon files: sample + pack (only .md/.txt)', set(names) == {'example-canon', 'WORLD-BIBLE', 'big-canon'}, names)
w = [f for f in st['files'] if f['name'] == 'WORLD-BIBLE'][0]
check('tag counts + where from', w['locked'] == 2 and w['open'] == 1 and w['from'] == 'my-lore', w)

print('== CANON')
cmd = api.room_cmds['CANON']['fn']
check('CANON alone lists', cmd({}, '') == [] and 'WORLD-BIBLE' in said[-1][0] and 'example-canon' in said[-1][0])
cmd({}, 'world bible')
check('CANON <words> brings the file, doc = its path', said[-1][0].startswith('Canon WORLD-BIBLE.md') and 'Grey King' in said[-1][0] and said[-1][1].endswith('WORLD-BIBLE.md'))
import time as _t
R = {'lines': [{'doc': said[-1][1], 'ts': _t.strftime('%Y-%m-%d %H:%M:%S')}]}
try: cmd(R, 'world bible'); check('a file the room has is not sent twice', False)
except ValueError as e: check('a file the room has is not sent twice', 'already in the room' in str(e))
R['lines'][0]['ts'] = '2020-01-01 00:00:00'
n = len(said); cmd(R, 'world bible'); check('a changed file is sent again', len(said) == n + 1)
cmd({}, 'world-bible #villains')
check('a section only', 'section "Villains"' in said[-1][0] and 'Grey King' in said[-1][0] and 'sky realm' not in said[-1][0])
cmd({}, 'big-canon')
check('a big file is cut with its section list', len(said[-1][0]) < 13500 and 'more characters' in said[-1][0] and 'Part 11' in said[-1][0])
for bad in ('nothing here', 'world #no such part'):
    try: cmd({}, bad); check('refused: ' + bad, False)
    except ValueError: check('refused: ' + bad, True)
del api.room_say
try: cmd({}, 'world bible'); check('older panel: short answer', False)
except ValueError as e: check('older panel: short answer', 'Canon WORLD-BIBLE' in str(e) and len(str(e)) <= 230)
api.room_say = lambda R, text, doc='': said.append((text, doc))

print('== folders + opening')
check('add a folder', 'canon files' in api.call('POST', '/api/p/lore-room/do', {'action': 'add_dir', 'dir': extra})['message'])
check('its file shows', 'side-story' in [f['name'] for f in api.call('GET', '/api/p/lore-room/state')['files']])
for b in ({'action': 'add_dir', 'dir': os.path.join(root, 'nope')}, {'action': 'add_dir', 'dir': os.path.join(root, 'Panel')}, {'action': 'add_dir', 'dir': root}, {'action': 'add_dir', 'dir': os.path.splitdrive(root)[0] + os.sep}):
    try: api.call('POST', '/api/p/lore-room/do', b); check('refused folder ' + b['dir'], False)
    except (ValueError, PermissionError): check('refused folder ' + os.path.basename(b['dir']), True)
api.call('POST', '/api/p/lore-room/do', {'action': 'drop_dir', 'dir': extra})
check('drop a folder', 'side-story' not in [f['name'] for f in api.call('GET', '/api/p/lore-room/state')['files']] and os.path.isdir(extra))
o = api.call('POST', '/api/p/lore-room/do', {'action': 'opening', 'canon': 'WORLD-BIBLE', 'idea': 'Write the Grey King backstory.'})
op = api.call('POST', '/api/p/lore-room/do', {'action': 'opening', 'canon': 'WORLD-BIBLE', 'preset': 'writers', 'idea': 'Go.'})
check('the paid room names its seats (paid seats only answer when named)', '@fable @gemini' in op['text'])
check('free seats are the default (first preset)', list(api.room_presets)[0] == 'writers-free')
check('opening message starts with CANON', o['text'].startswith('CANON WORLD-BIBLE\n\n') and o['text'].endswith('backstory.'))
try: api.call('POST', '/api/p/lore-room/do', {'action': 'opening', 'canon': '', 'idea': ' '}); check('empty idea refused', False)
except ValueError: check('empty idea refused', True)
api.call('POST', '/api/p/lore-room/do', {'action': 'default', 'name': 'WORLD-BIBLE'})
check('default canon saved', api.cfg()['default_canon'] == 'WORLD-BIBLE' and api.saved >= 3)

print('== file fence + agent tool')
check('serves a canon file', api.call('GET', '/api/p/lore-room/file', {'p': os.path.join(pack, 'WORLD-BIBLE.md')})[0] == 'FILE')
for bad in (os.path.join(pack, 'secret.json'), os.path.join(pack, '..', 'plugin.json'), os.path.join(extra, 'side-story.txt')):
    try: api.call('GET', '/api/p/lore-room/file', {'p': bad}); check('refused ' + os.path.basename(bad), False)
    except PermissionError: check('refused ' + os.path.basename(bad), True)
ag = api.agent['p_lore-room_canon']['fn']
check('agent tool reads and lists', 'Grey King' in ag({'name': 'world bible'}, None) and 'WORLD-BIBLE' in ag({'name': ''}, None)['files'])

print('== the panel part')
class PluginAPI: pass
seen = []
g = {'PluginAPI': PluginAPI, 'room_cmd_say': lambda R, text, files=None, doc='pull': seen.append((R, text, doc)) or 'line'}
exec(compile(open(os.path.join(PLUG, 'parts', '90x_room_say.py'), encoding='utf-8').read(), 'part', 'exec'), g)
check('part adds room_say to the api', PluginAPI().room_say({'id': 'r'}, 'hello', doc='x.md') == 'line' and seen[-1] == ({'id': 'r'}, 'hello', 'x.md'))

print('== staff job')
jj = json.load(open(os.path.join(HERE, '..', '..', '..', 'Panel', 'staff', 'jobs.d', 'lore-room.json'), encoding='utf-8'))
check('job shape + tools exist', jj['jobs'][0]['dept'] == 'writing' and all(t in api.agent or t == 'write_note' for t in jj['jobs'][0]['tools']))
check.done('t_lore_room')

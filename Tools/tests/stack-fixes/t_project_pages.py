# Nov 25: the chat reads the project page first (90i_project_pages.py + Tools/project_lookup.py), on a temp Library.
import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
ns = load()
lib = tempfile.mkdtemp(prefix='lbtest-lib-'); pd = os.path.join(lib, 'Projects'); os.makedirs(pd)
ns['LIB_DIR'] = lib
ns['TOOLS'] = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')   # this checkout's Tools
filler = '\n'.join('- Filler fact number %d about paint colours [Chat %d]' % (i, i) for i in range(400))
page = ('# Robot\n\nBuilt ...\n\n## Summary\n\nRobot is a 5.5 foot robot.\n\n## What it is\n\n%s\n\n## Decisions\n\n'
        '- Picked a 40:1 worm drive for the shoulder [Shoulder chat]\n- Chose a 16S LiFePO4 battery pack [Battery chat]\n\n'
        '## My notes\n\nThe elbow uses NEMA 23.\n\n## Sources\n\n- Shoulder chat (`x.md`)\n' % filler)
open(os.path.join(pd, 'Robot.md'), 'w', encoding='utf-8').write(page)
open(os.path.join(pd, 'Battle Buddies.md'), 'w', encoding='utf-8').write('# Battle Buddies\n\n## Summary\n\nESP32 creatures.\n\n## My notes\n\n(yours - the builder never changes this section)\n')
json.dump({'_about': 'x', 'the robot': 'Robot', 'Gizmo': 'Battle Buddies', 'KC': 'Khaos Continuum', 'bot': 'Robot', '_files': {}}, open(os.path.join(pd, 'aliases.json'), 'w'))

passed = []
ns['_chat_before_projects'] = lambda self, b: passed.append(b)
ns['is_owner'] = lambda: True
def send(msg, cid='c1'):
    passed.clear(); b = {'chat_id': cid, 'messages': [{'role': 'user', 'content': msg}]}; ns['projects_chat'](None, b); return b

b = send('what battery did we pick for robot?')
sysm = b['messages'][0]['content'] if b['messages'][0]['role'] == 'system' else ''
ok('a message naming a project gets its page first', 'Robot is a 5.5 foot robot' in sysm and passed)
ok('the slice keeps the matching decision and his own notes', '16S LiFePO4' in sysm and 'NEMA 23' in sysm)
ok('the slice fits the budget (big page cut down)', len(sysm) < ns['PROJ_PAGE_BUDGET'] + 400 and len(page) > 20000, len(sysm))
ok('the Sources list is left out', '`x.md`' not in sysm)
b = send('how is the robot shoulder holding up')
ok('an alias from aliases.json finds the page', b['messages'][0]['role'] == 'system' and 'worm drive' in b['messages'][0]['content'])
b = send('draw gizmo again')
ok('alias for another project, empty notes placeholder not passed on', 'ESP32 creatures' in b['messages'][0]['content'] and '(yours' not in b['messages'][0]['content'])
b = send('KC card stats')
ok('alias to a project without a page: nothing added', b['messages'][0]['role'] == 'user')
b = send('a robotics bottle opener')
ok('no whole-word match, nothing added (and a 3-letter alias is ignored)', b['messages'][0]['role'] == 'user')
b = send('what is the weather')
ok('other questions unchanged', b['messages'][0]['role'] == 'user' and passed)
b = send('/archive Robot\n' + 'x ' * 300)
ok('/archive messages are left to the archive part', b['messages'][0]['role'] == 'user')
ns['is_owner'] = lambda: False
b = send('tell me about robot')
ok('other workspaces do not get his pages', b['messages'][0]['role'] == 'user')
ok('the chain still ends in the real chat (90i wraps the archive parts; 90j /update wraps 90i)', ns['Handler'].chat is ns['projects_chat'] or (ns['Handler'].chat is ns.get('archive_files_chat') and ns['_chat_before_files'] is ns['projects_chat']))
print('\n%d/%d passed' % (sum(R), len(R)))

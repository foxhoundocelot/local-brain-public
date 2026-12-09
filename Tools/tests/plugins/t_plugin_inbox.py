# t_plugin_inbox.py - the plug-in inbox (Panel\plugins\plugin-inbox): fake inbox notes (with duplicates and a messy one) are read,
# merged, saved to candidates.json, written to the memory note and moved to done\. Temp folders, fake api, no panel, no network.
import os, sys, json, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from fakeapi import load_plugin, Checker
check = Checker()
PLUG = os.path.join(HERE, '..', '..', '..', 'Panel', 'plugins', 'plugin-inbox')

root = tempfile.mkdtemp(prefix='pinbox_')
os.makedirs(os.path.join(root, 'Panel')); os.makedirs(os.path.join(root, 'Handoff'))
api, meta, ns = load_plugin(PLUG, cfg={'root': root, 'settle': 0})
X = api._inbox
inbox = os.path.join(root, 'Plugin-Inbox')

print('== setup')
check('plugin.json is public api 2', meta.get('public') is True and meta.get('api') == 2)
check('inbox + done folders made, template copied', os.path.isdir(os.path.join(inbox, 'done')) and os.path.isfile(os.path.join(inbox, 'TEMPLATE.md')))
check('routes', ('GET', '/api/p/plugin-inbox/state') in api.routes and ('POST', '/api/p/plugin-inbox/do') in api.routes)
check('runner tool + agent tool', 'p_plugin-inbox_scout' in api.runner and 'p_plugin-inbox_ideas' in api.agent)
check('tab + page script + night loop + busy check', api.pages and api.scripts == ['/p/plugin-inbox/page.js'] and len(api.bg) == 1 and api.is_busy() == [])
check('page.js exists', os.path.isfile(os.path.join(PLUG, 'page.js')))

print('== parsing')
p = X['parse']('# Road walk\n- **Name**: Road walk test\n- What it does: follows roads\n- Paths: C:\\A\\x.cs; C:\\B\\y.ps1\n- Run command:\n  `game.exe -walk out`\n- Status: built (staged)\n')
check('bold key', p.get('name') == 'Road walk test', p)
check('paths split', p.get('paths') == ['C:\\A\\x.cs', 'C:\\B\\y.ps1'], p.get('paths'))
check('value on the next line', 'game.exe -walk out' in p.get('run', ''), p.get('run'))
check('status read', p.get('status', '').startswith('built'))
p2 = X['parse']('## Name\nFoliage recolor\n## What it does\nRepaints trees.\n')
check('heading sections', p2.get('name') == 'Foliage recolor' and p2.get('what') == 'Repaints trees.', p2)

print('== a night read with duplicates')
def note(fn, text): open(os.path.join(inbox, fn), 'w', encoding='utf-8').write(text)
note('2026-12-08-roadwalk.md', 'Name: Road walk test\nWhat it does: walks roads\nPaths: C:\\G\\KCRoadWalk.cs\nRun command: kc.exe -kcroadwalk out\n')
note('2026-12-08-roadwalk-2.md', 'Name: KC road walk\nWhat it does: walks every road and sidewalk and lists the gaps by town\nPaths: C:\\G\\KCRoadWalk.cs; C:\\G\\other.cs\nMade by chat: map chat\n')
note('2026-12-08-foliage.md', 'Name: Foliage recolor\nWhat it does: repaints trees\nStatus: built\n')
note('2026-12-08-messy.md', 'just some words, no fields at all\n')
note('2026-12-08-foliage-recolour-again.md', 'Name: foliage recolor\nGames: any\n')
r = X['scan']('night')
st = X['state']()
names = sorted(c['name'] for c in st['candidates'])
check('3 ideas (2 duplicates merged)', len(st['candidates']) == 3, names)
rw = next(c for c in st['candidates'] if 'KCRoadWalk' in ' '.join(c.get('paths') or []))
check('shared path merged, longer text kept', 'sidewalk' in rw['what'] and rw['status'] == 'merged' and len(rw['sources']) == 2, rw)
check('paths added up', len(rw['paths']) == 2, rw['paths'])
fo = next(c for c in st['candidates'] if c['name'].lower() == 'foliage recolor')
check('built status kept through a merge', fo['status'] == 'built' and fo.get('games') == 'any', fo)
check('a note with no fields still listed by its file name', any(c['name'] == 'messy' for c in st['candidates']), names)
check('files moved to done', sorted(os.listdir(os.path.join(inbox, 'done'))) and not [f for f in os.listdir(inbox) if f.endswith('.md') and f not in ('TEMPLATE.md', 'MORNING.md')])
check('candidates.json saved', json.load(open(os.path.join(inbox, 'candidates.json'), encoding='utf-8'))['last_night'])
mem = open(os.path.join(root, 'Handoff', 'PLUGIN-CANDIDATES.md'), encoding='utf-8').read()
check('memory note lists every idea', all(n in mem.lower() for n in ('road walk', 'foliage recolor', 'messy')))
check('morning note', 'new idea' in open(os.path.join(inbox, 'MORNING.md'), encoding='utf-8').read())
check('logged', any('Plug-in inbox' in l for l in api.logs))

print('== a second night: a new report of a known tool merges, nothing doubles')
note('2026-12-09-roadwalk-3.md', 'Name: Road walk test\nTest command: run it\n')
X['scan']('night')
check('still 3', len(X['state']()['candidates']) == 3)

print('== status button, runner tool, route')
r = api.call('POST', '/api/p/plugin-inbox/do', {'action': 'status', 'id': rw['id'], 'status': 'skipped'})
check('status set', 'skipped' in r['message'] and next(c for c in X['state']()['candidates'] if c['id'] == rw['id'])['status'] == 'skipped')
try: api.call('POST', '/api/p/plugin-inbox/do', {'action': 'status', 'id': rw['id'], 'status': 'install'}); check('a bad status refused', False)
except ValueError: check('a bad status refused', True)
check('runner list', len(api.runner['p_plugin-inbox_scout']({'action': 'list'})['candidates']) == 3)
r = api.call('POST', '/api/p/plugin-inbox/do', {'action': 'hour', 'hour': 4})
check('hour saved', api.cfg()['hour'] == 4 and api.saved == 1)
check('nothing installed: no Plugins folder made', not os.path.isdir(os.path.join(root, 'Plugins')))

print('== a plug-in made of several tools: Covers')
note('2026-12-10-lineage-loop.md', 'Name: Lineage build loop\nWhat it does: builds and tests\n')
note('2026-12-10-frame-finder.md', '# Video frame finder\nWhat: a time into a frame\n')
note('2026-12-10-zz-test-loop-built.md', '# Game test loop\n- **Status**: built (staged)\n- **Plug-in**: unity-test-loop\n- **Covers**:\n'
     '  - 2026-12-10-lineage-loop.md\n  - 2026-12-10-frame-finder\n  - no-such-note.md\n')
r = X['scan']('night')
cs = {c['name']: c for c in X['state']()['candidates']}
check('covered ideas take the status + plug-in', all(cs[n]['status'] == 'built' and cs[n]['plugin'] == 'unity-test-loop' and 'Game test loop' in cs[n]['note']
                                                   for n in ('Lineage build loop', 'Video frame finder')), cs)
check('the covering note itself is built', cs['Game test loop']['status'] == 'built' and cs['Game test loop']['plugin'] == 'unity-test-loop')
check('the read says so', 'part of a plug-in' in r['message'], r['message'])
check('a skipped idea is left alone', next(c for c in X['state']()['candidates'] if c['id'] == rw['id'])['status'] == 'skipped')
r2 = X['scan']('night')
check('a second read changes nothing more', 'part of a plug-in' not in r2['message'])

print('== a note still being written, a note that cannot move')
api.cfg()['settle'] = 300
note('2026-12-11-fresh.md', 'Name: Fresh tool')
r = X['scan']('night')
check('a note changed in the last 5 min waits', 'still being written' in r['message'] and os.path.isfile(os.path.join(inbox, '2026-12-11-fresh.md'))
      and not any(c['name'] == 'Fresh tool' for c in X['state']()['candidates']), r['message'])
api.cfg()['settle'] = 0
import shutil as _sh
real_move = ns['shutil'].move
def bad_move(a, b): raise PermissionError('open in another program')
ns['shutil'].move = bad_move
try: r = X['scan']('night')
finally: ns['shutil'].move = real_move
check('a note that cannot move stays, but its idea is saved', 'could not be moved' in r['message'] and os.path.isfile(os.path.join(inbox, '2026-12-11-fresh.md'))
      and any(c['name'] == 'Fresh tool' for c in X['state']()['candidates']), r['message'])
r = X['scan']('night')
check('next read moves it, no double idea', not os.path.isfile(os.path.join(inbox, '2026-12-11-fresh.md'))
      and len([c for c in X['state']()['candidates'] if c['name'] == 'Fresh tool']) == 1, r['message'])

print('== staff job file')
j = json.load(open(os.path.join(HERE, '..', '..', '..', 'Panel', 'staff', 'jobs.d', 'plugin-inbox.json'), encoding='utf-8'))
job = j['jobs'][0]
check('job shape', all(k in job for k in ('id', 'title', 'what', 'dept', 'tools', 'playbook', 'brain', 'plugin')) and job['dept'] == 'operations')
check('job tools exist', all(t in api.agent or t in ('write_note',) for t in job['tools']), job['tools'])
check.done('t_plugin_inbox')

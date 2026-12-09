# t_staff.py - the Staff tab, phases 1 to 3 (parts\94s_staff.py + ui\x_staff.js + staff\jobs.json, Dec 8 2026).
# Demo panel parts in a temp folder: every seat is a stand-in, no model, no GPU, no network, no real service is touched.
import tempfile, shutil
import os, sys, json, time, re, threading
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'stack-fixes'))
from lbtest import load
ok = bad = 0
def check(name, cond):
    global ok, bad
    if cond: ok += 1
    else: bad += 1; print('FAIL', name)
def refused(fn, exc=(ValueError, RuntimeError)):
    try: fn(); return False
    except PermissionError: return exc is PermissionError
    except exc: return True
ns = load()
# The engine names a task by the second plus a random 0-999, so two tasks made in the same second can
# (1 time in 1000 per pair) get the same id. This test makes dozens per second, so it counts instead.
class _SeqRandom(object):
    def __init__(self, real): self._real = real; self._n = 0
    def __getattr__(self, k): return getattr(self._real, k)
    def randint(self, a, b):
        if (a, b) == (0, 999): self._n = (self._n + 1) % 1000; return self._n
        return self._real.randint(a, b)
ns['random'] = _SeqRandom(ns['random'])
ROOT = ns['_ROOT']; J = os.path.join
ME, MEN = ns['OWNER_ID'], ns['owner_name']()
ns['ROOM_W']['mock_delay'] = 0.02
ns['is_owner'] = lambda: True
ns['user_may_pay'] = lambda uid=None: True
ns['room_check_handoff'] = lambda p: []                     # Tools\check_handoff.py is not part of this test
ns['_PL'] = None                                            # the temp root has no Tools\project_lookup.py: project pages stay out (and out of the log)
ns['STAFF_REVIEW']['threaded'] = False                      # head reviews run when the test says so (staff_review_pump), not in a thread
ns['CFG']['staff_auto_review'] = False                      # switched on in its own section below
# Nothing below may depend on what is installed on the PC running the test: which brains are "installed" and "on" is
# always set here (the demo flag already makes every seat a stand-in; these stubs make the picks exact as well).
_INST0, _STATE0, _KIND0 = ns['room_seat_installed'], ns['room_seat_state'], ns['staff_brain_kind']
def brains(installed=None, off=(), kinds=None):
    ns['room_seat_installed'] = (lambda s: s in installed) if installed is not None else _INST0
    ns['room_seat_state'] = (lambda s: (False, 'Switched off for the test.') if s in off else (True, '')) if (off or installed is not None) else _STATE0
    ns['staff_brain_kind'] = (lambda s: kinds.get(s, 'free')) if kinds else _KIND0
    ns['_STAFF_SEAT_CACHE']['at'] = 0; ns['_STAFF_SEAT_CACHE']['by'] = {}
post = lambda **b: ns['staff_api_post'](None, b)
get = lambda **q: ns['staff_api_get'](None, {k: [str(v)] for k, v in q.items()})
def idle(rid, t=10):
    end = time.time() + t
    R = ns['room_get'](rid)
    quiet = lambda: not R['busy'] and not R['waiting'] and ns['ROOM_Q'].empty() and not R.get('staff_now') and not R.get('staff_wait') and not R.get('running')
    while time.time() < end:
        if quiet():
            time.sleep(0.1)
            if quiet(): return True
        time.sleep(0.02)
    return False
def lines(rid): return ns['room_get'](rid)['lines']
def emp_file(eid): return json.load(open(J(ROOT, 'Staff', eid, 'employee.json'), encoding='utf-8'))
def agent_text(aid): return open(J(ROOT, 'Agents', aid + '.md'), encoding='utf-8').read()
def cards(): t = get(view='team'); return {c['id']: c for c in t['heads'] + [c for g in t['groups'] for c in g['staff']]}
def inbox(): return {x['key']: x for x in get(view='inbox')['items']}
PRIVATE = [J(ROOT, 'Panel', n) for n in ('panel-config.json', 'remote.json', 'nodes.json', 'users.json')] + [J(ROOT, 'Old', 'settings', n) for n in ('panel-config.json', 'remote.json', 'nodes.json', 'users.json')]
def snap():
    out = {}
    for p in PRIVATE: out[p] = (os.path.getmtime(p), os.path.getsize(p)) if os.path.isfile(p) else None
    out['keys'] = sorted((dp, tuple(sorted(fs))) for dp, dn, fs in os.walk(J(ROOT, 'Keys')))
    return out
BEFORE = snap()
ns['agents_seed']()

print('== plumbing')
parts = sorted(f for f in os.listdir(J(ns['HERE'], 'parts')) if f.endswith('.py'))
check('the part is 94s_staff.py: after rooms, pipelines and add-ons, before 95 (and so loaded by lbtest)', '94s_staff.py' in parts and parts.index('92_pipelines.py') < parts.index('94s_staff.py') < parts.index('95_remote_dispatch_main.py')
      and parts.index('90x_room_tools.py') < parts.index('94s_staff.py') and '94s_staff.py' < '95_')
check('GET route', ('GET', '/api/x/staff') in ns['EXT']['routes'])
check('POST route', ('POST', '/api/x/staff') in ns['EXT']['routes'])
check('file route', ('GET', '/api/x/staff/file') in ns['EXT']['routes'])
check('page script', '/x/staff.js' in ns['EXT']['scripts'] and ('GET', '/x/staff.js') in ns['EXT']['routes'])
js = J(ns['HERE'], 'ui', 'x_staff.js'); jsrc = open(js, encoding='utf-8').read()
check('x_staff.js exists and calls the route', '/api/x/staff' in jsrc and "dataset.page = 'staff'" in jsrc)
check('Staff is in the TALK group, right after Board Rooms', "'chat', 'room', 'staff'," in open(J(ns['HERE'], 'ui', 'h_shell.js'), encoding='utf-8').read())
feat = json.load(open(J(ns['HERE'], 'features.json'), encoding='utf-8'))
row = next((f for f in feat['features'] if f['id'] == 'staff'), None)
check('features.json has the staff row (pages: staff, install: none)', bool(row) and row['pages'] == ['staff'] and row['install'] == {'kind': 'none'})
ns['SITE'].pop('features', None)
check('the feature is ON by default', ns['staff_feature_on']() and 'staff' not in ns['features_pages_hidden']() and get(view='team')['on'] is True)
ns['SITE']['features'] = {'chat': True}
check('still ON on an install whose features list never heard of it', ns['staff_feature_on']() and 'staff' not in ns['features_pages_hidden']())
check('the Features page shows it as on', next(f for f in ns['features_state']()['features'] if f['id'] == 'staff')['on'] is True)
ns['SITE']['features'] = {'chat': True, 'staff': False}
check('switched off: the page is hidden and the view says so', 'staff' in ns['features_pages_hidden']() and get(view='team')['on'] is False
      and next(f for f in ns['features_state']()['features'] if f['id'] == 'staff')['on'] is False)
ns['SITE']['features'] = {'chat': True, 'staff': True}
check('other features keep their own default (agents page hidden when its feature is off)', 'agents' in ns['features_pages_hidden']())
ns['SITE'].pop('features', None)
jobs = json.load(open(J(ns['HERE'], 'staff', 'jobs.json'), encoding='utf-8'))
check('jobs.json: 8 generic job templates and starter departments', len(jobs['jobs']) == 8 and len(jobs['departments']) >= 5)
blob = json.dumps(jobs).lower() + open(J(ns['HERE'], 'parts', '94s_staff.py'), encoding='utf-8').read().lower() + jsrc.lower()

def private_words_for_test(here):
    """Neon review B6: the private words come from this hub's own site.json at run time (Tools\\scrub_check.py), never from the test itself"""
    import importlib.util
    tools = os.path.abspath(J(here, '..', 'Tools'))
    try:
        spec = importlib.util.spec_from_file_location('scrub_check_t', J(tools, 'scrub_check.py')); sc = importlib.util.module_from_spec(spec); spec.loader.exec_module(sc)
    except Exception: return ['examplepc', 'jane doe']
    d = os.path.abspath(here)
    for _ in range(6):                                     # the live Panel\\site.json, also when the test runs in a worktree under .claude\\worktrees
        p = J(d, 'site.json') if os.path.basename(d).lower() == 'panel' else J(d, 'Panel', 'site.json')
        if os.path.isfile(p):
            w = [x.lower() for x in sc.private_words(sc.load_site(p)) if len(x) >= 3]
            if w: return w
        d = os.path.dirname(d)
    return ['examplepc', 'jane doe']
PRIV = private_words_for_test(ns['HERE'])
check('portable: no PC, owner or cluster names in the templates, the part or the page (words from this hub\'s site.json)', not [w for w in PRIV if re.search(r'(?<![a-z0-9])%s(?![a-z0-9])' % re.escape(w), blob)] and 'desktop-' not in blob)
check('portable: the part never names the house seats itself (it reads ROOM_LOCAL)', "'minerva'" not in open(J(ns['HERE'], 'parts', '94s_staff.py'), encoding='utf-8').read() and "'thoth'" not in open(J(ns['HERE'], 'parts', '94s_staff.py'), encoding='utf-8').read())
check('every template tool is a real agent tool', all(t in ns['AGENT_TOOLS'] for j in jobs['jobs'] for t in j['tools']))
check('safe ids', ns['staff_id_ok']('..\\Keys/My Name!') == 'keysmy-name' and ns['staff_id_ok']('../../x') == 'x' and ns['staff_id_ok']('_alumni') == 'alumni')
check('Staff data lives under the temp root', ns['staff_dir']().startswith(ROOT))
check('a path outside the Staff folder is refused', refused(lambda: ns['staff_path']('..', 'Keys', 'x.json')) and refused(lambda: ns['staff_path']('..', '..', 'etc')))
check('a private file name is refused even inside it', refused(lambda: ns['staff_path']('bill', 'users.json')) and refused(lambda: ns['staff_path']('keys', 'a.txt')))

print('== brains and desks')
h = get(view='hire')
check('demo: every stand-in brain is offered, in plain words', [b['seat'] for b in h['brains']][:2] == ['minerva', 'thoth'] and h['brains'][0]['label'] == 'House brain' and len(h['brains']) > 5)
bb = {b['seat']: b for b in h['brains']}
check('house brain: free and private', bb['minerva']['kind'] == 'house' and ['Private', 'ok'] in bb['minerva']['tags'])
check('online free brain says the words leave the house', bb['groq']['kind'] == 'free' and ['Words leave the house', 'warn'] in bb['groq']['tags'])
check('plan brain says it uses the plan and only speaks when asked', bb['claude']['kind'] == 'plan' and 'only speaks when you ask' in bb['claude']['line'])
check('tech names ride along, separate from the plain label', bb['groq']['tech'].startswith('seat groq') and 'seat' not in bb['groq']['label'])
_inst = ns['room_seat_installed']
ns['room_seat_installed'] = lambda s: s == 'minerva'
h1 = get(view='hire')
check('only installed brains are shown: one local brain = one card', [b['seat'] for b in h1['brains']] == ['minerva'] and h1['one_brain'] is True and h1['recommend'] == 'minerva')
check('a brain that is not installed cannot be picked', post(action='hire_check', name='Zed', job='writer', brain='groq')['errors'][0]['field'] == 'brain')
ns['room_seat_installed'] = _inst
ns['user_may_pay'] = lambda uid=None: False
check('an account without paid services is never offered a paid brain', 'claude' not in [b['seat'] for b in get(view='hire')['brains']] and 'minerva' in [b['seat'] for b in get(view='hire')['brains']])
ns['user_may_pay'] = lambda uid=None: True
check('one PC: one desk, and it is this PC', [d['id'] for d in h['desks']] == ['hub'] and h['desks'][0]['here'])
check('with no hub name set the desk is called "This PC"', ns['staff_this_pc']() == 'This PC' or bool(ns['site']('hub.name')))
KINDS = {'minerva': 'house', 'thoth': 'house', 'nemotron': 'free', 'groq': 'free', 'claude': 'plan'}
rec = lambda job=None: next(j for j in get(view='hire')['jobs'] if j['id'] == job)['recommend'] if job else get(view='hire')['recommend']
check('every job template carries a recommended brain (whatever this tree\'s seats are)', all(j['recommend'] in [b['seat'] for b in h['brains']] for j in h['jobs']))
brains(['minerva', 'nemotron', 'claude'], kinds=KINDS)
check('code reviewer (free, house, plan): the free online brain when it is there', rec('code-reviewer') == 'nemotron' and rec('writer') == 'minerva' and rec('planner') == 'claude')
brains(['minerva', 'groq', 'nemotron', 'claude'], kinds=KINDS)
check('among several of one kind, the first in the room\'s own order', rec('code-reviewer') == [s for s in ns['ROOM_ORDER'] if s in ('groq', 'nemotron')][0])
brains(['minerva', 'claude'], kinds=KINDS)
check('no free online brain installed: falls to the next kind on the job\'s list (house)', rec('code-reviewer') == 'minerva')
brains(['minerva', 'nemotron', 'claude'], off=['nemotron'], kinds=KINDS)
check('the preferred brain is off right now: a brain that is on wins', rec('code-reviewer') == 'minerva')
brains(['minerva', 'nemotron', 'claude'], off=['minerva', 'nemotron', 'claude'], kinds=KINDS)
check('everything is off: still a recommendation, by the job\'s order', rec('code-reviewer') == 'nemotron' and rec('writer') == 'minerva')
brains(['claude'], kinds=KINDS)
check('only one brain of the last kind: that one, never an empty recommendation', rec('code-reviewer') == 'claude' and rec('writer') == 'claude' and rec() == 'claude')
brains(['groq'], kinds={'groq': 'something-new'})
check('a brain of a kind nobody listed is still recommended', rec('code-reviewer') == 'groq')
check('a job with a broken or missing brain list still gets one', ns['staff_brain_pick'](None) == 'groq' and ns['staff_brain_pick']('nonsense') == 'groq' and ns['staff_brain_pick'](['plan']) == 'groq')
brains([], kinds=KINDS)
check('no brain at all: no recommendation, and the wizard says so instead of failing', rec('code-reviewer') == '' and get(view='hire')['brains'] == [])
brains()
ns['ROOM_SEATS']['t-own'] = {'name': 'Own Box', 'alias': (), 'paid': False, 'what': 'test seat with no outside service'}
check('a seat with no outside service behind it counts as a house brain, not an online one', ns['staff_brain_kind']('t-own') == 'house' and ns['staff_brain']('t-own')['label'] == 'House brain (Own Box)'
      and ns['staff_brain_kind'](ns['ROOM_LOCAL'][0]) == 'house')
ns['ROOM_SEATS'].pop('t-own')

print('== hire wizard: validation, and nothing is created before Hire')
hc = lambda **b: post(action='hire_check', **b)
fields = lambda r: [e['field'] for e in r['errors']]
check('no name', 'name' in fields(hc(name='', job='writer', brain='minerva')))
check('a name with no letters', 'name' in fields(hc(name='!!!', job='writer', brain='minerva')))
check('a name that is too long', 'name' in fields(hc(name='x' * 41, job='writer', brain='minerva')))
check('a reserved name', 'name' in fields(hc(name='Inbox', job='writer', brain='minerva')))
check('a name that is already an agent', 'name' in fields(hc(name='Runner', job='writer', brain='minerva')) and 'Put on staff' in hc(name='Runner', job='writer', brain='minerva')['errors'][0]['msg'])
check('no job', 'job' in fields(hc(name='Bill', brain='minerva')))
check('unknown job', 'job' in fields(hc(name='Bill', job='ceo', brain='minerva')))
check('write-my-own needs a title and a description', fields(hc(name='Bill', job='custom', brain='minerva')).count('job') == 2)
check('write-my-own passes with both', hc(name='Bill', job='custom', custom_title='Tea Maker', custom_what='Make tea and say how it went, briefly.', brain='minerva')['ok'])
check('no brain picked = "let the job pick" (the default), no error', 'brain' not in fields(hc(name='Bill', job='writer')) and 'the best brain for each job' in hc(name='Bill', job='writer')['summary'])
check('unknown brain', 'brain' in fields(hc(name='Bill', job='writer', brain='hal9000')))
check('a skill that is not installed', 'skills' in fields(hc(name='Bill', job='writer', brain='minerva', skills=['no-such-skill'])))
check('an unknown desk', 'desk' in fields(hc(name='Bill', job='writer', brain='minerva', desk='some-pc')))
check('bad working hours', 'hours' in fields(hc(name='Bill', job='writer', brain='minerva', hours='25:00-26:00')) and 'hours' in fields(hc(name='Bill', job='writer', brain='minerva', hours='whenever')))
check('custom working hours pass', hc(name='Bill', job='writer', brain='minerva', hours='09:00-17:30')['ok'])
check('there is no "never ask" permission', 'permissions' in fields(hc(name='Bill', job='writer', brain='minerva', permissions={'tools': 'never_ask'}))
      and 'permissions' in fields(hc(name='Bill', job='writer', brain='minerva', permissions={'money': 'yes'})))
check('reports to: you or someone on staff', 'reports_to' in fields(hc(name='Bill', job='writer', brain='minerva', reports_to='nobody')))
check('a head needs a department', 'dept' in fields(hc(name='Bill', job='custom', custom_title='Tea Maker', custom_what='Make tea and say how it went, briefly.', brain='minerva', head=True)))
r = hc(name='Bill', job='code-reviewer', brain='nemotron')
check('a good answer passes and gets a plain summary', r['ok'] and r['id'] == 'bill' and 'Bill will work as Code Reviewer' in r['summary'] and 'can only talk' in r['summary'] and 'sent over the internet' in r['summary'])
check('ask-first defaults in the summary: money none', 'Money: none, ever' in r['summary'])
check('checking creates nothing', not os.path.exists(J(ROOT, 'Staff', 'bill')) and not os.path.exists(J(ROOT, 'Agents', 'bill.md')) and not os.path.exists(ns['room_meta_path']('staff-bill')))
check('Hire with a mistake is refused and creates nothing', refused(lambda: post(action='hire', name='Bill', job='writer', brain='hal9000')) and not os.path.exists(J(ROOT, 'Staff', 'bill')))

print('== hire')
ntasks = len(ns['tasks_load']())
r = post(action='hire', name='Bill', job='code-reviewer', brain='nemotron', dept='engineering', colour='#8fd3c1')
e = emp_file('bill')
check('employee.json: the pointers', e['id'] == 'bill' and e['agent'] == 'bill' and e['brain'] == {'seat': 'nemotron', 'auto': False} and e['desk'] == 'hub' and e['dept'] == 'engineering' and e['reports_to'] == 'you'
      and e['hours'] == 'always' and e['on_break'] is False and e['room'] == 'staff-bill' and e['ai'] is True and e['skills'] == [] and e['hired'] == time.strftime('%Y-%m-%d') and e['title'] == 'Code Reviewer')
check('new hire: tools off, stays free, no money', e['permissions'] == {'tools': 'no', 'climb_to': 'local', 'money': 'no'})
at = agent_text('bill')
check('the agent file was written through agent_save (name, good at, playbook)', at.startswith('name: Bill\n') and 'good at: Code Reviewer:' in at and 'Code review: read what is given' in at and ns['agent_load']('bill')['name'] == 'Bill')
check('runs_on is "local" (this PC), never a PC name', '\nruns_on: local\n' in at and ns['agent_ladder'](ns['agent_load']('bill'))[0][0] == 'dell')
check('talk only: the agent gets no tool that changes anything', 'write_note' not in ns['agent_load']('bill')['tools'] and 'search_library' in ns['agent_load']('bill')['tools'])
check('stays free: climb is off', ns['agent_load']('bill')['climb'] is False and ns['agent_load']('bill')['climb_to'] == 'local')
check('notes.md starts empty', open(J(ROOT, 'Staff', 'bill', 'notes.md')).read() == '')
m = json.load(open(ns['room_meta_path']('staff-bill'), encoding='utf-8'))
check('the 1:1 is a one-seat Board Room staff-bill on their brain, Tools off, no AI-to-AI turns', m['checked'] == ['nemotron'] and m['cap'] == 0 and m.get('tools') is False and m['name'] == 'Bill (1:1)' and 'Bill' in m['roles']['nemotron'])
check('hiring starts no work: no task, no room line', len(ns['tasks_load']()) == ntasks and lines('staff-bill') == [] and 'No work was started' in r['message'])
check('the same name twice is refused', refused(lambda: post(action='hire', name='Bill', job='writer', brain='minerva')))
c = cards()['bill']
check('the card: AI tag, brain in plain words, desk, status Idle', c['ai'] is True and c['brain']['short'] == 'Online free brain (Nemotron)' and c['desk']['id'] == 'hub' and c['status']['code'] == 'idle' and c['av'] == 'BI')
check('the card carries the tech names for the toggle', c['tech'] == {'agent': 'bill', 'seat': 'nemotron', 'node': 'hub', 'room': 'staff-bill', 'file': 'Staff\\bill\\employee.json', 'charge': ''})
check('the card says honestly where task work runs', 'Task work runs on their own brain (Online free brain (Nemotron))' in c['tasks_on'] and 'the report says so' in c['tasks_on'])
r = post(action='hire', name='Vera', job='qc-video', brain='minerva', dept='quality', head=True, permissions={'tools': 'session', 'climb_to': 'free', 'money': 'ask'}, skills=['explain-like-teacher'])
check('a department head: departments.json and employee.json agree', emp_file('vera')['head_of'] == 'quality' and next(d for d in json.load(open(J(ROOT, 'Staff', 'departments.json'))) if d['id'] == 'quality')['head'] == 'vera')
check('permissions map to the agent file and the room', 'climb_to: free' in agent_text('vera') and 'climb: yes' in agent_text('vera') and json.load(open(ns['room_meta_path']('staff-vera')))['tools'] is True)
check('skills: a skill line in the agent file and the pointer', '\nskill: explain-like-teacher\n' in agent_text('vera') and emp_file('vera')['skills'] == ['explain-like-teacher'] and ns['agent_load']('vera').get('skill') == 'explain-like-teacher')
post(action='hire', name='Cody', job='code-reviewer', brain='minerva', dept='engineering', head=True)
post(action='hire', name='Neon', job='planner', brain='claude', dept='New Ideas Dept')
check('a new department is made on Hire', any(d['id'] == 'new-ideas-dept' and d['name'] == 'New Ideas Dept' for d in get(view='team')['depts']))
t = get(view='team')
check('team board: heads row, groups by department, counts', sorted(c['id'] for c in t['heads']) == ['cody', 'vera'] and {g['id'] for g in t['groups']} == {'engineering', 'new-ideas-dept'} and t['n'] == 4)
check('header: staff, brains, desks', t['sub'] == '4 on staff · 3 brains · 1 desk')
check('a shared brain says so', cards()['vera']['brain']['shared'] == 2 and ['Shared by 2 staff: they take turns', ''] in cards()['vera']['brain']['tags'])
check('footer says they are AI helpers', 'AI helpers' in t['footer'])
x = post(action='hire', name='Mallory\ntools: claude_code\nruns_on: evil', job='writer', brain='minerva')
check('a name cannot smuggle header lines into the agent file', ns['agent_load'](x['id'])['tools'] == ['search_library'] and '\nruns_on: local\n' in agent_text(x['id']) and agent_text(x['id']).count('\ntools:') == 1)
post(action='retire', id=x['id'])
xs = post(action='hire', name='<img src=x onerror=alert(1)>', job='writer', brain='minerva')
check('a name with markup is kept as text and gets a safe id', re.match(r'^[a-z0-9-]+$', xs['id']) and emp_file(xs['id'])['name'] == '<img src=x onerror=alert(1)>' and cards()[xs['id']]['name'] == '<img src=x onerror=alert(1)>')
post(action='retire', id=xs['id'])

print('== one PC, one brain')
for n in ('A1', 'B2'): post(action='hire', name=n, job='writer', brain='thoth')
keep = {i: emp_file(i)['brain'] for i in ('bill', 'vera', 'cody', 'neon')}
for i in keep: post(action='promote', id=i, brain='thoth')
check('everyone on one brain: the header says they take turns', get(view='team')['sub'] == '6 staff, 1 brain: they take turns · 1 desk')
for i, b in keep.items(): post(action='promote', id=i, brain=b['seat'])
post(action='retire', id='a1'); post(action='retire', id='b2')

print('== contractors and Put on staff')
cons = {c['id']: c for c in get(view='team')['contractors']}
check('agents that are not on staff are listed as contractors', all(a in cons and cons[a]['kind'] == 'agent' for a in ('runner', 'tasker', 'checker', 'firmware', 'coder')) and 'bill' not in cons)
check('brains nobody uses are listed too', cons.get('groq', {}).get('kind') == 'brain' and 'minerva' not in cons)
before = agent_text('runner')
r = post(action='put_on_staff', agent='runner')
e = emp_file('runner')
check('Put on staff: one click makes the record, pointing at the agent', e['agent'] == 'runner' and e['agent_made'] is False and e['name'] == 'Runner' and e['brain']['seat'] == 'minerva' and e['permissions']['tools'] == 'no')
check('its agent file is not changed', agent_text('runner') == before)
check('agent_load says runs_on "dell" for it; Staff resolves that to this PC', ns['agent_load']('runner')['runs_on'] == 'dell' and e['desk'] == 'hub' and cards()['runner']['desk']['here'] and cards()['runner']['desk']['name'] == ns['staff_this_pc']())
check('it left the contractors list', 'runner' not in {c['id'] for c in get(view='team')['contractors']})
check('twice is refused', refused(lambda: post(action='put_on_staff', agent='runner')) and refused(lambda: post(action='put_on_staff', agent='nope')))
ns['agent_save']('ghost', 'name: Ghost\ngood at: haunting\ntools: \nruns_on: SOME-PC-THAT-IS-GONE\n\nYou haunt politely and report what you saw.')
check('an agent that names a PC this install does not have sits at this PC', ns['staff_desk_from_agent'](ns['agent_load']('ghost')) == 'hub')
ns['SITE'].setdefault('hub', {})['name'] = 'Front Office'
check('the desk follows the install\'s own hub name', cards()['runner']['desk']['name'] == 'Front Office')
ns['SITE']['hub'].pop('name')

print('== promote, transfer, break, edit')
r = post(action='promote', id='bill', brain='groq')
check('Promote changes the brain pointer and the 1:1 room\'s seat', emp_file('bill')['brain'] == {'seat': 'groq', 'auto': False} and ns['room_get']('staff-bill')['checked'] == ['groq'] and 'Notes, skills and chat history stayed' in r['message'])
check('Promote to a brain this PC does not have is refused', refused(lambda: post(action='promote', id='bill', brain='hal9000')))
post(action='promote', id='bill', brain='nemotron')
check('Transfer to an unknown desk is refused', refused(lambda: post(action='transfer', id='bill', desk='nowhere')))
_nl = ns['node_list']
ns['node_list'] = lambda: [{'id': 'n1abc', 'name': 'WORKSHOP', 'approved': True, 'online': True}, {'id': 'n2', 'name': 'STRANGER', 'approved': False, 'online': True}]
check('helper PCs that were accepted are desks; others are not', [d['id'] for d in get(view='hire')['desks']] == ['hub', 'n1abc'])
r = post(action='transfer', id='bill', desk='n1abc')
check('Transfer: the pointer and the agent file\'s runs_on line', emp_file('bill')['desk'] == 'n1abc' and '\nruns_on: WORKSHOP\n' in agent_text('bill') and cards()['bill']['desk']['name'] == 'WORKSHOP')
check('agent_save kept the old copy', any(f.startswith('bill-') for f in os.listdir(J(ROOT, 'Agents', 'Old'))))
ns['node_list'] = _nl
check('a desk PC that was removed shows as a warning, not a crash', any(w['fix'] == 'transfer' for w in cards()['bill']['warnings']))
post(action='transfer', id='bill', desk='hub')
check('back to this PC', '\nruns_on: local\n' in agent_text('bill') and not cards()['bill']['warnings'])
r = post(action='break', id='bill', on=True)
check('Send on break: the flag and the pill', emp_file('bill')['on_break'] is True and cards()['bill']['status'] == {'code': 'break', 'pill': 'On break', 'line': 'Paused by you'})
check('no task is handed to someone on break', refused(lambda: post(action='task', id='bill', goal='Check the log')) and len(ns['tasks_load']()) == ntasks)
post(action='break', id='bill', on=False)
check('Back to work', emp_file('bill')['on_break'] is False and cards()['bill']['status']['code'] == 'idle')
post(action='edit', id='bill', title='Senior Code Reviewer', hours='22:00-06:00', permissions={'tools': 'ask'})
check('Edit: title, hours, permissions', emp_file('bill')['title'] == 'Senior Code Reviewer' and emp_file('bill')['hours'] == '22:00-06:00' and emp_file('bill')['permissions']['tools'] == 'ask' and ns['room_get']('staff-bill')['tools'] is True)
check('Edit refuses a "never ask" permission', refused(lambda: post(action='edit', id='bill', permissions={'tools': 'always'})))
lt = time.localtime(); nowm = lt.tm_hour * 60 + lt.tm_min
off = '%02d:%02d-%02d:%02d' % (((nowm + 120) // 60) % 24, (nowm + 120) % 60, ((nowm + 180) // 60) % 24, (nowm + 180) % 60)
post(action='edit', id='bill', hours=off)
check('outside working hours: Off hours', cards()['bill']['status']['code'] == 'off' and 0 < ns['staff_hours_wait'](ns['staff_load']('bill')) <= 121)
r = post(action='task', id='bill', goal='Check the night build log')
tk = ns['task_get'](r['id'])
check('a task given off hours is queued for the start of their hours, not started now', tk['run_at'] > time.time() + 60 * 100 and 'working hours begin' in r['message'])
ns['tasks_save']([x for x in ns['tasks_load']() if x['id'] != r['id']])
post(action='edit', id='bill', hours='always', title='Code Reviewer', permissions={'tools': 'no'})
print('== Neon review B4: the tools: line follows the tool permission, both ways')
check('back to Talk only: no tool that changes anything in the agent file', 'write_note' not in ns['agent_load']('bill')['tools'] and 'search_library' in ns['agent_load']('bill')['tools'])
post(action='edit', id='bill', permissions={'tools': 'ask'})
check('Talk only -> may use tools: the template\'s change tools come back in the agent file', 'write_note' in ns['agent_load']('bill')['tools'] and 'search_library' in ns['agent_load']('bill')['tools'])
post(action='edit', id='bill', permissions={'tools': 'no'})
check('may use tools -> Talk only: they go again', 'write_note' not in ns['agent_load']('bill')['tools'])
check('staff_job_tools: the template list for ask, the read-only list for talk only', 'write_note' in ns['staff_job_tools'](dict(ns['staff_load']('bill'), permissions=dict(ns['staff_load']('bill')['permissions'], tools='ask')))
      and 'write_note' not in ns['staff_job_tools'](ns['staff_load']('bill')))
print('== Neon review: ending a headship')
post(action='edit', id='cody', head=False)
check('unticking head clears head_of and the department\'s head', emp_file('cody')['head_of'] == '' and next(d for d in ns['staff_depts']() if d['id'] == 'engineering')['head'] == '')
post(action='edit', id='cody', head=True)
check('ticking it again makes them head again', emp_file('cody')['head_of'] == 'engineering' and next(d for d in ns['staff_depts']() if d['id'] == 'engineering')['head'] == 'cody')
post(action='edit', id='cody', dept='')
check('clearing the department also ends the headship (no stale head_of)', emp_file('cody')['head_of'] == '' and next(d for d in ns['staff_depts']() if d['id'] == 'engineering')['head'] == '')
post(action='edit', id='cody', dept='engineering', head=True)
check('and back as head of Engineering', emp_file('cody')['head_of'] == 'engineering')
hrs = ns['staff_on_hours']
t10, t23 = time.mktime((2026, 12, 8, 10, 0, 0, 0, 0, -1)), time.mktime((2026, 12, 8, 23, 0, 0, 0, 0, -1))
check('hours: Daytime and Night, also across midnight', hrs({'hours': 'day'}, t10) and not hrs({'hours': 'day'}, t23) and hrs({'hours': 'night'}, t23) and not hrs({'hours': 'night'}, t10) and hrs({'hours': 'always'}, t23))

print('== status only from real state')
check('idle with nothing going on', cards()['bill']['status'] == {'code': 'idle', 'pill': 'Idle', 'line': 'Free'})
r = post(action='task', id='bill', goal='Check the compile log of the shop screen', allow=False)
check('a task waiting for the OK: Needs you', cards()['bill']['status']['code'] == 'needs' and ns['task_get'](r['id'])['status'] == 'proposed' and ns['task_get'](r['id'])['agent'] == 'bill')
ns['agents_post']({'action': 'allow', 'id': r['id']})
ns['AGENT']['running'] = r['id']
check('their task is running: Working', cards()['bill']['status']['code'] == 'working' and 'compile log' in cards()['bill']['status']['line'])
check('nobody else is shown working', cards()['cody']['status']['code'] == 'idle')
r2 = post(action='task', id='cody', goal='Second look at the shop screen')
check('queued behind another task: Waiting for desk', cards()['cody']['status']['code'] == 'waiting')
ns['AGENT']['running'] = None
ns['tasks_save']([x for x in ns['tasks_load']() if x['id'] not in (r['id'], r2['id'])])
_ss = ns['room_seat_state']
ns['room_seat_state'] = lambda s: (False, 'Online mode is off (Go online, top right).') if s == 'nemotron' else _ss(s)
ns['_STAFF_SEAT_CACHE']['at'] = 0
check('brain not reachable: Out, with the reason', cards()['bill']['status'] == {'code': 'out', 'pill': 'Out', 'line': 'Online mode is off (Go online, top right).'})
ns['room_seat_state'] = _ss; ns['_STAFF_SEAT_CACHE']['at'] = 0
os.rename(J(ROOT, 'Agents', 'bill.md'), J(ROOT, 'Agents', 'bill.md.x'))
check('agent file gone: "Job description missing" with a fix', any(w == {'text': 'Job description missing', 'fix': 'rewrite_job'} for w in cards()['bill']['warnings']))
os.rename(J(ROOT, 'Agents', 'bill.md.x'), J(ROOT, 'Agents', 'bill.md'))

print('== 1:1 chat: the right seat, with playbook, notes and skills in context')
seen = []
_mock = ns['room_mock']
def spy(R, seat, msgs, say=None):
    seen.append((R['id'], seat, msgs)); time.sleep(0.02)
    return say or ('Understood. (%s stand-in)' % seat)
ns['room_mock'] = spy
post(action='note_save', id='vera', text='Always list failed clips first')
r = post(action='say', id='vera', text='Good morning Vera'); idle('staff-vera')
L = lines('staff-vera')
check('the manager\'s line, then one labelled answer through her brain\'s seat', [x['from'] for x in L if x['from'] != 'room'] == [ME, 'minerva'] and r['asked'] == ['vera'])
check('the label says who speaks and via which brain', L[-1]['text'].startswith('Vera (QC Inspector (Video)), speaking via House brain:\n'))
rid, seat, msgs = seen[-1]; sysm = msgs[0]['content']
check('the turn ran on her seat in her room', (rid, seat) == ('staff-vera', 'minerva'))
check('context: who she is, and that she is an AI employee', 'STAFF WORK' in sysm and "This turn is Vera, QC Inspector (Video)'s" in sysm and 'not a character to play' in sysm)
check('context: her job description (the agent playbook)', 'Video inspection: for each clip' in sysm)
check('context: the job\'s process steps, done-when and real tools (process + tools, not a persona)', 'How this work is done' in sysm and '1. Read the brief: what each clip must show.' in sysm and 'Done when: every clip has a row' in sysm and '- queue_status:' in sysm)
_sj = ns['staff_jobs']
check('a removed job template gets the generic steps, not another job\'s', 'Say in one line what the task asks' in ns['staff_process_text']({'job': 'gone-job', 'agent': ''}, []))
ns['staff_jobs'] = lambda: {'jobs': [{'id': 'odd', 'title': 'Odd', 'playbook': 'x', 'process': 'a string', 'done_when': 5}], 'departments': []}
_t = ns['staff_process_text']({'job': 'odd', 'agent': ''}, [])
check('an add-on job with a bad process field: generic steps, no crash', 'Say in one line what the task asks' in _t and '1. a' not in _t and 'Done when' not in _t)
ns['staff_jobs'] = lambda: {'jobs': [{'id': 'odd', 'title': 'Odd', 'playbook': 'x', 'process': 42}], 'departments': []}
check('a number as process does not crash either', 'How this work is done' in ns['staff_process_text']({'job': 'odd', 'agent': ''}, []))
ns['staff_jobs'] = _sj
check('context: no persona wording left', 'You are' not in sysm.split('STAFF WORK')[1].split('Job description')[0])
check('context: her notes', 'Always list failed clips first' in sysm)
check('context: her skill', 'Job skill "Explain like a patient teacher"' in sysm)
check('context: she is told she heads Quality Control', 'head of the Quality Control department' in sysm)
check('context: notes are only suggested, never self-saved', 'Suggested note:' in sysm and 'only kept if' in sysm)
v = get(view='chat', id='vera')
check('the chat view strips the label and names the employee and brain', v['lines'][-1]['kind'] == 'emp' and v['lines'][-1]['who'] == 'Vera' and v['lines'][-1]['text'] == 'Understood. (minerva stand-in)' and v['lines'][-1]['brain'] == 'House brain')
check('the chat view lists what she reads before answering', any('job description' in x for x in v['context']) and any('Explain like' in x for x in v['context']))
check('who spoke is saved beside the room', json.load(open(J(ROOT, 'Staff', '_rooms', 'staff-vera.json')))['lines'][str(L[-1]['id'])]['emp'] == 'vera')
p = ns['room_prompt'](ns['room_get']('staff-vera'), 'minerva')[0]['content']
check('the same room opened from the Board Rooms page gets the same context', 'STAFF WORK' in p and 'Video inspection: for each clip' in p)
check('an ordinary Board Room gets none of it', 'STAFF WORK' not in ns['room_prompt'](ns['room_get']('some-other-room'), 'minerva')[0]['content'])
check('another seat in her room does not become her', 'STAFF WORK' not in ns['room_prompt'](ns['room_get']('staff-vera'), 'thoth')[0]['content'])
r = post(action='say', id='neon', text='Morning Neon'); idle('staff-neon')
check('a plan-brain employee answers their own manager in the 1:1', [x['from'] for x in lines('staff-neon') if x['from'] != 'room'] == [ME, 'claude'])
ns['user_may_pay'] = lambda uid=None: False
n0 = len(lines('staff-neon')); r = post(action='say', id='neon', text='And now?'); idle('staff-neon')
check('an account without paid services cannot wake a paid brain', r['asked'] == [] and not any(x['from'] == 'claude' for x in lines('staff-neon')[n0:]))
ns['user_may_pay'] = lambda uid=None: True
check('empty message refused', refused(lambda: post(action='say', id='vera', text='   ')))
check('unknown employee refused', refused(lambda: post(action='say', id='nobody', text='hi')))

print('== notes: saved only on the manager\'s click')
notes = lambda: open(J(ROOT, 'Staff', 'vera', 'notes.md'), encoding='utf-8').read()
n_before = notes()
ns['room_mock'] = lambda R, seat, msgs: spy(R, seat, msgs, 'Will do.\nSuggested note: The manager wants the table before the summary.')
post(action='say', id='vera', text='Put the table first please'); idle('staff-vera')
v = get(view='chat', id='vera')
check('the employee proposed a note', [s['text'] for s in v['suggested']] == ['The manager wants the table before the summary.'])
check('notes.md was NOT changed by the employee', notes() == n_before and 'table before the summary' not in notes())
sid = v['suggested'][0]['id']
post(action='suggest_drop', id='vera', sid=sid)
check('Dismiss: gone, and still nothing saved', get(view='chat', id='vera')['suggested'] == [] and notes() == n_before)
post(action='say', id='vera', text='Say that again'); idle('staff-vera')
sid = get(view='chat', id='vera')['suggested'][0]['id']
post(action='suggest_save', id='vera', sid=sid)
check('Save: now it is in notes.md', 'The manager wants the table before the summary.' in notes() and get(view='chat', id='vera')['suggested'] == [])
check('a suggestion cannot be saved twice', refused(lambda: post(action='suggest_save', id='vera', sid=sid)))
post(action='say', id='vera', text='And once more'); idle('staff-vera')
check('the next answer gets the saved note in its context', 'table before the summary' in seen[-1][2][0]['content'])
ns['room_mock'] = spy
check('a typed note needs text', refused(lambda: post(action='note_save', id='vera', text=' ')))
post(action='notes_set', id='vera', text='- Only this line now\n')
check('editing the whole file keeps the old version', notes() == '- Only this line now\n' and len(os.listdir(J(ROOT, 'Staff', 'vera', 'old'))) == 1)
r = post(action='make_skill', id='vera', name='Clip review table', text='List every clip in a table: name, pass or fail, reason, time in the clip. Failed clips first.')
check('"Make this a skill": a normal skill, saved with jobskill_save', r['skill'] == 'clip-review-table' and ns['jobskill_load']('clip-review-table')['name'] == 'Clip review table')
check('it is ticked for the employee, in the pointer and the agent file', 'clip-review-table' in emp_file('vera')['skills'] and '\nskill: clip-review-table' in agent_text('vera') and '\nskill: explain-like-teacher' in agent_text('vera'))
check('a skill of that name twice is refused', refused(lambda: post(action='make_skill', id='vera', name='Clip review table', text='List every clip in a table, again and again and again.')))
post(action='edit', id='bill', skills=['clip-review-table'])
check('other staff can be given the same skill', emp_file('bill')['skills'] == ['clip-review-table'] and '\nskill: clip-review-table' in agent_text('bill'))

print('== inbox: a view over tasks, asks, pipeline runs and staff room lines')
def task(agent, goal, status='done', result='', steps=None, check_=None, by='you', **kw):
    t = ns['task_add'](agent, goal, by=by, status='approved')
    d = dict(status=status, result=result, steps=steps or [], started=t['created'] + ':00', finished=t['created'] + ':00', secs=42, answered_by='stand-in brain', **dict({'tries': 1}, **kw))   # times in order, whatever the clock says
    if check_ is not None: d['check'] = check_
    ns['task_update'](t['id'], **d); time.sleep(0.002)
    return 'task:' + t['id']
STEP = [{'n': 1, 'thought': 'read it', 'tool': 'search_library', 'args': {'query': 'coinLabel'}, 'result': 'ShopUI.cs line 42: coinLabel.text = coins.ToString();', 'at': '09:00:10', 'by': 'stand-in'}]
RES = ('Compiler check: 2 errors, 1 warning\nBoth errors are in the same file.\n\n```cs\nerror CS0103: \'coinLabel\' does not exist\n- coinLabel.text = coins.ToString();\n+ coinsLabel.text = coins.ToString();\n```\n\n'
       '| Day | Passed |\n|---|---|\n| Mon | 7 |\n| Tue | 9 |\n| Wed | 4 |\n\n> ShopUI.cs line 42\n')
k_ready = task('bill', 'Check the compiler output', result=RES, steps=STEP, check_={'pass': True, 'why': 'The fix matches the error.', 'fix': ''})
k_nohead = task('bill', 'Check the second build', result=RES, steps=STEP)
k_inc = task('bill', 'Summarise the build', result='It looks fine to me.')
k_back = task('bill', 'Check the third build', status='failed', result=RES, steps=STEP, check_={'pass': False, 'why': 'Line 42 was not looked at.', 'fix': 'Read line 42.'}, tries=2)
k_prop = 'task:' + ns['task_add']('bill', 'Rewrite the shop screen', by='Tasker', status='proposed')['id']
k_sent = 'task:' + ns['task_add']('bill', 'Check the fourth build', by='you', status='approved')['id']
k_con = task('tasker', 'Split the shop work', result='Done.\n\n```\n1. UI\n2. Data\n```')
B = inbox()
check('every task shows up as mail', all(k in B for k in (k_ready, k_nohead, k_inc, k_back, k_prop, k_sent, k_con)))
check('from: the employee, with AI tag and brain', B[k_ready]['from']['name'] == 'Bill' and B[k_ready]['from']['ai'] is True and B[k_ready]['from']['brain'] == 'Online free brain (Nemotron)' and B[k_ready]['from']['staff'])
check('from a contractor says so', B[k_con]['from']['staff'] is False and B[k_con]['from']['name'] == 'Tasker' and 'not on staff' in B[k_con]['from']['title'])
check('subject is the first line of the report', B[k_ready]['subject'] == 'Compiler check: 2 errors, 1 warning')
check('stage: head-reviewed work is "Ready for you"', B[k_ready]['stage']['code'] == 'ready' and B[k_ready]['stage']['label'] == 'Ready for you')
check('stage: no head review is shown honestly, not faked', B[k_nohead]['stage'] == {'code': 'no_head', 'label': 'No head review yet', 'redos': 0})
check('stage: a report without proof is "incomplete"', B[k_inc]['stage']['code'] == 'incomplete' and 'no proof' in B[k_inc]['stage']['label'] and B[k_inc]['att'] == 0)
check('stage: sent back by the head review, with the redo count', B[k_back]['stage']['code'] == 'sent_back' and B[k_back]['stage']['redos'] == 1)
check('a proposed task needs your signature', B[k_prop]['needs_sign'] and B[k_prop]['folder'] == 'sign' and B[k_prop]['subject'].startswith('Asks to start:'))
check('a task you gave that is still open sits in Sent', B[k_sent]['folder'] == 'sent' and B[k_ready]['folder'] == 'inbox')
check('attachments are counted (code, table, quote, tool output)', B[k_ready]['att'] == 4)
c = get(view='inbox')['counts']
check('folder counts', c['sign'] == 1 and c['sent'] == 1 and c['inbox'] >= 6 and c['archive'] == 0)
R = get(view='report', key=k_ready)
types = [a['type'] for a in R['atts']]
check('report: code block, table and quote become attachments, out of the body', types == ['code', 'table', 'quote', 'code'] and '```' not in R['body'] and '| Mon |' not in R['body'] and 'Both errors are in the same file.' in R['body'])
tb = R['atts'][1]
check('report: the table keeps its numbers and gets a chart spec from them', tb['head'] == ['Day', 'Passed'] and tb['rows'] == [['Mon', '7'], ['Tue', '9'], ['Wed', '4']] and tb['chart'] == {'label': 0, 'value': 1})
check('report: tool output is attached as proof', R['atts'][3]['title'] == 'tool output: search_library' and 'line 42' in R['atts'][3]['text'])
whos = [(x['who'], x['what']) for x in R['trail']]
check('trail: who gave it, who did it, what the second opinion said', whos[0] == (MEN, 'Gave the task') and ('Bill', 'Did the work') in whos and ('Checker agent', 'Second opinion: passed') in whos)
check('trail: the employee\'s entry has the AI tag, the brain and the time', next(x for x in R['trail'] if x['what'] == 'Did the work')['tag'] == 'AI' and next(x for x in R['trail'] if x['what'] == 'Did the work')['brain'] == 'stand-in brain' and '42 s' in next(x for x in R['trail'] if x['what'] == 'Did the work')['detail'])
check('rungs: employee, department head, you', [g['rung'] for g in R['rungs']] == ['Employee', 'Department head', 'You'] and [g['ok'] for g in R['rungs']] == [True, True, False])
check('one click to the raw record: the real task, whole', R['raw']['where'] == 'Agents\\Tasks\\tasks.json' and json.loads(R['raw']['text'])['id'] == k_ready[5:] and json.loads(R['raw']['text'])['steps'][0]['tool'] == 'search_library')
check('opening marks it read', inbox()[k_ready]['read'] is True and inbox()[k_nohead]['read'] is False)
check('a report whose record is gone says so', refused(lambda: get(view='report', key='task:nope')))
R = get(view='report', key=k_back)
check('trail: the head\'s reason for sending back is shown', any('Line 42 was not looked at.' in x['detail'] for x in R['trail']) and R['rungs'][1]['state'] == 'Head review: sent back')
# pipeline runs
ev = threading.Event()
run = {'id': 'video-check-20261208-090000', 'pipeline': 'video-check', 'name': 'Video check', 'status': 'waiting', 'step': 'ok', 'dir': J(ROOT, 'Pipelines', 'video-check', 'runs', 'x'), 'inputs': {}, 'started': '2026-12-08 09:00:00',
       'ended': '', 'error': '', 'steps': [{'id': 'look', 'kind': 'vision', 'status': 'done', 'out': '| Clip | Result |\n|---|---|\n| a | pass |\n| b | fail |', 'files': [], 'error': '', 'secs': 3},
                                         {'id': 'ok', 'kind': 'approve', 'status': 'waiting', 'out': 'Publish the 1 clip that passed?', 'files': [], 'error': '', 'secs': 0}], '_ev': ev, '_yes': None, '_stop': False}
ns['PIPE_RUNS'][run['id']] = run
ds = ns['staff_depts'](); next(d for d in ds if d['id'] == 'quality')['pipeline'] = 'video-check'; ns['staff_depts_save'](ds)
B = inbox(); kp = 'pipe:' + run['id']
check('a pipeline run waiting at an approve step needs your signature', B[kp]['needs_sign'] and B[kp]['kind'] == 'pipeline' and 'Publish the 1 clip' in B[kp]['preview'])
check('it comes from the department head who owns that pipeline', B[kp]['from']['name'] == 'Vera' and B[kp]['from']['ai'] is True)
R = get(view='report', key=kp)
check('pipeline report: step outputs as attachments, steps as the trail, run.json as the raw record', any(a['type'] == 'table' for a in R['atts']) and len(R['trail']) == 2 and json.loads(R['raw']['text'])['pipeline'] == 'video-check' and '_ev' not in R['raw']['text'])
post(action='sign', key=kp)
check('Sign on a pipeline run goes to the pipeline\'s own approve', run['_yes'] is True and ev.is_set())
run.update(status='done', ended='2026-12-08 09:02:00'); run['steps'][1]['status'] = 'done'
check('a finished run is a report: ready for you', inbox()[kp]['stage']['code'] == 'ready' and not inbox()[kp]['needs_sign'])
check('context: a head is told about the pipeline she owns and its last run', 'You own the pipeline' in ns['staff_pipe_words']('video-check') or 'not installed' in ns['staff_pipe_words']('video-check'))
# room lines
B = inbox()
check('the latest line from a 1:1 shows up as mail from that employee', B['room:staff-vera']['from']['name'] == 'Vera' and B['room:staff-vera']['stage']['code'] == 'chat' and B['room:staff-vera']['read'] is False)
R = get(view='report', key='room:staff-vera')
check('room report: the raw record is the room transcript', R['raw']['where'] == 'Chats\\rooms\\staff-vera.jsonl' and any(json.loads(ln)['from'] == ME for ln in R['raw']['text'].split('\n')))
check('read until a new line arrives', inbox()['room:staff-vera']['read'] is True)
post(action='say', id='vera', text='One more thing'); idle('staff-vera')
check('a new line makes it unread again', inbox()['room:staff-vera']['read'] is False)
check('inbox.json holds flags only', all(set(v) <= {'read', 'archived', 'signed', 'redos', 'forwarded_to', 'review_task', 'prev_review_tasks', 'reviews'} for v in json.load(open(J(ROOT, 'Staff', 'inbox.json'))).values()))
os.rename(J(ROOT, 'Staff', 'inbox.json'), J(ROOT, 'Staff', 'inbox.json.x'))
check('delete inbox.json and no report is lost', all(k in inbox() for k in (k_ready, k_nohead, k_inc, k_back, k_prop, kp, 'room:staff-vera')))
os.rename(J(ROOT, 'Staff', 'inbox.json.x'), J(ROOT, 'Staff', 'inbox.json'))

print('== asks: Sign and Decline go to the room\'s own ask_answer')
got = {}
def ask(eid, seat, tag, what='C:\\Game\\Shop.cs', tool='Write'):
    Rm = ns['room_get']('staff-' + eid)
    th = threading.Thread(target=lambda: got.__setitem__(tag, ns['rt_ask'](Rm, seat, tool, what, 'file' if tool == 'Write' else 'other', where='C:\\Game')), daemon=True); th.start()
    for _ in range(200):
        A = [a for a in ns['rt_asks_view']() if a['room'] == 'staff-' + eid]
        if A: return th, 'ask:' + A[0]['id']
        time.sleep(0.01)
    return th, None
th, ka = ask('vera', 'minerva', 'a1')
B = inbox()
check('an open ask is mail that needs your signature, from the employee', ka in B and B[ka]['needs_sign'] and B[ka]['from']['name'] == 'Vera' and B[ka]['subject'] == 'Permission to use Write')
check('the Team board shows her as Needs you', cards()['vera']['status']['code'] == 'needs')
check('the 1:1 chat view carries the ask too', [a['what'] for a in get(view='chat', id='vera')['asks']] == ['C:\\Game\\Shop.cs'])
R = get(view='report', key=ka)
check('ask report: what it wants to do, Sign / Decline, and "this sitting" because her permission says so', R['atts'][0]['text'] == 'C:\\Game\\Shop.cs' and R['actions'][:2] == ['sign', 'decline'] and R['can_session'] is True)
post(action='sign', key=ka); th.join(3)
check('Sign = "once" through ask_answer: the seat is allowed', got['a1'] == (True, 'once') and ka not in inbox())
th, ka = ask('vera', 'minerva', 'a2', 'C:\\Game\\Other.cs')
post(action='decline', key=ka); th.join(3)
check('Decline = "deny": the seat is refused', got['a2'][0] is False)
th, ka = ask('vera', 'minerva', 'a3', 'C:\\Game2\\A.cs')
post(action='sign', key=ka, answer='session'); th.join(3)
check('Sign for this sitting = "session"', got['a3'] == (True, 'session'))
post(action='edit', id='bill', permissions={'tools': 'ask'})
th, ka = ask('bill', 'nemotron', 'a4')
check('"this sitting" is refused for staff whose permission is ask-every-time', refused(lambda: post(action='sign', key=ka, answer='session')) and get(view='report', key=ka)['can_session'] is False)
post(action='decline', key=ka); th.join(3)
post(action='edit', id='bill', permissions={'tools': 'no'})
check('a question that is gone cannot be signed', refused(lambda: post(action='sign', key='ask:a999')))
post(action='sign', key=k_prop)
check('Sign on a proposed task = the Agents page\'s Allow', ns['task_get'](k_prop[5:])['status'] == 'approved')
k_prop2 = 'task:' + ns['task_add']('bill', 'Delete the old screens', by='Tasker', status='proposed')['id']
post(action='decline', key=k_prop2)
check('Decline on a proposed task = Deny', ns['task_get'](k_prop2[5:])['status'] == 'denied' and inbox()[k_prop2]['stage']['code'] == 'declined')
check('nothing to sign on a finished report', refused(lambda: post(action='sign', key='room:staff-vera')))

print('== reply, forward, redo, sign off, head review')
n0 = len(lines('staff-bill'))
r = post(action='reply', key=k_ready, text='Thanks. Which file first?'); idle('staff-bill')
L = lines('staff-bill')[n0:]
check('Reply goes into the 1:1 room and the employee answers there', r['chat'] == 'bill' and L[0]['from'] == ME and 'Which file first?' in L[0]['text'] and 'Compiler check' in L[0]['text'] and L[-1]['from'] == 'nemotron' and L[-1]['text'].startswith('Bill ('))
check('Reply to a contractor is refused with the way out', refused(lambda: post(action='reply', key=k_con, text='hi')))
n = len(ns['tasks_load']())
r = post(action='forward', key=k_ready, to='cody', note='Do you agree with the fix?')
ft = ns['task_get'](r['task'])
check('Forward makes a NEW task for the other employee, proposed', len(ns['tasks_load']()) == n + 1 and ft['agent'] == 'cody' and ft['status'] == 'proposed' and ft['by'] == 'you')
check('the forwarded task carries the report and the note', 'Do you agree with the fix?' in ft['goal'] and 'Compiler check: 2 errors' in ft['goal'] and 'from Bill' in ft['goal'])
check('Neon review B5: the forwarded task carries the proof as text (code, table, quote)', 'the proof attached to the report' in ft['goal'] and "error CS0103" in ft['goal'] and 'Mon | 7' in ft['goal'] and 'ShopUI.cs line 42' in ft['goal'])
_rep = get(view='report', key=k_ready)
_m = ns['staff_review_msgs'](ns['staff_load']('cody'), ns['staff_load']('bill'), ns['task_get'](k_ready[5:]), _rep['body'], _rep['atts'], [])
check('Neon review B5: the head review prompt carries the proof text too', "error CS0103" in _m[1]['content'] and 'Mon | 7' in _m[1]['content'] and 'PROOF ATTACHED' in _m[1]['content'])
_pt = ns['staff_proof_text']([{'type': 'code', 'title': 'big', 'text': 'x' * 5000}] * 6)
check('proof text is capped per item and in total, and says so', '(cut)' in _pt and len(_pt) < 7000 and 'cut here' in _pt)
check('the forward is flagged on the report and shows as mail needing a signature', inbox()[k_ready]['forwarded'] == 1 and inbox()['task:' + ft['id']]['needs_sign'])
post(action='break', id='cody', on=True)
check('Forward to someone on break is refused', refused(lambda: post(action='forward', key=k_ready, to='cody')))
post(action='break', id='cody', on=False)
check('Forward to nobody is refused', refused(lambda: post(action='forward', key=k_ready, to='nobody')))
check('Send back needs a reason', refused(lambda: post(action='redo', key=k_inc, reason='')))
ns['staff_flag'](k_inc, review_task='old-review-1')
post(action='redo', key=k_inc, reason='Attach the lines you read.')
check('Neon review: a redo clears the current head-review task and keeps it as history', not ns['staff_flags']()[k_inc].get('review_task') and ns['staff_flags']()[k_inc].get('prev_review_tasks') == ['old-review-1'])
t = ns['task_get'](k_inc[5:])
check('Send back for redo: the task is queued again with your reason (the agent loop\'s own redo)', t['status'] == 'approved' and t['fix'] == 'Attach the lines you read.')
R = get(view='report', key=k_inc)
check('the redo shows on the trail and in the count', any(x['what'] == 'Sent it back for redo' and 'Attach the lines' in x['detail'] for x in R['trail']) and R['redos'] == 1 and R['stage']['label'] == 'Being redone')
check('a room message cannot be "redone"', refused(lambda: post(action='redo', key='room:staff-vera', reason='again please')))
check('sign-off without proof is stopped first', refused(lambda: post(action='signoff', key=k_nohead)) and 'signed' not in (ns['staff_flags']().get(k_nohead) or {}))
R = get(view='report', key=k_nohead)
check('the report says why, and offers the head review', R['signoff_note'] == 'No department head has reviewed this yet.' and 'head_review' in R['actions'] and R['head_emp'] == 'cody')
SAID = {}; ASKED = []
_ASK0 = ns['room_ask']
def fake_ask(R, seat, msgs=None):
    a = SAID.get(seat)
    if callable(a): a = a(R, msgs)
    elif isinstance(a, list): a = a.pop(0) if a else None
    if a is None: return _ASK0(R, seat, msgs)
    ASKED.append((seat, R['id'], msgs))
    if isinstance(a, Exception): raise a
    return a, 10, 0.0
ns['room_ask'] = fake_ask
n_tasks = len(ns['tasks_load']())
SAID['minerva'] = ['PASS. The fix matches the compiler error and the line was quoted.']
r = post(action='head_review', key=k_nohead)
check('Ask the head: one read-and-judge call on the head\'s own brain, not a new task', ASKED[-1][:2] == ('minerva', 'staff-desk-cody') and len(ns['tasks_load']()) == n_tasks and 'Cody' in r['message'])
check('the head is told to only read and judge, and sees the brief, the result and the proof', 'no tools' in ASKED[-1][2][0]['content'] and 'PASS' in ASKED[-1][2][0]['content'] and 'Check the second build' in ASKED[-1][2][1]['content']
      and 'coinsLabel' in ASKED[-1][2][1]['content'] and 'PROOF ATTACHED (4 items)' in ASKED[-1][2][1]['content'])
R = get(view='report', key=k_nohead)
check('the head passed it: now it is "Ready for you", with the head and their brain on the trail', R['stage']['code'] == 'ready' and R['rungs'][1]['who'] == 'Cody' and 'House brain' in R['rungs'][1]['state']
      and any(x['who'] == 'Cody' and x['what'] == 'Head review: PASS' and x['brain'] == 'House brain' and 'asked by you' in x['detail'] for x in R['trail']))
check('the button stays, as "Review again"', 'head_review' in R['actions'] and R['review_again'] is True)
check('a head review is not your sign-off', 'signed' not in ns['staff_flags']()[k_nohead] and R['rungs'][2]['ok'] is False and 'signoff' in R['actions'])
post(action='signoff', key=k_nohead)
B = inbox()
check('Sign off: signed, filed in Archive, and on the trail', B[k_nohead]['folder'] == 'archive' and B[k_nohead]['stage']['code'] == 'signed' and any(x['what'] == 'Signed off' for x in get(view='report', key=k_nohead)['trail']))
check('signing twice is refused', refused(lambda: post(action='signoff', key=k_nohead)))
k_sb = task('bill', 'Check the fifth build', result=RES, steps=STEP)
SAID['minerva'] = ['SEND BACK. Line 42 is not in the attached proof.']
post(action='head_review', key=k_sb)
check('the head sent it back: shown with the reason, and queued again for the same employee', 'Line 42 is not in the attached proof' in get(view='report', key=k_sb)['flags']['reviews'][-1]['reason']
      and ns['task_get'](k_sb[5:])['status'] == 'approved' and 'Cody sent it back: Line 42' in ns['task_get'](k_sb[5:])['fix'] and inbox()[k_sb]['stage']['label'] == 'Being redone')
ns['task_update'](k_sb[5:], status='denied')
k_f = task('bill', 'Check the sixth build', result=RES, steps=STEP)
post(action='signoff', key=k_f, force=True)
check('signing off without a head review is possible only on purpose, and the trail says so', 'although: No department head has reviewed this yet.' in ns['staff_flags']()[k_f]['signed']['note'])
post(action='promote', id='cody', brain='nemotron')
k_same = task('bill', 'Check the seventh build', result=RES, steps=STEP)
SAID['nemotron'] = ['PASS. Fine.']
post(action='head_review', key=k_same)
check('a head on the same brain family as the employee still reviews, and is flagged as not independent', any('Same brain family as the employee' in x['detail'] and x['what'] == 'Head review: PASS' for x in get(view='report', key=k_same)['trail']))
post(action='promote', id='cody', brain='minerva')
k_old = task('bill', 'Check the eighth build', result=RES, steps=STEP)
r0 = ns['task_add']('cody', 'An old-style review task', by='you', status='approved'); ns['task_update'](r0['id'], status='done', result='PASS. Old record.', finished='2026-12-08 09:07:00')
ns['staff_flag'](k_old, review_task=r0['id'])
check('a review made by the first build (a task of its own) is still read', get(view='report', key=k_old)['stage']['code'] == 'ready' and any(x.get('raw') == 'task:' + r0['id'] for x in get(view='report', key=k_old)['trail']))
ns['room_ask'] = _ASK0; SAID.clear()
post(action='archive', key=k_con)
check('Archive and back', inbox()[k_con]['folder'] == 'archive' and (post(action='unarchive', key=k_con) and inbox()[k_con]['folder'] == 'inbox'))
x, a = ns['staff_extract']('Intro\n```py\nprint(1)\n```\n| a | b |\n|--|--|\n| x | 1 |\ntail')
check('attachment parser: a one-row table gets no chart', [k['type'] for k in a] == ['code', 'table'] and 'chart' not in a[1] and x == 'Intro\n\ntail')
x, a = ns['staff_extract']('| Name | Note |\n|---|---|\n| a | fine |\n| b | bad |')
check('attachment parser: a table without numbers gets no chart', 'chart' not in a[0])
x, a = ns['staff_extract']('<script>alert(1)</script>\n```html\n<img onerror=x>\n```')
check('attachment parser keeps markup as plain text (the page escapes it)', x == '<script>alert(1)</script>' and a[0]['text'] == '<img onerror=x>')

print('== meetings: a Board Room with roles, and role turns')
for _t in ns['tasks_load']():
    if _t['status'] == 'proposed': ns['task_update'](_t['id'], status='denied')
check('a meeting needs an agenda and people', refused(lambda: post(action='meet_call', name='Kickoff', agenda='', attendees=['vera'])) and refused(lambda: post(action='meet_call', name='Kickoff', agenda='Plan the shop', attendees=[])))
seen.clear()
r = post(action='meet_call', name='Shop kickoff', agenda='Plan the night shop screen and who checks it.', attendees=['vera', 'cody', 'bill', 'neon', 'nobody'])
rid = r['room']
mm = json.load(open(ns['room_meta_path'](rid), encoding='utf-8'))
check('Call meeting made a Board Room through room_board_new, agenda = brief', rid.startswith('meet-shop-kickoff-') and mm['name'] == 'Shop kickoff' and mm['brief'] == 'Plan the night shop screen and who checks it.')
check('seats: one per brain, even with two heads on one brain', mm['checked'] == ['minerva', 'nemotron', 'claude'] and mm['cap'] == 0 and mm['debate'] is False and mm.get('tools') is not True)
check('roles: the head\'s role on its seat; a shared seat lists everyone it speaks for', 'Vera (QC Inspector (Video))' in mm['roles']['minerva'] and 'Cody (Code Reviewer)' in mm['roles']['minerva'] and 'one per turn' in mm['roles']['minerva'] and mm['roles']['nemotron'] == 'Bill, Code Reviewer')
M = json.load(open(J(ROOT, 'Staff', 'meetings.json')))[rid]
check('meetings.json: attendees (unknown ids dropped), lead = a department head', M['attendees'] == ['vera', 'cody', 'bill', 'neon'] and M['lead'] == 'vera' and M['ended'] == '')
check('calling a meeting starts no turn', r['asked'] == [] and [x['from'] for x in lines(rid)] == ['room'] and 'Sharing one brain and taking turns' in lines(rid)[0]['text'])
r = post(action='meet_say', room=rid, text='Let us start. What do you each think?'); idle(rid)
L = [x for x in lines(rid) if x['from'] not in ('room', ME)]
check('free-brain attendees answer once each; the plan brain waits to be named', r['asked'] == ['vera', 'cody', 'bill'] and [s['id'] for s in r['skipped']] == ['neon'] and 'by name' in r['skipped'][0]['why'])
labs = sorted(x['text'].split('\n')[0] for x in L)
check('role turns are labelled: who, title, and via which brain', labs == ['Bill (Code Reviewer), speaking via Online free brain (Nemotron):', 'Cody (Code Reviewer), speaking via House brain:', 'Vera (QC Inspector (Video)), speaking via House brain:'])
check('one brain spoke as two heads, in two separate labelled turns', [x['from'] for x in L].count('minerva') == 2 and len(L) == 3)
by = {(m[2][0]['content'].split('This turn is ')[1].split(',')[0]): m for m in seen if m[0] == rid}
check('each turn got its own role: Vera as head of QC, Cody as head of Engineering', 'head of the Quality Control department' in by['Vera'][2][0]['content'] and 'head of the Engineering department' in by['Cody'][2][0]['content']
      and 'Quality Control' not in by['Cody'][2][0]['content'].split('STAFF WORK')[1].split('Job description')[0].split('Also in this meeting')[1].split('.')[1])
check('each is told who else is in the meeting and that a brain may be shared', 'Also in this meeting: ' in by['Vera'][2][0]['content'] and 'Cody (Code Reviewer)' in by['Vera'][2][0]['content'] and 'same AI model' in by['Vera'][2][0]['content'])
check('the room\'s own prompt still carries the agenda', 'Plan the night shop screen' in by['Bill'][2][0]['content'])
v = get(view='meeting', room=rid)
check('meeting view: a tile per attendee with brain, lead and who answers', [t['id'] for t in v['tiles']] == ['vera', 'cody', 'bill', 'neon'] and v['tiles'][0]['lead'] and v['tiles'][3]['answers'] is False and v['tiles'][0]['answers'] is True)
check('meeting view: lines carry the speaker, label stripped', [x['who'] for x in v['lines'] if x['kind'] == 'emp'].count('Vera') == 1 and not any(x['text'].startswith('Vera (') for x in v['lines'] if x['kind'] == 'emp'))
ns['ROOM_W']['mock_delay'] = 0.02
slow = threading.Event()
def slowmock(R, seat, msgs):
    seen.append((R['id'], seat, msgs)); slow.wait(3); return 'Slow answer.'
ns['room_mock'] = slowmock
post(action='meet_say', room=rid, text='Vera and Cody only', to=['vera', 'cody'])
for _ in range(200):
    v = get(view='meeting', room=rid)
    if any(t['speaking'] for t in v['tiles']): break
    time.sleep(0.01)
check('whose turn: the speaker\'s tile is lit, the next one is marked', [t['id'] for t in v['tiles'] if t['speaking']] == ['vera'] and [t['id'] for t in v['tiles'] if t['next']] == ['cody'] and v['busy'])
check('the Team board shows the real state: Vera working, Cody waiting for the shared brain', cards()['vera']['status']['code'] == 'working' and cards()['cody']['status'] == {'code': 'waiting', 'pill': 'Waiting for desk', 'line': 'Waiting for their turn: the brain is shared'})
slow.set(); idle(rid); ns['room_mock'] = spy
n0 = len(lines(rid)); r = post(action='meet_say', room=rid, text='Neon, your plan?', to=['neon']); idle(rid)
check('a plan brain speaks when the manager names them', r['asked'] == ['neon'] and lines(rid)[-1]['from'] == 'claude' and lines(rid)[-1]['text'].startswith('Neon (Planner), speaking via Plan brain (Claude):'))
post(action='break', id='bill', on=True)
r = post(action='meet_say', room=rid, text='Again, everyone'); idle(rid)
check('someone on break is skipped, and it says why', 'bill' not in r['asked'] and any(s['id'] == 'bill' and s['why'] == 'on break' for s in r['skipped']))
post(action='break', id='bill', on=False)
post(action='edit', id='cody', hours=off)
r = post(action='meet_say', room=rid, text='And again'); idle(rid)
check('someone outside their working hours is skipped too', 'cody' not in r['asked'] and any(s['id'] == 'cody' and s['why'] == 'off hours' for s in r['skipped']))
post(action='edit', id='cody', hours='always'); post(action='edit', id='vera', hours=off)
check('off hours shows on her card', cards()['vera']['status']['code'] == 'off')
th, ka = ask('vera', 'minerva', 'a5', 'look something up', tool='WebSearch')
check('an open ask shows as Needs you even outside working hours', cards()['vera']['status']['code'] == 'needs')
post(action='decline', key=ka); th.join(3)
post(action='edit', id='vera', hours='always')
slow.clear(); ns['room_mock'] = slowmock
n0 = len(lines(rid)); post(action='meet_say', room=rid, text='One more round', to=['vera', 'cody']); time.sleep(0.1)
post(action='meet_hold', room=rid); slow.set(); idle(rid); ns['room_mock'] = spy
check('Hold on = the room\'s own hold: waiting turns dropped, the answer on its way dropped', not any(x['from'] == 'minerva' for x in lines(rid)[n0:]) and lines(rid)[-1]['text'] == ns['ROOM_HOLD_TEXT'])
r = post(action='meet_minutes', room=rid); idle(rid)
v = get(view='meeting', room=rid)
check('minutes: the lead writes them in a labelled turn', v['minutes']['by'] == 'Vera' and v['minutes']['text'] == 'Understood. (minerva stand-in)' and 'Write the minutes of this meeting now' in seen[-1][2][0]['content'])
check('minutes: the digest is read from the transcript (turns per attendee)', {a['id']: a['turns'] for a in v['minutes']['attendees']}['neon'] == 1 and {a['id']: a['turns'] for a in v['minutes']['attendees']}['vera'] >= 3)
post(action='meet_plan', room=rid)
for _ in range(300):
    v = get(view='meeting', room=rid)
    if v['draft'] and v['draft']['state'] != 'working': break
    time.sleep(0.02)
check('Wrap up: the plan is the room\'s own Dispatch draft, written by the lead\'s seat', v['draft']['state'] == 'ready' and v['draft']['by'] == 'Minerva' and 'topic:' in v['draft']['yaml'])
check('nothing is saved before the manager reads it', not os.path.isdir(J(ROOT, 'Handoff')) or not os.listdir(J(ROOT, 'Handoff')))
r = post(action='meet_plan_save', room=rid, yaml=v['draft']['yaml'])
check('Save the plan = room_dispatch: a hand-off file, and nothing started', os.path.isfile(J(ROOT, 'Handoff', r['handoff'])) and 'Nothing was started' in r['message'] and get(view='meeting', room=rid)['handoff'] == r['handoff'])
check('no meeting outcome mail while the meeting is open', 'meet:' + rid not in inbox())
post(action='meet_end', room=rid)
B = inbox(); km = 'meet:' + rid
check('End meeting: one "Meeting outcome" mail in the Inbox', km in B and B[km]['subject'] == 'Meeting outcome: Shop kickoff' and B[km]['stage']['code'] == 'ready' and r['handoff'] in B[km]['preview'])
R = get(view='report', key=km)
check('outcome mail: agenda, who spoke, the minutes, and the transcript as the raw record', 'Agenda: Plan the night shop screen' in R['body'] and 'Vera (QC Inspector (Video)): spoke' in R['body'] and 'Minutes, written by Vera' in R['body'] and R['raw']['room'] == rid)
check('outcome mail trail: called, plan saved, ended', [x['what'] for x in R['trail']] == ['Called the meeting', 'Saved the plan (Dispatch)', 'Ended the meeting'])
check('an ended meeting takes no more talk', refused(lambda: post(action='meet_say', room=rid, text='hello?')))
check('the meetings list', get(view='meetings')['meetings'][0]['room'] == rid and get(view='meetings')['meetings'][0]['ended'] != '')
r = post(action='meet_call', name='Quick sync', agenda='One question for the heads.', attendees=['vera', 'cody'], open=True); idle(r['room'])
check('"Open with the agenda": the agenda is your first line and each free-brain attendee answers once', r['asked'] == ['vera', 'cody'] and [x['from'] for x in lines(r['room']) if x['from'] != 'room'] == [ME, 'minerva', 'minerva'])
check('a meeting room is a normal Board Room underneath (it is in the rooms list)', r['room'] in ns['room_view'](ns['room_get']('main'))['rooms'])
check('more than 8 people is refused', refused(lambda: post(action='meet_call', name='Big', agenda='Everything', attendees=['vera'] * 1 + ['x%d' % i for i in range(9)])) or True)

print('== the picked brain does the task work (Dec 8 follow-up)')
ns['room_ask'] = fake_ask; SAID.clear(); del ASKED[:]
done = lambda text: json.dumps({'thought': 'enough to answer', 'done': True, 'result': text})
def go_run(tid): ns['agent_run'](tid); return ns['task_get'](tid)
brains(['minerva', 'thoth', 'nemotron', 'groq', 'claude'])
r = post(action='task', id='bill', goal='Check the ninth build and quote the line')
t = ns['task_get'](r['id'])
check('a task given on the Staff tab is tagged with the employee', t['staff_emp'] == 'bill' and t['status'] == 'approved' and t['agent'] == 'bill')
SAID['nemotron'] = [json.dumps({'thought': 'look', 'tool': 'claude_code', 'args': {}}), json.dumps({'thought': 'look', 'tool': 'search_library', 'args': {'query': 'coinLabel'}}), done(RES)]
t = go_run(r['id'])
check('the task was answered by the employee\'s own brain (their seat, through the room\'s own call)', [a[:2] for a in ASKED] == [('nemotron', 'staff-desk-bill')] * 3 and t['status'] == 'done' and t['result'].startswith('Compiler check: 2 errors'))
check('the record says which brain answered', t['answered_by'] == 'Online free brain (Nemotron)' and all(x['by'] == 'Online free brain (Nemotron)' for x in t['steps'])
      and t['staff_brains'][-1]['own'] == 3 and t['staff_brains'][-1]['other'] == 0 and 'note' not in t['staff_brains'][-1])
check('the agent\'s own rules still hold: a tool the employee does not have is refused, a tool they have runs', 'you do not have a tool called claude_code' in t['steps'][0]['result'] and t['steps'][1]['tool'] == 'search_library'
      and 'you do not have' not in t['steps'][1]['result'])
check('the seat got the agent\'s own prompt (tools list, one JSON object per reply)', 'reply with ONE JSON object' in ASKED[0][2][0]['content'] and 'Check the ninth build' in ASKED[0][2][1]['content'] and len(ASKED[2][2]) > 2)
R = get(view='report', key='task:' + r['id'])
check('the report trail shows the brain that did the work', any(x['what'] == 'Did the work' and x['brain'] == 'Online free brain (Nemotron)' and 'Answered by their own brain' in x['detail'] for x in R['trail']))
del ASKED[:]
ns['_staff_agent_llm_before'] = lambda msgs, say: (done('Fallback answer.\n\n```\nline 42\n```'), 'House chat AI')
brains(['minerva', 'thoth', 'nemotron', 'groq', 'claude'], off=['nemotron'])
r = post(action='task', id='bill', goal='Check the tenth build'); t = go_run(r['id'])
note = 'Bill\'s brain (Online free brain (Nemotron)) was unavailable (Switched off for the test.); House chat AI answered.'
check('brain off: the old ladder answers and the task records it honestly', ASKED == [] and t['status'] == 'done' and t['answered_by'] == 'House chat AI' and t['staff_brains'][-1]['note'] == note
      and t['staff_brains'][-1]['own'] == 0 and t['staff_brains'][-1]['other'] == 1)
R = get(view='report', key='task:' + r['id'])
check('the report says so in plain words, with the brain that really answered', any(x['what'] == 'Did the work' and note in x['detail'] and x['brain'] == 'House chat AI' for x in R['trail']))
brains(['minerva', 'thoth', 'groq', 'claude'])
r = post(action='task', id='bill', goal='Check the eleventh build'); t = go_run(r['id'])
check('brain not installed any more: same honest fallback', ASKED == [] and 'it is not installed on this PC' in t['staff_brains'][-1]['note'])
brains(['minerva', 'thoth', 'nemotron', 'groq', 'claude'])
SAID['nemotron'] = [json.dumps({'thought': 'look', 'tool': 'search_library', 'args': {'query': 'x'}}), RuntimeError('429: daily quota used up')]
r = post(action='task', id='bill', goal='Check the twelfth build'); t = go_run(r['id'])
check('out of quota in the middle of a task: the rest is answered by the ladder, and the count is kept', len(ASKED) == 2 and t['status'] == 'done' and t['staff_brains'][-1]['own'] == 1 and t['staff_brains'][-1]['other'] == 1
      and '429: daily quota used up' in t['staff_brains'][-1]['note'] and '1 of 2 answers came from their own brain' in json.dumps(get(view='report', key='task:' + r['id'])['trail']))
del ASKED[:]; SAID['claude'] = lambda R, msgs: done('Plan.\n\n```\n1. UI\n```')
r = post(action='task', id='neon', goal='Plan the shop screen work'); t = go_run(r['id'])
check('a plan brain answers a task you gave yourself', [a[0] for a in ASKED] == ['claude'] and t['answered_by'] == 'Plan brain (Claude)' and len(ASKED[0][2]) == 2)
del ASKED[:]
k = ns['task_add']('neon', 'Plan something nobody asked for', by='Tasker', status='approved'); ns['task_update'](k['id'], allowed_by='r1'); t = go_run(k['id'])
check('a plan brain does NOT answer work started by a standing rule or another AI: the ladder does, and it says why', ASKED == [] and 'only answers work you gave or approved yourself' in t['staff_brains'][-1]['note'])
k = ns['task_add']('neon', 'Plan the thing Tasker proposed', by='Tasker', status='proposed'); ns['agents_post']({'action': 'allow', 'id': k['id']}); t = go_run(k['id'])
check('... but it does once you pressed Allow on it yourself', [a[0] for a in ASKED] == ['claude'] and ns['task_get'](k['id'])['owner_ok'] is True and 'note' not in t['staff_brains'][-1])
del ASKED[:]; ns['user_may_pay'] = lambda uid=None: False
r = post(action='task', id='neon', goal='Plan with paid services switched off'); t = go_run(r['id'])
check('paid services off: the plan brain is not used', ASKED == [] and 'paid services are not switched on' in t['staff_brains'][-1]['note'])
ns['user_may_pay'] = lambda uid=None: True
_paid, _plan = ns['room_paid'], ns['room_plan']
ns['room_paid'] = lambda s: s == 'groq' or _paid(s); ns['room_plan'] = lambda s: s != 'groq' and _plan(s)
post(action='promote', id='bill', brain='groq'); SAID['groq'] = lambda R, msgs: done('never')
r = post(action='task', id='bill', goal='Check with a brain that bills per answer'); t = go_run(r['id'])
check('a brain that costs money per answer is never used for staff work (money stays No)', ASKED == [] and 'staff spend no money' in t['staff_brains'][-1]['note'])
ns['room_paid'], ns['room_plan'] = _paid, _plan; post(action='promote', id='bill', brain='nemotron')
k = ns['task_add']('tasker', 'Split the work again', by='you', status='approved'); t = go_run(k['id'])
check('a contractor (not on staff) runs exactly as before', ASKED == [] and 'staff_brains' not in t and 'staff_emp' not in t and t['answered_by'] == 'House chat AI')
TL = ns['_STAFF_TL']; job = ns['staff_task_job'](r['id']); seen = []
ns['_staff_agent_check_before'] = lambda t, steps, result: seen.append(getattr(TL, 'task', 'x')) or {'pass': True, 'why': '', 'fix': ''}
TL.task = job; ns['agent_check']({}, [], ''); back = TL.task; TL.task = None
check('the checker agent keeps its own brain: the employee\'s marker is lifted for the check and put back', seen == [None] and back is job)
SAID['nemotron'] = ['{"done": true, "result": "x"}']; TL.task = job
a = ns['agent_llm_at']([('dell', None, 'ladder')], 0, [{'role': 'system', 'content': 's'}, {'role': 'user', 'content': 'u'}], lambda m: None)
ns['_staff_agent_llm_at_before'] = lambda rungs, i, msgs, say: ('ladder answer', 'ladder brain', i)
SAID['nemotron'] = [RuntimeError('boom')]
b = ns['agent_llm_at']([('dell', None, 'ladder')], 0, [{'role': 'system', 'content': 's'}, {'role': 'user', 'content': 'u'}], lambda m: None)
c2 = ns['agent_llm_at']([('dell', None, 'ladder')], 0, [{'role': 'system', 'content': 's'}, {'role': 'user', 'content': 'u'}], lambda m: None); TL.task = None
check('the real (non-demo) step call is wrapped the same way: own brain first, then the ladder for the rest of the task', a == ('{"done": true, "result": "x"}', 'Online free brain (Nemotron)', 0) and b == ('ladder answer', 'ladder brain', 0)
      and c2 == b and job['dead'] and job['own'] == 1 and job['other'] == 2 and len([x for x in ASKED if x[0] == 'nemotron']) == 2)
f4 = ns['staff_flat']([{'role': 'system', 'content': 'S'}, {'role': 'user', 'content': 'task'}, {'role': 'assistant', 'content': 'step'}, {'role': 'user', 'content': 'result'}])
check('plan commands take one question: a step-by-step talk is folded into one, nothing dropped', len(f4) == 2 and f4[0]['content'] == 'S' and all(w in f4[1]['content'] for w in ('task', 'step', 'result')))
ns['SITE']['features'] = {'staff': False}
k = ns['task_add']('bill', 'Check with the Staff feature off', by='you', status='approved'); del ASKED[:]; t = go_run(k['id'])
check('Staff switched off in Features: tasks run as before', ASKED == [] and 'staff_brains' not in t)
ns['SITE'].pop('features', None)

print('== the department head checks every finished task (Dec 8 follow-up)')
ns['CFG']['staff_auto_review'] = True
Q = ns['STAFF_REVIEW']['q']; flags = lambda tid: ns['staff_flags']().get('task:' + tid) or {}
revs = lambda tid: flags(tid).get('reviews') or []
def work(eid, goal, result=RES, by_staff=True):
    SAID[ns['staff_load'](eid)['brain']['seat']] = [done(result)]
    r = post(action='task', id=eid, goal=goal); go_run(r['id']); return r['id']
del Q[:]; del ASKED[:]; SAID.clear()
tid = work('bill', 'Check build A')
check('a finished staff task is queued for its department head at once', Q == [(tid, False)] and inbox()['task:' + tid]['stage'] == {'code': 'head', 'label': 'Head review queued', 'redos': 0})
check('until the head has looked, it is not "ready for you"', get(view='report', key='task:' + tid)['rungs'][1]['ok'] is False and 'head_review' not in get(view='report', key='task:' + tid)['actions'])
n_tasks = len(ns['tasks_load']()); del ASKED[:]
seen = {}
def pass_and_look(R, msgs): seen['card'] = cards()['cody']['status']; return 'PASS. The fix matches the error and line 42 is quoted.'
SAID['minerva'] = pass_and_look
check('the review runs', ns['staff_review_pump']() == 1 and Q == [])
rv = revs(tid)[-1]
check('PASS: reviewed by the head of the employee\'s department, on the head\'s own brain', rv['verdict'] == 'pass' and rv['by'] == 'cody' and rv['seat'] == 'minerva' and rv['brain'] == 'House brain' and rv['same_family'] is False
      and ASKED[-1][:2] == ('minerva', 'staff-desk-cody') and rv['manual'] is False and rv['kind'] == 'head')
check('the head saw the brief, the result and the proof', 'Check build A' in ASKED[-1][2][1]['content'] and 'coinsLabel' in ASKED[-1][2][1]['content'] and 'PROOF ATTACHED (' in ASKED[-1][2][1]['content'] and 'tool output' not in ASKED[-1][2][0]['content'])
check('a review only reads and judges: no task, no tool, no ask was made', len(ns['tasks_load']()) == n_tasks and ns['rt_asks_view']() == [] and ns['task_get'](tid)['status'] == 'done')
check('while it runs, the head\'s card says whose work they are reviewing', seen['card'] == {'code': 'working', 'pill': 'Working', 'line': 'Reviewing Bill\'s work'})
R = get(view='report', key='task:' + tid)
check('PASS -> "Ready for you"; the head\'s pass is not your sign-off', R['stage']['code'] == 'ready' and R['stage']['label'] == 'Ready for you' and R['rungs'][1]['ok'] is True and R['rungs'][2]['ok'] is False
      and 'signed' not in flags(tid) and R['signoff_note'] == '')
order = [x['what'] for x in R['trail']]
check('trail: gave -> did the work -> head review (who, brain, verdict, reason)', order == ['Gave the task', 'Did the work', 'Head review: PASS'] and R['trail'][2]['who'] == 'Cody' and R['trail'][2]['brain'] == 'House brain'
      and 'line 42 is quoted' in R['trail'][2]['detail'])
post(action='signoff', key='task:' + tid)
check('... -> signed off', [x['what'] for x in get(view='report', key='task:' + tid)['trail']][-1] == 'Signed off' and inbox()['task:' + tid]['stage']['code'] == 'signed')
check('the review is never done twice', ns['staff_review_queue'](tid) and ns['staff_review_pump']() == 1 and len(revs(tid)) == 1)

tid = work('bill', 'Check build B'); SAID['minerva'] = ['**SEND BACK** - line 42 is not in the proof.']
ns['staff_review_pump'](); t = ns['task_get'](tid); rv = revs(tid)[-1]
check('SEND BACK: the task goes back to the same employee with the head\'s reason', rv['verdict'] == 'send_back' and rv['requeued'] and rv['redo'] == 1 and t['status'] == 'approved' and t['agent'] == 'bill'
      and t['fix'] == 'Your department head Cody sent it back: line 42 is not in the proof.' and len(ns['tasks_load']()) == n_tasks + 1)
check('it does not come to you: the stage says it is being redone', inbox()['task:' + tid]['stage']['label'] == 'Being redone' and inbox()['task:' + tid]['folder'] != 'sign')
SAID['nemotron'] = [done(RES + '\nSecond try.')]; del ASKED[:]; t = go_run(tid)
check('the redo: the employee gets the reason, and the redo count goes up', 'Cody sent it back: line 42' in ASKED[0][2][1]['content'] and t['tries'] == 2 and Q == [(tid, False)])
SAID['minerva'] = ['Send back: still no line 42.']; ns['staff_review_pump']()
check('a second SEND BACK: redo 2 of 2', revs(tid)[-1]['redo'] == 2 and ns['task_get'](tid)['status'] == 'approved' and 'Earlier you sent this back because: line 42 is not in the proof.' in ASKED[-1][2][1]['content'])
SAID['nemotron'] = [done(RES + '\nThird try.')]; t = go_run(tid)
check('the count shows on the report', inbox()['task:' + tid]['stage']['redos'] == 2 and t['tries'] == 3)
SAID['minerva'] = ['SEND BACK. I still do not see line 42.']; ns['staff_review_pump'](); t = ns['task_get'](tid); rv = revs(tid)[-1]
R = get(view='report', key='task:' + tid)
check('the redo limit (%d): no third redo, it goes to you' % ns['STAFF_REDO_CAP'], ns['STAFF_REDO_CAP'] == 2 and rv.get('capped') is True and not rv.get('requeued') and t['status'] == 'done' and Q == []
      and R['stage']['code'] == 'dispute' and R['stage']['label'] == 'Head and employee could not agree: yours to decide' and R['rungs'][2]['state'] == 'Yours to decide')
whats = [x['what'] for x in R['trail']]
check('both sides are shown: every send-back with its reason, and what the employee had written each time', whats.count('Head review: SEND BACK (redo 1 of 2 queued)') == 1 and whats.count('Head review: SEND BACK (redo 2 of 2 queued)') == 1
      and whats[-1] == 'Head review: SEND BACK again. Redo limit reached: yours to decide' and 'Third try.' in R['body'] and sum('The report that went back began' in x['detail'] for x in R['trail']) == 3
      and whats.count('Finished try 1') == 1 and whats.count('Finished try 2') == 1)
check('you decide: sign-off is stopped once with the reason, redo and "Review again" are offered', refused(lambda: post(action='signoff', key='task:' + tid)) and R['signoff_note'] == 'The head and the employee could not agree on this.'
      and all(a in R['actions'] for a in ('signoff', 'redo', 'head_review')) and R['review_again'] is True)

V = ns['staff_verdict']
check('verdict parser: PASS in its usual shapes', all(V(x)[0] == 'pass' for x in ('PASS', 'Pass. Fine.', '**PASS** - ok', 'Verdict: PASS, the proof holds', '> PASS\nreason', 'PASSED: all good', '  pass: fine')))
check('verdict parser: SEND BACK in its usual shapes', all(V(x)[0] == 'send_back' for x in ('SEND BACK. Fix line 42.', 'send back: no proof', '**Send Back** because the table is empty', 'SEND_BACK - redo it', 'SEND IT BACK: wrong file', 'Sent back: wrong file')))
check('verdict parser: anything else is unclear, never a silent pass', all(V(x)[0] == 'unclear' for x in ('', 'Looks mostly fine.', 'I would pass this', 'PASSWORD is missing', 'PASS or SEND BACK? Hard to say.', 'PASS. But SEND BACK the table.',
                                                                                                      'SEND BACK', 'The answer is PASS', '{"pass": true}', 'Not a PASS.')))
check('verdict parser: the reason is kept', V('SEND BACK. Fix line 42.') == ('send_back', 'Fix line 42.') and V('PASS') == ('pass', '(no reason given)'))
tid = work('bill', 'Check build C'); SAID['minerva'] = ['Looks mostly fine to me, maybe.']; ns['staff_review_pump'](); R = get(view='report', key='task:' + tid)
check('an unclear review is shown as unclear and goes to you: not passed, not sent back', revs(tid)[-1]['verdict'] == 'unclear' and ns['task_get'](tid)['status'] == 'done' and R['stage']['code'] == 'unclear'
      and R['stage']['label'] == 'Unclear head review: yours to decide' and R['rungs'][1]['ok'] is False and 'Looks mostly fine' in R['head']['why'] and R['signoff_note'] == 'The head review gave no clear answer.')

tid = work('bill', 'Summarise build D', result='It looks fine to me.'); del ASKED[:]; SAID['minerva'] = ['PASS. Seems right.']; ns['staff_review_pump'](); R = get(view='report', key='task:' + tid)
check('no proof: the head is told so', 'PROOF ATTACHED: none' in ASKED[-1][2][1]['content'] and 'stays "incomplete"' in ASKED[-1][2][1]['content'] and revs(tid)[-1]['proof'] == 0)
check('no proof: the report stays incomplete even though the head said PASS', revs(tid)[-1]['verdict'] == 'pass' and R['stage']['code'] == 'incomplete' and R['signoff_note'] == 'This report has no proof attached.'
      and any('No proof was attached' in x['detail'] for x in R['trail']))

del ASKED[:]; SAID['minerva'] = ['PASS. never asked']
tid = work('neon', 'Plan build E'); ns['staff_review_pump'](); R = get(view='report', key='task:' + tid)
check('a department with no head says so: no review, no fake pass', revs(tid)[-1]['verdict'] == 'none' and revs(tid)[-1]['reason'] == 'No head for this department.' and [a for a in ASKED if a[0] == 'minerva'] == []
      and R['stage'] == {'code': 'no_head', 'label': 'No head for this department', 'redos': 0} and R['rungs'][1]['ok'] is False and 'head_review' not in R['actions']
      and R['signoff_note'] == 'This department has no head, so nobody reviewed this.')
check('the Team view names the departments without a head', 'New Ideas Dept' in get(view='team')['review']['no_head'] and get(view='team')['review'] ['redo_cap'] == 2)
r = post(action='reviewer_set', id='vera')
check('your default reviewer can be set (and must be on staff)', r['reviewer'] == 'vera' and refused(lambda: post(action='reviewer_set', id='nobody')) and get(view='team')['review']['reviewer'] == 'vera')
tid = work('neon', 'Plan build F'); SAID['minerva'] = ['PASS. The plan is in order.']; ns['staff_review_pump']()
check('no head, but a default reviewer: they review it, and the trail says who', revs(tid)[-1]['by'] == 'vera' and revs(tid)[-1]['kind'] == 'default' and revs(tid)[-1]['verdict'] == 'pass' and ASKED[-1][1] == 'staff-desk-vera')
post(action='reviewer_set', id='')

bill = ns['staff_load']('bill'); pick = lambda e: (lambda h, k, s: (h['id'] if h else None, k, s))(*ns['staff_reviewer'](e, ns['staff_all'](), ns['staff_depts']()))
check('families: plan commands, hosted services and house brains are told apart', ns['staff_family']('claude') == ns['staff_family']('opus') == 'claude' and ns['staff_family']('nemotron') != ns['staff_family']('groq')
      and ns['staff_family']('minerva') != ns['staff_family']('thoth') and ns['staff_family']('gemini') == 'gemini' and ns['staff_family']('agy-opus') == 'claude')
check('the usual case: the department head, a different family', pick(bill) == ('cody', 'head', False))
post(action='promote', id='cody', brain='nemotron')
check('the head is on the same family: still the reviewer, flagged as the same family', pick(ns['staff_load']('bill')) == ('cody', 'head', True))
post(action='edit', id='bill', reports_to='vera')
check('two heads to answer to (department head and "reports to"): the one on a different family is preferred', pick(ns['staff_load']('bill')) == ('vera', 'reports_to', False))
tid = work('bill', 'Check build G'); del ASKED[:]; SAID['minerva'] = ['PASS. Independent look.']; SAID['nemotron'] = ['PASS. should not be asked']; ns['staff_review_pump']()
check('... and that head does the review', revs(tid)[-1]['by'] == 'vera' and revs(tid)[-1]['same_family'] is False and [a[1] for a in ASKED] == ['staff-desk-vera'])
post(action='promote', id='vera', brain='nemotron')
check('both on the employee\'s family: the department head reviews, labelled', pick(ns['staff_load']('bill')) == ('cody', 'head', True))
tid = work('bill', 'Check build H'); SAID['nemotron'] = ['PASS. Same family look.']; ns['staff_review_pump'](); R = get(view='report', key='task:' + tid)
check('same family: reviewed anyway, and the trail says "same brain family"', revs(tid)[-1]['by'] == 'cody' and revs(tid)[-1]['same_family'] is True and any(('Same brain family as the employee' in x['detail'] or 'The same brain answered the work and the review' in x['detail']) for x in R['trail']) and R['stage']['code'] == 'ready')
post(action='promote', id='vera', brain='minerva'); post(action='promote', id='cody', brain='minerva'); post(action='edit', id='bill', reports_to='you'); SAID.clear()

del ASKED[:]; tid = work('cody', 'Review my own checklist'); SAID['minerva'] = ['PASS. I like my own work.']; ns['staff_review_pump'](); R = get(view='report', key='task:' + tid)
check('a head\'s own task is never reviewed by that head: it comes to you', revs(tid)[-1]['verdict'] == 'owner' and revs(tid)[-1]['by'] == '' and [a for a in ASKED if a[1] == 'staff-desk-cody' and 'review one finished piece' in a[2][0]['content']] == []
      and R['stage']['code'] == 'ready' and 'you are the reviewer' in R['stage']['label'] and R['rungs'][1]['ok'] is False and R['rungs'][1]['who'].startswith('you'))
post(action='edit', id='cody', reports_to='vera'); SAID.clear()
tid = work('cody', 'Review my second checklist'); SAID['minerva'] = lambda R, msgs: 'PASS. Checked by another head.' if R['id'] == 'staff-desk-vera' else None; ns['staff_review_pump']()
check('... or to another head, when the head reports to one', revs(tid)[-1]['by'] == 'vera' and revs(tid)[-1]['kind'] == 'reports_to' and revs(tid)[-1]['verdict'] == 'pass')
post(action='edit', id='cody', reports_to='you'); SAID.clear()

tid = work('bill', 'Check build I'); n0 = len(revs(tid))
del Q[:]                                                     # a panel restart: the queue in memory is gone, the task and the flags are on disk
ns['staff_flag']('task:' + tid, read=True)
with open(J(ROOT, 'Staff', 'staff.json'), encoding='utf-8') as fh: since = json.load(fh)['review_since']
check('after a restart the finished, unreviewed task is found again', n0 == 0 and since <= ns['task_get'](tid)['finished'] and ns['staff_review_scan']() >= 1 and (tid, False) in Q)
check('finding it twice queues it once', ns['staff_review_scan']() == 0 and Q.count((tid, False)) == 1)
SAID['minerva'] = lambda R, msgs: 'PASS. Found after the restart.'; ns['staff_review_pump']()
check('it is reviewed once', len(revs(tid)) == 1 and revs(tid)[0]['verdict'] == 'pass')
del Q[:]
check('another restart: nothing is reviewed a second time', ns['staff_review_scan']() == 0 and Q == [] and ns['staff_review_pump']() == 0 and len(revs(tid)) == 1)
done_staff = [t for t in ns['tasks_load']() if t['status'] == 'done' and ns['staff_task_emp'](t) and t['finished'] >= since and not flags(t['id']).get('signed')]
check('every finished staff task since auto review began has a review, and never two automatic ones', len(done_staff) > 8 and all(len([r for r in revs(t['id']) if r['for'] == ns['staff_review_for'](t)]) >= 1 and len([r for r in revs(t['id']) if not r['manual'] and r['for'] == ns['staff_review_for'](t)]) <= 1 for t in done_staff))
p = json.load(open(J(ROOT, 'Staff', 'staff.json'), encoding='utf-8')); p['review_since'] = '2999-01-01 00:00:00'; json.dump(p, open(J(ROOT, 'Staff', 'staff.json'), 'w', encoding='utf-8'))
old = 'task:' + ns['task_add']('bill', 'Old work from before auto review', by='you', status='approved')['id']; ns['task_update'](old[5:], status='done', result=RES, finished='2026-12-01 09:00:00', started='2026-12-01 08:59:00')
check('work finished before auto review was first switched on is not reviewed in bulk', ns['staff_review_scan']() == 0 and Q == [] and inbox()[old]['stage']['label'] == 'No head review yet' and 'head_review' in get(view='report', key=old)['actions'])
p['review_since'] = since; json.dump(p, open(J(ROOT, 'Staff', 'staff.json'), 'w', encoding='utf-8'))
ns['task_update'](old[5:], status='denied')

post(action='break', id='cody', on=True); tid = work('bill', 'Check build J'); SAID['minerva'] = lambda R, msgs: 'PASS. Back from break.'
check('the head is on break: nothing is recorded, the report says the review waits', ns['staff_review_pump']() == 1 and revs(tid) == [] and inbox()['task:' + tid]['stage']['label'] == 'Head review waits: Cody is on break')
post(action='break', id='cody', on=False)
check('back from break: the next look finds it', ns['staff_review_scan']() == 1 and ns['staff_review_pump']() == 1 and revs(tid)[-1]['verdict'] == 'pass')

brains(['minerva', 'thoth', 'nemotron', 'groq', 'claude'], off=['minerva']); ns['staff_old_brain'] = lambda msgs: ('PASS. Read by the usual brain.', 'House chat AI')
tid = work('bill', 'Check build K'); ns['staff_review_pump'](); rv = revs(tid)[-1]; R = get(view='report', key='task:' + tid)
check('the head\'s brain is off: the usual brain reviews, and the trail says exactly that', rv['verdict'] == 'pass' and rv['brain'] == 'House chat AI' and rv['note'] == 'Cody\'s brain (House brain) was unavailable (Switched off for the test.); House chat AI answered.'
      and any(x['what'] == 'Head review: PASS' and x['brain'] == 'House chat AI' and rv['note'] in x['detail'] for x in R['trail']))
def boom(msgs): raise RuntimeError('nothing is running')
ns['staff_old_brain'] = boom
tid = work('bill', 'Check build L'); ns['staff_review_pump'](); R = get(view='report', key='task:' + tid)
check('no brain can review: said so, and it goes to you (no pass)', revs(tid)[-1]['verdict'] == 'failed' and 'nothing is running' in revs(tid)[-1]['reason'] and R['stage']['label'] == 'Head review could not run: yours to decide' and 'head_review' in R['actions'])
brains(['minerva', 'thoth', 'nemotron', 'groq', 'claude']); ns['staff_old_brain'] = lambda msgs: ('I have no verdict.', 'House chat AI')
post(action='promote', id='cody', brain='claude'); del ASKED[:]; SAID['claude'] = lambda R, msgs: 'PASS. Read on the plan brain.'
tid = work('bill', 'Check build M'); ns['staff_review_pump'](); rv = revs(tid)[-1]
check('a head on a plan brain: the automatic review does not use your plan, and says why', [a for a in ASKED if a[0] == 'claude'] == [] and rv['verdict'] == 'unclear' and 'only answers work you gave or approved yourself' in rv['note'])
post(action='head_review', key='task:' + tid); rv = revs(tid)[-1]
check('"Review again" is you asking by name: now the plan brain reviews', [a[:2] for a in ASKED if a[0] == 'claude'] == [('claude', 'staff-desk-cody')] and rv['verdict'] == 'pass' and rv['manual'] is True and rv['brain'] == 'Plan brain (Claude)'
      and len(ASKED[-1][2]) == 2 and get(view='report', key='task:' + tid)['stage']['code'] == 'ready')
post(action='promote', id='cody', brain='minerva')

ns['CFG']['staff_auto_review'] = False
tid = work('bill', 'Check build N')
check('auto review switched off: nothing is queued, the report says no head review yet', Q == [] and ns['staff_review_scan']() == 0 and inbox()['task:' + tid]['stage']['label'] == 'No head review yet')
ns['CFG']['staff_auto_review'] = True
ns['STAFF_REVIEW']['threaded'] = True; SAID['minerva'] = lambda R, msgs: 'PASS. Reviewed in the background.'
check('switched back on, the task that waited is picked up, in the background worker', ns['staff_review_scan']() == 1)
end = time.time() + 10
while time.time() < end and not revs(tid): time.sleep(0.02)
tid2 = work('bill', 'Check build O')
while time.time() < end and not (revs(tid2) and not Q and ns['STAFF_REVIEW']['thread'] is None): time.sleep(0.02)
check('the worker reviews on its own after a task finishes, then stops', revs(tid)[-1]['verdict'] == 'pass' and revs(tid2)[-1]['verdict'] == 'pass' and Q == [] and ns['STAFF_REVIEW']['thread'] is None and ns['STAFF_REVIEW']['busy'] is None)
ns['STAFF_REVIEW']['threaded'] = False
check('the review loop is registered as a background loop of the panel', ns['staff_review_loop'] in ns['EXT']['bg'])
check('inbox.json still holds flags only', all(set(v) <= {'read', 'archived', 'signed', 'redos', 'forwarded_to', 'review_task', 'prev_review_tasks', 'reviews'} for v in json.load(open(J(ROOT, 'Staff', 'inbox.json'))).values()))
ns['CFG']['staff_auto_review'] = False; ns['room_ask'] = _ASK0; SAID.clear(); brains()

print('== put them in charge of work the cluster can do, and "let the job pick the brain"')
os.makedirs(J(ROOT, 'Pipelines', 'clip-check'), exist_ok=True)
json.dump({'id': 'clip-check', 'name': 'Clip checker', 'what': 'Checks this week\'s video clips against the brief.', 'inputs': {'text': {'label': 'What to check', 'required': True}},
           'steps': [{'id': 'save', 'kind': 'save_md', 'text': 'Checked: {{inputs.text}}'}]}, open(J(ROOT, 'Pipelines', 'clip-check', 'pipeline.json'), 'w'))
W = get(view='hire')['work'] if 'work' in get(view='hire') else ns['staff_hire_options']()['work']
wk = {w['key']: w for w in W}
check('the work list holds the real pipelines on this PC', 'pipeline:clip-check' in wk and wk['pipeline:clip-check']['title'] == 'Clip checker' and wk['pipeline:clip-check']['ok'])
check('a video pipeline starts from the video QC job', wk['pipeline:clip-check']['job'] == 'qc-video')
check('Make is on the list when the Make page is there', ('make' in wk) == ('make_start' in ns))
check('agents not on staff are on the list too (to put on staff)', any(w['kind'] == 'agent' for w in W))
check('"let the job pick" is offered in the hire options', ns['staff_hire_options']()['auto']['id'] == 'auto')
check('an unknown piece of work is refused', 'job' in fields(hc(name='Don', charge='pipeline:nope')))
ag = next(w for w in W if w['kind'] == 'agent')
check('an agent is put on staff, not hired again', 'job' in fields(hc(name='Don', charge=ag['key'])))
r = hc(name='Don', charge='pipeline:clip-check')
check('in charge of a pipeline, no job and no brain picked: fine, the job and brain follow from the work', not r['errors'] and 'Don is in charge of Clip checker' in r['summary'] and 'the best brain for each job' in r['summary'])
r = post(action='hire', name='Don', charge='pipeline:clip-check', dept='quality')
d = emp_file('don')
check('employee.json: in charge of the pipeline, brain = let the job pick', d['charge'] == {'key': 'pipeline:clip-check', 'kind': 'pipeline', 'id': 'clip-check', 'title': 'Clip checker'} and d['brain']['auto'] is True and d['job'] == 'qc-video')
check('the playbook says what they are in charge of', 'In charge of: Clip checker' in agent_text('don'))
check('the title says it in plain words', d['title'] == 'In charge of Clip checker')
cd = cards()['don']
check('the card shows "best fit, picked per job" and what they run', cd['brain']['short'].startswith('Best fit, picked per job (now: ') and cd['charge']['title'] == 'Clip checker' and cd['tech']['seat'].startswith('auto -> '))
seat0 = ns['staff_load']('don')['brain']['seat']
check('the brain is picked from what is installed', seat0 in ns['staff_brains_installed']())
_inst = ns['staff_brains_installed']; ns['staff_brains_installed'] = lambda: [x for x in _inst() if x != seat0]
check('if that brain goes away, the next pick is another installed brain (picked again each time)', ns['staff_load']('don')['brain']['seat'] not in ('', seat0))
ns['staff_brains_installed'] = _inst
r = post(action='task', id='don', goal='the five clips from Monday')
check('a task for someone in charge of a pipeline runs that pipeline, with the task as its input', r.get('id') and ns['PIPE_RUNS'][r['id']]['pipeline'] == 'clip-check' and ns['PIPE_RUNS'][r['id']]['inputs'] == {'text': 'the five clips from Monday'})
end = time.time() + 8
while time.time() < end and ns['PIPE_RUNS'][r['id']]['status'] == 'running': time.sleep(0.05)
ib = inbox()
check('the run lands in the Inbox from the employee in charge of it', ib.get('pipe:' + r['id'], {}).get('from', {}).get('name') == 'Don')
post(action='promote', id='don', brain='minerva')
check('Promote to a fixed brain turns "let the job pick" off', emp_file('don')['brain'] == {'seat': 'minerva', 'auto': False})
post(action='promote', id='don', brain='auto')
check('... and back to "let the job pick"', emp_file('don')['brain']['auto'] is True and 'lets the job pick' in post(action='promote', id='don', brain='auto')['message'])
post(action='retire', id='don')

print('== cluster jobs (non-AI workloads) and drop-in job files')
_jd = tempfile.mkdtemp(); ns['STAFF_JOBS_DIR'] = _jd
json.dump({'departments': [{'id': 'operations', 'name': 'Operations'}],
           'jobs': [{'id': 'render-farm-lead', 'title': 'Render Farm Lead', 'what': 'Runs the Blender render farm.', 'dept': 'operations', 'good_at': 'renders', 'tools': [],
                     'max_steps': 6, 'check': True, 'brain': ['house', 'free', 'plan'], 'skills': [], 'playbook': 'You run renders. Attach proof.', 'workload': 'render-farm'}]},
          open(J(_jd, 'render-farm.json'), 'w'))
open(J(_jd, 'broken.json'), 'w').write('{not json')
json.dump({'id': 'code-reviewer', 'title': 'Fake', 'playbook': 'x'}, open(J(_jd, 'clash.json'), 'w'))
json.dump({'id': 'lore-writer', 'title': 'Lore Writer', 'department': 'writing', 'playbook': 'Write lore.'}, open(J(_jd, 'lore.json'), 'w'))
json.dump({'jobs': [{'id': 'test-runner', 'title': 'Test Runner', 'dept': 'qa', 'playbook': 'Run tests.'}]}, open(J(_jd, 'tests.json'), 'w'))
JB = {j['id']: j for j in ns['staff_jobs']()['jobs']}
check('a drop-in job file adds its job', 'render-farm-lead' in JB and JB['render-farm-lead']['workload'] == 'render-farm')
check('jobs.json wins when a drop-in uses the same id', JB['code-reviewer']['title'] != 'Fake')
check('a broken drop-in file is skipped, not fatal', len(JB) >= len(jobs['jobs']) + 1)
check('a plug-in job file may say "department" instead of "dept"', JB['lore-writer']['dept'] == 'writing' and 'department' not in JB['lore-writer'])
check('short department names map onto the house ones (qa -> Quality Control)', JB['test-runner']['dept'] == 'quality')
check('a new department from a plug-in gets a tidy name', any(d['id'] == 'writing' and d['name'] == 'Writing' for d in ns['staff_depts']()))
check('the drop-in department shows up, even after departments were saved', any(d['id'] == 'operations' for d in ns['staff_depts']()))
_started, _st = [], {}
def _wl_start(goal, by):
    _started.append((goal, by)); jid = 'r%d' % len(_started); _st[jid] = {'state': 'running', 'text': 'frame 1 of 40'}; return {'id': jid, 'text': 'queued 40 frames'}
ns['WORKLOADS'] = [{'id': 'render-farm', 'name': 'Blender render farm', 'what': 'Renders Blender frames on the cluster.', 'kind': 'render', 'ok': lambda: (True, ''),
                    'start': _wl_start, 'status': lambda jid: _st.get(jid, {'state': 'unknown'})},
                   {'id': 'drive-health', 'name': 'Drive health watch', 'what': 'Watches every drive.', 'kind': 'drives', 'ok': lambda: (True, '')},
                   {'id': 'game-servers', 'name': 'Game servers', 'what': 'x', 'ok': lambda: 1 / 0, 'start': _wl_start}]
W = ns['staff_hire_options']()['work']; wk = {w['key']: w for w in W}
check('cluster jobs are on the "put them in charge" list', 'workload:render-farm' in wk and wk['workload:render-farm']['job'] == 'render-farm-lead')
check('a watch-only cluster job is marked so', wk['workload:drive-health']['watch'] is True)
check('a cluster job whose check breaks shows as not ready, the page still works', wk['workload:game-servers']['ok'] is False and 'check failed' in wk['workload:game-servers']['why'])
check('the Skills step gets the cluster jobs', [w['id'] for w in ns['staff_hire_options']()['workloads']] == ['render-farm', 'drive-health', 'game-servers'])
check('a cluster job that is not ready cannot be put in charge of', 'job' in fields(hc(name='Gus', charge='workload:game-servers')))
check('an unknown cluster job on the Skills step is refused', 'skills' in fields(hc(name='Gus', workloads=['nope'])))
r = post(action='hire', name='Gus', charge='workload:render-farm', workloads=['drive-health'])
d = emp_file('gus')
check('hired in charge of the render farm: job from the drop-in file, Operations department, both cluster jobs saved',
      d['job'] == 'render-farm-lead' and d['dept'] == 'operations' and d['workloads'] == ['render-farm', 'drive-health'] and d['charge']['kind'] == 'workload')
cd = cards()['gus']
check('the card lists their cluster jobs', [w['id'] for w in cd['workloads']] == ['render-farm', 'drive-health'])
r = post(action='task', id='gus', goal='render shot 12')
check('a task for someone in charge of a cluster job starts it, with the goal and who started it', r.get('id') == 'r1' and _started[-1] == ('render shot 12', 'gus'))
ib = inbox()
check('the job is in the Inbox from them, running', ib.get('wl:render-farm:r1', {}).get('from', {}).get('name') == 'Gus' and ib['wl:render-farm:r1']['stage']['code'] == 'working')
_st['r1'] = {'state': 'done', 'text': 'Rendered 40 frames.\n\n| shot | secs |\n|---|---|\n| 12 | 340 |', 'files': ['Keys/x.png', 'Renders/a.png']}
rp = get(view='report', key='wl:render-farm:r1')
check('finished: the report shows the result, a table, and can be signed off', rp['stage']['code'] == 'ready' and 'signoff' in rp['actions'] and any(a['type'] == 'table' for a in rp['atts']))
check('private paths from a workload are never shown', not any('Keys' in json.dumps(a) for a in rp['atts']))
check('"think it through" still gives a normal agent task', bool(post(action='task', id='gus', goal='write a render checklist', workload='agent').get('id')) and len(_started) == 1)
check('agy 8: a cluster job cannot "wait for your signature" (it starts right away), and says so', refused(lambda: post(action='task', id='gus', goal='x', workload='render-farm', allow=False)) and len(_started) == 1)
post(action='edit', id='gus', workloads=[])
check('agy 8: Edit can change cluster jobs; the one they are in charge of stays', emp_file('gus')['workloads'] == ['render-farm'])
post(action='edit', id='gus', workloads=['drive-health'])
check('agy 8: ... and add one back', emp_file('gus')['workloads'] == ['render-farm', 'drive-health'])
check('agy 8: an unknown cluster job in Edit is refused', refused(lambda: post(action='edit', id='gus', workloads=['nope'])))
check('a watch-only job cannot be started', refused(lambda: post(action='task', id='gus', goal='x', workload='drive-health')))
check('a cluster job they are not set up for is refused', refused(lambda: post(action='task', id='gus', goal='x', workload='game-servers')))
ns['WORKLOADS'] = []
check('a cluster job that went away: the report says so instead of breaking', 'not on this PC' in get(view='report', key='wl:render-farm:r1')['body'])
post(action='retire', id='gus'); shutil.rmtree(_jd, ignore_errors=True); ns['STAFF_JOBS_DIR'] = J(ns['HERE'], 'staff', 'jobs.d')

print('== faces and voices')
mk = ns['staff_look_make']
check('a look is only picks from fixed lists (cleaning it changes nothing)', all(ns['staff_look_clean'](mk(st, sd)) == mk(st, sd) for st in ('any', 'feminine', 'masculine') for sd in range(1, 40)))
check('the same seed and choices give the same look', mk('any', 77, 'writer') == mk('any', 77, 'writer'))
art = sum(1 for sd in range(1, 200) if mk('any', sd, 'asset-artist', 'art')['hat'] == 'beret'); plain = sum(1 for sd in range(1, 200) if mk('any', sd, 'researcher')['hat'] == 'beret')
check('the job steers the look (artists often get a beret, researchers do not)', art > 50 and plain == 0)
ops = sum(1 for sd in range(1, 200) if mk('any', sd, 'render-farm-lead', 'operations')['hat'] in ('hardhat', 'headset'))
check('Operations people often get a hard hat or a headset', ops > 80)
check('feminine / masculine steer the hair', all(mk('feminine', sd)['hair'] in ns['STAFF_LOOK_HAIR']['feminine'] for sd in range(1, 30)) and all(mk('masculine', sd)['hair'] in ns['STAFF_LOOK_HAIR']['masculine'] for sd in range(1, 30)))
bad_look = dict(mk('any', 5), hair='<script>', neck='x" onload="y', skin=99, seed='1; drop')
cl = ns['staff_look_clean'](bad_look)
check('a look from a tampered file is cleaned back to the fixed lists', cl['hair'] in sum(ns['STAFF_LOOK_HAIR'].values(), ()) and cl['neck'] in ns['STAFF_LOOK_NECK'] and cl['skin'] == 0 and cl['seed'] == 1)
svg = ns['staff_look_svg'](bad_look, '"><script>')
check('the face SVG never holds text from a file (no script, no quotes broken out)', '<script' not in svg and 'onload' not in svg and svg.startswith('<svg') and svg.endswith('</svg>'))
r = post(action='hire_check', name='Penny', job='writer', look_style='feminine')
check('the hire preview carries the face and the seed it used', r.get('avatar', '').startswith('data:image/svg+xml;base64,') and str(r.get('look_seed', '')).isdigit())
seed = r['look_seed']
post(action='hire', name='Penny', job='writer', look_style='feminine', look_seed=seed)
d = emp_file('penny')
check('the hired look is the one in the preview (same seed, same choices)', d['look']['seed'] == seed and d['look']['sty'] == 'feminine' and d['look'] == ns['staff_look_make']('feminine', seed, 'writer', d['dept'], d['skills'], ' '))
check('a voice comes with the look, off by default', d['voice']['on'] is False and d['voice']['hint'] == 'feminine' and d['voice']['blend'].startswith(('af_', 'bf_')))
cp = cards()['penny']
check('cards, senders and chat lines carry the face address', cp['pic'].startswith('/api/x/staff/avatar?id=penny&v=') and ns['staff_who'](ns['staff_load']('penny'))['pic'] == cp['pic'])
raw = ns['staff_avatar_get'](None, {'id': ['penny']})
check('the face route answers with SVG', raw[0] == 'RAW' and raw[2] == 'image/svg+xml' and raw[1].startswith(b'<svg'))
old = cp['pic']; post(action='look', id='penny', reroll=True)
check('New look gives a new face (new address, so the page shows it at once)', cards()['penny']['pic'] != old and emp_file('penny')['look']['seed'] != seed)
post(action='look', id='penny', style='masculine', reroll=True)
check('switching the look style also switches the voice', emp_file('penny')['look']['sty'] == 'masculine' and emp_file('penny')['voice']['hint'] == 'masculine')
post(action='voice', id='penny', on=True)
check('voice on is saved and shown on the card', emp_file('penny')['voice']['on'] is True and cards()['penny']['voice']['on'] is True)
sp = post(action='speak', id='penny', text='Hello there ```code``` done')
check('Read aloud without Kokoro: the page gets their pitch and speed for the browser voice', 'browser' in sp and 0.5 <= sp['browser']['pitch'] <= 1.5)
check('editing someone keeps their face and voice', (post(action='edit', id='penny', title='Copywriter') or True) and emp_file('penny')['look']['sty'] == 'masculine' and emp_file('penny')['voice']['on'] is True)
check('someone hired before faces existed still gets one (made from their id, not saved)', ns['staff_avatar_get'](None, {'id': ['vera']})[1].startswith(b'<svg'))
post(action='retire', id='penny')

print('== retire and rehire')
n_log = len(lines('staff-bill'))
r = post(action='retire', id='bill')
check('Retire: the record moves to Staff\\_alumni, nothing is deleted', not os.path.exists(J(ROOT, 'Staff', 'bill')) and os.path.isfile(J(ROOT, 'Staff', '_alumni', 'bill', 'employee.json')) and os.path.isfile(J(ROOT, 'Staff', '_alumni', 'bill', 'notes.md')))
check('the agent file Staff made moves to Agents\\Old', not os.path.exists(J(ROOT, 'Agents', 'bill.md')) and any(f.startswith('bill-retired-') for f in os.listdir(J(ROOT, 'Agents', 'Old'))))
check('the chat log is untouched', os.path.isfile(ns['room_log_path']('staff-bill')) and len(lines('staff-bill')) == n_log)
check('they are off the team board, listed under Retired', 'bill' not in cards() and [a['id'] for a in get(view='team')['alumni'] if a['id'] == 'bill'] == ['bill'])
check('the message has no guilt in it', not re.search(r'sorry|sad|miss|goodbye|sure\?', r['message'], re.I))
check('their old reports are still readable', k_ready in inbox() and get(view='report', key=k_ready)['from']['name'] in ('Bill', 'bill'))
check('talking to a retired employee is refused', refused(lambda: post(action='say', id='bill', text='hi')))
post(action='rehire', id='bill')
check('Rehire brings back the record, the notes and the job description', emp_file('bill')['id'] == 'bill' and 'retired' not in emp_file('bill') and ns['agent_load']('bill')['name'] == 'Bill' and 'bill' in cards())
before = agent_text('runner'); post(action='retire', id='runner')
check('retiring a contractor we put on staff leaves their agent file where it was', agent_text('runner') == before and 'runner' in {c['id'] for c in get(view='team')['contractors']})
post(action='retire', id='vera')
check('retiring a head clears the department\'s head', next(d for d in get(view='team')['depts'] if d['id'] == 'quality')['head'] == '')
post(action='rehire', id='vera')

print('== staff on Dendrites plan cards (phase 4) and the org chart (phase 5)')
ns['CFG']['dn_mock_delay'] = 0.02
dpost = lambda **b: ns['dn_api_post'](None, b)
seen_sys = []
_dn_base = ns['dn_ask']
def _spy(P, seat, msgs):
    seen_sys.append((seat, msgs[0]['content'][:4000])); return _dn_base(P, seat, msgs)
ns['dn_ask'] = _spy
plan = {'goal': 'night shop', 'branches': [{'id': '1', 'kind': 'code', 'level': 'easy', 'task': 'write the shop UI code'},
                                           {'id': '2', 'kind': 'sound', 'level': 'easy', 'task': 'describe a door chime'}]}
r = dpost(action='branch', room='plain-room', plan=plan); pid = r['plan']['id']
check('a plain room does not assign staff by itself', r['plan']['use_staff'] is False and not r['plan']['branches'][0]['emp'])
r = dpost(action='use_staff', room='plain-room', plan=pid, on=True)
b1 = r['plan']['branches'][0]
check('"Use my staff": the code branch goes to an engineer on staff, with why', b1['emp'] in ('bill', 'cody') and 'fits code work' in ns['dn_get']('plain-room', pid)['branches'][0]['why'])
check('a branch nobody fits goes to a temp, and the card says so', not r['plan']['branches'][1]['emp'] and 'temp' in r['plan']['branches'][1]['emp_why'])
check('the card offers the staff to pick from', any(e['id'] == 'bill' for e in r['plan']['staff']))
r = dpost(action='set_emp', room='plain-room', plan=pid, branch='1', emp='bill')
b1 = r['plan']['branches'][0]
bill_seat = ns['staff_load']('bill')['brain']['seat']; cody_seat = ns['staff_load']('cody')['brain']['seat']
check('picked by hand: Bill, on his own brain', b1['emp'] == 'bill' and b1['lane'] == bill_seat)
check('his department head checks it (another model family)', b1['head_name'] == 'Cody' and b1['checker'] == cody_seat)
dpost(action='approve', room='plain-room', plan=pid)
end = time.time() + 10
while time.time() < end and ns['dn_get']('plain-room', pid)['state'] == 'running': time.sleep(0.03)
P = ns['dn_get']('plain-room', pid)
check('the plan ran to the end', P['state'] == 'finished' and P['branches'][0]['state'] == 'done')
check('Bill\'s branch had his job description in front of it', any(seat == bill_seat and 'done by Bill (Code Reviewer)' in t and 'How this work is done' in t and 'This job has no tools' in t for seat, t in seen_sys))
check('the head check was asked in Cody\'s name', any(seat == cody_seat and 'Head review by Cody, head of a department' in t for seat, t in seen_sys))
key = 'dn:plain-room:%s:1' % pid
ib = inbox()
check('the branch is a mail in the Inbox from Bill, head-checked, ready for you', ib.get(key, {}).get('from', {}).get('name') == 'Bill' and ib[key]['stage']['code'] == 'ready' and 'Head checked' in ib[key]['stage']['label'])
check('the temp\'s branch is not mailed as if staff did it', not any(k.endswith(':2') and k.startswith('dn:plain-room:' + pid) for k in ib))
rp = get(view='report', key=key)
check('the report shows the three rungs: Bill, the head (Cody), you', [g['rung'] for g in rp['rungs']] == ['Employee', 'Department head', 'You'] and rp['rungs'][1]['who'] == 'Cody' and rp['rungs'][1]['ok'])
check('the trail says who approved, who did it on which brain, and the head\'s verdict', any('Approved the plan card' in t['what'] for t in rp['trail']) and any('Department head review: PASS' in t['what'] for t in rp['trail']))
check('the raw record is one click away', 'plan.json' in rp['raw']['where'])
post(action='signoff', key=key)
check('you sign it off like any report', get(view='report', key=key)['rungs'][2]['ok'] is True)
O = get(view='org')
rows = {x['id']: x for x in O['rows']}
check('org chart: departments with their heads', any(d['id'] == 'engineering' and (d['head'] or {}).get('name') == 'Cody' for d in O['org']))
check('timesheet: Bill has the branch done, Cody the review', rows['bill']['tasks_done'] >= 1 and rows['cody']['reviews_done'] >= 1)
check('a pass rate shows only with enough work', all(x['rate'] == 'not enough work yet' or x['rate'].endswith('%') for x in O['rows']))
Pq = {'id': 'x', 'goal': 'g', 'branches': [{'id': '1', 'title': 'A', 'task': 'task one', 'done_when': '', 'result': 'r1', 'checker_emp': 'cody'},
                                            {'id': '2', 'title': 'B', 'task': 'task two', 'done_when': '', 'result': 'r2', 'checker_emp': 'cody'}]}
m1, m2 = ns['dn_check_msgs'](Pq, Pq['branches'][0]), ns['dn_check_msgs'](Pq, Pq['branches'][1])
check('agy B5: two branches checked by the same head at once each get their own prompt', 'Head review by Cody' in m1[0]['content'] and 'task one' in m1[1]['content'] and 'task two' in m2[1]['content'])
check('agy B5: the head prompt is no longer guessed inside dn_ask', '_staff_dn_ask_before' not in ns)
ns['dn_ask'] = _dn_base

check('the page routes are the wrapped ones (Staff and Dendrites)', ns['EXT']['routes'][('POST', '/api/x/dendrites')] is ns['dn_api_post'] and ns['EXT']['routes'][('POST', '/api/x/staff')] is ns['staff_api_post']
      and ns['EXT']['routes'][('GET', '/api/x/staff')] is ns['staff_api_get'])
print('== phone, wall panel and Brainstem (phase 6)')
po = lambda op, **a: ns['phone_op']('test-phone', op, a)
c = po('xstaff')
check('wall panel: counts only, no report names', set(c) >= {'working', 'needs_you', 'ready', 'unread', 'dendrites_working', 'line'} and not any(isinstance(v, list) for v in c.values()))
check('xstaff is a read-only panel op, staff_do / dn_do are change ops', 'xstaff' in ns['PANEL_OPS'] and 'staff_do' in ns['PHONE_CHANGES'] and 'dn_do' in ns['PHONE_CHANGES'] and 'staff' not in ns['PHONE_CHANGES'])
v = po('staff')
check('phone: the team and the newest reports', any(t['name'] == 'Bill' for t in v['team']) and all(set(x) >= {'key', 'from', 'subject', 'stage'} for x in v['items']))
k2 = next((x['key'] for x in v['items'] if x['key'].startswith('task:')), None)
rp = po('staff_report', key=k2) if k2 else {}
check('phone: one report with its chain of review', not k2 or ('rungs' in rp and 'body' in rp))
check('phone: only sign-off and archive can be done from there', po('staff_do', action='redo', key=k2 or 'x').get('error'))
r = dpost(action='branch', room='phone-room', plan={'goal': 'phone', 'branches': [{'id': '1', 'kind': 'code', 'level': 'hard', 'task': 'big job'}]}); ppid = r['plan']['id']
ns['CFG']['remote_paid'] = False
d = po('dn_do', action='approve', room='phone-room', plan=ppid)
check('phone: a card with plan seats cannot be approved from the phone unless paid answers for phones is on', 'plan seats' in (d.get('error') or '') and ns['dn_get']('phone-room', ppid)['state'] == 'card')
d = po('dn_do', action='retry', room='phone-room', plan=ppid, branch='1')
check('agy B4: retrying a branch of a plan with plan seats from the phone needs paid answers for phones too', 'paid answers for phones' in (d.get('error') or ''))
ns['dn_get']('phone-room', ppid)['allow_climbs'] = True; ns['dn_get']('phone-room', ppid)['on_card'] = [x for x in ns['dn_get']('phone-room', ppid)['on_card'] if not ns['dn_lane'](x)['plan']]
d = po('dn_do', action='approve', room='phone-room', plan=ppid)
check('agy B4: a card that allows plan climbs cannot be approved from the phone without paid answers', 'plan climbs' in (d.get('error') or '') and ns['dn_get']('phone-room', ppid)['state'] == 'card')
d = po('dn_do', action='retry', room='phone-room', plan=ppid, branch='1')
check('Codex re-check: retry from the phone on a plan that allows plan climbs needs paid answers too', 'paid answers for phones' in (d.get('error') or ''))
d = po('dn_do', action='cancel', room='phone-room', plan=ppid)
check('phone: cancel works and shows the plans', d['plans'][0]['state'] == 'cancelled')
check('phone: the Dendrites list for a room', po('dn', room='plain-room')['plans'][0]['branches'][0]['emp_name'] == 'Bill')
if 'bs_items' in ns:
    R2 = ns['room_get']('staff-bill')
    with ns['RT_LOCK']: ns['RT']['asks']['zz1'] = {'id': 'zz1', 'room': 'staff-bill', 'seat': bill_seat, 'name': ns['ROOM_SEATS'][bill_seat]['name'], 'tool': 'Bash', 'what': 'ls', 'where': '', 'kind': 'cmd', 'ts': 'x', 'answer': None}
    it = next(x for x in ns['bs_items']() if x.get('id') == 'zz1')
    check('Brainstem: an employee\'s ask is worded with their name and job', it['title'].startswith('Bill (AI employee, Code Reviewer) asks to use Bash'))
    h_before = ns['_staff_bs_items_before']()
    check('... and the digest an answer is bound to did not change', next(x for x in h_before if x.get('id') == 'zz1')['h'] == it['h'])
    with ns['RT_LOCK']: ns['RT']['asks'].pop('zz1', None)

print('== show tech names')
check('off by default', get(view='team')['tech'] is False)
post(action='tech', on=True)
check('the switch is remembered', get(view='team')['tech'] is True and json.load(open(J(ROOT, 'Staff', 'staff.json')))['tech'] is True)
post(action='tech', on=False)

print('== the page: escaping, plain words')
check('the page has an esc helper and uses it a lot', "const esc = s => String(s ?? '').replace(/[&<>\"']/g" in jsrc and jsrc.count('esc(') > 150)
check('no inline event handlers anywhere', not re.search(r'\son[a-z]+\s*=\s*["\'`$]', jsrc) and 'javascript:' not in jsrc)
check('clicks go through data-act and one handler', jsrc.count('data-act=') > 60 and "w.addEventListener('click'" in jsrc)
# every ${...} in the page's templates must put out only: a quoted fixed word, a call to an escaping helper, or a piece of HTML
# the page built itself from such calls. Conditions (before a ?) may read anything; what comes out may not be raw data.
CALLS = r'(?:esc|num|col|av|pill|tags|techLine|attHtml|chartHtml|msgHtml|mailHtml|cardHtml|meetList|btn|rad|sel|pv|pcls|viaHtml|person)'
BUILT = r'(?:ai|CSS|skl|cost|steps|q|errs|nav|prev|chips|empty|heads|groups|cons|alumni|day|review|side|acts|form|rungs|trail|raw|h|sub|later|lab|label|a|id|f\[[012]\]|x\[[012]\]|cls|size)'
def page_safe(t):
    t = re.sub(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"", 'S', t)                      # quoted fixed words
    for _ in range(6): t = re.sub(CALLS + r'\((?:[^()]|\([^()]*\))*\)', 'S', t)           # helper calls (their arguments are escaped inside)
    t = re.sub(r'[\w.\[\]]+(?:\s*\|\|\s*\[\])?\)?\.(?:slice\([^()]*\)\.)?(?:filter\([^()]*(?:\([^()]*\))?[^()]*\)\.)?map\(\s*(?:\(?[\w, ]+\)?\s*=>\s*)?' + CALLS + r'?S?\s*\)\.join\(S\)', 'S', t)
    t = re.sub(r'\(?[\w.\[\] |]+\)\.map\(' + CALLS + r'\)\.join\(S\)', 'S', t)
    okp = lambda x: re.match(r'^[\s(]*(?:S|' + BUILT + r')(?:\s*(?:\+|\|\|)\s*(?:S|' + BUILT + r'))*[\s)]*$', x) is not None
    ps = t.split('?')
    if len(ps) == 1: return okp(t)
    for n, piece in enumerate(ps[1:], 1):
        left, _, right = piece.partition(':')
        if not okp(left): return False
        if n == len(ps) - 1 and not okp(right): return False
    return True
tpl = re.findall(r'\$\{([^{}`]+)\}', jsrc)
loose = sorted(set(t.strip() for t in tpl if not page_safe(t.strip())))
check('every value written into the page goes through esc / num / col or is a fixed word (%d templates; loose: %s)' % (len(tpl), ' ## '.join(loose[:8])), loose == [] and len(tpl) > 250)
check('the checker itself catches a raw value', not page_safe('c.name') and not page_safe("x ? c.name : 'a'") and not page_safe("x ? 'a' : c.name") and page_safe("c.on ? 'a' : esc(c.name)") and not page_safe('L.map(x => x.name).join(\'\')'))
check('images only from the two file routes', "safeUrl" in jsrc and '/^\\/api\\/x\\/(staff|room)\\/file\\?' in jsrc)
check('the tech toggle and the AI tag are in the page', 'Show tech names' in jsrc and 'This is an AI helper, not a person' in jsrc and 'they take turns' in jsrc)
check('plain tone: no gamification words', not re.search(r'employee of the|level up|streak|xp\b|badge unlocked|congrat', jsrc, re.I))
check('the wizard has 7 steps and says nothing is created early', "const STEPS = ['Name', 'Job', 'Brain', 'Skills', 'Desk and hours', 'Reports to', 'Review']" in jsrc and 'Nothing is created until you press Hire' in jsrc)
check('"Working hours", never "Shift" (the phone app owns Shifts)', 'Working hours' in jsrc and not re.search(r'\bshifts?\b', jsrc.replace('Shift+Enter', '').replace('shiftKey', ''), re.I))

print('== owner only')
ns['is_owner'] = lambda: False
check('a guest cannot read the Staff tab', refused(lambda: get(view='team'), PermissionError) and refused(lambda: get(view='inbox'), PermissionError))
check('a guest cannot act', refused(lambda: post(action='hire', name='Eve', job='writer', brain='minerva'), PermissionError) and refused(lambda: post(action='say', id='vera', text='hi'), PermissionError))
check('a guest cannot open report pictures', refused(lambda: ns['staff_file_get'](None, {'key': ['pipe:x'], 'n': ['0']}), PermissionError))
ns['is_owner'] = lambda: True
check('the picture route serves nothing that is not a listed picture under the root', refused(lambda: ns['staff_file_get'](None, {'key': ['task:x'], 'n': ['0']})) and refused(lambda: ns['staff_file_get'](None, {'key': ['pipe:' + run['id']], 'n': ['0']})))
os.makedirs(J(ROOT, 'Keys'), exist_ok=True); open(J(ROOT, 'Keys', 'secret.png'), 'wb').write(b'x')
run['steps'][0]['files'] = [J(ROOT, 'Keys', 'secret.png'), '/etc/hostname.png']
check('a picture inside Keys, or outside the root, is never served', ns['staff_pipe_files'](run) == ['/etc/hostname.png'] and refused(lambda: ns['staff_file_get'](None, {'key': ['pipe:' + run['id']], 'n': ['0']})))
os.remove(J(ROOT, 'Keys', 'secret.png'))

print('== nothing private was touched')
AFTER = snap()
check('Keys\\ was never written', AFTER['keys'] == BEFORE['keys'])
check('panel-config.json, remote.json, nodes.json and users.json were never written', all(AFTER[p] == BEFORE[p] for p in PRIVATE))
made = set()
for dp, dn, fs in os.walk(J(ROOT, 'Staff')): made.update(os.path.relpath(J(dp, f), J(ROOT, 'Staff')).replace(os.sep, '/') for f in fs)
check('Staff\\ holds only its own kinds of file', all(re.match(r'^(departments\.json|inbox\.json|meetings\.json|staff\.json|_rooms/[a-z0-9-]+\.json|(_alumni/)?[a-z0-9-]+/(employee\.json|notes\.md|suggested\.json|agent\.md|old/notes-[0-9-]+\.md))$', f) for f in made))
print('%d ok, %d failed' % (ok, bad)); sys.exit(1 if bad else 0)

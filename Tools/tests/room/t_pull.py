# t_pull.py - Board Rooms: the playtest doorway, the Eyes seat and the Bug Fix preset (parts\90w_room_pull.py, Dec 4 2026).
# Demo panel parts in a temp folder: every seat is a stand-in, no model, no GPU, no network. The playtest folders are made here.
import os, sys, json, time, glob
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'stack-fixes'))
from lbtest import load
from PIL import Image
ok = bad = 0
def check(name, cond):
    global ok, bad
    if cond: ok += 1
    else: bad += 1; print('FAIL', name)

def prepare(root):
    ct = os.path.join(root, 'Claude-Tasks')
    sh = os.path.join(ct, 'kz99-shots'); os.makedirs(sh)
    for i in range(20): Image.new('RGB', (320, 180), (i * 10, 80, 120)).save(os.path.join(sh, '%02d_%s.jpg' % (i + 1, 'post_office' if i == 6 else 'street')))
    open(os.path.join(sh, 'shots.txt'), 'w').write('07 post office: door glass missing\n')
    vd = os.path.join(ct, 'kz99-video'); os.makedirs(os.path.join(vd, 'video'))
    for i in range(30): Image.new('RGB', (320, 180), (200, i * 8, 40)).save(os.path.join(vd, '%02d_tour.jpg' % i))
    open(os.path.join(vd, 'video', 'bug_report.md'), 'w').write('# Video bug check\n\n- Build: kz99\n| 3:51.3 | long frame (hitch) |\n')
    od = os.path.join(ct, 'out'); os.makedirs(od)
    Image.new('RGB', (64, 64)).save(os.path.join(od, 'job1-unity-room-house.png'))
    hd = os.path.join(root, 'Handoff'); os.makedirs(os.path.join(hd, 'kc-houses'))
    open(os.path.join(hd, 'KC-open-list-dec9.md'), 'w').write('# KC open list\n- [ ] pharmacy in the road\n- [ ] bus stop style\n')
    big = '# KC game: the one open-issues list\nNewest: kz99 built.\n' + ''.join('\n## Section %d\n%s\n' % (i, ('words about section %d. ' % i) * 60) for i in range(12))
    big += '\n## Rooms / props inside\nThe diner door opens into a wall.\n'
    open(os.path.join(hd, 'KC-ISSUES.md'), 'w').write(big)
    open(os.path.join(hd, 'kc-houses', 'notes-houses.md'), 'w').write('house row notes: the code house next to a new house\n')
    open(os.path.join(root, 'Keys', 'secret-plan.md'), 'w').write('never')
    open(os.path.join(hd, 'api_key.txt'), 'w').write('never')

ns = load(prepare=prepare)
ME = ns['OWNER_ID']          # Dec 4 (modular-core): the owner's id comes from the install, not the code
ROOT = ns['_ROOT']; C = ns['CFG']
C['room_pull_shots'] = [os.path.join(ROOT, 'Claude-Tasks')]
C['room_pull_notes'] = [os.path.join(ROOT, 'Handoff')]
ns['ROOM_W']['mock_delay'] = 0.01
ns['is_owner'] = lambda: True
ns['user_may_pay'] = lambda uid=None: True
post = lambda **b: ns['room_api_post'](None, b)
def idle(rid, t=20):
    end = time.time() + t
    while time.time() < end:
        R = ns['room_get'](rid)
        if not R['busy'] and not R['waiting'] and ns['ROOM_Q'].empty():
            time.sleep(0.15)
            if not R['busy'] and not R['waiting'] and ns['ROOM_Q'].empty(): return True
        time.sleep(0.02)
    return False
def lines(rid, since=0): return [x for x in ns['room_get'](rid)['lines'] if x['id'] > since]
def mark(rid): L = ns['room_get'](rid)['lines']; return L[-1]['id'] if L else 0
def docs(rid, since=0): return [x for x in lines(rid, since) if x.get('doc')]
def say(rid, text):
    m = mark(rid); post(action='say', room=rid, text=text); check('room went idle after: ' + text[:40], idle(rid)); return m

print('== the commands')
cm = ns['room_pull_cmds']
check('a command alone on a line', cm('look:\nPULL SHOTS kz45k post office\nthanks') == [('PULL', 'SHOTS kz45k post office')])
check('bullets, backticks and bold around it are fine', cm('- `PULL NOTES kc`\n**LIST SHOTS**') == [('PULL', 'NOTES kc'), ('LIST', 'SHOTS')])
check('NOTE = NOTES, VIDEOS = VIDEO', cm('PULL NOTE kc\nLIST VIDEOS') == [('PULL', 'NOTES kc'), ('LIST', 'VIDEO')])
check('lower case prose does not count', cm('we should pull shots from kz45 later') == [] and cm('I will PULL SHOTS later') == [])
check('at most 3 per answer, no repeats', len(cm('PULL SHOTS a\nPULL SHOTS a\nPULL SHOTS b\nPULL SHOTS c\nPULL SHOTS d')) == 3)
check('a file with a section', cm('PULL FILE C:\\LocalAI\\Handoff\\KC-ISSUES.md #rooms props') == [('PULL', 'FILE C:\\LocalAI\\Handoff\\KC-ISSUES.md #rooms props')])

print('== the Eyes seat')
check('Eyes is a seat, third in the list', ns['ROOM_ORDER'][:3] == ('minerva', 'thoth', 'eyes'))
check('@eyes, @thin and @vision are Eyes', ns['room_mentions']('@eyes @thin @vision look')[0] == ['eyes'])
check('Eyes is free', not ns['room_paid']('eyes'))
st = {s['id']: s for s in ns['room_view'](ns['room_get']('p0'))['seats']}
check('Eyes shows on the page', 'eyes' in st and st['eyes']['name'] == 'Eyes')
ns['DEMO'] = False
check('real mode, no Neuron online: Eyes is off with a reason', ns['room_eyes_state']()[0] is False and 'THIN-LAPTOP' in ns['room_eyes_state']()[1])
ns['DEMO'] = True

print('== LIST and PULL SHOTS (his own message)')
post(action='seats', room='p1', checked=['minerva', 'eyes'])
m = say('p1', 'LIST SHOTS')
d = docs('p1', m)
check('LIST SHOTS lists the sets', d and 'kz99' in d[0]['text'] and 'job1' in d[0]['text'] and '20 pictures' in d[0]['text'])
check('the doorway line comes before Minerva answers', [x['from'] for x in lines('p1', m)][:3] == [ME, 'room', 'minerva'])
m = say('p1', 'PULL SHOTS kz99')
d = [x for x in docs('p1', m) if x.get('files')]
att = os.path.join(ROOT, 'Chats', 'rooms', 'attachments', 'p1')
check('a contact sheet was made and copied into the room', d and len(d[0]['files']) == 1 and os.path.isfile(os.path.join(att, d[0]['files'][0])))
if d:
    im = Image.open(os.path.join(att, d[0]['files'][0]))
    check('the sheet is a 4 x 4 grid', im.size == (4 * 384, 4 * 216))
    check('the line numbers the shots as in the set and brings shots.txt', '#1 01_street' in d[0]['text'] and '#20 20_street' in d[0]['text'] and 'door glass missing' in d[0]['text'])
check('the picture got a description line', any(x.get('pic') for x in lines('p1', m)))
check('the playtest folder was not touched', len(glob.glob(os.path.join(ROOT, 'Claude-Tasks', 'kz99-shots', '*.jpg'))) == 20)
m = say('p1', 'PULL SHOTS kz99 post office')
d = [x for x in docs('p1', m) if x.get('files')]
check('a word: the sheet + that shot at full size', d and len(d[0]['files']) == 2 and '07_post_office' in d[0]['text'])
m = say('p1', 'PULL SHOT kz99 3')
d = [x for x in docs('p1', m) if x.get('files')]
check('PULL SHOT <set> <number>: that one shot', d and len(d[0]['files']) == 1 and '03_street' in d[0]['text'])
m = say('p1', 'PULL SHOTS nosuchset')
check('an unknown set says so, for the seats too', any('no shot set' in x['text'] and x.get('doc') for x in lines('p1', m)))
m = say('p1', 'PULL SHOTS job1')
check('the Unity test room shots (out\\<job>-unity-*) are a set', any(x.get('files') and 'job1' in x['text'] for x in lines('p1', m)))
R = ns['room_get']('p1')
check('pulled pictures are room pictures (agy / claude get the folder)', len(ns['room_pics'](R)) >= 3)
pr = ns['room_eyes_prompt'](R)
imgs = [c for c in pr[1]['content'] if c.get('type') == 'image_url']
check('Eyes gets the newest 4 pictures, each named', len(imgs) == 4 and sum(1 for c in pr[1]['content'] if c.get('type') == 'text' and c['text'].startswith('Picture ')) == 4)

print('== video')
m = say('p1', 'LIST VIDEO')
check('LIST VIDEO lists the tours', any('kz99 (video)' in x['text'] for x in docs('p1', m)))
m = say('p1', 'PULL VIDEO kz99')
d = docs('p1', m)
check('PULL VIDEO: a sheet across the tour', any(x.get('files') and 'spread across the kz99 video tour' in x['text'] for x in d))
check('... and its bug_report.md comes along', any(x['doc'].endswith('bug_report.md') and 'long frame' in x['text'] for x in d))
m = say('p1', 'PULL VIDEO kz99')
check('the same bug report is not pulled twice', not any(x['doc'].endswith('bug_report.md') for x in docs('p1', m)))
m = say('p1', 'PULL VIDEO kz99 3:51')
check('a time without full.mp4: it says so', any('has no full.mp4' in x['text'] for x in lines('p1', m)))
check('times are read right', ns['_pull_secs']('3:51.3') == 231.3 and ns['_pull_secs']('1:02:03') == 3723 and ns['_pull_secs']('45') == 45)

print('== notes and files')
m = say('p1', 'LIST NOTES kc')
d = docs('p1', m)
check('LIST NOTES kc lists the KC files with sizes', d and 'KC-open-list-dec9.md' in d[0]['text'] and 'KC-ISSUES.md' in d[0]['text'] and 'tok' in d[0]['text'])
m = say('p1', 'PULL NOTES KC-open-list')
d = docs('p1', m)
check('PULL NOTES: the whole file', d and 'pharmacy in the road' in d[0]['text'] and d[0]['doc'].endswith('KC-open-list-dec9.md'))
m = say('p1', 'PULL NOTES house row')
check('PULL NOTES finds words inside a file too', any('code house' in x['text'] for x in docs('p1', m)))
iss = os.path.join(ROOT, 'Handoff', 'KC-ISSUES.md')
m = say('p1', 'PULL FILE ' + iss)
d = docs('p1', m)
check('a big file: its top part, then the sections after the cut', d and 'Newest: kz99' in d[0]['text'] and 'more characters' in d[0]['text'] and 'Rooms / props inside' in d[0]['text']
      and len(d[0]['text']) < ns['PULL_DOC_MAX'] + 2000)
m = say('p1', 'PULL FILE %s #rooms props' % iss)
d = docs('p1', m)
check('one section of it', d and 'diner door opens into a wall' in d[0]['text'] and 'Section 3' not in d[0]['text'])
m = say('p1', 'PULL FILE ' + os.path.join(ROOT, 'Keys', 'secret-plan.md'))
check('the Keys folder is refused', any('private' in x['text'] for x in lines('p1', m)) and not any('never' == x['text'][-5:] for x in lines('p1', m)))
m = say('p1', 'PULL FILE ' + os.path.join(ROOT, 'Handoff', 'api_key.txt'))
check('a key-named file is refused', any('private' in x['text'] for x in lines('p1', m)))
m = say('p1', 'PULL FILE ' + os.path.join(ROOT, 'Panel', 'panel-config.json'))
check('panel-config.json is refused', any(('private' in x['text'] or 'no such file' in x['text']) for x in lines('p1', m)))

print('== what the seats are told')
R = ns['room_get']('p1')
pm = ns['room_prompt'](R, 'minerva')[0]['content']
check('every seat is told the doorway', 'PULL SHOTS <set or newest>' in pm and 'PULL FILE <full path>' in pm)
check('and that Eyes describes pictures (Eyes is ticked)', 'tag @eyes' in pm)
talk = ns['room_prompt'](R, 'minerva')[1]['content']
check('pulled files reach Minerva in full', 'diner door opens into a wall' in talk)
gt = ns['room_prompt'](R, 'groq')[1]['content']
check('an online seat gets them too, shorter', 'diner door' in gt)
C['room_pull_share'] = False
gt = ns['room_prompt'](R, 'groq')[1]['content']
check('room_pull_share off: online seats do not get pulled notes', 'diner door' not in gt and 'pharmacy' not in gt)
C['room_pull_share'] = True
check('the small prompt has no doorway', 'PULL SHOTS' not in ns['room_prompt'](R, 'groq', small=True)[0]['content'])

print('== a seat pulls by itself, then looks')
post(action='seats', room='p2', checked=['minerva'])
post(action='cap', room='p2', cap=3)
m = say('p2', 'pull test')
L = lines('p2', m)
fr = [x['from'] for x in L if x['from'] != 'room' or x.get('doc')]
check('Minerva pulled, the room fetched, Minerva looked again', fr[:2] == [ME, 'minerva'] and 'minerva' in fr[2:] and any(x.get('doc') for x in L))
mi = [i for i, x in enumerate(L) if x['from'] == 'minerva']
check('her second turn comes after the pulled lines', len(mi) == 2 and any(x.get('doc') for x in L[mi[0]:mi[1]]))
check('it counted as one AI-to-AI turn', ns['room_get']('p2')['hops'] == 1)
post(action='cap', room='p2', cap=0)
m = say('p2', 'pull test again')
L = lines('p2', m)
check('cap 0: it still fetches, but no second turn', len([x for x in L if x['from'] == 'minerva']) == 1 and any(x.get('doc') for x in L)
      and any('does not get a turn' in x['text'] for x in L))

print('== the Bug Fix preset')
v = post(action='new', new='Bug Fix', preset='bugfix')
check('Bug Fix is offered and sets up Minerva, Eyes and Agy Opus', 'bugfix' in [p['id'] for p in v['presets']] and set(s['id'] for s in v['seats'] if s['checked']) == {'minerva', 'eyes', 'agy-opus'})
R = ns['room_get'](v['room'])
check('it has auto notes', R['auto_notes'] == ['KC-open-list', 'KC-ISSUES', 'bug_report'])
m = say(v['room'], 'what is still open?')
d = docs(v['room'], m)
check('his first message brings the newest open list, issues and bug report', {os.path.basename(x['doc']) for x in d} >= {'KC-open-list-dec9.md', 'KC-ISSUES.md', 'bug_report.md'})
m = say(v['room'], 'and the bus stop?')
check('not again while they did not change', not docs(v['room'], m))
time.sleep(1.1)
p = os.path.join(ROOT, 'Handoff', 'KC-open-list-dec9.md'); open(p, 'a').write('- [x] pharmacy fixed\n'); os.utime(p, None)
ns['PULL_CACHE']['notes'] = (0, [])
m = say(v['room'], 'anything new?')
d = docs(v['room'], m)
check('a changed file comes again', len(d) == 1 and 'pharmacy fixed' in d[0]['text'])
ns['ROOMS'].clear()
check('auto notes are saved with the room', ns['room_get'](v['room'])['auto_notes'] == ['KC-open-list', 'KC-ISSUES', 'bug_report'])
check('after a reload it still knows what it has', not ns['room_auto_notes'](ns['room_get'](v['room'])))

print('%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)

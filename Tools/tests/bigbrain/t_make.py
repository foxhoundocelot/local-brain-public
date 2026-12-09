# t_make.py - the big brain's make / make_status tools (Tools\BigBrain\skills_mcp.py) with a fake Studio: no PC is used.
import json, os, sys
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
sent = []; jobs = {}
def fake_panel(path, body, timeout=60):
    sent.append((path, body)); jobs['j1'] = {'id': 'j1', 'kind': body['kind'], 'status': 'waiting'}
    return {'id': 'j1', 'message': 'queued.'}
s.panel = fake_panel
s.studio_job = lambda jid: jobs.get(jid)
s.time.sleep = lambda x: jobs['j1'].update(status='done', node='AM5 media PC', secs=200, url='/api/made?f=Picture/x.png')
r = s.t_make({'kind': 'picture', 'prompt': 'a red fox'})
check('picture goes to Studio', sent[-1] == ('/api/studio', {'action': 'add', 'kind': 'picture', 'prompt': 'a red fox', 'opts': {}}), sent)
check('picture comes back as an image', '![picture](/lb/made?f=Picture/x.png)' in r and 'AM5' in r, r)
s.t_make({'kind': 'music', 'prompt': 'lofi chill piano', 'bpm': 80, 'lyrics': '', 'voice': 'x'})
check('music options passed, others dropped', sent[-1][1]['opts'] == {'bpm': 80}, sent[-1])
check('music comes back as a link', '[Play / download the music]' in s.job_text(jobs['j1'], 'j1'))
check('unknown kind refused', raises(s.t_make, {'kind': 'hologram', 'prompt': 'x y z'}) is not None)
check('empty prompt refused', raises(s.t_make, {'kind': 'picture', 'prompt': ' '}) is not None)
check('still running gives an id', 'make_status id=j9' in s.job_text({'status': 'running', 'kind': 'video', 'node': 'MSI GE76'}, 'j9'))
check('failed says why', 'out of memory' in s.job_text({'status': 'failed', 'kind': 'video', 'note': 'out of memory'}, 'j9'))
check('missing job', 'No job' in s.job_text(None, 'zz'))
s.KOKORO_PY = r'C:\nope\python.exe'
check('voice without the station', 'voice station' in str(raises(s.t_make, {'kind': 'voice', 'prompt': 'hello there'})))
print('\n%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)

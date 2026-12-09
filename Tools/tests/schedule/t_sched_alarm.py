"""One-off alarms on the hub calendar (Dec 8): kind "alarm" rings on the status panel at its own time.
Runs Panel\parts\94c_schedule.py alone with stubs and a temp schedule folder. python t_sched_alarm.py"""
import json, os, sys, tempfile, time, datetime as dt
HERE = os.path.dirname(os.path.abspath(__file__)); PART = os.path.join(HERE, '..', '..', '..', 'Panel', 'parts', '94c_schedule.py')
tmp = tempfile.mkdtemp()
def load_json(p, d):
    try: return json.load(open(p, encoding='utf-8'))
    except Exception: return d
def save_json(p, d): json.dump(d, open(p, 'w', encoding='utf-8'))
ns = {'J': os.path.join, 'PANEL_DIR': tmp, 'load_json': load_json, 'save_json': save_json, 'plog': lambda *a: None,
      'phone_op': lambda did, op, a: {'error': 'prev'}, 'panel_poll': lambda did, a: {}, 'PHONE_CHANGES': (),
      'vision_ask': None, 'vision_files': lambda: [], 'phone_count': lambda d: 1}
exec(compile(open(PART, encoding='utf-8').read(), PART, 'exec'), ns)
fails = 0
def ok(c, m):
    global fails
    print(('PASS ' if c else 'FAIL ') + m); fails += 0 if c else 1
at = dt.datetime.now() + dt.timedelta(hours=3); at = at.replace(second=0, microsecond=0)
r = ns['phone_op']('d', 'sched_add', {'kind': 'alarm', 'date': at.date().isoformat(), 'start': at.strftime('%H:%M'), 'night': True})
ok(r.get('message') == 'Added.', 'adds an alarm')
ok(ns['phone_op']('d', 'sched_add', {'kind': 'alarm', 'date': at.date().isoformat()}).get('error'), 'an alarm needs a time')
p = ns['panel_poll']('d', {})['sched']; sl = p['sleep']
ok(sl and sl['kind'] == 'alarm' and sl['wake_ms'] == int(at.timestamp()) * 1000, 'the next wake alarm is the one-off alarm')
ok(sl['alarm'] is True and sl['id'].startswith('al-'), 'it rings (alarm on) with its own id')
night = True
ok(abs(sl['bed_ms'] / 1000 - time.time()) < 5, 'a sleep alarm: night starts when it was set')
ok(p['label'] == 'Alarm', 'the panel says "Alarm at HH:MM", not "Work at"')
ok(any(s['kind'] == 'alarm' and s['title'] == 'Alarm' for s in p['shifts']), 'it shows in the calendar as "Alarm"')
ok(p['asleep'] is night, 'night mode until it rings only for a sleep alarm')
d = ns['sched_data'](); [a.update(night=not night) for a in d['shifts'] if a['kind'] == 'alarm']; ns['sched_store'](d)
ok(ns['sched_asleep']() is (not night), 'the other case too')
# a work shift whose wake is earlier wins; the alarm comes after it
d = ns['sched_data'](); w = at - dt.timedelta(hours=1)
d['shifts'].append({'id': 'w1', 'kind': 'work', 'date': w.date().isoformat(), 'start': (w + dt.timedelta(minutes=90)).strftime('%H:%M')}); ns['sched_store'](d)
ok(ns['sched_sleep']().get('kind') is None, 'an earlier shift wake comes first')
ok([x.get('kind') for x in ns['sched_windows'](3)][-1] == 'alarm', 'windows sorted by wake time')
aid = [s['id'] for s in ns['sched_upcoming'](8) if s['kind'] == 'alarm'][0]
ns['phone_op']('d', 'sched_del', {'id': aid})
ok(not any(x.get('kind') == 'alarm' for x in ns['sched_windows'](3)), 'deleting the alarm removes it')
past = dt.datetime.now() - dt.timedelta(minutes=5)
ok('passed' in ns['phone_op']('d', 'sched_add', {'kind': 'alarm', 'date': past.date().isoformat(), 'start': past.strftime('%H:%M')}).get('error', ''), 'a time already past is refused')
d = ns['sched_data'](); d['shifts'] = []; ns['sched_store'](d)
day = dt.datetime.now() + dt.timedelta(hours=2)
ns['phone_op']('d', 'sched_add', {'kind': 'alarm', 'date': day.date().isoformat(), 'start': day.strftime('%H:%M'), 'night': False})
sl = ns['sched_sleep'](); ok(not ns['sched_asleep']() and sl['bed_ms'] < time.time() * 1000 - 3000 * 1000, 'a daytime alarm: no night mode, its bedtime is already past (no bedtime voice)')
d = ns['sched_data'](); d['cfg']['alarm'] = False; ns['sched_store'](d)
ok(ns['sched_sleep']()['alarm'] is True, 'a one-off alarm rings even with shift alarms off')
now = time.time(); d = ns['sched_data'](); d['shifts'] = []
for k, mins in (('a', -8), ('b', -2)):
    tt = time.localtime(now + mins * 60); d['shifts'].append({'id': k, 'kind': 'alarm', 'date': time.strftime('%Y-%m-%d', tt), 'start': time.strftime('%H:%M', tt), 'title': 'Alarm'})
ns['sched_store'](d)
ok(ns['sched_sleep']()['id'] == 'al-b', 'back to back: the newly due alarm wins over one that rang minutes ago')
print('%d failed' % fails); sys.exit(1 if fails else 0)

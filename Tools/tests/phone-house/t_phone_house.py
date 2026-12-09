# t_phone_house.py - phone app 2.7.5 "Watch the hub" (Nov 30). Hub: phone op "house" (parts\89zzzzzzz_house.py) on the real panel
# code; phone: app.html's script parses, the screen calls the bridge, the manifest declares the job, WatchJob.java has the rules.
# Run: python Tools\tests\phone-house\t_phone_house.py
import os, sys, re, subprocess, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.normpath(os.path.join(HERE, '..', '..', '..'))
SRC = os.path.join(WT, 'Android', 'src')
sys.path.insert(0, os.path.join(WT, 'Tools', 'tests', 'stack-fixes'))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra and not cond else ''))

ns = load()
LOG = []; _pl = ns['plog']; ns['plog'] = lambda m: (LOG.append(m), _pl(m))
ns['phone_data'] = lambda: {'devices': {'d1': {'name': 'S20 phone'}}}
op = ns['phone_op']
r = op('d1', 'house', {'watch': {'on': True, 'charging': True, 'away': True, 'every_s': 900,
                                 'outages': [{'from': '2026-11-30 02:10', 'to': '2026-11-30 02:40', 'what': 'panel'}]}})
ok('op house: ack for the outage, health back', r.get('ok') and r['ack'] == ['2026-11-30 02:10'] and 'services' in r['health'], r)
st = ns['house_state']()
ph = [x for x in st['runners'] if x['kind'] == 'phone']
ok('the phone shows on the House runners card by its name, away + charging', ph and ph[0]['name'] == 'S20 phone' and ph[0]['away'] and ph[0]['charging'], ph)
ok('the outage is logged once', sum('S20 phone saw the hub down' in m for m in LOG) == 1 and len(st['outages']) == 1)
op('d1', 'house', {'watch': {'on': True, 'outages': [{'from': '2026-11-30 02:10', 'to': '2026-11-30 02:40', 'what': 'panel'}]}})
ok('sent again: not logged again', sum('S20 phone saw the hub down' in m for m in LOG) == 1)
r = op('d1', 'house', {'watch': {'on': False}})
ok('switched off on the phone: off on the hub too, logged', r.get('ok') and not [x for x in ns['house_state']()['runners'] if x['kind'] == 'phone' and x['on']] and any('switched off (phone)' in m for m in LOG))
ok('"house" is not a change op (a look-only phone away may report)', 'house' not in ns['PHONE_CHANGES'])
r = op('d1', 'glia', {})
ok('other ops still pass through (glia)', isinstance(r, dict) and 'jobs' in r, r)

# ---- the phone side (no phone here: source checks + the script parses)
html = open(os.path.join(SRC, 'assets', 'app.html'), encoding='utf-8').read()
js = '\n'.join(re.findall(r'<script>(.*?)</script>', html, re.S))
f = tempfile.NamedTemporaryFile('w', suffix='.js', delete=False, encoding='utf-8'); f.write(js); f.close()
p = subprocess.run(['node', '--check', f.name], capture_output=True, text=True)
ok('app.html script parses (node --check)', p.returncode == 0, p.stderr[-400:])
ok('Settings has the Watch the hub card, drawn with the others', 'id="watchCard"' in html and 'drawLimits(); drawWatch();' in html)
ok('the screen uses the bridge (state / set / ack) and sends op house', all(k in html for k in ('LB.watchState', 'LB.watchSet(', 'LB.watchAck(', "req('house'")))
man = open(os.path.join(SRC, 'AndroidManifest.xml'), encoding='utf-8').read()
ok('manifest: 2.7.5 / code 16 or later, job service with BIND_JOB_SERVICE, boot permission', int((re.search(r'versionCode="(\d+)"', man) or [0, 0])[1]) >= 16
   and 'WatchJob' in man and 'BIND_JOB_SERVICE' in man and 'RECEIVE_BOOT_COMPLETED' in man)
wj = open(os.path.join(SRC, 'java', 'com', 'exampleuser', 'localbrain', 'WatchJob.java'), encoding='utf-8').read()
ok('job: every 15 min, only while charging, any network, survives reboot', all(k in wj for k in ('setPeriodic(15 * 60 * 1000L)', 'setRequiresCharging(true)', 'NETWORK_TYPE_ANY', 'setPersisted(true)')))
ok('job: no working phone network = not counted; down after 2 misses', 'NET_CAPABILITY_VALIDATED' in wj and 'm >= 2 && downSince == 0' in wj)
ok('job: only a TCP connect to the phone door (no key, nothing sent)', 'new Socket()' in wj and 'signChip' not in wj and 'getOutputStream' not in wj)
ok('job: quiet hours hold notices, one notice after', 'quietNow(c)' in wj and 'releaseHeld' in wj and 'still down' in wj)
mb = open(os.path.join(SRC, 'java', 'com', 'exampleuser', 'localbrain', 'MainActivity.java'), encoding='utf-8').read()
ok('bridge: watchState / watchSet (asks for notice permission on Android 13+) / watchAck', all(k in mb for k in ('public String watchState()', 'public void watchSet(boolean on)', 'public void watchAck(String json)', 'POST_NOTIFICATIONS"}, 8')))

print('\n%d of %d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)

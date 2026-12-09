# Nov 25: the panel start logged "refused to save 0 cards over the 164 in made_cards.json", "refused to save 161 over the 163"
# and "made_cards.json was missing - restored 164 cards" every time - it looked like the start-up wiped the card list. Those
# lines came from the start-up self-test working on its scratch copy (Cards\pipeline\_selftest\made_cards.json).
# This test runs what the start does (self-test + a load of the real list, at the same time) on a temp copy of the real
# layout and checks: the real made_cards.json is byte-for-byte untouched, no backup appears or vanishes in the real Old
# folder, the self-test passes, and no log line can be read as an event on the real list.
# Old code: FAIL on the log check (the scratch lines said "Cards: refused to save 0 cards over the 164 in made_cards.json").
# Run: python Tools\tests\cards\t_cards_restart.py   (LB_WT = the worktree to test; default: this file's own tree)
import os, sys, json, time, threading
HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.environ.get('LB_WT', os.path.abspath(os.path.join(HERE, '..', '..', '..')))
sys.path.insert(0, os.path.join(WT, 'Tools', 'tests', 'stack-fixes'))
import lbtest
lbtest.PANEL = os.path.join(WT, 'Panel')
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
J = os.path.join
ns = lbtest.load()
real = ns['MAKER_FILE']; old = J(os.path.dirname(real), 'Old')
os.makedirs(old, exist_ok=True)
with open(real, 'w', encoding='utf-8') as f:
    json.dump({'cards': [{'id': 'C%03d' % i, 'name': 'Card %d' % i, 'state': 'kept'} for i in range(164)]}, f, indent=1)
open(J(old, 'made_cards.backup-2026-11-20-1715.json'), 'w').write(open(real).read())
raw0, mt0, old0 = open(real, 'rb').read(), os.path.getmtime(real), sorted(os.listdir(old))
LOG = []; ns['plog'] = lambda m: LOG.append(m)

# what maker_loop does at start: self-test in a thread + load the real list
th = threading.Thread(target=ns['maker_selftest']); th.start()
n = len(ns['maker_load']()['cards'])
th.join(60)
ok('start: load sees 164 cards', n == 164, n)
st = [m for m in LOG if 'self-test passed' in m or 'self-test FAILED' in m]
ok('self-test passed', st and 'passed' in st[-1], st)
ok('real made_cards.json untouched (bytes and time)', open(real, 'rb').read() == raw0 and os.path.getmtime(real) == mt0)
ok('real Old folder: no backup added or removed', sorted(os.listdir(old)) == old0, sorted(set(os.listdir(old)) ^ set(old0)))
ok('scratch folder cleaned up', not os.path.exists(J(os.path.dirname(real), '_selftest')))
bad = [m for m in LOG if m.startswith('Cards: ') and ('refused to save' in m or 'was missing' in m)]
ok('no log line reads as a refused save / missing file on the real list', not bad, bad)
lab = [m for m in LOG if m.startswith('Cards self-test (scratch copy')]
ok('the self-test\'s refused / restored lines are labelled scratch copy', len(lab) >= 3, len(lab))
ok('the self-test says it is starting on a scratch copy', any('self-test starting on a scratch copy' in m for m in LOG))

# the real list still gets the real messages
LOG.clear()
try: ns['maker_save']({'cards': []}); ok('real list: empty save refused', False)
except RuntimeError: ok('real list: empty save refused, logged as the real list', any(m.startswith('Cards: refused to save 0 cards over the 164') for m in LOG), LOG)
os.remove(real); LOG.clear()
d = ns['maker_load']()
ok('real list: missing file restored and logged as the real list', len(d['cards']) == 164 and any(m.startswith('Cards: made_cards.json was missing') for m in LOG), LOG)

print('%d/%d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)

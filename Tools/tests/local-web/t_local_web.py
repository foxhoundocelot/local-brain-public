# t_local_web.py - Nov 30 (local-web branch). Tests the "Local web" search source (kiwix-serve over the .zim reference sets)
# in Panel/parts/40_chat_workspaces_library.py and the online lock in 89f_models.py, without the panel.
# Needs kiwix-serve running (Tools\Kiwix\Kiwix-Server-Start.bat) with the NHS medicines .zim; the internet engines are stubbed,
# nothing leaves the PC.   python Tools\tests\local-web\t_local_web.py [kiwix url, default http://127.0.0.1:8194]
import os, re, sys, threading, time, urllib.request, urllib.parse, urllib.error
HERE = os.path.dirname(os.path.abspath(__file__))
PARTS = os.path.join(HERE, '..', '..', '..', 'Panel', 'parts')
KIWIX = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8194'
ok = bad = 0
def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1; print('  ok   ' + name)
    else: bad += 1; print('  FAIL ' + name + ('  (' + str(extra)[:300] + ')' if extra else ''))
def raises(fn, *a):
    try: fn(*a); return None
    except Exception as e: return e

src40 = open(os.path.join(PARTS, '40_chat_workspaces_library.py'), encoding='utf-8').read()
web = src40[src40.index('# ----------------------------------------------------------------------------- web search for any chat model'):
            src40.index('# ----------------------------------------------------------------------------- Library: your documents')]
lib = '\n'.join(l for l in src40.split('\n') if re.match(r'(_WORD|LIB_STOP|def lib_words)\b', l))
src89 = open(os.path.join(PARTS, '89f_models.py'), encoding='utf-8').read()
lock = src89[src89.index('_internet_search_before_f7 = internet_search'):]
lock = lock[:lock.index('return _internet_search_before_f7(q, n)') + len('return _internet_search_before_f7(q, n)')]

CFG = {'online': True, 'local_web_url': KIWIX}
SITE = {'lock': False}
NET = []
LOG = []
G = {'__name__': 'lw', 're': re, 'time': time, 'threading': threading, 'urllib': urllib, 'json': __import__('json'), 'CFG': CFG,
     'plog': LOG.append, 'usage_add': lambda *a, **k: None, 'online_now': lambda: bool(CFG.get('online')),
     'site': lambda k, d=None: SITE.get(k, d)}
exec(compile(lib + '\n' + web, '40-web', 'exec'), G)
def fake_internet(q, n=6):
    NET.append(q); return [{'title': 'Net ' + q, 'url': 'https://example.com/x', 'snippet': q}], 'DuckDuckGo'
G['internet_search'] = fake_internet
G['may_go_online'] = lambda what: (_ for _ in ()).throw(RuntimeError('Local only is on: %s is blocked.' % what)) if SITE['lock'] else True
exec(compile(lock, '89f-lock', 'exec'), G)
ws, lws = G['web_search'], G['local_web_search']

print('== kiwix-serve answers')
try: urllib.request.urlopen(KIWIX + '/catalog/v2/entries?count=1', timeout=5).read(); up = True
except Exception as e: up = False
check('kiwix-serve is running at ' + KIWIX, up, 'start Tools\\Kiwix\\Kiwix-Server-Start.bat')

print('== reference question goes to the local web first')
res, eng = ws('ibuprofen side effects')
check('source is the local web', eng == 'Local web (Kiwix)', eng)
check('NHS ibuprofen pages found', any('ibuprofen' in r['title'].lower() and 'nhs' in r['url'] for r in res), [r['url'] for r in res])
check('same shape as web results (title/url/snippet)', res and all(r['title'] and r['url'].startswith(KIWIX + '/content/') and r['snippet'] for r in res), res[:1])
check('the internet was not asked', NET == [], NET)
check('snippets keep the text after the bold words', any('paracetamol' in r['snippet'].lower() for r in res), [r['snippet'][:80] for r in res])
check('several NHS pages, not just one', len(res) >= 4, len(res))
if res:
    page = G['web_page_text'](res[0]['url'])
    check('the panel can read the page (web_page_text)', 'ibuprofen' in page.lower() and 'side effect' in page.lower(), page[:200])

print('== Offline mode and the online lock')
CFG['online'] = False
res, eng = ws('ibuprofen side effects')
check('Offline mode: local web still answers', eng == 'Local web (Kiwix)' and res, eng)
CFG['online'] = True; SITE['lock'] = True
res, eng = ws('ibuprofen side effects')
check('lock on: local web still answers', eng == 'Local web (Kiwix)' and res, eng)
NET.clear()
res, eng = ws('ibuprofen price today')
check('lock on, current question: falls back to the local web', eng == 'Local web (Kiwix)' and res, (eng, NET))
e = raises(ws, 'zzqxv flurbington')
check('lock on, nothing local: the lock message comes through', e and 'Local only' in str(e), e)
SITE['lock'] = False

print('== current things go to the internet first')
NET.clear()
res, eng = ws('ibuprofen price today')
check('news/price question: internet first', eng == 'DuckDuckGo' and NET == ['ibuprofen price today'], (eng, NET))
NET.clear()
res, eng = ws('zzqxv flurbington')
check('nothing local: the internet answers', eng == 'DuckDuckGo' and NET, (eng, NET))
check('nonsense finds nothing local', lws('zzqxv flurbington') == [])

print('== kiwix not running / switched off')
CFG['local_web_url'] = 'http://127.0.0.1:1'
t = time.time(); r = lws('ibuprofen side effects')
check('not running: no results, no error, quick', r == [] and time.time() - t < 7, time.time() - t)
CFG['online'] = False
check('not running + Offline: ([], "")', ws('ibuprofen side effects') == ([], ''))
G['_LW']['down_until'] = 0
CFG['local_web_url'] = 'off'
check('"off" turns it off', G['local_web_url']() == '' and lws('ibuprofen') == [])
CFG['local_web_url'] = ''
check('default url is http://127.0.0.1:8194', G['local_web_url']() == 'http://127.0.0.1:8194')
CFG['local_web_url'] = KIWIX; CFG['online'] = True

print('== web_context end to end (Offline, real pages)')
CFG['online'] = False
ctx, hits = G['web_context']('ibuprofen side effects')
check('context built from NHS pages', 'Local web (Kiwix)' in ctx and 'ibuprofen' in ctx.lower() and len(hits) >= 2, ctx[:300])
check('pages were read (not only snippets)', sum(1 for h in hits[:4] if h.get('text') and not h.get('error')) >= 2, [h.get('error') for h in hits])

print('\n%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)

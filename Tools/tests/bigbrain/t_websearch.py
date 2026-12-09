# t_websearch.py - the big brain's smarter web search (Tools\BigBrain\skills_mcp.py), with fake engines: no internet used.
import json, os, sys, tempfile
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
print('== exact names')
check('llama.cpp quoted', s.tidy_query('llama.cpp releases') == '"llama.cpp" releases', s.tidy_query('llama.cpp releases'))
check('c++ and node.js quoted', s.tidy_query('c++ node.js') == '"c++" "node.js"')
check('site: and urls left alone', s.tidy_query('site:github.com https://a.b x') == 'site:github.com https://a.b x')
check('own quotes kept', s.tidy_query('"exact" llama.cpp') == '"exact" llama.cpp')
print('== tidy results')
res = [{'url': 'https://www.github.com/a/b/?utm_source=x'}, {'url': 'https://github.com/a/b'}, {'url': 'https://pinterest.com/p'},
       {'url': 'https://www.bing.com/ck/a?!&amp;u=a1aHR0cHM6Ly9sbGFtYS5hcHAv&amp;ntb=1'}, {'url': 'javascript:x'}, {'url': 'https://c.d/1'}]
c = s.clean(res, 10)
check('duplicates and tracking dropped', [x['url'] for x in c] == ['https://www.github.com/a/b/?utm_source=x', 'https://llama.app/', 'https://c.d/1'], c)
check('count respected', len(s.clean(res, 2)) == 2)
print('== engine order and switches')
calls = []
s.SITE_JSON = os.path.join(tempfile.mkdtemp(), 'site.json')
s.PANEL = 'http://127.0.0.1:1'                                   # nothing listens: panel "down"
s.searx = lambda q, n, news=False: calls.append(('searx', q, news)) or [{'title': 'T', 'url': 'https://e.com/x', 'snippet': 'S'}]
r = s.t_web_search({'query': 'llama.cpp', 'where': 'github'})
check('SearXNG first, github narrows', 'SearXNG' in r and calls[-1] == ('searx', '"llama.cpp" site:github.com', False), (r[:80], calls))
s.t_web_search({'query': 'chips', 'where': 'news'})
check('news uses the news category', calls[-1][2] is True)
n = len(calls); r2 = s.t_web_search({'query': 'llama.cpp', 'where': 'github'})
check('second ask comes from the cache', len(calls) == n and 'min ago' in r2)
s.SEARCH_CACHE.clear()
s.searx = lambda *a, **k: (_ for _ in ()).throw(OSError('down'))
s.panel = lambda path, body, timeout=60: {'results': [{'title': 'B', 'url': 'https://brave.example/1'}], 'engine': 'Brave Search'}
check('falls back to Local-Brain search', 'Brave Search' in s.t_web_search({'query': 'x'}))
json.dump({'lock': True}, open(s.SITE_JSON, 'w'))
check('Local only blocks it', 'Local only' in str(raises(s.t_web_search, {'query': 'y'})))
json.dump({}, open(s.SITE_JSON, 'w'))
import urllib.request, io
real = urllib.request.urlopen
class R(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): pass
urllib.request.urlopen = lambda url, timeout=10: R(json.dumps({'online': False}).encode())
check('Offline mode blocks it', 'Offline' in str(raises(s.t_web_search, {'query': 'z'})))
urllib.request.urlopen = real
print('\n%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)

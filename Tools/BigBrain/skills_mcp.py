# skills_mcp.py - gives a local model (the gpt-oss-120b "Thoth", or any MCP client) Claude's skills, house rules,
# agent roles and memory notes, the way Claude Code loads them: a short list first, the full text only when needed.
#
#   python skills_mcp.py                   MCP server over stdin/stdout (started by llama.cpp from BigBrain\mcp-bigbrain.json)
#   python skills_mcp.py --system-prompt   prints the system prompt (house rules + skill list) for the model
#
# Tools (all read-only): list_skills, read_skill, house_rules, list_memory, read_memory, find_notes,
#   web_search, read_web_page, ask_claude (Nov 29: through Local-Brain on 127.0.0.1:8190, Panel\parts\89zr_bigbrain.py; the
#   Claude key stays in the panel. web_search tries SearXNG on 127.0.0.1:8888 first (D:\LocalAI-Tools\searxng).)
# Where skills come from: C:\LocalAI\.claude\skills (project skills), Library\Claude-Skills\plugin-skills (copies of the app
# plugin skills), Agents\*.md (Local-Brain's own agent roles). Nothing outside these folders is ever read, and the secret
# files (Keys\, panel-config.json, remote.json, nodes.json) are refused by name.
# Nov 28 2026 (Claude, big-brain-120b branch). Plain Python 3, no packages.
import glob, html, ipaddress, json, os, re, socket, subprocess, sys, time, urllib.error, urllib.parse, urllib.request

ROOT = os.environ.get('LOCALAI_ROOT') or os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))     # Dec 8: the folder above Tools
HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIRS = [('project', os.path.join(ROOT, '.claude', 'skills')),
              ('plugin', os.path.join(ROOT, 'Library', 'Claude-Skills', 'plugin-skills')),
              ('Thoth how-to', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'howto'))]
AGENT_DIR = os.path.join(ROOT, 'Agents')
MEMORY_DIR = os.path.join(os.path.expanduser('~'), '.claude', 'projects', 'C--LocalAI', 'memory')
CLAUDE_MD = os.path.join(ROOT, 'CLAUDE.md')
CALL_LOG = os.path.join(ROOT, 'Logs', 'tool-calls.jsonl')
SECRET = re.compile(r'(\\|/|^)keys(\\|/|$)|panel-config\.json|remote\.json|nodes\.json', re.I)
VERSION = '1.1'
PANEL = os.environ.get('LB_PANEL', 'http://127.0.0.1:8190')
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36'
MAX = 14000                       # characters per answer (about 3.5k tokens)


def read(path):
    if SECRET.search(path): raise ValueError('That file is private.')
    with open(path, encoding='utf-8', errors='replace') as f: return f.read()


def front(text):
    """name and description from a SKILL.md / memory front matter"""
    out = {}
    m = re.match(r'---\s*\n(.*?)\n---\s*\n', text, re.S)
    if m:
        for line in m.group(1).splitlines():
            k, _, v = line.partition(':')
            if k.strip() in ('name', 'description') and v.strip(): out[k.strip()] = v.strip().strip('"')
    return out


def skills():
    """[(name, kind, when_to_use, path)]"""
    out = []
    for kind, d in SKILL_DIRS:
        if not os.path.isdir(d): continue
        for n in sorted(os.listdir(d)):
            p = os.path.join(d, n, 'SKILL.md')
            if os.path.isfile(p):
                fm = front(read(p)); out.append((fm.get('name', n), kind, fm.get('description', ''), p))
    if os.path.isdir(AGENT_DIR):
        for n in sorted(os.listdir(AGENT_DIR)):
            if n.endswith('.md'):
                p = os.path.join(AGENT_DIR, n); head = dict(l.split(':', 1) for l in read(p).splitlines()[:6] if ':' in l)
                about = ('%s, good at %s' % (head.get('name', n[:-3]).strip(), head.get('good at', '').strip())).strip(', ')
                out.append(('agent-' + n[:-3], 'agent role', 'Local-Brain agent role: ' + about[:200], p))
    return out


def find(name, rows):
    name = (name or '').strip().lower()
    for r in rows:
        if r[0].lower() == name: return r
    hits = [r for r in rows if name and name in r[0].lower()]
    if len(hits) == 1: return hits[0]
    raise ValueError('No single match for "%s". Known: %s' % (name, ', '.join(r[0] for r in rows)))


def cut(t): return t if len(t) <= MAX else t[:MAX] + '\n... (cut at %d characters)' % MAX


def t_list_skills(a):
    rows = skills()
    return 'Skills (read the full text with read_skill before doing that kind of task):\n' + \
        '\n'.join('- %s [%s]: %s' % (n, k, w) for n, k, w, _ in rows)


def t_read_skill(a):
    r = find(a.get('name'), skills()); return cut('# %s (%s, %s)\n\n%s' % (r[0], r[1], r[3], read(r[3])))


def t_house_rules(a): return cut(read(CLAUDE_MD))


def memories():
    out = []
    if os.path.isdir(MEMORY_DIR):
        for n in sorted(os.listdir(MEMORY_DIR)):
            if n.endswith('.md') and n != 'MEMORY.md':
                p = os.path.join(MEMORY_DIR, n); fm = front(read(p))
                out.append((fm.get('name', n[:-3]), 'memory', fm.get('description', ''), p))
    return out


def t_list_memory(a):
    rows = memories()
    return 'Claude\'s memory notes (facts saved from earlier chats; may be out of date):\n' + \
        '\n'.join('- %s: %s' % (n, w) for n, _, w, _ in rows) if rows else 'No memory notes found.'


def t_read_memory(a):
    r = find(a.get('name'), memories()); return cut(read(r[3]))


def t_find_notes(a):
    proj = (a.get('project') or '').strip()
    if not proj: raise ValueError('Give a project name, e.g. "Local-Brain" or "Khaos Continuum".')
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'Tools', 'ask_brain.py'), '--where', proj],
                       capture_output=True, text=True, timeout=60, encoding='utf-8', errors='replace')
    return cut((r.stdout or '') + (r.stderr or ''))


# ---- Nov 29: web search, web pages and asking Claude, through Local-Brain (it keeps the Claude key, the Offline / Local only
# switches and the Usage page). NO_ROUTE = the panel runs but has no 89zr_bigbrain.py yet (it goes live with a panel restart).
class NoRoute(Exception): pass


def panel(path, body, timeout=60):
    req = urllib.request.Request(PANEL + path, data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r: return json.loads(r.read().decode('utf-8', 'replace'))
    except urllib.error.HTTPError as e:
        if e.code == 404: raise NoRoute()
        try: msg = json.loads(e.read().decode('utf-8', 'replace')).get('error')
        except Exception: msg = None
        raise ValueError(msg or 'Local-Brain answered %d.' % e.code)
    except OSError: raise NoRoute()


def http(url, data=None, headers=None, timeout=10):
    h = {'User-Agent': UA, 'Accept-Language': 'en-US,en;q=0.8'}; h.update(headers or {})
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=timeout) as r:
        raw = r.read(1500000); return raw.decode(r.headers.get_content_charset() or 'utf-8', 'replace')


def unhtml(t): return ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', t)).split())


def public_url(url):
    """only public web pages: nothing on this PC, the home network or the tailnet"""
    u = urllib.parse.urlparse(str(url or '').strip())
    if u.scheme not in ('http', 'https') or not u.hostname: raise ValueError('Give a full web address (https://...).')
    host = u.hostname.lower()
    if host == 'localhost' or host.endswith(('.local', '.lan', '.ts.net', '.internal', '.home')): raise ValueError('Only public web pages.')
    try: addrs = {a[4][0] for a in socket.getaddrinfo(host, u.port or 443)}
    except OSError: raise ValueError('Could not find %s.' % host)
    for a in addrs:
        ip = ipaddress.ip_address(a.split('%')[0])
        if not ip.is_global or ip in ipaddress.ip_network('100.64.0.0/10'): raise ValueError('Only public web pages.')
    return u.geturl()


def ddg(q, n):
    page = http('https://html.duckduckgo.com/html/', urllib.parse.urlencode({'q': q}).encode(), {'Content-Type': 'application/x-www-form-urlencoded'})
    res = []
    for m in re.finditer(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>(.*?)(?=<a[^>]+class="result__a"|$)', page, re.S):
        href, title, rest = m.group(1), m.group(2), m.group(3)
        if 'uddg=' in href: href = urllib.parse.unquote(re.search(r'uddg=([^&]+)', href).group(1))
        if href.startswith('//'): href = 'https:' + href
        if 'duckduckgo.com/y.js' in href or not href.startswith('http'): continue
        sn = re.search(r'class="result__snippet"[^>]*>(.*?)</a>', rest, re.S)
        res.append({'title': unhtml(title), 'url': href, 'snippet': unhtml(sn.group(1)) if sn else ''})
    return res[:n]


def real_url(u):
    """Bing's click-tracking links (bing.com/ck/a?...&u=a1<base64>) back to the page's own address"""
    import base64
    u = html.unescape(u or '')        # the panel's search sends them HTML-escaped (&amp;u=a1...)
    m = re.search(r'[?&]u=a1([^&]+)', u or '') if 'bing.com/ck/' in (u or '') else None
    if not m: return u
    try: b = m.group(1); return base64.urlsafe_b64decode(b + '=' * (-len(b) % 4)).decode('utf-8')
    except Exception: return u


def bing(q, n):
    page = http('https://www.bing.com/search?setlang=en&q=' + urllib.parse.quote(q)); res = []
    for m in re.finditer(r'<li class="b_algo".*?<h2[^>]*><a[^>]+href="(http[^"]+)"[^>]*>(.*?)</a>(.*?)</li>', page, re.S):
        sn = re.search(r'<p[^>]*>(.*?)</p>', m.group(3), re.S)
        res.append({'title': unhtml(m.group(2)), 'url': html.unescape(m.group(1)), 'snippet': unhtml(sn.group(1)) if sn else ''})
    return res[:n]


def page_text(url):
    t = http(public_url(url), timeout=10)
    t = re.sub(r'(?is)<(script|style|noscript|svg|nav|footer|header|form|aside)[^>]*>.*?</\1>', ' ', t)
    t = re.sub(r'(?i)<(br|p|div|li|h[1-6]|tr|section|article)[^>]*>', '\n', t)
    lines = [' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', l)).split()) for l in t.split('\n')]
    return '\n'.join(l for l in lines if len(l) > 40)


# ---- Nov 29 (later): smarter search. Local SearXNG first (127.0.0.1:8888 on this PC, mixes DuckDuckGo / Google / others,
# no key), then Local-Brain's search (Brave key if saved, DuckDuckGo, Bing), then direct. Exact names stay exact, junk sites and
# duplicates are dropped, answers are kept 10 minutes, and "where" narrows to GitHub, docs, Reddit or news.
SEARX = os.environ.get('BIGBRAIN_SEARX', 'http://127.0.0.1:8888')
SITE_JSON = os.path.join(ROOT, 'Panel', 'site.json')


def owner_nick():
    """Dec 8 (public build): the owner's name for the prompts - site.json owner.nick, else owner.name, else 'the owner'
    (the same as the panel's bb_owner)"""
    try:
        with open(SITE_JSON, encoding='utf-8-sig') as f: o = json.load(f).get('owner') or {}
    except (OSError, ValueError, AttributeError): o = {}
    return str(o.get('nick') or o.get('name') or o.get('account') or '').strip() or 'the owner' if isinstance(o, dict) else 'the owner'


OWNER = owner_nick()
JUNK = ('pinterest.', 'quora.com', 'msn.com', 'facebook.com', 'instagram.com', 'tiktok.com', 'linkedin.com/posts', 'answers.com',
        'brainly.', 'chegg.com', 'scribd.com', 'coursehero.com')
WHERE = {'web': '', 'github': 'site:github.com', 'docs': '(docs OR documentation OR manual OR reference)',
         'reddit': 'site:reddit.com', 'news': ''}
SEARCH_CACHE = {}


def web_allowed():
    """the same switches the panel uses: Local only (site.json lock) and Offline mode (state.online)"""
    try:
        with open(SITE_JSON, encoding='utf-8') as f: lock = (json.load(f) or {}).get('lock')
    except (OSError, ValueError): lock = None
    if lock: raise ValueError('Local only is on: web search is blocked (nothing leaves the cluster).')
    try:
        with urllib.request.urlopen(PANEL + '/api/state', timeout=10) as r: st = json.loads(r.read().decode('utf-8', 'replace'))
    except (OSError, ValueError): return True      # panel down: the lock above is all there is to check
    if not st.get('online'): raise ValueError('Web search is off: Local-Brain is in Offline mode.')
    return True


def tidy_query(q):
    """names with dots or pluses (llama.cpp, node.js, c++) go in quotes so engines don't split them"""
    if '"' in q: return q
    return ' '.join('"%s"' % w if re.fullmatch(r'[A-Za-z][\w-]*(\.[A-Za-z0-9][\w-]*)+|[A-Za-z]\w*\+\+', w) and '://' not in w
                    and not w.startswith('site:') else w for w in q.split())


def url_key(u):
    p = urllib.parse.urlparse(u)
    qs = '&'.join(x for x in p.query.split('&') if x and not x.startswith(('utm_', 'fbclid', 'gclid', 'ref=')))
    return (p.netloc.lower().removeprefix('www.') + p.path.rstrip('/') + ('?' + qs if qs else '')).lower()


def searx(q, n, news=False):
    url = SEARX + '/search?format=json&q=' + urllib.parse.quote(q) + ('&categories=news' if news else '')
    with urllib.request.urlopen(url, timeout=20) as r: d = json.loads(r.read().decode('utf-8', 'replace'))
    return [{'title': x.get('title', ''), 'url': x.get('url', ''), 'snippet': ' '.join((x.get('content') or '').split()),
             'from': ', '.join(x.get('engines') or [])} for x in d.get('results') or []][:n * 2]


def clean(res, n):
    out, seen = [], set()
    for x in res:
        u = real_url(x.get('url', ''))
        if not u.startswith('http') or any(j in u.lower() for j in JUNK): continue
        k = url_key(u)
        if k in seen: continue
        seen.add(k); out.append(dict(x, url=u))
    return out[:n]


def t_web_search(a):
    q = ' '.join(str(a.get('query') or '').split())[:300]
    if not q: raise ValueError('Give something to search for.')
    n = max(1, min(10, int(a.get('count') or 6)))
    where = str(a.get('where') or 'web').lower()
    if where not in WHERE: where = 'web'
    web_allowed()
    qq = (tidy_query(q) + ' ' + WHERE[where]).strip()
    key = (qq, n, where)
    hit = SEARCH_CACHE.get(key)
    if hit and time.time() - hit[0] < 600: return hit[1] + '\n(from a search %d min ago)' % ((time.time() - hit[0]) // 60)
    res, engine = [], ''
    try:
        res = clean(searx(qq, n, where == 'news'), n); engine = 'SearXNG on this PC'
    except Exception: res = []
    if not res:
        try: r = panel('/api/bigbrain/web', {'q': qq, 'n': n}); res, engine = clean(r.get('results') or [], n), r.get('engine') or ''
        except NoRoute:
            for name, fn in (('DuckDuckGo', ddg), ('Bing', bing)):
                try: res = clean(fn(qq, n), n)
                except Exception: res = []
                if res: engine = name + ' (direct)'; break
    if not res: return 'The web search found nothing for "%s".' % q
    text = cut('Web results for "%s" (%s, %s). Cite them as [1], [2]...; read a page with read_web_page.\n\n' % (qq, engine, time.strftime('%Y-%m-%d %H:%M')) +
               '\n\n'.join('[%d] %s\n%s\n%s' % (i + 1, x.get('title', ''), x['url'], x.get('snippet', '')) for i, x in enumerate(res)))
    if len(SEARCH_CACHE) > 200: SEARCH_CACHE.clear()
    SEARCH_CACHE[key] = (time.time(), text)
    return text


# ---- Nov 29: making things. Pictures, video, music and sound effects go to Local-Brain's Studio (POST /api/studio), which sends
# each job to a free media PC (never the P40). Voice uses the KC voice station's Kokoro on the hub's CPU
# (bb_voice.py). Finished files are shown through the sidebar page as /lb/made?f=... so they open on the phone too.
MADE = os.path.join(ROOT, 'Assets', 'Made')
KOKORO_PY = os.environ.get('BB_KOKORO_PY', r'D:\KCVoice\Kokoro\venv\Scripts\python.exe')
STUDIO_KINDS = ('picture', 'video', 'music', 'sfx')


def lb_link(url):
    """Studio's /api/made?f=X -> the sidebar page's /lb/made?f=X"""
    return '/lb/made?' + url.split('?', 1)[1] if url and '?' in url else ''


def studio_job(jid):
    with urllib.request.urlopen(PANEL + '/api/studio', timeout=20) as r: d = json.loads(r.read().decode('utf-8', 'replace'))
    return next((j for j in d.get('jobs') or [] if j.get('id') == jid), None)


def job_text(j, jid):
    if not j: return 'No job %s in Studio (it keeps the newest 40).' % jid
    st, kind = j.get('status'), j.get('kind')
    if st == 'done':
        link = lb_link(j.get('url') or '')
        if not link: return 'Done on %s, but the file is missing.' % (j.get('node') or '?')
        shown = '![%s](%s)' % (kind, link) if kind == 'picture' else '[Play / download the %s](%s)' % (kind, link)
        return ('Done on %s in %s s.\n%s\nGive the user this exactly as it is (markdown), so the %s shows in the chat.'
                % (j.get('node') or '?', j.get('secs') or '?', shown, kind))
    if st in ('failed', 'cancelled'): return 'The %s %s: %s' % (kind, st, j.get('note') or 'no reason given')
    return ('Still %s (%s%s; pictures take about 3-4 min, music about 2, video 4-15). Call make_status id=%s again to wait for it. '
            'It also shows in the sidebar\'s "Made" list when it is ready.'
            % ('waiting for a free PC' if st == 'waiting' else 'being made', kind, ' on %s' % j['node'] if j.get('node') else '', jid))


def t_make(a):
    kind = str(a.get('kind') or '').lower().strip()
    prompt = ' '.join(str(a.get('prompt') or '').split())
    if len(prompt) < 3: raise ValueError('Say what to make.')
    if kind == 'voice': return make_voice(prompt, a)
    if kind not in STUDIO_KINDS: raise ValueError('kind must be one of: picture, video, music, sfx, voice.')
    opts = {k: a[k] for k in ('seconds', 'quality', 'lyrics', 'bpm', 'key') if a.get(k) not in (None, '')}
    try: r = panel('/api/studio', {'action': 'add', 'kind': kind, 'prompt': prompt, 'opts': opts})
    except NoRoute: raise ValueError('Local-Brain is not answering, so nothing can be made right now.')
    jid = r.get('id')
    if not jid: raise ValueError(r.get('error') or r.get('message') or 'Studio did not take the job.')
    return (r.get('message') or '') + '\n' + wait_job(jid, int(a.get('wait') or WAIT_S))


WAIT_S = 25          # llama-server's tool runner times out long calls ("request timed out" at ~3 min), so each call waits briefly


def wait_job(jid, secs):
    end, j = time.time() + max(0, min(WAIT_S, secs)), None
    while True:
        try: j = studio_job(jid)
        except (OSError, ValueError): j = None
        if (j and j.get('status') in ('done', 'failed', 'cancelled')) or time.time() >= end: return job_text(j, jid)
        time.sleep(5)


def t_make_status(a):
    jid = str(a.get('id') or '').strip()
    if not jid: raise ValueError('Give the job id from make.')
    return wait_job(jid, WAIT_S)


def make_voice(text, a):
    if not os.path.isfile(KOKORO_PY): raise ValueError('The voice station (D:\\KCVoice\\Kokoro) is not on this PC.')
    out = os.path.join(MADE, 'Voice')
    cmd = [KOKORO_PY, os.path.join(HERE, 'bb_voice.py'), '--text', text[:4000], '--out', out,
           '--voice', str(a.get('voice') or 'af_heart'), '--speed', str(a.get('speed') or 1.0)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600, encoding='utf-8', errors='replace', creationflags=0x08000000)
    path = (r.stdout or '').strip().splitlines()[-1:] or ['']
    if r.returncode != 0 or not os.path.isfile(path[0]): raise ValueError(((r.stderr or r.stdout or '').strip()[-400:]) or 'the voice failed')
    rel = os.path.relpath(path[0], MADE).replace('\\', '/')
    return ('Done (Kokoro on the hub).\n[Play / download the voice line](/lb/made?f=%s)\nGive the user this link exactly as it is.' % urllib.parse.quote(rel))


# ---- Nov 29: control Local-Brain like Claude does. lb_task = one job for Local-Brain's task runner (Claude-Tasks\in -> out; the
# runner only runs its approved tools, on files inside C:\LocalAI). Card tools = the Cards page's card maker (KC TCG, house style).
# Restarts stay with the owner (house rule): restart_panel, node_update and service are refused here.
TASK_IN, TASK_OUT = os.path.join(ROOT, 'Claude-Tasks', 'in'), os.path.join(ROOT, 'Claude-Tasks', 'out')
NO_TASK = {'restart_panel': 'restarting Local-Brain', 'node_update': 'updating / restarting Neurons', 'service': 'starting / stopping services'}
# Dec 1 2026 (security check): jobs that run code or take control of a PC are not for the chat (its page can be reached over
# Tailscale). Claude and the owner still use them through the runner directly.
NO_TASK.update({'node_run': 'running PowerShell on a PC', 'node_admin': 'admin actions on a PC', 'node_files': 'reading / changing files on a PC',
                'agent_task': 'starting an agent task', 'pchelp': 'PC help (an AI driving a PC)', 'new_signing_key': 'changing the signing key',
                'glia': 'cluster jobs on the PCs', 'blendjob': 'Blender jobs on the PCs'})


def task_wait(tag, secs):
    out = os.path.join(TASK_OUT, tag + '.json'); end = time.time() + max(0, min(WAIT_S, secs))
    while True:
        if os.path.isfile(out):
            time.sleep(0.3)
            try:
                with open(out, encoding='utf-8') as f: res = json.load(f)
            except (OSError, ValueError): res = None
            if res is not None: return cut('Result of %s:\n%s' % (tag, json.dumps(res, indent=1, default=str)))
        if time.time() >= end:
            busy = 'running' if os.path.isfile(os.path.join(TASK_IN, 'running', tag + '.json')) else 'waiting in the runner queue'
            return 'Task %s is %s. Call lb_task_result tag=%s to wait for it (long jobs like Blender or Unity take minutes).' % (tag, busy, tag)
        time.sleep(2)


def t_lb_task(a):
    tool = str(a.get('tool') or '').strip()
    if not re.fullmatch(r'[a-z_0-9]{2,40}', tool): raise ValueError('Give the runner tool name, e.g. cards_made, node_status, node_run.')
    if tool in NO_TASK: raise ValueError('%s is %s\'s call (house rule): tell them what you would do and why.' % (NO_TASK[tool].capitalize(), OWNER))
    args = a.get('args') or {}
    if isinstance(args, str):
        try: args = json.loads(args)
        except ValueError: raise ValueError('args must be a JSON object.')
    if not isinstance(args, dict): raise ValueError('args must be a JSON object.')
    if not os.path.isdir(TASK_IN): raise ValueError('The task runner folder is missing.')
    req = dict(args, tool=tool, by='big-brain-chat')
    tag = 'bb-%s-%03d' % (time.strftime('%Y%m%d-%H%M%S'), int(time.time() * 1000) % 1000)
    tmp = os.path.join(TASK_IN, tag + '.tmp')
    with open(tmp, 'w', encoding='utf-8', newline='') as f: json.dump(req, f, indent=1)
    os.replace(tmp, os.path.join(TASK_IN, tag + '.json'))
    return task_wait(tag, int(a.get('wait') or WAIT_S))


def t_lb_task_result(a):
    tag = os.path.basename(str(a.get('tag') or '').strip())
    if not tag: raise ValueError('Give the tag from lb_task.')
    return task_wait(tag, WAIT_S)


def lb_get(path, timeout=30):
    with urllib.request.urlopen(PANEL + path, timeout=timeout) as r: return json.loads(r.read().decode('utf-8', 'replace'))


def t_card_types(a):
    d = lb_get('/api/cards/types'); kind = str(a.get('kind') or '').strip()
    def opts(f):
        o = f.get('options')
        if not isinstance(o, list): return ''
        vals = [x[0] if isinstance(x, list) else x for x in o]
        return ' options: ' + (', '.join(str(v) for v in vals) if len(vals) <= 14 else '%d choices (creature ids, e.g. %s ...)' % (len(vals), ', '.join(str(v) for v in vals[1:6])))
    def line(f):
        need = ' REQUIRED' if f.get('required') else (' required if %s' % f['required_if'] if f.get('required_if') else '')
        return '  - %s (%s)%s%s%s%s' % (f['key'], f.get('label', ''), need, ' max %d' % f['max'] if f.get('max') else '',
                                        ' shown if %s' % f['show_if'] if f.get('show_if') else '', opts(f))
    out = ['KC TCG card maker. Every card: ' + '; '.join('%s%s' % (f['key'], ' (required, max %s)' % f.get('max') if f.get('required') else '') for f in d['common_fields']) +
           '. desc = what the picture shows (it is drawn in the house style: 2D anime cartoon, clean lines, flat cel shading, cute face).']
    for k, t in d['types'].items():
        if kind and k != kind: continue
        out.append('%s = %s%s' % (k, t.get('label', k), ', name max %d' % t['name_max'] if t.get('name_max') else ''))
        if kind: out += [line(f) for f in t['fields']]
    if not kind: out.append('Call card_types kind=<type> for that type\'s fields. Then card_preview, then card_make.')
    return cut('\n'.join(out))


def plain(v):
    """the card maker and the asset queue save plain ASCII: fancy dashes / quotes / accents -> plain ones"""
    if isinstance(v, dict): return {k: plain(x) for k, x in v.items()}
    if not isinstance(v, str): return v
    import unicodedata
    for a, b in (('\u2010', '-'), ('\u2011', '-'), ('\u2012', '-'), ('\u2013', '-'), ('\u2014', ' - '), ('\u2018', "'"), ('\u2019', "'"), ('\u201c', '"'), ('\u201d', '"'), ('\u2026', '...')):
        v = v.replace(a, b)
    return unicodedata.normalize('NFKD', v).encode('ascii', 'ignore').decode()


# ---- card art while Thoth holds the P40: the asset queue is paused (Queue\PAUSED by big-brain-chat), so the queue would
# never draw it. Then the same house-style picture (Run-Queue.ps1's card prompt) goes to Studio on a free media PC instead, and a
# watcher copies it to Cards\art_inbox\card_<id>.png, where the card maker picks it up and builds the card.
QUEUE_DIR = os.path.join(ROOT, 'Queue'); CARD_ART_IN = os.path.join(ROOT, 'Cards', 'art_inbox')
CARD_ART = {}                         # card id -> Studio job id
CARD_STYLE = ('. 2D anime cartoon illustration for a trading card game, in the style of a Japanese anime TV series and kawaii mascot art: '
              'clean confident black line art, flat cel shading with simple hard-edged two-tone shadows, bright clean saturated colours, a '
              'hand-painted anime background with soft colours and simple shapes. FACE Flat 2D drawing, not 3D. No text, no letters, no words, no logos.')
FACE_OBJECT = ('The object itself is the living character: a simple cute anime face is part of the object itself, two small round shiny eyes and a '
               'small mouth formed in the object, a little blush, no separate creature, blob or mascot, not a sticker or label. ')


def queue_paused_by_me():
    try:
        with open(os.path.join(QUEUE_DIR, 'PAUSED'), encoding='utf-8', errors='replace') as f: t = f.read()
    except OSError: return False
    return not t.lower().startswith('off') and 'big-brain-chat' in t


def card_art_prompt(desc):
    """Run-Queue.ps1's card prompt (Nov 13 v2-v4), for Studio"""
    if re.search(r'(?i)cartoon creature character', desc): face = 'One single creature character with its whole body in view. '
    elif re.search(r'(?i)a place scene', desc): face = 'An empty place with no characters in it: no faces, no eyes, no creatures, no people. '
    else: face = FACE_OBJECT
    pos = desc + CARD_STYLE.replace('FACE ', face)
    if re.search(r'(?i)corrupted', desc) and not re.search(r'(?i)a place scene', desc):
        pos = pos.replace(' and kawaii mascot art', '').replace('a simple cute anime face', 'a menacing anime face with glowing red eyes').replace(', a little blush', '')
        pos += ' Menacing and sinister, not cute and not friendly: glowing red eyes, a mean scowl, a dark aura of black and purple smoke around it, darker colours.'
    return pos[:1200]


def card_art_to_media_pc(cid):
    """take this card's waiting queue job and have Studio draw it -> '' or a note"""
    jobs = sorted(glob.glob(os.path.join(QUEUE_DIR, 'Inbox', 'panel-*-card-%s.txt' % cid)))
    if not jobs or not queue_paused_by_me(): return ''
    with open(jobs[-1], encoding='ascii', errors='replace') as f: lines = [l.strip() for l in f if l.strip() and not l.lower().startswith('set')]
    parts = [x.strip() for x in (lines[0] if lines else '').split('|')]
    if len(parts) < 3 or not parts[2]: return ''
    r = panel('/api/studio', {'action': 'add', 'kind': 'picture', 'prompt': card_art_prompt(parts[2]), 'opts': {}})
    if not r.get('id'): return ''
    for j in jobs: os.replace(j, j + '.by-big-brain')      # the queue must not draw it a second time when it resumes
    CARD_ART[cid] = r['id']; card_art_watch()
    return ' The asset queue is paused while Thoth holds the P40, so the picture is drawn by Studio on a free media PC instead.'


_CARD_WATCH = []


def card_art_watch():
    if _CARD_WATCH: return
    import threading
    def loop():
        while CARD_ART:
            time.sleep(10)
            for cid, jid in list(CARD_ART.items()):
                try: j = studio_job(jid)
                except Exception: continue
                if not j or j.get('status') in ('failed', 'cancelled'): CARD_ART.pop(cid, None); continue
                f = j.get('file') or ''
                if j.get('status') == 'done' and os.path.isfile(f):
                    os.makedirs(CARD_ART_IN, exist_ok=True)
                    import shutil; shutil.copyfile(f, os.path.join(CARD_ART_IN, 'card_%s.png' % cid))
                    CARD_ART.pop(cid, None)
        _CARD_WATCH.clear()
    _CARD_WATCH.append(1); threading.Thread(target=loop, daemon=True).start()


def t_card_preview(a):
    kind = str(a.get('kind') or ''); spec = plain(a.get('spec') or {})
    r = panel('/api/cards/preview', {'kind': kind, 'spec': spec})
    row = {k: v for k, v in (r.get('row') or {}).items() if v not in ('', None)}
    return cut('Problems: %s\nNotes: %s\nCard (before the AI writes names / moves): %s' % (r.get('problems') or 'none', r.get('notes') or '-', json.dumps(row)[:2500]))


def t_card_make(a):
    kind = str(a.get('kind') or ''); spec = plain(a.get('spec') or {})
    r = panel('/api/cards/make', {'kind': kind, 'spec': spec}, timeout=240)
    if r.get('problems'): return 'Not made. Fix these and try again: %s' % r['problems']
    cid = (r.get('row') or {}).get('id', '')
    try: how = card_art_to_media_pc(cid)
    except Exception as e: how = ' (Could not hand the picture to a media PC: %s; it waits for the asset queue.)' % str(e)[:120]
    return ('Card %s queued (%s). Its picture is drawn in the house style, then the card is built - usually 4-6 minutes.%s Check with '
            'card_status id=%s; it is also on the Cards page.' % (cid, (r.get('row') or {}).get('name', ''), how, cid))


def t_card_status(a):
    cid = str(a.get('id') or '').strip(); d = lb_get('/api/cards/list')
    cards = d.get('cards') or []
    if not cid:
        return cut('Newest cards:\n' + '\n'.join('%s | %s | %s | %s' % (c['id'], c.get('name'), c.get('kind'), c.get('state')) for c in cards[:12]))          # Local-Brain lists the newest first
    end = time.time() + WAIT_S
    while True:
        c = next((x for x in cards if x.get('id') == cid), None)
        if not c: return 'No card %s.' % cid
        if c.get('png') and c.get('state') in ('ok', 'flagged'):
            link = '/lb/card?' + c['png'].split('?', 1)[1]
            return ('Card %s is %s%s.\n![%s](%s)\nShow this markdown exactly so the card appears in the chat.'
                    % (cid, 'done' if c['state'] == 'ok' else 'done but flagged by the checker', (': ' + c['why']) if c.get('why') else '', c.get('name'), link))
        if c.get('state') in ('failed', 'rejected'): return 'Card %s %s: %s' % (cid, c['state'], c.get('why') or '')
        if time.time() >= end: return 'Card %s: %s (%s). Call card_status id=%s again to wait.' % (cid, c.get('state'), c.get('why') or 'still working', cid)
        time.sleep(5); cards = lb_get('/api/cards/list').get('cards') or []


# ---- Nov 29: hand the P40 over for a job only it can do, and come back (bigbrain.py swap runs on its own, outside the 120B).
AWAY_FILE = os.path.join(ROOT, 'BigBrain', 'away.json')


def away_now():
    try:
        with open(AWAY_FILE, encoding='utf-8') as f: return json.load(f)
    except (OSError, ValueError): return {}


def t_hand_off_p40(a):
    why = ' '.join(str(a.get('why') or '').split())[:200]
    if len(why) < 5: raise ValueError('Say what needs the P40 (e.g. "3D shapes for prop_lamp in the asset queue").')
    wait = str(a.get('wait_for') or 'queue').strip()
    if not (wait == 'queue' or re.fullmatch(r'task:bb-[\w-]+', wait) or re.fullmatch(r'minutes:\d{1,3}', wait)):
        raise ValueError('wait_for is "queue", "task:<tag from lb_task>" or "minutes:<1-240>".')
    if wait.startswith('minutes:') and not 1 <= int(wait[8:]) <= 240: raise ValueError('minutes must be 1-240.')
    max_h = max(0.25, min(6.0, float(a.get('max_hours') or 3)))
    if away_now().get('state') in ('away', 'coming back'): raise ValueError('A hand-off is already running.')
    if not big_up(): return ('Thoth is not loaded, so nobody holds the P40: just queue the job (lb_task / make / card_make) and it runs. '
                             'No hand-off needed.')
    cmd = [sys.executable, os.path.join(HERE, 'bigbrain.py'), 'swap', '--why', why, '--wait', wait, '--max', str(max_h)]
    flags = 0x00000008 | 0x00000200 | 0x08000000                    # detached, own group, no window: it outlives this server
    try: subprocess.Popen(cmd, cwd=HERE, creationflags=flags | 0x01000000, close_fds=True)
    except OSError: subprocess.Popen(cmd, cwd=HERE, creationflags=flags, close_fds=True)
    until = {'queue': 'the asset queue has nothing left to do'}.get(wait) or ('runner task %s is done' % wait[5:] if wait.startswith('task:') else '%s minutes have passed' % wait[8:])
    return ('Handing the P40 over in about 10 seconds for: %s. I unload, the P40 works until %s (at most %g h), then I load again '
            '(about 1-3 min) and read what happened with while_away. Tell %s this now in one or two short lines and call no more tools; '
            'the page shows "away" and comes back by itself.' % (why, until, max_h, OWNER))


def t_while_away(a):
    d = away_now()
    if not d or d.get('state') in ('on', None): return 'Nothing to report: no hand-off since the last start.'
    lines = ['State: %s (%s). Why: %s. Gone at %s, back at %s%s.' % (d.get('state'), d.get('at', ''), d.get('why', ''), d.get('since', '?'),
             d.get('back_at') or '-', ', it hit the time limit' if d.get('timed_out') else '')]
    if d.get('result'): lines.append('Asset queue log while I was away:\n' + '\n'.join(d['result']))
    return cut('\n'.join(lines))


# ---- Nov 29: two brains. Small = Local-Brain's chat AI on the M40 (port 8080, always on); big = gpt-oss-120b on the P40 (8086,
# loaded on demand by bigbrain.py). The sidebar page sends the chat to Thoth while it runs, else to Minerva.
BIG_URL = 'http://127.0.0.1:8086/health'


def big_up():
    try:
        with urllib.request.urlopen(BIG_URL, timeout=3) as r: return r.status == 200
    except Exception: return False


def run_bigbrain(*args):
    cmd = [sys.executable, os.path.join(HERE, 'bigbrain.py')] + list(args)
    flags = 0x00000008 | 0x00000200 | 0x08000000
    try: subprocess.Popen(cmd, cwd=HERE, creationflags=flags | 0x01000000, close_fds=True)
    except OSError: subprocess.Popen(cmd, cwd=HERE, creationflags=flags, close_fds=True)


def t_switch_brain(a):
    to = str(a.get('to') or '').lower().strip()
    if to not in ('big', 'small'): raise ValueError('to must be "big" or "small".')
    if to == 'big':
        if big_up(): return 'Thoth is already running: this chat already goes to it.'
        if away_now().get('state') in ('away', 'coming back'): return 'Thoth has lent the P40 out right now; it comes back by itself when that job is done.'
        run_bigbrain('start')
        return ('Loading Thoth (gpt-oss-120b on the P40): about 1-3 minutes, longer if it left memory. It checks the Callosum board and '
                'frees the P40 first. Tell ' + OWNER + ' in one line, call no more tools; when the sidebar says "Thoth" they say "carry on".')
    if not big_up(): return 'Thoth is not running: this chat already goes to Minerva.'
    run_bigbrain('stop-later')
    return ('Unloading Thoth in about 10 seconds; the chat goes back to Minerva and the P40 back to the asset queue. '
            'Tell ' + OWNER + ' in one line and call no more tools.')


def t_read_web_page(a):
    url = str(a.get('url') or '').strip()
    try: text = panel('/api/bigbrain/page', {'url': url}).get('text') or ''
    except NoRoute: text = page_text(url)
    return cut('Text of %s:\n\n%s' % (url, text or '(no readable text on that page)'))


def t_ask_claude(a):
    q = str(a.get('question') or '').strip()
    if not q: raise ValueError('Give the question for Claude.')
    try: r = panel('/api/bigbrain/ask_claude', {'question': q, 'context': a.get('context') or '', 'model': a.get('model') or 'sonnet'}, timeout=300)
    except NoRoute: raise ValueError('Asking Claude goes live after the next Local-Brain restart (' + OWNER + ' decides when). Carry on without it.')
    return cut('Claude (%s) answered (%s Claude questions left today):\n\n%s' % (r.get('model'), r.get('left_today'), r.get('answer') or ''))


S0 = {'type': 'object', 'properties': {}}
SN = {'type': 'object', 'properties': {'name': {'type': 'string', 'description': 'skill or note name from the list'}}, 'required': ['name']}
TOOLS = [
    ('list_skills', 'List Claude\'s skills and Local-Brain agent roles, each with when to use it. Call this first for any task on the cluster.', S0, t_list_skills),
    ('read_skill', 'Full text of one skill or agent role (e.g. cluster-check, panel-change, dell-asset-pipeline, agent-coder). Follow it.', SN, t_read_skill),
    ('house_rules', 'The house rules and folder map of C:\\LocalAI (CLAUDE.md): what is allowed, where things live, which skill for what.', S0, t_house_rules),
    ('list_memory', 'List Claude\'s memory notes (decisions and facts from earlier chats).', S0, t_list_memory),
    ('read_memory', 'Full text of one memory note.', SN, t_read_memory),
    ('find_notes', 'List the hand-offs, plans and archived chats for one project, newest first, with sizes (instant, no AI).',
     {'type': 'object', 'properties': {'project': {'type': 'string'}}, 'required': ['project']}, t_find_notes),
    ('web_search', 'Search the web (SearXNG on this PC, then Brave / DuckDuckGo / Bing). Use for anything current, prices, versions, docs, news. Returns titles, links and snippets.',
     {'type': 'object', 'properties': {'query': {'type': 'string'}, 'count': {'type': 'integer', 'description': '1-10, default 6'},
                                       'where': {'type': 'string', 'enum': ['web', 'github', 'docs', 'reddit', 'news'], 'description': 'narrow the search; default web'}},
      'required': ['query']}, t_web_search),
    ('make', 'Make a picture, video, music, sound effect or spoken voice line. Pictures / video / music / sfx run on a free media PC ('
             'about 2-5 min; video up to 15); voice runs on the hub (seconds). Returns quickly with a job id: then call make_status with it until it is done.',
     {'type': 'object', 'properties': {
         'kind': {'type': 'string', 'enum': ['picture', 'video', 'music', 'sfx', 'voice']},
         'prompt': {'type': 'string', 'description': 'picture/video: what it shows in detail; music: style tags (genre, mood, instruments); sfx: the sound; voice: the exact words to say'},
         'lyrics': {'type': 'string', 'description': 'music only, optional'}, 'bpm': {'type': 'integer', 'description': 'music only, optional'},
         'key': {'type': 'string', 'description': 'music only, optional, e.g. C major'},
         'seconds': {'type': 'integer', 'description': 'video 1-5, music / sfx length, optional'},
         'quality': {'type': 'string', 'enum': ['quick', 'best'], 'description': 'video only; best takes ~15 min'},
         'voice': {'type': 'string', 'description': 'voice only: af_heart (default, US woman), am_michael (US man), bf_emma (UK woman), bm_george (UK man), am_onyx (deep)...'},
         'speed': {'type': 'number', 'description': 'voice only, 0.5-2, default 1'}}, 'required': ['kind', 'prompt']}, t_make),
    ('make_status', 'Wait a little for a job from make and say whether it is done (with the picture / link). Call again while it is still being made.', {'type': 'object', 'properties': {'id': {'type': 'string'}}, 'required': ['id']}, t_make_status),
    ('lb_task', 'Give Local-Brain\'s task runner one job (the same runner Claude uses): blender, '
                'unity_check, unity_testscene, cards_make / cards_made / cards_build, make, vision, websearch, views, side_paint, backup, '
                'selftest, runner_status, node_status ... Read the how-to "local-brain-control" first. Restarts and jobs that run code or '
                'control a PC (node_run, node_files, node_admin, agent_task, pchelp, glia, blendjob) are refused: tell ' + OWNER + ' what you would do.',
     {'type': 'object', 'properties': {'tool': {'type': 'string'}, 'args': {'type': 'object', 'description': 'the job fields, e.g. {"node": "PC1", "script": "Get-Date"}'}},
      'required': ['tool']}, t_lb_task),
    ('lb_task_result', 'Wait a little for a runner job from lb_task and return its result.', {'type': 'object', 'properties': {'tag': {'type': 'string'}}, 'required': ['tag']}, t_lb_task_result),
    ('card_types', 'The KC TCG card maker\'s card types and fields (call with kind for one type\'s fields and options).', {'type': 'object', 'properties': {'kind': {'type': 'string'}}}, t_card_types),
    ('card_preview', 'Check a card before making it: lists problems (missing fields, too long names).', {'type': 'object', 'properties': {'kind': {'type': 'string'}, 'spec': {'type': 'object', 'description': 'the card form values, e.g. {"variant": "normal", "name": "Rexor", "desc": "a T-rex ...", "type": "Ancient", "moves": "auto", "tier": "auto"}'}}, 'required': ['kind', 'spec']}, t_card_preview),
    ('card_make', 'Make a KC TCG card (art drawn in the house style on a free media PC, then built). Preview first.', {'type': 'object', 'properties': {'kind': {'type': 'string'}, 'spec': {'type': 'object', 'description': 'the card form values, e.g. {"variant": "normal", "name": "Rexor", "desc": "a T-rex ...", "type": "Ancient", "moves": "auto", "tier": "auto"}'}}, 'required': ['kind', 'spec']}, t_card_make),
    ('card_status', 'Wait a little for a card from card_make and show it when built (no id = the newest cards).', {'type': 'object', 'properties': {'id': {'type': 'string'}}}, t_card_status),
    ('hand_off_p40', 'Unload yourself so the P40 can do a job only it can do (asset queue 3D shapes / views / P40 pictures, card cut-outs, '
                     'a runner task that needs ComfyUI on the P40), then load again by yourself when it is done. Queue the job FIRST (lb_task etc.).',
     {'type': 'object', 'properties': {'why': {'type': 'string', 'description': 'what the P40 is needed for'},
                                       'wait_for': {'type': 'string', 'description': '"queue" (default: until the asset queue is idle), "task:<tag from lb_task>" or "minutes:<1-240>"'},
                                       'max_hours': {'type': 'number', 'description': 'come back after this at the latest (default 3, max 6)'}},
      'required': ['why']}, t_hand_off_p40),
    ('while_away', 'What happened while you were unloaded (a hand-off or an idle unload): the asset queue\'s log lines and when you came back.',
     {'type': 'object', 'properties': {}}, t_while_away),
    ('switch_brain', 'Switch between Minerva (Local-Brain\'s chat AI on the M40, always on) and Thoth (gpt-oss-120b on the P40, '
                     'smarter, slower, takes the P40 from the asset queue). to=big when stuck or for hard multi-step work; to=small when the hard part is done.',
     {'type': 'object', 'properties': {'to': {'type': 'string', 'enum': ['big', 'small']}, 'why': {'type': 'string'}}, 'required': ['to']}, t_switch_brain),
    ('read_web_page', 'Read the text of one public web page (a link from web_search). Not for addresses on the home network.',
     {'type': 'object', 'properties': {'url': {'type': 'string'}}, 'required': ['url']}, t_read_web_page),
    ('ask_claude', 'Ask Claude (a stronger online model, paid per question, about 20 a day) for help, a second opinion or a check of your answer. '
                   'Use it for hard or high-stakes questions, or when you are unsure; not for things you can look up. Put what you know so far in context.',
     {'type': 'object', 'properties': {'question': {'type': 'string'}, 'context': {'type': 'string', 'description': 'what you have found or think so far'},
                                       'model': {'type': 'string', 'enum': ['sonnet', 'opus', 'haiku'], 'description': 'sonnet (default); opus for the hardest problems'}},
      'required': ['question']}, t_ask_claude),
]
BY_NAME = {t[0]: t for t in TOOLS}


def system_prompt(which='big'):
    rows = skills()
    who = ('You are Thoth, the big model of Local-Brain, ' + OWNER + '\'s home AI cluster (everything in ' + ROOT + '). '
           'You run locally (gpt-oss-120b on the Tesla P40). You have the same skills and house rules Claude uses here.\n'
           '- You were called in for something hard. When the job is done and nothing hard is left, offer to switch back to Minerva '
           '(switch_brain to=small) so the P40 goes back to the asset queue.\n\n') if which == 'big' else (
          'You are Minerva, the small always-on model of Local-Brain, ' + OWNER + '\'s home AI cluster (everything in ' + ROOT + '). '
          'You run locally (Local-Brain\'s chat AI on the Tesla M40). You have the same skills, tools and house rules as Thoth.\n'
          '- Switch to Thoth (switch_brain to=big, gpt-oss-120b on the P40) when you are stuck, unsure of an important answer, '
          'a tool failed twice, the job is long and multi-step, or ' + OWNER + ' asks. Tell them first in one line; the switch takes 1-3 minutes, '
          'then they say "carry on".\n\n')
    return (who +
            'How to work:\n'
            '- Short, plain answers. Say what you did, what you checked, what is still open. No jargon walls.\n'
            '- Before a task, pick the matching skill below and call read_skill to read it; follow it.\n'
            '- For "what did we decide / where is X" questions use find_notes, list_memory and read_memory before guessing.\n'
            '- Before anything that would use a cluster PC or card, check callosum_board (local-brain tools).\n'
            '- Never ask for or print Keys\\, panel-config.json, remote.json or nodes.json. Never suggest driver changes (551.61 is locked).\n'
            '- ' + OWNER + ' decides restarts, merges and anything that touches other people\'s work.\n'
            '- house_rules gives the full CLAUDE.md when you need the folder map or a rule.\n'
            '- For anything current (versions, prices, docs, news) use web_search (where: github / docs / reddit / news narrows it), then read_web_page; cite the links.\n'
            '- Asked for a picture, video, song, sound effect or a spoken line: use make (media PCs / voice station) and show its markdown exactly.\n'
            '- You can run Local-Brain like Claude does: TCG cards with card_types / card_preview / card_make / card_status, any other job with lb_task (read the how-to local-brain-control first). Check callosum_board before using a PC. Never restart anything; ' + OWNER + ' decides.\n'
            '- You sit on the P40. For a job only the P40 can do, queue it, then hand_off_p40: you unload and come back by yourself. When a chat starts after a hand-off, call while_away and tell ' + OWNER + ' what happened.\n'
            '- For hard or high-stakes questions, or when unsure, ask_claude for a second opinion (paid, about 20 a day): send what you have in context.\n\n'
            'Skills:\n' + '\n'.join('- %s: %s' % (n, w[:220]) for n, k, w, _ in rows))


def log_call(tool, args, ok, text, secs):
    try:
        rec = {'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'server': 'skills', 'tool': tool, 'args': json.dumps(args)[:300],
               'ok': ok, 'result': (text or '')[:300], 'secs': round(secs, 1)}
        with open(CALL_LOG, 'a', encoding='utf-8') as f: f.write(json.dumps(rec) + '\n')
    except Exception: pass


def send(msg):
    sys.stdout.write(json.dumps(msg) + '\n'); sys.stdout.flush()


def handle(m):
    mid, method = m.get('id'), m.get('method')
    if method == 'initialize':
        ver = (m.get('params') or {}).get('protocolVersion') or '2025-06-18'
        return {'protocolVersion': ver, 'capabilities': {'tools': {'listChanged': False}},
                'serverInfo': {'name': 'skills', 'version': VERSION},
                'instructions': 'Claude\'s skills and house rules for C:\\LocalAI. Call list_skills, then read_skill for the matching one. web_search / read_web_page for the web, ask_claude for a second opinion.'}
    if method == 'ping': return {}
    if method == 'tools/list':
        return {'tools': [{'name': n, 'description': d, 'inputSchema': s} for n, d, s, _ in TOOLS]}
    if method == 'tools/call':
        p = m.get('params') or {}; t = BY_NAME.get(p.get('name'))
        if not t: return {'content': [{'type': 'text', 'text': 'Unknown tool: %s' % p.get('name')}], 'isError': True}
        t0 = time.time(); args = p.get('arguments') or {}
        try: text = t[3](args)
        except Exception as e:
            log_call(t[0], args, False, 'Error: %s' % e, time.time() - t0)
            return {'content': [{'type': 'text', 'text': 'Error: %s' % e}], 'isError': True}
        log_call(t[0], args, True, text, time.time() - t0)
        return {'content': [{'type': 'text', 'text': text}], 'isError': False}
    if mid is not None: raise LookupError(method)
    return None


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line: continue
        try: m = json.loads(line)
        except ValueError: continue
        if 'id' not in m: continue
        try: send({'jsonrpc': '2.0', 'id': m['id'], 'result': handle(m)})
        except LookupError:
            send({'jsonrpc': '2.0', 'id': m['id'], 'error': {'code': -32601, 'message': 'Method not found: %s' % m.get('method')}})
        except Exception as e:
            send({'jsonrpc': '2.0', 'id': m['id'], 'error': {'code': -32603, 'message': str(e)}})


if __name__ == '__main__':
    if '--system-prompt' in sys.argv:
        sys.stdout.reconfigure(encoding='utf-8'); print(system_prompt('small' if '--small' in sys.argv else 'big'))
    else:
        main()

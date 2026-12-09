# 90o_intranet.py - the intranet drop folder and local web pictures (Nov 30, local-web branch; the owner: "make sure pictures are
# included if they go with the data bases i also want a way for me to tell local brain i added info to the cluster so it can add
# it to the intranet search").
# Drop folder: <cluster share>\Intranet (N:\Intranet), see Tools\Kiwix\intranet.py, which does the scan for the panel, the .bat
# and Kiwix-Server-Start alike. Three ways to say "I added info":
#   - "/added" or "I added info / files / books to the cluster" in a chat (the owner only): rescans and lists what is new
#   - Tools\Kiwix\Add-To-Intranet.bat (drag files onto it, or just run it)
#   - nothing: the panel rescans every INTRANET_EVERY seconds and writes what it found to the panel log
# .zim books -> kiwix-serve's library.xml (live, --monitorLibrary). Documents -> the "Intranet" library, which the local web
# search also reads (its passages come first, at most two, before the kiwix books).
# /localweb/<path>: kiwix-serve's pages and pictures through the panel, so a picture shows on the chat page from any PC.
# Dec 1 (intranet-drives branch): whole Z440 drives (N:\Drives\<L>-<name>, picked with the Cortex drive picker on the Z440):
# their .zim books join the local web, their search folders become libraries "Drive <L>" that the local web search reads
# with the Intranet library. "/drives" in a chat lists them; "/drives pick" opens the picker on the Z440's screen (the
# Cortex node's pick_intranet_drives action, also a button on the Cortex card in Nodes).
INTRANET_EVERY = 300
INTRANET = {'last': None, 'lock': threading.Lock()}
INTRANET_RE = re.compile(r"(?is)^\s*(?:/added|/intranet)\b|^\s*(?:i|we)(?:'ve|\s+have)?\s+(?:just\s+)?(?:added|put|dropped|copied|saved|uploaded)\s+"
                         r"(?:(?:some|new|more|the|a\s+few|a\s+bunch\s+of)\s+)*(?:info|information|files?|stuff|data|docs?|documents?|books?|zims?|pdfs?|datasheets?|manuals?)\b"
                         r".{0,60}?\b(?:cluster|intranet|local web|share|drop folder|n:)")


def intranet_mod():
    """Tools\\Kiwix\\intranet.py, loaded once (KIWIX_HOME from the panel setting local_web_home when one is set)"""
    m = INTRANET.get('mod')
    if m is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location('lb_intranet', J(ROOT, 'Tools', 'Kiwix', 'intranet.py'))
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        m.ROOT = ROOT
        INTRANET['mod'] = m
    if CFG.get('local_web_home'): os.environ['KIWIX_HOME'] = str(CFG['local_web_home'])
    return m


def intranet_scan(force=False):
    """one scan at a time; -> the scan result (intranet.py scan()) with 'text' = the plain-words report"""
    with INTRANET['lock']:
        m = intranet_mod()
        r = m.scan(force=force, site=SITE)
        r['text'] = m.summary(r)
        INTRANET['last'] = r
        have = lib_list()
        todo = (['Intranet'] if r.get('docs_new') else []) + [d['lib'] for d in r.get('drives') or [] if d.get('lib') and d.get('docs_new')]
        todo += [n for n in r.get('drive_libs_changed') or [] if n not in todo]
        for n in todo:
            if n not in have: continue
            try: lib_index(n)                                               # read the new documents now, not at the first question
            except Exception as e: plog('intranet: library %s index failed: %r' % (n, e))
        if r.get('zims_new') or r.get('docs_new') or r.get('pics_new') or r.get('zims_bad') or r.get('drive_docs_new'):
            plog('intranet: ' + r['text'].replace('\n', ' | '))
        return r


def intranet_libs():
    """the Intranet library plus one "Drive <L>" library per Z440 drive with search folders"""
    return [n for n in lib_list() if n == 'Intranet' or re.fullmatch(r'Drive [A-Z]', n)]


def intranet_doc_hits(q, k=2):
    """the best passages from the Intranet and drive libraries as local web results (only real matches)"""
    hits = []
    for n in intranet_libs():
        try: hits += [(sc, ch, n) for sc, ch in bm25_top(lib_index(n), q, k * 3, 9000)]
        except Exception as e: plog('intranet search (%s) failed: %r' % (n, e))
    hits.sort(key=lambda x: -x[0])
    words = [w for w in lib_words(q) if len(w) > 2] or lib_words(q)
    need = max(1, (len(words) + 1) // 2)
    out, seen = [], set()
    for sc, ch, n in hits:
        low = ch['text'].lower()
        if ch['file'] in seen or sum(1 for w in words if w in low) < need: continue
        seen.add(ch['file'])
        out.append({'title': os.path.basename(ch['file']), 'url': ch['file'], 'snippet': ' '.join(ch['text'].split())[:300],
                    'text': ch['text'][:2500], 'book': 'Intranet library' if n == 'Intranet' else 'Z440 %s library' % n})
        if len(out) >= k: break
    return out


_local_web_search_kiwix = local_web_search
def local_web_search(q, n=6):
    docs = intranet_doc_hits(q, min(2, n))
    return (docs + _local_web_search_kiwix(q, n))[:n] if docs else _local_web_search_kiwix(q, n)


def localweb_proxy(h, args):
    """GET /localweb/<kiwix path> -> that page or picture from kiwix-serve (content and skin files only)"""
    path = h.path.split('?', 1)[0][len('/localweb'):]
    if not path.startswith(('/content/', '/skin/', '/catalog/')) or '..' in path: return {'_status': 404, 'error': 'not a local web address'}
    base = local_web_url()
    if not base: return {'_status': 404, 'error': 'the local web is off'}
    try:
        with urllib.request.urlopen(base + path, timeout=8) as r:
            data, ct = r.read(20 * 2**20), r.headers.get('Content-Type') or 'application/octet-stream'
    except urllib.error.HTTPError as e: return {'_status': e.code, 'error': 'local web: HTTP %d' % e.code}
    except Exception: return {'_status': 503, 'error': 'the local web (kiwix-serve) is not running: Tools\\Kiwix\\Kiwix-Server-Start.bat'}
    return ('RAW', data, ct)


DRIVES_RE = re.compile(r'(?is)^\s*/drives\b(.*)$')


def drives_picker_node():
    """(node id, name) of an online Cortex that offers the drive picker, else (None, '')"""
    with NODE_LOCK:
        for nid, live in NODES.items():
            b = live.get('beat') or {}
            if node_online(live) and 'pick_intranet_drives' in (b.get('actions') or []): return nid, b.get('name') or nid
    return None, ''


def drives_reply(arg):
    """/drives: the Z440 drives on the intranet; /drives pick (or add): opens the drive picker on the Z440's screen"""
    if re.search(r'(?i)\b(pick|add|change|new|more)\b', arg or ''):
        nid, name = drives_picker_node()
        if not nid: return ('The Cortex (Z440) is not linked right now, or its Neuron is older than the drive picker. On the Z440: '
                            'Cortex window > Volumes tab > Intranet drives, or C:\\Cortex\\profiles\\cortex-z440\\Intranet-Drives.bat.')
        try: node_cmd(nid, 'pick_intranet_drives', {})
        except Exception as e: return 'Could not ask %s: %s' % (name, e)
        return ('The drive picker is opening on %s\'s screen. Say Yes to the admin question there, tick the drives, press Apply, '
                'then type /drives here (or wait for the hourly look).' % name)
    if INTRANET['lock'].acquire(timeout=5):                         # quick: scan() never walks a drive; never wait long
        INTRANET['lock'].release(); r = intranet_scan()
    else: r = INTRANET['last'] or {}
    if r.get('drives'):
        txt = intranet_mod().drives_text(r['drives'])
        if any(not d.get('looked') for d in r['drives']):
            txt += ('\n\nDrives with 0 books may not have been looked through yet: Local-Brain walks each drive in the background, '
                    'one at a time (minutes per big drive), then once an hour. Ask /drives again later.')
    elif r.get('drives_file'): txt = 'No Z440 drives are on the intranet yet.'
    else: txt = 'The drive list (N:\\Drives\\drives.json) cannot be reached: the Z440 is off, or the drive picker has not run yet.'
    return txt + '\n\nTo add or take off drives: type /drives pick (opens the picker on the Z440), or Nodes > Cortex > pick intranet drives.'


_chat_before_intranet = Handler.chat
def intranet_chat(self, b):
    msgs = b.get('messages') or []
    last = next((m.get('content', '') for m in reversed(msgs) if m.get('role') == 'user'), '') or ''
    md = DRIVES_RE.match(last[:300])
    if md and is_owner():
        try: return self.archive_reply(drives_reply(md.group(1)))
        except Exception as e:
            plog('/drives failed: %r' % e); return self.archive_reply('Could not look at the Z440 drives: %s' % e)
    if not (INTRANET_RE.search(last[:300]) and is_owner()): return _chat_before_intranet(self, b)
    try: r = intranet_scan()
    except Exception as e:
        plog('intranet scan failed: %r' % e); return self.archive_reply('Could not look through the intranet folder: %s' % e)
    up = bool(local_web_url()) and bool(_local_web_up())
    tail = '' if up or not r.get('zims_total') else ('\n\nThe local web (kiwix-serve) is not running, so the books are not searchable yet: '
                                                     'double-click Tools\\Kiwix\\Kiwix-Server-Start.bat.')
    return self.archive_reply('Looked through the intranet folder.\n\n' + r['text'] + tail)


def _local_web_up():
    try:
        with urllib.request.urlopen(local_web_url() + '/catalog/v2/entries?count=1', timeout=3) as r: return r.status == 200
    except Exception: return False


def intranet_api(h, args):
    """GET /api/intranet -> the last scan"""
    return INTRANET['last'] or {'text': 'No scan yet.'}


def intranet_api_drives(h, args):
    """GET /api/intranet/drives -> the Z440 drives on the intranet (from the last scan)"""
    r = INTRANET['last'] or {}
    return {'drives': r.get('drives') or [], 'drives_file': r.get('drives_file') or '', 'when': r.get('when')}


def intranet_api_scan(h, args):
    """POST /api/intranet/scan -> scans now (the owner)"""
    if not is_owner(): raise PermissionError('Only the owner can rescan the intranet folder.')
    return intranet_scan()


def intranet_loop():
    time.sleep(120)
    while True:
        try:
            m = intranet_mod()
            if m.look_at_drives(site=SITE): plog('intranet: looked through Z440 drives')     # slow, outside the scan lock
        except Exception as e: plog('intranet drive look: %r' % e)
        try: intranet_scan()
        except Exception as e: plog('intranet scan: %r' % e)
        time.sleep(INTRANET_EVERY)


Handler.chat = intranet_chat
ext_route('GET', '/localweb/', localweb_proxy, prefix=True)
ext_route('GET', '/api/intranet', intranet_api)
ext_route('GET', '/api/intranet/drives', intranet_api_drives)
ext_route('POST', '/api/intranet/scan', intranet_api_scan)
ext_background(intranet_loop)

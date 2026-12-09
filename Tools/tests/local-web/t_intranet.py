# t_intranet.py - Nov 30 (local-web branch). The intranet drop folder (Tools\Kiwix\intranet.py), live pickup by kiwix-serve
# (--monitorLibrary), pictures in local web results and through /localweb/, and the "/added" chat command (Panel\parts\90o_intranet.py).
# Runs its own kiwix-serve on a spare port with a throw-away library, drop folder and Library: never touches the real ones.
# Needs: D:\LocalAI-Data\kiwix\bin (kiwix-tools), the NHS .zim in D:\LocalAI-Data\Reference, and a small Wikipedia "maxi" test book
# (pictures): D:\LocalAI-Data\kiwix\_test\wikipedia_en_ray-charles_maxi_2026-10.zim (download.kiwix.org/zim/wikipedia/).
import os, re, shutil, subprocess, sys, tempfile, threading, time, urllib.request, urllib.parse, urllib.error, importlib.util, json
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
KHOME = r'D:\LocalAI-Data\kiwix'
REF = r'D:\LocalAI-Data\Reference'
TESTZIM = os.path.join(KHOME, '_test', 'wikipedia_en_ray-charles_maxi_2026-10.zim')
PORT = 8198
ok = bad = 0
def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1; print('  ok   ' + name)
    else: bad += 1; print('  FAIL ' + name + ('  (' + str(extra)[:300] + ')' if extra else ''))
def get(url, t=5):
    with urllib.request.urlopen(url, timeout=t) as r: return r.read()

tmp = tempfile.mkdtemp(prefix='lb-intranet-')
home, root, drop = os.path.join(tmp, 'kiwix'), os.path.join(tmp, 'root'), os.path.join(tmp, 'share', 'Intranet')
os.makedirs(os.path.join(tmp, 'share')); os.makedirs(root)
shutil.copytree(os.path.join(KHOME, 'bin'), os.path.join(home, 'bin'))
os.environ.update(KIWIX_HOME=home, KIWIX_ZIMS=REF, LOCALAI_ROOT=root)
os.environ.pop('INTRANET_DIR', None)
spec = importlib.util.spec_from_file_location('intranet', os.path.join(REPO, 'Tools', 'Kiwix', 'intranet.py'))
I = importlib.util.module_from_spec(spec); spec.loader.exec_module(I)
SITE = {'storage': {'brain_mirror': [os.path.join(tmp, 'share', 'Brain')]}}       # no "intranet" key: <share>\Intranet from brain_mirror
srv = None
try:
    print('== the drop folder')
    check('found beside the brain mirror on the share and created', I.drop_dir(SITE) == drop and os.path.isdir(drop), I.drop_candidates(SITE))
    check('README in it', os.path.exists(os.path.join(drop, 'README.txt')))
    check('site.json storage.intranet wins', I.drop_candidates({'storage': {'intranet': ['X:\\Here'], 'brain_mirror': ['Y:\\Brain']}})[0] == 'X:\\Here')

    print('== first scan: the Reference books')
    r = I.scan(site=SITE)
    check('library.xml built with the NHS book', r['library_rebuilt'] and r['zims_total'] >= 1 and any('nhs.uk' in z for z in r['zims_new']), r)
    check('Intranet library links the drop folder', json.load(open(os.path.join(root, 'Library', 'Intranet', 'library.json')))['links'] == [drop])
    srv = subprocess.Popen([os.path.join(home, 'bin', 'kiwix-serve.exe'), '--library', os.path.join(home, 'library.xml'), '--port', str(PORT),
                            '--address', '127.0.0.1', '--monitorLibrary'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(20):
        try: get('http://127.0.0.1:%d/catalog/v2/entries?count=1' % PORT); break
        except Exception: time.sleep(0.5)
    before = get('http://127.0.0.1:%d/search?format=xml&pattern=ray%%20charles%%20piano' % PORT).decode('utf-8', 'replace')
    check('test server: no Ray Charles book yet', 'ray-charles' not in before)

    print('== drop files in, say "I added info"')
    md = os.path.join(tmp, 'zorbulator-notes.md')
    open(md, 'w', encoding='utf-8').write('# Zorbulator\n\nThe zorbulator flux coil is calibrated at 42 volts with the blue probe.\n')
    pic = os.path.join(tmp, 'zorbulator-board.jpg'); open(pic, 'wb').write(b'\xff\xd8\xff\xe0fakejpeg')
    got = I.add_files([TESTZIM, md, pic], site=SITE)
    check('three files copied into the drop folder', len(got) == 3 and all(os.path.exists(os.path.join(drop, os.path.basename(x))) for x in (TESTZIM, md, pic)), got)
    check('copying again skips them', I.add_files([TESTZIM, md], site=SITE) == [])
    r = I.scan(site=SITE)
    txt = I.summary(r)
    check('new book reported', [os.path.basename(z) for z in r['zims_new']] == [os.path.basename(TESTZIM)], r['zims_new'])
    check('new document and picture reported', len(r['docs_new']) == 1 and len(r['pics_new']) == 1, r)
    check('report names them', 'wikipedia_en_ray-charles_maxi' in txt and 'zorbulator-notes.md' in txt and 'zorbulator-board.jpg' in txt, txt)
    found = ''
    for _ in range(30):                                                    # --monitorLibrary: no restart needed
        found = get('http://127.0.0.1:%d/search?format=xml&pattern=ray%%20charles%%20piano' % PORT).decode('utf-8', 'replace')
        if 'ray-charles' in found: break
        time.sleep(1)
    check('kiwix-serve picked the new book up live (no restart)', 'ray-charles' in found)
    r = I.scan(site=SITE)
    check('scan again: nothing new', not (r['zims_new'] or r['docs_new'] or r['pics_new']) and 'Nothing new' in I.summary(r), I.summary(r))
    open(os.path.join(drop, 'half-copied.zim'), 'wb').write(b'not a zim yet')
    r = I.scan(site=SITE)
    check('an unreadable .zim is reported, the rest still served', [os.path.basename(z) for z in r['zims_bad']] == ['half-copied.zim'] and r['zims_total'] >= 2, r)
    os.remove(os.path.join(drop, 'half-copied.zim'))

    print('== pictures in local web results')
    src40 = open(os.path.join(REPO, 'Panel', 'parts', '40_chat_workspaces_library.py'), encoding='utf-8').read()
    web = src40[src40.index('# ----------------------------------------------------------------------------- web search for any chat model'):
                src40.index('# ----------------------------------------------------------------------------- Library: your documents')]
    lib = '\n'.join(l for l in src40.split('\n') if re.match(r'(_WORD|LIB_STOP|def lib_words)\b', l))
    CFG = {'online': False, 'local_web_url': 'http://127.0.0.1:%d' % PORT}
    G = {'__name__': 'lw', 're': re, 'time': time, 'threading': threading, 'urllib': urllib, 'json': json, 'CFG': CFG, 'plog': print,
         'usage_add': lambda *a, **k: None, 'online_now': lambda: False, 'internet_search': lambda q, n=6: ([], '')}
    exec(compile(lib + '\n' + web, '40-web', 'exec'), G)
    res, eng = G['web_search']('Ray Charles piano')
    pics = [x for x in res if x.get('image')]
    check('Wikipedia maxi results carry a picture', eng == 'Local web (Kiwix)' and pics, [(x['title'], x.get('image')) for x in res])
    if pics:
        p0 = pics[0]
        check('picture is a real image file in the book', re.search(r'\.(jpe?g|png|webp|gif)$', p0['image'], re.I) and get(p0['image'])[:3] in (b'\xff\xd8\xff', b'\x89PN', b'RIF', b'GIF'), p0['image'])
        check('panel address is /localweb/content/...', p0['picture'].startswith('/localweb/content/'), p0['picture'])
        check('stars and autographs skipped', not re.search(r'(?i)star_full|autograph', p0['image']), p0['image'])
    res, eng = G['web_search']('ibuprofen side effects')
    check('NHS pages: no picture (the outside logo is not used)', res and not any(x.get('image') for x in res), [x.get('image') for x in res])
    ctx, hits = G['web_context']('Ray Charles piano')
    check('the AI is told the picture address', 'Picture: /localweb/content/' in ctx and 'on a line of its own' in ctx, ctx[:400])

    print('== the panel part: /added, intranet documents, /localweb/')
    src90 = open(os.path.join(REPO, 'Panel', 'parts', '90o_intranet.py'), encoding='utf-8').read()
    REPLIES, ROUTES, BG = [], {}, []
    class Handler:
        def chat(self, b): REPLIES.append(('model', b)); return 'model'
        def archive_reply(self, text): REPLIES.append(('reply', text))
    chunks = [{'file': os.path.join(drop, 'zorbulator-notes.md'), 'text': 'The zorbulator flux coil is calibrated at 42 volts with the blue probe.'},
              {'file': os.path.join(drop, 'other.md'), 'text': 'Nothing about that here, just tomatoes.'}]
    OWNER = {'v': True}
    G.update({'Handler': Handler, 'J': os.path.join, 'ROOT': root, 'os': os, 'SITE': SITE, 'is_owner': lambda: OWNER['v'],
              'lib_list': lambda: ['Intranet'], 'lib_index': lambda n: {'chunks': chunks},
              'bm25_top': lambda idx, q, k=8, budget=0: [(1.0, c) for c in idx['chunks']][:k],
              'ext_route': lambda m, p, fn, prefix=False: ROUTES.__setitem__((m, p), fn), 'ext_background': BG.append})
    exec(compile(src90, '90o', 'exec'), G)
    G['INTRANET']['mod'] = I                                            # the module loaded above (throw-away folders)
    RE = G['INTRANET_RE']
    for s in ('/added', 'I added info to the cluster', 'i just put some new pdfs on the share', 'We added books to the intranet',
              "I've copied datasheets into N:"):
        check('command: "%s"' % s, RE.search(s))
    for s in ('what did I add to my salad', 'I added salt to the soup', 'how does the cluster share work'):
        check('not a command: "%s"' % s, not RE.search(s))
    h = Handler()
    G['intranet_chat'](h, {'messages': [{'role': 'user', 'content': 'I added info to the cluster'}]})
    check('"I added info" rescans and answers with the report', REPLIES and REPLIES[-1][0] == 'reply' and 'Looked through the intranet folder' in REPLIES[-1][1]
          and 'In total:' in REPLIES[-1][1], REPLIES[-1:])
    OWNER['v'] = False
    G['intranet_chat'](h, {'messages': [{'role': 'user', 'content': '/added'}]})
    check('a guest\'s "/added" goes to the model, no scan', REPLIES[-1][0] == 'model')
    OWNER['v'] = True
    G['intranet_chat'](h, {'messages': [{'role': 'user', 'content': 'how do tomatoes grow'}]})
    check('other messages go to the model', REPLIES[-1][0] == 'model')
    res, eng = G['web_search']('zorbulator flux coil calibration')
    check('intranet document comes first in the local web', res and res[0]['title'] == 'zorbulator-notes.md' and res[0].get('text'), res[:1])
    check('unrelated document left out', not any(x['title'] == 'other.md' for x in res))
    ctx, hits = G['web_context']('zorbulator flux coil calibration')
    check('its passage reaches the AI without reading a web page', '42 volts' in ctx and not hits[0].get('error'), ctx[:300])
    class Req:
        def __init__(s, p): s.path = p
    if pics:
        out = ROUTES[('GET', '/localweb/')](Req(p0['picture']), {})
        check('/localweb/ hands out the picture', isinstance(out, tuple) and out[0] == 'RAW' and out[2].startswith('image/') and len(out[1]) > 1000, out[2:] if isinstance(out, tuple) else out)
    out = ROUTES[('GET', '/localweb/')](Req('/localweb/../Keys/x'), {})
    check('/localweb/ refuses anything but book content', isinstance(out, dict) and out.get('_status') == 404)
    check('auto rescan registered', len(BG) == 1 and G['INTRANET_EVERY'] <= 600)
finally:
    if srv: srv.terminate(); srv.wait(10)
    shutil.rmtree(tmp, ignore_errors=True)
print('\n%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)

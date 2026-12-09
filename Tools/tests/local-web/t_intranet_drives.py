# t_intranet_drives.py - Dec 1 (intranet-drives branch). Whole Z440 drives on the intranet, end to end on the Dell:
#   the Cortex drive picker (Neuron\Neuron\profiles\cortex-z440\intranet-drives.ps1, -Apply / -List, no window, no admin) links a
#   FAKE drive (a subst letter over a throw-away folder) into a throw-away cluster share, then the intranet scan
#   (Tools\Kiwix\intranet.py) finds its .zim book and search-folder documents, makes library "Drive <L>", and the panel part
#   (Panel\parts\90o_intranet.py) answers /drives, /drives pick and searches the drive library.
# Never touches a real drive, the real cluster share, the real Library or kiwix-serve.
# Needs: D:\LocalAI-Data\kiwix\bin (kiwix-manage) and the small test book D:\LocalAI-Data\kiwix\_test\wikipedia_en_ray-charles_maxi_2026-10.zim
import os, re, json, shutil, subprocess, sys, tempfile, time, importlib.util, threading
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
KHOME = r'D:\LocalAI-Data\kiwix'
TESTZIM = os.path.join(KHOME, '_test', 'wikipedia_en_ray-charles_maxi_2026-10.zim')
PICKER = os.path.join(REPO, 'Neuron', 'Neuron', 'profiles', 'cortex-z440', 'intranet-drives.ps1')
ok = bad = 0
def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1; print('  ok   ' + name)
    else: bad += 1; print('  FAIL ' + name + ('  (' + str(extra)[:400] + ')' if extra else ''))
def ps(*args):
    r = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', PICKER] + list(args), capture_output=True, text=True, timeout=120)
    return r.returncode, (r.stdout or '') + (r.stderr or '')

tmp = tempfile.mkdtemp(prefix='lb-drives-')
share, fake, home, root = (os.path.join(tmp, x) for x in ('share', 'fakedrive', 'kiwix', 'root'))
for d in (os.path.join(share, 'Intranet'), os.path.join(fake, 'Docs', 'Pumps'), os.path.join(fake, 'Media', 'Books'), os.path.join(root, 'Library')): os.makedirs(d)
open(os.path.join(fake, 'Docs', 'Pumps', 'pump-manual.md'), 'w').write('# Irrigation pump\n\nThe quorbex irrigation pump needs a 30 amp breaker and a 10 gauge wire.\n')
open(os.path.join(fake, 'Media', 'movie-notes.txt'), 'w').write('not in the search: outside the search folders')
shutil.copy2(TESTZIM, os.path.join(fake, 'Media', 'Books'))
shutil.copytree(os.path.join(KHOME, 'bin'), os.path.join(home, 'bin'))
L = next(c for c in 'ZYXWVUTSRQP' if not os.path.exists(c + ':\\'))
subprocess.run(['subst', L + ':', fake], check=True)
os.environ.update(KIWIX_HOME=home, KIWIX_ZIMS=os.path.join(tmp, 'noref'), LOCALAI_ROOT=root)
for k in ('INTRANET_DIR', 'INTRANET_DRIVES'): os.environ.pop(k, None)
spec = importlib.util.spec_from_file_location('intranet', os.path.join(REPO, 'Tools', 'Kiwix', 'intranet.py'))
I = importlib.util.module_from_spec(spec); spec.loader.exec_module(I)
I.ROOT = root
SITE = {'storage': {'intranet': [os.path.join(share, 'Intranet')]}}
def choose(drives):
    f = os.path.join(tmp, 'choice.json'); json.dump({'drives': drives}, open(f, 'w')); return ps('-Apply', f, '-Root', share, '-NoAdmin')
def libconf(n):
    try: return json.load(open(os.path.join(root, 'Library', n, 'library.json')))
    except Exception: return {}
try:
    print('== the picker (fake drive %s:)' % L)
    code, out = ps('-List', '-Root', share)
    lst = json.loads(out[out.index('{'):])
    me = [d for d in lst['drives'] if d['letter'] == L]
    sysd = [d for d in lst['drives'] if d['letter'] == os.environ['SystemDrive'][0].upper()]
    check('lists the fake drive, not locked', me and not me[0]['locked'], lst['drives'])
    check('Windows drive is locked (left off)', sysd and sysd[0]['locked'] and 'Windows' in sysd[0]['why'], sysd)
    code, out = choose([{'letter': L, 'mode': 'rw', 'search': ['Docs']}, {'letter': os.environ['SystemDrive'][0], 'mode': 'rw'}])
    check('apply: fake drive on, C: refused', 'on the intranet as N:\\Drives\\%s-' % L in out and 'Windows drive - left off' in out, out)
    j = json.load(open(os.path.join(share, 'Drives', 'drives.json'), encoding='utf-8-sig'))
    link = os.path.join(share, 'Drives', j['drives'][0]['folder'])
    check('drives.json has only the fake drive', [d['letter'] for d in j['drives']] == [L] and isinstance(j['drives'][0]['search'], list), j)
    check('folder link reads the drive', open(os.path.join(link, 'Docs', 'Pumps', 'pump-manual.md')).read().startswith('# Irrigation'))
    open(os.path.join(link, 'written-by-claude.txt'), 'w').write('hello')
    check('writing through the link lands on the drive', os.path.exists(os.path.join(fake, 'written-by-claude.txt')))

    print('== the intranet scan')
    r0 = I.scan(site=SITE)
    check('scan alone never walks a drive (0 books, not looked yet)', r0['drives'][0]['zims'] == 0 and not r0['drives'][0]['looked'] and 'not looked through yet' in I.summary(r0), r0['drives'])
    looked = I.look_at_drives(site=SITE)
    check('look_at_drives walks the drive', looked == [link], looked)
    r = I.scan(site=SITE)
    d0 = (r.get('drives') or [{}])[0]
    check('drive listed, online, read/write', d0.get('letter') == L and d0.get('online') and d0.get('mode') == 'rw', r.get('drives'))
    check('its .zim book goes to the local web', any(os.path.basename(TESTZIM) in z for z in r['zims_new']) and r['library_rebuilt'], r['zims_new'])
    check('library.xml names the book through N:\\Drives', 'ray-charles' in open(os.path.join(home, 'library.xml'), encoding='utf-8').read())
    check('search-folder document counted (and nothing outside it)', d0.get('docs') == 1 and len(r['drive_docs_new']) == 1, r.get('drive_docs_new'))
    conf = libconf('Drive ' + L)
    check('library "Drive %s" links the search folder' % L, conf.get('links') == [os.path.join(link, 'Docs')] and conf.get('managed') == conf.get('links'), conf)
    txt = I.summary(r)
    check('report has the drive line', 'Z440 drives on the intranet (1)' in txt and 'read/write' in txt and 'Drive ' + L in txt, txt)
    at = d0.get('looked')
    check('a second look within the hour walks nothing', I.look_at_drives(site=SITE) == [])
    r2 = I.scan(site=SITE)
    check('second scan reports nothing new', r2['drives'][0]['looked'] == at and not r2['zims_new'] and not r2['drive_docs_new'], r2['drives'])
    check('...and still serves its book', r2['zims_total'] == r['zims_total'])

    print('== he links a folder himself, then changes the search folders')
    conf['links'].append(r'X:\his own folder'); json.dump(conf, open(os.path.join(root, 'Library', 'Drive ' + L, 'library.json'), 'w'))
    code, out = choose([{'letter': L, 'mode': 'ro', 'search': ['Media']}])
    check('changed search folders make the drive due again', I.look_at_drives(site=SITE) == [link])
    r3 = I.scan(site=SITE)
    conf = libconf('Drive ' + L)
    check('search folder swapped, his own link kept', conf.get('links') == [r'X:\his own folder', os.path.join(link, 'Media')], conf)
    check('mode now read only, drive looked at again', r3['drives'][0]['mode'] == 'ro' and r3['drives'][0]['looked'] != at, r3['drives'])

    print('== Z440 off (drives.json unreachable)')
    os.rename(os.path.join(share, 'Drives'), os.path.join(share, 'Drives-off'))
    r4 = I.scan(site=SITE)
    check('no drives, library left alone', r4['drives'] == [] and libconf('Drive ' + L).get('links') == conf['links'], (r4['drives'], libconf('Drive ' + L)))
    os.rename(os.path.join(share, 'Drives-off'), os.path.join(share, 'Drives'))

    print('== the panel part')
    src90 = open(os.path.join(REPO, 'Panel', 'parts', '90o_intranet.py'), encoding='utf-8').read()
    REPLIES, ROUTES, CMDS = [], {}, []
    class Handler:
        def chat(self, b): REPLIES.append(('model', b)); return 'model'
        def archive_reply(self, text): REPLIES.append(('reply', text))
    LIBS = {'Intranet': [{'file': 'x.md', 'text': 'tomatoes and beans'}],
            'Drive ' + L: [{'file': os.path.join(link, 'Docs', 'Pumps', 'pump-manual.md'), 'text': 'The quorbex irrigation pump needs a 30 amp breaker.'}]}
    NODES = {'n1': {'beat': {'name': 'STORAGE-PC', 'actions': ['read_drives_now', 'pick_intranet_drives']}}}
    G = {'threading': threading, 're': re, 'time': time, 'os': os, 'json': json, 'Handler': Handler, 'J': os.path.join, 'ROOT': root, 'SITE': SITE,
         'is_owner': lambda: True, 'plog': lambda m: None, 'CFG': {}, 'lib_list': lambda: sorted(LIBS) + ['Other'],
         'lib_index': lambda n: {'chunks': LIBS[n]}, 'lib_words': lambda t: re.findall(r'\w+', t.lower()),
         'bm25_top': lambda idx, q, k=8, budget=0: [(2.0 if 'quorbex' in c['text'] else 0.5, c) for c in idx['chunks']][:k],
         'local_web_search': lambda q, n=6: [], 'ext_route': lambda m, p, fn, prefix=False: ROUTES.__setitem__((m, p), fn),
         'ext_background': lambda fn: None, 'NODES': NODES, 'NODE_LOCK': threading.Lock(), 'node_online': lambda live: True,
         'node_cmd': lambda nid, a, args=None: CMDS.append((nid, a)) or 'sent', 'local_web_url': lambda: ''}
    exec(compile(src90, '90o', 'exec'), G)
    G['INTRANET']['mod'] = I
    check('drive library is an intranet library, "Other" is not', G['intranet_libs']() == ['Drive ' + L, 'Intranet'], G['intranet_libs']())
    hits = G['intranet_doc_hits']('quorbex irrigation pump breaker')
    check('local web search finds the drive document', hits and hits[0]['title'] == 'pump-manual.md' and 'Drive ' + L in hits[0]['book'], hits)
    h = Handler()
    G['intranet_chat'](h, {'messages': [{'role': 'user', 'content': '/drives'}]})
    check('/drives lists the drive', REPLIES[-1][0] == 'reply' and 'Z440 drives on the intranet (1)' in REPLIES[-1][1] and 'read only' in REPLIES[-1][1], REPLIES[-1:])
    G['INTRANET']['lock'].acquire(); t0 = time.time()
    G['intranet_chat'](h, {'messages': [{'role': 'user', 'content': '/drives'}]})
    G['INTRANET']['lock'].release()
    check('/drives answers within seconds while the intranet is busy (from the last scan)', time.time() - t0 < 7 and 'Z440 drives on the intranet (1)' in REPLIES[-1][1], (time.time() - t0, REPLIES[-1:]))
    G['intranet_chat'](h, {'messages': [{'role': 'user', 'content': '/drives pick'}]})
    check('/drives pick asks the Cortex to open the picker', CMDS == [('n1', 'pick_intranet_drives')] and 'opening on STORAGE-PC' in REPLIES[-1][1], (CMDS, REPLIES[-1:]))
    check('/api/intranet/drives answers', ROUTES[('GET', '/api/intranet/drives')](None, {})['drives'][0]['letter'] == L)

    print('== taken off')
    code, out = choose([])
    check('picker: link removed, drive files untouched', 'taken off the intranet (files untouched)' in out and not os.path.exists(link)
          and os.path.exists(os.path.join(fake, 'Docs', 'Pumps', 'pump-manual.md')) and os.path.exists(os.path.join(fake, 'Media', 'Books', os.path.basename(TESTZIM))), out)
    r5 = I.scan(site=SITE)
    conf = libconf('Drive ' + L)
    check('scan: no drives, book gone from the local web', r5['drives'] == [] and r5['zims_total'] == 0, r5)
    check('library keeps only his own link', conf.get('links') == [r'X:\his own folder'] and conf.get('managed') == [], conf)
finally:
    subprocess.run(['subst', L + ':', '/d'])
    shutil.rmtree(tmp, ignore_errors=True)
print('\n%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)

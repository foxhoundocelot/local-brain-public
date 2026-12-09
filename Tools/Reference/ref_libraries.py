# Reference libraries for Local-Brain's RAG search: downloads free medical and plant reference sets and turns them into
# plain .md files in C:\LocalAI\Library\Medical and C:\LocalAI\Library\Plants (one file per article). The panel picks the
# folders up on its own (word search at once, meaning search fills in the background).
#   Medical: MedlinePlus health topics (US National Library of Medicine, public domain, ~1,000 topics)
#            + NHS medicines A-Z (nhs.uk, via the Kiwix offline copy)
#   Plants:  Wikipedia articles in the edible / medicinal / poisonous plant and fungi categories (CC BY-SA)
#   --wikimed: also downloads Wikipedia Medicine with pictures (~1.9 GB .zim) for Kiwix / the local web search only
#              (too big for the library: 5,000 files max). The NHS .zim keeps its pictures too (D:\LocalAI-Data\Reference).
#   --farm: farming and livestock sets as .zim files (with pictures) for Kiwix / the local web search, ~6 GB:
#           Gutenberg agriculture shelf (crops, soil, livestock, poultry, bees, vet care; public-domain books), Appropedia,
#           Gardenology, Gardening + Sustainability Stack Exchange, food preparation and preserving (zimgit)
#   --wikipedia: full English Wikipedia with pictures (~127 GB .zim)
#   --zim-dir: where the big .zim sets go (default D:\LocalAI-Data\Reference; N:\Intranet = the cluster drive, searched live)
#   Plants get each article's main picture in Library\Plants\pictures, named in the article ("Picture: ...").
# Run it with Get-Reference-Libraries.bat (makes its own venv on D: with libzim).
import argparse, html, html.parser, json, os, re, sys, time, urllib.parse, urllib.request, zipfile
import xml.etree.ElementTree as ET

LIB = r'C:\LocalAI\Library'
RAW = r'D:\LocalAI-Data\Reference'
UA = {'User-Agent': 'LocalLibraryBuilder/1.0 (offline reference library; personal use)'}
KIWIX = 'https://download.kiwix.org/zim/'
PLANT_CATS = {'Edible_plants': 'edible plant', 'Medicinal_plants': 'medicinal plant',               'Plants_used_in_traditional_Native_American_medicine': 'medicinal plant (Native American use)',
              'Leaf_vegetables': 'edible plant (leaf vegetable)', 'Edible_nuts_and_seeds': 'edible plant (nuts and seeds)',
              'Edible_fungi': 'edible fungus', 'Poisonous_fungi': 'poisonous fungus', 'Deadly_fungi': 'DEADLY fungus'}
POISON_LIST = 'List of poisonous plants'
SKIP_SECTIONS = {'references', 'external links', 'see also', 'further reading', 'notes', 'bibliography', 'sources', 'citations',
                 'gallery', 'footnotes'}

def say(*a): print(*a, flush=True)
def get(url, timeout=120):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r: return r.read()
def download(url, dst):
    """downloads to dst (resumes a .part file); skips when dst is already there"""
    if os.path.isfile(dst): say('  already have', os.path.basename(dst)); return dst
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    part = dst + '.part'; have = os.path.getsize(part) if os.path.isfile(part) else 0
    req = urllib.request.Request(url, headers=dict(UA, **({'Range': 'bytes=%d-' % have} if have else {})))
    with urllib.request.urlopen(req, timeout=120) as r:
        if have and r.status != 206: have = 0
        total = have + int(r.headers.get('Content-Length') or 0)
        with open(part, 'ab' if have else 'wb') as f:
            done, last = have, 0
            while True:
                b = r.read(1 << 20)
                if not b: break
                f.write(b); done += len(b)
                if time.time() - last > 2:
                    last = time.time(); say('  %s  %d / %d MB' % (os.path.basename(dst), done >> 20, total >> 20))
    os.replace(part, dst); return dst
def safe(name): return (re.sub(r'[^A-Za-z0-9 ,()_.\'-]', '_', name).strip(' .') or 'untitled')[:120]
def save(folder, title, text):
    """writes one article; leaves the file alone when nothing changed (keeps the search index warm)"""
    os.makedirs(folder, exist_ok=True)
    p = os.path.join(folder, safe(title) + '.md')
    if os.path.isfile(p):
        with open(p, encoding='utf-8', errors='replace') as f:
            if f.read() == text: return False
    with open(p, 'w', encoding='utf-8', newline='\n') as f: f.write(text)
    return True

class Text(html.parser.HTMLParser):
    """html -> plain text with paragraphs; drops scripts, menus, headers and footers"""
    SKIP = {'script', 'style', 'nav', 'header', 'footer', 'noscript', 'svg', 'form', 'button', 'aside', 'iframe', 'template'}
    BLOCK = {'p', 'div', 'section', 'article', 'li', 'tr', 'br', 'table', 'ul', 'ol', 'dd', 'dt', 'blockquote', 'main'}
    def __init__(self):
        super().__init__(convert_charrefs=True); self.out, self.skip, self.title, self.in_title = [], 0, '', False
    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP: self.skip += 1
        elif tag == 'title': self.in_title = True
        elif not self.skip and re.fullmatch(r'h[1-4]', tag): self.out.append('\n\n' + '#' * min(int(tag[1]) + 1, 4) + ' ')
        elif not self.skip and tag == 'li': self.out.append('\n- ')
        elif not self.skip and tag in self.BLOCK: self.out.append('\n\n')
    def handle_endtag(self, tag):
        if tag in self.SKIP: self.skip = max(0, self.skip - 1)
        elif tag == 'title': self.in_title = False
        elif not self.skip and (tag in self.BLOCK or re.fullmatch(r'h[1-4]', tag)): self.out.append('\n\n')
    def handle_data(self, d):
        if self.in_title: self.title += d
        elif not self.skip: self.out.append(d)
    def text(self):
        t = re.sub(r'[ \t\r\f\v]+', ' ', ''.join(self.out))
        t = re.sub(r' *\n *', '\n', t); t = re.sub(r'\n- *\n', '\n', t)
        return re.sub(r'\n{3,}', '\n\n', t).strip()
def html_text(s, main_only=False):
    p = Text()
    if main_only and '<main' in s:                      # only the page's own content, not the site menus around it
        t = re.search(r'<title[^>]*>(.*?)</title>', s, re.S | re.I)
        s = (t.group(0) if t else '') + s[s.index('<main'):(s.rindex('</main>') + 7) if '</main>' in s else None]
    p.feed(s); p.close()
    text = re.sub(r'^\s*Skip to main content\s*$', '', p.text().replace('\ufeff', ''), flags=re.M | re.I)
    text = re.sub(r'^#+\s*$', '', text, flags=re.M)
    return p.title.strip(), re.sub(r'\n{3,}', '\n\n', text).strip()

# ---------------- Medical ----------------
def medlineplus(out):
    say('MedlinePlus health topics (nlm.nih.gov)...')
    page = get('https://medlineplus.gov/xml.html').decode('utf-8', 'replace')
    names = sorted(set(re.findall(r'mplus_topics_compressed_\d{4}-\d\d-\d\d\.zip', page)))
    if not names: raise RuntimeError('could not find the MedlinePlus download on medlineplus.gov/xml.html')
    z = download('https://medlineplus.gov/xml/' + names[-1], os.path.join(RAW, names[-1]))
    with zipfile.ZipFile(z) as zf:
        member = [n for n in zf.namelist() if n.lower().endswith('.xml')][0]
        root = ET.fromstring(zf.read(member))
    n = changed = 0
    for t in root.iter('health-topic'):
        if t.get('language', 'English') != 'English': continue
        title = t.get('title') or 'untitled'
        _, summary = html_text(t.findtext('full-summary') or '')
        if len(summary) < 200: continue
        also = [a.text for a in t.findall('also-called') if a.text]
        groups = [g.text for g in t.findall('group') if g.text]
        head = '# %s\n\nSource: MedlinePlus (U.S. National Library of Medicine), %s\n' % (title, t.get('url', ''))
        if also: head += 'Also called: %s\n' % ', '.join(also)
        if groups: head += 'Topic group: %s\n' % ', '.join(groups)
        changed += save(os.path.join(out, 'MedlinePlus'), title, head + '\n' + summary + '\n'); n += 1
    say('  %d topics (%d new or changed)' % (n, changed))

def latest_zim(folder, prefix):
    page = get(KIWIX + folder + '/').decode('utf-8', 'replace')
    names = sorted(set(re.findall(re.escape(prefix) + r'_\d{4}-\d\d[a-z]?\.zim', page)))
    if not names: raise RuntimeError('no %s file on download.kiwix.org/zim/%s/' % (prefix, folder))
    return KIWIX + folder + '/' + names[-1], names[-1]

def zim_pages(path, keep=lambda p: True):
    import libzim.reader
    a = libzim.reader.Archive(path)
    for i in range(a.all_entry_count):
        e = a.get_entry_by_id(i)
        if e.is_redirect or not keep(e.path): continue
        it = e.get_item()
        if not it.mimetype.startswith('text/html'): continue
        yield e.path, e.title, bytes(it.content).decode('utf-8', 'replace')

def nhs_medicines(out):
    say('NHS medicines A-Z (nhs.uk, Kiwix copy)...')
    url, name = latest_zim('zimit', 'nhs.uk_en_medicines')
    z = download(url, os.path.join(RAW, name))
    n = changed = 0; seen = set()
    for path, title, page in zim_pages(z, lambda p: '/medicines/' in p and not re.search(r'\.(css|js|png|jpe?g|svg|woff2?|json)$', p, re.I)):
        t2, text = html_text(page, main_only=True)
        title = re.sub(r'\s*-\s*NHS(NHS)?\s*$', '', (t2 or title or path).strip())
        if len(text) < 500 or title.lower() in seen: continue
        seen.add(title.lower())
        url_ = 'https://' + path.lstrip('/')
        changed += save(os.path.join(out, 'NHS-Medicines'), title,
                        '# %s\n\nSource: NHS (nhs.uk) medicines A-Z, %s\n\n%s\n' % (title, url_, text)); n += 1
    say('  %d pages (%d new or changed)' % (n, changed))

FARM_ZIMS = [('gutenberg', 'gutenberg_en_lcc-s', 'Gutenberg agriculture shelf (crops, soil, livestock, poultry, bees, vet care)'),
             ('other', 'appropedia_en_all_maxi', 'Appropedia (sustainable farming, water, building)'),
             ('other', 'gardenology.org_en_all', 'Gardenology plant and garden encyclopedia'),
             ('stack_exchange', 'gardening.stackexchange.com_en_all', 'Gardening Stack Exchange'),
             ('stack_exchange', 'sustainability.stackexchange.com_en_all', 'Sustainability Stack Exchange'),
             ('other', 'zimgit-food-preparation_en', 'Food preparation and preserving')]
def farm_zims():
    say('Farming and livestock sets for Kiwix / the local web search (~6 GB, with pictures)...')
    bad = 0
    for folder, prefix, label in FARM_ZIMS:
        try:
            url, name = latest_zim(folder, prefix); say('  ' + label); download(url, os.path.join(ZIM_DIR, name))
        except Exception as e: bad += 1; say('  !! %s: %s' % (label, e))
    if bad: raise RuntimeError('%d of the farming sets did not download' % bad)
    say('  saved in %s' % ZIM_DIR)

ZIM_DIR = RAW      # --zim-dir changes it
def wikipedia_zim():
    say('Full English Wikipedia with pictures (~127 GB) for Kiwix / the local web search...')
    url, name = latest_zim('wikipedia', 'wikipedia_en_all_maxi')
    download(url, os.path.join(ZIM_DIR, name)); say('  saved in %s' % ZIM_DIR)

def wikimed_zim():
    say('Wikipedia Medicine with pictures for the Kiwix reader / local web search (~1.9 GB, not added to the library)...')
    url, name = latest_zim('wikipedia', 'wikipedia_en_medicine_maxi')
    download(url, os.path.join(ZIM_DIR, name))
    say('  saved in %s' % ZIM_DIR)

# ---------------- Plants ----------------
WIKI = 'https://en.wikipedia.org/w/api.php?'
def wiki(params):
    """one Wikipedia API call, about one a second; waits when Wikipedia says slow down (429)"""
    params = dict(params, format='json', formatversion='2', maxlag='5')
    for tries in range(8):
        time.sleep(1.2)
        try:
            d = json.loads(get(WIKI + urllib.parse.urlencode(params), 60))
            if 'error' in d and d['error'].get('code') == 'maxlag': time.sleep(10); continue
            return d
        except Exception as e:
            if tries == 7: raise
            wait = 15 * (tries + 1)
            try: wait = max(wait, int(e.headers.get('Retry-After') or 0))
            except Exception: pass
            say('  (Wikipedia says slow down: %s - waiting %d s)' % (str(e)[:40], wait)); time.sleep(wait)
def wiki_plants(out, refresh=False):
    say('Wikipedia plant and fungi articles...')
    tags = {}
    for cat, tag in PLANT_CATS.items():
        cont = {}
        while True:
            d = wiki(dict({'action': 'query', 'list': 'categorymembers', 'cmtitle': 'Category:' + cat, 'cmnamespace': '0',
                           'cmlimit': '500'}, **cont))
            for m in d.get('query', {}).get('categorymembers', []): tags.setdefault(m['title'], []).append(tag)
            if 'continue' not in d: break
            cont = d['continue']
        say('  %-55s %d articles so far' % (cat.replace('_', ' '), len(tags)))
    cont = {}
    while True:                     # no "poisonous plants" category on Wikipedia: take the plants linked from its list page
        d = wiki(dict({'action': 'query', 'prop': 'links', 'titles': POISON_LIST, 'plnamespace': '0', 'pllimit': '500'}, **cont))
        for pg in d.get('query', {}).get('pages', []):
            for m in pg.get('links', []): tags.setdefault(m['title'], []).append('poisonous plant')
        if 'continue' not in d: break
        cont = d['continue']
    tags.setdefault(POISON_LIST, []).append('poisonous plant')
    say('  %-55s %d articles so far' % (POISON_LIST, len(tags)))
    titles = sorted(tags); total = len(titles)
    if not refresh: titles = [t for t in titles if not os.path.isfile(os.path.join(out, safe(t) + '.md'))]
    if total > len(titles): say('  %d already saved, fetching the other %d (add --refresh to fetch all again)' % (total - len(titles), len(titles)))
    say('  about %d minutes (Wikipedia gives one whole article per request; it picks up where it stopped if closed)' % (len(titles) * 1.3 // 60 + 1))
    n = changed = 0
    for i in range(len(titles)):
        d = wiki({'action': 'query', 'prop': 'extracts|info', 'explaintext': '1', 'exsectionformat': 'wiki',
                  'inprop': 'url', 'redirects': '1', 'titles': titles[i]})
        back = {r['to']: r['from'] for r in d.get('query', {}).get('redirects', [])}
        for p in d.get('query', {}).get('pages', []):
            text = p.get('extract') or ''
            if len(text) < 300: continue
            keep, skip = [], False
            for line in text.split('\n'):
                m = re.fullmatch(r'(=+)\s*(.*?)\s*=+', line.strip())
                if m:
                    level = len(m.group(1))
                    if level == 2: skip = m.group(2).lower() in SKIP_SECTIONS
                    if not skip: keep.append('\n' + '#' * min(level, 4) + ' ' + m.group(2))
                    continue
                if not skip: keep.append(line)
            body = re.sub(r'\n{3,}', '\n\n', '\n'.join(keep)).strip()
            title = p['title']; kinds = sorted(set(tags.get(title) or tags.get(back.get(title, ''), []) or ['plant']))
            if kinds == ['poisonous plant'] and title != POISON_LIST and not re.search(
                    r'\b(species|genus|family|plants?|shrubs?|trees?|herbs?|vines?|fungus|fungi|mushrooms?)\b', body[:800], re.I): continue   # list links that are not plants
            changed += save(out, title, '# %s\n\nKind: %s\nSource: Wikipedia (CC BY-SA), %s\n\n%s\n'
                            % (title, '; '.join(kinds), p.get('fullurl', ''), body)); n += 1
        if i and i % 200 == 0: say('  %d / %d articles' % (i, len(titles)))
    say('  %d articles (%d new or changed)' % (n, changed))

def wiki_pictures(out):
    """the main picture of every plant article that has none yet -> pictures\<title>.jpg, named on a Picture: line"""
    say('Plant pictures (Wikimedia Commons)...')
    pics = os.path.join(out, 'pictures'); os.makedirs(pics, exist_ok=True)
    todo = {}
    for fn in sorted(os.listdir(out)) if os.path.isdir(out) else []:
        if not fn.endswith('.md'): continue
        with open(os.path.join(out, fn), encoding='utf-8', errors='replace') as f: text = f.read()
        if '\nPicture: ' in text or '\nPicture: none' in text: continue
        m = re.match(r'# (.+)', text)
        if m: todo[m.group(1).strip()] = fn
    say('  %d articles need a picture' % len(todo))
    titles = sorted(todo); got = 0
    for i in range(0, len(titles), 50):
        d = wiki({'action': 'query', 'prop': 'pageimages', 'piprop': 'thumbnail|name', 'pithumbsize': '800',
                  'redirects': '1', 'titles': '|'.join(titles[i:i + 50])})
        back = {r['to']: r['from'] for r in d.get('query', {}).get('redirects', [])}
        back.update({r['to']: r['from'] for r in d.get('query', {}).get('normalized', [])})
        for p in d.get('query', {}).get('pages', []):
            title = back.get(p.get('title'), p.get('title')); fn = todo.get(title)
            if not fn: continue
            line = 'Picture: none'
            th = p.get('thumbnail', {}).get('source')
            if th:
                ext = os.path.splitext(urllib.parse.urlparse(th).path)[1].lower() or '.jpg'
                img = safe(title) + (ext if ext in ('.jpg', '.jpeg', '.png', '.gif', '.webp') else '.jpg')
                dst = os.path.join(pics, img)
                try:
                    if not os.path.isfile(dst):
                        time.sleep(1.0)
                        data = get(th, 60)
                        with open(dst, 'wb') as f: f.write(data)
                    line = 'Picture: pictures/%s (Wikimedia Commons: %s)' % (img, p.get('pageimage', ''))
                    got += 1
                except Exception as e:
                    say('  (picture for %s not saved: %s - next run tries again)' % (title, str(e)[:60])); continue
            fp = os.path.join(out, fn)
            with open(fp, encoding='utf-8', errors='replace') as f: text = f.read()
            text = re.sub(r'(\nSource: [^\n]*\n)', lambda m: m.group(1) + line + '\n', text, count=1)
            with open(fp, 'w', encoding='utf-8', newline='\n') as f: f.write(text)
        if i and i % 500 == 0: say('  %d / %d articles checked' % (i, len(titles)))
    say('  %d pictures saved' % got)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--medical', action='store_true'); ap.add_argument('--plants', action='store_true')
    ap.add_argument('--wikimed', action='store_true', help='also download Wikipedia Medicine (~1 GB) for Kiwix')
    ap.add_argument('--farm', action='store_true', help='also download the farming and livestock .zim sets (~6 GB)')
    ap.add_argument('--wikipedia', action='store_true', help='also download full English Wikipedia with pictures (~127 GB)')
    ap.add_argument('--zim-dir', default=RAW, help='folder for the big .zim sets')
    ap.add_argument('--refresh', action='store_true', help='fetch Wikipedia articles again even when already saved')
    ap.add_argument('--lib', default=LIB, help='library root (for tests)')
    a = ap.parse_args()
    global ZIM_DIR
    ZIM_DIR = a.zim_dir
    if not (a.medical or a.plants or a.wikimed or a.farm or a.wikipedia): a.medical = a.plants = True
    ok = True
    steps = ([('MedlinePlus', lambda: medlineplus(os.path.join(a.lib, 'Medical'))),
              ('NHS medicines', lambda: nhs_medicines(os.path.join(a.lib, 'Medical')))] if a.medical else []) + \
            ([('Wikipedia plants', lambda: wiki_plants(os.path.join(a.lib, 'Plants'), a.refresh)),
              ('Plant pictures', lambda: wiki_pictures(os.path.join(a.lib, 'Plants')))] if a.plants else []) + \
            ([('Wikipedia Medicine zim', wikimed_zim)] if a.wikimed else []) + \
            ([('Farming sets', farm_zims)] if a.farm else []) + \
            ([('Full Wikipedia', wikipedia_zim)] if a.wikipedia else [])
    for name, fn in steps:
        try: fn()
        except Exception as e: ok = False; say('  !! %s failed: %s' % (name, e))
    say('\nDone.' if ok else '\nFinished with errors (see !! above). Run it again to retry; finished downloads are kept.')
    return 0 if ok else 1

if __name__ == '__main__': sys.exit(main())

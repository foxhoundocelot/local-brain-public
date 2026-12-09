# Trade books for Local-Brain's local web: machining, carpentry, smithing, farming, livestock, vet care, canning...
#   1. downloads the books (PDF) into <cluster drive>\Reference-Books\<topic>\ (resumes; skips what it has):
#      - hand-picked manuals from archive.org (with archive.org's own machine-read text): TC 9-524 Fundamentals of Machine
#        Tools, Machinery Repairman (Navy, 3 editions), How to Run a Lathe (South Bend 1934), Starrett Book for Machinists'
#        Apprentices, Machinery's Handbook (1924), American Machinists' Handbook (1926), TM 9-243 hand and measuring tools,
#        Builder 3 & 2 and Builder 1 & C (Navy Seabee), Cassell's Carpentry and Joinery, Exercises in Wood-Working,
#        USDA Wood Handbook, USDA Complete Guide to Home Canning (2015)
#      - SARE: Building Soils for Better Crops, Farming with Soil Life
#      - Survivor Library categories (public-domain books, ~1,700): machine tools, Machinery's reference series, carpentry,
#        furniture, smithing, forging and casting, welding, farming, orchards, cattle, sheep, swine, rabbits, poultry,
#        beekeeping, veterinary, canning, architecture, concrete, stone and masonry
#   2. reads each book's text (archive.org's text file, else the PDF's own text layer) -> <book>.txt beside it
#   3. packs everything into ONE Kiwix book, <cluster drive>\Intranet\localbrain_trade_books.zim: a page per book with its
#      text (searchable) and the original PDF (readable from any PC or the phone). The local web picks it up by itself.
#   --kiwix: also the trade Q&A sets as .zim into <cluster drive>\Intranet: Stack Exchange Woodworking, Engineering,
#      Home Improvement (DIY), Electronics, Arduino, 3D Printing, Motor Vehicle Mechanics, plus iFixit (~11 GB).
# Why not a normal Local-Brain library: ~1,700 books of text is far too much for the panel's word search (it holds a
# library in memory); kiwix-serve keeps its own search index on disk.
# Run with Get-Trade-Books.bat. Steps: --download, --text, --zim, --kiwix (default: the first three).
import html, json, os, re, sys, time, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

UA = {'User-Agent': 'Mozilla/5.0 (LocalLibraryBuilder/1.0; offline personal library)'}
def drive():
    for d in ('N:\\', r'\\STORAGE-PC\Cluster'):
        if os.path.isdir(d): return d
    raise RuntimeError("can't reach the cluster drive (N: or \\\\STORAGE-PC\\Cluster). Is the Z440 on?")
ARCHIVE = [   # (archive.org identifier, topic)
    ('tc-9-524-fundamentals-of-machine-tools-1996', 'Machining'), ('ERIC_ED203130', 'Machining'),
    ('machinery-repairman_20200118', 'Machining'), ('machineryrepairm00unit', 'Machining'),
    ('how_to_run_a_lathe_1934', 'Machining'), ('StarrettBookForMachinistsApprentices', 'Machining'),
    ('machineryshandbo00indu', 'Machining'), ('americanmachinis0000unse_u0d5', 'Machining'), ('TM9-243', 'Machining'),
    ('ERIC_ED210471', 'Carpentry'), ('ERIC_ED102360', 'Carpentry'), ('cassellscarpentr00hasl_0', 'Carpentry'),
    ('exercisesinwoodw00sick', 'Carpentry'), ('wood-as-an-engineering-material', 'Carpentry'),
    ('usda-complete-guide-to-home-canning-2015-revision', 'Canning and preserving'),
]
DIRECT = [('https://www.sare.org/wp-content/uploads/Building-Soils-for-Better-Crops.pdf', 'Gardening and soil',
           'Building Soils for Better Crops (SARE)'),
          ('https://www.sare.org/wp-content/uploads/Farming-with-Soil-Life.pdf', 'Gardening and soil', 'Farming with Soil Life (SARE)')]
SURVIVOR = {'machine_tools': 'Machining', 'machinerys_reference': 'Machining', 'wood_carpentry': 'Carpentry',
            'wood_furniture': 'Furniture and cabinet making', 'smithing': 'Blacksmithing', 'forging_and_casting': 'Blacksmithing',
            'welding': 'Welding', 'farming': 'Farming', 'orchards': 'Orchards', 'livestock_cattle': 'Livestock',
            'livestock_sheep': 'Livestock', 'livestock_swine': 'Livestock', 'livestock_rabbits_and_cavies': 'Livestock',
            'poultry': 'Poultry', 'beekeeping': 'Beekeeping', 'veterinary': 'Veterinary', 'canning': 'Canning and preserving',
            'architecture': 'Building and architecture', 'concrete': 'Building and architecture',
            'stone_and_masonry': 'Building and architecture'}
KIWIX = [('stack_exchange', 'woodworking.stackexchange.com_en_all'), ('stack_exchange', 'engineering.stackexchange.com_en_all'),
         ('stack_exchange', 'diy.stackexchange.com_en_all'), ('stack_exchange', 'electronics.stackexchange.com_en_all'),
         ('stack_exchange', 'arduino.stackexchange.com_en_all'), ('stack_exchange', '3dprinting.stackexchange.com_en_all'),
         ('stack_exchange', 'mechanics.stackexchange.com_en_all'), ('ifixit', 'ifixit_en_all')]
ZIM_NAME = 'localbrain_trade_books.zim'

def say(*a): print(*a, flush=True)
def get(url, timeout=120):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r: return r.read()
def fetch(url, dst, quiet=False):
    """download to dst via .part (resumes); skips a file that is already there"""
    if os.path.isfile(dst) and os.path.getsize(dst) > 0: return False
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    part = dst + '.part'; have = os.path.getsize(part) if os.path.isfile(part) else 0
    h = dict(UA, **({'Range': 'bytes=%d-' % have} if have else {}))
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=180) as r:
        if have and r.status != 206: have = 0
        with open(part, 'ab' if have else 'wb') as f:
            while True:
                b = r.read(1 << 20)
                if not b: break
                f.write(b)
    os.replace(part, dst)
    if not quiet: say('    got %s (%d MB)' % (os.path.basename(dst), os.path.getsize(dst) >> 20))
    return True
def safe(name): return (re.sub(r'[^A-Za-z0-9 ,()_.\'-]', '_', name).strip(' .') or 'untitled')[:120]
def nice_title(fname):
    base = re.sub(r'\.pdf$', '', fname, flags=re.I)
    m = re.match(r'(.*?)[_ ](\d{4})$', base)
    words = (m.group(1) if m else base).replace('_', ' ').strip()
    return (words[:1].upper() + words[1:]) + (' (%s)' % m.group(2) if m else '')
def meta_path(pdf): return pdf[:-4] + '.json'

# ---------------- 1. download ----------------
def download(root):
    bad = 0
    say('archive.org manuals...')
    for ident, topic in ARCHIVE:
        try:
            d = json.loads(get('https://archive.org/metadata/%s' % ident, 60))
            m = d.get('metadata', {}); files = d.get('files', [])
            pdfs = sorted((f for f in files if f['name'].lower().endswith('.pdf') and f.get('private') != 'true'),
                          key=lambda f: (f['name'].endswith('_text.pdf'), -int(f.get('size', 0))))   # the original scan, not a re-OCR copy
            if not pdfs: say('  !! %s: no free PDF' % ident); bad += 1; continue
            title = str(m.get('title') or ident)
            if isinstance(m.get('title'), list): title = m['title'][0]
            year = str(m.get('year') or m.get('date') or '')[:4]
            stem = os.path.join(root, topic, safe('%s%s' % (title[:100], ' (%s)' % year if year and year not in title else '')))
            got = fetch('https://archive.org/download/%s/%s' % (ident, urllib.parse.quote(pdfs[0]['name'])), stem + '.pdf')
            txt = [f for f in files if f['name'].endswith('_djvu.txt')]
            if txt and not os.path.isfile(stem + '.txt'):
                fetch('https://archive.org/download/%s/%s' % (ident, urllib.parse.quote(txt[0]['name'])), stem + '.txt', quiet=True)
            with open(stem + '.json', 'w', encoding='utf-8') as f:
                json.dump({'title': title, 'year': year, 'topic': topic, 'source': 'archive.org',
                           'url': 'https://archive.org/details/%s' % ident}, f)
            if not got: say('  have %s' % os.path.basename(stem))
        except Exception as e: bad += 1; say('  !! %s: %s' % (ident, str(e)[:120]))
    say('SARE books...')
    for url, topic, title in DIRECT:
        try:
            stem = os.path.join(root, topic, safe(title))
            fetch(url, stem + '.pdf')
            with open(stem + '.json', 'w', encoding='utf-8') as f:
                json.dump({'title': title, 'year': '', 'topic': topic, 'source': 'SARE (sare.org)', 'url': url}, f)
        except Exception as e: bad += 1; say('  !! %s: %s' % (title, str(e)[:120]))
    say('Survivor Library categories (one book at a time, gently: this takes hours the first time)...')
    for cat, topic in SURVIVOR.items():
        try: page = get('https://www.survivorlibrary.com/index.php/library-%s/' % cat, 60).decode('utf-8', 'replace')
        except Exception as e: bad += 1; say('  !! category %s: %s' % (cat, str(e)[:100])); continue
        links = sorted(set(re.findall(r'href="(https://www\.survivorlibrary\.com/library/[^"]+\.pdf)"', page, re.I)))
        if os.environ.get('TRADES_MAX_PER_CATEGORY'): links = links[:int(os.environ['TRADES_MAX_PER_CATEGORY'])]   # tests only
        new = 0
        for url in links:
            fname = urllib.parse.unquote(url.rsplit('/', 1)[1])
            stem = os.path.join(root, topic, safe(fname[:-4]))
            try:
                if fetch(url, stem + '.pdf', quiet=True): new += 1; time.sleep(1.0)
                if not os.path.isfile(stem + '.json'):
                    with open(stem + '.json', 'w', encoding='utf-8') as f:
                        json.dump({'title': nice_title(fname), 'year': (re.search(r'(\d{4})\.pdf$', fname) or [None, ''])[1],
                                   'topic': topic, 'source': 'Survivor Library (%s)' % cat.replace('_', ' '), 'url': url}, f)
            except Exception as e: bad += 1; say('  !! %s: %s' % (fname, str(e)[:100]))
        say('  %-30s %4d books, %d new' % (cat, len(links), new))
    return bad

# ---------------- 2. text ----------------
def texts(root):
    import pypdf, logging
    logging.getLogger('pypdf').setLevel(logging.ERROR)
    n = made = empty = 0
    for base, _, files in os.walk(root):
        for f in files:
            if not f.lower().endswith('.pdf'): continue
            pdf = os.path.join(base, f); txt = pdf[:-4] + '.txt'; n += 1
            if os.path.isfile(txt): continue
            try:
                r = pypdf.PdfReader(pdf)
                t = '\n\n'.join((p.extract_text() or '') for p in r.pages[:1500])
            except Exception: t = ''
            with open(txt, 'w', encoding='utf-8', newline='\n') as fh: fh.write(t)
            made += 1
            if len(t.strip()) < 500: empty += 1
            if made % 50 == 0: say('  %d books read...' % made)
    say('  %d books, %d read now (%d without a text layer: only their title is searchable)' % (n, made, empty))

# ---------------- 3. the Kiwix book ----------------
def build_zim(root, intranet):
    from libzim.writer import Creator, Item, StringProvider, FileProvider, Hint
    class Page(Item):
        def __init__(s, path, title, body, front=True): s.p, s.t, s.b, s.f = path, title, body, front
        def get_path(s): return s.p
        def get_title(s): return s.t
        def get_mimetype(s): return 'text/html'
        def get_contentprovider(s):
            return StringProvider('<!DOCTYPE html><html><head><meta charset="utf-8"><title>%s</title>'
                                  '<style>body{font-family:sans-serif;max-width:60em;margin:1em auto;padding:0 1em}'
                                  'pre{white-space:pre-wrap;font-family:inherit}</style></head><body>%s</body></html>' % (html.escape(s.t), s.b))
        def get_hints(s): return {Hint.FRONT_ARTICLE: s.f}
    class Pdf(Item):
        def __init__(s, path, f): s.p, s.fl = path, f
        def get_path(s): return s.p
        def get_title(s): return ''
        def get_mimetype(s): return 'application/pdf'
        def get_contentprovider(s): return FileProvider(s.fl)
        def get_hints(s): return {Hint.FRONT_ARTICLE: False, Hint.COMPRESS: False}
    books = []
    for base, _, files in os.walk(root):
        if '_build' in base: continue
        for f in files:
            if f.lower().endswith('.pdf'):
                pdf = os.path.join(base, f)
                try:
                    with open(meta_path(pdf), encoding='utf-8') as fh: m = json.load(fh)
                except Exception: m = {'title': nice_title(f), 'topic': os.path.basename(base), 'source': '', 'url': '', 'year': ''}
                books.append((m.get('topic') or os.path.basename(base), m, pdf))
    if not books: raise RuntimeError('no books downloaded yet')
    books.sort(key=lambda b: (b[0], b[1].get('title', '').lower()))
    build = os.path.join(root, '_build'); os.makedirs(build, exist_ok=True)
    tmp = os.path.join(build, ZIM_NAME)
    if os.path.exists(tmp): os.remove(tmp)
    say('  packing %d books into one Kiwix book (several GB, takes a while)...' % len(books))
    topics = {}
    with Creator(tmp).config_indexing(True, 'eng') as c:
        c.set_mainpath('index')
        for k, v in {'Name': 'localbrain_trade_books', 'Title': 'Trade books (Local-Brain)', 'Creator': 'Local-Brain',
                     'Publisher': 'Local-Brain', 'Date': time.strftime('%Y-%m-%d'), 'Language': 'eng',
                     'Description': 'Machining, carpentry, smithing, farming, livestock, vet care and more: public-domain books'}.items():
            c.add_metadata(k, v)
        for i, (topic, m, pdf) in enumerate(books):
            slug = 'book/%05d' % i
            txt = pdf[:-4] + '.txt'
            text = ''
            if os.path.isfile(txt):
                with open(txt, encoding='utf-8', errors='replace') as fh: text = fh.read()
            title = m.get('title') or nice_title(os.path.basename(pdf))
            body = ('<h1>%s</h1><p>Topic: <a href="../topic/%s">%s</a> | Source: %s | <a href="%s">source page</a></p>'
                    '<p><b><a href="../pdf/%05d.pdf">Open the book (PDF, %d MB)</a></b></p>'
                    % (html.escape(title), urllib.parse.quote(topic), html.escape(topic), html.escape(m.get('source', '')),
                       html.escape(m.get('url', '')), i, os.path.getsize(pdf) >> 20))
            body += ('<h2>Text of the book</h2><pre>%s</pre>' % html.escape(text)) if text.strip() else \
                    '<p>This scan has no text layer: open the PDF to read it.</p>'
            c.add_item(Page(slug, '%s - %s' % (title, topic), body))
            c.add_item(Pdf('pdf/%05d.pdf' % i, pdf))
            topics.setdefault(topic, []).append((slug, title))
            if i and i % 200 == 0: say('    %d / %d' % (i, len(books)))
        for topic, lst in topics.items():
            c.add_item(Page('topic/' + topic, 'Trade books: ' + topic, '<h1>%s</h1><ul>%s</ul>' % (html.escape(topic), ''.join(
                '<li><a href="../%s">%s</a></li>' % (s, html.escape(t)) for s, t in lst)), front=False))
        c.add_item(Page('index', 'Trade books', '<h1>Trade books</h1><p>%d books.</p><ul>%s</ul>' % (len(books), ''.join(
            '<li><a href="topic/%s">%s</a> (%d)</li>' % (urllib.parse.quote(t), html.escape(t), len(l)) for t, l in sorted(topics.items()))), front=False))
    os.makedirs(intranet, exist_ok=True)
    dst = os.path.join(intranet, ZIM_NAME)
    os.replace(tmp, dst)          # same drive: a rename, so the local web never sees a half-written book
    say('  %s: %d books, %d GB' % (dst, len(books), os.path.getsize(dst) >> 30))

def kiwix_sets(intranet):
    import ref_libraries as R
    R.ZIM_DIR = intranet; bad = 0
    for folder, prefix in KIWIX:
        try:
            url, name = R.latest_zim(folder, prefix); say('  ' + name); R.download(url, os.path.join(intranet, name))
        except Exception as e: bad += 1; say('  !! %s: %s' % (prefix, e))
    return bad

def main():
    a = set(sys.argv[1:])
    steps = a & {'--download', '--text', '--zim', '--kiwix'} or {'--download', '--text', '--zim'}
    d = os.environ.get('TRADES_DRIVE') or drive()          # TRADES_DRIVE: tests only (a scratch folder)
    root = os.path.join(d, 'Reference-Books'); intranet = os.path.join(d, 'Intranet')
    say('Books folder: %s   Kiwix books: %s\n' % (root, intranet)); bad = 0
    if '--kiwix' in steps: say('Trade Q&A sets (Stack Exchange, iFixit)...'); bad += kiwix_sets(intranet)
    if '--download' in steps: bad += download(root)
    if '--text' in steps: say('Reading the books\' text...'); texts(root)
    if '--zim' in steps:
        say('Making the Kiwix book...')
        try: build_zim(root, intranet)
        except Exception as e: bad += 1; say('  !! %s' % e)
    say('\nDone.' if not bad else '\nFinished with %d problem(s) (see !! above). Run it again: it carries on where it stopped.' % bad)
    return 1 if bad else 0

if __name__ == '__main__': sys.exit(main())

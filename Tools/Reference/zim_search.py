# zim_search.py - Nov 30, zim-library chat. Local-Brain's window into Kiwix .zim files (Wikipedia Medicine, iFixit, full Wikipedia ...).
# Runs in its own venv with libzim (default D:\LocalAI-Data\ref-venv), never in the panel's Python: the panel calls it per search
# and reads one JSON answer from stdout. Nothing is copied out of the .zim: it asks the .zim's own full-text index (or its title
# index when it has none) for the best few articles and reads only those.
#   python zim_search.py search --zim F.zim --q "ibuprofen side effects" [--n 5]
#   python zim_search.py get --zim F.zim --path A --path B           (articles by path)
#   python zim_search.py info --zim F.zim
#   python zim_search.py summaries --zim F.zim --out F.jsonl [--max 100000]   (title + first paragraph of every article, for meaning search)
import argparse, html, json, os, re, sys

MAX_CHARS = 60000           # text kept per article (long Wikipedia pages get cut; the start carries most of it)
_BLOCK = re.compile(r'</?(p|div|section|article|h[1-6]|ul|ol|table|tr|blockquote|dl|dd|dt|pre)\b[^>]*>', re.I)

def html_text(h):
    """article HTML -> plain text with blank lines between paragraphs (the library cuts passages on blank lines)"""
    m = re.search(r'<main\b.*?</main>', h, re.S | re.I) or re.search(r'<body\b.*?</body>', h, re.S | re.I)
    if m: h = m.group(0)
    h = re.sub(r'<!--.*?-->', ' ', h, flags=re.S)
    h = re.sub(r'<(script|style|noscript|nav|header|footer|aside|form|button|svg)\b.*?</\1\s*>', ' ', h, flags=re.S | re.I)
    h = re.sub(r'<h([1-6])\b[^>]*>', lambda m: '\n\n' + '#' * int(m.group(1)) + ' ', h, flags=re.I)
    h = re.sub(r'<li\b[^>]*>', '\n- ', h, flags=re.I)
    h = re.sub(r'<(br|hr)\b[^>]*>', '\n', h, flags=re.I)
    h = re.sub(r'</t[dh]\s*>', ' | ', h, flags=re.I)
    h = _BLOCK.sub('\n\n', h)
    h = html.unescape(re.sub(r'<[^>]+>', '', h))
    lines = [' '.join(l.split()) for l in h.split('\n')]
    t = '\n'.join(lines)
    t = re.sub(r'\n{3,}', '\n\n', t).strip()
    return re.sub(r'(?m)^#+ *$\n?', '', t)

def first_para(text, n=400):
    for para in text.split('\n\n'):
        p = para.strip()
        if len(p) > 60 and not p.startswith('#'): return p[:n]
    return text[:n]

def resolve(a, entry, hops=5):
    while entry.is_redirect and hops: entry = entry.get_redirect_entry(); hops -= 1
    return entry

def article(a, path):
    try:
        e = resolve(a, a.get_entry_by_path(path)); it = e.get_item()
    except Exception: return None
    if not it.mimetype.startswith('text/html'): return None
    text = html_text(bytes(it.content).decode('utf-8', 'replace'))
    return {'path': e.path, 'title': e.title, 'text': text[:MAX_CHARS]} if text.strip() else None

def search(a, q, n):
    paths, how = [], 'fulltext'
    if a.has_fulltext_index:
        from libzim.search import Query, Searcher
        paths = [r.path for r in Searcher(a).search(Query().set_query(q)).get_results(0, n * 2)]
    if not paths:
        from libzim.suggestion import SuggestionSearcher
        how = 'titles'
        paths = list(SuggestionSearcher(a).suggest(q).get_results(0, n * 2))
        if not paths:                                   # titles rarely hold a whole question: try its longest words one by one
            for w in sorted(set(re.findall(r'[A-Za-z0-9]{4,}', q)), key=len, reverse=True)[:3]:
                paths += [p for p in SuggestionSearcher(a).suggest(w).get_results(0, n) if p not in paths]
    out, seen = [], set()
    for p in paths:
        art = article(a, str(p))
        if art and art['path'] not in seen: seen.add(art['path']); out.append(art)
        if len(out) >= n: break
    return {'ok': True, 'how': how, 'articles': out}

def summaries(a, out, cap):
    if a.article_count > cap:
        open(out + '.skip', 'w').write('%d articles, over the %d limit for a summary table\n' % (a.article_count, cap))
        return {'ok': False, 'skipped': a.article_count}
    tmp, k = out + '.part', 0
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        for i in range(a.entry_count):
            try:
                e = a.get_entry_by_id(i)
                if e.is_redirect: continue
                it = e.get_item()
                if not it.mimetype.startswith('text/html'): continue
                text = html_text(bytes(it.content).decode('utf-8', 'replace'))
            except Exception: continue
            if len(text) < 200: continue
            f.write(json.dumps({'path': e.path, 'title': e.title, 'sum': first_para(text)}, ensure_ascii=False) + '\n'); k += 1
    os.replace(tmp, out)
    return {'ok': True, 'written': k}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=('search', 'get', 'info', 'summaries'))
    ap.add_argument('--zim', required=True); ap.add_argument('--q', default=''); ap.add_argument('--n', type=int, default=5)
    ap.add_argument('--path', action='append', default=[]); ap.add_argument('--out'); ap.add_argument('--max', type=int, default=100000)
    a_ = ap.parse_args()
    try:
        from libzim.reader import Archive
        a = Archive(a_.zim)
        if a_.mode == 'search': res = search(a, a_.q, max(1, min(a_.n, 20)))
        elif a_.mode == 'get': res = {'ok': True, 'articles': [x for x in (article(a, p) for p in a_.path[:20]) if x]}
        elif a_.mode == 'info': res = {'ok': True, 'articles': a.article_count, 'entries': a.entry_count, 'fulltext': a.has_fulltext_index,
                                      'titles': a.has_title_index, 'size': a.filesize}
        else: res = summaries(a, a_.out, a_.max)
    except Exception as e: res = {'ok': False, 'error': '%s: %s' % (type(e).__name__, e)}
    sys.stdout.buffer.write(json.dumps(res, ensure_ascii=False).encode('utf-8'))

if __name__ == '__main__': main()

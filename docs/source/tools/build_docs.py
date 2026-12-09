"""build_docs.py - turns the Markdown sources in docs/src into dev-log style HTML (one self-contained file each) and PDF.

    python tools/build_docs.py [--code-tree ../pub/live] [--no-pdf] [names...]

Markdown subset: # chapter (new page), ## / ###, paragraphs, - lists (2-space nesting), 1. lists, | tables |,
``` fenced code ``` (a line 'Caption: ...' right after the fence = its caption), ![caption](images/x.svg) on its own line,
> [!TIP] / [!NOTE] / [!WARN] / [!STAGED] boxes, **bold**, *italic*, `code`, [text](url).
Directives: {{include: file.md}}   {{code: path/in/tree.py#L10-L40 | caption}}   {{toc}}
Front matter between --- lines: title, kicker, subtitle, edition, badge.
"""
import os, re, sys, html, base64, json
HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.dirname(HERE)
SRC, OUT, IMG = os.path.join(DOCS, 'src'), os.path.join(DOCS, 'out'), os.path.join(DOCS, 'images')
args = sys.argv[1:]
CODE_TREE = os.path.abspath(os.path.join(DOCS, '..', 'pub', 'live'))
if '--code-tree' in args: i = args.index('--code-tree'); CODE_TREE = os.path.abspath(args[i + 1]); del args[i:i + 2]
NO_PDF = '--no-pdf' in args
args = [a for a in args if not a.startswith('--')]
CSS = open(os.path.join(HERE, 'devlog.css'), encoding='utf-8').read()
E = html.escape

def slug(t): return re.sub(r'[^a-z0-9]+', '-', t.lower()).strip('-')[:60]
def inline(t):
    parts = re.split(r'(`[^`]+`)', t); out = []
    for p in parts:
        if p.startswith('`') and p.endswith('`') and len(p) > 1: out.append('<code>%s</code>' % E(p[1:-1])); continue
        p = E(p, quote=False)
        p = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', p)
        p = re.sub(r'(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])', r'<i>\1</i>', p)
        p = re.sub(r'\[([^\]]+)\]\(([^)\s]+)\)', r'<a href="\2">\1</a>', p)
        out.append(p)
    return ''.join(out)

def img_html(cap, path, cls=''):
    p = os.path.join(DOCS, path) if not os.path.isabs(path) else path
    if p.endswith('.svg'):
        body = open(p, encoding='utf-8').read()
        body = re.sub(r'\swidth="\d+"\s+height="\d+"', '', body, count=1)
        return '<figure class="svg %s">%s<figcaption>%s</figcaption></figure>' % (cls, body, inline(cap))
    ext = os.path.splitext(p)[1].lower().lstrip('.'); ext = 'jpeg' if ext == 'jpg' else ext
    b64 = base64.b64encode(open(p, 'rb').read()).decode()
    return '<figure class="%s"><img src="data:image/%s;base64,%s" alt="%s"><figcaption>%s</figcaption></figure>' % (cls, ext, b64, E(cap), inline(cap))

def code_include(spec):
    path, _, cap = spec.partition('|'); path = path.strip(); cap = cap.strip()
    m = re.match(r'(.+?)#L(\d+)-L(\d+)$', path)
    rng = None
    if m: path, rng = m.group(1), (int(m.group(2)), int(m.group(3)))
    full = os.path.join(CODE_TREE, path.replace('\\', '/'))
    lines = open(full, encoding='utf-8', errors='replace').read().split('\n')
    if rng: lines = lines[rng[0] - 1:rng[1]]
    where = path + (' lines %d-%d' % rng if rng else '')
    return '<figure class="code"><pre>%s</pre><figcaption>%s<span class="where"> &middot; %s</span></figcaption></figure>' % (
        E('\n'.join(lines)), inline(cap), E(where))

def md_to_html(md, base):
    fm = {}
    m = re.match(r'---\n(.*?)\n---\n', md, re.S)
    if m:
        for ln in m.group(1).split('\n'):
            k, _, v = ln.partition(':'); fm[k.strip()] = v.strip()
        md = md[m.end():]
    md = re.sub(r'\{\{include:\s*([^}]+)\}\}', lambda m: open(os.path.join(base, m.group(1).strip()), encoding='utf-8').read(), md)
    lines = md.split('\n'); out = []; toc = []; i = 0; in_sec = False
    def close_sec():
        if in_sec: out.append('</section>')
    while i < len(lines):
        ln = lines[i]
        if ln.startswith('```'):
            lang = ln[3:].strip(); buf = []; i += 1
            while i < len(lines) and not lines[i].startswith('```'): buf.append(lines[i]); i += 1
            i += 1; cap = ''
            if i < len(lines) and lines[i].startswith('Caption:'): cap = lines[i][8:].strip(); i += 1
            out.append('<figure class="code"><pre>%s</pre>%s</figure>' % (E('\n'.join(buf)), '<figcaption>%s</figcaption>' % inline(cap) if cap else ''))
            continue
        mm = re.match(r'\{\{code:\s*(.+)\}\}\s*$', ln)
        if mm: out.append(code_include(mm.group(1))); i += 1; continue
        if ln.strip() == '{{toc}}': out.append('{{TOC}}'); i += 1; continue
        mm = re.match(r'(#{1,3}) (.+)', ln)
        if mm:
            lvl, t = len(mm.group(1)), mm.group(2).strip(); sid = slug(t)
            if lvl == 1:
                close_sec(); in_sec = True
                out.append('<section class="chap" id="s-%s"><h1 class="ch">%s</h1>' % (sid, inline(t)))
            else: out.append('<h%d id="s-%s">%s</h%d>' % (lvl, sid, inline(t), lvl))
            if lvl <= 2: toc.append((lvl, sid, t))
            i += 1; continue
        mm = re.match(r'!\[([^\]]*)\]\(([^)]+)\)(\{\.(\w+)\})?\s*$', ln)
        if mm: out.append(img_html(mm.group(1), mm.group(2), mm.group(4) or '')); i += 1; continue
        if ln.startswith('>'):
            buf = []
            while i < len(lines) and lines[i].startswith('>'): buf.append(lines[i][1:].lstrip()); i += 1
            kind = 'tip'; mk = re.match(r'\[!(\w+)\]\s*(.*)', buf[0])
            if mk: kind = mk.group(1).lower(); buf[0] = mk.group(2)
            body = ' '.join(b for b in buf if b)
            out.append('<div class="box %s">%s</div>' % (kind, inline(body))); continue
        if ln.startswith('|'):
            rows = []
            while i < len(lines) and lines[i].startswith('|'): rows.append(lines[i]); i += 1
            cells = [[c.strip() for c in r.strip().strip('|').split('|')] for r in rows]
            head, body = cells[0], [r for r in cells[1:] if not re.match(r'^:?-{2,}:?$', r[0] or '--')]
            t = '<table><thead><tr>%s</tr></thead><tbody>' % ''.join('<th>%s</th>' % inline(c) for c in head)
            t += ''.join('<tr>%s</tr>' % ''.join('<td>%s</td>' % inline(c) for c in r) for r in body) + '</tbody></table>'
            out.append(t); continue
        if re.match(r'\s*([-*]|\d+\.) ', ln):
            buf = []
            while i < len(lines) and (re.match(r'\s*([-*]|\d+\.) ', lines[i]) or (lines[i].startswith('   ') and lines[i].strip())):
                buf.append(lines[i]); i += 1
            out.append(list_html(buf)); continue
        if not ln.strip(): i += 1; continue
        buf = []
        while i < len(lines) and lines[i].strip() and not re.match(r'(#{1,3} |```|>|\||\s*([-*]|\d+\.) |!\[|\{\{)', lines[i]): buf.append(lines[i].strip()); i += 1
        if buf: out.append('<p>%s</p>' % inline(' '.join(buf)))
        else: out.append('<p>%s</p>' % inline(ln)); i += 1
    close_sec()
    body = '\n'.join(out)
    toc_html = '<section class="toc"><h2>Contents</h2><ul>%s</ul>%s</section>' % (
        ''.join('<li class="l%d"><a href="#s-%s"><span class="tl">%s</span><span class="dots"></span></a></li>' % (l, s, inline(t)) for l, s, t in toc),
        '<p class="howto-use">%s</p>' % inline(fm['howto']) if fm.get('howto') else '')
    body = body.replace('{{TOC}}', toc_html) if '{{TOC}}' in body else toc_html + body
    cover = ''
    if fm.get('title'):
        art = img_html(fm.get('cover_caption', ''), fm['cover']) if fm.get('cover') else ''
        cover = ('<section class="cover"><div class="cv-top">%s%s</div><h1>%s</h1><p class="cv-sub">%s</p><div class="cv-art">%s</div>'
                 '<div class="cv-ed">%s</div></section>') % (E(fm.get('kicker', '')), ' <span class="ed2">%s</span>' % E(fm['badge']) if fm.get('badge') else '',
                 inline(fm['title']).replace(' / ', '<br>'), inline(fm.get('subtitle', '')), art, inline(fm.get('edition', '')))
    title = re.sub(r'<[^>]+>', '', fm.get('title', 'Local-Brain'))
    return ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>%s</title><style>%s</style></head><body>%s%s</body></html>'
            % (E(title), CSS, cover, body)), title

def list_html(buf):
    def parse(items, depth):
        html_out = []; tag = 'ol' if re.match(r'\s*\d+\.', items[0]) else 'ul'
        html_out.append('<%s>' % tag); j = 0
        while j < len(items):
            ind = len(items[j]) - len(items[j].lstrip())
            text = re.sub(r'^\s*([-*]|\d+\.) ', '', items[j]); j += 1
            while j < len(items) and not re.match(r'\s*([-*]|\d+\.) ', items[j]): text += ' ' + items[j].strip(); j += 1
            sub = []
            while j < len(items) and (len(items[j]) - len(items[j].lstrip())) > ind: sub.append(items[j]); j += 1
            html_out.append('<li>%s%s</li>' % (inline(text), parse(sub, depth + 1) if sub else ''))
        html_out.append('</%s>' % tag); return ''.join(html_out)
    return parse(buf, 0)

def pdf(html_path, pdf_path, footer):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(); pg.set_default_timeout(0)
        pg.goto('file:///' + html_path.replace('\\', '/'), wait_until='load', timeout=600000)
        pg.pdf(path=pdf_path, format='Letter', print_background=True, display_header_footer=True, prefer_css_page_size=True,
               header_template='<div></div>',
               footer_template='<div style="font-size:7.5pt;color:#888;width:100%%;padding:0 15mm;display:flex;justify-content:space-between;font-family:sans-serif"><span>%s</span><span><span class="pageNumber"></span> / <span class="totalPages"></span></span></div>' % E(footer),
               margin={'top': '16mm', 'bottom': '16mm', 'left': '17mm', 'right': '15mm'})
        b.close()

def main():
    os.makedirs(OUT, exist_ok=True)
    names = args or sorted(f[:-3] for f in os.listdir(SRC) if f.endswith('.md') and not f.startswith('_'))
    for n in names:
        md = open(os.path.join(SRC, n + '.md'), encoding='utf-8').read()
        doc, title = md_to_html(md, SRC)
        hp = os.path.join(OUT, n + '.html'); open(hp, 'w', encoding='utf-8').write(doc)
        print('html', hp, len(doc) // 1024, 'KB')
        if not NO_PDF:
            pp = os.path.join(OUT, n + '.pdf'); pdf(hp, pp, title); print('pdf ', pp, os.path.getsize(pp) // 1024, 'KB')
if __name__ == '__main__': main()

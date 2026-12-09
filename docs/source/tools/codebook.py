"""codebook.py - prints the scrubbed source (../pub/live) as Code Book volumes: HTML + PDF in docs/out/.
Usage: python tools/codebook.py [--no-pdf]"""
import os, sys, html, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.dirname(HERE)
SRC = os.path.join(os.path.dirname(DOCS), 'pub', 'live')
OUT = os.path.join(DOCS, 'out')
TEXT = {'.py', '.js', '.html', '.css', '.ps1', '.psm1', '.bat', '.cmd', '.md', '.json', '.txt', '.java', '.kt',
        '.xml', '.sh', '.gradle', '.toml', '.ini', '.yml', '.yaml', '.cfg', '.svg', '.jsonl', '.csv'}
SKIP_PARTS = ('Panel/ui/xterm/',)
MAX_LINES = 6000  # longer data files are listed, not printed

VOLUMES = [
    ('code-book-1-hub-core', 'Volume 1 / The hub core',
     'panel.py and every part in Panel/parts, in load order, plus the rest of the hub\'s Python.',
     lambda p: p.startswith('Panel/') and (p.endswith('.py') or p.startswith('Panel/parts/'))),
    ('code-book-2-hub-pages', 'Volume 2 / The hub pages and data',
     'panel.html, the page scripts in Panel/ui, plug-ins, staff jobs, start scripts and data files of the hub.',
     lambda p: p.startswith('Panel/') and not (p.endswith('.py') or p.startswith('Panel/parts/'))),
    ('code-book-3-neuron-phone-setup', 'Volume 3 / Neuron, Brainstem, phone app, agents and setup',
     'The helper-PC app, the off-site controller, the Android app, the agent prompts, the installer and the plug-in example.',
     lambda p: p.split('/')[0] in ('Neuron', 'Brainstem', 'Android', 'Agents', 'Local-Brain-Setup', 'Plugins', 'Queue', '.claude')
     or '/' not in p),
    ('code-book-4-tools', 'Volume 4 / Tools',
     'Scripts the hub and the runner call: Blender, the asset queue, sync, power, the setup builder, checks.',
     lambda p: p.startswith('Tools/') and not p.startswith('Tools/tests/')),
    ('code-book-5-tests', 'Volume 5 / Tests',
     'smoke.py, run_all_tests.py and every test under Tools/tests.',
     lambda p: p.startswith('Tools/tests/')),
]

CSS = """
@page { size: Letter; margin: 14mm 12mm 16mm 12mm; }
body { font-family: 'Segoe UI', Arial, sans-serif; color: #1c1c1c; margin: 0; }
.cover { page-break-after: always; padding-top: 30mm; }
.kicker { letter-spacing: .3em; color: #b8860b; font-size: 11pt; }
.badge { display: inline-block; background: #e8a317; color: #fff; padding: 2px 10px; border-radius: 3px; font-size: 9pt;
         letter-spacing: .1em; margin-left: 12px; font-weight: 700; }
h1.t { font-size: 30pt; margin: 8mm 0 4mm; }
.sub { font-size: 12pt; color: #333; max-width: 150mm; }
.ed { margin-top: 40mm; border-top: 1px solid #ccc; padding-top: 3mm; font-size: 9pt; color: #444; }
.toc { page-break-after: always; columns: 2; column-gap: 8mm; font-size: 7.5pt; font-family: Consolas, monospace; }
.toc div { break-inside: avoid; }
.toc h2 { column-span: all; font-family: 'Segoe UI', Arial, sans-serif; }
h2.f { font-family: Consolas, monospace; font-size: 9.5pt; background: #fff4dc; border-left: 4px solid #e8a317;
       padding: 3px 6px; margin: 6mm 0 1mm; break-after: avoid; }
.meta { font-size: 7pt; color: #777; margin: 0 0 1mm; }
pre { font-family: Consolas, 'Courier New', monospace; font-size: 6.6pt; line-height: 1.28; margin: 0;
      white-space: pre-wrap; word-break: break-all; }
pre .n { color: #aaa; user-select: none; }
.skipped { font-size: 8pt; color: #a33; }
"""


def files():
    out = []
    for root, dirs, fs in os.walk(SRC):
        dirs.sort()
        for f in sorted(fs):
            full = os.path.join(root, f)
            rel = os.path.relpath(full, SRC).replace('\\', '/')
            if rel.startswith('.git/') or any(rel.startswith(s) for s in SKIP_PARTS):
                continue
            if os.path.splitext(f)[1].lower() in TEXT:
                out.append(rel)
    return out


def volume(slug, title, sub, pick, all_files, pdf):
    chosen = [p for p in all_files if pick(p)]
    chosen.sort(key=lambda p: (p.count('/') > 1 and not p.startswith('Panel/parts/'), p.lower()))
    parts, toc, total = [], [], 0
    for i, rel in enumerate(chosen):
        with open(os.path.join(SRC, rel), encoding='utf-8', errors='replace') as fh:
            text = fh.read()
        lines = text.split('\n')
        if lines and lines[-1] == '':
            lines.pop()
        toc.append('<div>%s <span style="color:#999">%d</span></div>' % (html.escape(rel), len(lines)))
        head = '<h2 class="f" id="f%d">%s</h2><p class="meta">%d lines</p>' % (i, html.escape(rel), len(lines))
        if len(lines) > MAX_LINES or (rel.endswith('.min.js')):
            parts.append(head + '<p class="skipped">Data file, not printed (%d lines). It is in the repo bundle.</p>' % len(lines))
            continue
        w = len(str(len(lines)))
        body = '\n'.join('<span class="n">%*d </span>%s' % (w, n + 1, html.escape(l)) for n, l in enumerate(lines))
        parts.append(head + '<pre>' + body + '</pre>')
        total += len(lines)
    today = datetime.date(2026, 12, 9).strftime('%B %d, %Y').replace(' 0', ' ')
    doc = ('<!DOCTYPE html><html><head><meta charset="utf-8"><title>Local-Brain Code Book: %s</title><style>%s</style></head><body>'
           '<div class="cover"><span class="kicker">LOCAL-BRAIN</span><span class="badge">CODE BOOK</span>'
           '<h1 class="t">%s</h1><p class="sub">%s</p>'
           '<p class="sub">%d files, %d printed lines. Source: the live branch (December 8, 2026), scrubbed of personal data. '
           'The staged branches are in the repo bundle as <code>staged/*</code>; their new files are listed in the AI brief, chapter 16.</p>'
           '<div class="ed">Edition 3.0 &middot; %s &middot; companions: the AI brief and Local-Brain for everyone &middot; '
           'Licence: PolyForm Noncommercial 1.0.0 (see LICENSE.md)</div></div>'
           '<div class="toc"><h2>Files in this volume</h2>%s</div>%s</body></html>') % (
        html.escape(title), CSS, html.escape(title), html.escape(sub), len(chosen), total, today, ''.join(toc), ''.join(parts))
    hp = os.path.join(OUT, slug + '.html')
    with open(hp, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(doc)
    print('html', hp, len(chosen), 'files', total, 'lines')
    if pdf:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(); pg = b.new_page(); pg.set_default_timeout(0)
            pg.goto('file:///' + hp.replace('\\', '/'))
            pp = hp[:-5] + '.pdf'
            pg.pdf(path=pp, format='Letter', print_background=True, display_header_footer=True,
                   header_template='<span></span>',
                   footer_template='<div style="font-size:7px;width:100%%;text-align:center;color:#888">Local-Brain Code Book &middot; %s &middot; page <span class="pageNumber"></span> of <span class="totalPages"></span></div>' % html.escape(title),
                   margin={'top': '12mm', 'bottom': '14mm', 'left': '11mm', 'right': '11mm'})
            b.close()
        print('pdf ', pp, os.path.getsize(pp) // 1024, 'KB')
    return chosen


if __name__ == '__main__':
    pdf = '--no-pdf' not in sys.argv
    allf = files()
    seen = set()
    for v in VOLUMES:
        seen.update(volume(*v, all_files=allf, pdf=pdf))
    left = [p for p in allf if p not in seen]
    print('not in any volume:', len(left), left[:20])

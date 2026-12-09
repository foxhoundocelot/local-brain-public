"""preview.py <html> <out_prefix> <css selector>... - screenshots parts of a built page (print look) for checking."""
import sys, os
from playwright.sync_api import sync_playwright
html, prefix, sels = sys.argv[1], sys.argv[2], sys.argv[3:]
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={'width': 760, 'height': 1000})
    pg.emulate_media(media='print')
    pg.goto('file:///' + os.path.abspath(html).replace('\\', '/'))
    for i, s in enumerate(sels):
        el = pg.query_selector(s)
        if not el: print('missing', s); continue
        out = '%s-%d.png' % (prefix, i)
        el.screenshot(path=out); print(out)
    b.close()

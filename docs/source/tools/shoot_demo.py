"""shoot_demo.py <url> <out_dir> - screenshots pages of a DEMO panel (simulated hardware) for the guides."""
import sys, os, time
from playwright.sync_api import sync_playwright
url, out = sys.argv[1], sys.argv[2]
pages = sys.argv[3:] or ['Status', 'Neurons', 'Chat', 'Asset queue', 'Services', 'Board Rooms', 'Features']
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={'width': 1600, 'height': 950})
    pg.goto(url); time.sleep(6)
    pg.screenshot(path=os.path.join(out, 'panel-home.png'))
    for name in pages:
        try:
            el = pg.get_by_text(name, exact=True).first
            el.click(timeout=4000); time.sleep(4)
            fn = os.path.join(out, 'panel-' + name.lower().replace(' ', '-') + '.png')
            pg.screenshot(path=fn); print(fn)
        except Exception as e: print('skip', name, str(e)[:80])
    b.close()

# Local-Brain pin library for coding agents (Continue in Local-Brain Code), as a tiny MCP server over stdin/stdout.
# Tools:  pin_search(query)  -> the best pages of C:\LocalAI\Library\Pinouts (boards, modules, drivers) with a short preview
#         pin_page(page)     -> one page's text (pin table, default I2C/SPI/UART pins, I2C addresses, example code)
# Search goes through the panel's library search (meaning + words, port 8190); if the panel is down, a plain word search
# over the page names. Read-only, standard library only, never leaves this PC.
import json, os, re, sys, urllib.request

LIB = r'C:\LocalAI\Library\Pinouts'
HUB = 'http://127.0.0.1:8190'
PAGE_MAX = 9000

TOOLS = [
    {'name': 'pin_search', 'description': 'Search the offline pin library (ESP32 / RP2040 / Arduino / Raspberry Pi boards, sensor and display '
     'modules, Adafruit drivers) for pin maps, default I2C/SPI/UART pins and I2C addresses. Use before choosing pins or an I2C address.',
     'inputSchema': {'type': 'object', 'properties': {'query': {'type': 'string', 'description': 'board or module name plus what you need, e.g. "ESP32-S3 DevKitC default SDA SCL"'}},
                     'required': ['query']}, 'annotations': {'readOnlyHint': True}},
    {'name': 'pin_page', 'description': 'Read one page of the pin library by the "page" value pin_search returned.',
     'inputSchema': {'type': 'object', 'properties': {'page': {'type': 'string'}}, 'required': ['page']}, 'annotations': {'readOnlyHint': True}},
]


def preview(text):
    lines = [l for l in str(text).splitlines() if l.strip() and not l.startswith('Name words:')]
    return ' | '.join(lines[:6])[:400]


def search_panel(q):
    req = urllib.request.Request(HUB + '/api/library', json.dumps({'action': 'search', 'name': 'Pinouts', 'q': q}).encode('utf-8'),
                                 {'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=60) as r: d = json.loads(r.read().decode('utf-8'))
    out, seen = [], set()
    for h in d.get('hits') or []:
        f = h.get('file')
        if not f or f in seen: continue
        seen.add(f); out.append({'page': f, 'preview': preview(h.get('text'))})
    return out[:8]


def search_words(q):
    words = [w for w in re.findall(r'[a-z0-9]+', q.lower()) if len(w) > 1]
    scored = []
    for root, _, files in os.walk(LIB):
        for n in files:
            if not n.endswith('.md'): continue
            name = n.lower(); s = sum(1 for w in words if w in name)
            if s: scored.append((s, os.path.relpath(os.path.join(root, n), LIB)))
    scored.sort(key=lambda x: -x[0])
    return [{'page': p, 'preview': ''} for _, p in scored[:8]]


CHIPS = ('esp32s3', 'esp32s2', 'esp32c3', 'esp32c5', 'esp32c6', 'esp32c61', 'esp32h2', 'esp32p4', 'esp32')


def chip_pages(q):
    """Espressif dev kits (DevKitC, DevKitM, "dev board") use the chip's generic Arduino page, e.g. 'ESP32S3 Dev Module (esp32s3).md':
    always offer it first when the question names a chip, because board names rarely match it"""
    flat = re.sub(r'[^a-z0-9]', '', q.lower()); out = []
    d = os.path.join(LIB, 'Arduino-ESP32')
    for chip in CHIPS:
        if chip in flat:
            for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
                if n.endswith('(%s).md' % chip):
                    t = open(os.path.join(d, n), encoding='utf-8', errors='replace').read()
                    out.append({'page': os.path.join('Arduino-ESP32', n), 'preview': 'Arduino defaults for any plain %s dev kit (DevKitC etc.): ' % chip.upper()
                                + preview(t)})
            break                                         # the longest chip name that matches (esp32s3 before esp32)
    return out


def pin_search(a):
    q = str(a.get('query') or '').strip()
    if not q: return 'Give a query.'
    try: hits = search_panel(q)
    except Exception: hits = search_words(q)
    extra = chip_pages(q); have = {h['page'] for h in extra}
    hits = extra + [h for h in hits if h['page'] not in have]
    if not hits: return 'Nothing found for "%s". Try the board or chip name only.' % q
    return '\n'.join('- page: %s\n  %s' % (h['page'], h['preview']) for h in hits)


def pin_page(a):
    p = str(a.get('page') or '').strip().replace('/', os.sep)
    fp = os.path.abspath(os.path.join(LIB, p))
    if not fp.startswith(os.path.abspath(LIB) + os.sep) or not os.path.isfile(fp): return 'No such page: %s' % p
    t = open(fp, encoding='utf-8', errors='replace').read()
    t = '\n'.join(l for l in t.splitlines() if not l.startswith('Name words:'))
    return t if len(t) <= PAGE_MAX else t[:PAGE_MAX] + '\n... (page cut at %d characters)' % PAGE_MAX


def reply(i, result=None, error=None):
    m = {'jsonrpc': '2.0', 'id': i}
    if error: m['error'] = {'code': -32601, 'message': error}
    else: m['result'] = result
    sys.stdout.write(json.dumps(m) + '\n'); sys.stdout.flush()


def main():
    for line in sys.stdin:
        try: m = json.loads(line)
        except Exception: continue
        meth, i = m.get('method'), m.get('id')
        if i is None: continue                                   # notifications
        if meth == 'initialize':
            reply(i, {'protocolVersion': (m.get('params') or {}).get('protocolVersion') or '2024-11-05',
                      'capabilities': {'tools': {}}, 'serverInfo': {'name': 'localbrain-pins', 'version': '1.0'}})
        elif meth == 'tools/list': reply(i, {'tools': TOOLS})
        elif meth == 'tools/call':
            p = m.get('params') or {}; fn = {'pin_search': pin_search, 'pin_page': pin_page}.get(p.get('name'))
            if not fn: reply(i, error='unknown tool'); continue
            try: txt = fn(p.get('arguments') or {})
            except Exception as e: txt = 'Error: %s' % e
            reply(i, {'content': [{'type': 'text', 'text': txt}]})
        elif meth == 'ping': reply(i, {})
        else: reply(i, error='unknown method %s' % meth)


if __name__ == '__main__':
    main()

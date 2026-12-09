"""Tests for the Gemini tab (Panel/parts/94q_gemini_desk.py) with a stub panel namespace. No network, no Edge.
   python t_gemini_desk.py              run the tests
   python t_gemini_desk.py --serve 8299 serve the tab on a stub page (for a look in a browser)"""
import json, os, re, shutil, subprocess, sys, tempfile, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
PART = os.path.join(REPO, 'Panel', 'parts', '94q_gemini_desk.py')
sys.path.insert(0, os.path.join(REPO, 'Tools'))
import review_queue  # noqa: E402


def load_part(root):
    routes, scripts = {}, []
    tools = os.path.join(root, 'Tools'); os.makedirs(tools, exist_ok=True)
    shutil.copy(os.path.join(REPO, 'Tools', 'review_queue.py'), tools)
    os.makedirs(os.path.join(tools, 'gemini_bridge'), exist_ok=True)
    open(os.path.join(tools, 'gemini_bridge', 'bridge.py'), 'w').close()
    open(os.path.join(tools, 'Gemini-Bridge.ps1'), 'w').close()

    def load_json(p, d):
        try:
            with open(p, encoding='utf-8') as f: return json.load(f)
        except (OSError, ValueError): return d
    ns = {'os': os, 'sys': sys, 'json': json, 're': re, 'time': time, 'shutil': shutil, 'subprocess': subprocess,
          'J': os.path.join, 'ROOT': root, 'TOOLS': tools, 'HERE': os.path.join(REPO, 'Panel'), 'WIN': False, 'NOWIN': 0,
          'load_json': load_json, 'ext_route': lambda m, p, fn: routes.__setitem__((m, p), fn), 'ext_page_script': scripts.append}
    with open(PART, encoding='utf-8') as f: exec(compile(f.read(), PART, 'exec'), ns)
    ns['_routes'], ns['_scripts'] = routes, scripts
    return ns


class H:
    def __init__(self, local=True): self.local = local
    def local_only(self): return self.local


class Desk(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = self.tmp.name
        os.environ['LOCALAI_ROOT'] = self.root; os.environ.pop('LB_REVIEW_QUEUE', None)
        self.ns = load_part(self.root)
        self.get = self.ns['_routes'][('GET', '/api/x/gemini')]
        self.item = self.ns['_routes'][('GET', '/api/x/gemini/item')]
        self.post = self.ns['_routes'][('POST', '/api/x/gemini')]

    def tearDown(self): self.tmp.cleanup()

    def test_state_and_queue_flow(self):
        s = self.get(H(), {})
        self.assertFalse(s['bridge']['set_up']); self.assertFalse(s['bridge']['on'])
        self.assertEqual(self.ns['_scripts'], ['/x/gemini.js'])
        st = os.path.join(self.root, 'Staged', 'feat-y'); os.makedirs(st)
        with open(os.path.join(st, 'REVIEW-BRIEF.md'), 'w') as f: f.write('brief')
        with open(os.path.join(st, 'feat-y.patch'), 'w') as f: f.write('diff')
        self.assertEqual([x['name'] for x in self.get(H(), {})['staged']], ['feat-y'])
        r = self.post(H(), {'action': 'queue_staged', 'folder': 'feat-y'})
        self.assertIn('Queued', r['message'])
        s = self.get(H(), {}); self.assertEqual(s['counts'], {'waiting': 1, 'answered': 0, 'done': 0})
        iid = s['items'][0]['id']
        # a reply as the bridge writes it
        d = os.path.join(self.root, 'Review-Queue', 'replies', iid); os.makedirs(d)
        with open(os.path.join(d, 'r1.json'), 'w') as f:
            json.dump({'rev': 1, 'verdict': 'NO-GO', 'summary': 'one blocker', 'findings': [], 'patch_file': 'r1.patch'}, f)
        with open(os.path.join(d, 'r1.patch'), 'w') as f: f.write('--- a\n+++ b\n')
        s = self.get(H(), {}); self.assertEqual(s['counts']['answered'], 1); self.assertEqual(s['items'][0]['verdict'], 'NO-GO')
        it = self.item(H(), {'id': [iid]})
        self.assertEqual(it['replies'][0]['_patch'], '--- a\n+++ b\n')
        self.post(H(), {'action': 'archive', 'id': iid})
        self.assertEqual(self.get(H(), {})['counts']['done'], 1)
        with self.assertRaises(ValueError): self.post(H(), {'action': 'archive', 'id': iid})

    def test_guards(self):
        for a in ('open', 'bridge_on', 'address', 'queue_staged', 'archive', 'reveal'):
            with self.assertRaises(PermissionError): self.post(H(local=False), {'action': a})
        for bad in ('..', '../Keys', 'a/b', ''):
            with self.assertRaises(ValueError): self.post(H(), {'action': 'queue_staged', 'folder': bad})
        with self.assertRaises(ValueError): self.item(H(), {'id': ['../../Keys/x']})
        self.assertEqual(self.item(H(), {})['message'], 'no id')      # bare call (smoke test) answers, no error
        with self.assertRaises(RuntimeError): self.post(H(), {'action': 'address'})      # not on yet
        with self.assertRaises(RuntimeError): self.post(H(), {'action': 'bridge_on'})    # not set up yet

    def test_address_and_no_secret_in_state(self):
        os.makedirs(os.path.join(self.root, 'Keys'))
        with open(os.path.join(self.root, 'Keys', 'gemini-bridge.json'), 'w') as f:
            json.dump({'port': 8197, 'secret': 'S3cretS3cretS3cretS3cret', 'public_host': 'pc.tail.ts.net:8443', 'idle_off_minutes': 120}, f)
        s = self.get(H(), {})
        self.assertNotIn('S3cret', json.dumps(s)); self.assertTrue(s['bridge']['set_up'])
        self.assertEqual(self.post(H(), {'action': 'address'})['address'], 'https://pc.tail.ts.net:8443/S3cretS3cretS3cretS3cret/mcp')

    def test_reveal_only_listed_files(self):
        clip = os.path.join(self.root, 'c.mp4'); open(clip, 'wb').close()
        iid = review_queue.enqueue_video_check(clip, 'UNSURE', 'n', root=self.root)
        self.assertEqual(self.post(H(), {'action': 'reveal', 'id': iid, 'name': 'c.mp4'})['path'], os.path.abspath(clip))
        with self.assertRaises(ValueError): self.post(H(), {'action': 'reveal', 'id': iid, 'name': 'other.mp4'})


def serve(port):
    import http.server, urllib.parse
    root = tempfile.mkdtemp(); os.environ['LOCALAI_ROOT'] = root
    ns = load_part(root)
    st = os.path.join(root, 'Staged', 'gemini-bridge'); os.makedirs(st)
    open(os.path.join(st, 'REVIEW-BRIEF.md'), 'w').write('b'); open(os.path.join(st, 'x.patch'), 'w').write('d')
    os.makedirs(os.path.join(root, 'Keys'))
    json.dump({'port': 8197, 'secret': 'x' * 20, 'public_host': 'pc.tail.ts.net:8443', 'idle_off_minutes': 120}, open(os.path.join(root, 'Keys', 'gemini-bridge.json'), 'w'))
    clip = os.path.join(root, 'clip_014_0420s.mp4'); open(clip, 'wb').close()
    a = review_queue.enqueue_video_check(clip, 'UNSURE', 'notes', title='Benchmark: kz44 clip 14 (7:00-7:30), list the visual bugs', root=root)
    b = review_queue.add_staged(st, root=root)
    d = os.path.join(root, 'Review-Queue', 'replies', b); os.makedirs(d)
    json.dump({'rev': 1, 'by': 'gemini-web', 'at': '2026-12-08T15:55:10-05:00', 'verdict': 'NO-GO', 'summary': 'One blocker in the tunnel script.',
               'findings': [{'severity': 'blocker', 'file': 'Tools/Gemini-Bridge.ps1', 'line': 88, 'text': 'Funnel is left open if the bridge fails to start.'}],
               'body_markdown': '## Notes\nRest looks fine.', 'patch_file': None}, open(os.path.join(d, 'r1.json'), 'w'))
    page = ('<!doctype html><meta charset=utf-8><style>body{font-family:Segoe UI,sans-serif;background:#111;color:#ddd;margin:0;display:flex}'
            'nav{width:150px;display:flex;flex-direction:column;padding:8px}nav button{margin:2px 0;padding:6px;background:#222;color:#ddd;border:0}'
            'main{flex:1;padding:10px}main section{display:none}main section.on{display:block}</style>'
            '<nav><button data-page=chat>Chat</button><button data-page=room>Board Room</button></nav><main><section id=chat class=on>chat</section></main>'
            '<script>document.querySelector("nav").addEventListener("click",e=>{const p=e.target.dataset.page;if(!p)return;'
            'document.querySelectorAll("main section").forEach(s=>s.classList.toggle("on",s.id===p))});'
            'window.toast=(m,b)=>console.log("toast",m)</script><script src="/x/gemini.js"></script>'
            '<script>setTimeout(()=>document.querySelector("nav button[data-page=gemini]").click(),300);'
            'if(location.hash==="#item")setTimeout(()=>document.querySelector(".gmTabs button[data-k=answered]").click(),800),setTimeout(()=>document.querySelector(".gmRow").click(),1300)</script>')

    class Hd(http.server.BaseHTTPRequestHandler):
        def local_only(self): return True
        def _send(self, code, body, ct='application/json'):
            b = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code); self.send_header('Content-Type', ct); self.end_headers(); self.wfile.write(b)
        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            if u.path == '/': return self._send(200, page.encode(), 'text/html')
            fn = ns['_routes'].get(('GET', u.path))
            if not fn: return self._send(404, {'error': 'no'})
            r = fn(self, urllib.parse.parse_qs(u.query))
            if isinstance(r, tuple): return self._send(200, open(r[1], 'rb').read(), 'text/javascript')
            self._send(200, r)
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
            try: self._send(200, ns['_routes'][('POST', '/api/x/gemini')](self, body))
            except Exception as e: self._send(400, {'error': str(e)})
        def log_message(self, *a): pass
    http.server.ThreadingHTTPServer(('127.0.0.1', port), Hd).serve_forever()


if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[1] == '--serve': serve(int(sys.argv[2]))
    else: unittest.main()

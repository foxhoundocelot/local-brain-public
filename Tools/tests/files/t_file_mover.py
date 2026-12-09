# t_file_mover.py - Dec 1. Tests Panel/parts/90r_files.py (Files tab + "copy / move <file> to <PC>" in the chat) on
# throw-away folders only: a fake cluster share in a temp folder (Drives\H-Work read/write, Drives\E-Books read only,
# drives.json), fake Dell folders, two fake MSI Neurons whose "inbox" is a temp folder (a fake Neuron thread answers the
# signed get_file the way neuron.py fetch_file does: copies, checks the SHA-256). No real drive, share or PC is touched.
import hashlib, io, json, os, re, shutil, socket, sys, tempfile, threading, time, urllib.parse
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
PART = os.path.join(ROOT, 'Panel', 'parts', '90r_files.py')
ok = bad = 0
def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1; print('  ok   ' + name)
    else: bad += 1; print('  FAIL ' + name + ('  (' + str(extra)[:400] + ')' if extra else ''))

TMP = tempfile.mkdtemp(prefix='fm_')
SHARE = os.path.join(TMP, 'share'); H = os.path.join(SHARE, 'Drives', 'H-Work'); E = os.path.join(SHARE, 'Drives', 'E-Books')
DELL_IN = os.path.join(TMP, 'dell-inbox'); DELL_AS = os.path.join(TMP, 'dell-assets'); XFER_DIR = os.path.join(TMP, 'xfer')
INBOX = {'n1': os.path.join(TMP, 'thin-inbox'), 'n2': os.path.join(TMP, 'ge76-inbox')}
for d in (H, E, DELL_AS, os.path.join(SHARE, 'Keys'), *INBOX.values()): os.makedirs(d)
json.dump({'drives': [{'letter': 'H', 'label': 'Work', 'folder': 'H-Work', 'mode': 'rw'}, {'letter': 'E', 'label': 'Books', 'folder': 'E-Books', 'mode': 'ro'}]},
          open(os.path.join(SHARE, 'Drives', 'drives.json'), 'w'))
def put(p, data):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'wb') as f: f.write(data if isinstance(data, bytes) else data.encode())
def sha(p): return hashlib.sha256(open(p, 'rb').read()).hexdigest()
put(os.path.join(SHARE, 'pump-manual.pdf'), b'%PDF pump ' * 5000)
put(os.path.join(SHARE, 'panel-config.json'), '{"secret": 1}')
put(os.path.join(SHARE, 'Keys', 'k.txt'), 'secret')
put(os.path.join(E, 'Manuals', 'lathe-manual.pdf'), b'lathe ' * 3000)
PCROOT = os.path.join(TMP, 'pc', 'Docs')            # stands in for D:\Docs on the MSI Thin (its AI-readable folder)
put(os.path.join(PCROOT, 'only-on-thin.pdf'), b'thin pdf ' * 4000)
put(os.path.join(SHARE, 'Proj', 'a.txt'), 'A'); put(os.path.join(SHARE, 'Proj', 'sub', 'b.txt'), 'B' * 10000)


class Intra:
    def drives_file(self, site=None): return os.path.join(SHARE, 'Drives', 'drives.json')
    def drop_dir(self, site=None, make=True): return os.path.join(SHARE, 'Intranet')
    def drive_list(self, site=None):
        j = json.load(open(self.drives_file()))
        return [{'letter': d['letter'], 'label': d['label'], 'folder': d['folder'], 'path': os.path.join(SHARE, 'Drives', d['folder']), 'mode': d['mode'], 'search': []} for d in j['drives']]


def beat(name, nid, ver='2.15.0', access=None): return {'name': name, 'id': nid, 'neuron': ver, 'access': access or {}}
NODES = {'n1': {'beat': beat('THIN-LAPTOP', 'n1', access={'read': [PCROOT]}), 'on': True, 'ip': '127.0.0.1'},
         'n2': {'beat': beat('MSI-GE76', 'n2'), 'on': True},
         'ph': {'beat': beat('PHONE', 'ph'), 'on': True}}
LABELS = {'n1': 'MSI Thin', 'n2': 'MSI GE76', 'ph': 'Phone'}
NODE_CMDS, XFER, LOG, CID = {}, {}, [], [0]
OWNER = [True]
NEURON = {'fail': False}
REMOTE_HITS = {'MSI Thin': {'results': [{'path': os.path.join(PCROOT, 'only-on-thin.pdf'), 'kb': 12, 'modified': '2026-11-30'}]}}


def _cid(p): CID[0] += 1; return '%s%d' % (p, CID[0])
def xsafe_name(n):
    n = os.path.basename(str(n or '').replace('\\', '/')); n = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', '_', n).strip(' .')
    if not n: raise RuntimeError('Bad file name.')
    return n[:150]
def xsafe_folder(f):
    parts = [p for p in re.split(r'[\\/]+', str(f or '')) if p and p not in ('.', '..')]
    return '/'.join(parts)[:120]
def ver_tuple(v): return tuple(int(x) for x in re.findall(r'\d+', str(v or '0'))[:3])


def fake_neuron():
    """answers get_file like neuron.py fetch_file: reads the staged file, checks size + SHA-256, saves it in its inbox"""
    while True:
        for nid in list(NODE_CMDS):
            while NODE_CMDS.get(nid):
                c = NODE_CMDS[nid].pop(0)
                if c['action'] != 'get_file': continue
                b = json.loads(c['args']['signed']['body'])
                rec = XFER[b['xid']]; rec['state'] = 'fetching'
                data = open(rec['path'], 'rb').read()
                if NEURON['fail']: data = data + b'x'
                if hashlib.sha256(data).hexdigest() != b['sha256'] or len(data) != b['size']:
                    rec.update(state='failed', note='the file does not match its fingerprint (SHA-256): thrown away'); continue
                d = os.path.join(INBOX[nid], *[x for x in b['folder'].split('/') if x]); os.makedirs(d, exist_ok=True)
                dest = os.path.join(d, b['name']); open(dest, 'wb').write(data)
                rec.update(state='done', note='saved %s' % dest)
        time.sleep(0.05)
threading.Thread(target=fake_neuron, daemon=True).start()


class FakeHandler:
    def chat(self, b): return ('passed on', None)
    def archive_reply(self, text): return ('reply', text)
EXT = {'routes': [], 'raw': [], 'busy': [], 'scripts': [], 'bg': []}
G = {'__name__': 'fm', 're': re, 'os': os, 'time': time, 'json': json, 'socket': socket, 'threading': threading, 'shutil': shutil,
     'hashlib': hashlib, 'urllib': urllib, 'J': os.path.join, 'ROOT': TMP, 'HERE': os.path.join(ROOT, 'Panel'), 'DEMO': False,
     'CFG': {}, 'SITE': {}, 'plog': LOG.append, 'intranet_mod': lambda: Intra(),
     'NODES': NODES, 'NODE_LOCK': threading.Lock(), 'node_online': lambda l: bool(l) and l.get('on'), 'node_is_phone': lambda n: n == 'ph',
     'node_label': lambda n: LABELS.get(n, n), 'nodes_saved': lambda: {'n1': {'approved': True}, 'n2': {'approved': True}, 'ph': {'approved': True}},
     'ver_tuple': ver_tuple, '_cid': _cid, 'signed': lambda o: {'body': json.dumps(o), 'sig': 'x'}, 'NODE_CMDS': NODE_CMDS,
     'XFER': XFER, 'XFER_LOCK': threading.Lock(), 'XFER_DIR': XFER_DIR, 'XFER_MAX': 8 * 1024 ** 3, '_xsafe_name': xsafe_name, '_xsafe_folder': xsafe_folder,
     'node_files': lambda nid, op, args, wait=60: {'entries': [{'name': 'x.pdf', 'dir': False, 'kb': 3}]} if op == 'list' else {},
     'files_search_all': lambda q, kind='', pc='', limit=25: {'by_pc': {k: v for k, v in REMOTE_HITS.items() if all(w in v['results'][0]['path'].lower() for w in q.lower().split())}},
     'cur_user': lambda: 'owner', 'is_owner': lambda: OWNER[0], 'Handler': FakeHandler,
     'ext_route': lambda m, p, fn, prefix=False: EXT['routes'].append((m, p)), 'ext_raw_route': lambda p, fn: EXT['raw'].append(p),
     'ext_door_route': lambda m, p, fn: EXT['routes'].append(('door ' + m, p)),
     'ext_busy_check': lambda fn: EXT['busy'].append(fn), 'ext_page_script': lambda u: EXT['scripts'].append(u), 'ext_background': lambda fn: EXT['bg'].append(fn)}
exec(compile(open(PART, encoding='utf-8').read(), PART, 'exec'), G)
G['FM_DELL'] = [{'id': 'dell', 'name': 'Dell inbox', 'path': DELL_IN, 'mode': 'rw'}, {'id': 'dell-assets', 'name': 'Dell assets', 'path': DELL_AS, 'mode': 'ro'}]
G['fm_hub'] = lambda: 'HUB-PC'
# A94 (Dec 1): the PC words come from site.json cluster.files_aliases now; this test uses its own table
SITEV = {'cluster.files_aliases': {'hub-pc': ['dell', 'hub'], 'THIN-LAPTOP': ['msi thin', 'thin', 'msi'], 'X': 'solo', 'Y': []}}
G['site'] = lambda p, d=None: SITEV.get(p, d)
check('PC words read from site.json (upper-cased hosts, a lone word ok, empty dropped)', G['fm_hosts']() == {'HUB-PC': ['dell', 'hub'], 'THIN-LAPTOP': ['msi thin', 'thin', 'msi'], 'X': ['solo']}, G['fm_hosts']())
SITEV.clear(); check('no site.json key -> no PC words (nothing breaks)', G['fm_hosts']() == {})
G['FM_HOSTS'] = {'HUB-PC': ['dell', 'hub', 't5610', 'the hub', 'dell t5610'], 'THIN-LAPTOP': ['msi thin', 'thin', 'msi']}
G['FM_RECYCLE'] = False                       # the recycle script deletes for good here: no test files in the real Recycle Bin

# a test node door on a spare port (the panel's own door is never used); node_run = the real script, run by PowerShell here
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import subprocess, base64
class Door(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'
    def log_message(self, *a): pass
    def send(self, code, body):
        data = json.dumps(body).encode(); self.send_response(code); self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_POST(self):
        if self.path.split('?')[0] == '/neuron/x/files/put': return G['fm_door_put'](self)
        self.send(404, {})
    def do_GET(self):
        if self.path.split('?')[0] == '/neuron/x/files/sent': return G['fm_door_sent'](self)
        self.send(404, {})
DOOR = ThreadingHTTPServer(('127.0.0.1', 0), Door); DOOR.daemon_threads = True
threading.Thread(target=DOOR.serve_forever, daemon=True).start()
G['NODE_PORT'] = DOOR.server_address[1]; G['base64'] = base64
RUNS = []
def node_run(who, script, timeout=120, wait=150):
    """like a Neuron's run_signed: the script in a .ps1 (UTF-8 with BOM), PowerShell 5.1, output + exit code back"""
    RUNS.append(script)
    ps1 = os.path.join(TMP, 'run%d.ps1' % len(RUNS))
    with open(ps1, 'w', encoding='utf-8-sig') as f: f.write("$ProgressPreference='SilentlyContinue'; try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch { }\r\n" + script)
    p = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', ps1], capture_output=True, text=True,
                       encoding='utf-8', errors='replace', timeout=timeout, stdin=subprocess.DEVNULL)
    out = ((p.stdout or '') + (('\n[stderr]\n' + p.stderr) if (p.stderr or '').strip() else '')).strip()
    return {'ok': p.returncode == 0, 'out': out, 'note': 'exit %s: %s' % (p.returncode, out.splitlines()[-1] if out else '')}
G['node_run'] = node_run


def wait_job(jid, t=20):
    t0 = time.time()
    while time.time() - t0 < t:
        j = G['FM']['jobs'][jid]
        if j['state'] in ('done', 'failed', 'cancelled'): return j
        time.sleep(0.05)
    return G['FM']['jobs'][jid]
def job(op, items, to):
    return wait_job(G['fm_job_new'](op, items, to)['id'])
def err(fn, *a):
    try: fn(*a); return ''
    except Exception as e: return str(e)

print('== routes and hooks')
check('routes registered', ('GET', '/api/x/files/list') in EXT['routes'] and ('POST', '/api/x/files/copy') in EXT['routes'] and '/api/x/files/upload' in EXT['raw'])
check('page script + busy check + catalog loop', '/x/files.js' in EXT['scripts'] and EXT['busy'] and EXT['bg'])
check('the page script file exists', os.path.isfile(os.path.join(ROOT, 'Panel', 'ui', 'x_files.js')))

print('== places')
P = {p['id']: p for p in G['fm_places']()}
check('share, drives H (rw) and E (ro), Dell places', P['share']['mode'] == 'rw' and P['drive:H']['mode'] == 'rw' and P['drive:E']['mode'] == 'ro' and 'dell' in P, list(P))
check('PC inboxes for both MSIs, not for the phone', 'pc:n1' in P and 'pc:n2' in P and 'pc:ph' not in P)
check('readable folders only where access is set', 'pcr:n1' in P and 'pcr:n2' not in P)
check('share root found from drives.json', os.path.normcase(P['share']['path']) == os.path.normcase(SHARE))

print('== listing and paths')
L = G['fm_list']('share', '')
names = [e['name'] for e in L['entries']]
check('share hides Drives (drives have their own places)', 'Drives' not in names, names)
check('secrets hidden (Keys, panel-config.json)', 'Keys' not in names and 'panel-config.json' not in names, names)
check('files have size and date', any(e['name'] == 'pump-manual.pdf' and e['size'] == 50000 and e['mtime'] for e in L['entries']))
check('a read-only drive says so', 'Read only' in G['fm_list']('drive:E', '')['note'] and not G['fm_list']('drive:E', '')['writable'])
check('.. refused', 'Bad path' in err(G['fm_list'], 'share', 'Proj/../..'))
check('Drives through the share refused', 'own places' in err(G['fm_list'], 'share', 'Drives/E-Books'))
check('secret path refused', 'secrets' in err(G['fm_list'], 'share', 'Keys'))
check('inbox: drop only, explained', 'Downloads' in G['fm_list']('pc:n1', '')['note'])
check('PC readable folders: roots then a listing', G['fm_list']('pcr:n1', '')['entries'][0]['name'] == PCROOT and G['fm_list']('pcr:n1', PCROOT)['entries'][0]['size'] == 3072)

print('== copy and move between places')
src = os.path.join(SHARE, 'pump-manual.pdf'); h0 = sha(src)
j = job('copy', [{'place': 'share', 'path': 'pump-manual.pdf'}], {'place': 'drive:H', 'path': ''})
d = os.path.join(H, 'pump-manual.pdf')
check('copy done and checked', j['state'] == 'done' and os.path.isfile(d) and sha(d) == h0 and os.path.isfile(src), j['note'])
check('progress counted copy + check (100%)', G['fm_pub'](j)['pct'] == 100.0 and j['total'] == 100000)
check('no .lbpart left', not [f for f in os.listdir(H) if f.endswith('.lbpart')])
j = job('copy', [{'place': 'share', 'path': 'pump-manual.pdf'}], {'place': 'drive:H', 'path': ''})
check('a name already there gets " (2)"', j['state'] == 'done' and os.path.isfile(os.path.join(H, 'pump-manual (2).pdf')), os.listdir(H))
check('copy into a read-only drive refused', 'read only' in err(G['fm_job_new'], 'copy', [{'place': 'share', 'path': 'pump-manual.pdf'}], {'place': 'drive:E', 'path': ''}))
check('move out of a read-only drive refused', 'read only' in err(G['fm_job_new'], 'move', [{'place': 'drive:E', 'path': 'Manuals/lathe-manual.pdf'}], {'place': 'drive:H', 'path': ''}))
check('copy out of a read-only drive is fine', job('copy', [{'place': 'drive:E', 'path': 'Manuals/lathe-manual.pdf'}], {'place': 'dell', 'path': ''})['state'] == 'done' and os.path.isfile(os.path.join(DELL_IN, 'lathe-manual.pdf')))
check('a folder into itself refused', 'inside itself' in err(G['fm_job_new'], 'copy', [{'place': 'share', 'path': 'Proj'}], {'place': 'share', 'path': 'Proj/sub'}))
check('missing target folder refused', 'not there' in err(G['fm_job_new'], 'copy', [{'place': 'share', 'path': 'Proj'}], {'place': 'drive:H', 'path': 'nope'}))
j = job('move', [{'place': 'share', 'path': 'Proj'}], {'place': 'drive:H', 'path': ''})
check('move a folder: tree copied + checked', j['state'] == 'done' and open(os.path.join(H, 'Proj', 'sub', 'b.txt')).read() == 'B' * 10000, j['note'])
check('move a folder: originals gone only after', not os.path.exists(os.path.join(SHARE, 'Proj')))
put(os.path.join(H, 'r.txt'), 'rename me'); os.makedirs(os.path.join(H, 'Into'))
j = job('move', [{'place': 'drive:H', 'path': 'r.txt'}], {'place': 'drive:H', 'path': 'Into'})
check('move inside one place = rename', j['state'] == 'done' and os.path.isfile(os.path.join(H, 'Into', 'r.txt')) and not os.path.exists(os.path.join(H, 'r.txt')) and j['total'] == 0)

print('== a bad copy and cancel never lose the original')
put(os.path.join(SHARE, 'keep.bin'), os.urandom(300000))
real = G['fm_hash_file']; G['fm_hash_file'] = lambda p, job: 'not-the-same'
j = job('move', [{'place': 'share', 'path': 'keep.bin'}], {'place': 'drive:H', 'path': ''})
G['fm_hash_file'] = real
check('check mismatch: job failed, says so', j['state'] == 'failed' and 'does not match' in j['note'], j['note'])
check('check mismatch: original kept, no copy left', os.path.isfile(os.path.join(SHARE, 'keep.bin')) and not os.path.exists(os.path.join(H, 'keep.bin')) and not os.path.exists(os.path.join(H, 'keep.bin.lbpart')))
put(os.path.join(SHARE, 'big.bin'), os.urandom(8 * 2**20))
G['FM_CHUNK'] = 64 * 1024
realinto = G['fm_hash_into']
def slow(src, dest, jb, h):
    G['time'].sleep(0.0)
    with open(src, 'rb') as f, open(dest, 'wb') as o:
        while True:
            G['fm_cancelled'](jb); b = f.read(65536)
            if not b: break
            o.write(b); h.update(b); jb['done'] += len(b); time.sleep(0.002)
G['fm_hash_into'] = slow
jid = G['fm_job_new']('move', [{'place': 'share', 'path': 'big.bin'}], {'place': 'drive:H', 'path': ''})['id']
time.sleep(0.15); G['fm_cancel'](jid); j = wait_job(jid)
G['fm_hash_into'] = realinto; G['FM_CHUNK'] = 1 << 20
check('cancel: job cancelled', j['state'] == 'cancelled' and 'no original was deleted' in j['note'], (j['state'], j['note']))
check('cancel: original kept, half file thrown away', os.path.getsize(os.path.join(SHARE, 'big.bin')) == 8 * 2**20 and not os.path.exists(os.path.join(H, 'big.bin')) and not os.path.exists(os.path.join(H, 'big.bin.lbpart')), os.listdir(H))
check('cancel a finished job: says so', 'already finished' in G['fm_cancel'](jid)['message'])

print('== into a PC inbox (signed get_file, the PC checks the SHA-256)')
put(os.path.join(SHARE, 'for-thin.txt'), 'hello thin')
j = job('copy', [{'place': 'share', 'path': 'for-thin.txt'}], {'place': 'pc:n1', 'path': ''})
check('copy to a PC inbox: saved there, original kept', j['state'] == 'done' and open(os.path.join(INBOX['n1'], 'for-thin.txt')).read() == 'hello thin' and os.path.isfile(os.path.join(SHARE, 'for-thin.txt')), j['note'])
check('staging folder cleaned up', not os.listdir(XFER_DIR))
put(os.path.join(H, 'Pack', 'x.txt'), 'x'); put(os.path.join(H, 'Pack', 'deep', 'y.txt'), 'y')
j = job('move', [{'place': 'drive:H', 'path': 'Pack'}], {'place': 'pc:n2', 'path': ''})
check('move a folder to a PC: sub-folders kept, originals deleted after', j['state'] == 'done' and os.path.isfile(os.path.join(INBOX['n2'], 'Pack', 'deep', 'y.txt')) and not os.path.exists(os.path.join(H, 'Pack')), j['note'])
NEURON['fail'] = True; put(os.path.join(H, 'precious.txt'), 'precious')
j = job('move', [{'place': 'drive:H', 'path': 'precious.txt'}], {'place': 'pc:n1', 'path': ''})
NEURON['fail'] = False
check('PC refuses a bad file: move failed, original kept', j['state'] == 'failed' and os.path.isfile(os.path.join(H, 'precious.txt')), j['note'])
print('== phase 2: files OFF a PC (real PowerShell scripts, a test door on a spare port)')
put(os.path.join(PCROOT, 'report.pdf'), os.urandom(3 * 2**20 + 17))
pack = os.path.join(PCROOT, 'Pack')
put(os.path.join(pack, 'a.txt'), 'a'); put(os.path.join(pack, 'deep', "it's café ñ.txt"), 'unicode and a quote')
put(os.path.join(pack, 'empty.bin'), b''); put(os.path.join(pack, 'id_rsa'), 'never taken')
h0 = sha(os.path.join(PCROOT, 'report.pdf'))
j = job('copy', [{'place': 'pcr:n1', 'path': os.path.join(PCROOT, 'report.pdf')}], {'place': 'drive:H', 'path': ''})
check('copy a file off a PC: there, checked, original kept', j['state'] == 'done' and sha(os.path.join(H, 'report.pdf')) == h0 and os.path.isfile(os.path.join(PCROOT, 'report.pdf')), j['note'])
check('progress 100%, no .lbpart, door token gone', G['fm_pub'](j)['pct'] == 100.0 and not os.path.exists(os.path.join(H, 'report.pdf.lbpart')) and not G['FM']['pulls'])
j = job('copy', [{'place': 'pcr:n1', 'path': pack}], {'place': 'dell', 'path': ''})
check('copy a folder off a PC: sub-folders, odd names, empty file', j['state'] == 'done' and open(os.path.join(DELL_IN, 'Pack', 'deep', "it's café ñ.txt"), encoding='utf-8').read() == 'unicode and a quote'
      and os.path.getsize(os.path.join(DELL_IN, 'Pack', 'empty.bin')) == 0, j['note'])
check('a secrets-looking file is not taken (and says so)', not os.path.exists(os.path.join(DELL_IN, 'Pack', 'id_rsa')) and 'id_rsa' in j['note'], j['note'])
j = job('move', [{'place': 'pcr:n1', 'path': os.path.join(PCROOT, 'report.pdf')}], {'place': 'drive:H', 'path': ''})
check('move a file off a PC: copy checked, then the original deleted', j['state'] == 'done' and sha(os.path.join(H, 'report (2).pdf')) == h0 and not os.path.exists(os.path.join(PCROOT, 'report.pdf')), j['note'])
j = job('move', [{'place': 'pcr:n1', 'path': pack}], {'place': 'pc:n2', 'path': ''})
check("move a folder from one PC into another PC's inbox", j['state'] == 'done' and open(os.path.join(INBOX['n2'], 'Pack', 'deep', "it's café ñ.txt"), encoding='utf-8').read() == 'unicode and a quote', j['note'])
check('... originals deleted, only the never-taken file is left behind (and named)', os.path.isdir(pack) and os.listdir(pack) == ['id_rsa'] and 'other files are still in it' in j['note'], (os.listdir(pack) if os.path.isdir(pack) else None, j['note']))
put(os.path.join(PCROOT, 'tamper.bin'), os.urandom(200000))
real_send = G['fm_send_ps']
G['fm_send_ps'] = lambda src, url: real_send(src, url).replace("$sha = (Get-FileHash -LiteralPath $x.FullName -Algorithm SHA256).Hash.ToLower()", "$sha = '" + '0' * 64 + "'")
j = job('move', [{'place': 'pcr:n1', 'path': os.path.join(PCROOT, 'tamper.bin')}], {'place': 'drive:H', 'path': ''})
G['fm_send_ps'] = real_send
check('hashes differ: failed, nothing kept, original on the PC kept', j['state'] == 'failed' and 'different' in j['note'] and not os.path.exists(os.path.join(H, 'tamper.bin'))
      and not os.path.exists(os.path.join(H, 'tamper.bin.lbpart')) and os.path.isfile(os.path.join(PCROOT, 'tamper.bin')), j['note'])
jid = G['fm_job_new']('move', [{'place': 'pcr:n1', 'path': os.path.join(PCROOT, 'tamper.bin')}], {'place': 'drive:H', 'path': ''})['id']
time.sleep(0.3); G['fm_cancel'](jid); j = wait_job(jid, 60)
check('cancel during a pull: cancelled, nothing kept, original kept', j['state'] == 'cancelled' and not os.path.exists(os.path.join(H, 'tamper.bin')) and os.path.isfile(os.path.join(PCROOT, 'tamper.bin')), (j['state'], j['note']))
check('outside the readable folders refused', 'not inside a folder the AI may read' in err(G['fm_job_new'], 'copy', [{'place': 'pcr:n1', 'path': r'C:\Windows\win.ini'}], {'place': 'dell', 'path': ''}))
check('a whole drive refused', 'whole drive' in err(G['fm_job_new'], 'copy', [{'place': 'pcr:n1', 'path': 'C:\\'}], {'place': 'dell', 'path': ''}))
check('.. refused', 'Bad path' in err(G['fm_job_new'], 'copy', [{'place': 'pcr:n1', 'path': PCROOT + r'\..\..'}], {'place': 'dell', 'path': ''}))
check("nothing can be put into a PC's readable folders", 'read only' in err(G['fm_job_new'], 'copy', [{'place': 'share', 'path': 'for-thin.txt'}], {'place': 'pcr:n1', 'path': PCROOT}))
class BadIP:
    client_address = ('10.9.9.9', 1); path = '/neuron/x/files/put?t=TOK'; headers = {}
    def send(self, c, b): self.out = (c, b)
G['FM']['pulls']['TOK'] = {'ip': '127.0.0.1', 'exp': time.time() + 60, 'state': 'receiving', 'job': {'_cancel': False}, 'files': {}, 'skipped': []}
bi = BadIP(); G['fm_door_put'](bi)
check('the door refuses a transfer from another address', bi.out[0] == 403)
bi = BadIP(); bi.path = '/neuron/x/files/put?t=NOPE'; G['fm_door_put'](bi)
check('the door refuses an unknown token', bi.out[0] == 403)
del G['FM']['pulls']['TOK']
put(os.path.join(PCROOT, 'changed.txt'), 'v1')
st = os.stat(os.path.join(PCROOT, 'changed.txt'))
G['FM']['pulls']['RT'] = {'ip': '127.0.0.1', 'exp': time.time() + 60, 'state': 'kept', 'job': {'_cancel': False}, 'skipped': [],
                          'files': {'changed.txt': {'size': st.st_size, 'mt': 1}}}
url = 'http://127.0.0.1:%d/neuron/x/files/sent?t=RT' % G['NODE_PORT']
rr = G['fm_ps_json'](node_run('n1', G['fm_recycle_ps'](os.path.join(PCROOT, 'changed.txt'), url, False)), 'LBRECYCLE', 'MSI Thin')
del G['FM']['pulls']['RT']
check('recycle step: a file changed since it was sent is left alone', rr['ok'] == 0 and 'changed since' in ' '.join(rr['bad']) and os.path.isfile(os.path.join(PCROOT, 'changed.txt')), rr)
check('the recycle script uses the Recycle Bin when on', 'SendToRecycleBin' in G['fm_recycle_ps']('C:\\x', 'u', True) and '$recycle = $true' in G['fm_recycle_ps']('C:\\x', 'u', True))
check('quotes in paths are escaped for PowerShell', G['fm_psq']("D:\\it's") == "'D:\\it''s'")


print('== trash and new folder')
put(os.path.join(H, 'junk.txt'), 'junk')
r = G['fm_trash']('drive:H', ['junk.txt'])
check('delete = moved to _Local-Brain-Trash on the same drive', not os.path.exists(os.path.join(H, 'junk.txt')) and os.path.isfile(r['trash'][0]) and '_Local-Brain-Trash' in r['trash'][0], r)
check('nothing deleted on a read-only drive', 'read only' in err(G['fm_trash'], 'drive:E', ['Manuals']))
check('no erasing from the trash', 'already in the trash' in err(G['fm_trash'], 'drive:H', ['_Local-Brain-Trash']))
check('trash API needs confirm: true', 'confirm' in err(G['fm_api_trash'], FakeHandler(), {'place': 'drive:H', 'paths': ['x']}))
G['fm_mkdir']('drive:H', '', 'New stuff')
check('new folder', os.path.isdir(os.path.join(H, 'New stuff')) and 'read only' in err(G['fm_mkdir'], 'drive:E', '', 'x'))

print('== upload (raw body) and download')
class RawH:
    def __init__(self, body, q=''):
        self.rfile = io.BytesIO(body); self.headers = {'Content-Length': str(len(body))}; self.out = None
    def send(self, code, body, ct='application/json'): self.out = (code, body)
def U(q): return urllib.parse.urlparse('/api/x/files/upload?' + q)
h = RawH(b'uploaded bytes'); G['fm_upload'](h, 'POST', U('place=drive%3AH&path=New%20stuff&name=up.txt'))
check('upload into a rw folder', h.out[0] == 200 and open(os.path.join(H, 'New stuff', 'up.txt'), 'rb').read() == b'uploaded bytes', h.out)
h = RawH(b'x'); G['fm_upload'](h, 'POST', U('place=drive%3AE&path=&name=up.txt'))
check('upload into a read-only drive refused', h.out[0] == 400 and 'read only' in h.out[1]['error'])
h = RawH(b'short'); h.headers['Content-Length'] = '999'; G['fm_upload'](h, 'POST', U('place=drive%3AH&path=&name=cut.txt'))
check('a broken-off upload leaves nothing', h.out[0] == 400 and not [f for f in os.listdir(H) if f.startswith('cut')])
h = RawH(b'x'); h._nui = 'n1'; G['fm_upload'](h, 'POST', U('place=drive%3AH&path=&name=n.txt'))
check('not from a Neuron window', h.out[0] == 403)
class DlH:
    def __init__(self): self.wfile = io.BytesIO(); self.hd = {}
    def send_response(self, c): self.code = c
    def send_header(self, k, v): self.hd[k] = v
    def end_headers(self): pass
dh = DlH(); G['fm_download'](dh, {'place': ['drive:H'], 'path': ['pump-manual.pdf']})
check('download streams the file', dh.wfile.getvalue() == open(os.path.join(H, 'pump-manual.pdf'), 'rb').read() and 'attachment' in dh.hd['Content-Disposition'])
check('owner only', (OWNER.__setitem__(0, False), 'owner' in err(G['fm_api_list'], FakeHandler(), {'place': ['share']}))[1]); OWNER[0] = True

print('== chat helper')
os.remove(os.path.join(DELL_IN, 'lathe-manual.pdf'))
FH = FakeHandler()
def say(t): return G['files_chat'](FH, {'messages': [{'role': 'user', 'content': t}]})
r = say('copy pump-manual.pdf to the MSI')
check('two hits -> asks which file', r[0] == 'reply' and 'Which one' in r[1] and 'pump-manual' in r[1], r)
r = say('1')
check('"MSI" fits two PCs -> asks which', 'fits more than one PC' in r[1] and 'MSI Thin' in r[1] and 'MSI GE76' in r[1], r)
pick = '1' if r[1].index('MSI Thin') < r[1].index('MSI GE76') else '2'
r = say(pick)
check('confirm says where and why (inbox only) and what a copy does', 'copy' in r[1] and "MSI Thin's inbox" in r[1] and 'original stays' in r[1] and 'yes' in r[1], r)
r = say('yes')
check('yes -> done, file in the Thin inbox', r[1].startswith('Done') and os.path.isfile(os.path.join(INBOX['n1'], 'pump-manual.pdf')), r)
r = say('move lathe-manual.pdf to H')
check('move from a read-only drive becomes a copy offer', 'read only' in r[1] and '**copy**' in r[1], r)
r = say('no'); check('no -> nothing done', 'nothing done' in r[1])
r = say('move lathe-manual.pdf to Z'); check('unknown drive letter explained', 'no Z440 drive Z' in r[1], r)
r = say('copy lathe-manual.pdf to E'); check('read-only target refused with the rw list', 'read only' in r[1] and 'H: Work' in r[1], r)
r = say('copy the code to the clipboard'); check('not a file / not a place -> normal chat', r[0] == 'passed on', r)
r = say('send this to the AM5'); check('"this" is not a file name -> normal chat', r[0] == 'passed on', r)
r = say('/copy lathe-manual.pdf to pc 0'); check('"PC 0" -> asks which PC', 'not a name I know' in r[1] and 'MSI Thin' in r[1], r)
say('no')
r = say('copy only-on-thin.pdf to the dell'); check('a file on a PC: confirm says the PC sends it and the original stays', 'MSI Thin sends it' in r[1] and 'stays on MSI Thin' in r[1], r)
r = say('yes'); check('... yes -> pulled off the PC into the Dell inbox', r[1].startswith('Done') and open(os.path.join(DELL_IN, 'only-on-thin.pdf'), 'rb').read() == b'thin pdf ' * 4000, r)
r = say('move only-on-thin.pdf to the thin'); r = say('2' if r[1].index('MSI Thin:') > r[1].index('Dell inbox:') else '1'); check('a PC file to its own inbox: refused', 'already on MSI Thin' in r[1], r)
put(os.path.join(H, 'Sub', 'placeholder.txt'), '')
r = say('copy lathe-manual.pdf to %s' % os.path.join(SHARE, 'Drives', 'H-Work', 'Sub'))
check('a full N:\\Drives path as target -> that drive folder', 'Sub' in r[1] and '**copy**' in r[1], r)
r = say('yes'); check('... and it lands there', os.path.isfile(os.path.join(H, 'Sub', 'lathe-manual.pdf')), r)
r = say('copy nothing-like-this.pdf to H'); check('not found explained', 'could not find' in r[1], r)
r = say('copy for-thin.txt to the share'); check('share target -> From Local-Brain folder, explained', 'From Local-Brain' in r[1] and 'loose' in r[1], r)
r = say('what is the weather'); check('pending dropped by another message, passed on', r[0] == 'passed on' and not G['FM']['pending'])
OWNER[0] = False; r = say('copy lathe-manual.pdf to H'); OWNER[0] = True
check('not the owner -> normal chat', r[0] == 'passed on')
NODES['n2']['on'] = False
r = say('copy for-thin.txt to the msi'); check('one MSI off -> picks the other and says so', 'MSI Thin' in r[1] and 'which is off' in r[1], r); say('no')
NODES['n2']['on'] = True
check('/files lists jobs', 'File jobs' in say('/files')[1])

print('== share root and N:-style paths')
class NoDrives(Intra):
    LIB_NAME = 'Intranet'
    def drives_file(self, site=None): return ''
    def kiwix_home(self): return os.path.join(TMP, 'kx', 'kiwix')
    def drop_dir(self, site=None, make=True): return os.path.join(TMP, 'kx', 'Intranet')
check('the local intranet fallback is never taken for the share', G['fm_share_root'](NoDrives()) == '')
import subprocess
L = next((c for c in 'QRTUVWXY' if not os.path.exists(c + ':/')), '')
if L and subprocess.run(['subst', L + ':', SHARE], capture_output=True).returncode == 0:
    try:
        check('a letter mapped to the share (like N:) is read as the share', os.path.normcase(G['fm_norm_path'](L + r':\Drives\H-Work\Sub')) == os.path.normcase(os.path.join(SHARE, 'Drives', 'H-Work', 'Sub')))
        r = say('copy for-thin.txt to %s:' % L + chr(92) + 'Drives' + chr(92) + 'H-Work' + chr(92) + 'Sub'); say('no')
        check('... so "to N:/Drives/H-Work/Sub" works in the chat', 'H-Work' in r[1] and '**copy**' in r[1], r)
        check('a letter that is not the share is left alone', G['fm_norm_path'](r'C:\Windows') == r'C:\Windows')
    finally: subprocess.run(['subst', L + ':', '/d'], capture_output=True)
else: print('  (skipped: no free drive letter for subst)')

print('== busy check')
G['FM']['jobs']['jx'] = {'id': 'jx', 'op': 'copy', 'what': 'z', 'phase': 'copying z', 'state': 'running'}
check('a running job holds a safe restart', G['fm_busy']() == ['file copy: z (copying z)'])
del G['FM']['jobs']['jx']

shutil.rmtree(TMP, ignore_errors=True)
print('\n%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)

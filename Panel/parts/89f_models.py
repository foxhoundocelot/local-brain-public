# ----------------------------------------------------------------------------- Block F10 + F7: model picker, fitter, local-only lock
# Picker: every chat model the cluster can serve right now, as one list. Value 'hub:<file>' or 'node:<id>:<model>'.
#   Chat already had Neuron models in its list (presets_with_nodes); this is the same list for projects, agents ("model:"
#   line), the checker and the coding agent. Changing the hub's model always goes through the existing swap code.
# Fitter: for each PC (cards + memory from the heartbeats, model files from the inventory) which GGUF files fit:
#   fits   = file + ~1.5 GB for the context <= the biggest card
#   tight  = only when split over every card on that PC, or within 10% of the biggest card
#   slow   = no card big enough, but it fits in half the PC's RAM (runs on the CPU)
#   no     = none of these
# Lock (F7): site('lock') true = nothing leaves the cluster. Every outbound path asks may_go_online(what) first.
#   It does NOT stop the asset-review chat's own Claude reviews (claude_once) - the owner decides that separately.
FIT_CTX_GB = 1.5


def may_go_online(what):
    if site('lock'): raise RuntimeError('Local only is on: %s is blocked (nothing leaves the cluster).' % what)
    return True


def model_choices():
    out = []
    cur = state_llm_current()
    for f in llm_models():
        out.append({'value': 'hub:' + f, 'label': '%s (%s)' % (f, _sn('⟨HUB⟩')), 'where': _sn('⟨HUB⟩'), 'model': f, 'loaded': bool(cur) and f == cur, 'small': False})
    for nid, name, role in chat_nodes_ready(True):
        small = node_is_phone(nid)
        for m in role.get('models') or []:
            out.append({'value': 'node:%s:%s' % (nid, m), 'label': '%s (%s%s)' % (m.split('/')[-1], name, ', small jobs only' if small else ''),
                        'where': name, 'model': m, 'loaded': role.get('state') == 'ready', 'small': small})
    return out


def state_llm_current(): return CFG.get('llm_model') or ''


def _pc_specs():
    """[{pc, cards:[GB], ram, disk_free, cpu_only}] for the hub and every Neuron that has sent a heartbeat"""
    pcs = []
    cards = [round((g.get('mem_total') or 0) / 1024, 1) for g in (HW.get('gpus') or []) if g.get('mem_total')]
    hub_disk = 0
    try: hub_disk = round(shutil.disk_usage(LLM_DIR if os.path.isdir(LLM_DIR) else ROOT).free / 2**30, 1)
    except OSError: pass
    pcs.append({'pc': _sn('⟨HUB⟩ (this PC)'), 'id': 'hub', 'cards': cards, 'ram': HW.get('ram_total') or 0, 'disk_free': hub_disk, 'online': True})
    for nid, live in list(NODES.items()):
        b = live.get('beat') or {}; hw = b.get('hw') or {}
        cs = [round((g.get('mem_total') or 0) / 1024, 1) for g in (hw.get('gpus') or []) if g.get('mem_total')]
        disks = [d.get('free') or 0 for d in (hw.get('disks') or [])]
        pcs.append({'pc': node_label(nid) or b.get('name') or nid, 'id': nid, 'cards': cs, 'ram': hw.get('ram_total') or 0,
                    'disk_free': round(max(disks), 1) if disks else 0, 'online': node_online(live), 'phone': node_is_phone(nid)})
    if DEMO and len(pcs) == 1:
        pcs[0].update(cards=[24.0, 12.0, 12.0], ram=64)
        pcs += [{'pc': 'MSI GE76 (demo)', 'id': 'demo-msi', 'cards': [16.0], 'ram': 32, 'disk_free': 400, 'online': True},
                {'pc': 'Surface (demo)', 'id': 'demo-surface', 'cards': [], 'ram': 16, 'disk_free': 60, 'online': True}]
    return pcs


def fit_one(gb, pc):
    need = float(gb) + FIT_CTX_GB
    big = max(pc['cards']) if pc['cards'] else 0
    total = sum(pc['cards'])
    if big and need <= big * 0.9: return 'fits', 'on one card (%.0f GB)' % big
    if big and need <= big: return 'tight', 'just fits one card (%.0f GB); keep the context small' % big
    if len(pc['cards']) > 1 and need <= total: return 'tight', 'only split over all %d cards (%.0f GB together)' % (len(pc['cards']), total)
    if pc['ram'] and gb <= pc['ram'] / 2: return 'slow', 'no card is big enough; runs on the CPU from RAM (slow)'
    return 'no', 'too big for this PC'


def fitter():
    pcs = _pc_specs()
    rows = [r for r in inv_state().get('rows', []) if str(r.get('name', '')).lower().endswith('.gguf') and 'mmproj' not in r['name'].lower()]
    if DEMO and not rows:
        rows = [{'name': 'Qwen3-30B-A3B-Instruct-2507-Q4_K_M.gguf', 'gb': 17.3, 'pc': _sn('⟨HUB⟩ (this PC)')},
                {'name': 'Qwen3-14B-Q4_K_M.gguf', 'gb': 8.4, 'pc': 'MSI GE76 (demo)'}, {'name': 'gemma-3-27b-it-Q4_K_M.gguf', 'gb': 15.4, 'pc': 'MSI GE76 (demo)'},
                {'name': 'Qwen3-4B-Instruct-2507-Q4_K_M.gguf', 'gb': 2.5, 'pc': 'Surface (demo)'}]
    seen, models = set(), []
    for r in sorted(rows, key=lambda r: -float(r.get('gb') or 0)):
        k = r['name'].lower()
        if k in seen: continue
        seen.add(k)
        have = sorted({x['pc'] for x in rows if x['name'].lower() == k})
        models.append({'name': r['name'], 'gb': r['gb'], 'on': have,
                       'fit': {pc['pc']: dict(zip(('verdict', 'why'), fit_one(r['gb'], pc))) for pc in pcs}})
    return {'pcs': pcs, 'models': models, 'ctx_gb': FIT_CTX_GB, 'inventory_at': inv_state().get('at') or ''}


def hf_check_url(url):
    """a direct Hugging Face file link to a .gguf (resolve/ or blob/), cleaned to the download form"""
    u = str(url or '').strip()
    m = re.match(r'^https://huggingface\.co/([\w.-]+)/([\w.-]+)/(?:resolve|blob)/([\w.-]+)/(.+\.gguf)(?:\?.*)?$', u, re.I)
    if not m: raise RuntimeError('Paste a Hugging Face link to one .gguf file (https://huggingface.co/<maker>/<repo>/resolve/main/<file>.gguf).')
    return 'https://huggingface.co/%s/%s/resolve/%s/%s' % m.groups(), os.path.basename(m.group(4))


def model_download(url):
    may_go_online('a model download')
    u, fn = hf_check_url(url)
    dest = J(LLM_DIR, fn)
    if os.path.isfile(dest): return {'message': '%s is already on %s.' % (fn, _sn('⟨THEHUB⟩'))}
    mf = J(PANEL_DIR, 'downloads', 'model-%s.json' % re.sub(r'[^A-Za-z0-9_.-]', '_', fn)[:80])
    os.makedirs(os.path.dirname(mf), exist_ok=True)
    save_json(mf, [{'url': u, 'dest': dest}])
    if DEMO: return {'message': 'Demo: would download %s to %s.' % (fn, LLM_DIR), 'manifest': mf}
    spec, err = ps_script_cmd('Get-Files.ps1', ['-Manifest', mf])
    if err: raise RuntimeError(err)
    args, cwd, env = spec
    subprocess.Popen(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NOWIN)
    plog('model download started: %s -> %s' % (u, dest))
    return {'message': 'Downloading %s to %s in the background (it keeps 20 GB free and resumes if stopped).' % (fn, LLM_DIR), 'manifest': mf}


def model_downloads():
    d = J(PANEL_DIR, 'downloads'); out = []
    if os.path.isdir(d):
        for f in sorted(os.listdir(d)):
            if f.startswith('model-') and f.endswith('.json') and not f.endswith('.status.json'):
                st = load_json(J(d, f[:-5] + '.status.json'), {}) or {}
                out.append({'file': f[6:-5], 'running': bool(st.get('running')), 'done': st.get('done', 0), 'failed': st.get('failed', 0), 'updated': st.get('updated', '')})
    return out


# ---- F11d: a lent phone is a Neuron with the tag "phone": small jobs only, never picked for the main chat by itself
def node_is_phone(nid):
    return 'phone' in (((NODES.get(nid) or {}).get('beat') or {}).get('tags') or [])


_chat_nodes_ready_before_f11 = chat_nodes_ready
def chat_nodes_ready(even_unreachable=False):
    r = _chat_nodes_ready_before_f11(even_unreachable)
    return r if even_unreachable else [x for x in r if not node_is_phone(x[0])]


_neuron_update_offer_before_f11 = neuron_update_offer
def neuron_update_offer(nid, rec, node_ver=''):
    return None if node_is_phone(nid) else _neuron_update_offer_before_f11(nid, rec, node_ver)     # a phone updates from the Phone app page


_node_run_before_f11 = node_run
def node_run(who, script, timeout=120, wait=150):
    try: nid = node_find(who)[0]
    except Exception: nid = who
    if node_is_phone(nid): return {'ok': False, 'error': 'a lent phone does not run commands (it only answers chat requests)'}
    return _node_run_before_f11(who, script, timeout, wait)


# ---- F7: the lock, wired into every outbound path by wrapping it (the originals stay untouched)
_internet_search_before_f7 = internet_search         # Nov 30: only the internet engines are locked; the local web (kiwix) is not
def internet_search(q, n=6):
    may_go_online('web search')
    return _internet_search_before_f7(q, n)


_gemini_run_before_f7 = gemini_run
def gemini_run(prompt, timeout_min=15):
    may_go_online('Gemini')
    return _gemini_run_before_f7(prompt, timeout_min)


_advisor_ask_before_f7 = advisor_ask
def advisor_ask(msgs, question):
    may_go_online('the adviser (Claude)')
    return _advisor_ask_before_f7(msgs, question)


_chat_once_before_f7 = chat_once
def chat_once(messages, pr=None, c=None, timeout=300, max_tokens=3000):
    if pr: may_go_online(pr.get('name') or 'an online model')
    return _chat_once_before_f7(messages, pr, c, timeout, max_tokens)


# (Handler.stream_hosted is not wrapped: with the lock on, _fx_lock turns every hosted chat choice into Minerva first)


_agent_ladder_before_f7 = agent_ladder
def agent_ladder(a):
    rungs = _agent_ladder_before_f7(a)
    m = str((a or {}).get('model') or '')
    if m.startswith('node:'):                                   # F10: "model: node:<id>:<model>" in the agent file: that PC first
        nid = m.split(':')[1]
        rungs = [('node', nid, node_label(nid) or nid)] + [r for r in rungs if not (r[0] == 'node' and r[1] == nid)]
    if m.startswith('hub:'):
        # audit A89b (Nov 26): "model: hub:<file>" does not swap the hub's chat model (one big model at a time on the cards);
        # say so on the rung, so the steps show the agent ran on whatever is loaded instead of the file it asked for
        want = m[4:].strip()
        rungs = [(k, n, '%s (the agent file asks for %s; not switched in, runs on what is loaded)' % (lb, want)) if k == 'dell' else (k, n, lb) for k, n, lb in rungs]
    if site('lock'): rungs = [r for r in rungs if r[0] in ('node', 'dell')]
    return rungs


def _fx_lock(b, q, last, parts, st):
    if not site('lock'): return
    if b.get('web') not in (None, 'off'): b['web'] = 'off'
    if b.get('kind') in ('openai', 'gemini', 'auto', 'switchyard', 'escalate'):
        st('Local only is on: Minerva answers'); b['kind'] = 'llama'
FX_PARTS.insert(0, ('lock', _fx_lock))


def _r_models(h, q):
    g = lambda k: (q.get(k) or [''])[0]
    if g('fit'): return fitter()
    return {'choices': model_choices(), 'lock': bool(site('lock')), 'downloads': model_downloads()}


def _r_models_post(h, b):
    a = b.get('action')
    if a == 'lock':
        site_set('lock', bool(b.get('on'))); plog('local-only lock %s' % ('ON' if b.get('on') else 'off'))
        return {'message': 'Local only is %s.' % ('on: nothing leaves the cluster' if b.get('on') else 'off'), 'lock': bool(b.get('on'))}
    if a == 'download': return model_download(b.get('url'))
    raise RuntimeError('Unknown action.')

ext_route('GET', '/api/f/models', _r_models)
ext_route('POST', '/api/f/models', _r_models_post)
ext_route('GET', '/f/models.js', lambda h, q: ('FILE', J(HERE, 'ui', 'f_models.js')))
ext_page_script('/f/models.js')

# ----------------------------------------------------------------------------- hosted chat providers (OpenAI-style API, your own key)
def provider(pid):
    pr = next((x for x in presets()['chat'] if x['id'] == pid and x.get('kind') == 'openai'), None)
    if not pr: raise RuntimeError('Unknown provider.')
    c = CFG.setdefault('providers', {}).setdefault(pid, {})
    if not c.get('model') and pr.get('default_model'): c['model'] = pr['default_model']
    return pr, c
def prov_headers(pr, c, extra=None):
    """the request headers for a hosted service. Anthropic's own endpoints (the model list) want x-api-key and
    anthropic-version instead of a Bearer token and answer 400 without them; its OpenAI-style chat takes either."""
    h = {'Authorization': 'Bearer ' + c['key'], 'User-Agent': 'LocalAI-panel'}
    if 'anthropic.com' in (pr.get('base') or ''): h.update({'x-api-key': c['key'], 'anthropic-version': '2023-06-01'})
    if extra: h.update(extra)
    return h
def provider_models(pid):
    if not CFG.get('online'): raise RuntimeError('Online mode is off. Click Go online (top right) first.')
    pr, c = provider(pid)
    if not c.get('key'): raise RuntimeError('Paste your API key first.')
    req = urllib.request.Request(pr['base'] + '/models' + ('?limit=100' if 'anthropic.com' in pr['base'] else ''), headers=prov_headers(pr, c))
    try:
        with urllib.request.urlopen(req, timeout=20) as r: data = json.loads(r.read().decode('utf-8', 'replace'))
    except urllib.error.HTTPError as e:
        why = ''
        try: why = re.sub(r'\s+', ' ', e.read().decode('utf-8', 'replace'))[:200]
        except Exception: pass
        raise RuntimeError('The provider refused the key (%d). Check that it was copied whole.' % e.code if e.code in (401, 403) else 'The provider answered %d: %s' % (e.code, why or 'no reason given'))
    except OSError as e:
        raise RuntimeError('Could not reach the provider: %s' % e)
    return sorted(m.get('id', '') for m in data.get('data', []) if m.get('id'))
_PUSE = {}
def provider_usage(pr, c):
    """the provider's own account figures, where it offers them (OpenRouter does); cached for a minute"""
    if not pr.get('usage_url') or not c.get('key') or not CFG.get('online'): return None
    hit = _PUSE.get(pr['id'])
    if hit and time.time() - hit[0] < 60: return hit[1]
    try:
        req = urllib.request.Request(pr['usage_url'], headers={'Authorization': 'Bearer ' + c['key'], 'User-Agent': 'LocalAI-panel'})
        with urllib.request.urlopen(req, timeout=8) as r: d = json.loads(r.read().decode('utf-8', 'replace')).get('data') or {}
        val = {k: d.get(k) for k in ('usage', 'limit', 'limit_remaining', 'is_free_tier', 'usage_daily', 'usage_monthly') if k in d}
    except Exception: val = None
    _PUSE[pr['id']] = (time.time(), val)
    return val
def providers_state():
    out = {}
    for pr in presets()['chat']:
        if pr.get('kind') == 'openai':
            c = CFG.get('providers', {}).get(pr['id'], {})
            out[pr['id']] = {'name': pr['name'], 'has_key': bool(c.get('key')), 'model': c.get('model') or pr.get('default_model', ''), 'account': provider_usage(pr, c)}      # the key itself never goes to the page
    return out

# ----------------------------------------------------------------------------- one-shot calls to a chat model (planner, picture check)
PROVIDER_ORDER = ('nvidia', 'openrouter', 'google', 'groq', 'cerebras', 'claude', 'gemini_api', 'deepseek')      # free ones first, paid last
def hosted_with_key(order=PROVIDER_ORDER):
    have = CFG.get('providers', {})
    for pid in order:
        c = have.get(pid, {})
        if c.get('key'):
            try: pr, c = provider(pid)
            except RuntimeError: continue
            if c.get('model'): return pr, c
    return None, None
def hosted_ready(order=PROVIDER_ORDER):
    """every hosted service that has a key and a model, in fallback order"""
    out = []
    for pid in order:
        if CFG.get('providers', {}).get(pid, {}).get('key'):
            try: pr, c = provider(pid)
            except RuntimeError: continue
            if c.get('model') and (not pr.get('paid') or hybrid()): out.append((pr, c))      # paid services only in Hybrid mode
    return out
# Auto mode's router: which kind of request is this, and which services suit it best. Rules, not a model call, so it
# costs nothing and adds no delay. Each route is an order of preference; services without a key are skipped.
ROUTES = {
 'quick': {'order': ('groq', 'cerebras', 'google', 'nvidia', 'openrouter', 'claude', 'gemini_api', 'deepseek'), 'why': 'a short question, so the fastest service goes first'},
 'deep':  {'order': ('nvidia', 'openrouter', 'google', 'claude', 'gemini_api', 'deepseek', 'groq', 'cerebras'), 'why': 'a longer or harder request, so the biggest model goes first'},
 'code':  {'order': ('nvidia', 'claude', 'gemini_api', 'deepseek', 'openrouter', 'google', 'groq', 'cerebras'), 'why': 'a coding request, so the strongest coding models go first'},
 'plan':  {'order': PROVIDER_ORDER, 'why': 'planning assets, so the biggest model goes first'},
}
def route(messages):
    last = next((m.get('content') for m in reversed(messages) if m.get('role') == 'user' and isinstance(m.get('content'), str)), '') or ''
    low = last.lower()
    if '```' in last or re.search(r'\b(code|script|function|bug|error|exception|python|powershell|c#|unity script|regex|sql|json|compile)\b', low): return 'code'
    if len(last) > 280 or len(messages) > 8 or re.search(r'\b(plan|design|compare|explain why|step by step|analy[sz]e|write (a|an|me)|story|lore|strategy|pros and cons|in detail)\b', low): return 'deep'
    return 'quick'
def chat_fallback(messages, online, say=None, timeout=600):
    """one whole answer from the first service that works: hosted ones in order (online mode only), then the local
    chat AI. A service that is out of free requests or down is skipped. Returns (answer, who answered)."""
    problems = []
    for pr, c in (hosted_ready(ROUTES['plan']['order']) if online else []):
        try: return chat_once(messages, pr, c, timeout=min(timeout, 300)), '%s (%s)' % (pr['name'], c['model'])
        except RuntimeError as e:
            problems.append(str(e)[:140])
            if say: say('%s could not answer, trying the next one: %s' % (pr['name'], str(e)[:140]))
    try: return chat_once(messages, None, None, timeout=timeout), 'Minerva'
    except RuntimeError as e:
        raise RuntimeError('No model could answer. ' + ' | '.join(problems + [str(e)]))
# ----------------------------------------------------------------------------- Claude helpers (your plan's API credits)
# Claude is a paid service: used only in Hybrid mode, with the key saved on the Chat page. Haiku for many small calls
# (judging answers), Sonnet for the jobs that need eyes and judgement (reviewing finished assets). Every call is
# counted under "claude" on the Usage page like any hosted service.
CLAUDE_FAST, CLAUDE_MAIN = 'claude-haiku-5-5', 'claude-sonnet-5-5'
for _k, _v in (('claude_judge', True), ('claude_review', True)): CFG.setdefault(_k, _v)
def claude_ready():
    if not hybrid() or not CFG.get('providers', {}).get('claude', {}).get('key'): return None
    try: return provider('claude')
    except RuntimeError: return None
def claude_once(messages, model=CLAUDE_FAST, max_tokens=800, timeout=120):
    pc = claude_ready()
    if not pc: raise RuntimeError('Claude needs Hybrid mode and a Claude key on the Chat page.')
    pr, c = pc
    return chat_once(messages, pr, dict(c, model=model), timeout=timeout, max_tokens=max_tokens)

# v45: /adviser. A strong Claude model reads the question and writes a short plan (key facts, approach, pitfalls, outline);
# Minerva writes the full answer from it. You pay for ~300 words of thinking instead of the whole answer.
# Accounts with paid services allowed only (Users page), Hybrid mode + a Claude key.
ADVISOR_RE = re.compile(r'^\s*/advi[sc][oe]r\b[\s:,-]*(.*)$', re.I | re.S)
CFG.setdefault('advisor_model', 'claude-opus-5-5')
def advisor_ask(msgs, question):
    """(plan text, model): the adviser's short plan for the last question, with the conversation as context"""
    convo = '\n\n'.join(('User: ' if m.get('role') == 'user' else 'Assistant: ') + str(m.get('content', ''))[:4000]
                         for m in msgs if m.get('role') in ('user', 'assistant'))[-24000:]
    sk = skills_context()
    model = CFG.get('advisor_model') or 'claude-opus-5-5'
    ask = [{'role': 'system', 'content': 'You are the adviser to a smaller local model that will write the actual answer for the user. Read the conversation and the '
            'last question. Reply with a short plan only: the key facts that matter (state numbers, part names, commands exactly), the best approach, the '
            'pitfalls to avoid, and an outline of the answer. At most 300 words. Do not write the full answer and no code longer than a few lines. '
            'If the question is simple, say so in one line.' + ('\n\n' + sk if sk else '')},
           {'role': 'user', 'content': ('Conversation so far:\n' + convo + '\n\n' if convo else '') + 'Question to plan for:\n' + question}]
    return claude_once(ask, model=model, max_tokens=900, timeout=180), model

# Minerva answers; then a judge looks at the answer. Rules first (free, instant), then - online only - a fast
# free hosted model gives a yes/no. A judge that fails counts as "fine" (fail-open, like Switchyard), so a broken
# judge never costs a hosted call. Counts are kept in usage.json under local: kept_local / escalated.
ESC_RULES = re.compile(r"(?i)\b(i (can't|cannot|am not able to|am unable to|don't know|do not know|do not have access)|as an ai|i'm not sure|i am not sure|"
                       r"i don't have (enough|access)|unable to (help|answer|complete))\b")
ESC_JUDGES = ('groq', 'cerebras', 'google', 'nvidia', 'openrouter')       # free, quick services only - never a paid one
def esc_judge_rules(messages, answer):
    """the free, instant checks only"""
    q = next((m.get('content') for m in reversed(messages) if m.get('role') == 'user' and isinstance(m.get('content'), str)), '') or ''
    a = (answer or '').strip()
    if not a: return False, 'the answer was empty', 'rules'
    if len(q) > 200 and len(a) < 60: return False, 'a long question got a very short answer', 'rules'
    if ESC_RULES.search(a[:400]): return False, 'the model said it could not or was unsure', 'rules'
    if a.count('```') % 2: return False, 'a code block was cut off', 'rules'
    return True, 'passed the rules', 'rules'
def esc_judge(messages, answer, not_by=None):
    """(ok, why, who): does the answer look good enough to keep? not_by = the service that wrote it (it never judges itself)"""
    q = next((m.get('content') for m in reversed(messages) if m.get('role') == 'user' and isinstance(m.get('content'), str)), '') or ''
    a = (answer or '').strip()
    ok, why, who = esc_judge_rules(messages, answer)
    if not ok: return ok, why, who
    judges = [x for x in (hosted_ready(ESC_JUDGES) if online_now() else []) if x[0]['id'] != not_by]
    ask = [{'role': 'system', 'content': 'You grade answers. Reply ONLY with JSON: {"ok": true or false, "why": "one short reason"}. '
                                         'ok=false only if the answer is wrong, off-topic, incomplete for what was asked, or avoids the question.'},
           {'role': 'user', 'content': 'QUESTION:\n%s\n\nANSWER:\n%s' % (q[-4000:], a[:6000])}]
    if CFG.get('claude_judge', True) and not_by != 'claude' and claude_ready():      # Claude Haiku: about $0.0005 a check, steady, never empty
        try:
            v = find_json(claude_once(ask, CLAUDE_FAST, 300, 45), '{')
            if isinstance(v, dict): return bool(v.get('ok', True)), str(v.get('why') or '')[:160], 'Claude Haiku'
        except Exception as e: plog('Claude judge failed, using the next judge: %s' % e)
    jn = [x for x in chat_nodes_ready() if 'node:' + x[0] != not_by] if not judges and CFG.get('node_judge') else []
    if jn:     # offline: a Neuron node's text model is a better judge than the vision checker (never the node that wrote the answer)
        try:
            txt, name, _, _m = node_chat_once(ask, jn[0][0], max_tokens=120, timeout=90)
            v = find_json(txt, '{')
            if v: return bool(v.get('ok', True)), str(v.get('why') or '')[:160], 'Neuron %s (offline)' % name
        except Exception as e: plog('node judge failed: %s' % e)
    if not judges:       # offline (or no free key): the small vision checker on the GTX 1660 can judge text too
        if not svc_running('vision'): return True, 'passed the rules (no judge available)', 'rules'
        try:
            r = http_json('http://127.0.0.1:%d/v1/chat/completions' % VISION_PORT, {'messages': ask, 'temperature': 0.1, 'max_tokens': 120}, timeout=90)
            v = find_json(((r.get('choices') or [{}])[0].get('message') or {}).get('content') or '', '{')
            return bool(v.get('ok', True)), str(v.get('why') or '')[:160], _sn('the vision checker (⟨SMALL⟩, offline)')
        except Exception as e:
            return True, 'the offline judge could not answer (%s), so the local answer was kept' % str(e)[:80], 'rules'
    pr, c = judges[0]
    try:
        v = find_json(chat_once(ask, pr, c, timeout=40, max_tokens=120), '{')
        return bool(v.get('ok', True)), str(v.get('why') or '')[:160], pr['name']
    except Exception as e:
        return True, 'the judge could not answer (%s), so the local answer was kept' % str(e)[:80], pr['name']

# ----------------------------------------------------------------------------- effort levels and the difficulty cheat sheet
# Light / Medium / Hard decide where a "Local first" message starts and how far it may climb:
#   light  : local only; goes up to a free model only if the answer is plainly broken (rules, no judge call)
#   medium : local -> free hosted -> paid (paid only in Hybrid mode), a judge checks each step
#   hard   : skips local: free hosted (biggest model first) -> paid (Hybrid), judged
# "auto" rates the message with the cheat sheet below. The word lists live in Panel\\difficulty.json so you can tune
# them without touching code (the file is written with these defaults the first time).
DIFF_FILE = J(PANEL_DIR, 'difficulty.json')
DIFF_DEFAULT = {
    '_how': 'Each hard word adds 2 (max 6), each code word 1 (max 2), each light word takes 2 away (only when there are no hard or code words). A code block adds 2. '
            'Long messages add 1 (over long_medium characters) or 3 (over long_hard). A long chat (over turns_hard messages) adds 1. '
            'Score 4 or more = hard, 1-3 = medium, 0 or less = light. Words match anywhere in the message, lower case.',
    'hard_words': ['architecture', 'design a', 'design the', 'refactor', 'debug', 'why does', 'why is', 'root cause', 'race condition', 'optimi',
                   'prove', 'from scratch', 'entire', 'whole system', 'trade-off', 'tradeoff', 'compare', 'analy', 'step by step', 'plan the',
                   'lore', 'storyline', 'game design', 'multiplayer', 'netcode', 'shader', 'security', 'migrate', 'deadlock', 'memory leak'],
    'code_words': ['code', 'script', 'function', 'class ', 'error', 'exception', 'stack trace', 'c#', 'python', 'powershell', 'unity',
                   'compile', 'regex', 'sql', 'json', 'api', 'bug'],
    'light_words': ['what is', 'what\'s', 'define', 'quick', 'translate', 'rename', 'spell', 'convert', 'how many', 'hi', 'hello', 'thanks',
                    'thank you', 'summari', 'list ', 'remind me', 'what time', 'yes or no'],
    'long_medium': 300, 'long_hard': 1500, 'turns_hard': 12}
def diff_sheet():
    d = load_json(DIFF_FILE, None)
    if not isinstance(d, dict):
        d = dict(DIFF_DEFAULT)
        try: save_json(DIFF_FILE, d)
        except OSError: pass
    for k, v in DIFF_DEFAULT.items(): d.setdefault(k, v)
    return d
def difficulty(messages):
    """(level, score, reasons) for the last user message, from the cheat sheet"""
    d = diff_sheet()
    q = next((m.get('content') for m in reversed(messages) if m.get('role') == 'user' and isinstance(m.get('content'), str)), '') or ''
    low, score, why = ' %s ' % q.lower(), 0, []
    hw = [w for w in d['hard_words'] if w.lower() in low]; cw = [w for w in d['code_words'] if w.lower() in low]
    lw = [w for w in d['light_words'] if (' %s' % w.lower()) in low or low.strip().startswith(w.lower())]
    if hw: score += min(6, 2 * len(hw)); why.append('hard words: ' + ', '.join(hw[:4]))
    if cw: score += min(2, len(cw)); why.append('code words: ' + ', '.join(cw[:3]))
    if lw and not (hw or cw or '```' in q): score -= 2 * len(lw); why.append('light words: ' + ', '.join(lw[:3]))      # light words only count in a plain message
    if '```' in q: score += 2; why.append('a code block')
    if len(q) > int(d['long_hard']): score += 3; why.append('very long message')
    elif len(q) > int(d['long_medium']): score += 1; why.append('long message')
    if len(messages) > int(d['turns_hard']): score += 1; why.append('long chat')
    level = 'hard' if score >= 4 else 'medium' if score >= 1 else 'light'
    return level, score, why or ['short and plain']
def tier_chains(messages, level='medium'):
    """(free, paid) hosted chains for this message, best first. Paid ones only in Hybrid mode. Hard effort never
    uses the "quick" order (fastest first): it wants the biggest models first."""
    kind = route(messages)
    if level == 'hard' and kind == 'quick': kind = 'deep'
    order = ROUTES[kind]['order']
    allc = hosted_ready(order) if online_now() else []
    return [x for x in allc if not x[0].get('paid')], [x for x in allc if x[0].get('paid')]

# ----------------------------------------------------------------------------- Switchyard (NVIDIA NeMo's open-source router), as an option
# Installed once by Tools\Install-Switchyard.bat (uv tool, Python 3.12). Local-Brain writes its settings file from the
# keys you saved (the keys go in through environment variables, never into the file) and starts it like any service.
# Chat choice "Switchyard router": route "smart" (escalation: local first, a judge sends trouble to the strong hosted model)
# when online, "fast" (local only) offline. Switchyard 0.3 dropped the command; the installer pins 0.2.
SY_BASES = {'nvidia': 'https://integrate.api.nvidia.com/v1', 'openrouter': 'https://openrouter.ai/api/v1', 'groq': 'https://api.groq.com/openai/v1',
            'cerebras': 'https://api.cerebras.ai/v1', 'google': 'https://generativelanguage.googleapis.com/v1beta/openai'}
def sy_exe():
    for c in (J(os.environ.get('USERPROFILE', ''), '.local', 'bin', 'switchyard.exe'), shutil.which('switchyard') or ''):
        if c and os.path.isfile(c): return c
    return None
def sy_config():
    """writes Switchyard\\routes.yaml (0.2 "routing-profiles" bundle) and returns (path, env with the keys, has a strong model).
    Routes: "fast" = Minerva only; "smart" = escalation_router: local first, a judge escalates to the strong model."""
    os.makedirs(SY_DIR, exist_ok=True); env = dict(os.environ); have = {}
    for pid in SY_BASES:
        c = CFG.get('providers', {}).get(pid, {})
        if c.get('key') and c.get('model'): env['SY_KEY_' + pid.upper()] = c['key']; have[pid] = c['model']
    def tgt(pid, ind):
        if pid == 'local': return ['%smodel: local' % ind, '%sbase_url: %s/v1' % (ind, LLAMA), '%sapi_key: dummy' % ind]
        return ['%smodel: %s' % (ind, have[pid]), '%sbase_url: %s' % (ind, SY_BASES[pid]), '%sapi_key: ${SY_KEY_%s}' % (ind, pid.upper())]
    strong = next((x for x in ROUTES['deep']['order'] if x in have), None)
    judge = next((x for x in ('groq', 'cerebras', 'google') if x in have), None) or 'local'
    L = ['# written by Local-Brain each time Switchyard starts - change sy_config() in panel.py, not this file',
         'defaults:', '  format: openai', 'routes:',
         '  fast:', '    type: model', '    target: local', '    base_url: %s/v1' % LLAMA, '    api_key: dummy', '    format: openai']
    if strong:
        L += ['  smart:', '    type: escalation_router', '    fallback_target_on_evict: strong', '    judge:'] + tgt(judge, '      ') + \
             ['      timeout_secs: 8.0', '      min_turn: 1', '      confirmations: 1', '      confirmation_window: 1',
              '    weak:'] + tgt('local', '      ') + ['    strong:'] + tgt(strong, '      ')
    path = J(SY_DIR, 'routes.yaml')
    with open(path, 'w', encoding='utf-8') as f: f.write('\n'.join(L) + '\n')
    return path, env, bool(strong)
def sy_cmd():
    exe = sy_exe()
    if not exe: return None, 'Switchyard is not installed. Run C:\\LocalAI\\Tools\\Install-Switchyard.bat once (needs the internet).'
    path, env, _ = sy_config()
    return ([exe, 'serve', '--routing-profiles', path, '--host', '127.0.0.1', '--port', str(SY_PORT), '--inbound', 'openai'], SY_DIR, env), None

def chat_once(messages, pr=None, c=None, timeout=300, max_tokens=3000):
    """one whole answer. pr/c = a hosted provider and its settings; None = Minerva."""
    if DEMO and not pr: return '- Demo fact: this is a demo answer (no model loaded)\n- Demo summary line'
    if pr:
        req = urllib.request.Request(pr['base'] + '/chat/completions', headers=prov_headers(pr, c, {'Content-Type': 'application/json'}),
                                     data=json.dumps(dict({'model': c['model'], 'messages': messages, 'max_tokens': max_tokens},
                                                     **({} if pr['id'] == 'claude' else {'temperature': 0.4}))).encode())   # Claude 5.5 models refuse 'temperature'
        who = pr['id']
    else:
        req = urllib.request.Request(LLAMA + '/v1/chat/completions', headers={'Content-Type': 'application/json'},
                                     data=json.dumps({'messages': messages, 'max_tokens': max_tokens, 'temperature': 0.4}).encode())
        who = 'local'
    t0 = time.time()
    if not pr: local_busy_add(1)
    try:
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r: raw = r.read()
        finally:
            if not pr: local_busy_add(-1)
        d = json.loads(raw.decode('utf-8', 'replace'))
    except urllib.error.HTTPError as e:
        raise RuntimeError('%s answered %d: %s' % (pr['name'] if pr else 'Minerva', e.code, e.read().decode('utf-8', 'replace')[:200]))
    except OSError as e:
        raise RuntimeError(('Could not reach %s: %s' % (pr['name'], e)) if pr else 'Minerva is not running (start it on the Services page).')
    except ValueError:
        raise RuntimeError('%s sent an answer that could not be read.' % (pr['name'] if pr else 'Minerva'))
    ans = (d.get('choices') or [{}])[0].get('message', {}).get('content') or ''
    tout = count_usage(who, 'requests' if pr else 'chats', time.time() - t0, d.get('usage'), messages, ans if isinstance(ans, str) else '',
                       len(req.data) if pr else 0, len(raw) if pr else 0, model=(d.get('model') or c['model']) if pr else None)
    if not pr: note_speed(tout, time.time() - t0, (d.get('timings') or {}).get('predicted_per_second'))
    return ans
def find_json(text, opener):
    """the first JSON array/object in a model's answer (models like to wrap it in words or code fences)"""
    closer = ']' if opener == '[' else '}'
    a, b = text.find(opener), text.rfind(closer)
    if a < 0 or b <= a: raise RuntimeError('The model did not answer with a list. It said: ' + text[:200])
    try: return json.loads(text[a:b + 1])
    except ValueError: raise RuntimeError('The model\'s list was not readable. It said: ' + text[:200])

# ----------------------------------------------------------------------------- picture check before the 3D step (online, vision model)
def vision_provider():
    pid = CFG.get('vision_provider', 'google')
    pr, c = hosted_with_key((pid,))
    return pr, c
def queue_job_info(name):
    """v34b: (description, reference picture) of one asset in Queue\\Jobs.txt, or ('', '')"""
    try:
        with open(J(QUEUE, 'Jobs.txt'), encoding='utf-8-sig', errors='replace') as f: lines = f.read().splitlines()
    except OSError: return '', ''
    for raw in lines:
        p = [x.strip() for x in raw.strip().split('|')]
        if len(p) < 3 or raw.strip().startswith('#'): continue
        if re.sub(r'[^A-Za-z0-9_-]', '_', p[0]).lower() == name:
            ref = p[6].strip('"') if len(p) >= 7 else ''
            return p[2], (ref if ref and os.path.isfile(ref) else '')
    return '', ''
def check_picture(path, kind='prop', view='front'):
    """v34b: is it fit for the 3D step (check_picture_fit), and does it show what the queue job describes (picture_match)?
    Either one failing sends the picture back to be drawn again (the queue tries three times)."""
    fit = check_picture_fit(path, kind, view)
    if fit.get('checked') and not fit.get('ok'): return fit
    name = os.path.basename(os.path.dirname(path or '')).lower()
    if CFG.get('concept_match', True) and os.path.isfile(J(os.path.dirname(path or ''), 'match.txt')): return fit   # v35 already matched it to its concept art
    desc, ref = queue_job_info(name)
    if not desc: return fit
    m = picture_match(path, desc, ref or None)
    if not m.get('checked'): return fit
    plog('picture check %s: %s' % (name, match_text(m)))
    try: save_json(J(os.path.dirname(path), 'match.json'), dict(m, at=time.strftime('%Y-%m-%d %H:%M')))
    except Exception: pass
    if not m['ok']:
        return {'checked': True, 'ok': False, 'failed': ['does not match its description'] + (fit.get('failed') or []),
                'notes': match_text(m)[:200], 'by': ((fit.get('by') + ' + ') if fit.get('checked') else '') + m['by'], 'match': m}
    return {'checked': True, 'ok': True, 'failed': [], 'notes': (fit.get('notes') or '') or ('%d/10 for its description' % m['score']),
            'by': ((fit.get('by') + ' + ') if fit.get('checked') else '') + m['by'], 'match': m}
def check_picture_fit(path, kind='prop', view='front'):
    """free check first, then (Hybrid mode) Gemini Pro as a second opinion. Either one failing sends the picture back."""
    first = check_picture_free(path, kind, view)
    if first.get('checked') and not first.get('ok'): return first
    if not (gemini_ready() and CFG.get('gemini_check', True)) or not inside(path, ROOT) or not os.path.isfile(path): return first
    want = 'a straight side profile' if view == 'side' else 'from the front'
    if kind == 'character':
        q = ('Look at the picture %s. It will be turned into a rigged 3D game character. Answer as JSON: {"single_subject": true/false (exactly one character, nothing else), '
             '"whole_visible": true/false (head to feet inside the frame, nothing cut off), "clean_background": true/false (plain white, no floor, shadow or text), '
             '"view_ok": true/false (seen %s), "arms_clear": true/false (both arms held away from the body), "notes": "the worst problem in one short sentence, or empty"}' % (path, want))
        need = ('single_subject', 'whole_visible', 'clean_background', 'view_ok')
    else:
        q = ('Look at the picture %s. It will be turned into a 3D game prop. Answer as JSON: {"single_subject": true/false (exactly one object, no extra items or people), '
             '"whole_visible": true/false (the whole object inside the frame, nothing cut off), "clean_background": true/false (plain white, no floor, shadow or text), '
             '"looks_right": true/false (a clean, believable object a 3D artist could model, not a garbled or melted shape), "notes": "the worst problem in one short sentence, or empty"}' % path)
        need = ('single_subject', 'whole_visible', 'clean_background', 'looks_right')
    t0 = time.time()
    try: v = gemini_json(q, '{', 4)
    except Exception as e:
        first = dict(first); first['gemini'] = 'second check failed: %s' % str(e)[:160]; return first
    if not isinstance(v, dict): return first
    bad = [k for k in need if v.get(k) is False]
    usage_add('gemini', 'picture_checks')
    by = ((first.get('by') + ' + ') if first.get('checked') else '') + 'Gemini Pro'
    if bad: return {'checked': True, 'ok': False, 'failed': bad, 'notes': str(v.get('notes') or '')[:200], 'by': by + ' (%d s)' % (time.time() - t0)}
    return {'checked': True, 'ok': True, 'failed': [], 'notes': str(v.get('notes') or first.get('notes') or '')[:200], 'by': by}

def check_picture_free(path, kind='prop', view='front'):
    """asks a vision model whether a picture is fit for the 3D step. Never blocks the queue: any problem with the
    check itself comes back as checked=False and the queue carries on as before."""
    if not CFG.get('online') or not CFG.get('picture_check', True): return {'checked': False, 'why': 'offline mode or check switched off'}
    pr, c = vision_provider()
    if not pr: return {'checked': False, 'why': 'no key saved for the picture-check service (Google AI Studio)'}
    if not inside(path, ROOT) or not os.path.isfile(path): return {'checked': False, 'why': 'picture not found'}
    with open(path, 'rb') as f: b64 = base64.b64encode(f.read()).decode()
    want_view = 'a straight side profile' if view == 'side' else 'straight on from the front (not a three-quarter or corner view, no visible second side wall)'
    if kind == 'character':
        q = ('This picture will be turned into a 3D character. Answer ONLY with JSON: {"single_subject": true/false (exactly one character, nothing else), '
             '"view_ok": true/false (seen %s), "whole_visible": true/false (head to feet inside the frame, nothing cropped), '
             '"clean_background": true/false (plain white, no floor, no shadow, no text), "arms_clear": true/false (both arms held away from the body, not resting against it), '
             '"notes": "one short sentence on the worst problem, or empty"}' % want_view)
        need = ('single_subject', 'view_ok', 'whole_visible', 'clean_background')
    else:
        q = ('This picture will be turned into a 3D model. Answer ONLY with JSON: {"single_subject": true/false (exactly one object, no extra items or people), '
             '"view_ok": true/false (seen %s), "whole_visible": true/false (the whole object inside the frame, nothing cropped), '
             '"clean_background": true/false (plain white, no floor, no shadow, no text), "notes": "one short sentence on the worst problem, or empty"}' % want_view)
        # a corner (three-quarter) view is no longer a reason to redraw a prop: the build tools fit the camera angle,
        # and a redraw costs half an hour. It is still reported in the answer.
        need = ('single_subject', 'whole_visible', 'clean_background')
    msg = [{'role': 'user', 'content': [{'type': 'text', 'text': q}, {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,' + b64}}]}]
    # The model picked for chat may not accept pictures. Try the one that worked last time, then the chat model, then
    # the service's own general-purpose models, and remember whichever answers.
    tried, v, why = [], None, ''
    def candidates():
        for m in (CFG.get('vision_model'), c.get('model')):
            if m: yield m
        try: names = provider_models(pr['id'])
        except Exception: names = []
        skip = ('image', 'tts', 'audio', 'embed', 'antigrav', 'live', 'veo', 'imagen', 'aqa', 'robotics', 'computer-use', 'learnlm', 'gemma')
        good = [n for n in names if 'gemini' in n.lower() and not any(s in n.lower() for s in skip)]
        for n in sorted(good, key=lambda n: ('flash' not in n.lower(), 'lite' in n.lower(), 'preview' in n.lower() or 'exp' in n.lower(), [-ord(ch) for ch in n])): yield n
    for m in candidates():
        if m in tried: continue
        if len(tried) >= 5: break
        tried.append(m)
        try:
            ans = chat_once(msg, pr, dict(c, model=m), timeout=90, max_tokens=400)
            v = find_json(ans, '{')
            if isinstance(v, dict):
                if CFG.get('vision_model') != m: CFG['vision_model'] = m; save_json(CFG_FILE, CFG)
                c = dict(c, model=m); break
            v = None; why = 'the answer from %s could not be read' % m
        except Exception as e:
            why = str(e)[:160]
    if v is None:
        return {'checked': False, 'why': 'the check itself failed (tried %s): %s' % (', '.join(tried), why)}
    bad = [k for k in need if v.get(k) is False]
    usage_add(pr['id'], 'picture_checks')
    return {'checked': True, 'ok': not bad, 'failed': bad, 'notes': str(v.get('notes') or '')[:200], 'by': c['model']}

# ----------------------------------------------------------------------------- Make: one sentence in, queued assets out
MAKE_JOBS = {}
PLAN_RULES = ('You plan 3D game assets for an automatic pipeline. Reply with ONLY a JSON array (no other words), at most %d items. '
              'Each item: {"type": "prop" or "character", "name": short lowercase_snake_case, unique, "set": folder name for the group (one or two words, no spaces), '
              '"height_m": real-world height in metres as a number (people about 1.75; a chair 0.9; a car 1.5; a street lamp 4), '
              '"view": "front" or "side" (side only for long things best seen in profile, like vehicles and animals), '
              '"description": one line of 8 to 20 words describing only how the thing looks - shape, materials, colours, distinctive parts. '
              'For props never mention people, backgrounds or scenery. For characters describe clothing, build and style.} '
              'Make exactly what the request asks for; if it gives a count, match it; if it names a style or theme, put it in every description.')
PLAN_STYLE = (' The art style is already chosen (%s) and is added automatically: do NOT put art-style words (voxel, cartoon, realistic, cyberpunk, low-poly and the like) '
              'in the descriptions - describe only the thing itself.')
def make_start(body):
    text = (body.get('text') or '').strip()
    if not text: raise RuntimeError('Say what you want made first.')
    limit = max(1, min(int(body.get('limit') or 8), 12))
    mid = time.strftime('%m%d-%H%M%S'); online = bool(CFG.get('online')); mode = CFG.get('mode')
    st = style_get(body.get('style'))
    job = {'id': mid, 'text': text, 'status': 'planning', 'log': [], 'plan': [], 'online': online, 'mode': mode, 'error': '', 'review': bool(body.get('review')),
           'style': st['id'] if st else '', 'style_name': st['name'] if st else ''}
    MAKE_JOBS[mid] = job
    def say(m): job['log'].append('%s  %s' % (now(), m)); plog('make %s: %s' % (mid, m))
    def work():
        try:
            say('Planning' + ('' if online else ' with Minerva (offline mode)'))
            if DEMO:
                time.sleep(2); plan = [{'type': 'prop', 'name': 'neon_noodle_sign', 'set': 'Cyberpunk', 'height_m': 1.2, 'view': 'front', 'description': 'glowing magenta noodle bowl sign on a steel bracket with cyan tubing'},
                                       {'type': 'prop', 'name': 'street_vendor_stool', 'set': 'Cyberpunk', 'height_m': 0.5, 'view': 'front', 'description': 'short round metal stool with worn red vinyl seat and chrome legs'},
                                       {'type': 'character', 'name': 'night_cook', 'set': 'Cyberpunk', 'height_m': 1.7, 'view': 'front', 'description': 'tired street cook in a stained apron with a neon visor and rolled sleeves'}]
            else:
                rules = PLAN_RULES % limit + (PLAN_STYLE % st['name'] if st else '')
                plan = None
                if mode == 'hybrid' and gemini_ready():
                    say('Gemini Pro is writing the plan')
                    try:
                        plan = gemini_json(rules + '\n\nRequest: ' + text, '[')
                        if not isinstance(plan, list) or not plan: raise RuntimeError('it answered with an empty list')
                        say('Plan written by Gemini Pro')
                    except Exception as e:
                        plan = None; say('Gemini could not plan (%s), asking the next model' % str(e)[:160])
                if plan is None:
                    ans, who = chat_fallback([{'role': 'system', 'content': rules}, {'role': 'user', 'content': text}], online, say)
                    say('Plan written by %s' % who)
                    plan = find_json(ans, '[')
            clean, seen = [], set(os.listdir(J(QUEUE, 'State'))) if os.path.isdir(J(QUEUE, 'State')) else set()
            for it in plan[:limit]:
                if not isinstance(it, dict): continue
                name = re.sub(r'[^a-z0-9_]', '_', str(it.get('name') or '').lower()).strip('_')[:40]
                desc = str(it.get('description') or '').replace('|', ' ').strip()
                try: h = float(it.get('height_m') or 0)
                except (TypeError, ValueError): h = 0
                if not name or not desc or not (0.02 <= h <= 60): continue
                base, n = name, 2
                while name in seen: name = '%s_%d' % (base, n); n += 1
                seen.add(name)
                clean.append({'type': 'character' if it.get('type') == 'character' else 'prop', 'name': name, 'height_m': round(h, 2), 'desc': desc,
                              'set': re.sub(r'[^A-Za-z0-9_-]', '', str(it.get('set') or 'Misc')) or 'Misc', 'view': 'side' if it.get('view') == 'side' else 'front', 'state': 'planned'})
            if not clean: raise RuntimeError('The plan came back empty. Try wording the request differently.')
            job['plan'] = clean; say('Planned %d asset%s' % (len(clean), '' if len(clean) == 1 else 's'))
            if job['review']: job['status'] = 'review'; say('Waiting for you to approve the list'); return
            make_queue(job, say)
        except Exception as e:
            job.update(status='failed', error=str(e)); say('Stopped: %s' % e)
    job['say'] = say
    threading.Thread(target=work, daemon=True).start()
    return {k: v for k, v in job.items() if k != 'say'}

def make_queue(job, say):
    """queues every planned asset. Props go straight to the queue. Characters: online, Gemini draws four views first
    (one character at a time); offline, the queue's own Qwen front view is used."""
    job['status'] = 'queueing'
    for it in job['plan']:
        if it['state'] != 'planned': continue
        try:
            if it['type'] == 'character' and job.get('mode') == 'hybrid' and not DEMO and agy_path():
                say('%s: Gemini is drawing four views (about 12 minutes)' % it['name']); it['state'] = 'drawing views'
                cj = character_start({'name': it['name'], 'desc': it['desc'], 'height': it['height_m'], 'set': it['set'], 'style': job.get('style')})
                while cj['status'] not in ('done', 'failed'): time.sleep(5)
                if cj['status'] == 'failed':
                    say('%s: Gemini could not draw the views (%s) - queued with a Qwen front view instead' % (it['name'], cj['error'][:120]))
                    queue_add({'name': it['name'], 'height': it['height_m'], 'set': it['set'], 'desc': 'full-body character, ' + it['desc'], 'view': 'front', 'style': job.get('style')})
            else:
                desc = ('full-body character, ' + it['desc']) if it['type'] == 'character' else it['desc']
                queue_add({'name': it['name'], 'height': it['height_m'], 'set': it['set'], 'desc': desc, 'view': it['view'], 'style': job.get('style')})
            it['state'] = 'queued'; say('%s: queued' % it['name'])
        except Exception as e:
            it['state'] = 'failed'; say('%s: could not queue (%s)' % (it['name'], e))
    job['status'] = 'done'
    say('All queued. The Asset queue page shows progress; finished files land in %s.' % ASSETS)





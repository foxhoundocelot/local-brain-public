# ----------------------------------------------------------------------------- Gemini API brain (Dec 8, branch gemini-api)
# The "gemini_api" preset (00_core.py) is Gemini through the $10 of API credits a Google AI Pro plan gets each month. It is a
# PAID service (Hybrid mode only, or when picked by hand), next to Claude in PROVIDER_ORDER / ROUTES, never a judge
# (ESC_JUDGES) and never the free picture checker (vision_provider stays 'google').
# This part adds, without editing the other parts (function wrappers, the house pattern of 89f_models.py):
#   - a local money guard on top of the hard spend cap in AI Studio: a monthly dollar budget (CFG gemini_api_budget,
#     default $9.50), estimated from the tokens the service reports (usage-models.json, the same file the Usage page reads)
#     x a price table (USD per 1M tokens, CFG gemini_api_prices overrides it). Thinking tokens count as output. Unknown
#     model = the dearest price in the table. When the month's estimate reaches the budget the brain refuses with a plain
#     message, and Auto / Local first move on to the next service. It starts again on the 1st (the month is in the key).
#   - the same-key guard: a key from a billed project is not free. If the free "google" brain has the very same key as
#     gemini_api, the free brain is refused everywhere (chat, Auto, judges, picture check, Board Room seat) and the card warns.
#   - the setup card's data on the Paid services page (paid_state) and /api/e/gemini (state, test key, budget, model).
# The key lives only in panel-config.json (CFG['providers']['gemini_api']['key']) and never goes to the page or the log.

GEM_ID = 'gemini_api'
GEM_BUDGET_DEFAULT = 9.50
GEM_PRICES = {                                   # USD per 1M tokens (input, output); output includes thinking tokens
    'gemini-3.8-flash': (0.75, 3.75),
    'gemini-3.6-flash': (0.75, 3.75),
    'gemini-3.5-flash-lite': (0.30, 2.50),
    'gemini-3.1-flash-lite': (0.25, 1.50),
    'gemini-4-hydrogen': (1.50, 7.50),
    'gemini-4-neon': (3.00, 15.00),
    'gemini-4-carbon': (4.00, 20.00),
}
GEM_GUESS_MARGIN = 2.0                           # tokens the service did not report (a guess from the visible text, so no
                                                 # thinking tokens): counted 3x to be safe (review fix 3)
_GEM = {'spent': None}                           # cache: (time, month, dollars)


def gem_prices():
    """the price table, with any per-model override from CFG gemini_api_prices ({model: [in, out]})"""
    t = dict(GEM_PRICES)
    for k, v in (CFG.get('gemini_api_prices') or {}).items():
        try: t[str(k).lower()] = (float(v[0]), float(v[1]))
        except (TypeError, ValueError, IndexError, KeyError): pass
    return t


def gem_norm(model):
    m = str(model or '').strip().lower()
    return m[7:] if m.startswith('models/') else m


def gem_price(model):
    """(in, out, known) for a model name: exact, else the longest table name it starts with (gemini-3.8-flash-001), else the
    dearest price in the table (an unknown model is never cheaper than it looks)"""
    t = gem_prices(); m = gem_norm(model)
    if m in t: return t[m][0], t[m][1], True
    best = max((k for k in t if m.startswith(k)), key=len, default=None)
    if best: return t[best][0], t[best][1], True
    worst = max(t.values(), key=lambda p: p[1])
    return worst[0], worst[1], False


def gem_budget():
    try: b = float(CFG.get('gemini_api_budget', GEM_BUDGET_DEFAULT))
    except (TypeError, ValueError): b = GEM_BUDGET_DEFAULT
    return max(0.0, b)


def gem_month(): return time.strftime('%Y-%m')


def gem_spent(month=None, fresh=False):
    """estimated dollars spent on gemini_api in this calendar month (from usage-models.json; cached 15 s)"""
    month = month or gem_month()
    hit = _GEM['spent']
    if not fresh and hit and hit[1] == month and time.time() - hit[0] < 15: return hit[2]
    u = load_json(MODEL_USE_FILE, {}); total = 0.0
    for day, rows in u.items():
        if not str(day).startswith(month) or not isinstance(rows, dict): continue
        for key, v in rows.items():
            who, _, model = str(key).partition('|')
            if who != GEM_ID or not isinstance(v, dict): continue
            pin, pout, _k = gem_price(model)
            tin, tout = int(v.get('in', 0) or 0), int(v.get('out', 0) or 0)
            out_cost = tout / 1e6 * pout
            cost = tin / 1e6 * pin + out_cost
            g = int(v.get('guessed', 0) or 0)
            if g and tin + tout: cost += out_cost * GEM_GUESS_MARGIN * min(1.0, g / float(tin + tout))   # only the output part (outside review 1)
            total += cost
    _GEM['spent'] = (time.time(), month, total)
    return total


def gem_over():
    """None, or the plain reason the Gemini API brain may not be used now (month's budget used up)"""
    b, s = gem_budget(), gem_spent()
    if s < b: return None
    import datetime
    d = datetime.date.today(); nxt = datetime.date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return ('Gemini API: this month\'s budget is used up (about $%.2f of $%.2f). It starts again on %s. '
            'To allow more, raise the budget on the Paid services page.' % (s, b, nxt.strftime('%b %d').replace(' 0', ' ')))


def gem_same_key():
    """True when the free Google AI Studio brain has the very same key as the paid Gemini API brain"""
    p = CFG.get('providers') or {}
    a = str((p.get('google') or {}).get('key') or '').strip(); b = str((p.get(GEM_ID) or {}).get('key') or '').strip()
    return bool(a) and a == b


GEM_SAME_KEY_MSG = ('The free Google AI Studio brain has the same key as the paid Gemini API brain. A key from a billed project is '
                    'NOT free: the free brain would quietly spend your credits, so Local-Brain will not use it with that key. '
                    'Give the free brain a key from a project without billing (or remove its key).')


def gem_block(pid):
    """None, or why this hosted service may not be called now"""
    if pid == GEM_ID: return gem_over()
    if pid == 'google' and gem_same_key(): return GEM_SAME_KEY_MSG
    return None


# ----- wrappers: every hosted path goes through one of these
_hosted_ready_before_gem = hosted_ready
def hosted_ready(order=PROVIDER_ORDER):
    return [(pr, c) for pr, c in _hosted_ready_before_gem(order) if not gem_block(pr.get('id'))]


_hosted_with_key_before_gem = hosted_with_key
def hosted_with_key(order=PROVIDER_ORDER):
    return _hosted_with_key_before_gem(tuple(pid for pid in order if not gem_block(pid)))


_chat_once_before_gem = chat_once
def chat_once(messages, pr=None, c=None, timeout=300, max_tokens=3000):
    why = gem_block(pr.get('id')) if pr else None
    if why: raise RuntimeError(why)
    return _chat_once_before_gem(messages, pr, c, timeout, max_tokens)


_stream_hosted_before_gem = Handler.stream_hosted
def _gem_stream_hosted(self, pr, c, msgs, out):
    why = gem_block(pr.get('id'))
    if why: raise RuntimeError(why)          # the caller says it and tries the next service
    return _stream_hosted_before_gem(self, pr, c, msgs, out)
Handler.stream_hosted = _gem_stream_hosted


_room_prov_before_gem = room_prov
def room_prov(seat):
    pr, c = _room_prov_before_gem(seat)
    if pr and gem_block(pr.get('id')): return None, {}
    return pr, c


_room_seat_state_before_gem = room_seat_state
def room_seat_state(seat):
    """the Board Room seat says WHY a key seat is off (same key / budget), not "not set up" (review fix 5)"""
    pid = ROOM_SEATS.get(seat, {}).get('prov')
    if pid and not room_agy(seat):
        why = gem_block(pid)
        if why: return False, why
    return _room_seat_state_before_gem(seat)


_sy_config_before_gem = sy_config
_GEM_SY_LOCK = threading.Lock()
def sy_config():
    """Switchyard calls the services itself, so the wrappers above never see it: with the same key in the free brain,
    google is left out of its routes (review fix 1). gemini_api is not in SY_BASES at all (Switchyard would not count it)."""
    with _GEM_SY_LOCK:                       # SY_BASES is only read by sy_config; the lock keeps two starts from racing (outside review 3)
        if not gem_same_key(): return _sy_config_before_gem()
        keep = SY_BASES.pop('google', None)
        try: return _sy_config_before_gem()
        finally:
            if keep: SY_BASES['google'] = keep


# Note (review 4): the budget is checked before each call and nothing is reserved, so calls running at the same moment
# near the limit can each go through: a few cents over at most. The $0.50 gap to $10 and the AI Studio spend cap cover it.
_count_usage_before_gem = count_usage
def count_usage(who, kind, seconds, usage, messages, answer, up, down, model=None):
    """Gemini's OpenAI-style answers may leave the thinking tokens out of completion_tokens (they are in total_tokens or
    completion_tokens_details.reasoning_tokens). They are billed as output, so they are booked as output here."""
    if who == GEM_ID:
        if isinstance(usage, dict) and usage.get('prompt_tokens') is not None and usage.get('completion_tokens') is None \
                and isinstance(usage.get('total_tokens'), (int, float)):          # outside review 2: total without completion
            usage = dict(usage, completion_tokens=max(0, int(usage['total_tokens'] - (usage['prompt_tokens'] or 0))))
        if isinstance(usage, dict) and usage.get('prompt_tokens') is not None and usage.get('completion_tokens') is not None:
            u = dict(usage); tin, tout = int(u['prompt_tokens'] or 0), int(u['completion_tokens'] or 0)
            tot = u.get('total_tokens')
            think = int(((u.get('completion_tokens_details') or {}).get('reasoning_tokens')) or 0) if isinstance(u.get('completion_tokens_details'), dict) else 0
            if isinstance(tot, (int, float)) and tot - tin > tout: tout = int(tot - tin)
            elif not isinstance(tot, (int, float)) and think: tout += think
            u['completion_tokens'] = tout; usage = u
    try: return _count_usage_before_gem(who, kind, seconds, usage, messages, answer, up, down, model)
    finally:
        if who == GEM_ID: _GEM['spent'] = None          # after the write, so no other thread caches the old total (review fix 2)


# ----- the setup card (Paid services page)
GEM_STEPS = [
    {'text': 'Claim the monthly API credits that come with Google AI Pro (needs a $5 prepay on the billing account; the credits are used first).',
     'link': 'https://aistudio.google.com', 'label': 'Google AI Studio'},
    {'text': 'Make an API key in the project that has the credits.', 'link': 'https://aistudio.google.com/apikey', 'label': 'API keys'},
    {'text': 'Set a hard monthly spend cap a little under $10, so Google never bills past the credits.', 'link': 'https://aistudio.google.com/spend', 'label': 'Spend cap'},
    {'text': 'Paste that key below (the billed project\'s key, not your free Google AI Studio key), Save, then click Test key.', 'link': '', 'label': ''},
]


def gem_models():
    """the model picker: the table's models, cheapest first, each with how it compares to Flash"""
    t = gem_prices(); base = t.get('gemini-3.8-flash', (0.75, 3.75))[1] or 1.0
    out = []
    for m, (pin, pout) in sorted(t.items(), key=lambda kv: (kv[1][1], kv[0])):
        x = pout / base
        out.append({'id': m, 'in': pin, 'out': pout,
                    'label': '%s ($%.2f / $%.2f per 1M)%s' % (m, pin, pout, (' - costs ~%gx more' % round(x, 1)) if x >= 1.5 else '')})
    return out


def gem_state():
    c = (CFG.get('providers') or {}).get(GEM_ID, {})
    pr = next((x for x in presets()['chat'] if x.get('id') == GEM_ID), {})
    model = c.get('model') or pr.get('default_model', '')
    b, s = gem_budget(), gem_spent()
    pin, pout, known = gem_price(model)
    return {'id': GEM_ID, 'has_key': bool(c.get('key')), 'model': model, 'model_known': known, 'price': [pin, pout],
            'budget': round(b, 2), 'spent': round(s, 2), 'month': gem_month(), 'over': bool(gem_over()),
            'spent_text': 'spent this month ~$%.2f of $%.2f' % (s, b), 'same_key': gem_same_key(),
            'same_key_text': GEM_SAME_KEY_MSG if gem_same_key() else '', 'steps': GEM_STEPS, 'models': gem_models(),
            'last_test': c.get('last_test') or '', 'hybrid': bool(hybrid()),
            'note': 'Estimate from the tokens Google reports, at the prices in the table; the spend cap in AI Studio is the hard stop.'}


_paid_state_before_gem = paid_state
def paid_state():
    d = _paid_state_before_gem()
    for row in d.get('services', []):
        if row.get('id') == GEM_ID: row['gem'] = gem_state()
    return d


def gem_pick_model(ids, want):
    """the model to use from the service's own list: the wanted one if it is there, else the newest Flash that is not
    a lite one, else the newest Flash, else the wanted one unchanged"""
    have = [gem_norm(i) for i in ids]
    if gem_norm(want) in have: return gem_norm(want)
    def ver(m):
        v = re.search(r'gemini-(\d+(?:\.\d+)?)', m)
        return float(v.group(1)) if v else 0.0
    plain = lambda m: not re.search(r'(preview|exp|tts|image|audio|live|embed)', m)
    for pick in (lambda m: 'flash' in m and 'lite' not in m and plain(m), lambda m: 'flash' in m and plain(m)):
        cands = sorted((m for m in have if pick(m)), key=ver, reverse=True)
        if cands: return cands[0]
    return gem_norm(want)


def gem_test():
    """one tiny call with the saved key: checks the model is on the key (falls back to the newest Flash) and answers"""
    if not CFG.get('online'): raise RuntimeError('Online mode is off. Click Go online (top right) first.')
    pr, c = provider(GEM_ID)
    if not c.get('key'): raise RuntimeError('Paste your API key and Save first.')
    if gem_same_key(): raise RuntimeError(GEM_SAME_KEY_MSG)
    why = gem_over()
    if why: raise RuntimeError(why)
    moved = ''
    try:
        ids = provider_models(GEM_ID)
        pick = gem_pick_model(ids, c.get('model') or pr.get('default_model', ''))
        if ids and pick != gem_norm(c.get('model')):
            moved = ' %s is not on this key, so it now uses %s.' % (c.get('model'), pick); c['model'] = pick
    except RuntimeError as e:
        raise RuntimeError('The key did not work: %s' % e)
    ans = chat_once([{'role': 'user', 'content': 'Reply with the single word: worked'}], pr, c, timeout=60, max_tokens=256)
    c['last_test'] = '%s: worked with %s' % (time.strftime('%Y-%m-%d %H:%M'), c['model'])
    save_json(CFG_FILE, CFG)
    return {'message': 'Worked: %s answered%s.%s' % (c['model'], (' "%s"' % ans.strip()[:40]) if (ans or '').strip() else '', moved),
            'model': c['model'], 'gem': gem_state()}


def gem_post(b):
    a = str(b.get('action') or '')
    if a == 'test': return gem_test()
    if a == 'budget':
        try: v = round(float(b.get('usd')), 2)
        except (TypeError, ValueError): raise RuntimeError('Give the budget as a number of dollars, e.g. 9.50.')
        if not 0 <= v <= 1000: raise RuntimeError('The budget must be between $0 and $1000 a month.')
        CFG['gemini_api_budget'] = v; save_json(CFG_FILE, CFG); _GEM['spent'] = None
        return {'message': 'Budget saved: $%.2f a month.' % v, 'gem': gem_state()}
    if a == 'model':
        m = gem_norm(b.get('model'))[:120]
        if not re.match(r'^[a-z0-9][a-z0-9._-]*$', m): raise RuntimeError('That is not a model name.')
        pr, c = provider(GEM_ID); c['model'] = m; save_json(CFG_FILE, CFG)
        _i, _o, known = gem_price(m)
        return {'message': 'Model saved: %s.%s' % (m, '' if known else ' It is not in the price table, so the budget counts it at the dearest price.'), 'gem': gem_state()}
    raise RuntimeError('Unknown action.')


ext_route('GET', '/api/e/gemini', lambda h, q: gem_state())
ext_route('POST', '/api/e/gemini', lambda h, b: gem_post(b))

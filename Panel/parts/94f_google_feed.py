# 94f_google_feed.py - Dec 6: the owner's Gmail (last 3: sender, subject, time; read only) and Google Calendar (next 7 days) for the
# status panels, read on the HUB so the board needs no Google account. Optional: only when Tools\Google-Feed-Setup.bat saved
# Keys\google-feed.json: either the owner's own Apps Script web app (Tools\google-feed-script.gs; mail + calendar, every 2 min),
# or a Gmail app password (IMAP, every 2 min) + the calendar's secret iCal address (every 15 min). Op 'gfeed'.
import email.header, email.utils, imaplib, calendar as _calmod, datetime as _dt
PANEL_OPS = tuple(PANEL_OPS) + ('gfeed',)
GFEED_FILE = os.environ.get('LB_GOOGLE_FEED') or J(ROOT, 'Keys', 'google-feed.json')
GFEED = {'mail': None, 'cal': None, 'mail_at': 0, 'cal_at': 0, 'mail_err': '', 'cal_err': '', 'busy': False}


def _gf_cfg():
    try:
        with open(GFEED_FILE, encoding='utf-8') as f: d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception: return {}


def _gf_dec(v):
    try: return str(email.header.make_header(email.header.decode_header(v or ''))).strip()
    except Exception: return (v or '').strip()


def gf_mail(cfg):
    m = imaplib.IMAP4_SSL('imap.gmail.com', 993, timeout=25)
    try:
        m.login(cfg['gmail'], cfg['app_password']); m.select('INBOX', readonly=True)
        typ, d = m.search(None, 'ALL'); ids = (d[0] or b'').split()[-3:]
        out = []
        for i in reversed(ids):
            typ, r = m.fetch(i, '(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])')
            msg = email.message_from_bytes(r[0][1]) if r and r[0] and isinstance(r[0], tuple) else None
            if not msg: continue
            nm, ad = email.utils.parseaddr(_gf_dec(msg.get('From')))
            try: t = email.utils.parsedate_to_datetime(msg.get('Date')).timestamp() * 1000
            except Exception: t = 0
            out.append({'from': (nm or ad)[:60], 'subject': _gf_dec(msg.get('Subject'))[:120], 't': int(t)})
        return out
    finally:
        try: m.logout()
        except Exception: pass


def _ics_lines(body):
    out = []
    for ln in body.replace('\r\n', '\n').split('\n'):
        if ln[:1] in (' ', '\t') and out: out[-1] += ln[1:]
        else: out.append(ln)
    return out


def _ics_time(key, val):
    """(epoch ms, all_day). UTC 'Z' times exact; TZID / floating times read as this PC's local time (the hub is in the owner's zone)."""
    v = val.strip()
    if 'VALUE=DATE' in key and 'VALUE=DATE-TIME' not in key or len(v) == 8:
        d = _dt.datetime.strptime(v[:8], '%Y%m%d'); return int(_calmod.timegm(d.timetuple()) * 1000), True
    d = _dt.datetime.strptime(v[:15], '%Y%m%dT%H%M%S')
    if v.endswith('Z'): return int(_calmod.timegm(d.timetuple()) * 1000), False
    return int(time.mktime(d.timetuple()) * 1000), False


def _ics_repeat(ev, rule, start_ms, lo, hi):
    """simple RRULE: DAILY / WEEKLY (BYDAY) / MONTHLY / YEARLY with INTERVAL, COUNT, UNTIL; starts that fall in [lo, hi)"""
    r = dict(p.split('=', 1) for p in rule.split(';') if '=' in p)
    fq = r.get('FREQ'); iv = max(1, int(r.get('INTERVAL', '1') or 1)); cnt = int(r['COUNT']) if r.get('COUNT', '').isdigit() else None
    until = None
    if r.get('UNTIL'):
        try: until = _ics_time('', r['UNTIL'])[0]
        except Exception: until = None
    utc = ev['all_day']
    base = _dt.datetime.utcfromtimestamp(start_ms / 1000) if utc else _dt.datetime.fromtimestamp(start_ms / 1000)
    days = [{'MO': 0, 'TU': 1, 'WE': 2, 'TH': 3, 'FR': 4, 'SA': 5, 'SU': 6}[x[-2:]] for x in r.get('BYDAY', '').split(',') if x[-2:] in ('MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU')]
    out, n, k = [], 0, 0
    while k < 20000:
        if fq == 'DAILY': cands = [base + _dt.timedelta(days=k * iv)]
        elif fq == 'WEEKLY':
            wk = base + _dt.timedelta(weeks=k * iv); mon = wk - _dt.timedelta(days=wk.weekday())
            cands = [mon + _dt.timedelta(days=x) for x in sorted(days)] if days else [wk]
        elif fq == 'MONTHLY':
            mm = base.month - 1 + k * iv; y = base.year + mm // 12; mo = mm % 12 + 1
            try: cands = [base.replace(year=y, month=mo)]
            except ValueError: cands = []
        elif fq == 'YEARLY':
            try: cands = [base.replace(year=base.year + k * iv)]
            except ValueError: cands = []
        else: return out
        k += 1
        for c in cands:
            if c < base: continue
            ms = int((_calmod.timegm(c.timetuple()) if utc else time.mktime(c.timetuple())) * 1000)
            n += 1
            if (cnt and n > cnt) or (until and ms > until) or ms >= hi: return out
            if ms >= lo: out.append(ms)
    return out


def gf_cal(cfg, days=7):
    req = urllib.request.Request(cfg['ical'], headers={'User-Agent': 'Local-Brain'})
    with urllib.request.urlopen(req, timeout=25) as r: body = r.read(5000000).decode('utf-8', 'replace')
    now = time.time() * 1000; lo = now - 86400000; hi = now + days * 86400000
    out, ev, inside = [], None, False
    for ln in _ics_lines(body):
        if ln == 'BEGIN:VEVENT': ev, inside = {}, True; continue
        if ln == 'END:VEVENT' and ev is not None:
            inside = False
            try:
                if 'start' not in ev or ev.get('status') == 'CANCELLED': continue
                dur = (ev['end'] - ev['start']) if 'end' in ev else (86400000 if ev['all_day'] else 3600000)
                starts = _ics_repeat(ev, ev['rrule'], ev['start'], lo - dur, hi) if ev.get('rrule') else [ev['start']]
                for s in starts:
                    if s + dur > lo and s < hi and s not in ev.get('ex', ()):
                        out.append({'title': ev.get('title') or '(no title)', 'begin': s, 'end': s + dur, 'all_day': ev['all_day'], 'where': ev.get('where', ''), 'color': '#4fa3e0'})
            except Exception: pass
            ev = None; continue
        if not inside or ':' not in ln: continue
        k, v = ln.split(':', 1); name = k.split(';')[0]
        un = lambda s: s.replace('\\n', ' ').replace('\\,', ',').replace('\;', ';').replace('\\\\', '\\')
        try:
            if name == 'DTSTART': ev['start'], ev['all_day'] = _ics_time(k, v)
            elif name == 'DTEND': ev['end'] = _ics_time(k, v)[0]
            elif name == 'SUMMARY': ev['title'] = un(v)[:100]
            elif name == 'LOCATION': ev['where'] = un(v)[:60]
            elif name == 'RRULE': ev['rrule'] = v
            elif name == 'STATUS': ev['status'] = v.strip()
            elif name == 'EXDATE': ev.setdefault('ex', set()).update(_ics_time(k, x)[0] for x in v.split(','))
            elif name == 'RECURRENCE-ID': ev['rrule'] = ''
        except Exception: pass
    out.sort(key=lambda e: e['begin'])
    return out[:40]


def gf_refresh():
    cfg = _gf_cfg(); now = time.time()
    if not cfg: GFEED.update(mail=None, cal=None, mail_err='', cal_err=''); return
    if cfg.get('feed_url'):                       # Dec 6: the owner's own Apps Script web app (no app password): mail + calendar in one call
        if now - GFEED['mail_at'] > 110:
            GFEED['mail_at'] = now
            try:
                u = cfg['feed_url'] + ('&' if '?' in cfg['feed_url'] else '?') + 'k=' + urllib.parse.quote(cfg.get('feed_key') or '')
                with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Local-Brain'}), timeout=60) as r: d = json.loads(r.read().decode('utf-8', 'replace'))
                if d.get('error'): raise ValueError(d['error'])
                mail = []
                for x in (d.get('mail') or [])[:3]:
                    nm, ad = email.utils.parseaddr(str(x.get('from') or ''))
                    mail.append({'from': (nm or ad)[:60], 'subject': str(x.get('subject') or '')[:120], 't': int(x.get('t') or 0)})
                cal = [{'title': str(e.get('title') or '(no title)')[:100], 'begin': int(e['begin']), 'end': int(e.get('end') or e['begin']), 'all_day': bool(e.get('all_day')),
                        'where': str(e.get('where') or '')[:60], 'color': str(e.get('color') or '#4fa3e0')[:9]} for e in (d.get('cal') or []) if e.get('begin')]
                pk = [{'from': (email.utils.parseaddr(str(x.get('from') or ''))[0] or email.utils.parseaddr(str(x.get('from') or ''))[1])[:50],
                       'item': str(x.get('item') or '')[:80], 'subject': str(x.get('subject') or '')[:120], 'carrier': str(x.get('carrier') or '')[:12],
                       'num': str(x.get('num') or '')[:34], 'status': str(x.get('status') or '')[:20], 'arriving': str(x.get('arriving') or '')[:40],
                       't': int(x.get('t') or 0)} for x in (d.get('pkgs') or [])[:12] if isinstance(x, dict) and not x.get('error')]
                GFEED.update(mail=mail, cal=cal, pkgs=pk if 'pkgs' in d else None, mail_err='', cal_err='')
            except Exception as e:
                GFEED['mail_err'] = 'Google feed: ' + str(e)[:100]; plog('google feed: %s' % GFEED['mail_err'])
        return
    if cfg.get('gmail') and cfg.get('app_password') and now - GFEED['mail_at'] > 110:
        GFEED['mail_at'] = now
        try: GFEED.update(mail=gf_mail(cfg), mail_err='')
        except Exception as e: GFEED['mail_err'] = 'Gmail: ' + str(e)[:100]; plog('google feed: %s' % GFEED['mail_err'])
    if cfg.get('ical') and now - GFEED['cal_at'] > 890:
        GFEED['cal_at'] = now
        try: GFEED.update(cal=gf_cal(cfg), cal_err='')
        except Exception as e: GFEED['cal_err'] = 'Calendar: ' + str(e)[:100]; plog('google feed: %s' % GFEED['cal_err'])


def _gf_loop():
    while True:
        try: gf_refresh()
        except Exception as e: plog('google feed: %r' % e)
        time.sleep(30)


threading.Thread(target=_gf_loop, daemon=True, name='google-feed').start()


def phone_gfeed():
    return {'on': bool(_gf_cfg()), 'mail': GFEED['mail'], 'cal': GFEED['cal'], 'mail_err': GFEED['mail_err'], 'cal_err': GFEED['cal_err'], 'pkgs': GFEED.get('pkgs')}


_phone_op_before_gfeed = phone_op
def phone_op(did, op, a):
    if op == 'gfeed': return phone_gfeed()
    return _phone_op_before_gfeed(did, op, a)

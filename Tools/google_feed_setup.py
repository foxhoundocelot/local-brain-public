# google_feed_setup.py - saves the owner's Gmail app password and Google Calendar secret iCal address on THIS PC only
# (C:\LocalAI\Keys\google-feed.json, or LB_GOOGLE_FEED), tests both, and never prints them. Run it with Tools\Google-Feed-Setup.bat.
# Local-Brain then shows the last 3 emails (sender + subject, read only) and the next 7 days of the calendar on the status panels.
import getpass, imaplib, json, os, sys, urllib.request

ROOT = os.environ.get('LOCALAI_ROOT') or (r'C:\LocalAI' if os.path.isdir(r'C:\LocalAI\Panel') else os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
KEYS = os.environ.get('LB_GOOGLE_FEED') or os.path.join(ROOT, 'Keys', 'google-feed.json')   # the hub's Keys folder (same place 94f reads)


def main():
    print('Local-Brain: Gmail + Google Calendar for the status panel. Saved only in %s\n' % KEYS)
    old = {}
    try:
        with open(KEYS, encoding='utf-8') as f: old = json.load(f)
    except Exception: pass
    if old and input('A setup is already saved. Type R to remove it, or press Enter to replace it: ').strip().lower() == 'r':
        os.remove(KEYS); print('Removed. The panel stops showing mail and calendar after the next refresh.'); return
    print('Which way?')
    print('  1 = Google Apps Script (no app password needed; mail AND calendar)  <- use this if App passwords is "not available"')
    print('  2 = Gmail app password + calendar secret iCal address')
    if input('Type 1 or 2 [1]: ').strip() != '2': return script_way()
    print('1) Gmail. Leave the address empty to skip mail.')
    addr = input('   Gmail address: ').strip()
    pw = ''
    if addr:
        print('   App password: Google Account > Security > 2-Step Verification (must be on) > App passwords.')
        print('   Make one named "Local-Brain" and paste the 16 letters here (they will not show while you type or paste):')
        pw = getpass.getpass('   App password: ').replace(' ', '').strip()
        try:
            m = imaplib.IMAP4_SSL('imap.gmail.com', 993, timeout=20); m.login(addr, pw); m.select('INBOX', readonly=True); m.logout()
            print('   Gmail OK.')
        except Exception as e:
            print('   Gmail did NOT accept it (%s). Check the address and the app password, then run this again.' % str(e)[:120]); return
    print('\n2) Google Calendar. Leave empty to skip.')
    print('   calendar.google.com > Settings (gear) > your calendar on the left > "Secret address in iCal format" > copy.')
    ical = getpass.getpass('   Secret iCal address (hidden): ').strip()
    if ical:
        try:
            with urllib.request.urlopen(urllib.request.Request(ical, headers={'User-Agent': 'Local-Brain'}), timeout=20) as r: body = r.read(2000000).decode('utf-8', 'replace')
            if 'BEGIN:VCALENDAR' not in body: raise ValueError('that is not a calendar address')
            print('   Calendar OK (%d events in it).' % body.count('BEGIN:VEVENT'))
        except Exception as e:
            print('   The calendar address did not work (%s). Run this again with the address from "Secret address in iCal format".' % str(e)[:120]); return
    if not addr and not ical: print('Nothing to save.'); return
    os.makedirs(os.path.dirname(KEYS), exist_ok=True)
    with open(KEYS, 'w', encoding='utf-8') as f: json.dump({'gmail': addr, 'app_password': pw, 'ical': ical}, f)
    print('\nSaved. The status panel shows it within 2 minutes (after the next Local-Brain restart the first time).')



def script_way():
    """the owner pastes a small script into script.google.com (his own account), deploys it as a web app, and pastes its URL here"""
    import secrets, subprocess
    key = secrets.token_urlsafe(24)
    gs = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'google-feed-script.gs'), encoding='utf-8').read().replace('__KEY__', key)
    subprocess.run('clip', input=gs.encode('utf-16-le'), check=False)
    print("""
The script (with a fresh secret key in it) is now on the clipboard. In Chrome, signed in to your Google account:
  1. Open https://script.google.com and click "New project".
  2. Click in the code box, press Ctrl+A, then Ctrl+V (replaces what is there). Press Ctrl+S, name it Local-Brain feed.
  3. Click Deploy > New deployment > the gear next to "Select type" > Web app.
     Execute as: Me.   Who has access: Anyone.   Click Deploy.
  4. Google asks to authorize: Authorize access > pick your account > "Advanced" > "Go to Local-Brain feed (unsafe)" > Allow.
     (It is your own script; Google says "unsafe" for any script it has not reviewed.)
  5. Copy the "Web app" URL (ends in /exec) and paste it below.
""")
    url = input('Web app URL: ').strip()
    if not url.startswith('https://script.google.com/'): print('That is not a script.google.com web app URL. Run this again.'); return
    try:
        sep = '&' if '?' in url else '?'
        with urllib.request.urlopen(urllib.request.Request(url + sep + 'k=' + key, headers={'User-Agent': 'Local-Brain'}), timeout=60) as r: d = json.loads(r.read().decode('utf-8', 'replace'))
        if d.get('error'): raise ValueError(d['error'])
        print('Works: %d emails and %d calendar events read.' % (len(d.get('mail') or []), len(d.get('cal') or [])))
    except Exception as e:
        print('The web app did not answer right (%s). Check "Who has access: Anyone" and that you pasted the /exec URL, then run this again.' % str(e)[:150]); return
    os.makedirs(os.path.dirname(KEYS), exist_ok=True)
    with open(KEYS, 'w', encoding='utf-8') as f: json.dump({'feed_url': url, 'feed_key': key}, f)
    print('\nSaved. The status panel shows your mail and calendar within 2 minutes.')

if __name__ == '__main__':
    main()

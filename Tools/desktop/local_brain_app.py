# local_brain_app.py - Local-Brain.exe (Dec 4 2026, modular-core phase 5): Local-Brain in its own window, not a browser window.
#   - Starts the hub when it is not running (through Panel\Start-Panel.ps1 -NoWindow: the same lock, update guard, Python search
#     and error box as the shortcut), then shows the panel in its own window (WebView2, the web engine built into Windows 11).
#   - Closing the window does NOT stop the hub: the window hides to a tray icon (Open / Stop Local-Brain / Quit). The hub, its
#     jobs and the cluster keep running.
#   - The panel code stays as plain files next to it (updates and plugins keep working); this is only the window.
#   Local-Brain.exe [--root <Local-Brain folder>] [--port 8190]
# Built by Tools\desktop\build_exe.py (Tools\Build-Local-Brain-Exe.bat). Root: --root, else LOCALAI_ROOT, else the folder of the
# exe (or a folder above it) that has Panel\panel.py.
import os, sys, json, time, socket, threading, subprocess, ctypes, urllib.request

APP = 'Local-Brain'
NO_WINDOW = 0x08000000


def arg(name, default=None):
    a = sys.argv[1:]
    return a[a.index(name) + 1] if name in a and a.index(name) + 1 < len(a) else default


def find_root():
    for c in (arg('--root'), os.environ.get('LOCALAI_ROOT')):
        if c and os.path.isfile(os.path.join(c, 'Panel', 'panel.py')): return os.path.abspath(c)
    here = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, 'frozen', False) else __file__))
    d = here
    for _ in range(4):
        if os.path.isfile(os.path.join(d, 'Panel', 'panel.py')): return d
        d = os.path.dirname(d)
    return ''


ROOT = find_root()
PORT = int(arg('--port', 8190))
URL = 'http://127.0.0.1:%d/' % PORT
STATE = {'window': None, 'tray': None, 'quit': False, 'hint': False}


def up():
    try:
        with socket.create_connection(('127.0.0.1', PORT), timeout=0.5): return True
    except OSError: return False


def start_hub():
    ps1 = os.path.join(ROOT, 'Panel', 'Start-Panel.ps1')
    env = dict(os.environ, LOCALAI_ROOT=ROOT)
    subprocess.Popen(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', ps1, '-NoWindow', '-Port', str(PORT)],
                     cwd=os.path.join(ROOT, 'Panel'), env=env, creationflags=NO_WINDOW)


def page(title, text):
    return ('<html><head><meta charset="utf-8"><style>body{background:#16181d;color:#d8dbe2;font:15px/1.5 Segoe UI,sans-serif;display:flex;'
            'align-items:center;justify-content:center;height:96vh;margin:0}div{max-width:560px;text-align:center}h1{font-weight:600;font-size:22px}'
            'p{color:#9aa0ab}code{color:#d8dbe2}</style></head><body><div><h1>%s</h1><p>%s</p></div></body></html>' % (title, text))


def boot(window):
    """runs once the window is up: start the hub if needed, wait for it, then show it"""
    if not ROOT:
        window.load_html(page('Local-Brain folder not found', 'Put Local-Brain.exe in the Local-Brain folder (the one with Panel inside), '
                                                              'or start it with <code>--root &lt;folder&gt;</code>.')); return
    if not up():
        window.load_html(page('Starting Local-Brain…', 'This takes a few seconds the first time.'))
        start_hub()
        for _ in range(180):
            if up(): break
            time.sleep(0.5)
    if up():
        time.sleep(0.3); window.load_url(URL)
    else:
        log = os.path.join(ROOT, 'Logs', 'panel', 'start-problems.log')
        window.load_html(page('Local-Brain did not start', 'Its log is in <code>%s</code>. Close this window and try again, or run '
                                                           'Panel\\Start-Panel.bat to see the message.' % log.replace('&', '&amp;')))


def stop_hub():
    """the same as Panel\\Stop-Local-Brain.bat: stop the AI programs, then the panel. On any port but 8190 (a test hub next to a
    real one on the same PC) only the panel stops: its stop-all would find the real hub's ComfyUI / chat AI processes too."""
    if PORT != 8190: return _stop_panel()
    try:
        req = urllib.request.Request(URL + 'api/stop-all', data=b'{}', headers={'Content-Type': 'application/json'}, method='POST')
        urllib.request.urlopen(req, timeout=90).read()
    except Exception: pass
    _stop_panel()


def _stop_panel():
    ps = ('Get-NetTCPConnection -LocalPort %d -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force '
          '-ErrorAction SilentlyContinue }' % PORT)
    subprocess.run(['powershell', '-NoProfile', '-Command', ps], creationflags=NO_WINDOW, timeout=60)


# ----- tray icon
def tray_image():
    from PIL import Image
    ico = os.path.join(ROOT, 'Panel', 'panel.ico') if ROOT else ''
    if ico and os.path.isfile(ico):
        try: return Image.open(ico)
        except Exception: pass
    from PIL import ImageDraw
    im = Image.new('RGBA', (64, 64), (0, 0, 0, 0)); d = ImageDraw.Draw(im); d.ellipse((6, 6, 58, 58), fill=(120, 140, 255, 255)); return im


def show():
    w = STATE['window']
    if w:
        try: w.show(); w.restore()
        except Exception: pass


def ask_stop(icon=None, item=None):
    w = STATE['window']
    ok = True
    if w:
        show()
        try: ok = w.create_confirmation_dialog('Stop Local-Brain', 'Stop Local-Brain and the AI programs it runs (chat AI, ComfyUI, asset queue)?\n'
                                               'Jobs that are running are interrupted. The helper PCs keep running.')
        except Exception: ok = True
    if ok:
        stop_hub(); quit_app()


def quit_app(icon=None, item=None):
    STATE['quit'] = True
    try:
        if STATE['tray']: STATE['tray'].stop()
    except Exception: pass
    w = STATE['window']
    if w:
        try: w.destroy()
        except Exception: pass


def start_tray():
    try:
        import pystray
        menu = pystray.Menu(pystray.MenuItem('Open Local-Brain', lambda i, it: show(), default=True),
                            pystray.MenuItem('Stop Local-Brain…', ask_stop),
                            pystray.MenuItem('Close this window app (Local-Brain keeps running)', quit_app))
        STATE['tray'] = pystray.Icon('local-brain', tray_image(), 'Local-Brain', menu)
        STATE['tray'].run_detached()
    except Exception: STATE['tray'] = None


def on_closing():
    """the window's X: hide to the tray (the hub keeps running); with no tray, really close (the hub still keeps running)"""
    if STATE['quit'] or not STATE['tray']: return True
    STATE['window'].hide()
    if not STATE['hint'] and STATE['tray']:
        STATE['hint'] = True
        try: STATE['tray'].notify('Local-Brain is still running. Open it again from this icon.', 'Local-Brain')
        except Exception: pass
    return False


def single_instance():
    """a second Local-Brain.exe brings the first one's window forward instead of opening another"""
    k = ctypes.windll.kernel32
    k.CreateMutexW(None, False, 'Local\\LocalBrainApp-%d' % PORT)
    if k.GetLastError() == 183:                                      # ERROR_ALREADY_EXISTS
        u = ctypes.windll.user32
        h = u.FindWindowW(None, APP if PORT == 8190 else '%s (port %d)' % (APP, PORT))
        if h: u.ShowWindow(h, 9); u.SetForegroundWindow(h)
        return False
    return True


def main():
    import webview
    if not single_instance(): return
    webview.settings['OPEN_EXTERNAL_LINKS_IN_BROWSER'] = True
    webview.settings['ALLOW_DOWNLOADS'] = True
    title = APP if PORT == 8190 else '%s (port %d)' % (APP, PORT)
    w = webview.create_window(title, html=page('Local-Brain', 'Opening…'), width=1500, height=960, min_size=(900, 600), background_color='#16181d')
    STATE['window'] = w
    w.events.closing += on_closing
    start_tray()
    store = os.path.join(os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'Local-Brain', 'window-%d' % PORT)
    os.makedirs(store, exist_ok=True)
    webview.start(boot, w, private_mode=False, storage_path=store)
    try:
        if STATE['tray']: STATE['tray'].stop()
    except Exception: pass


if __name__ == '__main__':
    main()

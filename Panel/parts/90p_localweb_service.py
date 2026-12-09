# 90p_localweb_service.py - Dec 1 (localweb-startup branch; the owner: "make it join the start up routine").
# The local web (kiwix-serve over the offline .zim books, port 8194) is now a panel service like the chat AI or ComfyUI:
#   - it starts with everything else at every start-up (Launch-All -> Start-Panel -StartAll -> start_everything),
#   - it shows on the services list with start / stop / log, and "already running" when Kiwix-Server-Start.bat started it.
# Before it starts, the book list is rebuilt with the same scan as /added (Tools\Kiwix\intranet.py: D:\LocalAI-Data\Reference
# + the N:\Intranet drop folder). Books on N: while the Z440 is off are picked up by the panel's rescan once it is back
# (kiwix-serve runs with --monitorLibrary, so no restart).
# Setting: panel-config "local_web_url" (default http://127.0.0.1:8194; "off" = not started). Only a server on this PC is
# started; a URL to another PC is left alone. The older "reference" service (port 8095, Reference\Archives) is separate.

def localweb_port():
    u = local_web_url()
    try: return (urllib.parse.urlparse(u).port or 80) if u else None
    except ValueError: return None


def localweb_cmd():
    u = local_web_url()
    if not u: return None, 'The local web is turned off (panel setting local_web_url = off).'
    host, port = urllib.parse.urlparse(u).hostname or '', localweb_port()
    if host not in ('127.0.0.1', 'localhost') or not port:
        return None, 'The local web points at %s, not this PC: start kiwix-serve there.' % u
    try: home = intranet_mod().kiwix_home()
    except Exception as e: return None, 'Tools\\Kiwix\\intranet.py could not be loaded: %s' % e
    serve = J(home, 'bin', 'kiwix-serve.exe')
    if not os.path.isfile(serve): return None, 'kiwix-serve is not installed (%s).' % serve
    try: intranet_scan(force=True)                       # rebuilds library.xml from every .zim it can reach now
    except Exception as e: return None, 'Could not build the book list: %s' % e
    lib = J(home, 'library.xml')
    if not os.path.isfile(lib): return None, 'No .zim books yet (D:\\LocalAI-Data\\Reference or the Intranet drop folder).'
    return ([serve, '--library', lib, '--port', str(port), '--address', '127.0.0.1', '--monitorLibrary', '--nodatealiases'],
            home, dict(os.environ)), None


SERVICES['localweb'] = {'title': 'Local web (intranet search)',
                        'what': 'Offline books (.zim: Wikipedia, medicine, farming...) from D:\\LocalAI-Data\\Reference and the '
                                'N:\\Intranet drop folder. The chat searches them before the internet',
                        'port': localweb_port() or 8194, 'cmd': localweb_cmd, 'log': J(PLOGS, 'localweb-console.log')}
if 'localweb' not in START_ORDER: START_ORDER = START_ORDER + ('localweb',)

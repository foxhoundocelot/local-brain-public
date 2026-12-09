# bigbrain.py - start / stop / check the gpt-oss-120b "Thoth" on the hub's Tesla P40 (experts in system RAM).
#   python bigbrain.py start | stop | status        (or double-click BigBrain-Start.bat / BigBrain-Stop.bat)
# start: checks the Callosum board, claims dell:p40 + dell:comfyui + dell:queue, pauses the asset queue (one big model on the
#        P40 at a time), writes the system prompt (house rules + skills, from skills_mcp.py) and the MCP tool list, then starts
#        llama-server on 127.0.0.1:8086 with Claude's skills (skills_mcp.py) and Local-Brain's look-only tools (localbrain_mcp.py).
# stop:  stops only that llama-server, resumes the queue, releases the claim (the sidebar page stays up; stop-all stops it too).
# swap:  gives the P40 back until the asset queue / a runner task is done, then loads again (the hand_off_p40 tool runs it).
# Also starts / stops the sidebar page (bigbrain_ui.py, 8087) and SearXNG (8888). The chat AI on the M40 (port 8080) is never touched. Nov 28 2026 (Claude, big-brain-120b branch).
import glob, json, os, subprocess, sys, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('LOCALAI_ROOT') or os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))     # Dec 8: the folder above Tools
MODEL = os.environ.get('BIGBRAIN_MODEL', r'D:\LocalAI-Models\gpt-oss-120b\gpt-oss-120b-MXFP4.gguf')
EXE = os.path.join(ROOT, 'llama.cpp', 'llama-server.exe')
PORT = int(os.environ.get('BIGBRAIN_PORT', '8086'))   # 8085 is taken by Windows (http.sys)
CPU_MOE = os.environ.get('BIGBRAIN_CPU_MOE', '25')     # layers whose experts stay in RAM (36 in all). 25 = ~22 GB on the P40
CTX = os.environ.get('BIGBRAIN_CTX', '32768')
CHAT = 'big-brain-chat'


def board_pc():
    """Dec 8 (public build): this PC's name on the Callosum board - site.json cluster.callosum_names, else the PC name without
    desktop- (the same rule as the panel's update gate)"""
    pc = os.environ.get('COMPUTERNAME') or __import__('socket').gethostname()
    try:
        with open(os.path.join(ROOT, 'Panel', 'site.json'), encoding='utf-8-sig') as f: names = (json.load(f).get('cluster') or {}).get('callosum_names') or {}
    except (OSError, ValueError, AttributeError): names = {}
    n = {str(k).upper(): v for k, v in names.items()}.get(pc.upper()) if isinstance(names, dict) else None
    return str(n or pc.lower().replace('desktop-', '')).lower()


HOLDS = ['%s:%s' % (board_pc(), x) for x in ('p40', 'comfyui', 'queue')]     # the P40 card, ComfyUI and the asset queue on this hub
LOGS = os.path.join(ROOT, 'Logs')
RUN = os.path.join(ROOT, 'BigBrain')                   # runtime files (not in git): prompt, MCP list, pid
PAUSED = os.path.join(ROOT, 'Queue', 'PAUSED')
CALLOSUM = os.path.join(ROOT, 'Tools', 'callosum.py')
NOWIN = 0x08000000


def say(*a): print(*a, flush=True)


def up():
    try:
        with urllib.request.urlopen('http://127.0.0.1:%d/health' % PORT, timeout=3) as r: return json.loads(r.read()).get('status') == 'ok'
    except Exception: return False


def busy():
    """True while the 120B is still writing an answer"""
    try:
        with urllib.request.urlopen('http://127.0.0.1:%d/slots' % PORT, timeout=5) as r: return any(x.get('is_processing') for x in json.loads(r.read()))
    except Exception: return False


def pids():
    """llama-server processes running the big model"""
    ps = 'Get-CimInstance Win32_Process -Filter "name=\'llama-server.exe\'" | ? { $_.CommandLine -like \'*gpt-oss-120b*\' } | % ProcessId'
    r = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True, creationflags=NOWIN)
    return [int(x) for x in r.stdout.split() if x.strip().isdigit()]


UI_PORT = 8087


def ui_pids():
    """the sidebar front end (bigbrain_ui.py)"""
    ps = 'Get-CimInstance Win32_Process -Filter "name like \'python%\'" | ? { $_.CommandLine -like \'*bigbrain_ui.py*\' } | % ProcessId'
    r = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True, creationflags=NOWIN)
    return [int(x) for x in r.stdout.split() if x.strip().isdigit()]


def ui_start():
    if ui_pids(): return
    with open(os.path.join(LOGS, 'bigbrain-ui.log'), 'w') as log:
        subprocess.Popen([sys.executable, os.path.join(HERE, 'bigbrain_ui.py')], stdout=log, stderr=log, cwd=HERE,
                         creationflags=0x00000008 | 0x00000200 | NOWIN)
    say('Sidebar page: http://127.0.0.1:%d' % UI_PORT)


SEARX_DIR = os.environ.get('BIGBRAIN_SEARX_DIR', r'D:\LocalAI-Tools\searxng')   # local SearXNG (127.0.0.1:8888), web search's first engine


def searx_pids():
    ps = 'Get-CimInstance Win32_Process -Filter "name like \'python%\'" | ? { $_.CommandLine -like \'*searxng*run_local.py*\' } | % ProcessId'
    r = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True, creationflags=NOWIN)
    return [int(x) for x in r.stdout.split() if x.strip().isdigit()]


def searx_start():
    py = os.path.join(SEARX_DIR, 'venv', 'Scripts', 'python.exe')
    if not os.path.isfile(py) or searx_pids(): return
    env = dict(os.environ, PYTHONIOENCODING='utf-8')
    with open(os.path.join(LOGS, 'searxng.log'), 'w') as log:
        subprocess.Popen([py, os.path.join(SEARX_DIR, 'run_local.py')], stdout=log, stderr=log, cwd=SEARX_DIR, env=env,
                         creationflags=0x00000008 | 0x00000200 | NOWIN)
    say('Web search engine (SearXNG): http://127.0.0.1:8888')


# ---- Nov 29: give the P40 back and come back afterwards (swap), and never load on a P40 that still holds something.
AWAY = os.path.join(RUN, 'away.json')       # what happened while Thoth was off (read by skills_mcp's while_away + the page)
FREE_MB = 2500                              # the P40 counts as empty below this (ComfyUI idle ~600 MB)
COMFY = 'http://127.0.0.1:8188'
QUEUE_LOG = os.path.join(ROOT, 'Queue', 'Queue-Log.txt')
IDLE_WORDS = ('Waiting for new jobs', 'Paused', 'Finished')


def away(**kw):
    d = away_read(); d.update(kw); d['at'] = time.strftime('%Y-%m-%d %H:%M:%S')
    os.makedirs(RUN, exist_ok=True)
    with open(AWAY + '.tmp', 'w', encoding='utf-8', newline='') as f: json.dump(d, f, indent=1)
    os.replace(AWAY + '.tmp', AWAY)


def away_read():
    try:
        with open(AWAY, encoding='utf-8') as f: return json.load(f)
    except (OSError, ValueError): return {}


def p40_used_mb():
    r = subprocess.run(['nvidia-smi', '--query-gpu=name,memory.used', '--format=csv,noheader,nounits'], capture_output=True, text=True, creationflags=NOWIN)
    for line in r.stdout.splitlines():
        if 'P40' in line:
            try: return int(line.split(',')[-1])
            except ValueError: pass
    return -1


def comfy_busy():
    try:
        with urllib.request.urlopen(COMFY + '/queue', timeout=5) as r: q = json.loads(r.read())
        return bool(q.get('queue_running') or q.get('queue_pending'))
    except Exception: return False


def p40_ready(wait=180):
    """(True, '') once the P40 is empty; asks an idle ComfyUI to unload its models first (house rule: free memory, then the big model)"""
    end, asked = time.time() + wait, 0
    while True:
        used = p40_used_mb()
        if 0 <= used < FREE_MB: return True, ''
        if used < 0: return False, 'nvidia-smi does not answer, so the P40 cannot be checked'
        if not comfy_busy() and time.time() - asked > 30:
            try:
                req = urllib.request.Request(COMFY + '/free', data=json.dumps({'unload_models': True, 'free_memory': True}).encode(), headers={'Content-Type': 'application/json'})
                urllib.request.urlopen(req, timeout=10).read()
            except Exception: pass
            asked = time.time()
        if time.time() > end: return False, 'the P40 still has %d MB in use (a ComfyUI job or another program); try again when it is free' % used
        time.sleep(5)


def queue_idle(since):
    """the asset queue has nothing left: no job files waiting, ComfyUI idle, and its log quiet on an idle line for a minute"""
    if time.time() - since < 90: return False
    if glob.glob(os.path.join(ROOT, 'Queue', 'Inbox', '*.txt')) or comfy_busy(): return False
    try:
        if time.time() - os.path.getmtime(QUEUE_LOG) < 60: return False
        with open(QUEUE_LOG, encoding='utf-8', errors='replace') as f: last = [l for l in f.read()[-4000:].splitlines() if l.strip()][-1]
    except (OSError, IndexError): return True
    return any(w in last for w in IDLE_WORDS)


def done_waiting(wait_for, since):
    if wait_for.startswith('task:'): return os.path.isfile(os.path.join(ROOT, 'Claude-Tasks', 'out', os.path.basename(wait_for[5:]) + '.json'))
    if wait_for.startswith('minutes:'): return time.time() - since >= 60 * float(wait_for[8:])
    return queue_idle(since)


def queue_lines_since(t0):
    stamp = time.strftime('%m-%d %H:%M:%S', time.localtime(t0))
    try:
        with open(QUEUE_LOG, encoding='utf-8', errors='replace') as f: lines = f.read()[-60000:].splitlines()
    except OSError: return []
    return [l.rstrip() for l in lines if l[:14] >= stamp and l[:2].isdigit()][-25:]


def swap(why, wait_for='queue', max_h=3.0):
    """stop, let the P40 work (asset queue / a runner task / some minutes), then load again and leave a note"""
    t0 = time.time()
    away(state='away', why=why, wait_for=wait_for, since=time.strftime('%H:%M'), pid=os.getpid(), result=[], back_at='')
    time.sleep(8)                                          # the tool's answer reaches the chat first
    stop(note=False)
    quiet = 0
    while time.time() - t0 < max_h * 3600:
        time.sleep(20)
        quiet = quiet + 1 if done_waiting(wait_for, t0) else 0
        if quiet >= 3: break
    timed_out = quiet < 3
    away(state='coming back', timed_out=timed_out)
    rc = 1
    for _ in range(36):                                    # someone may hold the card now: try again every 5 min, up to 3 h
        rc = start()
        if rc == 0: break
        time.sleep(300)
    away(state='back' if rc == 0 else 'could not come back', back_at=time.strftime('%H:%M'), result=queue_lines_since(t0),
         told=False, timed_out=timed_out)
    return rc


def callosum(*args):
    return subprocess.run([sys.executable, CALLOSUM] + list(args), capture_output=True, text=True, creationflags=NOWIN)


def start():
    if pids():
        say('Thoth is already running (port %d).' % PORT); ui_start(); searx_start(); return 0
    r = callosum('check', '--me', CHAT, *HOLDS)
    if r.returncode != 0:
        say('Not starting - someone holds the card:\n' + r.stdout + r.stderr); return 1
    callosum('claim', CHAT, *HOLDS, '--doing', 'gpt-oss-120b Thoth on the P40, port %d' % PORT, '--mins', '480',
             '--note', 'ComfyUI must not load anything on the P40 while this holds. Stop: BigBrain-Stop.bat')
    with open(PAUSED, 'w', encoding='utf-8', newline='') as f:
        f.write('paused %s by %s: gpt-oss-120b holds the P40. BigBrain-Stop.bat resumes it.\n' % (time.strftime('%Y-%m-%d %H:%M'), CHAT))
    ok, why = p40_ready()                                  # Nov 29: ComfyUI may still hold models from the queue
    if not ok:
        say('Not starting - ' + why); stop(note=False); return 1
    os.makedirs(RUN, exist_ok=True); os.makedirs(LOGS, exist_ok=True)
    skills = os.path.join(HERE, 'skills_mcp.py')
    prompt = subprocess.run([sys.executable, skills, '--system-prompt'], capture_output=True, text=True, encoding='utf-8', creationflags=NOWIN).stdout.strip()
    with open(os.path.join(RUN, 'system-prompt.txt'), 'w', encoding='utf-8', newline='') as f: f.write(prompt + '\n')
    with open(os.path.join(RUN, 'webui.json'), 'w', encoding='utf-8', newline='') as f: json.dump({'systemMessage': prompt}, f, indent=1)
    mcp = {'mcpServers': {
        'skills': {'command': sys.executable, 'args': [skills], 'env': {'PYTHONUNBUFFERED': '1'}},
        'local-brain': {'command': sys.executable, 'args': [os.path.join(ROOT, 'Tools', 'localbrain_mcp.py')],
                        'env': {'PYTHONUNBUFFERED': '1', 'LB_MCP_CLIENT': 'claude'}}}}       # Nov 29: the owner chose full control (glia_submit etc.)
    with open(os.path.join(RUN, 'mcp-bigbrain.json'), 'w', encoding='utf-8', newline='') as f: json.dump(mcp, f, indent=1)
    cmd = [EXE, '-m', MODEL, '--device', 'CUDA0', '-ngl', '99', '--n-cpu-moe', CPU_MOE, '-c', CTX, '-t', '20',
           '--host', '127.0.0.1', '--port', str(PORT), '--jinja', '--metrics', '--alias', 'gpt-oss-120b',
           '--mcp-servers-config', os.path.join(RUN, 'mcp-bigbrain.json'), '--webui-config-file', os.path.join(RUN, 'webui.json')]
    env = dict(os.environ); env.pop('CUDA_VISIBLE_DEVICES', None)
    with open(os.path.join(LOGS, 'bigbrain-120b.log'), 'w') as err, open(os.path.join(LOGS, 'bigbrain-120b.out.log'), 'w') as out:
        p = subprocess.Popen(cmd, stdout=out, stderr=err, env=env, cwd=RUN, creationflags=0x00000008 | 0x00000200 | NOWIN)
    say('Loading gpt-oss-120b on the P40 (pid %d). This takes 5-10 minutes...' % p.pid)
    for _ in range(240):
        if up():
            say('Ready: http://127.0.0.1:%d' % PORT); ui_start(); searx_start()
            if away_read().get('state') in ('off', 'unloaded', 'stopped'): away(state='on', why='')
            return 0
        if p.poll() is not None:
            say('It stopped while loading - see %s' % os.path.join(LOGS, 'bigbrain-120b.log')); stop(); return 1
        time.sleep(5)
    say('Still loading after 20 minutes - check %s' % os.path.join(LOGS, 'bigbrain-120b.log')); return 1


def stop(note=True, everything=False):
    """stops the 120B (and SearXNG); the sidebar page stays up so it can show the state and start it again (everything=True: it too)"""
    ps = pids()
    for pid in ps + searx_pids() + (ui_pids() if everything else []): subprocess.run(['taskkill', '/PID', str(pid), '/F'], capture_output=True, creationflags=NOWIN)
    if note: away(state='off', why='stopped', since=time.strftime('%H:%M'))
    if os.path.isfile(PAUSED):
        with open(PAUSED, encoding='utf-8', errors='replace') as f: mine = CHAT in f.read()
        if mine:
            with open(PAUSED, 'w', encoding='utf-8', newline='') as f: f.write('off - resumed %s by %s (Thoth stopped)\n' % (time.strftime('%Y-%m-%d %H:%M'), CHAT))
    callosum('release', CHAT)
    say('Thoth stopped (%d process%s). Queue resumed, P40 released.' % (len(ps), '' if len(ps) == 1 else 'es')); return 0


def status():
    say('running' if up() else ('loading' if pids() else 'stopped'), '- port %d' % PORT); return 0


def main(argv):
    cmd = (argv or ['status'])[0]
    if cmd == 'swap':
        import argparse
        ap = argparse.ArgumentParser(); ap.add_argument('--why', default='a job that needs the P40'); ap.add_argument('--wait', default='queue')
        ap.add_argument('--max', type=float, default=3.0); a = ap.parse_args(argv[1:])
        return swap(a.why, a.wait, a.max)
    if cmd == 'stop-all': return stop(everything=True)
    if cmd == 'stop-later':                                      # switch_brain to=small: let it finish writing its answer first
        time.sleep(5); quiet, end = 0, time.time() + 180
        while time.time() < end and quiet < 2:
            quiet = quiet + 1 if not busy() else 0
            time.sleep(3)
        return stop()
    if cmd == 'ui': ui_start(); return 0
    if cmd == 'ui-restart':                                      # Dec 1: page code changes (bigbrain_ui.py / .html) need the page process restarted
        for pid in ui_pids(): subprocess.run(['taskkill', '/PID', str(pid), '/F'], capture_output=True, creationflags=NOWIN)
        for _ in range(20):                                      # wait until it is really gone, or ui_start() thinks it is still up
            if not ui_pids(): break
            time.sleep(0.5)
        ui_start(); return 0
    return {'start': start, 'stop': stop, 'status': status}.get(cmd, status)()


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

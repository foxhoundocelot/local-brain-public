# popup_spy.py - Dec 8 2026 (task-visibility): the owner gets console windows popping up that steal his typing.
# Watches for new visible windows and writes each one, with the chain of programs that opened it, to Logs\popup-windows.txt.
# Read only. Started by Tools\Find-Popup-Windows.bat; runs 4 hours or until its window is closed.
import ctypes, ctypes.wintypes as W, time, subprocess, sys
u = ctypes.windll.user32
import os
dur = float(sys.argv[1]) if len(sys.argv) > 1 else 4 * 3600
outp = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'Logs', 'popup-windows.txt')
os.makedirs(os.path.dirname(outp), exist_ok=True)
print('Watching for windows that pop up (%d min). Each one is written to %s with the program that opened it.' % (dur / 60, outp))
def snap():
    res = {}
    @ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def cb(h, l):
        if u.IsWindowVisible(h):
            cls = ctypes.create_unicode_buffer(256); u.GetClassNameW(h, cls, 256)
            pid = W.DWORD(); u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            res[h] = (cls.value, pid.value)
        return True
    u.EnumWindows(cb, 0); return res
class _PE(ctypes.Structure):
    _fields_ = [('dwSize', W.DWORD), ('cntUsage', W.DWORD), ('th32ProcessID', W.DWORD), ('th32DefaultHeapID', ctypes.c_void_p),
                ('th32ModuleID', W.DWORD), ('cntThreads', W.DWORD), ('th32ParentProcessID', W.DWORD), ('pcPriClassBase', ctypes.c_long),
                ('dwFlags', W.DWORD), ('szExeFile', ctypes.c_wchar * 260)]
def fast_chain(pid):
    """names + parents at once (Toolhelp snapshot): short-lived windows are gone before the slower command-line query answers"""
    k = ctypes.windll.kernel32; h = k.CreateToolhelp32Snapshot(2, 0); by = {}
    e = _PE(); e.dwSize = ctypes.sizeof(_PE)
    ok = k.Process32FirstW(h, ctypes.byref(e))
    while ok:
        by[e.th32ProcessID] = (e.szExeFile, e.th32ParentProcessID); ok = k.Process32NextW(h, ctypes.byref(e))
    k.CloseHandle(h); out = []; c = pid
    for _ in range(8):
        if c not in by: out.append('(%s gone)' % c); break
        out.append('%s(%s)' % (by[c][0], c)); c = by[c][1]
    return ' <- '.join(out)
def tree(pid):
    ps = 'Get-CimInstance Win32_Process | Select ProcessId,ParentProcessId,Name,CommandLine | ConvertTo-Json -Compress'
    import json
    try: d = json.loads(subprocess.run(['powershell','-NoProfile','-Command',ps],capture_output=True,text=True,creationflags=0x08000000).stdout)
    except Exception: return '?'
    by = {p['ProcessId']: p for p in d}; out = []; c = pid
    for _ in range(6):
        p = by.get(c)
        if not p: break
        out.append('%s(%s): %s' % (p['Name'], c, (p['CommandLine'] or '')[:200])); c = p['ParentProcessId']
    return '\n    '.join(out)
base = snap(); end = time.time() + dur
with open(outp, 'a', encoding='utf-8') as f:
    f.write('spy start %s\n' % time.strftime('%H:%M:%S')); f.flush()
    while time.time() < end:
        s = snap()
        for h, (cls, pid) in s.items():
            if h not in base:
                base[h] = 1
                t = ctypes.create_unicode_buffer(512); u.GetWindowTextW(h, t, 512)
                print('%s new window: %s (pid %s)' % (time.strftime('%H:%M:%S'), cls, pid)); f.write('%s %s pid=%s title=%r\n    %s\n' % (time.strftime('%H:%M:%S'), cls, pid, t.value, 'chain: ' + fast_chain(pid) + '\n    ' + tree(pid))); f.flush()
        time.sleep(0.03)
    f.write('spy end\n')

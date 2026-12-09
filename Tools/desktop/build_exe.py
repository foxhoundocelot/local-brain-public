# build_exe.py - builds Local-Brain.exe from Tools\desktop\local_brain_app.py (Dec 4 2026, modular-core phase 5).
# Uses its own build venv (pywebview, pystray, Pillow, PyInstaller), never the panel's or ComfyUI's Python. Made once with:
#   python -m venv D:\Tools\lb-desktop\venv
#   D:\Tools\lb-desktop\venv\Scripts\python -m pip install pywebview pystray pillow pyinstaller
#   python build_exe.py [--venv D:\Tools\lb-desktop\venv] [--out D:\Tools\lb-desktop\dist]
# The exe lands in <out>\Local-Brain.exe. The installer (Local-Brain-Setup) copies it into the Local-Brain folder.
import os, sys, subprocess, shutil
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..'))
def opt(n, d): return sys.argv[sys.argv.index(n) + 1] if n in sys.argv and sys.argv.index(n) + 1 < len(sys.argv) else d
VENV = opt('--venv', r'D:\Tools\lb-desktop\venv')
OUT = opt('--out', os.path.join(os.path.dirname(VENV.rstrip('\\/')), 'dist'))
WORK = os.path.join(os.path.dirname(VENV.rstrip('\\/')), 'build')
PY = os.path.join(VENV, 'Scripts', 'python.exe')
if not os.path.isfile(PY): sys.exit('No build venv at %s (see the top of this file for the two lines that make it).' % VENV)
ICO = os.path.join(REPO, 'Panel', 'panel.ico')
cmd = [PY, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onefile', '--noconsole', '--name', 'Local-Brain',
       '--distpath', OUT, '--workpath', WORK, '--specpath', WORK, '--hidden-import', 'pystray._win32', '--collect-submodules', 'webview']
if os.path.isfile(ICO): cmd += ['--icon', ICO]
cmd.append(os.path.join(HERE, 'local_brain_app.py'))
print('building Local-Brain.exe ...'); r = subprocess.run(cmd)
exe = os.path.join(OUT, 'Local-Brain.exe')
if r.returncode or not os.path.isfile(exe): sys.exit('build failed (PyInstaller code %s)' % r.returncode)
print('built: %s (%.1f MB)' % (exe, os.path.getsize(exe) / 1048576))

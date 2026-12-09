# Compile check for the phone app (no signing, no APK): aapt2 compile+link for R.java, then javac against android-35.
# Run: python Tools\tests\security-nov26\t_android_compile.py   (needs C:\Android\Sdk and a JDK 17)
import os, sys, subprocess, tempfile, glob
SRC = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'Android', 'src'))
SDK = os.environ.get('ANDROID_SDK', r'C:\Android\Sdk')
BT = sorted(glob.glob(os.path.join(SDK, 'build-tools', '*')))[-1]
JAR = sorted(glob.glob(os.path.join(SDK, 'platforms', 'android-*', 'android.jar')))[-1]
out = tempfile.mkdtemp(prefix='lbapk_')
def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode: print(r.stdout[-3000:], r.stderr[-3000:]); print('FAIL', cmd[0]); sys.exit(1)
    return r
os.makedirs(os.path.join(out, 'gen')); os.makedirs(os.path.join(out, 'cls'))
run([os.path.join(BT, 'aapt2'), 'compile', '--dir', os.path.join(SRC, 'res'), '-o', os.path.join(out, 'res.zip')])
run([os.path.join(BT, 'aapt2'), 'link', '-o', os.path.join(out, 'base.apk'), '-I', JAR, '--manifest', os.path.join(SRC, 'AndroidManifest.xml'),
     '-A', os.path.join(SRC, 'assets'), '--java', os.path.join(out, 'gen'), '--min-sdk-version', '28', '--target-sdk-version', '34', os.path.join(out, 'res.zip')])
srcs = glob.glob(os.path.join(SRC, 'java', '**', '*.java'), recursive=True) + glob.glob(os.path.join(out, 'gen', '**', '*.java'), recursive=True)
r = run(['javac', '-source', '8', '-target', '8', '-Xlint:-options', '-encoding', 'UTF-8', '-cp', JAR, '-d', os.path.join(out, 'cls')] + srcs)
print('PASS phone app compiles (%d files, %s, %s)' % (len(srcs), os.path.basename(BT), os.path.basename(os.path.dirname(JAR))))

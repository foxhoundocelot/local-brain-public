# Phone app checks that run on the PC (no phone): build.sh never puts the keystore password on a command line (A64);
# PhoneModel logic run on the JVM against the android.jar stubs: stop() does not wait for a model load (A56), checksum header
# parsing + file SHA-256 (A63), busy counter (A61); source checks for A55 / A59 / A60 / A61.
# Run: python Tools\tests\security-nov26\t_android_logic.py
import os, sys, re, glob, hashlib, subprocess, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.normpath(os.path.join(HERE, '..', '..', '..', 'Android', 'src'))
JD = os.path.join(SRC, 'java', 'com', 'exampleuser', 'localbrain')
SDK = os.environ.get('ANDROID_SDK', r'C:\Android\Sdk')
JAR = sorted(glob.glob(os.path.join(SDK, 'platforms', 'android-*', 'android.jar')))[-1]
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
rd = lambda f: open(os.path.join(JD, f), encoding='utf-8').read()

# --- A64: build.sh
b = open(os.path.join(SRC, 'build.sh'), encoding='utf-8').read()
ok('A64: no pass:<password> on the apksigner line', 'pass:' not in b)
ok('A64: apksigner gets file: or env:', '--ks-pass "$KSPASS"' in b and 'KSPASS="file:$KPF"' in b and 'KSPASS="env:KEYPASS"' in b)
r = subprocess.run(['bash', '-n', os.path.join(SRC, 'build.sh')], capture_output=True, text=True)
ok('A64: build.sh parses (bash -n)', r.returncode == 0, r.stderr[-300:])
# run only the password-choice lines with a fake password file and check the password never shows in what would be run
m = re.search(r'(if \[ -n "\$\{KEYPASS:-\}" \]; then.*?\nfi)', b, re.S)
tmp = tempfile.mkdtemp(prefix='lbks_'); pf = os.path.join(tmp, 'pw.txt'); open(pf, 'w').write('S3cretTestPw\n')
snip = 'set -eu\n' + m.group(1) + '\necho "$KSPASS"\n'
env = dict(os.environ); env.pop('KEYPASS', None); env['KEYPASS_FILE'] = pf.replace('\\', '/')
out = subprocess.run(['bash', '-c', snip], capture_output=True, text=True, env=env).stdout.strip()
ok('A64: password file -> file:<path>, no password in the argument', out.startswith('file:') and 'S3cret' not in out, out)
env['KEYPASS'] = 'S3cretTestPw'
out = subprocess.run(['bash', '-c', snip], capture_output=True, text=True, env=env).stdout.strip()
ok('A64: old KEYPASS variable -> env:KEYPASS (not inlined)', out == 'env:KEYPASS', out)
env.pop('KEYPASS'); env['KEYPASS_FILE'] = os.path.join(tmp, 'missing.txt').replace('\\', '/')
r = subprocess.run(['bash', '-c', snip], capture_output=True, text=True, env=env)
ok('A64: missing password file stops the build', r.returncode != 0 and 'S3cret' not in r.stderr)

# --- source checks
ma = rd('MainActivity.java')
ok('A55: one prompt at a time + own latch', 'synchronized (this.authLock)' in ma and 'final AuthWait w = new AuthWait();' in ma and 'authLatch' not in ma)
ok('A55: one session setup at a time', 'synchronized (this.sessionLock)' in ma)
ok('A59: receiver protected by a signature permission below Android 13', '".INSTALL_STATUS", null)' in ma)
man = open(os.path.join(SRC, 'AndroidManifest.xml'), encoding='utf-8').read()
ok('A59: manifest declares the signature permission', 'INSTALL_STATUS" android:protectionLevel="signature"' in man and 'uses-permission android:name="com.exampleuser.localbrain.INSTALL_STATUS"' in man)
ok('A59: session id checked, system app only, unregistered', 'sid != MainActivity.this.installSession' in ma and 'fromSystemApp(intent2)' in ma and 'unregisterReceiver(this.installRx)' in ma)
ok('A60: no empty finally blocks, abandon() on failure', not re.search(r'finally\s*\{\s*\}', ma) and 'openSession.abandon()' in ma)
ok('A61: pmStop leaves a lent model alone', 'if (LendService.active && PhoneModel.onLan()) {\n                return;' in ma)
ok('A61: lend loop waits while chat is busy', 'PhoneModel.busy() > 0' in rd('LendService.java'))

# --- PhoneModel on the JVM (android.jar stubs; only plain-Java paths are called)
out = tempfile.mkdtemp(prefix='lbpm_')
test = r'''
import com.exampleuser.localbrain.*;
public class PmTest {
  public static void main(String[] a) throws Exception {
    System.out.println("sha1=" + PmBridge.sha("\"" + "ab".repeat(32) + "\""));
    System.out.println("sha2=" + PmBridge.sha("W/\"" + "AB".repeat(32) + "\""));
    System.out.println("sha3=[" + PmBridge.sha("\"1234\"") + "]");
    System.out.println("sha4=[" + PmBridge.sha(null) + "]");
    System.out.println("file=" + PmBridge.file(a[0]));
    // A56: hold the START lock (as a 2-minute model load would) and time stop()
    final Object START = PmBridge.startLock();
    Thread t = new Thread(() -> { synchronized (START) { try { Thread.sleep(3000); } catch (Exception e) {} } });
    t.start(); Thread.sleep(200);
    int g0 = PmBridge.gen();
    long t0 = System.nanoTime(); PhoneModelAccess.stop(); long ms = (System.nanoTime() - t0) / 1000000;
    System.out.println("stopms=" + ms + " genup=" + (PmBridge.gen() > g0));
    System.out.println("busy=" + PhoneModelAccess.busy());
    t.join();
  }
}
'''
bridge = r'''
package com.exampleuser.localbrain;
public class PmBridge {
  public static String sha(String s) { return PhoneModel.shaOrEmpty(s); }
  public static String file(String p) throws Exception { return PhoneModel.sha256File(new java.io.File(p)); }
  public static Object startLock() throws Exception { java.lang.reflect.Field f = PhoneModel.class.getDeclaredField("START"); f.setAccessible(true); return f.get(null); }
  public static int gen() throws Exception { java.lang.reflect.Field f = PhoneModel.class.getDeclaredField("gen"); f.setAccessible(true); return f.getInt(null); }
}
'''
acc = r'''
package com.exampleuser.localbrain;
public class PhoneModelAccess { public static void stop() { PhoneModel.stop(); } public static int busy() { return PhoneModel.busy(); } }
'''
os.makedirs(os.path.join(out, 'src', 'com', 'exampleuser', 'localbrain'))
open(os.path.join(out, 'src', 'PmTest.java'), 'w').write(test)
open(os.path.join(out, 'src', 'com', 'exampleuser', 'localbrain', 'PmBridge.java'), 'w').write(bridge)
open(os.path.join(out, 'src', 'com', 'exampleuser', 'localbrain', 'PhoneModelAccess.java'), 'w').write(acc)
cls = os.path.join(out, 'cls'); os.makedirs(cls)
srcs = [os.path.join(JD, 'PhoneModel.java'), os.path.join(out, 'src', 'PmTest.java'),
        os.path.join(out, 'src', 'com', 'exampleuser', 'localbrain', 'PmBridge.java'),
        os.path.join(out, 'src', 'com', 'exampleuser', 'localbrain', 'PhoneModelAccess.java')]
r = subprocess.run(['javac', '-encoding', 'UTF-8', '-nowarn', '-cp', JAR, '-d', cls] + srcs, capture_output=True, text=True)
ok('JVM test compiles', r.returncode == 0, r.stderr[-800:])
data = os.path.join(out, 'blob.bin'); blob = os.urandom(3 * 1048576 + 17); open(data, 'wb').write(blob)
r = subprocess.run(['java', '-cp', cls + os.pathsep + JAR, 'PmTest', data], capture_output=True, text=True, timeout=60)
o = r.stdout; print(o.strip()) if r.returncode else None
ok('A63: quoted sha256 etag accepted', 'sha1=' + 'ab' * 32 in o, r.stderr[-500:])
ok('A63: weak / upper-case etag accepted', 'sha2=' + 'ab' * 32 in o)
ok('A63: a non-sha etag gives "" (no check, no false alarm)', 'sha3=[]' in o and 'sha4=[]' in o)
ok('A63: file SHA-256 matches Python', 'file=' + hashlib.sha256(blob).hexdigest() in o)
m = re.search(r'stopms=(\d+) genup=(\w+)', o)
ok('A56: stop() returns at once while a load holds START', m and int(m.group(1)) < 500 and m.group(2) == 'true', m and m.group(0))
ok('A61: busy counter starts at 0', 'busy=0' in o)
print('%d/%d passed' % (sum(R), len(R))); sys.exit(0 if all(R) else 1)

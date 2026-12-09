# build_apk.py - Dec 4. --lite (Dec 6): no native libraries, for status panels / 32-bit Android (Local-Brain-<ver>-lite.apk). The same steps as build.sh, for Windows without bash / zip.exe (Python's zipfile does the zip steps).
# Builds the phone app from this folder into <out>\Local-Brain-<version>.apk, signs it with the release key BY PATH (the keystore and
# its password file are passed to apksigner; this script never opens, prints or copies them), verifies it, and checks the signing
# certificate is the same as the app already on the phones (--same-as), so it updates in place.
#   python build_apk.py --ks C:\LocalAI\Keys\localbrain-release.p12 --kspass-file C:\LocalAI\Keys\keypass.txt --out C:\LocalAI\Android
#                       [--same-as C:\LocalAI\Android\Local-Brain.apk] [--bt <build-tools dir>] [--jar <android.jar>]
import argparse, glob, os, re, shutil, subprocess, sys, tempfile, zipfile
HERE = os.path.dirname(os.path.abspath(__file__))
def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode: sys.exit('STOPPED: %s failed:\n%s%s' % (os.path.basename(cmd[0]), r.stdout[-2000:], r.stderr[-2000:]))
    return r.stdout
def newest(pattern):
    c = sorted(glob.glob(pattern)); return c[-1] if c else ''
def cert(bt, apk):
    out = run([os.path.join(bt, 'apksigner.bat'), 'verify', '--print-certs', apk])
    m = re.search(r'certificate SHA-256 digest: ([0-9a-f]+)', out); return m.group(1) if m else ''
def main():
    a = argparse.ArgumentParser()
    a.add_argument('--ks', required=True); a.add_argument('--kspass-file', required=True); a.add_argument('--out', required=True)
    a.add_argument('--same-as', default=''); a.add_argument('--lite', action='store_true', help='no phone-AI libraries: installs on 32-bit Android too (status panels)'); a.add_argument('--bt', default=newest(r'C:\Android\Sdk\build-tools\*'))
    a.add_argument('--jar', default=newest(r'C:\Android\Sdk\platforms\android-*') + r'\android.jar')
    o = a.parse_args()
    for what, p in (('build-tools', o.bt), ('android.jar', o.jar), ('keystore', o.ks), ('password file', o.kspass_file)):
        if not p or not os.path.exists(p): sys.exit('STOPPED: no %s at %s' % (what, p or '(none found)'))
    libs = os.path.join(HERE, 'lib', 'arm64-v8a')
    if not o.lite and (not os.path.isdir(libs) or not os.listdir(libs)): sys.exit('STOPPED: no native libraries in %s (they are not in git: build from C:\LocalAI\Android\src)' % libs)
    man = open(os.path.join(HERE, 'AndroidManifest.xml'), encoding='utf-8').read()
    ver = re.search(r'android:versionName="([^"]+)"', man).group(1); code = re.search(r'android:versionCode="(\d+)"', man).group(1)
    final = os.path.join(o.out, 'Local-Brain-%s%s.apk' % (ver, '-lite' if o.lite else ''))
    w = tempfile.mkdtemp(prefix='lb_apk_'); bt = o.bt
    try:
        for d in ('res', 'gen', 'classes', 'dex'): os.makedirs(os.path.join(w, d))
        run([os.path.join(bt, 'aapt2.exe'), 'compile', '--dir', os.path.join(HERE, 'res'), '-o', os.path.join(w, 'res', 'res.zip')])
        run([os.path.join(bt, 'aapt2.exe'), 'link', '-o', os.path.join(w, 'base.apk'), '-I', o.jar, '--manifest', os.path.join(HERE, 'AndroidManifest.xml'),
             '-A', os.path.join(HERE, 'assets'), '--java', os.path.join(w, 'gen'), '--min-sdk-version', '28', '--target-sdk-version', '34',
             os.path.join(w, 'res', 'res.zip')])
        srcs = [os.path.join(b, f) for root in (os.path.join(HERE, 'java'), os.path.join(w, 'gen')) for b, _, fs in os.walk(root) for f in fs if f.endswith('.java')]
        run(['javac', '-source', '8', '-target', '8', '-Xlint:-options', '-nowarn', '-encoding', 'UTF-8', '-cp', o.jar, '-d', os.path.join(w, 'classes')] + srcs)
        cls = [os.path.join(b, f) for b, _, fs in os.walk(os.path.join(w, 'classes')) for f in fs if f.endswith('.class')]
        run([os.path.join(bt, 'd8.bat'), '--release', '--min-api', '28', '--lib', o.jar, '--output', os.path.join(w, 'dex')] + cls)
        un = os.path.join(w, 'unsigned.apk'); shutil.copy(os.path.join(w, 'base.apk'), un)
        with zipfile.ZipFile(un, 'a', zipfile.ZIP_DEFLATED) as z:
            z.write(os.path.join(w, 'dex', 'classes.dex'), 'classes.dex')
            libroot = os.path.join(HERE, 'lib')
            for b, _, fs in ([] if o.lite else os.walk(os.path.join(libroot, 'arm64-v8a'))):
                for f in fs: z.write(os.path.join(b, f), 'lib/' + os.path.relpath(os.path.join(b, f), libroot).replace('\\', '/'))
        al = os.path.join(w, 'aligned.apk')
        run([os.path.join(bt, 'zipalign.exe'), '-f', '-p', '4', un, al])
        signed = os.path.join(w, 'signed.apk')
        run([os.path.join(bt, 'apksigner.bat'), 'sign', '--ks', o.ks, '--ks-type', 'PKCS12', '--ks-pass', 'file:' + o.kspass_file, '--out', signed, al])
        new_cert = cert(bt, signed)
        if o.same_as:
            old = cert(bt, o.same_as)
            if new_cert != old: sys.exit('STOPPED: the new app is signed with a DIFFERENT key than %s (%s vs %s): phones could not update. Nothing kept.' % (o.same_as, new_cert[:16], old[:16]))
        badge = run([os.path.join(bt, 'aapt2.exe'), 'dump', 'badging', signed]).splitlines()[0]
        shutil.copy(signed, final)
        print('built %s (%d bytes)\n  %s\n  signing certificate %s...%s%s' % (final, os.path.getsize(final), badge, new_cert[:8], new_cert[-6:],
              ' = the app on the phones (updates in place)' if o.same_as else ''))
    finally: shutil.rmtree(w, ignore_errors=True)
if __name__ == '__main__': main()

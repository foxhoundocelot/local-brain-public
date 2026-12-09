# Local-Brain for Android: source

Rebuilt on 2026-11-16 from the 2.6.0 app (the original source and signing key were lost). Version 2.7.0 onwards is signed
with a NEW key, so a phone with 2.6.0 or older has to uninstall once and pair again.

- `assets/app.html` - the whole app screen (chat, cluster, queue, assets, settings). Most changes happen here.
- `java/` - the Android side: secure phone key (Keystore), encrypted link to the hub (Lb2.java), the phone's own AI (PhoneModel.java),
  lend-the-phone service (LendService.java). PhoneModel's download method and a few spots were rewritten by hand where the
  decompiler could not recover them.
- `lib/arm64-v8a/` - llama.cpp built for Android (not in git: too big; copy it from a built APK if it is missing).

## Build

`build.sh` (no Gradle). Needs a JDK (17+), Android build-tools 36 and platform android-34:

    ANDROID_BT=<build-tools/36> ANDROID_JAR=<platforms/android-34/android.jar> \
    KEYSTORE=C:/LocalAI/Keys/localbrain-release.p12 ./build.sh

The password is read by apksigner straight from `C:\LocalAI\Keys\keypass.txt` (`--ks-pass file:...`; another file:
`KEYPASS_FILE=<path>`). Don't type the password on the command line: it lands in the shell history and the process list.

Then copy `Local-Brain.apk` to `C:\LocalAI\Android\` and raise `code`/`name` in `C:\LocalAI\Android\app.json`: phones get it over Wi-Fi.

**The signing key is in `C:\LocalAI\Keys\`, never in this folder or in git. Back it up (USB stick / offsite).
Every update must be signed with that same key.**

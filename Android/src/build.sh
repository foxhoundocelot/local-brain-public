#!/bin/bash
# Builds Local-Brain.apk from this folder with the Android SDK command-line tools (no Gradle).
# Needs: JDK 17+, Android build-tools 34 and platform android-34.
#   ANDROID_BT=<build-tools dir>  ANDROID_JAR=<platforms/android-34/android.jar>
#   KEYSTORE=<path to localbrain-release.p12>   (the key is NOT kept in this folder)
#   KEYPASS_FILE=<file whose first line is the keystore password>   (default C:/LocalAI/Keys/keypass.txt)
# audit A64 (Nov 26): the password is handed to apksigner as file:<path>, so it never appears on a command line, in the
# process list or in shell history. The old KEYPASS=<password> variable still works, but is read as env:KEYPASS (not inlined).
# This script never prints, copies or reads the password itself.
set -euo pipefail
cd "$(dirname "$0")"
BT=${ANDROID_BT:?set ANDROID_BT}; JAR=${ANDROID_JAR:?set ANDROID_JAR}
KS=${KEYSTORE:?set KEYSTORE}
if [ -n "${KEYPASS:-}" ]; then
  KSPASS="env:KEYPASS"
else
  KPF=${KEYPASS_FILE:-C:/LocalAI/Keys/keypass.txt}
  [ -f "$KPF" ] || { echo "no password file at KEYPASS_FILE ($KPF)" >&2; exit 1; }
  KSPASS="file:$KPF"
fi
rm -rf out && mkdir -p out/res out/gen out/classes out/dex out/apk
"$BT/aapt2" compile --dir res -o out/res/res.zip
"$BT/aapt2" link -o out/base.apk -I "$JAR" --manifest AndroidManifest.xml -A assets \
  --java out/gen --min-sdk-version 28 --target-sdk-version 34 out/res/res.zip
javac -source 8 -target 8 -Xlint:-options -nowarn -encoding UTF-8 -cp "$JAR" -d out/classes $(find java out/gen -name '*.java')
"$BT/d8" --release --min-api 28 --lib "$JAR" --output out/dex $(find out/classes -name '*.class')
cp out/base.apk out/unsigned.apk
( cd out/dex && zip -q -j ../unsigned.apk classes.dex )
mkdir -p out/apk/lib && cp -r lib/arm64-v8a out/apk/lib/
( cd out/apk && zip -q -r ../unsigned.apk lib )
"$BT/zipalign" -f -p 4 out/unsigned.apk out/aligned.apk
"$BT/apksigner" sign --ks "$KS" --ks-type PKCS12 --ks-pass "$KSPASS" --out Local-Brain.apk out/aligned.apk
"$BT/apksigner" verify --print-certs Local-Brain.apk | head -3
echo "built Local-Brain.apk"

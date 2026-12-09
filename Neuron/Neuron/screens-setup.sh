#!/usr/bin/env bash
# screens-setup.sh - one-time Local-Brain Screens setup on a LINUX Neuron (Dec 9 2026; Chromebox / Mint / Ubuntu 24.04).
# Run it from this folder:  bash screens-setup.sh        (asks for your password once, for apt and the firewall)
#   1. finds the hub's addresses (hub.json)  2. installs Sunshine (.deb from its GitHub release, version in screens-pins.json,
#   checked against its SHA-256)  3. Sunshine's web page for this PC only, no UPnP, a new random login for Neuron
#   4. ufw: Sunshine's ports open to the hub ONLY  5. logs/screens-credential.json (only this user can read it)
# NOT TESTED on a real Linux PC yet (Dec 9): first run on the Chromebox should be watched.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; LOGS="$HERE/logs"; mkdir -p "$LOGS"
say() { echo "$*"; echo "$*" >> "$LOGS/screens-setup.txt"; }
: > "$LOGS/screens-setup.txt"
if [ "${1:-}" = "remove" ]; then
  sudo ufw status numbered | grep 'Local-Brain Screens' | awk -F'[][]' '{print $2}' | sort -rn | while read -r n; do yes | sudo ufw delete "$n"; done || true
  rm -f "$LOGS/screens-credential.json" "$LOGS/screens-setup.json"; say "Screens taken off this PC (Sunshine stays installed)."; exit 0
fi
HUB=$(python3 - "$HERE" <<'PY'
import json, socket, sys, ipaddress, os
names = []
try: names += json.load(open(os.path.join(sys.argv[1], 'hub.json'))).get('names') or []
except Exception: pass
out = []
for n in names:
    try:
        for a in {x[4][0] for x in socket.getaddrinfo(n, None, socket.AF_INET)}:
            ip = ipaddress.ip_address(a)
            if ip.is_private or ip in ipaddress.ip_network('100.64.0.0/10'): out.append(a)
    except Exception: pass
print(' '.join(sorted(set(out))))
PY
)
[ -n "$HUB" ] || { say "STOPPED: could not find the hub's address (is this Neuron linked?)"; exit 1; }
say "1. Hub address(es): $HUB"
if ! command -v sunshine >/dev/null; then
  read -r REPO TAG ASSET SHA < <(python3 -c "import json,sys;p=json.load(open('$HERE/screens-pins.json'))['sunshine'];print(p['repo'],p['tag'],p['linux_asset'],p.get('linux_sha256') or '-')")
  . /etc/os-release
  say "2. Getting Sunshine $TAG for $ID $VERSION_ID..."
  URL_AND_DIGEST=$(curl -fsSL -H 'User-Agent: Local-Brain-Screens' "https://api.github.com/repos/$REPO/releases/tags/$TAG" | python3 -c "
import json,re,sys; r=json.load(sys.stdin); want=re.compile(sys.argv[1].replace('{VERSION_ID}', sys.argv[2]))
a=[x for x in r['assets'] if want.search(x['name'])]
print(a[0]['browser_download_url'], (a[0].get('digest') or '-').replace('sha256:','')) if a else print('- -')" "$ASSET" "$VERSION_ID")
  read -r URL DIGEST <<< "$URL_AND_DIGEST"
  [ "$URL" != "-" ] || { say "STOPPED: no Sunshine package for $ID $VERSION_ID in $TAG"; exit 1; }
  WANT="$SHA"; [ "$WANT" != "-" ] || WANT="$DIGEST"
  [ "$WANT" != "-" ] || { say "STOPPED: no SHA-256 to check the download against"; exit 1; }
  TMP=$(mktemp -d); curl -fsSL -o "$TMP/sunshine.deb" "$URL"
  GOT=$(sha256sum "$TMP/sunshine.deb" | cut -d' ' -f1)
  [ "$GOT" = "$WANT" ] || { rm -rf "$TMP"; say "STOPPED: download does not match its SHA-256 ($GOT)"; exit 1; }
  say "   Checked: SHA-256 $GOT"
  sudo apt-get install -y "$TMP/sunshine.deb"; rm -rf "$TMP"
else say "2. Sunshine is already installed"; fi
CONF="$HOME/.config/sunshine/sunshine.conf"; mkdir -p "$(dirname "$CONF")"; touch "$CONF"
sed -i -E '/^(origin_web_ui_allowed|upnp|address_family|lan_encryption_mode)\s*=/d' "$CONF"
printf 'origin_web_ui_allowed = pc\nupnp = disabled\naddress_family = ipv4\nlan_encryption_mode = 1\n' >> "$CONF"
PASS=$(head -c 24 /dev/urandom | base64 | tr '+/=' 'xxx')
systemctl --user stop sunshine 2>/dev/null || pkill -x sunshine || true
sunshine --creds lbneuron "$PASS" >/dev/null 2>&1 || true
umask 077; printf '{"user": "lbneuron", "pass": "%s"}\n' "$PASS" > "$LOGS/screens-credential.json"
systemctl --user enable --now sunshine 2>/dev/null || (nohup sunshine >/dev/null 2>&1 &)
say "3. Sunshine locked down (web page for this PC only, no UPnP, new login for Neuron)"
SUNPORTS='47984|47989|47990|48010|4799[89]|4800[0-9]'
if command -v ufw >/dev/null; then
  # 1. take away EVERY existing rule that opens a Sunshine port (an older "allow 47989" from anywhere, the package's own
  #    rules...), highest number first so the numbers don't shift (Codex review 1)
  for n in $(sudo ufw status numbered 2>/dev/null | grep -E "($SUNPORTS)" | sed -nE 's/^\[ *([0-9]+)\].*/\1/p' | sort -rn); do
    sudo ufw --force delete "$n" >/dev/null
  done
  # 2. if ufw was off, keep what already worked: the hub may reach this PC, and SSH stays open if it is running
  if ! sudo ufw status | grep -q '^Status: active'; then
    for ip in $HUB; do sudo ufw allow from "$ip" comment 'Local-Brain hub' >/dev/null; done
    if ss -ltn 2>/dev/null | grep -qE ':22\s'; then sudo ufw allow OpenSSH >/dev/null 2>&1 || sudo ufw allow 22/tcp >/dev/null; fi
  fi
  for ip in $HUB; do
    sudo ufw allow from "$ip" proto tcp to any port 47984,47989,47990,48010 comment 'Local-Brain Screens' >/dev/null
    sudo ufw allow from "$ip" proto udp to any port 47998:48010 comment 'Local-Brain Screens' >/dev/null
  done
  sudo ufw default deny incoming >/dev/null
  sudo ufw --force enable >/dev/null
  # 3. check what is really in force before saying "locked": ufw on, incoming denied by default, and every rule that
  #    touches a Sunshine port comes from a hub address (the hub-wide allow from step 2 counts too)
  ST=$(sudo ufw status verbose 2>/dev/null); FW=locked
  echo "$ST" | grep -q '^Status: active' || FW=open
  echo "$ST" | grep -qE '^Default: deny \(incoming\)' || FW=open
  #    A rule counts when it names a Sunshine port, or names no port at all ("Anywhere" in the To column: that opens every
  #    port, also to a whole subnet like 192.168.1.0/24); its From must then be exactly one of the hub's addresses
  #    (Codex re-check 1)
  while read -r line; do
    from=$(echo "$line" | sed -E 's/ +#.*$//' | awk '{print $NF}')
    ok=0; for ip in $HUB; do [ "$from" = "$ip" ] && ok=1; done
    [ $ok = 1 ] || FW=open
  done < <(echo "$ST" | grep -E 'ALLOW' | grep -E "($SUNPORTS)|^Anywhere( \(v6\))? +ALLOW")
  if [ "$FW" = locked ]; then say "4. ufw: Sunshine answers only $HUB (checked)"
  else say "4. WARNING: ufw still lets other addresses reach Sunshine. Run 'sudo ufw status numbered', remove the extra rules, then run this again."; fi
else FW=unknown; say "4. No ufw here: install it (sudo apt install ufw) and run this again to lock Sunshine to the hub."; fi
printf '{"firewall": "%s", "hub": "%s"}\n' "$FW" "$HUB" > "$LOGS/screens-setup.json"
say "Done. In about a minute this PC shows \"Ready to connect\" on Local-Brain's Screens tab."

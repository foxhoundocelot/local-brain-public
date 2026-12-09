# Local-Brain for Android (2.7.0)

`Local-Brain.apk` - install it on the phone (allow "install unknown apps" for your file manager once). Android 9 or newer.

**2.7.0 is signed with a new key.** A phone with 2.6.0 or older: uninstall the old app first, install this one, then pair again
(hub: Neurons > Phone app). After that, updates come over Wi-Fi as before.

**Setup:** on the hub, Neurons > Phone app > **Set up phone access**. It walks you through every step (firewall, Tailscale,
adding a phone with a QR code, the outside test). The app has its own walk-through on first start (Settings > Run setup again).

**Security:** the phone makes its own key inside its security chip (Android Keystore); it never leaves the phone and only
signs after your fingerprint or PIN (5 minutes). The hub keeps only the public half and its own key is pinned in the app.
Each session: signed handshake + fresh ECDH keys, then ChaCha20-Poly1305 with a counter (no replays). Revoke a phone on the
Neurons page and it is cut off at once.

**Away from home:** Tailscale (free, set up by the hub's walk-through). Or a router port forward of TCP 8193 with
"Away from home: from the whole internet" (works, but Tailscale is safer).

**Source and building:** `src\` (see `src\README.md`). The signing key lives in `C:\LocalAI\Keys\`, never in this folder: back it up.

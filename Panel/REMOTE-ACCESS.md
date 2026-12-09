# Local-Brain from anywhere (Tailscale only) - Nov 25

Full panel on the phone away from home, and a Neuron on a PC off-site. **Tailscale only + owner PIN. Never the open internet.**
Branch: `tailscale-remote` (from `audit-nov22`). Nothing is live until Owner merges and restarts Local-Brain (cluster idle).

## What Owner does (in this order)

1. **Merge** the branch `tailscale-remote` into `audit-nov22` (fast-forward, same as the other merges).
2. **Paste the Tailscale access rules** (below) at https://login.tailscale.com/admin/acls/file: select everything, paste, Save.
3. On the Dell, double-click **`C:\LocalAI\Tools\Phone-Full-Panel-On.bat`** (says Yes to the Windows admin prompt).
   It adds the firewall rules (8190 + 8191, Tailscale addresses only) and switches the setting on.
4. **Restart Local-Brain when the cluster is idle.** `Logs\panel\panel.log` then says
   `serving http://127.0.0.1:8190 (also Tailscale devices, with the PIN)`.
5. Test from the phone (test plan below).
6. Off-site Neuron: on that PC run `Neuron-Setup.bat` as usual and answer **Y** to "Is this PC AWAY from home?"
   (or double-click `Neuron-Tailscale.bat` on a PC that already has Neuron). Sign in to Tailscale with the **same account**.

## Tailscale access rules (paste over everything)

```json
{
  "hosts": {
    "local-brain-hub": "100.64.0.10"
  },
  "acls": [
    {
      "action": "accept",
      "src": [
        "autogroup:member"
      ],
      "dst": [
        "local-brain-hub:8190,8191,8193"
      ]
    },
    {
      "action": "accept",
      "src": [
        "local-brain-hub"
      ],
      "dst": [
        "*:1234,8080,8188"
      ]
    }
  ]
}
```

- Rule 1: your own devices (phones, laptops, Neuron PCs on your account) reach the Dell's panel (8190, PIN), Neuron door (8191)
  and phone door (8193). Nothing else on the Dell.
- Rule 2: the Dell reaches the AI engines on your other PCs (LM Studio 1234, llama.cpp 8080, ComfyUI 8188). That is how it sends
  an off-site Neuron work.
- Everything else between your devices is blocked (same as the old phone-only rule). If you use Tailscale for other things
  (remote desktop, file sharing), add a rule for those or don't paste this.
- 100.64.0.10 is the Dell's Tailscale address (Tailscale admin > Machines shows it). If it ever changes, change that line.
- The Local-Brain phone walk-through (Tools page) shows the same rules with the live address.

## Test plan (phone)

1. Phone: Tailscale app **on** (connected), **Wi-Fi off**, mobile data on.
2. Browser: `http://hub-pc:8190` -> "Local-Brain sign in" page. Type the owner PIN -> the full panel.
   If the name does not open: `http://100.64.0.10:8190` (MagicDNS off or slow).
3. Open the Chat page, send a message; open the Neurons page. Both should work like on the Dell.
4. Should FAIL (that's correct): from a PC on the home Wi-Fi, `http://192.168.1.134:8190` -> no answer, or a "Refused" /
   "Only this PC and Tailscale devices" message. With Tailscale **off** on the phone and Wi-Fi off: no answer.
5. Wrong PIN 5 times -> locked out 15 minutes (from that phone only).
6. `Logs\panel\panel.log`: `LAN sign-in: 100.x.x.x signed in for 7 days` for the phone.

What still works only on the Dell itself: the Code tab and PC help actions (they check for 127.0.0.1 on purpose).

## Test plan (off-site Neuron)

1. On that PC: `Neuron-Tailscale.bat` ends with "Local-Brain answers at ..." and the firewall line.
2. Hub > Neurons page: the PC shows up with a 100.x address (accept it if asked). Its log says
   `found Local-Brain at ... over Tailscale`.
3. Send it a small chat job; the hub's log shows it sent work to the 100.x address.
4. If the Dell's Neurons page shows it but jobs fail: check rule 2 above is saved, and that the PC's engine answers
   (Neuron window shows "ready").

## How it works (for the next chat)

- `site.json` `panel.away = "tailscale"` (set by `POST /api/panel_away`, this PC only - the .bat calls it). Panel listens on
  0.0.0.0 when that or `lan` is on (`panel_bind_host()`, `95_remote_dispatch_main.py`).
- Gate (`90_web.py`): a caller is "tailnet" only when its address is in 100.64.0.0/10 **and** it came in on the Dell's own
  100.x address (`door_kind`), so a home-network PC can't fake it. Tailnet callers get the PIN sign-in; home network and internet
  stay refused unless `lan` is on. Host may be the PC name, its MagicDNS name, or the 100.x it came in on.
- `hub.json` (written into the Neuron package by the hub) now lists the PC name, then its Tailscale address and MagicDNS name;
  refreshed when Tailscale comes up (`walk_tick`). Neuron 2.11 reads up to 6 names (older ones read 4, which is enough).
- Firewall: hub `Local-Brain panel (Tailscale)` 8190 and `Local-Brain node door (Tailscale)` 8191, remote 100.64.0.0/10, any profile.
  Neuron `Neuron - Tailscale (Local-Brain)`: the profile's engine ports, remote 100.64.0.0/10, any profile.
- Tests: `python Tools\tests\remote-access\t_tailnet_gate.py` (47 checks, incl. real connections on the Dell's two addresses).
- Not done: IPv6 Tailscale addresses (the panel listens on IPv4 only; browsers fall back to IPv4). `Fix-Neuron-PC.bat` was not
  changed (its LM Studio rule is still home network only; `Neuron-Tailscale.bat` adds the Tailscale one).

## Someone else's PC (Nov 25, LocalBrain-Setup.exe)

- Don't share your Tailscale login. Invite the person (Tailscale admin > Users > Invite users). They sign in with their own
  account and become a "member" of your tailnet. With the rules above they reach the Dell's ports 8190 (panel, still needs your
  PIN), 8191 and 8193, and the Dell reaches their AI port 1234.
- Optional, tighter (only you get the panel and phone door; other members get only the Neuron door). Replace rule 1 with these
  two, Save (the admin page checks them), then test your phone again:

```json
    { "action": "accept", "src": ["autogroup:owner", "autogroup:admin"], "dst": ["local-brain-hub:8190,8191,8193"] },
    { "action": "accept", "src": ["autogroup:member"], "dst": ["local-brain-hub:8191"] },
```

- Untested here: the tighter rule (needs the Tailscale admin page) and a real invited user.
- The installer carries only public things: hub names (hub.json) and the hub's public key (hub_pub.json). Pairing code +
  Accept on the Neurons page decides who gets work. An accepted Neuron runs the hub's signed jobs, so only accept PCs you know.

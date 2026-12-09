# Brief: house runners - Neuron and phone app parts (Nov 30)

The hub part is built (branch `house-runners`, `Panel\parts\89zzzzzzz_house.py`, test `Tools\tests\house-runners\t_house_runners.py`).
This brief is for the chat that owns the Neuron (2.14+) and, later, the phone app build. Plan and Owner's answers:
`Panel\PLAN-house-runners.md`. Watching only: no restart button, no start door, no P40, no scripts toward the Dell.

## What the hub sends (every heartbeat reply to an accepted Neuron)

```json
"house": {
  "health": {"at": "2026-11-30 01:01", "hub": "DESKTOP-...",
             "services": {"panel": {"up": true, "since": "..."}, "comfy": {"up": true, "since": "..."},
                          "chat": {"up": true, "since": "..."}, "queue": {"up": true, "since": "...", "paused": false}},
             "disks": [{"d": "C", "free": 425.3, "total": 999.3}, {"d": "D", "free": 91.1, "total": 239.5}],
             "alarm_for": ["panel"], "quiet": "23:00-07:00"},
  "ack": ["2026-11-30 01:00"],
  "chores": {"ping": [{"pc": "DESKTOP-...", "ip": "192.168.1.x"}], "every_s": 300, "share": "\\\\PC\\Cluster"}
}
```
`health` goes to every accepted Neuron; `ack` and `chores` only to a house runner.

## Neuron (the Surface)  -  BUILT Nov 30 in Neuron 2.15 (branch `neuron-house`, test `Tools\tests\neuron-house\t_neuron_house.py`)

Turn on with `Neuron\Neuron\House-Runner-On.bat` on that PC (sets the ini line below; no restart). Built as described here.

- neuron.ini: `house_runner = no` (default), `watch_every_s = 60`, `watch_router = ` (blank = the default gateway).
- With `house_runner = yes`, send in every heartbeat `extra.watch`:
  `{"on": true, "every_s": 60, "outages": [...], "chores": {...}}`. With it off, send `{"on": false}` once (or nothing).
  The hub then gives this PC no chat / picture / Glia jobs (it can still be picked by name).
- Hub down = 3 missed heartbeats in a row WHILE the router answers. Router silent too = our own Wi-Fi, no alarm.
  Keep beating at the normal rate while it is down.
- Alarm only for the panel / Dell being down (`alarm_for`). One alarm per outage in the Neuron window plus a Windows toast,
  and an "it's back" notice. In quiet hours (`quiet`, default 23:00-07:00) the alarm waits and shows at 07:00 if it is still
  down, or as a morning summary if it came back.
- Outages: keep a list `{"from": "YYYY-MM-DD HH:MM", "to": "YYYY-MM-DD HH:MM", "what": "panel" | "dell", "note": ""}`
  ("dell" when ping to the Dell fails too, "panel" when the Dell answers ping but 8191 does not). Send it with the first
  heartbeat after the hub is back; drop each entry whose `from` comes back in `house.ack`. Keep it in a file so a reboot of
  the Surface does not lose it.
- Chores, every `chores.every_s` (300 s): ping each `chores.ping[].ip` (ICMP or TCP 8191 is fine), and read free space on
  `chores.share` (skip when empty). Send `extra.watch.chores = {"pings": [{"pc", "ok", "ms"}], "share_free_gb": n, "share_ok": bool}`.
  Stale Callosum holds stay with the hub (the board is on the Dell; no new door for it).
- Keep `extra` under 2000 characters (cap 20 outages, 20 pings).

## Phone app (Owner's own phone only, not the lent ones; build LAST with the other phone changes)

- Phone app page: a "Watch the hub" switch, checks only while charging (Owner's answer 3), notification channel
  "Local-Brain down" (Android 13+ asks for permission once).
- At home: the same as the Surface through the node door. Away: over Tailscale through the remote panel (PIN):
  `GET /api/x/house` is the health check (an answer = the panel is up; it also returns `health`).
- Report outages: `POST /api/x/house/report` with `{"name": "<phone name>", "watch": {"charging": true, "away": true,
  "outages": [ ... same shape ... ]}}`. Owner only (same PIN gate). The reply has `ack` (drop those) and `health`.
- Quiet hours the same as above; alarms only for the panel / Dell.

## Done means

Turn `house_runner = yes` on the Surface, stop the panel for 4 minutes on a day Owner says the cluster is idle: one toast
on the Surface (or one in the morning if in quiet hours), one "back" notice, one outage row on the House runners card and one
"House runner SURFACE saw the hub down from ... to ..." line in panel.log.

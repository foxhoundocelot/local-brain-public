# Cortex - spec (design by Fable, 12 Nov 2026; build by Opus)

Cortex is the Z440's app: the third part of the family. Local-Brain (Dell) is the hub, Neuron runs on the worker
PCs, Cortex runs on the Z440 (STORAGE-PC) and is the storage keeper. It is the Z440's ONLY app: it replaces
Neuron there and does a Neuron's job too.

Decided by Owner:
- Main focus: drive health, drive temperatures, space used / free, and usage %.
- "Other systems" = Magma, the asset library share (S:) and backups. Game servers live on another box: out of scope.
- Same design language as Local-Brain and Neuron (LCARS colours, top strip of boxes with graphs, same fonts, cards).

## 1. Shape: one codebase, not a second app

Cortex is Neuron plus a "head". No fork.
- Same `neuron.py`, same heartbeat, same node door, same self-updater. A fix to Neuron fixes Cortex.
- Everything Z440-only lives in one profile folder: `profiles\cortex-z440\` (profile.json, plugin.py, cortex.html,
  collector script). The updater already ships the whole profiles folder, so Cortex updates from the Dell too.
- `neuron.py` gains three small, generic features (any profile may use them; Cortex is the first):
  1. `"app": {"name": "CORTEX", "title": "Cortex", "icon": "cortex.ico"}` in profile.json: the window's brand box,
     title and Desktop shortcut use it. Default stays NEURON.
  2. Plug-in pages: profile.json `"pages": [{"id": "drives", "title": "Drives", "file": "cortex.html"}]`. The window
     gets a tab per page; the file is an HTML fragment + script served from the profile folder (this PC only).
  3. Plug-in data: `plugin.api(path, body)` answers `GET/POST /api/x/<path>` (127.0.0.1 only, like the rest).
     Plug-in strip boxes: `plugin.strip()` returns up to 4 boxes `{name, big, unit, lines[], series[], cls}` drawn
     in the top strip after the standard ones.
- Rule kept from the MSI lesson: the app runs as the NORMAL user, never as admin.

## 2. Drive data: direct read first (Owner, 12 Nov: security matters less on the Z440)

Order to try, simplest first. The survey shows which one gives full data on this hardware; use the first that does.
1. **LibreHardwareMonitor (already installed on the Z440).** It runs elevated itself, so Cortex needs no admin to
   read it. Two ways in, same as Local-Brain uses on the Dell: its web server (`http://127.0.0.1:8085/data.json`,
   Options > Remote Web Server) or its sensor log CSV ("Log Sensors"). Gives per-drive temperature, used space %,
   and SMART values for drives it understands. Known gap to check: SAS drives behind the HP HBAs may show little
   or nothing in LHM.
2. **Direct read by the app.** Cortex runs as admin on the Z440 and calls `smartctl -a -j` (portable copy in the
   profile folder; best for SAS: health, temperature, grown defects, uncorrected errors, hours) and Windows'
   `Get-PhysicalDisk` / `Get-StorageReliabilityCounter` / `Get-Volume` / `Get-StoragePool` itself, every 5 min,
   in a background thread. profile.json `"run_as_admin": true` for this profile ONLY: Neuron.ps1 must honour it
   again for Cortex while still refusing admin everywhere else (the MSI rule stands). Cortex starts its own chat
   engine, so engine and app run as the same user and the MSI's 0xc0000142 clash cannot happen. The window still
   opens as the normal user (explorer hand-off). An admin app does not see mapped drives (S:, N:): use local paths.
3. **Fallback only if 1 and 2 fall short:** a SYSTEM scheduled task writing `data\drives.json` (the earlier design).
- Whatever the source, the plug-in keeps one shape in memory and appends one line per drive per day to
  `data\history\YYYY-MM.csv`. If the last good read is older than 15 min the strip says "drive data stale" in red.
- Per drive record: `{id, serial, model, size_gb, bus, slot, enclosure, health, temp_c, temp_max_c, poh,
  grown_defects, uncorrected, reallocated, pending, volume[], pool, source, read_at}`.
- Per volume: `{letter, label, size_gb, used_gb, free_gb, used_pct, drives[]}`. Pools/mirrors: `{name, health,
  op_status, size_gb, used_pct, drives[]}`.
- Reads never write to a data drive, skip sleeping drives (`smartctl -n standby`, shown as "asleep") and never
  start a self-test on their own.

## 3. What counts as a problem (one place: `plugin.py: judge()`)

| Thing | Warn (amber) | Bad (red) |
|---|---|---|
| Drive temperature | 45 C | 55 C |
| Volume used | 85% | 95% |
| SMART / health status | - | anything but OK / Healthy |
| Uncorrected errors | - | any above 0 |
| Grown defects (SAS) / reallocated (SATA) | any above 0 | grew since yesterday |
| Pending sectors | any above 0 | - |
| Mirror / pool | degraded, rebuilding | failed, drive missing |
| Drive seen yesterday, missing today | - | yes (says which serial and slot) |
| Drive data | older than 15 min | older than 1 h |

Thresholds sit in profile.json (`"limits": {...}`) so they can be changed without code. Growth of grown defects is
the best early warning on old SAS drives, which is why the daily history exists.

## 4. The window (same strip + cards as Neuron and Local-Brain)

Top strip, left to right: brand box "CORTEX" (link state to Local-Brain) | **Storage** (big number = used % of the
whole JBOD; lines: used / free / total TB; graph: used % over 30 days) | **Drive health** (big = healthy count
"12/12"; lines: warnings, bad; red border if any bad) | **Drive temps** (big = hottest drive C; lines: average,
coolest, which slot is hottest; graph: hottest + average, 5 min steps) | M40 box, CPU, Memory, Network, Latency
(standard Neuron boxes).

Tabs:
1. **Drives** (default). A grid, one tile per drive bay, laid out like the JBOD (rows x columns from profile.json
   `"bays"`; survey fills serial-to-slot where the enclosure reports it, otherwise he labels them once in the
   window). Tile: slot, size, temp, used %, coloured edge (green / amber / red / grey = empty or asleep). Click =
   detail card: model, serial, power-on hours, every counter, 30-day temp and defect graphs, which volume/mirror.
   Above the grid: one line per problem in plain words ("Bay 7: 3 new grown defects since yesterday").
2. **Volumes**: each volume/pool with a fill bar, used / free / %, health, member drives, days until full at the
   last 30 days' growth rate. Shares on it (AssetLibrary, Cluster) with a "reachable from the network" check.
3. **Services**: Magma, Asset library share (S:), Cluster share (N:), Backups from the Dell. Status + last
   activity each. v1 is status only; start/stop buttons come in v2 once the status is trusted.
4. **Node**: the standard Neuron cards (engine, models, profile, Local-Brain link, updates, log).

## 5. What Local-Brain shows and can ask

- Heartbeat `extra` (must stay under 2,000 bytes): `{"cortex": {"used_pct", "free_tb", "total_tb", "drives",
  "ok", "warn", "bad", "hot_c", "hot_slot", "problems": [up to 5 short strings], "age_min"}}`.
- Neurons page: a Cortex card shows three extra tiles (Storage %, Drive health n/n, Hottest drive) and the problem
  lines in red. Local-Brain's own top strip gets one small "Storage" box so a failing drive is visible from the
  Dell without opening anything.
- Hub actions (v2): `store` (copy a finished folder to the cluster share), `backup_now`. Never anything that
  formats, deletes or rebuilds: those stay hands-on in the Cortex window.
- Asset sync on the Dell (Sync-Assets.ps1) keeps writing to N: / the Cluster share; Cortex owns creating that
  share (the hub half of Setup-Cluster-Drive moves into Install-Cortex.bat).

## 6. The node role (M40 12 GB)

- Engine: the same llama.cpp server build the Dell runs (CUDA 12.4, proven on an M40 at driver 551.61), not LM
  Studio: LM Studio's bundled runtime is unproven on Maxwell. Model: Qwen3-8B Q4 (fits in 12 GB with room).
- `pause_when`: `ffmpeg.exe` (Magma encoding), `Unity.exe`, `blender.exe`. Until the GTX 960 takes over Magma's
  encoding, the AI yields to Magma, not the other way round.
- Driver 551.61 stays. The M40 is in WDDM there today; CUDA works in WDDM, so no mode change is needed for v1.

## 7. Build order (each step ends with something he can see)

0. **Survey (now, read-only):** `Cortex-Survey.bat` on the Z440 -> `Cortex-Survey-<PC>.txt` on the stick. Tells us
   the controller mode, whether each JBOD drive is visible, whether Windows reports temps/health, how F: is built,
   and where Magma, the shares and the backups live. The collector is written from this, not from guesses.
1. Drive reader in plugin.py (LHM first, then direct, per section 2) + history, tested against the survey output (fake-data harness first).
2. neuron.py head features (app name, pages, plugin api, strip boxes) - tested on a fake profile, Neuron unchanged
   on other PCs (regression: the three existing profiles still load and beat).
3. cortex.html Drives + Volumes tabs; rendered with sample data and checked by eye before shipping.
4. Local-Brain card tiles + Storage strip box.
5. Install-Cortex.bat (share, shortcut, firewall for the share only; no scheduled task unless the fallback is needed) and the first real run on the Z440.
6. Node role on the M40. 7. Services tab. 8. v2 buttons and hub actions.

Tests that must pass before "done": a drive removed from the sample data shows red with its slot; a temp of 56
shows red; stale drive data shows "drive data stale"; `extra` stays under 2,000 bytes with 24 drives and 5
problems; the app shows drives from LHM alone with no admin rights when LHM covers them.

## 8. Open questions (the survey answers 1-3)

1. ANSWERED (Owner, 12 Nov): both HP Smart HBAs are already in HBA mode, so Windows and smartctl see each
   drive on its own. Never change that mode. HP's `ssacli` (if he installs SSA) is an extra source for bay
   numbers (port:box:bay) and the card's own drive status, not a requirement.
2. Is F: one drive, a spanned volume, or Storage Spaces? That decides what "usage %" means per drive vs per volume.
3. Does the enclosure report bay numbers (SES)? If not, bays are labelled by hand once.
4. Alerts when he is away: CaseyBot (Discord) could post drive warnings. Not in v1 unless asked.

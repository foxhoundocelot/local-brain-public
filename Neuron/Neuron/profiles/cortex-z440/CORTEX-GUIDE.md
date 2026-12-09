# Cortex - how it works and how to change it yourself

Cortex is the Z440's app: Neuron (the Local-Brain node app) with this profile folder added. Same window, same
updates, same link to Local-Brain, plus the drive pages. Design: CORTEX-SPEC.md on the stick.

## Starting and stopping
- **Desktop shortcut "Cortex"**: starts it (if needed) and opens the window.
- It starts by itself when you sign in, as YOU (not as admin, since Nov 27, audit A40/A41).
- HP's ssacli, Windows' drive counters and smartctl only answer an admin program, so the **Local-Brain admin helper**
  (SYSTEM, C:\ProgramData\LocalAI-AdminHelper, only admins can change it) reads them every 5 minutes with
  `cortex-drives.ps1` (read-only, fixed commands) and Cortex reads its answers. "Read now" asks the helper for a fresh read.
- An old admin install is switched over once with **Fix-Cortex.bat** in Cortex's folder (double-click, Yes to admin).
  The window itself is a normal web page at http://127.0.0.1:8195 and opens as you.
- **C:\Cortex\Stop-Neuron.bat** closes it. **Install-Cortex.bat** on the stick (Cortex folder) installs or updates it.

## Where things are (C:\Cortex)
| File | What it is |
|---|---|
| `neuron.py`, `neuron.html`, `Neuron.ps1` | the Neuron app (shared with every node; changed by updates) |
| `neuron.ini` | this PC's settings: `profile = cortex-z440` |
| `profiles\cortex-z440\profile.json` | Cortex's settings: limits, how often it reads, ignored volumes |
| `profiles\cortex-z440\plugin.py` | reads the drives, judges them, keeps the history |
| `profiles\cortex-z440\drives.html`, `volumes.html` | the two pages (tabs) |
| `profiles\cortex-z440\data\` | **your history**: `known.json` (every drive seen), `temps.json`, `history\*.csv`. Never deleted by updates |
| `logs\neuron.log` | what it did (one line per drive read) |

## Changing things without code: profile.json
Open `profiles\cortex-z440\profile.json` in Notepad, change a number, save, then close and reopen Cortex.
- `"limits"`: when a value turns amber (`warn`) or red (`bad`):
  drive temperature 45 / 55 °C, volume used 85 / 95 %, HBA card temperature 75 / 85 °C, stale data 15 / 60 min.
- `"read_every_s"`: seconds between drive reads (300 = 5 minutes; 60 is the lowest it accepts).
- `"ignore_volumes"`: drive letters left out (D: = the old recovery partition on the F: drive).
- Keep the commas and quotes as they are: a broken profile.json shows its error in the Node tab.

## Where each number comes from
- **Bay, model, serial, status, card temperature, SATA drive temperatures**: `ssacli ctrl all show config detail`
  (read-only). Cortex only ever runs that one "show" command.
- **SAS drive temperatures, power-on hours, uncorrected errors, volumes, shares**: Windows (Get-PhysicalDisk,
  Get-StorageReliabilityCounter, Get-Volume, Get-SmbShare). Matched to ssacli by serial number.
- **C: SSD temperature**: LibreHardwareMonitor's web server, if it is on (LHM > Options > Remote Web Server > Run).
- **Missing drive**: a serial in `known.json` that the last read did not see. Took a drive out on purpose? Press
  **Forget missing drives** on the Drives page.

## The rules (plugin.py, function `judge`)
Red: a drive status other than OK, Windows health other than Healthy, any uncorrected error, temperature at or above
the red limit, a missing drive, a volume at 95 %, a card not OK or at 85 °C, data older than 60 min.
Amber: temperature at the amber limit, volume at 85 %, card at 75 °C, data older than 15 min, ssacli or Windows not
answering. Everything else green. Grey bay = a drive with no volume (bay 6 today).

## Neuron 1.5 "head" features (any profile can use them)
In profile.json: `"app": {"name", "title", "icon"}` renames the window and shortcut; `"pages": [{"id", "title",
"file"}]` adds tabs (an HTML file in the profile folder); a plug-in's `strip()` adds up to 4 boxes to the top
strip and `api(path, body)` answers `/api/x/<path>` for its pages. `"run_as_admin": true` is honoured only when
`match_hostname` is this PC. Neuron also refuses an update that is an OLDER version than itself.

## Testing a change without the Z440
Set the environment variable `CORTEX_SAMPLE` to a folder holding `ssacli.txt` (ssacli output) and `windows.json`,
then start `neuron.py` with Python: Cortex reads those files instead of the drives.

## Health page (added 12 Nov, from the Dell)
- One row per drive, like CrystalDiskInfo: health (Good / Caution / Bad), temperature and highest ever, power-on hours and years,
  power cycles, start/stop and load cycles (with the drive's rated count), defects (SAS grown defects / SATA reallocated),
  pending sectors, uncorrected errors, CRC errors, firmware. Click a row for every value plus the full SMART attribute list.
- The deep numbers come from smartmontools (smartctl, read-only, sleeping drives are left asleep). Not installed? The page
  shows an "Install smartmontools" button: it downloads the newest Windows installer from smartmontools' GitHub releases
  and installs it (Windows asks for admin once, on the Z440's screen). Without it you still get temperatures, status and SAS power-on hours.
- Caution = grown defects, reallocated or pending sectors, CRC errors, or a start/stop or load count at 90% of its rating.
  Bad = the drive's own SMART check failed, any uncorrected error, NVMe media errors, or the existing status/temp rules.
- The Drives page is slimmer: both HBA cards side by side, all 12 bays on one screen.

## Intranet drives (added 1 Dec, from the Dell)
- Volumes tab > **Intranet drives…** (or `Intranet-Drives.bat` in this profile folder) opens `intranet-drives.ps1`: tick the
  drives Local-Brain and Claude may use (read/write or read only, optional search folders), Apply (asks for admin).
- Each ticked drive gets a folder link `F:\Cluster\Drives\<letter>-<name>` (N:\Drives\... on the other PCs) and the
  assetuser login gets read/write or read rights on it. Unticked: the link goes, the files stay. Choices: `Drives\drives.json`.
- Local-Brain can open the picker here too (hub action `pick_intranet_drives`: Nodes > Cortex, or /drives pick).
  The plug-in only opens the window; nothing changes until you press Apply.

# Build brief, block E: make Local-Brain portable (for Opus)

Written 2026-11-15 14:55 by Claude (Fable), from the live code: panel.py v49d (10,320 lines), panel.html, lb_extras x5, Neuron 2.7.
Build in the order E1 to E6, one deploy per step. Each step ends with its acceptance test passing on Owner's cluster.

**The goal:** one folder on a USB stick. Run `Setup.bat` on any Windows PC; it scans the PC, asks "hub, node or storage?", says what
this PC can do, and installs that. Owner's own cluster must keep working exactly as now through every step.

**Rules that do not change**
- Back up to `Panel\Old\` first. Re-read the live file right before writing, and write with an mtime check.
- Two chats share the panel: read the bottom of `C:\LocalAI\panel done.txt` before touching panel.py / panel.html, and leave a dated note there.
  Keep the `lb_extras` hook. The asset-review chat owns `claude_review*`, `mesh_check`, `needs_review` and `Tools\h3d_rig*.py`.
- Restart only with the runner's `restart_panel` (it waits for running jobs). New file name for every task .json.
- Windows only. Plain-language UI text. Screenshots to Owner. DEVLOG + GUIDE entry per deploy.
- Neuron changes: auto-update off, one PC first, then the rest, then auto-update back on.

---

## Owner's decisions (11-15 15:11). These override anything below that disagrees.

1. **It is for anyone:** him, friends, and strangers. Nothing of his ships (keys, names, shares, skills list, `Brain\`), and every default
   must be safe for a PC he has never seen: LAN access off, remote door off, Offline mode, a PIN asked for on first run.
2. **Three apps, each named with what it is for**, on every screen of the installer and in each window title:
   - **Local-Brain, the hub**: goes on your most powerful PC. Install it first.
   - **Cortex, storage**: goes on your NAS or storage server, if you have one.
   - **Neuron, a worker**: goes on any PC you want to pick up work.
3. **Auto option.** The first choice in the installer is "Pick for me": it scans the PC and says which app (and which Neuron jobs) it
   will install, with the reason, and a Change button. Auto only works once a Local-Brain hub answers on the network. With no hub
   found it says: "Install Local-Brain on your main PC first", and offers to make **this** PC the hub.
4. **Cortex can live inside Local-Brain.** Not everyone has a storage server. The hub install asks "Where do backups, finished assets
   and the reference library go?":
   - **On this PC** (default): the hub runs the storage role itself. The owner picks a drive or folder; it gets `Backups\`,
     `Generated\`, `Brain-Mirror\` and `Reference\`. Recommend a different physical drive from the one Local-Brain is on, and say
     plainly that a backup on the same drive does not survive that drive dying.
   - **On another PC**: install Cortex there later; until then the hub uses the "on this PC" folders and moves them over when a
     Cortex joins (a "Move storage to <PC>" button that copies, verifies, then switches `site.json`).
   - Build it as one storage module used by both: `site('storage.*')` points at local folders or at a Cortex, and the rest of the
     code does not care which. The Cortex window's pages (drives, health, volumes) show up as a "Storage" page in Local-Brain when the
     hub holds the role.
5. **Offline reference libraries are optional, and chosen by the user.** A "Reference library" step in the first-run page (and reachable
   later from the Library page): a checklist of packs with size and one line on what each is for (encyclopaedia, medical, repair,
   programming docs, ...), all unticked by default, "None" is a fine answer. Downloads go through the normal downloader to the storage
   location. `Get-Reference-Archives.bat`'s list becomes that checklist's data file.
6. **Tips on first launch.** The first-run page ends with a short "what to try first" card (5 or 6 tips, each a button that opens the
   right page), and each page gets a one-line dismissible hint the first time it is opened. Kept in a data file so they are easy to edit.
7. **The shop PC is not a separate app.** Its bench tools (ports, flash backup, later flashing) are a **Neuron job** called "Bench",
   ticked in the installer like chat or pictures. `shop-cerebellum` becomes Neuron + chat + bench. Drop the name "Cerebellum" from the UI.

### More decisions (11-15 15:33)

8. **Plugins.** The game-asset pipeline is a plugin, and so is every optional feature from here on. Other people can write their own.
   - A plugin is a folder: `Plugins\<id>\plugin.json` (name, version, author, what it does, what it needs: GPU memory, engines, model
     files, helper software, which app it runs in: hub / neuron / cortex), `plugin.py` with `setup(api)`, optional `page.js`, optional
     `install.ps1`, optional Neuron role templates.
   - `api` is E3's extension points and nothing else: `route`, `runner_tool`, `chat_tool`, `agent_tool`, `capability` (a `CAPS` entry),
     `busy_check`, `background`, `page_script`, `nav_page`, `site`, `cfg`, `log`. Plugins never reach into panel internals; if one
     needs something, add it to `api`. Version the api (`"api": 1`) and refuse plugins that ask for a newer one.
   - First plugins, by moving existing code out: **Game assets** (asset queue, styles, cards, Unity buttons, reviews; the asset-review
     chat owns that code, so do this one last and with it), **Studio** (video, music, SFX), **Reference library**, **Bench**,
     **Firmware tools** (Ghidra), **Transcripts**, **Test harness**. Chat, agents, Neurons, models, backups stay core.
   - Safety, said plainly in the UI: a plugin is a program with the same rights as Local-Brain. Third-party plugins are installed only
     by the owner, from a folder or a GitHub address they type, never automatically, and the page shows the author and the
     permissions it declared before the Install button works. Built-in plugins are marked "from Local-Brain".
9. **A "Features" page of toggles** (also the middle of the first-run page). One row per free workflow we have: local chat, pictures,
   video, music, sound effects, transcripts, meaning search, reference library, agents, firmware tools, bench, game assets. Each row
   says what it does, what it needs, the download size, and whether this cluster can run it (from the scan). Turning a toggle on
   installs the software and models it needs on the PC that will run it, enables the plugin and runs its self-check; turning it off
   disables it and offers to free the disk space. Everything on this page is free to run.
10. **A "Paid services" tab**, separate, empty by default. The user adds their own: API keys (Claude, any OpenAI-style provider) or a
    login (Claude Code, Gemini CLI). Each entry shows what it unlocks (/adviser, Claude reviews, Coder agent, Hybrid mode). Nothing
    paid is suggested anywhere else, and nothing paid runs without an entry here.
11. **GitHub: `exampleuser`.** The public project lives under that account. New installs name their own first account (no "Owner").
12. **Licence: free for personal use, donations welcome, commercial use pays.** That is a "source-available" licence, not open source.
    Proposal for Owner to confirm (Claude is not a lawyer): the PolyForm Noncommercial licence for the code, plus one line "For
    business use, contact <address> for a commercial licence". Enforcement is the licence text and honesty: no keys, no phoning home.
    In the app: an About page with the licence, a Donate button (GitHub Sponsors or Ko-fi, his pick), and a "Using this at work?" link.
    - **Confirmed 11-15 15:41:** PolyForm Noncommercial for now. **No licence keys, no keygen, no checks in the code.** Getting known
      comes first. The "Using this at work?" link says: business use needs permission, email the contact address, and during the early
      period permission is free. An enterprise edition may come later as a privately delivered plugin plus support, not as a lock.
    - Contact address (confirmed by Owner 11-15 15:44): `owner@example.com`. Keep it in one place (`site` default `project.contact`).
    - **Do not bundle other people's software or models.** The installer downloads each from its own source at install time and shows
      its licence: LM Studio, ComfyUI, ffmpeg, Kiwix packs, and every model. Several models are themselves non-commercial; the model
      checklist shows each model's licence line so a business user can see it.
13. **Updates from GitHub, automatic.** See E7.

---

## What I found (why the design looks like this)

| Thing | Count | Where |
|---|---|---|
| Computer names in code | 13 in panel.py, 2 in panel.html, 3 in neuron.py | `REF_SERVERS`, Brain share, `CAPS[..]['pcs']`, `shape_nodes`, `pic_rest`, `night_small_nodes`, power sweep, node discovery |
| IP addresses | 1 in panel.html (a placeholder), 1 in neuron.py (a fallback) | harmless, still move them |
| Drive letters besides `C:\LocalAI` | `N:\Brain`, `N:\Generated`, `S:\Source`, `S:\Restyled`, `I:\Reference`, `D:\Projects`, `D:\Unity` | Brain mirror, asset sync, reskin, reference, Unity |
| Owner names | "Owner" 15, "Owner" 33 in panel.py (most are prompt text and messages) | `OWNER`, prompts, agent playbooks, messages |
| **GPU names used as logic** | "P40" 41, "M40" 40, "1660" 36 | `llama_cmd`, Tesla switch, vision checker, ComfyUI, power, swaps |
| PC nicknames in text | "Dell" 39, "Z440" 22, "Cortex" 27 | messages and notes |
| Scripts with fixed paths | `Run-Queue.ps1`, `Start-AI.ps1`, `Start-ComfyUI.ps1`, `Launch-All.ps1`, `Sync-Assets.ps1`, `Setup-HardwareLog.ps1`, `Start-Panel.ps1` | `C:\LocalAI` and card names |
| panel.py shape | 641 top-level functions and classes, 279 module-level names, **no `global` statements**, 41 threads, 96 routes, `Handler` is 874 lines | |

Two conclusions:
1. **Names are the small problem. Roles are the real one.** The code says "the P40 draws, the M40 chats, the 1660 checks pictures" and
   "video runs on AM5-PC". On another cluster those must be answers the software works out from a scan, not strings moved to a file.
2. **A classic rewrite into importing modules is the wrong first move.** Every function reaches every other through one namespace, and
   `lb_extras` depends on that too. I tested a safer split on the real v49d file (see E3): it loaded first try with all 919 names intact.

---

## E1. `site.json`: the facts about this install (small, no behaviour change)

`panel-config.json` stays what it is: switches the owner flips. New file `Panel\site.json` holds facts about the install. One accessor.

```json
{
  "version": 1,
  "owner": {"account": "Owner", "name": "Owner"},
  "hub":   {"name": "Dell", "host": "HUB-PC"},
  "pcs": {
    "STORAGE-PC": {"nick": "Z440",  "tags": ["storage"]},
    "AM5-PC": {"nick": "AM5 media PC", "tags": ["shapes"]},
    "GAMING-LAPTOP": {"nick": "MSI GE76", "tags": [], "pic_rest": {"rest_min": 3, "max_temp": 75}},
    "ARM-LAPTOP": {"nick": "Surface", "tags": ["small_jobs"]}
  },
  "storage": {
    "brain_mirror":  ["\\\\STORAGE-PC\\Cluster\\Brain", "N:\\Brain"],
    "asset_sync":    "N:\\Generated",
    "reskin_source": "S:\\Source", "reskin_out": "S:\\Restyled",
    "reference_servers": ["http://127.0.0.1:8095", "http://STORAGE-PC:8095"],
    "extra_project_roots": ["D:\\Projects", "D:\\Unity"]
  },
  "gpu_roles": {"pictures": "P40", "chat": "M40", "small": "1660"}
}
```

- `site(path, default)` in the core part: `site('storage.asset_sync')`. Missing file or key returns the default, and the default is
  **empty**, not Owner's value. Features with nothing configured switch themselves off with a plain message ("No storage PC set up").
- `Tools\Make-Site-Json.py`: writes the file above for Owner's cluster from today's hard-coded values. Run it once on the Dell. This is
  the migration; after it, his cluster behaves the same.
- Replace every row of the table above that is a name, IP or drive with `site(...)`. `CFG.setdefault('shape_nodes' | 'pic_rest' |
  'night_small_nodes')` read their defaults from `pcs.*.tags`.
- Message text: "the Dell" → `site('hub.name')`, "the Z440" → the nick of the PC tagged `storage`, "Owner" → `site('owner.name')`.
  Do the user-visible strings and the AI prompts. Leave code comments alone.
- Scripts: each `.ps1` gets `$Root = $env:LOCALAI_ROOT` (fall back to the script's own grandparent folder), and reads
  `Panel\site.json` for anything else. No `C:\LocalAI` literals left.
- lb_extras: `SHOP_PC = 'Shop laptop'` becomes "the PC tagged `bench`".
- **Do not touch GPU logic in E1.** `gpu_roles` is only written here; E2 uses it.

**Acceptance:** `grep -iE "DESKTOP-|LAPTOP-|192\.168\.|[D-Z]:\\\\" panel.py lb_extras.py Tools\*.ps1` finds only comments and the demo
data. Self-test and the dispatch test give the same results as before. Rename site.json away → the panel still starts, and the Brain
mirror, asset sync and reference search each say they are not set up.

## E2. Roles from a scan, not from names (medium; the heart of portability)

### The hub's cards
Replace the three hard-wired card names with three **roles**. `gpu_role('pictures' | 'chat' | 'small')` returns a card (or None), and
`gpu_index('P40')` style calls go through it.

Assignment at first start (and on a "Scan again" button), written to `site.json` so the owner can change it:
- Sort NVIDIA cards by memory. Biggest → `pictures` (ComfyUI, 3D). Next → `chat`. A card under 8 GB, or the one driving the screen →
  `small` (vision checker, embeddings, whisper).
- **One card:** it holds all three roles. The swap system already moves models in and out; the panel must treat "chat and pictures
  share a card" as the normal case (today's "both Teslas" switch is the special case of it).
- **No NVIDIA card:** the hub is a coordinator. Local chat is off; chat goes to Neurons, then the online chain. Say so on the Home page.
- Rename in UI and messages: "Tesla switch" → "Chat AI card", "GTX 1660" → the small card's real name. Keep `llm_device` values
  working (`M40` = "chat card only", `both` = "chat + pictures cards").

### Where a job runs
`CAPS[kind]['pcs']` (fixed hostnames) goes away. Each capability declares what it **needs**; the router picks any online, accepted PC
that has it.

```python
'video': {..., 'needs': {'engine': 'comfyui', 'files': ['wan2.2_ti2v_5B_fp16.safetensors', 'wan2.2_vae.safetensors', 'umt5_xxl_fp8_e4m3fn_scaled.safetensors'], 'vram_gb': 8}}
```
- "Has the files" comes from the Models inventory (`inventory.json`, already scanned nightly) plus the heartbeat's GPU memory.
- Order candidates: idle first, then most free GPU memory. Keep `pic_rest` and the temperature limit.
- Same for `shape_nodes` (needs the Hunyuan3D files), pictures (Qwen-Image), I2V 14B (needs its 4 files **and** page file ≥ 24 GB:
  add `pagefile_gb` to Neuron's heartbeat), harness targets, transcripts, embeddings.
- The power sweep's two fixed entries become "every card the hub can see, by PC".

### The capability table
New file `Panel\capabilities.json`, used by the installer's scan and by the Models page ("this PC could also do X if you download Y").
It is data, so new models are a file edit. Rule for anything not listed: **file size + 1.5 GB ≤ card memory** (the model watcher's rule).

| This PC has | Chat | Pictures | Video | Music / SFX | Other | Measured here |
|---|---|---|---|---|---|---|
| No GPU, or weak iGPU | 4B-class (Gemma 4 E4B) | no | no | no | storage, bench, reference server | Shop laptop: 8.4 tok/s on the Radeon iGPU, 4.6 on CPU |
| Snapdragon (ARM64) | 4B to 8B in LM Studio | no | no | no | | Surface: runs both; needs `python-arm64.zip` |
| 6 GB NVIDIA | 4B to 8B | Qwen-Image, slow | no | ACE-Step, Stable Audio | whisper, embeddings, vision checker | MSI: SFX 10 s, music 8 s; Qwen3 14B only 3 tok/s (**too big**) |
| 8 GB NVIDIA | up to 8B fast | Qwen-Image (~3 min) | Wan 2.2 5B; 14B I2V with 32 GB RAM + 32 GB page file | yes | 3D shapes | AM5: Gemma E4B 47.7 tok/s; 3 s clip in 138 s; 14B clip in 194 s |
| 12 GB NVIDIA | up to ~14B | yes | 5B comfortably | yes | 3D | not measured: estimate |
| 16 GB NVIDIA | up to ~20B | yes | yes | yes | 3D | not measured: estimate |
| 24 GB NVIDIA | 30B-class Q4 | yes, fastest | yes | yes | 3D, texture bake | Dell: Qwen3-30B-A3B at 22.8 tok/s |

Also in the scan: RAM under 16 GB → no ComfyUI role; free disk under 60 GB on the chosen drive → warn; NVIDIA driver too old for the
card → say which. Mark every "estimate" row as such in the UI until the test harness has run on a PC of that kind; then show the real
number (the harness results are the source of truth, not this table).

**Acceptance:** on the Dell, roles come out pictures = P40, chat = M40, small = 1660 with no hand editing. `CAPS` has no hostnames, and a
video still goes to the AM5, SFX to the MSI. Demo test with one fake 8 GB card: chat and a picture job both run, one after the other.
Demo test with no card: the panel starts and chat is answered by a (fake) Neuron.

## E3. Split panel.py into parts (medium; zero behaviour change)

**Design: parts loaded into one namespace.** `panel.py` becomes a 10-line loader that runs `Panel\parts\*.py` in name order with
`exec(compile(text, path, 'exec'), globals())`. Every function still sees every other, `lb_extras.setup(globals())` still works, and
tracebacks name the right part file and line.

I prototyped this on the live v49d file: 15 cuts at existing section headers, each part parses on its own, the demo panel started,
`/api/state`, `/api/agents` and the lb_extras routes answered, and the set of top-level names was identical (919 before, 919 after).

Cut **at these section headers** (find them by text; line numbers move):

| Part | Starts at the header containing |
|---|---|
| `00_core.py` | top of file |
| `10_hardware_services.py` | `hardware` |
| `20_comfy_pictures.py` | `ComfyUI: progress over its websocket` |
| `25_asset_queue_styles.py` | `asset queue (Run-Queue.ps1)` |
| `30_models_online.py` | `hosted chat providers` |
| `40_chat_workspaces_library.py` | `chat history (saved on this PC)` |
| `45_night_backups_review.py` | `Night shift: a to-do list` |
| `50_tools_selftest.py` | `AI tools page: router scoreboard` |
| `55_chat_tools_agents.py` | `v34: the chat AI knows the cluster` |
| `60_swaps_runner_plans.py` | `v34: context size, recall from this chat` |
| `70_nodes.py` | `Neurons: other PCs as nodes` |
| `75_studio_inventory_files.py` | `v44: the Studio` |
| `80_node_updates_power_cards.py` | `Neuron updates, served to the nodes` |
| `90_web.py` | `web server` |
| `95_remote_dispatch_main.py` | `remote door: Local-Brain from the phone` |

Then, in the same step:
- **Official extension points** in `00_core.py`, replacing lb_extras's monkey-patching: `route('GET'|'POST', path, fn)`,
  `runner_tool(name, fn)`, `busy_check(fn)`, `page_script(url)`, `background(fn)`. `Handler` looks in the route table before its own
  `if` chain. Move lb_extras to them, and fold lb_extras in as `parts\85_extras.py` only when the asset-review chat is finished for good.
  New features use these and never grow the `if` chain.
- **`Tools\smoke.py`**, run before every deploy: (1) every part parses; (2) the top-level name set matches `parts\names.txt`, and any
  added or removed name is printed; (3) starts `panel.py --demo --nodes` on a spare port; (4) GETs every route in the table and the 20
  most used old ones and expects JSON without `error`; (5) checks the page's `<script>` blocks with `node --check` and reports
  duplicate element ids (that bug bit twice last night); (6) runs `selftest` in demo. Exit code 0 or a list of what failed.
- `Panel\Old\` keeps whole-folder zips of `parts\` per version from here on.
- panel.html: leave as one file. It is 2,158 lines and the page script pattern (`/x/extras.js`) already lets features add their own.

**Do not** convert parts to real `import` modules in this block. That is a later, optional step, one leaf part at a time.

**Coordination:** this step moves every line the other chat patches. Write the plan and a time in `panel done.txt`, wait for its
"done with panel.py" note, do the split in one sitting, and post the new layout there so it patches `parts\...` afterwards.

**Acceptance:** smoke passes; live self-test equal to before; `panel.py` under 20 lines; the asset-review loop still runs a review.

## E4. Neuron: profiles from parts, pairing without copied keys (medium)

Today each PC has a hand-written profile (`am5-5060-lmstudio`, `msi-lmstudio`, ...). Portable version:
- **Role templates** in `profiles\_roles\`: `chat-lmstudio.json`, `pictures-comfyui.json`, `storage.json` (today's `cortex-z440`
  plugin, with its drive letters and share names moved into the generated profile; the hub can load the same module, decision 4),
  `bench.json` (the shop tools as an ordinary Neuron job, decision 7).
- `Neuron-Setup` writes `profiles\this-pc\profile.json` by joining the templates the owner ticked and filling in models from
  `capabilities.json`. The five existing profiles stay and keep working (`match_hostname`), so nothing changes on Owner's PCs.
- Heartbeat gains `pagefile_gb`, `ram_gb` and `os_arch`, for E2's routing and the capability hints.
- **Pairing.** Today `hub_pub.json` travels inside the package, so every copy trusts Owner's hub. For a new cluster: the hub makes
  its key pair at first start. A new Neuron finds the hub (its "find Local-Brain" search already exists), asks for the public key, and both screens
  show the **same 6-digit code** (a hash of that key). The owner presses Accept on the hub only if the codes match. The Neuron then
  pins the key. A Neuron that already has a `hub_pub.json` never accepts a different one without `Neuron-Setup` being run again.
- `neuron.py`'s fallback address `192.168.1.1` → the default gateway it reads from Windows.

**Acceptance:** all 5 PCs still on their old profiles and green. One test install on a scratch folder of the MSI with a generated
profile comes up as a second, unaccepted node, shows the code, and is removed again.

## E5. The installer (large)

One folder, `Local-Brain-Setup\`: `Setup.bat`, `setup\Scan.ps1`, `setup\Install-Hub.ps1`, `setup\Install-Node.ps1` (today's
`Neuron-Setup.bat`, generalised), `payload\` (panel parts, Neuron, the two embeddable Pythons, Tools scripts), `capabilities.json`.
**No models, no keys, no `panel-config.json`, no `site.json`, nothing from `Brain\`.** A build script on the Dell
(`Tools\Build-Setup-Folder.ps1`) assembles it and refuses if it finds an API key pattern or a file from `Brain\`.

Flow:
1. **Scan** (no admin needed): CPU, RAM, every GPU with memory, free space per drive, page file, Windows build, ARM or x64, and what is
   already there (LM Studio, ComfyUI, Python, NVIDIA driver, another Local-Brain on the network).
2. **"What should this PC be?"** One screen, plain words, with the scan's suggestion ticked:
   - **Pick for me** (first, and the default once a hub exists): see decision 3.
   - **Local-Brain, the hub**: goes on your most powerful PC. Offered only if no hub answers on the network. Asks where storage goes (decision 4).
   - **Neuron, a worker**: tick boxes per job the scan says it can do (chat, pictures, video, sound, bench), each with the download size.
   - **Cortex, storage**: for a NAS or storage server. Can be ticked together with Neuron.
3. **Where to install.** Suggest the drive with the most free space, never C: if another drive has room (Owner's rule). Sets
   `LOCALAI_ROOT` for the user.
4. **Install.** Hub: unpack Python + panel, make the key pair, write `site.json` from the scan (E2's role assignment), start-at-logon
   task, firewall rules for 8190/8191 on private networks only, open the panel. Node: today's flow, plus E4's pairing.
5. **First-run page on the hub** (a new page in the panel, shown until finished): owner name and PIN, Offline / Online / Hybrid,
   optional keys, the optional reference packs (decision 5), then "Get the models": a checklist built from `capabilities.json` and the model watcher, sizes shown, downloads
   through the existing downloader. Then it runs the test harness on what was installed and shows real speeds, and ends with the tips card (decision 6).
6. **Optional helpers**, each a tick box with what it is for: LibreHardwareMonitor + its logon task (real CPU temperatures),
   whisper + ffmpeg, Ghidra + Java 25, Kiwix reference server, Claude Code. All of these already have install code; call it.
7. `Uninstall.bat`: removes tasks, firewall rules and the program folders. Asks before touching `Assets\`, `Brain\`, `Library\`, models.

Things that need admin (one prompt, listed before it appears): firewall rules, the logon tasks, the admin helper, LHM's task.

**Acceptance:** build the folder; install a hub into `D:\LB-Test` on the MSI with a different port pair (the scan must see the real hub
and refuse "Hub" unless told it is a test); first-run page completes; uninstall leaves nothing behind. Then a node install on the same
PC against the test hub.

## E6. Proof run and the manual (small)

- Wipe-and-install rehearsal on the Surface (ARM64) as a node, from the stick only.
- `Panel\Manual\Install.md`: the six screens with screenshots; "what each role needs"; "moving the hub to another PC".
- Update `GUIDE.md`, `NEURON-SPEC.md` (pairing), and retire the per-PC `PCs\<name>\Setup.bat` files into `Old\`.

---

## E7. Updates from GitHub (medium; needs E3 and E5)

- **Releases:** `Tools\Build-Release.ps1` on Owner's PC makes `Local-Brain-<version>.zip` (the setup folder), a `manifest.json`
  (version, SHA-256 of every file, minimum version it can update from, notes) and a **signature** of the manifest. Reuse the signing
  code the panel already has for Neuron commands. The private release key stays on Owner's PC and is never in the repo; the public
  key ships inside the app. Publish as a GitHub Release under `exampleuser`.
- **The hub checks** GitHub's "latest release" once a day, only in Online mode. Setting `updates`: **Automatic** (default) /
  Ask me first / Off.
- **Installing:** download to `Updates\<version>\`, check the signature and every hash, **refuse anything that fails**, run
  `Tools\smoke.py` against the new files in demo mode, zip the current version into `Old\`, swap the files, restart through the safe
  restart (it waits for running jobs). If the panel does not come up healthy within 2 minutes, a small watchdog script puts the old
  version back and says so on the Home page. One click "Go back to <previous version>" stays available.
- **Neurons and Cortex** keep getting their updates from the hub, as now (idle PCs only). So one check on the hub updates the cluster.
- **Never overwritten by an update:** `site.json`, `panel-config.json`, `Plugins\` from third parties, `Brain\`, `Assets\`, models.
  Settings changes go through numbered migration steps (`site.json` has a `version`).
- **Plugins update the same way** if their `plugin.json` names a GitHub repo; third-party ones only on "Ask me first".
- **Owner's own cluster** updates from his working copy, not from GitHub, until he flips it (`updates_source: local`).

**Acceptance:** publish a test release with one changed text; the test hub on the MSI installs it by itself while idle. Then a release
with a broken part: smoke fails and nothing is swapped. Then one with a wrong hash: refused. Then one that starts but fails its health
check: rolled back within 2 minutes.

## Last night's features: what each needs to travel

| Feature (version) | Portable when |
|---|---|
| Reference library, chat tools (v40) | `reference_servers` from site.json (E1); Kiwix is an optional helper (E5) |
| Ghidra + firmware agent (v40c) | Java/Ghidra paths already in `ghidra.json`; installer helper (E5) |
| Meaning search (v41) | embedding server on the `small` role, else CPU (E2) |
| Transcripts (v42) | whisper on `small`, else CPU (E2); auto-install already exists |
| Skills profiles (v43) | `OWNER_SKILLS_SEED` is Owner's own list: seed it from the first-run page instead (E5) |
| Studio: video, music, SFX (v44) | `CAPS` by needs, not hostnames (E2) |
| Safe restart, /adviser (v45) | nothing: already config-driven |
| Claude Code, Coder agent (v46) | `cc_folders` default → `<root>\Projects`, `<root>\Workspace` (E1) |
| Models table (v46b) | "Dell (this PC)" label → hub name (E1); it becomes E2's source of "which PC has the files" |
| Video from a start picture, 14B I2V (v46c, v47b) | needs-based routing plus the page-file check (E2, E4) |
| Sensors, any GPU, CPU temperature (Neuron 2.6) | LHM helper + logon task (E5); `Install-HardwareLog-AutoStart.bat` path from root (E1) |
| Agents: climbing, runs_on, standing rules, Allow in chat (v47) | agent playbooks say "Owner": template the name (E1) |
| Model watcher (v47b) | `'Dell '` card labels → hub name (E1); families list moves to `capabilities.json` (E2) |
| AI file access (v48, Neuron 2.7) | nothing: per PC, signed, starts empty. Pairing change must keep the signature check (E4) |
| Asset review filter, mesh check (v49, other chat) | file paths from root (E1); owned by the other chat: coordinate |
| Test harness (lb_extras) | targets from roles (E2); becomes the first-run speed test (E5) |
| Shop bench, Shop agent (lb_extras) | `bench` tag and role template (E1, E4); installing esptool is an optional helper (E5) |
| Reference pictures (lb_extras) | nothing beyond E3's extension points |

## Order, size, and what to ask Owner

| Step | Size | Risk to the live cluster |
|---|---|---|
| E1 site.json | 1 session | low |
| E2 roles and routing | 2 sessions | **medium**: touches the chat AI's card choice. Test in demo with 0, 1 and 3 cards first |
| E3 split + smoke test | 1 session | medium for one evening; coordinate with the other chat |
| E4 Neuron templates + pairing | 1 to 2 sessions | low (old profiles untouched) |
| E5 installer | 2 to 3 sessions | none (new folder) |
| E6 rehearsal + manual | 1 session | none |
| E7 updates from GitHub | 1 to 2 sessions | low (his cluster stays on `local` until he flips it) |
| Plugins (decision 8): the `api` in E3, moving features out after E5 | 2 to 3 sessions | medium, one feature at a time |

E3 can go before E2 if the other chat is quiet; E1 must be first. Stop and ask before any step that changes how the Dell picks a card.

**Still open:** pick the donation service (GitHub Sponsors or Ko-fi). Nothing is published until that is set.

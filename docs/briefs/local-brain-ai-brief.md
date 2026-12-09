---
title: Local-Brain / the AI brief
kicker: LOCAL-BRAIN
badge: AI BRIEF
subtitle: Everything a model needs to understand, rebuild and extend Local-Brain, a home AI cluster controller: the architecture, every part, the data flows and protocols, the configuration, how to build and test it, and the code. Covers the live system and the branches staged on December 8, 2026 (marked STAGED).
edition: Edition 3.0 · December 9, 2026 · live branch + 39 staged branches · companions: **Local-Brain for everyone** (the plain-words guide) and the **Code Book** volumes · Scrubbed: no keys, passwords, PC names, addresses or personal data.
cover: images/cluster-map.svg
cover_caption: The reference cluster: one hub PC, helper PCs running Neuron, phones, a wall panel and an off-site laptop
howto: Written for an AI model (or a developer) that has never seen the system. Chapter 1 sets the rules of the document. Chapters 2 to 13 explain the system from the outside in, each with real code from the scrubbed source. Chapter 14 is how to build and test it, chapter 15 is a rebuild plan in order, chapter 16 lists what is staged but not live, and chapter 17 is the generated API reference. The full source is in the repo bundle and the Code Book.
---

{{toc}}

# 1. Read this first

**Local-Brain** is a self-hosted control plane for a mixed home cluster of second-hand PCs, laptops and phones that do AI work (chat, pictures, 3D game assets, video, music, code, checking) and non-AI work (builds, renders, encodes, backups). One PC, the **hub**, runs Local-Brain: a single Python process that serves a web panel, starts and watches the AI programs, hands out jobs, routes chats to the right model and keeps logs. Every other PC runs a small Python app called **Neuron** that reports its state every few seconds and takes the jobs that suit its hardware. A Neuron with the storage profile is called **Cortex**. Phones join through an Android app; a wall display runs the same app as a view-only status panel; an off-site laptop runs a controller called **Brainstem**.

This brief is meant to be enough to understand, rebuild and extend the system. It describes the live branch as of December 8, 2026 and, separately and clearly marked, the 39 branches that were built and tested that day but not merged (chapter 16).

> [!NOTE] **Conventions.** Paths are relative to the install root (on the reference hub that is `C:\LocalAI`; the code reads `LOCALAI_ROOT` and works anywhere). Port numbers are the defaults (the panel port can be moved with `--port`; the doors follow it at +1, +2, +3). "Part" means one file in `Panel\parts\`. Code blocks with a file name under them are copied from the scrubbed source; "..." marks a cut.

> [!WARN] **What was removed.** This edition is safe to share. The owner's name, PC names, network addresses, user folders, keys, pairings, plan documents, the private development log and the personal guide were removed or replaced. PC names read `HUB-PC`, `STORAGE-PC`, `AM5-PC`, `GAMING-LAPTOP`, `THIN-LAPTOP`, `SHOP-LAPTOP`, `ARM-LAPTOP`; the owner reads "Owner". Files that only ever hold private data (`panel-config.json`, `site.json`, `nodes.json`, `phone.json`, `remote.json`, `Keys\`) are described by their shape, never by their content.

## What makes this system unusual

- **Standard library only.** The hub and every Neuron are plain Python 3.11 with no web framework and no third-party packages: `http.server` threads, JSON files on disk, `urllib` between PCs, and hand-written crypto (RSA verify, ECDSA P-256, ECDH, ChaCha20-Poly1305) so it runs from an embeddable Python with nothing to install.
- **One process, many parts.** `panel.py` is a 12-line loader that `exec`s every file in `Panel\parts\` in name order into one shared namespace. Features are added as new numbered parts that register through extension points or wrap earlier functions.
- **Pull, never push.** The hub never connects to a Neuron. Neurons POST a heartbeat and receive signed commands in the reply, so helper PCs need no open ports and work through NAT and Tailscale.
- **Files are the database.** Every piece of state is a JSON file written atomically; cross-process coordination (the task runner, the board of who holds which card) uses one file per writer and `os.replace`.
- **Local first, money last.** Work climbs from local models to free online services to paid plans only when a check fails and the tier switch allows it.

# 2. The system at a glance

![How the pieces connect: the hub in the middle, helper PCs on the home network, phones and the wall panel through their own doors](images/cluster-map.svg)

## The reference hardware (for orientation)

The design assumes a mix of old and new cards, and much of the code exists to share them safely. The reference cluster:

| Machine | Cards | Jobs it takes |
|---|---|---|
| `HUB-PC` (dual Xeon workstation, 80 GB RAM) | 24 GB Pascal Tesla (fp32 only), 12 GB Maxwell Tesla, a small display card (now blocked from compute, see `no-1660`) | Local-Brain, the asset queue, pictures and 3D on the 24 GB card, the local chat AI on the 12 GB card, the big 120B model |
| `STORAGE-PC` (Cortex) | 12 GB Maxwell Tesla | the cluster share, backups, Unity builds and test runs |
| `AM5-PC` | RTX 5060 8 GB + RTX 2060 SUPER 8 GB | the fastest pictures, 6-view paint, 3D engines; chat and shapes on the second card |
| `GAMING-LAPTOP` | RTX 3060 laptop 6 GB | pictures and paint, nights only |
| `THIN-LAPTOP` | GTX 1650 Ti 4 GB | the vision model (picture checks), Blender builds |
| `SHOP-LAPTOP`, `ARM-LAPTOP` | none | Blender CPU builds, small night jobs, the shop bench |
| Phones, wall panel | phone SoC | small night jobs (lent phones), view-only status |

Hard rules the code enforces or assumes: the hub's NVIDIA driver is pinned (newer drivers drop the old Teslas); only one big model may sit on the 24 GB card at a time; anything that touches a card waits for running jobs; the hub restarts only through the update gate (chapter 11).

## Ports

| Port | Program | Who may reach it |
|---|---|---|
| 8190 | Local-Brain panel (page + `/api`) | this PC; other PCs only with LAN mode on and the owner PIN; Tailscale devices only with `panel.away = tailscale` |
| 8191 | Node door | home network: only `/neuron/*` paths |
| 8192 | Remote door | off by default; device keys; fixed list of operations |
| 8193 | Phone door | paired phones only; every message encrypted and authenticated |
| 8195 | Neuron window (on each helper PC) | that PC only |
| 8188 / 8189 | ComfyUI pictures / 3D | this PC (the panel proxies a tab at `/comfy/`) |
| 8080 | llama.cpp chat server | this PC |
| 8194 / 8095 | Kiwix offline libraries (local web) | this PC / home network |
| 1234 | LM Studio on a Neuron | the hub, at the address the heartbeat came from |
| 9876 | Blender MCP | one client at a time |

## Folder layout of an install

```
<root>\
  Panel\        Local-Brain: panel.py (loader), panel.html (the page), parts\ (the code), ui\ (page scripts),
                plugins\ (built-in add-ons), pipelines\, staff\, features.json, capabilities.json, credits.json,
                GUIDE.md; private at run time: panel-config.json, site.json, nodes.json, phone.json, remote.json, users.json
  Neuron\       the helper-PC app (Neuron\Neuron\neuron.py + profiles\), setup .bat files, the Linux port
  Brainstem\    the off-site controller app
  Android\      the phone / wall-panel app (app.html in a WebView shell, built by build_apk.py without Gradle)
  Tools\        scripts: Run-Queue.ps1 (asset queue), Blender h3d_*.py, callosum.py, localbrain_mcp.py, smoke.py, tests\
  Agents\       agent prompts (tasker, runner, checker, coder, devcoder, unitycoder, firmware, helper, shop)
  Queue\        the asset queue: Inbox\, State\<asset>\, Queue-Log.txt; a file named PAUSED pauses it
  Assets\       finished assets by set
  Claude-Tasks\ the runner mailbox: in\ (running\, failed\, done\), out\
  Callosum\     the board: chats\<name>.json, one file per chat or job
  Library\, Vectors\   libraries for retrieval and their index
  Logs\         panel\panel.log, llama.log, comfy.log, runner.log, ...
  Keys\         the hub's signing keys (never copied, never in git)
```

# 3. Architecture of the hub

![Inside the hub: the loader, the part layers, the four doors and the programs it drives](images/hub-architecture.svg)

## One process, many parts

{{code: Panel/panel.py | The whole loader. Compiling with the real path keeps tracebacks pointing at the part file and line.}}

Rules that follow from this design:

- **Order is meaning.** Parts load by file name: `00_core` defines the basics, `05_ext` the extension points, `10`-`89` features, `90_web` the HTTP handler, `94_addons` loads plugins, `94z_update_gate` must load after every other part, and `95_remote_dispatch_main` starts the servers. A new feature that must see everything goes late (`94x_...`); one that later parts build on goes early.
- **One namespace.** Every top-level name is global to every part. `Tools\smoke.py` keeps the full list in `Panel\parts\names.txt` and fails when a name appears or disappears without `--accept-names`, because two parts defining the same name would silently overwrite each other.
- **Wrap, don't edit.** A later part keeps the old function under a new name, defines a new one with the same name and calls through. Everything that calls the function by name picks up the new behaviour at once.
- **Demo mode.** `python panel.py --demo` simulates hardware and services so the page and every route can be tested on any computer. The smoke test runs it in a throw-away root.

{{code: Panel/parts/89zzzz_callosum.py#L83-L91 | The wrap pattern: the Callosum board stops work going to a card a chat holds, without touching the card-claim code in 89zzz_cards.py.}}

## Extension points

New features never grow the HTTP handler's if-chain. They register:

{{code: Panel/parts/05_ext.py#L1-L42 | Panel\parts\05_ext.py: the one official way to plug in. Plugins get the same calls through an api object.}}

A whole feature wired in usually looks like this (hand-off files, from `90l_handoffs.py`):

```
ext_route('GET', '/api/x/handoffs', ho_get)            # fn(handler, args) -> dict
ext_route('POST', '/api/x/handoffs', ho_post)          # POST args = the JSON body
ext_door_route('POST', '/neuron/x/handoff', ho_door)   # on the node door, port 8191
ext_runner_tool('handoffs', lambda req: ...)           # {"tool":"handoffs"} in Claude-Tasks\in
ext_page_script('/x/handoffs.js')                      # <script> added to the panel page
ext_background(ho_loop)                                # a loop started with the panel's own
CHAT_TOOLS['handoff_read'] = {'fn': _ho_t_read, 'desc': 'Read one handoff entry ...', 'params': {...}}
```
Caption: Routes on the panel and the node door, a runner tool, a page script, a background loop and a chat tool.

## State, threads and logging

- **Configuration** lives in `CFG` (loaded from `panel-config.json`) with defaults set by each part through `CFG.setdefault(...)`; install facts (owner, hub and PC names, shares, install style, look) live in `SITE` (`site.json`, read with `site('a.b')`). Chapter 13 lists every config key the code reads.
- **Writes are atomic:** `save_json()` writes a temporary file and `os.replace`s it.
- **Threads:** `ThreadingHTTPServer` for each door, plus background loops registered with `ext_background` (hardware sampling, the runner, the queue watcher, node bookkeeping, backups, the update gate ...). Shared dictionaries are guarded by module locks (`NODE_LOCK`, `PHONE_LOCK`, ...).
- **Logs:** `plog()` appends to `Logs\panel\panel.log`; each service keeps its own log next to it, shown live on the Services page.

## The page

`panel.html` is one large page (about 250 KB) with vanilla JavaScript. Later looks and features never edit it: scripts in `Panel\ui\` (`h_shell.js` the shell and page list, `x_*.js` one per feature) are added with `ext_page_script` and restyle or extend it, keeping the same element ids and handlers. Five looks exist (Plain dark, Plain white, New, Redoubt, Synthwave, plus Classic); each window remembers its own.

# 4. Every part, one line each

Generated from the header comment at the top of each part file in the live branch. Staged branches add more parts (chapter 16).

{{include: _gen-parts.md}}

# 5. The web server and the four doors

## The front door: `Handler.gate()`

Every request to the panel passes one gate before any route runs:

{{code: Panel/parts/90_web.py#L1-L17 | Panel\parts\90_web.py: the rules of the front door, as written in its header.}}

Sign-in is a PIN per account (the owner PIN unlocks everything). Five wrong PINs lock that source out for 15 minutes, across every door. Sessions are cookies of which only hashes are stored (`lan-sessions.json`).

## Node door (8191)

A second small server that knows only `/neuron/*` paths: `/neuron/ping`, `/neuron/beat` and the extension door routes (`/neuron/x/...`, `/neuron/g/...` for picture and paint results). It is the only part of Local-Brain open to the home network by default. Chapter 6 covers what travels over it.

## Remote door (8192)

{{code: Panel/parts/95_remote_dispatch_main.py#L1-L5 | The remote door: device keys hashed with SHA-256, a fixed list of operations, never settings, keys or files.}}

## Phone door (8193)

{{code: Panel/parts/88_phone.py#L1-L20 | The phone door: pairing once at home, then every message encrypted and authenticated (v1 shared key, v2 phone-held key with a signed handshake).}}

The pure-Python crypto lives in `88_phone.py` (ChaCha20-Poly1305, RFC 8439) and `87b_phone_crypto.py` (P-256 ECDSA verify and ECDH). Each request carries a time and a one-time id; replays and stale times are refused. What a phone may do is a short list of **ops** (chapter 17), and a **status panel** (wall display) is a paired device with an even shorter, read-only list that works only on the home network.

# 6. Neurons: the helper PCs

![The heartbeat: the Neuron always calls, the hub only answers](images/heartbeat.svg)

A Neuron is one Python file (`Neuron\Neuron\neuron.py`, about 170 KB, version 2.16.0 in the live branch) plus a **profile** (`profiles\<name>\profile.json`) that says what that PC does: which engines it runs (LM Studio, ComfyUI, Blender), which models, its heat limits, when to pause (Unity, Blender, Steam running), and which actions it allows. It serves its own window on `127.0.0.1:8195` in the same look as the panel. The storage profile (Cortex) adds drive health, the cluster share, backups and the asset mirror.

## The heartbeat

{{code: Neuron/Neuron/neuron.py#L1610-L1629 | neuron.py, beat_body(): what a Neuron reports every few seconds.}}

On the hub, `node_beat()` validates the id, records the PC (a new PC waits for approval when "ask me before a new node joins" is on), stores the results of earlier commands, and returns whatever commands are waiting for that PC.

{{code: Panel/parts/70_nodes.py#L462-L481 | 70_nodes.py: commands are signed for one PC, one command id and a 15-minute expiry, and only actions the PC listed itself are accepted.}}

## Signed commands

The hub signs each command with its RSA key (the private half never leaves `Keys\`; each Neuron holds only `hub_pub.json`). The Neuron verifies with plain integer maths, then refuses a command for another PC, an expired one or one whose id it has already seen:

{{code: Neuron/Neuron/neuron.py#L618-L644 | neuron.py, sig_ok() and signed_body(): PKCS#1 v1.5 over SHA-256 without a crypto library; compare_digest avoids timing leaks.}}

Neuron updates are signed the same way, so a PC installs only code that came from its hub. Idle Neurons update themselves when "Update Neurons automatically" is on. Admin-level actions (GPU power limits) go through a separate admin helper with an allow-list; everything else runs as the normal user.

## Work on a Neuron

- **Chat:** the hub calls the Neuron's own engine (LM Studio's OpenAI-style server) directly, at the address the heartbeat came from, never at an address written inside the beat.
- **Pictures, views, shapes, paint:** the asset queue writes one job file per picture; the hub hands the last unclaimed jobs to Neuron cards while the hub card works from the front. The Neuron downloads a pack from the hub, runs ComfyUI, and uploads the result to the node door. A job that fails or takes over 45 minutes is taken back.
- **Blender builds, Glia jobs, runner commands:** PowerShell jobs of up to about 20 000 characters, signed, one per PC (a second only on a PC with spare resources).
- **Handoff sync** shows the data pattern: the Neuron sends only a fingerprint (`sha`, size, entries, time) of its `HANDOFF.md`; the hub asks for the file when its copy differs.

## Adding a PC

`Neuron-Setup.bat` from a USB stick (or `LocalBrain-Setup.exe` for someone else's PC, built by `Make-LocalBrain-Setup.bat`). The new PC finds the hub by itself (at home or over Tailscale) and shows a 6-digit code; the owner accepts it on the hub's Neurons page when the codes match. A Linux port of Neuron (installer, systemd service, mounts) exists in the live branch.

# 7. Sharing the work

## The runner: a mailbox on disk

![The runner: requests are files, one lane per PC](images/runner.svg)

AI chats (Claude Code on any PC, cloud sessions, scripts) cannot call Python on the hub, so they drop a JSON file into `Claude-Tasks\in\` and read the answer from `out\` under the same name. A file is taken only when its size holds still and it parses; it is moved to `in\running\` with `os.replace` before it runs, so it can never run twice. After a restart, anything left in `running\` goes to `in\failed\` with a note and is not re-run.

{{code: Panel/parts/60_swaps_runner_plans.py#L1091-L1125 | 60_swaps_runner_plans.py, runner_loop(): one lane per PC, order kept, a busy lane holds its queue.}}

Every runner tool is listed in chapter 17. Examples: `{"tool":"callosum"}` (the board), `{"tool":"node_run","pc":"AM5-PC","ps":"..."}` (a PowerShell job on a PC), `{"tool":"selftest"}`, `{"tool":"cards"}`, `{"tool":"voxplan","action":"make","request":"..."}`. The runner also recognises Unity builds (`-projectPath` in the script) and allows 1 to 3 at once per PC from its cores, RAM and disk, never two of the same project.

## GPU slots and per-card claims

Work is held per card, not per PC (`89zz_gpuslots.py`, `89zzz_cards.py`): a picture, view, shape or paint job claims one card on one PC through `card_hold(nid, n, rec)`, so a PC with two cards runs two jobs. On the live branch, holds can also name parts of a PC (`unity`, `cpu`, `lmstudio`); the staged `per-part-holds` branch goes further.

## The Callosum board

![The board: one file per chat or job; holds are checked before work starts and before an update goes in](images/callosum.svg)

Every Claude chat and every Local-Brain job that uses a PC or card writes one JSON file in `Callosum\chats\`. One file per writer means no two writers ever save over the same file. A hold counts until its end time plus 15 minutes; stale rows count as free.

```
{"chat": "kc-m2", "pc": "hub-pc", "doing": "build + test",
 "holds": ["storage:unity"], "since": "2026-11-26T15:02-05:00",
 "done_by": "2026-11-26T15:45-05:00", "note": ""}

python Tools\callosum.py list
python Tools\callosum.py claim my-chat storage:unity am5:5060 --doing "walk test" --mins 25
python Tools\callosum.py release my-chat
```
Caption: A board file and the command-line tool. A claim on something already held says who has it and claims nothing.

## Glia: work that is not AI

`89zzzzz_glia.py` adds job lanes for compiles, renders, encodes and chores: a job is split into parts, each part goes to a free PC that has the needed program, results come back as files, and failed parts are retried. Recipes live in `Panel\glia\recipes\*.json`. The staged branches add a render farm, transcoding, Unity CI, drive health, backup checks, code checks and game servers on top (chapter 16).

## Status: who is doing what

`89zzzzzz_status.py` builds one view of every PC (job, step, model, percent, time left); `89zzzzzza_activity.py` adds work Local-Brain did not hand out itself (scripts a chat started, scheduled tasks, .bat windows), classified as work, "also running" or "always on". Long scripts register a proper name with `Tools\activity.py run --name ... -- <command>`.

# 8. The AI side

## Which model answers

![Tiers: each answer is checked before a more expensive tier is tried](images/tiers.svg)

Every chat message gets an effort (light, medium, hard) from a word-list cheat sheet or the user's choice. "Local first" tries the local chat AI; if the answer fails a check (empty, refused, or a second model rejects it) it climbs to a free hosted model and, only in Hybrid, to a paid plan. Light questions may go to a Neuron while the hub is busy. Each step is logged (AI tools page) and every online request is counted against the exact model that answered (Usage page). **Local only** blocks every online model, web search, download and outside connector.

| Name in the code | What it is |
|---|---|
| Minerva | the everyday local chat model: llama.cpp on the hub's 12 GB card (a 30B mixture-of-experts model, about 3B active per token, spilling into system RAM) |
| Thoth | the big local model (gpt-oss-120b on the 24 GB card, about 11 tokens/s); may ask Claude a capped number of questions a day and search the web |
| Switchyard | a router over free online services (Google AI Studio, NVIDIA, OpenRouter free, Groq, Cerebras) |
| Seats | Board Room participants: local models, Neurons, free services, and plan-backed CLIs (Claude Code, Antigravity models, Codex) |

## Retrieval, memory, projects

The **Library** keeps per-project libraries (folders read in place, pasted notes, transcripts) and the offline reference books (Kiwix). Before an answer, the chat finds matching passages by words or by meaning (embeddings in `Vectors\`) and sends only those. **Memory** is one fact per line, sent with every chat when on; projects have their own instructions, memory, files and a project page the chat reads first. Chats are saved, logged line by line and archived by themselves; `/archive` files a pasted chat under the right topic, keeps the files it names and adds a hand-off entry.

## Agents, skills, tools

Agents (`Agents\*.md` prompts) run a loop of think, tool, read. Anything that changes something waits for an **Allow** (once, for N minutes, repeating or daily). Skills are reusable instructions picked per message. The local chat model can call chat tools (chapter 17), the built-in browser (Edge over the DevTools protocol, reading free, every click or keystroke asks first), PC help (Windows UI Automation, a red bar while it works, Pause/Break stops it) and MCP servers (`89d_mcp.py`, JSON-RPC over stdio). `Tools\localbrain_mcp.py` is the other direction: an MCP server that lets Claude Code, Antigravity and other agents use Local-Brain's tools.

## Board Rooms

`90s_room.py`, `90u_board.py`, `90v_room_cmds.py`, `90x_room_tools.py`: saved rooms where the owner and several AI seats talk together. Seats on plans answer at the same time. With **Tools** on, plan seats work in the room's project folder; each command or file change shows a card (Allow once, Allow for this session, Deny; no answer in 30 minutes means no). Commands written alone on a line (`CANON`, pulls of playtest files ...) run through a registry add-ons can extend.

# 9. Making things

## The asset queue

![The asset queue: picture, cut-out, check, views, shape, Blender, paint](images/asset-pipeline.svg)

`Tools\Run-Queue.ps1` (a large PowerShell script) builds queued assets end to end; the panel watches and steers it (`25_asset_queue_styles.py`, the 3D add-on in `Panel\plugins\3d-asset-pipeline\`). Styles keep a set consistent (the words added to every prompt, what to keep out, which files to build). The **Make** page turns one sentence into an asset list. Each asset: picture (Qwen-Image or its 4-step Lightning version on the 24 GB card, or a Neuron), cut-out, a check against the concept by the vision model (up to 3 redraws), back and side views, a 3D shape (Hunyuan3D on the hub, Pixal3D and TRELLIS.2 on modern cards, TripoSG on a second card), the Blender build chain (`Tools\h3d_*.py`: clean-up, game mesh, voxels, rig, texture) and the 6-view paint. Finished assets land in `Assets\<set>\<name>\` and sync to the storage PC.

## Other makers

- **Pictures** (one at a time, with the check and redraw), **Studio** (video, music, sound effects on whichever PC has the model), **Cards** (a trading-card maker: writes, draws and lays out a card), **Voxel plans** (a writer model plans a voxel model, a checker reviews it, the voxel kit builds it on a Neuron).
- **Code** page: real terminals (xterm.js) running Claude Code or OpenCode in a project folder.
- **Pipelines** (`92_pipelines.py`): user-defined step lists in `Pipelines\<id>\pipeline.json` (read files, ask the local AI, look at pictures, save notes, post to a room, wait for OK).

# 10. Phones, the wall panel and Brainstem

- **Phone app** (`Android\`): a WebView shell (`MainActivity.java`) around `assets\app.html`, built with `Android\src\build_apk.py` (no Gradle; `--lite` makes the small build for 32-bit tablets). Pairs with an 8-character code, locks with fingerprint or PIN, shows chat, saved chats, graphs for every PC, the queue, Board Rooms. A lent phone takes small night jobs with its own small model.
- **Status panel** (the wall display): the same app in a view-only mode, paired from the hub, no screen lock, home Wi-Fi only. The hub can reload it, switch its screen and page, and (live since Dec 8) update it silently over network ADB. It shows the cluster on one screen: GPU strip, queue, drives, runner, usage rings, a 7-day strip, power, red alert, spoken warnings in Local-Brain's own voice (`94e_voice.py`, a local TTS in its own venv).
- **Brainstem** (`Brainstem\brainstem.py` + `brainstem.html`): a small Windows app for a laptop away from home. Pairs like a phone, talks through the phone door over Tailscale, and can approve Board Room tools, agent tasks and code changes with a separate approve PIN (`94b_brainstem.py`).

# 11. Updates

![The update gate: nothing running is cut off](images/update-gate.svg)

A restart of the one panel process used to cut off work. The **update gate** (`94z_update_gate.py`) makes every restart a hand-over:

{{code: Panel/parts/94z_update_gate.py#L18-L31 | The four conditions of the gate, from the part's own header.}}

{{code: Panel/parts/94z_update_gate.py#L345-L375 | The hand-over: compile first, start the new copy with a token, wait for its ready file, then quit. A copy that fails to load leaves the old one running.}}

Runner jobs that only wait on another PC (`node_run`) are carried over to the new copy (`"carried_over": true` in their answer). Updates come from three places: files changed on disk (seen within about 45 s once they stop changing), a queued merge (`Tools\Merge-When-Idle.bat <branch>`, smoke-tested first, merged at the gate), and the GitHub release updater (`87_updates.py`: download, check, smoke-test, swap at the gate). `Hold-Updates.bat` holds everything for testing.

# 12. Add-ons, plugins, pipelines and install styles

- **Install styles** (`85b_style.py`): `solo` (one PC), `home` (plus helper PCs and a share), `studio` (plus the asset tools and add-on packs). Hiding only hides pages; routes and data stay.
- **Built-in add-ons** in `Panel\plugins\<id>\` (3D asset pipeline, game playtest, voxel studio): `plugin.json` plus `plugin.py` with `setup(api)`, optional `parts\` loaded as extra panel parts, page scripts. On for a hub from before the styles, off on a new install until ticked.
- **The owner's own plugins** in `<root>\Plugins\` arrive switched off and have the same rights as Local-Brain.

{{code: Plugins/_example-plugin/plugin.json | A plugin manifest: id, api level, which app, what it needs and its permissions.}}

{{code: Plugins/_example-plugin/plugin.py | The example plugin: one route, one page script, one tab, its own saved setting.}}

# 13. Configuration and data files

## Private files (shape only)

| File | Shape (never the values) |
|---|---|
| `Panel\panel-config.json` | the `CFG` dictionary: switches, limits, chosen models, provider keys the owner added |
| `Panel\site.json` | install facts: `owner` (name, account id, old nicknames), `hub` (name, host), `pcs` (each PC's role), `storage` shares, `install.profile`, `ui.look`, `phone.away`, `panel.away`, `release` words |
| `Panel\nodes.json` | remembered Neurons: id, name, first/last seen, last address, approved |
| `Panel\phone.json`, `remote.json` | paired devices: id, name, key (phone) or key hash (remote), last use, daily counts |
| `Panel\users.json`, `lan-sessions.json` | accounts with PIN hashes; signed-in sessions as cookie hashes |
| `Keys\` | the hub's RSA signing key, the phone-app signing key, backup material |
| `Neuron\Neuron\hub.json`, `hub_pub.json`, `neuron.ini` | a Neuron's pairing, the hub's public key, its own id and name |

## Every config key the code reads

These are the `CFG.get('...')` keys in the live parts and add-ons (defaults are set in code with `CFG.setdefault`):

{{include: _gen-cfg.md}}

# 14. Build, run and test

## Run it

1. Python 3.11 (the embeddable build is enough). Nothing to `pip install` for the hub or Neuron.
2. Start: `Panel\Local-Brain.bat` (or `Start-Panel.ps1`, or `Local-Brain.exe`, a small window app built by `Tools\Build-Local-Brain-Exe.bat`). It opens `http://127.0.0.1:8190`.
3. Try it without hardware: `python Panel\panel.py --demo` (add `--port 8290` to run beside a real one).
4. A first-run page asks the account name, PIN, tier, backup target and features. The installers in `Local-Brain-Setup\` (Setup.bat, `setup\Install-Hub.ps1`) set up a fresh hub, download the third-party programs (ComfyUI, llama.cpp, Kiwix, ffmpeg ...) and models, and never ship them.

## Test it

```
python Tools\smoke.py Panel            :: parse every part, check names.txt, start a demo panel in a temp root,
                                       :: GET every route, node --check the page scripts, run the self-test
python Tools\run_all_tests.py          :: every Tools\tests\**\t_*.py / .ps1 / .js not in skip-in-run-all.txt
python Tools\run_all_tests.py staff    :: only tests whose name contains "staff"
python Tools\tests\kiosk-panel\t_kiosk_app.py   :: a real browser draws the wall panel against a fake cluster
```
Caption: The test entry points. About 105 test files cover the features; most build a fake namespace or a demo panel and never touch live folders.

## Build the pieces

| What | How |
|---|---|
| Public setup folder | `Tools\Build-Setup-Folder.ps1` copies only an allow-list, then refuses the folder if `Tools\scrub_check.py` or `Tools\build-private.txt` finds anything private |
| Phone / wall app | `python Android\src\build_apk.py` (and `--lite`) |
| Neuron installer for another PC | `Neuron\Make-LocalBrain-Setup.bat` |
| Brainstem installer | `Tools\Make-Brainstem-Setup.bat` |
| Linux Neuron | `Neuron\Neuron\install.sh` from the Linux port |

## How changes are made (the house process)

Every change is built on its own git branch, logged, tested with its own `t_*.py`, reviewed by a second model family, and merged by the owner; the update gate then applies it. Several AI chats share the cluster, so each claims what it uses on the Callosum board first and never restarts the hub itself.

# 15. Rebuilding it from scratch

The order that keeps every step testable, for a model rebuilding the system:

1. **Core and loader:** `panel.py`, `00_core.py` (paths, `CFG`, `plog`, atomic JSON), `05_ext.py`. Test: demo start, one route.
2. **Web server and gate** (`90_web.py`): Host/Origin/Sec-Fetch checks, PIN sign-in with lockout, routes via `ext_handle`. Test: cross-site requests refused.
3. **Hardware and services** (`10_...`): `nvidia-smi` and CPU readers (simulated in demo), start/stop/watch ComfyUI and llama.cpp with logs.
4. **Chat** (`30`, `40`, `55`): one chat path to the local model, saved chats, then tiers and checks, then retrieval.
5. **Node door and Neuron** (`70_nodes.py`, `neuron.py`): heartbeat, approval, then RSA-signed commands with expiry and replay protection, then self-update.
6. **Runner mailbox** (`60_...`): in/running/out/failed, lanes per PC, restart rule.
7. **Card claims and the board** (`89zz`, `89zzz`, `89zzzz`, `Tools\callosum.py`), then **Glia** and **Status**.
8. **Asset queue** (`Run-Queue.ps1`, `25_...`, the 3D add-on) and the Blender chain.
9. **Phone door** (ChaCha20-Poly1305, then the v2 handshake), the app, the status panel ops.
10. **Update gate** last among the core, because it must know every busy signal the other parts expose (`ext_busy_check`).
11. Add-ons, pipelines, Board Rooms, the staged features as needed.

> [!TIP] Keep the four invariants: the hub never calls a Neuron; nothing private ships (run `scrub_check.py`); every new top-level name goes through `names.txt`; nothing restarts the hub except the gate.

# 16. Staged on December 8 (not live)

![The staged branches, grouped by area](images/staged-map.svg)

> [!STAGED] Everything in this chapter was built and tested on its own branch on December 8, 2026 and is **not merged** into the live branch. Several branches build on each other (for example `staff-process` contains `staff-2`, which contains `staff` and `dendrites`; `non-ai-workloads` combines the Glia workload branches; `update-20261208-1811` bundles `no-1660` and `gemini-bridge`). In the repo bundle each one is a branch named `staged/<name>`, committed on top of `main` (the live snapshot).

{{include: _gen-staged.md}}

## The main staged features in plain words

- **Cluster scheduling ("k8s" rounds 1 and 2):** a crash-proof to-do list for the update gate, automatic restarts of failed work, placing a job on any PC that fits, moving work off a dead PC, "why is this waiting" lines and "Rest this PC".
- **Per-part holds:** the board books parts of a PC (Unity slots, CPU shares) rather than the whole PC; whole-PC holds need a reason.
- **Retiring a card:** `no-1660` hides an unstable display card from every compute program (a CUDA mask, a permanent board hold, an in-use alarm); `vision-to-thin` moves picture questions to LM Studio on another PC; `schedule-crop` makes the schedule reader find and cut out one row of a photographed roster before reading it.
- **Glia workloads:** render farm (Blender frames over the cluster), transcode (video encode in chunks, texture compression, mesh LODs), Unity CI, drive health (SMART), backup verification, code checks and dedicated game servers, each with a page, a staff job and tests.
- **AI staff and planning:** a Staff tab where AI "employees" are hired with a job, a model, permissions and a reviewer, take real tasks and report to an inbox; **Dendrites** branch a Board Room plan out to the best-fit seats and have another model family check each branch; `staff-process` replaces role-play prompts with job steps, done-when lines and real tools. A panel-wide **Simple mode** comes with it.
- **Overnight self-check and owner rules:** `triage-and-taste` reads its own logs and crashes nightly and learns the owner's preferences, through the **AI router** (`ai-router`), which tracks how much each free service has left and fails over between them.
- **Screens:** remote desktop for every PC (a streaming server on each PC, a web gateway on the hub, a panel tab, the phone app and Brainstem), home network and Tailscale only.
- **Needs You:** when anything waits for the owner's click (a Claude Code prompt via a hook, a Board Room tool card, an agent Allow, a code change), the wall panel shows a pop-up and speaks one line; plus the wall layout 2.7.44, and a **wall remote** (`kiosk-remote`, wall app 2.7.45): a web remote on the node door to switch the tablet's tabs, rotation, brightness and night mode.
- **Gemini:** a review desk (an MCP bridge a hosted Gemini can read for review, never write jobs), a Blender bridge (headless Blender driven through 11 fixed tools), and the Gemini API as a chat brain with spend guards.
- **Video eye:** a local video model checks game test videos, with a benchmark against a hosted model.
- **3D:** Blender paint clean-up options, prop prompt tuning, and a lighter retry when 3D runs out of memory.
- **Plug-ins:** an inbox that collects tool ideas from chats, a writers' room (writer, critic, canon keeper), foliage recolouring, a voxel twin of any model, and a Unity test loop.

# 17. API reference (generated)

## Panel routes registered by parts

{{include: _gen-routes.md}}

## Node door routes

{{include: _gen-door.md}}

## Runner tools

{{include: _gen-runner.md}}

## Chat tools the local model may call

{{include: _gen-chat-tools.md}}

## Phone, wall panel and Brainstem ops

{{include: _gen-phone-ops.md}}

## Neuron actions

A Neuron accepts only actions on its own list; these are the names in `actions_list()`:

{{include: _gen-neuron-actions.md}}

# 18. Words used in this brief

| Term | Meaning |
|---|---|
| Hub | the PC that runs Local-Brain |
| Neuron / node | a helper PC running the Neuron app; Cortex = a Neuron with the storage profile |
| Part | one file in `Panel\parts\`, loaded in name order into one namespace |
| Door | one of the hub's small servers: panel 8190, node 8191, remote 8192, phone 8193 |
| Heartbeat / beat | the Neuron's status POST every few seconds; the reply carries its commands |
| Runner | the `Claude-Tasks` mailbox worker; a lane is one PC's queue |
| Callosum board | `Callosum\chats\*.json`: who holds which PC, card or part, until when |
| Hold / claim | a booking of a card or part; stale 15 minutes after its end time |
| Glia | job lanes for non-AI work split over free PCs |
| Tier | Local, Free or Hybrid: how far a job may reach for help |
| Seat | one AI participant in a Board Room |
| Update gate | the part that applies updates by hand-over when nothing would be cut off |
| Status panel / kiosk | the wall display running the phone app in view-only mode |
| Brainstem | the off-site laptop controller |
| Staged | built and tested on a branch, not merged into the live branch |

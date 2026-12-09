# Neuron: design and build spec (v3: remote door groundwork now, VPS later)

Written by Fable on 2026-11-11 for the build session (Opus). Read `Panel\NEURON-BRIEF.md` first: it has the owner's decisions. This file says how to build it. Where this spec and the brief disagree, the brief's "Decided" list wins and the builder should say so.

---

## 1. The system in one picture

```
   NODE (any PC)                                  HUB (Dell, Local-Brain)
 +---------------------------+                 +------------------------------+
 | Neuron (neuron.py)        |  beat every 5 s | node door  0.0.0.0:8191      |
 |  UI  127.0.0.1:8195       | --------------> |  /neuron/beat  /neuron/ping  |
 |  profile + plug-in        | <-------------- |  (reply carries commands)    |
 |                           |                 |                              |
 | engine (LM Studio :1234)  | <-------------- | chat calls go straight to    |
 |  OpenAI-style API         |   chat requests | the node's engine            |
 +---------------------------+                 | panel + API stay 127.0.0.1   |
                                               +------------------------------+
```

- **Neuron only makes outbound calls to the hub.** It opens no port of its own on the LAN. Its UI is 127.0.0.1 only. The only port a node opens is its engine's (LM Studio 1234), by its setup script.
- **The hub opens one new port, 8191, the "node door".** The full panel on 8190 stays on 127.0.0.1 (`CFG['lan']` stays off; do not use it for this).
  (Corrected Nov 26, audit A22: it started with two paths; it now serves about twenty, all in `Panel\parts\80_node_updates_power_cards.py`
  (`/neuron/beat`, `ping`, `pubkey`, `manifest`, `bundle`, `chat`, `ws`, `picture`, `file/<id>`, `admin`, `admin_result`) plus the
  extension routes added by other parts (`/neuron/g/*` for picture / Blender / help jobs, `/neuron/x/put`, and `/neuron/x/panel`,
  which relays a Neuron window's Chat tab into the panel: only from an accepted, online Neuron and only for the paths listed in
  `90a_nodeui.py`; the workspace PIN is checked by the panel as always). A new route must check its caller the same way.)
- **Commands to a node ride back on the heartbeat reply.** The node runs only actions its own profile declares. There is no "run this command" path.

## 2. Decisions and why

| Question | Decision | Why |
|---|---|---|
| What is Neuron written in? | Python, standard library only, same as `panel.py` | Shares code and habits with Local-Brain; plug-ins are plain Python; one codebase for Arm and x64 |
| How does it run with no Python on the PC? | The **python.org embeddable package** carried in the Neuron folder: `python\arm64\` and `python\amd64\`. `Neuron.bat` picks by `%PROCESSOR_ARCHITECTURE%` and downloads the right one if it is missing | No installer, runs from any drive letter, about 12 MB each. Builder: confirm the exact arm64 and amd64 embed zip URLs for one pinned 3.12.x or 3.13.x version on python.org before writing them in |
| What is the window? | The same as Local-Brain: Edge in app mode (`msedge --app=http://127.0.0.1:8195`), read how `Start-Panel.ps1` does it and copy that | Same feel, no GUI toolkit |
| Who connects to whom? | Node -> hub heartbeats. Hub -> node engine for work | Node needs no inbound port for Neuron itself; works the same for every engine |
| How does a node find the hub? | In order: the saved address in `neuron.ini`; the hub's PC name (`hub-pc`); a UDP broadcast on 8191 that the hub answers; a box in the Neuron UI to type it | Zero typing in the normal case |
| Joining | Open, no key (the owner's choice). The hub has a switch **"Ask me before a new node joins"**, default OFF | Keeps his choice; gives a one-click guard for later when other people's PCs are on the LAN |
| Per-PC differences | A **profile** folder: `profile.json` plus an optional `plugin.py` | The base app never changes per machine |

**Safety rules built into the protocol (keep all of them):**
1. The hub takes a node's address from the **connection's source IP**, never from the message body. A message cannot point the hub at some other host.
2. The node door accepts only `POST /neuron/beat` and `GET /neuron/ping`, bodies up to 64 KB, JSON only. Everything else is 404. It never returns keys, settings, chat history or file contents.
3. The hub sends a node only: chat messages for it to answer, and action names from that node's own declared list.
4. Hosted-service keys never leave the Dell.
5. A node on battery gets no work unless its profile says `work_on_battery: true`.

## 3. Files

**On the node (USB stick or `C:\Neuron`):**
```
Neuron\
  Neuron.bat               launcher: finds/downloads Python for this CPU, starts neuron.py, opens the window
  Stop-Neuron.bat          stops neuron.py (not the engine)
  neuron.py                the base app (one file)
  neuron.html              the UI (one file)
  neuron.ico               icon
  neuron.ini               made on first run: node id (GUID), name, hub address, profile name, UI port
  python\arm64\ , python\amd64\
  profiles\
     surface-lmstudio\ profile.json, plugin.py (optional), setup.bat
  logs\neuron.log
```
`Neuron.bat` uses `%~dp0` everywhere so it works from any drive letter. All state lives inside the Neuron folder.

**On the hub (Dell):**
- `Panel\panel.py`: node door, node registry, node chat, Neurons API.
- `Panel\panel.html`: a **Neurons** tab.
- `Panel\nodes.json`: remembered nodes (id, name, first seen, approved, served count, notes).
- `C:\LocalAI\Neuron\`: the build output. Copying this folder to a stick IS the install.
- `Tools\Install-NodeDoor.bat`: adds the firewall rule (admin, run once by the owner).

## 4. Protocol (version 1)

### 4.1 Heartbeat: `POST http://<hub>:8191/neuron/beat`
```json
{ "v": 1, "id": "<guid>", "name": "SURFACE", "neuron": "1.0",
  "os": "Windows 11", "arch": "ARM64", "profile": "surface-lmstudio",
  "roles": [ { "role": "chat", "engine": "lmstudio", "port": 1234, "path": "/v1",
               "models": ["neuron-chat"], "state": "ready", "busy": false,
               "ctx": 8192, "tps": 21.4 } ],
  "hw": { "cpu": 12.5, "ram_used": 9.1, "ram_total": 16.0, "gpus": [], "battery": 100, "on_battery": false },
  "actions": ["restart_engine", "load_model"],
  "results": [ { "cmd": "c17", "ok": true, "note": "engine restarted" } ] }
```
Reply:
```json
{ "ok": true, "hub": "HUB-PC", "accepted": true, "beat_s": 5,
  "commands": [ { "cmd": "c18", "action": "load_model", "args": { "model": "qwen/qwen3-8b" } } ] }
```
- `state`: `ready`, `down`, `starting`. `busy` is true while the node knows it is answering.
- `accepted: false` means waiting for approval; the node keeps beating and shows "Waiting for Local-Brain to accept this node".
- The hub marks a node **offline after 20 s** without a beat. It keeps the node in `nodes.json`.
- Unknown fields are ignored on both sides, so later versions can add things.

### 4.2 Ping: `GET /neuron/ping` -> `{"hub":"HUB-PC","v":1}`
### 4.3 Discovery: UDP 8191
Node broadcasts the bytes `NEURON?`. Hub answers `LOCALBRAIN 8191` to the sender. The node then uses the reply's source IP.

### 4.4 Work: chat
The hub calls `http://<node source ip>:<role.port><role.path>/chat/completions` with the usual OpenAI-style body, `model` = the first of `role.models`. Streaming is the same as the hosted services. Timeout 300 s; first-token timeout 60 s; on failure mark the role `down` until the next good beat.

## 5. The base app (`neuron.py`)

Threads: `beat_loop` (find hub, send beats, run returned commands), `hw_loop` (CPU, RAM, battery, GPUs), `engine_loop` (poll each role's health URL every 5 s, measure tok/s from the engine's own reply when it serves), and the UI server on `127.0.0.1:8195`.

- **Hardware, no extra packages:** CPU via `GetSystemTimes`, RAM via `GlobalMemoryStatusEx`, battery via `GetSystemPowerStatus` (all `ctypes`). NVIDIA cards via `nvidia-smi` when it exists (copy `read_gpus` from `panel.py`). No card: show none. Must not crash on non-Windows, so the core can be tested in the sandbox (return blanks there).
- **No profile:** runs, beats with `roles: []`, shows status. This is the "base".
- **Profile loading:** `neuron.ini` `profile = <folder name>`; if blank, pick the profile whose `match_hostname` equals this PC's name; else none. The UI has a profile picker.
- **Actions:** built-ins `restart_engine`, `stop_engine`, `start_engine`, `load_model` exist only if the profile gives the commands for them. Plug-in actions are added by name. Every action is logged to `logs\neuron.log` with who asked (UI or hub).
- **UI API (127.0.0.1 only):** `GET /api/state`, `POST /api/action`, `POST /api/hub` (set address), `POST /api/profile`.

### 5.1 `profile.json`
```json
{ "title": "Surface (Snapdragon X Elite) - LM Studio chat",
  "match_hostname": "",
  "work_on_battery": false,
  "roles": [ { "role": "chat", "engine": "lmstudio", "port": 1234, "path": "/v1",
               "health": "/v1/models", "ctx": 8192,
               "start": ["%USERPROFILE%\\.lmstudio\\bin\\lms.exe", "server", "start", "--bind", "0.0.0.0", "--port", "1234"],
               "stop":  ["%USERPROFILE%\\.lmstudio\\bin\\lms.exe", "server", "stop"],
               "load":  ["%USERPROFILE%\\.lmstudio\\bin\\lms.exe", "load", "{model}", "--yes", "--context-length", "8192", "--identifier", "neuron-chat"],
               "before_start": [["%USERPROFILE%\\.lmstudio\\bin\\lms.exe", "daemon", "up"]],
               "default_model": "qwen/qwen3-8b" } ],
  "gpus": "auto",
  "hub_actions": ["restart_engine", "load_model"],
  "notes": "CPU chat node. Good for judging, short answers and as a spare when the Dell's chat AI is busy." }
```
Commands are lists (no shell), with `%ENVVAR%` and `{model}` filled in. `hub_actions` is the subset the hub may ask for; everything else is UI-only.
Role names reserved for later profiles: `chat`, `vision`, `picture` (ComfyUI), `rpc` (llama.cpp rpc-server), `runner`. Only `chat` is built in v1; unknown roles are shown but get no work.

### 5.2 `plugin.py` (optional)
```python
def setup(neuron): ...            # once at start; neuron.log(), neuron.profile, neuron.run(cmd_list)
def status(): return {...}        # extra fields merged into the heartbeat's "extra" and shown on the node's card
ACTIONS = {"pause_magma": fn}     # extra named actions (buttons in the Neuron UI; hub may call those listed in hub_actions)
def before_work(role): ...        # e.g. the Z440: pause Magma encoding, check the M40 is free
def after_work(role): ...
```
A plug-in that throws is logged and skipped; it must never take the base app down.

## 6. The Neuron UI (`neuron.html`)

**Copy, don't restyle.** Take from `panel.html` unchanged: the `:root` colour and font variables, the base rules, the top metric units with the Task Manager-style graphs, the card and button classes, the LCARS button colours, the log box. One file, same structure (styles, page, script).

Layout, top to bottom:
1. Header: the Neuron icon, "NEURON", this node's name, and a link pill: **Linked to Local-Brain (HUB-PC)** green / **Looking for Local-Brain...** amber / **Waiting to be accepted** amber.
2. Metric units with graphs: CPU, RAM, battery (if any), one per GPU (if any), tok/s.
3. **Role cards**, one per role: engine, state, model, requests served, last used; buttons Start / Stop / Restart / Load model (only those the profile supports).
4. **Profile** card: which profile, its notes, picker, plug-in actions as buttons.
5. **Hub** card: hub address, last beat, "Find again", manual address box.
6. Log (last 100 lines).

**Icon:** start from `Panel\panel.ico` (same cyborg brain) and make it clearly a sibling: keep the art, shift the accent colour, and add a small glowing node dot at the lower right. Sizes 16, 32, 48, 256 in one `.ico`. Show the result to the owner before using it. It is also the page's favicon and the Desktop shortcut's icon.

## 7. Hub side (Local-Brain)

### 7.1 `panel.py`
- `NODE_PORT = 8191`, `NODES = {}` (live), `NODE_FILE = Panel\nodes.json`, `NODE_LOCK`.
- `NodeDoor(BaseHTTPRequestHandler)` on its own `ThreadingHTTPServer(('0.0.0.0', NODE_PORT))`, started from `main()`; plus `node_udp_loop`. If the port is taken, log it and carry on: the panel must still start.
- `node_beat(ip, body)` -> updates the node, returns the reply with queued commands. `node_list()` for the page. `node_cmd(id, action, args)` queues a command (checks it is in that node's `actions`).
- `node_chat(node, messages, max_tokens, timeout)` and a streaming twin, modelled on `chat_once` / `stream_hosted` (no Authorization header). Counts into `usage.json` under `nodes`.
- `chat_nodes_ready()` -> online, accepted, `chat` role `ready`, not on battery, not busy.
- Config: `CFG['nodes_on']` (default True), `CFG['nodes_ask']` (default False), `CFG['node_judge']` (default True), `CFG['node_spare']` (default True).
- APIs (127.0.0.1 panel only): `GET /api/nodes`, `POST /api/nodes` (`approve`, `forget`, `action`, `test`, `settings`).
- Self-test gets a line: node door listening, N nodes online.

### 7.2 How Local-Brain uses a chat node (v1, three uses)
1. **A chat choice per node:** "Neuron: SURFACE (qwen3-8b)" in the Chat page's list, built live from `chat_nodes_ready()`. It answers directly.
2. **Judge:** in `esc_judge`, when offline or no hosted judge is available, use a chat node **before** the vision checker. A text model is the better judge. Fail-open as now.
3. **Spare:** in `chat_escalate` and the plain local choice, if the Dell's chat AI is down or restarting (the Tesla switch restarts it), answer from a chat node and say so in the reply's footer ("answered by Neuron SURFACE"). Light effort may also use a node when the local AI is busy.

Not in v1: splitting one model across PCs (RPC), pictures on nodes, sending runner jobs to nodes, other users chatting from their own PCs. The role names are reserved so these slot in later.

### 7.3 `panel.html`: the Neurons tab
A card per node, styled like the service cards: name, state dot (online / offline / waiting), address, profile title, roles with model, small CPU and RAM bars, tok/s, served count, last seen. Buttons: **Test** (sends "Say hello in five words", shows the answer and tok/s), **Use in chat**, hub actions from the node, **Approve** (when waiting), **Forget**. Above the cards: the three switches (use nodes, ask before a new node joins, use a node as judge/spare) and the hub's own address to type into a node if discovery fails.

### 7.4 Firewall
`Tools\Install-NodeDoor.bat` (self-elevating): inbound TCP 8191 and UDP 8191, **Private profile only**, named "Local-Brain node door". The Neurons tab shows a hint if the door is listening but no rule exists.

## 8. Setup script changes (`Neuron-Setup.bat`)
It already installs LM Studio, the model, the server, the firewall rule and `Start-Neuron.bat`. Add:
1. Copy the `Neuron` folder from the stick to `C:\Neuron` (or run in place if he prefers; ask once, default copy).
2. Download the embeddable Python for this CPU into `python\<arch>\` if it is missing.
3. Set `neuron.ini` profile to `surface-lmstudio` when the PC is Arm64 and LM Studio is present.
4. Desktop shortcut "Neuron" with `neuron.ico`; optional start at sign-in (ask).
5. Replace the Desktop `Start-Neuron.bat` with one that starts Neuron, which starts the engine through the profile.
Later PCs get their own `profiles\<name>\setup.bat` on this model.

## 9. Build order and checks (for Opus)

Each phase ends with its check passing. Send every file to the Dell under a new local file name and check the size there. Don't restart Local-Brain while a runner job is running.

| # | Build | Check before moving on |
|---|---|---|
| 1 | `neuron.py` core: ini, hardware, beat loop, UI server, no profile | In the sandbox with a stub hub: beats arrive every 5 s; hub down then up again reconnects; unknown reply fields ignored |
| 2 | Profile + plug-in loading, role health, actions | Stub OpenAI server as the engine: role goes ready/down correctly; a throwing plug-in is skipped; an action not in the profile is refused |
| 3 | Hub: node door, registry, `nodes.json`, UDP answer | Door returns 404 for every path but the two; 70 KB body refused; address comes from the socket, not the body; port 8190 still refuses LAN connections; panel starts with 8191 taken |
| 4 | Hub: `node_chat`, chat choice, judge, spare | With stub node: direct chat streams; judge used when offline; spare used when llama is stopped; node on battery is skipped; node dropping mid-answer gives a clean error and falls back |
| 5 | `neuron.html` and the Neurons tab | Screenshot both next to Local-Brain: same colours, fonts, buttons. Look for clipped text and empty states (no profile, no hub, no GPU) |
| 6 | Icon, `Neuron.bat`, `Stop-Neuron.bat`, setup changes, `Install-NodeDoor.bat` | `Neuron.bat` runs on the Dell from a different drive letter or folder with spaces; the Dell itself joins as a node (x64 path proven) |
| 7 | GUIDE.md section "Neurons", DEVLOG entry, self-test line | A person could add a new profile from the guide alone |
| 8 | Surface test with the owner | Stick in, `Neuron-Setup.bat`, node appears on the Neurons tab, Test answers, pull the Ethernet cable: offline within 20 s, plug in: back by itself |

**Known risks to watch:**
- The Arm64 path can't be tested from the Dell. Phase 6 proves x64; phase 8 is the first Arm run. Keep `Neuron.bat` logging to `logs\launch.log` so a failure there can be read from the stick.
- `lms` flags (`--bind`, `--yes`, `--identifier`) are from current docs and untested here; the profile holds them so they can be fixed without touching `neuron.py`.
- Windows may show a firewall prompt the first time Python listens, even on 127.0.0.1-only; the UI server must bind 127.0.0.1 explicitly.
- Edge app mode needs Edge; fall back to the default browser.
- Another Claude session has been editing `panel.py` today. Stage the current file from the Dell before editing and check its size again before committing.

---

## 10. Remote door: Local-Brain from the phone, anywhere (added 19:16)

The owner's decision: **no key on the home network, a key for anything from outside.** Outside access goes through his VPS. He wants to see Local-Brain from his phone, ask it things, check the queue and start one. The Android app comes later; the groundwork goes in now.

> **Update 19:20: the VPS part is left out for now.** the owner will add it later, after checking his notes. Build phase 9 (the door, keys, phone page; switched off by default, bound to 127.0.0.1 until a tunnel address is set in `CFG['remote_bind']`) so the groundwork is in. **Skip phase 10** and don't ask him about the VPS route until he brings it up. Test phase 9 on the Dell itself.

### 10.1 Shape
```
 phone --HTTPS--> VPS (reverse proxy, his domain, TLS) --WireGuard tunnel--> Dell  remote door :8192
```
- A **third listener**, `REMOTE_PORT = 8192`, separate from the panel (8190, local only) and the node door (8191, LAN, no key).
- **Every request on the remote door needs a key**, whatever address it seems to come from.
- It is **off by default** (`CFG['remote_on']`). Turning it on is a switch on a new **Remote** card.
- It binds to the tunnel-facing address only, and its firewall rule allows only the VPS/tunnel address. It is never port-forwarded on the router.
- TLS ends on the VPS. The key must never cross the internet over plain HTTP; the proxy redirects HTTP to HTTPS.
- Open question for the build, to settle with the owner: how the VPS reaches the Dell. Either the Dell joins WireGuard as its own peer, or the existing home-server tunnel forwards to the Dell's LAN address on 8192. See his server-migration notes; ask him which.

### 10.2 Keys (one per device)
- Remote card -> **Add a device** -> name it ("the owner's phone") -> Local-Brain shows a key once (32 random bytes, base32, grouped for typing). Only its SHA-256 is stored, in `Panel\remote.json`, with name, created, last used, last address.
- Sent as `Authorization: Bearer <key>`. Compared in constant time.
- Per-device **Revoke**. A master **Remote access off** switch.
- 5 wrong keys from one address -> that address is locked out for 15 minutes. Every remote call is logged to `Logs\remote.log` (time, device, path, result; never the key or the chat text).

### 10.3 What the remote door can do (fixed list; nothing else)
| Call | What |
|---|---|
| `GET /remote/ping` | alive + hub name (needs key) |
| `GET /remote/status` | cards and temps, services up/down, mode, what's running, Neurons online |
| `GET /remote/queue` | jobs and their stages, paused or not, last 30 log lines |
| `POST /remote/queue` | `add` (job lines, same format as `Queue\Inbox`; written as a new inbox file), `pause`, `resume` |
| `GET /remote/assets` | the last 20 finished assets: name, set, time; `GET /remote/assets/<set>/<name>/thumb` gives a small preview picture |
| `POST /remote/chat` | ask Local-Brain: `messages`, `effort`; runs the normal Local first path; streams the same way the panel does |
| `GET /remote/` | the **phone page** (below) |

**Never on the remote door:** the task runner, starting/stopping services, restart, settings, keys, model downloads, the Workspace or any file path, MCP tools, the Neuron node door. Paths are matched against the fixed list; asset names are checked against the real folder list, never joined into a path from user text.

**Spend guard:** `CFG['remote_paid']` default OFF, so remote chat climbs local -> free only unless he turns paid on. `CFG['remote_daily']` default 200 requests a day per device.

### 10.4 The phone page (works before the Android app exists)
One small page served at `/remote/`, same colours and fonts as Local-Brain, laid out for a phone: Status, Queue (with Add / Pause / Resume), Chat (with the Effort switch), Recent assets. It asks for the key once and keeps it in the phone browser's storage (wrapped in try/catch). The Android app later uses the same `/remote/*` calls, so nothing here gets thrown away.

### 10.5 Off-site Neurons (reserved, not built now)
`POST /remote/neuron/beat` with a key is reserved for a node outside the house. The hub cannot call an off-site node's engine directly, so work would have to be pulled by the node. Design that when there is a first off-site node.

### 10.6 Build phases (after phases 1 to 8)
| # | Build | Check |
|---|---|---|
| 9 | Remote door, keys, lockout, log, Remote card, phone page | No key -> 401 on every path; wrong key x5 -> locked; revoked key stops at once; paths outside the list -> 404; `../` and odd asset names refused; remote chat can't reach paid with `remote_paid` off; door off by default and panel starts with 8192 taken; phone page checked at 380 px wide |
| 10 | VPS side, with the owner (Claude can't reach the VPS): a proxy config and tunnel steps for him to apply, then a test from the phone on mobile data | Status, queue add, chat all work from mobile data; the same address without the key gives nothing; the router has no forwarded port |

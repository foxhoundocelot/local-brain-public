# BUILD-BRIEF-H2: Neuron + Cortex get the new look and the hub's own Chat

Written 2026-11-18 by the UI revamp chat (Fable) for the build model (Opus). Owner chose option A:
**a Neuron shows Local-Brain's own Chat page, relayed from the hub**, so there is one chat to maintain.
Status: design only. Nothing in this brief is built or installed yet.

## Rules that bind this job (Owner's, unchanged)

- Free and local only. Windows only. Big data on D:.
- NEVER print, copy or upload `Panel\panel-config.json`.
- Do not edit the asset-review chat's files (`claude_review*`, `mesh_check`, `needs_review`, `Tools\h3d_rig*.py`, `parts\77_faces.py`).
- Keep every existing feature working. Graphs and readouts are not changed without asking him first.
- Screenshots before and after each step. Be critical; check for obvious breakage before saying done.
- Log changes in `Panel\DEVLOG.md` and `Panel\GUIDE.md`; cross-chat notes go in `C:\LocalAI\notes-ui-revamp.txt`.
- **Wait for him to say the cluster is idle** before any panel restart and before any Neuron file is put in place.

## THE TRAP: `C:\LocalAI\Neuron\Neuron` is live

`neuron_bundle()` (`parts\80_node_updates_power_cards.py`, line 14) walks that folder every 15 s and signs whatever is in it
as the update package. **Saving a file there ships it to every Neuron and restarts them.** So:

- Build and keep all Neuron work in a staging folder: `D:\LocalAI-Build\neuron-2.10\` (make it; it needs folder access).
- Copy into `C:\LocalAI\Neuron\Neuron` only at rollout, all files in one go, after he says idle.
- First copy the current files to `C:\LocalAI\Neuron\Old\` as `neuron-2.9.6.py`, `neuron-2.9.6.html`, `chat-2.9.6.html` (that is the house pattern and the way back).
- There is no per-PC rollout in the update code: every accepted Neuron takes it. If he wants one test PC first, say so and ask how (it would need a hub-side change).

## What exists today (read before building)

- Hub panel: port 8190, this PC only (`Handler.local_only`, `90_web.py` line 13; `do_POST` refuses every non-local caller).
- Node door: port 8191, home network, class `NodeDoor` (`80_...py` ~line 1028). Extension hook: `ext_door_route(method, exact_path, fn)`; `fn(door_handler)` writes its own reply (`05_ext.py`).
- A Neuron proves itself with `node_caller(ip, X-Neuron-Id)` (`80_...py` line 978): online, accepted, same IP.
- Today's Neuron chat: `chat.html` -> Neuron `/api/hubws`, `/api/hubchat` -> hub `/neuron/ws`, `/neuron/chat` -> `node_door_chat()` (line 1015), which clones a `Handler` onto the door's socket and calls `h.chat()` with a cut-down request (3 model choices, no library, no skills, no projects).
- Neuron 2.9.6: window on `127.0.0.1:8195` (`UI_PORT`), `ok_caller()` = this PC + right Host + right Origin port. Pages: `neuron.html` (tabs built into `#pnav` from `data-tab`), `chat.html`, `help.html`, `users.html`, plus profile pages. Cortex = Neuron + `drives.html`, `health.html`, `volumes.html`, which exist TWICE: `profiles\cortex-z440\` and `profiles\_roles\storage\`. Keep both copies the same.
- Hub new look: `Panel\ui\h_shell.js/.css`, `h_chat.js/.css`, `h_agents.js`, routes in `parts\89u_shell.py`. UI files are read from disk on each request: no restart for UI edits.

## Design

Three stages. Each ends with screenshots to him and a stop.

### Stage 1: "chat only" mode on the hub (UI files only, no restart, safe any time)

`http://127.0.0.1:8190/?embed=chat` shows only the new Chat page, filling the window.

- In `h_shell.js`: when `embed=chat`, add class `lb-embed` to `<html>`, force the new look on (ignore `lbLook`), go to the Chat page, and do not build the rail, counters or groups. Remember the flag in `sessionStorage` so a reload keeps it.
- In CSS: `html.lb-embed` hides `#strip`, `#lbRail`, `nav`, first-run hints and page headers; `#main` becomes one column; the chat's height uses the whole window.
- `&node=1` (set by the relay, stage 2) adds `lb-node`: hide what cannot work from another PC. Start with: the mode switch, the "Open visible / Open hidden" browser buttons, and "Allow once / this session" (the card already shows the other-PC text when `CC.local` is false). Everything else stays.
- Under 900 px the Chat page is still an unstyled stack (known gap, DEVLOG 22:22). Neuron windows can be narrow, so give embed mode a real narrow layout: who strip as a top row, conversation, side panel as a drawer or below.
- Test on the hub itself in the built-in browser. Screenshots at 1500 and 700 wide.

### Stage 2: the relay on the hub (new part, needs ONE panel restart when idle)

New file `parts\89v_nodeui.py`. No edits to other parts; use the wrap pattern and `ext_door_route`.

One route: `POST /neuron/x/panel` on the node door. Body: `{"method": "GET"|"POST", "path": "/api/...?query", "body": {...}}`.

1. `nid = node_caller(ip, X-Neuron-Id)`. Refuse otherwise (403).
2. Check `(method, path)` against the allow-list below. Not on it: 403 `{"error": "Not available from a Neuron."}`.
3. Clone a `Handler` onto the door's socket the way `node_door_chat` does, but keep **`client_address` = the Neuron's real IP**. Set `h.path`, `h.command`, `h.headers` (a fresh `email.message.Message` with only Content-Type and Content-Length; never pass the browser's Origin or Host), and for POST `h.rfile = io.BytesIO(inner body)`.
4. Set `h._nui = nid`, then call `Handler.do_GET(h)` or `Handler.do_POST(h)`. The panel's own reply (status line, headers, stream) goes straight down the door socket, so chat streaming works like `/neuron/chat` does.
5. `do_POST` starts with `local_only()`. Wrap it once: `_local_only_before_nui = Handler.local_only`; the new one returns True when `getattr(self, '_nui', None)` is set, else calls the old one. This is the only door that sets `_nui`, and only after steps 1 and 2.
6. For `GET /` add `?embed=chat&node=1` handling: serve `ext_page(panel.html)` unchanged; the Neuron side supplies the query string.

Why the real IP matters: code that checks the address itself keeps refusing. `pch_post` (`89k_pchelp.py` line 488) computes `local` from `client_address`, so a Neuron can never switch PC help on for the hub. Do not "fix" that.

Workspaces work as on the hub: the page sends `user` and `pin` and the panel checks them (`user_bind`). Paid models follow `user_may_pay()`.

**Allow-list, first cut.** Confirm each line by reading what the Chat page and its add-ons really call (`panel.html` from `<section id="chat">` and `sendChat()` line 1420; `ui\f_*.js`, `g_pchelp.js`, `g_browser.js`, `h_*.js`). Add nothing that is not needed by Chat.

- GET page and files: `/`, `/h/`, `/f/`, `/g/`, `/x/`, `/ui/`, `/lb_extras.js`, `/favicon.ico`, icons.
- GET data: `/api/state`, `/api/nodes`, `/api/users`, `/api/agents`, `/api/tokens`, `/api/presets`, `/api/models`, `/api/reference`, `/api/library`, `/api/chats`, `/api/chats/get`, `/api/chats/search`, `/api/memory`, `/api/difficulty`, `/api/usage/models`, `/api/f/skills`, `/api/f/models`, `/api/f/limits`, `/api/f/projects`, `/api/f/project`, `/api/f/artifact`, `/api/f/artifact/raw`, `/api/e/features`, `/api/g/pchelp`, `/api/g/pchelp/shot`, `/api/g/browser`, `/api/g/browser/frame`.
- POST: `/api/chat`, `/api/chats/save`, `/api/chats/rename`, `/api/chats/delete`, `/api/memory`, `/api/memory/extract`, `/api/f/skills` (check which actions the Chat bar uses), `/api/f/artifact`, `/api/f/checker`, `/api/e/nav` (drop it instead if embed mode never calls it), `/api/g/pchelp` with action `ask` or `stop_task` ONLY (check the action inside the relay).
- Never, whatever the page asks: `/api/restart`, `/api/quit`, `/api/service`, `/api/start`, `/api/stop`, `/api/mode`, `/api/llm/load`, `/api/users` POST, `/api/remote`, `/api/e/paid`, `/api/e/plugins`, `/api/e/updates`, `/api/files/upload`, `/api/queue/*`, `/api/night/*`, `/api/make*`, `/api/cards/*`, `/api/image*`, `/api/g/browser` POST, `/api/backup`, `/api/selftest`. The panel page polls some of these or other pages' data; a 403 there must not throw toasts in embed mode. Check the console.

Open points to settle while building, and tell him the answer:
- A chat answer can start tools on the hub (browser, pictures, PC help). From a Neuron the "asks" must be answerable in the relayed page or the tool must refuse cleanly. Test both; if unclear, switch those tools off for relayed chats and say so.
- `/api/state` is slow right now (50 to 105 s per call since 21:39 on 2026-11-18, cause not found). A relayed page that waits on it will look dead. Embed mode should not block the chat on it.
- New top-level names need `parts\names.txt` + `Tools\smoke.py --accept-names`.
- Restart: read `Logs\panel\panel.log` for running 3D jobs first (node busy flags do not cover them), then drop `{"tool":"restart_panel"}`, then `{"tool":"selftest"}`.

### Stage 3: Neuron 2.10.0 (staging folder first; rollout only when he says idle)

1. **Second local listener for the hub page**: `127.0.0.1` on `UI_PORT + 1` (8196), in `neuron.py`. Every GET and POST on it is relayed to the hub: wrap as the stage 2 body, POST to `hub_url(HUB['addr'], '/neuron/x/panel')` with `X-Neuron-Id`, copy the hub's status and Content-Type back and stream the bytes (pattern: `hub_chat`, line 1626). Same caller rules as `ok_caller` (this PC, Host 127.0.0.1/localhost, Origin port 8196). A separate port is deliberate: the hub page's `/api/...` paths just work, and that page cannot reach the Neuron's own `/api/action` (different origin).
2. **Chat tab** = an iframe on `http://127.0.0.1:8196/?embed=chat&node=1`. If the hub is not linked, is older (relay answers 404), or the frame fails, show today's simple chat instead: keep it as `chat-basic.html` with a one-line "simple chat (hub not reachable)" note. The old `/api/hubws` and `/api/hubchat` routes stay.
3. **The look**: restyle `neuron.html`, `help.html`, `users.html` and the three Cortex pages to the hub's palette and shell (black ground, LCARS orange / lilac / blue, Bahnschrift, colour-chip nav, slider toggles, amps next to watts). Put the shared part in one `look.css` served by Neuron so six pages do not carry six copies. Tabs become the left page list like the hub's. Graphs, readouts and every control keep working and keep their numbers; ask before changing any of them. A "Classic look" switch like the hub's (`localStorage`).
4. Version `2.10.0`. Update `NEURON-SPEC.md` / `CORTEX-SPEC.md` notes if the page list changes.
5. Testing before rollout: the Dell is the hub, so there is no Neuron window here. Either run the staged Neuron on the Dell on spare ports from the staging folder (check it does not register as a second node or fight the hub), or open the staged HTML with a small stub. Say plainly what could not be tested before rollout.
6. Rollout (after "idle"): back up to `Old\`, copy staged files in, watch `panel.log` for "Neuron update package sent", check each PC reports 2.10.0 on the Neurons page, open one Neuron window and send before/after screenshots. Way back: copy the `Old\` files in again.

## What is already done (2026-11-18 evening)

Hub new look installed (H1), Chat page with little agents, Computer tab with PIN box and access card (Allow once / this session / Don't allow). See DEVLOG 21:55, 22:22, 22:40. Not tested: the two Allow paths with a real task, a wrong PIN.

## Order of work for the build model

Stage 1 now (no restart, no cluster impact) -> screenshots -> stop. Write `89v_nodeui.py` and the Neuron 2.10 files in staging -> stop. Restart + rollout only on his word.

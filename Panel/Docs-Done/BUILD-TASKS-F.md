# BUILD TASKS — Block F (written by Fable for the executing model, Opus 5.5)

Read BUILD-BRIEF-F.md first (the why). This file is the how. Do the tasks in order; each one is its own
deploy. Do not start a task until the one before it is deployed and its "done when" list passes.

## 0. Ground rules (every task)

- Owner only wants local + free. No paid API may be required by anything here. Gemini free tier is an optional checker only.
- Windows only. Data on D: where there is a choice. Never print, copy or upload panel-config.json (it holds keys).
- Workspace: git repo `/home/claude/E` (if the session is new: restore from `D:\LocalAI-Staging\` bundle, or stage
  `C:\LocalAI\Panel\parts\*` fresh — the Dell is the source of truth, re-stage any file before editing it).
- **New code goes in NEW part files** using the extension points in `parts/05_ext.py`
  (`ext_route`, `ext_runner_tool`, `ext_busy_check`, `ext_page_script`, `ext_background`) and the dicts
  `CHAT_TOOLS` / `AGENT_TOOLS` (55_chat_tools_agents.py). Do not grow Handler's if-chain in 90_web.py.
  The only allowed edits to existing parts are the small hooks listed per task.
- Part files load in name order into one namespace. New files: `89_projects.py`, `89a_artifacts.py`, `89b_skills.py`,
  `89c_checker.py`, `89d_mcp.py`, `89e_coder.py`, `89f_models.py`. Add each to `parts/names.txt`. UI: `Panel/ui/f_*.js`
  loaded with `ext_page_script`, styled like `ui/portable.js` (reuse its `card()` helper; inputs need `type="text"`).
- Routes live under `/api/f/...`. Placeholders ⟨OWNER⟩ etc. go through `_sn()`.
- Other chat owns: `claude_review*`, `mesh_check`, `needs_review`, `Tools\h3d_rig*.py`. Do not touch. Read
  `C:\LocalAI\panel done.txt` before each deploy and add a note after.
- Before each deploy: `Tools/smoke.py` passes under Python 3.11 (add the new routes to its list), panel runs in `--demo`,
  screenshots of every new page go to Owner. He asked Claude to be harder on its own work: click every button on the
  new page in demo and read the browser console before calling it done.
- Deploy: commit files with mtime guards -> task file `{"tool":"restart_panel"}` (new file name every time) ->
  `{"tool":"selftest"}` -> compare with the last selftest ("Backup location" failing is old and expected).
- Old copies of every overwritten file go in the matching `Old\` folder first.
- Non-owner workspaces (`is_owner()` false): no tools, no project files outside their own, same as chat today.

## What already exists (do not rebuild)

| Need | Already there |
|---|---|
| Workspaces / users, PINs | `user_bind`, `cur_user`, `chat_dir()` in 40_chat_workspaces_library.py |
| Chats saved + listed | `chat_save`, `chats_list`, `/api/chats*` |
| Memory about the user | `mem_text`, `mem_add`, `mem_context`, `/api/memory`, "remember ..." |
| Search past chats | `chats_search`, `/api/chats/search`, `b['past']` in `Handler.chat` |
| File libraries with search | `lib_*`, `lib_context(n, query)` |
| Agents, Allow button, rules, schedules | `task_add`, `agent_run`, `rule_match`, `sched_add` |
| A checker agent | `agent_check(t, steps, result)` -> `{"pass","why","fix"}`, used when an agent has `check: yes` |
| Chat on another PC | `node_chat_once(messages, nid=None, model=None)` in 70_nodes.py |
| Local chat call | `chat_once(messages, pr=None, c=None, timeout, max_tokens)` |
| Free web search | `web_context(q)` |
| Plugins | `PluginAPI` in 85_portable.py (routes, chat_tool, agent_tool, page_script, nav_page) |
| Model inventory per PC | `inv_scan`, `inv_state` (75_studio_inventory_files.py) |
| Card roles + memory | `gpu_role`, `role_mem_gb`, heartbeat `ram_gb`, `pagefile_gb` |

---

## F1 Projects  (`89_projects.py`, `ui/f_projects.js`)

Storage: `D:\LocalAI-Projects\<slug>\` when D: exists, else `ROOT\Projects\` (setting `site('projects.root')`).
Per project: `project.json` {name, made, model, checker, lock}, `instructions.md`, `memory.md`, `files\`, `chats\`, `artifacts\`.

Functions: `proj_root()`, `proj_slug(name)` (a-z0-9-, 40 max), `proj_path(slug)`, `proj_list()`, `proj_get(slug)`,
`proj_create(name)`, `proj_save(slug, fields)`, `proj_delete(slug)` (moves to `_deleted\`, never rm),
`proj_context(slug, query, budget)` = instructions + project memory + `lib`-style search over `files\`.
Reuse `lib_read` / `lib_words` scoring for file search; do not write a second indexer.

Routes: GET `/api/f/projects`, GET `/api/f/project?id=`, POST `/api/f/project` {action: create|save|delete|upload|remove_file}.
Upload: JSON {name, b64}, 25 MB cap, name cleaned, kept inside `files\` (use `inside()`).

Hook 1 (90_web.py `Handler.chat`, one line next to the `mem_context()` insert): if `b.get('project')`, insert
`proj_context(...)` into `parts`. Hook 2 (`chat_dir()`): when a project is bound for this request, return its `chats\`.
Do it with a thread-local like `cur_user()` does, so chat save/list/search need no other change.

UI: "Projects" tab placed 3rd (after Asset queue). List -> one project: instructions box, files (drop to upload),
chats (opens Chat tab bound to the project, with a "Project: X" chip), artifacts (F2). Migration: none; old chats stay.

Done when: create a project in demo, add a file, ask a question only the file answers and get it; chats made inside
show only inside; a second workspace user cannot see it; smoke + selftest pass.

## F2 Artifacts  (`89a_artifacts.py`, `ui/f_artifacts.js`)

An artifact = folder `artifacts\<id>\` with `meta.json` {title, kind, versions:[{n, at, by, note}]} and `v<n>.<ext>`.
Kinds: `page` (.html), `sheet` (.csv, shown as a sortable table), `chart` (.json spec drawn by a tiny built-in canvas
drawer — no CDN), `doc` (.md). Outside a project they go under `<projects root>\_loose\`.

How the model makes one: a fenced block in its answer —
```` ```artifact kind=page title="Night shift board" id=optional-existing-id ````
The chat page (not the server) spots the closed block, POSTs it to `/api/f/artifact` {action: save}, and replaces the block
with a card. Same id = new version. Add 6 lines to the chat system prompt explaining the block (only when `b['artifacts']`).
This works with any model, needs no tool-calling support. Qwen 30B at 16k context: tell it to keep a page under ~300 lines.

Viewing: side panel right of the chat, `<iframe sandbox="allow-scripts" srcdoc>` — no `allow-same-origin`, plus a CSP meta
`default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:` injected at serve time so an
artifact cannot call the panel's API or the internet. Version picker, "Open full screen", "Copy", "Download".
Route GET `/api/f/artifact/raw?p=&id=&v=` returns it with that CSP header for LAN/phone viewing.

Done when: in demo and live, "make me a page with a table of my 6 PCs" gives a card, opens in the panel, an edit request
makes v2 and v1 is still there; a `fetch('/api/state')` inside an artifact fails; nothing loads from the internet.

## F3 + F4 Project memory and past-chat tool  (inside `89_projects.py`)

- `memory.md` per project: "remember ..." inside a project chat goes there (hook where `REMEMBER.match` saves: if a
  project is bound call `proj_mem_add`). View/edit box on the project page. User memory still goes along as today.
- `CHAT_TOOLS['past_chats']` = {'fn': ..., 'desc': 'Search earlier conversations ...', 'params': {'query': ...}} wrapping
  `chats_search` (it already respects `chat_dir()`, so it is project-scoped for free).

Done when: a fact saved in project A is not offered in project B; asking "what did we decide about X" triggers the tool.

## F5 Skills  (`89b_skills.py`, `ui/f_skills.js`)

Folder `ROOT\Skills\<id>\`: `skill.md` (front lines `name:`, `when:` one sentence, then the instructions),
optional `example.md` (the gold standard: "a finished one looks like this"), optional files.
Note: `user_skills()` already exists and means something else (the user's own skill level). Name everything `jobskill_*`.

Picking: no extra model call. Score each skill's `when:` + name against the last user message with `lib_words` overlap;
best one over a threshold is added to the system prompt (instructions + example, 6000 chars cap). A chip in the chat shows
"Skill: X" with an x to drop it; a picker lets him force one. Agents: `skill: <id>` line in an agent file adds it the same way.
Ship three starters written from what he actually does: `unity-prop` (asset queue wording), `esp32-flash` (PlatformIO
steps), `explain-like-teacher` (his hands-on learning style). Skills page: list, edit, new, example box.

Done when: a message matching a skill shows the chip and the answer follows the example's shape; turning it off works.

## F8 Writer + checker loop  (`89c_checker.py`) — build before F6/F9, they use it

`checked_answer(messages, writer=None, checker=None, rounds=2, say=None)` ->
{text, rounds:[{problems:[...], fixed:bool}], writer, checker}.
1. Writer answers (`chat_once`, or `node_chat_once` when the chosen model lives on a Neuron).
2. Checker gets the question + the answer and this system text (keep it close to this):
   "You are a checker. List factual errors, steps that would not work, missing parts of what was asked, and claims of
   'done' that are not shown. Do not rewrite it. Do not judge whether the topic is appropriate. Reply with JSON only:
   {"problems": ["..."], "ok": true|false}". Parse with the same tolerant JSON reader `agent_check` uses.
3. If problems: writer gets "A checker found these problems. Fix them in your own words: ..." and answers again.
4. Stop at `rounds` or when ok. The loop must end: never more than rounds+1 writer calls.
Checker choice (setting `site('checker')`, per project override): `node:<id>` (default: a different model on another
Neuron if one is chat-ready, so the checker is not the writer marking its own homework), `local` (same model, weaker —
say so in the UI), `gemini` (only if he turns it on; free tier). Never a paid one by default.
Chat: a "Check answers" switch per chat/project; the stream shows status lines ("Checking", "Fixing 2 problems") through
`out.status`, and a small "checked: 2 problems fixed" line under the answer that expands. Agents: reuse for `check: yes`.
Costs time: roughly 3x a plain answer. Default OFF for chat, ON for the coding agent.

Done when: a planted wrong answer (demo writer says 2+2=5) is caught and fixed; loop ends at the cap; with every other
node offline it falls back to `local` and labels it.

## F10 Model picker + fitter  (`89f_models.py`)

- Picker: one list of every chat model the cluster can serve right now: hub (`llm_models()`), each chat-ready Neuron
  (`chat_nodes_ready`, `role['models']`). Value `hub:<file>` or `node:<id>:<model>`. Used by chat, projects, agents
  (`model:` line in the agent file), checker. Changing the hub model goes through the existing swap code — never kill llama directly.
- Fitter: for each PC from the inventory + heartbeat (card memory, `ram_gb`, free disk): which GGUF sizes fit
  (file size + ~1.5 GB context headroom <= card memory; CPU-only PCs: <= half of RAM, marked slow). Shows a table
  "fits / tight / no" per model already in the inventory. One-click download = the existing `download` runner tool with a
  Hugging Face URL he pastes or picks; no curated "uncensored" list is shipped — he adds what he wants.

Done when: picking a Neuron model in chat really answers from that PC (the answer footer names it); the fitter's
numbers match `nvidia-smi` memory on the Dell and MSI.

## F7 Local-only lock  (in `89f_models.py`)

`site('lock')` true: online providers, Gemini, Claude review calls from chat, web search and MCP connectors all refuse
with one plain line; badge "Local only — nothing leaves the cluster" in the header. It must not stop the asset-review
chat's own Claude review unless Owner says so: ask him before wiring that in. Lock is checked in ONE helper
`may_go_online(what)` and every outbound path calls it.

## F6 Connectors (MCP)  (`89d_mcp.py`)

MCP client over stdio, standard library only (JSON-RPC 2.0, newline-delimited): `initialize`, `tools/list`, `tools/call`.
Config `ROOT\Panel\connectors.json`: [{id, name, command, args, on}]. Each connector's tools are added to `CHAT_TOOLS` /
`AGENT_TOOLS` as `mcp_<id>_<tool>` while it is on; tools that are not read-only are marked `'changes': True` so the
Allow rules apply. Start with ONE that needs no Node.js: a tiny built-in Python filesystem server limited to project
folders. Document how to add others (most need Node or uv — say so plainly; do not install them for him).
`localbrain_mcp.py` already exists going the other way (Local-Brain as a server): leave it.

## F9 Coding-agent mode  (`89e_coder.py`)

New agent file `coder` with AGENT_TOOLS: `code_list(path)`, `code_read(path, from, to)`, `code_search(text)`,
`code_propose(path, old, new)` (changes: writes a diff into the task, applies only on Allow; keeps `.lb-bak` of the file),
`code_run(cmd)` (changes: only commands from the project's allow-list in project.json, e.g. `pio run`, `dotnet build`;
60 s default timeout; output cut to 4000 chars). Everything stays inside the project's linked folder (`inside()`).
Runs through F8 with the checker on. UI: the task shows diffs side by side with Allow / Skip per change.
Be honest in the UI text: Qwen 30B at 16k context handles one file / one bug at a time, not a whole-repo refactor.

## F11 Phone Neuron  (Android app v2 + small hub changes)

Order: F11a -> F11b -> F11c -> F11d. Test on the Note 20 first (fastest of his three), then S10+, then XCover 6 Pro.
- F11a: llama.cpp for Android arm64-v8a. Building needs the NDK (current app builds with aapt2/javac/d8 only). Add the
  NDK + CMake to `build.sh`; ship `libllama.so` + a thin JNI wrapper, or run the prebuilt `llama-server` as a child process
  bound to 127.0.0.1 and talk HTTP to it (simpler; try this first). Look up the current llama.cpp Android build docs
  before starting — do not work from memory. Models: in-app Hugging Face download of a GGUF by URL, stored in app files;
  size advice from `ActivityManager.MemoryInfo` (rule: file <= 40% of total RAM). 8 GB phones: 3-4 B Q4_K_M; 6 GB: 1.5-3 B.
- F11b: tools for the phone model, run by the app: `search(q)` and `read(url)` (plain HTTP fetch, text only, 6000 chars).
  Small models are poor at tool JSON: use the simple pattern "SEARCH: words" on its own line, app runs it, feeds results back, max 2 rounds.
- F11c: mode switch Phone / Home / Auto. Auto = phone first; send to the hub through `/lb1` when the phone model says it
  is unsure (prompted to answer "NEED_HOME" when out of depth), when the question is long, or when he taps "Ask home".
  Hub unreachable -> stay on phone and say so.
- F11d: "Lend this phone to the cluster" switch, only while charging + on the paired Wi-Fi. The app opens the llama
  server on the LAN address and heartbeats the node door (8191) as a node with role `chat`, tag `phone`, models = its
  one model; pairing code flow identical to Neuron 2.8 (`pair_code`). Hub: `cap_pcs`/routing must treat tag `phone` as
  small-jobs only (never the main chat). Off by default; stops above 42 C battery temperature.
Hub side needs: firewall rule TCP 8193 (admin — Owner runs it), phone door switched on.

## Report format after each task
One short message to Owner: what works now, screenshots, anything that did not pass, the next task. Add DEVLOG.md and
GUIDE.md entries in plain words.


---

## ORDER CHANGE (Owner, 2026-11-15): do F11 first, starting with F11-S below. Then F1 onwards as written.

## F11-S Secure way in from offsite (design - build only after Owner says go)

What exists today (88_phone.py): pairing on home Wi-Fi gives each phone its own secret key; every request is
ChaCha20-Poly1305 encrypted with the device id as AAD; time window 300 s, replay ids, lockout 5 tries / 15 min.
That already proves "this is a paired phone". Weak spots to fix in the rebuild:
- The key is a shared secret: the hub holds a copy, and on the phone it sits in app storage (check where the current app
  keeps it; if SharedPreferences, a rooted or backed-up phone can leak it).
- No forward secrecy: one stolen key decrypts recorded old traffic.
- No per-phone revoke button or last-seen list was verified in the UI.

Rebuild design:
1. **Phone identity key in the Android Keystore** (hardware-backed, non-exportable; ECDSA P-256, works on Android 9+).
   Created at pairing. The hub stores only the PUBLIC key + a name for the phone. Nothing on the hub can impersonate the phone.
2. **Hub identity pinned on the phone** at pairing (hub public key; the 6-digit code compare stays as the human check).
3. **Session handshake** on each connect: both sides send a fresh X25519 public key; the phone signs
   (hub nonce + both ephemeral keys + device id) with its Keystore key; the hub signs back with its key. Session key =
   HKDF(X25519 shared secret). Then the existing ChaCha20-Poly1305 envelope with that session key. Gives forward secrecy.
   Hub side is pure Python (X25519 and P-256 verify are both small; test against RFC 7748 / NIST vectors and against Java,
   the same way ChaCha20 was verified). Look up current Android Keystore docs before coding; do not work from memory.
4. **Optional app lock**: key use requires fingerprint/PIN (Keystore `setUserAuthenticationRequired`), a setting.
5. **Hub page**: list of phones (name, added, last seen, last address), Revoke per phone, "revoke all".
   Away-from-home access is its own switch, OFF by default, and can be limited to look-only.
6. Keep: lockout, replay window, no settings/keys/files/services reachable from the phone.

Route in (no VPS), in order of preference:
- **A. Tailscale free** on the hub PC + phone: nothing is opened to the internet; works behind CGNAT. Recommended default.
- **B. Router port-forward of TCP 8193**: works without any account, but the port is visible to the whole internet, so it
  depends entirely on the handshake above being right. Offer it with a plain warning; first check the home line is not
  behind CGNAT (if the router's WAN address differs from the public address, forwarding cannot work).
- The app tries home Wi-Fi address first, then the away address, and shows which one it is using.

Done when: a second phone with a copied app-data folder cannot connect; a revoked phone is refused at once; recorded
traffic cannot be replayed; wrong hub key = the app refuses and says so; all vectors pass; tested on the Note 20.


## LOCKED IN by Owner, 2026-11-15 18:04 — F11-S is final; build and test next

- **App lock: ON.** The phone's key needs fingerprint or the phone's PIN before use (Keystore user authentication;
  allow device PIN/pattern as the fallback so phones without a fingerprint enrolled still work). A setting can relax
  it to "ask once per N minutes", not remove it for away-from-home use.
- **Route in: Tailscale (free), set up by the installer** as an optional "Away-from-home access" step
  (`Local-Brain-Setup\setup\Install-Hub.ps1` + a button on the Phone app page for existing installs like Owner's):
  download the official Windows installer at install time (do not ship a copy), silent install, open the sign-in page
  (the one step the user does), read the hub's Tailscale address, save it to site.json (`phone.away_addr`), add the firewall
  rule for TCP 8193 limited to the LAN + Tailscale range, turn on the away switch. Pairing hands the phone both addresses.
  Confirm silent-install flags, sign-in flow and address lookup against Tailscale's current docs before coding.
- The app detects whether Tailscale is installed/connected on the phone, says so plainly, and picks home vs away address itself.
- Give Owner the Tailscale access-rule snippet (phones -> hub:8193 only, nothing back) to paste himself; no API key to his account.
- Port-forward stays as the manual option, with the warning.
- Test order: Note 20, then S10+, then XCover 6 Pro. Test list = the "Done when" line of F11-S plus: app lock prompts,
  away address works with Wi-Fi off, home address used when on Wi-Fi.
- Build order inside F11: F11-S (secure rebuild of what the app does today) -> ship that APK for testing -> F11a-d (on-phone model).


## F11-W Guided setup ("Walk me through it") — added by Owner 2026-11-15 18:07. Build with F11-S.

Owner will test by pressing ONE button and following the prompts. Nothing he has to do may live only in a chat or a doc.

**Hub: "Set up phone access" button** (Phone app page; also offered by the installer). A step list, one step open at a time,
each with a plain sentence, a button, and a live check that turns it green by itself (poll every 3 s). Steps:
1. Turn on the phone door. (button; check: port 8193 answers locally)
2. Firewall rule for 8193, LAN + Tailscale range only. Button runs it through the admin helper / a UAC prompt — he clicks Yes.
   (check: rule exists)
3. Install Tailscale on this PC. (button: download official installer + silent install; check: service present)
4. Sign in to Tailscale. (button opens the sign-in page; check: hub has a Tailscale address; it is saved automatically)
5. Lock down Tailscale access. Shows the snippet with a Copy button and an "Open admin page" button; "I pasted it" ticks it.
   (cannot be checked from here — say so; it is optional and marked optional)
6. Add a phone. Shows the pairing code + a QR code (pure-Python QR, no library) carrying code + home address + away address.
   (check: a phone finished pairing; shows its name and the 6-digit code to compare)
7. Test from outside. "Turn Wi-Fi off on the phone and open the app." (check: hub sees that phone arrive over the away address)
Each step has "Skip" where skipping is safe (3-5, 7) and says what skipping costs. Progress is saved in site.json
(`phone.setup`), so closing the page or a restart resumes where he was. A failed step shows the real error and a Retry.

**Phone app: first-run walk-through**, same style: scan the QR (or type the code) -> compare the 6-digit hub code -> set up
fingerprint/PIN lock -> "Is Tailscale installed?" (button opens its Play Store page; check: Tailscale is connected) ->
test home -> test away. Reachable again from Settings > "Run setup again".

**Hub: "Things to finish" card** (Features/Settings page) for the non-phone items, same tick-list style with live checks
where possible: backup location set (selftest check) · Android signing key backed up (he ticks) · release key made
(Build-Release.ps1 ran: key file exists) · Ko-fi link filled in (site.json `project.donate_url`, with a box to paste it) ·
GitHub repo created (he ticks; box for the URL) · Surface rehearsal done (he ticks). Items disappear when done; the card
hides itself when empty. Reuse the first-run tips code (tips.json / portable.js) rather than a new mechanism.

Rules: never ask him to type an address or edit a file; never claim a step passed without the check; admin actions always
show what they will do in one line first; the walk-through works in --demo with fake checks so screenshots can be sent.
Done when: on a clean test hub (port 8290 test hub shortcut) the whole thing can be completed with clicks only, and
killing the panel mid-way resumes at the right step.

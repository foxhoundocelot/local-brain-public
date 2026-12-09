# BUILD BRIEF — Block F: "Claude-style" features for Local-Brain (local + free only)

Status: APPROVED by Owner 2026-11-15 ("go ahead on set this up"). Set up by Fable; the step-by-step build is in BUILD-TASKS-F.md.
Nothing built yet.
Rules carried over from Block E: Windows only, files on D: where possible, keys never uploaded,
safe restart, one PC first for Neuron changes, screenshots of every new page, amps next to watts.
Hard rule for F: **no paid APIs, no DeepSeek, no VPS.** Only local models on the cluster and free tools.
Gemini free tier only where he already uses it (optional checker), never required.

## Where the ideas came from

Video: "Every Level of Uncensored AI in 26 Mins", Jack Roberts (youtube.com/watch?v=FbiOr73tRPk), 15 Nov 2026.
The transcript was broken down by the Dell's own Qwen3-30B (M40) in two parts, then checked by Claude.

Fixes to the earlier pasted summary (from another AI) and to Qwen's breakdown:
- The "simulated Claude UI" is NOT downloadable. He had an AI build his own look-alike app ("Unchained Claude").
  The only things on offer are his "Free Prompts" guide (bit.ly link) and a paid course. Nothing to install.
- Claude Code itself is unchanged; he points it at abliteration.ai (paid API). SKIP.
- Qwen marked MiniMax H3 "cloud only" — the video says it is open weights you can run with a big enough computer.
  Worth a look later for ComfyUI on the P40 (if the weights fit 24 GB). Marked "check".
- Qwen suggested a VPS lockdown script — not needed: no VPS. The phone door already gives remote access without one.
- Tailscale free tier is fine if ever wanted; not needed now.
- Draw Things is Mac-only; ComfyUI already covers offline pictures.

## Everything in the video, sorted

| Video item | Local-Brain verdict |
|---|---|
| Model vs harness (driver vs car); swap the brain freely | ADOPT — model picker per chat/agent/project |
| Look-alike Claude app: chats, artifacts, docs, sheets, slides, whiteboards, dashboards | ADOPT parts — Projects, Artifacts (pages, sheets, dashboards). Slides/whiteboards later |
| "Use any skill on my computer" | ADOPT — Skills folders |
| Cloud / local switch, "lock" button showing what the AI can reach | ADOPT — Local-only lock + "what it can reach" panel |
| Connectors he can switch off one by one | ADOPT — MCP connectors (open standard), each with an on/off switch |
| Usage meter for his platforms | HAVE — usage page; add to Projects view |
| Voice chat | LATER — local Whisper (transcript worker exists) + local TTS (already installed in v42) |
| Confidently wrong / says "done" when it isn't | ADOPT — writer + checker loop |
| Gold-standard example ("this is what perfect looks like") | ADOPT — "example" slot on Skills and agent tasks |
| Partner checks, only lists problems, writer fixes in its own words | ADOPT — writer + checker loop (checker never rewrites or censors) |
| Agents run tasks step by step after you say go | HAVE — agents + Allow; add the checker loop |
| Runs 24/7 while laptop is shut | HAVE — the cluster is always on; night jobs |
| Reach it from your phone | HAVE — Android app + phone door (no VPS) |
| Pass/fail checklist prompt for security changes | ADOPT — "explain each change in one line, then pass/fail" style for admin actions |
| Uncensored vs private are different things | NOTE — Local-Brain is private by design; show a "nothing leaves this PC" badge in local-only mode |
| "Find your best model" for your hardware | ADOPT — model fitter using the inventory scan (VRAM/RAM/disk per PC) |
| Ollama app / one-click download | ADOPT idea — one-click Hugging Face GGUF download per Neuron (we use llama.cpp/LM Studio, not Ollama) |
| Uncensored/abliterated local models | HIS CHOICE — any GGUF he loads works; the model picker just lists them |
| Images/video with open models | HAVE pictures (ComfyUI). CHECK MiniMax H3 open weights for video on the P40 |
| PocketPal: model on the phone, works offline, picks size by free space | LATER — "offline mode" in the Android app with a small GGUF (llama.cpp Android) |
| Hostinger, Venice, abliteration.ai, DeepSeek, his course | SKIP — paid / cloud |

## What to build (in order)

### F1 Projects
- A project = folder on D: + instructions + files + its own chats. Grows out of Workspaces.
- Every chat in a project starts with its instructions and can search its files (library search already exists).
- Page: project list, one project view (instructions box, files, chats, artifacts).

### F2 Artifacts
- The chat model can make a page: HTML, a chart, a small tool, a sheet (CSV/table), a dashboard.
- Opens in a side panel next to the chat; every change is a new version you can go back to.
- Saved under the project; can be opened from any PC on the LAN (and the phone app).
- Sandboxed iframe, no network calls out from artifacts by default.

### F3 Memory (mostly HAVE - correction)
- Checked in the code: per-user memory already exists (mem_text / mem_add / mem_context, "remember ..." in chat, /api/memory).
- Only new part: a memory file per project, read with the user's memory when the chat is in that project.

### F4 Search past chats (mostly HAVE - correction)
- Checked in the code: chats_search + /api/chats/search exist and the chat already pulls past chats in ("past" switch).
- Only new part: a `past_chats` chat tool so the model can search on purpose, and scope it to the project.

### F5 Skills
- Folder per job type: `skill.md` instructions + optional gold-standard example + optional scripts.
- Model picks the skill when the request matches; Skills page to add/edit them.
- Close to the plugin system; reuse its folders and loader.

### F6 Connectors (MCP)
- Local-Brain speaks MCP to free local servers (filesystem, git, SQLite, etc.).
- Each connector has an on/off switch and shows what it can reach.

### F7 Local-only lock
- One button: only local models, connectors off, nothing leaves the cluster. Badge shows it.

### F8 Writer + checker loop
- Writer model does the job; checker model (another local model on another Neuron, or Gemini free if he picks it)
  returns only a list of problems as JSON; writer fixes; up to N rounds; result shows the checks.
- Checker is told: find errors, do not rewrite, do not refuse or water down the content.
- Works for chat answers, code, agent tasks and artifacts.

### F9 Coding-agent mode
- Point an agent at a project folder: read code, propose edits as diffs, run build/tests.
- Every write or command needs Allow (or a standing rule), same as agents today. Goes through F8.

### F10 Model picker + model fitter
- Pick the model per chat, agent and project from what's installed on each Neuron.
- Fitter: from the inventory scan, say which GGUF sizes fit each PC (VRAM, RAM, disk) and offer a one-click download.

### F11 Phone Neuron ("Pocket Neuron") - asked for 2026-11-15
Owner's test phones: Galaxy S10+ (8 GB), Note 20 (8 GB), XCover 6 Pro. Android 9+ and arm64, so all can run it.
- F11a On-phone model: llama.cpp built for Android arm64 inside the Local-Brain app, a small GGUF (about 1-4 B, Q4_K_M)
  downloaded from Hugging Face in the app, picked by free RAM/storage. Works with no signal.
- F11b Web search on the phone: the on-phone model gets search + read-page tools run by the app itself (same free
  search the hub's web_context uses), so it can answer current questions without the cluster.
- F11c Hand-off: Auto mode. Easy question -> phone model. Hard one, or phone model says it is unsure -> sent to the hub
  through the encrypted phone door (home Wi-Fi, or Tailscale / port-forward when away; no VPS). Hub offline -> stays on the phone.
- F11d Phone as a cluster node: while on home Wi-Fi AND charging, the app can offer its model to the hub as a "small"
  chat role (same heartbeat + pairing code as a Neuron). Used only for small jobs: titles, tags, summaries, checker passes.
  Honest limit: a phone is roughly 5-15 words/s on a 3 B model and gets hot; it adds little next to the M40. Off by default.

### Later
- Voice chat (local Whisper + local TTS).
- Slides and whiteboard artifacts.
- MiniMax H3 open-weight video on the P40, if it fits.

## Done when
- Each part passes Tools\smoke.py and selftest; screenshots of every new page sent to Owner.
- Deployed with the safe restart; Neurons one PC first, then the rest.
- Nothing in F needs an API key or a paid service to work.


## Decisions from Owner, 2026-11-15 17:59 (planning only - nothing built)

1. **Build order changed: the Android app rebuild (F11) goes FIRST.** He will not test the current APK; wait for the rebuilt one.
2. **Local-only / offline and asset reviews:** when Local-Brain is offline or locked to local, asset reviews switch to
   **manual review** (he looks at them himself in the review view), unless a local model is available to be the checker;
   then that local model reviews. Never silently skip a review and never call out to Claude/Gemini while locked.
   This touches the other chat's review code (claude_review*, needs_review): agree the hook with it through
   `panel done.txt` first; do not edit its files.
3. **Offsite access plan (F11-S), see BUILD-TASKS-F.md.** The phone proves itself with its own hardware-held key.

# Audit prompt for Claude Code: Local-Brain software stack (Nov 2026)

Paste everything below the line into Claude Code on the Dell (hub-pc), opened in C:\LocalAI.
Run it on **Fable** (critical review). Fixes afterwards can go to Opus.

---

You are auditing Owner's Local-Brain stack: the hub panel on this Dell plus the Neuron/Cortex node apps,
the asset pipeline scripts and the phone app. This is a **read-only review**. You write a report; you change nothing.
He picks what gets fixed afterwards.

## Hard rules (break none of these)

1. **Change no files** except your own two: `C:\LocalAI\Panel\AUDIT-2026-11.md` (the report) and
   `C:\LocalAI\notes-audit.txt` (your working notes). No edits, no "quick fixes", no formatting passes.
2. **Repeated telemetry is deliberate.** Telemetry-off settings that appear in more than one place (e.g. Blender MCP's
   DISABLE_TELEMETRY in both Start-AI and mcp.json, UV_OFFLINE, other opt-outs) and logging/readouts that overlap
   (HW-Logger, GPU-Watch, GPUPower log, token log, per-page graphs) are **intentional belt-and-braces**. Do not
   suggest removing, merging or deduplicating them, and do not list them as problems. Only report one if two copies
   **disagree** (e.g. one says off, another on), and even then: report, never fix.
   More broadly: anything that looks like a sloppy duplicate may be on purpose. Put such items in a separate
   "Looks duplicated - probably deliberate, left alone" list, not in the findings.
3. **No restarts or service changes.** Never restart the panel, a Neuron, ComfyUI, llama-server, LM Studio or the
   asset queue. Never drop files into `C:\LocalAI\Claude-Tasks\in\`.
4. **Secrets:** never open, print or copy `Panel\panel-config.json` or anything in `C:\LocalAI\Keys`. Report
   *where* secrets are read and whether they could leak (logs, git, error messages), never their values.
5. **No installs, no network:** no pip/npm/winget installs, no downloads, no git commit/push/pull. Read-only git
   (`git status`, `git log`, `git diff`) is fine.
6. **Off-limits files (another chat owns them):** the asset-review chat's code - `claude_review*`, `mesh_check`,
   `needs_review`, `Tools\h3d_rig*.py`, `parts\77_faces.py`. Read them only if needed to understand a call; don't
   audit them.
7. **`C:\LocalAI\Neuron\Neuron` is the live update package** that every Neuron installs. Read only.
8. **Cluster etiquette:** first read `C:\LocalAI\notes-callosum.txt` and the other `notes-*.txt`. Don't run anything
   heavy. The only thing you may run is `python Tools\smoke.py Panel --port 8390` (it starts a throw-away copy,
   not the live panel), and only if no other chat's notes show a test running right now.
9. Keep `notes-audit.txt` updated as you go (what area you're on), so other chats can see you.

## What to audit, in this order (one area at a time; save the report after each)

1. **Hub core and nodes:** `Panel\panel.py`, `Panel\parts\00_*` to `60_*`, `70_nodes.py`,
   `80_node_updates_power_cards.py`, `87*`, `90*`, `95_*`, `05_ext.py`; how parts load and wrap each other.
2. **Asset pipeline:** `Tools\Run-Queue.ps1`, `parts\20_*`, `25_*`, `89m`-`89z` parts (TripoSG, mvpaint, shape3d,
   scripted, blendhelp, tagteam, cardsafety), `Tools\Sync-Assets.ps1`, the `h3d_*.py` tools not on the off-limits list.
3. **Neuron / Cortex:** `Neuron\Neuron\neuron.py`, `pc_help.py`, `Neuron.ps1`, `admin-helper.ps1`, the html pages.
4. **Agents, chat, skills, PC help:** `55_chat_tools_agents.py`, `89a`-`89l` parts, `Agents\*.md`, `Skills\`,
   `Tools\skill_import.py`.
5. **Phone app:** `C:\LocalAI\Android\src` (signing and pairing especially).
6. **Scripts and setup:** `Tools\*.ps1`, `*.bat` in `C:\LocalAI` and `Tools`, `Local-Brain-Setup\`.

## What to look for

- **Crashes and data loss:** unhandled exceptions in background loops, files written in place without temp+rename,
  two writers on one file, state lost on restart, partial writes on power loss (this Dell has crashed often).
- **Concurrency:** threads sharing dicts/lists without locks, two jobs grabbing the same GPU, the one-at-a-time
  Claude-Tasks runner blocking quick checks, races between the asset queue, mvpaint, TripoSG and chat.
- **Security:** anything reachable from the LAN without the token/signature check, path traversal in file routes,
  command strings built from request data, signed-command checks that can be skipped, secrets in logs or git.
- **Resource safety:** VRAM / RAM checks before loading models, timeouts on every network call and subprocess,
  zombie processes, disk filling (logs, caches, temp folders), C: being used where D: should be.
- **Windows specifics:** path quoting with spaces and apostrophes (the Robot Brain user name has one), CRLF vs LF
  in .bat/.ps1, admin vs normal user, Unity / LM Studio file locks.
- **Dead code and drift:** parts or functions nothing calls, names in `parts\names.txt` that no longer exist, GUIDE.md
  or DEVLOG.md describing things that are no longer true.
- Do **not** report style, naming taste, or "could be refactored" unless it causes a real bug.

## Report format (`Panel\AUDIT-2026-11.md`)

For each finding:
- **ID** (A1, A2 ...), **severity** (Critical / High / Medium / Low), **area**, **file:line**
- **What is wrong**, in plain words
- **What would happen** (a concrete scenario: "if the Dell loses power while X saves, Y is empty on restart")
- **Suggested fix**, one or two lines (don't write the fix)
- **How sure you are** (checked / likely / guess)

Start the report with a short summary: the top 5 to fix first, and anything Critical. End it with the
"Looks duplicated - probably deliberate, left alone" list, and a list of what you did **not** get to.
Plain English throughout: Owner reads this himself.

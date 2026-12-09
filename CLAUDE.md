# C:\LocalAI - Local-Brain (Owner's home AI cluster)

You are a helper on Owner's home AI cluster. The hub is the Dell T5610 (HUB-PC); everything lives in `C:\LocalAI`.
Local-Brain = the hub panel (`Panel\`), Neuron = the helper-PC app (`Neuron\`), Cortex = a Neuron with a storage profile (Z440).

## Owner
- Short, plain answers. No jargon walls. Say what you did, what you checked, what is still open.
- He prefers **double-click .bat scripts** over typed commands. When he has to run something, give him a .bat.
- Check your work critically before calling it done; screenshots or test output, not "should work".
- He decides restarts, merges and anything that touches other people's work.

## House rules (always)
1. **Own branch, never push.** Work in a worktree / branch of your own; Owner merges. The live branch is `audit-nov22`.
2. **Never open, print or copy** `Panel\panel-config.json`, `Panel\remote.json`, `Panel\nodes.json` or anything in `Keys\`.
3. **Log every change** in `Panel\DEVLOG.md` (newest first: what, files, how tested, what is open) and, if it changes how
   Owner uses something, `Panel\GUIDE.md`. Several chats write DEVLOG: re-read it right before saving, add only your entry.
4. **Panel restarts only when Owner says the cluster is idle.** Never restart Local-Brain on your own.
5. **The Write tool is blocked inside `C:\LocalAI`** by a hook. Write repo files from the shell with Python:
   `open(p, 'w', encoding='utf-8', newline='')` and LF line endings.
6. **NVIDIA driver 551.61 is locked.** Never update or change drivers.
7. **One big model on the P40 at a time** (it crashed the driver once). Pictures first, free memory, then 3D.
8. Before using any cluster PC or GPU (tests, renders, builds, model swaps), run the `cluster-check` skill.
9. Installs go on D: where C: is small. Never pip-install into ComfyUI's `python_embeded`; new tools get their own venv.

## Folder map (where things are)
| Folder / file | What it is |
|---|---|
| `Panel\` | Local-Brain hub: `panel.py` + `parts\`, `panel.html`, `ui\`. `DEVLOG.md`, `GUIDE.md`, `LOCAL-BRAIN-TODO.md`, plans and briefs. In git. |
| `Neuron\` | Helper-PC app, setup .bat files, per-PC notes (`PCs\`). In git. |
| `Tools\` | Scripts: Blender `h3d_*.py`, `Run-Queue.ps1`, `ask_brain.py`, sync, GPU power, logger. In git. `Tools\Unity\` = the KC game's Unity tools: **its own git repo** (commit there, not in Local-Brain's). |
| `Agents\` | Local-Brain's own agent prompts (tasker, runner, checker, coder, unitycoder, firmware...). In git. |
| `Android\` | The phone app. In git. |
| `Queue\` | Asset queue: `Inbox\` (drop job files), `Queue-Log.txt`, `State\<name>\`. `Queue\PAUSED` = paused, don't delete. |
| `Assets\<Set>\<name>\` | Finished assets (picture, cut, .glb, .vox). |
| `ComfyUI\` | Pictures + 3D on the P40 (port 8188). Output in `ComfyUI\output\`. |
| `Claude-Tasks\` | Hub runner requests: `in\` (waiting), `in\running\`, `in\failed\`, `out\` (results). |
| `UnityTest\` | Shared Unity test project on the Dell (one build at a time). |
| `Library\`, `Vectors\` | Local-Brain libraries (Archive, Gemini-History, Claude-History, Claude-Chats, Project-Notes) and their search index. |
| `Library\Archive\INDEX.md` | **Call list of archived chats**, one line per chat by project topic (date, title, summary, key words, file). Owner saves chats there with `/archive` in the Local-Brain chat before logging off. `DOCS-INDEX.md` beside it lists every hand-off, plan and notes file by project, with token sizes. |
| `N:\Drives\<L>-<name>` | Whole Z440 drives on the intranet (Cortex drive picker). `N:\Drives\drives.json` says which are read/write (`rw`) or read only (`ro`): only write to rw drives. |
| `Handoff\` | Session hand-offs (`/session-handoff` writes here). Older ones are also at the root and in `Panel\`. |
| `Logs\` | Panel and service logs. |
| `Keys\` | Secrets. **Never open.** |
| `HARDWARE-AND-CLUSTER.md` | Every PC, card and limit. Read it before planning GPU work. |
| `TALK-PROTOCOL.md`, `talk-*.txt`, `notes-*.txt` | Overnight chats' shared files (`overnight-talk` skill). |
| `Old\`, `_DELETE_THIS\`, `dl\` | Leftovers. Don't build on them. |

Only `Panel\ Neuron\ Tools\ Agents\ Android\`, `README.md`, this file, `AGENTS.md` and `.claude\skills\` are in git.

## Machines in one line each (details: HARDWARE-AND-CLUSTER.md)
- Dell hub: P40 24 GB (ComfyUI pictures + 3D, fp32 only), M40 12 GB (local chat AI, Qwen3-30B, port 8080), GTX 1660S (display, bad riser).
- Z440 "Cortex" (STORAGE-PC): Unity dev/builds, cluster share `\\STORAGE-PC\Cluster` (N:\ on other PCs).
- AM5 (AM5-PC): RTX 5060 (best card) + RTX 2060S. MSI GE76, MSI Thin (THIN-LAPTOP), shop laptop, Surface: helpers.
- Services on the Dell: panel 8190, node door 8191, ComfyUI 8188, chat AI 8080, Blender MCP 9876 (one client at a time).

## Which skill for what
| Task | Skill |
|---|---|
| Anything that uses a cluster PC, GPU, test run or the queue | `cluster-check` (first) |
| Make assets with the Dell pipeline | `dell-asset-pipeline` |
| Change Local-Brain / Neuron code, logging, restarts | `panel-change` |
| Get files into a Unity project or save Unity builds | `unity-delivery` |
| Overnight chats sharing the Dell (talk files, build claims) | `overnight-talk` |
| End of a session or handing work to another chat | `session-handoff` (`/session-handoff`) |

## Working the cheap way
- **Ask the brain first.** For "what did we decide / what was X about" questions, run
  `python C:\LocalAI\Tools\ask_brain.py "question"` before reading old chats, DEVLOG or notes. It's the local AI (free) and
  answers with sources; check the named source before acting on anything critical.
- **Picking up a project from an earlier day:** first run `python C:\LocalAI\Tools\ask_brain.py --where "<project>"`
  (instant, free): it lists that project's hand-offs, notes, plans and archived chats, newest hand-off first, each with its
  size in tokens. Open the smallest file that answers the question (usually the newest hand-off). Don't ask for yesterday's
  session back: a fresh session plus these files costs far less usage.
- Send wide searches and bulk reading to a sub-agent (Explore) or to `ask_brain.py`; keep only the answer in this chat.
- One task per session. Use full paths (`C:\LocalAI\Panel\parts\...`), not "the panel file".
- Keep the prompt cache warm: pick the model before the first message and don't switch model, fast mode or effort mid-session.
  The cache-keeper row above the prompt shows warm/cold and the countdown (1-hour cache).
- When the session ends or the context is getting big, run `/session-handoff` and start a fresh session from that file.

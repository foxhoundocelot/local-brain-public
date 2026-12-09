---
name: panel-change
description: 'Use when changing Local-Brain code (Panel, Neuron, Tools or Agents folders): branch, write files the allowed way, test, log in DEVLOG/GUIDE, and the restart rule.'
---

# Changing Local-Brain code

## Before
1. Work on your own branch in a worktree, based on the live branch `audit-nov22`. Never push; Owner merges.
2. Know what's running: `cluster-check` skill if the change needs a test on a PC or GPU.
3. Past decisions about this part: `python C:\LocalAI\Tools\ask_brain.py "..."` before reading DEVLOG history.
4. Never open `Panel\panel-config.json`, `Panel\remote.json`, `Panel\nodes.json` or `Keys\`.

## Writing files
- The Write tool is blocked inside `C:\LocalAI`. Write from the shell with Python:
  `open(path, 'w', encoding='utf-8', newline='').write(text)` with LF (`\n`) line endings.
- The panel is split into `Panel\parts\*.py` (numbered); change the part, not a generated copy.
- A restart is refused if a part file does not compile, so compile-check what you touched:
  `python -m py_compile Panel\parts\<file>.py`.

## Testing
- Tests live in `Tools\tests\<area>\t_*.py`. Add or extend one for what you changed and run it.
- Measure by hand on a spare port first when touching GPUs or services (stop the test server after).
- Say exactly what was tested and what was not.

## Logging (every change)
- `Panel\DEVLOG.md`: new entry at the top, under the `---` line:
  `## YYYY-MM-DD HH:MM: <what> (<which chat>)` then bullets: what changed, files touched, how it was tested, what is open,
  and "goes live with the next panel restart" when it does.
  Several chats write DEVLOG: re-read it right before saving and add only your entry on top of what is there now.
- `Panel\GUIDE.md`: a short section at the top when it changes how Owner uses something (what to click, a new command).
- Commit on your branch with a plain subject line.

## Restarts
- **Only when Owner says the cluster is idle.** Don't restart Local-Brain, Neurons, ComfyUI or the chat AI on your own.
- During overnight runs also follow `TALK-PROTOCOL.md` (no restart while a game chat is BUILDING / TESTING).
- After he restarts: check `Logs\panel\panel.log` and the selftest, and say what you saw.

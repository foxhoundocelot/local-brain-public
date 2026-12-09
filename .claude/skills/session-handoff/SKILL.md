---
name: session-handoff
description: "Write a YAML hand-off for the next session: run at the end of a session, when the context gets big, or when Owner says hand off / wrap up / write a handoff."
---

# Session hand-off (YAML)

Goal: the next session (or another chat, or `ask_brain.py`) can pick the work up from one file without reading this chat.

## Steps
1. Get the time from the shell (`date +%Y%m%d-%H%M`), never guess it.
2. Pick a short topic slug (lowercase, dashes): `panel-gpu-lanes`, `kc-creator`, `cache-keeper`.
3. Write `C:\LocalAI\Handoff\HANDOFF-<topic>-<yyyymmdd-hhmm>.yaml` from the shell with Python
   (`encoding='utf-8', newline=''`, LF). The Write tool is blocked inside `C:\LocalAI`.
4. Fill every field below. Facts only, each checked: if you didn't verify it, say so in the line.
   Full Windows paths everywhere. No secrets, nothing from `Keys\` or `panel-config.json`.
5. If the work is on a branch, the branch must be committed first (never pushed). Put the branch and last commit in the file.
6. **Check it:** `python C:\LocalAI\Tools\check_handoff.py <the file>` must print `OK`. It loads the file as YAML (PyYAML) and
   checks every template field is there. On `FIX`, correct what it names and run it again. The usual trap is a value or list
   item with `: ` inside (e.g. a commit subject like `Fix: thing`): put that value in double quotes, or write ` - ` instead.
7. Tell Owner the file path in one line, and the one-line prompt to start the next session:
   `Read C:\LocalAI\Handoff\HANDOFF-<...>.yaml and continue from next_steps.`

## Template

```yaml
topic: panel-gpu-lanes
written: 2026-11-25 14:05          # local time
session: <title of this chat>
goal: >
  One or two lines: what Owner asked for.
status: in_progress                # in_progress | blocked | done
branch: claude/gpu-lanes            # or none
last_commit: 6f73d6e Short subject  # or none
done:
  - What was finished, and how it was checked (test name, screenshot path, log line).
running_now:
  - What is still running, on which PC / card, until about when. Empty list if nothing.
next_steps:
  - The very next thing to do, concrete enough to start without asking.
files_touched:
  - C:\LocalAI\Panel\parts\10_hardware_services.py   # what changed in it
dont_touch:
  - Things the next session must leave alone and why (another chat's files, a running build).
waiting_on_owner:
  - Decisions or actions only he can do (restart, merge, a choice). Empty list if none.
open_questions:
  - Unknowns worth checking.
notes: >
  Anything else short that the next session needs (gotchas found, numbers measured).
```

## Rules
- One file per hand-off; never edit another chat's hand-off. A follow-up gets a new file that names the old one in `notes`.
- Keep it under about 60 lines. Link to DEVLOG entries or notes files instead of copying them.
- Also log the work in `Panel\DEVLOG.md` if code changed (the `panel-change` skill).

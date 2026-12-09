# HANDOFF for the Code chat (Local-Brain), overnight Nov 23, from the creator chat

Owner's asleep. Two other chats are working on the Dell's Unity project tonight. **You go after them.**

## Read first
1. **`C:\LocalAI\TALK-PROTOCOL.md`:** how the three chats share the Dell. You write **only `C:\LocalAI\talk-code.txt`** and read `talk-creator.txt` and `talk-game.txt`.
2. **`C:\LocalAI\Panel\HANDOFF-code-nov23-gpu-lanes.md`:** your actual tasks, plus what went live last night (runner lanes, Blender jobs on the Neurons). Not committed to git yet.

## Timing
- **Creator chat:** `ETA_DONE: 08:30` (KC Creature Creator app, builds creator67 and creator68, tested on the MSI Thin).
- **Main-game chat:** its ETA is in its own `talk-game.txt` once it fills that in.
- **Set a timer:** check both talk files every 10–15 min. Start your restart / deploy work only when **both** show `STATUS: DONE`.
- If a chat is **45 min past its ETA** with no new log line, follow protocol rule 4:
  1. Write `ASK` and wait 15 min.
  2. Then check `Claude-Tasks\in` and the newest `Logs\panel\unity-*.log` yourself.
  3. If nothing has moved for 15 min, go ahead.

## What you can do while they work (no restart, no Unity build)
- **Task A:** the git commit of last night's Local-Brain work (the file list is in the gpu-lanes handoff). Ask Owner about a branch in the morning, or commit on the current branch and say so in `talk-code.txt`.
- **Task B, step 1 only (look, don't change):**
  - read `Tools\Run-Queue.ps1` and the picture-helper parts
  - write the exact GPU-slots plan + time estimate into `talk-code.txt` and `Panel\DEVLOG.md` as a plan entry
- **Task C:** prepare the lanes / blendjob page UI on a copy of the files.
  - Take the "before" screenshot now.
  - Deploy only after both chats are DONE.

## What waits until both are DONE
- Any Local-Brain restart (`{"tool":"restart_panel"}`) and the deploys that need one: GPU slots, lanes UI.
- Any GPU-slot test batch on the P40 / 5060 / MSI. The game chat may be using the asset queue.

## Don't touch
- The creator chat's files: `Tools\Unity\Runtime\KCCreator*.cs`, `KCPartLib.cs`, `Editor\KCCreator*.cs`, `C:\LocalAI\Assets\Creator\`.
- The game chat's Unity files.
- Other chats' notes and talk files.
- House rules: never `panel-config.json` / `Keys\` / `remote.json` / `nodes.json`. Run tests on the Z440. Log everything in DEVLOG / GUIDE.

## When you finish
Set `STATUS: DONE` in `talk-code.txt` with a `DONE:` line (what's deployed, the self-test result, screenshots) for Owner.

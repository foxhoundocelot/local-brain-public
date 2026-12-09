---
name: overnight-talk
description: "Use when several chats work on the Dell at once (overnight runs, game / creator / code chats): talk files, Unity build claims, shared files and when the code chat may restart."
---

# Overnight chats sharing the Dell

The full rules are in `C:\LocalAI\TALK-PROTOCOL.md`; read it once per session. The short version:

1. **Your file only.** Each chat writes only its own `C:\LocalAI\talk-<chat>.txt` and reads the others
   (`talk-creator.txt`, `talk-game.txt`, `talk-code.txt`). Never edit another chat's file.
   Exception: when Owner stops a Dell build from Local-Brain (Stop build / `/stopbuild`), Local-Brain sets that
   chat's `UNITY_BUILD` to `none (stopped from Local-Brain HH:MM)` and adds a `BUILD:` line. Treat the build as gone.
2. **Top block, kept current** (rewrite in place):
   ```
   STATUS: WORKING | BUILDING | TESTING | WAITING | DONE
   ETA_DONE: HH:MM
   UNITY_BUILD: none | claimed <name> HH:MM | running <name> since HH:MM
   NOW: <what, which PC / card, until about HH:MM>
   UPDATED: HH:MM
   ```
   Below `---`: append-only log, `HH:MM  <MSG|EDIT|BUILD|ASK|ANSWER|DONE>: <text>`.
3. **One Unity build on the Dell at a time.** Read the other chats; if one has `claimed` / `running`, wait and re-check every
   5 min. Otherwise claim, wait about 60 s, re-read; a tie goes to the main-game chat. Check `Claude-Tasks\in` is empty,
   queue, set `running`; set `none` when the result is in `Claude-Tasks\out`.
4. **Shared Unity files** (`KCAutoTest.cs`, `KCKeys.cs`, `KCHud.cs`, `KCRift.cs`, `KCBuildMenu.cs`, `Editor\LocalAIStore.cs`):
   re-stage right before editing, change only your part, log `EDIT: <file> - <what>`.
5. **Code chat:** no Local-Brain restart and no own builds while a game chat shows BUILDING, TESTING or a claimed / running
   build. Start when both show DONE. 45 min past a chat's ETA with no new line: write `ASK`, wait 15 min, then check
   `Claude-Tasks\in` and the newest `unity-*.log`; if nothing moved for 15 min, go ahead.
6. **Questions:** `ASK:` in your own file; answers come as `ANSWER:` in theirs. Check the others at least every 10 min and
   always before a build or restart.
7. **Done:** `STATUS: DONE` and one `DONE:` line (what's built, build names, where the screenshots are). Then `/session-handoff`.
8. Callosum isn't live yet: don't create `C:\LocalAI\Callosum` (see `notes-callosum.txt`).

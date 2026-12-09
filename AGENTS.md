# C:\LocalAI - for any AI agent working here

**Read `C:\LocalAI\CLAUDE.md` first.** It holds the house rules, Owner's preferences, the folder map and the machines.
It is written for Claude Code but applies to every agent (Gemini, Codex, Local-Brain's own agents).

**Antigravity / Gemini:** you can use Local-Brain directly through the `local-brain` MCP server. How, and its tools:
`C:\LocalAI\Handoff\ANTIGRAVITY-LOCAL-BRAIN.md`.

The step-by-step workflows are plain Markdown files any agent can read:

| Task | Read |
|---|---|
| Change Local-Brain / Neuron code, log it, restarts | `.claude\skills\panel-change\SKILL.md` |
| Get files into a Unity project, save Unity builds | `.claude\skills\unity-delivery\SKILL.md` |
| Overnight chats sharing the Dell | `.claude\skills\overnight-talk\SKILL.md` (and `TALK-PROTOCOL.md`) |
| Hand work to the next session | `.claude\skills\session-handoff\SKILL.md` |

## Asset queue (the one workflow non-Claude agents need inline)
- "Use the asset pipeline to make X": write a job file into `C:\LocalAI\Queue\Inbox\` (any name ending .txt). The watcher
  (`Tools\Run-Queue.ps1 -Watch`) picks it up within a minute.
- Format:
    set = Cyberpunk
    name | height_m | description | front/side | voxels_per_m
  One solid object per line, lowercase_name, real height in metres (people 1.75 m), default 32 voxels/m. Solid shapes, no text.
- `Queue\PAUSED` exists = paused: tell Owner, don't delete it. Progress: `Queue\Queue-Log.txt`. Results: `Assets\<set>\<name>\`.
- About 45 min per asset. Good at organic shapes and props; weak at thin cloth, crisp edges, text, buildings with interiors.

## Ask the brain first
`python C:\LocalAI\Tools\ask_brain.py "question"` answers past-project questions from the Local-Brain libraries (local AI, free).

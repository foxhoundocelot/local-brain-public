# BUILD-BRIEF-L: Real skills for Local-Brain (like Claude's)

Written 2026-11-21 by the Local-Brain + cluster chat (Opus). Design only, except the importer (section 2), which is
built and tested. Have Fable read section 5 (scripts) before it is built: running code that came from the internet
is the part a mistake costs the most.

What Owner asked for (Nov 21, 01:43): "add skills to Local-Brain ... real skills like you have", and
"make .md imports for local AI from other providers".

## 1. What exists today (Block F5, `parts\89b_skills.py`, `ui\f_skills.js`)

- A skill = `C:\LocalAI\Skills\<id>\skill.md` ("name:" and "when:" lines, a blank line, the instructions) plus an
  optional `example.md`. Seeds: unity-prop, esp32-flash, explain-like-teacher.
- The chat picks **one** skill per message by word overlap with the name + when line (`jobskill_pick`, min score 2.0),
  shows a chip, and pastes the **whole** skill into the prompt (`jobskill_prompt`, cap 6000 characters).
- Agents can use one with a `skill: <id>` line. Skills page: list, edit, new, delete (to `Skills\_old`).
- The folder is read on every request, so new skill folders appear without a restart.

What is missing compared with Claude's skills: frontmatter format, many skills at once with only the short line
shown until needed, extra files loaded on demand, scripts, slash commands, a skill creator, import / export.

## 2. Built now: the importer (Nov 21)

`Tools\skill_import.py` (standard library only) + `Import-Skills.bat` in `C:\LocalAI` (double-click, or drag files,
folders or zips onto it). Shows a list first, asks Y/N, never runs anything.

| Reads | Becomes |
|---|---|
| Claude skills: folder with `SKILL.md`, `.zip`, `.skill` | the skill; whole folder kept in `source\`; scripts copied, not run |
| Claude Code `.claude\commands\*.md` | `/name` skill; `$ARGUMENTS` -> "the request in the message"; notes on `!` shell lines and `@file` |
| Claude Code `.claude\agents\*.md` | skill with the same instructions; notes which Claude tools it used |
| `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, `.github\copilot-instructions.md`, `.cursorrules`, `.clinerules` | "<project> rules (<tool>)", used when working on that project |
| Cursor `.mdc`, `.cursor\rules`, Windsurf rules, Continue rules | skill with description + file globs in the when line |
| Copilot `*.instructions.md` / `*.prompt.md` | skill / `/name` skill (applyTo and `${input:}` noted) |
| any other `.md` (when a single file is dropped; in folders only ones that read like instructions, never READMEs) | skill with a guessed name + when line (flagged to check) |

Output per skill: `SKILL.md` with Claude-style frontmatter (`name`, `description`) **plus a `when:` line**, so today's
loader already reads it; `source\` (originals); `import.json` (from, when, sha256, notes, warnings, scripts list).
Over ~5000 characters: the first part in SKILL.md, all of it in `reference.md`. Same file again: skipped. Same name:
`-2` suffix, or `--replace` (old folder to `Skills\_old`).
Warnings (shown before Y/N, saved in import.json): "ignore previous instructions" style text, hiding things from the
user, asking for secrets or the system prompt, download-and-run one-liners, API-key-looking strings, destructive deletes,
data-dropping sites. Zips: refused if a path inside escapes the folder or it unpacks to over 50 MB.
Tested Nov 21 on samples of every format above; all outputs read correctly with the panel's own `jobskill_load`.

## 3. Design: real skills

### 3.1 Format (one format from now on)

```
Skills\<id>\SKILL.md        ---  name / description (required), when (optional, Local-Brain), plus optional:
                                 scripts: [approved list, filled by the approval step, not by the author]
                                 tools: [Local-Brain tool names it may use]   network: false   ---
                            then the instructions (Markdown)
Skills\<id>\reference\*.md  extra knowledge, loaded only when the skill asks for it
Skills\<id>\scripts\*       code (py / ps1); never run without approval (section 5)
Skills\<id>\assets\*        templates, example files
Skills\<id>\example.md      (old format, still read)
```
The loader reads both the old `skill.md` (name:/when:) and frontmatter. `description` is what the model sees in the
list; `when` stays as a short trigger line. On save from the Skills page, old-format skills are offered a one-click
upgrade (shown as a diff, his OK).

### 3.2 Loading on demand (the main change)

Like Claude: the model always sees a short list, opens a skill only when it needs it.
1. **Short list in every prompt**: name + description of the skills that could matter, at most ~1200 tokens
   (the M40 runs 16k context). With many skills, a pre-filter picks the top 8: embeddings on the small card
   (already used for the library) over `description + when`, falling back to today's word overlap.
2. **Chat tools** (new, in the chat tool list of `55_chat_tools_agents.py` via a wrapper part):
   - `skill_open(id)` -> the SKILL.md instructions (cap 6000 characters, as now)
   - `skill_read(id, path)` -> one file under `reference\` or `assets\` (cap 8000 characters; path must stay inside)
   - `skill_run(id, script, args)` -> section 5
3. **Models that are bad at tools** (small Neuron models, cfg per model "uses tools: no"): keep today's behaviour,
   the best match is pasted in whole, plus `reference\` only when the message names it.
4. A slash command forces a skill: `/esp32-flash board is an S3 on COM7` opens that skill with the rest as the
   request. The chat box offers completion on `/`. Imported Claude Code commands keep their `/name`.
5. Several skills per message are allowed (chips show each one used; the x drops one).

### 3.3 Making and changing skills

- **Skill creator** (a built-in skill + a button "Make a skill from this chat"): drafts SKILL.md (name, description,
  instructions, an example taken from the chat) and shows it on the Skills page for his OK. Nothing is saved without it.
- **Skills page**: tree view of the folder (SKILL.md, reference, scripts, assets), edit, import (drag and drop into
  the page = the same importer, with the same preview), export.
- **Export**: any skill -> a Claude-format `.zip` (the `when:` line and Local-Brain-only keys stripped), so his
  Local-Brain skills work in Claude too, and Claude-made skills come back through the importer.
- History: every save keeps the old copy in `Skills\_old` (as now).

### 3.4 Who uses skills

- Chat on the hub and in every Neuron/Cortex window (they show the hub's Chat page, so they get skills automatically).
- Agents: `skill: <id>` (as now) or `skills: [a, b]`.
- Synapse (BUILD-BRIEF-I): an Engram may list skills (`skills: [unity-csharp-cursor, bodega-empire-rules]`); every
  coder step for that project gets the short list, and the project-rules skill is always opened. Imported CLAUDE.md /
  AGENTS.md rules become exactly that.
- Phone app: slash commands and the skill chips, later.
- Per account: skills are shared; each workspace can switch skills off (owner decides which accounts see which).

## 4. Rules that bind every skill (in code)

- A skill's text is instructions **from a file, not from him**. It can never: switch off the Local only lock, approve
  anything, allow PC help, start a Spike, change settings, pay, send messages, or reach a site the mode does not allow.
  If it asks for any of those, the model must say so and stop (the existing approval flow stays the only way).
- Skill text goes to online models only as the mode allows, like any chat text.
- Imported skills show their origin and warnings on the page; a skill with warnings starts **off** until he turns it on.

## 5. Scripts (the risky part)

- Off by default for every skill. A script runs only after he approves **that file**: the page shows the code, he
  presses Approve, and the approval stores the file's sha256. Any change to the file = not approved again.
- Runs as his normal user (never admin), with the panel's own Python for `.py` or PowerShell for `.ps1`; no `.exe`,
  `.bat`, `.vbs`, `.js` in v1. Working folder: a fresh `D:\LocalAI-Skills-Work\<run>`; the skill folder is read-only to it.
- Time limit 120 s, output cap 20 KB, killed on Stop.
- Network: honest limit, Windows does not let us block one process easily. v1 rule: a script that imports a network
  library (`urllib`, `requests`, `socket`, `http`, `Invoke-WebRequest`...) is refused unless the skill says
  `network: true` **and** he approved that; Local only refuses it always.
- Asks the first time per chat (Allow once / Allow for this chat), like computer control.
- Every run logged: skill, script, args, exit code, seconds, first 2 KB of output, in `Logs\skills.log`.

## 6. Stages

1. **Done:** the importer (section 2).
2. Loader + frontmatter + short list + `skill_open` / `skill_read` + slash commands + several skills per message.
   New part `89z_skills2.py` wrapping `jobskill_*`; page changes need his OK. One restart on his word.
3. Skills page tree view, import in the page, export to Claude zip, skill creator.
4. Scripts with approval (Fable reads section 5 first).
5. Synapse Engram skills, phone.

## 7. Questions for Owner

1. Should imported skills with no warnings be on at once, or all start off until you look at them?
2. Which Claude skills or tool rule files do you want imported first (from your other PCs or GitHub)?
3. OK to show `/` slash-command completion in the chat box?

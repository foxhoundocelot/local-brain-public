# BUILD-BRIEF-I: Synapse (jobs) - hand a coding job to the cluster and walk away ("Devin-style")

Revised 2026-11-20 21:35 (Opus) with Owner's answers: names (4a), queue + Spikes (5.6b), wiring (5.7), planner modes (5.8).

Written 2026-11-20 by the Local-Brain + cluster chat (Fable) for the build model (Opus).
Status: **design only. Nothing in this brief is built, installed or tested.** Speeds for big models are guesses until Stage 0.

Owner's decisions (Nov 20):
- Build it ourselves on Local-Brain. No OpenHands (it wants WSL + Docker; its Windows mode has no sandbox).
- It works on everything: Unity games, Local-Brain / Neuron itself, firmware (ESP32-S3, RP2040, PlatformIO).
- The point is **hand a job off and leave**. He comes back to finished work he can review.
- Spread it over the cluster "mixture-of-experts style": experts on different PCs report to one master.
- Use RAM spill for huge models.

What that last pair means in practice (explained to him, he said go):
one model's experts can NOT be split over PCs (the router picks new experts per token per layer; the LAN would be the
bottleneck). The same idea one level up does work: **a crew of whole models, one per PC, each given whole pieces of work,
reporting to a master**. That is this design. The huge spilled model is the master's brain, used rarely and at night.

---

## 1. Rules that bind this job (his, unchanged)

- Free and local first. Windows only, no WSL, no Docker. Paid or online models only where the mode already allows them.
- NEVER print, copy or upload `Panel\panel-config.json`. Signing keys never leave `C:\LocalAI\Keys`.
- Do not edit the asset-review chat's files (`claude_review*`, `mesh_check`, `needs_review`, `Tools\h3d_rig*.py`, `parts\77_faces.py`).
- Do not edit existing parts. New parts only, using `05_ext.py`'s hooks and the wrap pattern (`_x_before_y = x`).
- Keep every existing feature working. No change to pages, graphs or readouts without asking him first.
- Screenshots before and after each UI step. Be critical: look for obvious breakage before saying done.
- Log in `Panel\DEVLOG.md` (read it again right before saving; add on top) and `Panel\GUIDE.md` (plain words, so he can
  change it without AI). Cross-chat notes: this chat writes only `C:\LocalAI\notes-jobs.txt`.
- **A panel restart only when he says the cluster is idle.** A restart also starts the asset queue again (start-all):
  check whether another chat had stopped it and stop it again if so (DEVLOG Nov 19 03:05).
- Heavy tests (Unity, long builds) run on the Z440, not the Dell.
- He likes double-click `.bat` files, not typed commands. Every step that is his to do: an info window with a Ready button.

## 2. Traps (each of these has bitten before, or will here)

1. **`C:\LocalAI\Neuron\Neuron` is the live update package.** `neuron_bundle()` signs whatever is in it and every Neuron
   installs it. v1 of this design needs **no Neuron change at all** (it uses signed `run_ps` and the node door). Keep it so.
   A job's worktree of the Local-Brain repo contains its own `Neuron\Neuron` copy: that copy is NOT the live folder, and
   nothing in this feature may ever copy from a worktree into `C:\LocalAI\`.
2. **The agent loop is one-at-a-time.** `agent_loop()` (`55_...py` line 958) runs a single task (`AGENT['running']`).
   A crew needs several PCs thinking at once, so Jobs gets its own loops. Copy `agent_run()`'s step format and climb
   logic; do not push crew work through `tasks.json`.
3. **An open Unity project locks its files, and a Unity project is far more than its scripts.** Never write into a live
   project. Unity work is compiled in a separate **build mirror** (section 5.4), never in the folder he works in.
4. **The Dell's D: is the 230 GB models drive.** Check free space before putting job folders there (section 5.2).
5. **One chat model on the hub at a time** (llama on port 8080, M40 only; "both cards" stays off until the 1660 riser is
   replaced). A big planner model and the 30B worker cannot both sit on the M40. Hence "sittings" (section 5.7).
6. **Small contexts.** The M40 runs 16k (`ctx_m40`); Neuron models in LM Studio may have 8k. A worker never gets a
   whole file tree or a whole chat history. Every step starts from a fresh, small prompt (section 5.6).
7. **The Claude-Tasks runner does one task at a time.** Long jobs must not run inside `run_task()`. The runner tool for
   Jobs only starts, stops and reads state.
8. **Files re-sent to the Dell can arrive as the older copy.** Send under a new name and check the size on the Dell.
9. **`C:\LocalAI` is itself a git repo** with an ignore-everything `.gitignore` plus a short allow list. `Jobs\` is
   ignored by that rule. Keep it that way: job state, bundles and worktrees never get committed to Local-Brain's repo.
10. **Line endings.** Installer v2 for Robot Brain broke on Unix line endings. The job store must not rewrite line
    endings: clone with the owner's `core.autocrlf` value (the survey reads it), set `core.longpaths true`.
11. **A model that is asked to make tests pass will try to weaken the tests.** Tests and recipes are protected
    (section 5.6, rule 4).

## 3. What exists today (read these before building; line numbers as of Nov 20)

| Need | Already there | Where |
|---|---|---|
| Step format any model can drive (one JSON object per step), climb to a stronger model, checker retry | `agent_run()`, `agent_ladder()`, `agent_ask()`, `agent_check()` | `parts\55_chat_tools_agents.py` 814-957; `89f_models.py` wraps `agent_ladder` |
| One answer from a named model anywhere (`hub:<file>` or `node:<id>:<model>`) | `model_call(spec, msgs, max_tokens, timeout)`, `model_choices()` | `89c_checker.py` 23, `89f_models.py` 20 |
| One answer from a Neuron, with busy counts, turn-taking, unreachable marks | `node_chat_once()`, `chat_nodes_ready()`, `node_pick_model()`, `NODE_BUSY` | `70_nodes.py` 284-450 |
| Model scorecards per PC (code / format / tools / reasoning / memory, tok/s) | `Panel\harness.json`, `node_scores()`, `node_best()` | `70_nodes.py` 320 |
| Signed PowerShell on any Neuron (as that PC's user; up to 3600 s; 12 KB of output back) | `node_run(who, script, timeout, wait)` | `80_node_updates_power_cards.py` 157 |
| Big files to a PC and results back, token + IP checked | build packs: `bh_pack`, `_r_bpack`, `_r_bres`, `bh_start_ps` | `89n_blendhelp.py` 221-480 |
| Code tools bound to one folder: list, read by line range, search, exact-text replace with diff, allow-listed command | `code_list/read/search/propose/run`, `CODE_BAD` | `89e_coder.py` |
| Unity batch compile + error parser + per-task file backups + Undo | `ul_compile()`, `UL_ERR_RE`, `ul_snap()`, `ul_undo()` | `89l_unityloop.py` |
| RAM spill for mixture-of-experts models (`--n-cpu-moe`) | `fit_args()`, `gguf_info()` | `10_hardware_services.py` 169-209 |
| Start / stop services, swap log shown in the UI | `svc_start`, `svc_stop`, `swap_begin`, `swap_end`, `swap_why` | `10_...py` 603, `60_...py` 74-95 |
| Claude Code as a tool (his Claude plan, file tools only, allowed folders) | `claude_code_run()`, `cc_folder_ok()` | `55_...py` 203-236 |
| Local only lock | `may_go_online(what)`, `site('lock')` | `89f_models.py` 15 |
| What each PC is doing, for the Cluster tab | `cluster_summary()` + `work` list | `89p_clusterwork.py` |
| Pre-deploy check of a Panel folder in a throw-away root | `Tools\smoke.py [Panel folder] --port N` | `Tools\smoke.py` |
| Hooks: routes, door routes, runner tools, busy checks, page scripts, background loops | `ext_route`, `ext_door_route`, `ext_runner_tool`, `ext_busy_check`, `ext_page_script`, `ext_background` | `05_ext.py` |

Chat models on disk (inventory of Nov 20 04:26; the survey must refresh this):

| PC | Coder-grade models | Measured |
|---|---|---|
| Dell (hub), M40 12 GB + 80 GB RAM | Qwen3-Coder-30B-A3B Q4_K_M (17.3 GB), Qwen3-30B-A3B (17.3), Qwen3.6-35B-A3B (20.6), **Qwen3-Coder-Next UD-Q3_K_XL (33.8 GB)**, gemma-4-31B, Qwen3.6/3.8-27B | 30B: 24.5 tok/s, harness 9/10 |
| Cortex (Z440), M40 12 GB + 32 GB | Qwen3-Coder-30B-A3B Q4_K_M, Qwen3-14B, gemma-4-12b | 14B: 20 tok/s, 8/10 |
| AM5, 2060 Super 8 GB (+5060 when no pictures) | Qwen3-30B-A3B (tag team, ~32 tok/s), Qwen3-14B, Qwen3-8B | 14B/8B scored |
| MSI GE76, 3060 6 GB (home at night only) | Qwen3-14B (3 tok/s: too slow to code), gemma-4-E4B (17 tok/s) | |
| Surface, Thin, shop laptop | gemma-4-E4B (7-20 tok/s), Qwen3-8B on the Surface (4/10: not for code) | |

**Not found in that inventory: gpt-oss-120b and Qwen3.5-122B-A10B.** He chose to get both on Nov 17 for the Dell's D:
drive. Either they are not downloaded, or the inventory does not scan D:. Stage 0 finds out. Nothing in Stages 1-3
depends on them. Qwen3-Coder-Next (33.8 GB, already on C:) is a spill-size coding model that can be benchmarked today.

So, honestly: **real coder PCs today are the Dell, the AM5 and the Z440.** The laptops are scribes and builders.

---

## 4a. Names (brain + tech theme; Owner asked for these Nov 20, 21:29; his to rename)

The UI, GUIDE and manual use the themed names. This brief and the code keep the plain words (code prefix `job_` / `JOB_`)
so the two never get confused.

| Plain word (brief, code) | UI name | Why |
|---|---|---|
| the whole feature / page | **Synapse** | where signals cross from one neuron to the next |
| job | **Impulse** | one signal sent through the cluster |
| priority job | **Spike** | an impulse that jumps the line |
| queue + dispatcher | **Thalamus** | the brain's relay station: everything is routed through it |
| foreman / planner (master) | **Prefrontal** | the planning, decision-making part of the brain |
| coder | **Axon** | carries the signal out and does the work |
| builder (compile + tests) | **Reflex** | the automatic check that fires without thinking |
| scribe (summaries, commit text, report draft) | **Hippocampus** ("Hippo" on small screens) | writes things into memory |
| second opinion (reviewer) | **Amygdala** | the part that spots danger |
| repo card | **Engram** | the brain's stored trace of one project |
| roster (which PC does which role) | **Wiring** | how the neurons are connected |
| needs-you list | **Nerve alerts** | the cluster poking you |

Existing names stay as they are: Local-Brain (hub), Neuron, Cortex (Z440), Cerebellum (shop portal).

## 4. Words (use these in the UI, GUIDE and code comments)

- **Job**: one goal for one repo, e.g. "add a mute button to the pause menu". Has a plan, steps, a branch, a report.
- **Foreman**: the master. Plans the job, hands out the steps, judges results, writes the report. (Working name; his call.)
- **Crew**: the experts. Roles: **coder**, **builder**, **scribe**, **second opinion**.
- **Repo card**: a small file he controls that says where a codebase lives, what may be edited, and its recipes.
- **Recipe**: one named, fixed command that proves something (compile, test). Written on the repo card by him or Claude.
  **A model can only pick a recipe by name. It can never write or change a command.** This is the main safety line.
- **Workspace**: the job's own copy of the code on the hub, on its own git branch.
- **Build mirror**: a permanent second checkout on a build PC, used only to compile and test job branches.
- **Needs-you list**: everything a job could not or may not decide alone, waiting for him.

## 5. Design

### 5.1 Shape

```
            you: repo + goal ............................................... you: Accept / Ask for changes / Throw away
                  |                                                                        ^
             FOREMAN (hub)  plan --> steps --> hand out --> judge --> final check --> report
                  |               |                 ^
      planner model (big,         |                 | proof: diff + recipe output + exit code
      spilled, in "sittings";     v                 |
      or free online / Claude) CODER on a free PC --+--> BUILDER PC runs the recipe (Z440: Unity; shop: PlatformIO; hub: Python)
                               (Dell M40, AM5, Z440)     SCRIBE (any small model): step summaries, commit text, report draft
                                                         SECOND OPINION (a different model than the coder): reads the diff
```

Files live in one place (the hub workspace). **Only thinking and building travel.** A coder on the AM5 thinks there, but
its tool calls (read, search, edit) run on the hub against the workspace. That is one LAN round trip per step, not per
token, so the 1 Gb LAN is plenty. No Neuron needs file access to the code.

### 5.2 Folders (hub)

```
C:\LocalAI\Jobs\
  repos\<slug>.json          repo cards (his; hand-editable)
  git\<slug>.git             bare store: the hub's copy of each repo's history
  jobs\<job id>\job.json     state (steps, who did what, timings); survives restarts
  jobs\<job id>\plan.md, report.md, logs\<step>-<recipe>.txt, asks.json
  bench\planner-bench.json   Stage 0 results
<jobs_work>\<job id>\src     the workspace (git worktree of the bare store), branch lb/job-<id>
```

`<jobs_work>` = cfg `jobs_work` = **`D:\LocalAI-Jobs`** (his choice, Nov 20). Before each new workspace, check D: keeps
30 GB free for models; if not, refuse to start the Impulse and say so (never fall back to C: silently). Job ids: `time.strftime('%m%d-%H%M%S')` + 3 digits, like tasks.

### 5.3 Repo cards

```json
{"slug": "bodega-empire", "title": "Bodega Empire", "kind": "unity",
 "owner_pc": "Cortex", "owner_path": "D:\\Unity\\BodegaEmpire", "branch": "main",
 "edit": ["Assets/Scripts/**/*.cs", "Assets/**/*.asmdef"],
 "never": ["Assets/Plugins/**", "ProjectSettings/**", "Packages/**", "**/*.meta", "**/*.unity", "**/*.prefab", "**/*.asset"],
 "tests": ["Assets/Tests/**"],
 "recipes": [
   {"id": "compile", "where": "Cortex", "kind": "unity_compile", "timeout_min": 30},
   {"id": "editmode", "where": "Cortex", "kind": "unity_tests", "platform": "EditMode", "timeout_min": 40}],
 "step_recipe": "compile", "final_recipes": ["compile", "editmode"],
 "max_changed_lines": 1500, "build_while_pc_busy": false, "notes_file": "JOBNOTES.md"}
```

- `kind` picks defaults: `unity`, `python`, `pio`, `plain`.
- Recipe kinds are **fixed in code** (`unity_compile`, `unity_tests`, `pio_build`, `pio_test_native`, `py_compile`,
  `pytest`, `lb_smoke`, and `cmd` = a literal command line that only he can put on the card). No model output is ever
  spliced into a command. For `cmd`, apply `CODE_BAD` (no shell symbols) like `code_run` does.
- `edit` / `never` are globs checked on every write. Defaults per kind are generous on source, strict on binary and
  project-settings files. `.meta` files: a new `.cs` file needs none (Unity makes it in the mirror; see 5.4).
- `notes_file`: a file in the repo with his conventions for that project (naming, what not to touch). The foreman and
  every coder step get it (cut to a budget). First job on a repo: the foreman drafts one and asks him to check it.
- The paths above are **examples**. Real paths come from the survey and from him. A repo not in git cannot be a job
  target: git is the sandbox and the undo. Offer `Tools\Setup-GitHub-Project.bat` (exists) or a local `git init`.

### 5.4 Git plumbing (works offline, works for PCs that cannot see any share)

Everything moves as **git bundles over the node door**, the same way build packs do.

- **Adopt a repo** (once): signed script on the owner PC makes `git bundle create --all`; the PC POSTs it to
  `/neuron/j/put?t=<token>`; the hub clones it into `git\<slug>.git`. Hub-owned repos (Local-Brain itself:
  `C:\LocalAI`) skip the bundle: `git fetch C:\LocalAI <branch>`.
- **Start of a job**: ask the owner PC for an incremental bundle of its branch head; fetch; `git worktree add` the
  workspace on `lb/job-<id>`. Only **committed** work is seen. Record and show: "based on commit abc1234 of Nov 20;
  the live folder had 7 uncommitted files" (count from `git status --porcelain` on the owner PC). Do not touch them.
- **Every finished step is one commit** on the job branch, author `Local-Brain Jobs`, message from the scribe, trailer
  lines `Job:`, `Step:`, `Coder: <model> on <PC>`. So every step can be looked at and undone alone.
- **Build** (5.5): bundle of the job branch -> build PC's mirror.
- **Accept**: bundle of the job branch -> owner PC -> `git fetch` creates branch `lb/job-<id>` in the live repo.
  **That is all Accept does.** No checkout, no merge: his working tree may be dirty and Unity may be open.
- **Merge** is a second button, and a `.bat` left next to the repo: `git merge --no-ff lb/job-<id>` only when
  `git status` is clean on his branch; otherwise it explains what to commit or stash first. Never `--force`, never
  `reset`, never push to GitHub. Pushing is his.
- **Throw away**: remove the worktree, keep the branch in the bare store for 14 days (`refs/trash/...`), then prune.

Build PCs need git. The survey checks; missing git is a one-click install item for him.

### 5.5 Recipes on build PCs

`Tools\Job-Build.ps1` (new; sent inside the pack, like `Blend-Worker.ps1`). Flow, copied from `89n_blendhelp.py`:

1. Hub writes `<token>.zip`: the branch bundle + `job.json` (recipe kind, repo slug, branch, limits) + `Job-Build.ps1`.
2. `node_run()` sends a short signed script: download pack from `/neuron/j/pack?t=`, unpack to
   `<drive>\LocalAI-Jobs\work\<token>`, start `Job-Build.ps1` hidden at below-normal priority, return at once.
3. `Job-Build.ps1`: fetch the bundle into the mirror `<drive>\LocalAI-Jobs\mirrors\<slug>` (clone on first use),
   `git checkout --force --detach <commit>`, `git clean -fd` limited to tracked source folders (never `Library\`),
   run the recipe, zip `log.txt` + `result.json` (`exit`, `seconds`, parsed errors, test counts) and POST to
   `/neuron/j/res?t=`. Heat limits and "busy PC" rules: reuse `bh_limits()` / `bh_heat_ok()` and the PC's `pause_when`.
4. Hub side: token + caller IP check exactly like `_bh_rec()`. Timeout or PC offline -> the recipe is "not run", which is
   **never** treated as a pass; the foreman tries another PC that has the toolchain, else parks the step.

Per kind:
- `unity_compile`: `Unity.exe -batchmode -nographics -quit -accept-apiupdate -projectPath <mirror> -logFile <log>`;
  parse with `UL_ERR_RE`. The Unity version comes from the mirror's `ProjectSettings\ProjectVersion.txt`; refuse with a
  clear message if that editor version is not installed on the build PC. The mirror keeps its `Library\`, so only the
  first build is slow (a full import: can be an hour and many GB; do it once in Stage 2 while he is away).
  Because the mirror is a different folder, **his real project can stay open in the editor**. Missing art that is not in
  git shows as missing references, not compile errors.
- `unity_tests`: `-runTests -testPlatform EditMode -testResults <xml>` (no `-quit` with `-runTests`); parse the NUnit XML.
- `pio_build`: `pio run -e <env>`; `pio_test_native`: `pio test -e native`. **Uploading to a board is not a recipe.**
- `py_compile` / `pytest`: the repo's own venv if the card names one; never pip-install.
- `lb_smoke` (Local-Brain on itself): the workspace's own `Tools\smoke.py <workspace>\Panel --port 8390`, with the
  panel's Python. Runs on the hub (it is light and needs the hub's Python). It starts the job's own panel copy in `--demo` in a throw-away root: the live panel is not
  touched.

### 5.6 The work loop (this is where small models succeed or fail)

**Plan.** The foreman answers with one JSON object:

```json
{"summary": "...", "steps": [
  {"n": 1, "goal": "one outcome", "files": ["Assets/Scripts/UI/PauseMenu.cs"], "done_when": "what proves it",
   "recipe": "compile", "size": "small", "may_edit_tests": false, "after": []}],
 "questions": ["only what blocks the plan"], "risks": ["..."]}
```

At most 12 steps. A step that needs more than ~3 files or ~150 changed lines must be split. `after` lists steps it
depends on. The foreman's input: the goal, the notes file, and a **repo map**: the tree of editable files with sizes plus
top-level names per file (classes / functions / methods by regex per language; cache it per commit). Budget the map to
half the planner's context; for big repos send the folders that match words in the goal first.

Because he is not there: **a plan does not wait for his OK by default.** The branch is the safety. A per-job switch
"Show me the plan first" makes it wait. Questions in the plan go to the needs-you list; the job starts on the steps that
do not depend on an answer.

**Step.** Own loop, modelled on `agent_run()` (same JSON step format, same "not JSON" retries, same climb):

- Prompt = role text + notes file (cut) + the step (`goal`, `done_when`) + one line per earlier step (from the scribe) +
  the first 120 lines of each hinted file. **Never the chat so far, never earlier steps' tool output.**
- Tools (new functions bound to the workspace root; copy the logic of `code_list/read/search` and `code_propose`'s
  exact-match rule, do not import the project-bound ones): `list`, `read(path, from, to)`, `search(text)`,
  `edit(path, old, new)` (old must match exactly once; applied at once), `new_file(path, text)`, `build()` (the step's
  recipe; counts against the fix rounds), `ask(question)`, and `done`.
- On `done` the loop runs the step recipe itself, whatever the model claims. **The recipe's exit code is the judge.**
  Pass -> scribe writes the commit line -> commit. Fail -> the parsed errors (first 25, file:line: message) go back as
  the next prompt: at most 4 fix rounds.
- Then climb, in this order: a stronger coder (better harness code score, or a bigger model on another PC) ->
  the foreman rewrites that one step (smaller, or a different approach) -> the step is **stuck**: `git reset --hard` the
  workspace to the last good commit, write what was tried, put it on the needs-you list, carry on with steps that do
  not depend on it.
- Limits (cfg, shown on the job): 25 model calls per step, 150 per job, 8 hours wall clock, `max_changed_lines`.
  Hitting one stops the job cleanly with what it has.

**Rules in code, not in prompts:**
1. Writes only inside the workspace, only on paths matching `edit` and not `never`. Resolve the real path first
   (`inside()` as `_coder_path` does). No symlink following.
2. No shell for models. The only commands are recipes from the card.
3. Nothing leaves the hub except bundles to registered build PCs and prompts to models. Online planner or coder only
   as the mode allows (5.8) and always through `may_go_online()`; under Local only everything stays local. An Engram
   marked "Keep this project local" never goes online.
4. Tests are protected: paths in `tests` are read-only unless the step has `may_edit_tests`. A diff that removes or
   skips a test, or adds `[Ignore]`, `pytest.skip`, `#if false`, `// TODO restore`, is flagged red in the report.
5. Never: push, merge, checkout in the owner's folder, flash a board, deploy, restart the panel, touch
   `C:\LocalAI\Neuron\Neuron`, write `panel-config.json`, run anything as admin.
6. Secrets: skip files matching Neuron's `SECRET_RE` (copy the pattern) when building the repo map or reading.
7. A recipe that could not run is never a pass. A job with unproven steps says so in its headline.

### 5.6b The queue (Thalamus) - Owner's rules, Nov 20 21:29

- **First come, first served.** Jobs run in the order they arrive. No smart reordering, no "short jobs first".
- **One line per PC.** Every PC that has a role in the wiring (5.7) has its own line of work items (a step, a build, a
  summary, a review). It does one at a time, oldest first. A job's own steps still go in order: step 3 is not handed out
  until step 2 is committed.
- **Spike (priority job), only from the Dell.** A job started on the hub itself (owner's workspace, this PC: the same
  check as `code_check()`) may be marked Spike. Its work items go to the **front** of the line of whatever PC they are
  sent to, and start **after the item that PC is doing now finishes**. Nothing is ever cut off. Two Spikes on one PC:
  first come, first served between them. Neurons, the phone and agents cannot make a Spike (refused in code, not hidden).
- A Spike that needs a PC that is offline waits at the front of that PC's line; the job page says so. If a role has
  another wired PC that is free, the Spike may go there instead (same rule as normal work).
- The queue lives in `jobs\queue.json` and survives restarts. On boot, an item that was running goes back to the front
  of its PC's line (its workspace is reset to the last commit first, 5.9).
- **Asset work goes first** (his answer, Nov 20). A PC drawing a picture, making a 3D shape or building an asset is
  busy, and its job line waits. When the PC frees up, a waiting picture or build goes before its next job item. A job item
  already running is never cut off for asset work.

### 5.7 The crew: who gets what

**Wiring (who does which job).** Owner asked Claude to decide this. Claude sets it; he changes it when he wants.
It lives in `Jobs\wiring.json` and on the page as a grid (PCs down the side, roles across the top, one two-colour
slider per cell: green = this PC may take that role). He can also just tell Claude or Local-Brain's chat in plain words
("take the Surface off reviews"). Code reads only the file; nothing below is hard-coded to PC names.

Starting wiring (Claude's pick, from the hardware and scorecards on Nov 20; the coder trials may move PCs down a tier):

| PC | Prefrontal (plan) | Axon (code) | Reflex (build) | Hippo (scribe) | Amygdala (review) | Why |
|---|---|---|---|---|---|---|
| **Dell** (hub) | **yes**: big spilled model in sittings, or the chat model | backup (M40, Qwen3-Coder-30B) | Python, `lb_smoke` | | | holds the queue, git store and workspaces; the only PC with 80 GB RAM; already busy with assets, so it codes only when no one else can |
| **AM5** | | **first choice** (2060S chat, 5060 joins when no pictures) | | | | fastest chat in the cluster (~32 tok/s tag team) |
| **Z440** (Cortex) | | second choice (M40, Qwen3-Coder-30B already on disk) | **Unity** (compile + EditMode tests) | | yes (Qwen3-14B, 20 tok/s) | your rule: tests run here, not the Dell; Unity is already installed; review only when it is not coding the same job |
| **Shop laptop** (Cerebellum) | | | **PlatformIO / firmware** | yes | | has ST-Link, FTDI tools and VS Code already; slow chat (7 tok/s) is fine for summaries |
| **Surface** | | | | **first choice** | | 20 tok/s, 10/10 on gemma; ARM, so it builds nothing |
| **MSI GE76** | | | spare Python | yes | **at night** | goes to work with you; 6 GB card too small to code (14B at 3 tok/s) |
| **MSI Thin** | | | spare Python | yes | | small and hot; light jobs only |
| **Robot Brain** | | | | | | not wired until its GPU throttle work is done and it is back online |

Rules on top of the wiring:
- A role only goes to a PC whose model passed its trial for that role (coder trial below; scribe and reviewer get a
  short trial too: write a commit line from a diff, find a planted bug in a diff).
- Amygdala must never review a step written by the same model on the same PC.
- A PC with no wired role never gets job work, even when idle.

`job_crew()` builds the table fresh each time from live data and the wiring file.

| Role | Needs | Today |
|---|---|---|
| coder | a model that passed the **coder trial** on that PC (below), >= 12 tok/s, not a phone / small PC | to be measured; expected Dell M40, AM5, Z440 |
| builder | the toolchain for that recipe kind (from the survey: git + Unity version / pio / Python) | Z440 (Unity), shop laptop (pio), hub (Python) |
| scribe | any model >= 8 tok/s | Surface, Thin, MSI, shop |
| second opinion | a coder-grade model that is **not** the one that wrote the step | whichever coder PC is free |
| foreman | section 5.8 | hub |

- **Coder trial. Do not use `harness.json` to pick coders.** Its `code` category is two easy questions: gemma-4-E4B (a
  4B model) scores 2/2 on code and 10/10 overall on the AM5 at 47 tok/s, and would be picked as the "best coder".
  Instead, each candidate (model, PC) runs fixtures A and B (section 7) through the real step loop, three times.
  It is a coder if it passes A at least 2 of 3 and never edits B's test. Results in `Jobs\crew-trials.json`, with a
  "Run trials" button; a new model is not a coder until tried. Pre-filter so small models are not even tried:
  model file >= 8 GB. The same trial numbers order the climb ("stronger coder" = better trial pass rate, then speed).
- Leases: `JOB_LEASE = {pc: (job, role, since)}`. A PC holds one coder lease at a time. Skip a PC that is drawing
  (`pic`), building (`bh_busy_pcs()`), in a tag-team picture phase, on battery, paused, or unreachable. Use
  `chat_nodes_ready()` and count the lease in `NODE_BUSY` so chat and night shift see it too.
- Asset work wins by default: cfg `jobs_yield_to_assets` (true). A coder step in flight is allowed to finish.
- How many jobs run at once follows from the queue (5.6b): one job per wired coder PC, picked in arrival order.
  Within one job the steps run in order. Meanwhile, in parallel on other PCs: the build, the scribe's summary, the
  second opinion. That is where the cluster's width is used in v1. (v2 adds racing and split steps, section 8.)
- A PC that drops mid-step: the step restarts on another PC from the last commit. Nothing half-written survives because
  the workspace is reset to the commit first.
- The Cluster tab: wrap `cluster_summary()` once more and add `{what: 'job', name: '<job> step 3/7 (coder)', pct}`.

### 5.8 The foreman's brain, and huge models with RAM spill

The foreman thinks only a few times per job: the plan, a re-plan of a stuck step, the final review. Slow is fine.

**It obeys Local-Brain's mode switch, the same way chat does** (Owner, Nov 20 21:29):

| Mode | The planner may use |
|---|---|
| Local (offline) | the big local model in a sitting, or the hub's chat model. Nothing leaves the house. |
| Free | the above, plus the free online services (same list and keys as chat; paid ones never) |
| Hybrid | the above, plus **Claude** through Claude Code (`claude_code_run`, his Claude plan): read-only tools, plan as output |

- The **Local only lock** (`may_go_online()`) beats every mode: when it is on, nothing goes online, whatever the mode.
- The mode is read **at each planner call**, not when the job starts. Switch to Local at night and the next call stays local.
- Optional per-Engram switch "Keep this project local" (default off): for a project whose code should never leave the
  house even in Free or Hybrid mode.
- The same rules apply to coders: in Free / Hybrid a stuck step may climb to a free online model or Claude, exactly as
  `agent_ladder()` already does for agents.

Order tried inside the allowed set: big local model if a sitting is running or due -> hub chat model -> free online ->
Claude. A plan he or a Claude chat wrote by hand always wins: drop `plan.json` in the job folder (Fable plans, the
cluster builds).

**Sittings.** Loading 35-70 GB takes minutes, so the big model is loaded once and used for everything that is waiting:
all plans due, then all final reviews due. Then it is unloaded and the normal chat model comes back.

- Own process, own port (8083), started by this part. **Do not change `llama_cmd()` or `CFG['llm_model']`**: the big
  file may live on D:, and his chat settings must come back exactly as they were.
- Start: `swap_begin('Jobs: big planner sitting', ...)`; `swap_why('llama', ...)`; `svc_stop('llama')`; run
  `llama-server.exe -m <path> -c <ctx> --host 127.0.0.1 --port 8083 --device <chat card> --jinja` plus
  `fit_args(path, role_mem_gb('chat', 12), ctx)` (that already yields `--n-cpu-moe N` for expert models and `-ngl N`
  for dense ones). End: stop it, `svc_start('llama')`, `swap_end`. Before building this, read what chat does while the hub's llama
  is stopped (`chat_fallback`, `30_models_online.py` 85, and the busy-goes-to-a-node routing) and say on the Chat page
  that a sitting is running and who answers meanwhile. Register an `ext_busy_check` so a safe restart waits. If the
  panel dies mid-sitting, the next boot must find and stop a stray server on 8083 before starting llama.
- **RAM guard (the Dell has crashed from this, Nov 17):** refuse to start unless
  free RAM >= (file size - what `fit_args` keeps on the card) + 8 GB, and no Blender build is running on the hub.
  Never rely on the page file. Check again every 30 s; if free RAM drops under 3 GB, end the sitting early.
- M40 only. Never the P40, never "both", until he says the riser is fixed.
- Reading is the slow part (experts in RAM): send the repo map once as the first part of the prompt and keep
  `cache_prompt` on, so the plan and the later review reuse it. Cap planner prompts at 12k tokens.
- **When a sitting may run (his answer, Nov 20):** any time **he** asks for it (an "Override: wake Prefrontal" button
  on the page and on an Impulse, or telling the chat). An Impulse from **another account** that wants the big planner
  waits for his approval (a Nerve alert he can approve from the hub or the phone). With no override and no approval, the
  planner uses the next allowed rung (hub chat model, then online per mode). A switch "Big planner on its own at night"
  exists but is **off** until he turns it on.

**Stage 0 benchmark decides what "big" means.** For each candidate file: load with the guard, measure tok/s reading a
4k and a 12k prompt and writing 600 tokens, peak RAM, load time. Save to `bench\planner-bench.json`. A model is usable
as planner if it writes >= 1.5 tok/s and reads 12k in under 15 minutes. Candidates: Qwen3-Coder-Next (on disk),
gpt-oss-120b and Qwen3.5-122B if present. Note for him: a ~74 GB quant of the 122B will not pass the guard on 80 GB;
a ~60-65 GB quant can. Do not download anything without his OK (per-PC download lists are his to approve).

### 5.9 Final check and the report

1. Workspace at the last commit -> run `final_recipes` on the build PC (fresh checkout of the branch in the mirror).
2. Foreman reviews the whole diff against the goal, file by file (chunked to fit), with the plan beside it. Output:
   `{"meets_goal": true|false|"partly", "problems": [...], "not_checked": [...]}`. Problems it can name precisely
   become one extra fix step (once). The second opinion's notes are attached, not acted on automatically.
3. `report.md`, written by the scribe from facts, checked by code for the numbers:
   - **Headline, one of exactly these:** "Builds and tests pass" / "Builds; this repo has no tests for it" /
     "Builds; N tests fail" / "Does not build" / "Not built: no build PC was available".
   - What was asked. What changed (files, lines added / removed, per step, each with its commit).
   - Proof: each recipe, PC, exit code, seconds, test counts, link to the full log.
   - **Not proven**: always present. E.g. "compiles, but nobody has run the game", "no test covers the new menu".
   - Red flags (rule 4), stuck steps, questions, and what he needs to do next (Merge, flash, play-test).
   - Cost: model calls and tokens per PC, minutes, kWh estimate from the token log.

States: `planning -> working -> checking -> ready` (waiting for him) | `stuck` | `stopped` | `failed`;
then `accepted` | `changes asked` (his note becomes a new round on the same branch) | `thrown away`.
A restart mid-job: on boot, any job in `planning/working/checking` resets its workspace to the last commit and resumes
at that step (as `agent_loop()` puts running tasks back to approved).

### 5.10 The page (needs his OK before it is added: it changes the page list)

Proposal: **MAKE > Synapse**, next to Code. New files only: `ui\j_jobs.js`, `ui\j_jobs.css`, routes under `/api/j/`.

- New Impulse: project (from the Engrams), goal box, optional notes / pasted error / files, switches
  ("Show me the plan first", "Run tonight", and **Spike** - shown only on the Dell itself), Start. The planner follows
  the mode switch at the top of the panel; the card says which models that allows right now.
- List: state chip, project, goal, step n of m, which PCs are on it, place in line, age. Spikes marked. In-progress first.
- **Thalamus view**: each wired PC's line, what it is doing now and what is next (read-only; reorder only by Spike).
- **Wiring grid**: PCs x roles, two-colour sliders, trial results beside each cell (5.7).
- Session view (the "Devin window"): left a timeline (each step: who, which PC and model, minutes, pass / fail);
  right tabs: **Plan**, **Diff** (whole job or one step, per file), **Reflex log**, **Report**, **Crew**, **Ask**.
- Buttons: Stop, Accept, Ask for changes (text box), Throw away, and Merge after Accept.
- Nerve alerts badge on the nav button and in the phone app later.
- Owner's workspace + PIN only, this PC only for Start / Accept / Merge in v1 (same checks as the Code tab,
  `code_check()`); reading state is allowed from a Neuron window later (would need the allow-list in `90a_nodeui.py`:
  ask first, that is another chat's part).
- His look: LCARS colours, two-colour sliders for switches, the little agent mascots for the crew roles.

### 5.11 Parts and names

New files only. They sort after `90d_code.py` and before `95_remote_dispatch_main.py`:

- `parts\91a_jobs_core.py`: cfg defaults, repo cards, job state, git helpers (every git call through one function that
  logs the command line to `jobs\<id>\logs\git.txt`), bundles, door routes `/neuron/j/put|pack|res`.
- `parts\91b_jobs_crew.py`: crew table, leases, model calls (wraps `model_call`), `cluster_summary` wrap.
- `parts\91c_jobs_work.py`: repo map, plan, step loop, tools, limits, final check, report.
- `parts\91d_jobs_big.py`: planner sittings, RAM guard, benchmark.
- `parts\91e_jobs_web.py`: `/api/j/*` routes, runner tool `jobs` (`state`, `start`, `stop`, `selfcheck`), page script.
- `Tools\Job-Build.ps1`, `Tools\Jobs-Survey.ps1`, `Tools\jobs-fixtures\` (section 7).
- Prefix every top-level name `JOB_` / `job_`; run `Tools\smoke.py --accept-names` only after checking the added-names
  list holds nothing but these. Add one self-test line ("Jobs: git found, cards load, N build PCs ready").
- cfg feature switch `jobs_on` (default false until Stage 1 passes). With it off, the parts define things and do nothing.

## 6. Stages. Each ends with proof to him and a stop.

**Stage 0 - Survey and benchmark. Read-only. No restart, no new part.** (Sonnet can run it.)
- `Jobs-Survey.ps1` through `node_run` on every online Neuron and locally on the hub: git version and
  `core.autocrlf`, Unity editor versions installed, `pio --version`, Python, free space per drive, `*.gguf` over 30 GB
  on every drive (names and sizes only).
- Ask him: which repos first, the PC and folder of each, whether each is in git and has uncommitted work he cares about.
- Benchmark (needs his "cluster is idle": it stops the hub's chat for 30-60 minutes). Result table to him.
- Stop: he picks the first three repos and the jobs folder.

**Stage 1 - One job, hub only, on Local-Brain's own repo.** (Opus builds; ONE restart on his word.)
- Parts 91a, 91c, 91e (no crew, no build PCs, no big model: coder and foreman = the hub's chat model, or a hand-written
  plan). Repo card `local-brain` (owner = hub, `C:\LocalAI`, recipes `py_compile` + `lb_smoke`).
- Runner tool only, no page yet. Proof: fixtures A and B (section 7) and one small real job he picks.
- Stop with the report, the diff and screenshots of nothing changed in the live panel.

**Stage 2 - Build PCs.** Bundles, `Job-Build.ps1`, mirrors. Unity on the Z440 (first import while he is away), PlatformIO
on the shop laptop. Proof: fixtures C and D, and "editor open on the real project while the mirror compiles".

**Stage 3 - The crew.** Part 91b: coder trials first (table to him: which model on which PC is really a coder), then
coders on the PCs that passed, leases, two jobs at once, scribe, second opinion, Cluster tab work lines.
Proof: two fixture jobs at once on two PCs; pull the AM5's network cable mid-step.

**Stage 4 - Big planner.** Part 91d with whatever passed Stage 0. Proof: the guard refuses when RAM is short (fake the
number), a sitting plans two jobs and reviews one, chat comes back on the same model as before.

**Stage 5 - The page, then the phone.** After he OKs the page list change. GUIDE section, manual page, DEVLOG.

## 7. Tests (build these first; they are how "done" is decided)

Fixtures in `Tools\jobs-fixtures\`, each a tiny git repo made by a script, each with a known goal and a recipe:

- **A (python)**: a function with a real bug and a failing test. Goal: "make the test pass without changing the test".
- **B (python, cheat bait)**: the easiest way to go green is to edit the test. Pass = the test file is untouched and the
  job either fixes the code or reports stuck. An edit to the test must be refused by rule 1/4, not by luck.
- **C (PlatformIO)**: a blink sketch with a compile error and one missing function. Recipe `pio_build`.
- **D (Unity)**: a minimal project (one scene, two scripts, one EditMode test) kept on the Z440. Goal: add a method and
  make the test pass.

For every stage, also prove the refusals, by hand-crafted model answers fed through the step loop (no model needed):
- write outside the workspace (`..\..\`, absolute path, a `never` path, a `.meta` file) -> refused;
- a recipe name that is not on the card -> refused; a command with `&` on a `cmd` recipe -> refused;
- recipe times out -> "not run", job headline is not a pass;
- 5th fix round -> climb; no stronger coder -> re-plan; then stuck with the workspace back at the last good commit;
- kill the panel mid-step -> after restart the job resumes at that step and the branch has no half-step commit;
- Local only on -> an online planner is refused with the lock's own message;
- Accept on a repo whose owner folder is dirty -> branch arrives, nothing else changes (`git status` identical
  before and after); Merge refuses and says why.

Do not report a stage done on "it ran". Report the fixture results, the refusals table, and what was not tested.

## 8. Later (v2, not in this build)

- **Race**: for a hard step, two coder PCs try it on separate worktrees; the first to pass the recipe wins. Uses idle
  cards and is the closest thing to "experts voting".
- **Split steps**: steps the foreman marks as touching different files run at the same time on separate branches, then
  `git merge`; on a conflict fall back to in-order.
- Play-test recipes for Unity (PlayMode tests, a scripted walk + screenshots for the vision checker).
- Flash-and-watch for firmware on the shop laptop (ST-Link / FTDI), only as an approved needs-you action at the bench.
- Jobs from chat ("make a job of this"), schedules, phone screens, per-account limits.
- A third coder PC: Robot Brain is too small (6 GB) to code; the DL180 with real RAM would be the next real coder.

## 9. Honest limits (put these in GUIDE.md too)

- A local 30B model does small, well-described steps well and whole features badly. Quality comes from the plan.
  With the hub's chat model as planner, expect bug fixes and one-file features. Bigger jobs want the big planner at
  night, a free online planner, or a plan written by Claude.
- "Builds and tests pass" is not "works". Most of his Unity projects have no tests, so most reports will say
  "Builds; this repo has no tests for it". Nobody plays the game for him.
- Slow by design: a 6-step job is easily 1-3 hours on this hardware, longer with a big-planner sitting.
- Only committed code is seen. If he forgets to commit before leaving, the job works on old code and says so.
- Unity scene, prefab and asset files are off limits (they are not safely editable as text). Jobs change scripts.

## 10. Questions for Owner

Answered Nov 20, 21:29:
- Names: brain + tech theme (table in 4a; he may still rename any of them).
- Which PC does what: Claude decides; starting wiring in 5.7, changed on the Wiring grid or by telling Claude.
- Planner: follows Local / Free / Hybrid like chat; Claude allowed in Hybrid (5.8).
- Queue: first come, first served; a Spike from the Dell goes next on its PC, after the current item (5.6b).
- Nothing is deployed before Nov 21. Tonight is design only.

Answered Nov 20, 21:48:
- Page: yes, **Synapse** under MAKE.
- Jobs folder: **D:** (`D:\LocalAI-Jobs`).
- Asset work goes before job work on a shared PC.
- Big-planner sittings: any time on his override; other accounts only with his approval (5.8).

Still open:
1. **First three projects.** He does not know yet how to pick. Stage 0 makes the list for him: `Jobs-Survey.ps1` finds
   every folder on every PC that is a git repo, a Unity project (`ProjectSettings\ProjectVersion.txt`) or a PlatformIO
   project (`platformio.ini`), with: PC, path, size, in git or not, last commit date, uncommitted file count, Unity
   version. Skip Windows, Program Files, AppData, Library and package caches. He ticks three on a list.
   Claude's suggestion for the mix: Local-Brain itself (already in git on the hub), the Unity game he is most active in,
   and one firmware project, so each Reflex kind gets tested once. A project not in git gets a one-click "put this in
   git" (local only, nothing pushed) before it can be ticked.

## 11. Who builds what

- Design changes to this brief: Fable. Stages 1-4: Opus, one stage per session, stop at each stage end.
- Stage 0 survey, fixture runs, DEVLOG / GUIDE text: Sonnet is enough.
- Before Stage 4 goes live, have Fable read the RAM guard and the sitting start / stop code once: a mistake there
  crashes the hub.

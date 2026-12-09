# HANDOFF for the Local-Brain Code session (Nov 23, 2026), from the creator chat

Owner wants you to build the Local-Brain changes I planned tonight and test them with your own tests tomorrow.
Two of tonight's changes are **already LIVE** (section 1). Sections 2–5 are new work.

## House rules (Owner's, always)
- Never open, print or copy `Panel\panel-config.json`, `C:\LocalAI\Keys\`, `remote.json` or `nodes.json`.
- Change nothing he hasn't okayed. Keep every existing graph, readout and feature (you can move or restyle them, never drop them).
- Take **screenshots before and after** each UI step and send them to him.
- Log every change in `Panel\DEVLOG.md` (re-read it right before you save, because several chats write to it) and in `Panel\GUIDE.md`.
- Restart Local-Brain (`{"tool":"restart_panel"}` in `Claude-Tasks\in`) **only when he says the cluster is idle**. Then run `{"tool":"selftest"}`.
- Run tests on the Z440 (STORAGE-PC), not the Dell.
- New top-level names go in `parts\names.txt`. The smoke check is `Tools\smoke.py --accept-names`.
- Several chats share the Dell. Read `C:\LocalAI\notes-*.txt` and `notes-callosum.txt`, and never edit another chat's notes file.
- Use amps next to watts wherever power is shown.

## 1. Already live tonight (re-read these files before you touch them)
Backups of the "before" files are in `C:\LocalAI\Transfers\runner-lanes\*.before-lanes` and `*.before-blendjobs`.

**Runner lanes** (`parts\60_swaps_runner_plans.py`), live 00:55
- `Claude-Tasks\in` now runs **one lane per PC**:
  - The hub lane handles the Dell's own jobs.
  - `node_run` / `node_admin` / `node_files` go to the target PC's lane.
- The **free lane** runs right away, up to 4 at once:
  - status tools
  - read-only forms of vision / inventory / model_watch / make / transcripts / blendjob / blendhelp
  - `node_files` read/list/search
  - `node_run` with `"shared": true` AND `timeout <= 60`
- `busy_jobs()` waits for every lane before a restart.
- `{"tool":"runner_status"}` reports the lanes, and `state()` has `runner`.
- Config switch: `runner_lanes`.

**Blender script jobs on the Neurons**, live 01:17, parallel hand-out fix 01:39
- New part `parts\89s_blendjobs.py`, runner tool `blendjob`:
  - format: `{"tool":"blendjob","script":"h3d_x.py","out":"C:\\LocalAI\\...","jobs":[{"name","inputs":[...],"args":[...]}]}`
  - it uses 89n's `bh_free` rules (one Blender job per PC, heat limits, idle PCs first)
  - a failed job is retried once on a different PC
- `parts\89n_blendhelp.py`: `bh_busy_pcs()` now also counts `sj_busy_pcs()`.
- New `Tools\Script-Worker.ps1` (Neuron side) and `Tools\h3d_part_cut.py`.
- Proven live: 5 jobs on 5 PCs (AM5, Surface, Z440, shop, Thin) all finished within 10 s of each other.

**Not committed to git.**

## 2. Task A: commit tonight's work (small)
Commit these to his private repo with a clear message:
- `Panel\parts\60_swaps_runner_plans.py`, `89n_blendhelp.py`, `89s_blendjobs.py`, `names.txt`
- `Panel\DEVLOG.md`, `Panel\GUIDE.md`
- `Tools\Script-Worker.ps1`, `Tools\h3d_part_cut.py`

Ask him first if he wants it on a branch.

## 3. Task B: spread the GPU work across the cards (the big one, about 2–4 h)
**Goal (his words):** "the cluster needs to work on many tasks at once towards one goal".

Right now the picture and 3D steps use the cards one asset at a time. They should run *different assets at the same time*: the P40 draws asset A while the 5060 draws B and the MSI draws C. That's the same pattern as the Blender jobs.

**Step 1: look only, change nothing.** Find where GPU work is handed out and where it waits:
- `Tools\Run-Queue.ps1`: about 50 KB, shared with the pipeline / asset-review chats. It orders the steps per asset: picture → views → 3D shape → build.
- The picture helper in the panel: look for `pic_helper_loop`, `PIC_NODE`, `EDIT_WAIT`, and parts `20_comfy_pictures.py`, `89m_picreq.py`, `77_faces.py`.

Report to him with an exact plan and time estimate before building anything.

**Step 2: build "GPU slots", one per card.**
- **Claim at once:** mark the card busy *before* the slow start. 89s does this with `sj_claim` then a thread. Copy that.
- **Keep the existing rules:**
  - The P40 only does the fast picture model (Qwen-Image Lightning) and non-hero assets.
  - Hero assets go to better PCs, Gemini or Tripo.
  - The MSI needs rest between pictures (heat). There's a cool-down already.
  - The 5060 is the strongest card.
  - Unity on the Z440 has priority over AI work there. Magma encoding pauses the AI.
  - Every generated picture is still checked against its concept art before it moves on.
- `D:\ComfyUI-3D\python_embeded` must stay as it is: never pip-install into it.
- Give each card its own lane on the page (see Task C).

**Step 3: timed test.**
- Run a small batch (6–9 pictures) across the 3 cards, the old way vs the new way, and log both times.
- Then a 3D-shape batch if step 1 shows that's worth splitting too.
- **Expected gain:** the GPU steps are the pipeline's bottleneck, so roughly 1.5–2x for the whole asset pipeline. The Blender batch steps are already 3–5x.

**Before you build:** idle cluster + a heads-up line for the pipeline chat. `Run-Queue.ps1` is shared, so say exactly what you changed in DEVLOG.

## 4. Task C: draw the lanes on the page (UI)
- Show the runner lanes from `state().runner` on the Local-Brain page: one row per lane with what's running, how many seconds, and the last result.
- Also show the `blendjob` queue (`{"tool":"blendjob","action":"state"}`: queue, running, done, free PCs).
- Put it near the Neurons / Cluster view, in his look (LCARS colours, two-colour sliders).
- **Screenshots before and after.**

## 5. Small leftovers
- **Cosmetic:** `restart_panel`'s answer lists its own lane under `waiting_for`. The restart itself works.
- **`h3d_part_cut.py`:** every part GLB embeds the full 2K donor texture (about 1.3 MB each). Share one texture per donor, or shrink it.
- **Self-test "Recent errors"** shows the 01:21 blendjob failures (a fixed path bug). Those lines age out on their own.

## Your tests
- `Tools\smoke.py --accept-names`, then `{"tool":"selftest"}`.
- **Lanes:**
  - an 8 s `node_run` on the Z440, plus a `"shared": true` one, plus `runner_status`. The shared one must answer while the 8 s one is still running.
  - a Dell Unity build must not block a Z440 `node_run`.
- **Blendjob:** batch 5 jobs (e.g. `h3d_part_cut.py` on the 5 animals in `C:\LocalAI\Assets\Tripo\animals`, out to a test folder). They should land on 5 different PCs within about 10 s of each other.
- **GPU slots:** the timed batch from Task B step 3.

## Not yours (the creator chat owns these)
- `Tools\Unity\Runtime\KCCreator.cs`, `KCPartLib.cs`, `KCCreatorAssets.cs`
- `Tools\Unity\Editor\KCCreatorPartsCopy.cs`, `KCCreatorAppBuild.cs`
- the creator block in `KCAutoTest.cs` (shots 22+)
- `C:\LocalAI\Assets\Creator\`

The **KC Creature Creator** is now its own app (built right after the test room, on the cluster share). It will live and run on the MSI Thin (THIN-LAPTOP). Notes: `C:\LocalAI\notes-creator.txt`.

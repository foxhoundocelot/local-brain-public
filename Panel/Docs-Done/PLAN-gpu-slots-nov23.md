# GPU slots plan (Task B step 1, look only) - code chat, Nov 23 03:40

Read-only map of how GPU work is handed out today, and the build plan. Nothing changed by this step.
Key: RQ = `Tools\Run-Queue.ps1`; `70:` etc. = `Panel\parts\70_*.py`.

## How it works today
- **RQ is step-major:** every asset in a batch goes through pictures (RQ:309-422), then views (RQ:437-475), then shapes
  (RQ:477-556), then builds (RQ:558-653). No card starts a shape until every picture and view of the batch is done. This is
  the main "one asset at a time" limit.
- **Pictures already run on 2 cards:** `pic_helper_loop` (70:556-604) gives one picture per PC to the MSI and the 5060
  (claim with O_EXCL + `pic_hold`). The P40 only draws when nothing arrived for 10 min or after a failure (RQ:329-331, 410-416).
  But RQ handles each arrival one by one: cut-out on the P40 (RQ:183-209) then the picture check (RQ:394), 2-5 min per asset.
- **Views:** one asset at a time cluster-wide, RQ blocks on each (RQ:445-474); drawn on the 5060 (Qwen-Edit via `node_edit`).
- **Shapes:** P40 Hunyuan one at a time (`Claim-Shape`, RQ:500-545); Neuron shapes via `shape_handout` / `s3d_handout` /
  `tsg_handout`; `s3d_send` frees VRAM synchronously inside the single helper thread (89t:222, up to 140 s).
- **Builds:** already parallel on 5 PCs (`bh_prebuild`, 89n:310-362) - the pattern to copy.
- **"Is this PC busy" lives in 4 places:** `PIC_NODE` (70:469), tag team (`pic_nodes_ready`, 89o:34), `bh_busy_pcs` /
  `sj_busy_pcs` (89n:181), `RUNNER_LANES` (60:356). The P40 has no holder at all (RQ, cut_to, concept_make, views model and the
  Pictures page share ComfyUI 8188's queue).

## Bottleneck (13-asset batch, Queue-Log 11-17 00:34-02:13, 100 min)
| Step | Time | Why |
|---|---|---|
| Pictures | 40 min | RQ's one-by-one cut (polls every 15 s) + check |
| Views | 30 min | 13 x 2-3 min in a row, all on the 5060 |
| Shapes | 24 min | P40 Hunyuan 12 min each vs ~2 min on the 5060 |
| Builds | 4 min | |
P40 idle ~70 min, MSI ~55 min. The 5060 is the only card for Qwen-Edit views, TripoSG, Pixal3D and mvpaint, so the gain
comes from moving pictures off it (P40 + MSI) and overlapping steps.

## Plan (mostly panel parts; 2 tiny Run-Queue edits)
1. **New part `89zz_gpuslots.py` (loads last):** `SLOTS` per card (P40, AM5-PC:0, GAMING-LAPTOP:0), mirrored to
   `Queue\gpu_slots.json` (restart-safe). One `pc_busy(pc) -> reason` combining `s3d_why_busy` (heat / rest / tag team /
   pause), `PIC_NODE`, TripoSG, mvpaint, `bh_busy_pcs` and `RUNNER_LANES['pc:X']`. `pic_nodes_ready`, `bh_free` and the
   runner's held-lane check use it (closes audit R3). `mv_run` and `tsg_handout` also go through `pic_hold` + `pc_busy`.
2. **P40 as a picture slot:** the Dell is one more "node" in `pic_helper_loop`, only for non-hero assets, only with the
   Lightning workflow present, only when ComfyUI's queue is empty and no P40 shape claim is live. A thread submits
   `wf_picture_fast.json`, writes `remote.png`; RQ's arrival path (cut, check, redraw) is unchanged. `/free` before a different
   model kind runs on the P40 (never two big models). Card order: pictures MSI (after rest) and P40 first, 5060 last;
   views and shapes 5060.
3. **Early views and shapes** (copy of `bh_prebuild`): views start as soon as `cut.png` passed its check; shapes as soon as
   `cut.png` + `back.png` (or `views.failed`) exist - `engine.txt` written BEFORE `shapejob.json` (fixes the TripoSG race:
   `rprop_cash_register_t1` got a 13-min P40 shape because RQ claimed before `engine.txt` existed). `s3d_send` + VRAM free in a
   thread, claim first.
4. **Run-Queue (heads-up to the pipeline chat):** skip assets whose `cut.png` already exists in the 1c loop (RQ:375); the
   35-min deletion of node shape claims (RQ:491) vs the panel's 60-min shape timeout: the panel touches `shape.claim` while it
   holds the card.
5. **Page:** one row per card (doing what, step, seconds, last result, why not free), `/api/g/gpuslots` + `state()`.
- Retry: `tries` list like 89s; once on another card, then `remote.failed` as today.
- Every picture still goes through the concept check (`concept_make` 25:756, `check_picture` 30:331).

## Time
| Piece | Time |
|---|---|
| `pc_busy` + slot table + state + R3 wiring | 2 h |
| P40 picture slot | 1.5 h |
| Early views/shapes + threaded send + VRAM free | 2 h |
| Run-Queue edits + DEVLOG/GUIDE | 0.5 h |
| Smoke, selftest, fake-loop tests | 1 h |
| **Core** | **~7 h** |
| Optional: cut + check in the panel, one thread per arrival | +2 h |
| Timed test (wall time, idle cluster) | ~2.5 h |
Timed test: 9 non-hero `rprop_` props, run A with `gpu_slots` off, run B on, fresh State folders, same names/seeds; log
picjob -> remote.png -> cut.png -> back.png -> raw.glb -> build.done per asset plus idle minutes per card. Expected about
70 min -> 40-45 min (~1.5x; the 5060 stays the limit because views and shapes need it).

## Already broken / will break with 3 at once (fixed as part of the build)
- TripoSG race (above); RQ:491 can delete a live node shape claim (>35 min) so a long shape is made twice; `mv_run` and
  TripoSG skip the tag-team / heat / rest checks; the helper loop blocks up to 140 s in `s3d_free_vram`; a 12-min Hunyuan shape
  on the P40 holds every 1-min cut behind it in ComfyUI's queue; RQ:554 removes `shapejob.json` + claims for shapes still out on
  a Neuron; slots should be keyed PC + GPU index (the AM5's 2060S only does chat).
- `lms unload --all` (89t:187, 89z:34, 89o:69) also kills tag team's and other chats' models (pipeline audit S11).

## Question for Owner
Your rule says the P40 does only the fast picture model, but RQ still makes Hunyuan shapes on it (RQ:529-537). Keep that as a
fallback only (when no Neuron engine is free for N minutes), or drop it? Until you answer, the build keeps today's behaviour.

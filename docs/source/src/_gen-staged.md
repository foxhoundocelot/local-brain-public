| Branch | Commits | Size | New part files | What it is (last commit) |
|---|---|---|---|---|
| `staged/ai-router` | 3 | 8 files, +1209 | - | AI router: GUIDE entry |
| `staged/backup-verify` | 5 | 11 files, +1293 | `94w_workloads.py`, `94wd_backupverify.py` | backup-verify: agy review fixes |
| `staged/blender-paint` | 5 | 6 files, +537 | - | h3d_texbake: optional top view + warpfront; h3d_viewrender.py; log render/clean/bake-back test |
| `staged/code-checks` | 6 | 15 files, +1656 | `94w_workloads.py`, `94wf_codechecks.py` | code-checks: agy review fixes |
| `staged/dendrites` | 3 | 6 files, +1400 | `94n_dendrites.py` | Dendrites: Board Room plans branch out to the best-fit AI seats, checked by another model family (part 94n) (update) |
| `staged/drive-health` | 5 | 11 files, +1457 | `94w_workloads.py`, `94we_drivehealth.py` | drive-health: agy review fixes (no phantom smartctl drives, compact answer under the Neuron's 12,000-char cap) |
| `staged/drives-by-pc` | 2 | 2 files, +18 | - | kiosk drives: name column capped, groups never wider than the tile (agy review) |
| `staged/eyes-qwen3vl` | 2 | 4 files, +116 | - | GUIDE: Eyes checklist |
| `staged/game-servers` | 5 | 12 files, +1546 | `94w_workloads.py`, `94wg_gameservers.py` | game-servers: agy review fixes (hosting PC blocks Glia/Blender/card jobs, restart mid-start, start race, stop kind, recipe cleanup, page fixes, 24 more tests) |
| `staged/gate-ignore-adobe` | 1 | 3 files, +35 | - | Activity scan: app background helpers (Adobe Creative Cloud's node.exe) are always-on services, never hub work |
| `staged/gemini-api` | 4 | 8 files, +569 | `94k_gemini_api.py` | names.txt: keep the kiosk-push names after the rebase onto audit-nov22 |
| `staged/gemini-bridge` | 6 | 25 files, +4343 | `94q_gemini_desk.py` | Blender bridge: autosave before idle close, reopen on next call |
| `staged/glia-plugins` | 2 | 7 files, +207 | `94w_workloads.py` | glia-plugins: agy review fixes (plugin runners get ffmpeg/Blender by needs, pack hook after files, files only, ok False kept, plugin dir fallback for tests/smoke, more tests) |
| `staged/glia-render` | 5 | 11 files, +1287 | `94w_workloads.py`, `94wb_renderfarm.py` | glia-render: agy review fixes (open cluster reads + PIN prompt, auto-retry race and one-try-per-retry, plan cannot vs waits, light page poll, cancelled pill, parser/plan fixes, 21 more tests) |
| `staged/glia-transcode` | 6 | 20 files, +1962 | `94w_workloads.py`, `94wc_transcode.py` | glia-transcode: keep the recipe wrapper only for missing runner files (smoke copies Panel alone); tests for both cases |
| `staged/k8s-round1` | 2 | 7 files, +1098 | `94x_k8s_pcs.py` | k8s round 1: review fixes (Opus) |
| `staged/k8s-round2` | 4 | 9 files, +1784 | `94x_k8s_pcs.py`, `94xb_k8s_round2.py` | Merge branch 'k8s-round1' into k8s-round2 |
| `staged/kiosk-layout-2744` | 8 | 25 files, +1290 | `94n_needs_you.py`, `94p_vidpeek.py` | kiosk 2.7.44: start-up line 'Local Brain monitor online. Sync initiated.' (boot slot, Local-Brain voice, quiet hours respected); tests |
| `staged/kiosk-remote` | 9 | 30 files, +2222 | `88r_kiosk_remote.py`, `94n_needs_you.py`, `94p_vidpeek.py` | Kiosk remote: tablet web remote (node door), watch tabs, rotation, brightness/night override, fast poll; kiosk 2.7.45 |
| `staged/needs-you` | 5 | 18 files, +817 | `94n_needs_you.py` | TODO: agy review of needs-you when its quota is back; first real Allow prompt check |
| `staged/no-1660` | 1 | 9 files, +375 | `89zzzzb_card_block.py` | Block the GTX 1660 for good: cuda_env mask, lb-blocked board hold, in-use alarm, Block-1660.bat |
| `staged/non-ai-workloads` | 31 | 48 files, +9623 | `94w_workloads.py`, `94wa_unityci.py`, `94wb_renderfarm.py`, `94wc_transcode.py`, `94wd_backupverify.py`, `94we_drivehealth.py`, `94wf_codechecks.py`, `94wg_gameservers.py` | Merge branch 'game-servers' into nonai-combined-check |
| `staged/per-part-holds` | 3 | 14 files, +611 | - | Merge branch 'audit-nov22' into per-part-holds |
| `staged/plugin-foliage-recolor` | 2 | 9 files, +507 | - | Recolour plants: review fixes (leaf cards keep see-through parts, a slow model fails alone, no game names) |
| `staged/plugin-inbox` | 3 | 8 files, +580 | - | Plug-in inbox: review fixes (save the list before moving notes, a stuck note is never lost, notes younger than 5 min wait, one lock from load to save) |
| `staged/plugin-lore-room` | 2 | 10 files, +450 | - | Writers' Room: review fixes (free seats are the default, the paid room names its seats, no whole drive / LocalAI folder as canon) |
| `staged/plugin-unity-test-loop` | 6 | 16 files, +1363 | - | unity-test-loop: reports also read lines ending (ok) / (FAIL), e.g. the KC Bit Lands self-test report |
| `staged/plugin-voxel-twin` | 2 | 9 files, +614 | - | Voxel twin: review fixes (settings only take blender.exe / python.exe and an output inside LocalAI, plain messages for flat or too-wide models, no game names) |
| `staged/props-and-oom` | 2 | 4 files, +322 | - | props-and-oom review fixes: kid possessives, narrow 'no X' parsing, figurine wording, OOM wordings, claim moved aside atomically, 6-retry lifetime cap |
| `staged/schedule-crop` | 8 | 16 files, +928 | `89zzzzb_card_block.py` | GUIDE: schedule reader reads your row only |
| `staged/screens` | 3 | 20 files, +2093 | `94sc_screens.py` | Screens: Codex re-check fixes (Linux firewall check catches subnet-wide and portless rules, Connection may not name Content-Length) |
| `staged/staff` | 1 | 12 files, +4799 | `94s_staff.py`, `94t_simple.py` | Staff tab phases 1-3 (part 94s, brain-run tasks, automatic head review, put in charge of real work) + panel-wide Simple mode (part 94t) |
| `staged/staff-2` | 5 | 21 files, +7436 | `94n_dendrites.py`, `94s_staff.py`, `94sa_staff_looks.py`, `94sb_staff_branches.py`, `94sc_staff_remote.py`, `94t_simple.py` | Staff phases 4-6 (staff on Dendrites plans, org chart + timesheets, phone/wall/Brainstem), employee faces + optional voice, cluster jobs in the hire wizard; includes Dendrites (update) |
| `staged/staff-process` | 7 | 21 files, +7497 | `94n_dendrites.py`, `94s_staff.py`, `94sa_staff_looks.py`, `94sb_staff_branches.py`, `94sc_staff_remote.py`, `94t_simple.py` | Staff process: Fable review fixes (exact job lookup, branches say they have no tools, odd process fields in add-on jobs) + tests |
| `staged/triage-and-taste` | 5 | 20 files, +2489 | - | Overnight check + owner's rules: Fable review fixes (exact NOTHING only, ==== timestamps, wider secret hiding, real quote check, merge cannot invent proofs, owner names listed not guessed, chat dates ... |
| `staged/unity-ci` | 5 | 11 files, +1664 | `94w_workloads.py`, `94wa_unityci.py` | unity-ci: agy review fixes (idle check, no vacuous pass, 16 KB output budget, uci_set lock/dupes, add form redraw, open details kept, more tests) |
| `staged/update-20261208-1811` | 9 | 28 files, +3912 | `89zzzzb_card_block.py`, `94q_gemini_desk.py` | Update menu: DEVLOG entries go to the live file |
| `staged/video-eye` | 2 | 12 files, +1522 | - | video eye round 2: KC-tuned question, minimap crop, layered check (local eye -> Review Queue / agy) |
| `staged/vision-to-thin` | 5 | 15 files, +663 | `89zzzzb_card_block.py` | GUIDE: picture questions go to the MSI Thin |

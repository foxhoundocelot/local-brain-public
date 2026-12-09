# Build brief: v40 and on (for Opus)

Written 2026-11-15 by Claude (Fable) after v39. Owner has said yes to all of this. Build in this order, one deploy per block.
Rules that do not change: back up to `Panel\Old\` first; check the live `panel.py` checksum before writing (another session may have changed it); test on a demo copy (`panel.py --demo --nodes`); screenshots to Owner; DEVLOG + GUIDE entry per deploy; plain-language UI text; Windows only (no Linux, no WSL).

## Block A: reference library in chat, and kept running (small)

1. Add `search_reference` and `read_reference` to `CHAT_TOOLS` (reuse `ref_search` / `ref_read` from the v39 agents section). Read-only, so every workspace may use them.
2. Make the Dell's Kiwix server a Local-Brain service ("Reference library", port 8095, started with the others, shown on Services). Command: `C:\LocalAI\Reference\kiwix-tools\kiwix-serve.exe --library --port=8095 library.xml` after building `library.xml` with `kiwix-manage` (see `Reference\Start-Reference-Server.bat`).
3. The Z440's server (I:\Reference, scheduled task "Local-Brain reference library") was not answering on Nov 15 00:15: find out why through `node_run` on Cortex and fix it. Then test `ref_search` against both live servers: the XML format (`/search?pattern=..&format=xml`) is untested; fix the parser to what the servers really return.
4. Library page: a "Reference" card listing the books each server holds (`/catalog/v2/entries`).

## Block B: wire in the downloaded models (medium; one page section per job)

Files are already on disk (see `Panel\MODELS-PLAN.md` and the manifests in `C:\LocalAI\dl`, `E:\LocalAI\dl`, `D:\NeuronDownloads`).
- **Video** (AM5, RTX 5060): Wan 2.2 5B text/picture-to-video, and the 14B I2V GGUF pair with the 4-step LoRAs. ComfyUI workflows sent through Neuron's ComfyUI role (extend the `draw_picture` action or add `make_video`). New "Video" page: prompt, optional start picture, length, quick/best.
- **Music** (AM5, second lane MSI): ACE-Step 1.5 turbo. "Sound" page: style tags, lyrics or instrumental, length.
- **Sound effects** (MSI; Dell's 1660): Stable Audio Open 1.0 + `t5_base`. Same page: describe the sound, seconds.
- **Sound for video** (Dell P40): MMAudio fp32. The custom node's Python parts did not install on Nov 14 (the venv has no pip). The fixed `Configure-Node.ps1` (`C:\LocalAI\dl\Configure-Node-fixed.ps1`) handles it; Owner has to run `Configure-Dell.bat` from the stick after it is updated. Do not restart ComfyUI mid-queue.
- **Transcripts**: whisper.cpp large-v3 q5 (`models\whisper`). Tool + Library button: pick a video/audio folder, transcribe at night, save `.txt` next to a library so the videos become searchable. Needs a whisper.cpp Windows build (download from the official GitHub release; put it in `Tools\whisper`).
- **Meaning search**: `Qwen3-Embedding-0.6B` (`models\embed`) through a second small llama-server on the CPU/1660; add vector scores to `bm25_top` as a re-rank (keep BM25 as the fallback).
- Every job: swap bar reason via `swap_why`, results under `C:\LocalAI\Assets\<set>\`, a row in the token/usage page, and an agent tool so the Runner can queue it.
- Models page: one inventory table (file, PC, size, good at, last used).

## Owner's asks, 11-15 02:29 (shape block B around these)

**1. "The chat puts the cluster to work."** He types "make me a video of X" in chat; Local-Brain works out it needs the video model, picks the PC that has it (AM5 for Wan 2.2), loads it there, runs it and puts the result back in the chat. Design:
- One **capability registry** (`CAPS`): video, music, sfx, video_sound, picture, model_3d, transcript, firmware, chat... Each entry says which models do it, on which PCs (from the Neuron roles and the Models page inventory), and the function that runs it.
- A **job router** for chat: the chat AI gets one tool `make` (kind + prompt + options). The router picks the PC (has the model, online, idle or least busy, enough VRAM), loads it (swap bar shows why), runs it, and returns the file with a preview.
- Block B's Video/Sound pages call the same registry, so a page, an agent and a chat all use one path. Build each B job as a capability, not a one-off page.
- Big jobs (long video) ask Allow in chat first (block C's inline Allow).
**2. New models as they come out.** A **model watcher**: a list of model families (Qwen3/3.x chat, Qwen3-Coder, Gemma, Wan, ACE-Step, whisper, Qwen-Image, Qwen3-Embedding...) checked weekly on Hugging Face for newer releases that fit each PC's VRAM. It shows "newer model available" on the Models page; one click downloads it (Get-Files.ps1), runs the test harness and, if it scores at least as well, offers to switch. Never switch on its own without the test.
**3. A harness.** The test harness for models: a fixed set of prompts per job type (chat light/medium/code/hard, picture, video, transcript accuracy on a known clip), scored the same way each time, results kept per model per PC. It decides "is the new model better?" in point 2. The existing scorecard and dispatch test are the start of it. (If he meant an *agent* harness, i.e. the tool loop the agents run in, Local-Brain already has it in `agent_run`; ask him.)

## Block C: agents, next step (medium)

- Tasker/Runner tools for the new jobs (`make_video`, `make_music`, `make_sfx`, `transcribe`), `list_assets`, `read_file` (inside Workspace, Cases, Docs only), `write_file` (Workspace only).
- A task may name a Neuron for its model (agent setting `runs_on:`), so writing agents can use the AM5 or Z440 while the Dell's model is busy.
- Tier climb inside a task: after 2 unreadable answers from the local model, try the free chain for that step (now it only climbs when the local model is down). Hybrid: allow one paid step if the agent file says `may_pay: yes`.
- Agents page: "Allow and remember" for a schedule-like standing permission per agent + tool, shown in a list he can revoke.
- Chat: when the chat AI queues a task (`propose_task`), show an Allow button inline in the chat.

## Block D: the shop PC, "Cerebellum" (medium; design first)

Profile `shop-cerebellum` already exists (LM Studio on the Radeon iGPU). Add, as Neuron profile actions that Local-Brain's agents can call, each one asking Allow on the shop PC's own window before it touches hardware:
- `list_ports` (COM ports, ST-Link probes), `flash_esp` (esptool: read flash to a file in a case folder, write a .bin), `flash_stm32` (STM32_Programmer_CLI or st-flash: read/write), `pio_build` / `pio_upload` (PlatformIO in a project folder he names).
- Dumps land in `Cases\<case>\` on the Dell (push through the node door file transfer) so the Firmware agent can pick them up.
- Ghidra there is his own install; for Claude Code on the shop PC, drive Ghidra headless directly (no REA: its firmware side is Linux-only).
- A "Bench" tab in that Neuron: ports, last dump, flash log.
Never write to a chip without an Allow on that PC, and always read-and-save the existing flash first.

## Block E: make it portable (large; Fable should design, Opus builds)

Goal: one installer that asks hub / node / storage, scans the PC and suggests what it can do.
1. Move every PC name, IP, drive letter and folder out of the code into `settings.json` (start with `REF_SERVERS`, `brain_remote`, `OWNER` names, `\\STORAGE-PC`, `192.168.1.134` in scripts).
2. A hardware-to-capability table (VRAM/RAM/CPU -> which chat models, pictures yes/no, video yes/no) used by Neuron's scan.
3. Split `panel.py` into modules (queue, chat, nodes, agents, downloads) with a smoke-test script that runs before each deploy.
4. Installer: reuse `Neuron-Setup.bat`'s flow; roles are profiles.

## Open items for Owner (not build work)

- Set a backup location (Backups card) and a PIN on Owner (Users page).
- Run `Tools\Install-Ghidra.bat` and `Tools\Setup-GitHub.bat`.
- Plug the stick into the Dell so the fixed `Configure-Node.ps1` can go on it, then run `Configure-Dell.bat` again.

# Neuron: brief for the design session (Fable), then the build (Opus)

## Goal
Local-Brain on the Dell becomes the **hub**. Other PCs run a small client/service app called **Neuron** and join as **nodes**. The first node is the Snapdragon Surface.

## Decided by Owner (2026-11-11, 19:02)
- Names: hub = Local-Brain, nodes = Neurons, the node app = Neuron.
- First node: Microsoft Surface, Snapdragon X Elite X1E-80-100, 16 GB RAM, Windows on Arm, joined to the LAN with a USB-C Ethernet adapter (not Wi-Fi).
- Chat engine on the node: **LM Studio**, installed on the Surface (Arm64), with its OpenAI-style server on the LAN at port 1234. Neuron links LM Studio to Local-Brain; it does not bundle its own engine.
- Neuron is **built on the Dell**, because Claude can't reach the Surface. It must run **from a USB drive**: a batch launcher plus the app, with no installer.
- Icon: matches Local-Brain's `Panel\panel.ico` (cyberpunk cyborg brain); make a Neuron version of it.
- Joining: **open on the home LAN, no pairing key**.
- Workflow: Fable designs and writes the spec; Opus builds from it.
- (19:07) **Same look as Local-Brain.** Neuron copies Local-Brain's UI: the same palette, fonts, LCARS-coloured buttons, cards and graphs, so the two feel like one ecosystem. Reuse panel.html's styles; don't restyle.
- (19:07) **Neuron is a base app for ANY machine**, not a Surface-only app. Everything specific to one machine goes in a per-PC **profile / plug-in**, written later, one per PC: which engine (LM Studio, llama.cpp, ComfyUI...), which models, which GPUs to show, which jobs it accepts, its start/stop commands. The base must run with no profile (status only) and pick up a profile file or plug-in folder when one is present. The Surface/LM Studio profile is just the first one. Design the profile/plug-in format and its loading as part of the spec. `Neuron-Setup.bat` (already written, in `C:\LocalAI\Neuron\`) is the Surface's setup script and becomes the model for later per-PC setup scripts.

## Things the design has to settle
1. **What a node does.** For the first version: answer chat for Local-Brain, report its status and models, and maybe take small agent or checker jobs. Decide how Local-Brain picks a node: a new chat preset? a tier in Local first / Effort?
2. **The direction of the connection.** Either Local-Brain calls the node's LM Studio directly, or Neuron registers with the hub and sends heartbeats. Both, probably: Neuron announces itself, and the hub calls LM Studio at the address it reports.
3. **What the LAN can reach.** Local-Brain currently listens only on 127.0.0.1:8190. Its API includes the task runner, service start/stop, chat that spends the hosted keys, and settings. **Opening all of 8190 with no key would let any device on the LAN do all of that.** Recommendation: a separate small node listener (its own port) that exposes only register / heartbeat / status, so the full panel stays local-only. A Windows firewall rule scoped to the private network profile.
4. **Packaging for Windows on Arm.** The Surface has no Python. Options:
   - a PyInstaller x64 .exe, which runs under Prism emulation;
   - the embeddable Python for Arm64 on the USB stick;
   - a PowerShell-only Neuron (built into Windows, no runtime needed).
   Pick one with the smallest moving parts. The batch launcher must work from any drive letter.
5. **The Neuron window.** Tray icon or small window: hub found/not found, LM Studio up/down, the loaded model, requests served. Auto-start is optional.
6. **The Local-Brain side.** A **Nodes** page or panel (name, IP, status, model, tok/s, last seen), node use counted in usage.json, and an entry in GUIDE.md and DEVLOG.md.

## Existing pieces to reuse (panel.py)
- `ROUTES` / `route()`, `chat_escalate()`, `hosted_ready()`, `DEFAULT_PRESETS['chat']`: where a node becomes a chat target.
- `SERVICES`, `svc_state()`: the pattern for showing status.
- `save_json`/`load_json`, `plog`, and `Panel\usage.json`.
- The style of `panel.html` (one file, LCARS-coloured buttons).

## Rules that still apply
- Never touch the NVIDIA driver (551.61, locked).
- Keys stay in `panel-config.json` only. Never send them to nodes or to the page.
- Send files to the Dell under a NEW local file name and check the size on the Dell (the bridge can deliver stale copies).
- Don't restart Local-Brain while a runner job is running.
- Update DEVLOG.md and GUIDE.md.
- Build output for the USB stick goes in `C:\LocalAI\Neuron\` (copy that folder to the stick).

---
name: local-brain-control
description: How Thoth runs Local-Brain like Claude does - TCG cards, media, runner jobs on the cluster PCs, Glia jobs, and what is off limits.
---

# Running Local-Brain (Thoth)

The owner can ask you to do things on their cluster, not just talk. Pick the smallest tool that does the job.

## Which tool
| He asks for | Use |
|---|---|
| a KC TCG card ("make me a card with a T-rex") | card_types kind=creature, card_preview, card_make, then card_status until it shows |
| a picture, song, video, sound effect, spoken line | make, then make_status |
| a 3D asset for the game | the dell-asset-pipeline skill (read_skill) and lb_task |
| a script / command on a PC, files on a PC | not from this chat (refused since Dec 1): tell the owner the script and which PC |
| Blender, rendering, Unity checks | lb_task blender / views / unity_check / unity_testscene, or local-brain test_and_check |
| non-AI batch work on the cluster PCs | local-brain glia_recipes, glia_submit, glia_status |
| what is running, who holds what | local-brain cluster_status, pc_status, callosum_board, queue_status |

## TCG cards (Khaos Continuum)
- New creature: kind creature, spec {"variant": "normal", "name": "<max 14 letters>", "desc": "<what the picture shows>",
  "type": "<Beast, Fish, Plant, Machine, Tool, Food, Office, Fire, Ice, Bug, Mystical, Ancient or Otherworld>", "moves": "auto", "tier": "auto"}.
  A dinosaur is Ancient. Names are invented creature names, not plain animal names (e.g. "Rexclaw", not "T-Rex").
- The art is drawn in the house style automatically (2D anime cartoon, clean lines, flat cel shading, cute face). Describe
  the creature, not the style.
- Other kinds (item, tech, field, handler, swap, rift, shard): call card_types kind=<kind> for the fields.
- Always card_preview first and fix every problem it lists. Then card_make once. Never make the same card twice.

## Runner jobs (lb_task)
lb_task {"tool": "<name>", "args": {...}}. The answer comes back in up to 25 s, else you get a tag for lb_task_result.
- node_status - every PC, online or not.   runner_status - what each runner lane is doing.
- node_run, node_files, node_admin, agent_task, pchelp, glia, blendjob: refused from this chat (it can be reached over Tailscale). Write out what you would run and the owner or Claude runs it.
- blender {"script": "h3d_render.py" ..., "args": [...]} - only Local-Brain's approved h3d_*.py scripts.
- views {"name": <asset>}, side_paint, local_try - asset pipeline steps.  vision {"path": <picture>, "question": ...}.
- cards_made - every made card.  make {"action": ...} - Studio.  websearch {"q": ...}.  selftest.  backup {"action": "status"}.

## Two brains
- Minerva = Local-Brain's chat AI on the M40 (always on). Thoth = gpt-oss-120b on the P40 (loaded when needed).
- switch_brain to=big when stuck, unsure of something important, a tool failed twice, or for long multi-step work. Tell the owner
  first; after 1-3 minutes he says "carry on" and Thoth sees the whole chat.
- Thoth switches back (to=small) when the hard part is done, so the P40 goes back to the asset queue.
- hand_off_p40 is only for Thoth (Minerva does not hold the P40: it just queues the job).

## Never
- Restart Local-Brain, Neurons, ComfyUI or the chat AI, or update anything: lb_task refuses restart_panel / node_update / service.
  Say what you would do and let the owner decide.
- Touch Panel\panel-config.json, Panel\remote.json, Panel\nodes.json or anything in Keys\.
- Load models on the P40 (you are on it) or change NVIDIA drivers.
- Use a PC someone holds on callosum_board. Say who has it and until when.
- Say something is done before the tool says so. Show results (pictures, cards, links) exactly as the tool gives them.

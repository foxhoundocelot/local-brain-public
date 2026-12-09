# Local-Brain awareness: build brief (steps 1 and 2)

Design: Fable, 2026-11-14. Build: Opus. Written against panel.py v31f (7,216 lines, 525 KB, staged 05:58).
Check with Owner that no other Claude session is editing panel.py before starting.

## Goal

The chat AI in Local-Brain's own chat page should know where it is and what the cluster is doing, and be able
to look things up when asked. Owner asked it "are you in a cluster?" and it said it had no way to know. After
this build it answers from live data.

Read-only in this build. Nothing here changes a file, a setting, a queue or a service. Actions with
Allow/Deny come in step 3 (see Roadmap).

## What exists today (so nothing is rebuilt)

- `Handler.chat()` (line ~6711) builds one system message from `parts`: memory (`mem_context`), library
  (`lib_context`), past chats, web results, and the handoff note. No cluster or hardware data goes in.
- The chat page talks to llama.cpp at `LLAMA + '/v1/chat/completions'` with no `tools`. The MCP tools
  (local-brain 11, windows 17, blender 8) only exist on llama.cpp's own page at 127.0.0.1:8080.
- llama-server already runs with `--jinja`, so OpenAI-style `tools` work on `/v1/chat/completions`.
- The local model's context is 16,384 tokens (`-c 16384`). Every token added to the system message is
  taken from the conversation, and the Surface reads prompts slowly. Keep additions small.
- Live data already in memory: `state()` (HW, services, mode, queue, GPU target), `node_list()`,
  `queue_jobs()`, `queue_now()`, `comfy_queue()`, `night_state()`, `cortex_now()`, `pic_state()`,
  `svc_state()`, `CFG`.
- Tool calls are logged to `Logs\tool-calls.jsonl` and shown on the AI tools page (`tool_calls()`).

## Step 1: the "you are here" block

### New function `cluster_context(who, hosted=False)`

Returns a short plain-text block, built fresh (cache 5 s). `who` = which engine will answer
(`'local'`, a node id, or a provider id) so the block can say "you". Target 900 characters, hard cap 1,400.

Contents, in this order (drop from the bottom if over the cap):

1. Identity: "You are the chat AI inside Local-Brain, Owner's home AI control panel. You are running on
   <PC label> (<model>, on <card(s)>)." For a node: its `node_label` and model. For a hosted service: "You are
   <service> <model>, answering through Local-Brain; the cluster below is Owner's, not yours."
2. Mode: Offline / Free online / Hybrid, from `CFG['online']` + `CFG['mode']`, with one line on what that
   allows (web search, hosted services, paid services).
3. Hub hardware: each GPU from `HW['gpus']`: name, what it is doing (chat / pictures / idle), temp, watts and
   amps (use the panel's `amps(w)`; Owner wants amps next to watts everywhere).
4. Neurons: one line each from `node_list()`: label, online/offline, roles, busy count, speed
   (`tps`), `problem` if set. Offline nodes: name and "offline since <last_seen>" only.
5. Asset queue: paused or running, the current job and step (`queue_now()`), how many jobs wait.
6. Night shift: `NIGHT['busy']` if set. Cortex: the one-line summary from `cortex_now()` if it has a warning.
7. Closing rule, word for word: "This block is a snapshot taken at <HH:MM:SS>. Answer questions about the
   cluster from it. If something is not in it, say you can't see that; do not guess."

Rules:
- No IP addresses, keys, user names or file paths in the block. Use `node_label()` names.
- `hosted=True` (any provider that is not the Dell's llama or a Neuron): send lines 1, 2 and a one-line
  summary only ("5 Neurons, 3 online; asset queue running"). Details stay on the LAN.
- Any failure inside the function returns '' and logs one `plog` line. It must never break a chat.

### Wiring

- In `chat()`, insert the block as the FIRST entry of `parts`, for every `kind` except `gemini`
  (agy gets the hosted one-liner). For `kind == 'node'` pass the node id; work out `who` before `parts`
  is joined. For `auto` / `escalate` / `switchyard`, the engine isn't known yet: build with `who='local'`
  and `hosted=False` only when the chain is local-first; otherwise use the hosted form.
- New setting `chat_context` (default on) in panel-config.json, with a slider on the chat page next to the
  Memory slider: "Cluster awareness". Sliders are green on, grey off.
- Status line through `chat_st`: "Reading the cluster".
- Do NOT add the block to `chat_once()` callers (judge, summariser, planner, night shift, cards). Chat page only.

### Tests for step 1

- Demo mode: block renders with demo data, under the cap, no IPs (regex check for `\d+\.\d+\.\d+\.\d+`).
- With 0 nodes, with all nodes offline, with the queue paused, with ComfyUI down: no exception, sensible text.
- Live on the Dell: ask "are you in a cluster?", "which PC are you on?", "is the 5060 busy?", "what is the
  queue doing?". Then ask something not in the block ("how full is the Z440's O: drive?") and confirm it says
  it can't see that (until step 2 gives it a tool).
- Measure prompt tokens before and after on one message; write the figure in DEVLOG.

## Step 2: read-only tools in Local-Brain's own chat

### Tool functions (pure reads, each returns a small dict, max ~2,000 characters when dumped)

| Tool | Arguments | Returns (from) |
|---|---|---|
| `cluster_status` | none | hub cards, mode, every node in brief, queue one-liner (same data as the block, structured) |
| `node_detail` | `name` | one node via `node_find()`: hardware, roles, models, speed, ttft, ping, temps, Neuron version, last results, problem |
| `queue_status` | `limit` (default 10) | paused?, current job + step + minutes so far, waiting jobs (`queue_jobs()`), last 5 finished |
| `services_status` | none | `svc_state()`: each service running / stopped / starting |
| `storage_status` | none | Cortex: volumes with % used, drives with warnings (`cortex_now()` / the Cortex card's data) |
| `recent_log` | `which` (`panel`/`queue`/`runner`), `lines` (max 40) | `tail()` of that log, long lines cut to 200 characters |
| `usage_today` | none | today's tokens, pictures, electricity and savings from the token log |

Put them in one table `CHAT_TOOLS = {name: {'fn', 'desc', 'params'}}` so step 3 can add action tools with
an extra `'ask': True` flag. Descriptions one sentence each: small models pick tools by the description.

### The loop (local engine first)

In the local branch of `chat()` (the `LLAMA` request, line ~6820), when `chat_tools` is on:

1. Send the request non-streamed with `tools` (OpenAI function format) and `max_tokens` 400.
2. If the reply has `tool_calls`: run each (unknown name or bad arguments -> a short error result, not an
   exception), `chat_st(out, 'Checking <thing>')`, append the assistant message and the `tool` results, and go
   to 1. At most 4 rounds and 8 calls in total; after that, tell the model to answer with what it has.
3. If the reply has no `tool_calls`: this is the answer. To keep the live typing effect, discard it and repeat
   the same request streamed without `tools` ONLY when no tool was called at all (plain questions cost one
   extra short round). When tools were called, send the final request streamed with `tool_choice: 'none'`.
   If the doubled first round is too slow in practice, switch to streaming with tools and parsing tool-call
   deltas instead; note the choice in DEVLOG.
4. Qwen3 thinking can eat a small token limit (known: grading returned empty at 120 tokens). Allow for it
   or switch thinking off for the tool rounds.
5. Log every call to `Logs\tool-calls.jsonl` in the same shape `tool_calls()` already reads, with
   `server: 'local-brain-chat'`, so it shows on the AI tools page.
6. After the answer, add one bracket note like the existing ones: `[Checked: queue_status, node_detail(5060)]`.

Nodes and hosted services: same loop through `node_chat_once` / `chat_once` with `tools`, behind separate
settings `chat_tools_nodes` and `chat_tools_hosted`, both default OFF until the local loop has been proven.
The Surface's small models should stay off.

New setting `chat_tools` (default on) with a slider "Cluster tools" next to "Cluster awareness".

### Also expose them at 127.0.0.1:8080

Add the same seven tools to `Tools\localbrain_mcp.py` by calling new panel routes
(`GET /api/chat_tool?name=...`), so both chat pages have them. Read-only, so no new Allow/Deny rules.

### Tests for step 2

- Stand-in model (as used for the escalation tests): one call, two calls in a row, unknown tool, bad JSON
  arguments, a tool that raises, the 4-round stop. None may leave the chat without an answer.
- `scorecard` already has a "pick the right tool" prompt: add two cluster ones and run it on the loaded model.
- Live: "how full is the Z440's O: drive?" (storage_status), "why did the last job fail?" (recent_log),
  "which Neuron is fastest right now?" (cluster_status), and a plain "hello" (no tool call, no slowdown
  beyond one short round).
- Offline mode: all seven still work (they read local state only, never the internet).

## Step 2b: bigger context and no lost conversation (added 06:10, Owner's request)

Found in the code: the whole chat is already saved, every line, in `C:\LocalAI\Chats\<id>.json` (`chat_save`).
Nothing is deleted. The loss is in what the MODEL is sent: `chat_fit()` sends only the newest 18,000 characters
(`CHAT_KEEP_CHARS`, about 4,500 tokens) plus one 250-word summary of everything older, and `past_context()`
skips the current chat (`skip_id`), so the model can never look back into its own conversation.

1. **Context per mode.** Replace the fixed `-c 16384` in `llama_cmd()` with a setting per device mode:
   `ctx_m40` (default 16384) and `ctx_both` (default 32768; try 65536). Rough memory cost for
   Qwen3-30B-A3B is 1.5 GB per 16k tokens (estimate: measure it). Use the `llm_bench` runner tool at
   16k / 32k / 64k in both modes; log tok/s, time to first word on a full window, and VRAM/RAM used; keep the
   largest that stays usable. Pass the context cost to `fit_args()` so the spill maths stays right.
   Show the active context size on the chat page.
2. **Keep-size follows the context.** `CHAT_KEEP_CHARS` becomes a function: about 45% of the loaded context
   for recent messages (16k -> ~28,000 characters, 32k -> ~57,000, 64k -> ~115,000), leaving the rest for the
   cluster block, memory, library, tools and the answer. Nodes and hosted services: use that engine's own
   context size where known, else the 16k figure.
3. **Recall from this chat.** When `chat_fit()` has trimmed older messages, search THAT trimmed part with the
   existing BM25 code (`bm25_top`, same chunking as `chat_index`) using the last user messages as the query,
   and add the best passages (budget 4,000 characters) as a system part: "Earlier in this conversation
   (word for word):". Status line "Looking back through this chat".
4. **Chat notes (pinned, never summarised away).** A per-chat list `notes` in the chat file: decisions, names,
   numbers, file paths, rules the user set. Written by the summariser call (ask it for JSON
   `{"summary": "...", "notes": ["..."]}`; allow for Qwen3 thinking), merged without duplicates, capped at 40
   lines, always sent in full. The summary itself goes from 250 to 500 words and is rebuilt from the previous
   summary plus the newly trimmed part (it already does this; keep it).
5. **Readable transcript.** On every save also write `C:\LocalAI\Chats\Transcripts\<date> <title>.md`
   (speaker, time, text; append-only, so a crash loses nothing). Add `Chats\Transcripts` to the past-chat
   search so other chats can find it too. A read-only tool `chat_lookup(query)` in `CHAT_TOOLS` lets the
   model search the current transcript on purpose ("what did we decide about X earlier?").
6. **Tell the user when it happens.** The first time a chat is trimmed, one bracket note:
   `[This chat is now longer than the model can hold. Older parts are summarised, pinned as notes, and
   looked up when needed. Nothing is deleted.]` Show a small "context used" meter on the chat page.

Tests: a 200-message stand-in chat with a fact planted at message 5 ("the vault code word is PINEAPPLE"):
ask for it at message 200 with recall on (must answer) and off (documents the old behaviour). Trim twice and
check notes are not duplicated. Check a restart mid-chat keeps summary, notes and transcript.

## Step 2c: code reference libraries (added 06:20)

`Panel\Get-Code-Libraries.bat` (Owner runs it; download only) fills `C:\LocalAI\Library` with ten libraries:
ESP32-Arduino, ESP-IDF-Examples, ESP-NOW, ESP32-AudioI2S, Pico-Examples, Pico-SDK, Arduino-Pico, Raylib,
PlatformIO-Examples, CSharp-Docs (each in `<name>\src`, with a `VERSION.txt`). Tested: every one is under the
5,000-file cap.

- Add `.rst` and `.cmake` to `LIB_EXT` (Espressif and Pico docs are .rst). Do NOT add `.ino`: the script
  already leaves a `.ino.cpp` copy beside every sketch, and adding `.ino` would index each one twice.
- Show `VERSION.txt` (one line) next to the library name on the chat page, and put it in `lib_context()`'s
  heading so the model knows which version the excerpts are from.
- Later (roadmap 7): meaning-based search; a text-recognition pass for scanned PDF datasheets.

## Working while Owner is asleep (he asked for this, 06:15)

Game work is running on the cluster overnight. Build and test everything in the workspace first (demo mode).
Put new files on the Dell at any time, but only swap in `panel.py` / `panel.html` and restart when ALL of
these are true: the asset queue is idle or between jobs (`Queue\Queue-Log.txt` ends in "Waiting for new jobs",
"Paused" or "=== Finished"), ComfyUI has nothing running, the night shift is not mid-call, and no Neuron is
drawing for the queue. If it never goes idle, leave the new files beside the old ones as `panel-v32.py` /
`panel-v32.html`, do not restart, and say so in the report. Never stop or pause the queue to make room.
After a restart: run the self-test, check the queue picked its work back up, and roll back to the `Old\` copy
at once if the panel is not answering within 60 seconds.

## Files and house rules

- `panel.py`: `cluster_context`, `CHAT_TOOLS`, the loop, settings, `/api/chat_tool`. Copy the current file to
  `Old\` first. Bump the version note (v32).
- `panel.html`: two sliders on the chat page; show the `[Checked: ...]` note like other bracket notes.
- `Tools\localbrain_mcp.py`: the seven read tools.
- `GUIDE.md`: new section "What the chat AI knows about the cluster" (how to add a line to the block, how to
  add a tool). `DEVLOG.md`: entry at the top. Note: DEVLOG's newest entry is v29z (Nov 13 13:15) but the code
  is at v31f; add one catch-up line listing v30-v31f from the code comments.
- Human-readable source copy for this version, as for every version.
- Send changed files to the Dell under a new staged name and check the size after (the file bridge can deliver
  an older copy on overwrite).
- Restart the panel only when the asset queue and the night shift are idle.
- When done, send Owner screenshots of the chat page with the new sliders and one answered cluster question.

## Roadmap (not in this build; one Fable design pass each before building)

3. **Action tools with Allow/Deny.** Same `CHAT_TOOLS` table, `'ask': True`: the chat shows a card with what
   will change, why, and Allow / Deny; nothing runs until Allow. First actions: queue an asset, queue a writing
   job, pause/resume the queue, start/stop a service, switch chat model. Each maps to an existing task-runner tool.
4. **Check-backs.** A `check_back(minutes, what)` tool: Local-Brain keeps a timer and posts the result into the
   same chat ("the picture is done: ..."). Survives a panel restart (saved to a json file).
5. **Creative chains.** "New region -> lore -> creatures -> a human character -> pictures": a planner turn that
   writes a step list, shows it for one approval, then feeds the night-shift lanes and the asset queue and
   reports back through step 4. The right models start through the existing Tesla auto-switch and Neuron routing.
6. **Project folders.** "Read X:\folder and report": a read-only folder tool limited to folders Owner has
   added on a "Projects" list; reads in pieces (16k context); edits are proposed as a before/after view, need
   Allow, and keep a backup copy. Code work escalates local -> free -> paid by difficulty.
7. **Library growth.** E-books: the Library already reads .pdf/.docx/.txt (keyword search); add .epub and a
   meaning-based (embedding) index on the 1660 or CPU. Videos: a night-shift job that transcribes them with
   Whisper into .md files in a Library (spoken words only, not what is on screen).
8. **Offline self-updates.** The local AI proposes a patch into `Workspace\updates\<name>\`; Local-Brain
   test-compiles it, shows the differences, needs Allow, copies the old files to `Old\`, restarts, and rolls
   back by itself if the panel is not answering within 60 s. Neuron changes then ride the existing signed
   updater. Limit: panel.py is about 130,000 tokens, eight times the local model's context, so local patches
   must be small and targeted. Splitting panel.py into modules (chat, nodes, queue, cards, pages) is the
   groundwork that makes this practical and should come first.

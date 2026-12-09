# gemini-bridge

Standalone one-way MCP Streamable HTTP sidecar (`127.0.0.1:8197`) that lets Gemini Web read Local-Brain's review queue, status, logs, and allowlisted docs, and write review replies back to `Review-Queue\replies\`. It never starts jobs, runs shell commands, edits code, or applies patches.

## The 6 tools

1. **`lb_inbox_list`** - List `pending`, `answered`, `done`, or `all` items in `Review-Queue` (newest first).
2. **`lb_inbox_read`** - Read one item envelope plus existing reply summaries, or page through one of its text files (20k char cap).
3. **`lb_reply_submit`** - Write a reply (`r1.json`..`r5.json`) and optional patch draft (`rN.patch`) for a pending item. The only write tool.
4. **`lb_status`** - Read-only status from the local hub panel (`cluster`, `pcs`, `board`, `queue`, `services`, `storage`, `glia`, `usage`, `node`).
5. **`lb_logs`** - Tail allowlisted logs (`panel`, `queue`, `runner`, `video_eye`, `tool_calls`, `glia`).
6. **`lb_docs`** - List or page allowlisted markdown/diff docs under `Panel\`, `Staged\`, `Handoff\`, and root indexes.

## Setup and self-check

Install dependencies inside the bridge's dedicated Python 3.11 venv:

    pip install -r Tools\gemini_bridge\requirements.txt

Offline self-check (creates `Keys\gemini-bridge.json` and `Review-Queue\{pending,replies,done}` if missing, verifies the 6 tools, no network):

    python Tools\gemini_bridge\bridge.py --check

Start the sidecar (or pass `--port 8297` for a test instance):

    python Tools\gemini_bridge\bridge.py

## Kill switches and security

- Create `Review-Queue\BRIDGE-OFF` to make every tool refuse calls at once.
- Auto-exits after `idle_off_minutes` (default 120) with no MCP calls.
- All tool calls are logged to `Logs\tool-calls.jsonl` under `"server":"gemini-bridge"`.

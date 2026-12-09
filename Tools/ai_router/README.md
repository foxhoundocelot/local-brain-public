# AI router (usage monitor + failover runner)

Dec 8 2026, branch `ai-router`. Not installed into Local-Brain: it is a tool any script can call, plus a status file
Local-Brain can read.

## What it does
- Knows every AI tool as a **lane** (`lanes.json`): the free Gemma 4 key, Groq, Cerebras, NVIDIA, OpenRouter, agy (Google AI
  plan), the video eye on the P40, a local vision server, Minerva on the M40, the AM5 chat model. Paid Gemini API and Claude
  are **watch-only**: shown, never called.
- Counts each lane's use per quota day (Google: midnight Pacific; others: midnight UTC) and knows its caps (per minute, per
  day, tokens per day). It also reads `agy usage --json` (every 5 min at most) and the providers' rate-limit headers.
- Each **job type** has a best-to-worst order: `vision-stills`, `video-clip`, `quick`, `judge`, `code`, `deep`, `long-text`, `bulk`.
- `ask(job, ...)` sends the job to the first lane with room. On "too many requests", a daily cap, a refused key, a server error or
  no answer, that lane rests (a minute, until its reset, or 6 h for a bad key) and the next lane takes the job.
- Writes `C:\LocalAI\Logs\ai-router-status.json`: every lane's % left, alerts at 75 % / 90 % / out, and tips like
  "vision-stills: Gemma is out until 3 AM, so jobs go to the video eye".

## Use it
- Double-click `AI-Router-Status.bat`: the table, alerts and suggestions.
- `KC-Video-Check-Auto.bat`: drag a KC test-run folder onto it. Same as KC-Video-Check.bat, but the router picks who looks
  at the stills. Add `--allow-gpu` to let it use the video eye on the P40 (only when the Callosum board shows the card free).
- Python: `import ai_router; r = ai_router.ask('vision-stills', prompt, images=[jpg])` -> `r['text']`, `r['lane']`.
- Command line: `python ai_router.py pick vision-stills`, `python ai_router.py ask quick "..."`, `python ai_router.py unblock gemma-api`.

## Keys
Never in any file the router writes. A lane names an environment variable or a file in `C:\LocalAI\Keys` (first line):
`gemini-api-key.txt` (free Gemma key, the same file kc_vision.py uses), `groq-api-key.txt`, `cerebras-api-key.txt`,
`nvidia-api-key.txt`, `openrouter-api-key.txt`. The hosted keys Local-Brain already has live in panel-config.json, which the
router does not read; until Local-Brain hands them over (env vars `LB_KEY_GROQ` etc.), those lanes show "no key" and are skipped.
**The free Gemma key must not be the paid Gemini API key** (a billed project's key is not free).

## Files it writes (not in git)
- `Logs\ai-router-status.json` - for Local-Brain.
- `Logs\ai-router\state.json` - counters, rest times, hints (locked; several callers at once are fine).
- `Logs\ai-router\usage.json` - per day, per lane: requests, seconds, tokens (the shape of `Panel\usage.json`).

## Tests
`python Tools\tests\ai_router\t_ai_router.py` (fake servers, no GPU, no real keys).

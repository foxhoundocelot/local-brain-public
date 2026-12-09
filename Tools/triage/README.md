# Overnight check and owner's rules (Dec 8 2026, branch `triage-and-taste`)

Two small tools that let Local-Brain look after itself with its own models. Both read only, both use the AI router
(`Tools\ai_router`, local models first), and both keep private material in the house unless you add `--allow-online`.

## Overnight check (`Tools\triage`)
Instead of you finding an error and handing it to an AI, Local-Brain reads its own logs, failed hub tasks, test-run
results and Windows crash records for the last 24 hours and writes a short list.
1. **Collect** what `sources.json` lists. 2. **Group**: the same error 300 times is one line. 3. **Rank**: an AI picks at
most 7 problems, each tied to the groups it read (an item that names no real group is thrown away). 4. **Check**: a
*different* model keeps or drops each item against the evidence; if none is free, a fresh run of the same model does it
and the list says that is a weaker check. 5. **Write** `Logs\triage\latest.md` (+ one `.md`/`.json` per day).
If no AI answers, the list is the most frequent problems, and it says so.

- `Triage-Now.bat`: run it now and open the list.
- `Install-Nightly-Triage.bat`: every morning at 6:30 (Windows Task Scheduler). `Remove-Nightly-Triage.bat` undoes it.
- `known.md`: house facts, e.g. "exit 3 on a poll task means still running". **When the list gets something wrong, add
  one line here.** That is how it learns.
- It never suggests restarts, reboots or driver changes.

## Owner's rules (`Tools\taste`)
Local-Brain reads your own feedback in the Claude and Gemini chat history and writes down how you want things done:
`Library\Taste\owner-rules.md`, every rule with your own words as proof.
1. **Collect** your messages that sound like feedback (corrections, always/never/don't, preferences). Skill text, pasted
   briefs and the coordinator's notes are skipped; your own words quoted inside a relay count.
2. **Extract** rules in batches. A rule whose quote is not in your message is thrown away.
3. **Condense** old and new rules into one list by topic; a rule you said often ranks higher.
4. **Hidden**: principles you follow but never said, shown apart as guesses for you to confirm.
Later runs only read chats that are new since the last run.

- `Build-Owner-Rules.bat`: build or refresh it.
- Wrong rule? Put its words in `Library\Taste\not-rules.txt` and it is never kept again.
- Not built yet: the side-by-side check (you review some work, the rules review the same work, the differences fix the rules).

## Tests
`python Tools\tests\triage\t_triage_taste.py` (fake router, temporary folder, no GPU, no network).

**Owner names:** the rules builder only reads turns from names listed in `Library\Taste\owner-names.txt` (one per line) or the `LB_OWNER_NAMES` setting, plus `Me` in Gemini history. Nobody is counted as the owner by elimination.

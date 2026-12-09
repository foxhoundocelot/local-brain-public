# BUILD-BRIEF-K: Circadian - calendar and reminders, linked to Google Calendar

Written 2026-11-20 22:05 by the Local-Brain + cluster chat (Opus). Design only: nothing built, installed or tested.
Nothing deploys before Nov 21.

What Owner asked for (Nov 20, 22:01):
"A calendar function that links to my Google, so I can say *remind me to pay Amazon on the 14th of every month,
but tell me 3 days before it's due*."

## 1. Name (brain theme; his to rename)

**Circadian**: the brain's own clock (the circadian rhythm). Page name, part names and GUIDE use it.

## 2. Rules

BUILD-BRIEF-I section 1 applies (new parts only, no restart without his word, DEVLOG + GUIDE, screenshots).
Plus:
- **It only reminds. It never pays, logs in to, or touches any shop or bank.** "Pay Amazon" is the reminder's text,
  nothing more. No account numbers or amounts are stored unless he types them into the note himself.
- Google is an outbound connection: every call goes through `may_go_online('Google Calendar')`. With the Local only
  lock on, Circadian still reminds from its local copy; changes wait and sync when the lock is off.
- The Google sign-in token is a secret: `C:\LocalAI\Keys\google-calendar.json`. Never printed, copied, uploaded or put
  in git (`/Keys/` is already in `.gitignore`). Same handling as `panel-config.json`.

## 3. How it works

### 3.1 Saying it

"Hey Big Brain, remind me to pay Amazon on the 14th of every month, tell me 3 days before" (voice, BUILD-BRIEF-J),
or the same sentence typed in chat, or the form on the Circadian page.

The chat model turns the sentence into one JSON object (new chat tool `calendar_add`, proposed, not run on its own):

```json
{"title": "Pay Amazon", "when": {"repeat": "monthly", "day": 14, "time": null},
 "warn": [{"days_before": 3}], "also_on_the_day": true, "note": ""}
```

Code, not the model, then:
- Works out the real rule: Google `RRULE:FREQ=MONTHLY;BYMONTHDAY=14`, all-day event.
- Checks it and shows a confirm card in plain words: **"Pay Amazon - every month on the 14th. I'll tell you on the
  11th, and again on the 14th. Next one: Mon Dec 14 (warning Fri Dec 11). Add it?"** with Yes / Change / No.
- Odd days get a warning on the card: day 29-31 ("February has no 31st: use the last day of the month?" ->
  `BYMONTHDAY=-1`), and "every 2 weeks", "first Monday" and the like are shown back in words so a mis-hear is caught.

### 3.2 Google Calendar

- Each reminder becomes a real event on his Google Calendar (a calendar he picks; default his main one, or a new
  "Big Brain" calendar so they are easy to find and hide).
- The 3-day warning is also set **in Google itself** (event reminder: popup, 3 days = 4320 minutes before). So his
  phone's Google Calendar app warns him even if Local-Brain or the Dell is down.
- Two-way: Circadian also reads his upcoming events (next 60 days), so "what's due this week?" works by voice or
  chat. A change he makes in Google (moved, deleted) shows up in Local-Brain on the next sync (every 10 min, and on
  demand). Events made in Google by hand are read, never changed, unless he asks.
- Library: Google's own Calendar API v3 over HTTPS with the standard library (`urllib`), or the official Python client
  in its own venv. No third-party sync service.

### 3.3 Local-Brain's own reminders (on top of Google's)

On the warning day and the due day, at a time he sets (his night-shift day: ask which hour he is up), Circadian:
- puts a **Nerve alert** on every Local-Brain / Neuron window and the phone app,
- and, if a Cochlea PC is on and not muted, **says it out loud** through Broca:
  "Heads up, Owner: Pay Amazon is due Monday the 14th."
- He can answer "done" (button, or "Hey Big Brain, Amazon's paid"): that one month is ticked off and the due-day
  reminder is skipped. Next month comes back as normal.
- Missed (PC off, no one around): shown again the next time any window opens, until ticked or the due day passes.

### 3.4 The page

Circadian under TALK (next to Chat). His OK first, as with every page change.
- Month view and "next 30 days" list; reminders in his LCARS colours, Google events in grey.
- Add / edit form: title, repeat (once, daily, weekly, monthly on day N, monthly on the Nth weekday, yearly),
  warn N days before (several allowed), speak it (slider), which calendar.
- Sync state line: "Google: linked, last sync 22:10" / "Google: not linked" / "Local only is on: changes wait".

## 4. Linking Google (his steps, one time)

This needs his own free Google Cloud project, because a personal app has to have its own sign-in id. Every step that
is his shows in an info window with the steps and a Ready button:
1. Google Cloud console: new project "Local-Brain", turn on the Google Calendar API.
2. OAuth consent screen: External, app name "Local-Brain", add himself.
   **Trap:** while the app is in "Testing", Google's sign-in expires every 7 days. Set it to "In production"
   (personal use, unverified: Google shows a warning screen he clicks through once). Nothing else changes.
3. Create an OAuth client id of type "Desktop app", download the JSON, drop it in `C:\LocalAI\Keys\`.
4. In Local-Brain, press "Link Google". His browser opens Google's sign-in, he allows **calendar access only**
   (scope `calendar.events` + `calendar.readonly`, nothing else: no Gmail, no Drive), the token is saved in Keys.
"Unlink" deletes the token and tells him to also remove the app at myaccount.google.com > Security > Third-party access.

## 5. Accounts and voice

- Reminders belong to a workspace. Only the owner's workspace links his Google account; other accounts get local-only
  reminders (no Google) unless he links theirs.
- Voice: adding a reminder by voice is allowed **only from PCs where he switched on "Voice may add reminders"**
  (off by default, same idea as "Voice may queue work" in BUILD-BRIEF-J 4.5). Elsewhere a voice request becomes a
  card waiting for his tap. Deleting a reminder is never done by voice alone.
- Calendar text goes to the local chat model. In Free / Hybrid mode the chat may send it online only like any other
  chat question, and never in Local only.

## 6. Parts

- `parts\93a_circadian.py`: store (`Panel\circadian.json`), rule maker, due-date maths, alert loop
  (`ext_background`), chat tool `calendar_add` / `calendar_list` / `calendar_done`, Google sync with `may_go_online`.
- `ui\c_circadian.js` / `.css`: page, confirm card, Nerve alerts.
- `Tools\Link-Google-Calendar.bat`: the sign-in step.

## 7. Tests (before calling it done)

- Due-date maths, by code with fixed "today" values: the 14th monthly across a year; warning 3 days before landing in
  the previous month (due the 2nd -> warn the 30th/31st); day 31 in a 30-day month; February; the DST change in March
  and November (reminder time must not shift an hour); a missed day while the PC was off.
- Google round trip on a test calendar "LB-Test": create, read back the RRULE and the 4320-minute reminder, move it
  in Google, see the move in Local-Brain, delete.
- Local only on: no network call is made (log check), local reminder still fires.
- Voice: "remind me to pay Amazon on the 14th of every month, tell me 3 days before" -> the confirm card says exactly
  the 14th, warn the 11th, next dates right.

## 8. Questions for Owner

1. Which hour should spoken / on-screen reminders fire (you work nights)?
2. Put reminders on your main Google calendar, or a separate "Big Brain" calendar?
3. Besides the screens and the phone app, should a reminder be spoken on every PC with Cochlea on, or just one?

# BUILD-BRIEF-J: Voice - "Hey Big Brain", spoken questions and spoken replies

Written 2026-11-20 by the Local-Brain + cluster chat (Opus) for the build model. Design only: nothing is built,
installed or tested. Nothing deploys before Nov 21 (his rule). Have Fable read sections 4 and 6 before building:
an always-on microphone is the part where a design mistake costs the most.

What Owner asked for (Nov 20, 21:48):
- Ask questions out loud through a mic (speech to text).
- A wake word: **"Hey Big Brain"**.
- Replies spoken back (text to speech).

## 1. Names (brain theme, same set as Synapse; his to rename)

| Plain word | UI name | Why |
|---|---|---|
| speech to text (whisper) | **Wernicke** | Wernicke's area: the part of the brain that understands speech |
| text to speech (spoken replies) | **Broca** | Broca's area: the part that produces speech |
| the always-on listener on a PC | **Cochlea** | the part of the ear that turns sound into nerve signals |
| the wake word | "Hey Big Brain" | his pick |

## 2. Rules that bind this job

Everything in BUILD-BRIEF-I section 1 applies (new parts only, no edits to other parts, no restart without his word,
`C:\LocalAI\Neuron\Neuron` is the live update package, DEVLOG + GUIDE, screenshots, be critical). Plus:
- **Free and local, Windows only.** Speech never goes online, in any mode. Hybrid mode may send the *text* of a question
  to Claude like any typed chat; the audio never leaves the PC it was heard on, except to the hub on the home network.
- **The mic is off by default on every PC.** It is switched on only at that PC (like PC help), never from the hub.

## 3. What exists today

- whisper.cpp is already installed by Local-Brain (`Tools\whisper\Release`) with `Tools\ffmpeg`. Today it is used for
  batch transcripts (library page, `trans_queue()`, agent tool `transcribe`): large-v3 q5 on the 1660, loaded once per
  file. DEVLOG's open item "load the model once (whisper-server)" is exactly what voice needs.
- The 1660 Super is the "small card" role (vision checker, embeddings, whisper; `10_hardware_services.py` ~line 410).
- Chat: `/api/chat` streaming, the new Chat page (`ui\h_chat.js`), Neuron/Cortex windows show the hub's own Chat page
  through the relay (`90a_nodeui.py`, H2), and the phone app has a chat screen.
- No text to speech, no microphone code, no wake word anywhere yet.

## 4. Design

### 4.1 Three ways to talk, built in this order

1. **Push to talk** (Stage 1). A mic button in the Chat composer. Hold it (or click once to start, once to stop),
   speak, let go. The page records with `getUserMedia` (works on `127.0.0.1`, which is a secure context; that covers
   the hub window and Neuron/Cortex windows, which load the hub page from `127.0.0.1:8196`). The WAV goes to the hub,
   Wernicke turns it into text, the text lands in the message box, and (setting) it is sent at once or waits for Enter.
   No wake word, no always-on mic. This alone covers most of what he asked for and is the safest first step.
2. **Spoken replies** (Stage 1). A speaker toggle on the Chat page and per message a play button. Broca speaks.
3. **"Hey Big Brain"** (Stage 2). Cochlea, a small listener on a PC, hears the wake word, records the question, and
   the answer is spoken on that same PC. Works while no Local-Brain window is open.

The phone app gets push to talk and spoken replies (Stage 3). Wake word on the phone: later, if ever (battery).

### 4.2 Wernicke (speech to text) on the hub

- `whisper-server.exe` from the existing whisper.cpp build, started as a Local-Brain service (`SERVICES['wernicke']`),
  on `127.0.0.1:8092`, on the small card (1660), model kept loaded.
- Model: **large-v3-turbo** (q5) if it fits beside the vision checker on the 6 GB card, else **small.en**. Measure in
  Stage 0: seconds for a 5 s clip, VRAM. Target: under 2 s for a short question.
- The vision checker already shares that card and has an auto-unloader. Check how they share before deciding
  (`vision_hold`, GUIDE section 7). Whisper on the CPU (40 threads) is the fallback if the card is full.
- Route `POST /api/v/hear` (audio in, `{text, seconds, lang}` out). From a Neuron window it goes through the H2 relay:
  that needs `/api/v/hear` added to `90a_nodeui.py`'s allow-list. That is the UI revamp chat's part: ask Owner first,
  and leave the change for that chat or do it only on his word.
- Clean up the text: drop the wake phrase if it was caught, fix "big brain" casing, never send an empty question.
- Vocabulary hint (`--prompt`): his project names (Local-Brain, Neuron, Cortex, Synapse, KC, Bident, Rutherford ...)
  so they are spelled right. Kept in `Panel\voice-words.txt`, editable by him.

### 4.3 Broca (text to speech) on the hub

- **Kokoro-82M** (Apache 2.0 code and weights, 54 voices, runs on the CPU). Piper is faster but its maintained
  version is GPL-3.0, which clashes with the planned public version; Kokoro is the safer pick for both uses.
- Own venv on D: (`D:\LocalAI-Tools\kokoro`), never the panel's Python or any ComfyUI Python. One small server
  process (`SERVICES['broca']`, `127.0.0.1:8093`), CPU only, so it never fights the cards.
- Route `POST /api/v/say` `{text, voice, speed}` -> WAV (or a list of WAV chunks so the first sentence plays while the
  rest is made). Measure in Stage 0: seconds of audio per second of work on the Dell's CPUs.
- **What gets spoken is not the whole reply.** Long answers, code, tables and lists are for the screen. The spoken
  version is the first 1-3 sentences, plus "the rest is on screen" when there is more. For voice questions, the chat
  model is asked for a short spoken line first ("say:" line) and the full answer after; for typed questions with the
  speaker on, code makes the short version (first sentences, no code blocks, no URLs, numbers read naturally,
  "W" read as watts and amps read as amps).
- It still calls him "Owner", like the chat does.
- Settings: voice (a short sample button per voice), speed, volume, "speak replies to typed questions too" (default off).

### 4.4 Cochlea (the wake-word listener)

A small Python program per PC, started at sign-in when switched on, tray icon. It lives next to Neuron but is **not**
part of the Neuron update package in v1 (so a mistake cannot ship to every PC): its own folder `C:\Cochlea` (or
`<drive>\LocalAI-Cochlea`), its own installer `.bat`. It can join the package later once it has proven itself.

How it hears "Hey Big Brain", v1 (no training needed):
1. Microphone -> 16 kHz mono, a 2 s ring buffer **in memory only**. Nothing is written to disk before the wake word.
2. Voice activity detection (Silero VAD, MIT, ONNX on the CPU) passes only speech.
3. Short speech bits (under ~2.5 s) go to a **tiny whisper model on that PC's CPU** (tiny.en / base.en, whisper.cpp).
   If the text matches the phrase (fuzzy: "hey big brain", "a big brain", "hey big brains"; score from
   `voice-words.txt`), that is the wake.
4. Measure the CPU cost per PC in Stage 2. If it is too heavy on a laptop, that PC uses push to talk only.

v2 (better, cheaper to run): a trained **openWakeWord** model (Apache 2.0) for "hey big brain". Training needs Linux
tooling, so it is not done on his PCs: there are run-all Colab notebooks for it. That fits his preferred way of working:
Claude hands him the notebook and the two lines to change, he runs it, drops the `.onnx` file in the Cochlea folder,
and Cochlea uses it instead of step 3. The ONNX model itself runs fine on Windows.

After the wake:
- A short chime and the tray icon / a small always-on-top pill turns green ("Listening").
- Records until 1.2 s of silence (cap 30 s), sends the WAV to the hub's Wernicke (`/neuron/v/hear` on the node door,
  checked with `node_caller()` like every Neuron call), shows the text in the pill, sends it to the hub chat as the
  owner of that PC's chosen workspace, gets the short spoken line back from Broca and plays it.
- The full answer is saved as a normal chat (in a "Voice" chat per day) so he can read it in any window later.
- "Hey Big Brain, stop" (or pressing the pill) stops speech. While Broca is speaking, the wake threshold goes up so the
  PC's own voice does not wake it.
- No hub (offline) -> the pill says so; nothing is queued.

### 4.5 What a voice question may do

Voice is for **questions and status**. Anyone in the room can say "Hey Big Brain", so voice gets the rights of
"someone standing at that PC", no more:
- May: ask the chat anything, ask about the cluster, queue, assets, Synapse jobs (read only).
- May not, ever by voice: approve or allow anything, start a Spike, switch PC help on, approve another account,
  start a big-planner override, change settings, send messages. If the question needs one of these, the reply says so
  and puts the button on screen for him to press.
- Starting a normal Impulse or queueing an asset by voice: off by default; a per-PC switch "Voice may queue work" for
  PCs only he uses. Even then it goes in as **proposed**, waiting for his tap.

### 4.6 Which PCs listen

Starting suggestion (Cochlea off everywhere until he switches it on at that PC):
- Dell (hub): push to talk + spoken replies; Cochlea if the Dell has a mic.
- Z440: push to talk + Cochlea (the Unity dev seat).
- AM5 media PC: Cochlea (the living-room / media seat).
- Shop laptop (Cerebellum): Cochlea, with a noise setting (shop tools are loud; VAD threshold up, phrase score up).
- MSI GE76 / Thin / Surface: push to talk only unless he asks.
- Phone: push to talk + spoken replies (Stage 3).

## 5. Pages and settings (his OK before the page changes)

- Chat page: mic button in the composer, speaker toggle in the header, play button per message.
- New card on the Chat page side panel "Voice": Wernicke model and speed, Broca voice + sample, speed, volume.
- Each Neuron / Cortex window: a "Voice" tab (Cochlea on/off for this PC, mic picker, wake sensitivity, a live level
  meter and "last heard" line for testing, mute until). This is a Neuron file change: built in a staging folder,
  deployed on his word like H2.
- Services page: Wernicke and Broca rows like the others (state, model, start/stop, log).

## 6. Privacy and safety (in code, not just words)

- Cochlea is off until switched on at that PC. The tray icon always shows its state (grey off, blue listening for the
  wake word, green recording). Mute for 15 min / 1 h / until I unmute, from the tray.
- Before the wake word: audio only in the RAM ring buffer, never saved, never sent anywhere. Only the bits that pass
  VAD are looked at, on that PC.
- After the wake word: the recorded question goes to the hub on the home network only. It is deleted after Wernicke
  reads it, unless "Keep voice clips for 1 day (to tune the wake word)" is switched on at that PC.
- Every wake is logged on that PC (time, the text it thought it heard, wake score) so false wakes can be tuned.
  The log never holds audio.
- No voice cloning. No recording of anyone without the wake word.

## 7. Stages (each ends with proof to him and a stop)

**Stage 0 - measure (read-only, no restart).** Whisper model speed + VRAM on the 1660 next to the vision checker,
whisper CPU speed; Kokoro speed on the Dell's CPU, in a throw-away venv on D:. Which PCs have a microphone
(`Get-PnpDevice -Class AudioEndpoint` through `node_run`). Results table to him.

**Stage 1 - push to talk + spoken replies on the hub.** New part `parts\92a_voice.py` (services, `/api/v/hear`,
`/api/v/say`), `ui\v_voice.js` / `.css` (mic button, speaker, voice card). One restart on his word. Proof: ten spoken
questions with his project names, how many came out right; a spoken reply in two voices; screenshots before / after.

**Stage 2 - Cochlea.** Listener program, installer `.bat`, node-door routes `/neuron/v/hear` and `/neuron/v/say`
(new part `92b_voice_door.py`). First PC: the Z440. Proof: wake from 1 m and 3 m, false wakes over one hour of normal
TV / talk in the room, CPU use, "stop" works mid-sentence.

**Stage 3 - phone app, then the trained wake word (v2).**

## 8. Honest limits

- Whisper mishears names it has never heard; the word list helps but will not fix everything.
- v1's wake word (tiny whisper on short speech bits) will have some false wakes and costs some CPU on every PC that
  listens. The trained openWakeWord model in v2 is the real fix.
- Kokoro is clear but not human; it reads code and symbols badly, which is why replies are cut to short spoken lines.
- A shop full of running machines will drown out the mic. A headset or a close mic will beat a laptop's built-in one.

## 9. Questions for Owner

1. Which PCs have a microphone you would talk to? (Stage 0 can list them, but which ones you actually sit at matters more.)
2. One voice for Big Brain everywhere, or a different voice per PC (handy for knowing which one answered)?
3. Should voice answers on a PC also show up in the main chat on the Dell, or stay in that PC's own "Voice" chat?

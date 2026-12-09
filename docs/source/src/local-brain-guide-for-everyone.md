---
title: Local-Brain for everyone
kicker: LOCAL-BRAIN
badge: PLAIN WORDS
subtitle: Your own AI on your own old PCs, explained step by step without the jargon. What Local-Brain is, what each piece does, how to set it up, how to use it every day, what to do when something breaks, and what was being built on December 8, 2026.
edition: Edition 3.0 · December 9, 2026 · companions: **the AI brief** (the full technical version) and the **Code Book** (all the code) · Safe to share: no names, keys, passwords or addresses.
cover: images/simple-house.svg
cover_caption: Local-Brain in one picture: one main PC runs the show, the other PCs in the house help out
howto: Read chapters 1 to 3 first; they take ten minutes and explain every word you will meet. Chapters 4 to 6 are the setup, one step at a time. Chapters 7 to 12 are everyday use. Chapter 13 is "it broke, now what". Chapter 14 is what was new and not switched on yet, and chapter 15 is how to make your own copy.
---

{{toc}}

# 1. What Local-Brain is

Think of a house full of computers. Some are new, most are old: a gaming PC, a work tower from a skip, two laptops, a phone with a cracked screen. On their own, most of them sit idle. **Local-Brain turns them into one team.**

One PC becomes the **boss**. We call it the **hub**. It runs a web page you open in any browser (the **panel**), and from that page you can:

- **chat** with an AI that runs on your own graphics card, so nothing you type leaves the house;
- **make things**: pictures, 3D models for games, voxel buildings, music, short videos;
- **hand out work** to the other PCs: renders, video encodes, tests, backups;
- **watch everything**: which PC is busy, how hot each card is, what is waiting.

Every other PC runs a small helper program called **Neuron**. A Neuron tells the hub "here I am, this is my graphics card, this is what I am doing" every few seconds, and takes jobs that suit it. A Neuron that mostly stores files (backups, finished work) is called **Cortex**.

![The whole idea: one hub, helper PCs, phones and a wall screen, all in one house](images/simple-house.svg)

> [!TIP] **The one-line version.** The hub is the brain, the Neurons are the hands, the panel is the face, and everything stays in your house unless you say otherwise.

## Why bother?

- **It is private.** The main chat AI runs on your own card. Online services are off until you switch them on.
- **It is free to run.** Everything in the panel works with free, local programs. Paid services are only used if you add a key for them yourself.
- **Old hardware gets a job.** A ten-year-old card can still check answers, make small pictures or encode video.
- **It is safe to experiment.** Every update can be undone with one button, and Neurons only accept signed orders from your hub.

# 2. The words you will see

You only need about a dozen words. Here they are, in the order you will meet them.

| Word | What it means in plain English |
|---|---|
| **Hub** | The main PC. It runs Local-Brain. Put it on your most powerful PC. |
| **Panel** | The web page the hub shows. Open it in a browser on the hub (or, once set up, on your phone). |
| **Neuron** | The helper program on every other PC. Also the name for a helper PC itself. |
| **Cortex** | A Neuron whose main job is storage (backups and finished files). |
| **Pairing code** | A 6-digit number a new Neuron shows. You accept it on the hub only if both screens show the same number. |
| **Card** | The graphics card (GPU). AI work happens on cards. |
| **Minerva** | The name of the local chat AI (the one on your own card). |
| **Thoth** | A bigger local chat AI for hard questions, when a card has room for it. |
| **Local / Free / Hybrid** | The three switch positions for "may Local-Brain go online?". Local = never. Free = free online services and web search. Hybrid = paid services too, if you added them. |
| **Board (Callosum)** | The list of who is using which card right now, so two jobs never fight over one card. |
| **Glia** | The part that hands out non-AI chores (renders, encodes, checks) to free PCs. |
| **Queue** | The line of picture and 3D jobs, done one after another. |
| **Board Room** | A chat page where several AIs talk in one conversation, each in its own seat. |
| **Staged** | Built and tested, but not switched on yet. Chapter 14 lists what was staged on December 8. |

![Local, Free and Hybrid: how far Local-Brain may reach for help](images/tiers.svg)

# 3. What you need

## The minimum

- **One Windows PC** for the hub, ideally with an NVIDIA card with 8 GB of memory or more. More memory means bigger, smarter models.
- **About 50 GB free** on a drive (more if you want lots of models and pictures). If drive C: is small, Local-Brain is happy on D:.
- **Your home network** (Wi-Fi or cable). The internet is only needed to download it and, later, for Free or Hybrid mode.

## Nice to have

- **Other PCs or laptops** to run Neuron. Any Windows PC works, even without a good card; it can still do chores.
- **An Android phone** for the phone app, and an old Android tablet for a wall screen.
- **A big storage PC or NAS** for Cortex.
- **Tailscale** (a free private network app) if you want to reach the panel from outside the house.

## The reference setup

The cluster this guide was written from has one hub with two old data-centre cards (one for pictures and 3D, one for the chat AI), a storage PC that also builds games, a newer gaming PC with two cards, four laptops, two phones and a wall tablet. You do not need anything like that to start: **one PC is enough**.

![The reference cluster, with names replaced: HUB-PC in the middle, helpers around it](images/cluster-map.svg)

> [!WARN] **One rule from experience.** If a card is unstable (it has crashed the PC before, or sits on a loose riser cable), do not let any AI program use it. On the reference cluster the display card is kept for the screen only. Chapter 14 describes a change that blocks such a card everywhere.

# 4. Step by step: install the hub

You will need about 20 minutes, most of it waiting for downloads.

1. **Get the setup folder.** Copy the `Local-Brain-Setup` folder onto the PC you picked as the hub (from a USB stick, or download it).
2. **Double-click `Setup.bat`.** It first looks at the PC and changes nothing.
3. **Answer the one question.** Pick **"Local-Brain, the hub"**. If you are not sure, pick **"Pick for me"** and it tells you what this PC should be and why.
4. **Say yes to the admin question.** Windows asks for admin rights once, at the end. The setup says exactly what it needs them for (opening the panel's network door and setting up auto-start).
5. **Wait.** The setup installs Python and the AI programs into the Local-Brain folder. It does not install anything system-wide that you did not agree to.
6. **The panel opens in your browser.** If it does not, open a browser and go to `http://localhost:8190`.

> [!NOTE] **Starting and stopping later.** Double-click `Panel\Start-Panel.bat` to start, `Panel\Stop-Panel.bat` to stop. `Panel-AutoStart-On.bat` makes it start with Windows; `Panel-AutoStart-Off.bat` undoes that.

# 5. The first start

The first time the panel opens, it shows the **First run** page. It asks a few questions, and you can change every answer later.

![The first-run page: your name, a PIN, offline or online, backups and features](images/panel-home.png)

1. **You.** Your account name, what the AI should call you (optional), a PIN (optional, 4 to 12 digits) and a name for this PC. The "what you do" box helps the AI pitch its answers; leave it empty if you like.
2. **Online or not.** Offline means nothing leaves the house. Free online adds free hosted models and web search. Hybrid also allows paid services you add yourself. **Start with Offline**; you can switch any time with the Local / Free / Hybrid buttons at the top left.
3. **Backups.** Pick a folder or drive for backups. A different drive from the hub's own is best; a Cortex PC is better still.
4. **Features.** Tick what you want: chat, pictures, 3D, voxel plans, jobs and so on. Everything on this list is free.

At the top of the page, **Things to finish** lists one-off jobs (such as "Pick a backup location"). Each opens a window with the steps, and ticked ones disappear.

## Finding your way around

The menu on the left is grouped by what you want to do:

| Group | Pages | Use it to |
|---|---|---|
| **Make** | Make, Projects, Code, 3D engines | create pictures, 3D shapes, voxel buildings and code |
| **Talk** | Chat, Board Rooms, Skills, Handoffs, Memory | talk to the AI, alone or as a group |
| **Cluster** | Browser, PC help, Neurons, Status, Jobs, Files, Models, Services | look after the PCs and programs |
| **Watch** | AI tools, Usage, Token log | see what is used and how much |
| **Other** | Voxel plans, Pipelines, and more | extra tools and add-ons |

The row of tiles at the very top shows every card, both CPUs, memory and network, live. The coloured line under each tile is the last few minutes.

# 6. Add a helper PC (a Neuron)

Do this on every other PC you want in the team.

1. **Copy the `Neuron` folder** from the hub (it is in the Local-Brain folder) onto a USB stick, or use the same `Local-Brain-Setup` folder.
2. **On the helper PC, double-click `Neuron-Setup.bat`** (or `Setup.bat` and pick **"Neuron, a worker"**).
3. **The Neuron window opens** and finds the hub on the network by itself. If it cannot, type the hub's address into the Neuron window; the hub's **Neurons** page shows that address.
4. **Look at the pairing code.** The Neuron window shows a 6-digit code.
5. **On the hub, open Neurons.** The new PC appears with its code. **Accept it only if the two codes match.** If they do not match, something else is pretending to be your PC: do not accept.
6. **Done.** The new PC shows up in the menu on the far left (the NODES column), with its cards, and starts taking jobs that suit it.

![How a Neuron stays in touch: it calls the hub every few seconds and picks up its orders in the answer](images/heartbeat.svg)

> [!TIP] **Why this is safe.** The hub never connects to a Neuron. The Neuron always calls the hub, and every order in the reply is signed with the hub's key, which the Neuron checked when you paired it. A helper PC needs no open ports.

## Useful buttons on the Neurons page

- **Use Neurons**: the master switch.
- **Let a node stand in when the chat AI is down**: if the hub's chat AI is restarting, a helper PC answers instead.
- **Ask me before a new node joins**: keep this on.
- **Update Neurons automatically when they are idle**: the hub sends new Neuron versions itself.
- **Test every node at once**: each PC scores its models so you can compare them.

## A storage PC (Cortex)

Run the same setup on your storage PC and pick **"Cortex, storage"**. It then keeps backups and finished work, and its drives show up in the drive picker. Each drive is marked read-and-write or read-only, and Local-Brain only writes to read-and-write drives.

# 7. Talk to it

Open **Chat**. Type in the box at the bottom and press Enter.

![The Chat page: your conversations on the left, the talk in the middle, and who answers on the right](images/panel-chat.png)

- **Who answers** (right side): **Minerva** is the local chat AI and the default. **Thoth** is the bigger local model; press **Turn on** when you need it (it borrows the picture card, so pictures wait while it runs). **Auto** and **Local first** pick for you. The online names (Gemini, Groq, OpenRouter and others) only work in Free or Hybrid mode, and only if you added a key.
- **Check answers**: a second model reads the answer and flags mistakes. Slower, but useful for facts.
- **Make artifacts**: lets the AI hand back files (a table, a page, some code) as well as text.
- **Skill**: pick a skill, or leave "pick by the message" and it chooses.
- **Your chats are yours.** Each account has its own chats, memory and search. A guest saves nothing.

> [!NOTE] **Little tricks.** Start a message with `/adviser` for a hard question (a stronger model plans, the local model writes). `/btw` asks a side question while an answer is still coming; it is not saved.

## Board Rooms: several AIs in one chat

Open **Board Rooms** to put several AIs around one table. Tick who sits in the room on the right. A plain message goes to the last one you talked to; `@name` asks one seat; `@all` asks everyone who is ticked.

![A Board Room: seats on the right, the conversation in the middle](images/panel-board-rooms.png)

- **Tools** (top right): off means the seats only talk. On means they may use tools, and they ask you first every time.
- **Dispatch plan**: once the room agrees on a plan, this sends the steps to be done, written by a free seat.

# 8. Make things

Open **Make** for one-off pictures, or the **Asset queue** for many things in a row. The picture engine is a program called ComfyUI that runs on the hub's picture card.

![How a 3D game asset is made: a picture first, then a 3D shape, then paint, then a check](images/asset-pipeline.svg)

What happens when you ask for a 3D model, step by step:

1. **A picture.** Local-Brain draws the object from your description.
2. **A cut-out.** The background is removed.
3. **A 3D shape.** A 3D model is grown from the picture.
4. **Paint.** The shape is painted (locally, or with an online service you added).
5. **A check.** The model is rendered from several sides and checked. Bad results go back for another try.
6. **Your file.** The finished model lands in the `Assets` folder, ready for a game engine.

> [!WARN] **One big job per card.** A card can run out of memory and crash if two big programs load at once. Local-Brain waits for one to finish and frees the memory before the next. If you start things by hand, do the same: pictures first, free the memory, then 3D.

## Voxel plans

**Voxel plans** turns a description into a block-built building (the Minecraft-like kind), checks that it stands up, and saves it for a game.

# 9. Watch the cluster

Open **Status** to see which PC is doing what right now: every job, how far along it is, and about how long is left. It updates every 3 seconds.

![The Status page: one card per PC, with its cards and what each one is doing](images/panel-status.png)

- **A plain %** comes from the job itself. **"about"** and a striped bar are guesses from how long that PC took last time.
- **Jobs started by a chat or a schedule** show here too, with who started them.
- **The Board (Callosum)** behind the scenes makes sure two jobs never grab the same card. A job that wants a busy card waits its turn, and the Status page says what it is waiting for.

![The Board: each job books a card before it starts and gives it back when it ends](images/callosum.svg)

## The Services page

**Services** lists the programs Local-Brain runs for you: the picture engine, the chat AI, the asset queue and so on. Each has an on/off switch and a log you can read on the right.

![Services: start, stop and read the logs of each program](images/panel-services.png)

- **Start everything / Stop everything**: as it says.
- **Free the card's memory**: unloads the picture models when you need the memory for something else.
- **Restart Local-Brain**: only when nothing important is running.

# 10. Phones and the wall screen

## The phone app

The Android app shows the panel's main pages on your phone and lets you chat, check status and approve things.

1. On the hub, open the **Phone app** card and press **Set up phone access**, then **Add a phone**.
2. Install the app on the phone and type the **8-character code** it asks for.
3. The phone and the hub now share a secret key. Everything between them is encrypted, and a phone can be removed from the hub at any time.

Away from home, the phone reaches the hub through **Tailscale** (a free private network) and your PIN, never through an open port on your router.

## The wall screen

An old Android tablet on the wall can run the same app as a **view-only status board**: cards, temperatures, jobs, warnings and a red alert when something needs you.

![The wall screen: every PC and card at a glance](images/wall-panel.png)

![The first start of the wall screen: point it at the hub and you are done](images/wall-first-start.png)

# 11. Updates

Local-Brain checks for a new version once a day when it is online (About > Updates: **Automatic**, **Ask me first**, or **Off**).

![The update gate: a new version is checked, tried, and rolled back by itself if it does not come up](images/update-gate.svg)

What happens, in order:

1. **Check the signature.** Every release is signed. Anything unsigned or changed is refused and nothing happens.
2. **Test it first.** The new version runs its own self-test before it replaces anything.
3. **Swap.** The old version is kept, the new one starts.
4. **Two-minute rule.** If the new version does not come up properly within 2 minutes, the old one comes back by itself.
5. **Neurons follow.** The hub then sends the new Neuron version to helper PCs when they are idle.

If you do not like a new version, **About > Go back to the previous version** undoes it.

# 12. Keep it safe

- **Back up the `Keys` folder** to a USB stick and put it in a drawer. It holds the hub's signing key. Lose it and every Neuron and phone has to be paired again.
- **Never share** `Keys\`, `Panel\panel-config.json`, `Panel\site.json`, `Panel\nodes.json`, `Panel\phone.json` or `Panel\remote.json`. They hold your settings, pairings and keys. Updates never touch them, and this guide's public copy of the code does not include them.
- **Use a PIN** if other people use the panel. Each account can have its own.
- **Only the owner's account** can use paid services and the AI's tools, unless you allow other accounts.
- **Accept Neurons only when the codes match.**
- **Stay on Offline** until you need more.

# 13. When something goes wrong

| What you see | What to try |
|---|---|
| The panel does not open | Double-click `Panel\Start-Panel.bat`, wait half a minute, open `http://localhost:8190`. Check the newest file in `Logs\`. |
| The chat AI does not answer | Services page: is the chat AI on? Read its log on the right. If a node is allowed to stand in, a helper PC answers in the meantime. |
| Pictures stay "waiting" | Status page: another job may hold the picture card. Services > Free the card's memory once it is finished. |
| A helper PC does not show up | On that PC, run `Neuron\Fix-Network.bat`. Then type the hub's address (from the hub's Neurons page) into the Neuron window. |
| A helper PC is "offline" | It may be asleep or turned off. `Neuron\Fix-Neuron-PC.bat` repairs a broken install; `Update-Neuron.bat` gets the newest version. |
| The pairing codes do not match | Do not accept. Close the Neuron, start it again, and compare the new code. |
| A new version misbehaves | About > Go back to the previous version. |
| A card crashed the PC | Stop using that card for AI work. Note which job it was. On NVIDIA, do not change drivers to "fix" it without a plan; the reference cluster keeps its driver locked. |
| A job failed | Status or Jobs page: failed jobs say why. Most retry on their own once; the queue keeps going with the next one. |

> [!TIP] **The logs are your friend.** Every program writes a log in `Logs\`, and the Services page shows them. When you ask someone (or an AI) for help, copy the last 20 lines of the log.

# 14. What was being built on December 8, 2026 (staged)

> [!STAGED] Everything here was built and tested on December 8, 2026 but is **not switched on** in the live system. Each item is a separate branch the owner can merge, or not. In the shared repository they are the branches named `staged/...`.

![The staged work, grouped by area](images/staged-map.svg)

In plain words:

- **Smarter sharing of PCs.** Jobs restart by themselves after a crash, move off a PC that died, and can go to any PC that fits. Each job says why it is waiting. A **"Rest this PC"** button takes a PC out of the team for a while. The Board can book part of a PC (say, one of its build slots) instead of the whole thing.
- **Retire a bad card.** A switch that hides an unstable card from every AI program, with an alarm if anything touches it. Picture questions move to another PC.
- **More chores for the helper PCs.** A render farm (3D animation frames split over all PCs), video encoding in chunks, game builds and tests, drive health checks, backup checks, code checks and game servers. Each gets its own page.
- **AI staff.** A Staff page where you "hire" AI helpers: each gets a job, a model, what it may touch and who checks its work, and reports to an inbox. **Dendrites** split a Board Room plan into branches, give each to the best AI for it, and have a different AI check each branch. A **Simple mode** hides the advanced pages.
- **Overnight self-check.** Local-Brain reads its own logs every night, spots crashes, and learns how the owner likes things done. An **AI router** tracks how much of each free online service is left today and switches to the next one when one runs out.
- **Screens.** Remote desktop to every PC from the panel, the phone or the off-site laptop, inside the home network and Tailscale only.
- **"Needs you" alerts.** When anything waits for the owner's click, the wall screen pops up a card and says one line out loud. A **wall remote** lets you switch the wall screen's pages, brightness and night mode from any browser in the house.
- **Gemini helpers.** A desk where a hosted Gemini can read work for review (but never start jobs), a way for Gemini to drive Blender through a few fixed tools, and Gemini as a chat brain with spending limits.
- **A video checker** that watches game test videos with a local model.
- **Better 3D paint** clean-up, tuned prompts for props, and a lighter retry when a 3D job runs out of memory.
- **Plug-ins**: an inbox that collects tool ideas from chats, a writers' room (writer, critic and lore keeper), recolouring plants, a block-built twin of any model, and a game test loop.

# 15. Make your own copy

Everything you need is in this package, with personal data removed.

1. **Get the code.** The package has `local-brain-public.bundle`, a complete Git repository in one file. Run `git clone local-brain-public.bundle Local-Brain` and you have it. (No Git? Use `local-brain-live.zip`, the same code as plain files.)
2. **Pick a version.** The `main` branch is the live system. Each `staged/...` branch is one December 8 change on top of it. `git switch staged/ai-router` (for example) tries one.
3. **Run it.** Copy the folder to `C:\LocalAI` (or anywhere, and set `LOCALAI_ROOT` to that folder), then run `Local-Brain-Setup\Setup.bat`, or for a quick look, `python Panel\panel.py --demo`, which runs the panel with pretend data and no real cards.
4. **Make it yours.** New features go in as new files in `Panel\parts\` or as a plug-in in `Plugins\`; the AI brief, chapter 12, explains both, and `Plugins\_example-plugin` is a working example.
5. **Check before you share.** Run `python Tools\scrub_check.py` on your copy before you publish it. It finds keys, addresses and e-mails you may have left in.

The licence is free for personal use (PolyForm Noncommercial 1.0.0); see `LICENSE.md`.

> [!NOTE] **Where to read more.** The **AI brief** explains every part, every message between PCs and how to rebuild the system from scratch. The **Code Book** has all the code, file by file. `FORK.md` in the package has the details of the repository.

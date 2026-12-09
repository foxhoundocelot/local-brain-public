# Local-Brain

Your own AI on your own PCs. One PC is the **hub** (the panel, the chat AI, the queue), other PCs run **Neuron** and pick up
work (chat, pictures, video, music, sound effects), and an optional **Cortex** keeps backups and finished work.
Everything runs at home; paid services are only used if you add your own keys.

## Install

1. Download the latest `Local-Brain-<version>.zip` from [Releases](../../releases/latest) and unzip it.
2. Double-click `Setup.bat`. It looks at the PC first (changes nothing), then says what this PC should be and why.
3. Install the hub first, on your most powerful PC; then run `Setup.bat` on each other PC.
   New PCs show a 6-digit pairing code: accept them on the hub's Neurons page only when the codes match.

More: `README.txt` (the installer), `payload/Panel/Manual/Install.md` (screens, pairing, what each job needs, moving the hub)
and `payload/Panel/GUIDE.md` (where things are in the panel).

## Updates

The hub checks this repo's releases once a day in Online mode (About > Updates). Every release is signed: a download that is
unsigned, changed or fails its self-test is refused, and a new version that does not come up within 2 minutes is rolled back
by itself.

## This repository

One commit per release, the same files as the release zip (without the embedded Python). Problems and ideas: Issues.

## Licence

PolyForm Noncommercial 1.0.0: free for personal use; business use needs permission (see `LICENSE.md`).
Built by exampleuser. Made with help from Claude (Anthropic).

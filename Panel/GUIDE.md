# Local-Brain guide

Local-Brain is your own AI on your own PCs: one PC is the **hub** (the panel, the chat AI, the queue), other PCs run
**Neuron** and pick up work, and an optional **Cortex** keeps backups and finished work. How to install it, pair PCs and
move the hub: `Manual\Install.md`.

This guide is the short version of where things are. Every page in the panel also has its own help line at the top.

## The first start

The first-run page asks your account name, a PIN, Offline / Free online / Hybrid, where backups go, and which features you
want. You can change all of it later (Services, Features, About). Nothing paid is used unless you add a key yourself.

## The pages you use most

| Page | What it is for |
|---|---|
| **Chat** | talk to the chat AI. Each account has its own chats, memory and search; a guest saves nothing. |
| **Status** | which PC is doing what right now, with progress and the usual time. |
| **Neurons** | your worker PCs: online or not, their cards, what they may do. New PCs are accepted here (pairing code). |
| **Features** | every workflow, and which of your PCs can run it. Turn features on or off. |
| **Asset Queue** | pictures, 3D shapes and paint jobs, one after another; review and approve results. |
| **Jobs** | work for the cluster that isn't AI: renders, encodes, chores, split over the PCs that are free. |
| **Services** | the programs Local-Brain runs (chat AI, picture engine...), storage, backups. |
| **Models** | which chat model runs on which card. |
| **About** | version, licence, updates, "Go back to the previous version". |

## Several PCs, several cards

- A Neuron only does what its card can do; the Features page shows it.
- A PC with two cards can pin jobs to a card (Neurons page, or `card_jobs` in the settings).
- Before a long job, the Status page shows who is using which PC, so two jobs don't fight for the same card.

## Your accounts and PINs

- The owner's account can use paid services and the chat AI's tools; other accounts only when you allow it.
- A PIN is optional per account.

## Updates

The hub checks for a new version once a day in Online mode (About > Updates: Automatic, Ask me first, or Off). Every release
is signed: anything unsigned, changed or failing its self-test is refused and nothing changes. If a new version does not come
up properly within 2 minutes, the old one comes back by itself. Neurons update from the hub.

## Your files

- `Panel\site.json`, `Panel\panel-config.json`, `Panel\nodes.json` and the `Keys` folder are yours: updates never touch them.
- Back up the `Keys` folder to a USB stick. Lose it and every Neuron and phone has to be paired again.
- Plugins go in `Plugins\` (see `Plugins\README.md`); updates leave them alone.

## Help

- Licence: free for personal use (PolyForm Noncommercial 1.0.0). See `LICENSE.md` for business use.
- Problems and ideas: the Issues page of the Local-Brain repository on GitHub.

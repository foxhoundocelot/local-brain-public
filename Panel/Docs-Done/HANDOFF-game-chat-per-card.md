# Hand-off to the game chat: props now use both cards on the AM5 (Nov 24)

From the per-card session. Read this before you queue props. Short version: **you don't have to do anything different.**
Queue props the way you always do. Their shapes now get made on the second card.

## What changed

- AM5-PC (the AM5 media PC) has two cards: **card 0 = RTX 5060**, **card 1 = RTX 2060 SUPER**.
- Before tonight, one job held the whole PC. Now each card takes its own job.
- **TripoSG shapes go to the 2060** (since 03:35). Measured on the cash register: 129 s on the 2060, 111 s on the 5060, same shape.
- **Everything else stays on the 5060:** pictures, picture edits, faces, Pixal3D / TRELLIS shapes, the 6-view paint.
  So a prop's shape (2060) and another prop's picture or paint (5060) can now run at the same time.

## Which props use TripoSG (and so the 2060)

Automatic for asset names starting with: `rprop_`, `prop_`, `base_`, `bpart_`, `hw_`, `lb_s3d_base_`.
Creatures stay on Pixal3D (5060). To force TripoSG for one asset:
`{"tool":"shape3d","action":"set","name":"<asset>","engine":"triposg"}`

## How to see it working

- **Neurons page, "Cluster work" card:** the AM5 now has two rows.
  While a shape is being made: `AM5-PC card 1 (RTX 2060 SUPER) | shape: <asset>`.
  Idle: `free, 8192 MB`. "not in the heartbeat" = Windows doesn't see the card; shapes then go to the 5060 by themselves.
- **Who holds which card:** `{"tool":"cards"}` (read only, quick).
- `python Tools\cluster_status.py` also lists card-1 jobs under AM5-PC.

## Good to know

- **Chat on the AM5 pauses while a shape runs on the 2060** (about 2 minutes). LM Studio is unloaded for the shape and loads
  again on the next chat. That's expected, not a fault.
- **Tag team** (the 30B chat model on both cards when the AM5 has been idle 10 min) gives both cards back as soon as
  picture or shape work is waiting. Nothing to do.
- A shape that fails on the 2060 goes back to the queue like any failed shape (`shape.failed`, then a retry; after 2 TripoSG
  failures the asset switches to the default engine, which is Hunyuan right now).

## Please don't

- Don't change the card settings (`{"tool":"cards", ... "job" ... }` or `"chat_card"`) without Owner's OK.
  In particular **don't set `chat_card`**: LM Studio is not pinned to one card yet, and that setting assumes it is.
- Don't restart the panel; that's only on Owner's word when the cluster is idle.

## If something looks wrong

Send TripoSG back to the 5060 (Owner's OK first): `{"tool":"cards","pc":"AM5-PC","job":"triposg","card":null}`.
Then tell Owner what the card row or the asset log said. Details: `Panel\PLAN-per-card-claims.md`, `Panel\DEVLOG.md` (Nov 24 03:30).

---

## Prompt to paste into the game chat

> The AM5 (AM5-PC) now runs one job per card. TripoSG prop shapes (names starting rprop_, prop_, base_, bpart_,
> hw_) are made on its RTX 2060 SUPER; pictures, edits, Pixal3D and the 6-view paint stay on the RTX 5060, so they can run
> at the same time. Queue props as usual, nothing else changes. Read C:\LocalAI\Panel\HANDOFF-game-chat-per-card.md first.
> While a shape runs you'll see "AM5-PC card 1 (RTX 2060 SUPER) | shape: <asset>" on the Neurons page (Cluster
> work), and chat on the AM5 pauses for about 2 minutes. Don't change {"tool":"cards"} settings or set chat_card without my
> OK. If a shape fails on the 2060, tell me what the card row or the asset log said.

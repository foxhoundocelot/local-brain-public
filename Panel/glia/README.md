# Glia recipes

One .json per job kind. Local-Brain reads this folder on every Jobs page load: drop a file in, it shows up in the Kind list.

| field | meaning |
|---|---|
| kind | short id, same as the file name |
| title, about, note | shown on the Jobs page |
| runner | which runner inside `Tools\Glia-Worker.ps1` does the work: `test-hello`, `blender-script`, `blender-render` (frame chunks), `ffmpeg-stitch` (frames to mp4; more come with later phases: ffmpeg chunks, FASTBuild, Unity builds). A recipe never holds a command line: it picks a runner and fills its checked parameters. |
| needs | tools the PC must have (from the capability check): `blender`, `ffmpeg`, `7zip`, `fbuild`, `unity` |
| heat | `light` (fine beside other work), `cpu` (one heavy CPU job per PC, counts with Blender builds), `gpu` (only on a PC with no GPU job) |
| params | `{name: {type: int|text|choice|script|file, min, max, default, choices, pattern, label}}`, checked on the hub before anything is sent. `file`: a path inside C:\LocalAI (sent through the node door, max_mb) or in `N:\Glia\inputs` (any size, copied by PCs that reach the share); `ext` = allowed types, `allow` = words like `test`, `optional`, `use: join` = only the join part gets it. Each PC caches files in `<Glia folder>\cache` (7 days). A `version` param on a Blender recipe pins one Blender major.minor per job (`auto` = the one most PCs have); a `device` param `gpu` makes the job heat `gpu`. |
| split | `{"by": "count", "param": "parts"}` = N copies; `{"by": "items"}` = one part per item given at submit; `{"by": "frames", "start", "end", "chunk"}` = one part per chunk of frames (at most 60 chunks: bigger chunks then), frames land flat in `<job>\frames\`; `{"by": "none"}` = one part |
| inputs | `max_files`, `max_mb` per part; inputs must be files inside C:\LocalAI |
| join | `none` (each part keeps its own folder) or `{"runner", "needs", "heat", "name", "param", "timeout_min"}`: one extra part that waits until every other part is done, then runs (e.g. `ffmpeg-stitch` -> `<job>\video\<title>.mp4`). `param` names a yes/no setting that switches it off. Retry a failed chunk and the join follows. |
| timeout_min | a part with no result after this is failed (and tried once more on another PC) |

Output lands in `N:\Glia\<job>\<part>\` (`\STORAGE-PC\Cluster\Glia`), or `C:\LocalAI\Glia\out\` while the share is down.

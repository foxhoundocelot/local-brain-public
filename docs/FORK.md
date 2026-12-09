# Forking Local-Brain

## 1. Get the code

From GitHub: fork this repository, or `git clone` it and fetch the staged branches with
`git fetch origin "refs/heads/staged/*:refs/heads/staged/*"`. From the offline package: clone the bundle as below.

```
git clone local-brain-public.bundle Local-Brain
cd Local-Brain
git branch -a
```

You get `main` (the live system on December 8, 2026) and 39 branches named `staged/<name>`. Each staged branch is one
commit on top of `main` whose message starts with `STAGED (not live):` and names the original branch, its commit count and
its size. To publish your fork, add your own remote and push:

```
git remote remove origin
git remote add origin https://github.com/<you>/Local-Brain.git
git push -u origin main
git push origin 'refs/heads/staged/*:refs/heads/staged/*'   # optional: the staged work too
```

No Git? Unzip `local-brain-live.zip`; it is the same as `main`.

## 2. Try a staged change

```
git switch staged/ai-router
```

Some staged branches contain others (`staged/staff-process` includes `staff-2`, which includes `staff` and `dendrites`;
`staged/non-ai-workloads` combines the Glia workload branches; `staged/update-20261208-1811` bundles `no-1660` and
`gemini-bridge`). Merging two overlapping branches into `main` will conflict in `Panel/parts/names.txt` and a few shared
parts: take the larger branch, or merge in the order the AI brief, chapter 16, lists them.

## 3. Run it

- **Quick look, no cards needed:** `python Panel\panel.py --demo` (Python 3.11 or newer, standard library only), then
  open `http://localhost:8190`. Demo mode shows pretend cards and jobs.
- **Run it anywhere:** set `LOCALAI_ROOT` to the folder you cloned into. The reference install lives in `C:\LocalAI`.
- **Real install:** run `Local-Brain-Setup\Setup.bat` on Windows and pick "Local-Brain, the hub". Helper PCs run the same
  setup and pick "Neuron".
- **Tests:** `python Tools\smoke.py` (fast: loads every part and checks the names list), then
  `python Tools\run_all_tests.py` (the full suite, about 105 test files; some need a running panel or a card and skip
  themselves when they cannot run).

## 4. Change it

- **A new feature** is a new file in `Panel\parts\` with a number that sorts after what it builds on. It registers
  through the extension points in `Panel\parts\05_ext.py` (`ext_route`, `ext_door_route`, `ext_runner_tool`,
  `ext_busy_check`, `ext_page_script`, `ext_background`, `ext_mcp_tool`, `ext_pipeline_step`), or wraps an earlier function.
  Add every new top-level name to `Panel\parts\names.txt`, or `Tools\smoke.py` fails.
- **A plug-in** lives in `Plugins\<name>\` and survives updates; copy `Plugins\_example-plugin`.
- **A page script** goes in `Panel\ui\x_<name>.js` and is registered with `ext_page_script`.
- The AI brief, chapters 3, 12 and 14, explains each of these with code.

## 5. Files you must create yourself (never shared)

These hold one install's private data and are not in this package: `Panel\panel-config.json`, `Panel\site.json`,
`Panel\nodes.json`, `Panel\phone.json`, `Panel\remote.json`, and the `Keys\` folder. Local-Brain creates them on first
start (the hub makes its own signing key). Never commit them: check that your `.gitignore` lists each one (the shipped one covers `Keys/`, `panel-config.json`,
`remote.json` and `nodes.json`; add `site.json` and `phone.json` if you keep a different layout).

## 6. Before you share your fork

```
python Tools\scrub_check.py .
```

Add `--site Panel\site.json` so it also checks your own PC names. It lists keys, tokens, e-mail addresses, private network addresses and PC names it finds. This package was produced by
running a scrubber over the code and then this check; see `SCRUB-REPORT.md`.

## 7. Rebuild these documents

Take `docs/source/` (or unzip `docs-source.zip` from the offline package) as `docs/`, put the code next to it as `pub/live` (the Code Book and the code excerpts read from there), and run:

```
python docs/tools/gen_tables.py      # regenerate the reference tables from the code
python docs/tools/diagrams.py        # redraw the diagrams (SVG + PNG)
python docs/tools/build_docs.py      # Markdown -> HTML + PDF in docs/out
python docs/tools/codebook.py        # the Code Book volumes
```

The PDFs need Playwright with Chromium (`pip install playwright` then `playwright install chromium`). The rest is the
standard library plus Pillow for the PNG diagrams. The Markdown is a small subset: front matter, `{{toc}}`,
`{{include: file}}`, `{{code: path#Lx-Ly | caption}}`, `> [!TIP]` / `[!NOTE]` / `[!WARN]` / `[!STAGED]` boxes, tables,
lists and images.

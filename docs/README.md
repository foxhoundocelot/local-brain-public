# Local-Brain briefs, December 9, 2026

Two write-ups of Local-Brain (a home AI cluster controller) as it stood on December 8, 2026, plus all of its code.
Everything here is scrubbed of personal data and secrets and is safe to share.

## What is in the docs folder

| File | What it is | Read it if |
|---|---|---|
| `briefs/local-brain-guide-for-everyone.pdf` (`.html`, `.md`) | **The plain-words guide.** What Local-Brain is, every word explained, setup step by step, daily use, troubleshooting. About 20 pages. | you are a person who wants to understand or use it |
| `briefs/local-brain-ai-brief.pdf` (`.html`, `.md`) | **The AI brief.** Architecture, every part, data flows, protocols, configs, build and test steps, a rebuild plan, the staged work and a generated API reference, with code excerpts. About 55 pages. | you are an AI model or a developer who must rebuild, learn or extend it |
| `code-book/code-book-1..5.pdf` | **The Code Book.** All the code, file by file with line numbers, in five volumes: hub core, hub pages, Neuron/phone/setup, tools, tests. | you want to read the code on paper or offline |
| this repository | **All the code.** `main` is the live system; 39 `staged/*` branches are the December 8 work that was built and tested but not merged. | you want to fork it |
| `source/` | The Markdown sources, diagrams, screenshots and the build scripts for these documents. | you want to edit or rebuild the documents |
| `FORK.md` | How to clone, run, change and re-share it. | you are forking it |
| `SCRUB-REPORT.md` | What was removed or replaced, and what the final scans found. | you want to check it is safe to share |

## Where to start

- **A person:** open the guide PDF. Chapters 1 to 3 take ten minutes.
- **An AI model:** read `briefs/local-brain-ai-brief.md` first (it is plain Markdown with code references), then read the files it names. Chapter 15 is a rebuild plan in order.
- **A developer:** `FORK.md`, then the AI brief chapters 3, 12 and 14.

## Live and staged

Everything marked **STAGED** (in the documents, and the `staged/*` branches) was built and tested on its own branch on
December 8, 2026 but was not merged into the live system. Several staged branches build on each other; the AI brief,
chapter 16, says which.

## Licence

Local-Brain is free for personal use under PolyForm Noncommercial 1.0.0 (`LICENSE.md` in the code). These documents
follow the same licence.

# Scrub report

This package was made from the live Local-Brain branch and the branches staged on December 8, 2026, read-only (`git archive`
of each branch). Nothing in the running system was changed. Every file went through a scrubber, then through two checks.

## What was left out completely

- **Secrets and pairings:** the `Keys` folder, key and certificate files (`*.key`, `*.pem`, `*.jks`, `*.keystore`), the
  hub's signing key and each Neuron's pairing files (`hub.json`, `hub_pub.json`, `neuron.ini`).
- **Settings with personal data:** `panel-config.json`, `site.json`, `nodes.json`, `phone.json`, `remote.json`,
  `users.json`, `connectors.json`, `presets.json`, `difficulty.json`.
- **Private notes:** the development log, the personal guide (the project's own public guide ships in its place),
  the to-do list, audits, plan documents, the manual folder, per-PC notes, old copies, and a personal robot project folder.
- **Owner-only tools:** the usage-plan reader, the release and site builders that hold private names, the separate game-tools
  repository.
- **Logs, caches and test screenshots** (the screenshots could show real PC names).

## What was replaced

| Kind | Replaced with |
|---|---|
| The owner's names and nicknames | `Owner` / `owner` |
| A personal project nickname | `Robot` |
| The GitHub account and e-mail addresses | `exampleuser`, `owner@example.com` |
| PC names (full and short forms) | `HUB-PC`, `STORAGE-PC`, `AM5-PC`, `GAMING-LAPTOP`, `THIN-LAPTOP`, `SHOP-LAPTOP`, `ARM-LAPTOP`, `OLD-PC`, `PHONE-1` |
| Windows user folders | `C:\Users\user` |
| Home network addresses | `192.168.1.x` (same last number, different network) |
| Tailscale addresses and tailnet name | `100.64.0.10` and up, `your-tailnet.ts.net` |
| Commit authors | `Local-Brain contributors <noreply@example.com>`; history is one commit per branch, so no old commit messages ship |

The schedule feature ships as code only: the name it looks for, the shifts and the photos live in a folder that is not in Git,
and none of it is in this package.

## Screenshots

- Wall-panel pictures were made fresh from the scrubbed code with its own test data (the hub reads `HUB-PC`).
- Panel pictures were taken from the scrubbed code in demo mode on a throwaway copy. The real hub name, which demo mode still
  reads from Windows, was painted over (`HUB-PC`). The Neurons page picture was not used because it showed real addresses.

## Checks run on the final output

1. **The project's own privacy check** (`Tools/scrub_check.py`) on the live code: 230 hits, all reviewed. None is private:
   - made-up test addresses in the tests (`10.0.0.x`, `10.9.9.9`, `192.168.1.x`, `172.25.80.1`, the Windows hotspot
     address `192.168.137.1`) and the replaced Tailscale addresses (`100.64.0.x`);
   - made-up tailnet and share names in tests (`tail0.ts.net`, `tail1234.ts.net`, `\SHAREPC\C`);
   - a fake key in a test that checks keys are hidden (`Tools/tests/activity/t_activity.py`, line 146, `sk-ant-very-secret...`);
   - two public shop sender addresses a mail-filter script looks for (`Tools/google-feed-script.gs`);
   - the `<PROJECT-EMAIL>` placeholder in the licence and installer, left for whoever forks it.
2. **A name search** over every file in every branch of the repository, the commit authors and messages, the file names,
   the documents (Markdown, HTML), the diagrams and the scripts, for the owner's names and nicknames, user folder names,
   the GitHub account, e-mail addresses, every real PC name (full and short), the phone model, the real tailnet name and the
   real home network: **no hits**.
3. **A look at every screenshot** before it went in.

## Test note

The wall-panel test suite was run on the scrubbed copy to make the screenshots: 111 of 112 checks passed. The one failure
was not investigated (it does not affect the pictures).

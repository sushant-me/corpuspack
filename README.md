# corpuspack

**Export a repository as a verifiable dataset bundle.**

Selling repository history for model training fails on the same three questions every
time: *what exactly is in the bundle, is it licensed, and is it clean?* `corpuspack`
turns a local clone into a bundle that answers all three, with evidence.

It is deliberately small (standard library only), and it is deliberately honest:
if a repository has no review threads, the export says **0**, because padding that
number is the fastest way to fail a buyer's diligence.

## What it produces

```
bundle/
├── manifest.json        # licence, sizes, language bytes, PR/review counts, archive hash
├── pulls/<repo>.jsonl   # every PR: title, body, author, merge state, diff stats
├── reviews/<repo>.jsonl # review submissions + inline comments (empty = no reviews)
├── code/<repo>.tar.gz   # source only — binaries, media, models and fonts excluded
├── excluded-media.txt   # every excluded path with size and blob hash
├── secret-scan.txt      # full-history gitleaks result, redacted
├── pii-scan.txt         # email/phone matches, masked
├── gitleaks.json        # raw report
├── LICENSES.md          # SPDX licence manifest
├── README.md            # human summary of the bundle
└── SHA256SUMS           # hash of every delivered file
```

## Install

No dependencies. Python 3.9+, `git`, `gh` (authenticated) and, for secret scanning,
`gitleaks` on `PATH`.

```bash
git clone https://github.com/sushant-me/corpuspack
cd corpuspack
python3 -m corpuspack.cli --version
```

Optional: `pipx install .` to get the `corpuspack` command.

## Use

```bash
# export one repository (from a local clone)
corpuspack build sushant-me/Portfolio \
  --worktree ~/Work/Portfolio \
  --out bundles/Portfolio \
  --zip

# combine several exported bundles into one deliverable
corpuspack bundle bundles/* --out bundles/corpus --name "portfolio-2026-12" --zip

# secret-scan only
corpuspack scan --worktree ~/Work/Portfolio --report /tmp/scan.json
```

Exit status: `0` on success, `1` if `scan` found anything or `build` found secrets.

## Design rules

1. **Source only.** Images, videos, models, fonts and archives are excluded and
   listed with size and blob hash, so exclusion is auditable.
2. **No invented history.** PR and review counts come from the API; zero is zero.
3. **Never claim a clean scan you did not run.** If `gitleaks` is missing, the
   bundle says `scan NOT performed` and the build prints a warning.
4. **Checksums or it did not happen.** `SHA256SUMS` covers every delivered file.
5. **No credentials.** The tool never reads tokens; it delegates auth to `gh`.
6. **PII is counted, never echoed.** Emails and Nepali mobile numbers are listed by
   file and count with the value masked (`su****@domain`), so the bundle proves what it
   contains without shipping it a second time.

## The combined bundle

`corpuspack bundle` sums the per-repository entries into one `manifest.json`, writes a
README table (PRs, merges, review threads, source files, exclusions, findings), and
hashes the whole tree. Each `./<repo>/` stays self-contained, so a buyer can review one
repository without opening the others.

## Verifying a bundle

```bash
cd bundle && sha256sum -c SHA256SUMS
tar -tzf code/<repo>.tar.gz | head
grep -c . pulls/<repo>.jsonl
```

## Development

```bash
python3 -m unittest discover -s tests -v   # no pytest required
```

## Licence

MIT — see `LICENSE`.

# Next session: instruction sheet (written 2026-12-14)

The author starts a new Claude Code session in this folder and says "continue". This sheet is enough to start
immediately. Read it fully first, then `CLAUDE.md` (loaded automatically) and the top block of `docs/RESUME.md`.

## 1. First five minutes (always, in this order)

1. `git branch --show-current` must print `backup/dl-pv-track-2026-12-12`. If it prints `main`, run
   `git checkout backup/dl-pv-track-2026-12-12`: all deep learning and PV work lives only on that branch.
   `main` (d22c457) must stay untouched, locally and on GitHub.
2. `git status --short` should be empty. Then `git pull --rebase origin backup/dl-pv-track-2026-12-12`:
   a second contributor (commit identity "MBB", a collaborator machine or session) also pushes to this branch
   (website, publication audit, `docs/research/pv_fold0_prep_notes.md` on 2026-12-14). Read `git log -8` and any
   new commits before working; never force-push. Last own commits: `99dbc85` (closure fixes and PV fold-0 runner)
   and the one that added this sheet.
3. `df -h ~` (free disk; stop long runs below 5 GB; the Mac swaps heavily when Chrome is open) and
   `ls data/processed` (symlinks into `~/Data/Power_Grid/` must resolve).
4. `uv sync --frozen`, then `uv run python -m bo.dl.pv_fold0 check` (expect `freeze_ok` and `one_shot_ok` true)
   and `uv run python -m bo.dl.d8r_fold0 check` (expect `section16_hash_ok` true; its `one_shot_ok` is false
   because the D8r fold-0 shot is already spent, which is correct).
5. Check the date. Before 2027-01-01 nothing may be fetched from Earth Engine (December quota 123.1 of 125 EECU-h
   used). Then tell the author the state in a few lines and start the backlog in Section 4.

## 2. Standing rules (author decisions, do not re-ask)

* Commits and pushes only to a backup branch (`backup/...`), never to `main`, never merge, never open a PR. The
  author gave a standing go for backup commits; still never commit `.env` or per-site coordinates.
* Never read `.env`. Free services only; stay inside free quotas (Earth Engine author limit 125 EECU-h/month).
* Never edit `src/bo/dl/pv.py`, Sections 16 and 17 of `docs/analysis_plan.md` (hash-frozen), or the 9 pinned
  governing rows in Section 13 (DV-PV1, DV-PV1b to f and the three rows of 2026-12-13 marked "(PV fold-0 run)").
  Editing a pinned row is allowed only with a new Section 13 entry and a re-pin of `GOVERNING_ROWS_PINNED` in
  `src/bo/dl/pv_fold0.py`. New code goes in new modules.
* Fold 0: the D8r shot is spent (attempt d8r-3bd9da120f); never rerun it. The PV fold-0 shot needs the author's
  explicit go (not yet given) and the January quota.
* Orchestrate through subagents (`ml-engineer`, `writer`, `red-team-reviewer`, ...). The reviewer gets outputs and
  the specification only. Every builder change gets a review before it counts.
* Every number traces to a file; label observed, detected, modelled. Writing rules of `CLAUDE.md` for anything
  under the author's name; the motivation paragraph of the write-up is the author's.
* Keep `docs/RESUME.md` (top block), `docs/STATUS.md` and this sheet current after every step, and back up.

## 3. Where things stand

* Deep learning track D4 to D10 and the PV track: done and reviewed. Write-up `docs/paper/dl_writeup_draft.md`
  (sections 5.2b, 5.2c, 6, 7, 8). Closure review `docs/reviews/dl-pv-closure.md`: all findings fixed.
* D8r fold-0 result (detected, one-shot): SC minus GBp macro F1 -0.038 at 100 % (inconclusive), -0.124 at 25 %
  (GB better), `results/dl/d8r_fold0_contrasts.csv`.
* PV fold-0 runner `src/bo/dl/pv_fold0.py`, tests `tests/test_pv_fold0.py`; review `docs/reviews/pv-fold0-code.md`
  (re-review verdict: ready for the author's go). Readings (1) to (13) of how 17.5 is applied are in Section 13.
  Full-size dry run (fold 4 standing in) 2.6 h, meta in `data/processed/dl/pv_fold0_dryrun/`; it fired the AP and
  macro F1 stops, so the real run will very likely stop and need the mandatory leakage audit.
* Requirements `results/dl/pv_fold0_requirements.csv`: all 82 fold-0 queue sites have author pass-1 labels and
  imagery; the secondary sample needs 172 sites fetched (about 27.6 EECU-h). January demand in total about
  49.7 EECU-h (plus the 137 remaining PV2 sites, about 22.0) before the farmland negatives.
* Tests: 1133 passed at the last full run; `make lint` clean.

## 4. Backlog when the author says "continue" (no quota, no fold-0 data needed; do in order)

1. **R2-m4** (open minor of the runner re-review): one plan sentence on what a timing stop withholds (reading (6)
   says every fold-0 table). Needs a new Section 13 row and a re-pin; then a short re-check by the reviewer.
2. **Fetch path for the fold-0 PV1 sample.** `bo.dl.pv_ee` fetches only `pv_fetch_list.parquet`; nothing fetches the
   fold-0 sample yet. Build it in a new module (refuses without `--author-go`, quota check against the log, writes
   shards where `pv.shard_path({"source": "pv_ee", "pv_id": pv_pool_id(i)})` expects, logs EECU-h to
   `results/imagery/quota_log.csv` without coordinates). Offline tests with a mocked Earth Engine. Code review.
3. **Context-matched farmland negatives (DV-PV1 (e), DV-PV1b).** A draft row already exists in
   `docs/research/pv_fold0_prep_notes.md` (Row 1, by the collaborator; goes in only on the author's go and needs a
   re-pin). Reconcile it with DV-PV1b (its 2 km distance rule differs from DV-PV1b's 5 km from fold-0 candidates and
   300 m PV exclusion), show the author, then write the entry
   (farmland 1 to 5 km from existing parks, development blocks only, no mapped or registry PV within 300 m, 5 km
   from every fold-0 candidate, scored out of fold only), then the drawing code and the fetch list. No fetch.
4. **January quota plan**: one table of every planned fetch with EECU-h and order (remaining 137 PV2 sites,
   74-site large-park list `data/processed/dl/pv_fetch_list_large.parquet`, fold-0 sample, farmland negatives),
   checked against 125 EECU-h.
5. Back up, update RESUME and this sheet, report to the author.

## 5. Needs the author (ask once, then wait)

* Go for the PV fold-0 one-shot after 2027-01-01. Sequence after the go: `uv run python -m bo.dl.pv fold0-sample
  --author-go`, then the fetch (item 4.2), then `uv run python -m bo.dl.pv_fold0 manifest --author-go`, then
  `uv run python -m bo.dl.pv_fold0 run --author-go` in the background (about 4.5 to 6 h; keep the Mac plugged in,
  `caffeinate`, check disk). If a stop fires: leakage audit by the reviewer into `docs/reviews/`, then
  `pv_fold0 release --author-go --audit <file>`. A crash after scoring started: use `pv_fold0 finish`, never rerun.
* Scope finding M-1: 9 pool-site coordinates are in the history of the pushed backup branch (commit efdb95e,
  `results/imagery/quota_log.csv`); removed from the current files. Options: leave, rewrite history, or delete and
  re-push the branch. Irreversible; author decides.
* Motivation paragraph of the write-up; optional timing labels for about 30 PV sites
  (`uv run python -m bo.dl.pv timing-sample`); when the project may go to `main`.

## 6. Where everything is saved

* Code, docs, small results, labels, figures: this repository, committed on `backup/dl-pv-track-2026-12-12`,
  pushed to GitHub (albertisra/watching-the-build-out).
* Large data (imagery, chips, caches, checkpoints, the private fold-0 store, the dry-run meta): only locally in
  `~/Data/Power_Grid/` (reached through the `data/*` symlinks). Not on GitHub; a disk failure would lose it.
* Session history and memory: `~/.claude/projects/-Users-albertisrael-Desktop-Own-Projects-Power-Grid/`.

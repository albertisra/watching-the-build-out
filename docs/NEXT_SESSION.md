# Next session: instruction sheet (written 2026-12-14, updated 2026-12-15)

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
* Never edit `src/bo/dl/pv.py`, Sections 16 and 17 of `docs/analysis_plan.md` (hash-frozen), or the 10 pinned
  governing rows in Section 13 (DV-PV1, DV-PV1b to f and the rows marked "(PV fold-0 run)" of 2026-12-13 and 2026-12-15).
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
  imagery; the secondary sample needs 172 sites fetched (about 27.6 EECU-h). January demand in total 93.69 EECU-h
  (`results/dl/january_quota_plan.csv`).
* Tests: 1172 passed at the last full run (2026-12-15); `make lint` clean.

## 4. Backlog (state 2026-12-15)

Items 1 to 4 of the earlier backlog are DONE (see `docs/STATUS.md` R.46): reading (14), the fold-0 fetch path,
the farmland negatives (drawn, 200), the January quota plan. Nothing autonomous is left before 2027-01-01 that
needs no author input. Sensible optional work if the author says "continue" in December: polish of the write-up
(numbers only from files), a figure of the January plan, a red-team read of the whole write-up. Ask before starting
anything larger.

## 5. January 2027 sequence (each fetch needs the author's go; check `results/imagery/quota_log.csv` first)

Plan `results/dl/january_quota_plan.csv`, total 93.69 of 125 EECU-h (modelled). Keep the Mac plugged in, run long
jobs in the background with `caffeinate -i`, check `df -h ~` (stop below 5 GB).

1. Fold-0 PV1 sample (needs the PV fold-0 go): `uv run python -m bo.dl.pv fold0-sample --author-go`, then
   `uv run python -m bo.dl.pv_fold0_fetch fetch --author-go`, then `uv run python -m bo.dl.pv_fold0 manifest --author-go`.
2. PV2 remainder: `uv run python -m bo.dl.pv_fold0_fetch fetch-list --list pv2rest --author-go`.
3. Large parks: `... fetch-list --list large --author-go`.
4. Farmland negatives: `... fetch-list --list farmland --author-go`, then `uv run python -m bo.dl.pv_farmland score`
   (about 3.4 h of transformer refits, then the recall table; exploratory, development only).
5. PV fold-0 one-shot: `uv run python -m bo.dl.pv_fold0 run --author-go` in the background (about 4.5 to 6 h).
   If a stop fires (likely): leakage audit by the reviewer into `docs/reviews/`, then
   `uv run python -m bo.dl.pv_fold0 release --author-go --audit <file>`. Crash after scoring started:
   `uv run python -m bo.dl.pv_fold0 finish`, never rerun.
6. Results review, write-up sections, backup.

Still for the author: the PV fold-0 go; scope finding M-1 (9 coordinates in the backup branch history: leave,
rewrite, or delete and re-push; irreversible); the motivation paragraph; optional timing labels for about 30 PV sites
(`uv run python -m bo.dl.pv timing-sample`); when the project may go to `main`.

## 6. Where everything is saved

* Code, docs, small results, labels, figures: this repository, committed on `backup/dl-pv-track-2026-12-12`,
  pushed to GitHub (albertisra/watching-the-build-out).
* Large data (imagery, chips, caches, checkpoints, the private fold-0 store, the dry-run meta): only locally in
  `~/Data/Power_Grid/` (reached through the `data/*` symlinks). Not on GitHub; a disk failure would lose it.
* Session history and memory: `~/.claude/projects/-Users-albertisrael-Desktop-Own-Projects-Power-Grid/`.

# Handover: how to continue this project

This file is for someone who picks up the work without having been part of it. Read it once from top to
bottom before running anything. It was written on 2026-11-26.

## 1. Read these first, in this order

**Current task (2026-12-03): `docs/runbook_ai_v3_phase4.md`.** It covers the ai_v3 model labeller and the single
Phase 4 run, step by step.

1. `README.md`: what the project asks and how it is built.
2. `KICKOFF.md`: the full specification. It is never edited. If any other file disagrees with it, it wins.
3. `CLAUDE.md`: the working rules, condensed from `KICKOFF.md`. Claude Code loads it automatically.
4. `docs/RESUME.md`: the short handover of where the work stopped and the next actions, in order.
5. `docs/STATUS.md`: the detailed task log, with owners, decisions and blockers.
6. `docs/analysis_plan.md`: the pre-registered analyses. Section 13 lists every deviation.
7. `docs/assumptions.md` and `docs/data_sources.md`: every modelling assumption and every data source with
   its licence.

## 2. Where the work stands

* Phases 0 to 2 are done and reviewed. Phase 3 is done except for the author's labels.
* Phase 4 (detection, timelines, lead time, track comparison) is fully coded and tested on synthetic data,
  but it has not been run on real labels. Its single registered run waits for the author's labels of the 82
  fold-0 test sites.
* Phases 5 to 8 have not started. Phase 5 needs imagery quota that resets in December.
* The open decisions for the author are in `docs/morning_inputs.md` and `docs/decisions_pending.md`.

## 3. What you need

* macOS or Linux, [uv](https://docs.astral.sh/uv/), Python 3.12 (uv installs it).
* Your own free accounts. Never use or ask for the author's.
  * Copernicus Data Space Ecosystem, for Sentinel Hub (required for new imagery).
  * Google Earth Engine on the non-commercial Community tier (optional).
  * Planetary Computer needs no account.
* About 55 GB of free disk space if you take over the existing data folder.
* Only free tiers. The project uses no paid service, and it stops before any quota would be exceeded.

## 4. Set up

```sh
git clone https://github.com/albertisra/watching-the-build-out.git
cd watching-the-build-out
uv sync --frozen                     # pinned environment from uv.lock
cp .env.example .env                 # then fill in YOUR credentials in .env; never commit it
make setup-data                      # creates ~/Data/Power_Grid and the data/ symlinks
make test-all                        # full test suite; should pass before you change anything
make lint
```

If your shell exports `PYTHONPATH` (for example from a ROS installation), the Makefile clears it for
every stage so the pinned environment cannot import system packages. Data-dependent tests skip
with a reason on a fresh clone and run once the stage that produces their file has run.

## 5. Data: not on GitHub

Raw downloads, image chips and processed tables are kept outside the repository. `data/raw`, `data/chips`,
`data/processed` and `data/checkpoints` are symlinks to a data folder, by default `~/Data/Power_Grid/`.
Only `data/labels/` is part of the repository. Create the folder and the links:

```sh
mkdir -p ~/Data/Power_Grid/{raw,chips,processed,checkpoints}
for d in raw chips processed checkpoints; do ln -s ~/Data/Power_Grid/$d "data/$d"; done
```

There are two ways to fill it.

**A. Continue the current work (recommended).** Ask the author for a copy of the data folder. The labelling
queue, the spatial folds and the stored labels all refer to the registry export of 2026-11-16
(`docs/data_card_registry.md`) and to chips fetched under quotas that are now used up. A rebuild from a new
export produces a different queue, and the existing labels and folds then no longer match. Before the copy
is made, two things must be left out or checked:

* The Mecklenburg-Vorpommern orthophotos under `chips/dop/` (and `raw/dop/`) are licensed for internal use
  only. They must not be passed on.
* Every other source keeps its own licence (`docs/data_sources.md`, `NOTICE.md`). Check a source there before
  copying it.

**B. Start fresh.** Download the newest MaStR bulk export by hand into `data/raw/mastr/` (no script may fetch
it), then follow the stage table in `README.md` (`make registry`, `make pilot`, `make queue`, chips, features).
This creates a new queue and new folds, so all labelling starts again.

## 6. Rules that must not be broken

These are the rules from `CLAUDE.md` and `KICKOFF.md` that are easiest to break by accident.

* **No invented numbers.** Every number in a document comes from code in this repository and names its file.
* **Fold 0 is locked.** It is the test fold. Nothing is tuned on it. `make phase4` is the one registered run;
  its log `results/timeline/fold0_runs.csv` is append-only, and a recovery runs only with `--recover --reason`.
* **Section 13 of `docs/analysis_plan.md` is append-only.** Each new row is hashed into
  `results/timeline/analysis_plan_deviation_hashes.csv`, and a deviation is written down before its results
  are seen.
* **Registry dates are never model inputs.** They only measure lead time afterwards.
* **Labels stay blind.** Whoever labels must not open `docs/research/signatures.md`, `results/features/`,
  STATUS row 3.3e or the AI labels in `data/labels/labels.csv` before finishing.
* **The fold-0 labels belong to the author.** If you label anything, enter your own labeller ID in the app,
  never the author's or a model's. Labels from a second person change the design (the agreement checks
  measure one person's consistency), so log that as a Section 13 deviation first and agree it with the
  author.
* **Scope.** Only utility-scale commercial sites. Publish aggregates only (state, district, month). No per-site
  coordinates in `results/`, `figures/` or `docs/`. No security detail and no ranking of sites by grid
  importance. Nothing derived from the Mecklenburg-Vorpommern orthophotos is committed.
* **Secrets.** Credentials go only into `.env`. Code reads them at runtime and never prints them.
* **Quotas.** Stay inside the free tiers. Quota use is logged in `results/imagery/quota_log.csv`. Stop before
  any download above 50 GB.
* **Writing.** Text published under the author's name follows `KICKOFF.md` Section 8. One example: no dashes
  as punctuation.

## 7. Working with Claude Code

The project was built with Claude Code as an orchestrator that hands tasks to specialised subagents.

```sh
mkdir -p .claude/agents
cp docs/workflow/claude-agents/*.md .claude/agents/
claude
```

Then start with: "Read HANDOVER.md and docs/RESUME.md, then tell me where the project stands. Do not change
anything yet." `CLAUDE.md` loads on its own. The author's personal Claude memory is not in the repository;
every rule it held is in `CLAUDE.md` or in this file. Subagents keep no memory between sessions, so each
brief must name its input files, output files and acceptance criteria (`CLAUDE.md`, Orchestration).

## 8. Next steps

`docs/RESUME.md`, section "Next actions", lists them in order. In short:

1. The author labels the 82 fold-0 sites (`make label`, then http://127.0.0.1:8501).
2. `make relabel-agreement`, then `make model-author-agreement`.
3. Rehearsal with `uv run python -m bo.models.phase4 --rehearse`, which never touches fold 0. Then the one registered `make phase4`.
4. An independent red-team review of the outputs against the specification, written to
   `docs/reviews/phase-4.md`, and a Phase 4 report in the format given in `CLAUDE.md`.
5. Phase 5 after the December quota reset, then Phases 6 to 8.

## 9. Git

* Work on a branch and open a pull request against `main`. Do not push to `main` directly.
* The repository is public, so every push is a publication. Before pushing, check that the change holds no
  credential, no per-site coordinate, no absolute local path and nothing derived from the
  Mecklenburg-Vorpommern orthophotos. `docs/reviews/publication-audit.md` describes the checks.
* Never commit `.env` or anything under the data symlinks.
* Questions about decisions go to the author. Anything that needs the author's decision is recorded in
  `docs/decisions_pending.md`, not settled alone.

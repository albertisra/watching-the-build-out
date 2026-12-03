# Runbook: model labeller ai_v3, then the Phase 4 run

Written 2026-12-03 for the person who runs these steps on their own machine. Do the steps in order and
do not skip any. Read `HANDOVER.md` first, then Section 13 of `docs/analysis_plan.md`, the two entries of
2026-12-03. They are the binding rules for everything below. If anything here disagrees with them, they win.

## 0. Where things stand

* The author has labelled all 82 fold-0 test sites: pass 1 for all 82, pass 2 for the 71 with a usable,
  unrestricted orthophoto, plus 23 blind repeats. `make label-progress` shows this. The labels are final; never
  change `data/labels/labels.csv` by hand.
* The Phase 4 rehearsal on development folds stopped. The ai_v2 training labels hold 17 battery sites and 14
  dated battery starts, and the timeline needs 40. Fold 0 has not been touched:
  `results/timeline/fold0_runs.csv` holds rehearsal rows only.
* Pre-registered on 2026-12-03 (Section 13): a stronger model labeller `ai_v3` labels all 410 queue items, pass 1
  and pass 2, under the ai_v2 protocol with only the model changed. It then replaces ai_v2 unconditionally.
* A pilot of one batch ran on the author's machine (20 items, pass 1, all valid). It was not written to the label
  store and is discarded, so all of ai_v3 comes from one model on one machine. Start at batch 00.

## 1. Prerequisites

1. `git pull`, `uv sync --frozen`, `make setup-data`.
2. A copy of the author's data folder (`~/Data/Power_Grid/`). You need at least:
   * `processed/label_panels/` (the blind panels, 410 items, about 1.8 GB);
   * `processed/splits/`, `processed/labels/`, `processed/features/`, `processed/pilot/` and the chip stores
     Phase 4 reads.
   Leave out the Mecklenburg-Vorpommern orthophotos (`chips/dop/`, `raw/dop/`), which are restricted to internal
   use. No pass-2 panel exists for a Mecklenburg-Vorpommern item.
3. `make test-all` and `make lint` pass. `make label-progress` shows 82 of 82 and 71 of 71 and "phase 4 gate: ready".

## 2. Fix the model before the first label

* Section 13 (b) registers "the strongest available Claude model (Opus class)". Use one model for every batch
  and both passes, and write down its exact name and version.
* If you use any other model, first append a Section 13 row that names it, before any ai_v3 label exists. Then
  record its SHA-256 in `results/timeline/analysis_plan_deviation_hashes.csv` (see the rows there for the format).
  Section 13 is append-only: never edit an earlier row.

## 3. Isolate the labeller

The repository holds the author's fold-0 answers and the ai_v2 answers. The labeller must never see them.

* Copy `data/processed/label_panels/` to a separate folder outside the repository, called `<PANELS>` below.
* Give each labeller agent only that folder, its brief and its batch file, and the Read and Write tools only.
  No shell, no web, no repository access.
* The briefs and batch lists are in `docs/workflow/model_labeller_ai_v3/`. Replace `<PANELS>` in the brief
  with your folder path.
* Write answer files to a raw folder outside the repository, for example
  `data/processed/model_labeller_ai_v3_raw/answers_v3_batch_NN.json`, never into `data/labels/`.

## 4. Pass 1 (Sentinel only), all 21 batches

For each `batches/v2_batch_00.txt` to `v2_batch_20.txt`, start one labeller agent with:

> You are the model labeller `ai_v3`. Read the brief `BRIEF_P1.md`. Your batch file is `v2_batch_NN.txt`.
> Write your answers to `answers_v3_batch_NN.json`. Pass 1 only. Use only Read and Write, and read only what the
> brief allows. Never open anything under `pass2/`. Rewrite the whole answers file after each item.
> Return the brief's short report.

Batches can run in parallel. After each batch:

```sh
uv run python -m bo.labelling.model_labels write --labeller ai_v3 --file <answers_v3_batch_NN.json>
```

The writer validates every entry and refuses bad ones. Refused items are relabelled in the same batch file and
written again. Keep each agent's report: it must say that nothing outside the allowed files was read. If a
report says otherwise, the item gets the note `"registry info seen"` as the brief requires; record it in
`docs/STATUS.md`.

Finish pass 1 for all 410 items before any pass 2 starts.

## 5. Pass 2 (orthophoto)

For each batch, start one agent with `BRIEF_P2.md`. Its input is that batch's pass-1 answers file and its output
is `answers_v3_p2_batch_NN.json`. Items without `pass2/panel.json` are skipped. Then run the same `write` command
on the pass-2 file. Pass 2 needs the item's pass 1 already in the store.

## 6. Switch the code to ai_v3 (Section 13 (c))

* `src/bo/models/label_sources.py`: set `MODEL_LABELLER = "ai_v3"`, add `"ai_v2"` to
  `RETIRED_MODEL_LABELLERS`, and update `TRUTH_SOURCE_DEV`.
* `Makefile` (`model-author-agreement`) and `run_model_author` in `src/bo/labelling/relabel_agreement.py`:
  set the default model to `ai_v3`.
* `src/bo/models/phase4.py` module docstring: replace ai_v2 with ai_v3.
* Two items are registered but not yet built. Build each with tests before the rehearsal:
  * **(c) ai_v2 sensitivity.** Phase 4 reports one sensitivity with ai_v2 training labels. It must be fitted
    before the freeze and scored on fold 0 in the same single run, like the other sensitivities in
    `sensitivity_variants`.
  * **(e) Battery timelines not estimable.** If the ai_v3 development labels still hold fewer than 40 dated
    battery starts, `th.tune` must not crash ("no feature set gives a finite J"). It must record battery
    timelines as not estimable, in the style of `phase4_sensitivity_not_estimable.csv`, and the run continues
    for PV.
* `make test-all` and `make lint`.

## 7. Agreement, rehearsal, check

```sh
make label-progress            # gate ready; ai_v3 development labels complete
make relabel-agreement         # author self-consistency (23 pairs; 2 Sentinel-only)
make model-author-agreement    # ai_v3 against the author on fold 0 (82 pairs)
uv run python -m bo.models.phase4 --rehearse
```

* The rehearsal never touches fold 0. Repeat it until it completes. Each code fix gets a test and a STATUS row.
  A fix that changes an analysis gets a Section 13 row before the next attempt.
* Check the battery counts in the rehearsal outputs under `data/processed/models/rehearsal/`: dated
  development starts against the 40 required.
* Do not choose between ai_v2 and ai_v3 by their fold-0 agreement. The choice was fixed in advance.

## 8. The single registered run

```sh
make phase4
```

* This scores fold 0 once. It must not be repeated, rerun "to check", or run with changed settings afterwards.
* `results/timeline/fold0_runs.csv` is append-only. After a failure, follow Section 13 (2026-11-20, "Relabel
  minimum ..." (e)): the freeze is renamed, never deleted; recovery runs only with `--recover --reason`. If fold 0
  was already scored, the next run counts as a second evaluation and is reported as such.
* Do not look at fold-0 results before the run has completed and been logged.

## 9. Review and report

1. Independent review. Give the red-team reviewer only the outputs (`results/`, `figures/`) and the
   specification (`KICKOFF.md`, `docs/analysis_plan.md`), never the builder's reasoning. Write the findings to
   `docs/reviews/phase-4.md`.
2. Write the Phase 4 report in the format of `CLAUDE.md` ("Phase report format"). Every number names its results
   file. Detected and modelled quantities are labelled as such.
3. Stop and send the report to the author. Phase 5 starts only after the author approves.

## 10. Pushing

Every push is public. Before each push, check that it holds no credential, no absolute local path, no per-site
coordinate and nothing derived from the Mecklenburg-Vorpommern orthophotos (`docs/reviews/publication-audit.md`).
Raw labeller answer files stay in the data folder; only `data/labels/labels.csv` carries the written rows.

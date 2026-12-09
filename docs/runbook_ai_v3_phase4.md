# Runbook: model labeller ai_v3, then the Phase 4 run

Written 2026-12-03 for the person who runs these steps on their own machine. Do the steps in order and
do not skip any. Read `HANDOVER.md` first, then Section 13 of `docs/analysis_plan.md`, the two entries of
2026-12-03. They are the binding rules for everything below. If anything here disagrees with them, they win.

> **Update 2026-12-09: ai_v3 runs on the author's machine again.** The attempt on the collaborator's machine
> failed at the pilot batch: the model recorded on 2026-12-04 (GLM 5.3) has no image input in that machine's
> agent harness, so the labeller could not view `s2_true.png`, `s2_true_zoom.png`, `s1_vv.png` or `dop.png`
> and answered `unsure` for all 20 items of `v2_batch_00`. Nothing entered the label store (0 ai_v3 rows);
> the invalid attempt is kept under `data/processed/model_labeller_ai_v3_raw/invalid_attempt_2026-12-09/`
> and must never be ingested. Everything below now runs on the author's machine, with a vision-capable model
> recorded in a new Section 13 row before the first label (Section 2). The panels, batches and briefs are
> unchanged. The collaborator machine stays useful for everything that does not need vision (see
> `docs/STATUS.md` rows R.13 and following).
>
> **Same day, evening: self-contained labeller prompts.** For a labeller model that runs outside this
> repository or cannot read the brief files, `PROMPT_P1.md` and `PROMPT_P2.md` in
> `docs/workflow/model_labeller_ai_v3/` hold the whole task in one text: brief, answer format, judgement
> guidance, output path and report, with `<PANELS>` and `<RAW>` placeholders. They are the same protocol as
> `BRIEF_P1.md` and `BRIEF_P2.md`; a model with repository access may use either. The vision-capable model
> still needs the Section 13 row first, and one model still covers every batch and both passes.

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
* The code is ready (Section 6 below). Your part is: record the model, label, rehearse, run once, review, report.

## 1. Prerequisites

1. `git pull`, `uv sync --frozen`, `make setup-data`.
2. The data bundle from the author: `power_grid_processed_2026-12-03.tar` (1.8 GB) and its `.sha256` file.
   It is shared privately, never through GitHub, because it holds site coordinates and registry tables.
   ```sh
   shasum -a 256 -c power_grid_processed_2026-12-03.tar.sha256
   tar -xf power_grid_processed_2026-12-03.tar -C ~/Data/Power_Grid/    # gives ~/Data/Power_Grid/processed/
   ```
   The bundle holds the blind labelling panels (410 items), the splits, the queue, the feature tables, the
   registry site table and `labels/dop_usable_queue_round1.csv`. The image chips and the orthophotos are not
   included and are not needed: orthophoto usability is read from that table, computed on the author's machine.
   Nothing from Mecklenburg-Vorpommern orthophotos is in the bundle.
3. `make test-all` and `make lint` pass.
4. `make label-progress` shows 82 of 82 pass 1, 71 of 71 pass 2, and "phase 4 gate: not ready yet". That is
   expected: the code already names `ai_v3` as the model labeller, and no ai_v3 label exists yet.

## 2. Record the model before the first label

Any capable model may be used, provided that it is one model for every batch and both passes, and that it is
recorded before the first label. Section 13 (b) currently says "Opus class". Append this row to the end of
`docs/analysis_plan.md` (Section 13), filling in the brackets:

```
| <date> | 5, 9 | **Model of the labeller ai_v3 (amends (b) of the ai_v3 entry of 2026-12-03).** ai_v3 is run with <provider and exact model name and version>, for all 410 items, pass 1 and pass 2, on <machine or service>. Everything else in (b) is unchanged. Written before any ai_v3 label exists | the labelling runs on the collaborator's machine | no |
```

Then record the hash (Section 13 is append-only; never edit an earlier row):

```sh
h=$(shasum -a 256 docs/analysis_plan.md | cut -d' ' -f1)
echo "<date>,$h,\"Section 13 entry: model of the labeller ai_v3. Only Section 13 changed\"" >> results/timeline/analysis_plan_deviation_hashes.csv
```

Commit and push this before labelling starts, so the timestamp shows it came first.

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

## 6. Code: already prepared

Done on 2026-12-03; nothing to change. For reference:

* `MODEL_LABELLER = "ai_v3"` and ai_v2 retired (`src/bo/models/label_sources.py`); `make model-author-agreement`
  uses ai_v3.
* **(c) ai_v2 sensitivity** is built: `train_ai_v2` in `phase4.sensitivity_variants`, fitted before the freeze
  and scored once on fold 0 like the other sensitivities.
* **(e) not estimable** is built: if a timeline cannot be fitted even spatial-only, Phase 4 writes
  `phase4_timeline_not_estimable.csv` and continues.
* Three further bugs were fixed on 2026-12-03 after end-to-end dry rehearsals (STATUS L.9, L.10): predictions
  now cover every site of the fold table (the paired track comparison needs it), the timeline HMM no longer
  starts EM at zero transition probabilities (which had made every timeline, PV included, unfittable), and the
  S15 variant fits emission-only sequences with neutral dynamics (it had refused a battery sequence starting
  in a state that technology never shows in training).
* Runtime: once the timelines fit, the development tuning is long (hours on a laptop CPU). Start the rehearsal
  and the real run where they can run uninterrupted.
* The whole path, including `train_ai_v2`, ran end to end on a scratch copy of the store (ai_v2 rows copied as
  ai_v3) on the author's machine. It ended at the pre-registered leakage-audit stop (plan 3.5) on the stand-in
  fold, which is the guard working: see Section 8 for what to do if it fires in the real run.

After all ai_v3 labels are written, rerun the development-only sensitivities on the new labels:

```sh
make dev-sensitivities
```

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
* If the run ends with `LeakageAuditStop` (plan 3.5, "too good to be true", for example recall 1.0 in a size
  class), the outputs are quarantined. Do not rerun. Audit for leakage as plan 3.5 describes, write the
  finding to `docs/reviews/phase-4.md`, and report to the author before anything else.
* The stop rule needs n >= 10 targets in a set (Section 13, 2026-12-04). Perfect scores on fewer targets are
  listed in `phase4_meta.json` under `stop_rule_small_n`; report them as small-sample, they do not stop the run.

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

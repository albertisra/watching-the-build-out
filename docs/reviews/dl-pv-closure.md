# Closure audit: deep learning track and PV track (red team, 2026-12-13)

Scope: branch `backup/dl-pv-track-2026-12-12` at 250c0ff (working tree clean). Earlier reviews tracked to closure:
`dl-d5.md`, `dl-d8.md`, `pv-prereg.md`, `pv-leakage-audit.md`, `pv-dv1.md`, `pv-results.md`, `dl-writeup.md`,
`pv-final.md`, `d8r-fold0-code.md`, `d8r-fold0-results.md`. Artefacts: `src/bo/dl/`, `tests/`, `results/dl/`,
`figures/pv/`, `figures/manifest.csv`, `docs/paper/dl_writeup_draft.md` (847 lines), `docs/STATUS.md` R.39 to R.42,
`docs/RESUME.md` top block, `docs/analysis_plan.md` Sections 13, 16, 17, `docs/assumptions.md` Part 17b and A92.
Read only. No model trained, no stage run, fold 0 imagery not loaded. Reviewer checks were read-only one-liners; their
numbers are reviewer checks, not project results.

## Mechanical checks

* **Section 17 freeze.** `bo.dl.pv.check_freeze(require_manifest=True)` passes: Section 17 SHA-256 `4341e223c74b...`,
  frozen 2026-12-11T22:22:36Z, 11 frozen files plus manifest and floor verified.
* **Section 16 freeze and one-shot state.** `uv run python -m bo.dl.d8r_fold0 check`: `section16_hash_ok` True
  (`1df92ee3...`), `protocol_sha256_ok` True (pinned `6cebbcce...`), `model_freeze_exists` True, 4 D8r rows in the log,
  all blocking, `one_shot_ok` False. That is the expected state after the one shot: any further run is refused.
* **Fold 0 read once.** `results/dl/fold0_runs.csv` holds exactly one attempt, `d8r-3bd9da120f`: `started` 19:44:27Z,
  `freeze_written` 21:03:18Z, `fold0_scoring` 21:03:18Z, `completed` 21:03:26Z; no `refused`, `rehearsal` or `recovery`
  row. `d8r_fold0_predictions.csv` (16:03:25 local, UTC-5) and the four `results/dl/d8r_fold0_*` files (16:03:26) were
  written after `fold0_scoring`; `d8r_fold0_meta.json` `reeval` is null. `load_fold0` is called only from
  `d8r_fold0._run`; no other module in `src/bo/dl/` loads fold-0 arrays. The PV fold-0 sample
  (`data/processed/dl/pv_fold0_sample.parquet`) does not exist, so no PV fold-0 draw has happened.
* **Stop-rule record.** `data/processed/dl/d8r_fold0/stop_rule_status.json`: 28 checks, 12 active macro F1 checks, 16
  inert recall checks, all in 1 to 5 MW cells (n 5, 6, 6, 9); none fired.
* **Tests and lint.** `make test`: 1,050 passed, 3 skipped, 24 deselected, 4 xfailed, 13 warnings, exit 0 (204.8 s).
  `make lint`: ruff "All checks passed!".

## Number check (Section 2 of the brief)

More than 60 numbers in the draft were compared with the file in their HTML comment, at the right row, column, arm, population,
fraction and interval level. All match after rounding. Sample:

| Draft line | Value(s) | File, row/column | File value |
|---|---|---|---|
| 40 to 42 | 8,546.96 MW; 0.6533; 0.4721 | `registry_pipeline_by_size.csv` battery In Planung >=100 and 1-5 | 8546.96; 0.6533; 0.4721 (observed) |
| 54 to 55, 322 | +0.027 (-0.041 to 0.094) | `d8r_contrasts.csv` primary sc_minus_gbp 1.0 `*_975` | 0.02745 (-0.04147, 0.09423) |
| 323 | -0.017 (-0.069 to 0.033) | same, 0.25 | -0.01670 (-0.06875, 0.03317) |
| 325 | MCSE 0.0008 to 0.0013 | `mcse_*_975` of both cells | 0.00084, 0.00085, 0.00095, 0.00126 |
| 329 | run differences 0.0004 to 0.0585 | `macro_f1_diff_per_run` | 0.0277;0.0230;0.0585;0.0004;0.0276 |
| 334 to 339 | +0.082 (0.024 to 0.139); +0.054 (-0.010 to 0.116); +0.046 (-0.008 to 0.098) | `d8r_contrasts.csv` sc_minus_gbs, gbp_minus_gbs, all_development | match |
| 58 to 62, 370 to 371 | 65 sites, 27 blocks; -0.038 (-0.172 to 0.110); -0.124 (-0.207 to -0.016); "GB better" | `d8r_fold0_contrasts.csv` primary rows | 65; 27; -0.03785 (-0.17176, 0.11014); -0.12370 (-0.20719, -0.01612); GB better |
| 363 to 364 | 0.689 (0.603 to 0.770); 0.727 (0.609 to 0.822); 0.553 (0.491 to 0.610); 0.677 (0.591 to 0.733) | `d8r_fold0_summary.csv` primary | match |
| 374 to 376 | MCSE 0.0013 to 0.0017; upper 25 % bound -0.0164 to -0.0115 | `mcse_*_975`, `mc_hi_975_range` | 0.00135 to 0.00168; -0.0164;-0.0115 |
| 385 to 386 | 25 % difference below zero in 4 of 5 runs | `macro_f1_diff_per_run` 0.25 | -0.0847;-0.2722;-0.1062;-0.1710;0.0156 |
| 388 to 390 | F1 0.427, 0.470 vs 0.644, 0.680; PV 0.762 vs 0.707 | `d8r_fold0_summary.csv` 0.25 per class | 0.4274, 0.4704, 0.6439, 0.6804, 0.7620, 0.7065 |
| 399 to 405 | -0.020 (-0.133 to 0.106); -0.094 (-0.164 to -0.008); -0.036 (-0.140 to 0.077); -0.118 (-0.180 to -0.042) | secondary rows, `*_95` | match |
| 412 | highest single run 0.757 | gbp 0.25 primary `macro_f1_run_max` | 0.75675 |
| 417 to 418 | GBp 100 % recalled 1.0 of 6 PV 1 to 5 MW | `d8r_fold0_size_recall.csv` | recall 1.0, n 6 |
| 236 to 244, 269 to 273, 429 to 430 | D8 pool, clip, GB and sensor contrasts | `d8_contrasts.csv` | all match (e.g. S1-only -0.1197, 97.5 % 0.0011 to 0.1222) |
| 292 to 293, 439 to 455 | 256; 0.703; 0.602; 0.678; 0.437; 0.358; 0.366; 0.352; 0.455; 0.334; fold max 0.317 | `shortcut_probe.csv` | match |
| 120, 161, 164 | 118 months; 135,147 parameters; 3,765.75 MB | `d5_meta.json`, `d8_meta.json` | match |
| 111 to 114, 133 | 410; 28 battery, 29 to 31 PV, 24 negatives per fold; 82 sites in 27 blocks | `results/timeline/split_v1_summary.csv` | match (observed) |
| 469 to 471 | 34 / 33 dated; battery 5 / 4; PV 29 / 29 | `d9_meta.json`, `d9_feasibility.csv` | match (detected label counts) |
| 498 to 500 | 621 sites, 366 positives; 307 / 35 / 24 | `pv_dev_taskA_by_group.csv` positive_source | 307, 35, 24 |
| 564 to 569 | Task A table, 18 cells | `pv_dev_taskA_summary.csv`, `pv_dev_taskA_by_group.csv` | match (e.g. lr5 1 to 5 MW 0.496, 0.411 to 0.587) |
| 573 to 583 | 0.983/0.971/0.971; 0.963/0.983/0.932; -0.020 (-0.069 to 0.079); +0.031; +0.263 (0.108 to 0.410) | `pv_dev_taskA_summary.csv`, `pv_dev_taskA_contrasts.csv` | match |
| 591 to 593 | 0.121 (0.060 to 0.194); 0.025; 0.052 | `pv_dev_taskA_by_group.csv` neg_group | 0.1207 (0.0600, 0.1937); 0.0246; 0.0520 |
| 598 to 613 | 645/390 0.972; 913/454 0.948; 913/366 0.525, 0.467, 0.473; 0.805 vs 0.989; gap 0.184 (0.111 to 0.269) | `pv_dev_label_selection.csv` | match |
| 625 to 638 | FPR, FP/1,000 km2, precision, Brier, ECE | `pv_dev_taskA_extra.csv` | match (SC 507.4; lr5 Brier 0.0845) |
| 655 to 666 | MdAE 0 (0 to 1); 0.793 (0.667 to 0.926); 2.0 (0.85 to 3.28); 23 / 1 / 2 / 3; 2.0 and 0.621 | `pv_taskB_image.csv`, `pv_dev_taskB_timing_tails.csv` | match |
| 685 to 702, 708 to 712 | 3.6, 1.5 (98.75 %), 1.8 to 4.9, 0.42, 5.5, 3.6 (1.7 to 4.9), 3.2 (1.5 to 4.5); L_C 1.5 (1.2 to 3.5), 1.5 (0.8 to 3.1) | `pv_lead_diagnostics.csv` | match; `tail_not_identified` True only for pooled L_R |
| 676 to 681, 704 to 708, 726 | 143/80; 101/20/22; 158/83; 158 and 141 dropped; 2.8 (1.2 to 3.7); 2018: -21.1, n 11 | `pv_taskB_lead.csv` | match |
| 94 to 95, 706 | Holm p 0.004 | `pv_primary_readings.csv` | 0.003998 |
| 731 to 741 | 8 of 459 (0.017, 0.007 to 0.030); 4 of 58; 14 of 72 (0.194, 0.100 to 0.289); 3 / 2 / 9; 2 absent, 12 no label | `pv_dev_taskB_false_detections.csv` | match |

Quantity labels: every number above carries the right label in the draft (registry composition observed; model
scores, decoded months and label counts detected; FP per area and precision at scan prevalence modelled; leads as
detected month against observed registry date). No detected or modelled number is called observed. Forbidden numbers
22.07 and 42.48 do not appear.

## Closure table

| Review | ID | Status | Evidence |
|---|---|---|---|
| dl-d5 | D5-1 | closed | D8r built the registered GBp (`d8r_meta.json`); draft 261 to 265 labels D5/D8 GB as same-cache, untuned |
| dl-d5 | D5-2 | accepted as disclosed | D8r 5 runs; 3 or 1 seeds elsewhere stated, draft 179 to 181, 764 to 765; fold-0 retraining variance not in intervals, draft 384 to 385 |
| dl-d5 | D5-3 | closed | `src/bo/dl/shortcut.py`, `results/dl/shortcut_probe.csv`; draft 5.4 |
| dl-d5 | D5-4 | closed | `tests/test_dl_guards.py` (held-out perturbation, group bootstrap, pairing, `load_dev` fold-0 drop) |
| dl-d5 | D5-5 | partly open (minor, m1 below) | per-site rows moved to `data/processed/dl/`; `d5_cv_summary.csv`, `d5_cv_metrics.csv`, `d5_cv_by_stratum.csv`, `d5_cv_confusion.csv` still have no `quantity_type`, `population` or `interval_method` column (header lines) |
| dl-d5 | D5-6 | closed | `src/bo/dl/guards.py`; primary population reported (`shortcut_probe.csv`, draft 291 to 293) |
| dl-d5 | D5-7 | closed | `docs/assumptions.md` Part 17b (late registration stated, line 352 ff.) |
| dl-d5 | D5-8 | closed | `docs/dl_plan.md:20` cites the file and names the MW basis |
| dl-d5 | D5-9 | accepted as disclosed | DLA3 row; draft 800 to 801 |
| dl-d8 | M1 | closed in text; minor residue | draft 279 to 281, `dl_plan.md:81`; `d8_meta.json` `status` still reads "pre-registered in docs/analysis_plan.md Section 14" without the qualification (m2 below) |
| dl-d8 | M2 | closed | draft 282 to 287 (reviewer bounds labelled as such); D8r MCSE answers it |
| dl-d8 | M3 | accepted as disclosed; minor residue | draft 247 to 249, 288 to 289; `dl_plan.md:81`; no disclosure in `d8_meta.json` `design_notes` (m2) |
| dl-d8 | M4 | closed for `results/dl/`; see new finding M-1 | moved files absent from `results/dl/` and from git history (`git log --all` finds none) |
| dl-d8 | M5 | closed through D5 items | see D5 rows |
| dl-d8 | m1, m2, m3 | closed | `dl_plan.md:78, 81, 20` |
| dl-d8 | m4, m5, m6, m8 | closed (disclosed) | draft 254 to 257, 433 to 435, 247 to 252, 226 to 230 |
| dl-d8 | m7 | accepted as disclosed | draft 807 to 808, DLA8; D8r fold 0 used no pretrained arm, so the run was unaffected |
| dl-d8 | m9 | open (minor, m3) | `src/bo/dl/d8.py:144` still `info.get("train_config", tc)` |
| pv-prereg | B1, B2, M2 to M7, m1, m2, m4 to m6 | closed | response in `pv-prereg.md`; confirmed by `pv-results.md`, `pv-final.md`; freeze check passes |
| pv-prereg | M1 | closed except author task | 20-conflict DOP audit by the author not done (labelling task) |
| pv-prereg | M8 | accepted as disclosed | timing gate; optional 30-site author sample open; draft 776 to 778, 819 to 821 |
| pv-prereg | m3 | closed except author task | author check of roof and car-park negatives not done |
| pv-leakage-audit | I1, I2, I3 | closed (disclosed) | draft 528 to 538, 571 to 589, 779 to 784 |
| pv-leakage-audit | M1 | closed | sensitivities in `pv_dev_label_selection.csv` |
| pv-leakage-audit | M2 | open before PV fold 0 (minor, m4) | no SCL-by-category check and no partial-mask share table in `results/dl/` or `pv_dev.py` |
| pv-leakage-audit | M3 | open before PV fold 0 (minor, m4) | `load_parts` integrity re-check not added in any module; no Section 13 decision |
| pv-dv1 | M1, M2 | closed | DV-PV1b withdrew part (d), `analysis_plan.md:417` |
| pv-dv1 | M3, M4 | closed | DV-PV1b; `pv_dev_taskB_false_detections.csv`, `pv_dev_taskB_timing_tails.csv` |
| pv-dv1 | m1 | closed except item (4) | `tests/test_pv_dev.py` (Holm family, fold-0 refusal, no fold-0 entry points); no SHA-256 record of `pv_meta.json` was written (m5) |
| pv-dv1 | m2, m3, m5 | closed | DV-PV1b text |
| pv-dv1 | m4 | open (= audit M2, M3) | no decision in Section 13 |
| pv-dv1 | m6 | open (minor, m6) | D8r outcome note still after the PV end marker, `analysis_plan.md:890` to 896, ending "No deviation from the text above" |
| pv-results | B1, B2, M1 to M6, m1 to m4, F9 | closed | `pv-final.md` table; rechecked numbers above |
| pv-final | O1 | closed | `pv_lead_diag.py:65`, `tests/test_pv_lead_diag.py:111`, DV-PV1e (`analysis_plan.md:422`) |
| pv-final | O2 | closed in the plan; draft stale (major M-3) | DV-PV1f (`analysis_plan.md:423`) |
| pv-final | O3 | closed | `tests/test_pv_taskb_eval.py:39` |
| pv-final | O4 | closed | A92 (`assumptions.md:186`) |
| pv-final | O5 | closed in draft; open in note (minor, m7) | draft 102 to 105, 714 to 716, 790 to 792; `docs/research/pv_lead_diagnostics.md:54` still "Read L_R as ... a median of about 3 to 4 months" |
| pv-final | O6 | closed | draft 105, 716, 821 |
| dl-writeup | B1, M1 to M7, m1 to m4, m6 to m10 | closed | `pv-final.md` table; draft rechecked |
| dl-writeup | m5 | open (publication edit) | draft lines 1 to 2, working-header comment |
| d8r-fold0-code | I1, I2, I3 | closed | `d8r_fold0_contrasts.csv` 2.3(a) rows; Section 13 row `analysis_plan.md:425`; `protocol_sha256_ok` True |
| d8r-fold0-code | M1 to M5 | closed | meta design note (highest single run); `append_log` append mode `d8r_fold0.py:198-208`; `reeval` and fold-4 `load_fold0` test `tests/test_d8r_fold0.py:300`; `code_sha256` covers 12 modules; MCSE drop counts per repeat |
| d8r-fold0-results | I-R1 | closed | `STATUS.md:367`; draft 52 to 64, 378 to 383 |
| d8r-fold0-results | I-R2 | closed | draft 384 to 386 |
| d8r-fold0-results | M-R1 | open, and a new error introduced (major M-2) | draft 414 to 415; `analysis_plan.md:426` |
| d8r-fold0-results | M-R2 | closed in prose; minor residue (m8) | draft 370 |
| d8r-fold0-results | M-R3 | partly (minor, m9) | draft 761 to 763 |
| d8r-fold0-results | M-R4 | closed | draft 392 to 393, 416 to 418 (points with n, no ranking) |

## Blockers

None. No leakage path, no circular registry input, no second fold-0 read and nothing too good to be true was found.

## Major

### M-1 Site coordinates and site ids in a tracked results file on a pushed branch
Evidence: `results/imagery/quota_log.csv` lines 15627 to 15635: 9 rows of stage `dl_pool_site` whose `note` field is a
lon,lat pair at 5 decimals (example value removed from this review on 2026-12-13). These are the D7 pilot pool locations
(registry, OpenStreetMap and random land points) whose coordinates review dl-d8 M4 moved out of `results/dl/`. The
same file carries 151 distinct MaStR unit ids and OSM way ids in `dl_pool_ee_req` notes (for example line 15639). The
rows are absent on `main` (0 `dl_pool` rows) and were added by efdb95e, which is on `origin/backup/dl-pv-track-2026-12-12`.
The repository is the public portfolio repository, so the coordinates are already published on that branch. Random land
points are not public sites, and protocol 8 keeps coordinates under `data/processed/`.
Fix: replace the 9 coordinate notes with the pool site id or a neutral token (the quota fields stay), make
`src/bo/dl/pool.py:250` (`note=f"{lon:.5f},{lat:.5f}"`, the source of these rows) log no coordinates, and add a test that refuses a lon,lat pattern in
quota notes. Before any merge to `main`, ask the author whether to rewrite the backup branch history or delete and
re-push it. MaStR and OSM ids are public and may stay, but consider logging the batch only.

### M-2 The record of the inert stop rule is wrong in two places
Evidence: (a) Draft 414 to 415: the rule "needs at least 10 sites and no fold-0 size cell has that many". The
82-site stratum-truth population has a battery 5 to 20 MW cell with n = 10 (`d8r_fold0_size_recall.csv`). Review
d8r-fold0-results M-R1 asked for "every 1 to 5 MW cell has fewer than 10 sites (n 5 to 9)"; not done. (b) The new
Section 13 correction row, `docs/analysis_plan.md:426`, says of that 5 to 20 MW cell: "the code applied the rule to it
as an active check, and it did not fire." The code applies the recall rule only to 1 to 5 MW cells
(`d8r_fold0.py:533-537`); `stop_rule_status.json` lists 12 active macro F1 checks and 16 inert recall checks, all
1 to 5 MW, and no active recall check. The deviations log is the audit record and now states something the code did
not do.
Fix: add a dated Section 13 row correcting row 426: "the recall rule applies only to 1 to 5 MW cells; all 16 were
inert (n 5 to 9); the 5 to 20 MW cell with n = 10 is not a stop-rule cell; no result changes." In the draft write
"every 1 to 5 MW cell has fewer than 10 sites (n 5 to 9)".

### M-3 The write-up says the co-located PV matching rule is undecided
Evidence: draft 792 to 793 ("How co-located PV at battery sites is matched to a registry reference has not been
decided") and 828 to 829 ("A rule for matching PV at battery sites, fixed before fold 0, could move the L_C median").
DV-PV1f (`analysis_plan.md:423`, author decision 2026-12-12) fixed the rule: nearest registry ground PV unit within
300 m, otherwise excluded and counted. `docs/RESUME.md` lists it as done.
Fix: in 7, "The registry reference for PV at battery sites was fixed after the development leads were seen (DV-PV1f);
under it the one unmatched site leaves the cohort, which moves the L_C median from 2.8 to 1.5 months on the
development folds." Rewrite the 8 bullet to say the rule now applies to the PV fold-0 lead step.

## Minor

* **m1 D5 tables without labels (D5-5).** Add `quantity_type`, `population`, `interval_method` columns to the four
  `d5_cv_*` tables (rerun `bo.dl.train summarise`, which reproduced them byte for byte before).
* **m2 `d8_meta.json` still calls D8 "pre-registered" without the M1 and M3 qualifications.** Add both to `status`
  or `design_notes`.
* **m3 `check_reused` default (dl-d8 m9).** `src/bo/dl/d8.py:144`: make `train_config` mandatory; harmless now
  because every part carries it.
* **m4 Audit follow-ups before the PV fold-0 run (audit M2, M3; pv-dv1 m4).** Write a Section 13 decision: either an
  SCL-class and partial-mask table by negative category plus a `load_parts` integrity re-check in a new module, or a
  recorded rejection with reasons. Do it before the PV fold-0 go.
* **m5 No hash record of the PV stop outputs (pv-dv1 m1 item 4).** All 62 `results/dl/` files from before the fold-0
  run carry mtime 2026-12-12 13:28:58 (bulk copy), so file times no longer order events; the git commit efdb95e is now
  the only provenance. Record the SHA-256 of `pv_meta.json`, `pv_taskB_lead.csv` and `pv_primary_readings.csv` in a
  freeze file and cite efdb95e.
* **m6 D8r outcome note sits after the PV end marker (pv-dv1 m6).** `analysis_plan.md:890` to 896. Section 16 cannot
  be edited without breaking its hash; change "No deviation from the text above" to "No deviation from Section 16"
  and add a pointer row in Section 13. Draft 330 cites this note for "No stop rule fired"; cite `d8r_meta.json`.
* **m7 Research note wording (O5).** `docs/research/pv_lead_diagnostics.md:54`: add the bound framing ("median at
  least 3.6 months; not identified above 97 months").
* **m8 Decision column attribution.** Draft 370 puts "non-inferiority not shown (lower bound below -0.05)" in a
  column cited to `d8r_fold0_contrasts.csv`, whose `protocol_6_3_reading` reads "below the 0.05 margin". Cite the
  Section 16 rule for the wording or quote the file value and explain it.
* **m9 Scope of the fold-0 test (M-R3).** Draft 761 to 763: add "This run is the Section 16 D8r test, not a DL1 to DL5
  confirmatory test of the draft protocol."
* **m10 Stop rule not applied on fold 0.** Draft 412 to 413 reads 0.124 as "below the 0.25 stop". Section 16's
  |delta| >= 0.25 rule was not part of the fold-0 configuration (d8r-fold0-results check 5). Write "the Section 16
  development rule of 0.25 was not part of the fold-0 rules; the largest primary difference was 0.124".
* **m11 Stale tracking text.** `docs/dl_plan.md` has no row for the D8r fold-0 result, and its PV3 row still says
  "not yet frozen" (`dl_plan.md:105`). `docs/assumptions.md` DLA5 still says "not built yet". `STATUS.md` R.40 still
  reads "In progress ... waiting for ... fold-0 score"; R.41 says 1027 tests; R.42 says "results review and write-up
  update running". Update all four.
* **m12 Assumptions not in the register.** The DV-PV1e thresholds (0.05 tail mass, 0.2 n effective size) and the
  DV-PV1f 300 m reference rule are modelling assumptions with no row in `docs/assumptions.md` (CLAUDE.md rule 3). Add
  rows with value, source, range and sensitivity.
* **m13 Numbers from scripts outside the repository.** Draft 282 to 284 (reviewer bootstrap bounds), 434 (118
  Sentinel-1 months), 535 (AUC 0.944, 0.911 to 0.970) and 807 (2.16 km) come from review scratch scripts, labelled as
  reviewer or audit checks. Rule 1 asks for code in the repository. At least the 0.944 result, which carries the
  site-context caveat, should be produced by a module in `src/bo/dl/` and written to `results/dl/`.
* **m14 Publication path.** Draft lines 1 to 2 (working header) remain. `README.md` and `docs/index.html` do not
  mention the deep learning or PV track, so nothing on the public face points to it. The draft Sources list omits
  `pv-final.md`, `dl-writeup.md`, `d8r-fold0-code.md` and `d8r-fold0-results.md`.

## Scope, licences, secrets, writing

* No site id, coordinate, registry number or per-site row in `results/dl/` or `figures/pv/` (header scan and
  `git grep` for queue, MaStR, OSM and random-point ids and coordinate pairs); figures are aggregates
  (`figures/manifest.csv` lists inputs only from `results/dl/`). The single exception is M-1, outside `results/dl/`.
* No DOP values enter the deep learning code (`d9.py` uses pass-1 Sentinel labels only); Mecklenburg-Vorpommern
  restrictions are untouched.
* No credential pattern in the diff `main..HEAD` (148 files) or in `src/bo/dl/`; Earth Engine is initialised from the
  environment through `bo.imagery.eechips`.
* No security detail, criticality ranking or grid topology in the draft or figures.
* Writing rules: no em or en dash and no hyphen used as a dash in the draft; no causal or promotional wording found
  ("proves", "clearly", "significant", "robust" absent); motivation paragraph is a placeholder (line 22); limitations
  are stated in Section 7 and in each results section. Overclaiming check: the summary bullet on fold 0 (lines 57 to
  64) matches the safe wording of d8r-fold0-results; "With few labels the physics-feature gradient boosting is the
  better classifier on this test" follows the pre-registered "GB better" decision and is paired with the margin
  caveat at line 383.

## Verdict

**Conditional sign-off.** No blocking finding. Every blocker of the earlier reviews is closed, the Section 16 and 17
freezes verify, fold 0 was read once by the logged one-shot, and every sampled number reproduces from its file. Three
majors must be fixed before anything goes to `main`: M-1 (coordinates and ids in `results/imagery/quota_log.csv`,
already on the public backup branch; the author decides on history), M-2 (the false Section 13 correction row and the
inert-rule sentence) and M-3 (the stale "not decided" statements about the co-located PV rule). m4 must be closed
before any PV fold-0 run; the other minors can go with the publication edit.

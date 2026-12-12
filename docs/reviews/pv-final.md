# Re-review of the PV results and the deep learning write-up (red team, 2026-12-12)

Scope: closure of `docs/reviews/pv-results.md` (B1, B2, M1 to M6, m1 to m4, F9) and `docs/reviews/dl-writeup.md`
(B1, M1 to M7, m1 to m10). Artefacts: `docs/paper/dl_writeup_draft.md` (758 lines), `docs/analysis_plan.md`
Section 13 rows of 2026-12-12 (lines 417 to 421) and Section 17, `results/dl/pv_*`, `figures/pv/` (PNG of fig 3
and fig 4 viewed), `figures/pv/README.md`, `docs/research/pv_lead_diagnostics.md`, `src/bo/dl/pv_dev.py`,
`src/bo/dl/pv_lead_diag.py`, `tests/test_pv*.py`. Read only; nothing written except this file. No pipeline stage
run, fold 0 not loaded.

## Mechanical checks

* `uv run python -c "from bo.dl import pv; pv.check_freeze(require_manifest=True)"`: passes (exit 0). Section 17
  SHA-256 `4341e223...`, frozen 2026-12-11T22:22:36Z. All 481 added lines of `docs/analysis_plan.md` against HEAD sit
  after line 413; Section 17 is byte-identical to the frozen hash.
* `make test` and `make lint`: see "Test suite" at the end.

## Number recheck (Sections 1, 4, 6, 7 of the draft)

Every number in the changed sections was compared with its cited file, at the right row, column and level. All
match after rounding. Sample:

| Draft line | Value | File, row/column | File value |
|---|---|---|---|
| 85 to 86, 603 to 604 | at least 3.6; lower 98.75 % bound 1.5; 97 months | `pv_lead_diagnostics.csv` `reporting_bound_L_R` | 3.6129; 1.4756; 97 |
| 606 | 1.8 to 4.9 | pooled L_R `median_trunc_given_le_max_bound_lo/hi` | 1.8387; 4.9 |
| 608, 614 to 615 | 0.42; weight 0.42; effective n 5.5 | pooled L_R `mass_beyond...`, `trunc_w_top1`, `trunc_n_eff` | 0.4226; 0.4248; 5.452 |
| 617 to 620 | 3.6 (1.7 to 4.9); 3.2 (1.5 to 4.5) | `b2_excl_no_ground_pv_reference`, `b2_excl_untruncated` L_R | 3.613 (1.677, 4.9); 3.194 (1.533, 4.548) |
| 88 to 90, 622 to 630 | L_C 2.8 (1.2 to 3.7); 0.40 (0.33 to 0.49); 1.5 (1.2 to 3.5); 1.5 (0.8 to 3.1) | `pv_taskB_lead.csv` L_C primary; `b2_*` L_C rows | 2.786 (1.226, 3.742); 0.3991 (0.332, 0.494); 1.516 (1.161, 3.484); 1.516 (0.774, 3.133) |
| 592 to 597 | 143/80 blocks; 101, 20, 22; 158/83; 158 and 141 dropped | `pv_taskB_lead.csv` | match |
| 644 | 2018: -21.1, n 11 | `pv_taskB_lead.csv` L_C level 2018 | -21.097, 11 |
| 84 to 85, 602, 624 | Holm p 0.004 | `pv_primary_readings.csv` | 0.003998 (raw 0.001, both leads) |
| 578 to 581 | 23 / 1 / 2 / 3 of 29 | `pv_dev_taskB_timing_tails.csv` sc struct | 23 / 1 / 2 / `n_early_gt24` 3 |
| 653 to 659 | 14 of 72; 3 / 2 / 9; 2 absent, 12 no label | `pv_dev_taskB_false_detections.csv` rows 36, 40 to 45 | match |
| 514 to 530 | 0.972, 0.948, 0.525, 0.467, 0.473; 0.805, 0.989, gap 0.184 (0.111 to 0.269) | `pv_dev_label_selection.csv` | match |
| 541 to 562 | FPR, FP/1,000 km2, precision, Brier, ECE, excluded shares | `pv_dev_taskA_extra.csv` | match; FP/1,000 km2 recomputed as 0.05196 x 1,000 / 0.1024 = 507.4 |
| 133 to 134, 585 to 587 | kappa 0.079 (-0.008 to 0.162); 9 months; 0.178 | `results/labels/model_author_agreement.csv` | as cited in dl-writeup M6 and pv-results M1 |

No forbidden number (22.07, 42.48) and no "validated" in the draft. No em or en dash.

## Status of pv-results findings

| ID | Status | Evidence |
|---|---|---|
| B1 | Resolved for publication | (1) 22.07 and its q75 are never quoted; kept only in the frozen `pv_taskB_lead.csv`, which DV-PV1d (b) (`analysis_plan.md` 421) explains. (2) Draft 601 to 610 reports "median at least 3.6 months", conditional interval, not identified above 97. (3) 98.75 % bounds in `pv_lead_diagnostics.csv` (`*_adj`, level `pv.ADJ_LEVEL`, `pv_lead_diag.py` 164) and row `reporting_bound_L_R`. (5) DV-PV1d (b). (4) only partly: see O1. |
| B2 | Resolved for publication; open before fold 0 | Rows `b2_excl_no_ground_pv_reference` and `b2_excl_untruncated` for L_R and L_C with block intervals and drop counts (`n_dropped_no_ground_pv_reference` 1), logged in DV-PV1c post-review addition (line 419). Count lives in `pv_lead_diagnostics.csv`, not the frozen `pv_taskB_lead.csv`; acceptable. The fold-0 decision on referencing co-located PV is not yet in Section 13 (draft 704 to 705 says so): O2. |
| M1 | Resolved | Draft 79 to 83, 584 to 588, 638 to 639, 689 to 691, 729 to 731. |
| M2 | Resolved | `pv_dev_taskB_timing_tails.csv`; draft 577 to 581; fig 3 annotation and crosses. |
| M3 | Resolved | Breakdown written by code (rows 39 to 47); draft 653 to 660 uses the requested wording. |
| M4 | Resolved | `pv_dev_label_selection.csv`, `pv_dev_taskA_extra.csv`, tagged "computed late"; DV-PV1d (a). |
| M5 | Resolved | Section 13 line 420; draft 464 to 466. |
| M6 | Resolved | Draft 63 to 71, 487 to 505; no "works" claim. |
| m1 | Resolved | Draft 643 to 645. |
| m2 | Resolved | 42.48 not quoted. |
| m3 | Partly | `timing_gate` tested (`tests/test_pv.py` 557); no test of `evaluate_image_labels` (grep of `tests/` finds none). O3. |
| m4 | Not | `BASELINE_SEED_R = 0` unchanged (`pv_dev.py` 75), not stated anywhere. O4. |
| F9 | Resolved | Correction line in `docs/overnight_log.md` 137. |

## Status of dl-writeup findings

| ID | Status | Evidence |
|---|---|---|
| B1 | Resolved | All open fix items of pv-results B1 (3), (5) and B2 done (above). This file is the re-review. |
| M1 | Resolved | Summary 84 to 95 carries the bound, the 29 / 121 of 143 caveat, the context bias and the "neither shows" sentence; 6.6 repeats it (632 to 634). Wording issue: O5. |
| M2 | Resolved | Draft 77 to 78, 547 to 548, 701 to 702: "untested". |
| M3 | Resolved | Draft 69 to 71. |
| M4 | Resolved | Numbers cite `pv_dev_taskB_false_detections.csv`, which now holds them. |
| M5 | Resolved | Fig 4: L_C sensitivity row (1.52, 1.16 to 3.48), arrow to axis edge labelled "not identified above 97 months", "Timing checked against model labels (ai_v3) on 29 queue items only". Fig 3: tail count and without-tail crosses from `pv_dev_taskB_timing_tails.csv`. README rows 9 and 10 updated. |
| M6 | Resolved | Draft 129 to 135. |
| M7 | Resolved | (a), (b) DV-PV1d; (c) draft 186 to 187. |
| m1, m2, m3, m4, m6, m7, m8, m9, m10 | Resolved | Draft 217 to 218; 371; 451 to 452; 706 to 708; 270 to 272; 66; 595 to 597; 536 to 537; 286 to 287. |
| m5 | Partly | The working-header comment (lines 1 to 2) remains; it is a draft, remove at publication. |

## Open items (none blocking)

* **O1 (important, before any fold-0 lead run).** B1 (4) asked for an automatic flag with a fixed threshold. The new
  test `tests/test_pv_lead_diag.py` 40 asserts that the mass beyond the largest bound is computed (> 0.3) and that
  `tail_beyond_max_bound_flagged_identified` is True, i.e. it documents the failure of the identification flag but
  adds no rule that fires. Fix: in `pv_lead_diag`, add a column `tail_not_identified` = mass beyond the largest
  truncation bound > 0.05 or `trunc_n_eff` < 0.2 n (or other values fixed in a dated Section 13 row before fold 0),
  and a test that it fires on the case of line 40 and not on `truncated_sample` alone.
* **O2 (important, before fold 0).** Record in Section 13 how co-located PV at battery sites gets a registry
  reference, as B2 required, before any fold-0 lead run.
* **O3 (minor).** Add one test of `pv.evaluate_image_labels` (bracket inside, before, straddling, missing).
* **O4 (minor).** State in `docs/assumptions.md` that the logistic baselines use seed offset 0 (deterministic fit) or
  move to an unused offset.
* **O5 (minor, wording).** Draft 94, 633, 704 say both leads are "positive by construction for built parks". The
  registry also accepts registration of planned units before commissioning (the draft's own line 36 counts 753
  planned battery units), so a negative L_R is possible, and L_C is positive only if D is not late. Fix: "Because
  registration is due at the latest one month after commissioning and first structures precede commissioning,
  positive leads are expected for built parks." Same change in the research note line 55, which also gives "about 3
  to 4 months" without the bound framing.
* **O6 (minor).** Draft 731, "No external lead claim should precede this check", fits the draft only because the
  draft claims no lead beyond construction. Keep that sentence and the "Neither shows" sentence together in any
  shortened version (abstract, README, CV).

## "Under review" markers

Draft line 84 ("under review"), line 599 (bracketed note) and the clause "and the lead result has not yet passed
re-review" in line 704 can be removed. B1 and B2 are closed for the development write-up.

## Checks that came back clean

Scope: no site id, coordinate, operator or security detail in the PV results or figures. Circularity: registry
dates reach `pv_lead_diag` only through `pv.lead_frame` after `check_freeze`; baselines keep their allow-list.
Quantity labels correct in the changed sections. No secret patterns in the new PV code or notes.

## Test suite

`make test` rerun by the reviewer: exit 0; 1,025 passed, 3 skipped, 23 deselected, 4 xfailed, 13 warnings (187 s).
`make lint`: ruff "All checks passed!".

## Verdict

Sign-off for the development write-up (`docs/paper/dl_writeup_draft.md`) and the PV development results, including
the lead result as worded in draft Section 6.6. No blocking finding remains. O1 and O2 must be closed before any
fold-0 lead run; O3 to O6 are minor and can be done with the publication edit.

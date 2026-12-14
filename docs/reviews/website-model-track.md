# Review: the static site, model track rebuild (commit b86cb60)

Reviewer: red-team-reviewer, 2026-12-14. Scope: `docs/index.html`, `dl-track.html`, `progress.html`,
`screen-rule.html` (nav only), `styles.css`, the `figures/pv/` serving copies. Specification only:
KICKOFF.md 2.3, 3 (rules 5, 6, 12), 8, 9; CLAUDE.md; `docs/website-design.md`; `docs/website.md`;
`docs/reviews/publication-audit.md`; `docs/paper/dl_writeup_draft.md`; `docs/analysis_plan.md` 16
and 17; `docs/dl_plan.md`; `docs/reviews/d8r-fold0-results.md`.
Method: 86 number checks against the cited files, dash and hygiene scans over all four pages, serving-figure byte
comparison, git diff of `screen-rule.html` vs the parent commit. STATUS row
R.43 and the RESUME update of 2026-12-14 were not read; RESUME was read for state facts only.

## Verdict

**Approve with fixes.** No invented number; labels and scope clean. Four minor fixes, all
one-liners.

## Majors

None.

## Minors

1. **Quote fidelity (dl-track.html:50-52).** The blockquote drops "on physics features" from the registered question
   (`docs/dl_plan.md:12-14`). The draft shortens it the same way and the D8r text names the
   comparator, so the meaning survives; a quotation should match the registered wording or mark the compression.
2. **Stale date label (progress.html:47-49).** The phase table header says "State (2026-12-10)" and
   the comment "read on 2026-12-10", but the table holds the fold-0 one-shot (run 2026-12-12) and the
   PV runner wait; the index table is correctly dated 2026-12-14. Fix both.
3. **Fold 0 not fresh (dl-track.html:294-350).** The section never says fold 0 was already scored once
   by the Phase 4 physics run. The draft keeps that disclosure (`dl_writeup_draft.md:131-134`; review
   M-R3) and progress.html shows it; a site-only reader of "the one held-out test" can misread it.
   Add the draft's sentence.
4. **Observation, no action required.** dl-track.html:511-513 describes one unnamed battery site whose
   reference match failed; no id, coordinate or operator is given, so not an identification (rule 5),
   but it is the only near-per-site statement on the site.

## Checklist

1. Invented numbers: none. Every checked value matches its file (list below).
2. Quantity labels: correct. The scan projection is modelled on the page and in `pv_dev_taskA_extra.csv`;
   fold-0 truth observed; Phase 4 headlines detected; lead figures detected against observed.
3. Scope and safety: no site ids, coordinates, operator patterns, security detail or MV-derived
   content on the four pages; aggregates only.
4. Writing rules: zero dashes as punctuation on all four pages and styles.css; no filler; the fold-0
   wording matches the safe wording of `d8r-fold0-results.md:110-115` and draft 5.2c in every element
   (non-inferiority not shown at 100 %, GB better at 25 %, no pooled verdict, MCSE stability,
   inert-rule n 5 to 9, the 0.757/0.95 and M-R2 readings). "Supported" leads keep their caveats.
5. Stale or wrong statements: quota sentence correct (December 123.11 EECU-h summed from
   `quota_log.csv`, limit 125 per RESUME; 137 PV2 left per `pv2_fetch_summary.csv`; 172 sites, 27.64
   and 49.66 EECU-h modelled per `pv_fold0_requirements.csv`); runner and dry-run facts and phase
   states match RESUME and the fold-0 review. One stale label: minor 2.
6. Figure discipline: captions name results files and quantity tags; serving SVGs byte-identical to
   `figures/pv/*.svg`; `figures/manifest.csv` and `figures/pv/README.md` list the same inputs; fig1
   shows five arms (ARM_LAB in `bo/figures/pv.py`: sc, pt, gbt, lr5, vv_median) as captioned; every
   SVG carries the Copernicus, MaStR and OSM credits.
7. HTML hygiene: tags balanced on all four pages; alt text on every img; no script, javascript:
   hrefs, external resources, fonts or trackers (only two GitHub hyperlinks on About); schematic and
   diagrams authored SVG; screen-rule.html nav-only against the parent commit; no gradients.
8. Pre-registered questions: the three PV questions match Section 17.1 and draft 6.1 (hyphen aside);
   the main question loses two words (minor 1). Decision vocabulary matches the files (inconclusive,
   GB better, "below the 0.05 margin", "meaningful size").

## Checked numbers (all PASS)

Phase 4 (`phase4_metrics_strata.csv`, `phase4_paired_track_difference.csv`,
`phase4_timeline_errors_summary.csv`, `phase4_hard_negatives.csv`, `model_author_agreement.csv`,
`relabel_agreement.csv`, `data/labels/labels.csv`): recall 0.45/0.64 with precision 1.00; paired
+0.32 [0.17, 0.48]; battery timing 8 vs 98 months; fp 0 on every confuser class; kappa 0.079
[-0.008, 0.162]; PV-struct median 9 months on 5 sites, overlap 0; PV kappa 0.178 [0.054, 0.331];
23 blind pairs; 410/359 ai_v3 and 82/71 author rows.

D-series (`d8_contrasts.csv`, `d8_summary.csv`, `d6_label_efficiency.csv`, `d6b_probe.csv`,
`d8_review_mc_bounds.csv`, `shortcut_probe.csv`): pretraining -0.022 [-0.051, 0.003], +0.037
[-0.004, 0.078], -0.057 [-0.088, -0.025]; D6 +0.028/-0.031; probe 0.578/0.562/0.532; ablation
0.654/0.534 (-0.120)/0.646 (-0.008); D8 0.493/0.511 and 0.654/0.592 (+0.061 [0.001, 0.122]);
per-seed 0.086/0.084/0.014; MC bounds 0.0010-0.0066; shortcut 0.678 ref vs
0.437/0.358/0.366/0.352/0.455/0.334, best cue gap -0.223 [-0.291, -0.155].

D8r (`d8r_summary.csv`, `d8r_contrasts.csv`, `d8r_size_recall.csv`): 0.683/0.656 and 0.522/0.539;
+0.027 [-0.041, 0.094], -0.017 [-0.069, 0.033], both inconclusive; secondaries +0.082 [0.024,
0.139], +0.054 [-0.010, 0.116], +0.046 [-0.008, 0.098]; size recall 0.650 [0.521, 0.759] vs 0.679
[0.519, 0.833] on 28 sites; MCSE 0.0008-0.0013.

Fold 0: 0.689 [0.603, 0.770]/0.727 [0.609, 0.822]; 0.553 [0.491, 0.610]/0.677 [0.591, 0.733];
contrasts -0.038 [-0.172, 0.110] inconclusive and -0.124 [-0.207, -0.016] GB better; per-class
0.427/0.762/0.470 vs 0.644/0.707/0.680; secondaries -0.020, -0.094, -0.036, -0.118; MCSE 0.0013-0.0017; MC range
-0.0164 to -0.0115; highest run 0.757; 65 sites, 27 blocks, 24/20/21, 12 co-located; 28 checks,
0 fired, 16 inert; GBp 100 % recall 1.0 of 6 PV 1-5 MW sites
(`d8r_fold0_summary.csv`, `d8r_fold0_contrasts.csv`, `d8r_fold0_meta.json`,
`d8r_fold0_size_recall.csv`, `fold0_runs.csv`, attempt d8r-3bd9da120f).

PV (all values in the `results/dl/pv_*.csv` files the comments name, plus `registry_pipeline_by_size.csv`
and `data_card_registry.md:61`): 621/366/128 and stop AP >= 0.99; six Task A arms as tabled; by
source 0.983/0.971/0.971 and 0.963/0.983/0.932; contrasts -0.020 [-0.069, 0.079], +0.031 [-0.013,
0.142], +0.263 [0.108, 0.410]; AP 0.956; battery confuser 0.121 [0.060, 0.194]; scan FPR
0.052/0.057/0.059/0.029, 507/558/574/287 per 1,000 km2, precision 0.020 [0.015, 0.031] and the other three,
prevalence 0.0011, Brier/ECE 0.027 [0.018, 0.037] and 0.022 [0.015, 0.034], GBt 0.050/0.036, LR5 0.084/0.046,
shares 0.805/0.275/0.432/0.800; alternative truths 0.972/0.948/0.525, GBt 0.467, LR5 0.473, 0.989 vs 0.805,
gap 0.184 [0.111, 0.269]; step 1 median 0 [0, 1], 0.793
[0.667, 0.926] of 29, MAE 2.0 [0.85, 3.28], complete 2.0/0.621, tails 23/1/2/3, reading supported; L_C 2.786 [1.226, 3.742], p_le0 0.40 [0.33, 0.49], cohorts 143/80 and 158/83, 158 and 141 excluded, 2018 row -21.1 on 11 sites; L_R bound 3.61, lower 98.75 % bound 1.48, interval 1.84
to 4.90, not identified above 97, 141 truncated, sensitivity 1.516 [1.161, 3.484]; Holm p 0.004
both readings, Task A "not read (stop rule fired)"; probe 0.551 [0.493, 0.604], context 0.944
[0.911, 0.970]; 8 of 459 (0.017 [0.007, 0.030]), battery 4 of 58, 14 of 72 (0.194 [0.100, 0.289]),
3/2/9, labels 2 absent, 12 none; 753 units 13,082.3 MW, 26 sites 8,546.96 MW share 0.6533,
past-date share 0.4721.

Frame (`split_v1_summary.csv`, `d5_cv_by_stratum.csv`, `d5_meta.json`, `d8_meta.json`,
`d7b_pool_summary.csv`, `d6b_pool_check.csv`, `d9_feasibility*.csv`): 410/82/328; folds 1-4 in 109
blocks, 28 battery, 29-31 PV, 24 negatives, 44 hard and 52 random negatives; 118 months, 135,147
parameters, 3,765.75 MB; pool 300 (76/74/75/75), 225/236/239/226, guards passed; D9 gate 5+29
starts, 4+29 completions, fold 2 battery empty.
Scenarios (`pipeline_gap_rho.csv`, `pipeline_secondary_outcomes.csv`, `construction_stock_bands.csv`,
`results/scenarios/duration_summary.csv`, `results/timeline/duration_summary.csv`,
`h3_registry_lag.csv`): rho 0.033 [0.015, 0.459] and 0.027 [0.011, 0.363], adjusted [0.014, 0.898]/[0.010, 0.749], commitments 54,200/142,400, 33.9 GW and 0.053 [0.024, 0.733], gap 52,393 and
138,508 with file intervals, stock 1,807 and 3,892, uncorrected 1,113, stall 0.365-0.615, PV
completion 1.000/1.000/0.865/0.895, largest PV cell 4 sites, registry lag 12.5 and 3.5 days on 68
and 70 sites.

## Declined to judge

* Parquet-derived process counts on progress.html (41,180 rows, 167 sites, empty table): no
  parquet reader here; paths exist and are plausibly cited.
* Work-log claims sourced to STATUS rows R.13-R.29 and runbook sections (recompute, batch reports,
  "1116 tests", relabel corrections); layout and the 1440/800/380 px renders (static inspection
  only); licence wording resting on `docs/data_sources.md`. R.43 and the RESUME 2026-12-14 website
  update were off limits.

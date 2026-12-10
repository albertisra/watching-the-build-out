# Independent review, Phase 4 (fold-0 run)

Reviewer: red-team-reviewer. Date: 2026-12-10.
Scope: the single registered Phase 4 run (fold 0, scored once, attempt `70c61513b818`) and its
outputs under `results/models/`, `results/labels/` and `results/timeline/`, against `KICKOFF.md`
(2.3, 3.5, 6.0, 7) and `docs/analysis_plan.md` (v1.0 plus the Section 13 rows of 2026-11-19 to
2026-12-10). I did not read `docs/STATUS.md`, `docs/RESUME.md`, `docs/morning_inputs.md`, commit
messages, `src/` or `data/` (only `data/labels/README.md` for the label schema).

## Verdict

**Conditional sign-off.** The fold-0 run itself was executed and documented with unusual
discipline: exactly one `real` scoring sequence, freeze written before scoring, not-estimable
cells recorded rather than filled in, the precision floor, the stop rule with its n >= 10
amendment, the label-noise flag and the pass-1 sensitivity for H1 all applied as registered, and
no scope violation found. Phase 4 acceptance is **not** yet met as a whole: the lead-time
distribution (acceptance item 3) has not been estimated, the H2 primary cells lack their
registered intervals and decision, the pass-1 truth variant is missing for the timeline
comparison, and one audit hash cannot be reconciled. Sign-off of the phase requires N1, N2, N3
and N6 to be resolved; N4, N5 and N7 to N11 should be fixed in the reporting before the Phase 4
report to the author.

## Findings

**N1 (major) — Phase 4 acceptance item "the lead-time distribution is estimated" is unmet.**
No lead-time table exists anywhere in `results/models/` or `results/timeline/` from this run. The
only documentation of the sequencing is `results/models/phase4_sensitivity_register.csv` rows
34-35 ("H3, after the registry join"; "Phase 5"). The plan's own order of work (Section 9) puts
the registry join at step 6, after the fold-0 run (step 5), and the freeze that step 6 requires
now exists, so the data allows H3. Verified: absence of any H3 output; plan 9, 7.3. Not verified:
nothing (the absence is verifiable). Phase 4 must not be declared complete until the registry
join and the H3 estimation run.

**N2 (major) — H2 primary outcomes have no intervals and no H2 decision is reported.**
`results/models/phase4_timeline_errors_summary.csv` has no `lo`, `hi` or `level` columns at all.
Plan 7.2 makes MdAE and the share within 2 months the primary outcomes of 8 cells and Section 10
assigns them 99.375 % block-bootstrap intervals; plan 5 requires H2 decisions "written relative
to the floor". No supported / evidence-against / inconclusive verdict for H2 appears in any
output. The point estimates (share within 2 months 0.09 to 0.55, MdAE 7 to infinity, misses up to
0.79) leave no doubt that H2 fails, but the registered decision procedure is not auditable from
the outputs. Verified: header of `phase4_timeline_errors_summary.csv`; absence of any H2 decision
string in `results/models/phase4_*.csv`.

**N3 (major) — Pass-1 truth variant missing for the timeline comparison and the timing decision.**
The deviation log (2026-11-19, "Track B evidence that shares the DOP with the truth") requires
the paired Track B minus Track A difference and every decision-table rule to be also reported on
the pass-1 truth, and `phase4_sensitivity_register.csv` row 3 (13-381) lists pass-1 truth as
affecting "H1, H2". For H1 this is fully delivered (`fold0_all__pass1_truth` and
`fold0_open_dop__pass1_truth` sets everywhere). For H2 it is absent: `phase4_timeline_errors_summary.csv`
has no `pass1_truth` sensitivity, `phase4_timeline_paired.csv` has no pass-1 rows, and
`phase4_decision_table.csv` rows 4 and 8 (timing, battery and PV) have empty
`track_a_pass1_truth`, `track_b_pass1_truth`, `recommendation_pass1_truth` and empty
`robust_to_shared_dop`. The two timing recommendations ("Track A") therefore do not count as
robust to the shared DOP, and the registered pass-1 timing comparison that would test this was
not computed. Verified: column 15 of `phase4_timeline_errors_summary.csv` (sensitivity values:
bracket_midpoint, low_confidence_dropped, no_dop_emission, primary, s15, s16, s17, s3_*, split
by event inside H, train_high_confidence — no pass1); `phase4_timeline_paired.csv` (19 rows, all
pass-2 truth); decision table rows 4 and 8.

**N4 (major) — The weaker timeline guard is not marked in the affected tables.**
`phase4_timeline_config.csv` shows all four timeline models were fitted under plan 4.3 branch 3
("spatial only (plan 4.3 branch 3)"), none meeting the 40-start / 40-completion minimum: battery
A 3 starts and 2 completions from 4 development targets, battery B 5 and 2 from 6, PV A 25 and
19, PV B 47 and 37 (`met=False` in every row). Plan 4.3 rule 3 requires "every affected table"
to be marked as using the weaker guard. The mark exists only in `phase4_timeline_config.csv`;
`phase4_timeline_errors_summary.csv`, `phase4_timeline_paired.csv` and the decision-table timing
rows carry no such mark. A reader of the battery timing recommendation (decision table row 4,
evidence from n = 11 targets, model trained on 5 dated starts) is not warned. Verified:
`phase4_timeline_config.csv` rows 2-5; absence of a guard column in the affected tables.

**N5 (major) — The headline H1 recall is highly sensitive to the training-label source, and the
outputs disclose this only buried in a sensitivity table.** The primary detectors are trained on
ai_v3 development labels whose class agreement with the author on fold 0 is kappa 0.079 (share
identical 0.220, `results/labels/model_author_agreement.csv` row 2), far below the retired
ai_v2 (kappa 0.33, recorded in the Section 13 entry of 2026-12-03). The registered `train_ai_v2`
sensitivity (`phase4_sensitivity_h1.csv` rows 29 and 51) shows fold-0 PV recall rising from 0.333
to 0.722 (Track A, all sizes) and largest-class recall from 0.455 to 0.818 with precision 0.818.
The registered H1 decision stays "inconclusive" under both training sources, so no rule is
broken (the 2026-12-03 entry fixes the labeller unconditionally, before its agreement was seen).
But the decision table and any summary that quotes recall 0.33 / 0.64 without this sensitivity
would misstate the result's stability. Verified: the three files named above; arithmetic of the
sensitivity rows against `phase4_thresholds.csv` (ai_v2 arms tune on 79 and 96 development
positives against the primary's 27 and 66).

**N6 (major) — The fold audit's split hash matches neither split-register hash.**
`phase4_fold_audit.csv` column `split_content_sha256` = `b23d5c4291…` in every row.
`results/timeline/split_v1_summary.csv` records `content_sha256` = `0350d3886d…` and
`file_sha256` = `faaec0ba39…` for `blocks_v1.parquet`. No output documents what the audit hash
covers (item-level fold mapping versus cluster-level content, for example). Until explained, an
independent auditor cannot confirm from the outputs that the run scored the registered fold
assignment; this may be a benign normalisation difference, but the leakage-guard audit trail does
not close. Verified: both files, byte-level comparison of the three hashes. Not verified: which
normalisation each hash uses (would require reading `src/`, outside my scope).

**N7 (minor) — The decision table's battery rows use the wrong branch wording for a
not-estimable cell.** The battery detector is not estimable on either track
(`phase4_detector_not_estimable.csv` rows 2-3; the fold audit shows 0 to 3 development battery
positives per fold). The registered not-estimable branch for national monitoring reads
"inconclusive (no interval)", "never 'not supported'" (Section 13, 2026-11-19, "Decision-table
branches outside the registered rule"; the 2026-12-09 entry routes the decision table through
exactly these branches). `phase4_decision_table.csv` row 2 instead reads "neither track meets the
H1 rule", the wording for an evaluated negative, identical to the PV row 6 where estimates
exist. Row 3 (small sites, battery) reads "inconclusive (paired interval not estimable)",
which is the n < 10 branch, although the paired comparison is absent because the detector was
never fitted, not because of a small sample. The true reason is documented only in
`phase4_detector_not_estimable.csv`, not in the decision table row.

**N8 (minor) — Quantity-type mislabelling in the decision table's runtime and quota rows.**
`phase4_decision_table.csv` rows 10-17 carry `quantity_type` = "detected (model output scored
against author labels)" for wall-clock seconds, DOP flight counts and imagery quota, while
`phase4_runtime_quota.csv` labels the same numbers "observed (this run and the quota log)".
Rows 5 and 9 (capacity estimates, "pending Phase 5") are also labelled "detected". The analysis
tables themselves label correctly (detected for metrics, observed for label and flight counts,
modelled for `phase4_fp_per_1000km2.csv`); this is the one table where process quantities are
presented with the wrong type. Nothing detected or modelled is presented as observed anywhere I
checked.

**N9 (minor) — The run-gating relabel agreement table was built below the registered 30-pair
minimum, under an unresolved tension inside the deviation log.**
`results/labels/relabel_agreement.csv` has `n_blind_pairs` = 23 and `min_pairs` = 1 on every row.
The Section 13 entries of 2026-11-20 conflict: "Blind-relabel agreement: minimum and open
definitions" (a) and "Relabel minimum, single-run log, rehearsal and recovery" (a) set a 30-pair
minimum with a gate that refuses a lower minimum, while the later same-day "Model-assisted
labels" entry (d) says the author's self-relabel agreement is "reported with its n (no minimum,
wide intervals stated)". The implementation follows (d); the log never states the supersession.
The H2 noise-floor decision rests on 3 battery and 12 PV start pairs. The effect is
conservative (everything is flagged "limited by label noise"), but the log needs one clarifying
row. The model-versus-author table meets its own minimum (82 pairs, min_pairs 30).

**N10 (minor) — Registered H2 secondaries and one ignorability check are missing without a
deviation entry.** Absent from the outputs: the naive year-on-year NDVI threshold baseline
(plan 7.2; `phase4_timeline_errors_summary.csv` holds only `hmm` and `bocpd` methods), coverage of
the 90 % credible interval (plan 7.2), the error histograms `results/timeline/date_errors_*.csv`
(plan 7.2), the distinguishable-Cl share (plan 7.2) and `results/timeline/missingness_by_phase.csv`
(plan 6.3). No Section 13 row drops them. The primary H2 outcomes and the S3, S4, S5, S15, S16,
S17, M16 and train_high_confidence sensitivities are delivered.

**N11 (minor) — Recall-curve and minimum-detectable-size intervals sit at 95 % everywhere.**
`phase4_recall_curve_summary.csv` shows `level` = 0.95 on all rows, including the two reportable
H1 primary cells (rows 2 and 8, PV Track A on fold0_all and Track B on fold0_open_dop), where
plan Section 10's Bonferroni rule for primary outcomes implies 0.9875. The H1 decision itself is
unaffected because it rests on the largest-class intervals, which do carry 0.9875 in
`phase4_metrics_strata.csv` (rows 2-4 and 137-139). Separately, the fitted minimum detectable
sizes are wild extrapolations (1,238 MW and 870,026 m² on fold 0, 3.1e12 m² in one development
arm); the table honestly flags `mds_in_observed_range` = False and suppresses the value for
below-floor cells, but no summary may quote these numbers as detection limits.

**N12 (note) — Nine development-sensitivity arms never ran anywhere because their input feature
tables do not exist.** `devsens_status.csv` rows 7-19 report S6 (SCL blacklist, CLD 10/30/50),
S7 (keep bright months), S8 (two-month composites) and F1/F2/F4 (centre radius, valid share,
trailing window) as `input_missing`. This is the registered handling (2026-11-20 protocol), but
it leaves permanent holes in the plan Section 11 robustness claim for the cloud and
bright-month rules.

**N13 (note) — DOP coverage is reported for PV only.** `phase4_dop_coverage.csv` has `technology`
= pv in every row. The decision table (row 14) counts 263 DOP flights used as classifier inputs,
while the coverage table accounts for 260 (61 fold-0 plus 199 development PV flights); the
difference is presumably the battery DOP classifier's flights, which no coverage table breaks
out even though the battery Track B timeline uses the DOP emission (n = 11 targets).

**N14 (note) — Cumulative Planetary Computer use is 71.7 GB** (`phase4_decision_table.csv` row
17, `phase4_runtime_quota.csv` row 9), above the 50 GB single-download stop threshold of
CLAUDE.md rule 12. It appears to be cumulative streamed use across phases 2 to 4 and is logged
transparently; the approval trail lives outside the outputs and should be confirmed in the
phase report.

**N15 (note) — Internal queue IDs appear in run-log error text.**
`results/timeline/fold0_runs.csv` line 3 names `L1-0103` and `L1-0204` inside a rehearsal
LeakageError message. These are pseudonymous store keys, not site identities or coordinates;
acceptable, though a cleaner log would hash them.

## What I verified and it held

1. **Single scoring.** `fold0_runs.csv` holds exactly one `real` sequence (attempt
`70c61513b818`: started 01:15:07, freeze_written 03:48:39, fold0_scoring 03:48:39, completed
03:50:11). Rehearsals are labelled `rehearsal` and say "development fold standing in"; two
attempts were refused or failed on leakage guards, which is the guards working.
2. **Freeze integrity.** The run-log freeze hash `1ecb0f62…` equals `model_freeze.json`
`config_hash`, and the freeze timestamp equals the log's `freeze_written` time. The frozen
thetas match `phase4_thresholds.csv` (A: 0.1947146…, B: 0.3328363…).
3. **Label-store hash.** `relabel_agreement.csv` and `model_author_agreement.csv` both carry
`labels_sha256` = `4567fd23…`, the hash the real run logged.
4. **Counts.** Fold-audit fold-0 PV (81 targets, 36 positive, 45 negative) equals
`phase4_metrics.csv`; battery fold-0 positives (16) equal the timeline n; timeline exclusions
(1 registry-date-exposed PV target per track) explain 36 to 35 and 34 to 33; pass-2 usage
(70 + 285 = 355) matches `phase4_meta.json`.
5. **Arithmetic.** Paired recall difference 0.3235 equals the metric difference (0.6176 minus
0.2941); decision-table timing evidence equals `phase4_timeline_paired.csv` (battery S 4.82
[2.20, 8.00] n 11; PV S 1.24 [-0.17, 2.89] n 33); the noise floor (0.333 battery, 0.583 PV)
equals the relabel table; state DOP coverage sums to 73 / 61 / 50; runtime and quota rows match
`phase4_runtime_quota.csv`; the small-n stop-rule disclosures in `phase4_meta.json` match the
stratum rows (recall 1.0 on n = 7 in the 1-5 MW class, start MdAE 0 on n = 1).
6. **Registered rules applied.** Precision floor with cell-level lift test and signal-free
negatives (`phase4_precision_floor.csv`), `too_few_detections` cells written
`below_precision_floor` with no detection limit claimed (`phase4_recall_curve_summary.csv`
rows 18-19); 98.75 % on the two primary H1 cells, 95 % elsewhere; the DOP contradiction counted
from the author's pass-2 answer with the classifier at 0.3/0.5/0.7 as sensitivity
(`phase4_metrics_dop_contradiction.csv`, 0 contradictions at the primary source); paired
comparisons on common targets with one-sided targets counted (all zero here); hard negatives
kept in every pooled metric and reported per class (60 items: 16 in fold 0, 44 in development);
`fp_per_1000km2` labelled modelled with the 80 m primary cell and 40/160 m arms; the stop rule
fired only below n >= 10 and was disclosed, never applied as a stop.
7. **Scope.** No coordinates, no per-site identity, no security-relevant detail in any reviewed
output. Aggregates by state, size class, region, season and stratum only. Mecklenburg-Vorpommern
is absent everywhere, consistent with its registered exclusion.
8. **Honesty of results.** Nothing looks too good: precision 1.0 with recall 0.33 is a
conservative operating point on 45 negatives (a Poisson argument makes 0 false positives
unremarkable), H1 is inconclusive for PV and not estimable for battery, and H2 fails by a wide
margin with the failure reported rather than smoothed. The too-bad numbers (battery Track B start
MdAE 98 to 116 months) are consistent with the disclosed 2 to 5 dated training starts and the
author's own 0.33 within-1-month self-agreement.

## Acceptance criteria (KICKOFF Section 7, Phase 4)

1. Baseline detector results per track with spatial cross-validation on identical test sites,
   including recall-versus-size curves: **partially met.** PV complete on both tracks with the
   paired comparison; battery not estimable on both tracks, documented in
   `phase4_detector_not_estimable.csv` (see N7 for the decision-table wording).
2. Change-point and HMM timelines compared with the labels in both tracks: **met as point
   estimates** (8 primary cells plus S', BOCPD, the paired differences and the registered
   sensitivity variants); intervals and the H2 decision missing (N2, N4).
3. The lead-time distribution is estimated: **not met** (N1).
4. The track decision table is presented: **met**, with the registered branches and the
   pass-1 columns for H1; battery wording and timing robustness need repair (N3, N7).
5. The reviewer has signed off: **this review, conditional.**

# Review of deviation DV-PV1 (red team, 2026-12-12)

Scope: `docs/analysis_plan.md` Section 13 row dated 2026-12-12 (line 417) and the note at the end of the file
(lines 889 to 890); context Section 17 (frozen), `results/dl/pv_meta.json`, `docs/reviews/pv-leakage-audit.md`,
`src/bo/dl/pv.py`, `docs/overnight_log.md`. Read-only. Not read: `results/dl/pv_taskB_image.csv` (exists),
`pv_taskB_lead.csv`, `pv_primary_readings.csv` (do not exist at review time). No pipeline stage run.

Checks I ran myself:
* Section 17 SHA-256 recomputed with `bo.dl.pv.section_text`: `4341e223...9e48`, equal to the freeze record in
  `results/dl/pv_meta.json`; `verify_hashes` on all frozen files passes. The DV-PV1 note sits after the end marker,
  so the freeze is intact.
* Audit scratch scripts `a01` to `a12` contain no call to `read_registry_dates`, `prefix_pv_proba`,
  `decode_first_pv`, `monthly_mean` or registry date columns: the audit saw no Task B output and no registry date.
* `src/bo/dl/pv_dev.py` does not exist yet; the entry describes code not yet written.
* File times: `docs/analysis_plan.md` 10:53:12, `data/processed/dl/pv_taskb_detections.parquet` and
  `pv_parts/taskb_freeze.json` 10:53:44, `results/dl/pv_taskB_image.csv` 10:53:45 (`docs/overnight_log.md` lines
  130 to 131: "Task B decode and lead started"). Decode ran 32 s after the entry and before this review.
* AP lift on the development populations from the audit's rounded run means (`pv-leakage-audit.md` I1, shares from
  `pv_meta.json`, n 621, 366 positives, share 0.589): SC AP 0.992 gives lift 0.981; PT and GBt 0.991 give 0.978;
  SC AUC 0.988. PV1 rows only (307 of 385, share 0.797): SC AP 0.999 gives lift 0.995, GBt 0.997 gives 0.985.

## Overall judgement

The core of the entry is honest. It records the stop as fired, does not relabel it as passed, sets both Task A
confirmatory p-values to 1 and states which results were seen. Task A is correctly demoted. The Holm handling is
correct and conservative. Two parts are not yet defensible: the fold-0 stop (d) uses thresholds set with the
development values in view and leaves its populations undefined, and (c) carries Task B on unchanged although the
audit's finding I2 bears directly on how Task B dates PV. Task B decode also ran before any review of the entry.

## Findings

### M1 (major) Fold-0 stop (d): thresholds set just above the development values that fired
Evidence: line 417 (d). On the development pooled population the new rule gives AUC 0.988 < 0.995 and AP lift
0.981 < 0.99 for SC, 0.978 for PT and GBt (computed above). The old rule fired; the new one would not have. Both
thresholds sit within 0.01 of the observed values. The reason to move away from AP is sound (AP depends on the
positive share, audit I1 and M3). The numbers were still chosen after the values were known, and no reason
independent of the data is given for 0.995 or 0.99. This is a forking path on the integrity check of the one-shot
test.
Fix: in a new dated entry, written before any fold-0 data exists, (1) state that 0.995 and 0.99 were chosen after
the development AUC 0.988 and lift 0.98 were seen; (2) tie the trigger to something other than the point value, for
example fold-0 AUC above the development AUC of the same population by more than its 50 km block bootstrap upper
bound, or keep a fixed threshold but add a mandatory pre-specified audit on firing (the a02 to a12 checks of the
audit); (3) state what a fired stop on fold 0 does to the one-shot result. Proposed wording: audit, then report as
exploratory; never refit, never redraw.

### M2 (major) Fold-0 populations of rule (d) are undefined
Evidence: 17.5 defines a primary fold-0 population (author-labelled queue sites) and a secondary PV1 sample. Fold 0
has no pool rows (pool lists pass `bo.dl.d6b.pool_guard`), so "queue plus pool" reduces to queue. "The pooled
population" is not defined: it could mean queue plus the PV1 sample, or each population on its own. The answer
matters. A PV1-only population at a share of about 0.8 would give lift near 0.995 on the development numbers and
fire the stop. A queue-dominated one would not.
Fix: name each fold-0 population and the stop rule applied to it (queue; PV1 sample; their union, if one is formed),
with the expected positive share, before fold 0.

### M3 (major) Task B carried on unchanged despite audit I2 (pre-construction site context)
Evidence: audit I2: a GB on 2017-only features separates queue positives (nothing built in 2017) from confusers with
AUC 0.944 and from random land with 0.794. The transformer that produces the Task B prefix probabilities (17.4,
`prefix_pv_proba`) is the same SC model. If site context raises P(PV) before panels exist, D moves earlier or
becomes left-censored, and L_R and L_C are inflated in the direction H3 calls "supported". The timing gate checks
29 queue items only. Most of the lead population is PV1, whose timing is not validated (17.4). Entry (c) does not
mention this. Decode has already run (file times above), so no guard can now be added as pre-registered.
Fix: do not run `readings` yet. Add an exploratory check through a dated entry before the lead tables are read,
labelled post hoc: (1) decoded status on Task A negatives and on registry-planned sites (the false-detection rate
per site-month, from the frozen detections); (2) on the 29 step-1 items, the share with D earlier than a - 2. Print
the I2 caveat next to every lead reading in the readings table, the paper and the website.

### M4 (major) Process: the entry was executed before independent review
Evidence: `docs/overnight_log.md` line 130 and the file times above. Decode is frozen
(`pv.py` `decode` refuses a rerun), and lead may be running. Nothing in the entry depends on Task B results, so this
is not HARKing. It does mean that any review fix to Task B can only be added as post hoc.
Fix: record in Section 13 that decode ran at 10:53:44 before review, and say whether `pv_taskB_image.csv` has been
opened. Hold `readings` and any write-up until M1 to M3 are answered.

### m1 (minor) Unwritten, unfrozen code computes the confirmatory readings
Evidence: (c) gives the Holm readings to `bo.dl.pv_dev readings`. That module does not exist and is outside the
`check_freeze` hashes.
Fix: before `readings`, write `pv_dev.py` with tests that (1) the family holds four keys with both Task A p = 1;
(2) the code never imports `read_registry_dates` and does not touch fold 0 (`assert_dev_only`); (3) the output names
differ from the frozen `pv_taskA_summary.csv` and `pv_taskA_contrasts.csv`, so that the frozen `primary_readings`
can never produce a confirmatory Task A "works"; (4) `pv_meta.json` (the stop record) is not overwritten. Record its
SHA-256 in a freeze file before the readings run.

### m2 (minor) Holm wording
Evidence: (c) says the leads are "adjusted as pre-registered". Holm over {p_LR, p_LC, 1, 1} multiplies the smaller
lead p by 4 and the larger by 3 (`holm`, `pv.py` line 1081). That is at least as strict as the pre-registered
family with real Task A p-values, which would likely have been small and left multipliers of 2 and 1. Keeping the
family of four is correct. Shrinking it now would be liberal and post hoc.
Fix: reword as "the family of four is kept with both Task A p = 1, which is at least as conservative as the
pre-registered adjustment".

### m3 (minor) Headline Task A stratum chosen after the audit
Evidence: (b) makes 1 to 5 MW the headline stratum. The audit showed it to be the weakest (SC AUC 0.979, I1).
Choosing the weakest stratum flatters nothing, but it is a post-hoc choice.
Fix: state that it was chosen after the audit tables. Report all capacity classes. Add the audit's trivial baselines
(single VV median, AUC 0.926; five-feature logistic regression, AP 0.972; audit I3) as reference rows, so that the
transformer's figures are not read as a capability.

### m4 (minor) Audit follow-ups not carried into the entry
Evidence: audit M2 (SCL masking of bright look-alikes) and M3 (`load_parts` integrity re-checks) are listed as next
steps. DV-PV1 adopts neither and does not reject either.
Fix: decide on both before the fold-0 go. At least add the partial-mask share by category to the Task A tables.

### m5 (minor) Deferral (e) needs constraints fixed in its future entry
Evidence: (e) is deferred correctly (own entry, before any model sees the data, inside the free quota). Open points:
farmland 1 to 5 km from mapped parks can hold unmapped PV, which would put label noise in the negatives. New
development-block sites must enter the `dev_xy` set of `draw_fold0_sample` so that the 5 km separation of 17.5 still
holds. Scoring must use the out-of-fold model of each site's assigned fold.
Fix: fix these three points in the (e) entry.

### m6 (minor) D8r outcome note sits inside the PV section
Evidence: lines 881 to 887 report D8r (Section 16) after the PV end marker and end with "No deviation from the text
above". Read in place, that sentence seems to describe the PV track.
Fix: move the note to Section 16.

## Leakage and circularity
No registry date enters any step changed by DV-PV1. `REGISTRY_DATE_ALLOW` and the detection freeze are unchanged.
Fold 0 stays unloaded, and the fold-0 sample is not drawn. The open risks are m1 (new code) and m5 (new sites near
fold-0 candidates).

## Test suite
`uv run pytest -q` exit code 0 (2026-12-12; pass count not shown because the output tail held only deprecation warnings). `pv_dev` has no tests yet (m1).

## Verdict
No sign-off yet. There are no blocking findings: no leakage, no circular use of registry dates, and Task A demotion
and Holm are correct. Four major findings must be answered before `readings` and before any fold-0 go: M1, M2, M3
and M4.

# Screen rule for the Phase 5 stage-1 SCL pre-screen (draft for the author)

Draft of 2026-12-09, written on the collaborator machine. Status: **PROPOSAL, not pre-registered.** The team
decision of 2026-12-04 (staged option D, `docs/decisions_pending.md`) requires a screen rule designed and
pre-registered in `docs/analysis_plan.md` Section 13 before stage 1 runs. This note is that design draft.
Nothing here has been run: no scan, no calibration, no fetch. Every existing number cited names its file;
no number in this note is invented.

## 1. What the rule must do

Stage 1 reads the SCL layer only, nationally, over the 20 km candidate grid, 12 months
(`results/imagery/scan_benchmark_saarland_scl.md`: the SCL-only Saarland run cost 0.14 GB measured for
12 months, and the national projection is about 18.59 GB and 2.5 h, planning quantities in
`results/imagery/scan_design_options_planning.csv`, option `D_stage1_national`). The rule turns the SCL
time series of each cell into a flag: read this cell again in stage 2 with the four-band candidate rule
(A35), or do not. Its output is a **measured flagged fraction f of cells**. Stage 2 costs about
f x the four-band national read, projected 1,226.43 GB on the Saarland anchor
(`docs/research/scan_design_options.md`, option D), so f must come out below about 0.041 (Saarland anchor)
or 0.028 (Bremen anchor) to stay inside the 50 GB rule; both figures are planning quantities. The rule is
therefore a recall-first filter with a budget-checked false-positive rate: it may pass many empty cells,
and it may not miss construction events.

## 2. What SCL can and cannot see, and where its statistics live

SCL is the 20 m scene classification of Sentinel-2 L2A. The project already relies on classes 4
(vegetation), 5 (not vegetated) and 6 (water) as the clear-pixel rule A5, and classes 8 to 11 for clouds
and snow (`docs/research/sentinel2.md`; assumption A5). Construction at utility scale has a signature in
these classes alone: **clearing** turns vegetation (4) into not-vegetated (5) over an area of hectares to
tens of hectares, and the change persists for months to years. Finished PV fields are mostly dark and can
read as class 2 (dark area) or stay 5; containers and gravel read as 5 or 2. SCL has no built-up class, so
the rule must detect **change**, not state.

Where SCL statistics exist today, and what that means for calibration:

* The queue's Earth Engine chip stores (`data/chips/ee_r1`) keep **clear-pixel counts only** (SCL 4/5/6,
  the alternative rule, Cloud Score+; `docs/imagery_chip_store.md`). They do not keep per-pixel SCL
  classes, and the Earth Engine pipeline writes no scene logs, so the class-5 share of a queue area is
  **not stored anywhere yet**.
* Per-scene SCL class fractions exist only for the Planetary Computer pilot chips (`scene_logs/`), about
  ten sanity sites.
* The stage-1 scan itself reads the SCL layer from Planetary Computer through the COG overviews
  (`results/imagery/scan_benchmark_saarland_scl.md`), so a calibration read on the **same platform and
  resolution** is the methodologically matched choice: a one-off SCL-only read of the 410 queue areas at
  20 m, two growing seasons (24 months), projected at 4.72 to 9.44 GB and 0.6 to 1.3 hours from the
  measured anchor (planning, arithmetic in `docs/research/scan_screen_decision.md` section 3), 9 to 19
  percent of the 50 GB rule, planned through the counting proxy and logged in
  `results/imagery/quota_log.csv`. No labels are needed for that fetch; it is label-free observation. The
  fetch waits for the author's go (quota rule).

Honest limits:

* Seasonal agriculture is the main confuser, and it is large: a crop-rotation change (grassland to maize,
  a new plantation) produces the same year-over-year vegetation loss as a construction site, at the same
  area scale. The screen will flag agricultural conversions; the flagged fraction f therefore measures
  land-cover conversion in general, and the theta trade-off (construction recall against agricultural
  false positives) is an empirical quantity the calibration must measure, not assume.
* Winter snow (class 11) and cloud (8 to 10) mask months; the benchmark's scene filter (cloud cover below
  60 percent from STAC) keeps some, not all.
* A 20 m pixel cannot resolve a 1 MW battery site (R2, `docs/research/signatures.md` section 7); the
  screen inherits this and finds large ground works, not small containers. Small sites enter only through
  their clearing footprint, which for batteries is often the access road and pad, not the containers.
* SCL itself is a model output of ESA, with its own errors (V11, `docs/research/sentinel2.md`); the A5
  experience (SCL 4/5/6 agreed with Cloud Score+ on 6 battery sites, `results/features/scl_did_summary.csv`)
  covers clear-pixel masking, not change detection, and does not transfer automatically.

## 3. Proposed rule (one primary, one sensitivity)

A 20 km cell spans 1,000 x 1,000 SCL pixels; a 10 ha site covers about 250 of them, so a cell-level
not-vegetated fraction can never see a single site. The score therefore works on **blocks** inside the
cell: sub-windows whose size is a design parameter (proposal: 100 m, 5 x 5 SCL pixels; sensitivity 200 m),
aggregated from the same stage-1 reads at no extra byte cost.

1. **Base statistics.** For each cell, block and month: p5 = share of valid pixels classed 5;
   p2 = share classed 2; n_valid = valid-pixel count, with the A5 count (SCL 4/5/6) reported alongside.
   The valid set is a decision point with a recommendation in `docs/research/scan_screen_decision.md`
   row (c): the A29 blacklist (SCL 2, 4, 5, 6, 7 valid), because a 4/5/6-only valid set makes p2
   identically zero and hides class 2, which is where a finished PV field may read (V5c not proven
   safe). Months with n_valid below a floor are missing, never interpolated (method guard).
2. **Change score.** Growing season April to September only (snow and harvest confusion concentrate
   outside it; the year-over-year score needs both seasons inside the stage-1 read window, see
   `docs/research/scan_screen_decision.md` section 2.2 for the month-set options). The score of a block
   in year Y is the median over the season's months of
   (p5_month - p5_season_median(Y-1)), the year-over-year not-vegetated gain, requiring at least 3 valid
   months in both seasons; otherwise the block-year is missing.
3. **Flag.** A cell is flagged when any block-year score in the scan window exceeds a threshold
   theta_screen. **theta_screen is not set in this draft**; section 4 says how it is chosen.
4. **Sensitivity rule S-scr-1.** The same flag with p2 + p5 (dark plus bare), to catch finished PV fields
   that read as class 2; computed from the same reads, reported next to the primary.

The primary is deliberately simple: one interpretable statistic, one threshold, one sensitivity. Anything
more fitted would need calibration data that does not exist yet (sections 2 and 4).

## 4. Calibration and the choice of theta_screen

Calibration inputs: the labelled construction events of the queue areas (development folds only; the ai_v3
labels carry the dated events) and the per-area SCL statistics of section 2's platform-matched fetch.

Proposed procedure, after the author agrees to the calibration fetch and the ai_v3 labels exist:

1. Compute the block-level score for every sub-window of each of the 328 **development** areas. Fold 0
   stays untouched: the screen rule is a Phase 5 component and the fold-0 author labels remain the Phase 4
   evaluation truth, but calibrating a later component on the evaluation fold would still spend it; the
   development folds are enough (they hold the labelled clear and struct months of the ai_v3 labels).
2. Choose theta_screen as the smallest value whose block-level recall of labelled construction years is at
   least 0.9 on the development positives, then report the flagged share on the development negatives and
   the agricultural false positives among them.
3. Bound-check f: scale the development flagged share to the national grid and compare with the budget
   line (about 0.041 Saarland anchor, planning); if it exceeds the line, raise theta_screen and report
   the recall loss; the author decides the trade-off before the national run.
4. Pre-register theta_screen, the recall, the development flagged fraction and the rule text in Section 13
   before stage 1 runs; the national f is then a **measurement** that decides stage 2 (team decision of
   2026-12-04).

## 5. What this draft does not decide (author decisions)

1. theta_screen and the recall floor (0.9 is a proposal).
2. The block size (100 m is a proposal; 200 m the sensitivity).
3. The growing-season window (April to September is a proposal; harvest of winter wheat ends in July and
   maize in October, both inside or at the edge of the window, and the year-over-year comparison largely
   cancels the seasonal cycle, but the window is still a choice).
4. Whether the n_valid floor is the A5 count or the Cloud Score+ count (both exist in the stores).
5. The calibration fetch: a one-off SCL-only Planetary Computer read of the 410 queue areas at 20 m, two
   growing seasons, order 1 to 3 GB (section 2). It needs the author's go under the quota rule.
6. Whether stage 2 also reads the flagged cells' orthophotos where states are open (Track B, option C of
   the design menu names the state pilots; this draft leaves Track B out of stage 2).

## 6. Sources of every existing number quoted

* Stage-1 measured cost and setup: `results/imagery/scan_benchmark_saarland_scl.md`.
* National planning quantities and the f budget lines: `results/imagery/scan_design_options_planning.csv`,
  `docs/research/scan_design_options.md` (option D).
* SCL classes and known issues: `docs/research/sentinel2.md` (facts and V11), assumption A5 in
  `docs/assumptions.md`.
* A5 agreement check: `results/features/scl_did_summary.csv`.
* Pixel-size limit for small batteries: R2, `docs/research/signatures.md`.
* Team decision on the staged design: `docs/decisions_pending.md`, 2026-12-04.

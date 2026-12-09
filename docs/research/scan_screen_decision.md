# Screen rule decision material: Phase 5 stage-1 SCL pre-screen

Status: decision menu for the author   Date: 2026-12-09   Author: imagery analyst (subagent)
Builds on: `docs/research/scan_screen_rule.md` (design draft of 2026-12-09), `docs/research/scan_design_options.md`
(Phase 5 design menu), `docs/decisions_pending.md` (team decision of 2026-12-04).

Nothing has been run for this note: no scan, no calibration, no fetch. Every number below is **measured**
(named file), **planning** (linear scaling of a measured anchor, arithmetic shown) or **derived** (arithmetic
from named files shown). No file under `results/features`, `data/labels` or `data/processed/label_panels` was
read; where the draft quotes `results/features/scl_did_summary.csv`, this note cites the draft's report of it.

## 1. What is being decided and why

The team decided on 2026-12-04 (`docs/decisions_pending.md`) that Phase 5 discovery runs as staged option D:
stage 1 is a national SCL-only pre-screen over the 20 km candidate grid on Planetary Computer, projected
18.59 GB and 2.5 h, inside the 50 GB rule (planning, `results/imagery/scan_design_options_planning.csv`,
option `D_stage1_national`, SCL anchor `results/imagery/scan_benchmark_saarland_scl.md`), and stage 2, the
four-band read of the flagged cells, is decided only after a **measured** flagged fraction f exists. That
decision requires a screen rule designed and pre-registered in `docs/analysis_plan.md` Section 13 before
stage 1 runs. The draft (`docs/research/scan_screen_rule.md`) proposes a rule and lists six open decisions
(its section 5). This note is the decision material for those six: options, the draft's proposal, a
recommendation with grounds, and the cost or requirement. The author's choices fill the brackets of the
Section 13 template in section 4.

## 2. Decision table

| # | Decision | Options | Draft proposal | Recommendation and grounds | Cost or requirement |
|---|---|---|---|---|---|
| a | Block size | 50 / 100 / 200 m | 100 m primary, 200 m sensitivity (`docs/research/scan_screen_rule.md` section 3) | **100 m primary, 200 m pre-registered sensitivity; reject 50 m.** Only multiples of the 20 m SCL pixel tile the grid (SCL native 20 m, `docs/research/sentinel2.md` fact 16); 50 m is 2.5 pixels per side. A 100 m block (25 SCL pixels, 1 ha) is close to the smallest in-scope solar footprint (1 MWp at 0.88 ha/MW for 2024, `docs/research/site_footprints.md` fact 14; derived central area 8,800 m2), so a full conversion moves one block's p5 by up to about 0.88, while 200 m dilutes the same site to about 0.22 (arithmetic in section 2.1). Smaller blocks also mean more of them (40,000 against 10,000 per 20 km cell, derived), so more chances that noise crosses theta; the calibration measures that trade | No extra bytes (blocks aggregate the same stage-1 reads, draft section 3). New aggregation code: the SCL-only variant of `src/bo/imagery/scan.py` computes the per-scene clear mask but writes no per-month statistics (it skips the candidate rule) |
| b | Growing-season window | April to September; March to October; full year | April to September (draft section 3) | **Keep April to September.** It is the repo's own summer half (summer April to September, winter October to March, `docs/research/signatures.md`), it keeps the snow months out (SCL class 11, snow dilation +20 m, and snow-scene cloud misclassification, `docs/research/sentinel2.md` facts and weaknesses), and the score is year-over-year inside the season, which is the registered seasonality removal (A8, `docs/assumptions.md`). March to October would add a repo winter month and the maize month; the full year adds the bare-field months (after harvest and in winter the field is already bare, `docs/research/signatures.md`) and snow-invalidated months. Harvest exposure inside the window stays a confuser the calibration must measure; the draft's crop calendar (winter wheat July, maize October, its section 5) carries no citation and stays a verify item | The year-over-year score needs two seasons in the stage-1 read window; the 18.59 GB projection is for 12 months, so the author picks the month set (arithmetic in section 2.2, bracket in section 4) |
| c | Valid set and valid-pixel floor source | A5 count (SCL 4, 5, 6); A29 blacklist (SCL 2, 4, 5, 6, 7 valid); Cloud Score+ count | Open (draft section 5 item 4). The draft's base statistics define valid as SCL 4/5/6 and also define p2, the share classed 2: under that valid set p2 is identically zero, so the draft's own sensitivity S-scr-1 (p2 + p5) is not computable as written | **Valid = the A29 blacklist (SCL 2, 4, 5, 6, 7 valid; 0, 1, 3, 8, 9, 10, 11 invalid), computed from the stage-1 reads; report the A5 count alongside; Cloud Score+ only as a calibration cross-check.** `docs/research/sentinel2.md` "What this means for our method" item 1 says do not whitelist 4/5/6 and keep 2 and 7 candidate-valid, and V5c is NOT PROVEN SAFE: a finished PV field may read as class 2 or 7, and a 4/5/6-only mask would hide exactly the target. The national stage 1 reads Planetary Computer SCL, while Cloud Score+ is documented only on Earth Engine at 10 m (`docs/research/sentinel2.md` fact 21), so it cannot floor a national run; platform mixing is refused by the store (`docs/imagery_chip_store.md`, review finding I2). The draft reports A5 agreement with Cloud Score+ on 6 battery sites (its section 2, citing `results/features/scl_did_summary.csv`, not read here), but that covers clear-pixel masking, not change | No extra bytes: every SCL-based count comes from the same reads. The n_valid floor value stays a bracket, and so does the monthly aggregation of the categorical SCL across a month's scenes (section 4) |
| d | theta_screen selection rule | Recall floor 0.9 (draft) or another floor; development positives only (draft) or added precision criterion | Smallest theta with block-level recall of labelled construction years at least 0.9 on the 328 development areas, fold 0 untouched, then a budget bound-check (draft section 4) | **Accept, with three additions.** (i) A binomial interval on the recall and on the flagged share (intervals everywhere, method guard). (ii) An explicit bracket-to-year rule: a block-year counts positive when the labelled event's earliest/latest bracket overlaps the year (the label schema masks bracket months and never imputes them, `docs/analysis_plan.md` Section 13, 2026-11-19). (iii) The bound-check escalates to the author: the draft quotes the stage-2 window alone, f below about 0.041 (Saarland anchor) or 0.028 (Bremen anchor), planning; both stages inside one 50 GB window give 50 - 18.59 = 31.41 GB, so f below about 0.026 or 0.018 (same arithmetic). Recall-first is right for a screen: a missed cell is never read again in stage 2 | Needs data that does not exist yet: ai_v3 development labels with dated construction events (none existed at the Section 13 entry of 2026-12-04), the calibration statistics (row e), and new scoring code. No bytes of its own |
| e | Calibration fetch | Run as specified; calibrate on existing EE counts only; no calibration | One-off SCL-only Planetary Computer read of the 410 queue areas at 20 m, two growing seasons, waits for the author's go (draft sections 2 and 5) | **Go, after the author's approval.** It is the platform-matched choice (stage 1 reads PC SCL through the COG overviews; the EE chip stores keep clear-pixel counts only, no per-pixel SCL classes, draft section 2; the PC pilot scene_logs cover about ten sanity sites, `docs/imagery_chip_store.md`). It is label-free, inside the byte cap at about 4.7 to 9.4 GB, 9 to 19 percent of the 50 GB rule (planning, section 3), touches no Sentinel Hub or openEO quota (PC anonymous, both benchmark files), and December Sentinel Hub quota stays untouched (`docs/decisions_pending.md` item 8). Without it theta_screen cannot be set from data at all | New small-window read code and a quota log row (stage name bracket, counting proxy net_bytes_gdal, `results/imagery/quota_log.csv` conventions). Section 3 has the cost |
| f | Track B in stage 2 | Keep Track B out; read open-DOP orthophotos of flagged cells in stage 2 | Out (draft section 5 item 6) | **Keep it out**, as the team framed stage 2 on 2026-12-04 (the four-band read of flagged cells; pilot states may complement the staged start as option C, `docs/decisions_pending.md`) | The alternative opens a separate access stream with its own licence rules, costed nowhere in the menu (`docs/research/scan_design_options.md`, option B limits) |

### 2.1 Block arithmetic behind row (a)

One SCL pixel at 20 m is 400 m2 (`docs/research/scan_design_options.md`; `docs/research/sentinel2.md`
fact 16). Block areas (derived): 50 m = 2,500 m2 = 2.5 x 2.5 pixels, does not tile; 100 m = 10,000 m2 =
5 x 5 = 25 pixels; 200 m = 40,000 m2 = 100 pixels. A 20 km cell spans 1,000 x 1,000 SCL pixels (draft
section 3) and holds 40,000 blocks of 100 m, 10,000 of 200 m or 160,000 of 50 m (derived). Ceilings
(derived from the derived footprint table in `docs/research/site_footprints.md`; a ceiling assumes the whole
footprint converts from class 4 to 5 inside one block, so real scores are lower):

| Site (derived central area) | SCL pixels | p5 ceiling, 100 m block | p5 ceiling, 200 m block |
|---|---|---|---|
| 1 MW BESS, about 150 m2 | 0.4 | 0.015 | 0.004 |
| 10 MW BESS, about 1,500 m2 | 3.8 | 0.15 | 0.04 |
| 100 MW BESS, 12,000 to 15,000 m2 | 30 to 38 | 1.0 (spans 1 to 2 blocks) | 0.34 |
| 1 MWp PV, 8,800 m2 | 22 | 0.88 | 0.22 |
| 10 MWp PV, 88,000 m2 | 220 | 1.0 (about 9 blocks) | 1.0 (about 2 blocks) |

Reading: at 100 m the smallest in-scope solar site can still move one block by most of the scale; at 200 m
it moves it by about a fifth. No block size rescues 1 MW batteries (about 150 m2, R2, `docs/assumptions.md`;
a 20 m pixel cannot resolve a 1 MW battery site, `results/imagery/scan_benchmark_saarland_scl.md` limits),
and 10 MW batteries reach only a 0.15 ceiling at 100 m; both enter, if at all, through their clearing
footprint (draft section 2).

### 2.2 Season-window arithmetic behind row (b)

The national stage-1 projection is 12 months, 18.59 GB and 2.5 h (planning, `results/imagery/scan_design_
options_planning.csv`, option `D_stage1_national`). The score compares season Y with season Y-1, so the read
window must hold both:

* 12 season months (April to September of two consecutive years), spanning 16 calendar months: same month
  count as the projection, so about 18.59 GB and 2.5 h (planning; the benchmark does not decompose scene
  frequency by season, so a season-only window may differ in either direction).
* 18 contiguous months (April of year Y-1 to September of year Y): 18.59 x 18 / 12 = 27.89 GB and
  2.5 x 1.5 = 3.75 h (planning arithmetic), still inside the 50 GB rule.

The author brackets the month set in section 4.

## 3. Calibration fetch cost (planning)

What: one-off SCL-only Planetary Computer read of the 410 queue areas (all 410 items, Section 13 entry of
2026-12-04; the 410 queue areas, draft section 2) at 20 m over two growing seasons. Planning basis: 24
months of reads; the author brackets the exact months, and the byte arithmetic is per month, so other month
counts scale linearly.

Measured anchor (`results/imagery/scan_benchmark_saarland_scl.md`, measured; counting proxy net_bytes_gdal,
TLS included): 137,951,377 bytes received, 575 COG window reads, 65.846 s wall clock, 154 items, 12 months,
4 tile-parts, 3.21 scenes per tile-part and month.

Unit rates (derived from the measured anchor):

* bytes per window read: 137,951,377 / 575 = 239,915 bytes, about 0.24 MB (the same per-read figure is in
  `docs/research/scan_design_options.md`, option D stage 1 section).
* seconds per window read: 65.846 / 575 = 0.1145 s.
* scenes per area and month: 2 to 4 (planning assumption; the benchmark measured 3.21 per tile-part and
  month, inside the band).

Reads (planning, one window read per scene per area, single MGRS tile per area assumed; an area on a tile
border needs two, uncounted):

* low: 2 x 24 x 410 = 19,680 reads.
* high: 4 x 24 x 410 = 39,360 reads.

Bytes and wall clock (planning, GB = 1e9 bytes as in the benchmark files):

| Quantity (planning) | Low | High |
|---|---|---|
| Bytes received | 19,680 x 239,915 = 4,721,527,200 bytes = 4.72 GB | 39,360 x 239,915 = 9,443,054,400 bytes = 9.44 GB |
| Share of the 50 GB rule | 9.4 percent | 18.9 percent |
| Wall clock | 19,680 x 0.1145 = 2,253 s = 0.63 h | 39,360 x 0.1145 = 4,507 s = 1.25 h |

Both inside the 50 GB rule; no KICKOFF rule 12 stop threshold is crossed. The draft's "order 1 to 3 GB"
(draft section 2) corresponds to the same unit rate over 12 months at 2 to 3 scenes per month (0.24 x 2 x
410 x 12 = 2.36 GB; 0.24 x 3 x 410 x 12 = 3.54 GB, planning); over the 24 months specified here the figures
are the ones in the table. If the author reads only the 18 season months of three seasons (two scored
years), both figures scale by 18/24: 3.54 to 7.08 GB (planning).

Honest caveats: the per-read anchor is a strip read of a tile-part, not a small window; a small window
fetches whole COG blocks, so its per-read cost may sit on either side of 0.24 MB. STAC searches add one per
area (410), byte-free. The fetch still waits for the author's go (draft section 2; the repo convention is
to log every fetch and ask before large ones even under the cap). It gets a row in `results/imagery/
quota_log.csv` (columns timestamp_utc, stage, platform, net_bytes_gdal, note, and the counters; stage name
bracket, for example [screen_calibration_scl]), platform planetary_computer, like the stage names
scan_benchmark and scan_benchmark_scl of the two Saarland runs. No Sentinel Hub or openEO quota is used by
a Planetary Computer read (both benchmark files).

## 4. Draft Section 13 pre-registration row (template, brackets for the author)

Following the columns of `docs/analysis_plan.md` Section 13 (Date, Section, Change, Reason, Results seen?):

| Date | Section | Change | Reason | Results seen? |
|---|---|---|---|---|
| [2026-12-XX] | [KICKOFF 6.3 Task B; plan sections [0, 8, [Phase 5 scan section]]] | **Phase 5 stage-1 SCL pre-screen: screen rule (staged option D, team decision of 2026-12-04).** Stage 1 reads only the SCL layer at 20 m through the COG overviews, scene cloud cover below 60 percent from STAC, over the 20 km candidate grid (SP1), for [12 season months, April to September of [Y-1] and [Y] / 18 contiguous months]. Per cell, block and month: blocks of [100] m ([5] x [5] SCL pixels); valid pixels under [the A29 blacklist: SCL 2, 4, 5, 6, 7 valid, 0, 1, 3, 8, 9, 10, 11 invalid / the A5 rule: SCL 4, 5, 6]; p5 = share of valid pixels classed 5, p2 = share classed 2, n_valid = valid-pixel count, with the A5 count reported alongside; monthly p5 aggregated across a month's scenes as [mean of per-scene shares / share of the pixel-month majority class]; months with n_valid below [floor value] are missing, never interpolated. Score of a block in year Y: median over the season's months of (p5_month - p5_season_median(Y-1)), requiring at least [3] valid months in both seasons; a block-year is positive when the labelled construction bracket overlaps year Y. A cell is flagged when any block-year score exceeds theta_screen = [value], chosen before the national run as the smallest value whose block-level recall of labelled construction years on the [328] development areas is at least [0.9], fold 0 untouched, with a [95] percent binomial interval; if the development flagged share exceeds the stage-2 budget line [f <= 0.041 Saarland anchor / 0.028 Bremen anchor, stage-2 window alone, planning], theta_screen is raised, the recall loss is reported and the author decides before the national run. Sensitivity S-scr-1: the same flag on p2 + p5. Calibration: one-off SCL-only Planetary Computer read of the [410] queue areas over [24] months, logged in `results/imagery/quota_log.csv` under stage [screen_calibration_scl]. The national flagged fraction f is then a measurement that decides stage 2 | the team decision of 2026-12-04 requires the screen rule pre-registered here before stage 1 runs; the design menu and the draft name no rule (`docs/decisions_pending.md`; `docs/research/scan_screen_rule.md`; `docs/research/scan_screen_decision.md`) | no (no screen has run; the calibration fetch has not run; [no ai_v3 label existed at the date of this entry]) |

## 5. Honest unknowns (what nobody can know before the calibration)

1. **The flagged fraction f.** Unknown until stage 1 runs nationally; the calibration measures it only on
   the queue areas, and the anchor lesson warns about transfer: the Bremen-anchored projection of the
   Saarland run was 44 percent over the measured bytes (`docs/research/scan_design_options.md`).
2. **Agricultural conversion rates.** No repo file measures how often crop rotation or grassland
   conversion produces a block-scale year-over-year class 4 to 5 change; the draft is explicit that this is
   the main confuser and an empirical quantity (its section 2). The queue areas are a stratified sample
   around known sites plus hard negatives, not a national sample, so their conversion rate may differ from
   the national one in either direction.
3. **SCL class stability over winter and the shoulder months.** How often class 11, dilated clouds or
   cloud-shadow misclassification invalidates April or September months per region is unknown before the
   fetch; the DQR snow findings come from fixed and randomised sites, not German agricultural land
   (`docs/research/sentinel2.md` weaknesses). The season window keeps this out of the score, so it hits
   only through the n_valid floor.
4. **The number of development positives.** Unknown until ai_v3 finishes (the Section 13 entry of
   2026-12-04 was written before any ai_v3 label existed). With few dated construction years the 0.9 recall
   floor carries a wide interval; the plan's small-n caution (entry of 2026-12-04, n >= 10 for the stop
   rule) applies by analogy.
5. **The class 2 and 7 shares of finished PV fields.** V5c is NOT PROVEN SAFE
   (`docs/research/sentinel2.md`); how a finished field splits between classes 2, 5 and 7 is exactly what
   S-scr-1 and the calibration must measure.
6. **The small-window read cost.** The per-read byte anchor is a strip read; a queue-area window read
   fetches whole COG blocks and may cost more or less per read (section 3 caveat).

## 6. Sources of every number

* Stage-1 measured anchor and setup: `results/imagery/scan_benchmark_saarland_scl.md` (0.14 GB, 137,951,377
  bytes, 575 reads, 65.846 s, 154 items, 4 tile-parts, 3.21 scenes per tile-part-month, all measured).
* Four-band anchor and option D costs, caps, f budget lines: `results/imagery/scan_benchmark_saarland.md`,
  `docs/research/scan_design_options.md`, `results/imagery/scan_design_options_planning.csv` (planning).
* Screen rule draft: `docs/research/scan_screen_rule.md` (proposals, section 5 open decisions, the
  328 development areas, the 410 queue areas, the "order 1 to 3 GB" figure, the SCL store situation).
* SCL classes, resolution, dilation, weaknesses, Cloud Score+: `docs/research/sentinel2.md` (facts 16, 17,
  21; V5c; "What this means for our method").
* Site footprints and pixel arithmetic: `docs/research/site_footprints.md` (facts 14, 15; derived footprint
  table; 20 m pixel counts are the 10 m counts divided by 4, as the file states).
* Season split, harvest and snow confusers: `docs/research/signatures.md` (summer April to September,
  winter October to March; bare fields after harvest and in winter; snow confuser row).
* Chip stores and platform mixing: `docs/imagery_chip_store.md` (s2_clear_count, s2_clear_count_alt,
  s2_clear_count_csp060, scene_logs, review finding I2).
* Assumptions: A5, A8, A29, R2, V11, SP1, SP2 in `docs/assumptions.md`.
* Team decision, quota state, item counts: `docs/decisions_pending.md` (Decided 2026-12-04; item 8 quota);
  fold 0 holds 82 items (Section 13, 2026-11-20); ai_v3 covers all 410 items (Section 13, 2026-12-04).
* Quota log conventions: `results/imagery/quota_log.csv` (columns and stage names of the two Saarland
  runs).
* Planning quantity type: Section 13 entries of 2026-11-30 in `docs/analysis_plan.md`; every projection in
  this note follows that labelling.

# Phase 5 discovery scan: design options for the decision

Status: draft   Date: 2026-12-01   Author: imagery-engineer
For: the Phase 5 discovery decision (docs/morning_inputs.md item 2.5, KICKOFF 6.3 Task B, Track A national and Track B regional)

This is a decision menu, not a recommendation. Every option states its cost, what it buys and
where it stops; the author chooses. All costs are projections with quantity_type "planning",
computed by the planner (`src/bo/imagery/scan_plan.py`) and its aggregation for this menu
(`src/bo/imagery/scan_options.py`), and written to
`results/imagery/scan_design_options_planning.csv`. Measured quantities come from the benchmark
files named below. Nothing was fetched for the menu itself; the runs behind it are the Saarland
four-band benchmark of 2026-12-01 (`results/imagery/scan_benchmark_saarland.md`, quota log
stage `scan_benchmark`) and its SCL-only variant of the same day, state and year
(`results/imagery/scan_benchmark_saarland_scl.md`, quota log stage `scan_benchmark_scl`).
Candidate areas are a transparent regular square grid in EPSG:3035
(KICKOFF 6.3 Task B): every cell that intersects the boundary, selected and ranked by nothing,
and no site coordinates appear anywhere in this menu.

## The two measured anchors

Both benchmarks ran the same streaming scan on Planetary Computer, anonymous: B04, B08, B11 and
SCL at 20 m through the COG overviews, scene cloud cover below 60 percent from STAC, clear rule
SCL 4, 5, 6 (A5), per-item reflectance offset (R5), 12 months of 2024, nothing stored except
candidate polygons and their monthly series.

| Quantity (measured) | Bremen | Saarland |
|---|---|---|
| State area (Natural Earth outline, low accuracy) | 385 km2 | 2,654 km2 |
| Wall clock | 5.3 min | 21.5 min |
| Bytes received (counting proxy, TLS included) | 1.91 GB | 9.10 GB |
| Tile-parts processed | 3 | 4 |
| Scenes read | 137 | 154 |
| Candidate polygons kept (detected) | 324 | 3,609 |
| Bytes per km2 per month | 0.41 MB | 0.29 MB |
| Seconds per km2 per month | 0.069 | 0.041 |
| Scenes per tile-part and month | 3.81 | 3.21 |
| Candidates per km2 | 0.84 | 1.36 |

Sources: `results/imagery/scan_benchmark.md` and `results/imagery/scan_benchmark_saarland.md`
(measured; counters in `results/imagery/quota_log.csv`, stage `scan_benchmark`). The Saarland
run stayed inside the 50 GB rule at 9.10 GB received, about 18 percent of the cap. A third
measured file exists for option D stage 1, the SCL-only read of the same state and year
(`results/imagery/scan_benchmark_saarland_scl.md`); it is costed in its own section below and
is not a menu anchor, because the menu compares four-band scan designs.

The two anchors disagree well beyond rounding. Saarland's byte rate is 31 percent below
Bremen's, its wall-clock rate 41 percent below and its scene frequency 16 percent below, while
its candidate density is 62 percent above. Both files state the same caveat in their own words:
the linear scaling to other states and to Germany is modelled, not measured. A single state in
a single year does not capture the tile margins a national run shares, regional cloud and
overlap differences, or the state's particular land cover. The one measured cross-check makes
the size of that error concrete: the Bremen-anchored projection of the Saarland run was 13.14
GB (`results/imagery/scan_design_options_planning.csv`, state Saarland, Bremen anchor,
planning) and the run measured 9.10 GB, 44 percent over. Every projection below therefore gives
both anchors where they disagree, and the true value can sit outside the band, as that
cross-check shows.

## The caps a plan must fit

Three caps bound a scan. Planetary Computer bytes received in one run stay under 50 GB
(KICKOFF rule 12: stop and ask above it). Sentinel Hub use stays under 9,500 processing units
and 9,500 requests per calendar month (author rule of 2026-11-18; the free tier holds 10,000
of each and quotas reset monthly, docs/research/access_platforms.md addendum of 2026-11-18).
The planner checks a plan as if the whole window ran inside one calendar month; a run spread
across two calendar months splits the monthly processing units, and the byte cap does not move.

## The candidate-volume lesson

Both benchmarks kept candidate polygons at a density of 0.84 per km2 (Bremen) and 1.36 per
km2 (Saarland), both measured. The candidate rule is a placeholder (A35) and there is no
seasonality removal (A8) and no land-cover mask, so the count is dominated by field operations
and other seasonal vegetation change; candidates are detected objects, not confirmed sites.
Every option below therefore delivers a candidate volume of roughly density times area that
downstream filtering must reduce; that filtering is not costed here. Option D is the one
exception in its first stage, which runs no candidate rule at all and delivers nothing until a
screen rule exists. At 20 m, a pixel is
400 m2, so the scan cannot resolve a 1 MW battery site (R2); it addresses ground-mounted PV and
large clearing events.

## Option A: national full scan, 12 months

| Quantity (planning) | Bremen anchor | Saarland anchor |
|---|---|---|
| Tiles (20 km grid) | 1,023 | 1,023 |
| Planetary Computer bytes | 1,770.17 GB | 1,226.43 GB |
| Planetary Computer wall clock | 82.0 h | 48.3 h |
| Sentinel Hub processing units | 237,615 | 200,325 |
| Sentinel Hub requests | 1,023 | 1,023 |

Source: `results/imagery/scan_design_options_planning.csv`, option `A_national`.

Both platform caps are exceeded on both anchors. The byte projection sits about 25 to 35 times
above the 50 GB rule and the processing units about 21 to 25 times above the monthly cap; the
requests (1,023) stay inside theirs. The earlier planner demo (STATUS row 5P.2, 2026-11-30)
quoted 896 tiles, 1,766.8 GB and 208,116 PU from a synthetic Germany-sized box before the
Natural Earth boundaries were downloaded (STATUS row R.3); on the real boundary the same window
has 1,023 tiles and the processing units follow. What it buys: the whole Track A discovery
scope, every federal state, one design. Limits: it needs an explicit budget exception or a
cheaper candidate-area design, as one calendar month of Sentinel Hub use it is far outside the
free tier, and the 20 m band set keeps the small-site limit (R2).

## Option B: Track B regional scan, the open-DOP states

The open-DOP states are those with a usable 20 to 40 cm state orthophoto source
(docs/research/dop_sources.md) minus Mecklenburg-Vorpommern, whose terms restrict external use
(decision of 2026-11-19, docs/analysis_plan.md Section 13). The menu costs the 12 states of the
brief: Brandenburg, Berlin, Baden-Württemberg, Bayern, Bremen, Niedersachsen,
Nordrhein-Westfalen, Rheinland-Pfalz, Schleswig-Holstein, Sachsen, Sachsen-Anhalt and
Thüringen. Hessen is costed here too because the code has held it as an open-DOP state since
2026-11-19 (STATUS row 2B.9, `src/bo/imagery/dop.py` SOURCES) while the brief's list omits it;
the author decides whether it belongs in the scan. Hamburg (licence-clean aerial years
indistinguishable from closed-licence Maxar years) and Saarland (terms not obtainable, use
likely charged) are not open-DOP states (docs/research/dop_sources.md).

Per-state plans, 12 months, 20 km grid. GB and h are Planetary Computer projections, PU is
Sentinel Hub, requests equal tiles (one per tile and calendar year). B and S name the anchor
(`results/imagery/scan_design_options_planning.csv`, planning):

| State | Tiles | GB (B) | GB (S) | h (B) | h (S) | PU (B) | PU (S) | Fits the caps |
|---|---|---|---|---|---|---|---|---|
| Baden-Württemberg | 119 | 178.78 | 123.86 | 8.3 | 4.9 | 27,640 | 23,303 | no |
| Bayern | 225 | 346.56 | 240.11 | 16.0 | 9.5 | 52,261 | 44,060 | no |
| Berlin | 9 | 4.40 | 3.05 | 0.2 | 0.1 | 2,090 | 1,762 | yes |
| Brandenburg | 102 | 148.66 | 103.00 | 6.9 | 4.1 | 23,692 | 19,974 | no |
| Bremen | 6 | 1.91 | 1.32 | 0.1 | 0.1 | 1,394 | 1,175 | yes |
| Niedersachsen | 167 | 235.56 | 163.20 | 10.9 | 6.4 | 38,790 | 32,702 | no |
| Nordrhein-Westfalen | 122 | 170.93 | 118.43 | 7.9 | 4.7 | 28,337 | 23,890 | no |
| Rheinland-Pfalz | 72 | 99.46 | 68.91 | 4.6 | 2.7 | 16,724 | 14,099 | no |
| Schleswig-Holstein | 66 | 76.40 | 52.93 | 3.5 | 2.1 | 15,330 | 12,924 | no |
| Sachsen | 73 | 89.91 | 62.29 | 4.2 | 2.5 | 16,956 | 14,295 | no |
| Sachsen-Anhalt | 74 | 102.27 | 70.86 | 4.7 | 2.8 | 17,188 | 14,491 | no |
| Thüringen | 65 | 79.52 | 55.10 | 3.7 | 2.2 | 15,098 | 12,728 | no |
| Hessen (flagged, see above) | 78 | 103.99 | 72.05 | 4.8 | 2.8 | 18,117 | 15,274 | no |

Sum over the 12 states, as one window (planning, `results/imagery/scan_design_options_planning.csv`,
option `B_trackb_sum`): 1,100 tiles, 1,534.36 GB (Bremen anchor) or 1,063.05 GB (Saarland
anchor), 71.1 h or 41.9 h, 255,500 or 215,403 processing units, 1,100 requests. The sum counts a
border cell once per state that touches it, in tiles, processing units and requests; the bytes
follow each state's area inside the cells, so the byte sum equals a single plan over the union.
That single-run alternative (option `B_trackb_union`) is 923 tiles, the same bytes, 214,388 or
180,743 processing units and 923 requests. With Hessen the 13-state sum (option
`B_trackb_plus_sum`) is 1,178 tiles, 1,638.35 GB or 1,135.10 GB; the union run is 952 tiles,
the same bytes, 221,124 or 186,422 processing units.

What it buys: the Track B discovery scope, the states where a state orthophoto can confirm
identity and size at 20 to 40 cm, which is also where the fold-0 Track B evaluation targets
live. Limits: as one window it exceeds the byte cap about 21 to 31 times and the monthly
processing-unit cap about 23 to 27 times, so it needs the same budget decision as option A.
Executed state by state, only Berlin and Bremen fit under both caps on either anchor; every
other state's 12-month run is a separate stop and ask under KICKOFF rule 12 (the cheapest
projection of Schleswig-Holstein is 52.93 GB) and exceeds the monthly processing-unit cap on
both anchors. DOP chips for confirmation are a separate access stream with their own licence
rules, costed nowhere in this menu.

## Option C: single-state pilots

Any single state's row above is a pilot. Two concrete examples. Saarland (17 tiles) is the only
state besides Bremen with a measured run: 9.10 GB in 21.5 min, 3,609 candidates kept
(`results/imagery/scan_benchmark_saarland.md`, measured); it is not an open-DOP state, so it is
a cost and design pilot for Track A, not a Track B pilot. Brandenburg (102 tiles, 148.66 GB and
6.9 h on the Bremen anchor, 103.00 GB and 4.1 h on the Saarland anchor, 23,692 or 19,974
processing units) is the state named in the planner's assumption SP3 and an open-DOP state. The
pair as a staged start sums to 119 tiles, 161.80 GB or 112.10 GB, 7.5 h or 4.4 h and 27,640 or
23,303 processing units (`results/imagery/scan_design_options_planning.csv`, option
`C_pilot_pair_sum`, planning). The city states fit every cap on both anchors: Berlin 4.40 or
3.05 GB, Bremen 1.91 or 1.32 GB; Hamburg, not an open-DOP state, projects 3.83 GB (STATUS row
R.3, planning). What it buys: a staged start with a measured check at each step and a third
anchor region whenever a pilot state differs from both benchmarks in land cover or cloud.
Limits: a pilot covers a small part of the discovery scope, and the large states do not fit
under the caps as single-state runs either; Bayern alone projects 240.11 to 346.56 GB and
44,060 to 52,261 processing units.

## Option D: SCL-only pre-screen, a two-stage design (stage 1 measured)

The idea: a first stage reads the scene classification layer alone over the whole grid, a screen
flags cells, and a second stage reads the full four-band set only for the flagged cells. Stage 1
is now measured. Stage 2 is arithmetic on the existing four-band anchors, and the flagged
fraction f is a planning variable, not a measurement, because no screen rule exists yet.

### Stage 1: the SCL-only read, measured on Saarland

The SCL-only variant ran on Saarland on 2026-12-01, the same state and year as the four-band
anchor: the same STAC search, scene cloud filter, 20 m tile grid, strip reading and per-item
handling, with the three reflectance bands dropped (`--bands scl` in
`src/bo/imagery/scan_cli.py`). The candidate rule was not run, because it needs reflectance
bands (NDVI from B04 and B08 and the B11 no-fall term); candidates are 0 by construction, not a
measured 0, and no candidate polygon is written. An SCL-based screen rule is future design
work; this variant measures the I/O cost of the read and nothing else.

| Quantity (measured) | SCL-only Saarland | Four-band Saarland |
|---|---|---|
| Wall clock | 1.1 min | 21.5 min |
| Bytes received (counting proxy, TLS included) | 0.14 GB | 9.10 GB |
| Tile-parts processed | 4 | 4 |
| Scenes read | 154 | 154 |
| COG opens / window reads | 575 / 575 | 2255 / 2255 |
| Decoded bytes returned to Python | 0.94 GB | 6.41 GB |
| Bytes per km2 per month | 0.0043 MB | 0.29 MB |
| Seconds per km2 per month | 0.0021 | 0.041 |
| Scenes per tile-part and month | 3.21 | 3.21 |
| Candidate polygons kept | 0 by construction (rule not run) | 3,609 |

Sources: `results/imagery/scan_benchmark_saarland_scl.md` and
`results/imagery/scan_benchmark_saarland.md` (both measured; counters in
`results/imagery/quota_log.csv`, stages `scan_benchmark_scl` and `scan_benchmark`; the SCL run
was made twice and the two rows agree to 6 bytes in 138 million). The SCL-only read costs 1.5
percent of the four-band bytes and 5.1 percent of its wall clock (derived from the two files).
SCL is one of four layers and 25.5 percent of the window reads; the difference is in the files.
The SCL layer is a 20 m one-byte classification, while B04 and B08 are 10 m layers read
through their overviews. Derived from the two cost tables, the 1,680 reflectance reads carry
about 8.96 GB of the four-band total, about 5.3 MB per read against 0.24 MB per SCL read. The
tile geometry comes from one B04 COG header open per tile-part in both variants; those header
bytes are inside each measured total and the counting proxy cannot separate them. This
decomposition is measured for one state, one year and the SCL-only case; a mixed subset (for
example SCL plus B08) would need its own run. Both SCL runs together fetched 0.28 GB, inside
the 50 GB rule.

Stage 1 national, 12 months, 20 km grid (planning): 1,023 tiles, 18.59 GB received and 2.5 h of
wall clock on this machine and connection, 50,081 Sentinel Hub processing units and 1,023
requests (`results/imagery/scan_design_options_planning.csv`, option `D_stage1_national`,
planner run of 2026-12-01 on the SCL anchor `results/imagery/scan_benchmark_saarland_scl.md`).
This is the first national-scope row in this menu inside the byte cap: 18.59 GB against the
50 GB rule, so a national SCL screen can run as one Planetary Computer window without a budget
exception. The row still carries the over-budget flag, because the Sentinel Hub alternative
projects 50,081 processing units against the 9,500 monthly cap; the measured route is
Planetary Computer. The projection itself stays modelled linear scaling from one state and
year.

### Stage 2: the four-band read of the flagged cells only (planning table)

Stage 2 is f times the four-band national plan of option A, for a flagged fraction f of the
1,023 cells; the flagged cells are read in full, so their count is ceil(f x 1,023). Total =
stage 1 plus stage 2. (B) names the Bremen-anchored four-band national cost of 1,770.17 GB and
(S) the Saarland-anchored 1,226.43 GB (option A above). Every figure is planning; f is unknown
until a screen rule exists.

| f | Stage 2 GB (B) | Stage 2 GB (S) | Total GB (B) | Total GB (S) | Total h (B) | Total h (S) |
|---|---|---|---|---|---|---|
| 0.05 | 88.51 | 61.32 | 107.10 | 79.91 | 6.6 | 4.9 |
| 0.1 | 177.02 | 122.64 | 195.61 | 141.23 | 10.7 | 7.3 |
| 0.25 | 442.54 | 306.61 | 461.13 | 325.20 | 23.0 | 14.5 |
| 0.5 | 885.09 | 613.22 | 903.68 | 631.81 | 43.5 | 26.6 |
| 1.0 | 1,770.17 | 1,226.43 | 1,788.76 | 1,245.02 | 84.4 | 50.8 |

Source: `results/imagery/scan_design_options_planning.csv`, options `D_stage2_f0.05` to
`D_stage2_f1` (planning, both four-band anchors); the totals are the sums of those rows and the
`D_stage1_national` row (planning, SCL anchor), and the hours are the same sums over the
planner's seconds columns.

No stage 2 row fits the 50 GB rule: f = 0.05 already projects 61.32 GB on the cheaper anchor. For
the stage 2 window alone to fit, f would have to fall below about 0.028 on the Bremen anchor and
0.041 on the Saarland anchor (derived from the option A rows), and no screen rule exists that
could promise either. A national two-stage design therefore needs the same budget decision as
options A to C for its second stage, while its first stage alone is inside the cap. What it
buys: the screen is cheap enough to run nationally first (18.59 GB and 2.5 h projected), and it
turns the open question into a measurable one, because a run of a real screen rule would
deliver a measured f instead of a planning variable. Limits: no screen rule exists, no f is
measured, stage 1 produces no candidate, and the 20 m limit (R2) applies to both stages.

## Comparison

All rows are planning quantities from `results/imagery/scan_design_options_planning.csv` except
the Saarland measured run named in the text. Caps: 50 GB bytes per run, 9,500 processing units
and 9,500 requests per calendar month.

| Option | Scope | Tiles | GB (B) | GB (S) | h (B) | h (S) | PU (B) | PU (S) | Requests | Fits |
|---|---|---|---|---|---|---|---|---|---|---|
| A | national, 12 months | 1,023 | 1,770.17 | 1,226.43 | 82.0 | 48.3 | 237,615 | 200,325 | 1,023 | no |
| B | 12 open-DOP states, sum | 1,100 | 1,534.36 | 1,063.05 | 71.1 | 41.9 | 255,500 | 215,403 | 1,100 | no |
| B union | same states, one plan over the union | 923 | 1,534.36 | 1,063.05 | 71.1 | 41.9 | 214,388 | 180,743 | 923 | no |
| B plus Hessen | 13 states, sum | 1,178 | 1,638.35 | 1,135.10 | 75.9 | 44.7 | 273,617 | 230,677 | 1,178 | no |
| C | Saarland and Brandenburg, sum | 119 | 161.80 | 112.10 | 7.5 | 4.4 | 27,640 | 23,303 | 119 | no |
| C | Berlin alone | 9 | 4.40 | 3.05 | 0.2 | 0.1 | 2,090 | 1,762 | 9 | yes |
| C | Bremen alone | 6 | 1.91 | 1.32 | 0.1 | 0.1 | 1,394 | 1,175 | 6 | yes |
| C | Saarland alone | 17 | 13.14 | 9.10 (measured) | 0.6 | 0.4 | 3,949 | 3,329 | 17 | yes |
| D | stage 1, national SCL screen (SCL anchor) | 1,023 | 18.59 | | 2.5 | | | 50,081 | 1,023 | no |
| D | stage 2, flagged cells, f = 0.25 | 256 | 442.54 | 306.61 | 20.5 | 12.1 | 59,404 | 50,081 | 256 | no |

The Saarland row shows the anchor lesson in one line: the Bremen-anchored projection was
13.14 GB, the run measured 9.10 GB. The two option D rows are stages of one design, not
alternatives, and the stage 1 row has a single anchor (the SCL-only benchmark), so its GB (S)
and h (S) cells stay empty; its byte figure is the one national-scope projection inside the
50 GB rule, and its Fits entry is no only because of the Sentinel Hub processing units. The
flagged fraction f of stage 2 is a planning variable, not a measurement; the full f table and
the stage totals are in the option D section.

## What this menu does not decide

The author picks an option, a budget exception or a cheaper design. Two open points travel
with the decision: whether Hessen belongs in the Track B scan (its orthophoto is open and coded
since 2026-11-19, the brief's 12-state list omits it), and what an SCL-based screen rule for
option D stage 1 should be, because no rule exists and the flagged fraction f it would produce
is the cost driver of stage 2. The grid cell size (10, 20 or 50 km) changes the tile counts and
the Sentinel Hub request pattern; the planner takes it as a flag, and SP1 registers the choice
as open.

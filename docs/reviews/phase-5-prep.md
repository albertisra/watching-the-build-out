# Red-team review: Phase 5 preparation (scenario machinery, scan planner), 2026-11-30

Reviewer: red-team-reviewer. Inputs: the working tree (uncommitted), `KICKOFF.md`, `CLAUDE.md`,
`docs/analysis_plan.md` (Sections 0, 2, 3, 7.4, 7.5, 8, 10), `docs/assumptions.md` Part 15,
`docs/STATUS.md`, `results/imagery/scan_benchmark.md`, and the code and tests named in the scope.
I had no part in building any of it and did not read any builder's summary. I changed nothing except
this file. Out of scope, not reviewed, not run: `src/bo/market/`, `src/bo/data/energy_charts.py`,
`src/bo/data/market_checks.py`, `tests/test_market.py`, `results/market/`, and the market rows
MK12 to MK14 that the same `docs/assumptions.md` diff adds.

Severities: **blocker** (wrong or rule-breaking output possible now), **major** (fix or register
before the real Phase 5 run), **minor**.

## What I ran

* `env -u PYTHONPATH uv run pytest -m "not slow"`: **640 passed, 8 skipped, 22 deselected (slow),
  4 xfailed, 0 failed** in 102 s.
* `env -u PYTHONPATH uv run ruff check src tests app`: all checks passed.
* `env -u PYTHONPATH uv run python -m bo.scenarios.run --synthetic`: wrote the four
  `results/scenarios/synthetic_*.csv`; every row carries `data` = "synthetic (software test, not a
  result)". `make scenarios` refuses and names all six missing inputs.
* `make help`, `make setup-data` (twice, idempotent), and a sandbox copy of the Makefile with a
  pre-existing real directory `data/raw`: it refuses with "resolve by hand" and exit 1, so an
  existing file is never replaced.
* `env -u PYTHONPATH uv run python -m bo.imagery.scan_plan --state all --months 12`: **exit 3 on
  this machine**, refusing to load the boundary because the Natural Earth zip is absent under
  `data/raw` (only `raw/market` exists here). That is rule-11 behaviour, not the over-budget
  refusal. The over-budget path I verified twice: the CLI test (`tests/test_scan_plan.py`
  `test_cli_guards_and_writes`, exit 2, nothing written, `--allow-over-budget` prints and writes
  nothing) and a national-scale run of `build_plan` on a Germany-sized synthetic boundary
  (357,600 km2, 20 km grid): 1,769.81 GB projected bytes against the 50 GB cap and 209,045 PU
  against 9,500, both over, so the CLI refuses with exit 2 on real data too. Every rate in that
  projection parses from the committed benchmark file (see below).

## What checks out

**Plan 7.4 (durations).** `durations.py` computes P(D <= k) at exactly k = 12, 18, 24, 36
(`K_MONTHS`, line 28) with the stall share defined as 1 - P(D <= 36) (`STALL_K`, lines 29, 102 to
105), from the draw file the plan names. Draw-file schema, the lag-file name (which the plan does
not fix) and the missing-cell refusal are registered as SC1, not invented. Durations standing
alone carry `quantity_type` "detected" and become modelled inside a scenario, exactly as plan
Section 0 and 7.4 require.

**Plan 7.5 (stock).** `stock.py` computes U(t) = sum of P(z_t in {Cl, UC}) x capacity monthly in MW
and MWh (lines 140 to 171), primary recall-corrected by the fitted recall at the site's MW with
interpolation on log10 MW clipped at the curve ends (SC4), and the uncorrected sum flagged
`uncorrected_lower_bound` as the plan's lower bound. Missing states become "unknown" so the
national total stays complete (SC6, tested). A `size_col` other than "mw" is refused (lines 103 to
106), recall outside (0, 1] refused (lines 107 to 112).

**Scenarios (A15, plan 10).** B = `design.N_BOOT` = 2000 draws, seed `bo.paths.SEED`
(`scenarios.py` 112, 120, 135), bands at 0.05/0.50/0.95 (plan 2.3 convention), horizon
anchor+1 to anchor+24 in one table with the 12-month cut as its first half (SC6). I re-derived the
analytic monthly sums of `test_deterministic_durations_reproduce_analytic_monthly_sums_exactly`
by hand: completion = start + D, commissioning = completion + lag, operational from the
commissioning month, before-horizon commissions clipped to the first horizon month, beyond-horizon
ones never entering. All agree. Conditioning on incompleteness (SC2) and its fallback are
registered, implemented and tested.

**KICKOFF 6.5 (calibration).** The A14 fit depends on commissioning year by default, refuses a
group whose year does not vary while the effect is on, fits per (technology, track) (Track B DOP
and Track A Sentinel footprints), and carries the uncertainty forward as posterior predictive
draws (one shared coefficient draw plus an independent residual per site, SC5). The conjugate
Jeffreys-prior model is standard and the synthetic test recovers known coefficients. The minimum
of 10 sites per group cites the plan's n >= 10 rule. `year_effect=False` is the pre-registered S19.

**Circularity and scope.** No registry date reaches any detection-path input: the scenario modules
never touch `bo.features` or the detector, and the posterior and pipeline tables carry imagery
months and detected starts only. The calibration's use of registry capacity and commissioning year
is what KICKOFF 6.5 itself prescribes (a conversion fit on registered sites), and the loader refuses
any column outside the registered six (tested, including a `reg_commissioning_date` injection).
Every results writer refuses the site-identifying columns (`_io.py` 45 to 67), and the per-site
capacity-draws table is refused by the writer in a test. I checked the headers of all four
`results/scenarios/synthetic_*.csv` myself: aggregates only (month, technology, size class,
state, capacities, quantiles), no site id, no coordinate, every quantity typed.

**Scan planner (KICKOFF 6.3 Task B, rule 3.5).** The candidate grid is a transparent regular
square grid in EPSG:3035; the only coordinates are cell centres of the grid, never centroids of
anything inside the boundary (tested with a sliver boundary), no OSM grid features, no registry or
site coordinates, no ranking of anything. Plan mode performs no network I/O: the module reads only
the committed benchmark file and the local Natural Earth zip (code read), and the suite blocks
socket creation for a full plan run plus an import-source check (`test_full_plan_runs_without_opening_a_socket`,
`test_module_import_pulls_no_network_libraries`, `test_no_toplevel_network_imports_in_module_source`).
The guards are strict (a projection exactly at the cap is inside) and tested at the caps.

**Number traceability (rule 1).** `parse_benchmark` raises when either anchor is missing and has no
fallback; it extracts net_bytes 1,905,413,476, elapsed_s 317.665, months 12, tiles 3, items_read
137, scale 2 and the 385 km2 state area from `results/imagery/scan_benchmark.md` only. The PU model
cites `shcost.PU_PER_SAMPLE_BAND`, and `test_sh_pu_core_matches_the_probe_measurement` reproduces
the measured 6.083 PU of the `sh_probe` row in `results/imagery/quota_log.csv`. The 50 GB cap cites
KICKOFF rule 12; the 9,500 PU cap cites the author rule of 2026-11-18, which I confirmed in
`docs/STATUS.md` (decisions, 2026-11-18 row). The 4-band input set matches the benchmark's reduced
band set. My independent linear scaling from those parsed values reproduces both the benchmark
file's own modelled national figures (1,769.81 GB against "about 1.8 TB", 82.0 h against "about
82 hours") and the planner's outputs. The synthetic demo's generation parameters are disclosed as
such and cite V3, V16 and V18, which exist in `docs/research/site_footprints.md` and
`docs/research/construction_durations.md`. Exceptions to rule 1 are findings 2 and 7 below.

**Test guards.** All six new skipifs are exactly the absence of a produced data file
(`registry_sites.parquet`, `pilot_sites_v1.parquet` + `negatives_v1.parquet`,
`queue_round1.parquet`, `queue_round1_strata.parquet`, `blocks_v1.parquet`), each reason names the
file and the producing make target, or the documented `uv run python -m bo.timeline.splits`
command, which exists. I checked each guarded test body against what it reads: every guard matches
exactly the files the test reads (`regcontext.attr_value` reads `registry_sites.parquet`;
`make_test_queue` reads both pilot tables; `test_reveal_facts_only_via_reveal` reads the queue).
The `git diff` of the three test files contains only the decorators, the path constants and one
`pytest` import; no assertion was weakened or removed.

**Infrastructure.** Every Makefile stage command carries the `PY` prefix
(`env -u PYTHONPATH uv run`); the only bare `uv` is `uv sync --frozen` in `setup`, which runs no
project code. `scan-plan`, `scenarios` and `scenarios-synthetic` are wired as documented;
`make scenarios` refuses with a message naming every missing input; the README stage sentence and
the HANDOVER setup section match the code.

## Findings

### Blockers

None.

### Major

**1. The real run's recall-curve input cannot satisfy its own loader; `make scenarios` will never
succeed once Phase 4 has run.** `run.real_inputs` names `results/models/phase4_recall_curve.csv`
(`src/bo/scenarios/run.py` 42 to 43) and passes it straight into `construction_stock`
(`run.py` 167). The producer writes that file by concatenating curves for size columns **mw, mwh
and m2**, for every evaluation set and **both tracks** (`src/bo/models/phase4.py` 800 to 834,
`_recall_curves`; curve columns from `src/bo/models/recall_curve.py` 83 to 84). But
`stock.load_recall_curve` refuses any `size_col` other than "mw" (`src/bo/scenarios/stock.py` 103 to
106), and `recall_at` has no filter for track or set (`stock.py` 119 to 137), so even a filtered
file would mix Track A and Track B curves and duplicate size points. The refusal is loud, so no
wrong number can be produced, but the declared interface between the Phase 4 output and the
scenario input is broken as wired. Fix: filter in `run_real` (Track A, the evaluation set the
stock uses, `size_col` = mw) and register the selection rule.

**2. `MAX_REQUESTS = 4_000` is an invented guard constant.** `src/bo/imagery/scan_plan.py` 51
cites only "planner default". The author rule of 2026-11-18 that the neighbouring PU cap cites
(`docs/STATUS.md`, decisions) caps **9,500 of the free 10,000 PU and requests** per calendar month,
and `shcost.py` has its own 60 % convention, which the author struck down as "the orchestrator's
own margin, not an author rule". 4,000 is neither a named-file number nor a registered design
choice (rule 1, CLAUDE.md rule 3), and an unexplained planner margin repeats exactly the pattern
the author rejected. It is conservative in direction and CLI-overridable, so no wrong refusal is
possible; the fix is one register row or the author's 9,500.

**3. The plan 7.5 uncertainty machinery is absent and its deferral is not registered.** Plan 7.5
("Uncertainty", `docs/analysis_plan.md` 274) specifies a Monte Carlo with 2,000 draws **over state
posteriors, the A14 calibration, the recall curve and the block bootstrap**, and its primary
outcome rho = U(2025-12) / commitments. The delivered `construction_stock`
(`src/bo/scenarios/stock.py` 140 to 171) is a deterministic point estimate (posterior means, fixed
recall, fixed capacities, no interval), the rho ratio is computed nowhere, and no SC entry or
STATUS row defers these to a later task. The scenario Monte Carlo that does exist (B = 2000, seed,
bands) covers only the A15 duration and lag draws. Before the real Phase 5 run: either implement
the 7.5 Monte Carlo and rho, or register the deferral with an owner, because Phase 5's acceptance
("the pipeline gap (H4) is quantified") needs it.

### Minor

**4. Three of the five real-input schemas are registered nowhere.** SC1 registers the two draw
files, but the posterior table `data/processed/timeline/site_state_posteriors.parquet`, the
pipeline table `data/processed/timeline/pipeline_sites.parquet` and the calibration table
`data/processed/calibration/footprint_capacity_sites.parquet` (`run.py` 38 to 45), their file names
and their exact columns exist only in code constants and tests. The month-rounding of non-integer
draws (`scenarios.py` 154 to 156) is likewise a code comment, not a registered rule. Extend Part 15
(SC1 or a new SC7) so the producer stage inherits a written contract, which is the whole point of
the SC1 precedent.

**5. SC2's promised fallback disclosure is not implemented.** SC2's sensitivity column promises
"fallback count reported next to the scenario table". `CommissioningDraws.n_fallback`
(`scenarios.py` 105, 137 to 159) is computed and tested but no writer or print statement ever
emits it; `run.py` 145 to 172 discards it. The register also names a third variant ("fallback D =
the cell maximum") that has no switch in the code.

**6. `run_real` drops the completion table.** The synthetic run writes
`synthetic_duration_summary.csv` (P(D <= k), stall share; `run.py` 134 to 135), but `run_real`
(`run.py` 151 to 173) writes only the calibration, stock and scenario tables. Plan 7.4 names
P(D <= k) and the stall estimate as its quantities; either the future timeline stage's
`duration_summary.csv` must carry them, or `run_real` should write the completion table too.

**7. Small unregistered scan-planner choices and a new quantity type.** The cell choices
(10, 20, 50 km) and the 20 km default (`scan_plan.py` 46 to 47) are design choices with no
register entry. `quantity_type` "planning" (`scan_plan.py` 54) is honest but sits outside the plan
Section 0 taxonomy (observed / detected / modelled, `docs/analysis_plan.md` 14); the plan is
frozen, so the fourth label should get a one-line Section 13 entry.

**8. Tile centroids in `results/` against the plan's blanket sentence.** Plan Section 8 says
"results/ contains no coordinates" (`docs/analysis_plan.md` 304); `scan_national_plan.csv` carries
`centroid_x_m`, `centroid_y_m` (`scan_plan.py` 58 to 61, written only with `--write`). These are
cell centres of the transparent candidate grid that KICKOFF 6.3 Task B itself asks to be defined,
not site coordinates, and nothing about them identifies a site. Log the distinction in Section 13
so a later audit does not have to re-derive it.

**9. No duplicate-row guards in the loaders.** `validate_draw_table` (`durations.py` 36 to 61)
and `load_posteriors` (`stock.py` 46 to 85) refuse wrong schema and bad values but not a duplicated
(technology, size_class, draw) or (site_id, month) row; a double-appended draw file would silently
shift P(D <= k). One check each would close it.

**10. `docs/STATUS.md` was stale during the review and was updated while I reviewed.** When I
started, STATUS.md was untouched (last update 2026-11-20, Phase 5 "not started", no row for the
scenario machinery or the scan planner; CLAUDE.md: "Keep `docs/STATUS.md` current"). During the
review the orchestrator's session added the Phase 5 preparation rows (5P.1, 5P.2, status line 15)
and a decision row quoting the national demo (896 tiles, 1,766.8 GB, 208,116 PU, both caps over).
Those figures are consistent with my independent Germany-sized check (900 tiles, 1,769.81 GB,
209,045 PU), so the published numbers trace. The finding is resolved; it stays here because the
delivery reached review without it.

**11. The prediction year for discovered sites is unregistered.** `capacity_draws`
(`calibration.py` 146 to 170) requires a `commissioning_year` per site, and SC5 fits the year
effect, but no rule fixes which year a not-yet-commisioned discovered site gets at prediction time
(the scenario commissioning year, the anchor year, something else). The wiring that will have to
answer this does not exist yet; register the rule before it does.

## Verdict

**Sign-off for this preparation delivery, conditional on the three majors before the real Phase 5
run.** Nothing in the working tree can produce a wrong or rule-breaking published number today:
the real scenario run refuses on its missing inputs and would refuse on the recall-curve schema,
the scan planner refuses over-budget plans and writes nothing when it does, every synthetic output
is labelled not-a-result, and every checked number traces to a committed file. The plan 7.4
machinery is complete and correct as specified; the 7.5 stock follows the plan's formula with the
registered recall correction; KICKOFF 6.5's commissioning-year calibration is implemented with its
uncertainty carried forward; the gaps the plan leaves are registered as SC1 to SC6 with the
exceptions in findings 4, 5 and 11; the scan planner satisfies the scope rule with a transparent
unranked grid and no network I/O in plan mode; the test guards are exactly the absence of produced
files with correct reasons and no weakened assertions; and the full suite, lint, Makefile targets
and both CLIs behave as documented (640 passed, 8 skipped, 4 xfailed, 0 failed; ruff clean).
Fix or register findings 1 to 3 (recall-curve wiring, the 4,000-request cap, the 7.5 uncertainty
deferral) before `make scenarios` runs on real Phase 4 output; findings 4 to 9 and 11 are
improvements to carry into the Phase 5 report (finding 10 was resolved during the review).

## Addendum: 2026-12-01 additions

Reviewer: red-team-reviewer, second pass over the same working tree, 2026-12-01. Scope: only the
additions of 2026-12-01 (the plan 7.5 uncertainty layer `src/bo/scenarios/uncertainty.py` with the
`stock.py` and `run.py` changes it required and `results/registry/bnetza_commitments.csv`;
`src/bo/imagery/scan_options.py` and the `--out` change of `src/bo/imagery/scan_cli.py` with their
tests; `docs/research/scan_design_options.md` and `results/imagery/scan_design_options_planning.csv`;
`src/bo/market/figures.py`, `tests/test_market_figures.py`, `figures/market/` and
`results/market/figure_data_*.csv`; the register rows SC7 to SC11 and SP3; STATUS rows R.3, 5P.7,
5P.8, 6P.3 and the superseded note on 5P.2). Everything reviewed on 2026-11-30 stays as reviewed
unless changed today. I had no part in building any of it, did not read any builder's summary, and
changed nothing except this file.

### What I ran

* `env -u PYTHONPATH uv run pytest -m "not slow" -q`: **682 passed, 8 skipped, 22 deselected (slow),
  4 xfailed, 0 failed** in 115 s. The full suite including the slow tests
  (`env -u PYTHONPATH uv run pytest`): **704 passed, 8 skipped, 4 xfailed, 0 failed** in 7 min 33 s,
  which confirms the "full suite 704 passed" of STATUS row 5P.8 (682 plus the 22 slow tests).
* `env -u PYTHONPATH uv run ruff check src tests app`: all checks passed.
* `env -u PYTHONPATH uv run python -m bo.scenarios.run --synthetic`: wrote the six
  `results/scenarios/synthetic_*.csv`; a second run is byte-identical (md5 compared) and every row
  carries `data` = "synthetic (software test, not a result)". The real run still refuses: none of its
  eight inputs exists on this machine.
* `env -u PYTHONPATH uv run python -m bo.market.figures`: wrote the three figure-data tables and the
  four files of `figures/market/`; md5 hashes before and after are identical, so the rerun is
  byte-identical as STATUS row 6P.3 states.
* `env -u PYTHONPATH uv run python -m bo.imagery.scan_plan --state Bayern --months 12
  --allow-over-budget`, once with the default Bremen anchor and once with `--bench
  results/imagery/scan_benchmark_saarland.md`: **225 tiles, 346.56 GB, 16.0 h, 52,261 PU** and
  **240.11 GB, 9.5 h, 44,060 PU**, exactly the Bayern row of the design document. The same runs for
  Hamburg (**6 tiles, 3.83 GB**) and Saarland (**17 tiles, 13.14 GB**) reproduce STATUS row R.3.
* `env -u PYTHONPATH uv run python -m bo.imagery.scan_options --bench2
  results/imagery/scan_benchmark_saarland.md --out <temporary path>`: the committed
  `results/imagery/scan_design_options_planning.csv` reproduces byte-identically, all 42 rows.
* `git diff results/imagery/scan_benchmark.md`: empty. The committed Bremen anchor is untouched.

### What checks out

**Plan 7.5 uncertainty layer (scope 1, SC8).** Every source the plan's uncertainty sentence names is
drawn per replicate, B = `design.N_BOOT` = 2,000, seed `bo.paths.SEED`, four tagged rng streams
([seed, 21] to [seed, 24]): the construction indicator as Bernoulli(p_construction) per (site, month),
months independent (`uncertainty.py` 323 to 339); the A14 posterior predictive for unmatched
discovered sites, one coefficient draw per replicate per (technology, track) fit plus an independent
residual per site, matched sites keeping their observed capacity (283 to 310, 343 to 347); one recall
draw per technology from the lo, point and hi band with the median draw equal to the point curve and
no draw outside the band, the fixed-curve fallback flagged (225 to 230, 312 to 315, 348 to 362); and
the 50 km blocks resampled with replacement, a block drawn twice entering twice (272 to 281, 340,
367). E[U(t)] = sum of p x capacity holds by construction and is tested against the closed form.
rho = U(2025-12) / the 2025 commitments on the battery stock, in MW and MWh, against both commitment
sets (402 to 452); the decision rule reads the adjusted bounds at exactly 0.25 and 0.5 (436 to 441,
tested at all three thresholds); the two primary cells carry `bonferroni_level(2)` = 0.975 with plain
95 % columns alongside (56 to 58, tested at 0.975), secondary cells 0.95. Quantity types follow plan
Section 0: bands and rho "modelled", the commitments "observed" (enforced by the loader,
`uncertainty.py` 120 to 122), the duration summary "detected". The plan's scope-mismatch note sits in
every rho row (`RHO_NOTE`, tested). `results/registry/bnetza_commitments.csv` holds 54.2 GW / 142.4
GWh and 33.9 GW / 98.8 GWh, matching facts 3 and 5 of `docs/research/bnetza_storage_stats.md` (both
VERIFIED), with non-empty source and quantity_type columns enforced (96 to 136); no number is
duplicated in code. I checked the headers of `synthetic_stock_bands.csv` and `synthetic_rho.csv`
myself: aggregates only, no site column, every quantity typed.

**The three majors of 2026-11-30 are closed.** Finding 1: `select_primary_recall_curve`
(`stock.py` 144 to 177) keeps exactly the Track A `fold0_all` MW curve and refuses non-phase4 tables,
empty selections and duplicate size points (SC7, tested with a phase4-shaped table); `run_real`
selects it before the stock sees the file (`run.py` 221). Finding 2: `MAX_REQUESTS = 9_500` now cites
the author rule of 2026-11-18 (`scan_plan.py` 51, SP2). Finding 3: the layer above (SC8, STATUS row
5P.8). Yesterday's minors are also closed: `n_fallback` travels with the scenario table (SC2),
`run_real` writes the duration summary (`run.py` 215 to 216), duplicate-row guards exist in all three
loaders (tested), and SC10 and SC11 register the rounding and the prediction year.

**Scan options, second anchor, benchmark files (scope 2).** `scan_benchmark_saarland.md` separates
measured (setup, cost table) from modelled (the area-factor-135 scaling paragraph) and labels the
candidates detected; its JSON matches the quota log row of 2026-12-01 (net bytes 9,100,329,870).
`benchmark_out_path` keeps the committed Bremen path for Bremen, state-suffixes every other state and
lets an explicit `--out` win (`scan_cli.py` 33 to 49, five tests); `git diff` shows the committed
Bremen file untouched. The Saarland-anchored projection of the Saarland plan is 9.10 GB at the file's
own two decimals (CSV row state, Saarland, Saarland).

**Design document and planning CSV (scope 3).** I reproduced the Bayern row from the planner on both
anchors, Hamburg and Saarland from the planner, and every aggregate row of the document from the CSV;
the whole CSV reproduces byte-identically from the two committed benchmark files and the Natural
Earth boundary. The anchor-disagreement percentages (31, 41, 16 and 62 percent) and the 44 percent
cross-check recompute from the two benchmark files. Measured and planning quantities are labelled
throughout, option D is honestly not costed and names what a variant would have to measure, the
writing rules hold (no dash punctuation; every number names its file), and the scope rule holds:
transparent grid, no site coordinates, no ranking, no grid infrastructure anywhere in the menu.

**Market figures (scope 4).** The figures and their data tables contain national monthly aggregates
only (checked the headers of all three `figure_data_*.csv`; months 2018-10 to 2026-10, 97 rows, no
site column). Partial months are excluded in both inputs (`figures.py` 138 to 155, tested). The
markings use the registered constants: switch 2025-10-01 and crisis window 2021-09 to 2023-06
(`bo.market.config` 47, 99; A84, plan 7.6), the cap change labelled as delivery day 2022-05-11 with
the trading day named in the confounder list of `bo.market.link`. The captions follow the committed
verdict rather than assuming it: `sentence_rule_met` is read from the coefficient table, the swapped
test proves the caption follows it, and the rendered SVGs carry "no causal claim", "not a causal
effect" and "spans zero for every metric in both samples", consistent with
`results/market/association_note.md`. The attribution lines match `docs/data_sources.md` (lines 48
and 74). No dash punctuation in captions or SVGs (tested). STATUS row 6P.3's numbers trace: 13
collected tests, 384 MW to 4,862 MW, `make figures-market` wired.

**Register and STATUS (scopes 5 and 6).** SC7 to SC11 match the code they register, and every number
in them cites a file. SP3's anchor-disagreement numbers recompute from the two benchmark files.
STATUS rows R.3, 5P.7, 5P.8 and 6P.3 check out number by number against the files they name (the NE
zip is 14,909,524 bytes; `german_states()` loads 16 states; the suite counts are confirmed; the
Saarland cost figures match the benchmark and the planner), with the two exceptions of finding 16.
The superseded note on 5P.2 is correct: I reproduced 1,023 tiles, 1,770.17 GB, 82.0 h and 237,615 PU
(Bremen anchor) and 1,226.43 GB, 48.3 h, 200,325 PU (Saarland anchor) from the planner and the CSV.

### Findings (continued from 2026-11-30)

**12. Major. Plan 7.5's remaining secondary outcomes are neither implemented nor registered as a
deferred task.** The plan lists five secondary outcomes (`docs/analysis_plan.md` 267 to 273): against
the 33.9 GW / 98.8 GWh set (implemented), 2025 flows against commitments, 2024 against the latest
revision of the 2024 survey, the gap G = commitments minus U with its interval, registry "In Planung"
capacity and U(t) by state. `pipeline_gap_rho` (`uncertainty.py` 402 to 452) writes only rho; the
Monte Carlo bands have no state dimension (`stock_band_table`, 380 to 399). STATUS row 5P.8 logs
"plan 7.5 secondary outcomes (gap G, flows, U(t) by state) not implemented": three of the five, no
owner, and nothing in `docs/assumptions.md`. Before the real Phase 5 H4 report: implement them or
register the deferral with the complete list and an owner, the same closure finding 3 demanded for
the primary outcome.

**13. Minor. `recall_at` interpolates without sorting or checking the size grid.**
`stock.recall_at` (`stock.py` 180 to 198) calls `np.interp` on the per-technology curve in file
order, and neither `load_recall_curve` (113 to 141) nor `select_primary_recall_curve` (144 to 177)
checks ascending size; an unsorted curve file silently mis-corrects because `np.interp` requires
increasing xp. The wired producer writes ascending grids and `_curve_bands` sorts
(`uncertainty.py` 209), so no wrong number is possible today; one sort or one guard closes it.

**14. Minor. The promised exploratory label on the secondary rho cells is missing.** SC8
(`docs/assumptions.md` 312) promises "the exploratory flag" and plan Section 10 (line 332) asks
secondary results be "labelled exploratory"; `pipeline_gap_rho` marks them only by `is_primary` =
False and `level` = 0.95 (`uncertainty.py` 442 to 451). Derivable, but not the stated label.

**15. Minor. SP3's "exactly" overstates one cross-check.** The Saarland-anchored plan of Saarland
projects 9,100,948,397 bytes against the measured 9,100,329,870 (the row state, Saarland, Saarland of
`results/imagery/scan_design_options_planning.csv`; the JSON block of
`results/imagery/scan_benchmark_saarland.md`): 0.007 percent apart, because the benchmark file's
area is rounded to 2,654 km2 while the planner computes 2,654.18. Identical at the file's two
decimals, not exact. One word.

**16. Minor. Two test counts in STATUS row 5P.7 are off by one.** The row says "6 tests" for the
`--out` change; `tests/test_scan_cli.py` holds 5. It says "32 scan tests green"; the three scan test
files collect and pass 31 (19 in `test_scan_plan.py`, 7 in `test_scan_options.py`, 5 in
`test_scan_cli.py`, no parametrization). Every other number in the row traces.

**17. Minor. The Phase 5 overview row still quotes the superseded demo as the current projection.**
`docs/STATUS.md` line 15 says a 12-month national scan "projects about 208,116 PU ... or about
1,767 GB"; those are the synthetic Germany-sized box figures that row 5P.2's superseded note replaces
with 1,770.17 GB and 237,615 PU on the real boundary (both reproduced by me). The conclusion (both
caps far exceeded) is unchanged; the current-tense overview should carry the real-boundary numbers.

**18. Minor. The planning CSV's producing command is recorded nowhere and the default run shrinks
it.** `results/imagery/scan_design_options_planning.csv` holds both anchors (42 rows), but the module
default writes only the Bremen anchor to the same path (`scan_options.py` 42, 157 to 171), and no
Makefile target exists (only `scan` and `scan-plan`). A plain rerun would silently drop the Saarland
anchor the design document quotes. The two-anchor rerun reproduces the file byte-identically
(verified); record the command with `--bench2` or add a target (rule 10).

**19. Minor. The figures' byte-identical rerun has no test.** `tests/test_market_figures.py` writes
each figure once (smoke, 273 to 289) and never compares two runs; the mechanism (fixed
`svg.hashsalt`, `metadata={"Date": None}`) is a code comment (`figures.py` 391 to 397, 464 to 470). I
verified byte-identity by hashing before and after a rerun; a two-line test would pin it against
matplotlib changes.

### Addendum verdict

**Sign-off, conditional on finding 12 before the real Phase 5 H4 report.** Nothing in today's
additions can produce a wrong or rule-breaking published number today: the real scenario run refuses
on its eight missing inputs, the planner refuses over-budget plans and writes nothing when it does,
the committed Bremen anchor is untouched and cannot be clobbered, the figures state the committed
descriptive verdict with the sentence rule not met, and every number I could trace (planner rows,
CSV aggregates, anchor disagreement, benchmark counters, suite counts, register rows) traces to a
committed file, with the exceptions of findings 15 and 16. The plan 7.5 uncertainty layer implements
the formula, the four draw sources, rho, the decision rule and the interval levels exactly as
pre-registered and closes all three majors of 2026-11-30; the scan design menu is honest about
measured versus modelled and about what is not costed at all. Fix or register finding 12, and carry
findings 13 to 19 into the Phase 5 report.

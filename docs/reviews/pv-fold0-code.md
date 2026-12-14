# Review: PV-track fold-0 one-shot runner, before any real run

Reviewer: red-team-reviewer, 2026-12-13. Branch `backup/dl-pv-track-2026-12-12`, working tree as found.
Scope: `src/bo/dl/pv_fold0.py`, `tests/test_pv_fold0.py`, `results/dl/pv_fold0_requirements.csv`, against
`docs/analysis_plan.md` 17.3 to 17.5, Section 13 rows DV-PV1, DV-PV1b to DV-PV1f and the row of 2026-12-13 "Before the
PV fold-0 run" (readings 1 to 6), `docs/dl_eval_protocol.md` 5.3 and 5.4.7, `CLAUDE.md`.
Not done: no `run --author-go`, `manifest --author-go`, `release` or `fold0-sample --author-go`; no fold-0 imagery,
fold-0 label answer or fold-0 registry date was read. Coordinates of fold-0 queue sites and of the frozen candidate
list were used once for a distance count (F-B2), the same identity data the `requirements` command already reads.

## What was run

| Command | Result |
|---|---|
| `uv run pytest tests/test_pv_fold0.py -m "not slow"` | 35 passed, 1 deselected (32 s) |
| `uv run pytest tests/test_pv_fold0.py -m slow` (`test_load_eval_dry_reads_no_fold0_site`, real loaders, dry mode) | 1 passed |
| `make lint` | All checks passed |
| `requirements(write=False)` recomputed | identical to `results/dl/pv_fold0_requirements.csv` (all 17 items) |
| Quota log by stage (`results/imagery/quota_log.csv`, stages `dl_pv_ee*`) | `dl_pv_ee_req` 404 sites 64.93 EECU-h, `dl_pv_ee_topup` 59 sites 9.48 EECU-h; 0.1607 EECU-h per site in both stages; 74.41 over 463 |
| Distance count, eligible secondary-sample candidates to fold-0 queue sites | within 300 m: 14 class A, 26 N_lookalike; within 1 km: 24 class A |

## Answers to the eight checks

1. **17.5 and readings 1 to 6.** Training sets, run indices (SC and GB r = 20 to 24, PT r = 20 to 22), four
   early-stopping fits per run with refit at the median best epoch rounded half up (`train_transformer`, :584-609;
   `d8r_fold0.median_epoch`), one encoder pretrained on all folds 1 to 4 manifest imagery with clip 6 (:612-624, :1405),
   GBt tuning by leave-one-development-fold-out with the 17.2 criterion and tie rule (`pv.tune_gb`, guard at :647-651),
   thresholds recomputed on fold 0, both populations, 17.3 metrics, Holm over the four readings with Task A p = 1 after a
   stop (:1259-1301), the per-population AP stop (:1027-1030) and reading (4) (PT own early stopping) match the text.
   Deviations or unwritten choices: F-B2, F-M2, F-M3, F-M4, F-m1, F-m2, F-m9, F-m10.
2. **Fold-0 isolation.** Dry mode cannot reach fold 0: `assert_may_read` (:281-286) on every evaluation loader,
   `read_fold0_sample` refuses in dry mode (:709-713), `eval_labels` uses ai_v3 on the stand-in fold (:755-763); the slow
   test with the real loaders passes. Training uses `pv.load_arrays` on manifest ids, which calls `assert_dev_only`.
   In the real path `load_eval` is called once (:1465), after the `freeze_written` and `fold0_scoring` rows (:1456,
   :1462). Before the `started` row, preflight hashes the sample file and shards (`check_sample_manifest`) and reads
   only key columns of the label store (`author_pass1_ids`); no answer or pixel is read. Refusals are logged and do not
   consume the shot. One risk remains: a late failure consumes it (F-M1).
3. **Circularity.** No registry date column is read before `registry_dates` (:1553). `load_registry_pv` asserts
   no date columns; `read_registry_dates` holds the allow-list. The fold-0 hash lock is weaker than it looks (F-m3).
4. **DV-PV1f and DV-PV1e.** DV-PV1f is implemented for queue sites with registry technology battery: nearest ground-PV
   unit within 300 m of any status, otherwise excluded and counted (:857-862, :1181-1182, tested). DV-PV1e is computed
   on the primary cohort (:1217-1232), but the reading ignores it (F-M2).
5. **Withholding.** On any fired stop every fold-0 table goes to `data/processed/dl/pv_fold0/withheld/`; the public
   meta names rule, population and arm only, without readings, counts or values (:1573, :1594-1598); the log note names
   rules only. Exception text in `failed` rows is the only open channel (F-m8).
6. **Scope.** Tracked outputs are aggregates; per-site predictions, detections, monthly probabilities and the full meta
   go to the private store; no coordinate is written to a tracked file. The dry-run output directory is not restricted
   to untracked locations (F-m5).
7. **Requirements.** 82 fold-0 queue sites, 82 with a first author pass-1 label, 82 in the D4 cache and chip store,
   172 sample sites (40 + 40 + 16 + 1 + 50 + 25), 27.64 EECU-h = 172 x 0.1607 reproduced. The 0.1402 summary rate
   divides the 404-site main-stage EECU-h by 463 sites, so it is a mis-division rather than a separate rate (F-m7).
8. **Tests and lint.** Pass (table above). The real `author_labels` path is not exercised by any test (it is replaced
   by `_boom` everywhere), see F-M1.

## Blocking

**F-B1 The readings row that governs the run is not hash-pinned.** `DV_ROWS_PATTERN` (`src/bo/dl/pv_fold0.py:112`)
matches only Section 13 rows dated 2026-12-12 that contain `**DV-PV1`; the test asserts exactly 6 rows
(`tests/test_pv_fold0.py:147`). The row of 2026-12-13 "Before the PV fold-0 run: how 17.5 is applied" (readings 1 to
6, `docs/analysis_plan.md:429`) is not covered by `check_pins`, by the Section 17 freeze hash or by the protocol pin.
It can change before, during or after the run without a refusal, and the run record (`model_freeze.json`, meta)
does not hold its hash. The row itself says the author may still change readings 1 to 6 before the go.
*Fix.* After the author settles readings 1 to 6 and the answers to this review, pin the 2026-12-13 row and any later
row that governs the PV fold-0 run (for example, a pattern on `17.5 (PV fold-0 run)` in the section column), record
its hash in `model_freeze.json` and the meta, check it at `start`, `freeze_written` and `completed`, and extend
`test_pins_match_current_files` to count the pinned rows.

**F-B2 The confirmatory lead readings pool both 17.5 populations, without a written rule, and the pool holds the same
parks twice.** `_finish` builds one lead frame over `base`, which holds both populations (:1552-1561, `lead_frame`
:1178-1188). `primary_readings` then reads L_R and L_C from that pooled frame as confirmatory (:1271-1272). The design
note says "Holm on the primary only" (:1615), which is true for Task A only. Neither 17.5 nor readings 1 to 6 say
which population the fold-0 lead uses. By the 17.5 sizes the pool will be mostly the PV1 sample (up to 97 class A
sites), whose timing is "not validated" (17.4). Duplicates: of the eligible candidates, 14 class A sites lie within
300 m of a fold-0 queue site and 24 within 1 km (distance count above). The 20 to 100 MW cell (16) and the >= 100 MW
cell (1) are drawn in full, so some of these sites will be in the sample. A queue ground-PV site and a class A
polygon at the same park then enter the NPMLE twice, with correlated D and overlapping registry references.
`build_eval_table` only rejects duplicate `pv_id` (:830).
*Fix.* Before the go, write in the plan which fold-0 sites form the confirmatory lead cohort: primary population only,
pooled, or pooled with the queue cell as a stratum. Implement exactly that. In any pooled cell, collapse sites that
share a registry reference or lie within 300 m of each other into one lead row, keeping the queue row because it
carries the author's timing validation, and report the number collapsed. Add a test with a duplicated park.

## Major

**F-M1 A failure after `fold0_scoring` consumes the shot, and several failure points are not checked in preflight.**
After the `fold0_scoring` row, `recover` refuses (:1632-1633), so any exception in `load_eval` or `_finish` turns the
next attempt into a second fold-0 evaluation (protocol 5.3). That covers `author_labels`/`primary_labels` schema or
uniqueness errors, the NPMLE and `diag_cell` fits, and missing chip-store attributes for the acquisition cues. The
same holds if `pv.read_registry_dates` refuses because the *development* detection freeze
(`pv.DET_FREEZE`/`pv.DETECTIONS`, `src/bo/dl/pv.py:1874-1877`) no longer matches, which preflight does not check.
Only the predictions and monthly probabilities are saved before `_finish` (:1496-1498). `ev.table` and the Task B
targets are not saved, so tables cannot be completed without reading fold 0 again. The real `author_labels` path has
no test.
*Fix.* (a) In preflight, without reading answers: check that the dev detection freeze matches. Check that
`pv_freeze_checks.csv`, the OSM solar file, the exposure list and every fold-0 chip-store attribute used by
`acquisition_cues` exist. Run the structural checks of `primary_labels` (one author id, schema version, unique first
pass-1 key) on key columns only. (b) Write `ev.table` and `ev.taskb_targets` to the private store right after
`load_eval`. Add a `finish` command that rebuilds every table from the frozen private artefacts only, without new
scoring. Pre-register in the plan that such a completion is not a second evaluation. (c) Run the full,
non-`--quick` dry run on the real stand-in fold once and keep its meta, so post-scoring code has run at full size.

**F-M2 DV-PV1e is computed but does not govern the confirmatory lead reading.** When `tail_not_identified` fires,
`reading_lead` still uses the NPMLE median that DV-PV1e says "must not be read as an estimate" (:1213-1216,
:1294-1296). The runner then appends "; reported as a bound" (:1297-1298), so a result can read "supported;
reported as a bound" even when the bound (`median_given_le_max_bound`) is below 1 month.
*Fix.* Write the rule before the go and implement it. Proposed rule: if the flag fires, "supported" requires the bound
median >= 1 and its adjusted lower bound > 0. "Evidence against" stays on the identified quantities (P(L <= 0)).
Otherwise the result is "inconclusive (tail not identified)". Add a test where the flag fires and the median is >= 1
but the bound is < 1.

**F-M3 The protocol 5.4.7 macro F1 stop is checked on a narrower set than written.** The rule is "on fold 0 with
n >= 10, any arm reaches macro F1 >= 0.95". The runner checks it only on the `primary_confuser_negatives` set of each
population (:1027-1034). The pooled set (with N_random in the secondary sample), which is more likely to reach 0.95,
is never checked. Using the highest single run rather than the run mean is stricter, but it is not written in the
plan (only in `DESIGN_NOTES`).
*Fix.* Evaluate the F1 rule on every Task A set of each 17.5 population with n >= 10 (at least
`pooled_negatives` and `primary_confuser_negatives`) and fire on any of them. In the readings row, write that the AP
rule uses the 17.3 primary (confuser) set of each population, and that F1 uses the highest single run.

**F-M4 Disclosure: the PV fold-0 rules were written after the D8r fold-0 one-shot on the same 82 queue sites, and the
protocol 5.3 refusal is applied per track.** `results/dl/fold0_runs.csv` holds a D8r `completed` row (2026-12-12
21:03 UTC), and `results/dl/d8r_fold0_*.csv` exist. The 2026-12-13 readings row lists "development results seen" and
does not state whether the D8r fold-0 outcome on these sites was known to its writer (protocol 5.5). Protocol 5.3
says the scorer refuses "if `results/dl/fold0_runs.csv` already holds a `completed` row". `blocking_rows` reads that
per attempt prefix (:195-210, tested at `tests/test_pv_fold0.py:94-101`), and no plan row records that reading.
*Fix.* Add to the readings row (or a new row): the per-track reading of the completed-row rule, and whether the D8r
fold-0 tables had been opened by the writer of readings 1 to 6 and of DV-PV1e/f. If they had, state that in the
write-up next to every fold-0 PV number.

## Minor

**F-m1 Timing stop on SC only.** `taskb_exact_stop` (:1154-1165) checks SC at tau 0.5. Protocol 5.4.7 says "any
arm". *Fix.* Also check PT at tau 0.5 (struct).

**F-m2 Reading (6) text and code differ.** The row says tables "of the affected population" are withheld. The code
withholds every fold-0 table, including Task B and the lead (:1573). The code matches DV-PV1b ("before any fold-0
number is reported"). *Fix.* Change the row to "every fold-0 table".

**F-m3 The fold-0 detection lock checks itself.** `registry_dates` compares a hash computed from the file seconds
earlier, in the same process (:1540, :1553, :1173). The lead is then built from the in-memory `det`, not from the
hashed file (:1559). The order is enforced, but the hash adds little. *Fix.* Re-read the detections from `det_path`
for `lead_frame`, and write the detection hash to the run log note before the date read.

**F-m4 Release checks little.** `release` (:1642-1667) accepts any non-empty file as the audit, writes no log row and
leaves the public meta without counts and readings. *Fix.* Require the audit under `docs/reviews/` and mentioning the
attempt id, append a log row (or a note on a `completed` row), and add the readings to the meta on release.

**F-m5 The dry-run directory may sit inside the repository.** Preflight only refuses `results/` and the real
locations (:1314-1317). A dry run into, say, `docs/` writes per-site predictions and detections of the stand-in fold
into tracked paths. *Fix.* Require `--out-dir` outside `paths.REPO_ROOT`, or under the data symlinks.

**F-m6 Rehearsal rows do not reach the shared log.** Protocol 5.3 asks for `rehearsal` rows in
`results/dl/fold0_runs.csv`. The dry run writes them to `<out-dir>/fold0_runs.csv` (`dry_mode`, :275-278). *Fix.*
Append the rehearsal rows to the shared log as well (they do not block), or record the full rehearsal (F-M1 c) in
a plan row.

**F-m7 Requirements: rate note and January demand.** The 0.1402 row is the main-stage EECU-h (404 sites) divided
by 463 sites. Both stages give 0.1607 per site, so the "lower bound" is a mis-division rather than a measured rate.
All quota-log rows are logged estimates. `results/dl/pv2_fetch_summary.csv` also lists 137 PV2 sites left for
January, about 22.0 EECU-h at 0.1607, so the January demand is about 49.7 EECU-h before the planned context-matched
negatives (DV-PV1 (e)). *Fix.* Drop the 0.1402 row or relabel it, and add the competing January demand to the table.

**F-m8 Exception text in `failed` rows.** `run` logs `f"{type(e).__name__}: {e}"` (:1355) for failures after
fold-0 scoring. A message could carry a fold-0 id or value into the tracked log. *Fix.* After `fold0_scoring`, log the
exception type and stage only, and send the message to the private store.

**F-m9 Step-1 exclusion uses the ai_v3 exposure list for author labels.** `author_labels` excludes ids in
`d9.exposed_ids()` as well as the author's own `registry_date_exposed` flag (:750). This is conservative but not
written. *Fix.* State it in the readings row.

**F-m10 Small-population stop rules.** The AP, |SC minus GBt| and cue rules have no minimum n (17.3, as written).
On the fold-0 queue population, with about two confuser negatives above the threshold, they can fire by noise and
withhold every table. On the development folds the AP rule fired for SC, PT and GBt on the PV1-dominated population
(`results/dl/pv_meta.json`). The secondary sample has the same design, so a stop and the mandatory audit are likely.
*Fix.* No code change. The author should plan the audit before the go.

## Verdict

**Fix first.** Blocking: F-B1 (pin the readings row and its successors), F-B2 (write and implement the fold-0 lead
cohort, and collapse duplicate parks). Before the go I also recommend F-M1 (preflight, saved evaluation table, full
rehearsal) and F-M2 (DV-PV1e reading rule), because either can change or burn the one-shot result. The isolation,
circularity and withholding mechanics are sound as tested.

## Re-review 2026-12-13

Reviewer: red-team-reviewer (not the builder), same branch, working tree as found. Not done: no `run --author-go`,
`manifest --author-go`, `release` or `fold0-sample --author-go`; no fold-0 imagery, fold-0 label answer or fold-0
registry date was read; no network. Registry dates were read for the stand-in fold 4 only (development data), to
recompute the dry-run lead.

### What was run

| Command | Result |
|---|---|
| `uv run pytest tests/test_pv_fold0.py -m "slow or not slow"` | 49 passed (including the slow `test_load_eval_dry_reads_no_fold0_site`), exit 0 |
| `make lint` | All checks passed |
| `uv run python -m bo.dl.pv_fold0 check` | passes: 8 governing rows, hashes equal `GOVERNING_ROWS_PINNED`, protocol hash pinned, 0 blocking PV rows, 82/82 fold-0 queue sites with an author pass-1 label, secondary sample not drawn |
| `requirements(write=False)` recomputed | identical to `results/dl/pv_fold0_requirements.csv` (19 items; 0.1607 EECU-h per site, 27.64 + 22.02 = 49.66 EECU-h January demand) |
| Dry-run code identity | `code_sha256` of `pv_fold0.py` in the dry-run model freeze equals the current file after reverting only the row-(6) re-pin (hash and comment); `governing_rows_sha256` of the dry run equals the current rows with only the row-(6) wording reverted. Every other hashed code file is unchanged. The dry run therefore exercised the current code. |
| Dry-run lead recomputed from the frozen dry-run artefacts with the current `lead_frame` | 86 lead rows, 0 collapsed (closest pair 1.47 km), 0 without reference; L_R primary cohort n = 35 (32 PV1 rows, 3 queue rows), median 3.87 months, as in the withheld lead table |

### (a) Pins
The 2026-12-13 readings row and the amendment row (both "(PV fold-0 run)" in the section column) and DV-PV1, DV-PV1b to
DV-PV1f are pinned row by row (`src/bo/dl/pv_fold0.py:113-124`). The hash is checked at `start` (preflight), at
`freeze_written` (`:1686`, stored in `model_freeze.json`), at `completed` (`:1848`) and by `finish` (`:1942`), and
is written to both metas (`:1870`). Edit, removal and an added governing row refuse; an unrelated later row does not
(`tests/test_pv_fold0.py:144-180`). Closed.

### (b) Full-size dry run (`data/processed/dl/pv_fold0_dryrun/`, working copy in the session scratchpad)
* Configuration: `config_frozen: true` (SC r 20 to 24, PT r 20 to 22, GBt, GB-mask, GB-cues r 20 to 24; B = 2000,
  primary contrast B = 10,000 with 10 MCSE repeats, lead B = 2000), train folds 1 to 3, evaluation fold 4, 9443 s
  total (`runtimes_s`). Full configuration confirmed.
* Stops: AP >= 0.99 and macro F1 >= 0.95 fired for SC and PT (value 1.0) and GBt on the queue population, and for
  SC, PT and GBt (AP) on the PV1 population; the macro F1 rule was evaluated on all seven Task A sets per population
  (reading (9)); the timing stop was evaluated for SC and PT and was inert (n = 6). All eight tables went to
  `private/withheld/`; the public meta has rule, population, arm and set only (no counts, readings or values); the
  log note names rules only. Task A p = 1 and "not read (stop rule fired)"; the lead ran. Behaviour as written.
* Lead: pooled cohort, DV-PV1e flag not fired, reported as point; L_R "supported" (Holm p 0.004), L_C
  "inconclusive". Collapse ran at full size with nothing to collapse.
* Isolation: evaluation table holds fold 4 only; `results/dl/` gained no `pv_fold0_*` file other than the
  requirements table; `data/processed/dl/pv_fold0/` and `data/checkpoints/pv_fold0/` do not exist; the shared log
  holds two `rehearsal` rows for attempt `pv-0fd9e1e46f` and no blocking PV row.

### Closure table

| Finding | Status | Evidence |
|---|---|---|
| F-B1 governing row not pinned | Closed | see (a) |
| F-B2 pooled lead, duplicate parks | Closed | plan reading (7) (`docs/analysis_plan.md:430`); `collapse_parks` `:1213-1248` (300 m pairs and shared references, union-find, queue row kept, count returned), `lead_frame` `:1251-1267`, populations as exploratory strata `:1371-1375`; test `tests/test_pv_fold0.py:380` |
| F-M1 late failure burns the shot | Mostly closed; residual R2-M2 | (a) `preflight_inputs` `:1483-1520` (dev detection freeze, files, chip-store cue attributes, `label_structure`); (b) evaluation table and Task B targets written right after `load_eval` (`:1709-1712`), `finish` `:1934-1963` from frozen artefacts, reading (10); (c) full dry run, see (b) |
| F-M2 DV-PV1e does not govern | Closed | reading (8); `reading_lead_tail` `:1296-1306`, `bound_median_p` `:1273-1293`, Holm uses the bound p when the flag fires (`:1414-1418`); test `:543` |
| F-M3 F1 stop on narrow set | Closed | reading (9); `:1061-1068`; test `:584` |
| F-M4 disclosure, per-track rule | Closed | reading (11) |
| F-m1 timing stop SC only | Closed | `:1823-1825`; test `:576` |
| F-m2 reading (6) wording | Closed | row now says "every fold-0 table" (re-pinned, wording only, verified above) |
| F-m3 detection lock | Partly closed | detections re-read from the hashed file (`:1820`); the hash reaches the run log only in the final `completed`/`stopped` note, not before the date read |
| F-m4 release | Closed | `:1966-2004` (audit under `docs/reviews/`, names the attempt, log row, meta completed); test `:211` |
| F-m5 dry-run location | Closed | `check_dry_location` `:1523-1535`; test `:234` |
| F-m6 rehearsal rows | Closed | `_event` `:313-320`; rows 6 and 7 of `results/dl/fold0_runs.csv` |
| F-m7 requirements | Closed | recomputed identical; 0.1402 row gone, January demand added |
| F-m8 exception text | Closed | `safe_note` `:1588-1596`; test `:251` |
| F-m9 exposure-list exclusion | Partly closed | stated in `DESIGN_NOTES` (`:1914`) only, not in readings (1) to (11) |
| F-m10 small-population stops | Acknowledged | `docs/RESUME.md` says a stop is expected; see R2-M3 |

### New findings

**R2-M1 (important) One DV-PV1f row moves the pooled confirmatory lead median by a factor of 2.7 in the dry run.**
In the stand-in lead frame, one queue row with registry technology battery (DV-PV1f nearest-unit reference,
`registry_sampled` False, so untruncated, `src/bo/dl/pv_fold0.py:841`) has an observed L_R of about 74 months
(detected in 2020, nearest ground-PV unit registered about six years later). With it the pooled L_R NPMLE median is
3.87 months (n = 35); without it 1.42 (n = 34), the same as the PV1 stratum alone (1.42, n = 32). The reading did not
change here, but on fold 0 a single untruncated long lead from a nearest-unit reference can carry a "supported"
median. The nearest-unit rule (any status) can pair a battery site with a later, different PV unit.
*Fix.* Before the go (the rows are pinned, so with a re-pin): pre-register an exploratory sensitivity row "primary
cohort without DV-PV1f rows" (and the count of untruncated rows), and state in the write-up that the confirmatory
median is reported next to it. Optionally add an influence check (largest change of the median from dropping one
row). No change to the confirmatory rule is needed.

**R2-M2 (important) Residual F-M1: the fold-0 sample shards are checked for presence and hash only.**
`load_sample_arrays` runs `pv.check_shard` (source, month axis, shape, dtype) inside `load_eval` (`:762-771`), after
the `fold0_scoring` row and before the evaluation table is saved. `gb_feature_sets` reads the shard scalars
`s1_relative_orbit` and `s1_direction` (`pv.acquisition_cues`, `src/bo/dl/pv.py:1421-1425`) after transformer
scoring and before the predictions are saved (`:1728-1737`). A malformed or older-format shard therefore fails after
the shot is consumed with no frozen predictions, and `finish` refuses (`load_scored`, `:1748-1750`). Preflight checks
only `check_sample_manifest` (`:378-396`). Also, `label_structure` checks `schema_version` on the evaluation items
only (`:1471-1474`), while `primary_labels` refuses on any author row (`src/bo/models/targets.py:143-145`); all rows
are schema 4 today, so this part is latent.
*Fix.* In preflight (or in `manifest`): for each sample shard read the npz member headers and scalars only (source,
months, `x`/`mask` shape and dtype via the `.npy` header, presence of the two acquisition scalars), no pixel array.
Save the transformer predictions and monthly probabilities before `gb_feature_sets` is called on the evaluation set.
Check `schema_version` over all author label rows, as `primary_labels` does.

**R2-M3 (important, decision for the author) The rehearsal predicts that the one shot ends in a stop.**
On the stand-in fold SC and PT reach run-mean AP 1.0 and highest-run macro F1 1.0 on the queue confuser set (n = 32)
and on every PV1-sample set (n = 100 to 113); the 1-5 MW recall rule also fired for SC and PT (n = 28). This matches
the development stop and `docs/reviews/pv-leakage-audit.md` ("easy population"). The real run will most likely
withhold every table until a second audit. Not a code defect.
*Fix.* No code change. The author should give the go knowing this, with the fold-0 audit planned (F-m10).

**R2-m1 (minor) The pooled lead is in practice a PV1-sample lead.** In the dry run 32 of 35 L_R rows and 37 of 40 L_C
rows come from the PV1 sample, whose timing is not validated; the timing gate rests on 6 queue step-1 targets.
Reading (7) allows this. *Fix.* Report the source shares (already in `primary_cohort_by_source`) next to every
confirmatory lead number in the write-up.

**R2-m2 (minor) `finish` does not prove that the frozen artefacts are the ones written at scoring.** No hash of
`SCORED_ARTEFACTS` is logged when they are written (`:1710-1740`); `finish` does not compare the source-probe
checkpoint to `source_probe_sha256` in the freeze, does not compare re-decoded detections with the renamed partial
file (`:1959-1961`), and logs nothing if it fails itself. It never rescores (confirmed: `load_scored` reads only
saved files; test `:768-796` replaces every loader and scorer). *Fix.* Write a JSON of artefact hashes plus a log note
right after the predictions are saved; in `finish`, refuse on any mismatch, refuse if new detections differ from a
partial file, and log `failed` on its own errors.

**R2-m3 (minor) A population whose confuser set is not estimable skips every stop rule.** `evaluate_population`
returns before the macro F1 loop and the 1-5 MW rule when the primary confuser set has one class (`:1014-1018`).
*Fix.* Evaluate the remaining sets and rules before returning, or log the population's stop rules as "not evaluable".

**R2-m4 (minor) Effect of a Task B timing stop is not written.** `taska_stopped` is fixed before the timing stop is
appended (`:1810`, `:1823-1825`), so a timing stop withholds the tables but leaves Task A confirmatory and the lead
reading unchanged. Readings (6) and (9) do not say which readings a timing stop makes exploratory. *Fix.* One sentence
in the plan (and code if it changes), for example that a timing stop makes the lead readings exploratory.

**R2-m5 (minor) The real `author_labels` path still has no test.** It is replaced by `_boom` everywhere. The same
`primary_labels` path ran in the D8r fold-0 run. *Fix.* Test `author_labels` on a synthetic label store.

### Verdict

**Ready for the author's go.** No blocking finding. All blocking and major findings of the first review are
closed; F-M1 has the residual R2-M2, which I recommend fixing before the go because it is cheap and a failure there
would spend the shot with nothing frozen. R2-M1 needs a pre-registered sensitivity row before the go if the author
wants it covered by the pins. R2-M3 is an expectation, not a defect.

# Overnight log, 2026-12-10 to 2026-12-11 (deep learning track, local only)

The author is asleep. Jarvis continues the DL track autonomously. Nothing is committed or pushed.
Each step appends one entry here: time, what ran, result files, problems.

## Morning summary (read this first)

All overnight work is done. Nothing committed or pushed. Hourly snapshots in `~/Data/Power_Grid/backups/`.
All numbers are detected development evidence on folds 1 to 4; fold 0 never loaded.

1. **D6b** pool pretraining: no gain with all labels; +0.036 at 25 % labels, interval includes 0
   (`results/dl/d6b_cv_summary.csv`).
2. **D8** comparison (`results/dl/d8_contrasts.csv`): scratch transformer minus gradient boosting +0.061 macro
   F1 at 100 % labels, −0.018 at 25 % (inconclusive). The review shows the 100 % figure is NOT confirmatory
   (both sides were known before the pre-registration; lower bound 0.001 is within bootstrap noise).
   Pretraining: no gain at any label fraction, worse at 50 %. Sentinel-2 carries nearly all the signal
   (S1 only −0.120, S2 only −0.008).
3. **D9** per-month state head stopped at its pre-set gate: 34 starts and 33 completions in the ai_v3 labels,
   40 each needed (`results/dl/d9_feasibility.csv`). Code and tests ready, nothing trained.
4. **Review** `docs/reviews/dl-d8.md`: conditional sign-off, no blocker, no leakage, tables reproduce exactly,
   65 tests pass. Five major findings (M1 to M5). The plan rows of `docs/dl_plan.md` were corrected for M1 to
   M3 and the minor number mismatches.

**Decisions for the author**
* D9: label more development sites, adopt the retired ai_v2 labels (99 starts) through a deviation entry, or
  record D9 as not estimable.
* Before any commit (review M4): `results/dl/d7_pilot_benchmark.csv` holds full-precision coordinates, and
  `d7b_pool_benchmark.csv` and `d5_cv_predictions.csv` hold per-site rows. They belong in `data/processed/`,
  not `results/`.
* A confirmatory D8 needs a fresh pre-registration with 5 seeds and the tuned physics-feature detector
  (review M1, M2), or the write-up states the result as exploratory.
* Open D5 review items (M5): shortcut probe, two leakage tests, shared deny-list, DLA1 to DLA11 in
  `docs/assumptions.md`.

## Safety setup (00:07)

* Hourly snapshots of `src tests docs results app data/labels pyproject.toml uv.lock Makefile` to
  `~/Data/Power_Grid/backups/snap_YYYYMMDD_HHMM.tgz` (newest 24 kept; log `backups/snapshot.log`).
* `caffeinate` keeps the Mac awake for 12 h. The Mac must be on the charger: at 00:07 it ran on battery
  (52 %, about 1 h 12 min left). The shutdown of 19:15 was probably the battery.
* Agent jobs write each finished part at once and skip finished parts on restart.

## Queue

1. D8 comparison and ablations (running since about 23:55). Pre-registered in `docs/analysis_plan.md`.
2. Independent red-team review of the DL track D4 to D8 (outputs and spec only) to `docs/reviews/dl-d8.md`.
3. D9 monthly state head, only if it can be built without registry dates as inputs; otherwise a design note.
4. Morning summary at the top of this file.

Stops for the author, not done overnight: any commit or push, any paid service, any download above the
free quotas, fold-0 scoring of a DL model, edits to KICKOFF.md or CLAUDE.md.

## Entries

* 2026-12-10 ~19:15 laptop shut down; D6b interrupted. 21:45 D6b restarted; finished ~23:50
  (`results/dl/d6b_cv_summary.csv`, `docs/dl_plan.md` D6b row). Assumptions DL1 to DL3 added to
  `docs/assumptions.md` Part 17.
* 2026-12-10 ~23:55 D8 started.
* 2026-12-11 00:11 D8 agent launched its background runs (pre-registration and code written); waiting. Battery: 48%; discharging
* 2026-12-11 00:48 Charger connected: 18%; charging
* 2026-12-11 ~02:20 D8 finished, nothing cut, peak memory 3.77 GB. Numbers checked against
  `results/dl/d8_contrasts.csv` by the orchestrator. Primary contrast (pre-registered, `docs/analysis_plan.md`
  Section 14): scratch transformer minus gradient boosting +0.061 at 100 % labels (97.5 % block interval
  0.001 to 0.122), −0.018 at 25 % (−0.073 to 0.035). Clip confound (DL1) closed: clip changes nothing.
  Pool pretraining no gain at 10/25/100 %, worse at 50 % (−0.057, −0.088 to −0.025). S1 only −0.120 vs both;
  S2 only −0.008 (no measurable loss). Deviations: 3 seeds not 5; GB is the D5 same-cache model, untuned.
  Battery 95 %, charging.
* 2026-12-11 ~02:25 Started in parallel: red-team review of D4 to D8 (`docs/reviews/dl-d8.md`) and D9.
* 2026-12-11 D9 stopped at the feasibility gate (protocol 3.6, DLA11: at least 40 dated starts and 40 dated
  completions). ai_v3 development labels on folds 1 to 4 give 34 starts and 33 completions (battery 5 and 4,
  PV 29 and 29), `results/dl/d9_feasibility.csv`. No state head trained, no HMM comparison. Code and 22 tests
  exist (`src/bo/dl/d9.py`, `tests/test_dl_d9.py`); pre-registration `docs/analysis_plan.md` Section 15 (written
  after the label counts were seen, as it states). DECISION FOR THE AUTHOR: label more development sites, adopt
  the retired ai_v2 labels (99 starts) through a deviation entry, or leave D9 not estimable.
* 2026-12-11 Review of D4 to D8 done (`docs/reviews/dl-d8.md`): conditional sign-off, no blocker. Plan rows D6 and D8 corrected (parts count 156, D6 100 % interval, D8 primary not confirmatory, 50 % pool result). Queue complete; no further runs started.
* 2026-12-11 10:48 Author go for step 1 (cleanup: M4 file moves, M5 shortcut probe, leakage tests, deny-list, DLA register) and then step 2 (confirmatory D8 rerun, 5 seeds, tuned physics-feature detector, folds 1 to 4; fold-0 score only with a separate go). D9 decision deferred. Nothing to commit. Step 1 started.
* 2026-12-11 11:15 Step 1 done and checked: 3 per-site files moved to data/processed/dl/ (results/dl clean), guards and 19 tests added, DLA1 to DLA11 registered (Part 17b). Shortcut probe (results/dl/shortcut_probe.csv): best cue-only macro F1 0.455 vs transformer 0.678, no stop. Step 2 (D8r confirmatory, 5 new seeds, tuned physics-feature GB, folds 1 to 4) started; fold 0 not scored.
* 2026-12-11 While D8r runs: D10 write-up draft started (`docs/paper/dl_writeup_draft.md`, writer agent). Review
  m3 and m8 fixed in `docs/dl_plan.md` (PV MW basis named; frozen probe given as point estimates, pool above D6
  encoder in 3 of 4 splits). m7 rechecked (orchestrator, read-only): pool sites within 2/3/5/10 km of a fold-0
  site = 0/1/1/2, minimum 2.17 km. Only pretrained arms use the pool; the D8r scratch transformer does not, so
  m7 does not touch the D8r fold-0 configuration. m9 (`check_reused` in d8.py) left until D8r finishes, to avoid
  editing code it imports. STATUS rows R.39 and R.40 added.

## PV track (author go, 2026-12-11)

Goal: a deep learning result that works, for the author's application (IMC Deep Learning Researcher). Decision:
PV first (ground-mounted PV is resolvable at 10 m; small batteries are not); batteries only as a secondary
>= 20 MW result. Target fixed to what is visible (built PV vs no PV), never registry dates. Nothing committed.

Plan: PV1 label set from local registry + OSM Geofabrik extract (no download) -> PV2 Earth Engine fetch of
about 600 sites within the free quota and disk cap -> PV3 pre-registered "works" criteria, then training on
folds 1 to 4 (after D8r) -> PV4 monthly PV state and detection lead over the registry (dates used only
afterwards) -> fold-0 score with the author's go.

* PV1 started (registry-data-engineer).
* PV1 done (`docs/research/pv_labels.md`, `results/dl/pv1_label_summary.csv`): 7,350 OSM ground-mounted solar
  polygons >= 1 ha from the local extract; classes A (OSM + operational registry) 3,186, B 4,164, C 1,679;
  negatives 16,936 look-alikes + 4,000 random. Held out (fold-0 blocks, 2 km of fold-0 or queue sites): 5,822.
  Fetch list 600 (400 class A, 200 negatives). Limitation: only closed ways read, so multipolygon parks
  (often the largest) are missing: 1 site >= 100 MW in the list.
* PV2 Earth Engine fetch started: caps 65 EECU-h for the task, 120 EECU-h for December (48.7 used), stop
  below 3.0 GB free disk. Expect about 400 to 450 sites this month, the rest in January.
* 2026-12-11 12:07 Author: add the big parks. PV1b started: OSM multipolygon relations, supplement list of >= 20 MW and >= 100 MW parks (new files; PV2's list untouched). Their fetch follows PV2, within the free quota (January if December is used up).
* 2026-12-11 12:11 PV1b done: OSM relations add 311 polygons (13 >= 100 ha). Class A >= 100 MW is only 13 parks nationally, 11 of them held out by fold-0/queue rules; supplement list 74 rows (1 >= 100 MW, 23 at 20-100 MW, 50 large look-alikes), `results/dl/pv1b_label_summary.csv`. Fetch after PV2 within the free quota.
* 2026-12-11 12:23 DISK: free space fell to 461 MB (not project data: pv_ee 48 MB; system sleepimage 2.5 GB, Library/Caches 7.2 GB, Downloads 7.8 GB). PV2 fetch stopped itself at its 3 GB floor after 44 of 600 sites (results/dl/pv2_fetch_summary.csv). Ran 'uv cache prune' (unused package cache only). Author asked to free space; fetch resumes with 'uv run python -m bo.dl.pv_ee'.
* 2026-12-11 12:28 PV3-prep done: analysis_plan Section 17 pre-registered (Task A: PV recall at 5 % FPR, works = >= 0.80 with lower block bound >= 0.60; Task B: first PV month vs 29 ai_v3 dates, lead over registry after hash-freeze), code src/bo/dl/pv.py, 150 tests pass. Red-team review of the pre-registration started (docs/reviews/pv-prereg.md) before freeze. Training waits for: disk space, PV2 fetch, D8r.
* 2026-12-11 12:35 PV pre-registration review (docs/reviews/pv-prereg.md): fix first, 2 blockers (B1 lead step needs survival methods with censoring and both registry dates; B2 fold-0 sample drawn partly from development blocks), 8 major (easy positives and negatives, source probe, freeze hash scope, bar naming and multiplicity, minimum sample, temporal hold-out, timing check). Fix agent started; no PV model trained.
* 2026-12-11 12:55 PV pre-registration fixes done (analysis_plan 17.6, PVA10 to PVA16). Not fixed: author audits (20 label conflicts, 20 roof/car-park negatives); 12-month temporal hold-out not met, stated. FOUND (pre-existing, not changed): bo.timeline.h3._decision reads P(L<0) where the plan says P(L<=0); affects the committed Phase 4/step 6 H3 decision column, for the author and Max. Freeze waits for the PV2 fetch (disk) and D8r.
* 2026-12-11 13:40 D8r done (analysis_plan Section 16, results/dl/d8r_contrasts.csv, checked): transformer vs physics-feature GB, primary population, +0.027 at 100 % (97.5 % block interval -0.041 to 0.094) and -0.017 at 25 % (-0.069 to 0.033): inconclusive in both cells; non-inferior at 100 % (lower bound above -0.05). Against the old same-cache GB +0.082 (secondary): most of the D8 gap was the weak comparator.
* 2026-12-11 13:40 PV2 fetch resumed with the disk floor lowered from 3.0 to 2.0 GB (new --min-free-gb flag, default unchanged); remaining sites need about 0.45 GB. D8r finished, so memory is free.
* 2026-12-11 16:59 PV2 fetch ended at its task cap (64.93 of 65 EECU-h): 404 of 600 sites, 494 MB (results/dl/pv2_fetch_summary.csv). December EE total about 113.6 EECU-h (quota_log), own cap 120, free tier 150. Manifest floor NOT met (counted from the fetch list, nothing frozen): class A 271 < 300 (fold 1: 51, fold 2: 57 < 60); N_lookalike 66 and N_random 67 < 75. Short by about 29 class A (9 in fold 1, 3 in fold 2), 9 look-alikes, 8 random: about 50 sites, about 8 EECU-h. Waiting for the author: top up now (December total about 122, above own 120 cap, below free 150) or wait for the 1 January reset. caffeinate expired; laptop on battery.
* 2026-12-11 17:01 Author go: December Earth Engine total may go to 125 EECU-h. PV2 top-up started (pv_ee --topup, stage dl_pv_ee_topup, task cap 11 EECU-h, month cap 125): 59 sites chosen from the fixed fetch order by list fields only (A fold 1: 12, folds 2 to 4: 8 each; 12 look-alikes; 11 random). caffeinate restarted for 12 h.
* 2026-12-11 17:22 PV2 top-up done: 59 of 59 sites, 9.48 EECU-h; December EE total 123.11 EECU-h (author limit 125). PV1 with data: A 307 of 400 (folds 1-4: 63, 65, 70, 80), N_lookalike 78, N_random 78. 565 MB, 3.1 GB free. PV driver started (freeze, manifest, gb, pretrain, run, probe, summarise, decode, lead, readings).
* 2026-12-11 17:22 PV driver: stage 'freeze' done
* 2026-12-11 17:22 PV driver: stage 'manifest' done
* 2026-12-11 19:28 PV driver: stage 'gb' done
* 2026-12-11 19:29 DISK FULL: 873 MB free. Cause: macOS swap at 14.2 of 15.4 GB (memory pressure, mostly Chrome), plus a pending macOS update snapshot. Pretrain process (pid 46890) paused with SIGSTOP so no part is half-written; resume with 'kill -CONT 46890' once at least 3 GB is free.
* 2026-12-11 23:03 Restart: Mac rebooted at about 22:41 after the author freed space (13 GB free, swap 1.7 GB). Paused pretrain pid 46890 was lost with the reboot; no pv encoder had been written. All 60 gb parts and the freeze/manifest records intact. Driver, caffeinate (12 h) and hourly snapshot restarted; pretrain starts from scratch.
* 2026-12-11 23:03 PV driver: stage 'freeze' done
* 2026-12-11 23:04 PV driver: stage 'manifest' done
* 2026-12-11 23:04 PV driver: stage 'gb' done
* 2026-12-12 00:12 PV driver: stage 'pretrain' done
* 2026-12-12 01:24 Interim peek (author asked): pooled recall at 5 % FPR and AUC computed from the 9 finished sc parts vs gbt/gb_cues on the same splits, scratch script only, nothing written to results/. No stage, threshold or plan changed; the frozen Section 17 analysis is unaffected.
* 2026-12-12 03:39 PV driver: stage 'run' done
* 2026-12-12 03:39 PV driver: stage 'probe' done
* 2026-12-12 03:43 PV driver: stage 'summarise' failed, driver stopped
* 2026-12-12 03:43 PV STOP RULE (pre-registered, Section 17.3): summarise wrote no table. sc, pt and gbt all reach run-mean average precision >= 0.99 on primary_confuser_negatives (results/dl/pv_meta.json, status 'stopped for a leakage audit'). Source probe negatives AUC 0.551 'no flag' (results/dl/pv_source_probe.csv). decode, lead, readings NOT run; registry dates not read. Disk guard and caffeinate stopped. Leakage audit started (docs/reviews/pv-leakage-audit.md).
* 2026-12-12 04:03 PV leakage audit done (docs/reviews/pv-leakage-audit.md): verdict genuinely easy population, no leakage or fetch artefact found. AP >= 0.99 driven by PV1 class A positives; no arm reaches 0.99 within queue rows or queue+pool. Site context (2017 pre-build imagery) separates queue positives from confusers, AUC 0.944. Next steps need a recorded deviation and the author's decision; nothing changed.
* 2026-12-12 10:53 DV-PV1 recorded (analysis_plan Section 13, 2026-12-12; freeze hash unchanged). Task B decode and lead started as pre-registered.
* 2026-12-12 10:53 PV: stage 'decode' done
* 2026-12-12 11:11 DV-PV1b recorded after review docs/reviews/pv-dv1.md (fold-0 change withdrawn; post-hoc Task B false-detection check and caveat). No Task B output opened.
* 2026-12-12 11:13 PV: stage 'lead' done
* 2026-12-12 11:13 Task B results opened (after DV-PV1b). Step 1 (SC, tau 0.5, struct, 29 items): MdAE 0, share within 2 months 0.79 (0.67 to 0.93), H2 'supported', timing gate met (results/dl/pv_taskB_image.csv). Lead primary cohort: L_C median 2.79 months (1.23 to 3.74), L_R median 22.07 with no upper bound (q75 inf) (results/dl/pv_taskB_lead.csv); L_R point unstable, exploratory diagnosis started (pv_lead_diag). Readings wait for bo.dl.pv_dev.
* 2026-12-12 11:28 L_R diagnosis (docs/research/pv_lead_diagnostics.md, results/dl/pv_lead_diagnostics.csv, DV-PV1c): pooled 22.07 is the unidentified NPMLE tail (one untruncated censored queue site, weight 0.42; effective n 5.5 of 143). Conditional on leads <= 97 months: 3.6 months (1.8 to 4.9), exploratory. Pre-registered reading unchanged.
* 2026-12-12 11:47 pv_dev taskA, falsedet and readings done (results/dl/pv_dev_*.csv, pv_primary_readings.csv); make test 1017 passed.
* 2026-12-12 11:56 CORRECTION to the 2026-12-11 16:59 line: class A per-fold counts after the top-up are 72, 74, 81, 80 (307) per results/dl/pv_manifest_completeness.csv (review pv-results). Interim look of 01:24 disclosed in analysis_plan Section 13.
* 2026-12-12 12:21 Review fixes: label-selection check (pre-registered, late) gap 0.184 (0.111 to 0.269), not flagged, borderline (results/dl/pv_dev_label_selection.csv); timing tails: 3 of 29 SC struct items >24 months early (results/dl/pv_dev_taskB_timing_tails.csv); L_R without the unmatched queue row 3.61 (1.68 to 4.90), L_C 1.52 (1.16 to 3.48) (pv_lead_diagnostics.csv b2). Fig 4 shows L_R as a bound. Lint clean, 1021 tests. D10 write-up update started; remaining 17.3 items (FP/1000 km2, prevalence precision, calibration) being computed.
* 2026-12-12 12:29 Remaining 17.3 items computed late (results/dl/pv_dev_taskA_extra.csv): SC random-land FPR 0.052, FP per 1,000 km2 507 (modelled), precision at scan prevalence 0.021 (0.015 to 0.031, modelled); Brier 0.027, ECE10 0.022. Task A alone is not a national scanner. 1022 tests, lint clean.
* 2026-12-12 13:11 Write-up review fixes applied (docs/reviews/dl-writeup.md B1, M1 to M7, minors); DV-PV1d recorded (late computations; L_R reported as bound: median at least 3.61, lower 98.75 % bound 1.48, results/dl/pv_lead_diagnostics.csv); planned-site breakdown in pv_dev_taskB_false_detections.csv (0 of 14 confirmed by an image label); figs 3 and 4 updated. Re-review started (docs/reviews/pv-final.md).
* 2026-12-12 13:19 PV track signed off (docs/reviews/pv-final.md). O1 tail_not_identified flag (DV-PV1e), O3 test, O4 assumption A92, O5 wording done. D10 draft done. 1027 tests, lint clean. Waiting for the author: fold-0 go, O2 matching rule, January fetches, commit go.
* 2026-12-12 14:44 D8r fold-0 one-shot run started (author go 2026-12-12; code review docs/reviews/d8r-fold0-code.md go after I1 to I3, fixed; Section 13 rows recorded before the run). Log ~/Data/Power_Grid/runs/d8r_fold0.log.
* 2026-12-12 16:03 D8r fold-0 one-shot DONE (attempt d8r-3bd9da120f, results/dl/fold0_runs.csv; 4739 s; no stop fired, 16 checks inert by the recorded rule). Primary (65 sites, 27 blocks), SC minus GBp macro F1: 100 % -0.038 (97.5 % -0.172 to 0.110) inconclusive; 25 % -0.124 (-0.207 to -0.016) GB better (results/dl/d8r_fold0_contrasts.csv). Arm F1 100 %: SC 0.689, GBp 0.727; 25 %: SC 0.553, GBp 0.677 (d8r_fold0_summary.csv).
* 2026-12-12 17:24 D8r fold-0 results review: valid, signed off (docs/reviews/d8r-fold0-results.md). Wording corrected (development was inconclusive, not an advantage; intervals exclude retraining variance); Section 13 correction on the size-cell count. Write-up 5.2c added.

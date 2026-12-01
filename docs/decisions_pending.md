# Decisions pending for the author (2026-11-19)

The decided items below have been applied and logged in Section 13 of `docs/analysis_plan.md`; that section
is append-only, and its row hashes are in `results/timeline/analysis_plan_deviation_hashes.csv`. The v1 hash
in `results/timeline/analysis_plan_v1_sha256.txt` is the plan before Section 13 rows (updated 2026-11-20,
review r2 m3).

## Decided

1. **DECIDED 2026-11-19 (author): coarse-coordinate queue items.** Replace L1-0012 (1 decimal, about
   6.4 km uncertainty) with a seeded draw from the same stratum cell (new id L1-0411, since L1-0410 was already taken; logged in
   `results/labels/queue_round1_replacements.csv`). Keep L1-0138 (2 decimals, about 650 m) and exclude it
   from date metrics via the `coord_coarse` flag (still to be written into Section 13 with item 3).
2. **DECIDED 2026-11-19 (author): Mecklenburg-Vorpommern DOP.** Keep the downloaded chips and data on disk,
   but do not use them: not shown in the app, not used in Track B, nothing derived from them in `results/`
   or `figures/`. The author does not request permission from the state for now and may do so later.
   The existing guards (`bo.imagery.dop.restricted_states`, `drop_restricted`) stay in force.

## Decided 2026-11-19 by the orchestrator under the author's delegation

The author wrote on 2026-11-19: "Just do everything that is needed. You have permission Jarvis". No label
existed at the time of these decisions (`data/labels/` empty), so no result was seen.

* **Phases 1 and 2** approved (reviewer sign-offs `docs/reviews/phase-1-2-r2.md`, `docs/reviews/phase-2-r3.md`).
  The S2 pilot chips follow after the December Sentinel Hub reset.
* **DOP source table gaps** accepted as documented in `docs/research/dop_sources.md`.
* **Item 3, label mapping:** monthly y = 1 from the **struct** onset (primary); the clear onset is a
  pre-registered sensitivity analysis; completion is a separate target. Brackets are **unknown**: months
  inside an earliest/latest bracket are masked (interval-censored), never imputed. Track A targets come
  only from pass 1. Track B targets come from pass 2; items without pass 2 fall back to pass 1 and are
  flagged. Items flagged registry_date_exposed or coord_coarse are **excluded from date and lead-time
  metrics** and kept for presence/detection metrics.
* **Item 4:** pass 2 is the primary evaluation truth for both tracks; pass 1 is the sensitivity analysis.
* **Item 5:** accept P1, P3, P4, P5 and P6; P2 (Erlang variant) is run as a sensitivity simulation.
  The combined-censoring NPMLE bias must still be resolved before H3.
* **Item 6:** precision floor and track decision table rules pre-registered in Section 13 from
  `docs/research/precision_floor.md` (synthetic data only).
* **P7 (NPMLE):** truncation-aware support (bug fix), plan-matched `registry_mix` combined check, H3
  truncation rule; logged in Section 13. The NPMLE item no longer blocks; `registry_mix` is rerun with the
  real bound distribution before H3.
* **S6 and S8 (author decision 2026-11-20):** not run, because of the quota (Earth Engine cost would cut
  into the Phase 5 budget; Sentinel Hub needs about four months of free quota). They are reported as "not
  run (quota)" in the Phase 4 report (`results/imagery/devsens_inputs_estimate.csv`).
* **Freeze file:** `make phase4` writes `results/timeline/model_freeze.json` once, including the timeline
  components; agreed for both the detector and the timeline side.

## Analysis-plan deviations (Section 13), original drafts

3. **Label schema v3 mapping** (draft from the ml-engineer, fill the brackets):
   "2026-11-19, Sections 2.3/2.4/2.6: The app stores schema v3: per technology, clearing, structures and
   completion events, each with an optional earliest/latest bracket and its own confidence, plus
   before_series, after_series and not_visible. Targets are per technology; co-located items have no
   shared dates. Monthly y = 1 from the [clear/struct/complete] onset; brackets are handled by
   [point/unknown/midpoint]. Track A targets come only from pass 1 (Sentinel only). Track B targets come
   from [pass 1/pass 2]; items without pass 2 are [dropped/given pass 1]. Evaluation truth for the paired
   Track A vs B comparison is [X]. Items flagged registry_date_exposed (15, `results/labels/registry_date_exposed_queue_ids.csv`)
   and coord_coarse are [excluded/stratified]. Results seen: no."
4. **Common evaluation truth for the paired track comparison.** KICKOFF 6.0 counts DOP-contradicted
   Track A detections as errors, which argues for pass 2 as evaluation truth for both tracks, with a
   sensitivity analysis on pass 1. Recommendation: pass 2 as primary truth, pass 1 as sensitivity.
5. **Timeline simulation deviations P1 to P6** (`results/timeline/simulation_diagnosis.md`):
   P1 recovery threshold relative to the Bayes ceiling; P2 simulate the Erlang construction-phase variant;
   P3 drop BOCPD from the phase-recovery criterion; P4 judge NPMLE on bias and consistency, with
   acceleration; P5 clip lead intervals at their bound; P6 make the skip model primary if 20 % or more of
   starts skip clearing. Recommendation: accept P1, P3, P5; P2, P4, P6 are reasonable but your call.
   The combined-censoring NPMLE bias (about 3.3 SE) stays open before H3.

## Later

6. **Phase 5 discovery design (decision needed before any scan; asked 2026-11-30).** A 12-month
   national scan projects about 208,116 PU on Sentinel Hub or about 1,767 GB on Planetary Computer
   (`make scan-plan`, planning quantities), against 9,500 PU per month (author rule 2026-11-18) and
   the 50 GB stop rule (KICKOFF rule 12). Choose: a cheaper candidate-area design, a regional subset,
   or an explicit budget exception.
7. **H5 link outcome (executed 2026-11-30, review asked).** All three spread metrics have 95 %
   intervals spanning zero (`results/market/association_note.md`); the write-up will state that no
   association beyond the shared trend was found.
8. **Quota**: Sentinel Hub November use is capped and December is reserved; Earth Engine about 70 of
   150 EECU-h. S6 and S8 stay "not run (quota)".

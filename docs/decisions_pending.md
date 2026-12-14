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

## Decided 2026-12-04 (team)

1. **Phase 5 discovery design: staged option D.** Stage 1 runs first: a national SCL-only pre-screen over the
   20 km candidate grid on Planetary Computer, the measured route; projected 18.59 GB and 2.5 h, inside the
   50 GB rule (`results/imagery/scan_design_options_planning.csv`, option `D_stage1_national`, planning
   quantities, SCL anchor `results/imagery/scan_benchmark_saarland_scl.md`). A screen rule must be designed
   first and is pre-registered in Section 13 before stage 1 runs; it flags cells and delivers a measured
   flagged fraction f instead of a planning variable. Stage 2, the four-band read of the flagged cells, is
   decided only after f is measured, within the caps or with an explicit budget exception. Options A and B
   are not taken; pilot states (option C) may complement the staged start. The Hessen question stays open
   for any later Track B scan; stage 1 is national. Menu: `docs/research/scan_design_options.md`.
2. **Project website: static skeleton now, filled in Phase 7 and 8.** Since 2026-12-10 the site lives in
   `docs/` (`index.html`, `progress.html`, `screen-rule.html`, `styles.css`; `docs/.nojekyll` keeps GitHub
   Pages from running Jekyll), so the Pages switch is simply Settings, Pages, "Deploy from a branch",
   `main`, folder `/docs`; price derived figures stay off the page until the SMARD licence
   review closes. Brief: `docs/website-design.md`; procedure: `docs/website.md`.
3. **Git LFS: enabled for benign, publishable large artifacts only.** `.gitattributes` tracks future
   animation files under `figures/` and `docs/assets/`. Data bundles, image chips and anything with
   site coordinates are never committed; the private data bundle `power_grid_processed_2026-12-03.tar`
   moves between machines outside GitHub (runbook section 1.2; `docs/reviews/publication-audit.md`).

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

6. **Phase 5 discovery design: DECIDED 2026-12-04 (team), staged option D; see "Decided 2026-12-04 (team)"
   above.** The earlier cost summary (12-month national scan about 208,116 PU on Sentinel Hub or about
   1,767 GB on Planetary Computer, planning) is superseded by the staged SCL pre-screen; stage 2 is decided
   on a measured flagged fraction f.
7. **H5 link outcome (executed 2026-11-30, review asked).** All three spread metrics have 95 %
   intervals spanning zero (`results/market/association_note.md`); the write-up will state that no
   association beyond the shared trend was found.
8. **Quota**: Sentinel Hub November use is capped and December is reserved; Earth Engine about 70 of
   150 EECU-h. S6 and S8 stay "not run (quota)".

## Open, December 2026 (recorded 2026-12-14)

9. **The model track fold-0 and January go.** The D8r fold-0 one-shot ran once on 2026-12-12 on the
   author's go and its review is signed off; fold 0 is spent for that comparison. The PV fold-0 run waits
   for the 2027-01-01 Earth Engine reset and the author's three-step go
   (`results/dl/pv_fold0_requirements.csv`; procedure `docs/PV_RUN_RECOVERY.md`).
10. **M-1, the backup branch history.** Nine pool coordinates and 151 registry and OpenStreetMap ids sit
   in the pushed history of `backup/dl-pv-track-2026-12-12` inside `results/imagery/quota_log.csv`; the
   working tree is scrubbed. Rewriting or deleting the branch is the author's decision
   (`docs/reviews/dl-pv-closure.md` M-1).
11. **Two Section 13 rows before any January fetch.** The DV-PV1 (e) context-matched negatives need their
   own row, and the runner review minor R2-m4 needs a wording correction of a pinned governing row; both
   drafts and the re-pin procedure are in `docs/research/pv_fold0_prep_notes.md`.
12. **The website commit.** The redesign around the model track sits as commit b86cb60 on the backup
   branch; pushing and the GitHub Pages switch are the author's word (the next push needs a fresh
   publication audit; `docs/morning_inputs.md` item 0.7).
13. **The Phase 4 report and the write-up drafts** await the author (approval and the motivation
   paragraph, `docs/reports/phase-4.md`, `docs/paper/dl_writeup_draft.md`).
14. **Still open from 2026-12-09:** the Saarland orthophoto go or no-go, the Hessen orthophoto question,
   the S2 pilot chips call (item 6 above, the cancelled state stands), the optional Monitoringbericht 2026
   second H4 anchor, and the `CLAUDE.md` make-test question.

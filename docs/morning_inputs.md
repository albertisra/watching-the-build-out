# Needs the author's input (updated 2026-12-09)

## 1. Fold-0 labelling: complete; ai_v3 returns to your machine (2026-12-09)

The author labelled all 82 fold-0 test sites: pass 1 for all 82, pass 2 for the 71 with a usable unrestricted
orthophoto, plus 23 blind repeats; the two labeller ids were resolved by alias (plan Section 13, 2026-12-03).
The labels are final; never change `data/labels/labels.csv` by hand.

**Update 2026-12-09:** the ai_v3 attempt on the collaborator's machine failed at the pilot batch
(`v2_batch_00`): the recorded model (Section 13, 2026-12-04: GLM 5.3) has no image input in that machine's
agent harness, so the labeller could not view the panel images and answered `unsure` for all 20 items.
Nothing entered the label store (0 ai_v3 rows); the attempt is kept under
`data/processed/model_labeller_ai_v3_raw/invalid_attempt_2026-12-09/` and documented in `docs/STATUS.md`
row R.14. **The task returns to your machine:** run ai_v3 with a vision-capable model per
`docs/runbook_ai_v3_phase4.md`, record the model in a new Section 13 row before the first label (the
template is in runbook Section 2), then pass 1 and pass 2 for all 410 items, rehearsal, and the single
`make phase4` run. The registered fallback of entry (d) (Phase 4 on ai_v2) stays available if you prefer it.

## 2. Confirm or reverse decisions taken under your delegation

1. **P1 and P4 timeline criteria.** These were changed after the synthetic diagnostics were seen. The P1
   tolerance has 0.005 to spare (`docs/research/timeline_review_fixes.md`).
2. **Label mapping.**
   * Construction counts from the structures month.
   * Uncertain months stay unknown.
   * Pass 2 is the evaluation truth.
3. **Phases 1 and 2.** Recorded as approved.
4. **H5 link outcome (executed 2026-11-30, no new decision was taken).** The pre-registered descriptive
   association is in `results/market/association_note.md`: every 95 % interval spans zero, so the write-up
   will state that no association beyond the shared trend was found. Review it.
5. **Phase 5 discovery design: DECIDED 2026-12-04 (team), staged option D.** Stage 1 is the national
   SCL-only pre-screen over the 20 km grid on Planetary Computer (projected 18.59 GB, 2.5 h, inside the
   byte cap); a screen rule must be designed and pre-registered in Section 13 before it runs. Stage 2, the
   four-band read of the flagged cells, is decided only after the flagged fraction f is measured.
   Full menu: `docs/research/scan_design_options.md`; decision record: `docs/decisions_pending.md`.
   Also decided the same day: the project website is built as a static skeleton now and filled in Phase 7
   and 8 (served from `docs/` since 2026-12-10), and Git LFS is enabled for benign, publishable large artifacts only (`.gitattributes`);
   the data bundle keeps moving privately, never through GitHub.

## 3. Small items

* **Author order** (decided 2026-12-01): Albert Israel first, Maximilian Böck second, in every
  published artifact. Contact details are deliberately not in the repository; they are filled in
  as the very last task before publication.
* **Fresh-clone test rule (confirm):** tests that need produced data skip with a reason naming the file and
  the producing stage, so `make test-all` passes after clone and `uv sync --frozen` (STATUS decision of
  2026-11-30).
* **`CLAUDE.md`:** change "make test" to "make test-all" before phase reports?
* **SMARD price licence:** under legal review. Recheck before publication. **Recheck of 2026-12-09**
  (`docs/research/market_data_smard_recheck_2026-12.md`): the SMARD caveat still stands today, but the
  Bundesnetzagentur issued the HEDWIG determination on 2026-11-27, and its own reasoning states that the
  platform data, wholesale prices included, will be published under an open licence allowing unrestricted
  reuse, with research named as a protected use; the concrete licence terms are not yet published (the
  reworked platform is reported for summer 2027). Your legal review now has the Festlegung text as primary
  material; the publication gate stands until you close it.
* **Storage statistics recheck (2026-12-09, no action forced):** no newer commitments statistics exist, so
  the registered anchor stands for H4 (`docs/research/bnetza_stats_recheck_2026-12.md`). Optional, your
  call: the Monitoringbericht 2026 (published 2026-11-25) adds an observed statistic that could become a
  second H4 anchor, expected battery additions to 2030 of 3,097 MW from plants of at least 10 MW per site
  in construction or trial operation; using it needs a data sources row (the PDF states no licence) and a
  code path, never hand edits.
* **Orthophoto gaps recheck (2026-12-09):** the public facts moved for several states
  (`docs/research/dop_sources_recheck_2026-12.md`): **Saarland** now lists its 20 cm orthophotos as open
  geobasisdata under dl-de/by-2.0 with flight periods on the product page, so the last excluded state
  besides Mecklenburg-Vorpommern may be closable (your go or no-go needed); **Hamburg** now documents
  which years are satellite and which aerial; **Hessen** is re-verified with a live flight day;
  **Brandenburg** has a new open flight-planning service with per-lot flight days; **Schleswig-Holstein**
  states its cycle and has per-tile flight dates as metadata records. Using any of this needs code and a
  decision; nothing was fetched beyond terms and metadata pages.
* **S2 pilot chips, one explicit call needed (flagged by the task tree):** the planning files disagree:
  the Phase 1 and 2 approval note says the remaining Sentinel-2 pilot chips follow after the December
  Sentinel Hub reset, while the later decisions of 2026-11-19 and 2026-11-30 keep December Sentinel Hub
  use cancelled and the pilot stores as a cross-check. Until you say otherwise, the cancelled state
  stands (`docs/TASK_TREE.md` item W7.6a).
* **GitHub:** pushed on 2026-12-10 (27 commits, a97c98e to the push audit commit: the complete ai_v3
  labelling round with its Section 13 pre-registrations, the P7 (d) estimator checks, the research rechecks,
  the task tree, the one-page summary draft, the analysis workbench, the rehearsal, the single registered
  Phase 4 run with all outputs, the red-team review, the phase report, and the website moved to docs/ with
  the current state; the push audit is the last section of `docs/reviews/publication-audit.md`). The next
  push again needs your "push" and a fresh audit. The GitHub Pages switch (Settings, Pages, Deploy from a
  branch, `main`, folder `/docs`) is a manual step and has not been made; until it is set, the site is only
  in the repository. Commits from this machine carry the GitHub profile identity MBB
  <176499089+M-BSquared@users.noreply.github.com> and never a personal email.

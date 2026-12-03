# Needs the author's input (updated 2026-11-30)

## 1. Label the 82 fold-0 test sites (the only blocker for Phase 4)

* Run `make label`, then open http://127.0.0.1:8501.
* You labelled the first sites under the labeller id **"AI"**. Keep exactly that id in every session: the app now
  prefills it (app version 0.2.1) and warns if a different id is typed, because a second human id stops the Phase 4
  gate. Pull the latest main before your next session to get this.
* The sidebar now shows your fold-0 coverage, your pace and a rough remaining time (counts only, from your own
  saved rows).
* Check your progress with `make label-progress`: counts only (pass 1 and pass 2 coverage of fold 0,
  what the Phase 4 gate still needs); it shows no label answer, no AI label and never which items are
  blind repeats.
* The app shows only the 82 test sites, plus blind repeats for about a quarter of them.
* Sites without a usable DOP have no pass 2. These are blank chips, the MV chips (restricted) and sites with no
  chip at all, 24 queue items in total.
* Until you have finished, do not open:
  * `docs/research/signatures.md`;
  * the tables in `results/features/`;
  * STATUS row 3.3e;
  * the AI labels in `data/labels/labels.csv`.

The model labeller `ai_v2` has labelled all 410 items blind: 410 pass-1 rows and 362 pass-2 rows. Its fold-0
labels are used only to measure agreement with yours.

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
5. **Phase 5 discovery design (decision needed before any scan).** The decision menu with measured and
   projected costs is `docs/research/scan_design_options.md`: A national full scan (1,770 GB or
   1,226 GB depending on the anchor, both far over the 50 GB rule), B Track B open-DOP states
   (1,534 or 1,063 GB; only Berlin and Bremen fit as single states), C state pilots (Saarland
   measured 9.10 GB; Brandenburg projected 149 or 103 GB), D a two-stage SCL pre-screen, now
   costed: stage 1 measured at 18.59 GB national (inside the byte cap), stage 2 fits only if the
   screen flags less than about 3 to 4 percent of cells. Beyond the Saarland benchmarks
   (9.10 GB four-band, 0.14 GB SCL-only) nothing was fetched. Choose an option or a combination.

## 3. Small items

* **Author order** (decided 2026-12-01): Albert Israel first, Maximilian Böck second, in every
  published artifact. Contact details are deliberately not in the repository; they are filled in
  as the very last task before publication.
* **Fresh-clone test rule (confirm):** tests that need produced data skip with a reason naming the file and
  the producing stage, so `make test-all` passes after clone and `uv sync --frozen` (STATUS decision of
  2026-11-30).
* **`CLAUDE.md`:** change "make test" to "make test-all" before phase reports?
* **SMARD price licence:** under legal review. Recheck before publication.
* **GitHub:** pushed on 2026-12-01 (commit 03ef844) after a publication audit; it carries the sessions of
  2026-11-30 and 2026-12-01. The next push again needs your "push" and a fresh audit. Commits from this
  machine carry the GitHub profile identity MBB <176499089+M-BSquared@users.noreply.github.com> and never
  a personal email.

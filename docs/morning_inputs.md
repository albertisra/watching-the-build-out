# Needs the author's input (updated 2026-11-24)

## 1. Label the 82 fold-0 test sites (the only blocker for Phase 4)

* Run `make label`, then open http://127.0.0.1:8501.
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

## 3. Small items

* **`CLAUDE.md`:** change "make test" to "make test-all" before phase reports?
* **SMARD price licence:** under legal review. Recheck before publication.
* **GitHub:** pushed on 2026-11-26 (commit aa3f0e5) after a publication audit. The next push again needs
  your "push" and a fresh audit.

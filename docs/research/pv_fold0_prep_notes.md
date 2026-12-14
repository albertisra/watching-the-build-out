# PV fold-0 preparation notes: the two pending Section 13 rows

Written 2026-12-14. Nothing here edits `docs/analysis_plan.md` or the pinned hashes; both rows go in only on
the author's go. Both touch the rows that the PV fold-0 runner pins by content hash, so each edit changes
`governing_shas` and every runner command refuses until the pins are updated in
`src/bo/dl/pv_fold0.py` (`GOVERNING_ROWS_PINNED`). That is by design: the pins make a silent change
impossible. The procedure below is the same for both rows.

## Row 1: DV-PV1 (e), the context-matched farmland negatives

Why now: the PV fold-0 requirements list the negatives as January demand that is not counted in the
49.66 EECU-h total (`results/dl/pv_fold0_requirements.csv`, note on row
`eecu_h_estimate_january_total`), and the plan says they need their own entry before they are fetched
(`docs/analysis_plan.md` Section 13, DV-PV1 item (e); `docs/RESUME.md` START HERE).

Draft row for Section 13 (wording to be edited by the author before it goes in):

> | 2027-01-XX | **DV-PV1 (e), context-matched negatives for the PV fold-0 Task A reading (PV fold-0 run).** The
> fold-0 Task A recall is also read against farmland negatives matched to park context: farmland within 1 to
> 5 km of an OpenStreetMap ground-PV polygon with an operating or planned registry unit, drawn from the
> development blocks only, no fold-0 block, no site within 2 km of a fold-0 or queue site; fetched after the
> Earth Engine quota reset of 2027-01-01 inside the author's EECU budget; target n of at least 200 negatives,
> capped by the budget. The fold-0 Task A recall at FPR 0.05 against this truth is an exploratory sensitivity,
> not one of the four Holm readings; a recall at the level of the five-band logistic regression is the
> registered reading of "nothing beyond the land-cover contrast". Sampling seed 20261214. No deviation from
> the text above. | orchestrator | proposed 2026-12-14, goes in on the author's go before any fetch |

Numbers in the draft to check before it goes in: the 1 to 5 km band and the "at least 200" target come from
DV-PV1 item (e) (`docs/analysis_plan.md` Section 13, DV-PV1); the "nothing beyond the land-cover contrast"
reading is the condition named in `docs/paper/dl_writeup_draft.md` Section 8 ("What would change the
conclusions"). The EECU cost of the fetch is a modelled estimate of the same per-site rate as the secondary
sample (0.1607 EECU-h per site, `results/dl/pv_fold0_requirements.csv`), so 200 negatives land at about
32 EECU-h and must be capped inside the January budget; the row should either name the cap or drop the
target to fit it. The author decides both numbers; the draft holds them as brackets, not as decisions.

## Row 2: R2-m4, what a Task B timing stop makes exploratory

The runner review `docs/reviews/pv-fold0-code.md` R2-m4 (minor): a timing stop withholds the timing tables
but leaves Task A confirmatory and the lead readings unchanged, and readings (6) and (9) do not say which
readings a timing stop makes exploratory. The review's fix: one sentence in the plan, for example that a
timing stop makes the lead readings exploratory.

The sentence belongs in the governing row that holds readings (6) and (9) (the "(PV fold-0 run)" row of
2026-12-13, pinned as `a891b3b0...` in `GOVERNING_ROWS_PINNED`). Draft addition to that row, wording only:

> Reading (6) and reading (9) name every fold-0 table that a Task A stop withholds. A Task B timing stop
> makes the lead readings exploratory and withholds the L_R and L_C tables; Task A and the image-label
> timing step keep their readings.

Procedure, once for both rows (on the author's go, before any fold-0 fetch or run):

1. Append the row (row 1) or edit the wording of the pinned row (row 2) in `docs/analysis_plan.md`
   Section 13. Section 13 is append-only: row 2 is a wording change of an existing row, so write the change
   as a new dated row that corrects the old one and leaves the old text untouched, following the pattern of
   the correction rows already there.
2. Recompute `governing_shas` on the new plan text (`bo.dl.pv_fold0.check_pins` prints the mismatch) and
   update `GOVERNING_ROWS_PINNED` in `src/bo/dl/pv_fold0.py`, with a comment naming the deviation row that
   authorised the change, as the existing comment does for the 2026-12-13 additions.
3. Run `uv run python -m bo.dl.pv_fold0 check` and the test suite (`tests/test_pv_fold0.py`); both must
   pass before anything else runs.
4. Record the pin change in `docs/STATUS.md` and, if the wording changed a governing row, in the same
   Section 13 entry.

Open with the author: the January EECU cap for the negatives (the draft suggests capping so that negatives
plus secondary sample plus PV2 remainder stay inside one monthly allowance), and the exact wording of both
rows. Nothing is edited until both answers exist.

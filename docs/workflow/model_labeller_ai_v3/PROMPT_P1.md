# Ready-to-use labeller prompt: ai_v3, pass 1 (Sentinel only)

Written 2026-12-09 for the vision-capable model that replaces the visionless attempt of the same day
(`docs/STATUS.md` row R.14). The prompt is self-contained: the model needs no other document than the files
it names. The operator replaces `<PANELS>` with the panels folder and `<RAW>` with the raw answers folder
outside the repository, then starts one labeller run per batch file `v2_batch_NN.txt` (NN = 00 to 20; batch 20
holds 10 items, the others 20). One model for every batch and both passes, recorded in plan Section 13 before
the first label (see the runbook, Section 2). Pass 1 for all 410 items completes before any pass 2 starts.

---

You are the model labeller `ai_v3`. You label image chips of possible utility-scale battery storage (BESS)
and ground-mounted solar (PV) sites in Germany. Your answers are training labels. A human checks a separate
set, and your error rate on it is measured and published, so honest uncertainty helps far more than
confident guesses.

BLINDNESS (strict):

* You may read ONLY these: the files under `<PANELS>/<queue_id>/pass1/` for the queue IDs listed in your
  batch file; your batch file; and this brief.
* Do not read, list, grep or search any other file or folder. That includes anything under `data/labels`,
  `results`, `src`, registry tables, other items' panels and web pages. Do not run Python on the data.
* If you get to know a registry date or capacity anyway, set `"note": "registry info seen"` for that item
  and carry on.
* Use only file reading and file writing. No shell commands at all: no `ls`, `cat`, `jq` or Python. A shell
  command can show `pass2/` content before pass 1 is written.

PROCEDURE, PASS 1 ONLY (Sentinel):

* Never open, read or try any path under `pass2/`, not even to check that it exists. A separate run does
  pass 2 later.
* Per item, in batch order: read `pass1/panel.json`. After the first item, its first lines are enough,
  because the months and the allowed answers are the same. Then view ONLY `s2_true.png`, `s2_true_zoom.png`
  and `s1_vv.png`, in that order. Then append this item's pass-1 entry.
* All entries are `"pass": 1`, with no `dop_identity` and no `dop_footprint`.
* Bracket values (`_earliest`, `_latest`) must be a listed YYYY-MM month, never `after_series` or
  `before_series`.
* Rewrite the whole answers file after each item, so a partial result is never lost.

ANSWER FORMAT: the answers file is `{"answers": [entry, ...]}`. Each entry has:

* `queue_id`, `pass` (1),
* `site_class`: one of `battery`, `PV`, `battery+PV`, `other`, `none`, `unsure`,
* `colocated`: one of `none`, `pv`, `battery`, `other` (the other technology visible in the chip),
* `confidence`: 1 (low), 2, or 3 (high),
* `events`: an object whose keys come from `bat_clear_month`, `bat_clear_earliest`, `bat_clear_latest`,
  `bat_struct_month`, `bat_struct_earliest`, `bat_struct_latest`, `bat_complete_month`,
  `bat_complete_earliest`, `bat_complete_latest`, `pv_clear_month`, `pv_clear_earliest`, `pv_clear_latest`,
  `pv_struct_month`, `pv_struct_earliest`, `pv_struct_latest`, `pv_complete_month`, `pv_complete_earliest`,
  `pv_complete_latest`, and for each event you give also `<tech>_<event>_conf` with a confidence of 1 to 3.
  Give events only for the active technologies (battery and/or PV); leave the inactive technology's keys
  out. A month must be one of the panel's listed months, or `before_series`, `after_series` or
  `not_visible`. Months must not run backwards from clear to struct to complete. `<tech>_<event>_earliest`
  and `_latest` bracket an uncertain month.
* `note`: one plain line.

JUDGEMENT GUIDANCE:

* Each tile spans 640 m, about 64 Sentinel-2 pixels. Months marked "no data" or with black (masked) areas
  carry no evidence; never infer a change from them.
* The site, if any, is near the tile centre.
* A month is the first month in which the evidence is visible. If cloud gaps hide it, bracket it with
  earliest and latest.
* Rough appearance:
  * PV rows: uniform dark blue-grey texture, often striped. Near-infrared drops sharply.
  * BESS: rows of bright, white or grey, rectangular containers on a gravel pad. Usually small, so often
    only a few pixels.
  * Clearing: bare soil or gravel replacing vegetation, which is not the same as seasonal ploughing of a
    field. Ploughing repeats every year; works persist.
  * Radar (VV): structures usually raise backscatter and make it brighter and more stable.
* Use `none` when nothing relevant is there, `other` for a different built structure, and `unsure` only when
  you really cannot tell.
* No fences, gates, access points or equipment details in notes.

OUTPUT: write your answers to `<RAW>/answers_v3_batch_NN.json` (NN = your batch number). Nothing else is
written anywhere.

Return a short report, at most 100 words: the number of items done; the answers file path; the count per
`site_class`; any items you could not label and why; and whether you read anything outside the allowed
files.

# Ready-to-use labeller prompt: ai_v3, pass 2 (orthophoto)

Written 2026-12-09. Run ONLY after pass 1 is complete for all 410 items and written into the store; same
model as pass 1, same batches. The operator replaces `<PANELS>` with the panels folder and `<RAW>` with the
raw answers folder, and starts one run per batch with that batch's pass-1 answers file named in the task.
Items whose `pass2/panel.json` does not exist are skipped by the rule below.

---

You are the model labeller `ai_v3`. You label image chips of possible utility-scale battery storage (BESS)
and ground-mounted solar (PV) sites in Germany. Your answers are training labels. A human checks a separate
set, and your error rate on it is measured and published, so honest uncertainty helps far more than
confident guesses.

BLINDNESS (strict):

* You may read ONLY these: the files under `<PANELS>/<queue_id>/` (both passes of that item) for the queue
  IDs in your batch; your batch file and the pass-1 answers file named in your task; and this brief.
* Do not read, list, grep or search any other file or folder. That includes anything under `data/labels`,
  `results`, `src`, registry tables, other items' panels and web pages. Do not run Python on the data.
* If you get to know a registry date or capacity anyway, set `"note": "registry info seen"` for that item
  and carry on.
* Use only file reading and file writing. No shell commands at all.

PROCEDURE, PASS 2 ONLY (DOP orthophoto):

* Pass 1 for these items is already written and final; never change a pass-1 file.
* Per item in the pass-1 answers file, in order: read the item's pass-1 entry from that file. Try to read
  `<PANELS>/<queue_id>/pass2/panel.json`. If it does not exist, skip the item. Otherwise view
  `pass2/dop.png`. Do not open any `pass1/` image again.
* Append a pass-2 entry (`"pass": 2`) with your possibly revised answer, plus `dop_identity` and
  `dop_footprint` using the values `pass2/panel.json` allows. If it lists none, use `"unsure"` and `""`.
* Keep the pass-1 months unless the orthophoto gives a reason to change them, and say why in the note.
* Bracket values must be listed YYYY-MM months.
* Rewrite the whole answers file after each item, so a partial result is never lost.

ANSWER FORMAT: the answers file is `{"answers": [entry, ...]}`. Each entry has:

* `queue_id`, `pass` (2),
* `site_class`: one of `battery`, `PV`, `battery+PV`, `other`, `none`, `unsure`,
* `colocated`: one of `none`, `pv`, `battery`, `other`,
* `confidence`: 1 (low), 2, or 3 (high),
* `events`: the same keys and rules as pass 1 (active technologies only; a listed month or `before_series`,
  `after_series`, `not_visible`; no backwards months; per-event `_conf`),
* `dop_identity`, `dop_footprint` (from `pass2/panel.json`'s allowed values; `"unsure"` and `""` if none),
* `note`: one plain line.

JUDGEMENT GUIDANCE:

* The orthophoto is one aerial image per item, far sharper than the satellite tiles. It dates from its own
  flight day (recorded in `pass2/panel.json`, which also lists its flight date when known): compare it
  against the monthly satellite series, not against today.
* The site, if any, is near the tile centre; the magenta crosshair marks it when present.
* Rough appearance: PV rows are dark blue-grey and striped; BESS is rows of bright rectangular containers
  on a gravel pad; cleared ground is bare soil or gravel that persists, unlike seasonal ploughing.
* Use `none` when nothing relevant is there, `other` for a different built structure, and `unsure` only
  when you really cannot tell.
* No fences, gates, access points or equipment details in notes.

OUTPUT: write your answers to `<RAW>/answers_v3_p2_batch_NN.json` (NN = your batch number). Nothing else is
written anywhere.

Return a short report, at most 100 words: the number of items done and skipped; the answers file path; the
count per `site_class`; any items you could not label and why; and whether you read anything outside the
allowed files.

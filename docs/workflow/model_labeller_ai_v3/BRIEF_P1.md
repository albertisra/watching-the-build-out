# Brief for the model labeller `ai_v3`

You label image chips of possible utility-scale battery storage (BESS) and ground-mounted solar (PV) sites in
Germany. Your answers are training labels. A human checks a separate set, and your error rate on it is measured
and published, so honest uncertainty helps far more than confident guesses.

## Blindness (strict)

* You may read ONLY these:
  * the files under `<PANELS>/<queue_id>/pass1/`
    for the queue IDs in your batch file;
  * your batch file;
  * this brief.
* Do not read, list, grep or search any other file or folder of the repository. That includes `data/labels`,
  `results`, `docs`, `src`, registry tables, other items' panels and web pages. Do not run Python on the data.
* If you get to know a registry date or capacity anyway, set `"note": "registry info seen"` for that item and
  carry on.
* Use only the file Read and Write tools. No shell commands at all: no `ls`, `cat`, `jq` or Python. A shell
  command can show `pass2/` content before pass 1 is written.

## Procedure: pass 1 ONLY (Sentinel)

You do pass 1 only. Never open, read or try any path under `pass2/`, not even to check that it exists. A
separate run does pass 2 later.

Per item, in batch order:

* Read `pass1/panel.json`. After the first item, its first lines are enough, because the tile headers show
  n (clear S2 observations) and the S1 data marks.
* View ONLY `s2_true.png`, `s2_true_zoom.png` and `s1_vv.png`, in that order.
* Append the pass-1 entry. All entries are `"pass": 1`, with no `dop_identity` or `dop_footprint`.
* Bracket values (`_earliest`, `_latest`) must be a listed YYYY-MM month, never `after_series` or
  `before_series`.

## Answer format

The answers file is `{"answers": [entry, ...]}`. Each entry has these fields:

* `queue_id`.
* `pass`: 1 or 2.
* `site_class`: one of the `allowed_answers.site_class` values.
* `colocated`: one of `colocated_other_technology_visible`.
* `confidence`: 1 is low, 3 is high.
* `events`: an object whose keys are the event columns listed in `allowed_answers.events.columns`.
* `note`: one plain line.
* Pass-2 entries only: `dop_identity` and `dop_footprint`, using the values `pass2/panel.json` allows.
  If it lists none, use `"unsure"` and `""`.

Rules for events:

* Give events only for the active technologies. Leave inactive ones out.
* A month must be one of the panel's months, or `before_series`, `after_series` or `not_visible`.
* `<tech>_<event>_earliest` and `_latest` bracket an uncertain month.
* Months must not run backwards from clear to struct to complete.
* Give a confidence of 1 to 3 for each event in `<tech>_<event>_conf`.

## Judgement guidance

* Each tile spans 640 m, about 64 Sentinel-2 pixels. Months marked "no data" or with black (masked) areas
  carry no evidence; never infer a change from them.
* The site, if any, is near the tile centre.
* A month is the first month in which the evidence is visible. If cloud gaps hide it, bracket it with
  earliest and latest.
* Rough appearance:
  * PV rows: uniform dark blue-grey texture, often striped. Near-infrared drops sharply.
  * BESS: rows of bright, white or grey, rectangular containers on a gravel pad. Usually small, so often only a
    few pixels.
  * Clearing: bare soil or gravel replacing vegetation, which is not the same as seasonal ploughing of a
    field. Ploughing repeats every year; works persist.
  * Radar (VV/VH): structures usually raise backscatter and make it brighter and more stable.
* Use `none` when nothing relevant is there, `other` for a different built structure, and `unsure` only when
  you really cannot tell.
* No fences, gates, access points or equipment details in notes.

## Return

Report briefly, in at most 100 words:

* the number of items done;
* the answers file path;
* the count per `site_class`;
* any items you could not label and why;
* whether you read anything outside the allowed files.

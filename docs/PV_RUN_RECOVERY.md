# PV run: status log and recovery instructions

For the author and for any assistant session that picks this up. Read this first if the laptop shut down, the
session ended, or you are unsure whether the PV run is still going. Nothing here is committed (author rule since
2026-12-10: no commit or push until the author gives the exact go).

## What is running

The PV track (`docs/dl_plan.md` rows PV1 to PV4, pre-registered in `docs/analysis_plan.md` Section 17, code
`src/bo/dl/pv.py`). A driver script runs the stages in order and stops at the first failure:

| # | Stage | Command | What it does | Rough duration |
|---|---|---|---|---|
| 1 | freeze | `uv run python -m bo.dl.pv freeze` | locks Section 17, labels, folds, code by hash | seconds |
| 2 | manifest | `uv run python -m bo.dl.pv manifest` | checks the minimum sample, fixes the site list | seconds |
| 3 | gb | `uv run python -m bo.dl.pv gb` | gradient-boosted detector and the shortcut probes | 15 to 30 min |
| 4 | pretrain | `uv run python -m bo.dl.pv pretrain` | one masked-pretraining encoder per split (4) | 1 to 1.5 h |
| 5 | run | `until uv run python -m bo.dl.pv run --arms sc pt --max-parts 2; [ $? -ne 3 ]; do :; done` | 32 transformer runs (20 scratch, 12 fine-tuned) | 5.5 to 7 h |
| 6 | probe, summarise | `... pv probe`, `... pv summarise` | source probe, Task A tables | minutes |
| 7 | decode | `... pv decode` | Task B first visible PV month, frozen by hash | minutes |
| 8 | lead, readings | `... pv lead`, `... pv readings` | only now registry dates are read; Holm over the 4 readings | minutes |

Durations are estimates, not measurements. Every stage is resumable: finished parts are files, and a rerun
skips them. `freeze` and `manifest` return the existing record if it is already written.

Started 2026-12-11 17:22 (local time). Expected end roughly 01:00 to 03:00 on 2026-12-12.

## Where to look

* Stage log (one line per finished stage, also all other events): `docs/overnight_log.md`, lines starting
  `PV driver:`.
* Full driver output: `/private/tmp/claude-501/s/626334468797/scratchpad/logs/pv_driver.log` (scratch; a reboot can
  delete it; after a restart use `~/Data/Power_Grid/runs/pv_driver.log`).
* Finished parts: `data/processed/dl/pv_parts/` (one file per arm, seed and split).
* Encoders: `data/checkpoints/dl/` (files starting `pv_`).
* Results when done: `results/dl/pv_*.csv`, `results/dl/pv_meta.json`.
* Hourly backups of code, docs and results: `~/Data/Power_Grid/backups/` (script `snapshot.sh`, log
  `snapshot.log`).

## Check whether it is still running

```
ps aux | grep -E "pv_driver|bo.dl.pv" | grep -v grep
tail -5 docs/overnight_log.md
ls data/processed/dl/pv_parts | wc -l
```

If a `bo.dl.pv` process is listed, it is running: do nothing.

## If the laptop shut down or the run stopped

1. Plug in the charger. Check free disk: `df -h ~` (needs at least about 2 GB).
2. Read the last `PV driver:` lines in `docs/overnight_log.md`. If one says a stage **failed**, read the driver log
   and fix the cause first; do not just restart.
3. Restart the driver. It skips everything already done:
   ```
   cd "/Users/albertisrael/Desktop/Own_Projects/Power_Grid"
   nohup ~/Data/Power_Grid/runs/pv_driver.sh > ~/Data/Power_Grid/runs/pv_driver.log 2>&1 &
   nohup caffeinate -ims -t 43200 >/dev/null 2>&1 &
   ```
4. Restart the hourly backup if it is not running (`ps aux | grep snapshot.sh`):
   `nohup ~/Data/Power_Grid/backups/snapshot.sh >/dev/null 2>&1 &`
5. Add a line to `docs/overnight_log.md` saying when and why it was restarted.

## Rules that still apply (do not break them to "finish faster")

* **No commit, no push.**
* **Fold 0 is never loaded.** The fold-0 score (`pv fold0-sample --author-go`) needs the author's explicit go in chat.
* **No registry dates as model inputs.** Only the `lead` stage reads them, after the detections are frozen.
* **Do not edit `docs/analysis_plan.md` Section 17 or the frozen files.** The freeze hash would break and every
  later stage refuses to start. A change of plan needs the author and a recorded deviation.
* **Earth Engine:** December 2026 is at 123.1 of the 125 EECU-h the author allowed (free tier 150). No more
  downloads this month. The 137 sites still missing from `pv_fetch_list.parquet` and the large-park list
  (`pv_fetch_list_large.parquet`, 74 sites) wait for the quota reset on 1 January.
* Free services only. Do not read or print `.env`.

## Open decisions for the author

* Fold-0 one-shot score (D8r and PV) after the run.
* D9 (monthly state model): more labels, ai_v2 deviation, or not estimable.
* Pre-existing bug for the author and Max: `bo.timeline.h3._decision` reads P(L<0) where the plan says P(L≤0).
* Disk: about 3 GB free; freeing about 10 GB (`~/Downloads`, Trash) is advised.

## Run log

* 2026-12-11 16:58 PV2 fetch ended at its task cap: 404 of 600 sites.
* 2026-12-11 17:08 Author allowed up to 125 EECU-h for December. Top-up of 59 sites started.
* 2026-12-11 17:22 Top-up done (59 of 59, December total 123.1 EECU-h). Driver started.
* 2026-12-11 17:22 freeze done. manifest done: 1,091 sites, floor met
  (`results/dl/pv_manifest_completeness.csv`). gb started.
* 2026-12-11 19:28 gb done after about 2 h 6 min (60 parts: gbt, gb_mask, gb_cues x 5 seeds x 4 splits); pretrain started.
* 2026-12-11 19:29 DISK FULL: 873 MB free. Cause: macOS swap at 14.2 of 15.4 GB (memory pressure, mostly Chrome), plus a pending macOS update snapshot. Pretrain process (pid 46890) paused with SIGSTOP so no part is half-written; resume with 'kill -CONT 46890' once at least 3 GB is free.
* 2026-12-11 23:03 Restart: Mac rebooted at about 22:41 after the author freed space (13 GB free, swap 1.7 GB). Paused pretrain pid 46890 was lost with the reboot; no pv encoder had been written. All 60 gb parts and the freeze/manifest records intact. Driver, caffeinate (12 h) and hourly snapshot restarted; pretrain starts from scratch.
* 2026-12-12 01:20 Disk guard started (`~/Data/Power_Grid/runs/disk_guard.sh`): stops the driver if free disk < 2.5 GB, logs a 'DISK GUARD' line. After any crash, check the newest part CSV in `data/processed/dl/pv_parts/` is complete (a CSV cut off mid-write would be taken as done); delete it with its .json if truncated, then restart.
* 2026-12-12 03:43 PV STOP RULE (pre-registered, Section 17.3): summarise wrote no table. sc, pt and gbt all reach run-mean average precision >= 0.99 on primary_confuser_negatives (results/dl/pv_meta.json, status 'stopped for a leakage audit'). Source probe negatives AUC 0.551 'no flag' (results/dl/pv_source_probe.csv). decode, lead, readings NOT run; registry dates not read. Disk guard and caffeinate stopped. Leakage audit started (docs/reviews/pv-leakage-audit.md).

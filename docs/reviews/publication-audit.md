# Pre-publication audit (public GitHub repository)

Reviewer: red-team-reviewer, 2026-11-19. Scope: every file not excluded by `.gitignore`.
Method: `git ls-files --others --exclude-standard` run against a scratch git dir (the repository's own `.git`
has no commits and nothing staged) gave 409 committable files, 32.8 MB in total. Every `.env` value
was compared byte-wise against all 409 files by a script that prints key names only, never values.
I viewed the sanity panels and signature figures (samples: Q010, P040, P009, aligned_yoy, confusers).

## Summary of what is fine

* `.env` and `.env.*` are ignored (`.gitignore:2-3`); `.env.example` holds names only, no values.
* No `.env` value (CDSE_CLIENT_ID, CDSE_CLIENT_SECRET, CDSE_USERNAME, CDSE_PASSWORD, EE_PROJECT) occurs in
  any committable file: 0 hits. No `ghp_`, `sk-`, `AKIA`, private key blocks, or personal e-mail.
  The only e-mail address is the public office address `geodatenservice@laiv-mv.de` (`docs/research/dop_sources.md:245`).
* `data/raw`, `data/chips`, `data/processed`, `data/checkpoints` are ignored symlinks; `.venv`, caches,
  `.DS_Store` and `.claude/settings.local.json` are ignored. The `.git` directory has no commits, so there is no history to scrub.
* No operator names, person names or street addresses in `results/`, `figures/`, `docs/`, `tests/`, `app/`
  (grep for GmbH, KG, AG, Herr, Frau, street patterns, Betreiber, ABR/SME numbers: no hits). The registry
  loader does not extract operator names or IDs (`src/bo/data/registry.py:22`, `registry_report.py:336`).
* No per-site grid operator or voltage level in any committed file; `results/registry/registry_grid_coverage.csv`
  holds counts only. No criticality ranking, no substation join, no security detail in figures.
* No Mecklenburg-Vorpommern DOP image in `figures/` (all committed PNGs are Sentinel composites or plots;
  no DOP chip or thumbnail is committed). No MV row in the four `results/imagery/dop_*.csv` files or in
  `results/labels/dop_queue_round1_coverage.csv`.
* No file is above 5 MB. Largest: `results/registry/capacity_monthly_by_state.csv` (2.6 MB),
  `results/imagery/quota_log.csv` (1.3 MB). No parquet, tif, zarr, nc or checkpoint is committable.
* Sentinel credit "Contains modified Copernicus Sentinel data ..." appears on every figure sampled; OSM credit
  on figures that draw OSM outlines or OSM negatives.
* Sample recomputed: 83,262 S1 scenes with 0 on another orbit (`results/imagery/s1_orbit_consistency.csv`),
  145 pilot chips (`results/imagery/pilot_v1_chip_summary.csv`), 1,241 and 5,790 sites
  (`results/registry/registry_sites_summary.csv`), 2.30 GW against 2.4 GW
  (`results/registry/comparison_official_statistics.csv` row 1), fold 0 = 82 of 410
  (`results/timeline/split_v1_summary.csv`). All match the README and project description.

## Findings

### PUB-B1 (blocker). Values derived from the use-restricted MV orthophoto service are quoted in committed docs

* `docs/reviews/phase-2-r3.md:63`: footprint areas detected on 4 MV DOP chips (panel array, container row,
  site pad in m2). `docs/reviews/phase-2-r3.md:64`: MV flight-date ranges read from the restricted service.
* `docs/research/dop_sources.md:100`: GetFeatureInfo answer from `mv_dop_info` for a pilot-site location
  (Befliegungsjahr, Befliegungszeitraum day, Bildflug lot).
* `docs/STATUS.md:171`: "36 with flight date (BY 20, MV 4, ...)" (count of MV chips with a flight date; low content, but derived from the service).
* The author decided (`docs/decisions_pending.md:13`, `docs/STATUS.md:148`) that nothing derived from MV DOP is
  published; the README promises the same (`README.md:97`). The service licence allows internal use only
  (`docs/data_sources.md`, MV row).
* Fix: redact the numeric values in `phase-2-r3.md:63-64` (keep "MV footprint areas and flight dates were
  present; removed"), replace the GetFeatureInfo example in `dop_sources.md:100` with "a day-level flight date is
  readable" without the values, and change `STATUS.md:171` to drop the MV count. Alternatively exclude
  `docs/reviews/phase-2-r3.md` from the public tree.

### PUB-B2 (blocker). Per-site registry coordinates are committed, contradicting the published scope statement

* `results/registry/coarse_unit_site_shift.csv`: 12 rows, each with a MaStR unit number (`PV-SEE...`), old and
  new lat/lon to 6 decimals, capacity class proxy (`n_units`) and federal state. These are public MaStR fields
  for utility-scale PV, so the privacy risk is low, but the file is not an aggregate and not an illustration,
  and ground-mounted PV operators include natural persons (farmers) whose names MaStR hides for that reason.
* `README.md:147` says "Site coordinates stay under `data/` and are not committed";
  `docs/paper/project_description.md:66` says "Results are published only in aggregated form, with no coordinates".
  Both are false while this file is committed.
* Fix: move `coarse_unit_site_shift.csv` to `data/processed/registry/` (git-ignored) and commit only an aggregate
  (count of shifted sites and shift quantiles by precision class). Same for `docs/reviews/phase-3-prep.md:80`
  ("54.3 / 12.9" for queue item L1-0012; coarse, but a per-site coordinate) and `docs/reviews/phase-3-prep.md:233`
  and `docs/STATUS.md:251` (MaStR unit numbers tied to queue ids; see also PUB-M4).

### PUB-M1 (major). No licence file, no NOTICE

* No `LICENSE`, `NOTICE` or `CITATION.cff` exists; `README.md:151` says "Code licence: [author to choose]".
  Without a licence a public repository is all rights reserved, and readers cannot reuse the code.
* The committed result tables carry MaStR (dl-de/by-2.0), OSM (ODbL) and Sentinel-derived content; the
  attribution currently lives only in the README table.
* Fix: add `LICENSE` for the code (author's choice, for example MIT or Apache-2.0; note that the GPL/AGPL
  packages are not dependencies, `docs/data_sources.md` Software section), and a `NOTICE` (or `results/README.md`)
  stating that `results/registry/*` is "© Bundesnetzagentur, Marktstammdatenregister, dl-de/by-2.0, data
  modified", that `figures/` contain modified Copernicus Sentinel data, and which files contain OSM-derived values
  (see PUB-M3) under ODbL.

### PUB-M2 (major). Figures that draw MaStR dates or Planetary Computer RTC lack the required credit

* `figures/signatures/P009_series.png` (and the other non-queue site figures that draw the red dashed MaStR
  commissioning line, from `results/labels/registry_date_exposed_queue_ids.csv` these are the 5 of 20 not in the
  queue: P009, P011, P042, P044, P048) and `figures/signatures/aligned_yoy.png` ("months since MaStR commissioning")
  carry only the Sentinel and OSM credits, no MaStR/dl-de/by-2.0 credit.
* The P-series figures and P-series sanity panels state "Planetary Computer (S1 gamma0)" chips; per
  `docs/data_sources.md` the PC `sentinel-1-rtc` product is CC BY 4.0 and needs a credit to Microsoft and
  Catalyst in addition to the Copernicus line. `README.md:71-77` also omits this credit.
* Fix: add "Registry dates: © Bundesnetzagentur, MaStR, dl-de/by-2.0" to every figure that draws a registry
  field, and "S1 RTC: Microsoft Planetary Computer / Catalyst, CC BY 4.0" to figures built from PC RTC; add the
  RTC row to the README attribution table. Regenerate with `make signatures`.

### PUB-M3 (major). OSM-derived per-site values sit in mixed tables without a licence statement

* `figures/sanity/public_basis.csv` (20 rows: OSM way/relation ids, tags, match distance), and the `outline_m2`
  and `osm_power` columns of `results/features/contrast_at_best_psf.csv` (204 rows),
  `results/features/contrast_fit_all.csv` (1,836 rows) and the same files under
  `results/features/signatures_ee_r1_sigma0/` (270, 2,430 rows), `signatures_sh_pc_gamma0/` (204, 1,836 rows)
  and `signatures_2026-11-18_frozen/`. `docs/data_sources.md` (Registry outputs, OSM row) requires OSM-derived
  files to be kept apart from MaStR-derived data and released under ODbL.
* For 20 illustration sites this is very likely an insubstantial extract, so the risk is low, but the files need
  the attribution and a statement.
* Fix: either drop `outline_m2`/`osm_power` from the committed copies (keep them in `data/processed`), or
  declare these files ODbL with "© OpenStreetMap contributors" in the NOTICE from PUB-M1.

### PUB-M4 (major). Blindness: committed files expose registry timing for queue sites

The author must not open these before finishing round 1 (and the blind relabel subset):
* `results/features/stability_before_after.csv` (40 rows), `results/features/scl_did_site_period.csv` (60 rows),
  `results/features/signatures_ee_r1_sigma0/stability_before_after.csv` (30),
  `results/features/signatures_sh_pc_gamma0/stability_before_after.csv` (40), and the frozen copies under
  `results/features/signatures_2026-11-18_frozen/`: before/after and pre/post periods split at the MaStR
  commissioning month, with month counts, for pilot ids that `results/features/signature_sites_fold0.csv` maps to
  queue ids (15 queue sites, for example Q010 = L1-0088: 13 months before, 25 after). From these the
  commissioning month of a queue site can be read off.
* `docs/STATUS.md:251` and `docs/decisions_pending.md:9-11`: queue item L1-0411 with its MaStR unit number,
  status "In Betrieb" and commissioning bucket "2025_2026".
* `docs/reviews/phase-3-prep.md:233`: a MaStR unit number in the same context.
* `figures/signatures/*`, `figures/signatures/ee_r1/*` and `figures/sanity/*` for the 15 ids in
  `results/labels/registry_date_exposed_queue_ids.csv`: the queue-site figures say "Registry fields not drawn", but
  they show the imagery-derived step (for example the VV rise in `figures/signatures/Q010_series.png`), which
  anchors the author's labels for those items.
* Publishing does not change the author's exposure (the files exist locally either way). Fix: list these paths
  in `data/labels/README.md` as "do not open before round 1 is complete", keep the 15 exposed ids excluded from
  the label-agreement and lead-time metrics as already planned, and redact the queue id to MaStR number link in
  `STATUS.md:251`.

### PUB-M5 (major). Planned results presented as achieved in the CV drafts

* `docs/paper/project_description.md:92`: "trained a gradient-boosted site detector reaching [needs result ...]";
  only the synthetic machinery exists (`results/models/synthetic_*.csv`, `"data"` column synthetic).
* `docs/paper/project_description.md:97-98`: "Dated battery and solar park construction ... and measured the
  lead ...", "Compared battery capacity under construction ...", "Related operational battery capacity ...".
  None of this exists yet (`README.md:5`, `README.md:57-59`).
* `docs/paper/project_description.md:66`: "Results are published only in aggregated form, with no coordinates"
  (false, PUB-B2).
* Fix: keep the drafts out of the public tree until Phase 4 to 6 fill them (move to a local, git-ignored
  `docs/paper/drafts/`), or rewrite them in the future tense as planned work. The surrounding text of the file is
  accurate (`project_description.md:12`, `:22`).

### PUB-m1 (minor). Absolute home path that reveals the user name

* `KICKOFF.md:10` and `KICKOFF.md:89` contain the full path `/Users/<user name>/Desktop/...`. No code file holds an
  absolute path (`src/bo/paths.py` uses relative paths; `~/Data/Power_Grid` appears only as documentation).
* `KICKOFF.md` must not be edited (`CLAUDE.md`). Fix: the author decides whether to publish `KICKOFF.md` as is,
  or keep it out of the public tree (add to `.gitignore` before the first commit) and point the README to
  `CLAUDE.md` instead.

### PUB-m2 (minor). Possibly real site coordinate in a test fixture

* `tests/test_imagery_core.py:77`: `lon, lat = 11.669333, 48.030372` (six decimals; `tests/test_dop.py:192` uses
  48.03, 11.67 "Bayern"). It looks like a registry site position.
* Fix: replace with a synthetic coordinate (for example 11.67, 48.03) or confirm it is a public MaStR/OSM site.

### PUB-m3 (minor). README status slightly overstates Phase 2

* `README.md:55` "done, reviewed" and `project_description.md:22` "Phases 0 to 2 are complete" against
  `docs/STATUS.md:12`: Phase 2 signed off "apart from author-pending items", Sentinel-2 pilot chips scheduled for
  December, DOP table gaps waiting for the author.
* Fix: "done, reviewed; Sentinel-2 pilot chips and DOP table gaps pending".

### PUB-m4 (minor). Duplicate and superseded result sets

* `results/features/signatures_2026-11-18_frozen/` (17 files) duplicates 15 files in `results/features/`
  byte-for-byte or nearly; `results/timeline/*_run1_unclipped.csv` are superseded runs. Not a licence or privacy
  issue, but they make traceability harder for a reader.
* Fix: keep them (they document the freeze) but add a one-line `README.md` in each folder saying which set is
  canonical.

### PUB-m5 (minor). Agent and orchestration files will be public

* `.claude/agents/*.md` (13 files), `CLAUDE.md` and `KICKOFF.md` describe the multi-agent build process and
  the CV and application purpose (`KICKOFF.md:478`, `:492`; `.claude/agents/project-narrator.md:27`).
  Nothing secret, but the author should decide consciously whether a job-application reader sees them.

### PUB-m6 (minor). Size

* Total committable size 32.8 MB in 409 files; the 57 PNGs in `figures/` account for 24.4 MB
  (`figures/sanity/` 20 panels of 0.3 to 1.0 MB). Acceptable for git; no file exceeds 5 MB. If the figures are
  regenerated often, consider Git LFS or committing only the final figure set.

## Tests

`uv run pytest` rerun by the reviewer on 2026-11-19: exit code 0, 405 passed, 1 skipped, 4 xfailed, 0 failed (184 s; counted from the progress dots, the summary line is suppressed by `addopts = "-q"` plus `-q`).

## Verdict

Not ready to publish. Blocking:
1. PUB-B1: redact MV DOP-derived values in `docs/reviews/phase-2-r3.md:63-64`, `docs/research/dop_sources.md:100`,
   `docs/STATUS.md:171`.
2. PUB-B2: move `results/registry/coarse_unit_site_shift.csv` to `data/processed/` (commit an aggregate), and
   correct `README.md:147` and `docs/paper/project_description.md:66` or make them true.

Before publishing also fix PUB-M1 (LICENSE and NOTICE), PUB-M2 (figure credits), PUB-M5 (CV drafts) and decide
PUB-m1 (`KICKOFF.md` home path).

## Audit of the uncommitted changes, 2026-12-01

Reviewer: red-team-reviewer, acting as publication auditor. Scope: everything uncommitted on top of the
pushed commit aa3f0e5, that is the `git diff` of 25 tracked files plus the 46 untracked paths of the
sessions of 2026-11-30 and 2026-12-01. Method: byte-wise comparison of every `.env` value against the
diff and every untracked file (the script prints key names only, never values), regular-expression scans
for tokens, coordinate pairs, site and unit ids, operator patterns, absolute paths and dash characters,
header and content checks of every new table, text search in both new SVGs, metadata inspection of both
new PNGs, a YAML parse of `CITATION.cff`, and reading of the modules that wrote the new tables and
figures. I changed no other file and committed nothing.

| # | Check | Verdict | Evidence |
|---|---|---|---|
| 1 | Secrets and credentials | PASS | `.env` is absent on this machine and ignored (`.gitignore:2`); `.env.example` values are all empty. Token, password, key and Bearer scans over the diff and all 46 untracked files: 0 hits. The only 32-plus-character hex strings are the sha256 entries of `results/timeline/analysis_plan_deviation_hashes.csv` (content hashes, not secrets). The raw cache and its `.meta.json` sidecars live under `data/raw/market/` (ignored symlink; `src/bo/data/market_raw.py:3`); no raw response or sidecar pattern appears in `results/market/`. PNG metadata is "Matplotlib version3.11.2" only; `USER_AGENT` is "bo-research-client/0.1" (`src/bo/market/config.py:27`), no personal data in it. |
| 2 | Per-site coordinates and identifiers | PASS | Every new table holds aggregates: monthly national series (`results/market/figure_data_monthly.csv`, `figure_data_association.csv`, `controls_monthly.csv`, `association_panel_monthly.csv`), a capacity grid for the fit curve (`figure_data_association_fit.csv`), per-public-series check counts (`production_checks.csv`), regression coefficients (`association_log_capacity.csv`), federal-state and national planning rows (`results/imagery/scan_design_options_planning.csv`, 52 rows, state names and counts, the documented exception), national commitment sums (`results/registry/bnetza_commitments.csv`) and synthetic state-level aggregates (`results/scenarios/synthetic_*.csv`, 9 files). No coordinate pair in any new file or added diff line (the SVG hits are plot geometry; the CSV hits are EUR per MWh values). No site, queue or registry unit id in any new file: the L1 ids in the quota log diff are pre-existing context lines, and the three new rows of 2026-12-01 hold byte counts only (`results/imagery/quota_log.csv`). The tile-centroid file `scan_national_plan.csv` was not written (absent from the untracked list; the planner writes it only with `--write`, `src/bo/imagery/scan_plan.py`). `figures/market/*.svg` holds monthly-series text only; the PNGs come from `src/bo/market/figures.py`, whose docstring states that all plotted values are national monthly aggregates with no per-site data and no coordinates (`src/bo/market/figures.py:27`), confirmed against the three figure-data tables. `data/labels/labels.csv` is untouched and no label content appears outside it. |
| 3 | No Mecklenburg-Vorpommern derivations | PASS | The scan planner reads the Natural Earth admin-1 boundary and the committed benchmark files only and performs no network I/O (`src/bo/imagery/scan_plan.py:1-24`); both new benchmarks are Planetary Computer Sentinel-2 runs (`results/imagery/scan_benchmark_saarland.md`, `scan_benchmark_saarland_scl.md`). The only MV mentions in the diff are the allowed state-name listing with MV excluded from the open-DOP states (`docs/research/scan_design_options.md:105`), the new Section 13 entry that states nothing in the plan table derives from MV orthophotos (`docs/analysis_plan.md`, entries of 2026-11-30), and pre-existing context lines (NOTICE.md, STATUS.md). |
| 4 | Absolute local paths | PASS | No `/home/...`, `/Users/...` or machine-specific path in any added diff line or untracked file. The Makefile uses `$(HOME)` (`Makefile`, `setup-data` target); HANDOVER.md quotes `~/Data/Power_Grid` without a user name. The only "Maximilian" strings are the author-order decisions (`docs/STATUS.md`, `docs/morning_inputs.md`, `docs/RESUME.md`) and the author entry of `CITATION.cff`, all intentional; `smard.de/home/datennutzung` is a URL, not a path (`results/market/licence_log.csv`). |
| 5 | Licences and attribution | FAIL (one minor gap, see below) | Covered: NOTICE.md now covers the production-derived shares of `results/market/` (NOTICE.md:29-34); `results/market/association_note.md` carries the full attribution block; both market figures draw the Energy-Charts, SMARD and MaStR credits as visible footer text (`src/bo/market/figures.py:276-277, 318-320, 382, 458`; strings in `src/bo/market/link.py:39-42`; rendered into both SVGs). Both new scan benchmarks carry "Contains modified Copernicus Sentinel data 2024" and name the Planetary Computer platform (`results/imagery/scan_benchmark_saarland.md:53`, `scan_benchmark_saarland_scl.md:57`), the same pattern as the committed Bremen benchmark. `figure_data_monthly.csv` and `figure_data_association.csv` carry registry capacity and are covered by the NOTICE MaStR bullet ("every table that carries a registry date, status or capacity"). Not covered: `results/registry/bnetza_commitments.csv`. |
| 6 | Quantity labelling | PASS | Every new results table carries its type: `quantity_type` planning (`results/imagery/scan_design_options_planning.csv`), observed (`results/registry/bnetza_commitments.csv`, `figure_data_monthly.csv`, `figure_data_association.csv`; the `quantity` column of `controls_monthly.csv` and `production_checks.csv`), and the nine synthetic files all stamp `data` "synthetic (software test, not a result)" (for example `results/scenarios/synthetic_scenarios.csv:2`). The benchmark files label their quantities measured versus modelled in prose; `association_note.md` states the type of every input and output. Note: the two association tables use `quantity_type` "descriptive association; not causal" for the fitted coefficients (`association_log_capacity.csv:2`, `figure_data_association_fit.csv:2`), a deliberate label documented in `association_note.md` and repeated in the figure captions, with the underlying panel labelled observed; it keeps a regression statistic from being read as one of the plan Section 0 types, and the red-team review accepted it (`docs/reviews/phase-5-prep.md`, scope 4). |
| 7 | Writing rules in published text | PASS | Zero em dashes and zero en dashes in the added lines of README.md, NOTICE.md, HANDOVER.md, the changed docs, and the new docs (`docs/research/scan_design_options.md`, `docs/reviews/phase-5-prep.md`, `CITATION.cff`). The five spaced-hyphen strings found are arithmetic minus signs inside formulas, not dash punctuation: "C - E" (`docs/assumptions.md` SC3, `docs/reviews/phase-5-prep.md:38`), "1 - P(D <= 36)", "commissioning_year - mean year" (SC5) and the share formula of MK12. No filler found in the new prose. |
| 8 | Git hygiene | PASS | `.env` ignored (`.gitignore:2`), the four data symlinks ignored (`.gitignore:7-10`); no notebook, `.pyc` or cache file among the untracked paths. Largest new file is `results/scenarios/synthetic_stock_bands_by_state.csv` at 371 KB; the market PNGs are 170 and 200 KB, the SVGs 318 and 230 KB; nothing approaches the 5 MB mark of the first audit, and the total new content is about 1.9 MB. |
| 9 | CITATION.cff | PASS | Parses as valid YAML, cff-version 1.2.0, type software, MIT licence. Authors are Albert Israel first and Maximilian Böck second (`CITATION.cff` authors block). No e-mail and no ORCID appear, which the file documents as deliberate until the last task before publication (comment in `CITATION.cff`; decision row of 2026-12-01 in `docs/STATUS.md`). |

### Finding

**PUB-U1 (minor). `results/registry/bnetza_commitments.csv` carries no licence credit and no NOTICE
section covers it.** The table derives from the BNetzA storage connection statistics, registered as
CC BY 4.0 with the credit "Bundesnetzagentur | SMARD.de" (`docs/data_sources.md:15`). The file holds
only a source pointer to `docs/research/bnetza_storage_stats.md` (column `source`), and the NOTICE
sections do not reach it: the SMARD bullet applies to `results/market/` (NOTICE.md:30) and the MaStR
bullet scopes all of `results/registry/` under dl-de/by-2.0 (NOTICE.md:16), which is the wrong licence
for these published statistics. The pre-existing SMARD fact rows of
`results/registry/comparison_official_statistics.csv` have the same gap. Fix: one sentence in the
NOTICE SMARD bullet naming both files, or the credit in the reference column of the table. It is a
one-line change and can go into the same commit.

### Summary of what would be committed

71 paths: 25 modified and 46 new. By area: 9 docs (STATUS, assumptions with Parts 15 and 16,
analysis_plan Section 13, RESUME, morning_inputs, decisions_pending, the new scan design options
menu, the new phase-5 review with addendum), 4 root files (README.md, NOTICE.md, Makefile,
CITATION.cff), 25 result tables and benchmark files (4 market logs updated, 8 market tables, 3
imagery files, 1 registry table, 9 synthetic scenario tables), 4 market figures (SVG plus PNG),
20 source modules (scenario package, scan planner and options, market controls, link and figures),
and 9 test files. In one sentence: fresh-clone robustness (Makefile `PY` prefix, `setup-data`,
test skip guards), the Phase 5 scenario machinery with its synthetic outputs and register entries,
the scan planner with the two measured Saarland benchmarks and the design options menu, the executed
Phase 6 market link on production controls with figures and observed tables, and the repository
polish (NOTICE, README, CITATION).

### Verdict

**Ready to commit once the one-line attribution fix of PUB-U1 is made** (extend the NOTICE SMARD
bullet to name `results/registry/bnetza_commitments.csv` and the SMARD rows of
`results/registry/comparison_official_statistics.csv`, or put the credit in the table). Everything
else is clean: no secrets, no per-site data or identifiers, no MV derivation, no local paths,
quantities labelled, writing rules kept, hygiene fine, CITATION.cff valid and in the decided author
order. Nothing in this changeset can publish a wrong number: the real scenario run refuses on its
missing inputs, the planner refuses over-budget plans and wrote no centroid table, the market
figures state the committed descriptive verdict, and every synthetic output is stamped not-a-result.

## Push audit of 2026-12-10 (all unpushed commits, machine-owner instruction "pushe alles hoch")

Scope: 26 commits, a97c98e (analysis workbench, 2026-12-09) to 8a3133e (website in docs/, 2026-12-10):
the ai_v3 labelling round (store rows pass 1 and 2), the Section 13 pre-registrations of the labeller
model and of the not-estimable and paired-target handling, the rehearsal and the single registered run with
all outputs, the red-team review and the phase report, the research rechecks, the one-page summary draft,
the analysis workbench code and tests, and the website moved to docs/ with the current state.

Checks (per the audit list above):

1. Secrets: none in the diff (no credentials, tokens or keys; `.env` untracked, only the empty
   `.env.example`).
2. Per-site data: none. The run outputs are aggregates; the only grep hits for "lat"/"coord" are
   `plateau_lo/hi` and the count flag `n_coord_coarse`. The label store keys by queue id and holds no
   coordinates; `data/` tracks only `data/labels/`.
3. Mecklenburg-Vorpommern derivations: none (no MV path tracked anywhere).
4. Absolute local paths: none in the diff (no `/home/...`, `/tmp/...`, `/Users/...`).
5. Quantity labelling: every new results table carries `quantity_type` (observed/detected) and the run
   tables name their truth source; the website labels detected quantities and cites results files in
   HTML comments.
6. Writing rules: no em or en dashes as punctuation on the three pages (headless check); the phase report
   and summary keep the rules.
7. Hygiene: working tree clean, no junk files tracked, suite 805 passed, ruff clean.
8. Identities: all 26 commits by MBB <176499089+M-BSquared@users.noreply.github.com>; no personal email in
   the diff; the author's HEDWIG contact address in a research note is the public BNetzA address.

**Verdict: ready to push.** The GitHub Pages switch (Settings, Pages, main, /docs) remains a separate,
manual step for the team; nothing on the site is public until it is set.

## Push audit of 2026-12-14 (machine-owner instruction "okay committe und pushe bitte")

Scope: the two unpushed commits d0a9f6c..HEAD, b86cb60 (website model-track rebuild) and c37d1ff (December
docs, prep notes, website review fixes), plus this audit commit. Checks follow the list of the 2026-12-10
audit.

1. Secrets: none in the added lines (token, password, key, Bearer and private-key scans: 0 hits). Only
   `.env.example` is tracked among env files and it holds names only; `.env` is untracked and ignored.
2. Per-site data: none. A refined scan of every added line and of all five serving SVGs found zero
   coordinate pairs in German latitude and longitude ranges; the decimal pairs in the text are statistical
   intervals (for example "0.017, 0.007 to 0.030"). No queue id, MaStR unit number or OSM way id appears in
   any added line. The figures are the aggregate tables of `figures/manifest.csv`.
3. Mecklenburg-Vorpommern derivations: none (0 hits for Mecklenburg, mv_dop and DOP paths in the diff).
4. Absolute local paths: none (0 hits for /home/, /Users/, drive letters).
5. Licences and attribution: the five serving SVGs are byte-identical to the canonical `figures/pv/*.svg`,
   which carry the Copernicus, MaStR and OSM credits (review `docs/reviews/website-model-track.md`
   checklist 6); `docs/figures/pv/README.md` states the serving-copy relation. No new data file was added.
6. Quantity labelling: the site labels detected, modelled and observed with tag spans and cites every
   number's results file in an HTML comment; the review verified 86 numbers against their files.
7. Writing rules: zero em and en dashes in the added lines of all pages and docs; headless layout checks
   at 1440, 800 and 380 px pass.
8. Hygiene and identities: working tree clean; fast suite 1101 passed and full suite 1124 passed on
   2026-12-14; ruff clean; largest new file is a 162 KB SVG; both commits authored by
   MBB <176499089+M-BSquared@users.noreply.github.com>.

**Known open item, carried, not new:** M-1 of `docs/reviews/dl-pv-closure.md` sits in the already-pushed
branch history (nine pool coordinate notes and 151 registry and OpenStreetMap ids in
`results/imagery/quota_log.csv`, added by efdb95e). This audit adds nothing there; the two new commits do
not touch that file. The decision to rewrite or delete the branch history stays with the author.

**Verdict: ready to push** to `origin/backup/dl-pv-track-2026-12-12`. `main` is not touched; merging to
`main` and the GitHub Pages switch (Settings, Pages, Deploy from a branch, `main`, folder `/docs`)
remain separate author decisions.

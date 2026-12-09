# Watching the Build-out: one-page summary

Draft for the author, 2026-12-09, following KICKOFF Section 8. Every number carries its source file in
an HTML comment. No result is claimed anywhere: the registered evaluation run has not happened, and this
page says so. The motivation paragraph is the author's own (placeholder below, per the writing rules).
Author order: Albert Israel, Maximilian Böck. Contact details are added only at publication.

## Watching the Build-out: how early satellites see Germany's battery and solar construction, and what that shows about the grid to come

<!-- Motivation paragraph: the author's own words. It connects this project to his earlier satellite and
     OSINT work on tracking tankers and to his interest in how fast Europe's energy system is really
     changing (KICKOFF Section 8). Not written here. -->

Germany's registry for energy units, the Marktstammdatenregister, records when a unit is registered and
when it is commissioned, but not when construction starts. The public record can therefore list what is
planned and what is finished, but not how much capacity is under construction at a given time. The
project reads the ground instead. It detects utility-scale battery storage sites (from
<!-- 1,392 battery units of at least 1 MW; docs/data_card_registry.md, site table -->
1&nbsp;MW) and solar parks (from 1&nbsp;MWp) in Germany from free satellite imagery, dates their
construction phases, and measures how early the satellite record runs ahead of the registry.

Two independent tracks run on the same labelled test areas, 82 of which form a locked evaluation
fold<!-- data/processed/labels/queue_round1.parquet, data/processed/splits/blocks_v1.parquet -->. Track A
uses Sentinel-1 radar and Sentinel-2 optical imagery alone, works across all of Germany and is fully
automatic. Track B adds the open aerial orthophotos of the twelve states that publish them openly, at 20
to 40&nbsp;cm<!-- docs/research/dop_sources.md; docs/research/dop_sources_recheck_2026-12.md -->, to pin
down site identity and size. The two tracks are compared pairwise, per technology and size class, under
rules fixed before any result existed. The registry itself supplies the ground truth: the bulk export of
16&nbsp;November&nbsp;2026 holds 1,392 battery units of at least 1&nbsp;MW and 7,742 ground-mounted PV
units of at least 1&nbsp;MWp<!-- docs/data_card_registry.md, site table -->, with coordinates for nearly
all of them. Every data source is free, from Copernicus, the state surveys and the registry itself, and
the pipeline stays inside the free access quotas by rule.

Five questions are pre-registered with their decision rules: above what size a site is detectable with
useful precision and recall; whether the construction phases (undisturbed, cleared, under construction,
complete) can be recovered from monthly image series; how large the lead of the satellite-detected
construction start over the registry dates is; how large the gap between the visible construction
pipeline and the published connection commitments is; and whether the growth of battery capacity goes
with narrower daily electricity price spreads, shown descriptively without causal
claims<!-- KICKOFF.md Section 2.3 -->. The descriptive market comparison has run under the plan; every
interval spanned zero, so the write-up states that no association beyond the shared trend was
found<!-- results/market/association_note.md; docs/RESUME.md -->.

The credibility of the answers comes from discipline that is already in place and public. The analysis
plan was written and frozen before any label or model output existed, and its deviations are logged in
an append-only section with hashes<!-- docs/analysis_plan.md; results/timeline/analysis_plan_v1_sha256.txt -->.
The evaluation fold is labelled blind by the author and touched exactly once, by a single registered
scoring run. Training uses spatially blocked cross-validation and a twelve-month temporal hold-out, so a
site and its neighbours never train the model that scores them. A leakage audit stops the run if results
look too good. The full code, the plan, the run logs and the review records are public.

Phases 0 to 2, the registry ground truth and both imagery pipelines, are complete and independently
reviewed<!-- docs/STATUS.md -->. The labelling of the evaluation set is complete. The registered run is
prepared and rehearsed end to end. There are no detection or lead-time results yet, and none are claimed
here; the summary states them when the run and its independent review are done. What the project
delivers regardless of the outcome is a measured, reproducible answer to how early the satellite record
sees the build-out, with its limits stated plainly: a 20&nbsp;m pixel cannot resolve a small battery
site, cloud and snow gaps are modelled explicitly rather than interpolated away, and the market
comparison is descriptive.

*A joint project by Albert Israel and Maximilian Böck. Code and pre-registered plan:
github.com/albertisra/watching-the-build-out.*

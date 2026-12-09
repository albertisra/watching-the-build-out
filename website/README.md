# Project page (skeleton)

One static page, no JavaScript, no external requests. Files: `index.html`, `progress.html`, `screen-rule.html`,
`styles.css`, `design.md` (the design brief: palette, type, what is deferred and why). Since 2026-12-07 the main
page also carries the full pipeline flow diagram ("How it works", an authored SVG mirroring the Mermaid graph in
`docs/PROJECT_OVERVIEW.md`) and a phase status table whose states come from `docs/RESUME.md`. Since 2026-12-09
the subpage `progress.html` is the work log: phase states, the current task and seven workstreams broken into
tasks with status tags (done, next, open, blocked), every number citing its file in an HTML comment, no result
stated anywhere; the subpage `screen-rule.html` explains the discovery screen design, its limits and its open
decisions for a reader who has not seen the repository.

## Publishing (later, on the word of the team)

GitHub Pages serves this folder directly: repository Settings, then Pages, then "Deploy from a branch",
branch `main`, folder `/website`. Nothing about the site is public until that switch is set; the page itself
contains no secrets, no coordinates and no per-site data, in line with the publication audits
(`docs/reviews/publication-audit.md`). The custom domain, if any, is a later decision.

## Filling the page (Phase 7 and 8)

1. Replace each `figure.slot` in the results section with the real figure (SVG preferred, PNG acceptable)
   and keep the `src` line as an HTML comment naming the results file. Aggregates only.
2. Add the motivation paragraph in the About section where the HTML comment marks the author's slot.
3. Add contact details at publication (the project deliberately keeps them out until then).
4. Price derived figures stay off the page until the SMARD licence review closes
   (`docs/morning_inputs.md`, item 3).
5. Re-run the veto check in `design.md` after filling: no invented numbers, every number citing its results
   file in an HTML comment, detected and modelled quantities labelled, no dashes as punctuation.

## Rules kept while building the skeleton

No gradients, no emoji icons, no fade-in effects, no fake visuals; the result frames are deliberate
placeholders naming their future sources. Facts on the page come from `KICKOFF.md`, the queue design
(410 areas: 82 test fold, 328 development), `docs/RESUME.md` and `NOTICE.md`; no result is stated anywhere.

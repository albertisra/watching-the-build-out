# Website design brief (skeleton of 2026-12-04)

Scope: the static project page, one HTML file plus one stylesheet, no JavaScript, no external requests
(no fonts, no CDNs, no trackers). Since 2026-12-10 it lives in `docs/` and is published from `main /docs` via
GitHub Pages (the repo has no Pages activation yet; `docs/website.md` describes the switch).

## Kind and deal

* Kind: a research project page (the product is a method and its results, not a transaction). No main action
  is sold; the two buttons read "Read the method" and "See the results" (anchors on the same page).
* Palette: ink `#16222c` on paper `#f7f4ee`, one accent green `#2f7a5f` (storage, vegetation, the
  Sentinel palette family), lines `#d9d4ca`, muted text `#5c6a75`. No gradients, no violet, no glow, no
  glassmorphism. The choice is deliberate: dark satellite night against warm paper; one signal colour.
* Type: a system serif stack for display (Georgia et al.), a system sans stack for body, a mono stack for
  technical tokens (make targets, file paths). No webfonts: deterministic, private, fast.
* Radius: 2 px, borders over shadows; one button style; one link look. Structure comes from rules and
  spacing, not boxes.

## What the skeleton holds now, and what it defers

Now (all facts from the repository, each sourced in an HTML comment):

* The project in one sentence, the two tracks, the five hypotheses (KICKOFF.md 2.3), the seven step workflow
  with make targets, the data sources with licences, the limitations, the team and licence footer.
* A fact strip with plan facts: 410 queue areas (82 test, 328 development), 2 tracks, 5 hypotheses,
  free inputs only.
* A status line: work in progress, the evaluation round runs next (docs/RESUME.md).

Deferred until Phase 7 and 8 (placeholder frames, never fake visuals):

* Four result figures: detection performance (results/models/), lead time distribution (results/timeline/),
  capacity scenarios (results/scenarios/), pipeline gap against connection commitments (H4). Each frame
  names its future results file; the filler replaces the frame with the real figure and keeps the
  attribution line.
* The motivation paragraph stays a placeholder for the author (HTML comment in the About section).
* Contact details are absent by project decision and are added at publication.
* Price derived figures stay off the page until the SMARD licence review closes
  (docs/morning_inputs.md, item 3).

## Rules the filler inherits (from the publication audits)

Aggregate quantities only; no site coordinates, no single sites except illustrations already public through
MaStR, OSM or press; nothing derived from Mecklenburg Vorpommern orthophotos; every number cites its results
file in an HTML comment; no dashes as punctuation; detected and modelled quantities are labelled as such.

## Veto check against the taste rules

No card grids with icon plus heading plus text; the workflow is a numbered list because the steps form a real
sequence. No eyebrow or kicker labels. No emoji. No fade in on scroll. Hover states exist on links and
buttons; motion answers action only. The hero shows an authored schematic of the scan grid (a diagram of the
method, not a stock image pretending to be a result). Placeholder frames read as placeholders.

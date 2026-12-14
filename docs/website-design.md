# Website design brief (redesign of 2026-12-14)

Scope: the static project site, four HTML pages plus one stylesheet, no JavaScript, no external requests
(no fonts, no CDNs, no trackers). It lives in `docs/` and is published from `main /docs` via GitHub Pages
(the Pages switch and every push are the author's word; `docs/website.md` describes the procedure).

## Kind and deal

* Kind: a research project page (the product is a method and its results, not a transaction). No main action
  is sold; the buttons read "Read the method" and "See the results" (anchors on the same page), plus a ghost
  button to the model track page.
* Palette: ink `#16222c` on paper `#f7f4ee`, one accent green `#2f7a5f` (storage, vegetation, the
  Sentinel palette family), lines `#d9d4ca`, muted text `#5c6a75`. No gradients, no violet, no glow, no
  glassmorphism. The choice is deliberate: dark satellite night against warm paper; one signal colour.
* Type: a system serif stack for display (Georgia et al.), a system sans stack for body, a mono stack for
  technical tokens (make targets, file paths, quantity tags). No webfonts: deterministic, private, fast.
* Radius: 2 px, borders over shadows; one button style; one link look. Structure comes from rules and
  spacing, not boxes.

## What changed on 2026-12-14 (the model track redesign)

The site previously reported the plan state with placeholder result frames. It now reports real results and
has a fourth page:

* `docs/index.html`: new hero copy and status line; a fact strip with the model facts (410 queue areas, 118
  months per series, 135,147 transformer parameters, 0 paid sources); the learned track added to Method,
  Hypotheses, the flow diagram (a "Learned track" stage box) and the diagram key; a "Results" section with a
  three-column findings band (one finding per group), two real figures, and a phase table that includes the
  model track row; the data table gained the Earth Engine row and the quota sentence; the limitations gained
  the model track bounds.
* `docs/dl-track.html` (new): the model track in full. The two pre-registered questions, the registry
  pipeline motivation, data, model and labels, the evaluation design, the development results (pretraining,
  D8, D8r, sensor ablation, shortcut probe, the D9 gate), the fold-0 one-shot with its tables and decision
  column, the PV track from design to lead readings with five real figures, and what would change the
  conclusions.
* `docs/progress.html`: status line, phase table row and two new workstreams (deep learning track, PV track)
  plus the fold-0 runner stream; a new current-work section for the model track; the December scenario
  history kept under a renamed heading; standing items extended (write-ups, branch history question).
* `docs/screen-rule.html`: unchanged content; navigation updated.
* `docs/figures/pv/`: serving copies of the five PV figures (`figures/pv/*.svg` are canonical, built by
  `bo.figures.pv`); `docs/figures/pv/README.md` states that.

## Facts and their sources

Every number on every page cites its repository file in an HTML comment next to it. The three quantity
labels are rendered as tags: `observed` (registry data, OpenStreetMap mapping, imagery statistics),
`detected` (model output from imagery) and `modelled` (scenario or projection). No result is stated anywhere
that its results file does not hold.

## Deferred or placeholder, deliberately

* The motivation paragraph stays a placeholder for the author (HTML comment in the About section and in the
  write-up draft).
* Contact details are absent by project decision and are added at publication.
* Price derived figures stay off the site until the SMARD licence review closes (`docs/morning_inputs.md`,
  item 3).
* The Phase 4 figures (`results/models/`, `figures/scenarios/`) are not embedded yet; the Phase 4 report
  still waits for the author's approval. When it is approved, its figures can take the same `figure.fig`
  pattern with captions naming their results files.

## Rules the filler inherits (from the publication audits)

Aggregate quantities only; no site coordinates, no single sites except illustrations already public through
MaStR, OSM or press; nothing derived from Mecklenburg Vorpommern orthophotos; every number cites its results
file in an HTML comment; no dashes as punctuation; detected and modelled quantities are labelled as such.

## Veto check against the taste rules

No card grids with icon plus heading plus text; the findings band uses ruled top borders, not boxes; the
workflow stays a numbered list because the steps form a real sequence. No eyebrow or kicker labels. No emoji.
No fade in on scroll. Hover states exist on links and buttons; motion answers action only. The hero shows an
authored schematic of the scan grid (a diagram of the method, not a stock image). Placeholder frames read as
placeholders. The figures are the project's own result tables rendered by its own figure code; each caption
names its results file and its quantity label.

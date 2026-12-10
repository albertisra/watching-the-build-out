# Project page (served from this docs/ folder)

One static site, no JavaScript, no external requests: `docs/index.html` (main page), `docs/progress.html`
(the work log with status-tagged tasks), `docs/screen-rule.html` (the discovery screen explained),
`docs/styles.css`. The design brief is `docs/website-design.md`. The `docs/.nojekyll` file keeps GitHub
Pages from running Jekyll, so every file is served exactly as written.

## Publishing

Since 2026-12-10 the site lives in `docs/`, which GitHub Pages can serve directly from the branch:

Repository Settings, then Pages, then "Deploy from a branch": branch `main`, folder `/docs`. Nothing about
the site is public until that switch is set (and the commits are pushed). The page itself holds no secrets,
no coordinates and no per-site data, in line with the publication audits
(`docs/reviews/publication-audit.md`).

## Filling the page (Phase 7 and 8)

1. Replace each `figure.slot` in the results section of `index.html` with the real figure (SVG preferred,
   PNG acceptable) and keep the `src` line as an HTML comment naming the results file. Aggregates only.
2. Add the motivation paragraph in the About section where the HTML comment marks the author's slot.
3. Add contact details at publication (the project deliberately keeps them out until then).
4. Price derived figures stay off the page until the SMARD licence review closes
   (`docs/morning_inputs.md`, the HEDWIG item).
5. Re-run the veto check in `docs/website-design.md` after filling: no invented numbers, every number
   citing its results file in an HTML comment, detected and modelled quantities labelled, no dashes as
   punctuation.

## Rules kept

No gradients, no emoji icons, no fade-in effects, no fake visuals; the result frames are deliberate
placeholders naming their future sources. Facts on the pages come from the repository files named in
HTML comments; no result is stated anywhere that its results file does not hold.

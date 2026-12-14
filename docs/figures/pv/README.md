# Serving copy of the PV track figures

These SVGs are copies of `figures/pv/*.svg`, embedded by `docs/index.html` and
`docs/dl-track.html`. The canonical files and their captions live in `figures/pv/`
(`figures/manifest.csv` lists the results files each figure is built from).
Rebuild the originals with `uv run python -m bo.figures.pv`; this folder is a
static serving copy for the website only.

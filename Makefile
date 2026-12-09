# One command per stage. Stages are filled in phase by phase.
# PY clears PYTHONPATH so system trees (for example ROS) cannot shadow the pinned environment.
PY := env -u PYTHONPATH uv run
.PHONY: test-all dev-features dev-registry dev-sensitivities relabel-agreement model-author-agreement export-panels phase4 precision-floor dop-features signatures label label-progress review analyse pilot help setup setup-data test lint queue-view scan scan-plan scan-options chips-s1 chips-s2 registry chips features models-synthetic detect timelines scenarios scenarios-synthetic market market-link figures-market figures all

help:
	@grep -E '^[a-z-]+:.*##' "$(MAKEFILE_LIST)" | sed 's/:.*##/ -/'

setup: ## create the pinned environment from uv.lock
	uv sync --frozen

setup-data: ## create ~/Data/Power_Grid and the data/{raw,chips,processed,checkpoints} symlinks (idempotent; never replaces an existing file)
	@for d in raw chips processed checkpoints; do \
		mkdir -p "$(HOME)/Data/Power_Grid/$$d"; \
		if [ -L "data/$$d" ]; then echo "data/$$d is already a symlink"; \
		elif [ -e "data/$$d" ]; then echo "data/$$d exists and is not a symlink; resolve by hand" && exit 1; \
		else ln -s "$(HOME)/Data/Power_Grid/$$d" "data/$$d" && echo "linked data/$$d"; fi; \
	done

test: ## run the test suite without the long Phase 4 dry runs (marker slow)
	$(PY) pytest -m "not slow"

test-all: ## full suite including the slow Phase 4 dry runs (required before every phase report)
	$(PY) pytest

lint: ## static checks
	$(PY) ruff check src tests app

registry: ## registry sites, capacity series, data card; newest export, or EXPORT=path/to.zip
	$(PY) python -m bo.data.registry $(if $(EXPORT),"$(EXPORT)")

chips: ## chip stores for pilot and negative sites; START/END/IDS optional, e.g. make chips START=2024-01-01 END=2025-12-31
	$(PY) python -m bo.imagery.cli chips --sites data/processed/pilot/pilot_sites_v0.parquet data/processed/pilot/negatives_v0.parquet --start $(or $(START),2024-01-01) --end $(or $(END),2025-12-31) $(if $(IDS),--ids $(IDS)) --limit-gb $(or $(LIMIT_GB),10)

chips-s1: ## Sentinel-1 chips on Sentinel Hub for pilot v1 and negatives v1 (resumable, hard stop at 60 percent of the monthly quota)
	$(PY) python -m bo.imagery.shcli --sensor s1 --root data/chips/sh_v1_s1 --skip-roots data/chips/sh_v1 --stage sh_chips_s1

chips-s2: ## Sentinel-2 chips on Sentinel Hub, same sites; skips chips already stored, resumes after a quota stop
	$(PY) python -m bo.imagery.shcli --sensor s2 --root data/chips/sh_v1_s2 --skip-roots data/chips/sh_v1 --stage sh_chips_s2

queue: ## first-round labelling queue (needs `make registry`; Geofabrik extract in data/raw/osm/geofabrik/, WorldCover over the network)
	$(PY) python -m bo.data.queue $(if $(REFRESH_OSM),--refresh-osm)

queue-view: ## blind view of the queue for the labelling app (queue_id, lat, lon, bundesland; DOP index by queue_id); does not rebuild the queue
	$(PY) python -m bo.data.queue --view-only

scan: ## national scan benchmark on one state (default Bremen, 2024)
	$(PY) python -m bo.imagery.scan_cli --state $(or $(STATE),Bremen)

scan-plan: ## Phase 5 scan planner: tile grid and cost projection (PC and Sentinel Hub), budget guards; planning only, fetches nothing; WRITE=1 writes the CSV
	$(PY) python -m bo.imagery.scan_plan --state $(or $(STATE),all) --months $(or $(MONTHS),12) $(if $(WRITE),--write)

scan-options: ## regenerate the committed scan design options menu (both four-band anchors plus the SCL-only anchor, byte-identical) -> results/imagery/scan_design_options_planning.csv
	$(PY) python -m bo.imagery.scan_options --bench results/imagery/scan_benchmark.md --bench2 results/imagery/scan_benchmark_saarland.md --bench-scl results/imagery/scan_benchmark_saarland_scl.md

features: ## monthly feature tables (allow-list columns only) for the Sentinel Hub and Planetary Computer pilot stores
	$(PY) python -m bo.features.build --name sh_v1 --roots data/chips/sh_v1
	$(PY) python -m bo.features.build --name sh_v1_s1 --roots data/chips/sh_v1_s1
	$(PY) python -m bo.features.build --name pc_v0 --roots data/chips/v0
	$(PY) python -m bo.features.build --name ee_r1 --roots data/chips/ee_r1

models-synthetic: ## detector machinery on synthetic data only; writes results/models/synthetic_*.csv (not a result)
	$(PY) python -m bo.models.synthetic

relabel-agreement: ## blind-relabel agreement on the current label store (author rows only) -> results/labels/relabel_agreement.csv; any n of at least 1, intervals from n = 10
	$(PY) python -m bo.labelling.relabel_agreement

phase4: ## Phase 4 on the author's labels: detectors, timelines, track comparison, decision table; refuses below 300 labelled items; writes results/models/phase4_*.csv
	$(PY) python -m bo.models.phase4

dev-features: ## alternative feature tables of the development-only sensitivities S7, F1, F2, F4 from cached ee_r1 chips (development sites only); VARIANTS optional
	$(PY) python -m bo.models.devsens build-features $(VARIANTS)

dev-registry: ## S9/S10 registry tables at 100 m and 1,000 m against the primary 300 m grouping (no labels, no models); writes results/registry/devsens_registry_grouping.csv
	$(PY) python -m bo.models.devsens registry-check

dev-sensitivities: ## development-only sensitivities S1, S2/M3, S6, S7, S8, S18, F1/F2/F4, S9/S10 out of fold on folds 1 to 4 (fold 0 never read); writes results/models/devsens_*.csv
	$(PY) python -m bo.models.devsens

precision-floor: ## precision floor simulation and negative design counts (synthetic design calculation, not a result); also at the H1 cell level 98.75 %
	$(PY) python -m bo.models.floor
	$(PY) python -m bo.models.floor h1-level

dop-features: ## Track B DOP chip statistics for the DOP classifier (data/processed/features/dop_image_features.parquet; reads cached chips only)
	$(PY) python -m bo.models.dopclf build

signatures: ## signature figures, contrast and PSF fit, noise, minimum size prediction, cloud-mask and confuser checks
	$(PY) python -m bo.features.signatures
	$(PY) python -m bo.features.scl_did
	$(PY) python -m bo.features.confusers

market: ## DE-LU day-ahead prices (Energy-Charts, cross-checked against SMARD; raw cache in data/raw/market), checks, daily spreads; PRODUCTION=1 also fetches Energy-Charts production
	$(PY) python -m bo.market.cli $(if $(PRODUCTION),--with-production)

market-link: ## pre-registered H5 descriptive association (plan 7.6) -> results/market/association_*.csv
	$(PY) python -m bo.market.link

figures-market: ## Phase 6 descriptive market figures (spreads vs capacity, association view) -> figures/market/
	$(PY) python -m bo.market.figures

detect timelines figures: ## pipeline stages (not implemented yet; the Phase 4 run comes first)
	@echo "stage '$@' is not implemented yet; it needs the author's fold-0 labels and the registered Phase 4 run; see docs/RESUME.md" && exit 1

scenarios: ## operational-capacity scenarios (12 to 24 months) from the Phase 4 duration draws; refuses with a message until its inputs exist
	$(PY) python -m bo.scenarios.run

scenarios-synthetic: ## scenario machinery on synthetic data (software test, not a result)
	$(PY) python -m bo.scenarios.run --synthetic

all: registry pilot queue chips features models-synthetic scenarios-synthetic market market-link figures-market ## one-command rebuild of every implemented stage (network and credentials needed); the label-dependent stages are listed afterwards
	@echo "all implemented stages done"
	@echo "not run: phase4 (needs the author's fold-0 labels), the discovery scan (needs the author's design choice); see docs/RESUME.md"

pilot: ## redraw pilot v1 from the registry site table and recheck negatives (needs `make registry`)
	$(PY) python -m bo.data.pilot

label: queue-view ## start the labelling app (local, offline); see app/README.md
	$(PY) streamlit run app/label_app.py --server.address 127.0.0.1 --browser.gatherUsageStats false --server.headless true

export-panels: queue-view ## blind label panels (PNG + JSON) of every queue item for a model labeller -> data/processed/label_panels/
	$(PY) python -m bo.labelling.panels

model-author-agreement: ## model-versus-author agreement on fold-0 items -> results/labels/model_author_agreement.csv; refuses below 30 pairs
	$(PY) python -m bo.labelling.relabel_agreement --model-vs-author ai_v3

label-progress: ## author labelling progress counts only; never shows label content, AI answers or which items are blind repeats
	$(PY) python -m bo.labelling.progress

review: ## post-labelling registry review (locks the labels of each item revealed); not for use while labelling
	$(PY) streamlit run app/review_app.py --server.address 127.0.0.1 --browser.gatherUsageStats false --server.headless true

analyse: ## local analysis workbench (registry, features, market, label counts); exploration only, never touches fold 0
	$(PY) streamlit run app/analyse_app.py --server.address 127.0.0.1 --browser.gatherUsageStats false --server.headless true

# One command per stage. Stages are filled in phase by phase.
.PHONY: test-all dev-features dev-registry dev-sensitivities relabel-agreement model-author-agreement export-panels phase4 precision-floor dop-features signatures label review pilot help setup test lint queue-view scan chips-s1 chips-s2 registry chips features models-synthetic detect timelines scenarios market figures all

help:
	@grep -E '^[a-z-]+:.*##' "$(MAKEFILE_LIST)" | sed 's/:.*##/ -/'

setup: ## create the pinned environment from uv.lock
	uv sync --frozen

test: ## run the test suite without the long Phase 4 dry runs (marker slow)
	uv run pytest -m "not slow"

test-all: ## full suite including the slow Phase 4 dry runs (required before every phase report)
	uv run pytest

lint: ## static checks
	uv run ruff check src tests app

registry: ## registry sites, capacity series, data card; newest export, or EXPORT=path/to.zip
	uv run python -m bo.data.registry $(if $(EXPORT),"$(EXPORT)")

chips: ## chip stores for pilot and negative sites; START/END/IDS optional, e.g. make chips START=2024-01-01 END=2025-12-31
	uv run python -m bo.imagery.cli chips --sites data/processed/pilot/pilot_sites_v0.parquet data/processed/pilot/negatives_v0.parquet --start $(or $(START),2024-01-01) --end $(or $(END),2025-12-31) $(if $(IDS),--ids $(IDS)) --limit-gb $(or $(LIMIT_GB),10)

chips-s1: ## Sentinel-1 chips on Sentinel Hub for pilot v1 and negatives v1 (resumable, hard stop at 60 percent of the monthly quota)
	uv run python -m bo.imagery.shcli --sensor s1 --root data/chips/sh_v1_s1 --skip-roots data/chips/sh_v1 --stage sh_chips_s1

chips-s2: ## Sentinel-2 chips on Sentinel Hub, same sites; skips chips already stored, resumes after a quota stop
	uv run python -m bo.imagery.shcli --sensor s2 --root data/chips/sh_v1_s2 --skip-roots data/chips/sh_v1 --stage sh_chips_s2

queue: ## first-round labelling queue (needs `make registry`; Geofabrik extract in data/raw/osm/geofabrik/, WorldCover over the network)
	uv run python -m bo.data.queue $(if $(REFRESH_OSM),--refresh-osm)

queue-view: ## blind view of the queue for the labelling app (queue_id, lat, lon, bundesland; DOP index by queue_id); does not rebuild the queue
	uv run python -m bo.data.queue --view-only

scan: ## national scan benchmark on one state (default Bremen, 2024)
	uv run python -m bo.imagery.scan_cli --state $(or $(STATE),Bremen)

features: ## monthly feature tables (allow-list columns only) for the Sentinel Hub and Planetary Computer pilot stores
	uv run python -m bo.features.build --name sh_v1 --roots data/chips/sh_v1
	uv run python -m bo.features.build --name sh_v1_s1 --roots data/chips/sh_v1_s1
	uv run python -m bo.features.build --name pc_v0 --roots data/chips/v0
	uv run python -m bo.features.build --name ee_r1 --roots data/chips/ee_r1

models-synthetic: ## detector machinery on synthetic data only; writes results/models/synthetic_*.csv (not a result)
	uv run python -m bo.models.synthetic

relabel-agreement: ## blind-relabel agreement on the current label store (author rows only) -> results/labels/relabel_agreement.csv; any n of at least 1, intervals from n = 10
	uv run python -m bo.labelling.relabel_agreement

phase4: ## Phase 4 on the author's labels: detectors, timelines, track comparison, decision table; refuses below 300 labelled items; writes results/models/phase4_*.csv
	uv run python -m bo.models.phase4

dev-features: ## alternative feature tables of the development-only sensitivities S7, F1, F2, F4 from cached ee_r1 chips (development sites only); VARIANTS optional
	uv run python -m bo.models.devsens build-features $(VARIANTS)

dev-registry: ## S9/S10 registry tables at 100 m and 1,000 m against the primary 300 m grouping (no labels, no models); writes results/registry/devsens_registry_grouping.csv
	uv run python -m bo.models.devsens registry-check

dev-sensitivities: ## development-only sensitivities S1, S2/M3, S6, S7, S8, S18, F1/F2/F4, S9/S10 out of fold on folds 1 to 4 (fold 0 never read); writes results/models/devsens_*.csv
	uv run python -m bo.models.devsens

precision-floor: ## precision floor simulation and negative design counts (synthetic design calculation, not a result); also at the H1 cell level 98.75 %
	uv run python -m bo.models.floor
	uv run python -m bo.models.floor h1-level

dop-features: ## Track B DOP chip statistics for the DOP classifier (data/processed/features/dop_image_features.parquet; reads cached chips only)
	uv run python -m bo.models.dopclf build

signatures: ## signature figures, contrast and PSF fit, noise, minimum size prediction, cloud-mask and confuser checks
	uv run python -m bo.features.signatures
	uv run python -m bo.features.scl_did
	uv run python -m bo.features.confusers

market: ## DE-LU day-ahead prices (Energy-Charts, cross-checked against SMARD; raw cache in data/raw/market), checks, daily spreads; PRODUCTION=1 also fetches Energy-Charts production
	uv run python -m bo.market.cli $(if $(PRODUCTION),--with-production)

detect timelines scenarios figures: ## pipeline stages (not implemented yet)
	@echo "stage '$@' is not implemented yet; see docs/STATUS.md" && exit 1

all: registry chips features detect timelines scenarios market figures

pilot: ## redraw pilot v1 from the registry site table and recheck negatives (needs `make registry`)
	uv run python -m bo.data.pilot

label: queue-view ## start the labelling app (local, offline); see app/README.md
	uv run streamlit run app/label_app.py --server.address 127.0.0.1 --browser.gatherUsageStats false --server.headless true

export-panels: queue-view ## blind label panels (PNG + JSON) of every queue item for a model labeller -> data/processed/label_panels/
	uv run python -m bo.labelling.panels

model-author-agreement: ## model-versus-author agreement on fold-0 items -> results/labels/model_author_agreement.csv; refuses below 30 pairs
	uv run python -m bo.labelling.relabel_agreement --model-vs-author ai_v2

review: ## post-labelling registry review (locks the labels of each item revealed); not for use while labelling
	uv run streamlit run app/review_app.py --server.address 127.0.0.1 --browser.gatherUsageStats false --server.headless true

"""CLI of the Phase 5 scenario machinery (KICKOFF 6.5; analysis plan 7.4, 7.5).

``python -m bo.scenarios.run --synthetic`` builds a small synthetic pipeline and writes
``results/scenarios/synthetic_*.csv``. Every synthetic output carries the data label
"synthetic (software test, not a result)", mirroring ``bo.models.synthetic`` (results/models/synthetic_*.csv);
it says nothing about real construction or capacity.

Without ``--synthetic`` the run refuses and names every missing input file (KICKOFF rule 13: never silently
substitute a data source). The input paths are this module's interface to the plan's outputs; the Makefile
target is wired by the orchestrator, so this file adds no Makefile rule.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from bo import paths
from bo.models import design
from bo.scenarios import calibration as calibration_mod
from bo.scenarios import durations as durations_mod
from bo.scenarios import scenarios as scenarios_mod
from bo.scenarios import stock as stock_mod
from bo.scenarios import uncertainty as uncertainty_mod
from bo.scenarios._io import SYNTHETIC_LABEL, write_aggregate


def _repo_rel(path: Path) -> str:
    """Repo-relative source string for the output tables; the absolute path when the input sits outside
    the repository (the synthetic demo and the tests redirect ``paths.RESULTS``)."""
    try:
        return str(path.resolve().relative_to(paths.REPO_ROOT))
    except ValueError:
        return str(path)


def real_inputs() -> list[tuple[str, Path]]:
    """The (purpose, path) of every input the real run reads, resolved at call time from `bo.paths`."""
    return [
        ("duration draws D = E - S (plan 7.4 output)", paths.RESULTS / "timeline" / "duration_draws.parquet"),
        ("completion-to-commissioning lag draws C - E (plan 7.4)",
         paths.RESULTS / "timeline" / "commissioning_lag_draws.parquet"),
        ("per-site monthly state posteriors P(z_t in {Cl, UC}) for U(t) (plan 7.5)",
         paths.PROCESSED / "timeline" / "site_state_posteriors.parquet"),
        ("construction pipeline sites with start month and capacity (plan 7.5)",
         paths.PROCESSED / "timeline" / "pipeline_sites.parquet"),
        (("phase4 recall curve table, all sets, tracks and size columns; the run selects the Track A "
          "primary-set MW curve for the recall-corrected stock (plan 7.5, SC7)"),
         paths.RESULTS / "models" / "phase4_recall_curve.csv"),
        ("A14 calibration table (site_id, area_m2, capacity, commissioning_year, technology, track)",
         paths.PROCESSED / "calibration" / "footprint_capacity_sites.parquet"),
        (("areas of the unmatched discovered sites whose capacity the plan 7.5 Monte Carlo draws from the "
          "A14 fit (plan 7.5, SC8)"),
         paths.PROCESSED / "timeline" / "discovered_unmatched_areas.parquet"),
        ("BNetzA commitments reference table (plan 7.5, SC8, SC12)",
         paths.RESULTS / "registry" / "bnetza_commitments.csv"),
        (("registry In Planung pipeline by state, the observed planned stock at the cut-off "
          "(plan 7.5 secondary outcome, SC12)"),
         paths.RESULTS / "registry" / "registry_pipeline_planned_by_state.csv"),
    ]


def make_synthetic_inputs(seed: int = paths.SEED) -> dict[str, pd.DataFrame]:
    """Synthetic duration draws, lag draws, posteriors, pipeline, recall curve, calibration table, the areas
    of unmatched discovered sites, synthetic commitments and a synthetic planned registry table.

    The fake values stay inside published ranges so the demo is readable: durations inside the BESS 6 to 20
    month and solar 9 to 15 month spans of V18 (docs/research/construction_durations.md), footprint per MW
    inside the 94 to 267 m2 per MW of V3 (docs/research/site_footprints.md). The synthetic commitments, the
    synthetic planned registry table and the anchor commissioning year of the unmatched areas are
    generation parameters of the fake data too, like every other value of the demo; the real run reads its
    commitments from results/registry/bnetza_commitments.csv, whose numbers cite
    docs/research/bnetza_storage_stats.md, and its planned stock from
    results/registry/registry_pipeline_planned_by_state.csv. They are generation parameters of fake data,
    not estimates, and no output of the demo is a result.
    """
    rng = np.random.default_rng([seed, 5])
    anchor = design.D_END  # plan Section 1 [D] A70: last imagery month
    rows_d, rows_l = [], []
    # V18 (docs/research/construction_durations.md): BESS 6 to 20 months, solar 9 to 15 months.
    dur_mu = {"battery": 13.0, "pv": 12.0}
    dur_sd = {"battery": 3.0, "pv": 1.5}
    dur_lo = {"battery": 6.0, "pv": 9.0}
    dur_hi = {"battery": 20.0, "pv": 15.0}
    for tech in design.TECHNOLOGIES:
        for size_class in design.SIZE_CLASS_LABELS:
            d = np.clip(rng.normal(dur_mu[tech], dur_sd[tech], 100), dur_lo[tech], dur_hi[tech])
            rows_d.append(pd.DataFrame({"technology": tech, "size_class": size_class,
                                        "draw": np.arange(100), "duration_months": d}))
            # Synthetic C - E lag, 0 to 6 months (generation parameter of the fake data).
            lag = np.clip(rng.normal(2.0, 1.0, 100), 0.0, 6.0)
            rows_l.append(pd.DataFrame({"technology": tech, "size_class": size_class,
                                        "draw": np.arange(100), "lag_months": lag}))
    draws = pd.concat(rows_d, ignore_index=True)
    lags = pd.concat(rows_l, ignore_index=True)

    # Posteriors and pipeline: 40 synthetic sites, both technologies, five federal states of design.REGION_OF_STATE.
    # Five synthetic 50 km blocks (SC9 block_id column), so the demo's block bootstrap has blocks to resample.
    states = list(design.REGION_OF_STATE)[:5]
    n_sites = 40
    n_blocks = 5
    techs = rng.choice(design.TECHNOLOGIES, size=n_sites)
    mw = 10 ** rng.uniform(0.0, 2.0, size=n_sites)  # 1 to 100 MW(p)
    hours = rng.uniform(1.0, 4.0, size=n_sites)  # synthetic MWh/MW ratio of the fake battery sites
    site_ids = [f"SYN{i:04d}" for i in range(n_sites)]
    block_ids = [f"SYN-BLK-{i % n_blocks:02d}" for i in range(n_sites)]
    # 23 months: the window runs from 2024-12 to the anchor 2026-10, so the demo covers the 2024-12 rho
    # month of the plan 7.5 2024 comparison (SC12) and every month of the 2025 flow year.
    n_months = 23
    months = [anchor - pd.offsets.MonthBegin(m) for m in range(n_months - 1, -1, -1)]
    post_rows = []
    start_back = rng.integers(0, n_months, size=n_sites)  # months before the anchor the fake works began
    for i in range(n_sites):
        for j, month in enumerate(months):
            back = n_months - 1 - j  # months between this month and the anchor
            p = 0.05 if back > start_back[i] else (0.4 if back > start_back[i] - 3 else 0.9)
            post_rows.append({"site_id": site_ids[i], "month": str(month.to_period("M")), "p_construction": p,
                              "capacity_mw": mw[i], "capacity_mwh": mw[i] * hours[i] if techs[i] == "battery"
                              else 0.0, "technology": techs[i], "state": states[i % len(states)],
                              "block_id": block_ids[i]})
    posteriors = pd.DataFrame(post_rows)
    # The pipeline holds the sites under construction at the anchor (p_construction high in the anchor month).
    pipe = posteriors[(posteriors["month"] == str(anchor.to_period("M")))
                      & (posteriors["p_construction"] >= 0.5)].copy()
    start_of_site = {sid: str(months[n_months - 1 - int(s)].to_period("M"))
                     for sid, s in zip(site_ids, start_back)}
    pipe["start_month"] = pipe["site_id"].map(start_of_site)
    pipeline = pipe[["site_id", "start_month", "capacity_mw", "capacity_mwh", "technology"]].reset_index(
        drop=True)

    # Recall curve rising with log10 size, clipped to [0.2, 0.99], with a synthetic 95 % band (lo, hi) of the
    # same shape `bo.models.recall_curve` writes; generation parameters of the fake data.
    grid = 10 ** np.linspace(0.0, 2.5, 30)
    r = np.clip(1.0 / (1.0 + np.exp(-3.0 * (np.log10(grid) - 1.0))), 0.2, 0.99)
    lo = np.clip(r - 0.05, 0.02, 1.0)
    hi = np.clip(r + 0.05, lo, 1.0)
    curve = pd.concat([pd.DataFrame({"technology": t, "size": grid, "recall": r, "lo": lo, "hi": hi,
                                     "size_col": "mw"}) for t in design.TECHNOLOGIES],
                      ignore_index=True)

    # Calibration table: area = capacity x (94 to 267) m2/MW of V3, shrinking with commissioning year (V16).
    cal_rows = []
    year_c = 0.04  # synthetic year effect of the fake data
    for tech in design.TECHNOLOGIES:
        for track in calibration_mod.TRACKS:
            cap = 10 ** rng.uniform(0.0, 1.7, 30)  # 1 to 50 MW of the fake sites
            year = rng.integers(2019, 2027, 30).astype(float)
            m2_per_mw = rng.uniform(94.0, 267.0, 30) * np.exp(-year_c * (year - 2022.5))
            cal_rows.append(pd.DataFrame({"site_id": [f"SYN-{tech}-{track}-{i:03d}" for i in range(30)],
                                          "area_m2": cap * m2_per_mw, "capacity": cap,
                                          "commissioning_year": year, "technology": tech, "track": track}))
    calibration_table = pd.concat(cal_rows, ignore_index=True)

    # Unmatched discovered sites: four of the synthetic battery sites draw their capacity from the A14 fit
    # instead of keeping it (plan 7.5). Areas follow the same 94 to 267 m2 per MW of V3, the commissioning
    # year is the anchor year (the SC11 sensitivity variant): all generation parameters of the fake data.
    unmatched_ids = [sid for sid, t in zip(site_ids, techs) if t == "battery"][:4]
    mw_of = dict(zip(site_ids, mw))
    unmatched_areas = pd.DataFrame({"site_id": unmatched_ids,
                                    "area_m2": [mw_of[s] * rng.uniform(94.0, 267.0) for s in unmatched_ids],
                                    "commissioning_year": float(anchor.year),
                                    "technology": "battery", "track": "A"})

    # Synthetic commitments of the demo (generation parameters of the fake data, not the real reference):
    # all four plan 7.5 sets, the two 2025 sets and the two 2024 sets of the SC12 comparison.
    commitments = pd.DataFrame({
        "commitment_set": [uncertainty_mod.COMMITMENT_SET_PRIMARY,
                           uncertainty_mod.COMMITMENT_SET_SECONDARY,
                           uncertainty_mod.COMMITMENT_SET_2024_REVISED,
                           uncertainty_mod.COMMITMENT_SET_2024_FIRST],
        "capacity_mw": [1000.0, 500.0, 400.0, 350.0],
        "capacity_mwh": [2000.0, 1000.0, 800.0, 700.0],
        "reference": ["synthetic generation parameter"] * 4,
        "source": ["synthetic generation parameter"] * 4,
        "quantity_type": ["observed"] * 4})

    # Synthetic registry "In Planung" table of the demo (generation parameters of the fake data, not the
    # registry snapshot): two states per technology, usable_mwh missing for the ground_pv rows like the
    # committed table of the registry report.
    planned_rows = []
    for tech, states in (("battery", ["Bayern", "Hamburg"]), ("ground_pv", ["Bayern", "Saarland"])):
        for st in states:
            n = int(rng.integers(2, 12))
            gross = float(rng.uniform(50.0, 600.0, n).sum())
            planned_rows.append({
                "technology": tech, "bundesland": st, "units": n, "gross_mw": gross,
                "net_mw": 0.9 * gross,
                "usable_mwh": float(rng.uniform(1.0, 4.0, n).sum()) if tech == "battery" else None})
    planned_registry = pd.DataFrame(planned_rows)
    return {"duration_draws": draws, "lag_draws": lags, "posteriors": posteriors, "pipeline": pipeline,
            "recall_curve": curve, "calibration": calibration_table, "unmatched_areas": unmatched_areas,
            "commitments": commitments, "planned_registry": planned_registry}


def run_synthetic(seed: int = paths.SEED) -> list[Path]:
    """Build the synthetic pipeline and write results/scenarios/synthetic_*.csv (no real data involved)."""
    inputs = make_synthetic_inputs(seed)
    out = paths.RESULTS / "scenarios"
    written = []
    table = durations_mod.completion_table(inputs["duration_draws"])
    written.append(write_aggregate(out / "synthetic_duration_summary.csv", table, data_label=SYNTHETIC_LABEL))
    primary = stock_mod.construction_stock(inputs["posteriors"], inputs["recall_curve"])
    lower = stock_mod.construction_stock(inputs["posteriors"], None)
    written.append(write_aggregate(out / "synthetic_stock.csv",
                                   pd.concat([primary, lower], ignore_index=True), data_label=SYNTHETIC_LABEL))
    fits = calibration_mod.fit_calibration(inputs["calibration"])
    rng = np.random.default_rng([seed, 9])
    summary = calibration_mod.calibration_summaries(fits, n_draws=design.N_BOOT, rng=rng)
    written.append(write_aggregate(out / "synthetic_calibration_summary.csv", summary,
                                   data_label=SYNTHETIC_LABEL))
    scen = scenarios_mod.operational_capacity_scenarios(
        inputs["pipeline"], inputs["duration_draws"], inputs["lag_draws"])
    written.append(write_aggregate(out / "synthetic_scenarios.csv", scen, data_label=SYNTHETIC_LABEL))
    mc = uncertainty_mod.monte_carlo_stock(inputs["posteriors"], inputs["recall_curve"],
                                          inputs["calibration"], inputs["unmatched_areas"])
    written.append(write_aggregate(out / "synthetic_stock_bands.csv", uncertainty_mod.stock_band_table(mc),
                                   data_label=SYNTHETIC_LABEL))
    written.append(write_aggregate(out / "synthetic_stock_bands_by_state.csv",
                                   uncertainty_mod.stock_band_state_table(mc),
                                   data_label=SYNTHETIC_LABEL))
    written.append(write_aggregate(out / "synthetic_rho.csv",
                                  uncertainty_mod.pipeline_gap_rho(mc, inputs["commitments"]),
                                  data_label=SYNTHETIC_LABEL))
    written.append(write_aggregate(out / "synthetic_secondary_outcomes.csv",
                                   uncertainty_mod.pipeline_secondary_outcomes(mc, inputs["commitments"]),
                                   data_label=SYNTHETIC_LABEL))
    planned = uncertainty_mod.load_planned_registry_capacity(inputs["planned_registry"])
    written.append(write_aggregate(out / "synthetic_planned_registry_capacity.csv",
                                   uncertainty_mod.planned_registry_capacity_table(
                                       planned, source="synthetic generation parameter"),
                                   data_label=SYNTHETIC_LABEL))
    return written


def run_real() -> list[Path]:
    """Run the plan 7.4/7.5 scenario stage on the real inputs. Refuses first if any input is missing.

    Writes duration_summary.csv (plan 7.4 P(D <= k) and the stall share), calibration_coefficients.csv,
    construction_stock.csv, construction_stock_bands.csv, construction_stock_bands_by_state.csv,
    pipeline_gap_rho.csv, pipeline_secondary_outcomes.csv, planned_registry_capacity.csv and
    operational_capacity_scenarios.csv; the scenario table reports the SC2 fallback count in its
    ``n_fallback`` column. The recall curve is filtered to the one curve the plan prescribes (Track A,
    primary H1 evaluation set, MW; SC7) before it reaches the stock; the plan 7.5 Monte Carlo (SC8) draws
    the stock bands and rho = U(2025-12) / commitments from the posteriors, the A14 fit, the curve band and
    the 50 km blocks, with the commitments of results/registry/bnetza_commitments.csv. The plan 7.5
    secondary outcomes (SC12) ride the same draws: the per-state stock bands, rho of U(2024-12) against the
    two 2024 commitment sets, the 2025 flow and the gap G, plus the observed registry "In Planung" stock
    of results/registry/registry_pipeline_planned_by_state.csv as a descriptive table next to them.
"""
    missing = [(label, p) for label, p in real_inputs() if not p.is_file()]
    if missing:
        print("refusing to run: missing input file(s) for the Phase 5 scenario stage:", file=sys.stderr)
        for label, p in missing:
            print(f"  {p}  ({label})", file=sys.stderr)
        raise SystemExit(1)
    (duration_draws, lag_draws, posteriors, pipeline, recall_curve, calibration_table, unmatched_areas,
     commitments, planned_csv) = [p for _, p in real_inputs()]
    out = paths.RESULTS / "scenarios"
    written = []
    written.append(write_aggregate(out / "duration_summary.csv",
                                   durations_mod.completion_table(duration_draws)))
    fits = calibration_mod.fit_calibration(calibration_table)
    rng = np.random.default_rng([paths.SEED, 9])
    summary = calibration_mod.calibration_summaries(fits, n_draws=design.N_BOOT, rng=rng)
    written.append(write_aggregate(out / "calibration_coefficients.csv", summary))
    curve = stock_mod.select_primary_recall_curve(recall_curve)
    primary = stock_mod.construction_stock(posteriors, curve)
    lower = stock_mod.construction_stock(posteriors, None)
    written.append(write_aggregate(out / "construction_stock.csv",
                                   pd.concat([primary, lower], ignore_index=True)))
    mc = uncertainty_mod.monte_carlo_stock(posteriors, curve, calibration_table, unmatched_areas)
    written.append(write_aggregate(out / "construction_stock_bands.csv",
                                   uncertainty_mod.stock_band_table(mc)))
    written.append(write_aggregate(out / "construction_stock_bands_by_state.csv",
                                   uncertainty_mod.stock_band_state_table(mc)))
    written.append(write_aggregate(out / "pipeline_gap_rho.csv",
                                  uncertainty_mod.pipeline_gap_rho(mc, commitments)))
    written.append(write_aggregate(out / "pipeline_secondary_outcomes.csv",
                                   uncertainty_mod.pipeline_secondary_outcomes(mc, commitments)))
    planned = uncertainty_mod.load_planned_registry_capacity(planned_csv)
    written.append(write_aggregate(out / "planned_registry_capacity.csv",
                                   uncertainty_mod.planned_registry_capacity_table(
                                       planned, source=_repo_rel(planned_csv))))
    scen = scenarios_mod.operational_capacity_scenarios(pipeline, duration_draws, lag_draws)
    written.append(write_aggregate(out / "operational_capacity_scenarios.csv", scen))
    return written


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Phase 5 capacity scenarios (plan 7.4, 7.5, KICKOFF 6.5)")
    ap.add_argument("--synthetic", action="store_true",
                    help="run the synthetic software demo and write results/scenarios/synthetic_*.csv; "
                         "without it the real inputs of the plan are required")
    args = ap.parse_args(argv)
    written = run_synthetic() if args.synthetic else run_real()
    print(json.dumps([str(w) for w in written]))


if __name__ == "__main__":
    main()

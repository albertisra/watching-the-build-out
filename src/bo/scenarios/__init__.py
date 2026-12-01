"""Phase 5 capacity scenario machinery (KICKOFF 6.5; analysis plan 7.4, 7.5; assumptions A14, A15).

Modules: `durations` (completion probabilities and the stall share from the plan 7.4 duration draws), `stock`
(the plan 7.5 construction stock U(t), recall-corrected primary and uncorrected lower bound), `calibration`
(the A14 footprint-to-capacity fit with a commissioning-year effect and posterior capacity draws),
`scenarios` (12- to 24-month operational-capacity scenarios with Monte Carlo bands), `uncertainty` (the
plan 7.5 Monte Carlo of U(t) and the pipeline-gap ratio rho) and `run` (the CLI).

Quantity types follow plan Section 0: durations are detected until a scenario consumes them; recall-corrected
totals, footprint-derived capacities and scenario paths are modelled. `results/` holds aggregates only
(plan Section 8); every writer of `bo.scenarios._io` refuses a per-site column.
"""

from bo.scenarios._io import (
    SITE_COLUMNS,
    SYNTHETIC_LABEL,
    SchemaError,
    assert_aggregate,
    write_aggregate,
)
from bo.scenarios.calibration import (
    CalibrationFit,
    calibration_summaries,
    fit_calibration,
)
from bo.scenarios.durations import (
    DURATION_DRAW_COLUMNS,
    K_MONTHS,
    STALL_K,
    completion_probabilities,
    completion_table,
    load_duration_draws,
)
from bo.scenarios.scenarios import (
    LAG_DRAW_COLUMNS,
    PIPELINE_COLUMNS,
    SCENARIO_QUANTILES,
    CommissioningDraws,
    commissioning_draws,
    load_lag_draws,
    load_pipeline,
    operational_capacity_scenarios,
)
from bo.scenarios.stock import (
    POSTERIOR_COLUMNS,
    VARIANT_LOWER,
    VARIANT_PRIMARY,
    construction_stock,
    load_posteriors,
    load_recall_curve,
    recall_at,
    select_primary_recall_curve,
    size_class_of,
)
from bo.scenarios.uncertainty import (
    AREA_COLUMNS,
    COMMITMENT_SET_PRIMARY,
    COMMITMENT_SET_SECONDARY,
    COMMITMENTS_COLUMNS,
    COMMITMENTS_SOURCE,
    RHO_MONTH,
    StockMC,
    load_commitments,
    load_unmatched_areas,
    monte_carlo_stock,
    pipeline_gap_rho,
    stock_band_table,
)

__all__ = [
    "AREA_COLUMNS",
    "COMMITMENTS_COLUMNS",
    "COMMITMENTS_SOURCE",
    "COMMITMENT_SET_PRIMARY",
    "COMMITMENT_SET_SECONDARY",
    "DURATION_DRAW_COLUMNS",
    "K_MONTHS",
    "LAG_DRAW_COLUMNS",
    "PIPELINE_COLUMNS",
    "POSTERIOR_COLUMNS",
    "RHO_MONTH",
    "SCENARIO_QUANTILES",
    "SITE_COLUMNS",
    "STALL_K",
    "SYNTHETIC_LABEL",
    "VARIANT_LOWER",
    "VARIANT_PRIMARY",
    "CalibrationFit",
    "CommissioningDraws",
    "SchemaError",
    "StockMC",
    "assert_aggregate",
    "calibration_summaries",
    "commissioning_draws",
    "completion_probabilities",
    "completion_table",
    "construction_stock",
    "fit_calibration",
    "load_commitments",
    "load_duration_draws",
    "load_lag_draws",
    "load_pipeline",
    "load_posteriors",
    "load_recall_curve",
    "load_unmatched_areas",
    "monte_carlo_stock",
    "operational_capacity_scenarios",
    "pipeline_gap_rho",
    "recall_at",
    "select_primary_recall_curve",
    "size_class_of",
    "stock_band_table",
    "write_aggregate",
]

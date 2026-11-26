"""Fixed design constants of the Phase 4 detector, copied from `docs/analysis_plan.md` v1.0.

Every value here is a pre-registered design choice [D] or threshold [P] of the plan; the section is named next
to it. Changing one needs a deviation entry in plan Section 13. Nothing here is a result.
"""

from __future__ import annotations

import pandas as pd

# Plan Section 1 (A70): last imagery month, temporal hold-out H, development period.
D_END = pd.Timestamp("2026-10-01")
H_START = pd.Timestamp("2025-11-01")
DEV_END = pd.Timestamp("2025-10-01")  # last month any fitted quantity may use

# Plan 4.1: five folds, fold 0 locked test fold, folds 1 to 4 development.
N_FOLDS = 5
TEST_FOLD = 0
DEV_FOLDS: tuple[int, ...] = (1, 2, 3, 4)

# Plan 2.4 (A81): detected if p >= theta in at least 2 usable months of the evaluation window.
MIN_DETECTED_MONTHS = 2

# Plan 7.1 (A82): minimum detectable size at fitted recall 0.8.
RECALL_TARGET = 0.8

# Plan 10 (A84): block bootstrap replicates, no interval below n = 10, Bonferroni for the 4 H1 cells.
N_BOOT = 2000
MIN_N_INTERVAL = 10
H1_PRIMARY_CELLS = 4
# Plan 7.1: the four H1 primary cells are technology x track; Track A is evaluated on all of fold 0, Track B on the
# fold-0 open-DOP targets. Evaluation-set names are `<base set>__<variant>` for sensitivity and subset variants.
H1_PRIMARY_SET = {"A": "fold0_all", "B": "fold0_open_dop"}
SET_SEP = "__"

TECHNOLOGIES: tuple[str, ...] = ("battery", "pv")

# Plan 2.2 and A80: size classes in MW(p), left-closed.
SIZE_CLASS_EDGES: tuple[float, ...] = (1.0, 5.0, 20.0, 100.0, float("inf"))
SIZE_CLASS_LABELS: tuple[str, ...] = ("1-5", "5-20", "20-100", ">=100")
LARGEST_CLASS_MIN_MW = {"battery": 100.0, "pv": 20.0}  # plan 7.1 primary cell

# A80 regions by federal state (full German names as in the queue's `bundesland`).
REGION_OF_STATE = {
    "Schleswig-Holstein": "north", "Hamburg": "north", "Niedersachsen": "north", "Bremen": "north",
    "Mecklenburg-Vorpommern": "north",
    "Brandenburg": "east", "Berlin": "east", "Sachsen": "east", "Sachsen-Anhalt": "east",
    "Thüringen": "east",
    "Bayern": "south", "Baden-Württemberg": "south",
    "Nordrhein-Westfalen": "west", "Hessen": "west", "Rheinland-Pfalz": "west", "Saarland": "west",
}

SEASON_OF_MONTH = {12: "DJF", 1: "DJF", 2: "DJF", 3: "MAM", 4: "MAM", 5: "MAM",
                   6: "JJA", 7: "JJA", 8: "JJA", 9: "SON", 10: "SON", 11: "SON"}


def bonferroni_level(cells: int, family_level: float = 0.95) -> float:
    """Two-sided interval level after Bonferroni over `cells` primary cells (plan Section 10)."""
    return 1.0 - (1.0 - family_level) / cells


def base_set(set_name: str) -> str:
    """Evaluation set a variant belongs to: ``fold0_all__pass1_truth`` -> ``fold0_all``."""
    return set_name.split(SET_SEP)[0]


def is_h1_primary_cell(set_name: str, track: str) -> bool:
    """True for the H1 primary cell of `track` (and its sensitivity variants, which keep the cell's level so that
    the decision can be compared with the primary one, plan 11)."""
    return base_set(set_name) == H1_PRIMARY_SET.get(track)


def cell_level(set_name: str, track: str) -> float:
    """Interval level of a technology-track cell: the Bonferroni level of the four H1 primary cells (98.75 %) for
    the primary cells, 95 % otherwise (`docs/research/precision_floor.md` rule 2, plan Section 10). The only source
    of the level for the precision-floor lift test, the largest-class H1 intervals and the decision table."""
    return bonferroni_level(H1_PRIMARY_CELLS) if is_h1_primary_cell(set_name, track) else 0.95


def dev_window(n_months: int = 12) -> tuple[pd.Timestamp, pd.Timestamp]:
    """The development-period analogue of H: the `n_months` months ending at DEV_END (assumption M3)."""
    return DEV_END - pd.DateOffset(months=n_months - 1), DEV_END


def holdout_window() -> tuple[pd.Timestamp, pd.Timestamp]:
    return H_START, D_END


# ---------------------------------------------------------------------------------------------------- Phase 4 run
# Decided 2026-11-19 (docs/decisions_pending.md, item 4). The label mapping of item 3 lives in
# `bo.models.targets` (PRIMARY_MAPPING, TRACK_LABEL_PASS, date_metric_eligible).
EVAL_TRUTH_PASS = "post_dop"  # primary evaluation truth for both tracks (pass 2, fallback pass 1); pass 1 sensitivity

# Plan 5 / A12 originally: 300 author-labelled sites. Superseded by plan Section 13, row of 2026-11-20
# "Model-assisted labels ...": the gate is `bo.models.label_sources.check_gate` (fold 0 author, folds 1 to 4 model).
# Kept for reference only; no code path gates on it.
MIN_LABELLED_SITES = 300

# Plan 5: blind-relabel agreement is computed before Phase 4 (KICKOFF Section 7, Phase 3 acceptance). If the share of
# start_label pairs within 1 month is below 0.7, H2 decisions are marked "limited by label noise".
RELABEL_AGREEMENT_FILE = ("labels", "relabel_agreement.csv")  # under results/: the author's self-relabel agreement
MODEL_AGREEMENT_FILE = ("labels", "model_author_agreement.csv")  # under results/: model versus author on fold 0
NOISE_FLOOR_START_WITHIN_1 = 0.7

# Precision floor (docs/research/precision_floor.md; logged in plan Section 13 on 2026-11-19).
PRECISION_FLOOR = 0.5  # minimum precision at the operating point for any recall-versus-size point
MIN_DETECTIONS_FOR_FLOOR = 10  # tp + fp below this: precision not evaluable (A84, n < 10)

# Modelled conversion of a per-chip false-positive rate to false positives per 1,000 km2: one evaluation cell
# is the square around the 40 m centre disk of the features (bo.features.spatial.CENTRE_RADIUS_M).
SCAN_CELL_KM2 = (2 * 40.0 / 1000.0) ** 2

# ---------------------------------------------------------------------------------------------------- sensitivities
# Values of the pre-registered sensitivities that run inside the single fold-0 run (`bo.models.sensitivities`).
SCAN_CELL_SIDES_M: tuple[float, ...] = (40.0, 80.0, 160.0)  # M12; 80 m is the primary cell
FLOOR_SENSITIVITY: tuple[float, ...] = (0.4, 0.6)  # M10
CONTRADICTION_THRESHOLDS: tuple[float, ...] = (0.3, 0.5, 0.7)  # M9, classifier-based variant
DETECTION_RULE_MONTHS_SENSITIVITY: tuple[int, ...] = (1, 3)  # S22 (A81)
SIZE_THRESHOLDS_SENSITIVITY_MW: tuple[float, ...] = (5.0, 10.0)  # S11 (A1, A2)
LOW_CONFIDENCE = 1  # S4: label confidence 1 (low) of 1 to 3 (data/labels/README.md)
N_FURTHER_SEEDS = 3  # S21 (A17): seeds SEED + 1, SEED + 2, SEED + 3

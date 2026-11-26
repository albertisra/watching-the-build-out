"""Register of the pre-registered sensitivities that concern the Phase 4 fold-0 run (plan 9, 11; review M7).

Plan 9 runs fold 0 once. Every sensitivity that needs fold-0 results therefore has to be computed inside that run,
from frozen components, or be logged in plan Section 13 before labels with how it will (or will not) touch fold 0.
`REGISTER` lists each one with its handling:

* ``in_run``: computed by `bo.models.phase4.run` in the single fold-0 run; `name` is the variant name in the output
  tables (`phase4_sensitivity_h1.csv`, `phase4_timeline_errors_summary.csv`, ...).
* ``development_only``: needs an input that does not exist yet (another fold file, another feature table); the
  Section 13 entry "Fold-0 sensitivity scope" restricts it to development folds out of fold (`bo.models.devsens`).
* ``pending_timeline``: needs a timeline model variant that `bo.timeline` does not provide yet (owner:
  changepoint-statistician). The real run refuses while any entry is pending.
* ``not_fold0``: belongs to H3, H4, H5 or Phase 3; no fold-0 detector or timeline result is involved.

`REQUIRED_PLAN_ENTRIES` are the bold titles of the Section 13 entries logged with this fix (texts first written in
`docs/research/phase4_review_fixes.md`). The real run refuses until each is in Section 13 of the plan, so no rule
implemented here can be applied to labels before it is logged. `phase4.run` writes the register to
`phase4_sensitivity_register.csv`.
"""

from __future__ import annotations

import pandas as pd

from bo import paths

IN_RUN, DEV_ONLY, PENDING, NOT_FOLD0 = "in_run", "development_only", "pending_timeline", "not_fold0"

# (id, change, affects, handling, variant name in the outputs or "", how)
REGISTER: tuple[tuple[str, str, str, str, str, str], ...] = (
    ("13-380(a)", "clear onset as detector target", "H1", IN_RUN, "onset_clear",
     ("detectors refit with the frozen hyperparameters on clear-onset pass-1 (A) or pass-2 (B) targets, theta "
     "reselected on development folds, frozen, scored against clear-onset pass-2 truth")),
    ("13-381", "pass-1 evaluation truth", "H1, H2", IN_RUN, "pass1_truth",
     "frozen primary models scored against pass-1 truth; paired track difference and decision table carry it"),
    ("F5", "without EXPERIMENTAL columns", "H1", IN_RUN, "no_experimental",
     "detectors refit without the experimental columns, frozen hyperparameters, theta reselected, frozen"),
    ("M6", "isotonic calibration", "H1", IN_RUN, "isotonic",
     "detectors refit with isotonic calibration, theta reselected, frozen; reliability and Brier on fold 0"),
    ("M7, M13", "the other window variant", "H1", IN_RUN, "variant_other",
     "the tuned configuration of the variant not chosen, theta on its own out-of-fold scores, frozen"),
    ("M9", "DOP contradiction source and threshold", "H1", IN_RUN, "contradiction_*",
     ("Track A on fold 0 with contradicted detections as errors: author pass-2 answer (primary of the variant) "
     "and the classifier at 0.3, 0.5, 0.7")),
    ("M10", "precision floor 0.4 and 0.6; plain F1 operating point", "H1", IN_RUN, "floor_0.4, floor_0.6, plain_f1",
     "gate rerun at 0.4 and 0.6 on the primary site tables; plain F1 theta selected on development folds and frozen"),
    ("M11", "area-only DOP classifier", "H1", IN_RUN, "dop_area_only",
     "Track B detectors refit on the slot of an area-only DOP classifier (frozen), theta reselected, frozen"),
    ("M12", "scan cell 40 m and 160 m", "H1", IN_RUN, "cell side column of phase4_fp_per_1000km2.csv",
     "random-negative rate scaled to 40, 80 and 160 m cells"),
    ("M15", "flights with a known flight date only", "H1", IN_RUN, "flight_date_known",
     "both tracks on the open-DOP targets whose flight has a published flight date; paired difference"),
    ("M4 (review)", "targets with a usable DOP flight", "H1", IN_RUN, "with_dop_flight",
     "secondary paired comparison on open-DOP targets with at least one usable dated flight"),
    ("M16", "Track B timeline without the DOP emission", "H2", IN_RUN, "no_dop_emission",
     "frozen Track B timeline decoded without the DOP emission"),
    ("S4", "drop low-confidence labels", "H1, H2", IN_RUN, "low_confidence_dropped",
     "targets with label confidence 1 removed from the evaluation (frozen models)"),
    ("S4", "bracket midpoint", "H1, H2", IN_RUN, "bracket_midpoint",
     "evaluation truth and H2 brackets from the bracket midpoint (frozen models; training keeps masked brackets)"),
    ("S5", "start = entry to UC (S')", "H2", IN_RUN, "s_prime",
     "S' from the frozen HMM against the struct bracket"),
    ("S11", "size thresholds 5 and 10 MW(p)", "H1", IN_RUN, "size_threshold_5mw, size_threshold_10mw",
     "positive targets below the threshold removed from the evaluation (frozen models)"),
    ("S21", "three further seeds", "H1", IN_RUN, "seed_*",
     ("detectors and DOP classifiers are deterministic given the data (tested), so the seed enters through the "
     "bootstrap only: H1 cells and the floor recomputed with seeds SEED + 1 to SEED + 3")),
    ("S22", "detection rule 1 and 3 months", "H1", IN_RUN, "detection_rule_k1, detection_rule_k3",
     "theta reselected for k on the development out-of-fold scores, frozen, fold 0 scored with k"),
    ("M4", "S2-only usable months", "H1", IN_RUN, "s2_only_usable",
     "site scores recomputed with Sentinel-2-only usable months (frozen models and theta)"),
    ("13-2026-11-20 (e)", "training labels of high model confidence only", "H1, H2", IN_RUN, "train_high_confidence",
     ("detectors and timelines refit on development items whose model label has item confidence 3 (frozen "
      "hyperparameters and timeline configuration), theta reselected, frozen; fold 0 scored against author labels")),
    ("S1", "blocks 25 km, 100 km, by state", "H1 to H3", DEV_ONLY, "",
     "a different block size gives a different test fold; development folds only"),
    ("S2, M3", "hold-out 6 and 24 months", "H1, H2", DEV_ONLY, "",
     "moves DEV_END and H; development folds only"),
    ("S6", "SCL blacklist, CLD 10/30/50", "H1, H2", DEV_ONLY, "", "needs alternative feature tables"),
    ("S7", "keep s2_flag_bright months", "H2", DEV_ONLY, "", "needs an alternative feature table"),
    ("S8", "two-month composites", "H2", DEV_ONLY, "", "needs an alternative feature table"),
    ("S18", "two orbits as separate series", "H2", DEV_ONLY, "", "needs an alternative feature table"),
    ("F1, F2, F4", "centre radius, valid share, trailing window", "H1, H2", DEV_ONLY, "",
     "needs alternative feature tables"),
    ("S9, S10", "site grouping and co-location distance", "H1 to H3", DEV_ONLY, "",
     "needs registry site tables at other distances; the queue items are fixed"),
    # S3, S15, S16, S17: bo.timeline.variants, fitted and frozen in phase4.run before fold 0
    # (phase4.timeline_variants; docs/research/timeline_sensitivities.md Section 3).
    ("S3", "three states, U to UC skip, Erlang UC, Student-t, Viterbi", "H2, H3", IN_RUN,
     "s3_three_state, s3_skip_u_uc, s3_erlang_uc, s3_student_t, s3_viterbi",
     "bo.timeline.variants refits on the frozen features and decodes fold 0 (HMM); fitted before the freeze, fold 0 decoded once in phase4.run"),
    ("S15", "pooled emissions", "H2", IN_RUN, "s15_pooled_emissions",
     "bo.timeline.variants, emissions from both technologies (HMM, BOCPD); fitted before the freeze, fold 0 decoded once in phase4.run"),
    ("S16", "BOCPD hazard fixed at grid middle", "H2", IN_RUN, "s16_hazard_mid",
     ("lambda = 24 sqrt(2) (geometric grid midpoint), beta0, lag, tau retuned on development folds "
      "(variants.tune_s16); fitted before the freeze, fold 0 decoded once in phase4.run")),
    ("S17", "harmonic seasonality", "H2", IN_RUN, "s17_harmonic",
     "bo.timeline.variants, yoy features to levels plus annual harmonic (HMM, BOCPD); fitted before the freeze, fold 0 decoded once in phase4.run"),
    ("S12, S13, S14", "registry-side H3 sensitivities", "H3", NOT_FOLD0, "", "H3, after the registry join"),
    ("S19, S20", "footprint and recall correction", "H4", NOT_FOLD0, "", "Phase 5"),
)

REQUIRED_PLAN_ENTRIES: tuple[str, ...] = (
    "Fold-0 sensitivity scope",
    "Precision-floor level and DOP contradiction counting",
    "Track B evidence that shares the DOP with the truth",
    "Decision-table branches outside the registered rule",
)


class SensitivityNotReadyError(RuntimeError):
    """The real run would consume fold 0 before every pre-registered sensitivity is wired or logged."""


def register_table() -> pd.DataFrame:
    return pd.DataFrame(list(REGISTER), columns=["id", "change", "affects", "handling", "variant", "how"])


def pending() -> list[str]:
    return [f"{r[0]} ({r[1]})" for r in REGISTER if r[3] == PENDING]


def _section13(plan_text: str) -> str:
    i = plan_text.find("## 13.")
    return plan_text[i:] if i >= 0 else ""


def missing_plan_entries(plan_text: str | None = None) -> list[str]:
    text = plan_text if plan_text is not None else (paths.DOCS / "analysis_plan.md").read_text()
    s13 = _section13(text)
    return [e for e in REQUIRED_PLAN_ENTRIES if f"**{e}" not in s13]


def check_ready(plan_text: str | None = None) -> None:
    """Raise unless no sensitivity is pending and every required Section 13 entry is logged."""
    problems = []
    if pending():
        problems.append("timeline sensitivities not wired: " + "; ".join(pending()))
    miss = missing_plan_entries(plan_text)
    if miss:
        problems.append("Section 13 entries not logged: " + "; ".join(miss))
    if problems:
        raise SensitivityNotReadyError("the fold-0 run would lose pre-registered sensitivities: "
                                       + " | ".join(problems))

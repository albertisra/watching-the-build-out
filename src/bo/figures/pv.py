"""PV track figures (development folds 1 to 4). Run ``uv run python -m bo.figures.pv``.

Reads named result tables in ``results/dl/`` and plots them. No statistic is computed here:
only reshaping and selection of columns already in the tables. Writes SVG + PNG to
``figures/pv/``, ``figures/pv/README.md`` and ``figures/manifest.csv`` rows for this module.
"""
from __future__ import annotations

import csv
import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from bo import paths
from bo.paths import SEED

ROOT = Path(paths.__file__).resolve().parents[2]
RES = ROOT / "results" / "dl"
OUT = ROOT / "figures" / "pv"
F_GROUP = RES / "pv_dev_taskA_by_group.csv"
F_SUM = RES / "pv_dev_taskA_summary.csv"
F_IMG = RES / "pv_taskB_image.csv"
F_LEAD = RES / "pv_taskB_lead.csv"
F_DIAG = RES / "pv_lead_diagnostics.csv"
F_READ = RES / "pv_primary_readings.csv"
F_TAIL = RES / "pv_dev_taskB_timing_tails.csv"
F_FALSE = RES / "pv_dev_taskB_false_detections.csv"

# Okabe-Ito colour-blind-safe palette, one colour per arm, fixed across figures.
ARM_COL = {"sc": "#0072B2", "pt": "#D55E00", "gbt": "#009E73", "lr5": "#CC79A7",
           "vv_median": "#E69F00", "gb_mask": "#56B4E9", "gb_cues": "#999999"}
ARM_LAB = {"sc": "SC (image model)", "pt": "PT (image model)", "gbt": "GBT", "lr5": "LR5",
           "vv_median": "VV median"}
DEV = "Development folds 1 to 4 only, fold 0 never loaded; spatial guard only (DLA2)."
SRC_CREDIT = ("Contains modified Copernicus Sentinel data 2015-2026. Registry: Marktstammdatenregister, "
              "Bundesnetzagentur, dl-de/by-2.0 (modified). OSM-derived negatives: (c) OpenStreetMap contributors (ODbL).")


def style() -> None:
    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 9, "axes.titlesize": 10, "axes.labelsize": 9,
        "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
        "grid.color": "#dddddd", "grid.linewidth": 0.6, "axes.axisbelow": True,
        "svg.hashsalt": str(SEED), "figure.dpi": 100, "savefig.dpi": 200,
    })


def _need(df: pd.DataFrame, cols: list[str], what: str) -> None:
    miss = [c for c in cols if c not in df.columns]
    if miss:
        raise KeyError(f"{what}: missing columns {miss}")


def _finish(fig, name: str, title: str, label: str, source: str, note: str = "") -> list[Path]:
    fig.suptitle(title, x=0.01, ha="left", fontsize=11, fontweight="bold")
    txt = f"{label}\n{note}\n{source}\n{SRC_CREDIT}".replace("\n\n", "\n")
    fig.text(0.01, 0.005, "\n".join(textwrap.fill(t, 135) for t in txt.split("\n")),
             fontsize=6.5, va="bottom", ha="left", color="#333333")
    paths_out = []
    for ext in ("svg", "png"):
        p = OUT / f"{name}.{ext}"
        fig.savefig(p, bbox_inches=None)
        paths_out.append(p)
    plt.close(fig)
    return paths_out


def _err(v, lo, hi):
    lo = np.where(np.isnan(lo), v, lo)
    hi = np.where(np.isnan(hi), v, hi)
    return np.vstack([np.clip(v - lo, 0, None), np.clip(hi - v, 0, None)])


def fig1() -> list[Path]:
    d = pd.read_csv(F_GROUP)
    _need(d, ["arm", "grouping", "level", "n", "value", "block_lo", "block_hi"], F_GROUP.name)
    d = d[(d.grouping == "cap_class") & d.arm.isin(ARM_LAB)]
    classes = ["1-5 MW", "5-20 MW", "20-100 MW", ">=100 MW"]
    fig, ax = plt.subplots(figsize=(8.2, 5.4))
    fig.subplots_adjust(top=0.84, bottom=0.27, left=0.09, right=0.98)
    w = 0.15
    for i, arm in enumerate(ARM_LAB):
        s = d[d.arm == arm].set_index("level").reindex(classes)
        x = np.arange(4) + (i - 2) * w
        ax.errorbar(x, s.value, yerr=_err(s.value.values, s.block_lo.values, s.block_hi.values),
                    fmt="o", ms=4, capsize=2, color=ARM_COL[arm], label=ARM_LAB[arm])
    n = d[d.arm == "sc"].set_index("level").reindex(classes).n
    ax.set_xticks(range(4), [f"{c}\n(n = {int(n[c])})" for c in classes])
    ax.set_xlabel("Capacity class (MW, registry; positives only)")
    ax.set_ylabel("Recall at the primary 5 % FPR threshold (share of positives)")
    ax.set_ylim(0.3, 1.03)
    ax.legend(ncol=5, fontsize=7, loc="lower center", bbox_to_anchor=(0.5, 1.0), frameon=False)
    ax.text(0.01, 0.03, "EXPLORATORY: stop rule fired (DV-PV1).\n>=100 MW: n = 7, no interval available in the table.",
            transform=ax.transAxes, fontsize=7.5, color="#B00020", va="bottom")
    return _finish(fig, "pv_fig1_taskA_recall_by_capacity",
                   "PV Task A: recall by capacity class (exploratory)",
                   "Quantity: detected (model output from imagery) against observed registry capacity class. Bars: 95 % spatial block-bootstrap interval from the table.",
                   f"Source: results/dl/{F_GROUP.name}. {DEV}")


def fig2() -> list[Path]:
    s = pd.read_csv(F_SUM)
    _need(s, ["arm", "population", "n", "n_pos", "roc_auc", "roc_auc_lo", "roc_auc_hi", "ap_lift", "ap_lift_lo", "ap_lift_hi"], F_SUM.name)
    pops = [("primary_confuser_negatives", "pooled"), ("within_queue", "queue"), ("within_pool", "pool"),
            ("within_pv_ee", "pv1"), ("within_queue_pool", "queue+pool")]
    arms = list(ARM_LAB)
    fig, axs = plt.subplots(2, 1, figsize=(8.4, 7.2), sharex=True)
    fig.subplots_adjust(top=0.92, bottom=0.2, left=0.1, right=0.98, hspace=0.12)
    w = 0.15
    for ax, (col, lab) in zip(axs, [("roc_auc", "ROC AUC (0 to 1)"), ("ap_lift", "AP lift (as tabulated)")]):
        for i, arm in enumerate(arms):
            r = s[s.arm == arm].set_index("population").reindex([p for p, _ in pops])
            x = np.arange(len(pops)) + (i - 2) * w
            ax.errorbar(x, r[col], yerr=_err(r[col].values, r[col + "_lo"].values, r[col + "_hi"].values),
                        fmt="o", ms=3.5, capsize=2, color=ARM_COL[arm], label=ARM_LAB[arm])
        ax.set_ylabel(lab)
    ref = s[s.arm == "sc"].set_index("population").reindex([p for p, _ in pops])
    axs[1].set_xticks(range(len(pops)), [f"{l}\n(n = {int(ref.n[p])}, pos = {int(ref.n_pos[p])})" for p, l in pops])
    axs[1].set_xlabel("Evaluation population (development folds 1 to 4)")
    axs[0].legend(ncol=5, fontsize=7, loc="lower left", frameon=False)
    return _finish(fig, "pv_fig2_taskA_summary_by_population",
                   "PV Task A: AUC and AP lift per arm and population",
                   "Quantity: detected (model output from imagery) against observed registry and labelled sites. Bars: 95 % spatial block-bootstrap interval from the table.",
                   f"Source: results/dl/{F_SUM.name}. {DEV} Population names as in the table: pooled = primary_confuser_negatives, pv1 = within_pv_ee.")


def fig3() -> list[Path]:
    b = pd.read_csv(F_IMG)
    _need(b, ["arm", "tau", "event", "period", "n", "mdae", "mdae_lo", "mdae_hi", "share_within_2", "share_within_2_lo", "share_within_2_hi"], F_IMG.name)
    b = b[(b.tau == 0.5) & (b.period == "all") & b.arm.isin(["sc", "pt"])]
    fig, axs = plt.subplots(1, 2, figsize=(8.4, 4.8))
    fig.subplots_adjust(top=0.86, bottom=0.34, left=0.09, right=0.98, wspace=0.3)
    evs = ["struct", "complete"]
    for ax, (col, lab) in zip(axs, [("mdae", "Median absolute error of detected month (months)"),
                                    ("share_within_2", "Share of sites within 2 months (0 to 1)")]):
        for i, arm in enumerate(["sc", "pt"]):
            r = b[b.arm == arm].set_index("event").reindex(evs)
            x = np.arange(2) + (i - 0.5) * 0.25
            ax.errorbar(x, r[col], yerr=_err(r[col].values, r[col + "_lo"].values, r[col + "_hi"].values),
                        fmt="o", ms=5, capsize=3, color=ARM_COL[arm], label=ARM_LAB[arm])
        n = int(b.n.iloc[0])
        ax.set_xticks(range(2), [f"{e}\n(n = {n})" for e in evs])
        ax.set_xlim(-0.6, 1.6)
        ax.set_xlabel("Event (struct = construction start,\ncomplete = completion)")
        ax.set_ylabel(lab)
    tl = pd.read_csv(F_TAIL)
    _need(tl, ["arm", "tau", "event", "n_early_gt24", "n", "share_within_2_without_gt24"], F_TAIL.name)
    tl = tl[tl.tau == 0.5].set_index(["arm", "event"])
    for i, arm in enumerate(["sc", "pt"]):
        xs = np.arange(2) + (i - 0.5) * 0.25
        ys = [tl.loc[(arm, e), "share_within_2_without_gt24"] for e in evs]
        axs[1].plot(xs, ys, "x", color=ARM_COL[arm], ms=7, mew=1.6,
                    label=f"{ARM_LAB[arm]} without items > 24 months off" if i == 0 else f"{ARM_LAB[arm]}, same")
    k = int(tl.loc[("sc", "struct"), "n_early_gt24"])
    axs[1].text(0.02, 0.02, f"{k} of {int(tl.loc[('sc', 'struct'), 'n'])} SC struct items more than 24 months early.\nCrosses: share within 2 months\nwithout items more than 24 months off.",
                transform=axs[1].transAxes, fontsize=6.8, color="#B00020", va="bottom")
    axs[0].set_ylim(-0.3, None)
    axs[1].set_ylim(0.3, 1.02)
    axs[0].legend(fontsize=7.5, frameon=False)
    return _finish(fig, "pv_fig3_taskB_timing_error",
                   "PV Task B step 1: timing error, tau = 0.5",
                   "Quantity: detected month (imagery) against ai_v3 pass-1 model labels, which are model labels and not registry dates. Bars: 95 % interval from the table.",
                   f"Source: results/dl/{F_IMG.name} (period = all); results/dl/{F_TAIL.name} (tails). {DEV}",
                   "Small n: timing checked against model labels (ai_v3) on 29 queue items only; no timing check for the other sites.")


def fig4() -> list[Path]:
    l = pd.read_csv(F_LEAD)
    dg = pd.read_csv(F_DIAG)
    _need(l, ["lead", "population", "n", "median", "median_lo", "median_hi"], F_LEAD.name)
    _need(dg, ["population", "median_trunc_given_le_max_bound", "median_trunc_given_le_max_bound_lo",
               "median_trunc_given_le_max_bound_hi", "max_truncation_bound", "n"], F_DIAG.name)
    lc = l[(l.lead == "L_C") & (l.population == "primary_cohort")].iloc[0]
    lr = l[(l.lead == "L_R") & (l.population == "primary_cohort")].iloc[0]
    dr = dg[dg.population == "pooled"].iloc[0]
    fig, ax = plt.subplots(figsize=(8.4, 5.4))
    fig.subplots_adjust(top=0.9, bottom=0.34, left=0.36, right=0.97)
    cap = float(dr.max_truncation_bound)
    rd = pd.read_csv(F_READ)
    rd = rd[rd.reading == "lead_L_R"].iloc[0]
    ph, res = float(rd.p_holm), rd.result
    rb = dg[dg.population == "reporting_bound_L_R"].iloc[0]
    sens = dg[(dg.lead == "L_C") & (dg.population == "b2_excl_no_ground_pv_reference")].iloc[0]
    lb98 = float(rb.median_trunc_given_le_max_bound_lo_adj)
    lb = float(rb.median_trunc_given_le_max_bound)
    rows = [
        (3, f"L_C: first detected month to registry\ncommissioning (primary, n = {int(lc.n)})", lc["median"], lc.median_lo, lc.median_hi, "#0072B2", "o", False),
        (2, f"L_C sensitivity without unmatched reference\n(exploratory, post-review, n = {int(sens.n)})", sens.median_trunc, sens.median_trunc_lo, sens.median_trunc_hi, "#0072B2", "D", False),
        (1, f"L_R pre-registered (NPMLE, n = {int(lr.n)}):\nmedian at least {lb:.2f} months; lower 98.75 %\nbound {lb98:.2f}; Holm p = {ph:.3f}, {res}", lb, lb98, None, "#D55E00", ">", True),
        (0, f"L_R: conditional median, leads <= {cap:.0f} months\n(exploratory, n = {int(dr.n)})", dr.median_trunc_given_le_max_bound,
         dr.median_trunc_given_le_max_bound_lo, dr.median_trunc_given_le_max_bound_hi, "#D55E00", "s", False),
    ]
    for y, lab, m, lo, hi, c, mk, open_ in rows:
        if open_:
            ax.annotate("", xy=(47.8, y), xytext=(m, y), arrowprops={"arrowstyle": "->", "color": c, "lw": 1.6})
            ax.plot([m, m], [y - 0.12, y + 0.12], "-", color=c, lw=2.4)
            ax.plot([lo, lo], [y - 0.12, y + 0.12], "-", color=c, lw=1.2)
            ax.plot([lo, m], [y, y], ":", color=c, lw=1.2)
            ax.text(47.5, y + 0.18, f"not identified above {cap:.0f} months", va="bottom", ha="right", fontsize=7, color=c)
        else:
            ax.errorbar([m], [y], xerr=[[m - lo], [hi - m]], fmt=mk, color=c, capsize=3, ms=6)
    ax.set_yticks([r[0] for r in rows], [r[1] for r in rows], fontsize=7.5)
    ax.set_xlim(0, 48)
    ax.set_ylim(-0.6, 3.6)
    ax.set_xlabel("Median lead (months); positive = detection earlier than the registry date")
    ax.axvline(0, color="#555555", lw=0.8)
    ax.grid(axis="y", visible=False)
    return _finish(fig, "pv_fig4_lead_over_registry",
                   "PV lead of detection over the registry (development folds 1 to 4)",
                   "Quantity: detected first PV month (imagery) against observed registry registration and commissioning dates. Bars: 95 % interval from the tables. L_R pre-registered row: lower bound at 3.61 (thick tick) and 98.75 % lower bound (thin tick) with arrow, no point estimate, tail not identified. Sensitivity row: 95 % interval.",
                   f"Source: results/dl/{F_LEAD.name}; results/dl/{F_DIAG.name} (conditional median, bound row and L_C sensitivity, exploratory, added after the lead output was seen); results/dl/pv_primary_readings.csv (Holm p). {DEV}",
                   "Caveat (DV-PV1b): pre-construction site context can pull the detected month earlier, which biases both leads upward. Timing checked against model labels (ai_v3) on 29 queue items only; no timing check for the other sites.")


def fig5() -> list[Path]:
    f = pd.read_csv(F_FALSE)
    _need(f, ["population", "grouping", "level", "n", "value", "block_lo", "block_hi", "n_flagged"], F_FALSE.name)
    neg = f[(f.population == "task_a_negatives") & (f.grouping == "neg_group")]
    cat = f[(f.population == "task_a_negatives") & (f.grouping == "all")]
    pl = f[(f.population == "registry_planned") & (f.grouping == "all")]
    lab_neg = {"battery_site": "battery sites", "lookalike": "look-alikes (OSM land use)", "pilot": "pilot sites", "random_land": "random land"}
    rows = [(r.level, lab_neg.get(r.level, r.level), r) for r in neg.itertuples()]
    rows = [("all", "all Task A negatives", cat.iloc[0])] + [(a, b, c) for a, b, c in rows]
    rows.append(("planned", "registry-planned sites (not yet built)", pl.iloc[0]))
    fig, ax = plt.subplots(figsize=(8.4, 4.6))
    fig.subplots_adjust(top=0.88, bottom=0.34, left=0.34, right=0.97)
    ys = np.arange(len(rows))[::-1]
    for y, (k, lab, r) in zip(ys, rows):
        c = "#D55E00" if k == "planned" else "#0072B2"
        ax.errorbar([r.value], [y], xerr=[[r.value - r.block_lo], [r.block_hi - r.value]], fmt="o", color=c, capsize=3)
    ax.set_yticks(ys, [f"{lab}\n(n = {int(r.n)}, flagged = {int(r.n_flagged)})" for _, lab, r in rows], fontsize=7.5)
    ax.set_xlabel("Share of sites with a decoded PV month (0 to 1), SC arm, tau = 0.5")
    ax.set_xlim(-0.01, 0.5)
    ax.grid(axis="y", visible=False)
    return _finish(fig, "pv_fig5_false_detections",
                   "PV Task B: false detections on negatives, and registry-planned sites",
                   "Quantity: detected (decoded PV month, imagery) on labelled negatives and on registry-planned sites (registry status observed). Bars: 95 % spatial block-bootstrap interval from the table. Planned sites are not confirmed negatives: a decoded month may be a true early detection.",
                   f"Source: results/dl/{F_FALSE.name}. {DEV} Post-hoc exploratory check (DV-PV1b).")


FIGS = [
    (fig1, "pv_fig1_taskA_recall_by_capacity", [F_GROUP], "Task A recall at the primary 5 % FPR threshold by capacity class, five arms, with 95 % intervals (exploratory, DV-PV1)."),
    (fig2, "pv_fig2_taskA_summary_by_population", [F_SUM], "Task A ROC AUC and AP lift per arm for five evaluation populations, with 95 % intervals."),
    (fig3, "pv_fig3_taskB_timing_error", [F_IMG, F_TAIL], "Task B step 1: median absolute error and share within 2 months for SC and PT at tau 0.5, struct and complete events (n = 29), with the share without items more than 24 months off and the count of early tails."),
    (fig4, "pv_fig4_lead_over_registry", [F_LEAD, F_DIAG, F_READ], "Median lead over the registry: L_C primary, L_R pre-registered as a lower bound with Holm p (no point estimate) and the exploratory conditional L_R median."),
    (fig5, "pv_fig5_false_detections", [F_FALSE], "Share of negatives and of registry-planned sites with a decoded PV month, by negative category."),
]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    style()
    for fn, *_ in FIGS:
        fn()
    man = ROOT / "figures" / "manifest.csv"
    old = []
    if man.exists():
        old = [r for r in csv.reader(man.open()) if r and not r[0].startswith("figures/pv/")]
    if not old:
        old = [["figure", "function", "inputs"]]
    for fn, name, ins, _ in FIGS:
        old.append([f"figures/pv/{name}.svg", f"bo.figures.pv.{fn.__name__}",
                    ";".join(str(i.relative_to(ROOT)) for i in ins)])
    with man.open("w", newline="") as fh:
        csv.writer(fh).writerows(old)
    lines = ["# PV track figures", "",
             ("All figures: development folds 1 to 4 only (fold 0 never loaded; spatial guard only, DLA2). "
              "Every quantity is detected (model output from imagery); registry dates are observed. "
              "Aggregates only, no site ids, no maps. Rebuild: `uv run python -m bo.figures.pv`."), "",
             "| Figure | Source file(s) | Caption |", "|---|---|---|"]
    for fn, name, ins, cap in FIGS:
        lines.append(f"| `{name}.svg` / `.png` | {', '.join('`results/dl/' + i.name + '`' for i in ins)} | {cap} |")
    (OUT / "README.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()

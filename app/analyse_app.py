"""Local analysis workbench. Start with `make analyse`.

An exploration tool for the processed tables: registry ground truth, Sentinel features,
market data and labelling coverage. Every number is computed from the files under `data/`
at run time; nothing is stored or published by this app.

Guardrails kept by design:
* fold 0 stays the locked test fold. The app marks fold-0 sites and never scores anything.
* registry dates are shown descriptively only (observed quantities); they are never an
  input to any model here, and no model is fitted in this app.
* aggregates by federal state, month or size class only; no site coordinates are shown.
* label answers are never read; the Labels tab shows counts only.
* nothing derived from Mecklenburg-Vorpommern orthophotos (the app reads no images).
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from bo import paths
from bo.analysis import aggregate as agg
from bo.analysis import loaders

st.set_page_config(page_title="Build-out analysis workbench", layout="wide")

CAP_CHANGE_DAY = pd.Timestamp("2022-05-11")  # plan 7.6 and Section 13: delivery day of the cap change

PHASE_STATUS = {
    # statuses from docs/RESUME.md (2026-12-04); no result is stated anywhere in this app
    0: "complete, approved 2026-11-12 / 2026-11-16",
    1: "complete, approved 2026-11-19",
    2: "complete, approved 2026-11-19",
    3: "features, app and queue complete; author labels complete 2026-12-03",
    4: "code, guards and run procedure complete; single registered run pending",
    5: "preparation complete (scan planner, scenarios); run after Phase 4 approval",
    6: "pre-registered link executed 2026-11-30; author review pending",
    7: "not started",
    8: "not started",
}
PHASE_TITLES = {
    0: "Setup and research brief",
    1: "Registry ground truth",
    2: "Imagery pipelines",
    3: "Physics features and labelling",
    4: "Detection and timelines",
    5: "Discovery and scenarios",
    6: "Market link",
    7: "Review and write-up",
    8: "Polish",
}


@st.cache_data(show_spinner=False)
def _load(name: str):
    """Load a table once per session; TableError is handled by the caller."""
    loaders_by_name = {
        "registry_sites": loaders.load_registry_sites,
        "features": loaders.load_features,
        "queue": loaders.load_queue,
        "blocks": loaders.load_blocks,
        "spreads": loaders.load_market_spreads,
        "prices": loaders.load_market_prices,
        "label_counts": loaders.load_label_counts,
    }
    return loaders_by_name[name]()


def _section_caption(quantity: str, source: str) -> None:
    st.caption(f"{quantity} · source: `{source}`")


def _table_or_reason(name: str):
    try:
        return _load(name), None
    except loaders.TableError as err:
        return None, str(err)


def tab_overview() -> None:
    st.header("Where the project stands")
    st.write(
        "Phases follow KICKOFF.md Section 7; this status mirrors docs/RESUME.md and holds no result."
    )
    for phase in range(9):
        left, right = st.columns([3, 5])
        left.markdown(f"**Phase {phase} · {PHASE_TITLES[phase]}**")
        right.write(PHASE_STATUS[phase])

    st.subheader("Data inventory")
    st.write("Row counts computed from the files at run time; no number is hard-coded.")
    inventory = []
    sites, err = _table_or_reason("registry_sites")
    if sites is not None:
        inventory.append(("registry sites", len(sites), str(loaders.REGISTRY_SITES)))
        inventory.append(("  of which battery", int((sites["technology"] == "battery").sum()), "same file"))
        inventory.append(("  of which ground-mounted PV", int((sites["technology"] == "ground_pv").sum()),
                          "same file"))
    features, ferr = _table_or_reason("features")
    if features is not None:
        inventory.append(("feature site-months", len(features), str(loaders.FEATURES_EE_R1)))
        inventory.append(("feature sites", features["site_id"].nunique(), "same file"))
    queue, qerr = _table_or_reason("queue")
    if queue is not None:
        inventory.append(("queue round 1 areas", len(queue), str(loaders.QUEUE_ROUND1)))
    blocks, _ = _table_or_reason("blocks")
    if blocks is not None:
        inventory.append(("fold assignment rows", len(blocks),
                          str(paths.PROCESSED / "splits" / "blocks_v1.parquet")))
    spreads, _ = _table_or_reason("spreads")
    if spreads is not None:
        inventory.append(("daily spread rows (hourly basis)", len(spreads),
                          str(loaders.SPREADS_HOURLY)))
    prices, _ = _table_or_reason("prices")
    if prices is not None:
        inventory.append(("quarter-hourly price rows", len(prices), str(loaders.EC_PRICE_QH)))
    st.dataframe(
        pd.DataFrame(inventory, columns=["table", "rows", "file"]), width="stretch",
        hide_index=True,
    )
    for e in (err, ferr, qerr):
        if e:
            st.warning(e)


def tab_registry(sites: pd.DataFrame) -> None:
    st.header("Registry ground truth (observed)")
    _section_caption("observed (MaStR export 2026-11-16)", "data/processed/registry/registry_sites.parquet")
    st.write(
        "Registry facts only, as registered. The registry comparison with BNetzA statistics lives in "
        "`results/registry/`; planned units carry no commissioning date, so curves of commissioned "
        "capacity exclude them by construction."
    )
    tech = st.radio("technology", ["battery", "ground_pv"], horizontal=True,
                    format_func=lambda t: agg.TECH_NAME[t])
    col1, col2 = st.columns(2)

    with col1:
        st.subheader("Operating capacity by federal state")
        status = st.selectbox("status", sorted(sites["reg_status"].dropna().unique()))
        cap = agg.capacity_by_state(sites, tech, status=status)
        if len(cap):
            st.dataframe(cap.set_index("bundesland"), width="stretch")
        else:
            st.write("no sites in this cell")

    with col2:
        st.subheader("Registered events per month")
        event = st.selectbox("event", ["commissioning", "registration"])
        series = agg.events_by_month(sites, tech, event)
        if len(series):
            st.bar_chart(series.set_index("month")["n_sites"])
            st.caption(f"{series['n_sites'].sum()} dated events, "
                       f"{series['month'].min():%Y-%m} to {series['month'].max():%Y-%m}")
        else:
            st.write("no dated events in this cell")

    st.subheader("Size distribution")
    sizes = agg.size_distribution(sites, tech)
    if len(sizes):
        st.bar_chart(sizes.set_index("bin_left_mw")["n_sites"])
        unit = "MW" if tech == "battery" else "MWp"
        st.caption(f"site size in {unit} (power_kw for batteries, gross_kw for PV), "
                   f"{int(sizes['n_sites'].sum())} sites")

    st.subheader("Operating stock from commissioning dates")
    stock = agg.capacity_stock(sites, tech)
    if len(stock):
        st.line_chart(stock.set_index("month")[["gross_mw", "usable_mwh"]])
        st.caption(
            "end-of-month stock of sites first commissioned up to that month (observed). Sites without "
            "a commissioning date never enter this curve."
        )


def tab_features(features: pd.DataFrame, blocks: pd.DataFrame, queue: pd.DataFrame) -> None:
    st.header("Sentinel features (imagery-derived, observed)")
    _section_caption("observed, imagery-derived (no model output)",
                     "data/processed/features/features_ee_r1.parquet")
    st.write(
        "Monthly physics features of the round-1 queue sites. Missing months are gaps; they are never "
        "interpolated. Fold 0 is the locked test fold: look, do not tune."
    )
    feature_cols = [c for c in features.columns if c not in ("site_id", "month", "s2_qc_flag")]
    left, right = st.columns([1, 2])

    site_ids = sorted(features["site_id"].astype(str).unique())
    fold_of = dict(zip(blocks["queue_id"].astype(str), blocks["fold"].astype(int)))
    stratum_of = dict(zip(queue["queue_id"].astype(str), queue["stratum"].astype(str)))
    with left:
        default = 0
        chosen = st.selectbox("site (queue_id)", site_ids, index=default)
        fold = fold_of.get(chosen)
        stratum = stratum_of.get(chosen)
        if stratum:
            st.write(f"stratum: {stratum}")
        if fold == 0:
            st.warning("fold 0: the locked test fold. Exploration only; nothing here may tune a model.")
        elif fold is not None:
            st.write(f"fold {fold} (development)")
        picked = st.multiselect(
            "features", feature_cols, default=["s2_ndpi_c", "s2_ndvi_c", "s1_vv_c"]
        )
    with right:
        if picked:
            try:
                series = agg.feature_series(features, chosen, picked)
                series = series.set_index("month")
                st.line_chart(series)
                st.caption(f"{len(series)} months, {series.index.min():%Y-%m} to {series.index.max():%Y-%m}; "
                           "NaN months are gaps")
            except ValueError as err:
                st.error(str(err))
        else:
            st.write("pick a feature to see its series")

    st.subheader("Climatology across sites")
    clim_col = st.selectbox("feature", feature_cols, index=feature_cols.index("s2_ndpi_c"))
    if "stratum" in queue.columns:
        merged = features.merge(
            queue[["queue_id", "stratum"]], left_on="site_id", right_on="queue_id", how="left"
        )
        group = merged["stratum"].fillna("unknown")
    else:
        group = None
    clim = agg.feature_climatology(features, clim_col, by=group)
    if group is not None:
        wide = clim.pivot(index="calendar_month", columns="group", values="median")
        st.line_chart(wide)
    else:
        st.line_chart(clim.set_index("calendar_month")["median"])
    st.caption("median per calendar month across sites by queue stratum; NaN months drop out")


def tab_market(spreads: pd.DataFrame, prices: pd.DataFrame) -> None:
    st.header("Market data (observed)")
    _section_caption("observed (Energy-Charts day-ahead, CC BY 4.0)",
                     "data/processed/market/*.parquet")
    st.write(
        "Descriptive market context. The pre-registered H5 association (plan 7.6) found no association "
        "beyond the shared trend; `results/market/association_note.md` holds it. Local viewing of price "
        "series is fine; price-derived figures stay unpublished until the SMARD licence review closes."
    )
    metric = st.selectbox("daily spread metric", ["max_min", "top_bottom", "evening_midday"])
    series = agg.spread_series(spreads, metric)
    st.line_chart(series.set_index("day")[[metric]])
    pre = series[series["day"] < CAP_CHANGE_DAY]
    post = series[series["day"] >= CAP_CHANGE_DAY]
    st.caption(
        f"{len(series)} days, {series['day'].min():%Y-%m-%d} to {series['day'].max():%Y-%m-%d}; "
        f"{int(pre['complete'].astype(bool).sum())} complete before and "
        f"{int(post['complete'].astype(bool).sum())} complete after the cap change of "
        f"{CAP_CHANGE_DAY:%Y-%m-%d} (plan 7.6); incomplete days carry fewer observations"
    )

    st.subheader("Daily price range")
    daily = agg.price_daily(prices)
    st.line_chart(daily.set_index("day")[["mean_eur_mwh", "min_eur_mwh", "max_eur_mwh"]])
    st.caption(
        f"mean, minimum and maximum of the quarter-hourly day-ahead price per day; {len(daily)} days"
    )


def tab_labels(counts: pd.DataFrame) -> None:
    st.header("Labelling coverage (counts only)")
    _section_caption("counts from the label store", "data/labels/labels.csv")
    st.write(
        "Counts of effective rows per labeller and record type. No label answer, note or blind-repeat "
        "identity is shown, exactly like `make label-progress`. Model labels are training targets, "
        "never evaluation truth."
    )
    if len(counts) == 0:
        st.write("the label store is empty")
        return
    st.dataframe(counts, width="stretch", hide_index=True)
    st.caption(
        "record_type `label` is pass 1 (Sentinel only), `dop_review` is pass 2 (with the orthophoto). "
        "The Phase 4 gate needs the author's pass 1 on all fold-0 items and pass 2 wherever the DOP "
        "chip is usable."
    )


def main() -> None:
    st.title("Watching the Build-out: analysis workbench")
    st.caption(
        "local exploration tool; every number is computed from data/ at run time. Registry and market "
        "quantities are observed, Sentinel features are imagery-derived, label coverage is counts."
    )

    sites, err_sites = _table_or_reason("registry_sites")
    features, err_features = _table_or_reason("features")
    queue, err_queue = _table_or_reason("queue")
    blocks, err_blocks = _table_or_reason("blocks")
    spreads, err_spreads = _table_or_reason("spreads")
    prices, err_prices = _table_or_reason("prices")
    counts, err_counts = _table_or_reason("label_counts")

    tab_titles = ["Overview", "Registry", "Sentinel features", "Market", "Labels"]
    tabs = st.tabs(tab_titles)
    with tabs[0]:
        tab_overview()
    with tabs[1]:
        if sites is not None:
            tab_registry(sites)
        else:
            st.error(err_sites or "registry table unavailable")
    with tabs[2]:
        if features is not None and blocks is not None and queue is not None:
            tab_features(features, blocks, queue)
        else:
            st.error(err_features or err_blocks or err_queue or "feature inputs unavailable")
    with tabs[3]:
        if spreads is not None and prices is not None:
            tab_market(spreads, prices)
        else:
            st.error(err_spreads or err_prices or "market tables unavailable")
    with tabs[4]:
        if counts is not None:
            tab_labels(counts)
        else:
            st.error(err_counts or "label counts unavailable")


main()

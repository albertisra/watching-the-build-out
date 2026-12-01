"""``make market``: download (cached), check, cross-check and summarise DE-LU day-ahead prices.

Outputs
  data/raw/market/                raw responses, unchanged, with sidecar metadata
  data/processed/market/          checked price series (UTC) and daily spread tables
  results/market/                 small aggregate tables only

All quantities are observed (market data). ``--with-production`` also downloads Energy-Charts
public net production (about 1.7 MB per month); it is off by default to keep downloads small.
Every fetched response must carry the licence registered for its endpoint in
``docs/data_sources.md``; anything else stops the run.
"""

from __future__ import annotations

import argparse

import pandas as pd

from bo.data import energy_charts as ec
from bo.data import smard
from bo.data.market_checks import (
    check_licences,
    check_prices,
    check_production,
    check_summary,
    local_day,
    production_summary,
)
from bo.data.market_raw import PoliteSession
from bo.data.smard import SMARD_LICENCE_NOTE
from bo.market import controls as ctrl
from bo.market import crosscheck, spreads
from bo.market.config import (
    DE_LU_START,
    EC_PRICE_LICENCE,
    EC_PRODUCTION_LICENCE,
    END_DAY,
    PROCESSED_MARKET,
    QH_SWITCH,
    RESULTS_MARKET,
    SENSITIVITY_PARAMS,
    SMARD_FILTER_PRICE,
)

# Licence fields registered in docs/data_sources.md. A response carrying anything else, or an
# endpoint missing here, stops the run (rule 6: a source is recorded before it is used).
EXPECTED_LICENCES: dict[tuple[str, str], str] = {
    ("energy_charts", "/v2/price"): EC_PRICE_LICENCE,
    ("energy_charts", "/v2/public_power"): EC_PRODUCTION_LICENCE,
    ("smard", f"chart_data/{SMARD_FILTER_PRICE}/hour"): SMARD_LICENCE_NOTE,
    ("smard", f"chart_data/{SMARD_FILTER_PRICE}/quarterhour"): SMARD_LICENCE_NOTE,
}


def run(with_production: bool = False) -> None:
    PROCESSED_MARKET.mkdir(parents=True, exist_ok=True)
    RESULTS_MARKET.mkdir(parents=True, exist_ok=True)
    ec_sess = PoliteSession(min_interval_s=35)
    sm_sess = PoliteSession(min_interval_s=1.0)
    today = pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d")

    # 1. Download (cache hits cost no request)
    ec_paths = ec.fetch_prices(DE_LU_START, END_DAY, ec_sess)
    pp = ec.fetch_production(DE_LU_START, END_DAY, ec_sess) if with_production else []
    keys_h = smard.week_keys(smard.fetch_index("hour", sm_sess, today), DE_LU_START, END_DAY)
    keys_q = smard.week_keys(smard.fetch_index("quarterhour", sm_sess, today), QH_SWITCH, END_DAY)
    sm_h_paths = smard.fetch_weeks("hour", keys_h, sm_sess)
    sm_q_paths = smard.fetch_weeks("quarterhour", keys_q, sm_sess)

    # 2. Parse and check
    auc, lic_ec = ec.load_prices(ec_paths)
    sm_h, lic_sh = smard.load_weeks(sm_h_paths, DE_LU_START, END_DAY, "hour")
    sm_q, lic_sq = smard.load_weeks(sm_q_paths, QH_SWITCH, END_DAY, "quarterhour")
    lic = pd.concat([lic_ec, lic_sh, lic_sq], ignore_index=True)
    checks = []
    days = check_prices(auc, "energy_charts_auction", "auction", first_day=DE_LU_START,
                        last_day=END_DAY)
    checks.append(check_summary(days, auc, "energy_charts_auction"))
    days = check_prices(sm_h, "smard_hour", "hourly", first_day=DE_LU_START, last_day=END_DAY)
    checks.append(check_summary(days, sm_h, "smard_hour"))
    days = check_prices(sm_q, "smard_quarterhour", "quarterhour", first_day=QH_SWITCH,
                        last_day=END_DAY)
    checks.append(check_summary(days, sm_q, "smard_quarterhour"))

    hourly = spreads.hourly_basis(auc)
    qh = auc[local_day(auc["ts_utc"]) >= QH_SWITCH][["ts_utc", "price"]].reset_index(drop=True)
    days = check_prices(hourly, "energy_charts_hourly_basis", "hourly", first_day=DE_LU_START,
                        last_day=END_DAY)
    checks.append(check_summary(days, hourly, "energy_charts_hourly_basis"))
    pd.DataFrame(checks).to_csv(RESULTS_MARKET / "price_checks.csv", index=False)

    auc.to_parquet(PROCESSED_MARKET / "ec_price_auction.parquet", index=False)
    hourly.to_parquet(PROCESSED_MARKET / "ec_price_hourly_basis.parquet", index=False)
    qh.to_parquet(PROCESSED_MARKET / "ec_price_quarterhour.parquet", index=False)
    sm_h.to_parquet(PROCESSED_MARKET / "smard_price_hour.parquet", index=False)
    sm_q.to_parquet(PROCESSED_MARKET / "smard_price_quarterhour.parquet", index=False)

    # 3. Production: parse, check, daily energy, monthly controls (plan 7.6 controls)
    if with_production:
        prod, lic_pp = ec.load_production(pp)
        lic = pd.concat([lic, lic_pp], ignore_index=True)
        prod_days = check_production(prod, "energy_charts_public_power", first_day=DE_LU_START,
                                     last_day=END_DAY)
        pd.DataFrame(production_summary(prod_days, prod, "energy_charts_public_power")).to_csv(
            RESULTS_MARKET / "production_checks.csv", index=False)
        daily = ec.daily_energy(prod)
        daily.to_parquet(PROCESSED_MARKET / "ec_daily_energy.parquet")
        ctrl.monthly_controls(daily, DE_LU_START, END_DAY).to_csv(
            RESULTS_MARKET / "controls_monthly.csv", index=False, float_format="%.6f")

    # 4. Licence log and guard: every response must carry the licence registered for its endpoint
    check_licences(lic, EXPECTED_LICENCES)
    lic.groupby(["source", "endpoint", "licence"], dropna=False).agg(
        n_responses=("file", "size"), first_retrieved_utc=("retrieved_utc", "min"),
        last_retrieved_utc=("retrieved_utc", "max")).reset_index().to_csv(
        RESULTS_MARKET / "licence_log.csv", index=False)

    # 5. Cross-check Energy-Charts against SMARD
    def pre(df):
        return df[local_day(df["ts_utc"]) < QH_SWITCH]

    def post(df):
        return df[local_day(df["ts_utc"]) >= QH_SWITCH]

    sm_q_mean = spreads.hourly_from_quarterhours(sm_q)
    pairs = [
        ("hourly_to_2025-09-30", pre(auc), pre(sm_h), "energy_charts /v2/price", "smard hour"),
        ("quarterhour_from_2025-10-01", qh, sm_q, "energy_charts /v2/price",
         "smard quarterhour"),
        ("hourly_from_2025-10-01", post(hourly), post(sm_h),
         "energy_charts mean of quarter-hours", "smard hour"),
        ("smard_hour_vs_mean_of_quarterhours", post(sm_h), sm_q_mean, "smard hour",
         "smard mean of quarter-hours"),
    ]
    rows, mism = [], []
    for name, a, b, an, bn in pairs:
        s, m = crosscheck.compare(a, b, name, an, bn)
        rows.append(s)
        mism.append(m)
    pd.DataFrame(rows).to_csv(RESULTS_MARKET / "ec_vs_smard_agreement.csv", index=False)
    pd.concat(mism, ignore_index=True).to_csv(RESULTS_MARKET / "ec_vs_smard_mismatches.csv",
                                              index=False)

    # 6. Spreads
    d_h = spreads.daily_metrics(hourly, 60)
    d_q = spreads.daily_metrics(qh, 15)
    d_h.assign(basis="hourly").to_parquet(PROCESSED_MARKET / "daily_spreads_hourly.parquet")
    d_q.assign(basis="quarterhour").to_parquet(PROCESSED_MARKET / "daily_spreads_qh.parquet")
    monthly = pd.concat([spreads.monthly_summary(d_h, "hourly"),
                         spreads.monthly_summary(d_q, "quarterhour")], ignore_index=True)
    monthly.to_csv(RESULTS_MARKET / "spreads_monthly.csv", index=False, float_format="%.4f")
    spreads.sensitivity_table(hourly, qh, SENSITIVITY_PARAMS).to_csv(
        RESULTS_MARKET / "spread_sensitivity.csv", index=False, float_format="%.4f")

    meta = {"end_day": END_DAY.date(), "de_lu_start": DE_LU_START.date(),
            "qh_switch": QH_SWITCH.date(), "ec_requests_this_run": ec_sess.n_requests,
            "smard_requests_this_run": sm_sess.n_requests, "ec_files": len(ec_paths),
            "smard_hour_files": len(sm_h_paths), "smard_quarterhour_files": len(sm_q_paths),
            "ec_production_files": len(pp), "run_utc": pd.Timestamp.now(tz="UTC").isoformat()}
    pd.DataFrame([meta]).to_csv(RESULTS_MARKET / "market_run_meta.csv", index=False)
    print(pd.DataFrame(rows).to_string())
    if with_production:
        n_months = len(pd.read_csv(RESULTS_MARKET / "controls_monthly.csv"))
        print(f"production controls: {n_months} months "
              f"({RESULTS_MARKET / 'controls_monthly.csv'})")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--with-production", action="store_true")
    run(with_production=ap.parse_args().with_production)


if __name__ == "__main__":
    main()

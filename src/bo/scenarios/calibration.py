"""A14 footprint-to-capacity calibration (KICKOFF 6.5; analysis plan 7.5).

Model: log capacity = a + b log area_m2 + c (commissioning_year - year_ref) + e, e ~ N(0, sigma^2), one fit per
technology and track. The commissioning-year term is the A14 requirement: battery sites store more per square
metre as container energy density rises (V16 in ``docs/assumptions.md``: energy per container rose about 2.2
times from 2021 to 2026 across verified datasheets, so site-level MWh per m2 must be fitted, not assumed). Track
B fits on DOP-measured footprints, Track A on Sentinel-measured footprints (KICKOFF 6.5).

Estimation is the conjugate Bayesian linear model with the Jeffreys prior. The posterior of (beta, sigma^2) is
analytic, so the parameter uncertainty is carried forward exactly by drawing from it, and a capacity draw adds
the residual noise on top (the posterior predictive draw). Fitting twice, once with ``capacity`` in MW and once
in MWh, gives the two conversions of KICKOFF 6.5.

The fit reads exactly its registered columns and refuses any other, so it cannot silently drift into a
different regression. Registry capacity and commissioning year are legitimate inputs here: A14 is a conversion
fit on registered sites, not a timeline model, so the circularity guard of ``bo.timeline.guard`` (which forbids
exactly these fields in detection inputs) does not apply to this table.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from bo.models import design
from bo.scenarios._io import SchemaError, refuse_columns, require_columns

# The registered fit schema. Extra columns are refused.
CALIBRATION_COLUMNS: tuple[str, ...] = (
    "site_id", "area_m2", "capacity", "commissioning_year", "technology", "track")
AREA_COLUMNS: tuple[str, ...] = ("site_id", "area_m2", "commissioning_year", "technology")

# Minimum sites per technology-track fit: the plan's small-sample rule "no interval below n = 10" (plan Section
# 10 [D] A84), applied to a fit whose draws feed those intervals (SC5 in docs/assumptions.md Part 15).
MIN_FIT_N = design.MIN_N_INTERVAL
# Plausible commissioning years: A21 (earliest plausible year 1990) and A20 (years at or above 2100 are
# placeholder values), both in docs/assumptions.md Part 4.
MIN_YEAR = 1990
MAX_YEAR = 2099
# Posterior interval level of the coefficient summary: the plan's posterior interval convention is 90 % (plan
# 2.3 [D] A76; plan Section 10 uses Bayesian intervals for the A14 calibration).
DEFAULT_LEVEL = 0.90

TRACKS = ("A", "B")
PARAM_NAMES_WITH_YEAR = ("intercept", "slope_log_area", "year")
PARAM_NAMES_NO_YEAR = ("intercept", "slope_log_area")


def _load_calibration_table(source: Path | str | pd.DataFrame, what: str) -> pd.DataFrame:
    if isinstance(source, pd.DataFrame):
        df = source.copy()
    else:
        p = Path(source)
        if not p.is_file():
            raise SchemaError(f"{what}: file not found: {p}")
        df = pd.read_parquet(p)
    require_columns(df, CALIBRATION_COLUMNS, what)
    refuse_columns(df, CALIBRATION_COLUMNS, what)
    bad_tech = sorted(set(df["technology"].astype(str)) - set(design.TECHNOLOGIES))
    if bad_tech:
        raise SchemaError(f"{what}: unknown technology {bad_tech}; expected {list(design.TECHNOLOGIES)}")
    bad_track = sorted(set(df["track"].astype(str)) - set(TRACKS))
    if bad_track:
        raise SchemaError(f"{what}: unknown track {bad_track}; expected {list(TRACKS)} (KICKOFF 6.0)")
    for col, lo in (("area_m2", 0.0), ("capacity", 0.0)):
        v = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype="float64")
        if not (np.isfinite(v).all() and (v > lo).all()):
            raise SchemaError(f"{what}: {col} must be finite and > 0 (the fit is on the log scale)")
        df[col] = v
    year = pd.to_numeric(df["commissioning_year"], errors="coerce").to_numpy(dtype="float64")
    if not (np.isfinite(year).all() and (year >= MIN_YEAR).all() and (year <= MAX_YEAR).all()):
        raise SchemaError(f"{what}: commissioning_year must lie in [{MIN_YEAR}, {MAX_YEAR}] "
                          "(A20, A21 in docs/assumptions.md Part 4)")
    df["commissioning_year"] = year
    if df["site_id"].isna().any():
        raise SchemaError(f"{what}: site_id must not be missing")
    return df.reset_index(drop=True)


@dataclass
class CalibrationFit:
    """One conjugate Bayesian linear fit of log capacity on log area (and the commissioning year)."""

    technology: str
    track: str
    n: int
    param_names: tuple[str, ...]
    beta_hat: np.ndarray  # posterior mean of the coefficients (intercept, slope_log_area, [year])
    xtx_inv: np.ndarray  # (X'X)^-1
    ssr: float  # residual sum of squares of the OLS fit
    year_ref: float | None  # centring year of the fit (the mean commissioning year of the group)
    level: float = DEFAULT_LEVEL

    @property
    def df(self) -> int:
        """Posterior degrees of freedom of sigma^2: n minus the number of coefficients."""
        return self.n - len(self.beta_hat)

    def _sigma2_and_beta_draws(self, n_draws: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
        if self.df <= 0:
            raise SchemaError(f"calibration fit ({self.technology}, {self.track}): n = {self.n} leaves no "
                              "residual degrees of freedom")
        sigma2 = self.ssr / rng.chisquare(self.df, size=n_draws)
        z = rng.standard_normal((n_draws, len(self.beta_hat)))
        chol = np.linalg.cholesky(self.xtx_inv)
        beta = self.beta_hat[None, :] + (z @ chol.T) * np.sqrt(sigma2)[:, None]
        return sigma2, beta

    def coefficient_draws(self, n_draws: int, rng: np.random.Generator) -> pd.DataFrame:
        """Draws of the coefficients from the posterior, one row per draw."""
        _, beta = self._sigma2_and_beta_draws(n_draws, rng)
        return pd.DataFrame(beta, columns=list(self.param_names)).assign(
            technology=self.technology, track=self.track, n=self.n)

    def posterior_summary(self, n_draws: int, rng: np.random.Generator,
                         level: float | None = None) -> pd.DataFrame:
        """Coefficient table with posterior quantiles: one row per coefficient (estimate, lo, hi, level).

        The point estimate is the posterior mean; the interval is the equal-tailed posterior interval at
        ``level`` (plan Section 10: Bayesian intervals for the A14 calibration; level convention of plan 2.3).
        """
        draws = self.coefficient_draws(n_draws, rng)
        level = self.level if level is None else level
        alpha = (1.0 - level) / 2.0
        lo_q, hi_q = alpha, 1.0 - alpha
        rows = []
        for name in self.param_names:
            v = draws[name].to_numpy()
            rows.append({"technology": self.technology, "track": self.track, "coefficient": name,
                         "estimate": float(self.beta_hat[list(self.param_names).index(name)]),
                         "lo": float(np.quantile(v, lo_q)), "hi": float(np.quantile(v, hi_q)),
                         "level": level, "n": self.n, "df": self.df,
                         "quantity_type": "modelled"})
        return pd.DataFrame(rows)

    def design_row(self, area_m2: np.ndarray, commissioning_year: np.ndarray) -> np.ndarray:
        """Design matrix [1, log area, (year - year_ref)] matching ``param_names``."""
        x = np.column_stack([np.ones_like(area_m2), np.log(area_m2)])
        if "year" in self.param_names:
            x = np.column_stack([x, commissioning_year - self.year_ref])
        return x

    def capacity_draws(self, areas: pd.DataFrame, n_draws: int, rng: np.random.Generator) -> pd.DataFrame:
        """Posterior predictive capacity draws for an area table (site_id, draw, capacity).

        Each draw uses one coefficient draw shared by all sites (the parameter uncertainty is common) plus an
        independent residual draw per site (SC5 in docs/assumptions.md Part 15). The result is a per-site table:
        it belongs under ``data/`` and is refused by the results writers of ``bo.scenarios._io``.
        """
        require_columns(areas, AREA_COLUMNS, "area table")
        bad = sorted(set(areas["technology"].astype(str)) - {self.technology})
        if bad:
            raise SchemaError(f"area table: technology {bad} does not match the fit ({self.technology})")
        a = pd.to_numeric(areas["area_m2"], errors="coerce").to_numpy(dtype="float64")
        y = pd.to_numeric(areas["commissioning_year"], errors="coerce").to_numpy(dtype="float64")
        if not (np.isfinite(a).all() and (a > 0).all()):
            raise SchemaError("area table: area_m2 must be finite and > 0")
        if not (np.isfinite(y).all() and (y >= MIN_YEAR).all() and (y <= MAX_YEAR).all()):
            raise SchemaError(f"area table: commissioning_year must lie in [{MIN_YEAR}, {MAX_YEAR}] (A20, A21)")
        x = self.design_row(a, y)
        sigma2, beta = self._sigma2_and_beta_draws(n_draws, rng)
        log_cap = x @ beta.T + np.sqrt(sigma2)[None, :] * rng.standard_normal((len(areas), n_draws))
        cap = np.exp(log_cap)
        out = pd.DataFrame({"site_id": np.repeat(areas["site_id"].to_numpy(), n_draws),
                            "draw": np.tile(np.arange(n_draws), len(areas)),
                            "capacity": cap.ravel()})
        return out


def fit_calibration(source: Path | str | pd.DataFrame, year_effect: bool = True,
                    min_n: int = MIN_FIT_N, what: str = "calibration table"
                    ) -> dict[tuple[str, str], CalibrationFit]:
    """Fit one Bayesian log-log calibration per (technology, track) group.

    ``year_effect=False`` is the pre-registered sensitivity S19 (footprint conversion without the year term,
    plan Section 11). Groups below ``min_n`` sites, and groups whose commissioning year does not vary while the
    year effect is on, are refused by name.
    """
    df = _load_calibration_table(source, what)
    fits: dict[tuple[str, str], CalibrationFit] = {}
    for (tech, track), g in df.groupby(["technology", "track"], sort=True):
        if len(g) < min_n:
            raise SchemaError(f"{what}: group ({tech}, {track}) has {len(g)} site(s), below the minimum of "
                              f"{min_n} (plan Section 10: no interval below n = 10 [D] A84)")
        y = np.log(g["capacity"].to_numpy(dtype="float64"))
        year = g["commissioning_year"].to_numpy(dtype="float64")
        year_ref = float(year.mean())
        if year_effect:
            if np.all(year == year[0]):
                raise SchemaError(f"{what}: commissioning_year does not vary in group ({tech}, {track}); the "
                                  "A14 year effect is not identifiable (use year_effect=False for S19)")
            x = np.column_stack([np.ones(len(g)), np.log(g["area_m2"].to_numpy(dtype="float64")),
                                year - year_ref])
            names = PARAM_NAMES_WITH_YEAR
        else:
            x = np.column_stack([np.ones(len(g)), np.log(g["area_m2"].to_numpy(dtype="float64"))])
            names = PARAM_NAMES_NO_YEAR
            year_ref = None
        xtx = x.T @ x
        if np.linalg.matrix_rank(xtx) < x.shape[1]:
            raise SchemaError(f"{what}: the fit of group ({tech}, {track}) is not identified; the design matrix "
                              "is singular (area_m2 or the commissioning year does not vary enough)")
        xtx_inv = np.linalg.inv(xtx)
        beta_hat = xtx_inv @ (x.T @ y)
        ssr = float(np.sum((y - x @ beta_hat) ** 2))
        fits[(tech, track)] = CalibrationFit(technology=tech, track=track, n=len(g), param_names=names,
                                             beta_hat=beta_hat, xtx_inv=xtx_inv, ssr=ssr, year_ref=year_ref)
    if not fits:
        raise SchemaError(f"{what}: no (technology, track) group to fit")
    return fits


def calibration_summaries(fits: dict[tuple[str, str], CalibrationFit], n_draws: int,
                          rng: np.random.Generator, level: float | None = None) -> pd.DataFrame:
    """Posterior coefficient summaries of every fit, one table (aggregate: no site column)."""
    return pd.concat([f.posterior_summary(n_draws, rng, level=level) for f in fits.values()],
                     ignore_index=True)

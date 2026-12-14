"""Quantity, population and interval labels for the four D5 cross-validation tables (review dl-d5 D5-5).

``bo.dl.train`` is part of the D8r fold-0 code record (``d8r_fold0_meta.json`` ``code_sha256``), so its
``summarise`` is not edited. This module runs it unchanged and then appends three columns to each
``results/dl/d5_cv_*`` table; every existing column keeps its bytes (checked in ``label_tables``)::

    uv run python -m bo.dl.d5_labels summarise   # rerun bo.dl.train summarise, then label
    uv run python -m bo.dl.d5_labels label       # label the existing tables only
"""

from __future__ import annotations

import argparse
import io

import pandas as pd

from bo.dl.train import OUT_DIR

QT = "detected (model output from imagery); targets are registry identity only (observed), never inputs"
POP = ("queue sites of development folds 1 to 4 (all strata; spatial 4-fold CV, 50 km blocks; fold 0 unused); "
       "out-of-fold predictions, one per site and model")
POP_DIFF = "sites with predictions from both models (development folds 1 to 4)"
TABLES = {
    "d5_cv_summary.csv": "percentile 95 % bootstrap, B = 2000, seed bo.paths.SEED, resampling sites (site_boot_*) "
                         "and 50 km spatial blocks (block_boot_*); sd_over_folds is the sd of the four fold values",
    "d5_cv_metrics.csv": "none (point estimates per fold and pooled)",
    "d5_cv_by_stratum.csv": "none (point shares; stratum and registry size class are evaluation stratifiers only)",
    "d5_cv_confusion.csv": "none (counts)",
}
NEW_COLUMNS = ("quantity_type", "population", "interval_method")


def _labelled(df: pd.DataFrame, name: str) -> pd.DataFrame:
    out = df.drop(columns=[c for c in NEW_COLUMNS if c in df.columns])
    out["quantity_type"] = QT
    out["population"] = POP
    if name == "d5_cv_summary.csv":
        out.loc[out["model"] == "transformer_minus_gb", "population"] = POP_DIFF
    out["interval_method"] = TABLES[name]
    return out


def _core_bytes(df: pd.DataFrame) -> bytes:
    return df.drop(columns=[c for c in NEW_COLUMNS if c in df.columns]).to_csv(index=False).encode()


def label_tables(out_dir=OUT_DIR) -> dict:
    """Append the three label columns; refuse if any existing column would change. Returns rows per table."""
    done = {}
    for name in TABLES:
        p = out_dir / name
        raw = p.read_bytes()
        df = pd.read_csv(io.BytesIO(raw))
        before = _core_bytes(df)
        if not any(c in df.columns for c in NEW_COLUMNS) and before != raw:
            raise ValueError(f"{name}: pandas round trip changes bytes; refusing to rewrite")
        out = _labelled(df, name)
        if _core_bytes(pd.read_csv(io.StringIO(out.to_csv(index=False)))) != before:
            raise ValueError(f"{name}: existing columns would change")
        out.to_csv(p, index=False)
        done[name] = len(out)
    return done


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["summarise", "label"])
    a = ap.parse_args(argv)
    if a.cmd == "summarise":
        from bo.dl import train

        train.summarise()
    print(label_tables())


if __name__ == "__main__":
    main()

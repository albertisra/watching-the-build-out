"""Blind panel exporter: the images and answer vocabulary a labeller sees, written to disk for a model reader.

`data/processed/label_panels/<queue_id>/pass1/` holds the Sentinel-only contact sheets (one PNG per sensor band:
S2 true colour, S2 false colour, S1 VV, S1 VH) and `panel.json`. `.../pass2/` holds the DOP chip (only where the app would
show one) and `panel.json`, which also lists the pass-1 sheets by relative path.

A sheet has one cell per month: columns are January to December, rows are years, each cell carries its month and
(S2) the clear-observation count with the B/D flags of the app. A scale bar states what one tile spans (the whole chip).
Nothing identifying the site is written: no coordinates, site or registry ID, state, fold, stratum, model output, chip
path or store name. The directory name is the queue_id, an opaque item key. File names are fixed.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from bo import paths

from . import chipview
from .chipview import dop_usable
from .schema import (
    AFTER_SERIES,
    BEFORE_SERIES,
    CLASSES,
    COLOCATED,
    CONFIDENCES,
    DOP_FOOTPRINT,
    DOP_IDENTITY,
    EVENT_COLUMNS,
    EVENTS,
    NOT_VISIBLE,
    SCHEMA_VERSION,
)

PANEL_DIR = paths.PROCESSED / "label_panels"
TILE = 80
HEAD = 14
LEFT = 44
# (file, band, title, sensor, zoom): zoom sheets show the central ZOOM_M metres of the same months and data
SHEETS = (("s2_true.png", "tc", "Sentinel-2 true colour (B4 B3 B2)", "S2", False),
          ("s2_true_zoom.png", "tc", "Sentinel-2 true colour, central 200 m (zoom)", "S2", True),
          ("s2_false.png", "fc", "Sentinel-2 false colour (B8 B4 B3: near-infrared, red, green)", "S2", False),
          ("s2_false_zoom.png", "fc", "Sentinel-2 false colour, central 200 m (zoom)", "S2", True),
          ("s1_vv.png", "vv", "Sentinel-1 VV backscatter (grey, dark = low)", "S1", False),
          ("s1_vh.png", "vh", "Sentinel-1 VH backscatter (grey, dark = low)", "S1", False))
DOP_SIZE = 640
FORBIDDEN_JSON_KEYS = ("lat", "lon", "latitude", "longitude", "site_id", "queue_id", "fold", "block", "block_id",
                       "bundesland", "state", "stratum", "chip_path", "chip_stores", "registry", "prediction", "result",
                       "capacity", "coordinates", "epsg", "source_url", "orbit")
RESTRICTED_FILE_NOTE = "no DOP chip"


def _grid(months: list[str]) -> tuple[int, int, list[tuple[int, int]]]:
    y0, y1 = int(months[0][:4]), int(months[-1][:4])
    pos = [(int(m[:4]) - y0, int(m[5:7]) - 1) for m in months]
    return y0, y1, pos


def contact_sheet(p, key: str, title: str, sensor: str, zoom: bool = False) -> Image.Image:
    """One band as a month grid, a crosshair at every tile centre. `zoom` keeps the central 200 m. A month with S1 data
    carries the tag S1 on every sheet, independent of whether S2 has data. `p` is a `chipview.Prepared`."""
    y0, y1, pos = _grid(p.months)
    rows = y1 - y0 + 1
    cell_w, cell_h = TILE + 3, TILE + HEAD + 3
    top = 22
    W, H = LEFT + 12 * cell_w, top + rows * cell_h + 22
    im = Image.new("RGB", (W, H), (20, 20, 24))
    d = ImageDraw.Draw(im)
    f, fs = chipview._font(12), chipview._font(10)
    d.text((4, 3), title, fill=(235, 235, 235), font=f)
    for r in range(rows):
        d.text((3, top + r * cell_h + HEAD + TILE // 2), str(y0 + r), fill=(210, 210, 210), font=fs, anchor="lm")
    gray = key in ("vv", "vh")
    ok_all = p.s1_ok if gray else p.s2_ok
    arr = getattr(p, key)
    for i, (r, c) in enumerate(pos):
        x, y = LEFT + c * cell_w, top + r * cell_h
        label = p.months[i]
        if sensor == "S2" and p.has_s1 and p.s1_ok[i]:
            label += " S1"
        if sensor == "S2":
            flags = ("B" if p.flag_bright[i] else "") + ("D" if p.flag_cld[i] else "")
            label += f" n={p.s2_count[i]}{(' ' + flags) if flags else ''}"
        d.text((x, y), label, fill=(160, 200, 255), font=fs)
        text = "no data"
        tile = chipview._tile(arr, i, ok_all[i], TILE, gray=gray, text=text, crop=chipview.ZOOM_PX if zoom else None)
        im.paste(tile, (x, y + HEAD))
    span = chipview.ZOOM_PX * p.res if zoom else 640.0
    ln = round(span / p.res * (TILE / (chipview.ZOOM_PX if zoom else p.size)))
    y = H - 12
    d.rectangle([LEFT, y, LEFT + ln, y + 3], fill=(255, 255, 255))
    what = f"{span:g} m = the width of every tile (central part of the chip)" if zoom else \
        f"{span:g} m = the width of every tile (the whole chip)"
    d.text((LEFT + ln + 6, y + 5), what + "; magenta ticks mark the centre", fill=(230, 230, 230), font=fs, anchor="lb")
    return im


def allowed_answers() -> dict:
    """The answer vocabulary of the label schema (version 3 answers, row schema SCHEMA_VERSION)."""
    return {
        "site_class": list(CLASSES),
        "colocated_other_technology_visible": list(COLOCATED),
        "confidence": list(CONFIDENCES),
        "events": {
            "technologies": {"bat": "battery", "pv": "PV"},
            "order": list(EVENTS),
            "meaning": {"clear": "first month with visible clearing or ground works",
                        "struct": "first month with visible structures, containers or panel rows",
                        "complete": "first month in which the structures look complete"},
            "month_values": ["YYYY-MM of a listed month", BEFORE_SERIES, AFTER_SERIES, NOT_VISIBLE],
            "columns": list(EVENT_COLUMNS),
            "bracket": "<tech>_<event>_earliest and _latest are optional YYYY-MM with earliest <= month <= latest",
            "rules": [("events are required for each technology of a positive class (battery, PV, battery+PV) and for "
                       "a visible co-located PV or battery"),
                      "events of an inactive technology stay empty",
                      "months must not run backwards from clear to struct to complete (not_visible is skipped)"],
        },
        "note": "free text, one line; no fences, gates or equipment details",
    }


def allowed_pass2() -> dict:
    return {"dop_identity": list(DOP_IDENTITY), "dop_footprint": list(DOP_FOOTPRINT),
            "revised_answers": "the same fields as pass 1, revised after the aerial image"}


def _png(im: Image.Image, path: Path) -> int:
    im.save(path, format="PNG", optimize=True)
    return path.stat().st_size


def export_item(prep, queue_id: str, bundesland: str | None, out_root: Path | None = None,
                dop: tuple[Image.Image | None, dict | None] | None = None) -> dict:
    """Write pass 1 and, where a DOP chip exists, pass 2 for one item. Returns image count and byte sizes.
    `dop` is injectable for tests; by default `chipview.dop_for_site` (which returns nothing for restricted states)."""
    root = (out_root or PANEL_DIR) / queue_id
    p1, p2 = root / "pass1", root / "pass2"
    for d in (p1, p2):
        if d.exists():
            for f in d.iterdir():
                f.unlink()  # derived data: a re-export replaces the previous panel
    p1.mkdir(parents=True, exist_ok=True)
    images, sizes = [], {}
    for fname, key, title, sensor, zoom in SHEETS:
        if getattr(prep, key) is None and not (key in ("tc", "fc") and prep.has_s2) and not (key in ("vv", "vh") and prep.has_s1):
            continue  # the sensor is not in the store: no sheet, as the app shows "no ... in store"
        sizes[f"pass1/{fname}"] = _png(contact_sheet(prep, key, title, sensor, zoom), p1 / fname)
        images.append({"file": fname, "sensor": sensor, "band": key, "title": title,
                       "span_m": chipview.ZOOM_PX * prep.res if zoom else 640.0})
    meta = {
        "answer_schema": f"labels schema v3 answer vocabulary (rows are written as schema {SCHEMA_VERSION})",
        "pass": 1,
        "pass_name": "Sentinel only",
        "months": list(prep.months),
        "first_month": prep.months[0], "last_month": prep.months[-1],
        "layout": "contact sheets; columns January to December, rows years; one cell per month; full sheets: every tile spans 640 m "
                  "(the whole chip); zoom sheets (S2 only): every tile spans the central 200 m, same months and data at 4 "
                  "source pixels per tile pixel; a magenta crosshair marks the tile centre; the tag S1 in a cell header means "
                  "Sentinel-1 has data that month (shown on the S1 sheets, whatever S2 has); tiles marked 'no data' have no clear observation in that month (never interpolated)",
        "image_order": [i["file"] for i in images],
        "images": images,
        "months_with_s1_data": [m for m, ok in zip(prep.months, prep.s1_ok) if ok] if prep.has_s1 else [],
        "clear_observations_s2": {m: int(c) for m, c in zip(prep.months, prep.s2_count)} if prep.has_s2 else {},
        "allowed_answers": allowed_answers(),
        "notes": "S2 labels: n = clear observations, B = bright (snow, haze, thin cloud), D = cloud-probability "
                 "disagreement. All imagery is observed.",
    }
    (p1 / "panel.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    n_img = len(images)
    dop_img, dop_meta = dop if dop is not None else chipview.dop_for_site(queue_id, bundesland, size=DOP_SIZE)
    if dop_img is not None and dop_meta is not None:
        p2.mkdir(parents=True, exist_ok=True)
        sizes["pass2/dop.png"] = _png(dop_img, p2 / "dop.png")
        meta2 = {
            "answer_schema": meta["answer_schema"], "pass": 2,
            "pass_name": "Sentinel plus aerial image (DOP)",
            "months": meta["months"],
            "image_order": [*[f"../pass1/{i['file']}" for i in images], "dop.png"],
            "images": [*[{**i, "file": f"../pass1/{i['file']}"} for i in images],
                       {"file": "dop.png", "sensor": "DOP", "band": "rgb", "title": "aerial image (RGB)"}],
            "dop": {"acquisition": dop_meta["date_text"], "date_type": dop_meta["date_type"],
                    "attribution": dop_meta["attribution"] or dop_meta["licence"],
                    "scale": "the image spans 640 m x 640 m, the same ground as one Sentinel tile; scale bar drawn"},
            "pass1_answers_are_final": True,
            "allowed_answers": {**allowed_answers(), **allowed_pass2()},
        }
        (p2 / "panel.json").write_text(json.dumps(meta2, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        n_img += 1
    return {"queue_id": queue_id, "n_images": n_img, "has_pass2": dop_img is not None, "bytes": sizes,
            "total_bytes": int(sum(sizes.values()))}


def export_all(out_root: Path | None = None, view_path: Path | None = None) -> list[dict]:
    """Export every queue item into a fresh sibling folder, then swap it in."""
    import shutil

    root = out_root or PANEL_DIR
    fresh, old = root.with_name(root.name + ".new"), root.with_name(root.name + ".old")
    for d in (fresh, old):
        if d.exists():
            shutil.rmtree(d)
    res = _export_into(fresh, view_path)
    if root.exists():
        root.rename(old)
    fresh.rename(root)  # swap: the folder is never half-written
    if old.exists():
        shutil.rmtree(old)
    return res


def _export_into(out_root: Path, view_path: Path | None) -> list[dict]:
    from . import queue

    view = queue.load_view(view_path)
    out = []
    for _, r in view.iterrows():
        try:
            prep, _, _ = chipview.load_site(r["queue_id"])
        except (OSError, ValueError, KeyError, FileNotFoundError):
            out.append({"queue_id": r["queue_id"], "n_images": 0, "has_pass2": False, "bytes": {}, "total_bytes": 0,
                        "skipped": "chips cannot be loaded"})
            continue
        out.append(export_item(prep, r["queue_id"], r.get("bundesland"), out_root))
    return out


def prune_unusable_pass2(out_root: Path | None = None) -> list[str]:
    """Remove `pass2/` of items whose DOP chip is unusable (`dop_usable`). Touches only those items. Returns their IDs."""
    root = out_root or PANEL_DIR
    import shutil

    gone = []
    for d in sorted(root.glob("*/pass2")):
        if not dop_usable(d.parent.name):
            shutil.rmtree(d)
            gone.append(d.parent.name)
    return gone


def summarise(res: list[dict]) -> dict:
    done = [r for r in res if r["n_images"]]
    tot = np.array([r["total_bytes"] for r in done]) if done else np.array([0])
    return {"items": len(done), "skipped": len(res) - len(done), "with_pass2": sum(r["has_pass2"] for r in done),
            "pass1_images_per_item": sorted({sum(k.startswith("pass1/") for k in r["bytes"]) for r in done}),
            "mean_item_mb": round(float(tot.mean()) / 1e6, 2), "max_item_mb": round(float(tot.max()) / 1e6, 2),
            "total_mb": round(float(tot.sum()) / 1e6, 1)}


def main() -> int:
    res = export_all()
    print(json.dumps(summarise(res), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

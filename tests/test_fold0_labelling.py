"""Fold-0 labelling mode, label_source, panel exporter, model-label writer, model-author agreement.
Everything is synthetic and written to tmp dirs; data/labels is never touched."""

import json
import re
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from PIL import Image

from bo import paths
from bo.labelling import blind, labels, model_labels, panels, queue
from bo.labelling.relabel_agreement import (
    TooFewBlindPairsError,
    compute_model_author_agreement,
    run_model_author,
)

EV = {"bat_clear_month": "2024-02", "bat_struct_month": "2024-04", "bat_complete_month": "2024-08"}


def _prep(n_months=30, s1=True):
    months = [f"{2023 + (i // 12)}-{i % 12 + 1:02d}" for i in range(n_months)]
    rng = np.random.default_rng(0)
    rgb = rng.integers(0, 255, (n_months, 64, 64, 3), dtype=np.uint8)
    g = rng.integers(0, 255, (n_months, 64, 64), dtype=np.uint8)
    return SimpleNamespace(months=months, n=n_months, size=64, res=10.0, has_s2=True, has_s1=s1, tc=rgb, fc=rgb,
                           vv=g if s1 else None, vh=g if s1 else None, s2_ok=np.ones(n_months, bool),
                           s1_ok=np.ones(n_months, bool) & s1, s2_count=np.full(n_months, 3),
                           flag_bright=np.zeros(n_months, bool), flag_cld=np.zeros(n_months, bool))


# ---------------------------------------------------------------- fold-0 queue
def test_restrict_to_fold_keeps_order_and_hides_fold():
    q = pd.DataFrame({"queue_id": ["a", "b", "c", "d"], "lat": 1.0, "lon": 1.0, "bundesland": "X"})
    s = pd.DataFrame({"queue_id": ["a", "b", "c", "d"], "fold": [0, 1, 0, 2], "block_id": list("wxyz")})
    out = queue.restrict_to_fold(q, s, 0)
    assert list(out["queue_id"]) == ["a", "c"] and "fold" not in out.columns
    with pytest.raises(ValueError):
        queue.restrict_to_fold(q, s, 4)


def test_config_relabel_share_and_minimum_position():
    cfg = queue.load_config()
    assert cfg["queue"]["relabel_fraction"] == 0.25 and cfg["queue"]["fold0_only"] is True
    ids = [f"L{i:03d}" for i in range(82)]
    q = pd.DataFrame({"queue_id": ids, "bundesland": "X"})
    done = set(ids[:40])
    sq = queue.build_session_queue(q, done, set(), set(), cfg["queue"]["relabel_fraction"],
                                   cfg["queue"]["relabel_min_position"], paths.SEED)
    rel = sq.index[sq["is_relabel"]]
    assert len(rel) == 10 and rel.min() >= cfg["queue"]["relabel_min_position"]  # ceil(0.25 * 40)
    assert not any(blind.is_forbidden(k) for k in blind.view_payload(0, 82))


# ---------------------------------------------------------------- label_source
def test_label_source_default_filter_and_old_files(tmp_path):
    labels.append_label(queue_id="q1", labeller_id="author", site_class="none", confidence=2, directory=tmp_path)
    labels.append_label(queue_id="q1", labeller_id="ai_v1", site_class="none", confidence=2, directory=tmp_path,
                        label_source="model")
    assert set(labels.read_labels(tmp_path)["labeller_id"]) == {"author", "ai_v1"}
    assert list(labels.read_labels(tmp_path, label_source="model")["labeller_id"]) == ["ai_v1"]
    assert list(labels.read_labels(tmp_path, labeller_id="author", label_source="author")["label_source"]) == ["author"]
    assert labels.read_labels(tmp_path, labeller_id="author", label_source="model").empty
    assert set(labels.read_two_pass(tmp_path, label_source="model")["label_source"]) == {"model"}
    with pytest.raises(ValueError):
        labels.read_labels(tmp_path, label_source="robot")
    with pytest.raises(ValueError):  # an ID cannot change source
        labels.append_label(queue_id="q2", labeller_id="author", site_class="none", confidence=2, directory=tmp_path,
                            label_source="model")
    old = tmp_path / "old"
    old.mkdir()
    pd.DataFrame([{c: "" for c in labels.LABEL_COLUMNS if c != "label_source"} | {
        "label_id": "x", "record_type": "label", "queue_id": "q", "labeller_id": "a", "is_relabel": "False"}]
    ).to_csv(old / "labels.csv", index=False)
    assert list(labels.read_all_rows(old)["label_source"]) == ["author"]
    with pytest.raises(ValueError, match="older schema"):
        labels.append_label(queue_id="q9", labeller_id="a", site_class="none", confidence=2, directory=old)


# ---------------------------------------------------------------- panels
STATES = ("Bayern", "Sachsen", "Brandenburg", "Niedersachsen", "Mecklenburg", "Thüringen", "Hessen")


def _walk_keys(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k
            yield from _walk_keys(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk_keys(v)


def _walk_strings(o):
    if isinstance(o, dict):
        for v in o.values():
            yield from _walk_strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk_strings(v)
    elif isinstance(o, str):
        yield o


def _dop(size=200):
    im = Image.new("RGB", (size, size), (10, 120, 10))
    return im, {"date_text": "flown 2025-03-09", "date_type": "day", "attribution": "dl-de/by-2-0", "licence": ""}


def test_export_item_pass1_and_pass2(tmp_path):
    r = panels.export_item(_prep(), "L1-0001", "Sachsen", tmp_path, dop=_dop())
    assert r["n_images"] == 7 and r["has_pass2"]
    p1 = json.loads((tmp_path / "L1-0001" / "pass1" / "panel.json").read_text())
    assert p1["image_order"] == ["s2_true.png", "s2_true_zoom.png", "s2_false.png", "s2_false_zoom.png",
                                  "s1_vv.png", "s1_vh.png"]
    assert "crosshair" in p1["layout"] and "S1" in p1["layout"] and len(p1["months_with_s1_data"]) == 30
    assert len(p1["months"]) == 30 and "battery" in p1["allowed_answers"]["site_class"]
    assert "dop_identity" not in p1["allowed_answers"]
    assert not list((tmp_path / "L1-0001" / "pass1").glob("dop*"))
    p2 = json.loads((tmp_path / "L1-0001" / "pass2" / "panel.json").read_text())
    assert p2["image_order"][-1] == "dop.png" and p2["dop"]["acquisition"] == "flown 2025-03-09"
    assert "dop_identity" in p2["allowed_answers"]
    assert Image.open(tmp_path / "L1-0001" / "pass1" / "s2_true.png").size[0] > 500


def test_no_pass2_without_dop_and_none_for_restricted_state(tmp_path):
    r = panels.export_item(_prep(), "L1-0002", "Sachsen", tmp_path, dop=(None, None))
    assert r["n_images"] == 6 and not (tmp_path / "L1-0002" / "pass2").exists()
    # default path through chipview.dop_for_site: Mecklenburg-Vorpommern returns nothing
    r = panels.export_item(_prep(), "L1-0003", "Mecklenburg-Vorpommern", tmp_path)
    assert not r["has_pass2"] and not (tmp_path / "L1-0003" / "pass2").exists()


def test_s1_missing_gives_no_s1_sheets(tmp_path):
    r = panels.export_item(_prep(s1=False), "L1-0004", "Sachsen", tmp_path, dop=(None, None))
    assert sorted(k.split("/")[1] for k in r["bytes"]) == ["s2_false.png", "s2_false_zoom.png", "s2_true.png", "s2_true_zoom.png"]


def test_panels_contain_no_forbidden_fields(tmp_path):
    panels.export_item(_prep(), "L1-0001", "Sachsen", tmp_path, dop=_dop())
    files = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert files
    for f in files:
        assert re.fullmatch(r"[a-z0-9_]+\.(png|json)", f.name), f.name
        low = f.name.lower()
        assert not any(w in low for w in ("lat", "lon", "site", "state", "fold", "bess", "see"))
        if f.suffix == ".json":
            data = json.loads(f.read_text())
            for k in _walk_keys(data):
                assert not blind.is_forbidden(k) and k.lower() not in panels.FORBIDDEN_JSON_KEYS, k
            for s in _walk_strings(data):
                assert not any(st.lower() in s.lower() for st in STATES), s
                assert not re.search(r"\b\d{2}\.\d{3,}\b", s), s  # coordinate-like numbers
            assert "L1-0001" not in f.read_text()
        else:
            assert not Image.open(f).info  # no metadata chunks


def test_crosshair_zoom_and_s1_independent_of_s2():
    p = _prep()
    p.s2_ok[:] = False  # no S2 anywhere: S1 tiles must still show their data
    p.s2_count[:] = 0
    s1 = panels.contact_sheet(p, "vv", "t", "S1")
    cell = s1.crop((panels.LEFT, 22 + panels.HEAD, panels.LEFT + panels.TILE, 22 + panels.HEAD + panels.TILE))
    assert len(set(cell.getdata())) > 50  # image data, not an empty "no data" frame
    from bo.labelling import chipview
    a = np.zeros((1, 64, 64, 3), np.uint8)
    t = chipview._tile(a, 0, True, 80)
    assert t.getpixel((40 + 4, 40)) == chipview.CROSS_COLOUR and t.getpixel((40, 40)) == (0, 0, 0)
    z = chipview._tile(np.arange(64 * 64 * 3, dtype=np.uint8).reshape(1, 64, 64, 3), 0, True, 80, crop=20, cross=False)
    full = chipview._tile(np.arange(64 * 64 * 3, dtype=np.uint8).reshape(1, 64, 64, 3), 0, True, 80, cross=False)
    assert z.tobytes() != full.tobytes()
    assert panels.contact_sheet(_prep(), "tc", "t", "S2", True).size == panels.contact_sheet(_prep(), "tc", "t", "S2").size


def test_export_all_swaps_in_fresh_folder(tmp_path, monkeypatch):
    root = tmp_path / "label_panels"
    (root / "stale").mkdir(parents=True)
    view = tmp_path / "v.parquet"
    pd.DataFrame({"queue_id": ["L1-0001"], "lat": 1.0, "lon": 1.0, "bundesland": "Sachsen"}).to_parquet(view)
    from bo.labelling import chipview
    monkeypatch.setattr(chipview, "load_site", lambda q: (_prep(), "p", "s"))
    monkeypatch.setattr(chipview, "dop_for_site", lambda *a, **k: (None, None))
    res = panels.export_all(root, view)
    assert res[0]["n_images"] == 6 and (root / "L1-0001" / "pass1" / "panel.json").exists()
    assert not (root / "stale").exists() and not (tmp_path / "label_panels.new").exists()


# ---------------------------------------------------------------- model writer
def _panels(tmp_path, ids=("q1", "q2", "q3"), pass2=("q1", "q2", "q3")):
    root = tmp_path / "panels"
    months = [f"2024-{m:02d}" for m in range(1, 13)]
    for q in ids:
        (root / q / "pass1").mkdir(parents=True)
        (root / q / "pass1" / "panel.json").write_text(json.dumps({"months": months}))
        if q in pass2:
            (root / q / "pass2").mkdir()
            (root / q / "pass2" / "panel.json").write_text("{}")
    return root


def _e(q, ps=1, **kw):
    d = {"queue_id": q, "pass": ps, "site_class": "battery", "colocated": "none", "confidence": 2, "events": dict(EV),
         "note": ""}
    if ps == 2:
        d |= {"dop_identity": "confirms", "dop_footprint": "matches"}
    return d | kw


def test_model_writer_rows_and_ordering(tmp_path):
    d, pan = tmp_path / "lab", _panels(tmp_path)
    res = model_labels.write([_e("q1"), _e("q1", 2), _e("q2")], "ai_v1", directory=d, panels=pan)
    assert res["written"] == 3 and not res["refused"]
    rows = labels.read_all_rows(d)
    assert set(rows["label_source"]) == {"model"} and set(rows["labeller_id"]) == {"ai_v1"}
    assert list(rows["record_type"]) == ["label", "dop_review", "label"]
    assert rows.iloc[1]["pass1_label_id"] == rows.iloc[0]["label_id"]
    assert list(labels.read_two_pass(d, label_source="model")["dop_identity"]) == ["confirms", ""]


def test_model_writer_refuses_pass2_before_pass1_and_immutability(tmp_path):
    d, pan = tmp_path / "lab", _panels(tmp_path)
    res = model_labels.write([_e("q1", 2), _e("q1")], "ai_v1", directory=d, panels=pan)
    assert res["written"] == 0 and len(res["refused"]) == 2  # pass 1 of the refused item is not written either
    assert labels.read_all_rows(d).empty
    model_labels.write([_e("q2")], "ai_v1", directory=d, panels=pan)
    res = model_labels.write([_e("q2", site_class="none", events={})], "ai_v1", directory=d, panels=pan)
    assert "immutable" in res["refused"][0][2]
    assert len(labels.read_all_rows(d)) == 1
    res = model_labels.write([_e("q2", 2), _e("q2", 2)], "ai_v1", directory=d, panels=pan)
    assert res["written"] == 1 and "already exists" in res["refused"][0][2]


def test_model_writer_validation(tmp_path):
    d, pan = tmp_path / "lab", _panels(tmp_path, pass2=("q1",))
    bad = [_e("q1", site_class="solar"), _e("q2", events={**EV, "bat_clear_month": "2031-01"}),
           _e("q3", 1, extra=1), _e("q3", 2), _e("nope"), _e("q1", confidence=5)]
    res = model_labels.write(bad, "ai_v1", directory=d, panels=pan)
    assert res["written"] == 0 and len(res["refused"]) == len(bad)
    model_labels.write([_e("q3")], "ai_v1", directory=d, panels=pan)
    res = model_labels.write([_e("q3", 2)], "ai_v1", directory=d, panels=pan)
    assert "no pass-2 panel" in res["refused"][0][2]
    assert (d / "labels.csv").exists()


def test_model_writer_refuses_author_labeller(tmp_path):
    d = tmp_path / "lab"
    labels.append_label(queue_id="q1", labeller_id="author", site_class="none", confidence=2, directory=d)
    with pytest.raises(ValueError):
        model_labels.write([_e("q2")], "author", directory=d, panels=None)


def test_model_writer_cli(tmp_path, capsys):
    f = tmp_path / "a.json"
    f.write_text(json.dumps({"answers": [_e("q1")]}))
    pan = _panels(tmp_path)
    assert model_labels.main(["write", "--labeller", "ai_v1", "--file", str(f), "--panels", str(pan),
                              "--labels", str(tmp_path / "lab")]) == 0
    f.write_text(json.dumps({"answers": [_e("q1", 2), _e("zz")]}))
    assert model_labels.main(["write", "--labeller", "ai_v1", "--file", str(f), "--panels", str(pan),
                              "--labels", str(tmp_path / "lab")]) == 1


# ---------------------------------------------------------------- model-author agreement
def _two_labellers(d, n=34, n_other=5, author="author"):
    ids = [f"q{i:03d}" for i in range(n + n_other)]
    for i, q in enumerate(ids):
        labels.append_label(queue_id=q, labeller_id=author, site_class="battery", confidence=3, events=dict(EV),
                            stratum="x", directory=d)
        if i < n:
            labels.append_label(queue_id=q, labeller_id="ai_v1", site_class="battery" if i % 4 else "PV", confidence=2,
                                events={"bat_clear_month": "2024-03", "bat_struct_month": "2024-04",
                                        "bat_complete_month": "2024-08", "pv_clear_month": "2024-03",
                                        "pv_struct_month": "2024-04", "pv_complete_month": "2024-08"
                                        } if i % 4 == 0 else dict(EV),
                                stratum="x", directory=d, label_source="model")
    return ids


def test_model_author_agreement_values_and_gates(tmp_path):
    d = tmp_path / "lab"
    ids = _two_labellers(d)
    rows = labels.effective_rows(labels.read_all_rows(d))
    t = compute_model_author_agreement(rows, "author", "ai_v1", set(ids[:30]), n_boot=50, labels_sha256="h")
    assert (t["n_blind_pairs"] == 30).all() and (t["pair_set"] == "all").all()
    c = t[(t.technology == "all") & (t.event == "class") & (t.metric == "share_identical")].iloc[0]
    assert c.estimate == pytest.approx(1 - 8 / 30)  # i % 4 == 0 for 8 of the first 30 items
    ev = t[(t.technology == "battery") & (t.event == "clear") & (t.metric == "share_identical")].iloc[0]
    assert ev.estimate == pytest.approx(1.0) and ev.n_pairs == 22  # only items the model also calls battery (not PV)
    with pytest.raises(TooFewBlindPairsError):  # only items of the given set count: fold 0 restriction
        compute_model_author_agreement(rows, "author", "ai_v1", set(ids[:29]), n_boot=50)
    with pytest.raises(TooFewBlindPairsError):  # model rows of the author labeller do not count
        compute_model_author_agreement(rows, "ai_v1", "author", set(ids), n_boot=50)


def test_run_model_author_autodetects_a_personal_author_id(tmp_path):
    # the author may label under a personal id ("AI", not the default "author"): the run must find those rows
    d = tmp_path / "lab"
    ids = _two_labellers(d, author="AI")
    s = pd.DataFrame({"queue_id": ids, "fold": [0] * 34 + [1] * 5, "block_id": [f"b{i % 12}" for i in range(39)]})
    out = run_model_author(model="ai_v1", labels_dir=d, out_path=tmp_path / "m.csv", splits=s, n_boot=50)
    assert (pd.read_csv(out)["n_blind_pairs"] == 34).all()
    with pytest.raises(TooFewBlindPairsError):  # an explicit wrong id pairs nothing, as before
        run_model_author("author", model="ai_v1", labels_dir=d, out_path=tmp_path / "m2.csv", splits=s, n_boot=50)


def test_run_model_author_writes_csv_with_hash(tmp_path):
    d = tmp_path / "lab"
    ids = _two_labellers(d)
    s = pd.DataFrame({"queue_id": ids, "fold": [0] * 34 + [1] * 5, "block_id": [f"b{i % 12}" for i in range(39)]})
    out = run_model_author(model="ai_v1", labels_dir=d, out_path=tmp_path / "res" / "m.csv", splits=s, n_boot=50)
    t = pd.read_csv(out)
    assert t["labels_sha256"].nunique() == 1 and len(t["labels_sha256"].iloc[0]) == 64 and (t["n_blind_pairs"] == 34).all()
    with pytest.raises(ValueError):
        run_model_author(model="ai_v1", labels_dir=d, splits=s, min_pairs=10)  # below the registered minimum into results/


# ---------------------------------------------------------------- unusable DOP chips
def _chip(fill=None, seed=0, white_share=0.0):
    rng = np.random.default_rng(seed)
    a = rng.integers(40, 200, (3, 100, 100)).astype(np.uint8)
    if fill is not None:
        a[:] = fill
    if white_share:
        a[:, : int(100 * white_share)] = 255
    return a


def test_chip_usable_rules():
    from bo.labelling.chipview import chip_usable
    assert chip_usable(_chip())
    assert not chip_usable(_chip(fill=255))  # source returned white
    assert not chip_usable(_chip(fill=0))
    assert not chip_usable(_chip(fill=120))  # no variance
    assert not chip_usable(_chip(white_share=0.6))  # mostly no-data
    assert chip_usable(_chip(white_share=0.2))


def test_blank_chip_gets_no_pass2(tmp_path, monkeypatch):
    import rasterio
    from rasterio.transform import from_origin

    from bo.labelling import chipview
    tif = tmp_path / "L1-9.tif"
    with rasterio.open(tif, "w", driver="GTiff", height=64, width=64, count=3, dtype="uint8",
                       transform=from_origin(0, 64, 1, 1)) as f:
        f.write(np.full((3, 64, 64), 255, np.uint8))
    idx = pd.DataFrame({"chip_path": [str(tif)], "chip_ok": [True], "date_type": ["day"], "flight_date": ["2025-01-01"],
                        "licence": ["x"]}, index=pd.Index(["L1-9"], name="queue_id"))
    monkeypatch.setattr(chipview, "_DOP_INDEX", idx)
    monkeypatch.setattr(chipview, "_USABLE", {})
    monkeypatch.setattr(paths, "REPO_ROOT", tmp_path)
    assert not chipview.dop_usable("L1-9")
    assert chipview.dop_status("L1-9", "Bremen") == "none"
    img, meta = chipview.dop_for_site("L1-9", "Bremen")
    assert img is None
    r = panels.export_item(_prep(), "L1-9", "Bremen", tmp_path / "out", dop=(img, meta))
    assert not r["has_pass2"] and not (tmp_path / "out" / "L1-9" / "pass2").exists()


def test_prune_unusable_pass2(tmp_path, monkeypatch):
    panels.export_item(_prep(), "A", "Sachsen", tmp_path, dop=_dop())
    panels.export_item(_prep(), "B", "Sachsen", tmp_path, dop=_dop())
    monkeypatch.setattr(panels, "dop_usable", lambda q: q == "A")
    assert panels.prune_unusable_pass2(tmp_path) == ["B"]
    assert (tmp_path / "A" / "pass2").exists() and not (tmp_path / "B" / "pass2").exists()
    assert (tmp_path / "B" / "pass1" / "panel.json").exists()

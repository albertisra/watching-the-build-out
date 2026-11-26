from bo.imagery.s1_second_orbit import pick_second


def test_pick_second_skips_primary_and_requires_share():
    c = ((146, "ascending", 560), (168, "descending", 559), (66, "descending", 100))
    assert pick_second(c, 146) == (168, "descending", 559, 560)
    assert pick_second(((146, "ascending", 560), (66, "descending", 100)), 146) is None
    assert pick_second(((146, "ascending", 560),), 146) is None


def test_own_attrs_describe_the_second_series_only():
    import json

    from bo.imagery.s1_second_orbit import own_attrs

    a = own_attrs(168, "descending", 559, 146, 566, "2026-11-20")
    assert a["s1_relative_orbit"] == 168 and a["s1_fetch_date"] == "2026-11-20"
    assert json.loads(a["s1_orbit_candidates_orbit_dir_ndates"]) == {"second": [168, "descending", 559],
                                                                       "primary": [146, 566]}
    m = json.loads(a["s1_validity_mask"])
    assert "server-side" in m["applied"] and "masked_vv_pixels_below_floor" not in m
    assert "not kept" in a["s1_scene_list"]

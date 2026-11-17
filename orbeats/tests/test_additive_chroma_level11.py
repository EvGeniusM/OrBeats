"""Chroma group C, C2: `Standard` materials, primitive geometry and V2 fog (`AssignFogTrack`), level 11."""
import pytest

import additive_chroma as chroma


def v3(**custom):
    chart = {"version": "3.3.0", "colorNotes": [{"b": 1, "x": 1, "y": 0, "c": 0, "d": 1, "a": 0}]}
    if custom:
        chart["customData"] = custom
    return chart


def v2(**custom):
    chart = {"_version": "2.6.0", "_notes": [{"_time": 1, "_lineIndex": 1, "_lineLayer": 0, "_type": 0, "_cutDirection": 1}]}
    if custom:
        chart["_customData"] = custom
    return chart


def geo2(kind="Cube", material="m", **extra):
    return {"_geometry": {"_type": kind, "_material": material}, "_position": [0, 1, 2], "_track": "t", **extra}


def geo3(kind="Cube", material="m", **extra):
    return {"geometry": {"type": kind, "material": material}, "position": [0, 1, 2], "track": "t", **extra}


MATS2 = {"m": {"_shader": "Standard"}, "c": {"_shader": "Standard", "_color": [1, 0, 0, 1]}}
MATS3 = {"m": {"shader": "Standard"}, "c": {"shader": "Standard", "color": [0, 1, 0]}}
FOG2 = [{"_time": 0, "_type": "AssignFogTrack", "_data": {"_track": "fog"}},
        {"_time": 0, "_type": "AnimateTrack", "_data": {"_track": "fog", "_attenuation": [0.0001]}},
        {"_time": 4, "_type": "AnimateTrack", "_data": {"_track": "fog", "_duration": 4, "_offset": [1],
                                                        "_startY": [[1, 0], [2, 1]], "_height": [-400]}}]


# --- task 1: keys ---------------------------------------------------------------------------------------

def test_v2_materials_geometry_and_fog_pass_at_level_eleven():
    sphere = geo2("Sphere", "c", _active=True, _scale=[1, 1, 1], _rotation=[0, 90, 0])
    sphere["_geometry"]["_collision"] = True
    chart = v2(_materials=MATS2, _environment=[geo2(), sphere], _customEvents=FOG2)
    assert chroma.unsupported_keys(chart, 11) == []


def test_v3_materials_and_geometry_pass_at_level_eleven():
    inline = geo3(material={"shader": "Standard", "color": [1, 1, 1]})
    inline["geometry"]["collision"] = False
    chart = v3(materials=MATS3, environment=[geo3("Plane"), inline])
    assert chroma.unsupported_keys(chart, 11) == []


def test_level_ten_still_refuses_them():
    chart = v2(_materials=MATS2, _environment=[geo2()], _customEvents=FOG2)
    assert chroma.unsupported_keys(chart, 10) == [
        "chart._materials", "customEvents.AssignFogTrack", "customEvents._attenuation", "customEvents._height",
        "customEvents._offset", "customEvents._startY", "environment._geometry"]


@pytest.mark.parametrize("shader", ["OpaqueLight", "TransparentLight", "BillieWater", "BTSPillar", "Glowing", 3])
def test_other_presets_are_refused(shader):
    assert chroma.unsupported_keys(v2(_materials={"x": {"_shader": shader}}), 11) == ["materials.x._shader"]
    assert chroma.unsupported_keys(v3(materials={"x": {"shader": shader}}), 11) == ["materials.x.shader"]


@pytest.mark.parametrize("key", ["_shaderKeywords", "_track", "shader"])
def test_material_extras_are_refused_v2(key):
    chart = v2(_materials={"x": {"_shader": "Standard", key: []}})
    assert chroma.unsupported_keys(chart, 11) == ["materials.x." + key]


@pytest.mark.parametrize("key", ["shaderKeywords", "track", "_shader"])
def test_material_extras_are_refused_v3(key):
    assert chroma.unsupported_keys(v3(materials={"x": {"shader": "Standard", key: []}}), 11) == ["materials.x." + key]


def test_triangle_and_unknown_types_are_refused():
    assert chroma.unsupported_keys(v2(_materials=MATS2, _environment=[geo2("Triangle")]), 11) == [
        "environment._geometry._type"]
    assert chroma.unsupported_keys(v3(materials=MATS3, environment=[geo3("Torus")]), 11) == [
        "environment.geometry.type"]


@pytest.mark.parametrize("key,value", [("_duplicate", 2), ("_lightID", 3), ("_id", "x"), ("_lookupMethod", "Exact")])
def test_geometry_entry_extras_are_refused_v2(key, value):
    assert chroma.unsupported_keys(v2(_materials=MATS2, _environment=[geo2(**{key: value})]), 11) == [
        "environment._geometry." + key]


@pytest.mark.parametrize("key,value", [("duplicate", 2), ("components", {"ILightWithId": {"lightID": 1}}),
                                       ("id", "x"), ("lookupMethod", "Exact")])
def test_geometry_entry_extras_are_refused_v3(key, value):
    assert chroma.unsupported_keys(v3(materials=MATS3, environment=[geo3(**{key: value})]), 11) == [
        "environment.geometry." + key]


def test_unknown_geometry_keys_are_refused():
    entry = geo2()
    entry["_geometry"]["_shaderKeywords"] = []
    assert chroma.unsupported_keys(v2(_materials=MATS2, _environment=[entry]), 11) == [
        "environment._geometry._shaderKeywords"]


def test_inline_material_extras_are_refused():
    chart = v3(environment=[geo3(material={"shader": "OpaqueLight"})])
    assert chroma.unsupported_keys(chart, 11) == ["materials.<inline>.shader"]


def test_v3_fog_stays_refused():
    events = [{"b": 0, "t": "AssignFogTrack", "d": {"track": "fog"}}, {"b": 0, "t": "AnimateComponent", "d": {"track": "f"}},
              {"b": 0, "t": "AnimateTrack", "d": {"track": "f", "attenuation": [1]}}]
    assert chroma.unsupported_keys(v3(customEvents=events), 11) == [
        "customEvents.AnimateComponent", "customEvents.AssignFogTrack", "customEvents.attenuation"]


def test_assign_fog_track_takes_only_a_track():
    events = [{"_time": 0, "_type": "AssignFogTrack", "_data": {"_track": "fog", "_duration": 1}}]
    assert chroma.unsupported_keys(v2(_customEvents=events), 11) == ["customEvents._duration"]


# --- task 2: normalisation ------------------------------------------------------------------------------

import additive_chroma_anim as anim


def sec(beat):
    return beat * 0.5  # 120 BPM


def ex(chart):
    return chroma.extract(chart, sec, 11)


def test_named_and_inline_materials_in_order_of_first_mention():
    env = [geo3(material="c"), geo3("Sphere", material="m"), geo3(material="c"),
           geo3(material={"shader": "Standard", "color": [0, 0, 1, 0.5]})]
    out = ex(v3(materials=MATS3, environment=env))
    assert out["materials"] == [dict(preset=0, color=(0.0, 1.0, 0.0, 1.0)), dict(preset=0, color=None),
                                dict(preset=0, color=(0.0, 0.0, 1.0, 0.5))]
    assert [e["geometry"] for e in out["environment"]] == [
        dict(type=3, material=0, collision=False), dict(type=0, material=1, collision=False),
        dict(type=3, material=0, collision=False), dict(type=3, material=2, collision=False)]


def test_geometry_record_has_no_lookup_and_keeps_transform():
    entry = geo2("Quad", "m", _active=False, _scale=[2, 2, 2], _rotation=[0, 90, 0])
    entry["_geometry"]["_collision"] = True
    (record,) = chroma.environment(v2(_materials=MATS2, _environment=[entry]), 11)
    assert "method" not in record and "id" not in record
    assert record["geometry"] == dict(type=5, material=0, collision=True)
    assert record["active"] is False and record["scale"] == [2.0, 2.0, 2.0] and record["rotation"] == [0.0, 90.0, 0.0]


def test_geometry_v2_position_scaled():
    (record,) = chroma.environment(v2(_materials=MATS2, _environment=[geo2()]), 11)
    assert record["position"] == pytest.approx([0.0, 0.6, 1.2])


def test_geometry_without_anything_else_is_kept():
    entry = {"geometry": {"type": "Cube", "material": "m"}}
    assert chroma.environment(v3(materials=MATS3, environment=[entry]), 11) == [
        dict(geometry=dict(type=3, material=0, collision=False))]


def test_geometry_track_without_events_is_kept_without_tracks():
    out = ex(v3(materials=MATS3, environment=[geo3()]))
    assert out["environment"] == [dict(geometry=dict(type=3, material=0, collision=False), position=[0.0, 1.0, 2.0])]


@pytest.mark.parametrize("material", ["nope", 3, None, ["m"]])
def test_unknown_or_bad_material_is_refused(material):
    with pytest.raises(ValueError):
        ex(v3(materials=MATS3, environment=[geo3(material=material)]))


@pytest.mark.parametrize("collision", [1, "yes", None])
def test_bad_collision_is_refused(collision):
    entry = geo3()
    entry["geometry"]["collision"] = collision
    with pytest.raises(ValueError):
        ex(v3(materials=MATS3, environment=[entry]))


@pytest.mark.parametrize("bad", [[1, 0], [200, 0, 0], "red", [-1, 0, 0]])
def test_bad_material_color_is_refused(bad):
    with pytest.raises(ValueError):
        ex(v3(materials={"m": {"shader": "Standard", "color": bad}}, environment=[geo3()]))


def test_more_than_64_materials_are_refused():
    env = [geo3(material={"shader": "Standard", "color": [i / 100, 0, 0]}) for i in range(65)]
    with pytest.raises(ValueError):
        ex(v3(environment=env))
    ex(v3(environment=env[:64]))


def test_more_than_2000_geometries_are_refused():
    env = [{"geometry": {"type": "Cube", "material": "m"}}] * 2001
    with pytest.raises(ValueError):
        chroma.environment(v3(materials=MATS3, environment=env), 11)
    assert len(chroma.environment(v3(materials=MATS3, environment=env[:2000]), 11)) == 2000


def fog_chart(events, env=None):
    return v2(_materials=MATS2, _environment=env if env is not None else [geo2()], _customEvents=events)


def fog_run(chart):
    entries = chroma.environment(chart, 11)
    return entries, anim.animations(chart, sec, entries)


ASSIGN = {"_time": 2, "_type": "AssignFogTrack", "_data": {"_track": "fog"}}


def fog_event(beat=0, **data):
    return {"_time": beat, "_type": "AnimateTrack", "_data": {"_track": "fog", **data}}


def test_fog_track_without_entries_is_kept():
    _, out = fog_run(fog_chart([ASSIGN, fog_event(_attenuation=[0.0001])], env=[{"_geometry": geo2()["_geometry"]}]))
    assert out["tracks"] == ["fog"] and out["fog"] == dict(track=0, time=1.0)
    (e,) = out["events"]
    assert e == dict(time=0.0, track=0, prop=5, instant=True, duration=0.0, repeat=0, easing=1,
                     points=[(0.0, (0.0001,), 1)])


def test_fog_track_numbered_after_entry_tracks():
    events = [fog_event(_startY=[1000], _height=[-400]), ASSIGN,
              {"_time": 0, "_type": "AnimateTrack", "_data": {"_track": "t", "_position": [0, 0, 0]}}]
    _, out = fog_run(fog_chart(events))
    assert out["tracks"] == ["t", "fog"] and out["fog"]["track"] == 1
    assert sorted((e["track"], e["prop"]) for e in out["events"]) == [(0, 0), (1, 7), (1, 8)]


def test_fog_points_with_duration():
    _, out = fog_run(fog_chart([ASSIGN, fog_event(4, _duration=4,
                                                  _attenuation=[[1e-05, 0], [0.0001, 1, "easeInOutExpo"]])]))
    (e,) = out["events"]
    assert e["prop"] == 5 and not e["instant"] and e["duration"] == pytest.approx(2.0) and e["time"] == 2.0
    assert e["points"] == [(0.0, (1e-05,), 1), (1.0, (0.0001,), chroma.EASINGS["easeInOutExpo"])]


def test_fog_offset_is_property_six_and_not_scaled():
    _, out = fog_run(fog_chart([ASSIGN, fog_event(_offset=[10])]))
    assert [(e["prop"], e["points"]) for e in out["events"]] == [(6, [(0.0, (10.0,), 1)])]


@pytest.mark.parametrize("bad", [[1, 2, 3], [[1, 0, 0, 0]], [float("inf")], [200000], "nope", []])
def test_bad_fog_points_are_refused(bad):
    with pytest.raises(ValueError):
        fog_run(fog_chart([ASSIGN, fog_event(_attenuation=bad)]))


def test_fog_property_on_another_track_is_refused():
    with pytest.raises(ValueError):
        fog_run(fog_chart([ASSIGN, {"_time": 0, "_type": "AnimateTrack", "_data": {"_track": "t", "_height": [1]}}]))
    with pytest.raises(ValueError):
        fog_run(fog_chart([fog_event(_attenuation=[1])]))  # no AssignFogTrack at all
    with pytest.raises(ValueError):
        fog_run(fog_chart([ASSIGN, {"_time": 0, "_type": "AnimateTrack",
                                    "_data": {"_track": ["fog", "t"], "_height": [1]}}]))


def test_position_on_fog_track_is_refused():
    with pytest.raises(ValueError):
        fog_run(fog_chart([ASSIGN, fog_event(_position=[0, 0, 0])]))


def test_second_assign_fog_track_is_refused():
    with pytest.raises(ValueError):
        fog_run(fog_chart([ASSIGN, dict(ASSIGN, _time=5), fog_event(_attenuation=[1])]))


@pytest.mark.parametrize("track", [3, "", ["fog"], None])
def test_bad_assign_fog_track_is_refused(track):
    with pytest.raises(ValueError):
        fog_run(fog_chart([{"_time": 0, "_type": "AssignFogTrack", "_data": {"_track": track}},
                           fog_event(_attenuation=[1])]))


def test_assign_without_fog_events_gives_no_fog():
    _, out = fog_run(fog_chart([ASSIGN]))
    assert out["events"] == [] and out["fog"] is None


def test_max_concurrent_ignores_fog():
    entries = [dict(geometry=dict(type=3, material=0, collision=False), tracks=[0])] * 600
    events = [dict(time=0.0, track=0, prop=5, instant=False, duration=10.0, repeat=0, easing=1, points=[])]
    assert anim.max_concurrent(events, entries) == 0


def test_extract_carries_fog_and_materials():
    out = ex(fog_chart([ASSIGN, fog_event(_attenuation=[0.0001])]))
    assert out["materials"] == [dict(preset=0, color=None)]
    assert out["animation"]["tracks"] == ["t", "fog"] and out["animation"]["fog"] == dict(track=1, time=1.0)

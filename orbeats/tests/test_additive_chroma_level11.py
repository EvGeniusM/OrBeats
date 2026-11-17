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

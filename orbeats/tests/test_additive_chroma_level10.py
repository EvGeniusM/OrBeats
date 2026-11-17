"""Chroma group C, C1: environment tracks and `AnimateTrack` (position/rotation/scale), level 10."""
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


def anim3(beat=1, kind="AnimateTrack", **data):
    return {"b": beat, "t": kind, "d": {"track": "a", **data}}


def anim2(beat=1, kind="AnimateTrack", **data):
    return {"_time": beat, "_type": kind, "_data": {"_track": "a", **data}}


ENV3 = [{"id": "Door$", "lookupMethod": "Regex", "track": "a"}]
ENV2 = [{"_id": "Door$", "_lookupMethod": "Regex", "_track": "a"}]
EMPTY_FAKE = dict(fakeColorNotes=[], fakeBombNotes=[], fakeObstacles=[], fakeBurstSliders=[])


# --- task 1: keys ---------------------------------------------------------------------------------------

def test_v3_animate_track_keys_pass_at_level_ten():
    events = [anim3(position=[0, 1, 0]), anim3(duration=2, easing="easeInQuad", repeat=1,
                                               localPosition=[[0, 0, 0, 0], [1, 1, 1, 1]], rotation="yeet",
                                               localRotation=[0, 90, 0], scale=[1, 2, 1])]
    chart = v3(environment=ENV3, customEvents=events, pointDefinitions={"yeet": [[0, 0, 0, 0]]}, **EMPTY_FAKE)
    assert chroma.unsupported_keys(chart, 10) == []


def test_v2_animate_track_keys_pass_at_level_ten():
    events = [anim2(_position=[0, 1, 0]), anim2(_duration=2, _easing="easeOutCubic", _localPosition=[0, 0, 0],
                                                _rotation=[0, 0, 45], _localRotation=[1, 2, 3], _scale=[1, 1, 1])]
    chart = v2(_environment=ENV2, _customEvents=events, _pointDefinitions=[{"_name": "p", "_points": [[0, 0, 0, 0]]}])
    assert chroma.unsupported_keys(chart, 10) == []


def test_level_nine_still_refuses_custom_events():
    chart = v3(environment=ENV3, customEvents=[anim3(position=[0, 1, 0])], pointDefinitions={}, **EMPTY_FAKE)
    assert chroma.unsupported_keys(chart, 9) == [
        "chart.customEvents", "chart.fakeBombNotes", "chart.fakeBurstSliders", "chart.fakeColorNotes",
        "chart.fakeObstacles", "chart.pointDefinitions"]
    assert chroma.unsupported_keys(v2(_customEvents=[anim2(_position=[0, 1, 0])]), 9) == ["chart._customEvents"]


@pytest.mark.parametrize("key", ["fakeColorNotes", "fakeBombNotes", "fakeObstacles", "fakeBurstSliders"])
def test_non_empty_fake_objects_are_refused(key):
    assert chroma.unsupported_keys(v3(**{key: [{"b": 1}]}), 10) == ["chart." + key]


@pytest.mark.parametrize("kind", ["AssignFogTrack", "AnimateComponent", "AssignPathAnimation", "AssignTrackParent"])
def test_other_custom_event_types_are_refused(kind):
    assert chroma.unsupported_keys(v3(customEvents=[anim3(kind=kind)]), 10) == ["customEvents." + kind]
    assert chroma.unsupported_keys(v2(_customEvents=[anim2(kind=kind)]), 10) == ["customEvents." + kind]


@pytest.mark.parametrize("key", ["color", "dissolve", "_position", "attenuation", "localScale"])
def test_unknown_v3_data_keys_are_refused(key):
    assert chroma.unsupported_keys(v3(customEvents=[anim3(**{key: [0, 0, 0]})]), 10) == ["customEvents." + key]


@pytest.mark.parametrize("key", ["_color", "position", "_repeat", "_dissolve"])
def test_unknown_v2_data_keys_are_refused(key):
    assert chroma.unsupported_keys(v2(_customEvents=[anim2(**{key: 1})]), 10) == ["customEvents." + key]


def test_v3_point_definitions_need_v3_spelling():
    assert chroma.unsupported_keys(v3(_pointDefinitions=[]), 10) == ["chart._pointDefinitions"]
    assert chroma.unsupported_keys(v2(pointDefinitions={}), 10) == ["chart.pointDefinitions"]

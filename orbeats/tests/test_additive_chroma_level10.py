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


# --- task 2: normalisation ------------------------------------------------------------------------------

import math

import additive_chroma_anim as anim


def sec(beat):
    return beat * 0.5  # 120 BPM


def run(chart, seconds=sec):
    entries = chroma.environment(chart, 10)
    return entries, anim.animations(chart, seconds, entries)


def chart3(events, env=ENV3, points=None):
    custom = dict(environment=env, customEvents=events)
    if points is not None:
        custom["pointDefinitions"] = points
    return v3(**custom)


def chart2(events, env=ENV2, points=None):
    custom = dict(_environment=env, _customEvents=events)
    if points is not None:
        custom["_pointDefinitions"] = points
    return v2(**custom)


def test_entry_with_only_a_track_is_kept_and_numbered():
    entries, out = run(chart3([anim3(position=[0, 1, 0])]))
    assert out["tracks"] == ["a"]
    assert entries == [dict(method=0, id="Door$", tracks=[0])]


def test_entry_tracks_may_be_a_list_of_at_most_eight():
    env = [{"id": "X", "lookupMethod": "Exact", "track": ["b", "a"]}, {"id": "Y", "lookupMethod": "Exact", "track": "a"}]
    entries, out = run(chart3([anim3(position=[0, 1, 0])], env))
    assert out["tracks"] == ["b", "a"] and [e["tracks"] for e in entries] == [[0, 1], [1]]
    env[0]["track"] = [str(i) for i in range(9)]
    with pytest.raises(ValueError):
        run(chart3([], env))


@pytest.mark.parametrize("bad", [3, "", [1], [], None])
def test_bad_entry_tracks_are_refused(bad):
    with pytest.raises(ValueError):
        run(chart3([], [{"id": "X", "lookupMethod": "Exact", "track": bad}]))


def test_level_nine_entries_ignore_tracks():
    chart = chart3([], [{"id": "X", "lookupMethod": "Exact", "track": "a", "active": False}])
    assert chroma.environment(chart, 9) == [dict(method=1, id="X", active=False)]


def test_short_form_is_one_point_at_zero_and_instant():
    _, out = run(chart3([anim3(beat=4, position=[1, 2, 3])]))
    (e,) = out["events"]
    assert e == dict(time=2.0, track=0, prop=0, instant=True, duration=0.0, repeat=0, easing=1,
                     points=[(0.0, (1.0, 2.0, 3.0), 1)])


def test_full_event_fields():
    _, out = run(chart3([anim3(beat=2, duration=4, easing="easeInQuad", repeat=2,
                               scale=[[1, 1, 1, 0], [2, 2, 2, 0.5, "easeOutBounce"], [3, 3, 3, 1]])]))
    (e,) = out["events"]
    assert e["prop"] == 4 and e["duration"] == pytest.approx(2.0) and e["repeat"] == 2 and e["easing"] == chroma.EASINGS["easeInQuad"]
    assert not e["instant"]
    assert e["points"] == [(0.0, (1.0, 1.0, 1.0), 1), (0.5, (2.0, 2.0, 2.0), chroma.EASINGS["easeOutBounce"]),
                           (1.0, (3.0, 3.0, 3.0), 1)]


def test_one_point_or_zero_duration_is_instant():
    _, out = run(chart3([anim3(duration=3, position=[[0, 0, 0, 0.3]]),
                         anim3(duration=0, position=[[0, 0, 0, 0], [1, 1, 1, 1]])]))
    assert [e["instant"] for e in out["events"]] == [True, True]


def test_point_definitions_are_substituted_v3():
    _, out = run(chart3([anim3(duration=1, position="yeet")], points={"yeet": [[0, 0, 0, 0], [0, 5, 0, 1]]}))
    assert out["events"][0]["points"][1] == (1.0, (0.0, 5.0, 0.0), 1)


def test_point_definitions_are_substituted_v2():
    points = [{"_name": "yeet", "_points": [[0, 0, 0, 0], [0, 5, 0, 1]]}]
    _, out = run(chart2([anim2(_duration=1, _scale="yeet")], points=points))
    assert out["events"][0]["points"][1] == (1.0, (0.0, 5.0, 0.0), 1)


def test_unknown_point_definition_is_refused():
    with pytest.raises(ValueError):
        run(chart3([anim3(position="nope")], points={"yeet": [[0, 0, 0, 0]]}))


def test_v2_positions_are_in_lane_widths_but_scale_is_not():
    _, out = run(chart2([anim2(_position=[1, 2, 3]), anim2(_localPosition=[1, 0, 0]), anim2(_scale=[1, 2, 3])]))
    assert [e["points"][0][1] for e in out["events"]] == [
        pytest.approx((0.6, 1.2, 1.8)), pytest.approx((0.6, 0.0, 0.0)), (1.0, 2.0, 3.0)]


def test_duration_uses_the_bpm_at_the_event():
    def seconds(beat):  # 120 BPM, then 60 BPM from beat 4
        return beat * 0.5 if beat < 4 else 2.0 + (beat - 4)
    _, out = run(chart3([anim3(beat=2, duration=2, position=[[0, 0, 0, 0], [1, 0, 0, 1]]),
                         anim3(beat=4, duration=2, position=[[0, 0, 0, 0], [1, 0, 0, 1]])]), seconds)
    assert [e["duration"] for e in out["events"]] == [pytest.approx(1.0), pytest.approx(2.0)]


def test_negative_time_is_clamped_to_zero():
    _, out = run(chart3([anim3(beat=-0.3, position=[0, 0, 0])]), lambda b: b * 0.5)
    assert out["events"][0]["time"] == 0.0


def euler_by_matrix(x, y, z):
    """Unity Quaternion.Euler via the rotation matrix Ry·Rx·Rz (independent of the quaternion product)."""
    cx, sx, cy, sy, cz, sz = (f(math.radians(a)) for a in (x, y, z) for f in (math.cos, math.sin))
    rx = [[1, 0, 0], [0, cx, -sx], [0, sx, cx]]
    ry = [[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]
    rz = [[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]]
    mul = lambda a, b: [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
    m = mul(mul(ry, rx), rz)
    w = math.sqrt(max(0.0, 1 + m[0][0] + m[1][1] + m[2][2])) / 2
    return ((m[2][1] - m[1][2]) / (4 * w), (m[0][2] - m[2][0]) / (4 * w), (m[1][0] - m[0][1]) / (4 * w), w)


def test_euler_to_quaternion_matches_unity():
    assert anim.euler(0, 0, 45) == pytest.approx((0, 0, 0.38268343, 0.92387953), abs=1e-6)
    assert anim.euler(30, 60, 90) == pytest.approx(euler_by_matrix(30, 60, 90), abs=1e-6)
    assert anim.euler(30, 60, 90) == pytest.approx((0.5, 0.1830127, 0.5, 0.6830127), abs=1e-6)


def test_rotations_become_quaternions():
    _, out = run(chart3([anim3(rotation=[0, 0, 45]), anim3(localRotation=[[0, 90, 0, 0]])]))
    assert [e["prop"] for e in out["events"]] == [2, 3]
    assert out["events"][0]["points"][0][1] == pytest.approx((0, 0, 0.38268343, 0.92387953), abs=1e-6)
    assert out["events"][1]["points"][0][1] == pytest.approx((0, 0.70710678, 0, 0.70710678), abs=1e-6)


def test_events_of_tracks_without_entries_are_dropped():
    _, out = run(chart3([anim3(position=[0, 0, 0]), {"b": 1, "t": "AnimateTrack", "d": {"track": "ghost", "scale": [1, 1, 1]}}]))
    assert len(out["events"]) == 1


def test_event_with_several_tracks_and_properties_splits_in_file_order():
    env = [{"id": "X", "lookupMethod": "Exact", "track": ["a", "b"]}]
    _, out = run(chart3([{"b": 1, "t": "AnimateTrack", "d": {"track": ["b", "a"], "scale": [1, 1, 1], "position": [0, 1, 0]}}], env))
    assert [(e["track"], e["prop"]) for e in out["events"]] == [(1, 0), (1, 4), (0, 0), (0, 4)]


def test_events_are_sorted_by_time_stably():
    _, out = run(chart3([anim3(beat=4, position=[1, 0, 0]), anim3(beat=2, position=[2, 0, 0]),
                         anim3(beat=4, position=[3, 0, 0])]))
    assert [e["points"][0][1][0] for e in out["events"]] == [2.0, 1.0, 3.0]


@pytest.mark.parametrize("data", [
    dict(position=None), dict(position=[[0, 0, 0, 0, "splineCatmullRom"]]), dict(position=[[0, 0, 0, 0, "lerpHSV"]]),
    dict(position=[[0, 0, 0, 0, "easeStep"]]), dict(position=[[0, 0, 0, 0, "easeInQuad", "splineCatmullRom"]]),
    dict(position=[[0, 0, 0, 1], [1, 1, 1, 0]]), dict(position=[[0, 0, 0, 1.5]]), dict(position=[[0, 0, 0]] * 2),
    dict(position=[0, 0]), dict(position=[0, 0, "x"]), dict(position=[float("nan"), 0, 0]), dict(position=[2e5, 0, 0]),
    dict(position=[]), dict(easing="easeStep", position=[0, 0, 0]), dict(easing=3, position=[0, 0, 0]),
    dict(repeat=-1, position=[0, 0, 0]), dict(repeat=1.5, position=[0, 0, 0]), dict(duration=-1, position=[0, 0, 0]),
    dict(duration=1e5, position=[[0, 0, 0, 0], [1, 1, 1, 1]]), dict(duration="1", position=[0, 0, 0]),
    dict(track=3, position=[0, 0, 0]), dict(track=[], position=[0, 0, 0]),
])
def test_bad_event_data_is_refused(data):
    with pytest.raises(ValueError):
        run(chart3([anim3(**data)]))


def test_bad_point_definitions_are_refused():
    with pytest.raises(ValueError):
        run(chart3([anim3(position="p")], points=[{"name": "p"}]))
    with pytest.raises(ValueError):
        run(chart2([anim2(_position="p")], points={"p": [[0, 0, 0, 0]]}))


def test_event_without_any_property_is_refused():
    with pytest.raises(ValueError):
        run(chart3([anim3(duration=1)]))


def test_empty_fake_lists_change_nothing():
    _, out = run(chart3([anim3(position=[0, 1, 0])]))
    chart = chart3([anim3(position=[0, 1, 0])])
    chart["customData"].update(EMPTY_FAKE)
    assert anim.animations(chart, sec, chroma.environment(chart, 10)) == out


def cycle(beat, track, duration=4, repeat=3):
    return {"b": beat, "t": "AnimateTrack",
            "d": {"track": track, "duration": duration, "repeat": repeat, "position": [[0, 0, 0, 0], [1, 1, 1, 1]]}}


def test_max_concurrent_weights_by_entries_and_respects_interruption():
    env = [{"id": str(i), "lookupMethod": "Exact", "track": t} for i, t in enumerate("aaabbc")]
    # a: 3 entries, active [0.5, 8.5) s; b: 2 entries, [1, 9) s; c: 1 entry from 9 s (b has ended by then).
    events = [cycle(1, "a"), cycle(2, "b"), cycle(18, "c"), anim3(beat=1, track="a", scale=[1, 1, 1])]
    entries, out = run(chart3(events, env))
    assert anim.max_concurrent(out["events"], entries) == 3 + 2  # a.scale is instant and does not count
    # A new event on a's position at 0.75 s interrupts the cycle before b starts.
    events.append(anim3(beat=1.5, track="a", position=[0, 0, 0]))
    entries, out = run(chart3(events, env))
    assert anim.max_concurrent(out["events"], entries) == 3


def test_tracks_without_events_are_dropped_from_entries():
    env = [{"id": "X", "lookupMethod": "Exact", "track": "a"}, {"id": "Y", "lookupMethod": "Exact", "track": "a", "active": False}]
    entries, out = run(chart3([], env))
    assert out == dict(tracks=[], events=[], fog=None) and entries == [dict(method=1, id="Y", active=False)]


def test_too_many_simultaneous_animations_are_refused():
    env = [{"id": str(i), "lookupMethod": "Exact", "track": "a"} for i in range(103)]
    events = [{"b": 1, "t": "AnimateTrack", "d": {"track": "a", "duration": 4, **{p: [[0, 0, 0, 0], [1, 1, 1, 1]]
                                                                              for p in ("position", "scale", "rotation", "localPosition", "localRotation")}}}]
    with pytest.raises(ValueError, match="too many simultaneous Chroma animations"):
        run(chart3(events, env))
    entries, out = run(chart3(events, env[:102]))
    assert anim.max_concurrent(out["events"], entries) == 510


def test_extract_carries_the_animation_at_level_ten():
    chart = chart3([anim3(beat=2, position=[0, 1, 0])])
    out = chroma.extract(chart, sec, 10)
    assert out["environment"] == [dict(method=0, id="Door$", tracks=[0])]
    assert out["animation"]["tracks"] == ["a"] and len(out["animation"]["events"]) == 1
    assert "animation" not in chroma.extract(chart3([]), sec, 10)


def test_level_ten_accepts_colours_up_to_one_hundred():
    events = [{"b": 1, "et": 0, "i": 5, "customData": {"color": [1, 1, 1, 48.9]}}]
    chart = v3(); chart["basicBeatmapEvents"] = events
    chart["colorNotes"][0]["customData"] = {"color": [20, 0, 0]}
    out = chroma.extract(chart, sec, 10)
    assert out["events"][0]["rgba"] == [1.0, 1.0, 1.0, 48.9] and out["notes"][0]["rgba"][0] == 20.0
    with pytest.raises(ValueError):
        chroma.extract(chart, sec, 9)
    events[0]["customData"]["color"] = [1, 1, 1, 100.5]
    with pytest.raises(ValueError):
        chroma.extract(chart, sec, 10)


# --- task 3: sidecar v8 ---------------------------------------------------------------------------------

import hashlib
import struct

import chroma_reference as ref
from chroma_reference import LEVEL_ID


def records10(chart):
    records = chroma.extract(chart, sec, 10)
    if "environment" in records:
        records["environment"] = dict(name="BTSEnvironment", entries=records["environment"])
    return dict(mode=0, difficulty=4, **records)


def test_older_references_keep_their_bytes():
    want = {"": "24170dd79c3c78f6", "_v2": "7731a9cd8b1e2402", "_v3": "95405282fd3865b6", "_v4": "e719a362cdeddbd0",
            "_v5": "6fc918af7cc83fb9", "_v6": "e3b9cc92b97577f0", "_v7": "5b2caa2415120d73"}
    for name, digest in want.items():
        assert hashlib.sha256(getattr(ref, "reference_sidecar" + name)()).hexdigest()[:16] == digest


def test_level_ten_without_animation_writes_the_old_version():
    chart = chart3([], [{"id": "X", "lookupMethod": "Exact", "track": "a", "active": False}])
    assert chroma.encode(LEVEL_ID, [records10(chart)])[:8] == b"BSDACHR3"
    assert chroma.encode(LEVEL_ID, [records10(v3())]) [:8] == b"BSDACHR1"


def test_animation_writes_bsdachr8():
    data = ref.reference_sidecar_v8()
    assert data[:8] == b"BSDACHR8"


def test_colour_above_sixteen_alone_writes_bsdachr8():
    chart = v3(); chart["basicBeatmapEvents"] = [{"b": 1, "et": 0, "i": 1, "customData": {"color": [1, 1, 1, 17]}}]
    assert chroma.encode(LEVEL_ID, [records10(chart)])[:8] == b"BSDACHR8"


def test_v8_animation_block_layout():
    chart = chart3([anim3(beat=2, duration=2, repeat=1, easing="easeOutQuad",
                          position=[[0, 0, 0, 0], [1, 2, 3, 1, "easeInSine"]])])
    data = chroma.encode(LEVEL_ID, [records10(chart)])
    # Chart tail: ... environment block, light table (u8 0), then the animation block.
    block = struct.pack("<H", 1) + bytes([1]) + struct.pack("<H", 0) + struct.pack("<I", 1)
    block += struct.pack("<fHBBfIBH", 1.0, 0, 0, 0, 1.0, 1, chroma.EASINGS["easeOutQuad"], 2)
    block += struct.pack("<f3fB", 0.0, 0, 0, 0, 1) + struct.pack("<f3fB", 1.0, 1, 2, 3, chroma.EASINGS["easeInSine"])
    assert data.endswith(bytes([0]) + block)


def anim_item(**changes):
    item = records10(chart3([anim3(beat=2, duration=2, rotation=[[0, 0, 0, 0], [0, 90, 0, 1]])]))
    event = item["animation"]["events"][0]
    for key, value in changes.items():
        target, field = (item["animation"], key[4:]) if key.startswith("top_") else (event, key)
        target[field] = value
    return item


@pytest.mark.parametrize("changes", [
    dict(track=1), dict(prop=5), dict(easing=0), dict(easing=32), dict(repeat=-1), dict(repeat=1 << 32),
    dict(duration=0.0), dict(duration=3601.0), dict(time=-1.0), dict(time=4000.0), dict(points=[]),
    dict(points=[(0.0, (0, 0, 0, 1), 1)] * 1025), dict(points=[(0.5, (0, 0, 0, 1), 1), (0.2, (0, 0, 0, 1), 1)]),
    dict(points=[(0.0, (0, 0, 0), 1)]), dict(points=[(0.0, (0, 0, 0.5, 0.5), 1)]), dict(points=[(1.5, (0, 0, 0, 1), 1)]),
    dict(points=[(0.0, (0, 0, 0, 1), 0)]), dict(points=[(0.0, (float("nan"), 0, 0, 1), 1)]),
    dict(top_tracks=[]), dict(top_tracks=["t"] * 4097),
])
def test_bad_animation_records_are_refused(changes):
    chroma.encode(LEVEL_ID, [anim_item()])
    with pytest.raises(ValueError):
        chroma.encode(LEVEL_ID, [anim_item(**changes)])


def test_vector_values_are_bounded():
    item = records10(chart3([anim3(position=[0, 0, 0])]))
    chroma.encode(LEVEL_ID, [item])
    item["animation"]["events"][0]["points"] = [(0.0, (2e5, 0, 0), 1)]
    with pytest.raises(ValueError):
        chroma.encode(LEVEL_ID, [item])


def test_unsorted_animation_events_are_refused():
    item = records10(chart3([anim3(beat=1, position=[0, 0, 0]), anim3(beat=2, position=[0, 0, 0])]))
    item["animation"]["events"].reverse()
    with pytest.raises(ValueError):
        chroma.encode(LEVEL_ID, [item])


def test_too_many_events_or_points_are_refused():
    item = records10(chart3([anim3(position=[0, 0, 0])]))
    item["animation"]["events"] = item["animation"]["events"] * 20001
    with pytest.raises(ValueError):
        chroma.encode(LEVEL_ID, [item])
    one = dict(item["animation"]["events"][0], points=[(0.0, (0, 0, 0), 1)] * 1000, instant=False, duration=1.0)
    item["animation"]["events"] = [one] * 201
    with pytest.raises(ValueError):
        chroma.encode(LEVEL_ID, [item])


@pytest.mark.parametrize("tracks", [[], [1], [0] * 9, [-1]])
def test_bad_entry_track_numbers_are_refused(tracks):
    item = records10(chart3([anim3(position=[0, 0, 0])]))
    chroma.encode(LEVEL_ID, [item])
    item["environment"]["entries"][0]["tracks"] = tracks
    with pytest.raises(ValueError):
        chroma.encode(LEVEL_ID, [item])


def test_tracks_and_animation_need_each_other():
    item = records10(chart3([anim3(position=[0, 0, 0])]))
    item.pop("animation")
    with pytest.raises(ValueError):
        chroma.encode(LEVEL_ID, [item])


def test_importer_passes_level_ten():
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parents[1] / "development/scripts/import_v3_additive.py"
    assert "level = chroma if chroma in (2, 3, 4, 5, 6, 7, 8, 9, 10, 11) else 1" in path.read_text(encoding="utf-8")


def test_strip_drops_the_animation_keys():
    chart = chart3([anim3(position="p")], points={"p": [[0, 0, 0, 0]]})
    chart["customData"].update(EMPTY_FAKE, bookmarks=[])
    assert chroma.strip(chart)["customData"] == {"bookmarks": []}
    legacy = chart2([anim2(_position=[0, 0, 0])], points=[])
    assert "_customData" not in chroma.strip(legacy)


def test_plugin_declares_level_ten():
    from pathlib import Path
    code = (Path(__file__).resolve().parents[1] / "src/main.cpp").read_text(encoding="utf-8")
    assert "ORB_CHROMA_V9 ORB_CHROMA_V10\"" in code

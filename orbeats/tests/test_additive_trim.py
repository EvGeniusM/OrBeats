"""Clamp fixes: lighting after the end of the audio, out-of-range Chroma ring values."""
import copy
import importlib.util
from pathlib import Path

import pytest

import additive_trim as trim

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("v3_import_trim", ROOT / "development/scripts/import_v3_additive.py")
imp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(imp)
Tempo = imp.Tempo


# --- Task 1: lighting after the end of the audio ---------------------------------

def test_end_beat_constant():
    assert trim.end_beat(Tempo(120, []), 4.0) == 8.0


def test_end_beat_bpm_change():
    # 4 beats at 120 BPM = 2 s, then 60 BPM: 2 more seconds = 2 beats.
    assert trim.end_beat(Tempo(120, [{"b": 4, "m": 60}]), 4.0) == 6.0


def test_v2_drops_light_keeps_rotation_bpm():
    chart = {"_version": "2.2.0", "_events": [
        {"_time": 9, "_type": 1, "_value": 1},
        {"_time": 9, "_type": 14, "_value": 1},
        {"_time": 9, "_type": 100, "_value": 1, "_floatValue": 120},
        {"_time": 8.0, "_type": 1, "_value": 1},
    ]}
    out, n = trim.trim_chart(chart, 8.0)
    assert n == 1
    assert [(e["_time"], e["_type"]) for e in out["_events"]] == [(9, 14), (9, 100), (8.0, 1)]
    assert len(chart["_events"]) == 4  # input untouched


def test_v3_basic_boost_boxes():
    chart = {"version": "3.3.0",
             "basicBeatmapEvents": [{"b": 9, "et": 1, "i": 1, "f": 1}, {"b": 9, "et": 100, "i": 0, "f": 1},
                                    {"b": 8, "et": 2, "i": 1, "f": 1}],
             "colorBoostBeatmapEvents": [{"b": 9, "o": True}, {"b": 2, "o": False}],
             "lightColorEventBoxGroups": [
                 {"b": 9, "g": 0, "e": [{"f": {}, "e": [{"b": 0}]}]},
                 {"b": 6, "g": 1, "e": [{"f": {}, "w": 50, "e": [{"b": 1}, {"b": 3}]}]},
                 {"b": 7, "g": 2, "e": [{"f": {}, "e": [{"b": 2}]}]},
             ],
             "lightRotationEventBoxGroups": [
                 {"b": 4, "g": 0, "e": [{"f": {}, "l": [{"b": 5}]}, {"f": {}, "l": [{"b": 1}]}]},
             ]}
    out, n = trim.trim_chart(chart, 8.0)
    assert [e["b"] for e in out["basicBeatmapEvents"]] == [9, 8]  # BPM event kept
    assert out["colorBoostBeatmapEvents"] == [{"b": 2, "o": False}]
    assert out["lightColorEventBoxGroups"] == [{"b": 6, "g": 1, "e": [{"f": {}, "w": 50, "e": [{"b": 1}]}]}]
    assert out["lightRotationEventBoxGroups"] == [{"b": 4, "g": 0, "e": [{"f": {}, "l": [{"b": 1}]}]}]
    # basic 1 + boost 1 + group at 9 (1 event) + event 3 at 6 + group at 7 (1 event) + rotation 1
    assert n == 6


def test_v3_fx_refs():
    chart = {"version": "3.3.0",
             "_fxEventsCollection": {"_il": [], "_fl": [{"b": 0, "p": 0, "v": 1}, {"b": 3, "p": 0, "v": 0}]},
             "vfxEventBoxGroups": [
                 {"b": 6, "g": 0, "t": 1, "e": [{"f": {}, "l": [0, 1]}]},
                 {"b": 10, "g": 0, "t": 1, "e": [{"f": {}, "l": [0]}]},
             ]}
    out, n = trim.trim_chart(chart, 8.0)
    assert out["vfxEventBoxGroups"] == [{"b": 6, "g": 0, "t": 1, "e": [{"f": {}, "l": [0]}]}]
    assert out["_fxEventsCollection"] == chart["_fxEventsCollection"]  # table rows untouched
    assert n == 2


def test_v4_lightshow():
    light = {"version": "4.0.0",
             "basicEvents": [{"b": 9, "i": 0}, {"b": 8, "i": 0}],
             "colorBoostEvents": [{"b": 9, "i": 0}],
             "basicEventsData": [{"t": 1, "i": 1, "f": 1}], "colorBoostEventsData": [{"b": 1}],
             "waypoints": [{"b": 9, "i": 0, "r": 0}],
             "eventBoxGroups": [
                 {"b": 7, "g": 0, "t": 1, "e": [{"f": 0, "e": 0, "l": [{"b": 0, "i": 0}, {"b": 2, "i": 0}]}]},
                 {"b": 9, "g": 0, "t": 1, "e": [{"f": 0, "e": 0, "l": [{"b": 0, "i": 0}]}]},
             ],
             "lightColorEvents": [{"p": 0}]}
    out, n = trim.trim_lightshow(light, 8.0)
    assert out["basicEvents"] == [{"b": 8, "i": 0}]
    assert out["colorBoostEvents"] == []
    assert out["waypoints"] == light["waypoints"]
    assert out["eventBoxGroups"] == [{"b": 7, "g": 0, "t": 1, "e": [{"f": 0, "e": 0, "l": [{"b": 0, "i": 0}]}]}]
    assert out["lightColorEvents"] == light["lightColorEvents"]
    assert n == 4


def test_untouched_is_same_object():
    chart = {"version": "3.3.0", "basicBeatmapEvents": [{"b": 8, "et": 1}],
             "lightColorEventBoxGroups": [{"b": 6, "e": [{"e": [{"b": 2}]}]}]}
    assert trim.trim_chart(chart, 8.0) == (chart, 0) and trim.trim_chart(chart, 8.0)[0] is chart
    light = {"version": "4.0.0", "basicEvents": [{"b": 1, "i": 0}]}
    assert trim.trim_lightshow(light, 8.0)[0] is light


# --- Task 2: ring values ----------------------------------------------------------

def v3_rings(*events):
    return {"version": "3.3.0", "basicBeatmapEvents": list(events)}


def ring(b, et=8, **custom):
    e = {"b": b, "et": et, "i": 0, "f": 1}
    if custom:
        e["customData"] = custom
    return e


T120 = Tempo(120, [])


def test_speed_clamped_sign():
    out, counts = trim.ring_fixes(v3_rings(ring(1, speed=-1e9), ring(2, et=9, speed=2e5)), T120, 4.0)
    assert [e["customData"]["speed"] for e in out["basicBeatmapEvents"]] == [-100000.0, 100000.0]
    assert counts["speed"] == 2
    v2 = {"_version": "2.2.0", "_events": [{"_time": 1, "_type": 8, "_value": 0,
                                             "_customData": {"_preciseSpeed": 1e9, "_speed": -1e7}}]}
    out, counts = trim.ring_fixes(v2, T120, 4.0)
    assert out["_events"][0]["_customData"] == {"_preciseSpeed": 100000.0, "_speed": -100000.0}
    assert counts["speed"] >= 1


def test_speed_type12_untouched():
    chart = v3_rings(ring(1, et=12, speed=1e9))
    out, counts = trim.ring_fixes(chart, T120, 4.0)
    assert out is chart and counts == {"speed": 0, "split": 0}


def test_direction_minus1_and_2_to_0():
    out, counts = trim.ring_fixes(v3_rings(ring(1, direction=-1), ring(2, direction=2), ring(3, direction=1)), T120, 4.0)
    assert [e["customData"]["direction"] for e in out["basicBeatmapEvents"]] == [0, 0, 1]
    assert counts == {"speed": 0, "split": 0}


def test_direction_float_untouched():
    chart = v3_rings(ring(1, direction=1.5), ring(2, direction=True))
    assert trim.ring_fixes(chart, T120, 4.0)[0] is chart


def test_reset_drops_rotation():
    v2 = {"_version": "2.2.0", "_events": [{"_time": 1, "_type": 8, "_value": 0,
                                             "_customData": {"_reset": True, "_rotation": 36000, "_speed": 2}}]}
    out, counts = trim.ring_fixes(v2, T120, 4.0)
    assert out["_events"] == [{"_time": 1, "_type": 8, "_value": 0, "_customData": {"_reset": True, "_speed": 2}}]
    assert counts["split"] == 0


def test_split_36000_into_10():
    out, counts = trim.ring_fixes(v3_rings(ring(2, rotation=36000, speed=0.5, step=5, nameFilter="BigTrackLaneRings")), T120, 4.0)
    events = out["basicBeatmapEvents"]
    assert len(events) == 10 and counts["split"] == 10
    assert sum(e["customData"]["rotation"] for e in events) == 36000
    assert [e["b"] for e in events] == pytest.approx([2 + k * 0.1 for k in range(10)])
    for e in events:
        assert {k: v for k, v in e["customData"].items() if k != "rotation"} == {"speed": 0.5, "step": 5, "nameFilter": "BigTrackLaneRings"}
        assert (e["et"], e["i"], e["f"]) == (8, 0, 1)


def test_split_4897():
    out, counts = trim.ring_fixes(v3_rings(ring(2, rotation=4897)), T120, 4.0)
    assert [e["customData"]["rotation"] for e in out["basicBeatmapEvents"]] == [3600, 1297]
    assert counts["split"] == 2


def test_split_negative():
    out, _ = trim.ring_fixes(v3_rings(ring(2, rotation=-7300)), T120, 4.0)
    assert [e["customData"]["rotation"] for e in out["basicBeatmapEvents"]] == [-3600, -3600, -100]


def test_split_sorted_v2():
    v2 = {"_version": "2.2.0", "_events": [
        {"_time": 1, "_type": 8, "_value": 0, "_customData": {"_rotation": 7200}},
        {"_time": 1.05, "_type": 1, "_value": 1},
        {"_time": 3, "_type": 8, "_value": 0},
    ]}
    out, counts = trim.ring_fixes(v2, T120, 4.0)
    assert [(e["_time"], e["_type"]) for e in out["_events"]] == [(1, 8), (1.05, 1), (pytest.approx(1.1), 8), (3, 8)]
    assert counts["split"] == 2


def test_split_refused_next_event():
    chart = v3_rings(ring(25, rotation=36000), ring(25.6, et=8))  # 12.50 s, next at 12.80 s
    with pytest.raises(ValueError) as exc:
        trim.ring_fixes(chart, T120, 20.0)
    assert str(exc.value) == ("Chroma ring rotation 36000° at 12.50 s needs 10 steps 50 ms apart, but the next ring event "
                              "is at 12.80 s (OrBeats supports up to 3600° per ring event and splits larger turns)")


def test_split_refused_same_beat():
    chart = v3_rings(ring(2, rotation=7200), ring(2, rotation=7200))
    with pytest.raises(ValueError, match="next ring event is at 1.00 s"):
        trim.ring_fixes(chart, T120, 4.0)


def test_split_refused_audio_end():
    chart = v3_rings(ring(7.9, rotation=7200))  # 3.95 s + 0.05 > 3.99 s
    with pytest.raises(ValueError) as exc:
        trim.ring_fixes(chart, T120, 3.99)
    assert str(exc.value) == ("Chroma ring rotation 7200° at 3.95 s needs 2 steps 50 ms apart, but the audio ends at "
                              "3.99 s (OrBeats supports up to 3600° per ring event and splits larger turns)")


def test_untouched_same_object():
    chart = v3_rings(ring(1, rotation=3600, speed=100000, direction=1), ring(2, et=1))
    out, counts = trim.ring_fixes(chart, T120, 4.0)
    assert out is chart and counts == {"speed": 0, "split": 0}
    original = copy.deepcopy(chart)
    trim.ring_fixes(v3_rings(*chart["basicBeatmapEvents"], ring(3, speed=1e9)), T120, 4.0)
    assert chart == original


# --- Task 3: through the real importer (fixture audio 4 s, 120 BPM -> end at beat 8) ---

import json  # noqa: E402

from test_additive_chroma_import import ffmpeg, make_source, v3_chart  # noqa: E402


def run_import(tmp_path, chart, chroma=11, name="out"):
    source = make_source(tmp_path / name, {"Expert": chart})
    out = tmp_path / name / "normalized"
    return imp.import_song(source, out, ffmpeg=ffmpeg(), chroma=chroma), out


def output_chart(out):
    info = json.loads((out / "Info.dat").read_text())
    name = info["_difficultyBeatmapSets"][0]["_difficultyBeatmaps"][0]["_beatmapFilename"]
    return json.loads((out / name).read_text())


DROP_LINE = "Dropped 1 lighting/FX events after the end of the audio (never shown in game)"


def test_import_drops_light_after_end(tmp_path):
    chart = v3_chart()
    chart["basicBeatmapEvents"].append({"b": 9, "et": 2, "i": 1, "f": 1})
    report, out = run_import(tmp_path, chart)
    assert all(e["b"] <= 8 for e in output_chart(out)["basicBeatmapEvents"])
    assert DROP_LINE in report["ignored_metadata"]


def test_import_chroma_of_dropped_event_absent(tmp_path):
    chart = v3_chart()
    chart["basicBeatmapEvents"].append({"b": 9, "et": 2, "i": 1, "f": 1, "customData": {"color": [0, 0, 1]}})
    report, _ = run_import(tmp_path, chart)
    (records,) = report["chroma_charts"]
    assert all(e["type"] != 2 for e in records["events"])


def test_import_no_chroma_trims(tmp_path):
    chart = v3_chart()
    for entry in chart["colorNotes"] + chart["obstacles"] + chart["basicBeatmapEvents"]:
        entry.pop("customData", None)
    chart["basicBeatmapEvents"].append({"b": 9, "et": 2, "i": 1, "f": 1})
    report, out = run_import(tmp_path, chart, chroma=False)
    assert all(e["b"] <= 8 for e in output_chart(out)["basicBeatmapEvents"])
    assert DROP_LINE in report["ignored_metadata"]


def test_import_split_sidecar(tmp_path):
    chart = v3_chart()
    chart["basicBeatmapEvents"].append({"b": 2, "et": 8, "i": 0, "f": 1, "customData": {"rotation": 7200, "speed": 1e9}})
    report, out = run_import(tmp_path, chart)
    assert len([e for e in output_chart(out)["basicBeatmapEvents"] if e["et"] == 8]) == 2
    rings = [e for e in report["chroma_charts"][0]["events"] if e["type"] == 8]
    assert [e["rotation"] for e in rings] == [3600.0, 3600.0]
    assert rings[0]["speed"] == 100000.0
    assert "Ring rotation above 3600° split into 2 events 50 ms apart (same final angle)" in report["ignored_metadata"]
    assert "Ring speed above 100000 clamped (already instant)" in report["ignored_metadata"]


def test_import_split_refusal_text(tmp_path):
    chart = v3_chart()
    chart["basicBeatmapEvents"] += [{"b": 2, "et": 8, "i": 0, "f": 1, "customData": {"rotation": 36000}},
                                    {"b": 2.5, "et": 8, "i": 0, "f": 1}]
    with pytest.raises(ValueError) as exc:
        run_import(tmp_path, chart)
    assert str(exc.value) == ("Expert (Expert.dat): Chroma ring rotation 36000° at 1.00 s needs 10 steps 50 ms "
                              "apart, but the next ring event is at 1.25 s (OrBeats supports up to 3600° per ring event "
                              "and splits larger turns)")


def test_import_untouched_byte_identical(tmp_path, monkeypatch):
    chart = v3_chart()
    report, out = run_import(tmp_path, chart, name="a")
    import additive_trim
    monkeypatch.setattr(additive_trim, "trim_chart", lambda c, m: (c, 0))
    monkeypatch.setattr(additive_trim, "ring_fixes", lambda c, t, s: (c, {"speed": 0, "split": 0}))
    report2, out2 = run_import(tmp_path, chart, name="b")
    assert sorted(p.name for p in out.iterdir()) == sorted(p.name for p in out2.iterdir())
    for p in out.iterdir():
        if p.name != "import-report.json":
            assert p.read_bytes() == (out2 / p.name).read_bytes(), p.name
    assert report["chroma_charts"] == report2["chroma_charts"]
    assert report["ignored_metadata"] == report2["ignored_metadata"]


# --- Task 4: box spread `w` past the end of the audio is accepted ---------------

import additive_lighting  # noqa: E402
import additive_v3_native  # noqa: E402
import additive_v4_native  # noqa: E402

SPREADS = [(18.0, True), (-1, False), (1e6, False)]


@pytest.mark.parametrize("w,ok", SPREADS)
def test_v3_box_spread(w, ok):
    data = {"lightColorEventBoxGroups": [{"b": 0, "g": 0, "e": [{"f": {}, "w": w, "e": [{"b": 1}]}]}]}
    if ok:
        additive_lighting.validate_boxes(data, 8.0)
    else:
        with pytest.raises(ValueError):
            additive_lighting.validate_boxes(data, 8.0)


@pytest.mark.parametrize("w,ok", SPREADS)
def test_v4_box_spread(w, ok):
    light = {"version": "4.0.0", "indexFilters": [{}], "lightColorEventBoxes": [{"w": w}], "lightColorEvents": [{}],
             "eventBoxGroups": [{"b": 1, "g": 0, "t": 1, "e": [{"f": 0, "e": 0, "l": [{"b": 0, "i": 0}]}]}]}
    if ok:
        additive_v4_native.lighting(light, 8.0)
    else:
        with pytest.raises(ValueError):
            additive_v4_native.lighting(light, 8.0)


@pytest.mark.parametrize("w,ok", SPREADS)
def test_v3_fx_box_spread(w, ok):
    audio = additive_v3_native.audio_from_tempo(Tempo(120, []), 44100 * 4)
    data = {"version": "3.3.0", "colorNotes": [{"b": 1, "x": 1, "y": 0, "c": 0, "d": 1, "a": 0}],
            "_fxEventsCollection": {"_il": [], "_fl": [{"b": 0, "p": 0, "v": 1, "i": 0}]},
            "vfxEventBoxGroups": [{"b": 1, "g": 0, "t": 1, "e": [{"f": {}, "w": w, "l": [0]}]}]}
    if ok:
        additive_v3_native.validate_preserved(data, audio, 12)
    else:
        with pytest.raises(ValueError):
            additive_v3_native.validate_preserved(data, audio, 12)


# --- Review fixes -------------------------------------------------------------------

def test_v4_source_light_after_end_installs(tmp_path):
    import test_additive_v4_import as v4t
    root, info = v4t.source(tmp_path)
    light = {"version": "4.0.0", "basicEvents": [{"b": 1, "i": 0}, {"b": 5, "i": 0}],
             "basicEventsData": [{"t": 1, "i": 1, "f": 1}]}
    (root / "Lightshow.dat").write_text(json.dumps(light))
    norm = tmp_path / "norm"
    v4t.v4.normalize(root, norm, v4t.prepare.local_file)
    report = imp.import_song(norm, tmp_path / "out", ffmpeg=ffmpeg())
    assert DROP_LINE in report["ignored_metadata"]
    shows = list((tmp_path / "out").glob("*.lightshow.dat"))
    assert shows and all(e["b"] <= 2 for p in shows for e in json.loads(p.read_text())["basicEvents"])


def test_split_spacing_follows_bpm_change():
    # 60 BPM, then 600 BPM from beat 1: the parts stay 50 ms apart in seconds.
    tempo = Tempo(60, [{"b": 1, "m": 600}])
    out, _ = trim.ring_fixes(v3_rings(ring(0.98, rotation=36000)), tempo, 30.0)
    times = [tempo.time(e["b"]) for e in out["basicBeatmapEvents"]]
    assert [round(b - a, 6) for a, b in zip(times, times[1:])] == [0.05] * 9


def test_split_refused_when_bpm_drop_reaches_next_event():
    # 120 BPM, 30 BPM from beat 10: 36000 at 9.9 needs until 4.95 + 0.45 s; next ring at 10.3 is at 5.6 s -> fits.
    # Next ring at 10.1 (5.2 s) is inside the window -> refused.
    tempo = Tempo(120, [{"b": 10, "m": 30}])
    with pytest.raises(ValueError, match="next ring event is at 5.20 s"):
        trim.ring_fixes(v3_rings(ring(9.9, rotation=36000), ring(10.1)), tempo, 30.0)
    out, _ = trim.ring_fixes(v3_rings(ring(9.9, rotation=36000), ring(10.3)), tempo, 30.0)
    events = out["basicBeatmapEvents"]
    assert events[-1]["b"] == 10.3 and "customData" not in events[-1]
    assert all(tempo.time(e["b"]) < tempo.time(10.3) for e in events[:-1])

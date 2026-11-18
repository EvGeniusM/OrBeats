"""Cheap fixes after the popular-maps survey: editor leftovers, V3 preciseSpeed, Info typos (host only)."""
import copy
import importlib.util
import json
from pathlib import Path

import pytest

import additive_v3_native as v3native
from test_additive_chroma_import import ffmpeg, make_source

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("v3_import_leftovers", ROOT / "development/scripts/import_v3_additive.py")
imp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(imp)

PRECISE_NOTE = "V3 preciseSpeed ignored (Chroma reads it only in V2 maps)"


def v3(events=(), custom=None, **extra):
    chart = {"version": "3.3.0", "colorNotes": [{"b": 1, "x": 1, "y": 0, "c": 0, "d": 1, "a": 0}],
             "basicBeatmapEvents": list(events)}
    if custom is not None:
        chart["customData"] = custom
    chart.update(extra)
    return chart


def ev3(beat, kind, value, **custom):
    return {"b": beat, "et": kind, "i": value, **({"customData": custom} if custom else {})}


def run(tmp_path, chart, chroma=11, **kw):
    source = make_source(tmp_path, {"Expert": chart}, **kw)
    out = tmp_path / "normalized"
    report = imp.import_song(source, out, ffmpeg=ffmpeg(), chroma=chroma)
    return report, imp.prepare.load_song(out)["maps"]


# --- task 1: V2 spelling of the editor cursor/bookmarks in a V3 chart ----------------------------------------

def test_v2_time_in_a_v3_chart_installs_with_chroma(tmp_path):
    report, maps = run(tmp_path, v3(custom={"_time": 12.5}))
    assert report["note_counts"] == {"Expert": 1}
    assert "_time" not in json.dumps(maps)


def test_v2_time_next_to_v3_time_keeps_v3_spelling():
    chart = v3(custom={"_time": 3, "time": 7})
    imp.noop_custom(chart, {})
    assert chart["customData"] == {"time": 7}


def test_v2_bookmarks_translate_to_v3_fields():
    chart = v3(custom={"_bookmarks": [{"_time": 4, "_name": "Drop", "_color": [1, 0, 0, 1]}]})
    imp.noop_custom(chart, {})
    assert chart["customData"] == {"bookmarks": [{"b": 4, "n": "Drop", "c": [1, 0, 0, 1]}]}


def test_v2_and_v3_bookmarks_keep_v3_spelling():
    chart = v3(custom={"_bookmarks": [{"_time": 4, "_name": "A"}], "bookmarks": [{"b": 5, "n": "B"}]})
    imp.noop_custom(chart, {})
    assert chart["customData"] == {"bookmarks": [{"b": 5, "n": "B"}]}


@pytest.mark.parametrize("custom", [{"_bookmarks": 3}, {"_bookmarks": [{"_time": 1, "_position": 2}]},
                                    {"_time": "x"}, {"_time": float("nan")}, {"_time": "x", "time": 3}])
def test_malformed_v2_editor_metadata_is_refused(custom):
    with pytest.raises(ValueError):
        imp.noop_custom(v3(custom=custom), {})


# --- task 2: editor leftovers in V3 charts ---------------------------------------------------------------

@pytest.mark.parametrize("custom", [{"t": 0}, {"t": 12.75}, {"MappingAssistantStore": {"1": {"a": 2}}},
                                    {"": {"time": 3}}, {"t": 1, "MappingAssistantStore": {}, "": {}}])
def test_editor_leftovers_are_dropped(custom):
    chart = v3(custom=dict(custom, time=4))
    imp.noop_custom(chart, {})
    assert chart["customData"] == {"time": 4}


@pytest.mark.parametrize("custom", [{"t": True}, {"t": "0"}, {"t": float("inf")}, {"MappingAssistantStore": []},
                                    {"": 3}, {"": "x"}])
def test_editor_leftovers_of_the_wrong_type_are_refused(custom):
    with pytest.raises(ValueError, match="invalid editor metadata: "):
        imp.noop_custom(v3(custom=custom), {})


@pytest.mark.parametrize("key", ["tt", "MappingAssistant", "T"])
def test_neighbours_of_editor_leftovers_stay_refused(tmp_path, key):
    with pytest.raises(ValueError, match=key):
        run(tmp_path, v3(custom={key: 0}))


@pytest.mark.parametrize("key", ["_beatmapColorSchemeIdx", "_environmentNameIdx"])
@pytest.mark.parametrize("value", [0, 3])
def test_chart_level_info_indices_are_dropped(key, value):
    chart = v3(**{key: value})
    imp.noop_custom(chart, {})
    assert key not in chart


@pytest.mark.parametrize("value", [-1, True, 1.0, "0", None])
def test_chart_level_info_index_of_the_wrong_type_is_refused(value):
    with pytest.raises(ValueError, match="invalid editor metadata: _beatmapColorSchemeIdx"):
        imp.noop_custom(v3(_beatmapColorSchemeIdx=value), {})


def test_chart_level_info_index_passes_the_native_v3_path(tmp_path):
    # Native path: a burst slider forces additive_v3_native.convert.
    chart = v3(_beatmapColorSchemeIdx=0, _environmentNameIdx=0,
               burstSliders=[{"b": 2, "x": 1, "y": 0, "c": 0, "d": 1, "tb": 2.5, "tx": 1, "ty": 2, "sc": 3, "s": 1}])
    plain = copy.deepcopy(chart)
    del plain["_beatmapColorSchemeIdx"], plain["_environmentNameIdx"]
    audio_data = v3native.audio_from_tempo(imp.Tempo(120, []), 88200)
    assert v3native.convert(imp.noop_custom(chart, {}), audio_data, 12) == v3native.convert(plain, audio_data, 12)
    report, _ = run(tmp_path, v3(_beatmapColorSchemeIdx=0, burstSliders=plain["burstSliders"]))
    assert set(report["note_counts"]) == {"Expert"}  # chain links count as notes


def test_editor_leftovers_install_with_chroma(tmp_path):
    chart = v3(custom={"t": 3, "MappingAssistantStore": {"x": 1}, "": {"time": 1}, "_time": 2},
               _beatmapColorSchemeIdx=0, _environmentNameIdx=0)
    report, maps = run(tmp_path, chart)
    assert report["note_counts"] == {"Expert": 1}
    assert report.get("ignored_metadata", []) == []
    assert "MappingAssistantStore" not in json.dumps(maps)


# --- task 3: V3 event custom data ------------------------------------------------------------------------

def test_v3_precise_speed_is_ignored_with_one_note(tmp_path):
    events = [ev3(1, 12, 3, preciseSpeed=1.5), ev3(2, 13, 2, preciseSpeed=0.25, color=[1, 0, 0]), ev3(3, 1, 1)]
    report, _ = run(tmp_path, v3(events))
    assert report["ignored_metadata"].count(PRECISE_NOTE) == 1
    plain, _ = run(tmp_path / "b", v3([ev3(1, 12, 3), ev3(2, 13, 2, color=[1, 0, 0]), ev3(3, 1, 1)]))
    assert report["chroma_charts"] == plain["chroma_charts"]


def test_v3_event_empty_key_and_emptied_custom_data_are_removed():
    chart = v3([ev3(1, 8, 0, **{"": 1}), ev3(2, 12, 3, preciseSpeed=2), ev3(3, 1, 1, **{"": 0, "color": [1, 0, 0]})])
    notes = []
    imp.noop_custom(chart, {}, notes)
    assert chart["basicBeatmapEvents"] == [ev3(1, 8, 0), ev3(2, 12, 3), ev3(3, 1, 1, color=[1, 0, 0])]
    assert notes == [PRECISE_NOTE]


def test_v3_event_empty_key_alone_is_silent():
    notes = []
    imp.noop_custom(v3([ev3(1, 9, 0, **{"": 2.5})]), {}, notes)
    assert notes == []


@pytest.mark.parametrize("custom", [{"preciseSpeed": "x"}, {"preciseSpeed": True}, {"preciseSpeed": float("nan")},
                                    {"": "x"}, {"": [1]}])
def test_v3_event_leftovers_of_the_wrong_type_are_refused(custom):
    with pytest.raises(ValueError, match="invalid"):
        imp.noop_custom(v3([ev3(1, 12, 1, **custom)]), {})


def test_v2_precise_speed_is_untouched():
    chart = {"_version": "2.2.0", "_notes": [], "_events": [{"_time": 1, "_type": 12, "_value": 1,
                                                             "_customData": {"_preciseSpeed": 3}}]}
    notes = []
    imp.noop_custom(chart, {}, notes)
    assert chart["_events"][0]["_customData"] == {"_preciseSpeed": 3}
    assert notes == []


# --- task 4: Info leftovers --------------------------------------------------------------------------------

@pytest.mark.parametrize("custom", [{"suggestions": ["Chroma"], "_suggestions": ["Chroma"]},
                                    {"requirements": [], "_requirements": []}, {"suggestions": []},
                                    {"requirements": ["Chroma"], "_requirements": ["Chroma"]}])
def test_unprefixed_requirement_lists_equal_to_the_real_ones_are_accepted(custom):
    imp.cosmetic_only(custom, set(), chroma_ok=True)


@pytest.mark.parametrize("custom", [{"suggestions": ["Noodle Extensions"], "_suggestions": ["Chroma"]},
                                    {"suggestions": ["Chroma"]}, {"requirements": "Chroma"},
                                    {"requirements": [1], "_requirements": [1]}])
def test_unprefixed_requirement_lists_that_differ_are_refused(custom):
    with pytest.raises(ValueError, match="requirements|suggestions"):
        imp.cosmetic_only(custom, set(), chroma_ok=True)


def test_color_typo_is_accepted_and_checked():
    imp.cosmetic_only({"_colorRught": {"r": 0.196, "g": 0.588, "b": 0.588}}, set())
    for bad in ("red", {"r": 1, "g": 0}, {"r": 2, "g": 0, "b": 0}, {"r": 1, "g": 0, "b": 0, "x": 1}):
        with pytest.raises(ValueError):
            imp.cosmetic_only({"_colorRught": bad}, set())


def test_info_editor_settings(tmp_path):
    source = make_source(tmp_path, {"Expert": v3()})
    info = json.loads((source / "Info.dat").read_text())
    info["_customData"] = {"_editorSettings": {"modSettings": {"x": 1}}}
    (source / "Info.dat").write_text(json.dumps(info))
    imp.import_song(source, tmp_path / "out", ffmpeg=ffmpeg(), chroma=11)
    info["_customData"] = {"_editorSettings": 1}
    (source / "Info.dat").write_text(json.dumps(info))
    with pytest.raises(ValueError, match="_editorSettings"):
        imp.import_song(source, tmp_path / "out2", ffmpeg=ffmpeg(), chroma=11)

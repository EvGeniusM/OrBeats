"""Chroma stage 5d: inert `spin`/`rawEnvironment` (host only), then level 9 (bombs, spawn effect, `_propID`)."""
import copy
import importlib.util
import json
from pathlib import Path

import pytest

import additive_chroma as chroma
import additive_v3_native as v3native
from chroma_reference import LEVEL_ID
from test_additive_chroma_import import ffmpeg, make_source

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("v3_import_chroma9", ROOT / "development/scripts/import_v3_additive.py")
imp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(imp)


def sec(beat):
    return beat * 0.5


def v3(events=(), **extra):
    chart = {"version": "3.3.0", "colorNotes": [{"b": 1, "x": 1, "y": 0, "c": 0, "d": 1, "a": 0}],
             "basicBeatmapEvents": list(events)}
    chart.update(extra)
    return chart


def ev3(beat, kind, value, **custom):
    return {"b": beat, "et": kind, "i": value, **({"customData": custom} if custom else {})}


def ev2(beat, kind, value, **custom):
    return {"_time": beat, "_type": kind, "_value": value, **({"_customData": custom} if custom else {})}


# --- step 1: spin -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("level", range(1, 9))
def test_spin_on_an_event_is_inert_at_every_level(level):
    assert chroma.unsupported_keys(v3([ev3(1, 1, 1, spin=2.5)]), level) == []
    assert chroma.unsupported_keys({"_version": "2.2.0", "_events": [ev2(1, 1, 1, spin=1)]}, level) == []


@pytest.mark.parametrize("key", ["spin2", "_spin", "Spin"])
def test_neighbours_of_spin_stay_refused(key):
    assert chroma.unsupported_keys(v3([ev3(1, 1, 1, **{key: 1})]), 8) == ["event." + key]


def test_spin_is_not_allowed_on_notes():
    chart = v3()
    chart["colorNotes"][0]["customData"] = {"spin": 1}
    assert chroma.unsupported_keys(chart, 8) == ["note.spin"]


def test_spin_does_not_change_the_sidecar():
    with_spin = v3([ev3(1, 1, 1, color=[1, 0, 0], spin=3), ev3(2, 2, 1, spin=1)])
    without = v3([ev3(1, 1, 1, color=[1, 0, 0]), ev3(2, 2, 1)])
    for level in (1, 2, 8):
        a = chroma.extract(with_spin, sec, level)
        b = chroma.extract(without, sec, level)
        assert a == b
        charts = [dict(mode=0, difficulty=4, **a)]
        assert chroma.encode(LEVEL_ID, charts) == chroma.encode(LEVEL_ID, [dict(mode=0, difficulty=4, **b)])


# --- step 1: rawEnvironment ---------------------------------------------------------------------------------

RAW = [{"id": "x", "customData": {"track": "a"}}, 3, "y"]


def test_raw_environment_is_dropped_by_the_native_v3_path():
    audio_data = v3native.audio_from_tempo(imp.Tempo(120, []), 88200)
    plain = v3()
    for raw in ([], {"a": 1}, RAW, None):
        out = v3native.convert(dict(copy.deepcopy(plain), rawEnvironment=raw), audio_data, 12)
        assert out == v3native.convert(copy.deepcopy(plain), audio_data, 12)
        assert "rawEnvironment" not in json.dumps(out)


def test_raw_environment_is_not_a_chroma_key():
    assert chroma.unsupported_keys(v3(rawEnvironment=RAW), 8) == []
    assert chroma.unsupported_keys(v3(customData={"rawEnvironment": []}), 8) == ["chart.rawEnvironment"]


def test_import_drops_raw_environment(tmp_path):
    source = make_source(tmp_path, {"Expert": v3(rawEnvironment=RAW)})
    out = tmp_path / "normalized"
    imp.import_song(source, out, ffmpeg=ffmpeg(), chroma=8)
    assert "rawEnvironment" not in json.dumps(imp.prepare.load_song(out)["maps"])
    assert json.loads((source / "Expert.dat").read_text())["rawEnvironment"] == RAW  # source untouched


def test_import_still_refuses_other_unknown_top_level_fields(tmp_path):
    source = make_source(tmp_path, {"Expert": v3(rawEnvironments=[])})
    with pytest.raises(ValueError, match="rawEnvironments"):
        imp.import_song(source, tmp_path / "normalized", ffmpeg=ffmpeg(), chroma=8)

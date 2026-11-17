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


# --- step 2: level 9 (BSDACHR7) -----------------------------------------------------------------------------

import struct  # noqa: E402

from chroma_reference import reference_sidecar_v7  # noqa: E402


def v2(notes=(), events=()):
    return {"_version": "2.2.0", "_notes": list(notes), "_events": list(events)}


def n2(beat, kind, x=1, y=0, **custom):
    return {"_time": beat, "_lineIndex": x, "_lineLayer": y, "_type": kind, "_cutDirection": 1,
            **({"_customData": custom} if custom else {})}


def bomb3(beat, x=1, y=0, **custom):
    return {"b": beat, "x": x, "y": y, **({"customData": custom} if custom else {})}


def test_bomb_colour_and_spawn_effect_need_level_nine():
    v3_chart = v3(bombNotes=[bomb3(1, color=[1, 0, 0])])
    v3_chart["colorNotes"][0]["customData"] = {"spawnEffect": False}
    legacy = v2([n2(1, 3, _color=[0, 1, 0]), n2(2, 0, _disableSpawnEffect=True)])
    assert chroma.unsupported_keys(v3_chart, 8) == ["bomb.color", "note.spawnEffect"]
    assert chroma.unsupported_keys(legacy, 8) == ["bomb._color", "note._disableSpawnEffect"]
    assert chroma.unsupported_keys(v3_chart, 9) == []
    assert chroma.unsupported_keys(legacy, 9) == []
    assert chroma.unsupported_keys(v3(bombNotes=[bomb3(1, spawnEffect=True)]), 9) == []
    # V3 keys on V2 objects and vice versa stay refused; arcs and chains take no spawn key.
    assert chroma.unsupported_keys(v2([n2(1, 3, spawnEffect=True)]), 9) == ["bomb.spawnEffect"]
    assert chroma.unsupported_keys(v3(bombNotes=[bomb3(1, _disableSpawnEffect=True)]), 9) == ["bomb._disableSpawnEffect"]
    arc = v3(sliders=[{"b": 1, "c": 0, "x": 1, "y": 0, "customData": {"spawnEffect": True}}])
    assert chroma.unsupported_keys(arc, 9) == ["arc.spawnEffect"]


def test_bomb_records_and_spawn_flags():
    chart = v3(bombNotes=[bomb3(2, 3, 1, color=[1, 0, 0]), bomb3(3, spawnEffect=True), bomb3(4)])
    chart["colorNotes"][0]["customData"] = {"spawnEffect": False, "color": [0, 0, 1]}
    notes = chroma.extract(chart, sec, 9)["notes"]
    assert notes == [
        dict(time=0.5, x=1, y=0, color_type=0, kind=0, rgba=[0.0, 0.0, 1.0, 1.0], flags=2),
        dict(time=1.0, x=3, y=1, color_type=255, kind=3, rgba=[1.0, 0.0, 0.0, 1.0]),
        dict(time=1.5, x=1, y=0, color_type=255, kind=3, flags=6),
    ]
    assert chroma.extract(v2([n2(1, 3, 2, 2, _color=[0, 1, 0]), n2(2, 1, _disableSpawnEffect=True),
                              n2(3, 0, _disableSpawnEffect=False)]), sec, 9)["notes"] == [
        dict(time=0.5, x=2, y=2, color_type=255, kind=3, rgba=[0.0, 1.0, 0.0, 1.0]),
        dict(time=1.0, x=1, y=0, color_type=1, kind=0, flags=2),
        dict(time=1.5, x=1, y=0, color_type=0, kind=0, flags=6),
    ]


@pytest.mark.parametrize("value", [1, 0, "true", None, [True]])
def test_spawn_effect_must_be_a_boolean(value):
    chart = v3()
    chart["colorNotes"][0]["customData"] = {"spawnEffect": value}
    with pytest.raises(ValueError, match="spawn"):
        chroma.extract(chart, sec, 9)


def test_prop_id_needs_level_nine_and_v2():
    legacy = v2(events=[ev2(1, 1, 1, _propID=2)])
    assert chroma.unsupported_keys(legacy, 8) == ["event._propID"]
    assert chroma.unsupported_keys(legacy, 9) == []
    assert chroma.unsupported_keys(v3([ev3(1, 1, 1, propID=2)]), 9) == ["event.propID"]


def test_prop_id_records():
    legacy = v2([n2(0, 0)], events=[ev2(1, 1, 1, _propID=2), ev2(2, 1, 5, _propID=[0, 3, 3], _lightID=[4]),
                                    ev2(3, 1, 1), ev2(3, 2, 1, _propID=1)])
    events = chroma.extract(legacy, sec, 9)["events"]
    assert [(e["type"], e["index"], e.get("prop_ids"), e["lights"], e["flags"] & chroma.FLAG_PROP_ID) for e in events] == [
        (1, 1, [2], [], chroma.FLAG_PROP_ID),
        (1, 2, [0, 3], [], chroma.FLAG_PROP_ID),   # propID wins over lightID (Chroma); duplicates dropped
        (1, 3, None, [], 0),                       # every event of the type keeps a record (pairing)
        (2, 1, [1], [], chroma.FLAG_PROP_ID),
    ]


@pytest.mark.parametrize("value", [-1, "1", 1.0, True, [1, -2], [65536], list(range(chroma.MAX_LIGHTS + 1)), None, {}])
def test_bad_prop_ids_are_refused(value):
    with pytest.raises(ValueError, match="propID"):
        chroma.extract(v2(events=[ev2(1, 1, 1, _propID=value)]), sec, 9)


def test_prop_id_on_other_event_types_is_inert():
    events = chroma.extract(v2(events=[ev2(1, 8, 0, _propID=1)]), sec, 9)["events"]
    assert events == []


def test_level_eight_maps_keep_their_bytes():
    chart = v3([ev3(1, 1, 1, color=[1, 0, 0])])
    chart["colorNotes"][0]["customData"] = {"color": [0, 1, 0]}
    for level in (8, 9):
        records = chroma.extract(chart, sec, level)
        data = chroma.encode(LEVEL_ID, [dict(mode=0, difficulty=4, **records)])
        assert data[:8] == b"BSDACHR1"
    assert chroma.extract(chart, sec, 8) == chroma.extract(chart, sec, 9)


def test_encode_writes_bsdachr7():
    data = reference_sidecar_v7()
    assert data[:8] == b"BSDACHR7"
    # Note records: time, x, y, colour type, kind, flags, then rgba only with flag 1.
    bomb = struct.pack("<f", 1.0) + bytes([3, 1, 255, 3, 1]) + struct.pack("<4f", 1.0, 0.0, 0.0, 1.0)
    spawn_only = struct.pack("<f", 1.5) + bytes([1, 0, 255, 3, 6])
    assert bomb in data and spawn_only + struct.pack("<I", 0) in data


def test_bsdachr7_event_carries_prop_ids_after_the_lights():
    rec = dict(type=1, index=1, time=0.5, value=1, rgba=[0.0] * 4, lights=[], flags=chroma.FLAG_PROP_ID, prop_ids=[2, 0])
    data = chroma.encode(LEVEL_ID, [dict(mode=0, difficulty=4, notes=[], walls=[], events=[rec])])
    assert data[:8] == b"BSDACHR7"
    assert struct.pack("<H", 0) + struct.pack("<HHH", 2, 2, 0) in data


@pytest.mark.parametrize("record", [
    dict(time=1.0, x=1, y=0, color_type=255, kind=0, rgba=[0.0] * 4),     # bomb colour type on a note
    dict(time=1.0, x=1, y=0, color_type=0, kind=3, rgba=[0.0] * 4),       # bomb kind with a note colour
    dict(time=1.0, x=1, y=0, color_type=0, kind=0, flags=8),              # unknown flag
    dict(time=1.0, x=1, y=0, color_type=0, kind=0, flags=4),              # value without its flag
    dict(time=1.0, x=1, y=0, color_type=0, kind=0, flags=1),              # colour flag without rgba
    dict(time=1.0, x=1, y=0, color_type=0, kind=0),                       # neither colour nor flags
])
def test_bad_v7_note_records_are_refused(record):
    with pytest.raises(ValueError):
        chroma.encode(LEVEL_ID, [dict(mode=0, difficulty=4, notes=[record], walls=[], events=[])])


def test_prop_ids_without_their_flag_are_refused():
    rec = dict(type=1, index=1, time=0.5, value=1, rgba=[0.0] * 4, lights=[], flags=chroma.FLAG_COLOR, prop_ids=[1])
    with pytest.raises(ValueError):
        chroma.encode(LEVEL_ID, [dict(mode=0, difficulty=4, notes=[], walls=[], events=[rec])])


@pytest.mark.parametrize("key", ["30277", "1d159", "2006a"])
def test_level_nine_unblocks_the_real_maps(key):
    import os
    folder = Path(os.environ.get("ORB_MAPS", "")) / key
    if not folder.is_dir():
        pytest.skip("set ORB_MAPS to a folder with downloaded BeatSaver maps")
    for path in folder.glob("*.dat"):
        if path.name.lower() in ("info.dat", "bpminfo.dat"):
            continue
        chart = json.loads(path.read_text(encoding="utf-8-sig"))
        assert chroma.unsupported_keys(chart, 9) == [], path.name
        if key == "30277":   # 1d159: ring rotation 9000 (> MAX_ROTATION); 2006a: regex lookahead -- outside 5d
            chroma.extract(chart, sec, 9)

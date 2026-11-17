"""Chroma level 8 (stage 5c4): ILightWithId lightID/type, V2 `_lightID`, live light keys -> BSDACHR6."""
import struct

import pytest

import additive_chroma as chroma
from chroma_reference import LEVEL_ID, reference_sidecar_v6


def sec(beat):
    return beat * 0.5


def v3(*entries, events=()):
    return {"version": "3.3.0", "basicBeatmapEvents": list(events), "customData": {"environment": list(entries)}}


def v2(*entries, events=()):
    return {"_version": "2.2.0", "_events": list(events), "_customData": {"_environment": list(entries)}}


def ev3(beat, kind, value, **custom):
    return {"b": beat, "et": kind, "i": value, **({"customData": custom} if custom else {})}


RETYPE = {"id": "NeonTube", "lookupMethod": "Contains", "components": {"ILightWithId": {"lightID": 100, "type": 2}}}
COPY = {"id": "Laser$", "lookupMethod": "Regex", "duplicate": 1, "position": [0, 2, 0]}


def test_ilightwithid_needs_the_level_eight_plugin():
    assert chroma.unsupported_keys(v3(RETYPE), 7) == ["environment.components.ILightWithId"]
    assert chroma.unsupported_keys(v3(RETYPE), 8) == []
    assert chroma.environment(v3(RETYPE), 8) == [
        dict(method=2, id="NeonTube", components={"ILightWithId.lightID": 100, "ILightWithId.type": 2})]
    only_type = {"id": "x", "lookupMethod": "Exact", "components": {"ILightWithId": {"type": 0, "lightID": None, "track": "t"}}}
    assert chroma.environment(v3(only_type), 8) == [dict(method=1, id="x", components={"ILightWithId.type": 0})]


@pytest.mark.parametrize("body", [
    {"type": 5}, {"type": -1}, {"type": 1.0}, {"type": True}, {"lightID": -1}, {"lightID": 65536}, {"lightID": 1.5},
    {"lightID": "3"}, {"lightID": 1, "lightsID": 2},
])
def test_other_ilightwithid_values_stay_unsupported(body):
    entry = {"id": "x", "lookupMethod": "Exact", "components": {"ILightWithId": body}}
    assert chroma.unsupported_keys(v3(entry), 8) == ["environment.components.ILightWithId"]


def test_v2_lightid_renumbers_the_found_objects_with_or_without_copies():
    plain = {"_id": "x", "_lookupMethod": "Exact", "_lightID": 7}
    copied = {"_id": "y", "_lookupMethod": "Exact", "_duplicate": 2, "_lightID": 8}
    assert chroma.unsupported_keys(v2(plain, copied), 7) == ["environment._lightID"]
    assert chroma.unsupported_keys(v2(plain, copied), 8) == []
    assert chroma.environment(v2(plain, copied), 8) == [
        dict(method=1, id="x", components={"ILightWithId.lightID": 7}),
        dict(method=1, id="y", duplicate=2, components={"ILightWithId.lightID": 8})]
    assert chroma.unsupported_keys(v2({"_id": "x", "_lookupMethod": "Exact", "_lightID": -3}), 8) == ["environment._lightID"]


def test_v3_lightid_on_an_entry_is_ignored_like_chroma():
    entry = {"id": "x", "lookupMethod": "Exact", "_lightID": 4, "active": False}
    assert chroma.unsupported_keys(v3(entry), 8) == []
    assert chroma.environment(v3(entry), 8) == [dict(method=1, id="x", active=False)]


def test_copies_or_renumbering_make_events_carry_keys_and_the_stock_table():
    events = [ev3(1, 1, 1, lightID=[1, 61, 1]), ev3(2, 1, 0)]
    keyed = chroma.extract(v3(COPY, events=events), sec, 8, "BigMirrorEnvironment")
    assert [e["lights"] for e in keyed["events"]] == [[1, 61], []]
    table = chroma.light_table("BigMirrorEnvironment")
    assert keyed["light_table"] == [[[k, v] for k, v in table[t + 1].items()] for t in range(5)]
    # Without copies or renumbering: indices through the table, as at level 6.
    plain = chroma.extract(v3({"id": "x", "lookupMethod": "Exact", "active": False}, events=events), sec, 8, "BigMirrorEnvironment")
    assert [e["lights"] for e in plain["events"]] == [[table[2][1], 61], []] and "light_table" not in plain
    # Level 7 never writes keys; no light events: no table.
    assert "light_table" not in chroma.extract(v3(COPY, events=events), sec, 7, "BigMirrorEnvironment")
    assert "light_table" not in chroma.extract(v3(COPY, events=[ev3(1, 1, 1)]), sec, 8, "BigMirrorEnvironment")


def test_a_lightsid_missing_from_the_table_is_marked_absent_and_no_table_means_empty_ones():
    events = [ev3(1, 4, 1, lightID=[2])]
    glass = chroma.extract(v3(RETYPE, events=events), sec, 8, "GlassDesertEnvironment")["light_table"]
    assert glass[4] is None and glass[0] is not None
    assert chroma.extract(v3(RETYPE, events=events), sec, 8, "NoTableEnvironment")["light_table"] == [[], [], [], [], []]


def chart(entries, light_table=None, events=()):
    out = dict(mode=0, difficulty=4, notes=[], walls=[], events=list(events), environment=dict(name="BigMirrorEnvironment", entries=entries))
    if light_table is not None:
        out["light_table"] = light_table
    return out


def test_encode_writes_bsdachr6_with_light_values_and_the_table_block():
    data = chroma.encode(LEVEL_ID, [chart([dict(method=1, id="x", components={"ILightWithId.lightID": 300, "ILightWithId.type": 4})])])
    assert data[:8] == b"BSDACHR6"
    entry = struct.pack("<BH", 1, 1) + b"x" + bytes([0, 64 | 128]) + struct.pack("<HB", 300, 4)
    assert data.endswith(entry + b"\x00")   # no keys
    table = [[[1, 7], [2, 9]], None, [], [], [[5, 0]]]
    keyed = chroma.encode(LEVEL_ID, [chart([dict(method=1, id="x", duplicate=1)], table)])
    assert keyed[:8] == b"BSDACHR6"
    block = b"\x01" + struct.pack("<HHHHH", 2, 1, 7, 2, 9) + struct.pack("<H", 0xFFFF) + struct.pack("<HHHHH", 0, 0, 1, 5, 0)
    assert keyed.endswith(block)
    assert chroma.encode(LEVEL_ID, [chart([dict(method=1, id="x", duplicate=1)])])[:8] == b"BSDACHR4"


@pytest.mark.parametrize("table", [[[]] * 4, [[[1, 2], [1, 3]], [], [], [], []], [[[1, 70000]], [], [], [], []], "x"])
def test_invalid_tables_are_refused(table):
    with pytest.raises(ValueError):
        chroma.encode(LEVEL_ID, [chart([dict(method=1, id="x", duplicate=1)], table)])


def test_light_values_are_checked_by_the_encoder():
    for components in ({"ILightWithId.type": 5}, {"ILightWithId.lightID": -1}, {"ILightWithId.lightsID": 1}):
        with pytest.raises(ValueError):
            chroma.encode(LEVEL_ID, [chart([dict(method=1, id="x", components=components)])])


def test_reference_sidecar_v6_layout():
    data = reference_sidecar_v6()
    assert data[:8] == b"BSDACHR6"
    assert struct.pack("<HB", 100, 2) in data

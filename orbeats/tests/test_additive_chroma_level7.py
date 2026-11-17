"""Chroma level 7 (stage 5c3): TubeBloomPrePassLight / BloomFogEnvironment components and no-op tracks -> BSDACHR5."""
import struct

import pytest

import additive_chroma as chroma
from chroma_reference import LEVEL_ID, reference_sidecar_v5


def v3(*entries, **custom):
    return {"version": "3.3.0", "basicBeatmapEvents": [], "customData": {"environment": list(entries), **custom}}


def v2(*entries):
    return {"_version": "2.2.0", "_events": [], "_customData": {"_environment": list(entries)}}


def chart(entries, name="FitBeatEnvironment"):
    return dict(mode=0, difficulty=4, notes=[], walls=[], events=[], environment=dict(name=name, entries=entries))


FOG = {"id": "Environment$", "lookupMethod": "Regex",
       "components": {"BloomFogEnvironment": {"attenuation": 0.0005, "startY": -100, "height": 50, "track": "fog"}}}
TUBE = {"id": "NeonTube", "lookupMethod": "Contains", "components": {"TubeBloomPrePassLight": {"colorAlphaMultiplier": 0.25}}}


def test_components_need_the_level_seven_plugin():
    assert chroma.unsupported_keys(v3(FOG, TUBE), 6) == [
        "environment.components.BloomFogEnvironment", "environment.components.TubeBloomPrePassLight"]
    assert chroma.unsupported_keys(v3(FOG, TUBE), 7) == []
    assert chroma.environment(v3(FOG, TUBE), 7) == [
        dict(method=0, id="Environment$", components={
            "BloomFogEnvironment.attenuation": 0.0005, "BloomFogEnvironment.startY": -100.0, "BloomFogEnvironment.height": 50.0}),
        dict(method=2, id="NeonTube", components={"TubeBloomPrePassLight.colorAlphaMultiplier": 0.25}),
    ]


def test_a_track_is_a_no_op_but_custom_events_still_block_the_chart():
    moved = {"id": "x", "lookupMethod": "Exact", "track": "t", "position": [0, 1, 0]}
    assert chroma.unsupported_keys(v3(moved), 6) == ["environment.track"]
    assert chroma.unsupported_keys(v3(moved), 7) == []
    assert chroma.environment(v3(moved), 7) == [dict(method=1, id="x", position=[0.0, 1.0, 0.0])]
    assert chroma.environment(v3({"id": "x", "lookupMethod": "Exact", "track": "t"}), 7) == []   # nothing to change
    animated = v3(moved, customEvents=[{"b": 0, "t": "AnimateTrack", "d": {"track": "t"}}])
    assert chroma.unsupported_keys(animated, 7) == ["chart.customEvents"]
    assert chroma.unsupported_keys(v2({"_id": "x", "_lookupMethod": "Exact", "_track": "t"}), 7) == []


@pytest.mark.parametrize("component", [
    {"TubeBloomPrePassLight": {"colorAlphaMultiplier": 1, "width": 2}},
    {"BloomFogEnvironment": {"attenuation": 1, "autoExposureLimit": 2}},
    {"ParametricBoxController": {"width": 1}},
    {"TubeBloomPrePassLight": None},
    {"ILightWithId": {"lightID": 3}},
])
def test_other_component_keys_stay_unsupported(component):
    entry = {"id": "x", "lookupMethod": "Exact", "components": component}
    assert chroma.unsupported_keys(v3(entry), 7)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), 100001, -100001, True, "1", [1]])
def test_component_values_are_finite_numbers_in_range(value):
    entry = {"id": "x", "lookupMethod": "Exact", "components": {"BloomFogEnvironment": {"offset": value}}}
    with pytest.raises(ValueError):
        chroma.environment(v3(entry), 7)


def test_null_component_values_change_nothing():
    entry = {"id": "x", "lookupMethod": "Exact", "components": {"TubeBloomPrePassLight": {"colorAlphaMultiplier": None}}}
    assert chroma.environment(v3(entry), 7) == []


def test_encode_writes_bsdachr5_only_when_an_entry_has_components():
    plain = chroma.encode(LEVEL_ID, [chart([dict(method=1, id="x", duplicate=2)])])
    assert plain[:8] == b"BSDACHR4"
    data = chroma.encode(LEVEL_ID, [chart([dict(method=1, id="x", components={"BloomFogEnvironment.height": 5.0})])])
    assert data[:8] == b"BSDACHR5"
    body = data[20:]
    # ... chart: events/notes/walls counts, name, 1 entry: method, id, fields 0, ext 32, height
    tail = struct.pack("<BH", 1, 1) + b"x" + bytes([0, 32]) + struct.pack("<f", 5.0)
    assert body.endswith(tail)
    with pytest.raises(ValueError):
        chroma.encode(LEVEL_ID, [chart([dict(method=1, id="x", components={"BloomFogEnvironment.width": 1.0})])])
    with pytest.raises(ValueError):
        chroma.encode(LEVEL_ID, [chart([dict(method=1, id="x", components={"BloomFogEnvironment.height": 1e9})])])


def test_reference_sidecar_v5_layout():
    data = reference_sidecar_v5()
    assert data[:8] == b"BSDACHR5"
    assert struct.pack("<f", 0.0005) in data and struct.pack("<f", 0.25) in data

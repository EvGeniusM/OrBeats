"""Chroma colors (level 1), ring/laser parameters (level 2), V2 light
gradients (level 3), static environment changes (level 4) and environment
copies (level 5) and per-light `lightID` (level 6) -> bounded sidecar.

<id>-chroma.bin is "BSDACHR1" when only colours are present, "BSDACHR2" when
ring or laser parameters or gradients are, "BSDACHR3" when any chart
changes its environment and "BSDACHR4" when an entry copies objects. Level 2 keys are accepted only for a plugin that
declared ORB_CHROMA_V2 (`level=2`), `_lightGradient` only for ORB_CHROMA_V3
(`level=3`), the chart's `environment`/`_environment` only for ORB_CHROMA_V4
(`level=4`, active + transform; spec stage 5, 5a), `duplicate`/`_duplicate`
only for ORB_CHROMA_V5 (`level=5`, stage 5b). `lightID`/`_lightID` is accepted
at every level but written (as the light's index, through Chroma's table of the
map's environment) only for ORB_CHROMA_V6 (`level=6`, stage 3b, light types
0-4). `components.TubeBloomPrePassLight`/`BloomFogEnvironment` and a `track`
that no custom event can animate need ORB_CHROMA_V7 (`level=7`, stage 5c3,
"BSDACHR5"). `components.ILightWithId` lightID/type (types 0-4) and the V2 entry
`_lightID` need ORB_CHROMA_V8 (`level=8`, stage 5c4, "BSDACHR6"): a chart whose
lights an entry copies or renumbers then carries Chroma's light keys and the
stock table, and the plugin resolves them at event time. Anything else a mapper
stored in customData stays unsupported and is reported, never silently dropped.
Binary layout: docs/plans/2026-11-12-chroma-stage3-native-colors-spec.md, section 4;
the production reader is include/additive_chroma.h. All numbers little-endian.

Event numbering mirrors the game: per event type, 1-based, after a stable sort
by time of the events the importer really writes. Equal-time order is unproven
on hardware (spec 3.3), so it is the file order.
"""

import json
import math
import os
import re
import struct
from pathlib import Path

import additive_chroma_regex

MAGIC = b"BSDACHR1"
MAGIC_V2 = b"BSDACHR2"
MAGIC_V3 = b"BSDACHR3"
MAGIC_V4 = b"BSDACHR4"
MAGIC_V5 = b"BSDACHR5"
MAGIC_V6 = b"BSDACHR6"
MAGIC_V7 = b"BSDACHR7"
MAGIC_V8 = b"BSDACHR8"  # level 10 (C1): environment tracks, AnimateTrack keyframes, colours up to 100
MAGIC_V9 = b"BSDACHR9"  # level 11 (C2): Standard materials, primitive geometry, V2 fog track
ENV_METHOD_GEOMETRY = 255  # BSDACHR9: an entry that creates a primitive (no lookup string)
NO_FOG_TRACK = 0xFFFF
# 16 MiB: 34aa3 KDA is 9.7 MiB (four identical 40k-event light shows).
MAX_BYTES = 16 << 20
LIMIT = 200_000
MAX_CHARTS = 25
MAX_LIGHTS = 1024
MAX_TIME = 3600.0
MAX_COLOR = 16.0
MAX_COLOR_V10 = 100.0  # level 10 (BTS 30097: alpha up to 48.9); written only in BSDACHR8
EVENT_KEYS = frozenset({"color", "_color"})
# Event keys Chroma never reads (CustomDataTypes.cs; editors write `spin`): accepted, never written (stage 5d).
IGNORED_EVENT_KEYS = frozenset({"spin"})
LIGHT_KEYS = frozenset({"lightID", "_lightID"})  # accepted at every level; written from level 6 (stage 3b)
# Level 6 (stage 3b): the light switch types whose lightsID is type + 1 on every
# stock environment; other types keep colouring the whole group.
LIGHT_TYPES = frozenset({0, 1, 2, 3, 4})
FADE_VALUES = frozenset({4, 8, 12})  # transitions: the previous event fades into them
FADE_CHECKED = frozenset({0, 1, 5, 9, 4, 8, 12})  # values whose handler looks for the next transition
_TABLES = None


def light_table(environment):
    """Chroma's {lightsID: {lightID: index}} for a stock environment, or {} (ids are indices)."""
    global _TABLES
    if _TABLES is None:
        # Next to this module, or in the desktop runtime's tools (a frozen module has no source folder).
        name = "chroma_light_id_tables.json"
        places = [Path(__file__).with_name(name)]
        if os.environ.get("ORBEATS_RUNTIME_ROOT"):
            places.append(Path(os.environ["ORBEATS_RUNTIME_ROOT"]) / "tools" / name)
        path = next((p for p in places if p.is_file()), places[0])
        raw = json.loads(path.read_text(encoding="utf-8"))
        _TABLES = {env: {int(g): {int(k): v for k, v in m.items()} for g, m in groups.items()}
                   for env, groups in raw["tables"].items()}
    return _TABLES.get(environment, {}) if isinstance(environment, str) else {}
# Level 2 (stage 4a/4b): ring rotation/zoom and laser parameters. Chroma reads
# them on every event; only the ring (8, 9) and laser (12, 13) effects use them.
EFFECT_KEYS_V2 = frozenset({"_direction", "_lockPosition", "_speed", "_preciseSpeed", "_step", "_prop", "_rotation",
                            "_stepMult", "_propMult", "_speedMult", "_reset", "_counterSpin", "_nameFilter"})
EFFECT_KEYS_V3 = frozenset({"direction", "lockRotation", "speed", "step", "prop", "rotation", "nameFilter"})
# Mappers use 10000 for "instant" and multipliers up to 1e5 (BeatSaver 1dcf4, 1b6c2).
MAX_EFFECT = 100000.0
MAX_ROTATION = 3600.0
MAX_MULT = 100000.0
MAX_NAME = 32
FLAG_COLOR, FLAG_DIRECTION, FLAG_LOCK, FLAG_SPEED, FLAG_STEP, FLAG_PROP = 1, 2, 4, 8, 16, 32
FLAG_ROTATION, FLAG_RESET, FLAG_COUNTER_SPIN, FLAG_NAME = 64, 128, 256, 512
FLAG_GRADIENT = 1024
FLAG_PROP_ID = 2048  # BSDACHR7: V2 `_propID` groups follow the lights list
FLAG_MASK = 2047
# Level 9 (stage 5d, ORB_CHROMA_V9, "BSDACHR7"): bomb colours, the note spawn effect, V2 `_propID`.
SPAWN_KEYS_V3, SPAWN_KEYS_V2 = frozenset({"spawnEffect"}), frozenset({"_disableSpawnEffect"})
PROP_KEYS_V2 = frozenset({"_propID"})
BOMB_KIND, BOMB_COLOR_TYPE = 3, 255
NOTE_HAS_COLOR, NOTE_HAS_SPAWN, NOTE_SPAWN_ON = 1, 2, 4
# Level 3 (stage 4c): V2 light gradients, played by the game's own ColorTween.
GRADIENT_KEYS_V2 = frozenset({"_lightGradient"})
GRADIENT_FIELDS = frozenset({"_duration", "_startColor", "_endColor", "_easing"})
MAX_GRADIENT = 60.0  # seconds
# Chroma easing name -> the game's EaseType value (2.04 dump). easeStep has no
# game equivalent and is refused.
_EASE_BASES = ("Sine", "Quad", "Cubic", "Quart", "Quint", "Expo", "Circ", "Back", "Elastic", "Bounce")
EASINGS = {"easeLinear": 1}
for _n, _base in enumerate(_EASE_BASES):
    for _k, _kind in enumerate(("In", "Out", "InOut")):
        EASINGS["ease" + _kind + _base] = 2 + 3 * _n + _k
OBJECT_KEYS = frozenset({"color", "_color"})
# Level 4 (stage 5a): environment entries. Chroma's lookup methods in file order.
LOOKUP_METHODS = ("Regex", "Exact", "Contains", "StartsWith", "EndsWith")
ENV_FIELDS = ("scale", "position", "localPosition", "rotation", "localRotation")
ENV_KEYS_V3 = frozenset({"id", "lookupMethod", "active", "components"} | set(ENV_FIELDS))
ENV_KEYS_V2 = frozenset({"_id", "_lookupMethod", "_active"} | {"_" + f for f in ENV_FIELDS})
# ILightWithId with every value null does nothing in Chroma (LightWithIdCustomizer).
NO_OP_COMPONENT = ("ILightWithId", frozenset({"lightID", "type"}))
ENV_HAS_ACTIVE, ENV_ACTIVE = 1, 2
ENV_FIELD_BITS = dict(scale=4, position=8, localPosition=16, rotation=32, localRotation=64)
ENV_DUPLICATE = 128
MAX_DUPLICATE = 100
DUPLICATE_KEYS = frozenset({"duplicate", "_duplicate"})  # level 5 (stage 5b)
MAX_ENV_ENTRIES = 2048
MAX_ENV_ID = 512
MAX_ENV_NAME = 63
MAX_ENV_VALUE = 100000.0
# Level 7 (stage 5c3): component values, in the sidecar's bit order (plugin ChromaEnvExt).
COMPONENT_FIELDS = {
    "TubeBloomPrePassLight": ("colorAlphaMultiplier", "bloomFogIntensityMultiplier"),
    "BloomFogEnvironment": ("attenuation", "offset", "startY", "height"),
}
ENV_EXT_BITS = {("TubeBloomPrePassLight", "colorAlphaMultiplier"): 1, ("TubeBloomPrePassLight", "bloomFogIntensityMultiplier"): 2,
                ("BloomFogEnvironment", "attenuation"): 4, ("BloomFogEnvironment", "offset"): 8,
                ("BloomFogEnvironment", "startY"): 16, ("BloomFogEnvironment", "height"): 32}
ENV_EXT_ORDER = tuple(sorted(ENV_EXT_BITS, key=ENV_EXT_BITS.get))
# Level 8 (stage 5c4): Chroma LightWithIdCustomizer. lightID is the requested table key
# (u16 after the floats), type the light event type 0-4 (u8, lightsID = type + 1).
LIGHT_COMPONENT = "ILightWithId"
ENV_LIGHT_ID, ENV_LIGHT_TYPE = 64, 128
MAX_LIGHT_KEY = 0xFFFF
TABLE_ABSENT = 0xFFFF  # a lightsID the environment's Chroma table lacks (RegisterIndex does nothing)
# Level 7 also accepts `track` on an entry or a component: it only puts objects on an
# animation track; custom events (the only thing that animates one) are refused on
# their own ("chart.customEvents"), so with a supported chart it changes nothing.
NOTE_LINES_DISTANCE = 0.6  # V2 positions are in lane widths (Heck TransformData)
# Top-level chart customData keys the importers already accept as cosmetic.
COSMETIC_V3 = frozenset({"lighter", "time", "bookmarks", "bookmarksUseOfficialBpmEvents"})
COSMETIC_V2 = frozenset(
    {"_bookmarks", "_bookmarksUseOfficialBpmEvents", "_atlasBeatsMap", "_time", "_BPMChanges", "_bpmChanges"}
)
V3_LISTS = (
    ("colorNotes", "note"),
    ("bombNotes", "bomb"),
    ("obstacles", "wall"),
    ("sliders", "arc"),
    ("burstSliders", "chain"),
    ("basicBeatmapEvents", "event"),
)
V2_LISTS = (("_notes", "note"), ("_obstacles", "wall"), ("_events", "event"))
# Top-level V3 chart keys no game or Heck code reads (editor leftovers, BeatSaver 3b4ab): the
# importer drops them unparsed (stage 5d).
RAW_KEYS = frozenset({"rawEnvironment"})
_ID = re.compile(r"bsd_additive_[0-9a-f]{24}")
# Level 10 (group C, C1): `AnimateTrack` on environment tracks. Order of ANIM_PROPERTIES is the
# sidecar's property number.
ANIM_PROPERTIES = ("position", "localPosition", "rotation", "localRotation", "scale")
ANIM_EVENT_KEYS_V3 = frozenset({"track", "duration", "easing", "repeat", *ANIM_PROPERTIES})
ANIM_EVENT_KEYS_V2 = frozenset({"_track", "_duration", "_easing", *("_" + p for p in ANIM_PROPERTIES)})
ANIM_EVENT = "AnimateTrack"
FAKE_LISTS = frozenset({"fakeColorNotes", "fakeBombNotes", "fakeObstacles", "fakeBurstSliders"})
# Level 11 (group C, C2): `Standard` materials, primitive geometry, V2 fog (`AssignFogTrack`).
MATERIAL_KEYS_V2 = frozenset({"_shader", "_color"})
MATERIAL_KEYS_V3 = frozenset({"shader", "color"})
MATERIAL_PRESETS = ("Standard",)  # sidecar preset number
GEOMETRY_KEYS_V2 = frozenset({"_type", "_material", "_collision"})
GEOMETRY_KEYS_V3 = frozenset({"type", "material", "collision"})
GEOMETRY_TYPES = ("Sphere", "Capsule", "Cylinder", "Cube", "Plane", "Quad")  # Unity PrimitiveType 0-5
# Keys an entry with geometry may not carry (Chroma: geometry is created, not looked up).
GEOMETRY_REFUSED_V2 = frozenset({"_id", "_lookupMethod", "_duplicate", "_lightID"})
GEOMETRY_REFUSED_V3 = frozenset({"id", "lookupMethod", "duplicate", "components"})
FOG_PROPERTIES = ("attenuation", "offset", "startY", "height")  # sidecar property 5-8
FOG_EVENT = "AssignFogTrack"
MAX_MATERIALS = 64
MAX_GEOMETRY = 2000


def is_v2(chart):
    return "_version" in chart and "version" not in chart


def _number(value, what):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("invalid " + what)
    return value


def color(value, limit=MAX_COLOR):
    """3 or 4 finite numbers in 0..limit (16; 100 from level 10); alpha defaults to 1."""
    if not isinstance(value, list) or len(value) not in (3, 4):
        raise ValueError("invalid Chroma color")
    out = [float(_number(v, "Chroma color component")) for v in value]
    if len(out) == 3:
        out.append(1.0)
    if any(not 0.0 <= v <= limit for v in out):
        raise ValueError("Chroma color component outside 0..%g" % limit)
    return out


def _custom(entry, legacy):
    custom = entry.get("_customData" if legacy else "customData")
    if custom is None:
        return {}
    if not isinstance(custom, dict):
        raise ValueError("customData must be an object")
    return custom


def _spawn_flags(custom, legacy):
    """Chroma ChromaNoteData.SpawnEffect: V3 spawnEffect, V2 !_disableSpawnEffect -> note flags 2 (+4 when on)."""
    key = "_disableSpawnEffect" if legacy else "spawnEffect"
    if key not in custom:
        return 0
    value = custom[key]
    if type(value) is not bool:
        raise ValueError("invalid Chroma spawn effect " + key)
    on = not value if legacy else value
    return NOTE_HAS_SPAWN | (NOTE_SPAWN_ON if on else 0)


def _prop_ids(value):
    """V2 `_propID`: an int >= 0 or a list of them (Chroma casts each to int); duplicates kept once, in order."""
    ids = value if isinstance(value, list) else [value]
    if not ids or len(ids) > MAX_LIGHTS or any(type(i) is not int or not 0 <= i <= 0xFFFF for i in ids):
        raise ValueError("invalid Chroma propID")
    return list(dict.fromkeys(ids))


def _light_ids(value):
    ids = value if isinstance(value, list) else [value]
    if len(ids) > MAX_LIGHTS or any(type(i) is not int or not 0 <= i <= 0xFFFF for i in ids):
        raise ValueError("invalid Chroma lightID")
    return ids


def unsupported_keys(chart, level=1):
    """Sorted customData keys outside the whitelist of `level`, prefixed by place."""
    legacy = is_v2(chart)
    effect_keys = (EFFECT_KEYS_V2 if legacy else EFFECT_KEYS_V3) if level >= 2 else frozenset()
    if legacy and level >= 3:
        effect_keys = effect_keys | GRADIENT_KEYS_V2
    found = set()
    lists = V2_LISTS if legacy else V3_LISTS
    known = {name for name, _ in lists}
    for name, group in lists:
        for entry in chart.get(name) or []:
            if not isinstance(entry, dict):
                continue
            custom = _custom(entry, legacy)
            place, allowed = group, EVENT_KEYS | LIGHT_KEYS | IGNORED_EVENT_KEYS | effect_keys if group == "event" else OBJECT_KEYS
            spawn = (SPAWN_KEYS_V2 if legacy else SPAWN_KEYS_V3) if level >= 9 else frozenset()
            if group == "event" and legacy and level >= 9:
                allowed = allowed | PROP_KEYS_V2
            if group == "note":
                allowed = allowed | spawn
            if group == "bomb" or (legacy and group == "note" and entry.get("_type") == 3):
                place, allowed = "bomb", (OBJECT_KEYS | spawn) if level >= 9 else frozenset()
            elif legacy and group == "event" and entry.get("_type") in (14, 15):
                place, allowed = "rotation", frozenset()
            found.update(place + "." + k for k in custom if k not in allowed)
    cosmetic = COSMETIC_V2 if legacy else COSMETIC_V3
    top = _custom(chart, legacy)
    env_key = "_environment" if legacy else "environment"
    for key, value in top.items():
        if key in cosmetic:
            continue
        if key == env_key and level >= 4:
            found.update(_environment_keys(value, legacy, level))
            continue
        if key in ("_requirements", "_suggestions") and value == []:
            continue
        if level >= 10 and key == ("_customEvents" if legacy else "customEvents"):
            found.update(_anim_keys(value, legacy, level))
            continue
        if level >= 10 and key == ("_pointDefinitions" if legacy else "pointDefinitions"):
            continue  # shape is checked by extract
        if level >= 10 and not legacy and key in FAKE_LISTS and value == []:
            continue
        if level >= 11 and key == ("_materials" if legacy else "materials"):
            for name, body in value.items() if isinstance(value, dict) else ():
                found.update(_material_keys(body, legacy, str(name)))
            continue
        found.add("chart." + key)
    if not legacy:
        # Any other object list (event boxes, waypoints...) may not carry customData.
        for name, value in chart.items():
            if name in known or name in RAW_KEYS or not isinstance(value, list):
                continue
            for entry in value:
                if isinstance(entry, dict) and entry.get("customData"):
                    found.update(name + "." + k for k in entry["customData"])
    return sorted(found)


def _anim_keys(value, legacy, level=10):
    """Unsupported keys of a level-10/11 custom events list (shape errors are left to extract)."""
    kind_key, data_key = ("_type", "_data") if legacy else ("t", "d")
    allowed = ANIM_EVENT_KEYS_V2 if legacy else ANIM_EVENT_KEYS_V3
    fog = legacy and level >= 11  # Heck: AssignFogTrack and fog properties are V2 only
    if fog:
        allowed = allowed | {"_" + p for p in FOG_PROPERTIES}
    found = set()
    for event in value if isinstance(value, list) else []:
        if not isinstance(event, dict):
            continue
        kind, data = event.get(kind_key), event.get(data_key)
        keys = data if isinstance(data, dict) else ()
        if fog and kind == FOG_EVENT:
            found.update("customEvents." + k for k in keys if k != "_track")
            continue
        if kind != ANIM_EVENT:
            found.add("customEvents." + str(kind))
            continue
        found.update("customEvents." + k for k in keys if k not in allowed)
    return found


def _material_keys(body, legacy, name):
    """Unsupported keys of one level-11 material (`name` places them; shape errors are left to extract)."""
    if not isinstance(body, dict):
        return set()
    prefix = "_" if legacy else ""
    allowed = MATERIAL_KEYS_V2 if legacy else MATERIAL_KEYS_V3
    found = {"materials." + name + "." + k for k in body if k not in allowed}
    if body.get(prefix + "shader") not in MATERIAL_PRESETS:
        found.add("materials." + name + "." + prefix + "shader")
    return found


def _geometry_keys(entry, legacy):
    """Unsupported keys of a level-11 environment entry with geometry."""
    prefix = "_" if legacy else ""
    place = "environment." + prefix + "geometry."
    refused = GEOMETRY_REFUSED_V2 if legacy else GEOMETRY_REFUSED_V3
    allowed = (ENV_KEYS_V2 if legacy else ENV_KEYS_V3) | {prefix + "track", prefix + "geometry"}
    found = {place + k for k in entry if k in refused}
    found.update("environment." + k for k in entry if k not in allowed and k not in refused)
    body = entry[prefix + "geometry"]
    if not isinstance(body, dict):
        return found
    found.update(place + k for k in body if k not in (GEOMETRY_KEYS_V2 if legacy else GEOMETRY_KEYS_V3))
    if body.get(prefix + "type") not in GEOMETRY_TYPES:
        found.add(place + prefix + "type")
    material = body.get(prefix + "material")
    if isinstance(material, dict):
        found.update(_material_keys(material, legacy, "<inline>"))
    return found


def _environment_keys(value, legacy, level=4):
    """Unsupported keys inside an environment list (shape errors are left to extract)."""
    allowed = ENV_KEYS_V2 if legacy else ENV_KEYS_V3
    if level >= 5:
        allowed = allowed | {("_" if legacy else "") + "duplicate"}
    if level >= 7:
        allowed = allowed | {("_" if legacy else "") + "track"}
    found = set()
    for entry in value if isinstance(value, list) else []:
        if not isinstance(entry, dict):
            continue
        if level >= 11 and ("_" if legacy else "") + "geometry" in entry:
            found.update(_geometry_keys(entry, legacy))
            continue
        # Level 8: Chroma reads `_lightID` on every entry, but only a V2 chart turns it
        # into ILightWithId.lightID; on V3 it is ignored (an int is required either way).
        light = level >= 8 and "_lightID" in entry and _light_key_ok(entry["_lightID"])
        found.update("environment." + k for k in entry if k not in allowed and not (k == "_lightID" and light))
        components = entry.get("components")
        if not legacy and components is not None:
            if not isinstance(components, dict):
                found.add("environment.components")
                continue
            for name, body in components.items():
                no_op = (name == NO_OP_COMPONENT[0] and isinstance(body, dict) and set(body) <= NO_OP_COMPONENT[1]
                         and all(v is None for v in body.values()))
                values = (level >= 7 and name in COMPONENT_FIELDS and isinstance(body, dict)
                          and set(body) <= set(COMPONENT_FIELDS[name]) | {"track"})
                lights = (level >= 8 and name == LIGHT_COMPONENT and isinstance(body, dict)
                          and set(body) <= {"lightID", "type", "track"}
                          and (body.get("lightID") is None or _light_key_ok(body["lightID"]))
                          and (body.get("type") is None or (type(body["type"]) is int and body["type"] in LIGHT_TYPES)))
                if not no_op and not values and not lights:
                    found.add("environment.components." + str(name))
    return found


def _light_key_ok(value):
    return type(value) is int and 0 <= value <= MAX_LIGHT_KEY


def _env_vector(value, what, scale=1.0):
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError("invalid Chroma environment " + what)
    out = [float(_number(v, "Chroma environment " + what)) * scale for v in value]
    if any(abs(v) > MAX_ENV_VALUE for v in out):
        raise ValueError("Chroma environment " + what + " out of range")
    return out


def environment(chart, level=4, materials=None):
    """Validated level-4/5 entries of the chart's environment list, in file order (may be empty).

    Level 11: an entry with geometry has `geometry=dict(type, material, collision)` instead of
    `method`/`id`; `materials` (a list) receives the material table its numbers index."""
    legacy = is_v2(chart)
    value = _custom(chart, legacy).get("_environment" if legacy else "environment")
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > MAX_ENV_ENTRIES:
        raise ValueError("invalid Chroma environment list")
    prefix = "_" if legacy else ""
    out = []
    named, table = None, (materials if materials is not None else [])
    geometries = 0
    for entry in value:
        if not isinstance(entry, dict):
            raise ValueError("invalid Chroma environment entry")
        if _environment_keys([entry], legacy, level):
            raise ValueError("unsupported Chroma environment keys")
        if level >= 11 and prefix + "geometry" in entry:
            if named is None:
                named = _named_materials(chart, legacy, level)
            geometries += 1
            if geometries > MAX_GEOMETRY:
                raise ValueError("too many Chroma geometry objects")
            record = dict(geometry=_geometry(entry[prefix + "geometry"], legacy, level, named, table))
        else:
            ident, method = entry.get(prefix + "id"), entry.get(prefix + "lookupMethod")
            if (not isinstance(ident, str) or not 1 <= len(ident) <= MAX_ENV_ID
                    or any(not 0x20 <= ord(c) <= 0x7E for c in ident)):
                raise ValueError("invalid Chroma environment id")
            if method not in LOOKUP_METHODS:
                raise ValueError("invalid Chroma environment lookupMethod")
            if method == "Regex":
                additive_chroma_regex.check(ident)
            record = dict(method=LOOKUP_METHODS.index(method), id=ident)
        active = entry.get(prefix + "active")
        if active is not None:
            if type(active) is not bool:
                raise ValueError("invalid Chroma environment active")
            record["active"] = active
        for field in ENV_FIELDS:
            raw = entry.get(prefix + field)
            if raw is not None:
                record[field] = _env_vector(raw, field, NOTE_LINES_DISTANCE if legacy and "osition" in field else 1.0)
        duplicate = entry.get(prefix + "duplicate")
        if duplicate is not None:
            if type(duplicate) is not int or not 1 <= duplicate <= MAX_DUPLICATE:
                raise ValueError("invalid Chroma environment duplicate")
            record["duplicate"] = duplicate
        values = {}
        for name, body in (entry.get("components") or {}).items() if not legacy else ():
            for key in COMPONENT_FIELDS.get(name, ()):
                raw = body.get(key)
                if raw is None:
                    continue  # Chroma: an absent or null value leaves the component as it is
                number = float(_number(raw, "Chroma " + name + "." + key))
                if not abs(number) <= MAX_ENV_VALUE:
                    raise ValueError("Chroma " + name + "." + key + " out of range")
                values[name + "." + key] = number
            if name == LIGHT_COMPONENT and level >= 8 and isinstance(body, dict):
                values.update(_light_values(body.get("lightID"), body.get("type")))
        if legacy and level >= 8 and entry.get("_lightID") is not None:
            # Chroma V2: `_lightID` becomes ILightWithId.lightID of the found objects (copies or not).
            values.update(_light_values(entry["_lightID"], None))
        if values:
            record["components"] = values
        if level >= 10 and entry.get(prefix + "track") is not None:
            # Level 10 (C1): names here; additive_chroma_anim.animations numbers them.
            import additive_chroma_anim
            record["tracks"] = additive_chroma_anim.entry_tracks(entry[prefix + "track"])
        elif level >= 10 and prefix + "track" in entry:
            raise ValueError("invalid Chroma environment track")
        if len(record) == 2 and "geometry" not in record:
            continue  # nothing to change (e.g. only a no-op component)
        out.append(record)
    return out


def _named_materials(chart, legacy, level):
    raw = _custom(chart, legacy).get("_materials" if legacy else "materials")
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("invalid Chroma materials")
    return {name: _material(body, legacy, level) for name, body in raw.items()}


def _material(body, legacy, level):
    if not isinstance(body, dict) or _material_keys(body, legacy, ""):
        raise ValueError("unsupported Chroma material")
    raw = body.get("_color" if legacy else "color")
    rgba = None if raw is None else tuple(color(raw, MAX_COLOR_V10 if level >= 10 else MAX_COLOR))
    return dict(preset=MATERIAL_PRESETS.index(body["_shader" if legacy else "shader"]), color=rgba)


def _geometry(body, legacy, level, named, table):
    """One geometry object -> dict(type, material, collision); appends new materials to `table`."""
    prefix = "_" if legacy else ""
    if not isinstance(body, dict):
        raise ValueError("invalid Chroma geometry")
    material = body.get(prefix + "material")
    if isinstance(material, str):
        if material not in named:
            raise ValueError("unknown Chroma material " + repr(material))
        key = ("name", material)
    elif isinstance(material, dict):
        key = ("inline", len(table))  # Chroma: an inline material is its own material
    else:
        raise ValueError("invalid Chroma geometry material")
    keys = [k for k, _ in table]
    if key in keys:
        number = keys.index(key)
    else:
        if len(table) >= MAX_MATERIALS:
            raise ValueError("too many Chroma materials")
        table.append((key, named[material] if key[0] == "name" else _material(material, legacy, level)))
        number = len(table) - 1
    collision = body.get(prefix + "collision", False)
    if type(collision) is not bool:
        raise ValueError("invalid Chroma geometry collision")
    return dict(type=GEOMETRY_TYPES.index(body[prefix + "type"]), material=number, collision=collision)


def _light_values(key, kind):
    out = {}
    if key is not None:
        if not _light_key_ok(key):
            raise ValueError("invalid Chroma ILightWithId.lightID")
        out[LIGHT_COMPONENT + ".lightID"] = key
    if kind is not None:
        if type(kind) is not int or kind not in LIGHT_TYPES:
            raise ValueError("invalid Chroma ILightWithId.type")
        out[LIGHT_COMPONENT + ".type"] = kind
    return out


def strip(chart):
    """Copy of the chart without per-object customData; call only when unsupported_keys is empty."""
    legacy = is_v2(chart)
    custom_key = "_customData" if legacy else "customData"
    out = dict(chart)
    for name, _ in V2_LISTS if legacy else V3_LISTS:
        if isinstance(chart.get(name), list):
            out[name] = [
                {k: v for k, v in e.items() if k != custom_key} if isinstance(e, dict) else e for e in chart[name]
            ]
    # The environment list (level 4) and the animation keys (level 10) went to the sidecar;
    # the game never reads them (unsupported_keys allows only empty fake lists).
    top = chart.get(custom_key)
    gone = ({"_environment", "_customEvents", "_pointDefinitions", "_materials"} if legacy
            else {"environment", "customEvents", "pointDefinitions", "materials", *FAKE_LISTS})
    if isinstance(top, dict) and gone & set(top):
        rest = {k: v for k, v in top.items() if k not in gone}
        if rest:
            out[custom_key] = rest
        else:
            out.pop(custom_key)
    return out


def _flag(custom, key):
    value = custom.get(key)
    if value is None:
        return False
    if type(value) is not bool:
        raise ValueError("invalid Chroma " + key)
    return value


def _effect_number(custom, keys, low, high, what):
    for key in keys:
        if key in custom and custom[key] is not None:
            value = _number(custom[key], "Chroma " + what)
            if not low <= value <= high:
                raise ValueError("Chroma " + what + " outside " + str(low) + ".." + str(high))
            return float(value)
    return None


def _effects(custom, legacy):
    """Level-2 parameters of one event: (flags, fields) with Chroma's defaults."""
    k = (lambda v2, v3: v2 if legacy else v3)
    flags, out = 0, dict(direction=0, speed=0.0, step=0.0, prop=0.0, rotation=0.0,
                         step_mult=1.0, prop_mult=1.0, speed_mult=1.0, name="")
    direction = custom.get(k("_direction", "direction"))
    if direction is not None:
        if type(direction) is not int or direction not in (0, 1):
            raise ValueError("Chroma direction must be 0 or 1")
        flags |= FLAG_DIRECTION
        out["direction"] = direction
    if _flag(custom, k("_lockPosition", "lockRotation")):
        flags |= FLAG_LOCK
    for flag, name, keys, low, high in (
        (FLAG_SPEED, "speed", k(("_speed", "_preciseSpeed"), ("speed",)), -MAX_EFFECT, MAX_EFFECT),
        (FLAG_STEP, "step", (k("_step", "step"),), -MAX_EFFECT, MAX_EFFECT),
        (FLAG_PROP, "prop", (k("_prop", "prop"),), -MAX_EFFECT, MAX_EFFECT),
        (FLAG_ROTATION, "rotation", (k("_rotation", "rotation"),), -MAX_ROTATION, MAX_ROTATION),
    ):
        value = _effect_number(custom, keys, low, high, name)
        if value is not None:
            flags |= flag
            out[name] = value
    if legacy:
        for name, key in (("step_mult", "_stepMult"), ("prop_mult", "_propMult"), ("speed_mult", "_speedMult")):
            value = _effect_number(custom, (key,), 0.0, MAX_MULT, name)
            if value is not None:
                out[name] = value
        if _flag(custom, "_reset"):
            flags |= FLAG_RESET
        if _flag(custom, "_counterSpin"):
            flags |= FLAG_COUNTER_SPIN
    name = custom.get(k("_nameFilter", "nameFilter"))
    if name is not None:
        if not isinstance(name, str) or not 0 < len(name) <= MAX_NAME or any(not " " <= ch <= "~" for ch in name):
            raise ValueError("invalid Chroma nameFilter")
        flags |= FLAG_NAME
        out["name"] = name.lower()
    return flags, out


def _gradient(value, beat, seconds, limit=MAX_COLOR):
    """V2 `_lightGradient` -> dict(start, end, duration seconds, easing) or ValueError."""
    if not isinstance(value, dict) or set(value) - GRADIENT_FIELDS or not {"_duration", "_startColor", "_endColor"} <= set(value):
        raise ValueError("invalid Chroma _lightGradient")
    beats = _number(value["_duration"], "Chroma gradient duration")
    duration = float(seconds(_number(beat, "event beat") + beats)) - float(seconds(beat))
    if not 0.0 < duration <= MAX_GRADIENT:
        raise ValueError("Chroma gradient duration outside 0..60 s")
    easing = value.get("_easing", "easeLinear")
    if easing not in EASINGS:
        raise ValueError("unsupported Chroma gradient easing " + str(easing)[:40])
    return dict(start=color(value["_startColor"], limit), end=color(value["_endColor"], limit), duration=duration, easing=EASINGS[easing])


def _neutral(fields):
    return (fields["step_mult"], fields["prop_mult"], fields["speed_mult"]) == (1.0, 1.0, 1.0)


def fades_agree(rows):
    """rows: [(value, light ids or None)] of one event type in time order.

    True when, for every event, Chroma's per-light next event (the next one that
    selects the light or selects no lights) and the game's single next event of
    the type agree on the fade into a transition (spec 3b, section 4): then the
    plugin may let selected lights share the game's group tween."""
    n = len(rows)
    mentioned = sorted({i for _, ids in rows if ids for i in ids})
    next_by_id, next_global = {}, None  # earliest later event index
    for i in range(n - 1, -1, -1):
        value, ids = rows[i]
        if value in FADE_CHECKED:
            game = i + 1 if i + 1 < n else None
            game_fades = game is not None and rows[game][0] in FADE_VALUES
            for light in (ids if ids else mentioned + [None]):  # None: a light no event names
                own = next_global if light is None else min(
                    (j for j in (next_by_id.get(light), next_global) if j is not None), default=None)
                own_fades = own is not None and rows[own][0] in FADE_VALUES
                if own_fades != game_fades or (own_fades and own != game):
                    return False
        if ids:
            for light in ids:
                next_by_id[light] = i
        else:
            next_global = i
    return True


def _events(chart, legacy, seconds, level=1, scene=None, keys=False):
    limit = MAX_COLOR_V10 if level >= 10 else MAX_COLOR
    if legacy:
        rows = [
            (e.get("_time", 0), e.get("_type"), e.get("_value", 0), _custom(e, True), "_color", "_lightID")
            for e in chart.get("_events") or []
            if e.get("_type") not in (14, 15)  # become rotationEvents, never light events
        ]
    else:
        rows = [
            (e.get("b", 0), e.get("et", 0), e.get("i", 0), _custom(e, False), "color", "lightID")
            for e in chart.get("basicBeatmapEvents") or []
        ]
    order = sorted(range(len(rows)), key=lambda i: _number(rows[i][0], "event beat"))  # stable
    ids_of, props_of = {}, {}
    for i in order:
        beat, kind, value, custom, color_key, light_key = rows[i]
        if type(kind) is not int or type(value) is not int:
            raise ValueError("invalid event type or value")
        if legacy and level >= 9 and "_propID" in custom:
            props = _prop_ids(custom["_propID"])
            if kind in LIGHT_TYPES:
                props_of[i] = props   # Chroma: propID wins over lightID; other types never read it
        if light_key in custom:
            ids_of[i] = _light_ids(custom[light_key])
    # Level 6: types 0-4 with any lightID get a record for EVERY event (the plugin
    # pairs live events with records in order at equal times) and the light indices.
    for i in props_of:
        ids_of.pop(i, None)
    light_types = set()
    if level >= 6 and scene is not None:
        for kind in LIGHT_TYPES & {rows[i][1] for i in ids_of}:
            if any(rows[i][1] == kind for i in props_of):
                continue   # lights and groups mixed in one type: whole groups, as when fades disagree
            sequence = [(rows[i][2], ids_of.get(i)) for i in order if rows[i][1] == kind]
            if fades_agree(sequence):
                light_types.add(kind)
    # Level 9: groups partition the type's lights, so a group stands for a light in the fade check.
    prop_types = set()
    for kind in {rows[i][1] for i in props_of}:
        if any(rows[i][1] == kind for i in ids_of):
            continue
        if fades_agree([(rows[i][2], props_of.get(i)) for i in order if rows[i][1] == kind]):
            prop_types.add(kind)
    table = light_table(scene)
    counters, out = {}, []
    for i in order:
        beat, kind, value, custom, color_key, light_key = rows[i]
        counters[kind] = counters.get(kind, 0) + 1
        lights = []
        if kind in light_types and i in ids_of:
            mapping = {} if keys else table.get(kind + 1, {})  # keys: the plugin resolves them at event time
            for light in ids_of[i]:
                index = mapping.get(light, light)  # Chroma: no table entry -> the id itself
                if index not in lights:
                    lights.append(index)
        flags, fields = _effects(custom, legacy) if level >= 2 else (0, None)
        if color_key in custom:
            flags |= FLAG_COLOR
        gradient = None
        if legacy and level >= 3 and custom.get("_lightGradient") is not None:
            gradient = _gradient(custom["_lightGradient"], beat, seconds, limit)
            flags |= FLAG_GRADIENT
        props = props_of.get(i) if kind in prop_types else None
        if props:
            flags |= FLAG_PROP_ID
        if flags or (fields and not _neutral(fields)) or kind in light_types or kind in prop_types:
            record = dict(
                type=kind,
                index=counters[kind],
                time=float(seconds(beat)),
                value=value,
                rgba=color(custom[color_key], limit) if color_key in custom else [0.0, 0.0, 0.0, 0.0],
                lights=lights,
            )
            if level >= 2:
                record.update(flags=flags, **fields)
            if gradient:
                record["gradient"] = gradient
            if props:
                record["prop_ids"] = props
            out.append(record)
    out.sort(key=lambda e: (e["type"], e["index"]))
    return out


def extract(chart, seconds, level=1, scene=None):
    """Chroma records of the chart the importer writes; seconds(beat) -> float.

    `scene`: the stock environment the game loads for this chart (level 6 maps
    lightID through its Chroma table); None writes no light indices."""
    legacy = is_v2(chart)
    notes, walls = [], []
    limit = MAX_COLOR_V10 if level >= 10 else MAX_COLOR

    def note(entry, x, y, c, beat, kind, key):
        custom = _custom(entry, legacy)
        flags = _spawn_flags(custom, legacy) if level >= 9 and kind in (0, BOMB_KIND) else 0
        if key in custom or flags:
            record = dict(time=float(seconds(beat)), x=x, y=y, color_type=c, kind=kind)
            if key in custom:
                record["rgba"] = color(custom[key], limit)
            if flags:
                record["flags"] = flags
            notes.append(record)

    if legacy:
        for n in chart.get("_notes") or []:
            if n.get("_type") in (0, 1):
                note(n, n.get("_lineIndex", 0), n.get("_lineLayer", 0), n["_type"], n.get("_time", 0), 0, "_color")
            elif n.get("_type") == 3 and level >= 9:
                note(n, n.get("_lineIndex", 0), n.get("_lineLayer", 0), BOMB_COLOR_TYPE, n.get("_time", 0), BOMB_KIND, "_color")
        wall_rows = [
            (w, w.get("_time", 0), w.get("_lineIndex", 0), 2 if w.get("_type") == 1 else 0,
             w.get("_width", 0), 3 if w.get("_type") == 1 else 5, w.get("_duration", 0), "_color")
            for w in chart.get("_obstacles") or []
        ]
    else:
        for key, kind in (("colorNotes", 0), ("sliders", 1), ("burstSliders", 2)):
            for n in chart.get(key) or []:
                note(n, n.get("x", 0), n.get("y", 0), n.get("c", 0), n.get("b", 0), kind, "color")
        for n in (chart.get("bombNotes") or []) if level >= 9 else []:
            note(n, n.get("x", 0), n.get("y", 0), BOMB_COLOR_TYPE, n.get("b", 0), BOMB_KIND, "color")
        wall_rows = [
            (w, w.get("b", 0), w.get("x", 0), w.get("y", 0), w.get("w", 0), w.get("h", 0), w.get("d", 0), "color")
            for w in chart.get("obstacles") or []
        ]
    for entry, beat, x, y, w, h, duration, key in wall_rows:
        custom = _custom(entry, legacy)
        if key in custom:
            start = float(seconds(beat))
            end = float(seconds(_number(beat, "wall beat") + _number(duration, "wall duration")))
            walls.append(dict(time=start, x=x, y=y, w=w, h=h, duration=end - start, rgba=color(custom[key], limit)))
    notes.sort(key=lambda v: v["time"])
    walls.sort(key=lambda v: v["time"])
    material_table = []
    entries = environment(chart, level, material_table) if level >= 4 else []
    animation = None
    if level >= 10:
        import additive_chroma_anim
        animation = additive_chroma_anim.animations(chart, seconds, entries)
    # Level 8: copies register new keys and ILightWithId renumbers lights, so the plugin
    # keeps Chroma's live table (stock table of the scene + registrations) and the
    # events carry the keys themselves.
    keys = level >= 8 and scene is not None and any(
        "duplicate" in e or any(k.startswith(LIGHT_COMPONENT + ".") for k in e.get("components", {})) for e in entries)
    out = {"events": _events(chart, legacy, seconds, level, scene, keys), "notes": notes, "walls": walls}
    if keys and any(e["lights"] for e in out["events"]):
        table = light_table(scene)
        out["light_table"] = [
            None if table and kind + 1 not in table else [[k, v] for k, v in table.get(kind + 1, {}).items()]
            for kind in sorted(LIGHT_TYPES)
        ]
    if entries:
        out["environment"] = entries  # the importer wraps it with the environment name
    if material_table:
        out["materials"] = [m for _, m in material_table]  # level 11: indexed by geometry["material"]
    if animation and animation["events"]:
        out["animation"] = animation  # level 10: tracks of `entries` index animation["tracks"]
    return out


def _u8(value, what):
    if type(value) is not int or not 0 <= value <= 255:
        raise ValueError("invalid " + what)
    return value


def _i8(value, what):
    if type(value) is not int or not -128 <= value <= 127:
        raise ValueError("invalid " + what)
    return value


def _real(value, low, high, what):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError("invalid " + what)
    return struct.pack("<f", value)


def _rgba(value, limit=MAX_COLOR):
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise ValueError("invalid Chroma color")
    return b"".join(_real(v, 0.0, limit, "Chroma color component") for v in value)


def _colour_limit(version):
    return MAX_COLOR_V10 if version >= 8 else MAX_COLOR


def _bright(charts):
    """True when a colour exceeds 16 (level 10 only; needs BSDACHR8)."""
    def over(rgba):
        return isinstance(rgba, (list, tuple)) and any(type(v) in (int, float) and v > MAX_COLOR for v in rgba)
    for c in charts:
        for e in c.get("events") or []:
            gradient = e.get("gradient") or {}
            if over(e.get("rgba")) or over(gradient.get("start")) or over(gradient.get("end")):
                return True
        if any(over(r.get("rgba")) for key in ("notes", "walls") for r in c.get(key) or []):
            return True
    return False


def checksum(payload):
    value = 14695981039346656037
    for byte in payload:
        value = ((value ^ byte) * 1099511628211) & ((1 << 64) - 1)
    return value


def _v2_needed(charts):
    """True when any event carries ring/laser data (otherwise BSDACHR1 is written)."""
    return any(e.get("flags", FLAG_COLOR) != FLAG_COLOR or not _neutral(dict(
        step_mult=e.get("step_mult", 1.0), prop_mult=e.get("prop_mult", 1.0), speed_mult=e.get("speed_mult", 1.0)))
        for c in charts for e in c["events"])


def _event_v2(e, version=2):
    limit = _colour_limit(version)
    flags = e.get("flags", FLAG_COLOR)
    if type(flags) is not int or flags & ~(FLAG_MASK | FLAG_PROP_ID):
        raise ValueError("invalid Chroma event flags")
    out = struct.pack("<H", flags)
    out += _rgba(e["rgba"] if flags & FLAG_COLOR else [0.0, 0.0, 0.0, 0.0], limit)
    direction = e.get("direction", 0)
    if direction not in (0, 1) or type(direction) is not int or (not flags & FLAG_DIRECTION and direction):
        raise ValueError("invalid Chroma event direction")
    out += struct.pack("<B", direction)
    for flag, key, limit in ((FLAG_SPEED, "speed", MAX_EFFECT), (FLAG_STEP, "step", MAX_EFFECT),
                             (FLAG_PROP, "prop", MAX_EFFECT), (FLAG_ROTATION, "rotation", MAX_ROTATION)):
        value = e.get(key, 0.0)
        if not flags & flag and value != 0:
            raise ValueError("Chroma " + key + " without its flag")
        out += _real(value, -limit, limit, "Chroma " + key)
    for key in ("step_mult", "prop_mult", "speed_mult"):
        out += _real(e.get(key, 1.0), 0.0, MAX_MULT, "Chroma " + key)
    name = e.get("name", "").encode("ascii")
    if len(name) > MAX_NAME or bool(name) != bool(flags & FLAG_NAME) or any(not 0x20 <= c <= 0x7e or 0x41 <= c <= 0x5a for c in name):
        raise ValueError("invalid Chroma nameFilter")
    out += struct.pack("<B", len(name)) + name
    gradient = e.get("gradient")
    if bool(gradient) != bool(flags & FLAG_GRADIENT):
        raise ValueError("Chroma gradient without its flag")
    if gradient:
        easing = gradient["easing"]
        if type(easing) is not int or not 1 <= easing <= 31:
            raise ValueError("invalid Chroma gradient easing")
        duration = gradient["duration"]
        if type(duration) not in (int, float) or not 0.0 < duration <= MAX_GRADIENT:
            raise ValueError("invalid Chroma gradient duration")
        out += _rgba(gradient["start"], limit) + _rgba(gradient["end"], limit) + struct.pack("<f", duration) + struct.pack("<B", easing)
    return out


def _environment_block(block, version=3, materials=0):
    """BSDACHR3-9 environment block: scene name, then entries in file order. BSDACHR9: an entry
    with `geometry` has method 255 and no id; after its values u8 type, u8 material, u8 collision."""
    if not block:
        return struct.pack("<BI", 0, 0)
    name, entries = block.get("name"), block.get("entries")
    if (not isinstance(name, str) or not 1 <= len(name) <= MAX_ENV_NAME or not name.isascii()
            or any(not 0x20 <= ord(c) <= 0x7E for c in name)):
        raise ValueError("invalid Chroma environment name")
    if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_ENV_ENTRIES:
        raise ValueError("invalid Chroma environment entries")
    out = bytearray(struct.pack("<B", len(name)) + name.encode("ascii") + struct.pack("<I", len(entries)))
    geometries = 0
    for e in entries:
        geometry = e.get("geometry")
        if geometry is not None:
            geometries += 1
            if version < 9 or geometries > MAX_GEOMETRY or "method" in e or "id" in e or "duplicate" in e or e.get("components"):
                raise ValueError("invalid Chroma geometry entry")
            if not isinstance(geometry, dict) or set(geometry) != {"type", "material", "collision"}:
                raise ValueError("invalid Chroma geometry")
            kind, number, collision = geometry["type"], geometry["material"], geometry["collision"]
            if (type(kind) is not int or not 0 <= kind < len(GEOMETRY_TYPES) or type(number) is not int
                    or not 0 <= number < materials or type(collision) is not bool):
                raise ValueError("invalid Chroma geometry")
            tail = bytes([kind, number, int(collision)])
        else:
            method, ident = e.get("method"), e.get("id")
            if type(method) is not int or not 0 <= method < len(LOOKUP_METHODS):
                raise ValueError("invalid Chroma environment method")
            if not isinstance(ident, str) or not 1 <= len(ident) <= MAX_ENV_ID or any(not 0x20 <= ord(c) <= 0x7E for c in ident):
                raise ValueError("invalid Chroma environment id")
            if method == 0:
                additive_chroma_regex.check(ident)
            tail = b""
        fields = 0
        if "active" in e:
            if type(e["active"]) is not bool:
                raise ValueError("invalid Chroma environment active")
            fields |= ENV_HAS_ACTIVE | (ENV_ACTIVE if e["active"] else 0)
        values = b""
        for field in ENV_FIELDS:
            if field in e:
                vector = e[field]
                if not isinstance(vector, (list, tuple)) or len(vector) != 3:
                    raise ValueError("invalid Chroma environment " + field)
                fields |= ENV_FIELD_BITS[field]
                values += b"".join(_real(v, -MAX_ENV_VALUE, MAX_ENV_VALUE, "Chroma environment " + field) for v in vector)
        copies = b""
        if "duplicate" in e:
            count = e["duplicate"]
            if version < 4 or type(count) is not int or not 1 <= count <= MAX_DUPLICATE:
                raise ValueError("invalid Chroma environment duplicate")
            fields |= ENV_DUPLICATE
            copies = struct.pack("<B", count)
        ext, ext_values = 0, b""
        components = e.get("components") or {}
        if components:
            if version < 5 or not isinstance(components, dict):
                raise ValueError("Chroma environment components need a BSDACHR5 sidecar")
            light_keys = {LIGHT_COMPONENT + ".lightID", LIGHT_COMPONENT + ".type"}
            unknown = set(components) - {n + "." + k for n, k in ENV_EXT_ORDER} - light_keys
            if unknown:
                raise ValueError("invalid Chroma environment component " + sorted(unknown)[0])
            if version < 6 and set(components) & light_keys:
                raise ValueError("Chroma ILightWithId needs a BSDACHR6 sidecar")
            for name, key in ENV_EXT_ORDER:
                if name + "." + key in components:
                    ext |= ENV_EXT_BITS[(name, key)]
                    ext_values += _real(components[name + "." + key], -MAX_ENV_VALUE, MAX_ENV_VALUE, "Chroma " + name + "." + key)
            light, kind = components.get(LIGHT_COMPONENT + ".lightID"), components.get(LIGHT_COMPONENT + ".type")
            if light is not None:
                if not _light_key_ok(light):
                    raise ValueError("invalid Chroma ILightWithId.lightID")
                ext |= ENV_LIGHT_ID
                ext_values += struct.pack("<H", light)
            if kind is not None:
                if type(kind) is not int or kind not in LIGHT_TYPES:
                    raise ValueError("invalid Chroma ILightWithId.type")
                ext |= ENV_LIGHT_TYPE
                ext_values += struct.pack("<B", kind)
        tracks = e.get("tracks")
        if tracks is not None and version < 8:
            raise ValueError("Chroma environment tracks need a BSDACHR8 sidecar")
        if not (fields or ext or tracks or geometry) or set(e) - {
                "method", "id", "active", "duplicate", "components", "tracks", "geometry", *ENV_FIELDS}:
            raise ValueError("invalid Chroma environment entry")
        if geometry is not None:
            out += struct.pack("<B", ENV_METHOD_GEOMETRY)
        else:
            raw = ident.encode("ascii")
            out += struct.pack("<BH", method, len(raw)) + raw
        out += struct.pack("<B", fields) + copies
        out += (struct.pack("<B", ext) if version >= 5 else b"") + values + ext_values + tail
    return bytes(out)


def _materials_block(materials):
    """BSDACHR9: u8 n <= 64; per material u8 preset (0 Standard), u8 flags (1: rgba follows), [4 f32]."""
    materials = materials or []
    if not isinstance(materials, list) or len(materials) > MAX_MATERIALS:
        raise ValueError("invalid Chroma materials")
    out = bytearray(struct.pack("<B", len(materials)))
    for m in materials:
        if not isinstance(m, dict) or set(m) != {"preset", "color"} or type(m["preset"]) is not int or not 0 <= m["preset"] < len(MATERIAL_PRESETS):
            raise ValueError("invalid Chroma material")
        rgba = m["color"]
        if rgba is not None and (not isinstance(rgba, (list, tuple)) or len(rgba) != 4):
            raise ValueError("invalid Chroma material colour")
        out += bytes([m["preset"], 0 if rgba is None else 1])
        if rgba is not None:
            out += _rgba(list(rgba), MAX_COLOR_V10)
    return bytes(out)


def _chart(item, version=1):
    out = bytearray()
    limit = _colour_limit(version)
    events, notes, walls = item["events"], item["notes"], item["walls"]
    for rows in (events, notes, walls):
        if len(rows) > LIMIT:
            raise ValueError("too many Chroma records")
    out += struct.pack("<I", len(events))
    last = None
    for e in events:
        kind, index = _u8(e["type"], "event type"), e["index"]
        if type(index) is not int or not 1 <= index <= 0xFFFFFFFF:
            raise ValueError("invalid event index")
        if type(e["value"]) is not int or not -(2**31) <= e["value"] < 2**31:
            raise ValueError("invalid event value")
        time = _real(e["time"], 0.0, MAX_TIME, "event time")
        lights = e.get("lights", [])
        if len(lights) > MAX_LIGHTS or any(type(i) is not int or not 0 <= i <= 0xFFFF for i in lights):
            raise ValueError("invalid event lights")
        if last is not None and (
            kind < last[0] or (kind == last[0] and (index <= last[1] or e["time"] < last[2]))
        ):
            raise ValueError("events are not sorted by type, index and time")
        last = (kind, index, e["time"])
        out += struct.pack("<BI", kind, index) + time + struct.pack("<i", e["value"])
        out += _event_v2(e, version) if version >= 2 else _rgba(e["rgba"])
        out += struct.pack("<H", len(lights)) + b"".join(struct.pack("<H", i) for i in lights)
        props = e.get("prop_ids")
        if bool(props) != bool(e.get("flags", 0) & FLAG_PROP_ID) or (props and version < 7):
            raise ValueError("Chroma propID without its flag or BSDACHR7")
        if props:
            if len(props) > MAX_LIGHTS or any(type(i) is not int or not 0 <= i <= 0xFFFF for i in props):
                raise ValueError("invalid Chroma propID")
            out += struct.pack("<H", len(props)) + b"".join(struct.pack("<H", i) for i in props)
    out += struct.pack("<I", len(notes))
    previous = 0.0
    for n in notes:
        time = _real(n["time"], 0.0, MAX_TIME, "note time")
        if n["time"] < previous:
            raise ValueError("notes are not sorted by time")
        previous = n["time"]
        kind, ctype = n["kind"], n["color_type"]
        if type(ctype) is not int or type(kind) is not int or (
                (kind, ctype) != (BOMB_KIND, BOMB_COLOR_TYPE) and (ctype not in (0, 1) or kind not in (0, 1, 2))):
            raise ValueError("invalid note color type or kind")
        flags = n.get("flags", 0)
        has_rgba = "rgba" in n
        if (type(flags) is not int or flags & ~(NOTE_HAS_SPAWN | NOTE_SPAWN_ON) or (flags & NOTE_SPAWN_ON and not flags & NOTE_HAS_SPAWN)
                or not (has_rgba or flags)):
            raise ValueError("invalid Chroma note flags")
        if version < 7 and (flags or kind == BOMB_KIND):
            raise ValueError("Chroma bombs and spawn effects need a BSDACHR7 sidecar")
        out += time + bytes([_u8(n["x"], "note x"), _u8(n["y"], "note y"), ctype, kind])
        if version >= 7:
            out += bytes([flags | (NOTE_HAS_COLOR if has_rgba else 0)])
        if has_rgba:
            out += _rgba(n["rgba"], limit)
    out += struct.pack("<I", len(walls))
    previous = 0.0
    for w in walls:
        time = _real(w["time"], 0.0, MAX_TIME, "wall time")
        if w["time"] < previous:
            raise ValueError("walls are not sorted by time")
        previous = w["time"]
        # x/y are signed bytes: decorative walls outside the lanes (x = -1, 4) are legal.
        out += time + struct.pack("<bbBB", _i8(w["x"], "wall x"), _i8(w["y"], "wall y"), _u8(w["w"], "wall w"), _u8(w["h"], "wall h"))
        out += _real(w["duration"], -MAX_TIME, MAX_TIME, "wall duration") + _rgba(w["rgba"], limit)
    materials = item.get("materials") or []
    if materials and version < 9:
        raise ValueError("Chroma materials need a BSDACHR9 sidecar")
    if version >= 3:
        out += _environment_block(item.get("environment"), version, len(materials) if isinstance(materials, list) else 0)
    elif item.get("environment"):
        raise ValueError("Chroma environment needs a BSDACHR3 sidecar")
    if version >= 6:
        out += _light_table_block(item.get("light_table"))
    elif item.get("light_table") is not None:
        raise ValueError("Chroma light keys need a BSDACHR6 sidecar")
    if version >= 8:
        out += _animation_block(item.get("animation"), (item.get("environment") or {}).get("entries") or [], version)
    elif item.get("animation"):
        raise ValueError("Chroma animations need a BSDACHR8 sidecar")
    if version >= 9:
        out += _materials_block(materials)
    return bytes(out)


def _animation_block(animation, entries, version=8):
    """BSDACHR8: u16 tracks; per environment entry u8 n + n x u16 track; u32 events, each
    f32 time, u16 track, u8 prop, u8 flags (1 instant), f32 duration, u32 repeat, u8 easing,
    u16 points, then per point f32 t, 3 (position, localPosition, scale) or 4 (quaternion)
    f32 values and u8 easing. BSDACHR9: props 5-8 (fog) carry 1 f32 per point, and the
    block ends with u16 fog track (0xFFFF: none) + f32 AssignFogTrack time."""
    import additive_chroma_anim as anim
    names = (animation or {}).get("tracks") or []
    events = (animation or {}).get("events") or []
    fog = (animation or {}).get("fog")
    tracked = any(e.get("tracks") is not None for e in entries)
    if (bool(animation) != bool(events) or bool(events) != (tracked or fog is not None) or not isinstance(names, list)
            or (fog is not None and version < 9)):
        raise ValueError("Chroma environment tracks and animations need each other")
    props = len(ANIM_PROPERTIES) + (len(FOG_PROPERTIES) if version >= 9 else 0)
    fog_track = NO_FOG_TRACK
    if fog is not None:
        if not isinstance(fog, dict) or set(fog) != {"track", "time"} or type(fog["track"]) is not int or not 0 <= fog["track"] < len(names):
            raise ValueError("invalid Chroma fog track")
        fog_track = fog["track"]
    if events and not 1 <= len(names) <= anim.MAX_TRACKS:
        raise ValueError("invalid Chroma track count")
    out = bytearray(struct.pack("<H", len(names)))
    for e in entries:
        tracks = e.get("tracks") or []
        if ("tracks" in e and not tracks) or len(tracks) > anim.MAX_ENTRY_TRACKS or any(
                type(t) is not int or not 0 <= t < len(names) for t in tracks):
            raise ValueError("invalid Chroma environment tracks")
        out += struct.pack("<B", len(tracks)) + b"".join(struct.pack("<H", t) for t in tracks)
    if len(events) > anim.MAX_EVENTS:
        raise ValueError("too many Chroma animation events")
    out += struct.pack("<I", len(events))
    previous, total = 0.0, 0
    for e in events:
        time = _real(e["time"], 0.0, MAX_TIME, "Chroma animation time")
        if e["time"] < previous:
            raise ValueError("Chroma animation events are not sorted by time")
        previous = e["time"]
        track, prop, instant, repeat = e["track"], e["prop"], e["instant"], e["repeat"]
        if type(track) is not int or not 0 <= track < len(names):
            raise ValueError("invalid Chroma animation track")
        if type(prop) is not int or not 0 <= prop < props or type(instant) is not bool:
            raise ValueError("invalid Chroma animation property")
        if (prop >= len(ANIM_PROPERTIES)) != (track == fog_track):
            raise ValueError("Chroma fog properties belong to the fog track only")
        low = 0.0 if instant else 1e-9
        duration = _real(e["duration"], low, MAX_TIME, "Chroma animation duration")
        if type(repeat) is not int or not 0 <= repeat <= anim.MAX_REPEAT:
            raise ValueError("invalid Chroma animation repeat")
        points = e["points"]
        if not isinstance(points, list) or not 1 <= len(points) <= anim.MAX_POINTS_EVENT:
            raise ValueError("invalid Chroma animation points")
        total += len(points)
        if total > anim.MAX_POINTS:
            raise ValueError("too many Chroma animation points")
        out += time + struct.pack("<HBB", track, prop, int(instant)) + duration
        out += struct.pack("<IB", repeat, _easing_id(e["easing"])) + struct.pack("<H", len(points))
        size, last = (4 if prop in anim.ROTATIONS else 1 if prop >= len(ANIM_PROPERTIES) else 3), 0.0
        for point in points:
            if not isinstance(point, (list, tuple)) or len(point) != 3:
                raise ValueError("invalid Chroma animation point")
            t, values, easing = point
            out += _real(t, last, 1.0, "Chroma animation point time")
            last = t
            if not isinstance(values, (list, tuple)) or len(values) != size:
                raise ValueError("invalid Chroma animation point value")
            out += b"".join(_real(v, -MAX_ENV_VALUE, MAX_ENV_VALUE, "Chroma animation point value") for v in values)
            if size == 4 and abs(math.sqrt(sum(v * v for v in values)) - 1.0) > 1e-3:
                raise ValueError("Chroma animation rotation is not a unit quaternion")
            out += struct.pack("<B", _easing_id(easing))
    if version >= 9:
        out += struct.pack("<H", fog_track) + _real(fog["time"] if fog else 0.0, 0.0, MAX_TIME, "Chroma fog time")
    return bytes(out)


def _easing_id(value):
    if type(value) is not int or not 1 <= value <= 31:
        raise ValueError("invalid Chroma easing")
    return value


def _light_table_block(table):
    """BSDACHR6: u8 keys; with keys, per light type 0-4 u16 n (TABLE_ABSENT: no such
    lightsID in the table) and n x (u16 key, u16 index) in Chroma's insertion order."""
    if table is None:
        return struct.pack("<B", 0)
    if not isinstance(table, list) or len(table) != len(LIGHT_TYPES):
        raise ValueError("invalid Chroma light table")
    out = bytearray(struct.pack("<B", 1))
    for pairs in table:
        if pairs is None:
            out += struct.pack("<H", TABLE_ABSENT)
            continue
        if not isinstance(pairs, list) or len(pairs) > MAX_LIGHTS:
            raise ValueError("invalid Chroma light table")
        seen = set()
        out += struct.pack("<H", len(pairs))
        for pair in pairs:
            if (not isinstance(pair, (list, tuple)) or len(pair) != 2 or any(type(v) is not int or not 0 <= v <= 0xFFFF for v in pair)
                    or pair[0] in seen):
                raise ValueError("invalid Chroma light table entry")
            seen.add(pair[0])
            out += struct.pack("<HH", *pair)
    return bytes(out)


def encode(level_id, charts):
    """Deterministic file bytes; every format limit raises ValueError."""
    if not isinstance(level_id, str) or not _ID.fullmatch(level_id):
        raise ValueError("invalid Chroma level ID")
    if not isinstance(charts, list) or not 1 <= len(charts) <= MAX_CHARTS:
        raise ValueError("Chroma sidecar needs 1..25 charts")
    blocks = [c.get("environment") for c in charts]
    entries = [e for b in blocks if isinstance(b, dict) for e in b.get("entries") or [] if isinstance(e, dict)]
    copies = any("duplicate" in e for e in entries)
    components = any(e.get("components") for e in entries)
    lights = any(c.get("light_table") is not None for c in charts) or any(
        k.startswith(LIGHT_COMPONENT + ".") for e in entries for k in (e.get("components") or {}))
    level9 = any(n.get("kind") == BOMB_KIND or n.get("flags") for c in charts for n in c.get("notes") or []) or any(
        e.get("prop_ids") or e.get("flags", 0) & FLAG_PROP_ID for c in charts for e in c.get("events") or [])
    animated = any(c.get("animation") for c in charts) or any(e.get("tracks") is not None for e in entries)
    level11 = any(c.get("materials") for c in charts) or any("geometry" in e for e in entries) or any(
        (c.get("animation") or {}).get("fog") is not None for c in charts)
    version = (9 if level11 else 8 if animated or _bright(charts) else 7 if level9 else 6 if lights else 5 if components else 4 if copies else 3 if any(blocks)
               else 2 if _v2_needed(charts) else 1)
    seen, body = set(), bytearray()
    ident = level_id.encode("ascii")
    body += struct.pack("<I", len(ident)) + ident + struct.pack("<I", len(charts))
    for item in charts:
        mode, difficulty = item["mode"], item["difficulty"]
        if type(mode) is not int or not 0 <= mode <= 4 or type(difficulty) is not int or not 0 <= difficulty <= 4:
            raise ValueError("invalid Chroma chart mode or difficulty")
        if (mode, difficulty) in seen:
            raise ValueError("duplicate Chroma chart")
        seen.add((mode, difficulty))
        body += bytes([mode, difficulty]) + _chart(item, version)
    magic = {1: MAGIC, 2: MAGIC_V2, 3: MAGIC_V3, 4: MAGIC_V4, 5: MAGIC_V5, 6: MAGIC_V6, 7: MAGIC_V7, 8: MAGIC_V8, 9: MAGIC_V9}[version]
    data = magic + struct.pack("<IQ", len(body), checksum(body)) + bytes(body)
    if len(data) > MAX_BYTES:
        raise ValueError("Chroma sidecar exceeds 16 MiB")
    return data


def sidecar_path(api, level_id):
    return api.BASE + "/" + level_id + "-chroma.bin"


def publish(ftp, api, level_id, content, run):
    """Closed-title stage/readback/rename, like score_source.publish.

    Returns True when this call created the file (the caller may then undo it),
    False when identical bytes were already there. Never overwrites other bytes.
    """
    path = sidecar_path(api, level_id)
    api.closed(ftp)
    existing = api.read(ftp, path, MAX_BYTES + 1, missing=True)
    if existing is not None:
        if existing != content:
            raise ValueError("conflicting Chroma sidecar; refusing overwrite")
        return False
    staged = api.stage(ftp, path, content, run)
    api.closed(ftp)
    if api.read(ftp, path, MAX_BYTES + 1, missing=True) is not None:
        raise ValueError("Chroma sidecar appeared concurrently")
    ftp.rename(staged, path)
    if api.read(ftp, path, MAX_BYTES + 1) != content:
        raise ValueError("Chroma sidecar final readback mismatch")
    return True


def discard(ftp, api, level_id, content):
    """Best-effort undo of a sidecar this run created; deletes only the exact bytes."""
    path = sidecar_path(api, level_id)
    try:
        api.closed(ftp)
        if api.read(ftp, path, MAX_BYTES + 1, missing=True) == content:
            ftp.delete(path)
    except Exception:
        pass  # Preserve the original failure; an orphan sidecar is inert without a library entry.

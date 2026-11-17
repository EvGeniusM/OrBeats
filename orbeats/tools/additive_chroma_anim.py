"""Chroma level 10 (group C, C1): `AnimateTrack` events on environment tracks -> keyframes.

The importer turns each event into keyframes the plugin interpolates itself (Heck
`CoroutineEventManager`/`PointDefinition`): time and duration in seconds, V2 positions in
metres, rotations as unit quaternions (Unity `Quaternion.Euler`, x, y, z, w). One record per
(track, property); anything outside the supported subset is a ValueError (strict refusal).
"""
import math

import additive_chroma as chroma

MAX_TRACKS = 4096
MAX_EVENTS = 20000
MAX_POINTS_EVENT = 1024
MAX_POINTS = 200000
MAX_ENTRY_TRACKS = 8
MAX_TRACK_NAME = 256
MAX_REPEAT = 0xFFFFFFFF
MAX_CONCURRENT = 512  # simultaneous (track, property) x entries; spec C1, tuned on hardware
ROTATIONS = (2, 3)  # rotation, localRotation in chroma.ANIM_PROPERTIES


def euler(x, y, z):
    """Unity Quaternion.Euler(x, y, z) in degrees: z, then x, then y (q = qy * qx * qz)."""
    hx, hy, hz = (math.radians(a) / 2 for a in (x, y, z))
    cx, sx, cy, sy, cz, sz = math.cos(hx), math.sin(hx), math.cos(hy), math.sin(hy), math.cos(hz), math.sin(hz)
    return (cy * sx * cz + sy * cx * sz,
            sy * cx * cz - cy * sx * sz,
            cy * cx * sz - sy * sx * cz,
            cy * cx * cz + sy * sx * sz)


def entry_tracks(value):
    """Track names of an environment entry (`track`/`_track`: a name or a list of at most 8)."""
    names = [value] if isinstance(value, str) else value
    if (not isinstance(names, list) or not 1 <= len(names) <= MAX_ENTRY_TRACKS
            or any(not isinstance(n, str) or not 1 <= len(n) <= MAX_TRACK_NAME for n in names)):
        raise ValueError("invalid Chroma environment track")
    return list(names)


def _value(raw, what):
    number = float(chroma._number(raw, what))
    if not abs(number) <= chroma.MAX_ENV_VALUE:  # also refuses NaN
        raise ValueError(what + " out of range")
    return number


def _easing(name, what):
    if name not in chroma.EASINGS:
        raise ValueError("unsupported Chroma easing in " + what)
    return chroma.EASINGS[name]


def _points(raw, prop, legacy, definitions, what):
    if isinstance(raw, str):
        if raw not in definitions:
            raise ValueError("unknown Chroma point definition " + repr(raw))
        raw = definitions[raw]
    if not isinstance(raw, list) or not raw:
        raise ValueError("invalid Chroma points in " + what)
    if not isinstance(raw[0], list):
        raw = [list(raw) + [0]]  # short form [x, y, z]: one point at t = 0
        if len(raw[0]) != 4:
            raise ValueError("invalid Chroma points in " + what)
    if len(raw) > MAX_POINTS_EVENT:
        raise ValueError("too many Chroma points in " + what)
    scale = chroma.NOTE_LINES_DISTANCE if legacy and prop in (0, 1) else 1.0
    out, last = [], 0.0
    for point in raw:
        if not isinstance(point, list) or len(point) not in (4, 5):
            raise ValueError("invalid Chroma point in " + what)
        values = [_value(v, "Chroma point in " + what) for v in point[:3]]
        t = _value(point[3], "Chroma point time in " + what)
        if not last <= t <= 1.0:
            raise ValueError("Chroma point times must rise within 0..1 in " + what)
        last = t
        easing = _easing(point[4], what) if len(point) == 5 else 1
        vector = tuple(euler(*values)) if prop in ROTATIONS else tuple(v * scale for v in values)
        out.append((t, vector, easing))
    return out


def _definitions(custom, legacy):
    raw = custom.get("_pointDefinitions" if legacy else "pointDefinitions")
    if raw is None:
        return {}
    if legacy:
        if not isinstance(raw, list) or any(not isinstance(d, dict) or set(d) != {"_name", "_points"}
                                            or not isinstance(d["_name"], str) for d in raw):
            raise ValueError("invalid Chroma _pointDefinitions")
        return {d["_name"]: d["_points"] for d in raw}
    if not isinstance(raw, dict) or any(not isinstance(k, str) for k in raw):
        raise ValueError("invalid Chroma pointDefinitions")
    return raw


def animations(chart, seconds, entries):
    """Keyframed `AnimateTrack` events of the chart; `entries`: chroma.environment(chart, 10).

    Numbers the entries' tracks in place (`tracks: [int]`); with no event left, the tracks
    are removed again and entries that only carried a track are dropped."""
    legacy = chroma.is_v2(chart)
    custom = chroma._custom(chart, legacy)
    names = []
    for entry in entries:
        for name in entry.get("tracks", ()):
            if name not in names:
                names.append(name)
    if len(names) > MAX_TRACKS:
        raise ValueError("too many Chroma tracks")
    index = {name: i for i, name in enumerate(names)}
    definitions = _definitions(custom, legacy)
    raw_events = custom.get("_customEvents" if legacy else "customEvents") or []
    if not isinstance(raw_events, list):
        raise ValueError("invalid Chroma customEvents")
    time_key, data_key = ("_time", "_data") if legacy else ("b", "d")
    prefix = "_" if legacy else ""
    events = []
    for raw in raw_events:
        data = raw.get(data_key) if isinstance(raw, dict) else None
        if not isinstance(data, dict):
            raise ValueError("invalid Chroma custom event")
        beat = float(chroma._number(raw.get(time_key, 0), "Chroma custom event time"))
        tracks = data.get(prefix + "track")
        tracks = [tracks] if isinstance(tracks, str) else tracks
        if not isinstance(tracks, list) or not tracks or any(not isinstance(t, str) for t in tracks):
            raise ValueError("invalid Chroma custom event track")
        props = [(p, data[prefix + name]) for p, name in enumerate(chroma.ANIM_PROPERTIES) if prefix + name in data]
        if not props:
            raise ValueError("Chroma AnimateTrack without a property")
        duration_beats = float(chroma._number(data.get(prefix + "duration", 0), "Chroma custom event duration"))
        if not 0 <= duration_beats <= chroma.MAX_ENV_VALUE:
            raise ValueError("invalid Chroma custom event duration")
        easing = _easing(data[prefix + "easing"], "custom event") if prefix + "easing" in data else 1
        repeat = data.get("repeat", 0) if not legacy else 0
        if type(repeat) is not int or not 0 <= repeat <= MAX_REPEAT:
            raise ValueError("invalid Chroma custom event repeat")
        start = float(seconds(beat))
        # Heck: 60 * duration / current BPM (the BPM in force from this beat on).
        duration = duration_beats * (float(seconds(beat + 1e-3)) - start) * 1000.0
        parsed = [(p, _points(value, p, legacy, definitions, "AnimateTrack." + chroma.ANIM_PROPERTIES[p]))
                  for p, value in props]
        for name in tracks:
            if name not in index:
                continue  # Heck: a track without objects does nothing
            for p, points in parsed:
                instant = duration_beats == 0 or len(points) == 1
                if not instant and not 0 < duration <= chroma.MAX_TIME:
                    raise ValueError("invalid Chroma custom event duration")
                events.append(dict(time=max(0.0, start), track=index[name], prop=p, instant=instant,
                                   duration=0.0 if instant else duration, repeat=repeat, easing=easing, points=points))
    events.sort(key=lambda e: e["time"])
    if len(events) > MAX_EVENTS or sum(len(e["points"]) for e in events) > MAX_POINTS:
        raise ValueError("too many Chroma animation events")
    if not events:
        kept = []
        for entry in entries:
            entry.pop("tracks", None)
            if len(entry) > 2:
                kept.append(entry)
        entries[:] = kept
        return dict(tracks=[], events=[])
    for entry in entries:
        if "tracks" in entry:
            entry["tracks"] = [index[n] for n in entry["tracks"]]
    if max_concurrent(events, entries) > MAX_CONCURRENT:
        raise ValueError("too many simultaneous Chroma animations")
    return dict(tracks=names, events=events)


def max_concurrent(events, entries):
    """Largest number of running (track, property) animations at one time, each weighted by the
    entries on its track; a later event of the same (track, property) ends the previous one."""
    weight = {}
    for entry in entries:
        for track in set(entry.get("tracks", ())):
            weight[track] = weight.get(track, 0) + 1
    marks, nxt = [], {}
    for e in reversed(events):  # events are sorted by time
        key = (e["track"], e["prop"])
        if not e["instant"]:
            end = e["time"] + e["duration"] * (e["repeat"] + 1)
            if key in nxt:
                end = min(end, nxt[key])
            w = weight.get(e["track"], 0)
            if end > e["time"] and w:
                marks += [(e["time"], 1, w), (end, 0, -w)]
        nxt[key] = e["time"]
    best = level = 0
    for _, _, delta in sorted(marks):  # ends sort before starts at the same time
        level += delta
        best = max(best, level)
    return best

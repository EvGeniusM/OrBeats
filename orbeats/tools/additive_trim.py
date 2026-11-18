"""Data fixes applied before the strict validators (BeatSaver maps the importer used to refuse).

* Lighting/FX events after the end of the audio are dropped: on PC the level ends with the
  audio, so they never fire.
* Chroma ring values outside the plugin's bounds are brought inside with the same in-game
  result: `speed` beyond +-100000 (already instant), `direction` other than 0/1 (Heck turns
  right only for 1), `rotation` beyond +-3600 (split into parts 50 ms apart, same final angle).

Every function returns its input object unchanged when nothing applies, so untouched maps
import byte for byte as before.
"""

from __future__ import annotations

import bisect
import copy
import math

from additive_lighting import is_basic_light_event_type

MAX_RING_SPEED = 100000.0
MAX_RING_ROTATION = 3600.0
SPLIT_STEP_SECONDS = 0.05

DROPPED_NOTE = "Dropped {} lighting/FX events after the end of the audio (never shown in game)"
SPEED_NOTE = "Ring speed above 100000 clamped (already instant)"
SPLIT_NOTE = "Ring rotation above 3600° split into {} events 50 ms apart (same final angle)"


def _num(value):
    return type(value) in (int, float) and math.isfinite(value)


def _beat(entry, key):
    value = entry.get(key, 0) if isinstance(entry, dict) else None
    return value if _num(value) else None


def _after(entry, key, maxbeat, base=0):
    beat = _beat(entry, key)
    return beat is not None and base + beat > maxbeat


def end_beat(tempo, seconds):
    """Beat at `seconds` on the authored tempo map (`Tempo.beats/seconds/bpms`)."""
    i = bisect.bisect_right(tempo.seconds, seconds) - 1
    return tempo.beats[i] + (seconds - tempo.seconds[i]) * tempo.bpms[i] / 60


def _boxes(groups, maxbeat, event_key, absolute):
    """(kept groups, dropped count) for box groups; `absolute(group, event)` -> beat or None."""
    if not isinstance(groups, list):
        return groups, 0
    out, dropped = [], 0
    for group in groups:
        boxes = group.get("e", []) if isinstance(group, dict) else None
        if not isinstance(boxes, list) or any(not isinstance(b, dict) or not isinstance(b.get(event_key, []), list) for b in boxes):
            out.append(group)  # malformed: left for the validator
            continue
        if _after(group, "b", maxbeat):
            dropped += max(1, sum(len(b.get(event_key, [])) for b in boxes))
            continue
        kept_boxes, changed = [], False
        for box in boxes:
            events = box.get(event_key, [])
            kept = [e for e in events if not ((beat := absolute(group, e)) is not None and beat > maxbeat)]
            if len(kept) != len(events):
                dropped += len(events) - len(kept)
                changed = True
                if not kept:
                    continue
                box = dict(box, **{event_key: kept})
            kept_boxes.append(box)
        if not changed:
            out.append(group)
        elif kept_boxes:
            out.append(dict(group, e=kept_boxes))
    return out, dropped


def _relative(group, event):
    start, beat = _beat(group, "b"), _beat(event, "b")
    return None if start is None or beat is None else start + beat


def _filter(entries, drop):
    if not isinstance(entries, list):
        return entries, 0
    kept = [e for e in entries if not drop(e)]
    return kept, len(entries) - len(kept)


def trim_chart(chart, maxbeat):
    """V2/V3 chart without lighting/FX after `maxbeat` -> (chart, dropped count)."""
    if not isinstance(chart, dict):
        return chart, 0
    changes = {}
    if str(chart.get("_version", "")).startswith("2."):
        changes["_events"] = _filter(chart.get("_events"), lambda e: isinstance(e, dict)
                                     and is_basic_light_event_type(e.get("_type")) and _after(e, "_time", maxbeat))
    elif str(chart.get("version", "")).startswith("3."):
        changes["basicBeatmapEvents"] = _filter(chart.get("basicBeatmapEvents"), lambda e: isinstance(e, dict)
                                                and is_basic_light_event_type(e.get("et", 0)) and _after(e, "b", maxbeat))
        changes["colorBoostBeatmapEvents"] = _filter(chart.get("colorBoostBeatmapEvents"),
                                                     lambda e: isinstance(e, dict) and _after(e, "b", maxbeat))
        for key, events in (("lightColorEventBoxGroups", "e"), ("lightRotationEventBoxGroups", "l"),
                            ("lightTranslationEventBoxGroups", "l")):
            changes[key] = _boxes(chart.get(key), maxbeat, events, _relative)
        fx = chart.get("_fxEventsCollection", {})

        def fx_beat(group, ref):
            table = fx.get("_fl" if group.get("t", 0) == 1 else "_il", []) if isinstance(fx, dict) else []
            if type(ref) is not int or not isinstance(table, list) or not 0 <= ref < len(table):
                return None
            return _relative(group, table[ref])
        changes["vfxEventBoxGroups"] = _boxes(chart.get("vfxEventBoxGroups"), maxbeat, "l", fx_beat)
    dropped = sum(n for _, n in changes.values())
    if not dropped:
        return chart, 0
    return copy.deepcopy({**chart, **{key: value for key, (value, n) in changes.items() if n}}), dropped


def trim_lightshow(light, maxbeat):
    """V4 lightshow without events after `maxbeat` -> (lightshow, dropped count). Tables untouched."""
    if not isinstance(light, dict):
        return light, 0
    changes = {key: _filter(light.get(key), lambda e: isinstance(e, dict) and _after(e, "b", maxbeat))
               for key in ("basicEvents", "colorBoostEvents")}
    changes["eventBoxGroups"] = _boxes(light.get("eventBoxGroups"), maxbeat, "l", _relative)
    dropped = sum(n for _, n in changes.values())
    if not dropped:
        return light, 0
    return copy.deepcopy({**light, **{key: value for key, (value, n) in changes.items() if n}}), dropped


def _bpm_at(tempo, beat):
    return tempo.bpms[bisect.bisect_right(tempo.beats, beat) - 1]


def ring_fixes(chart, tempo, audio_seconds):
    """Chroma ring values brought into the plugin's bounds -> (chart, {"speed": n, "split": n}).

    Raises ValueError (self-explaining, for the install history) when a large rotation has no
    room for its parts before the next ring event or the end of the audio.
    """
    counts = {"speed": 0, "split": 0}
    if not isinstance(chart, dict):
        return chart, counts
    if str(chart.get("_version", "")).startswith("2."):
        list_key, beat_key, type_key, custom_key = "_events", "_time", "_type", "_customData"
        speed_keys, rot_key, dir_key = ("_speed", "_preciseSpeed"), "_rotation", "_direction"
        legacy = True
    elif str(chart.get("version", "")).startswith("3."):
        list_key, beat_key, type_key, custom_key = "basicBeatmapEvents", "b", "et", "customData"
        speed_keys, rot_key, dir_key = ("speed",), "rotation", "direction"
        legacy = False
    else:
        return chart, counts
    events = chart.get(list_key)
    if not isinstance(events, list):
        return chart, counts

    def kind(e):
        return e.get(type_key, None if legacy else 0) if isinstance(e, dict) else None

    def custom_of(e):
        c = e.get(custom_key)
        return c if isinstance(c, dict) else None

    # Pass 1: does anything apply? (keeps untouched charts the same object)
    def needs(e):
        c = custom_of(e) if kind(e) in (8, 9) else None
        if not c:
            return False
        if any(_num(c.get(k)) and abs(c[k]) > MAX_RING_SPEED for k in speed_keys):
            return True
        if kind(e) != 8:
            return False
        d = c.get(dir_key)
        r = c.get(rot_key)
        return (type(d) is int and d not in (0, 1)) or (_num(r) and abs(r) > MAX_RING_ROTATION)
    if not any(needs(e) for e in events):
        return chart, counts

    ring_beats = sorted(b for e in events if kind(e) == 8 and (b := _beat(e, beat_key)) is not None)
    out_events, split = [], False
    for e in events:
        if not needs(e):
            out_events.append(e)
            continue
        e = copy.deepcopy(e)
        c = e[custom_key]
        for k in speed_keys:
            if _num(c.get(k)) and abs(c[k]) > MAX_RING_SPEED:
                c[k] = math.copysign(MAX_RING_SPEED, c[k])
                counts["speed"] += 1
        if kind(e) != 8:
            out_events.append(e)
            continue
        if type(c.get(dir_key)) is int and c[dir_key] not in (0, 1):
            c[dir_key] = 0
        r = c.get(rot_key)
        if not (_num(r) and abs(r) > MAX_RING_ROTATION):
            out_events.append(e)
            continue
        if legacy and c.get("_reset") is True:
            del c[rot_key]  # a reset ignores the angle
            out_events.append(e)
            continue
        beat = _beat(e, beat_key)
        if beat is None or beat < 0:
            out_events.append(e)  # the validator refuses it
            continue
        n = math.ceil(abs(r) / MAX_RING_ROTATION)
        start = tempo.time(beat)
        last = start + (n - 1) * SPLIT_STEP_SECONDS
        # The next ring event at or after this one (itself excluded once).
        i = bisect.bisect_left(ring_beats, beat)
        following = ring_beats[i + 1] if i + 1 < len(ring_beats) else None
        reason = None
        if following is not None and tempo.time(following) <= last + 1e-9:
            reason = f"the next ring event is at {tempo.time(following):.2f} s"
        elif last > audio_seconds:
            reason = f"the audio ends at {audio_seconds:.2f} s"
        if reason:
            raise ValueError(f"Chroma ring rotation {r:g}° at {start:.2f} s needs {n} steps 50 ms apart, but {reason} "
                             "(OrBeats supports up to 3600° per ring event and splits larger turns)")
        step = math.copysign(MAX_RING_ROTATION, r)
        bpm = _bpm_at(tempo, beat)
        for k in range(n):
            part = copy.deepcopy(e)
            if k:
                part[beat_key] = beat + k * SPLIT_STEP_SECONDS * bpm / 60
            value = step if k < n - 1 else r - step * (n - 1)
            part[custom_key][rot_key] = int(value) if type(r) is int else value
            out_events.append(part)
        counts["split"] += n
        split = True
    if split:
        out_events.sort(key=lambda e: _beat(e, beat_key) or 0)
    out = dict(chart)
    out[list_key] = out_events
    return out, counts

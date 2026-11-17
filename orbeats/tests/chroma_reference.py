"""Reference Chroma sidecar shared by the Python and native format tests."""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "tools")))

import additive_chroma  # noqa: E402

LEVEL_ID = "bsd_additive_0123456789abcdef01234567"


def reference_sidecar() -> bytes:
    """One Standard (0) / Expert (3) chart: 3 events, 2 notes, 1 wall."""
    chart = {
        "mode": 0,
        "difficulty": 3,
        "events": [
            dict(type=1, index=1, time=1.0, value=1, rgba=[1.0, 0.0, 0.0, 1.0], lights=[]),
            dict(type=1, index=2, time=1.0, value=5, rgba=[0.0, 1.0, 0.0, 0.5], lights=[]),
            dict(type=4, index=1, time=2.5, value=3, rgba=[2.0, 2.0, 2.0, 1.0], lights=[]),
        ],
        "notes": [
            dict(time=1.0, x=1, y=0, color_type=0, kind=0, rgba=[0.0, 0.0, 1.0, 1.0]),
            dict(time=3.0, x=2, y=1, color_type=1, kind=1, rgba=[1.0, 1.0, 0.0, 1.0]),
        ],
        "walls": [dict(time=4.0, x=0, y=0, w=1, h=5, duration=2.0, rgba=[1.0, 0.0, 1.0, 1.0])],
    }
    return additive_chroma.encode(LEVEL_ID, [chart])


def reference_sidecar_v2() -> bytes:
    """Standard/Expert with level-2/3 records, read back by the native decoder test:
    light gradient (1,1) at 0.5 s, value 5;
    ring rotation (8,1) right, step 12.5, name "bigtracklanerings", step x2;
    ring zoom (9,1) step 0.5 speed 3; laser (12,1) coloured, locked, speed 7.25, direction 0."""
    def event(type, index, time, value, flags, rgba=None, **fields):
        base = dict(type=type, index=index, time=time, value=value, rgba=rgba or [0.0] * 4, lights=[], flags=flags,
                    direction=0, speed=0.0, step=0.0, prop=0.0, rotation=0.0, step_mult=1.0, prop_mult=1.0,
                    speed_mult=1.0, name="")
        base.update(fields)
        return base
    c = additive_chroma
    chart = dict(mode=0, difficulty=3, notes=[], walls=[], events=[
        # Level 3: light gradient red -> half-transparent blue, 0.75 s, OutQuad (6).
        event(1, 1, 0.5, 5, c.FLAG_GRADIENT, gradient=dict(start=[1.0, 0.0, 0.0, 1.0], end=[0.0, 0.0, 1.0, 0.5], duration=0.75, easing=6)),
        event(8, 1, 1.0, 0, c.FLAG_DIRECTION | c.FLAG_STEP | c.FLAG_NAME, direction=1, step=12.5, step_mult=2.0,
              name="bigtracklanerings"),
        event(9, 1, 1.0, 0, c.FLAG_STEP | c.FLAG_SPEED, step=0.5, speed=3.0),
        event(12, 1, 2.0, 4, c.FLAG_COLOR | c.FLAG_LOCK | c.FLAG_SPEED | c.FLAG_DIRECTION, rgba=[1.0, 0.0, 0.0, 1.0],
              speed=7.25, direction=0),
    ])
    return additive_chroma.encode(LEVEL_ID, [chart])


def reference_sidecar_v3() -> bytes:
    """Level 4: Standard/Expert keeps one coloured event (4,1) and changes FitBeatEnvironment:
    Regex "Spectrograms\\.\\[0\\]Spectrogram1$" off; Contains "NeonTube" scale 1.5, V2 position
    (0, 7, 0) lanes = (0, 4.2, 0) units, rotation z 90. Standard/Easy has no environment block."""
    c = additive_chroma
    entries = c.environment({"_version": "2.6.0", "_customData": {"_environment": [
        {"_id": r"Spectrograms\.\[0\]Spectrogram1$", "_lookupMethod": "Regex", "_active": False},
        {"_id": "NeonTube", "_lookupMethod": "Contains", "_scale": [1.5, 1.5, 1.5], "_position": [0, 7, 0], "_rotation": [0, 0, 90]},
    ]}})
    expert = dict(mode=0, difficulty=3, notes=[], walls=[], environment=dict(name="FitBeatEnvironment", entries=entries),
                  events=[dict(type=4, index=1, time=1.0, value=1, rgba=[0.0, 1.0, 0.0, 1.0], lights=[], flags=c.FLAG_COLOR)])
    easy = dict(mode=0, difficulty=0, notes=[], walls=[], events=[
        dict(type=1, index=1, time=1.0, value=1, rgba=[1.0, 0.0, 0.0, 1.0], lights=[], flags=c.FLAG_COLOR)])
    return additive_chroma.encode(LEVEL_ID, [easy, expert])


def reference_sidecar_v4() -> bytes:
    """Level 5: BigMirrorEnvironment, Standard/ExpertPlus. Entry 1 copies "[19]FrontLights.[0]NeonTube$"
    ten times (Regex, duplicate 10, nothing else); entry 2 is Exact "x" with duplicate 2,
    scale (2, 1, 2) and V2 position (0, 10, 0) lanes = (0, 6, 0) units."""
    c = additive_chroma
    entries = c.environment({"_version": "2.2.0", "_customData": {"_environment": [
        {"_id": r"\[19\]FrontLights\.\[0\]NeonTube$", "_lookupMethod": "Regex", "_duplicate": 10},
        {"_id": "x", "_lookupMethod": "Exact", "_duplicate": 2, "_scale": [2, 1, 2], "_position": [0, 10, 0]},
    ]}}, level=5)
    chart = dict(mode=0, difficulty=4, notes=[], walls=[], events=[], environment=dict(name="BigMirrorEnvironment", entries=entries))
    return additive_chroma.encode(LEVEL_ID, [chart])


def reference_sidecar_v5() -> bytes:
    """Level 7: FitBeatEnvironment, Standard/ExpertPlus. Entry 1 (Regex "Environment$") switches the
    object on and sets BloomFogEnvironment attenuation 0.0005, startY -100, height 50 (its `track`
    is a no-op); entry 2 (Contains "NeonTube") only sets TubeBloomPrePassLight colorAlphaMultiplier
    0.25 and bloomFogIntensityMultiplier 2."""
    c = additive_chroma
    entries = c.environment({"version": "3.3.0", "customData": {"environment": [
        {"id": "Environment$", "lookupMethod": "Regex", "active": True,
         "components": {"BloomFogEnvironment": {"attenuation": 0.0005, "startY": -100, "height": 50, "track": "fog"}}},
        {"id": "NeonTube", "lookupMethod": "Contains",
         "components": {"TubeBloomPrePassLight": {"colorAlphaMultiplier": 0.25, "bloomFogIntensityMultiplier": 2}}},
    ]}}, level=7)
    chart = dict(mode=0, difficulty=4, notes=[], walls=[], events=[], environment=dict(name="FitBeatEnvironment", entries=entries))
    return additive_chroma.encode(LEVEL_ID, [chart])


def reference_sidecar_v6() -> bytes:
    """Level 8: BigMirrorEnvironment, Standard/ExpertPlus. Entry 1 (Exact "NeonTube") renumbers the
    lights: ILightWithId lightID 100, type 2; entry 2 (Regex "Laser$") copies once with lightID 7.
    Type-1 events name keys 1 and 61 (a key of a copy), so the chart carries keys and BigMirror's
    stock table (5 light types)."""
    chart = {"version": "3.3.0", "basicBeatmapEvents": [
        {"b": 1, "et": 1, "i": 1, "customData": {"lightID": [1, 61]}}, {"b": 2, "et": 1, "i": 0}],
        "customData": {"environment": [
            {"id": "NeonTube", "lookupMethod": "Exact", "components": {"ILightWithId": {"lightID": 100, "type": 2}}},
            {"id": "Laser$", "lookupMethod": "Regex", "duplicate": 1, "components": {"ILightWithId": {"lightID": 7}}},
        ]}}
    records = additive_chroma.extract(chart, lambda beat: beat * 0.5, 8, "BigMirrorEnvironment")
    records["environment"] = dict(name="BigMirrorEnvironment", entries=records["environment"])
    return additive_chroma.encode(LEVEL_ID, [dict(mode=0, difficulty=4, **records)])


def reference_sidecar_v7() -> bytes:
    """Level 9: Standard/ExpertPlus, no environment. Notes: red bomb (1.0 s, x 3, y 1); bomb without a colour
    whose spawnEffect is true (1.5 s, x 1, y 0, flags 6); a blue note whose spawn effect is off (0.5 s, flags 2|1).
    Events: type 1 V2 `_propID` [2, 0] at 0.5 s (value 1), then a plain type-1 event at 1.0 s."""
    chart = {"_version": "2.2.0",
             "_notes": [{"_time": 2, "_lineIndex": 3, "_lineLayer": 1, "_type": 3, "_customData": {"_color": [1, 0, 0]}},
                        {"_time": 3, "_lineIndex": 1, "_lineLayer": 0, "_type": 3, "_customData": {"_disableSpawnEffect": False}},
                        {"_time": 1, "_lineIndex": 0, "_lineLayer": 2, "_type": 1, "_cutDirection": 0,
                         "_customData": {"_color": [0, 0, 1], "_disableSpawnEffect": True}}],
             "_events": [{"_time": 1, "_type": 1, "_value": 1, "_customData": {"_propID": [2, 0]}},
                         {"_time": 2, "_type": 1, "_value": 0}]}
    records = additive_chroma.extract(chart, lambda beat: beat * 0.5, 9)
    return additive_chroma.encode(LEVEL_ID, [dict(mode=0, difficulty=4, **records)])


PROP_NONE = -(2 ** 31)  # a light that is not a MonoBehaviour (or gone): in no group


def prop_groups(keys):
    """Chroma LightColorizer.LightsPropagationGrouped: the group of each light is the order in which its
    key (round(world z), or 1000 + ring index) first appears; PROP_NONE lights get no group (0xFFFF)."""
    order, out = {}, []
    for key in keys:
        if key == PROP_NONE:
            out.append(0xFFFF)
            continue
        out.append(order.setdefault(key, len(order)))
    return out


def prop_group_cases(count=1000, seed=5):
    """Random light sets for the native grouping test: per set u16 n, n x f32 z, n x i32 ring (-1 none, -2 not a
    MonoBehaviour), n x u16 expected group. z values include exact halves (Mathf.RoundToInt rounds them to even)."""
    import random
    import struct
    rng = random.Random(seed)
    out = bytearray(struct.pack("<I", count))
    for _ in range(count):
        n = rng.randint(0, 64)
        zs, rings, keys = [], [], []
        for _ in range(n):
            z = struct.unpack("<f", struct.pack("<f", rng.choice([rng.uniform(-200, 200), rng.randint(-50, 50) + 0.5, float(rng.randint(-5, 5))])))[0]
            ring = rng.choice([-1, -1, -1, rng.randint(0, 15), -2])
            zs.append(z)
            rings.append(ring)
            keys.append(PROP_NONE if ring == -2 else 1000 + ring if ring >= 0 else round(z))   # Python round: half to even
        out += struct.pack("<H", n) + struct.pack("<%df" % n, *zs) + struct.pack("<%di" % n, *rings)
        out += struct.pack("<%dH" % n, *prop_groups(keys))
    return bytes(out)


def reference_sidecar_v8() -> bytes:
    """Level 10: BTSEnvironment, Standard/ExpertPlus, V3, 120 BPM. Entries: 1 (Regex "Door$") sets scale
    [0, 0, 0] and is on track "logo"; 2 (Exact "Glow") only carries tracks ["glow", "logo"].
    One type-0 event at 0.5 s colours light alpha 20 (> 16: BSDACHR8 only).
    Animation (tracks logo 0, glow 1), in time order:
      0.0 s logo position instant [0, 1, 2] (beat -1 is clamped);
      0.5 s logo rotation, 2 s, easeInQuad, points (0, Euler(0, 0, 0)) and (1, Euler(0, 90, 0), easeOutCubic);
      1.0 s glow scale, 1 s, repeat 2, points (0, [1, 1, 1]), (0.5, [2, 2, 2], easeInOutBack), (1, [1, 1, 1])."""
    chart = {"version": "3.3.0",
             "basicBeatmapEvents": [{"b": 1, "et": 0, "i": 1, "customData": {"color": [1, 0.5, 0, 20]}}],
             "customData": {
                 "environment": [{"id": "Door$", "lookupMethod": "Regex", "scale": [0, 0, 0], "track": "logo"},
                                 {"id": "Glow", "lookupMethod": "Exact", "track": ["glow", "logo"]}],
                 "customEvents": [
                     {"b": 2, "t": "AnimateTrack", "d": {"track": "glow", "duration": 2, "repeat": 2,
                                                         "scale": [[1, 1, 1, 0], [2, 2, 2, 0.5, "easeInOutBack"], [1, 1, 1, 1]]}},
                     {"b": 1, "t": "AnimateTrack", "d": {"track": "logo", "duration": 4, "easing": "easeInQuad",
                                                         "rotation": [[0, 0, 0, 0], [0, 90, 0, 1, "easeOutCubic"]]}},
                     {"b": -1, "t": "AnimateTrack", "d": {"track": "logo", "position": [0, 1, 2]}}]}}
    records = additive_chroma.extract(chart, lambda beat: beat * 0.5, 10)
    records["environment"] = dict(name="BTSEnvironment", entries=records["environment"])
    return additive_chroma.encode(LEVEL_ID, [dict(mode=0, difficulty=4, **records)])


# ── C1: AnimateTrack reference (Heck Easings.cs, PointDefinition, CoroutineEventManager) ──────────────
import math as _m
import struct as _s

_HALFPI = _m.pi / 2


def _bounce_out(p):
    x = 121 / 16 * p * p
    x = min(x, 363 / 40 * (p - 6 / 11) ** 2 + 7 / 10)
    x = min(x, 4356 / 361 * (p - 179 / 220) ** 2 + 91 / 100)
    return min(x, 54 / 5 * (p - 19 / 20) ** 2 + 973 / 1000)


def _in_out_expo(p):
    if p > 1:
        return p
    p = p * 20 - 10
    s = 512 / 1023
    return 0.5 - (s - s * 2 ** p) if p < 0 else 0.5 + (s - s * 2 ** -p)


def _in_out_quart(p):
    f = p - 0.5; x = abs(f)
    t = x * -8 + 16; t = t * x - 12; t = t * x + 4
    return t * f + 0.5


def _in_out_quint(p):
    f = p - 0.5; x = abs(f)
    t = x * 16 - 40; t = t * x + 40; t = t * x - 20; t = t * x + 5
    return t * f + 0.5


def _back(f):
    return f ** 3 - f * _m.sin(f * _m.pi)


_EPS = 1.401298464324817e-45  # C# float.Epsilon (Math.Max(Math.Epsilon, ...))
_EASE = {
    1: lambda p: p,
    2: lambda p: 1 - _m.cos(_HALFPI * p), 3: lambda p: _m.sin(p * _HALFPI), 4: lambda p: _m.sin(_HALFPI * p) ** 2,
    5: lambda p: p * p, 6: lambda p: (2 - p) * p,
    7: lambda p: ((p - 0.5) - (p - 0.5) * abs(p - 0.5)) * 2 + 0.5,
    8: lambda p: p ** 3, 9: lambda p: 1 - (1 - p) ** 3,
    10: lambda p: ((((4 * abs(p - 0.5)) - 6) * abs(p - 0.5)) + 3) * (p - 0.5) + 0.5,
    11: lambda p: p ** 4, 12: lambda p: 1 - (1 - p) ** 4, 13: _in_out_quart,
    14: lambda p: p ** 5, 15: lambda p: 1 - (1 - p) ** 5, 16: _in_out_quint,
    17: lambda p: p if p <= 0 else 2 ** (10 * p) / 1023 - 1 / 1023,
    18: lambda p: p if p > 1 else 1024 / 1023 - 1024 / 1023 * 2 ** (-10 * p),
    19: _in_out_expo,
    20: lambda p: 1 - _m.sqrt(max(_EPS, 1 - p * p)), 21: lambda p: _m.sqrt(max(_EPS, (2 - p) * p)),
    22: lambda p: 0.5 - _m.sqrt(max(_EPS, 0.25 - p * p)) if p < 0.5 else 0.5 + _m.sqrt(max(_EPS, 0.25 - (p - 1) ** 2)),
    23: _back, 24: lambda p: 1 - _back(1 - p),
    25: lambda p: 0.5 * _back(2 * p) if p < 0.5 else 0.5 * (1 - _back(1 - (2 * p - 1))) + 0.5,
    26: lambda p: _m.sin(13 * _HALFPI * p) * 2 ** (10 * (p - 1)),
    27: lambda p: _m.sin(-13 * _HALFPI * (p + 1)) * 2 ** (-10 * p) + 1,
    28: lambda p: (0.5 * _m.sin(13 * _HALFPI * (2 * p)) * 2 ** (10 * (2 * p - 1)) if p < 0.5
                   else 0.5 * (_m.sin(-13 * _HALFPI * (2 * p)) * 2 ** (-10 * (2 * p - 1)) + 2)),
    29: lambda p: 1 - _bounce_out(1 - p), 30: _bounce_out,
    31: lambda p: 0.5 * (1 - _bounce_out(1 - p * 2)) if p < 0.5 else 0.5 * _bounce_out(p * 2 - 1) + 0.5,
}


def ease(easing, p):
    return _EASE[easing](p)


def slerp_unclamped(a, b, t):
    """Unity Quaternion.SlerpUnclamped: shortest arc, t not clamped."""
    dot = sum(x * y for x, y in zip(a, b))
    if dot < 0:
        b, dot = tuple(-v for v in b), -dot
    if dot > 0.9999995:
        q = tuple(x + (y - x) * t for x, y in zip(a, b))
    else:
        theta = _m.acos(min(1.0, dot))
        wa, wb = _m.sin((1 - t) * theta) / _m.sin(theta), _m.sin(t * theta) / _m.sin(theta)
        q = tuple(wa * x + wb * y for x, y in zip(a, b))
    n = _m.sqrt(sum(v * v for v in q))
    return tuple(v / n for v in q)


def interpolate(points, t, rotation):
    """Heck PointDefinition.Interpolate: clamp to the first/last point; between l and r the time is
    normalised and eased by r's easing; LerpUnclamped / SlerpUnclamped."""
    if t <= points[0][0]:
        return tuple(points[0][1])
    if t >= points[-1][0]:
        return tuple(points[-1][1])
    r = next(i for i, p in enumerate(points) if p[0] > t)
    (lt, lv, _), (rt, rv, re) = points[r - 1], points[r]
    f = ease(re, (t - lt) / (rt - lt))
    return slerp_unclamped(lv, rv, f) if rotation else tuple(x + (y - x) * f for x, y in zip(lv, rv))


def anim_values(events, now):
    """{(track, prop): value} at `now`, history-free: the last event of each (track, prop) with time <= now."""
    last = {}
    for e in events:
        if e["time"] <= now:
            last[(e["track"], e["prop"])] = e
    out = {}
    for key, e in last.items():
        rotation = e["prop"] in (2, 3)
        cycles = 0.0 if e["instant"] else (now - e["time"]) / e["duration"]
        if e["instant"] or cycles >= e["repeat"] + 1:
            out[key] = interpolate(e["points"], ease(e["easing"], 1.0), rotation)
        else:
            out[key] = interpolate(e["points"], ease(e["easing"], cycles - _m.floor(cycles)), rotation)
    return out


ANIM_SCENARIOS = {
    # name: (custom events, environment tracks, query times in seconds); 120 BPM, so beat = 2 x seconds.
    "segments": ([{"b": 1, "t": "AnimateTrack", "d": {"track": "a", "duration": 4, "easing": "easeInOutQuad", "position": [
        [0, 0, 0, 0], [1, 2, 3, 0.25, "easeOutBounce"], [-1, 0, 5, 0.75, "easeInElastic"], [2, 2, 2, 1, "easeInOutExpo"]]}}],
        ["a"], [0.1, 0.5, 0.6, 0.9, 1.0, 1.37, 1.8, 2.2, 2.49, 2.6, 10.0]),
    "repeat": ([{"b": 0, "t": "AnimateTrack", "d": {"track": "a", "duration": 2, "repeat": 2, "scale": [[1, 1, 1, 0], [3, 2, 1, 1]]}}],
        ["a"], [0.25, 0.5, 1.25, 1.5, 2.75, 3.1, 3.5, 7.0]),
    "interrupt": ([{"b": 0, "t": "AnimateTrack", "d": {"track": "a", "duration": 8, "position": [[0, 0, 0, 0], [8, 0, 0, 1]]}},
                   {"b": 2, "t": "AnimateTrack", "d": {"track": "a", "duration": 2, "position": [[0, 5, 0, 0], [0, 6, 0, 1]]}}],
        ["a"], [0.5, 0.99, 1.01, 1.5, 3.0, 5.0]),
    "instant_and_slerp": ([{"b": 0, "t": "AnimateTrack", "d": {"track": "a", "rotation": [0, 45, 0]}},
                           {"b": 2, "t": "AnimateTrack", "d": {"track": "a", "duration": 2, "rotation": [
                               [0, 0, 0, 0], [0, 170, 30, 1, "easeOutBack"]]}},
                           {"b": 2, "t": "AnimateTrack", "d": {"track": "b", "duration": 2, "easing": "easeInBack", "localRotation": [
                               [0, 0, 0, 0], [90, 0, 0, 1]]}}],
        ["a", "b"], [0.0, 0.5, 1.1, 1.3, 1.5, 1.7, 1.9, 2.5]),
    "past_events_apply_on_first_tick": ([
        {"b": -1, "t": "AnimateTrack", "d": {"track": "a", "position": [1, 1, 1]}},
        {"b": 1, "t": "AnimateTrack", "d": {"track": "a", "duration": 1, "scale": [[0, 0, 0, 0], [4, 4, 4, 1]]}},
        {"b": 6, "t": "AnimateTrack", "d": {"track": "b", "duration": 4, "repeat": 3, "localPosition": [[0, 0, 0, 0], [0, 0, 9, 1]]}}],
        ["a", "b"], [4.0, 4.5]),
    "start_mid_song": ([
        {"b": 0, "t": "AnimateTrack", "d": {"track": "a", "duration": 2, "repeat": 4, "position": [[0, 0, 0, 0], [0, 4, 0, 1]]}},
        {"b": 3, "t": "AnimateTrack", "d": {"track": "b", "duration": 40, "scale": [[1, 1, 1, 0], [5, 5, 5, 1, "easeInSine"]]}},
        {"b": 4, "t": "AnimateTrack", "d": {"track": "b", "duration": 1, "rotation": [[0, 0, 0, 0], [0, 0, 90, 1]]}}],
        ["a", "b"], [3.3, 3.4, 5.2, 6.0, 30.0]),
    # Level 11 (V2): fog scalars on the AssignFogTrack track; entry tracks ["a"] (no events on it).
    "fog_scalar": ([{"_time": 0, "_type": "AssignFogTrack", "_data": {"_track": "fog"}},
                    {"_time": 0, "_type": "AnimateTrack", "_data": {"_track": "fog", "_duration": 4, "_attenuation": [
                        [0.5, 0], [2, 1, "easeInOutExpo"]]}},
                    {"_time": 2, "_type": "AnimateTrack", "_data": {"_track": "fog", "_height": [-400]}},
                    {"_time": 4, "_type": "AnimateTrack", "_data": {"_track": "fog", "_duration": 2, "_startY": [
                        [0, 0], [100, 0.5, "easeOutQuad"], [50, 1]], "_offset": [3]}}],
        ["a"], [0.0, 0.5, 0.99, 1.0, 1.5, 2.2, 2.5, 3.5, 9.0]),
}


def anim_scenario(name):
    """(sidecar bytes, events) of a scenario: environment entry "X" on all its tracks."""
    events, tracks, _ = ANIM_SCENARIOS[name]
    if "_time" in events[0]:  # V2 (level 11: fog)
        chart = {"_version": "2.2.0", "_customData": {
            "_environment": [{"_id": "X", "_lookupMethod": "Exact", "_track": tracks}], "_customEvents": events}}
    else:
        chart = {"version": "3.3.0", "customData": {
            "environment": [{"id": "X", "lookupMethod": "Exact", "track": tracks}], "customEvents": events}}
    records = additive_chroma.extract(chart, lambda beat: beat * 0.5, 11)
    records["environment"] = dict(name="BTSEnvironment", entries=records["environment"])
    data = additive_chroma.encode(LEVEL_ID, [dict(mode=0, difficulty=4, **records)])
    return data, records["animation"]["events"]


def anim_cases() -> bytes:
    """Cases for tests/native/additive_chroma_anim_test.cpp: u32 n x (u8 easing, f32 t, f32 value); then u32
    scenarios, each u32 size + sidecar, u32 queries x (f32 now, u32 n x (u16 track, u8 prop, f32 x4 value))."""
    out = bytearray()
    rows = [(i, t) for i in range(1, 32) for t in (0.0, 0.1, 0.25, 0.5, 0.6, 0.75, 0.9, 1.0)]
    out += _s.pack("<I", len(rows))
    for i, t in rows:
        out += _s.pack("<Bff", i, t, ease(i, t))
    out += _s.pack("<I", len(ANIM_SCENARIOS))
    for name in ANIM_SCENARIOS:
        data, events = anim_scenario(name)
        times = ANIM_SCENARIOS[name][2]
        out += _s.pack("<I", len(data)) + data + _s.pack("<I", len(times))
        for now in times:
            values = sorted(anim_values(events, now).items())
            out += _s.pack("<fI", now, len(values))
            for (track, prop), v in values:
                v = tuple(v) + (0.0,) * (4 - len(v))
                out += _s.pack("<HB4f", track, prop, *v)
    return bytes(out)


def reference_sidecar_v9() -> bytes:
    """Level 11: BTSEnvironment, Standard/ExpertPlus, V2, 120 BPM. Materials: 0 "plain" (Standard, no
    colour), 1 inline (Standard, colour [1, 0, 0, 1]). Entries:
      0 Regex "Door$" active false;
      1 geometry Cube (3), material 0, no collision, position [1, 0, 0] (x 0.6: [0.6, 0, 0]), scale
        [2, 2, 2], track "box";
      2 geometry Sphere (0), material 1, collision, rotation [0, 90, 0].
    Animation (tracks box 0, fog 1), fog = track 1 assigned at 0.5 s (beat 1), in time order:
      0.0 s box position instant [0, 1, 0] (x 0.6: [0, 0.6, 0]);
      0.0 s fog attenuation (5) instant 0.0001;
      1.0 s fog height (8), 2 s, points (0, 0) and (1, 10, easeInQuad)."""
    chart = {"_version": "2.2.0",
             "_notes": [{"_time": 1, "_lineIndex": 1, "_lineLayer": 0, "_type": 0, "_cutDirection": 1}],
             "_customData": {
                 "_materials": {"plain": {"_shader": "Standard"}},
                 "_environment": [
                     {"_id": "Door$", "_lookupMethod": "Regex", "_active": False},
                     {"_geometry": {"_type": "Cube", "_material": "plain"}, "_position": [1, 0, 0],
                      "_scale": [2, 2, 2], "_track": "box"},
                     {"_geometry": {"_type": "Sphere", "_material": {"_shader": "Standard", "_color": [1, 0, 0, 1]},
                                    "_collision": True}, "_rotation": [0, 90, 0]}],
                 "_customEvents": [
                     {"_time": 2, "_type": "AnimateTrack",
                      "_data": {"_track": "fog", "_duration": 4, "_height": [[0, 0], [10, 1, "easeInQuad"]]}},
                     {"_time": 1, "_type": "AssignFogTrack", "_data": {"_track": "fog"}},
                     {"_time": 0, "_type": "AnimateTrack", "_data": {"_track": "box", "_position": [0, 1, 0]}},
                     {"_time": 0, "_type": "AnimateTrack", "_data": {"_track": "fog", "_attenuation": [0.0001]}}]}}
    records = additive_chroma.extract(chart, lambda beat: beat * 0.5, 11)
    records["environment"] = dict(name="BTSEnvironment", entries=records["environment"])
    return additive_chroma.encode(LEVEL_ID, [dict(mode=0, difficulty=4, **records)])

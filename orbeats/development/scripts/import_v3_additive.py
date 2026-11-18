#!/usr/bin/env python3
"""Exp310 offline vanilla V3 -> constant-tempo additive input; no FTP.
Bake supported BPM events into absolute note/light/wall times, preserving seconds
and both endpoints of walls/arcs. Reject chains/mod geometry rather than drop it.
Cosmetic colors/labels and editor metadata are not imported. Event boxes use
explicit reviewed Weave routing; other maps keep stock-environment fallback.
"""
import argparse
import bisect
import copy
import importlib.util
import json
import math
import subprocess
import tempfile
from pathlib import Path
from typing import Any

spec = importlib.util.spec_from_file_location('additive_prepare', Path(__file__).with_name('prepare_additive_bundle.py'))
assert spec is not None and spec.loader is not None
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)
spec_v2 = importlib.util.spec_from_file_location('additive_v2', Path(__file__).with_name('import_v2_additive.py'))
assert spec_v2 is not None and spec_v2.loader is not None
v2 = importlib.util.module_from_spec(spec_v2)
spec_v2.loader.exec_module(v2)


class Tempo:
    def __init__(self, base, events):
        self.base = prepare.finite(base, 'base BPM', 1, 1000)
        self.beats, self.seconds, self.bpms = [0.0], [0.0], [self.base]
        if not isinstance(events, list) or len(events) > 10000:
            raise ValueError('invalid BPM event list')
        last = -1
        for e in events:
            if not isinstance(e, dict) or set(e) - {'b', 'm'} or 'm' not in e:
                raise ValueError('invalid BPM event shape')
            b = prepare.finite(e.get('b', 0), 'BPM event beat', 0, 1000000)
            m = prepare.finite(e['m'], 'BPM event value', 1, 1000000)
            if b <= last:
                raise ValueError('BPM events must be strictly increasing')
            last = b
            if b == 0:
                self.bpms[0] = m
            else:
                t = self.time(b)
                self.beats.append(b); self.seconds.append(t); self.bpms.append(m)

    def time(self, beat):
        beat = prepare.finite(beat, 'beat position', 0, 1000000)
        i = bisect.bisect_right(self.beats, beat) - 1
        return self.seconds[i] + (beat - self.beats[i]) * 60 / self.bpms[i]

    def baked(self, beat):
        return self.time(beat) * self.base / 60


def convert_map(data, bpm):
    if not str(data.get('version', '')).startswith('3.'):
        raise ValueError('V3 beatmap required')
    supported = {'version', 'colorNotes', 'bombNotes', 'obstacles', 'basicBeatmapEvents', 'bpmEvents', 'sliders', 'colorBoostBeatmapEvents',
                 'lightColorEventBoxGroups', 'lightRotationEventBoxGroups'}
    empty_only = {'rotationEvents', 'burstSliders', 'waypoints',
                  'lightTranslationEventBoxGroups', 'vfxEventBoxGroups'}
    # Misplaced editor defaults are inert; never discard a real scheme/environment selection.
    for key in ('_beatmapColorSchemeIdx', '_environmentNameIdx'):
        if key in data and (type(data[key]) is not int or data[key] != 0):
            raise ValueError('unsupported chart-level presentation index: ' + key)
    known = supported | empty_only | {'customData', '_customData', '_fxEventsCollection',
                                      '_beatmapColorSchemeIdx', '_environmentNameIdx',
                                      'basicEventTypesWithKeywords', 'useNormalEventsAsCompatibleEvents'}
    # Info.dat difficulty fields some editors also copy into the chart (BeatSaver 3dbbe).
    # The game reads them only from Info; in a chart they are inert and are dropped.
    # Only the inert 0 default reaches here (checked above).
    stray = {k for k in ('_beatmapColorSchemeIdx', '_environmentNameIdx') if k in data}
    if stray:
        data = {k: v for k, v in data.items() if k not in stray}
    unknown = sorted(set(data) - known)
    if unknown:
        raise ValueError('unsupported V3 fields: ' + ', '.join(unknown))
    refused = sorted(k for k in empty_only if data.get(k))
    if refused:
        labels = {'burstSliders': 'burstSliders (chains)',
                  'rotationEvents': 'rotationEvents (rotating maps)'}
        raise ValueError('unsupported V3 features: ' + ', '.join(labels.get(k, k) for k in refused))
    data = copy.deepcopy(data)
    # Native JsonUtility supplies zero for omitted serialized scalar fields.
    defaults = {
        'colorNotes': dict.fromkeys(('b', 'x', 'y', 'c', 'd', 'a'), 0),
        'bombNotes': dict.fromkeys(('b', 'x', 'y'), 0),
        'obstacles': dict.fromkeys(('b', 'x', 'y', 'd', 'w', 'h'), 0),
        'basicBeatmapEvents': dict.fromkeys(('b', 'et', 'i', 'f'), 0),
        'sliders': dict.fromkeys(('b', 'c', 'x', 'y', 'd', 'mu', 'tb', 'tx', 'ty', 'tc', 'tmu', 'm'), 0),
    }
    for key, shape in defaults.items():
        entries = data.get(key, [])
        if not isinstance(entries, list) or len(entries) > 200000:
            raise ValueError('invalid bounded V3 ' + ('sliders (arcs)' if key == 'sliders' else key))
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict) or set(entry) - set(shape):
                raise ValueError('unsupported V3 ' + ('sliders (arcs)' if key == 'sliders' else key) + ' fields')
            entries[index] = dict(shape, **entry)
    prepare.validate_arcs(data.get('sliders', []), 1000000)
    if data.get('_customData'):
        raise ValueError('unsupported legacy custom data')
    custom = data.get('customData', {})
    if not isinstance(custom, dict) or set(custom) - {'lighter', 'time', 'bookmarks', 'bookmarksUseOfficialBpmEvents'}:
        raise ValueError('unsupported V3 custom/mod data')
    if 'bookmarks' in custom:
        v2.validate_bookmarks(custom['bookmarks'])
    if 'bookmarksUseOfficialBpmEvents' in custom and type(custom['bookmarksUseOfficialBpmEvents']) is not bool:
        raise ValueError('invalid editor bookmark timing flag')
    fx = data.get('_fxEventsCollection', {})
    if not isinstance(fx, dict) or set(fx) - {'_il', '_fl'} or any(fx.values()):
        raise ValueError('unsupported FX events')
    keywords = data.get('basicEventTypesWithKeywords', {})
    if keywords not in ({}, {'d': []}):
        raise ValueError('unsupported light keywords')
    if type(data.get('useNormalEventsAsCompatibleEvents', False)) is not bool:
        raise ValueError('invalid compatibility flag')
    tempo = Tempo(bpm, data.get('bpmEvents', []))
    from additive_lighting import boosts, constant_boxes, has_boxes, validate_boxes
    validate_boxes(data, 1000000)
    if has_boxes(data) and any(not math.isclose(rate, tempo.bpms[0], rel_tol=1e-8, abs_tol=1e-6) for rate in tempo.bpms):
        raise ValueError('event-box lighting with changing BPM is not yet supported; distribution timing must be preserved')
    out: dict[str, Any] = {'version': '3.3.0'}
    if 'useNormalEventsAsCompatibleEvents' in data:
        out['useNormalEventsAsCompatibleEvents'] = data['useNormalEventsAsCompatibleEvents']
    boost_events = boosts(data.get('colorBoostBeatmapEvents', []), 1000000)
    if boost_events:
        out['colorBoostBeatmapEvents'] = boost_events
        for event in out['colorBoostBeatmapEvents']:
            event['b'] = tempo.baked(event['b'])
    if has_boxes(data):
        out.update(constant_boxes(data, tempo.base / tempo.bpms[0]))
    for key in ('colorNotes', 'bombNotes', 'obstacles', 'basicBeatmapEvents', 'sliders'):
        entries = data.get(key, [])
        if not isinstance(entries, list) or len(entries) > 200000:
            raise ValueError('invalid bounded V3 entries')
        out[key] = copy.deepcopy(entries)
        for e in out[key]:
            if not isinstance(e, dict):
                raise ValueError('invalid V3 entry object')
            old = prepare.finite(e['b'], 'beat position', 0, 1000000)
            if key == 'sliders':
                e['tb'] = tempo.baked(e['tb'])
            if key == 'obstacles':
                duration = prepare.finite(e['d'], 'wall duration', 0, 1000000)
                e['d'] = tempo.baked(old + duration) - tempo.baked(old)
            e['b'] = tempo.baked(old)
    return out


# Shown to the player on PC (information/warnings) or offered for acceptance
# (SongCore/Heck `_settings`, e.g. "All effects"); never change gameplay. They are
# not installed and are named in the report.
DESCRIPTIVE_LISTS = ('_information', '_warnings')
MAX_DESCRIPTIVE = 4096


def descriptive(key, value):
    """Report line for an accepted descriptive key, or None when it is not one."""
    if key in DESCRIPTIVE_LISTS:
        if not isinstance(value, list) or len(value) > 32 or any(not isinstance(v, str) or len(v) > 500 for v in value):
            raise ValueError('invalid descriptive metadata: ' + key)
        return key + ': ' + ' | '.join(value)[:200] if value else None
    if key == '_settings':
        if not isinstance(value, dict) or len(json.dumps(value)) > MAX_DESCRIPTIVE:
            raise ValueError('invalid recommended settings')
        preset = (value.get('_playerOptions') or {}).get('_environmentEffectsFilterExpertPlusPreset') if isinstance(value.get('_playerOptions'), dict) else None
        hint = ' (recommends the All effects setting)' if preset == 'AllEffects' else ''
        return 'recommended player settings ignored' + hint
    return None


CINEMA_NOTE = 'Cinema suggestion ignored: the video is not shown on PS4'
VIVIFY_NOTE = 'Vivify ignored: its prefabs, materials and post-processing are not shown on PS4'
# Vivify custom events (Vivify README); they only drive the asset bundle, never notes or lights.
VIVIFY_EVENTS = frozenset(('SetMaterialProperty', 'SetGlobalProperty', 'Blit', 'CreateCamera', 'CreateScreenTexture',
                           'InstantiatePrefab', 'DestroyObject', 'SetAnimatorProperty', 'SetCameraProperty',
                           'AssignObjectPrefab', 'SetRenderingSettings', 'DeclareCullingTexture', 'DeclareRenderTexture',
                           'DestroyTexture'))
NJS_KEYS = (('noteJumpMovementSpeed', '_noteJumpMovementSpeed'), ('noteJumpStartBeatOffset', '_noteJumpStartBeatOffset'))


PRECISE_SPEED_NOTE = 'V3 preciseSpeed ignored (Chroma reads it only in V2 maps)'


def _note(notes, line):
    if notes is not None and line not in notes:
        notes.append(line)


def _finite_number(value):
    return type(value) in (int, float) and math.isfinite(value)


# Top-level V3 customData that editors leave behind and nothing reads (ChroMapper `t` cursor,
# BeatSaber Mapping Assistant scores, an empty-named object): dropped after a type check.
EDITOR_LEFTOVERS_V3 = (('t', _finite_number), ('MappingAssistantStore', lambda v: isinstance(v, dict)),
                       ('', lambda v: isinstance(v, dict)))


def _editor_leftovers_v3(chart, notes):
    """V3 only: drops editor data the game, Heck and SongCore never read; a wrong type is refused."""
    # Info.dat difficulty fields copied into the chart (official editor); the game reads them only from Info.
    for key in ('_beatmapColorSchemeIdx', '_environmentNameIdx'):
        if key in chart:
            if type(chart[key]) is not int or chart[key] < 0:
                raise ValueError('invalid editor metadata: ' + key)
            del chart[key]
    custom = chart.get('customData')
    if isinstance(custom, dict):
        for key, valid in EDITOR_LEFTOVERS_V3:
            if key in custom:
                if not valid(custom[key]):
                    raise ValueError('invalid editor metadata: ' + (key or '""'))
                del custom[key]
        # V2 spelling of the editor cursor/bookmarks: translated before the Chroma probe reads the keys;
        # next to the V3 spelling it is checked and dropped.
        legacy = {k: custom[k] for k in ('_time', '_bookmarks') if k in custom}
        if legacy:
            v2.validate_editor_metadata(legacy)
            for old, new in (('_time', 'time'), ('_bookmarks', 'bookmarks')):
                if old not in legacy:
                    continue
                if new not in custom:
                    value = legacy[old]
                    if old == '_bookmarks':
                        fields = {'_time': 'b', '_name': 'n', '_color': 'c'}
                        value = [{fields[k]: v for k, v in marker.items()} for marker in value]
                    custom[new] = value
                del custom[old]
    for event in chart.get('basicBeatmapEvents') or ():
        custom = event.get('customData') if isinstance(event, dict) else None
        if not isinstance(custom, dict):
            continue
        changed = False
        if 'preciseSpeed' in custom:
            # Heck reads `_preciseSpeed` only in V2 (Chroma CustomDataTypes.cs); on PC a V3 one does nothing.
            if not _finite_number(custom['preciseSpeed']):
                raise ValueError('invalid event custom data: preciseSpeed')
            del custom['preciseSpeed']
            _note(notes, PRECISE_SPEED_NOTE)
            changed = True
        if '' in custom:
            if not _finite_number(custom['']):
                raise ValueError('invalid event custom data: ""')
            del custom['']
            changed = True
        if changed and not custom:
            del event['customData']


def noop_custom(chart, diff, notes=None):
    """Removes, in place, custom data that changes nothing on PS4: Vivify events (noted) and a per-object
    NJS / start offset equal to the difficulty's own (ReMapper writes them on every object)."""
    if not isinstance(chart, dict):
        return chart
    legacy = '_version' in chart and 'version' not in chart
    if str(chart.get('version', '')).startswith('3.'):
        _editor_leftovers_v3(chart, notes)
    top = chart.get('_customData' if legacy else 'customData')
    events_key, type_key = ('_customEvents', '_type') if legacy else ('customEvents', 't')
    if isinstance(top, dict) and isinstance(top.get(events_key), list):
        kept = [e for e in top[events_key] if not (isinstance(e, dict) and e.get(type_key) in VIVIFY_EVENTS)]
        if len(kept) != len(top[events_key]):
            _note(notes, VIVIFY_NOTE)
            if kept: top[events_key] = kept
            else: del top[events_key]
    defaults = [(key, diff.get(info_key)) for key, info_key in NJS_KEYS]
    defaults = [(('_' + key) if legacy else key, value) for key, value in defaults
                if type(value) in (int, float) and math.isfinite(value)]
    lists = ('_notes', '_obstacles', '_sliders') if legacy else ('colorNotes', 'bombNotes', 'obstacles', 'sliders', 'burstSliders')
    custom_key = '_customData' if legacy else 'customData'
    for name in lists:
        for item in chart.get(name) or ():
            custom = item.get(custom_key) if isinstance(item, dict) else None
            if not isinstance(custom, dict):
                continue
            for key, value in defaults:
                if key in custom and type(custom[key]) in (int, float) and custom[key] == value:
                    del custom[key]
            if not custom:
                del item[custom_key]
    return chart


def cosmetic_only(custom, allowed, chroma_ok=False, notes=None):
    empty_lists = {'_requirements', '_suggestions'}
    empty_strings = {'_customEnvironment', '_customEnvironmentHash'}
    offsets = {'_editorOffset', '_editorOldOffset'}
    if not isinstance(custom, dict):
        raise ValueError('unsupported requirements/custom metadata')
    for key, value in custom.items():
        if key in {'_firstNoteBeat', '_introPadSeconds'} and key in allowed:
            if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 100000:
                raise ValueError('invalid descriptive timing annotation: ' + key)
            continue
        if key == 'editors' and key in allowed and not isinstance(value, dict):
            raise ValueError('invalid editor provenance metadata')
        if key == '_editorSettings' and key in allowed and not isinstance(value, dict):
            raise ValueError('invalid editor metadata: _editorSettings')  # editor UI state, dropped unparsed
        if key in allowed:
            continue
        if (key in ('suggestions', 'requirements') and isinstance(value, list)
                and all(isinstance(item, str) for item in value) and value in ([], custom.get('_' + key, []))):
            continue  # ChroMapper copy without `_`; SongCore reads only `_suggestions`/`_requirements`
        if key == '_colorRught':
            # Typo of `_colorRight` (BeatSaver 507b7): SongCore ignores it, so the scheme color stays, as on PC.
            from additive_presentation import color
            try:
                color(value)
            except ValueError as exc:
                raise ValueError('invalid editor metadata: _colorRught') from exc
            continue
        if key in DESCRIPTIVE_LISTS or key == '_settings':
            line = descriptive(key, value)
            if line and notes is not None and line not in notes:
                notes.append(line)
            continue
        if key in empty_lists and value == []:
            continue
        if key == '_assetBundle' and isinstance(value, dict) and value and all(
                isinstance(k, str) and type(v) is int for k, v in value.items()):
            _note(notes, VIVIFY_NOTE)  # Vivify bundle checksums per platform; the bundles are never installed
            continue
        if key in ('_requirements', '_suggestions') and isinstance(value, list):
            # Cinema (suggestion only) plays a video behind the map; Vivify (owner decision 2026-11-18) adds
            # prefabs/materials/post-processing. Both are left out with a note; the notes and lights still play.
            optional = {'Cinema': CINEMA_NOTE, 'Vivify': VIVIFY_NOTE} if key == '_suggestions' else {'Vivify': VIVIFY_NOTE}
            found = [item for item in value if item in optional]
            rest = [item for item in value if item not in optional]
            if found and (not rest or (chroma_ok and all(item == 'Chroma' for item in rest))):
                for item in found:
                    _note(notes, optional[item])
                continue
        if (chroma_ok and key in ('_requirements', '_suggestions') and isinstance(value, list) and value
                and all(item == 'Chroma' for item in value)):
            continue  # level-1 Chroma colors only; the caller proved every key is supported
        if key in empty_strings and value == '':
            continue
        if key in offsets and type(value) in (int, float) and math.isfinite(value):
            continue
        detail = ''
        if key in ('_requirements', '_suggestions') and isinstance(value, list) and value:
            detail = '; mod-dependent maps are not supported (' + ', '.join(str(v)[:80] for v in value[:4]) + '); no effects were stripped'
        raise ValueError('unsupported requirements/custom metadata: ' + key + detail)


def import_song(source, output, ffmpeg='ffmpeg', chroma=False):
    from additive_modes import SKIPPED as SKIPPED_MODES, skipped as skip_line
    source, output = Path(source).resolve(), Path(output).resolve()
    if output.exists() or output.is_relative_to(source):
        raise ValueError('new output outside source required')
    infos = [p for p in source.iterdir() if p.name.lower() == 'info.dat']
    if len(infos) != 1: raise ValueError('one Info.dat required')
    original = json.loads(infos[0].read_text(encoding='utf-8-sig'))
    if not str(original.get('_version', '')).startswith('2.'):
        raise ValueError('InfoV2 required')
    # Descriptive annotations are not playback offsets; retain authored note/audio timing.
    notes = []  # descriptive metadata that is not installed, for the report
    cosmetic_only(original.get('_customData', {}), {'_editors', 'editors', '_contributors', '_firstNoteBeat', '_introPadSeconds', '_editorSettings'}, notes=notes)

    def load_chart(diff):
        name = diff['_beatmapFilename']
        chart = json.loads(prepare.local_file(source, name).read_text(encoding='utf-8-sig'))
        try:
            return noop_custom(chart, diff, notes)
        except ValueError as exc:
            raise ValueError(f'{name}: {exc}') from exc
    audio = prepare.local_file(source, original['_songFilename'])
    info = {k: original[k] for k in ('_songName', '_songSubName', '_songAuthorName', '_levelAuthorName', '_beatsPerMinute') if k in original}
    for key in ('_orbeatsLufs', '_colorSchemes'):
        if key in original: info[key] = original[key]
    info.update(_version='2.1.0', _songTimeOffset=prepare.finite(original.get('_songTimeOffset', 0), 'song offset', -10, 10), _songFilename='audio.wav', _difficultyBeatmapSets=[])
    native_audio = None
    if original.get('_orbeatsAudioData'):
        native_audio = json.loads(prepare.local_file(source, original['_orbeatsAudioData']).read_bytes())
        from additive_v4_native import audio as validate_audio
        validate_audio(native_audio)
        info['_orbeatsAudioData'] = 'native-audio.dat'
    from additive_lighting import has_boxes
    # chroma: False, or the Chroma level the active plugin declared (True = 1, the
    # 0.8080 interface): 1 = colours (ORB_CHROMA_V1), 2 = + rings/lasers (ORB_CHROMA_V2),
    # 3 = + light gradients (ORB_CHROMA_V3), 4 = + static environment (ORB_CHROMA_V4),
    # 5 = + environment copies `duplicate` (ORB_CHROMA_V5), 6 = + per-light `lightID` (ORB_CHROMA_V6),
    # 7 = + TubeBloomPrePassLight/BloomFogEnvironment components (ORB_CHROMA_V7).
    # 8 = + ILightWithId lightID/type, V2 _lightID, live light keys (ORB_CHROMA_V8).
    # 9 = + bomb colours, note spawn effect, V2 _propID (ORB_CHROMA_V9).
    # 10 = + environment tracks and AnimateTrack position/rotation/scale (ORB_CHROMA_V10).
    # 11 = + Standard materials, primitive geometry, V2 AssignFogTrack (ORB_CHROMA_V11).
    level = chroma if chroma in (2, 3, 4, 5, 6, 7, 8, 9, 10, 11) else 1
    chroma_ok = False
    if chroma:
        # A Chroma requirement is honored only when every installed chart uses
        # nothing beyond the supported level-1 colors.
        import additive_chroma
        chroma_ok = True
        for group in original.get('_difficultyBeatmapSets', []):
            if group.get('_beatmapCharacteristicName') in SKIPPED_MODES:
                continue  # left out below; its data never reaches the console
            for diff in group.get('_difficultyBeatmaps', []):
                probe = load_chart(diff)
                if not (str(probe.get('_version', '')).startswith('2.') or str(probe.get('version', '')).startswith('3.')):
                    chroma_ok = False
                    continue
                keys = additive_chroma.unsupported_keys(probe, level)
                if keys:
                    raise ValueError(f"{diff['_beatmapFilename']}: unsupported Chroma/custom data: " + ', '.join(keys))
    force_native_v3 = False
    preserve_v3 = False
    for group in original.get('_difficultyBeatmapSets', []):
        if group.get('_beatmapCharacteristicName') in SKIPPED_MODES:
            continue
        for diff in group.get('_difficultyBeatmaps', []):
            probe = load_chart(diff)
            if str(probe.get('_version', '')).startswith('2.') and group.get('_beatmapCharacteristicName') in ('90Degree','360Degree') and any(e.get('_type') in (14,15) for e in probe.get('_events',[])):
                force_native_v3 = preserve_v3 = True
            if str(probe.get('version', '')).startswith('3.'):
                tempo = Tempo(original['_beatsPerMinute'], probe.get('bpmEvents', []))
                preserve_v3 |= bool(probe.get('rotationEvents') or probe.get('vfxEventBoxGroups') or probe.get('_fxEventsCollection'))
                force_native_v3 |= bool(probe.get('rotationEvents')) or any(probe.get(k) for k in ('burstSliders', 'lightTranslationEventBoxGroups', 'vfxEventBoxGroups')) or (has_boxes(probe) and len(set(tempo.bpms)) > 1)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.additive-v3-', dir=output.parent) as tmp:
        stage = Path(tmp) / 'input'; stage.mkdir()
        import wave
        import additive_trim
        decoded = []  # audio length in seconds once decoded

        def audio_seconds():
            # The audio length bounds lighting (additive_trim). Decoded once, on the first
            # chart that needs it, so structural refusals come before ffmpeg runs.
            if not decoded:
                subprocess.run([ffmpeg, '-nostdin', '-v', 'error', '-i', str(audio), '-vn', '-ac', '2', '-ar', '44100', '-c:a', 'pcm_s16le', str(stage / 'audio.wav')], check=True, timeout=120)
                with wave.open(str(stage / 'audio.wav')) as wave_audio:
                    decoded.append(wave_audio.getnframes() / 44100)
            return decoded[0]
        trimmed = {'dropped': 0, 'speed': 0, 'split': 0}
        seen, tempos, default_njs = set(), {}, {}
        skipped = list(original.get('_orbeatsSkipped', []))  # left out by the V4 normalizer
        if len(skipped) > 25 or any(not isinstance(item, str) or len(item) > 120 for item in skipped):
            raise ValueError('invalid left-out chart report')
        active_environments = {}
        ignored_placeholders = {}
        chroma_charts = []
        from additive_modes import key as map_key, MODES, DIFFS
        for g in original.get('_difficultyBeatmapSets', []):
            mode = g.get('_beatmapCharacteristicName')
            if mode in SKIPPED_MODES:
                skipped.extend(skip_line(mode, d.get('_difficulty')) for d in g.get('_difficultyBeatmaps', []))
                continue
            map_key(mode, 'Easy')
            ds = []
            for d in g.get('_difficultyBeatmaps', []):
                cosmetic_only(d.get('_customData', {}), {'_difficultyLabel', '_colorLeft', '_colorRight', '_envColorLeft', '_envColorRight', '_envColorLeftBoost', '_envColorRightBoost', '_envColorWhite', '_envColorWhiteBoost', '_obstacleColor'}, chroma_ok, notes)
                label = d['_difficulty']; name = map_key(mode, label)
                if name in seen: raise ValueError('unknown/duplicate difficulty')
                seen.add(name)
                raw = load_chart(d)
                if isinstance(raw, dict) and not any(raw.get(k) for k in ('colorNotes', 'bombNotes', 'obstacles', 'sliders', 'burstSliders', '_notes', '_obstacles')):
                    # Same outcome as the check after conversion, but before the native path
                    # refuses an empty chart (BeatSaver 34aa3: a lights-only Easy next to chains).
                    skipped.append(name + ' (lighting-only; no playable objects)')
                    continue
                records = None
                from additive_lighting import NATIVE_ENVIRONMENTS, has_boxes
                environment = original.get('_environmentName')
                index = d.get('_environmentNameIdx')
                if index is not None:
                    names = original.get('_environmentNames', [])
                    if type(index) is not int or not isinstance(names, list) or index < 0:
                        raise ValueError('invalid lighting environment index')
                    if names:
                        if index >= len(names) or not isinstance(names[index], str):
                            raise ValueError('invalid lighting environment index')
                        environment = names[index]
                    elif index != 0:
                        raise ValueError('invalid lighting environment index')
                    # Empty table + index0 uses the authored root environment.
                if isinstance(raw, dict) and str(raw.get('version', '')).startswith('3.'):
                    # Top-level keys nothing reads (additive_chroma.RAW_KEYS): dropped unparsed.
                    raw = {k: v for k, v in raw.items() if k not in ('rawEnvironment',)}
                try:
                    if isinstance(raw, dict) and (str(raw.get('_version', '')).startswith('2.') or str(raw.get('version', '')).startswith('3.')):
                        # Before Chroma extraction: data of dropped/split events must match the chart.
                        clock = Tempo(original['_beatsPerMinute'], raw.get('bpmEvents', []) if 'version' in raw else [])
                        raw, dropped = additive_trim.trim_chart(raw, additive_trim.end_beat(clock, audio_seconds()))
                        raw, counts = additive_trim.ring_fixes(raw, clock, audio_seconds())
                        trimmed['dropped'] += dropped; trimmed['speed'] += counts['speed']; trimmed['split'] += counts['split']
                    if chroma and (str(raw.get('_version', '')).startswith('2.') or str(raw.get('version', '')).startswith('3.')):
                        import additive_chroma
                        # Seconds come from the authored tempo map; the bundle only
                        # stores the same instants as baked beats or sample regions.
                        clock = Tempo(original['_beatsPerMinute'], raw.get('bpmEvents', []) if 'version' in raw else [])
                        # Light indices follow Chroma's table of the scene the game really loads.
                        records = additive_chroma.extract(raw, clock.time, level, environment if environment in NATIVE_ENVIRONMENTS else None)
                        raw = additive_chroma.strip(raw)
                    if str(raw.get('_version', '')).startswith('2.'):
                        normalization = {}
                        raw = v2.convert_map(raw, allow_rotations=mode in ('90Degree','360Degree'), normalization=normalization, base_bpm=original['_beatsPerMinute'])
                        if normalization['empty_v2_wall_placeholders']:
                            ignored_placeholders[name] = normalization['empty_v2_wall_placeholders']
                    advanced = False
                    native = str(raw.get('version', '')).startswith('4.')
                    if str(raw.get('version', '')).startswith('3.'):
                        from additive_lighting import has_boxes
                        tempo = Tempo(original['_beatsPerMinute'], raw.get('bpmEvents', []))
                        advanced = force_native_v3
                        if advanced:
                            from additive_v3_native import audio_from_tempo, convert
                            with wave.open(str(stage / 'audio.wav')) as wave_audio:
                                derived_audio = audio_from_tempo(tempo, wave_audio.getnframes())
                            if native_audio is not None and native_audio != derived_audio:
                                raise ValueError('per-difficulty BPM regions differ; native audio routing requires one shared timeline')
                            native_audio = derived_audio
                            info['_orbeatsAudioData'] = 'native-audio.dat'
                            if preserve_v3:
                                from additive_v3_native import validate_preserved, lightshow_preserved
                                validate_preserved(raw, native_audio, prepare.resolve_note_jump_speed(name, d.get('_noteJumpMovementSpeed', 0)))
                                generated_light = lightshow_preserved(raw)
                            else:
                                raw, generated_light = convert(raw, native_audio, prepare.resolve_note_jump_speed(name, d.get('_noteJumpMovementSpeed', 0)))
                            native = True
                    if native:
                        from additive_v4_native import audio as validate_audio, chart as validate_chart, lighting as validate_lighting
                        if native_audio is None:
                            raise ValueError('native V4 requires reviewed AudioData')
                        if not (advanced and preserve_v3): validate_chart(raw, validate_audio(native_audio), prepare.resolve_note_jump_speed(name, d.get('_noteJumpMovementSpeed', 10)))
                        native_light = generated_light if advanced else json.loads(prepare.local_file(source, d['_orbeatsLightshow']).read_bytes())
                        if not advanced:
                            native_light, dropped = additive_trim.trim_lightshow(native_light, validate_audio(native_audio))
                            trimmed['dropped'] += dropped
                        if not (advanced and preserve_v3): validate_lighting(native_light, validate_audio(native_audio))
                        normalized = raw
                    elif str(raw.get('_version', '')).startswith('2.'):
                        normalized = convert_map(v2.convert_map(raw, base_bpm=original['_beatsPerMinute']), original['_beatsPerMinute'])
                    else:
                        normalized = convert_map(raw, original['_beatsPerMinute'])
                except ValueError as exc:
                    raise ValueError(f"{name} ({d['_beatmapFilename']}): {exc}") from exc
                if environment in NATIVE_ENVIRONMENTS:
                    info['_environmentName'] = environment
                if ((bool(native_light.get('eventBoxGroups')) or has_boxes(native_light) or bool(native_light.get('vfxEventBoxGroups'))) if native else has_boxes(normalized)):
                    if environment not in NATIVE_ENVIRONMENTS:
                        raise ValueError('event-box lighting requires an available PS4 stock environment; requested ' + str(environment))
                    info['_environmentName'] = environment
                if not any(normalized.get(k) for k in ('colorNotes', 'bombNotes', 'obstacles', 'sliders', 'chains', 'arcs')):
                    skipped.append(name + ' (lighting-only; no playable objects)')
                    continue
                active_environments[name] = environment
                if records and records.get('environment'):
                    # Chroma changes the map's own environment only (EnvironmentOverrideChecker);
                    # the plugin compares this name with the loaded scene.
                    if environment not in NATIVE_ENVIRONMENTS:
                        raise ValueError(f"{name}: Chroma environment changes need an available PS4 stock environment; requested {environment}")
                    info['_environmentName'] = environment
                    records['environment'] = dict(name=environment, entries=records['environment'])
                tempos[name] = raw.get('bpmEvents', [])
                filename = name.replace('/', '-') + '.dat'; (stage / filename).write_bytes(prepare.canonical(normalized))
                njs = prepare.resolve_note_jump_speed(name, d.get('_noteJumpMovementSpeed', 0))
                if d.get('_noteJumpMovementSpeed', 0) <= 0:
                    default_njs[name] = njs
                ds.append({'_difficulty': label, '_difficultyRank': d['_difficultyRank'], '_beatmapFilename': filename,
                           '_noteJumpMovementSpeed': njs, '_noteJumpStartBeatOffset': d.get('_noteJumpStartBeatOffset', 0)})
                if d.get('_customData'): ds[-1]['_customData'] = {k:v for k,v in d['_customData'].items() if k in __import__('additive_presentation').LEGACY or k == '_difficultyLabel'}
                if '_beatmapColorSchemeIdx' in d: ds[-1]['_beatmapColorSchemeIdx'] = d['_beatmapColorSchemeIdx']
                if native and advanced and preserve_v3: ds[-1]['_orbeatsNativeV3'] = True
                if records and any(records.values()):
                    chroma_charts.append(dict(mode=MODES.index(mode), difficulty=DIFFS.index(label), **records))
                if native:
                    light_name = name.replace('/', '-') + '.lightshow.dat'
                    (stage / light_name).write_bytes(prepare.canonical(native_light))
                    ds[-1]['_orbeatsLightshow'] = light_name
            if ds:
                info['_difficultyBeatmapSets'].append({'_beatmapCharacteristicName': mode, '_difficultyBeatmaps': ds})
        if not info['_difficultyBeatmapSets']:
            raise ValueError('No playable Standard difficulties; lighting-only charts cannot be installed.'
                             + (' Left out: ' + '; '.join(skipped) if skipped else ''))
        if info.get('_environmentName') and any(v != info['_environmentName'] for v in active_environments.values()):
            raise ValueError('mixed per-difficulty environments need independent routing; not supported yet')
        if trimmed['dropped']:
            _note(notes, additive_trim.DROPPED_NOTE.format(trimmed['dropped']))
        if trimmed['speed']:
            _note(notes, additive_trim.SPEED_NOTE)
        if trimmed['split']:
            _note(notes, additive_trim.SPLIT_NOTE.format(trimmed['split']))
        audio_seconds()
        if native_audio is not None:
            (stage / 'native-audio.dat').write_bytes(prepare.canonical(native_audio))
        (stage / 'Info.dat').write_bytes(prepare.canonical(info))
        checked = prepare.load_song(stage)
        report = {'title': checked['title'], 'source_audio_sha256': prepare.digest(audio.read_bytes()),
                  'source_info_sha256': prepare.digest(infos[0].read_bytes()), 'original_bpm_events': tempos,
                  'skipped_difficulties': skipped, 'default_njs': default_njs,
                  'ignored_v2_wall_placeholders': ignored_placeholders,
                  'ignored_metadata': notes,
                  'timing': 'Native sample BPM regions preserved' if native_audio else 'BPM events baked into constant-BPM coordinates; wall and arc start+end seconds preserved',
                  'lighting_environment': info.get('_environmentName', 'stock fallback'),
                  'lighting_counts': {k: {field: len(v.get(field, [])) for field in ('colorBoostBeatmapEvents', 'lightColorEventBoxGroups', 'lightRotationEventBoxGroups')} for k, v in checked['maps'].items()},
                  'arc_counts': {k: len(v.get('sliders', v.get('arcs', []))) for k, v in checked['maps'].items()},
                  'not_imported': 'Editor metadata and difficulty labels; unsupported custom mods are refused',
                  'note_counts': {k: prepare.note_count(v) for k, v in checked['maps'].items()},
                  'duration_seconds': checked['samples'] / 44100, 'stock_modified': False, 'deployed': False}
        (stage / 'import-report.json').write_bytes(prepare.canonical(report)); stage.rename(output)
    if chroma_charts:
        report['chroma_charts'] = chroma_charts  # returned only; never stored in the report file
    return report


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--experimental', required=True, action='store_true')
    p.add_argument('--source', type=Path, required=True); p.add_argument('--output', type=Path, required=True)
    a = p.parse_args(); print(json.dumps(import_song(a.source, a.output), indent=2))

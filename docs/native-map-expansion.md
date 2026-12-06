# Expanded vanilla-map candidate

**Local candidate:** plugin **0.8075**, pipeline **0.5385**, companion **0.7.17**.
**Not installed or hardware-tested.** The user's PS4 remains on0.8074. The earlier
0.8073 Looping the Rooms gameplay/visible-lighting result does not validate these
new paths. No console changes or automatic retries belong to this request.

## Does this PS4 game support V4?

Yes: the acquired CUSA12878 patch2.04 metadata has native
`BeatmapSaveDataVersion4.BeatmapSaveData` (TypeDef12099, current4.1.0), indexed
arcs/chains, `njsEvents`/`njsEventData`, native lightshow data (TypeDef12115),
and sample-domain AudioData loaders. This is stronger evidence than assuming a
PC feature works on PS4; it is still not a successful custom-map hardware test.

V4 is primarily an indexed storage/schema change: repeated object definitions
are stored once and referenced by index. It does not inherently add better music,
more difficult notes or better graphics. Arcs/chains and elaborate lightshows also
exist in V3. Dynamic note-jump-speed events are a meaningful additional gameplay
capability when authored. A particular chart benefits from the features it uses,
not from the version number alone.

Public format references:
- https://bsmg.wiki/mapping/map-format/beatmap.html
- https://bsmg.wiki/mapping/map-format/lightshow.html

Do not blindly accept every field from the newest public specification. This
PS4 V4 class has object rotation lanes, but **does not have** the separate newer
`spawnRotations`/`spawnRotationsData` fields. Those still refuse. V3 early/late
rotation events have their own native preservation path.

## Implemented locally

| Previously missing category | Candidate implementation |
| --- | --- |
| More stock environments | Explicit catalog-reviewed names, beyond Weave, through the actual EnvironmentName ABI. Never rename authored group IDs to fit a substitute. Multiplayer/tutorial environments are excluded. Runtime refuses unavailable environment/characteristic objects. Catalog availability is not proof of every visual layout. |
| V3 chains | Geometry, slice count/squish and references validated; chain heads/tails and menu cuttable counts retained. Advanced ordinary V3 can be encoded as native indexed V4 without flattening its beat domain. |
| V3 translation/FX boxes | Translation distributions retained. V3 integer/float/bool FX are validated and kept as native V3; table type, easing and every index are checked. No conversion of integer FX into float FX. |
| Changing-BPM event-box lighting | Native beat-domain objects plus one shared AudioData sample/BPM timeline. This leaves distributed/eased times for the engine; retiming only group starts is not used. Difficulties with incompatible native BPM timelines refuse. |
| V4 arcs/chains | Preserve native index tables/events, both endpoints, note references, rotations and chain slices. Validate even unused metadata rows and aggregate budgets. |
| V4 lighting | Native basic/boost events, keyword routing, colour/rotation/translation/float-FX boxes and filters, rather than empty-lightshow-only conversion. |
| V4 dynamic NJS | Validate indexed delta/previous/easing metadata and resulting speed bounds; retain native events. Hardware gameplay remains pending. |
| OneSaber / NoArrows | Distinct per-characteristic files, real game keys and independent difficulty masks/statistics. Not Standard relabelling. |
| 90Degree / 360Degree | Native V4 object rotation lanes and native V3 early/late rotation events. V2 types14/15 convert only in explicit rotational characteristics using the documented0..7 degree table, then preserve native V3 semantics. |
| Authored colour palettes | InfoV2 legacy colour overrides and InfoV4 schemes; clone a genuine managed ColorScheme with its constructor, root it, preserve unoverridden values, and verify results. Never mutate the stock scheme. Player override precedence still requires hardware verification. |
| Offsets / loudness / previews | Bounded song offsets and authored loudness passed through the genuine level constructor; AudioData LUFS/sample regions validated. Separate V4 preview tracks decoded independently, not replaced with a main-song excerpt. |

## Packaging, library and upgrade protections

- Preserve source beat-domain chart/lightshow data for native payloads. AudioData
  sample indices are resampled once to the actual stored audio rate/frame count;
  beat boundaries and LUFS regions are retained. Ordinary supported audio still
  prefers compatible original Vorbis packets, with validated PCM fallback.
- Reopen the UnityFS output, all gzip chart/lightshow TextAssets and the shared
  AudioData TextAsset. Compare expected native JSON, object counts, characteristic
  routes and media. Inspect every actual template reference; do not assume all
  difficulties exist in the source bundle.
- Keep unchanged legacy V1/V2 library encoding when new fields are absent.
  Optional **BSDALIB3** adds presentation; **BSDALIB4** adds four non-Standard
  characteristic masks and their five independent statistics records. The native
  decoder accepts all four formats. Existing descriptors re-encode identically.
- Optional ELF capability markers `ORB_NATIVE_MAPS_V1`, `ORB_PRESENTATION_V1`
  and `ORB_MODES_V1` govern import and advertised library format. Verify the
  active canonical ELF hash, not just a version string or an assumed capability.
  Refuse unsupported imports before file uploads and refuse incompatible plugin
  downgrades for an existing higher-format library.
- Characteristic selection searches bounded genuine stock repositories for actual
  BeatmapCharacteristicSO references. Missing characteristics refuse the batch
  before publication. No fabricated ScriptableObject or guessed registered mode.
- Library UI reports each real characteristic/difficulty, including mode-only
  maps with no Standard charts. Discovery compatibility remains an archive-
  unverified metadata hint, not a guarantee of PS4 playback.
- Closed-title checks, serialized transactions, local recovery archives, immutable
  song files and library-last publication remain in force. No permanent remote
  backup accumulation is reintroduced.

## Deliberate remaining restrictions

- No Noodle Extensions, Mapping Extensions, Cinema, Vivify, custom Unity
  environments or unknown runtime requirements. Do not silently strip their
  gameplay/visual behaviours.
- Exception: a Cinema *suggestion* (`_suggestions: ["Cinema"]`, alone or next to
  a supported Chroma suggestion) is ignored and reported, because Cinema only plays
  a video behind the map and PC without the mod plays the map the same (pipeline
  0.5403-orb.18). No video is shown on PS4. A Cinema *requirement* is still refused.
- Exception (owner decision 2026-11-18): Vivify in `_requirements`/`_suggestions`
  (alone, or next to a supported Chroma), the Info `_assetBundle` checksums and
  Vivify custom events (`InstantiatePrefab`, `DestroyObject`, `SetMaterialProperty`,
  `Blit`, …) are left out and reported as "Vivify ignored: its prefabs, materials
  and post-processing are not shown on PS4" (pipeline 0.5403-orb.19). Notes,
  lights and Chroma still play. Vivify next to Noodle or another mod is refused.
- A per-object `noteJumpMovementSpeed` / `noteJumpStartBeatOffset` equal to the
  difficulty's own NJS / offset changes nothing and is dropped (ReMapper writes it
  on every object); a different value is still refused.
- Editor leftovers nothing reads are dropped after a type check (pipeline
  0.5403-orb.20): in a V3 chart's `customData` — `t` (number), `MappingAssistantStore`
  and `""` (objects), and the V2 spellings `_time`/`_bookmarks` (translated, or dropped
  next to `time`/`bookmarks`); at the V3 chart top level — `_beatmapColorSchemeIdx` /
  `_environmentNameIdx` (integer ≥ 0; the game reads them only from Info); in V3
  event `customData` — `""` (number). In Info — `suggestions`/`requirements` without
  `_` when equal to the `_` list or empty, `_colorRught` (a colour; SongCore ignores
  the typo, so the scheme colour stays), and a top-level `_editorSettings` object.
  V3 event `preciseSpeed` (Chroma reads `_preciseSpeed` only in V2) is dropped and
  reported once: "V3 preciseSpeed ignored (Chroma reads it only in V2 maps)".
  A wrong type or any other unknown key is still refused.
- Lighting/FX after the end of the audio is dropped and reported (pipeline
  0.5403-orb.21): V2/V3 light, boost, box and FX-reference events and V4
  basic/boost/box events whose beat (group + event for boxes) is past the end;
  emptied boxes/groups go too. Box `w` may reach past the end (`0..100000`).
  Notes, walls and arcs past the end are still refused.
- Chroma ring values are brought inside the plugin's limits (pipeline
  0.5403-orb.21): `speed` beyond ±100000 clamped, `direction` ∉ {0, 1} → 0,
  `rotation` beyond ±3600 split into 3600° parts 50 ms apart (refused when the
  next ring event or the end of the audio leaves no room). The PS4 result of the
  split is not hardware-verified yet.
- Chroma is supported up to level 11 with a plugin that declares the matching
  capability (`ORB_CHROMA_V11` in the bundled plugin 0.8102, pipeline
  0.5403-orb.21); each level includes the previous ones. A map is accepted only
  when the deployed plugin declares at least the level it needs. Level 1 (plugin
  0.8083 candidate, pipeline 0.5400-orb.2; colours partly verified on PS4):
  accepted keys: `color`/`_color` on basic light events, colour notes,
  arcs (head), chains and walls; `lightID`/`_lightID` are validated and accepted
  but the colour is applied to the whole light group until stage 3b. At level 1,
  every other Chroma or custom key (`_lightGradient`, `_propID`, `environment`,
  `customEvents`, colours on bombs, …) still refuses the whole map. A Chroma
  requirement is honoured only when every installed chart passes that list; the
  plugin alone never lifts it. Colours travel in a separate bounded sidecar
  `<id>-chroma.bin` (`BSDACHR1`, checksummed, published in the same transaction
  as the bundle and removed with the song); the bundle itself carries no
  `customData`. The plugin verifies every hooked 2.04 function by fingerprint,
  finds each live light event by type and time (±5 ms), with the value choosing
  among same-time records. The game's strobe filter drops and renumbers events
  (seen on PS4), so a per-type index would not match; a dropped event simply
  never asks, and an event without a record keeps the game colour. Chain links, mirrored notes and bombs keep
  game colours. Without the sidecar every hook calls the original code.
- Chroma level 2 (plugin 0.8084 / pipeline 0.5400-orb.3, `ORB_CHROMA_V2`): ring
  rotation and zoom (`direction`, `rotation`, `step`, `prop`, `speed`, V2
  multipliers, `_reset`, `_counterSpin`, `nameFilter`) and lasers
  (`speed`/`_preciseSpeed`, `direction`, `lockPosition`/`lockRotation`). Ring
  rotation and lasers were seen working on PS4 with 0.8085 (see the hardware
  matrix); ring zoom and `nameFilter` are not verified yet.
  Differences from PC: ring propagation is an integer in the game; a single
  (non-paired) laser locked while switched off resets its position.
- Chroma level 3 (plugin 0.8086 / pipeline 0.5400-orb.4 candidate, `ORB_CHROMA_V3`;
  the gradient path ran on PS4, a visible colour-to-colour transition is not
  confirmed): V2 `_lightGradient` with Chroma's easings except
  `easeStep`, played by the game's own light `ColorTween`. Difference from PC:
  on flash/fade events the gradient replaces the fade. At level 3, easing/lerpType
  outside a gradient (V3 transitions), HSV and `_propID` are still refused.
- Chroma level 4 (plugin 0.8088 / pipeline 0.5400-orb.5, `ORB_CHROMA_V4`,
  `BSDACHR3`; switching objects off and regex entries ran on PS4, transform
  entries are not yet seen on hardware): static environment — `environment` /
  `_environment` entries with `active`, `scale`, `position`/`localPosition`,
  `rotation`/`localRotation`, found by Chroma's lookup methods (Regex inside a
  checked ECMAScript subset). Applied once per level, two frames after the
  load, only when the map's own stock environment is loaded; GradientBackground
  is switched off for every Chroma map, as on PC. The PS4 2.04 hierarchy matched
  the local maps on FitBeat, KDA and Monstercat (0.8087 dump). Differences from
  PC: ring position/rotation and parametric-box scale/position are not moved
  (the game rewrites them each frame; Chroma patches that), and a scene root's
  index is its sibling index (0). At level 4, `lightID`, `geometry`, `track`,
  materials, other components and custom events are still refused.
- Chroma level 5 (plugin 0.8089 / pipeline 0.5400-orb.6 candidate, `ORB_CHROMA_V5`,
  `BSDACHR4`; copies were seen on PS4 with 0.8091/0.8092): `duplicate`
  (1-100 copies) for objects made
  only of light components; copies get the original's light manager and are
  registered, later entries find them as `<name>(Clone)`. Other components
  (spectrograms, rotating lasers, rings) are not copied: on PS4 the plugin has
  no Zenject container to fill their injected fields. Unlocks FitBeat
  (1dcf4/1dcf5/1dcf9) and BigMirror (2c327). The Chroma sidecar cap is 16 MiB.
- Chroma level 6 (plugin 0.8093 / pipeline 0.5400-orb.7 candidate, `ORB_CHROMA_V6`;
  per-light colours were confirmed on PS4): `lightID`/`_lightID` of light events of types 0-4
  changes single lights. Ids go through Chroma's light-ID table of the chart's
  stock environment (from Aeroluna/Heck, MIT); the plugin keeps Chroma's light
  order (first registration, never removed). Lights an event does not select
  keep their look, including a running fade. Before level 6 (and for other
  types) such events colour the whole group. Differences from PC: lights keeping
  their own look ignore a boost toggle until their next event; a type whose
  per-light fade into a transition (4, 8, 12) would differ from the game's group
  fade colours whole groups. The game's strobe filter merges equal-time events,
  so lightID shows need the “All effects” setting (on PC as well). `_propID`
  remains refused at this level.
- Chroma level 7 (plugin 0.8094 / pipeline 0.5403-orb.12, `ORB_CHROMA_V7`,
  `BSDACHR5`): environment components `TubeBloomPrePassLight`
  (`colorAlphaMultiplier`, `bloomFogIntensityMultiplier`) and
  `BloomFogEnvironment` (`attenuation`, `offset`, `startY`, `height`). The fog
  parameters are copied before they are changed; the game's shared asset is
  never written. `track` on an entry is accepted as a no-op; custom events are
  still refused at this level. TubeBloom and BloomFog changes were seen on PS4
  with 0.8095.
- Chroma level 8 (plugin 0.8094 / pipeline 0.5403-orb.13, `ORB_CHROMA_V8`,
  `BSDACHR6`): `components.ILightWithId` with `lightID` and `type` on
  environment entries, and V2 `_lightID` on environment objects. The chart
  carries the scene's stock light table; the plugin keeps Chroma's live table
  and resolves keys at event time. Lights of copies register after the last
  entry. Live keys resolved on PS4; a visual `ILightWithId` map is still
  unconfirmed.
- Chroma level 9 (plugin 0.8096-0.8098 / pipeline 0.5403-orb.15,
  `ORB_CHROMA_V9`, `BSDACHR7`): bomb colours, the spawn-effect override and V2
  `_propID` light groups. `_propID` selects the union of its groups through the
  light-ID path and wins over `_lightID`; unknown group numbers are skipped.
  Painted bombs are returned to the game's colour when the pool reuses them.
  Bombs, the spawn effect and `_propID` were seen on PS4 with 0.8097/0.8098.
- Chroma level 10 (plugin 0.8099-0.8100 / pipeline 0.5403-orb.16,
  `ORB_CHROMA_V10`, `BSDACHR8`): environment `track` and `AnimateTrack` for
  `position`, `localPosition`, `rotation`, `localRotation` and `scale`
  (duration, easing, V3 `repeat`, named `pointDefinitions`). Colours may reach
  100. More than 512 simultaneous (track, property) × entry animations are
  refused; more than 1024 animated objects switch the level's animations off.
  30097 matched the PC video on PS4 with 0.8099.
- Chroma level 11 (plugin 0.8101-0.8102 / pipeline 0.5403-orb.17,
  `ORB_CHROMA_V11`, `BSDACHR9`): `Standard` materials and primitive geometry
  (`Sphere`, `Capsule`, `Cylinder`, `Cube`, `Plane`, `Quad`) with transform,
  `active`, `collision` and `track`; V2 `AssignFogTrack` with the fog
  properties. At most 2000 geometry objects and 64 materials per chart. Other
  shaders (`OpaqueLight`, `TransparentLight`, …), material keywords, `Triangle`
  and V3 fog remain refused. Geometry uses the map's own stock environment;
  GradientBackground is switched off for every Chroma map. C2 is partial: near
  geometry is confirmed on PS4, far geometry and the visible fog changes are
  not.
- Known Chroma limits: glowing geometry beyond `Standard`, group C custom
  events and V3 fog are not implemented; the clamp ring-split is not visually
  verified; left-handed object colours (0.8098+) are not rechecked; hundreds of
  lit `duplicate` copies can drop frames.
- Left-out characteristics (pipeline 0.5400-orb.8): `Lightshow` (no notes),
  `Legacy` (older version of the map) and, for now, `Lawless` charts are left
  out of an otherwise installable pack and named in the install report and in
  the search badge. Lawless is deferred (planned as its own library entry).
  Any other characteristic outside the five native ones still refuses the pack.
- Opt-in exception (pipeline 0.5400-orb.1, `--vanilla-subset` / “Add vanilla part”):
  when a pack ALSO contains difficulties with no declared requirements, only
  those are installed, unchanged, and everything left out is listed. A mod-free
  `Lawless` set becomes `Standard` only when no Standard chart remains; such an
  entry gets no ScoreSaber identity. The subset and the complete map have
  different level IDs, so installing the complete map later adds a second
  entry. Never the default; the kept charts still pass the strict importer.
- One environment per song. Distinct per-difficulty environments refuse.
- One palette per difficulty rank within a song; conflicting palettes for the
  same difficulty across characteristics refuse instead of picking one silently.
- No unsupported future V4 fields such as separate spawn-rotation arrays. No
  geometry beyond the validated vanilla bounds and no nonempty V2/V3 waypoints.
- Native advanced difficulties share one verified sample/BPM timeline. Different
  per-difficulty BPM-region layouts refuse, even if the music file is shared.
- Existing finite bounds remain: audio up to 780 seconds (pipeline 0.5400-orb.9; played
  on PS4 with plugin 0.8079: a 780 s synthetic Vorbis song and the 735 s map
  475ef; the native reader accepts 1800; longer than 780 is unproven on PS4
  memory and reachable only via
  the developer variable `ORBEATS_DEV_MAX_AUDIO_SECONDS`),64library entries and
  131072manifest bytes, authored offset within±10seconds, validated per-array and
  aggregate object budgets. These are limits, not an unlimited-capacity claim.
- Source/group availability, player colour/environment override precedence,
  dynamic-NJS feel, headset rotation/obstacle alignment, Practice seek and stock
  regression need hardware tests. Passing fake managed API and schema tests
  does not prove those effects on the console.

## Validation record

**Final host result:1460passed,124skipped**, one inherited Starlette deprecation
warning (65.28seconds). Release/DEBUG builds emitted no warnings. Scoped Ruff
and Ty checks for the new helpers/V4 importer pass; a broad exploratory Ty run
found unrelated legacy/research diagnostics and is not claimed as clean. Offline
desktop/mobile browser fixtures pass; they do not connect to the PS4.

See ignored local `temp/map-expansion/` for full regression output, clean
release/DEBUG builds, lint and desktop/mobile offline browser evidence. The host
suite includes real reopened UnityFS fixtures, native ASAN/UBSAN registration and
wire readers, mixed legacy/new library roundtrips, mode-only and multi-mode maps,
explicit old-capability refusal, malformed indices/enums/budgets, audio/LUFS
resampling, palette cloning without stock writes, and missing-mode atomic refusal.
No private game metadata or downloaded music is staged or distributed.

## Real InfoV4 follow-up: Here Come the Cats (555fe)

After user-confirmed Bloom/Looping regression playback, pipeline **0.5386** adds
bounded unprefixed InfoV4 per-difficulty cosmetic colour/label normalization. Known
colours override schemes through the existing palette path; unknown custom-data
keys (including requirements) and malformed RGBA still refuse. Labels remain
reported as not displayed rather than being claimed as native UI support.

The real map also exposed two erroneous restrictions: arc tail-metadata colour
is not used by this PS4 native loader (owned ArcItemConverter.Convert RVA0x9E57C0
reads head x/y/c/d and tail x/y/d), so it need not equal the head colour. Both
metadata references remain checked. AudioData and decoded audio differ by exactly
one sample; the existing one-sample duration tolerance is now compared using
integer sample units, preventing boundary float cancellation. Larger differences
and invalid BPM/sample-region bounds still refuse.

1480 host tests pass,124skip; native builds, scoped lint/type checks and offline
browser checks pass. A normal queue install, with title verified closed, preserved
all26prior entries and did not change plugin0.8075 or INI/features/capability. The
27th entry is555fe ExpertPlus,787notes,18V4arcs,2675basic lighting events and six
palette fields. Independent remote UnityFS readback equals the source chart and
lightshow. Game was not launched; **555fe hardware playback remains pending**.
Do not confuse this map's arcs/basic lights with a chains/dynamic-NJS test.

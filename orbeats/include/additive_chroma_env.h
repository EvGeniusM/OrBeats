// Chroma stage 5: environment hierarchy (5.0 dump, 5a active + transform, 5b copies).
// Pure helpers live here so they can be tested on the host; the IL2CPP walk is
// src/chroma_env.cpp. Ids follow Chroma's GameObjectInfo.FullID:
// "Scene.[i]Root.[j]Child", i = sibling index.
// See docs/plans/2026-11-12-chroma-stage5-environment-spec.md.
#pragma once
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include "additive_chroma.h"

namespace BsdAdditive {
struct Api;
struct PaletteApis;
static const size_t kEnvMaxObjects = 20000;   // a stock environment has a few thousand
static const size_t kEnvMaxDepth = 48;
static const size_t kEnvMaxPath = 1024;
static const size_t kEnvMaxChildren = 4096;   // per transform
// Flags per object: the object itself carries the component.
enum { kEnvRing = 1, kEnvBox = 2, kEnvLight = 4 };

// Chroma's scene rule: name contains "Environment" and not "Menu".
inline bool chroma_env_scene_wanted(const char* scene) {
    return scene && strstr(scene, "Environment") && !strstr(scene, "Menu");
}
// UTF-16 to printable ASCII; anything else becomes '?'. Always terminates.
inline size_t chroma_env_ascii(const uint16_t* chars, int32_t count, char* out, size_t size) {
    if (!out || !size) return 0;
    size_t n = 0;
    for (int32_t i = 0; chars && i < count && n + 1 < size; ++i) out[n++] = (chars[i] >= 32 && chars[i] <= 126) ? (char)chars[i] : '?';
    out[n] = 0; return n;
}
// Appends ".[index]name" (or "[index]name" when the path is empty) at `length`.
// Returns the new length, or 0 when it would not fit (path left unchanged).
inline size_t chroma_env_push(char* path, size_t capacity, size_t length, int32_t index, const char* name) {
    if (!path || !name || length >= capacity) return 0;
    int n = snprintf(path + length, capacity - length, "%s[%d]%s", length ? "." : "", (int)index, name);
    if (n < 0 || (size_t)n >= capacity - length) { path[length] = 0; return 0; }
    return length + (size_t)n;
}
// Length of the id column of a dump line (up to the first tab).
inline size_t chroma_env_id_length(const char* line) { size_t n = 0; while (line[n] && line[n] != '\t') ++n; return n; }

// Chroma's LookupID on one id. `re` must be the compiled pattern for kEnvRegex.
inline bool chroma_env_match(uint8_t method, const char* pattern, size_t plen, const ChromaRegex* re, const char* id, size_t len) {
    switch (method) {
    case kEnvRegex: return re && chroma_regex_search(*re, id, len);
    case kEnvExact: return len == plen && !memcmp(id, pattern, plen);
    case kEnvStartsWith: return len >= plen && !memcmp(id, pattern, plen);
    case kEnvEndsWith: return len >= plen && !memcmp(id + len - plen, pattern, plen);
    case kEnvContains:
        if (!plen) return true;
        for (size_t i = 0; i + plen <= len; ++i) if (id[i] == pattern[0] && !memcmp(id + i, pattern, plen)) return true;
        return false;
    default: return false;
    }
}
// Chroma always switches off GameObject.Find("/Environment/GradientBackground"):
// a scene root "Environment" with a direct child "GradientBackground".
static const char kEnvGradientBackground[] = "^[^.]+\\.\\[\\d+\\]Environment\\.\\[\\d+\\]GradientBackground$";

// What a transform change may touch on an object the game itself re-places.
// Rings rewrite their local position and rotation every frame (LateUpdateRing);
// parametric boxes their local scale and position (Refresh). 5a skips those
// parts (Chroma moves them through patches, stage 5b) and counts the skip.
inline uint8_t chroma_env_allowed(uint8_t fields, unsigned object_flags) {
    uint8_t out = fields;
    if (object_flags & kEnvRing) out &= (uint8_t)~(kEnvPosition | kEnvLocalPosition | kEnvRotation | kEnvLocalRotation);
    if (object_flags & kEnvBox) out &= (uint8_t)~(kEnvScale | kEnvPosition | kEnvLocalPosition);
    return out;
}

// Chroma TransformData.Apply in left-handed mode (Heck Mirror): scale, position and
// local position get x * -1; a rotation mirrors as the quaternion (x, -y, -z, w),
// which for Unity's Euler order (Z, X, Y) is the Euler triple (x, -y, -z).
inline void chroma_env_mirror(float v[3], bool rotation) {
    if (rotation) { v[1] = -v[1]; v[2] = -v[2]; } else v[0] = -v[0];
}

// ── Stage 5c2: rings and parametric boxes moved by the environment ──────────
// Unity layouts (passed by value like the game: Vector3 in xmm0/xmm1).
struct EnvVec { float x, y, z; };
struct EnvQuat { float x, y, z, w; };
inline EnvQuat env_quat_mul(const EnvQuat& a, const EnvQuat& b) {
    EnvQuat r = {a.w * b.x + a.x * b.w + a.y * b.z - a.z * b.y, a.w * b.y - a.x * b.z + a.y * b.w + a.z * b.x,
                 a.w * b.z + a.x * b.y - a.y * b.x + a.z * b.w, a.w * b.w - a.x * b.x - a.y * b.y - a.z * b.z};
    return r;
}
// Unity's Quaternion * Vector3 (q v q^-1 for a unit quaternion).
inline EnvVec env_quat_rotate(const EnvQuat& q, const EnvVec& v) {
    const float tx = 2.0f * (q.y * v.z - q.z * v.y), ty = 2.0f * (q.z * v.x - q.x * v.z), tz = 2.0f * (q.x * v.y - q.y * v.x);
    EnvVec r = {v.x + q.w * tx + (q.y * tz - q.z * ty), v.y + q.w * ty + (q.z * tx - q.x * tz), v.z + q.w * tz + (q.x * ty - q.y * tx)};
    return r;
}
// sin/cos without libm imports: reduction to [-pi, pi], then [-pi/2, pi/2], Taylor to x^11 / x^12 (error < 1e-6).
inline void env_sincos(float radians, float& s, float& c) {
    const double pi = 3.14159265358979323846, two_pi = 2.0 * pi;
    double x = radians;
    if (!(x > -1.0e6 && x < 1.0e6)) { s = 0.0f; c = 1.0f; return; }   // NaN or absurd: no rotation
    const double turns = x / two_pi; const long long k = (long long)(turns < 0 ? turns - 0.5 : turns + 0.5);
    x -= (double)k * two_pi;                                            // [-pi, pi]
    double sign_c = 1.0;
    if (x > pi / 2) { x = pi - x; sign_c = -1.0; } else if (x < -pi / 2) { x = -pi - x; sign_c = -1.0; }
    const double x2 = x * x;
    const double sn = x * (1 - x2 / 6 * (1 - x2 / 20 * (1 - x2 / 42 * (1 - x2 / 72 * (1 - x2 / 110)))));
    const double cs = 1 - x2 / 2 * (1 - x2 / 12 * (1 - x2 / 30 * (1 - x2 / 56 * (1 - x2 / 90 * (1 - x2 / 132)))));
    s = (float)sn; c = (float)(sign_c * cs);
}
// Quaternion.AngleAxis(degrees, Vector3.forward).
inline EnvQuat env_quat_z(float degrees) {
    float s, c; env_sincos(degrees * 0.00872664626f, s, c);   // half angle: degrees * pi / 360
    EnvQuat r = {0.0f, 0.0f, s, c};
    return r;
}
// Chroma TrackLaneRingOffset.ApplyOffset for a ring with a rotation offset, in the
// game's terms: its _posZ includes _positionOffset.z (Init, FixedUpdateRing), Chroma's
// does not, so z along the ring's axis is lerp(posZ) - offset.z. f: interpolation factor.
struct RingPose { EnvQuat rotation; EnvVec position; };
inline RingPose chroma_ring_pose(const EnvQuat& offset, const EnvVec& position_offset, float prev_rot, float rot, float prev_pos, float pos,
                                 float f) {
    const float z = prev_pos + (pos - prev_pos) * f - position_offset.z;
    const EnvVec forward = {0.0f, 0.0f, z};
    const EnvVec along = env_quat_rotate(offset, forward);
    RingPose p;
    p.rotation = env_quat_mul(offset, env_quat_z(prev_rot + (rot - prev_rot) * f));
    p.position.x = position_offset.x + along.x; p.position.y = position_offset.y + along.y; p.position.z = position_offset.z + along.z;
    return p;
}
// Objects the frame hooks change, keyed by the managed object and checked against
// the transform and native object it had when recorded (a freed object's address
// may be reused by another). Sorted by key; Chroma's dictionaries overwrite.
static const uint16_t kEnvMaxOffsets = 256;
enum { kBoxPosition = 1, kBoxScale = 2 };
struct EnvOffset { uintptr_t key, transform, native; uint8_t has; EnvQuat rotation; EnvVec position, scale; };
struct ChromaEnvOffsets {
    EnvOffset rings[kEnvMaxOffsets], boxes[kEnvMaxOffsets];
    uint16_t ring_count, box_count;
    uint32_t full;   // records refused because a table was full
    // Compiled Transform setters (MethodInfo name checked), filled by the first apply;
    // the frame hooks take the game's path until `calls` is set.
    void *set_rotation, *set_position, *set_scale; const void *set_rotation_mi, *set_position_mi, *set_scale_mi;
    void* factor; const void* factor_mi;   // static TimeHelper.get_interpolationFactor (0.8095: the rings hook needs it)
    bool calls;
    // C1 (level 10): world setters and local getters the AnimateTrack frame calls (compiled, no runtime_invoke).
    void *set_world_position, *set_world_rotation, *get_local_position, *get_local_rotation, *get_local_scale;
    const void *set_world_position_mi, *set_world_rotation_mi, *get_local_position_mi, *get_local_rotation_mi, *get_local_scale_mi;
    bool anim_calls;
};
// C1: environment objects on animation tracks (Heck TransformController), bound once per level by
// chroma_env_apply after the static transform; copies get their own binding. `native`: the
// transform's m_CachedPtr then (a destroyed or reused object no longer matches). ring/box: the
// first TrackLaneRing / ParametricBoxController of the subtree (their offsets follow the writes).
static const uint32_t kAnimMaxObjects = 1024;
struct ChromaAnimBinding { void* transform; uintptr_t native; void* ring; void* box; uint16_t tracks[8]; uint8_t n; };
struct ChromaAnimTargets {
    ChromaAnimBinding items[kAnimMaxObjects];
    uint32_t count, over;   // over: objects beyond the limit (the level's animations are then off)
    uint32_t objects() const { return count + over; }
};
// Binds `transform` to `tracks` (1..8); a transform bound before gets the new tracks. A ring/box follows only when it
// sits on the animated object itself (its own transform): the follow reads that transform back every write, so a ring
// of a child would get its zoom and spin added again on each frame.
inline bool chroma_anim_bind(ChromaAnimTargets& t, void* transform, uintptr_t native, void* ring, void* ring_transform,
                             void* box, void* box_transform, const uint16_t* tracks, uint8_t n) {
    if (ring_transform != transform) ring = NULL;
    if (box_transform != transform) box = NULL;
    if (!transform || !n || n > 8) return false;
    ChromaAnimBinding* b = NULL;
    for (uint32_t i = 0; i < t.count && !b; ++i) if (t.items[i].transform == transform) b = &t.items[i];
    if (!b) {
        if (t.count >= kAnimMaxObjects) { ++t.over; return false; }
        b = &t.items[t.count++];
    }
    b->transform = transform; b->native = native; b->ring = ring; b->box = box; b->n = n;
    memcpy(b->tracks, tracks, n * sizeof(uint16_t));
    return true;
}
inline bool chroma_anim_touched(const ChromaAnimBinding& b, const uint8_t* dirty, uint16_t tracks) {
    for (uint8_t i = 0; i < b.n; ++i) if (b.tracks[i] < tracks && dirty[b.tracks[i]]) return true;
    return false;
}
inline int env_offset_find(const EnvOffset* items, uint16_t count, uintptr_t key) {
    uint16_t lo = 0, hi = count;
    while (lo < hi) { uint16_t mid = (uint16_t)(lo + (hi - lo) / 2); if (items[mid].key < key) lo = (uint16_t)(mid + 1); else hi = mid; }
    return lo < count && items[lo].key == key ? lo : -1;
}
// The record of `key` (created zeroed when new), or NULL when the table is full.
inline EnvOffset* env_offset_slot(EnvOffset* items, uint16_t& count, uint32_t& full, uintptr_t key) {
    uint16_t lo = 0, hi = count;
    while (lo < hi) { uint16_t mid = (uint16_t)(lo + (hi - lo) / 2); if (items[mid].key < key) lo = (uint16_t)(mid + 1); else hi = mid; }
    if (lo < count && items[lo].key == key) return &items[lo];
    if (count >= kEnvMaxOffsets) { ++full; return NULL; }
    memmove(&items[lo + 1], &items[lo], (size_t)(count - lo) * sizeof(EnvOffset));
    memset(&items[lo], 0, sizeof(EnvOffset)); items[lo].key = key; ++count;
    return &items[lo];
}
// The live record for an object seen by a frame hook, or NULL (not ours, or reused).
inline const EnvOffset* env_offset_live(const EnvOffset* items, uint16_t count, uintptr_t key, uintptr_t transform, uintptr_t native) {
    if (!count) return NULL;
    const int i = env_offset_find(items, count, key);
    return i >= 0 && items[i].transform == transform && items[i].native == native ? &items[i] : NULL;
}

// Stage 5b copies (Chroma "duplicate"). Chroma stops above 100 found objects;
// the plugin skips that one entry. 512 copies per level at most.
static const unsigned kEnvMaxDuplicateFound = 100, kEnvMaxClones = 512;
enum ChromaCloneKind { kCloneRefused = 0, kClonePlain = 1, kCloneLightWithId = 2 };
// MonoBehaviour classes a copy may carry. Instantiate copies serialized fields
// only; a component with other [Inject] fields would run with nulls (2.04 dump,
// scratchpad/inject_check.py). LightWithIdMonoBehaviour's injected _lightManager
// is filled from the original by the plugin (kCloneLightWithId).
inline ChromaCloneKind chroma_env_clone_kind(const char* class_name) {
    // Parametric*: the NeonTube children BakedBloom / BoxLight (0.8089 dump v2, FitBeat and BigMirror).
    static const char* const plain[] = {"TubeBloomPrePassLight", "MaterialPropertyBlockColorSetter", "MaterialPropertyBlockController",
                                        "Parametric3SliceSpriteController", "ParametricBoxController"};
    static const char* const lights[] = {"TubeBloomPrePassLightWithId", "MaterialLightWithId", "InstancedMaterialLightWithId",
                                         "SpriteLightWithId", "UnityLightWithId", "BloomPrePassBackgroundLightWithId"};
    if (!class_name) return kCloneRefused;
    for (size_t i = 0; i < sizeof(plain) / sizeof(plain[0]); ++i) if (!strcmp(class_name, plain[i])) return kClonePlain;
    for (size_t i = 0; i < sizeof(lights) / sizeof(lights[0]); ++i) if (!strcmp(class_name, lights[i])) return kCloneLightWithId;
    return kCloneRefused;
}
// Appends "name" to a comma list ("A,B"); false (list unchanged) when it would not fit.
inline bool chroma_env_list_add(char* list, size_t capacity, const char* name) {
    if (!list || !name || !capacity) return false;
    size_t used = strlen(list), n = strlen(name), extra = used ? 1 : 0;
    if (used + extra + n + 1 > capacity) return false;
    if (extra) list[used] = ',';
    memcpy(list + used + extra, name, n + 1); return true;
}

// Growable list of dump lines with the objects behind them; sorted by id for the dump.
struct ChromaEnvLines {
    struct Ref { void* transform; void* object; unsigned flags; };
    char** items; Ref* refs; size_t count, capacity; bool full;
    ChromaEnvLines() : items(NULL), refs(NULL), count(0), capacity(0), full(false) {}
    ~ChromaEnvLines() { clear(); }
    void clear() { for (size_t i = 0; i < count; ++i) free(items[i]); free(items); free(refs); items = NULL; refs = NULL; count = capacity = 0; full = false; }
    bool add(const char* text, void* transform = NULL, void* object = NULL, unsigned flags = 0) {
        if (!text || count >= kEnvMaxObjects) { full = true; return false; }
        if (count == capacity) {
            size_t grown = capacity ? capacity * 2 : 256;
            char** bigger = (char**)realloc(items, grown * sizeof(char*));
            if (!bigger) { full = true; return false; }
            items = bigger;
            Ref* more = (Ref*)realloc(refs, grown * sizeof(Ref));
            if (!more) { full = true; return false; }
            refs = more; capacity = grown;
        }
        size_t n = strlen(text); char* copy = (char*)malloc(n + 1);
        if (!copy) { full = true; return false; }
        memcpy(copy, text, n + 1); items[count] = copy;
        refs[count].transform = transform; refs[count].object = object; refs[count].flags = flags; ++count; return true;
    }
    // Ordinal by the first column only (a tab ends the id), so a parent sorts before its children.
    static int compare(const char* a, const char* b) {
        const unsigned char* x = (const unsigned char*)a; const unsigned char* y = (const unsigned char*)b;
        for (;; ++x, ++y) {
            unsigned cx = *x == '\t' ? 0 : *x, cy = *y == '\t' ? 0 : *y;
            if (cx != cy) return cx < cy ? -1 : 1;
            if (!cx) return 0;
        }
    }
    // Shell sort (Ciura gaps): no libc qsort import in the plugin.
    void sort() {
        static const size_t gaps[] = {1750, 701, 301, 132, 57, 23, 10, 4, 1};
        for (size_t g = 0; g < sizeof(gaps) / sizeof(gaps[0]); ++g)
            for (size_t gap = gaps[g], i = gap; i < count; ++i) {
                char* item = items[i]; Ref ref = refs[i]; size_t j = i;
                for (; j >= gap && compare(items[j - gap], item) > 0; j -= gap) { items[j] = items[j - gap]; refs[j] = refs[j - gap]; }
                items[j] = item; refs[j] = ref;
            }
    }
private:
    ChromaEnvLines(const ChromaEnvLines&);
    ChromaEnvLines& operator=(const ChromaEnvLines&);
};

// C2 (level 11): Chroma's Standard material (MaterialsManager) on the game's Custom/SimpleLit. Keywords:
// the 8 of Chroma's Standard list the shader knows, then 16 options every matching PS4 variant has.
static const char* const kChromaStandardKeywords[] = {
    "DIFFUSE", "FOG", "HEIGHT_FOG", "REFLECTION_PROBE_BOX_PROJECTION", "SPECULAR", "_ACES_APPROACH_AFTER_EMISSIVE",
    "_EMISSIONCOLORTYPE_FLAT", "MULTIPLY_REFLECTIONS", "_DIFFUSE_TEXTURE_SOURCE_TEXTURE", "_DISSOLVEALPHA_CLIP",
    "_DISSOLVE_GRID_NONE", "_DISTORTION_TARGET_MPM", "_EMISSION_ALPHA_SOURCE_EMISSION_G", "_EMISSION_TEXTURE_SOURCE_TEXTURE",
    "_MASKBLEND_MULTIPLY", "_METALLIC_TEXTURE_NONE", "_OCCLUSION_SOURCE_TEXTURE", "_PARALLAX_MASKING_NONE", "_PARALLAX_NONE",
    "_PARALLAX_PROJECTION_PLANAR", "_PROBE_CALCULATION_FAST", "_SECONDARY_MASK_BLEND_MULTIPLY", "_SECONDARY_UVS_NONE",
    "_SMOOTHNESS_TEXTURE_NONE"};
static const int kChromaStandardKeywordCount = (int)(sizeof(kChromaStandardKeywords) / sizeof(kChromaStandardKeywords[0]));
static const char kChromaStandardShader[] = "Custom/SimpleLit";
// GameObject names of Chroma's primitives (GeometryFactory: <type><shader>), by ChromaEnvEntry::geometry_type.
static const char* const kChromaGeometryNames[kChromaGeometryTypes] = {
    "SphereStandard", "CapsuleStandard", "CylinderStandard", "CubeStandard", "PlaneStandard", "QuadStandard"};
// One material per colour, kept across levels (a colourless material is (0, 0, 0, 0), Chroma's default).
// `level` stamps the last level that used an entry; with 64 in use, the oldest entry the current level has
// not used is reused (`evicted` = it: the caller destroys its old material first).
static const int32_t kChromaStandardGiFlags = 1;   // MaterialGlobalIlluminationFlags.RealtimeEmissive
struct ChromaMaterialCache {
    struct Item { float rgba[4]; void* material; uint32_t handle; uint32_t level; };
    Item items[kChromaMaxMaterials]; int count;
};
// The item of this colour (all four floats equal), a new or reused one, or NULL when this level uses all 64.
inline ChromaMaterialCache::Item* chroma_material_find(ChromaMaterialCache& cache, const float rgba[4], uint32_t level,
                                                       ChromaMaterialCache::Item*& evicted) {
    evicted = NULL;
    for (int i = 0; i < cache.count; ++i)
        if (!memcmp(cache.items[i].rgba, rgba, sizeof(cache.items[i].rgba))) { cache.items[i].level = level; return &cache.items[i]; }
    ChromaMaterialCache::Item* item = NULL;
    if (cache.count < kChromaMaxMaterials) { item = &cache.items[cache.count++]; item->material = NULL; item->handle = 0; }
    else {
        for (int i = 0; i < cache.count; ++i)
            if (cache.items[i].level != level && (!item || cache.items[i].level < item->level)) item = &cache.items[i];
        if (!item) return NULL;
        evicted = item;
    }
    memcpy(item->rgba, rgba, sizeof(item->rgba)); item->level = level;
    return item;
}
struct ChromaEnvHost {
    const Api* api;
    const PaletteApis* classes;   // filled by main.cpp; may still be empty, then nothing runs
    void (*log)(const char*);
    // Stage 5c2: set when the LateUpdateRing and Refresh hooks are in; rings and boxes
    // then take the map's position/rotation/scale. NULL: those parts are skipped (5a).
    ChromaEnvOffsets* offsets;
    // Stage 5c4: the plugin's live light-key table (Chroma LightWithIdRegisterer /
    // LightIDTableManager). NULL: lights still change type, no keys are kept.
    const struct ChromaEnvLightHooks* lights;
    // C1 (level 10): objects of entries with tracks are bound here (needs `offsets` with anim_calls). NULL: none.
    ChromaAnimTargets* anim;
    // C2 (level 11): the module base; overloaded methods (Material..ctor(Shader), SetFloat(string, float)) are
    // accepted only when their code is the 2.04 one. 0: geometry is off.
    uintptr_t base;
};
struct ChromaEnvLightHooks {
    void (*mark)(void* light);                                   // MarkForTableRegister: its next registration adds a key
    void (*request)(void* light, int32_t key);                   // SetRequestedId (used only by a marked light)
    void (*release)(void* manager, void* light, int32_t lights_id);   // ForceUnregister: its slot dies, its key goes
};
// Stage 5c4: copy lights registered at the end of the apply (Chroma: in Start, after
// every entry); more than this register at once, in entry order.
static const size_t kEnvMaxPendingLights = 4096;
// Walks the loaded environment scenes and writes `<folder><scene>.txt`.
// Returns the number of objects written (0 on any failure; reason in the log).
size_t chroma_env_dump(const ChromaEnvHost& host, const char* folder);
// Stage 5a/5b: switches off GradientBackground (every Chroma level, like Chroma)
// and, when `chart.env_name` is a loaded environment scene, applies the chart's
// entries in file order; a "duplicate" entry copies each found object and
// changes only the copies, whose ids later entries can find. Logs one summary
// line. False when nothing could run. `left_handed`: the player's mode for this
// level; Chroma mirrors every transform then (stage 5c1).
bool chroma_env_apply(const ChromaEnvHost& host, const ChromaChart& chart, bool left_handed);
// Stage 5d (V2 `_propID`, Chroma LightColorizer.LightsPropagationGrouped): the propagation key of each of `count`
// lights in list order -- chroma_prop_key(world z, index of its TrackLaneRing in the first ring manager that lists it)
// or kPropNone for a light that is not a Component (or NULL). Managed calls through runtime_invoke, exceptions caught;
// call on a level load only (after chroma_env_apply). False: a Unity call failed (logged), keys unusable.
bool chroma_env_prop_keys(const ChromaEnvHost& host, void* const* lights, uint16_t count, int32_t* keys);
// C2 (level 11, V2 fog track, Heck FogAnimatorV2): the level's own BloomFogEnvironmentParams, a copy of
// BloomFogSO._defaultFogParams put in BloomFogSO._transitionFogParams (_transition stays as it is until the
// track's first value). The previous level's copy is destroyed first. The game's BloomFogEnvironment.OnEnable
// sets _transition 0 and _transitionFogParams = its own params on every scene load (2.04 disassembly), so
// neither survives the level. Call on the main thread after chroma_env_apply; false: logged, fog stays the game's.
struct ChromaFogTarget {
    void* so; void* params; uint32_t handle;     // params: GC handle `handle`
    void* update; const void* update_mi;         // compiled BloomFogSO.UpdateShaderParams (allocation-free)
};
bool chroma_env_fog(const ChromaEnvHost& host, ChromaFogTarget& target);
// Plain field write only (any thread): _transitionFogParams back to the default params when it still shows
// ours. _transition is left to the next scene's OnEnable, which resets it and updates the shader.
void chroma_env_fog_release(ChromaFogTarget& target);
} // namespace BsdAdditive

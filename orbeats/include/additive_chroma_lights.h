// Stage 3b (Chroma lightID): per-light state of one light group. Pure logic,
// no game types: the hooks in src/chroma.cpp read the game and call into this.
// Spec: docs/plans/2026-11-12-chroma-stage3b-lightid-spec.md, section 4.
//
// A light either follows the game's group tween (kLightFollow) or keeps its own
// copy of the group's look from the moment an event stopped selecting it
// (kLightConst / kLightTween). Invariant: a following light shows the last event
// that selected it, exactly like Chroma's per-light tweens.
#pragma once
#include <stddef.h>
#include <stdint.h>
#include <string.h>
namespace BsdAdditive {
static const uint16_t kLightGroupMax = 1024;   // lights per group (Chroma's lightID lists are smaller)
enum LightMode { kLightFollow = 0, kLightConst = 1, kLightTween = 2 };
// The fields Tween<Color>.Update reads (2.04).
struct LightTween { float from[4], to[4]; float start, delay, duration; int32_t ease; };
struct LightState { uint8_t mode; float color[4]; LightTween tween; };   // color: kLightConst only
// The group's look right before an event: a running tween, or a constant colour.
struct GroupLook { bool running; float color[4]; LightTween tween; };
struct LightGroup {
    uintptr_t manager; int32_t id;      // key: LightWithIdManager and lightsID
    uintptr_t* keys; LightState* state; // capacity kLightGroupMax each, owned by the caller
    uint16_t count, own, running;       // recorded lights; lights not following; of them with a tween
    uint32_t full;                      // registrations refused because the group was full
};
inline void light_group_init(LightGroup& g, uintptr_t manager, int32_t id, uintptr_t* keys, LightState* state) {
    g.manager = manager; g.id = id; g.keys = keys; g.state = state; g.count = g.own = g.running = 0; g.full = 0;
}
inline int light_find(const LightGroup& g, uintptr_t key) {
    for (uint16_t i = 0; i < g.count; ++i) if (g.keys[i] == key) return i;
    return -1;
}
// Chroma's list: first registration order, never removed, never twice.
inline bool light_record(LightGroup& g, uintptr_t key) {
    if (!key || light_find(g, key) >= 0) return true;
    if (g.count >= kLightGroupMax) { ++g.full; return false; }
    g.keys[g.count] = key; memset(&g.state[g.count], 0, sizeof(LightState)); ++g.count;
    return true;
}
// Chroma ForceUnregister (stage 5c4): the light's slot stays (null in Chroma's list), so
// later lights keep their indices; registering the light again appends it.
inline void light_kill(LightGroup& g, int index) {
    if (index < 0 || index >= g.count) return;
    g.keys[index] = 0; memset(&g.state[index], 0, sizeof(LightState));
}
inline void light_recount(LightGroup& g) {
    g.own = g.running = 0;
    for (uint16_t i = 0; i < g.count; ++i) { if (g.state[i].mode != kLightFollow) ++g.own; if (g.state[i].mode == kLightTween) ++g.running; }
}
// An event with lights: followers it does not select take `look`; the selected ones follow.
// Returns how many indices fell outside the group (Chroma skips them too).
inline uint32_t light_select(LightGroup& g, const uint16_t* ids, uint16_t n, const GroupLook& look) {
    uint8_t chosen[kLightGroupMax]; memset(chosen, 0, sizeof(chosen));
    uint32_t outside = 0;
    for (uint16_t k = 0; k < n; ++k) { if (ids[k] < g.count) chosen[ids[k]] = 1; else ++outside; }
    for (uint16_t i = 0; i < g.count; ++i) {
        LightState& s = g.state[i];
        if (chosen[i]) { s.mode = kLightFollow; continue; }
        if (s.mode != kLightFollow) continue;
        if (look.running) { s.mode = kLightTween; s.tween = look.tween; }
        else { s.mode = kLightConst; memcpy(s.color, look.color, sizeof(s.color)); }
    }
    light_recount(g);
    return outside;
}
inline void light_all_follow(LightGroup& g) {
    for (uint16_t i = 0; i < g.count; ++i) g.state[i].mode = kLightFollow;
    g.own = g.running = 0;
}
// Tween<Color>.Update (2.04): elapsed clamped to duration + delay + 0.001, then
// progress = max(0, elapsed - delay) / duration (1 for a zero duration).
inline float light_progress(const LightTween& t, float now) {
    float elapsed = now - t.start, cap = t.duration + t.delay + 0.001f;
    if (elapsed > cap) elapsed = cap;
    if (!(t.duration > 0.0f)) return 1.0f;
    float p = elapsed - t.delay; if (p < 0.0f) p = 0.0f;
    return p / t.duration;
}
inline bool light_tween_done(const LightTween& t, float now) { return now - t.start >= t.duration + t.delay; }

// Stage 5d: V2 `_propID` (Chroma LightColorizer.LightsPropagationGrouped). Each light of a type gets a key --
// Mathf.RoundToInt(world z), or 1000 + its ring's index when a TrackLaneRing is the light's object or an ancestor --
// and the groups are numbered in the order their key first appears in the light list. Lights that are not
// MonoBehaviours (LightWithIds.LightWithId) or are gone have no group.
static const int32_t kPropNone = INT32_MIN;
static const uint16_t kPropNoGroup = 0xFFFF;
// Mathf.RoundToInt (Math.Round: halves to the even neighbour); NaN or beyond +-2^30: kPropNone.
inline int32_t chroma_round_even(float z) {
    if (!(z > -1073741824.0f && z < 1073741824.0f)) return kPropNone;
    const double f = z;
    int64_t r = (int64_t)f; if ((double)r > f) --r;   // floor
    const double rest = f - (double)r;
    if (rest > 0.5 || (rest == 0.5 && (r & 1))) ++r;
    return (int32_t)r;
}
inline int32_t chroma_prop_key(float world_z, int32_t ring_index) { return ring_index >= 0 ? 1000 + ring_index : chroma_round_even(world_z); }
// group_of_light[i] for keys[0..n); returns the number of groups.
inline uint16_t chroma_prop_groups(const int32_t* keys, size_t n, uint16_t* group_of_light) {
    static int32_t seen[kLightGroupMax];
    uint16_t groups = 0;
    for (size_t i = 0; i < n && i < kLightGroupMax; ++i) {
        group_of_light[i] = kPropNoGroup;
        if (keys[i] == kPropNone) continue;
        uint16_t g = 0;
        while (g < groups && seen[g] != keys[i]) ++g;
        if (g == groups) seen[groups++] = keys[i];
        group_of_light[i] = g;
    }
    return groups;
}
// The lights an event with `_propID` selects: indices (ascending) of the lights in the listed groups. Chroma skips
// group numbers past the last group; they are added to `outside`. `out` holds up to n indices.
inline uint16_t chroma_prop_select(const uint16_t* group_of_light, uint16_t n, uint16_t groups, const uint16_t* ids, uint16_t id_count,
                                   uint16_t* out, uint32_t& outside) {
    uint8_t wanted[kLightGroupMax]; memset(wanted, 0, sizeof(wanted));
    for (uint16_t k = 0; k < id_count; ++k) { if (ids[k] < groups && ids[k] < kLightGroupMax) wanted[ids[k]] = 1; else ++outside; }
    uint16_t count = 0;
    for (uint16_t i = 0; i < n; ++i) if (group_of_light[i] != kPropNoGroup && wanted[group_of_light[i]]) out[count++] = i;
    return count;
}
typedef float (*LightEase)(float, int32_t, const void*);   // Interpolation.Interpolate(t, easeType)
// ColorTween.GetValue: from + (to - from) * ease(progress).
inline void light_tween_color(const LightTween& t, float now, LightEase ease, float out[4]) {
    const float e = ease(light_progress(t, now), t.ease, NULL);
    for (int k = 0; k < 4; ++k) out[k] = t.from[k] + (t.to[k] - t.from[k]) * e;
}
// Colour of an own light at `now`; a finished tween becomes constant (one last colour).
inline void light_own_color(LightState& s, float now, LightEase ease, float out[4]) {
    if (s.mode == kLightTween) {
        light_tween_color(s.tween, now, ease, out);
        if (light_tween_done(s.tween, now)) { s.mode = kLightConst; memcpy(s.color, out, sizeof(s.color)); }
        return;
    }
    memcpy(out, s.color, sizeof(s.color));
}

// Stage 5c4: Chroma's LightIDTableManager for the light types 0..4 (lightsID type + 1):
// key -> index into the group's list. Keys sorted for the event-time lookup; `order`
// keeps the insertion sequence that UnregisterIndex's first-match search follows.
static const uint16_t kLightTableMax = 1024;   // like a group: no more lights to index
static const int kLightTableTypes = 5;
struct LightTableType { bool present; uint16_t count; int32_t key[kLightTableMax]; uint16_t index[kLightTableMax]; uint32_t order[kLightTableMax]; };
struct LightTable { LightTableType type[kLightTableTypes]; uint32_t next, full, missing; };
inline void light_table_clear(LightTable& t) {
    for (int k = 0; k < kLightTableTypes; ++k) { t.type[k].present = true; t.type[k].count = 0; }   // Chroma's default table
    t.next = t.full = t.missing = 0;
}
inline int light_table_slot(const LightTableType& t, int32_t key) {   // first position with key >= `key`
    int low = 0, high = t.count;
    while (low < high) { int mid = (low + high) / 2; if (t.key[mid] < key) low = mid + 1; else high = mid; }
    return low;
}
inline int32_t light_table_find(const LightTable& t, int kind, int32_t key) {   // index, or -1
    if (kind < 0 || kind >= kLightTableTypes) return -1;
    const LightTableType& m = t.type[kind]; const int i = light_table_slot(m, key);
    return i < m.count && m.key[i] == key ? m.index[i] : -1;
}
// GetActiveTableValue(...) ?? key.
inline int32_t light_table_resolve(const LightTable& t, int kind, int32_t key) {
    const int32_t index = light_table_find(t, kind, key);
    return index >= 0 ? index : key;
}
inline bool light_table_add(LightTable& t, int kind, int32_t key, uint16_t index) {
    LightTableType& m = t.type[kind];
    if (m.count >= kLightTableMax) { ++t.full; return false; }
    const int i = light_table_slot(m, key);
    if (i < m.count && m.key[i] == key) return false;
    memmove(&m.key[i + 1], &m.key[i], sizeof(m.key[0]) * (size_t)(m.count - i));
    memmove(&m.index[i + 1], &m.index[i], sizeof(m.index[0]) * (size_t)(m.count - i));
    memmove(&m.order[i + 1], &m.order[i], sizeof(m.order[0]) * (size_t)(m.count - i));
    m.key[i] = key; m.index[i] = index; m.order[i] = t.next++; ++m.count;
    return true;
}
// The sidecar's stock table: per type a count (absent: 0xFFFF) and (key, index) pairs in order.
inline void light_table_load(LightTable& t, const uint16_t counts[kLightTableTypes], const uint16_t* pairs) {
    light_table_clear(t);
    for (int k = 0; k < kLightTableTypes; ++k) {
        if (counts[k] == 0xFFFF) { t.type[k].present = false; continue; }
        for (uint16_t n = 0; n < counts[k]; ++n, pairs += 2) light_table_add(t, k, pairs[0], pairs[1]);
    }
}
// RegisterIndex: the requested key (+1 while taken), else max + 1 (0 for an empty type).
// A lightsID the table lacks registers nothing (Chroma warns). Returns the key, or -1.
inline int32_t light_table_register(LightTable& t, int kind, uint16_t index, bool requested, int32_t key) {
    if (kind < 0 || kind >= kLightTableTypes || !t.type[kind].present) { ++t.missing; return -1; }
    LightTableType& m = t.type[kind];
    if (requested) { while (light_table_find(t, kind, key) >= 0) ++key; }
    else key = m.count ? m.key[m.count - 1] + 1 : 0;
    return light_table_add(t, kind, key, index) ? key : -1;
}
// UnregisterIndex: the first-inserted key holding `index` goes.
inline bool light_table_unregister(LightTable& t, int kind, uint16_t index) {
    if (kind < 0 || kind >= kLightTableTypes || !t.type[kind].present) return false;
    LightTableType& m = t.type[kind]; int best = -1;
    for (int i = 0; i < m.count; ++i) if (m.index[i] == index && (best < 0 || m.order[i] < m.order[best])) best = i;
    if (best < 0) return false;
    memmove(&m.key[best], &m.key[best + 1], sizeof(m.key[0]) * (size_t)(m.count - best - 1));
    memmove(&m.index[best], &m.index[best + 1], sizeof(m.index[0]) * (size_t)(m.count - best - 1));
    memmove(&m.order[best], &m.order[best + 1], sizeof(m.order[0]) * (size_t)(m.count - best - 1));
    --m.count; return true;
}
} // namespace

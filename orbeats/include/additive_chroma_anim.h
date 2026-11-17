// Chroma group C, C1: AnimateTrack keyframes of a BSDACHR8 chart (Heck CoroutineEventManager,
// PointDefinition, Easings.cs). No SDK/game dependency and no libm: the production code runs
// unchanged under host sanitizers. Buffers come from `init`; `advance` never allocates.
#pragma once
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include "additive_chroma.h"
#include "additive_chroma_env.h"
namespace BsdAdditive {

// ── libm-free helpers (double; errors < 1e-12 over the ranges used here) ──
inline double chroma_anim_sqrt(double x) {
    if (!(x > 0.0)) return 0.0;
    uint64_t bits; memcpy(&bits, &x, 8); bits = (bits >> 1) + (UINT64_C(1023) << 51);   // halves the exponent
    double g; memcpy(&g, &bits, 8);
    for (int i = 0; i < 6; ++i) g = 0.5 * (g + x / g);
    return g;
}
inline double chroma_anim_exp2(double x) {
    if (!(x > -1000.0)) return 0.0;
    if (x > 1000.0) x = 1000.0;
    double n = (double)(long long)x; if (n > x) n -= 1.0;    // floor
    const double y = (x - n) * 0.69314718055994530942;     // e^y, y in [0, ln 2)
    double term = 1.0, sum = 1.0;
    for (int k = 1; k < 22; ++k) { term *= y / k; sum += term; }
    long long e = (long long)n;
    while (e > 1000) { sum *= 1.0715086071862673e301; e -= 1000; }   // 2^1000
    while (e < -1000) { sum *= 9.332636185032189e-302; e += 1000; }  // 2^-1000
    const uint64_t bits = (uint64_t)(e + 1023) << 52; double scale; memcpy(&scale, &bits, 8);
    return e < -1022 ? 0.0 : sum * scale;
}
inline void chroma_anim_sincos(double x, double& s, double& c) {
    const double pi = 3.14159265358979323846, two_pi = 2.0 * pi;
    if (!(x > -1.0e6 && x < 1.0e6)) { s = 0.0; c = 1.0; return; }
    const double turns = x / two_pi; const long long k = (long long)(turns < 0 ? turns - 0.5 : turns + 0.5);
    x -= (double)k * two_pi;
    double sign_c = 1.0;
    if (x > pi / 2) { x = pi - x; sign_c = -1.0; } else if (x < -pi / 2) { x = -pi - x; sign_c = -1.0; }
    const double x2 = x * x; double ts = x, tc = 1.0, sn = x, cs = 1.0;
    for (int i = 1; i < 12; ++i) { ts *= -x2 / ((2 * i) * (2 * i + 1)); tc *= -x2 / ((2 * i - 1) * (2 * i)); sn += ts; cs += tc; }
    s = sn; c = sign_c * cs;
}
inline double chroma_anim_atan(double z) {   // |z| <= 1
    for (int i = 0; i < 2; ++i) z = z / (1.0 + chroma_anim_sqrt(1.0 + z * z));   // atan(z) = 2 atan(z / (1 + sqrt(1 + z^2)))
    const double z2 = z * z; double term = z, sum = z;
    for (int k = 1; k < 30; ++k) { term *= -z2; sum += term / (2 * k + 1); }
    return 4.0 * sum;
}
inline double chroma_anim_atan2(double y, double x) {
    const double pi = 3.14159265358979323846;
    if (x == 0.0 && y == 0.0) return 0.0;
    const double ax = x < 0 ? -x : x, ay = y < 0 ? -y : y;
    double a = ay <= ax ? chroma_anim_atan(ay / ax) : pi / 2 - chroma_anim_atan(ax / ay);
    if (x < 0) a = pi - a;
    return y < 0 ? -a : a;
}

// ── Heck Easings.cs; ids as the sidecar: 1 linear, 2 + 3 * base + kind (In, Out, InOut) ──
inline double chroma_bounce_out(double p) {
    double x = 121.0 / 16.0 * p * p, q, v;
    q = p - 6.0 / 11.0; v = 363.0 / 40.0 * q * q + 7.0 / 10.0; if (v < x) x = v;
    q = p - 179.0 / 220.0; v = 4356.0 / 361.0 * q * q + 91.0 / 100.0; if (v < x) x = v;
    q = p - 19.0 / 20.0; v = 54.0 / 5.0 * q * q + 973.0 / 1000.0; if (v < x) x = v;
    return x;
}
inline double chroma_back(double f) { double s, c; chroma_anim_sincos(f * 3.14159265358979323846, s, c); return f * f * f - f * s; }
inline double chroma_ease_d(uint8_t id, double p) {
    const double half_pi = 1.57079632679489661923, eps = 1.401298464324817e-45;
    double s, c, f, x, t;
    switch (id) {
    case 2: chroma_anim_sincos(half_pi * p, s, c); return 1.0 - c;
    case 3: chroma_anim_sincos(half_pi * p, s, c); return s;
    case 4: chroma_anim_sincos(half_pi * p, s, c); return s * s;
    case 5: return p * p;
    case 6: return (2.0 - p) * p;
    case 7: x = p - 0.5; return (x - x * (x < 0 ? -x : x)) * 2.0 + 0.5;
    case 8: return p * p * p;
    case 9: f = 1.0 - p; return 1.0 - f * f * f;
    case 10: f = p - 0.5; x = f < 0 ? -f : f; return ((4.0 * x - 6.0) * x + 3.0) * f + 0.5;
    case 11: return p * p * p * p;
    case 12: f = 1.0 - p; return 1.0 - f * f * f * f;
    case 13: f = p - 0.5; x = f < 0 ? -f : f; t = x * -8.0 + 16.0; t = t * x - 12.0; t = t * x + 4.0; return t * f + 0.5;
    case 14: return p * p * p * p * p;
    case 15: f = 1.0 - p; return 1.0 - f * f * f * f * f;
    case 16: f = p - 0.5; x = f < 0 ? -f : f; t = x * 16.0 - 40.0; t = t * x + 40.0; t = t * x - 20.0; t = t * x + 5.0; return t * f + 0.5;
    case 17: return p <= 0.0 ? p : chroma_anim_exp2(10.0 * p) / 1023.0 - 1.0 / 1023.0;
    case 18: return p > 1.0 ? p : 1024.0 / 1023.0 - 1024.0 / 1023.0 * chroma_anim_exp2(-10.0 * p);
    case 19:
        if (p > 1.0) return p;
        p = p * 20.0 - 10.0;
        return p < 0 ? 0.5 - (512.0 / 1023.0 - 512.0 / 1023.0 * chroma_anim_exp2(p)) : 0.5 + (512.0 / 1023.0 - 512.0 / 1023.0 * chroma_anim_exp2(-p));
    case 20: x = 1.0 - p * p; return 1.0 - chroma_anim_sqrt(x > eps ? x : eps);
    case 21: x = (2.0 - p) * p; return chroma_anim_sqrt(x > eps ? x : eps);
    case 22:
        if (p < 0.5) { x = 0.25 - p * p; return 0.5 - chroma_anim_sqrt(x > eps ? x : eps); }
        p -= 1.0; x = 0.25 - p * p; return 0.5 + chroma_anim_sqrt(x > eps ? x : eps);
    case 23: return chroma_back(p);
    case 24: return 1.0 - chroma_back(1.0 - p);
    case 25: return p < 0.5 ? 0.5 * chroma_back(2.0 * p) : 0.5 * (1.0 - chroma_back(1.0 - (2.0 * p - 1.0))) + 0.5;
    case 26: chroma_anim_sincos(13.0 * half_pi * p, s, c); return s * chroma_anim_exp2(10.0 * (p - 1.0));
    case 27: chroma_anim_sincos(-13.0 * half_pi * (p + 1.0), s, c); return s * chroma_anim_exp2(-10.0 * p) + 1.0;
    case 28:
        if (p < 0.5) { chroma_anim_sincos(13.0 * half_pi * (2.0 * p), s, c); return 0.5 * s * chroma_anim_exp2(10.0 * (2.0 * p - 1.0)); }
        chroma_anim_sincos(-13.0 * half_pi * (2.0 * p), s, c); return 0.5 * (s * chroma_anim_exp2(-10.0 * (2.0 * p - 1.0)) + 2.0);
    case 29: return 1.0 - chroma_bounce_out(1.0 - p);
    case 30: return chroma_bounce_out(p);
    case 31: return p < 0.5 ? 0.5 * (1.0 - chroma_bounce_out(1.0 - p * 2.0)) : 0.5 * chroma_bounce_out(p * 2.0 - 1.0) + 0.5;
    default: return p;   // 1 linear (the decoder refuses anything outside 1..31)
    }
}
inline float chroma_ease(uint8_t id, float t) { return (float)chroma_ease_d(id, t); }

// Unity Quaternion.SlerpUnclamped (shortest arc), normalised.
inline void chroma_slerp(const float a[4], const float b_in[4], double t, float out[4]) {
    double b[4] = {b_in[0], b_in[1], b_in[2], b_in[3]};
    double dot = a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3];
    if (dot < 0) { for (int i = 0; i < 4; ++i) b[i] = -b[i]; dot = -dot; }
    double q[4];
    if (dot > 0.9999995) { for (int i = 0; i < 4; ++i) q[i] = a[i] + (b[i] - a[i]) * t; }
    else {
        if (dot > 1.0) dot = 1.0;
        const double sin_theta = chroma_anim_sqrt(1.0 - dot * dot), theta = chroma_anim_atan2(sin_theta, dot);
        double s0, c0, s1, c1; chroma_anim_sincos((1.0 - t) * theta, s0, c0); chroma_anim_sincos(t * theta, s1, c1);
        for (int i = 0; i < 4; ++i) q[i] = (s0 * a[i] + s1 * b[i]) / sin_theta;
    }
    const double n = chroma_anim_sqrt(q[0] * q[0] + q[1] * q[1] + q[2] * q[2] + q[3] * q[3]);
    for (int i = 0; i < 4; ++i) out[i] = (float)(n > 0 ? q[i] / n : (i == 3 ? 1.0 : 0.0));
}

// One (track, property): the event driving it and its current value.
struct ChromaAnimSlot { uint32_t event; uint16_t seg; uint8_t has, active, listed; float v[4]; };

struct ChromaAnim {
    const ChromaChart* chart; ChromaAnimSlot* slots; uint32_t* list; uint8_t* dirty;
    uint32_t slot_count, active_count, next, active_max; uint16_t tracks; float last;

    // Buffers sized by the chart. On false call free() as well (partial buffers).
    bool init(const ChromaChart& c, void* (*allocate)(size_t)) {
        memset(this, 0, sizeof(*this));
        chart = &c; tracks = c.track_total; slot_count = (uint32_t)tracks * kAnimPropCount;
        slots = (ChromaAnimSlot*)allocate(sizeof(ChromaAnimSlot) * ((size_t)slot_count + 1));
        list = (uint32_t*)allocate(sizeof(uint32_t) * ((size_t)slot_count + 1));
        dirty = (uint8_t*)allocate((size_t)tracks + 1);
        if (!slots || !list || !dirty) return false;
        reset();
        return true;
    }
    void free(void (*release)(void*)) {
        if (release) { release(slots); release(list); release(dirty); }
        memset(this, 0, sizeof(*this));
    }
    void reset() {
        if (slots) memset(slots, 0, sizeof(ChromaAnimSlot) * slot_count);
        if (dirty) memset(dirty, 0, tracks);
        active_count = next = active_max = 0; last = 0.0f;
    }
    void clear_dirty() { if (dirty) memset(dirty, 0, tracks); }
    bool value(uint16_t track, uint8_t prop, float out[4]) const {
        if (!slots || track >= tracks || prop >= kAnimPropCount) return false;
        const ChromaAnimSlot& s = slots[track * kAnimPropCount + prop];
        if (!s.has) return false;
        memcpy(out, s.v, sizeof(s.v));
        return true;
    }
    // Starts every event with time <= now in order (a new event of a (track, property) replaces the
    // previous one), then updates the running ones. A jump back in time replays from the start.
    void advance(float now) {
        if (!chart || !slots) return;
        if (now < last - 0.05f) reset();
        last = now;
        while (next < chart->anim_count && chart->anim[next].time <= now) start(next++);
        for (uint32_t i = 0; i < active_count;) {
            ChromaAnimSlot& s = slots[list[i]];
            if (s.active) update(list[i], now);
            if (!s.active) { s.listed = 0; list[i] = list[--active_count]; } else ++i;
        }
        if (active_count > active_max) active_max = active_count;
    }

private:
    void start(uint32_t index) {
        const ChromaAnimEvent& e = chart->anim[index];
        const uint32_t k = (uint32_t)e.track * kAnimPropCount + e.prop;
        ChromaAnimSlot& s = slots[k];
        s.event = index; s.seg = 0;
        if (e.flags & kAnimInstant) { s.active = 0; write(k, e, chroma_ease_d(e.easing, 1.0)); return; }
        s.active = 1;
        if (!s.listed) { s.listed = 1; list[active_count++] = k; }
    }
    void update(uint32_t k, float now) {
        ChromaAnimSlot& s = slots[k]; const ChromaAnimEvent& e = chart->anim[s.event];
        const double cycles = ((double)now - e.time) / e.duration;
        if (cycles >= (double)e.repeat + 1.0) { s.active = 0; write(k, e, chroma_ease_d(e.easing, 1.0)); return; }
        double whole = (double)(long long)cycles; if (whole > cycles) whole -= 1.0;
        write(k, e, chroma_ease_d(e.easing, cycles - whole));
    }
    void write(uint32_t k, const ChromaAnimEvent& e, double t) {
        ChromaAnimSlot& s = slots[k];
        const ChromaAnimPoint* p = chart->points + e.first_point; const uint16_t n = e.point_count;
        const bool rotation = chroma_anim_rotation(e.prop);
        float v[4] = {0, 0, 0, 0};
        if (n == 1 || t <= p[0].t) memcpy(v, p[0].v, sizeof(v));
        else if (t >= p[n - 1].t) memcpy(v, p[n - 1].v, sizeof(v));
        else {
            uint16_t l = s.seg;
            if (l >= n - 1 || p[l].t > t) {   // time went back: binary search for the last point with t' <= t
                uint16_t lo = 0, hi = (uint16_t)(n - 1);
                while (hi - lo > 1) { const uint16_t mid = (uint16_t)((lo + hi) / 2); if (p[mid].t <= t) lo = mid; else hi = mid; }
                l = lo;
            }
            while (p[l + 1].t <= t) ++l;
            s.seg = l;
            const double f = chroma_ease_d(p[l + 1].easing, (t - p[l].t) / (p[l + 1].t - p[l].t));
            if (rotation) chroma_slerp(p[l].v, p[l + 1].v, f, v);
            else for (int j = 0; j < 3; ++j) v[j] = (float)(p[l].v[j] + (p[l + 1].v[j] - p[l].v[j]) * f);
        }
        if (!s.has || memcmp(v, s.v, sizeof(v))) { memcpy(s.v, v, sizeof(v)); s.has = 1; dirty[e.track] = 1; }
    }
};

// What the tracks of one object set this frame (Heck TransformController): positions add up,
// scales and rotations multiply in track order; local position/rotation win over world ones.
struct ChromaAnimPose { uint8_t has; EnvVec scale, position; EnvQuat rotation; bool local_position, local_rotation; };
inline bool chroma_anim_pose(const ChromaAnim& anim, const uint16_t* tracks, uint8_t n, bool mirror, ChromaAnimPose& out) {
    memset(&out, 0, sizeof(out));
    EnvVec world = {0, 0, 0}, local = {0, 0, 0}, scale = {1, 1, 1};
    EnvQuat rot = {0, 0, 0, 1}, local_rot = {0, 0, 0, 1};
    uint8_t has = 0;
    for (uint8_t i = 0; i < n; ++i) {
        float v[4];
        if (anim.value(tracks[i], kAnimPosition, v)) { world.x += v[0]; world.y += v[1]; world.z += v[2]; has |= 1 << kAnimPosition; }
        if (anim.value(tracks[i], kAnimLocalPosition, v)) { local.x += v[0]; local.y += v[1]; local.z += v[2]; has |= 1 << kAnimLocalPosition; }
        if (anim.value(tracks[i], kAnimScale, v)) { scale.x *= v[0]; scale.y *= v[1]; scale.z *= v[2]; has |= 1 << kAnimScale; }
        if (anim.value(tracks[i], kAnimRotation, v)) { EnvQuat q = {v[0], v[1], v[2], v[3]}; rot = env_quat_mul(rot, q); has |= 1 << kAnimRotation; }
        if (anim.value(tracks[i], kAnimLocalRotation, v)) { EnvQuat q = {v[0], v[1], v[2], v[3]}; local_rot = env_quat_mul(local_rot, q); has |= 1 << kAnimLocalRotation; }
    }
    out.local_position = (has & (1 << kAnimLocalPosition)) != 0;
    out.local_rotation = (has & (1 << kAnimLocalRotation)) != 0;
    if (has & ((1 << kAnimPosition) | (1 << kAnimLocalPosition))) { out.has |= 1 << kAnimPosition; out.position = out.local_position ? local : world; }
    if (has & ((1 << kAnimRotation) | (1 << kAnimLocalRotation))) { out.has |= 1 << kAnimRotation; out.rotation = out.local_rotation ? local_rot : rot; }
    if (has & (1 << kAnimScale)) { out.has |= 1 << kAnimScale; out.scale = scale; }
    if (mirror) {   // Heck left-handed mirror, as the static transform (chroma_env_mirror)
        out.position.x = -out.position.x; out.scale.x = -out.scale.x;
        out.rotation.y = -out.rotation.y; out.rotation.z = -out.rotation.z;
    }
    return out.has != 0;
}
}  // namespace BsdAdditive

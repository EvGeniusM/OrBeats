// Chroma C1 AnimateTrack core (additive_chroma_anim.h) under ASAN/UBSan against the Python reference
// (tests/chroma_reference.py::anim_cases). No game, no console.
#include "additive_chroma_anim.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <vector>
using namespace BsdAdditive;
typedef std::vector<unsigned char> Bytes;
static const char kId[] = "bsd_additive_0123456789abcdef01234567";
static int live = 0;
static void* counted(size_t n) { ++live; void* p = malloc(n); if (p) memset(p, 0xab, n); return p; }
static void released(void* p) { if (p) { --live; free(p); } }
static bool near(float a, float b, float tol = 1e-4f) { return fabsf(a - b) <= tol; }

struct In {
    const unsigned char* p; size_t n;
    void take(void* out, size_t k) { assert(n >= k); memcpy(out, p, k); p += k; n -= k; }
    uint8_t u8() { uint8_t v; take(&v, 1); return v; }
    uint16_t u16() { uint16_t v; take(&v, 2); return v; }
    uint32_t u32() { uint32_t v; take(&v, 4); return v; }
    float f32() { float v; take(&v, 4); return v; }
};

// libm-free helpers against libm.
static void math_helpers() {
    for (double x = 0.0; x < 50.0; x += 0.37) assert(fabs(chroma_anim_sqrt(x) - sqrt(x)) < 1e-9 * (1 + x));
    for (double x = -60.0; x <= 60.0; x += 0.173) assert(fabs(chroma_anim_exp2(x) / exp2(x) - 1.0) < 1e-9);
    for (double y = -1.0; y <= 1.0; y += 0.05)
        for (double x = -1.0; x <= 1.0; x += 0.05) if (x || y) assert(fabs(chroma_anim_atan2(y, x) - atan2(y, x)) < 1e-9);
    for (double a = -40.0; a <= 40.0; a += 0.11) { double s, c; chroma_anim_sincos(a, s, c); assert(fabs(s - sin(a)) < 1e-9 && fabs(c - cos(a)) < 1e-9); }
}

static void easings(In& in) {
    const uint32_t n = in.u32(); assert(n == 31 * 8);
    for (uint32_t i = 0; i < n; ++i) {
        const uint8_t id = in.u8(); const float t = in.f32(), want = in.f32();
        const float got = chroma_ease(id, t);
        if (!near(got, want)) { fprintf(stderr, "easing %u at %g: %g, want %g\n", id, t, got, want); abort(); }
    }
    assert(chroma_ease(0, 0.5f) == 0.5f && chroma_ease(32, 0.5f) == 0.5f);   // unknown: linear (the decoder refuses them)
}

static void scenario(In& in, int index) {
    const uint32_t size = in.u32(); assert(size <= in.n);
    ChromaChart chart; assert(chroma_decode(in.p, size, kId, 0, 4, chart, counted, released) == ChromaLoaded);
    in.p += size; in.n -= size;
    static ChromaAnim anim; assert(anim.init(chart, counted));
    const uint32_t queries = in.u32();
    for (uint32_t q = 0; q < queries; ++q) {
        const float now = in.f32(); const uint32_t values = in.u32();
        anim.advance(now);
        uint32_t seen = 0;
        for (uint16_t t = 0; t < chart.track_total; ++t)
            for (uint8_t p = 0; p < kAnimPropCount; ++p) { float v[4]; if (anim.value(t, p, v)) ++seen; }
        if (seen != values) { fprintf(stderr, "scenario %d at %g: %u values, want %u\n", index, now, seen, values); abort(); }
        for (uint32_t k = 0; k < values; ++k) {
            const uint16_t track = in.u16(); const uint8_t prop = in.u8(); float want[4]; for (int j = 0; j < 4; ++j) want[j] = in.f32();
            float got[4] = {0, 0, 0, 0}; assert(anim.value(track, prop, got));
            for (int j = 0; j < (chroma_anim_rotation(prop) ? 4 : 3); ++j)
                if (!near(got[j], want[j])) {
                    fprintf(stderr, "scenario %d at %g track %u prop %u [%d]: %g, want %g\n", index, now, track, prop, j, got[j], want[j]);
                    abort();
                }
            assert(anim.dirty[track] || q);   // the first tick marks every track with a value
        }
        anim.clear_dirty();
    }
    anim.free(released); chroma_free(chart, released);
}

// Replaying from the start after a reset gives the same values; init on a new chart clears all state.
static void reinit_clears_state(In& in) {
    const uint32_t size = in.u32();
    ChromaChart chart; assert(chroma_decode(in.p, size, kId, 0, 4, chart, counted, released) == ChromaLoaded);
    static ChromaAnim anim; assert(anim.init(chart, counted));
    anim.advance(5.0f); float a[4]; assert(anim.value(0, kAnimPosition, a));
    anim.reset(); float b[4]; assert(!anim.value(0, kAnimPosition, b) && !anim.dirty[0] && anim.active_max == 0);
    anim.advance(5.0f); assert(anim.value(0, kAnimPosition, b) && !memcmp(a, b, sizeof(a)));
    anim.advance(0.1f);   // time jumps back (practice restart without a new level): replayed from the start
    float c[4]; assert(!anim.value(0, kAnimPosition, c));
    anim.free(released);
    assert(anim.init(chart, counted)); assert(!anim.value(0, kAnimPosition, c) && anim.next == 0);
    anim.free(released); chroma_free(chart, released);
}

static void set(ChromaAnim& anim, uint16_t track, uint8_t prop, const float v[4]) {
    ChromaAnimSlot& slot = anim.slots[track * kAnimPropCount + prop]; slot.has = 1; memcpy(slot.v, v, sizeof(slot.v));
}
static void pose() {
    // Two tracks: position sums, scale and rotation multiply in track order; local wins; mirror.
    ChromaChart chart; memset(&chart, 0, sizeof(chart)); chart.track_total = 3;
    static ChromaAnim anim; assert(anim.init(chart, counted));
    const float p0[4] = {1, 2, 3, 0}, p1[4] = {0.5f, 0, -1, 0}, s0[4] = {2, 1, 1, 0}, s1[4] = {1, 3, 0.5f, 0};
    const float r0[4] = {0, 0.38268343f, 0, 0.92387953f}, r1[4] = {0, 0, 0.70710678f, 0.70710678f}, lp[4] = {7, 8, 9, 0};
    set(anim, 0, kAnimPosition, p0); set(anim, 1, kAnimPosition, p1); set(anim, 0, kAnimScale, s0); set(anim, 1, kAnimScale, s1);
    set(anim, 0, kAnimRotation, r0); set(anim, 1, kAnimRotation, r1);
    const uint16_t both[2] = {0, 1};
    ChromaAnimPose out; assert(chroma_anim_pose(anim, both, 2, false, out));
    assert(out.has == ((1 << kAnimPosition) | (1 << kAnimRotation) | (1 << kAnimScale)) && !out.local_position && !out.local_rotation);
    assert(near(out.position.x, 1.5f) && near(out.position.y, 2) && near(out.position.z, 2));
    assert(near(out.scale.x, 2) && near(out.scale.y, 3) && near(out.scale.z, 0.5f));
    EnvQuat a = {r0[0], r0[1], r0[2], r0[3]}, b = {r1[0], r1[1], r1[2], r1[3]}, ab = env_quat_mul(a, b);
    assert(near(out.rotation.x, ab.x) && near(out.rotation.y, ab.y) && near(out.rotation.z, ab.z) && near(out.rotation.w, ab.w));
    ChromaAnimPose m; assert(chroma_anim_pose(anim, both, 2, true, m));
    assert(near(m.position.x, -1.5f) && near(m.position.y, 2) && near(m.scale.x, -2) && near(m.scale.y, 3));
    assert(near(m.rotation.x, ab.x) && near(m.rotation.y, -ab.y) && near(m.rotation.z, -ab.z) && near(m.rotation.w, ab.w));
    set(anim, 1, kAnimLocalPosition, lp);
    assert(chroma_anim_pose(anim, both, 2, false, out) && out.local_position && near(out.position.x, 7) && near(out.position.z, 9));
    const uint16_t none[1] = {2};
    assert(!chroma_anim_pose(anim, none, 1, false, out) && !out.has);
    anim.free(released);
}

int main(int argc, char** argv) {
    math_helpers();
    pose();
    if (argc > 1) {
        FILE* fp = fopen(argv[1], "rb"); assert(fp); Bytes file(1 << 20); size_t n = fread(file.data(), 1, file.size(), fp); fclose(fp);
        assert(n && n < file.size()); file.resize(n);
        In in = {file.data(), file.size()};
        easings(in);
        const uint32_t scenarios = in.u32();
        In replay = in;   // the "segments" scenario: track 0 position from 0.5 s
        for (uint32_t s = 0; s < scenarios; ++s) scenario(in, (int)s);
        assert(in.n == 0);
        reinit_clears_state(replay);
    }
    assert(live == 0);
    puts("chroma anim ok");
    return 0;
}

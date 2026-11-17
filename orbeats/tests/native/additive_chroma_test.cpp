// Production Chroma sidecar decoder under ASAN/UBSan. No game, no console.
// With argv[1] it also checks the reference file written by the Python encoder.
#include "additive_chroma.h"
#include "additive_chroma_bombs.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string>
#include <vector>
using namespace BsdAdditive;
typedef std::vector<unsigned char> Bytes;
static const char kId[] = "bsd_additive_0123456789abcdef01234567";
static int live = 0, fail_at = -1, calls = 0;
static void* counted(size_t n) { if (calls++ == fail_at) return NULL; ++live; void* p = malloc(n); if (p) memset(p, 0xab, n); return p; }   // dirty, like reused heap
static void released(void* p) { if (p) { --live; free(p); } }

static void u8(Bytes& b, unsigned v) { b.push_back((unsigned char)v); }
static void u16(Bytes& b, unsigned v) { u8(b, v & 255); u8(b, v >> 8); }
static void u32(Bytes& b, uint32_t v) { for (int i = 0; i < 4; ++i) u8(b, (v >> (8 * i)) & 255); }
static void real(Bytes& b, float f) { uint32_t v; memcpy(&v, &f, 4); u32(b, v); }
static void color(Bytes& b, float r, float g, float bl, float a) { real(b, r); real(b, g); real(b, bl); real(b, a); }
static void event(Bytes& b, unsigned type, uint32_t index, float time, int32_t value, float r, const std::vector<unsigned>& lights = std::vector<unsigned>()) {
    u8(b, type); u32(b, index); real(b, time); u32(b, (uint32_t)value); color(b, r, 0.5f, 0.25f, 1); u16(b, (unsigned)lights.size());
    for (size_t i = 0; i < lights.size(); ++i) u16(b, lights[i]);
}
static void note(Bytes& b, float time, unsigned x, unsigned y, unsigned type, unsigned kind, float r) { real(b, time); u8(b, x); u8(b, y); u8(b, type); u8(b, kind); color(b, r, 0, 0, 1); }
static void wall(Bytes& b, float time, unsigned x, unsigned y, unsigned w, unsigned h, float duration, float r) { real(b, time); u8(b, x); u8(b, y); u8(b, w); u8(b, h); real(b, duration); color(b, r, 0, 0, 1); }
static Bytes seal(const Bytes& payload, char version = '1') {
    Bytes out; const char magic[] = "BSDACHR1"; out.assign(magic, magic + 8); out[7] = (unsigned char)version;
    u32(out, (uint32_t)payload.size()); uint64_t d = chroma_fnv(payload.data(), payload.size());
    u32(out, (uint32_t)d); u32(out, (uint32_t)(d >> 32)); out.insert(out.end(), payload.begin(), payload.end()); return out;
}
static void header(Bytes& p, uint32_t charts, const char* id = kId) { u32(p, (uint32_t)strlen(id)); p.insert(p.end(), id, id + strlen(id)); u32(p, charts); }
// Two charts: Standard/Expert with data, OneSaber/Easy empty.
static Bytes good() {
    Bytes p; header(p, 2);
    u8(p, 0); u8(p, 3);
    u32(p, 4);
    std::vector<unsigned> ids; ids.push_back(3); ids.push_back(500);
    event(p, 1, 1, 1.0f, 1, 1.0f); event(p, 1, 2, 1.0f, 5, 2.0f, ids); event(p, 1, 7, 9.0f, 0, 3.0f); event(p, 4, 1, 2.5f, 3, 16.0f);
    u32(p, 3); note(p, 1.0f, 1, 0, 0, 0, 0.1f); note(p, 1.0f, 2, 0, 1, 0, 0.2f); note(p, 3.0f, 2, 1, 1, 1, 0.3f);
    u32(p, 2); wall(p, 4.0f, 0, 0, 1, 5, 2.0f, 0.4f); wall(p, 5.0f, 0xff, 0, 1, 1, 2.0f, 0.6f);   // x = -1: decorative wall left of the lanes
    u8(p, 1); u8(p, 0); u32(p, 0); u32(p, 0); u32(p, 0);
    return p;
}
static ChromaDecode decode(const Bytes& file, ChromaChart& chart, uint8_t mode = 0, uint8_t difficulty = 3, const char* id = kId) {
    return chroma_decode(file.data(), file.size(), id, mode, difficulty, chart, counted, released);
}
static bool zeroed(const ChromaChart& c) { ChromaChart z; memset(&z, 0, sizeof(z)); return !memcmp(&c, &z, sizeof(z)); }
static void refused(const Bytes& payload, const char* why) {
    ChromaChart chart; int before = live;
    if (decode(seal(payload), chart) != ChromaInvalid) { fprintf(stderr, "accepted: %s\n", why); abort(); }
    assert(zeroed(chart) && live == before);
}
// Offsets inside good(): id text 4+37, charts 4, mode+difficulty 2, event count 4.
static const size_t kFirstEvent = 4 + 37 + 4 + 2 + 4;

static void accepts() {
    ChromaChart chart; Bytes file = seal(good());
    assert(decode(file, chart) == ChromaLoaded);
    assert(chart.event_count == 4 && chart.note_count == 3 && chart.wall_count == 2 && chart.light_id_count == 2);
    const ChromaEvent* e = chroma_find_event(chart, 1, 2);
    assert(e && e->value == 5 && e->time == 1.0f && e->rgba[0] == 2.0f && e->rgba[1] == 0.5f && e->rgba[3] == 1.0f);
    assert(e->lights == 2 && chart.light_ids[e->lights_at] == 3 && chart.light_ids[e->lights_at + 1] == 500);
    assert(chroma_find_event(chart, 1, 1)->lights == 0 && chroma_find_event(chart, 4, 1)->rgba[0] == 16.0f && chroma_find_event(chart, 1, 7)->value == 0);
    assert(!chroma_find_event(chart, 1, 3) && !chroma_find_event(chart, 0, 1) && !chroma_find_event(chart, 5, 1) && !chroma_find_event(chart, 4, 2));
    assert(chroma_event_matches(*e, 1.0049f, 5) && chroma_event_matches(*e, 0.9951f, 5));
    assert(!chroma_event_matches(*e, 1.0051f, 5) && !chroma_event_matches(*e, 0.9949f, 5) && !chroma_event_matches(*e, 1.0f, 4) && !chroma_event_matches(*e, NAN, 5));
    // Two notes share a time: position/colour pick the right one.
    assert(chroma_find_note(chart, 1.0f, 1, 0, 0, 0)->rgba[0] == 0.1f && chroma_find_note(chart, 1.004f, 2, 0, 1, 0)->rgba[0] == 0.2f);
    assert(chroma_find_note(chart, 3.0f, 2, 1, 1, 1)->rgba[0] == 0.3f);
    assert(!chroma_find_note(chart, 3.0f, 2, 1, 1, 0) && !chroma_find_note(chart, 1.0f, 1, 0, 1, 0) && !chroma_find_note(chart, 1.006f, 1, 0, 0, 0));
    assert(!chroma_find_note(chart, 1.0f, -1, 0, 0, 0) && !chroma_find_note(chart, NAN, 1, 0, 0, 0) && !chroma_find_note(chart, 99.0f, 1, 0, 0, 0));
    assert(chroma_find_wall(chart, 4.0f, 0, 0, 1, 5, 2.0f)->rgba[0] == 0.4f);
    assert(chroma_find_wall(chart, 5.0f, -1, 0, 1, 1, 2.0f)->rgba[0] == 0.6f && !chroma_find_wall(chart, 5.0f, 255, 0, 1, 1, 2.0f));
    assert(!chroma_find_wall(chart, 4.0f, 0, 0, 1, 5, 2.1f) && !chroma_find_wall(chart, 4.0f, 1, 0, 1, 5, 2.0f) && !chroma_find_wall(chart, NAN, 0, 0, 1, 5, 2.0f));
    chroma_free(chart, released); assert(zeroed(chart) && live == 0);
    // Present but empty chart is a loaded, empty session; an absent one is NoChart.
    assert(decode(file, chart, 1, 0) == ChromaLoaded && !chart.event_count && !chroma_find_event(chart, 1, 1) && !chroma_find_note(chart, 1, 1, 0, 0, 0));
    chroma_free(chart, released); assert(live == 0);
    assert(decode(file, chart, 0, 4) == ChromaNoChart && zeroed(chart) && live == 0);
    assert(decode(file, chart, 2, 3) == ChromaNoChart && zeroed(chart));
}
static void refuses() {
    ChromaChart chart; const Bytes payload = good(); Bytes file = seal(payload);
    assert(chroma_decode(NULL, file.size(), kId, 0, 3, chart, counted, released) == ChromaInvalid);
    assert(chroma_decode(file.data(), file.size(), NULL, 0, 3, chart, counted, released) == ChromaInvalid);
    assert(chroma_decode(file.data(), file.size(), kId, 0, 3, chart, NULL, released) == ChromaInvalid);
    assert(chroma_decode(file.data(), file.size(), kId, 0, 3, chart, counted, NULL) == ChromaInvalid);
    assert(decode(file, chart, 0, 3, "bsd_additive_0123456789abcdef01234568") == ChromaInvalid && zeroed(chart));
    assert(decode(file, chart, 0, 3, "bsd_additive_0123456789abcdef0123456") == ChromaInvalid);
    Bytes bad = file; bad[0] ^= 1; assert(decode(bad, chart) == ChromaInvalid);                  // magic
    bad = file; bad[8] ^= 1; assert(decode(bad, chart) == ChromaInvalid);                       // length
    bad = file; bad[12] ^= 1; assert(decode(bad, chart) == ChromaInvalid);                      // digest
    bad = file; bad.back() ^= 1; assert(decode(bad, chart) == ChromaInvalid);                   // payload vs digest
    bad = file; bad.push_back(0); assert(decode(bad, chart) == ChromaInvalid);                  // trailing byte, stale length
    // Every truncation, including ones cut exactly at a record boundary.
    for (size_t n = 0; n < file.size(); ++n) { Bytes cut(file.begin(), file.begin() + n); assert(decode(cut, chart) == ChromaInvalid && zeroed(chart)); }
    for (size_t n = 0; n < payload.size(); ++n) refused(Bytes(payload.begin(), payload.begin() + n), "resealed truncation");
    Bytes p = payload; u8(p, 0); refused(p, "sealed trailing byte");
    p.clear(); header(p, 0); refused(p, "zero charts");
    p.clear(); header(p, 26); for (int i = 0; i < 26; ++i) { u8(p, i % 5); u8(p, (i / 5) % 5); u32(p, 0); u32(p, 0); u32(p, 0); } refused(p, "26 charts");
    p.clear(); header(p, 2); for (int i = 0; i < 2; ++i) { u8(p, 0); u8(p, 3); u32(p, 0); u32(p, 0); u32(p, 0); } refused(p, "duplicate chart");
    p.clear(); header(p, 1); u8(p, 5); u8(p, 0); u32(p, 0); u32(p, 0); u32(p, 0); refused(p, "mode 5");
    p.clear(); header(p, 1); u8(p, 0); u8(p, 5); u32(p, 0); u32(p, 0); u32(p, 0); refused(p, "difficulty 5");
    p.clear(); header(p, 1); u8(p, 0); u8(p, 3); u32(p, 200001); refused(p, "event count");
    p.clear(); header(p, 1); u8(p, 0); u8(p, 3); u32(p, 0); u32(p, 200001); refused(p, "note count");
    p.clear(); header(p, 1); u8(p, 0); u8(p, 3); u32(p, 0); u32(p, 0); u32(p, 0xffffffffu); refused(p, "wall count");
    struct Case { const char* why; void (*write)(Bytes&); uint32_t count; };
    static const Case events[] = {
        {"index 0", [](Bytes& b) { event(b, 1, 0, 1, 1, 1); }, 1},
        {"index repeat", [](Bytes& b) { event(b, 1, 2, 1, 1, 1); event(b, 1, 2, 1, 1, 1); }, 2},
        {"index back", [](Bytes& b) { event(b, 1, 2, 1, 1, 1); event(b, 1, 1, 1, 1, 1); }, 2},
        {"type back", [](Bytes& b) { event(b, 2, 1, 1, 1, 1); event(b, 1, 1, 1, 1, 1); }, 2},
        {"time back", [](Bytes& b) { event(b, 1, 1, 2, 1, 1); event(b, 1, 2, 1, 1, 1); }, 2},
        {"negative time", [](Bytes& b) { event(b, 1, 1, -0.5f, 1, 1); }, 1},
        {"nan time", [](Bytes& b) { event(b, 1, 1, NAN, 1, 1); }, 1},
        {"inf time", [](Bytes& b) { event(b, 1, 1, INFINITY, 1, 1); }, 1},
        {"late time", [](Bytes& b) { event(b, 1, 1, 3600.5f, 1, 1); }, 1},
        {"colour 16.5", [](Bytes& b) { event(b, 1, 1, 1, 1, 16.5f); }, 1},
        {"colour negative", [](Bytes& b) { event(b, 1, 1, 1, 1, -0.01f); }, 1},
        {"colour nan", [](Bytes& b) { event(b, 1, 1, 1, 1, NAN); }, 1},
        {"too many lights", [](Bytes& b) { event(b, 1, 1, 1, 1, 1, std::vector<unsigned>(1025, 1)); }, 1},
    };
    for (size_t i = 0; i < sizeof(events) / sizeof(events[0]); ++i) {
        Bytes body; events[i].write(body); p.clear(); header(p, 1); u8(p, 0); u8(p, 3);
        u32(p, events[i].count); p.insert(p.end(), body.begin(), body.end()); u32(p, 0); u32(p, 0);
        refused(p, events[i].why);
    }
    static const Case notes[] = {
        {"note colour type", [](Bytes& b) { u32(b, 1); note(b, 1, 0, 0, 2, 0, 1); }, 0},
        {"note kind", [](Bytes& b) { u32(b, 1); note(b, 1, 0, 0, 0, 3, 1); }, 0},
        {"note time back", [](Bytes& b) { u32(b, 2); note(b, 2, 0, 0, 0, 0, 1); note(b, 1, 0, 0, 0, 0, 1); }, 0},
        {"note colour", [](Bytes& b) { u32(b, 1); note(b, 1, 0, 0, 0, 0, 17); }, 0},
        {"note nan", [](Bytes& b) { u32(b, 1); note(b, NAN, 0, 0, 0, 0, 1); }, 0},
    };
    for (size_t i = 0; i < sizeof(notes) / sizeof(notes[0]); ++i) { p.clear(); header(p, 1); u8(p, 0); u8(p, 3); u32(p, 0); notes[i].write(p); u32(p, 0); refused(p, notes[i].why); }
    static const Case walls[] = {
        {"wall time back", [](Bytes& b) { u32(b, 2); wall(b, 2, 0, 0, 1, 1, 1, 1); wall(b, 1, 0, 0, 1, 1, 1, 1); }, 0},
        {"wall duration nan", [](Bytes& b) { u32(b, 1); wall(b, 1, 0, 0, 1, 1, NAN, 1); }, 0},
        {"wall colour", [](Bytes& b) { u32(b, 1); wall(b, 1, 0, 0, 1, 1, 1, -1); }, 0},
    };
    for (size_t i = 0; i < sizeof(walls) / sizeof(walls[0]); ++i) { p.clear(); header(p, 1); u8(p, 0); u8(p, 3); u32(p, 0); u32(p, 0); walls[i].write(p); refused(p, walls[i].why); }
    // The unselected chart is validated too.
    p.clear(); header(p, 2); u8(p, 0); u8(p, 3); u32(p, 0); u32(p, 0); u32(p, 0); u8(p, 1); u8(p, 0); u32(p, 1); event(p, 1, 0, 1, 1, 1); u32(p, 0); u32(p, 0);
    refused(p, "invalid other chart");
    // A flipped byte inside a record with a recomputed digest must not crash.
    for (size_t i = kFirstEvent; i < payload.size(); ++i) { p = payload; p[i] ^= 0x80; ChromaChart c; ChromaDecode r = decode(seal(p), c); if (r == ChromaLoaded) chroma_free(c, released); assert(live == 0); }
    // Every allocation failure releases what was already taken.
    for (int k = 0; k < 8; ++k) { calls = 0; fail_at = k; assert(decode(file, chart) == ChromaInvalid && zeroed(chart) && live == 0); }
    fail_at = -1;
    std::vector<unsigned char> huge(kChromaMaxBytes + 1, 0); memcpy(huge.data(), "BSDACHR1", 8);
    assert(chroma_decode(huge.data(), huge.size(), kId, 0, 3, chart, counted, released) == ChromaInvalid);
}

// ── v2: ring and laser parameters ───────────────────────────────────────────
struct E2 { unsigned type; uint32_t index; float time; int32_t value; unsigned flags; float r; int dir;
            float speed, step, prop, rot, sm, pm, spm; std::string name; float gf[4], gt[4], gs; unsigned ease; };
static E2 e2(unsigned type, uint32_t index, float time, int32_t value, unsigned flags) {
    E2 e = {type, index, time, value, flags, (flags & kChromaColor) ? 0.5f : 0.0f, 0, 0, 0, 0, 0, 1, 1, 1, "", {1, 0, 0, 1}, {0, 0, 1, 1}, 0.25f, 5};
    return e;
}
static void event2(Bytes& b, const E2& e) {
    u8(b, e.type); u32(b, e.index); real(b, e.time); u32(b, (uint32_t)e.value); u16(b, e.flags);
    if (e.flags & kChromaColor) color(b, e.r, 0.5f, 0.25f, 1); else color(b, e.r, 0, 0, 0);   // must be zeros without the flag
    u8(b, (unsigned)(e.dir & 255)); real(b, e.speed); real(b, e.step); real(b, e.prop); real(b, e.rot); real(b, e.sm); real(b, e.pm); real(b, e.spm);
    u8(b, (unsigned)e.name.size()); b.insert(b.end(), e.name.begin(), e.name.end());
    if (e.flags & kChromaGradient) { color(b, e.gf[0], e.gf[1], e.gf[2], e.gf[3]); color(b, e.gt[0], e.gt[1], e.gt[2], e.gt[3]); real(b, e.gs); u8(b, e.ease); }
    u16(b, 0);
}
static Bytes chart2(const std::vector<E2>& events) {
    Bytes p; header(p, 1); u8(p, 0); u8(p, 3); u32(p, (uint32_t)events.size());
    for (size_t i = 0; i < events.size(); ++i) event2(p, events[i]);
    u32(p, 0); u32(p, 0); return p;
}
static void v2() {
    std::vector<E2> ok;
    E2 ring = e2(8, 1, 1.0f, 0, kChromaDirection | kChromaStep | kChromaProp | kChromaSpeed | kChromaRotation | kChromaName | kChromaCounterSpin);
    ring.dir = 1; ring.step = 15; ring.prop = 2.5f; ring.speed = -3; ring.rot = 90; ring.sm = 2; ring.name = "bigtracklanerings";
    E2 zoom = e2(9, 1, 1.0f, 0, kChromaStep | kChromaSpeed); zoom.step = 0.5f; zoom.speed = 3;
    E2 laser = e2(12, 1, 2.0f, 4, kChromaColor | kChromaLock | kChromaSpeed | kChromaDirection); laser.speed = 7.5f; laser.dir = 0;
    E2 reset = e2(8, 2, 3.0f, 0, kChromaReset); reset.pm = 0; reset.spm = 100000;
    E2 gradient = e2(1, 1, 0.5f, 5, kChromaGradient);
    ok.push_back(gradient); ok.push_back(ring); ok.push_back(reset); ok.push_back(zoom); ok.push_back(laser);
    ChromaChart c; assert(decode(seal(chart2(ok), '2'), c) == ChromaLoaded && c.event_count == 5 && c.name_bytes == 17);
    const ChromaEvent* g = chroma_find_event(c, 1, 1);
    assert(g && g->flags == kChromaGradient && g->gradient_seconds == 0.25f && g->easing == 5 && g->gradient_from[0] == 1 && g->gradient_to[2] == 1 && g->rgba[3] == 0);
    assert(chroma_find_event(c, 8, 1)->gradient_seconds == 0 && chroma_find_event(c, 8, 1)->easing == 0);
    const ChromaEvent* r = chroma_find_event(c, 8, 1);
    assert(r && r->flags == ring.flags && r->direction == 1 && r->step == 15 && r->prop == 2.5f && r->speed == -3 && r->rotation == 90);
    assert(r->step_mult == 2 && r->prop_mult == 1 && r->speed_mult == 1 && r->name_len == 17 && !memcmp(c.names + r->name_at, "bigtracklanerings", 17));
    assert(r->rgba[0] == 0 && r->rgba[3] == 0);
    r = chroma_find_event(c, 8, 2); assert(r && r->flags == kChromaReset && r->prop_mult == 0 && r->speed_mult == 100000 && !r->name_len);
    r = chroma_find_event(c, 12, 1); assert(r && (r->flags & kChromaColor) && r->rgba[0] == 0.5f && r->speed == 7.5f && r->direction == 0);
    chroma_free(c, released); assert(live == 0);
    // A v1 file decodes as colour-only records with neutral multipliers.
    assert(decode(seal(good()), c) == ChromaLoaded && c.events[0].flags == kChromaColor && c.events[0].step_mult == 1 && !c.name_bytes);
    chroma_free(c, released);
    struct Bad { const char* why; void (*spoil)(E2&); };
    static const Bad bad[] = {
        {"unknown flag", [](E2& e) { e.flags |= 2048; }},
        {"gradient zero duration", [](E2& e) { e.flags |= kChromaGradient; e.gs = 0; }},
        {"gradient negative duration", [](E2& e) { e.flags |= kChromaGradient; e.gs = -1; }},
        {"gradient too long", [](E2& e) { e.flags |= kChromaGradient; e.gs = 60.5f; }},
        {"gradient nan", [](E2& e) { e.flags |= kChromaGradient; e.gs = NAN; }},
        {"gradient ease 0", [](E2& e) { e.flags |= kChromaGradient; e.ease = 0; }},
        {"gradient ease 32", [](E2& e) { e.flags |= kChromaGradient; e.ease = 32; }},
        {"gradient colour range", [](E2& e) { e.flags |= kChromaGradient; e.gt[1] = 17; }},
        {"gradient colour negative", [](E2& e) { e.flags |= kChromaGradient; e.gf[0] = -0.5f; }},
        {"direction 2", [](E2& e) { e.flags |= kChromaDirection; e.dir = 2; }},
        {"direction without flag", [](E2& e) { e.dir = 1; }},
        {"speed without flag", [](E2& e) { e.speed = 1; }},
        {"speed range", [](E2& e) { e.flags |= kChromaSpeed; e.speed = 100001; }},
        {"step nan", [](E2& e) { e.flags |= kChromaStep; e.step = NAN; }},
        {"prop range", [](E2& e) { e.flags |= kChromaProp; e.prop = -100001; }},
        {"rotation range", [](E2& e) { e.flags |= kChromaRotation; e.rot = 3601; }},
        {"multiplier negative", [](E2& e) { e.sm = -1; }},
        {"multiplier range", [](E2& e) { e.spm = 100001; }},
        {"multiplier inf", [](E2& e) { e.pm = INFINITY; }},
        {"name without flag", [](E2& e) { e.name = "rings"; }},
        {"flag without name", [](E2& e) { e.flags |= kChromaName; }},
        {"name upper case", [](E2& e) { e.flags |= kChromaName; e.name = "Rings"; }},
        {"name control byte", [](E2& e) { e.flags |= kChromaName; e.name = std::string("ri\x01gs"); }},
        {"name too long", [](E2& e) { e.flags |= kChromaName; e.name = std::string(33, 'a'); }},
        {"colour data without flag", [](E2& e) { e.r = 0.5f; }},
    };
    for (size_t i = 0; i < sizeof(bad) / sizeof(bad[0]); ++i) {
        E2 e = e2(8, 1, 1.0f, 0, kChromaStep); e.step = 1; bad[i].spoil(e);
        std::vector<E2> one(1, e); Bytes payload = chart2(one);
        ChromaChart chart; int before = live;
        if (decode(seal(payload, '2'), chart) != ChromaInvalid) { fprintf(stderr, "v2 accepted: %s\n", bad[i].why); abort(); }
        assert(zeroed(chart) && live == before);
    }
    // Truncated at every length, one flipped bit everywhere, every allocation failure.
    Bytes file = seal(chart2(ok), '2');
    for (size_t n = 0; n < file.size(); ++n) { ChromaChart t; assert(chroma_decode(file.data(), n, kId, 0, 3, t, counted, released) == ChromaInvalid && zeroed(t)); }
    Bytes payload = chart2(ok);
    for (size_t i = kFirstEvent; i < payload.size(); ++i) { Bytes q = payload; q[i] ^= 0x80; ChromaChart t; if (decode(seal(q, '2'), t) == ChromaLoaded) chroma_free(t, released); assert(live == 0); }
    for (int k = 0; k < 8; ++k) { calls = 0; fail_at = k; ChromaChart t; assert(decode(file, t) == ChromaInvalid && zeroed(t) && live == 0); }
    fail_at = -1;
    Bytes v3 = file; v3[7] = '3'; assert(decode(v3, c) == ChromaInvalid);
}
static bool rgba(const float* c, float r, float g, float b, float a) { return c[0] == r && c[1] == g && c[2] == b && c[3] == a; }
static void reference(const char* path) {
    FILE* f = fopen(path, "rb"); assert(f); Bytes file(1 << 16); size_t n = fread(file.data(), 1, file.size(), f); fclose(f); assert(n && n < file.size()); file.resize(n);
    ChromaChart c; assert(decode(file, c) == ChromaLoaded && c.event_count == 3 && c.note_count == 2 && c.wall_count == 1 && c.light_id_count == 0);
    const ChromaEvent* e = chroma_find_event(c, 1, 1); assert(e && chroma_event_matches(*e, 1.0f, 1) && rgba(e->rgba, 1, 0, 0, 1) && !e->lights);
    e = chroma_find_event(c, 1, 2); assert(e && chroma_event_matches(*e, 1.0f, 5) && rgba(e->rgba, 0, 1, 0, 0.5f));
    e = chroma_find_event(c, 4, 1); assert(e && chroma_event_matches(*e, 2.5f, 3) && rgba(e->rgba, 2, 2, 2, 1));
    // The plugin's live lookup (type + time, value as tie-break) on the host-written file.
    assert(chroma_find_event_at(c, 1, 1.0f, 5) == chroma_find_event(c, 1, 2) && chroma_find_event_at(c, 1, 1.004f, 1) == chroma_find_event(c, 1, 1));
    assert(chroma_find_event_at(c, 1, 1.0f, 7) == chroma_find_event(c, 1, 1) && chroma_find_event_at(c, 4, 2.5f, 0) == chroma_find_event(c, 4, 1));
    assert(!chroma_find_event_at(c, 1, 2.5f, 3) && !chroma_find_event_at(c, 4, 1.0f, 1) && !chroma_find_event_at(c, 0, 1.0f, 1));
    // Decoded records start unclaimed even in reused, dirty allocations.
    assert(!c.notes[0].used && !c.notes[1].used && !c.walls[0].used);
    assert(chroma_claim_note(c, 3.0f, 2, 1, 1, 1) == chroma_find_note(c, 3.0f, 2, 1, 1, 1) && c.notes[1].used);
    const ChromaNote* v = chroma_find_note(c, 1.0f, 1, 0, 0, 0); assert(v && rgba(v->rgba, 0, 0, 1, 1));
    v = chroma_find_note(c, 3.0f, 2, 1, 1, 1); assert(v && rgba(v->rgba, 1, 1, 0, 1));
    const ChromaWall* w = chroma_find_wall(c, 4.0f, 0, 0, 1, 5, 2.0f); assert(w && rgba(w->rgba, 1, 0, 1, 1));
    chroma_free(c, released); assert(live == 0);
    assert(decode(file, c, 0, 4) == ChromaNoChart);
}
// The level-2 reference written by tests/chroma_reference.py::reference_sidecar_v2.
static void reference_v2(const char* path) {
    FILE* f = fopen(path, "rb"); assert(f); Bytes file(1 << 16); size_t n = fread(file.data(), 1, file.size(), f); fclose(f); assert(n && n < file.size()); file.resize(n);
    ChromaChart c; assert(decode(file, c) == ChromaLoaded && c.event_count == 4 && c.name_bytes == 17);
    const ChromaEvent* e = chroma_find_event_at(c, 1, 0.5f, 5);
    assert(e && e->flags == kChromaGradient && e->gradient_seconds == 0.75f && e->easing == 6 && rgba(e->gradient_from, 1, 0, 0, 1) && rgba(e->gradient_to, 0, 0, 1, 0.5f));
    e = chroma_find_event(c, 8, 1);
    assert(e && e->flags == (kChromaDirection | kChromaStep | kChromaName) && e->direction == 1 && e->step == 12.5f && e->step_mult == 2.0f);
    assert(e->prop_mult == 1.0f && e->speed_mult == 1.0f && e->name_len == 17 && !memcmp(c.names + e->name_at, "bigtracklanerings", 17));
    e = chroma_find_event(c, 9, 1); assert(e && e->flags == (kChromaStep | kChromaSpeed) && e->step == 0.5f && e->speed == 3.0f);
    e = chroma_find_event_at(c, 12, 2.0f, 4);
    assert(e && e->flags == (kChromaColor | kChromaLock | kChromaSpeed | kChromaDirection) && e->speed == 7.25f && e->direction == 0 && rgba(e->rgba, 1, 0, 0, 1));
    chroma_free(c, released);
}
// BSDACHR3: v2 events plus an environment block per chart.
static void env_entry(Bytes& b, unsigned method, const char* id, unsigned fields, const std::vector<float>& values) {
    u8(b, method); u16(b, (unsigned)strlen(id)); b.insert(b.end(), id, id + strlen(id)); u8(b, fields);
    for (size_t i = 0; i < values.size(); ++i) real(b, values[i]);
}
static Bytes env_chart(const char* name, unsigned entries, void (*body)(Bytes&)) {
    Bytes p; header(p, 1); u8(p, 0); u8(p, 3); u32(p, 0); u32(p, 0); u32(p, 0);
    u8(p, (unsigned)strlen(name)); p.insert(p.end(), name, name + strlen(name)); u32(p, entries); if (body) body(p);
    return p;
}
static void three(Bytes& p) {
    env_entry(p, kEnvContains, "Tentacle", kEnvHasActive, std::vector<float>());
    float sp[] = {2, 1, 2, -13, 10, 100}; env_entry(p, kEnvRegex, "\\[[0-9]+\\]FrontLights\\.\\[0\\]NeonTube$", kEnvScale | kEnvPosition, std::vector<float>(sp, sp + 6));
    float lr[] = {0, 90, 0}; env_entry(p, kEnvEndsWith, "Ring(Clone)", kEnvHasActive | kEnvActive | kEnvLocalRotation, std::vector<float>(lr, lr + 3));
}
static void bad_regex(Bytes& p) { env_entry(p, kEnvRegex, "(a*)*", kEnvHasActive, std::vector<float>()); }
static void bad_method(Bytes& p) { env_entry(p, 5, "x", kEnvHasActive, std::vector<float>()); }
static void no_fields(Bytes& p) { env_entry(p, kEnvExact, "x", 0, std::vector<float>()); }
static void high_field(Bytes& p) { env_entry(p, kEnvExact, "x", 128, std::vector<float>()); }
static void lonely_active(Bytes& p) { env_entry(p, kEnvExact, "x", kEnvActive, std::vector<float>()); }
static void empty_id(Bytes& p) { env_entry(p, kEnvExact, "", kEnvHasActive, std::vector<float>()); }
static void control_id(Bytes& p) { env_entry(p, kEnvExact, "a\tb", kEnvHasActive, std::vector<float>()); }
static void nan_value(Bytes& p) { float v[] = {NAN, 0, 0}; env_entry(p, kEnvExact, "x", kEnvScale, std::vector<float>(v, v + 3)); }
static void huge_value(Bytes& p) { float v[] = {0, 200000, 0}; env_entry(p, kEnvExact, "x", kEnvPosition, std::vector<float>(v, v + 3)); }
static void short_value(Bytes& p) { env_entry(p, kEnvExact, "x", kEnvScale, std::vector<float>(2, 1.0f)); }
static void v3() {
    ChromaChart c; Bytes file = seal(env_chart("KDAEnvironment", 3, three), '3');
    assert(decode(file, c) == ChromaLoaded && !strcmp(c.env_name, "KDAEnvironment") && c.env_count == 3 && c.event_count == 0);
    const ChromaEnvEntry& a = c.env[0];
    assert(a.method == kEnvContains && a.fields == kEnvHasActive && a.id_len == 8 && !memcmp(c.env_ids + a.id_at, "Tentacle", 8));
    const ChromaEnvEntry& b = c.env[1];
    assert(b.method == kEnvRegex && b.scale[0] == 2 && b.scale[1] == 1 && b.position[0] == -13 && b.position[2] == 100 && b.local_position[0] == 0);
    const ChromaEnvEntry& r = c.env[2];
    assert(r.fields == (kEnvHasActive | kEnvActive | kEnvLocalRotation) && r.local_rotation[1] == 90 && !memcmp(c.env_ids + r.id_at, "Ring(Clone)", 11));
    assert(c.env_id_bytes == 8 + strlen("\\[[0-9]+\\]FrontLights\\.\\[0\\]NeonTube$") + 11);
    chroma_free(c, released); assert(live == 0);
    // A chart without a block: name "" and no entries.
    assert(decode(seal(env_chart("", 0, NULL), '3'), c) == ChromaLoaded && !c.env_name[0] && !c.env_count); chroma_free(c, released);
    // The same payload under BSDACHR2 has trailing bytes.
    ChromaChart z;
    assert(decode(seal(env_chart("KDAEnvironment", 3, three), '2'), z) == ChromaInvalid);
    void (*bodies[])(Bytes&) = {bad_regex, bad_method, no_fields, high_field, lonely_active, empty_id, control_id, nan_value, huge_value, short_value};
    for (size_t i = 0; i < sizeof(bodies) / sizeof(bodies[0]); ++i) {
        int before = live;
        if (decode(seal(env_chart("E", 1, bodies[i]), '3'), z) != ChromaInvalid) { fprintf(stderr, "accepted env body %u\n", (unsigned)i); abort(); }
        assert(zeroed(z) && live == before);
    }
    assert(decode(seal(env_chart("", 1, three), '3'), z) == ChromaInvalid);                 // entries without a name
    assert(decode(seal(env_chart("KDAEnvironment", 0, NULL), '3'), z) == ChromaInvalid);    // a name without entries
    assert(decode(seal(env_chart("KDAEnvironment", 4, three), '3'), z) == ChromaInvalid);   // count beyond the data
    assert(decode(seal(env_chart("KDA\x01", 3, three), '3'), z) == ChromaInvalid);
    Bytes tail = env_chart("KDAEnvironment", 3, three); u8(tail, 0); assert(decode(seal(tail, '3'), z) == ChromaInvalid);
    for (int k = 0; k < 8; ++k) { calls = 0; fail_at = k; assert(decode(file, z) == ChromaInvalid && zeroed(z) && live == 0); }
    fail_at = -1;
}
// The level-4 reference written by tests/chroma_reference.py::reference_sidecar_v3.
static void reference_v3(const char* path) {
    FILE* f = fopen(path, "rb"); assert(f); Bytes file(1 << 16); size_t n = fread(file.data(), 1, file.size(), f); fclose(f); assert(n && n < file.size()); file.resize(n);
    ChromaChart c; assert(decode(file, c) == ChromaLoaded && c.event_count == 1 && !strcmp(c.env_name, "FitBeatEnvironment") && c.env_count == 2);
    const ChromaEvent* e = chroma_find_event(c, 4, 1); assert(e && e->flags == kChromaColor && rgba(e->rgba, 0, 1, 0, 1));
    const char spectro[] = "Spectrograms\\.\\[0\\]Spectrogram1$";
    assert(c.env[0].method == kEnvRegex && c.env[0].fields == kEnvHasActive && c.env[0].id_len == strlen(spectro) && !memcmp(c.env_ids, spectro, strlen(spectro)));
    const ChromaEnvEntry& t = c.env[1];
    assert(t.method == kEnvContains && t.fields == (kEnvScale | kEnvPosition | kEnvRotation) && fabsf(t.position[1] - 4.2f) < 1e-5f && t.rotation[2] == 90 && t.scale[0] == 1.5f);
    chroma_free(c, released);
    assert(decode(file, c, 0, 4) == ChromaNoChart);
    assert(decode(file, c, 0, 0) == ChromaLoaded && !c.env_count && !c.env_name[0]); chroma_free(c, released);   // Easy: no block
}
// BSDACHR4: kEnvDuplicate is followed by the copy count (1..100) before the vectors.
static void copies(Bytes& p) {
    u8(p, kEnvRegex); const char* id = "NeonTube$"; u16(p, (unsigned)strlen(id)); p.insert(p.end(), id, id + strlen(id));
    u8(p, kEnvDuplicate); u8(p, 10);
    u8(p, kEnvExact); u16(p, 1); p.push_back('x'); u8(p, kEnvDuplicate | kEnvScale); u8(p, 100); real(p, 2); real(p, 1); real(p, 2);
}
static void copy_count(Bytes& p, unsigned count) { u8(p, kEnvExact); u16(p, 1); p.push_back('x'); u8(p, kEnvDuplicate); u8(p, count); }
static void zero_copies(Bytes& p) { copy_count(p, 0); }
static void many_copies(Bytes& p) { copy_count(p, 101); }
static void v4() {
    ChromaChart c; Bytes file = seal(env_chart("BigMirrorEnvironment", 2, copies), '4');
    assert(decode(file, c) == ChromaLoaded && c.env_count == 2);
    assert(c.env[0].fields == kEnvDuplicate && c.env[0].duplicate == 10 && c.env[0].scale[0] == 0);
    assert(c.env[1].fields == (kEnvDuplicate | kEnvScale) && c.env[1].duplicate == 100 && c.env[1].scale[0] == 2 && c.env[1].scale[2] == 2);
    chroma_free(c, released); assert(live == 0);
    // A v3 entry has no copies; v4 still reads plain entries; the copy bit is v4 only.
    assert(decode(seal(env_chart("KDAEnvironment", 3, three), '4'), c) == ChromaLoaded && c.env_count == 3 && !c.env[1].duplicate); chroma_free(c, released);
    ChromaChart z;
    assert(decode(seal(env_chart("BigMirrorEnvironment", 2, copies), '3'), z) == ChromaInvalid && zeroed(z));
    assert(decode(seal(env_chart("E", 1, zero_copies), '4'), z) == ChromaInvalid && zeroed(z));
    assert(decode(seal(env_chart("E", 1, many_copies), '4'), z) == ChromaInvalid && zeroed(z));
    Bytes cut = env_chart("E", 1, many_copies); cut.pop_back(); assert(decode(seal(cut, '4'), z) == ChromaInvalid);   // count missing
    Bytes five = file; five[7] = '5'; assert(decode(five, z) == ChromaInvalid);   // v5 needs the component byte
    Bytes six = file; six[7] = '6'; assert(decode(six, z) == ChromaInvalid);
    for (int k = 0; k < 8; ++k) { calls = 0; fail_at = k; assert(decode(file, z) == ChromaInvalid && zeroed(z) && live == 0); }
    fail_at = -1;
}
// BSDACHR5 (stage 5c3): a component byte after fields (and copies); its floats after the vectors.
static void components(Bytes& p) {
    u8(p, kEnvContains); u16(p, 4); { const char* tube = "Tube"; p.insert(p.end(), tube, tube + 4); } u8(p, kEnvScale); u8(p, kEnvTubeAlpha | kEnvTubeFog);
    real(p, 2); real(p, 1); real(p, 2); real(p, 0.5f); real(p, 3);                         // scale, then alpha and fog multiplier
    u8(p, kEnvExact); u16(p, 1); p.push_back('f'); u8(p, 0); u8(p, kEnvFogAttenuation | kEnvFogHeight); real(p, 0.01f); real(p, -40);
    u8(p, kEnvExact); u16(p, 1); p.push_back('d'); u8(p, kEnvDuplicate); u8(p, 3); u8(p, 0);   // copies only, no components
}
static void nothing(Bytes& p) { u8(p, kEnvExact); u16(p, 1); p.push_back('x'); u8(p, 0); u8(p, 0); }
static void bad_ext(Bytes& p) { u8(p, kEnvExact); u16(p, 1); p.push_back('x'); u8(p, 0); u8(p, 64); }
static void big_fog(Bytes& p) { u8(p, kEnvExact); u16(p, 1); p.push_back('x'); u8(p, 0); u8(p, kEnvFogOffset); real(p, 200000.0f); }
static void v5() {
    ChromaChart c; Bytes file = seal(env_chart("FitBeatEnvironment", 3, components), '5');
    assert(decode(file, c) == ChromaLoaded && c.env_count == 3);
    const ChromaEnvEntry& t = c.env[0];
    assert(t.fields == kEnvScale && t.ext == kEnvTube && t.scale[0] == 2 && t.tube[0] == 0.5f && t.tube[1] == 3 && !t.fog[0]);
    const ChromaEnvEntry& f = c.env[1];
    assert(!f.fields && f.ext == (kEnvFogAttenuation | kEnvFogHeight) && f.fog[0] == 0.01f && f.fog[3] == -40 && !f.fog[1] && !f.fog[2]);
    assert(c.env[2].fields == kEnvDuplicate && c.env[2].duplicate == 3 && !c.env[2].ext);
    chroma_free(c, released); assert(live == 0);
    assert(decode(seal(env_chart("KDAEnvironment", 3, three), '4'), c) == ChromaLoaded && !c.env[0].ext); chroma_free(c, released);   // v4: no byte
    ChromaChart z;
    assert(decode(seal(env_chart("E", 1, nothing), '5'), z) == ChromaInvalid && zeroed(z));
    assert(decode(seal(env_chart("E", 1, bad_ext), '5'), z) == ChromaInvalid && zeroed(z));
    assert(decode(seal(env_chart("E", 1, big_fog), '5'), z) == ChromaInvalid && zeroed(z));
    assert(decode(seal(env_chart("FitBeatEnvironment", 3, components), '4'), z) == ChromaInvalid);   // a v4 reader sees other bytes
    Bytes cut = env_chart("FitBeatEnvironment", 3, components); cut.pop_back(); assert(decode(seal(cut, '5'), z) == ChromaInvalid);
    for (int k = 0; k < 8; ++k) { calls = 0; fail_at = k; assert(decode(file, z) == ChromaInvalid && zeroed(z) && live == 0); }
    fail_at = -1;
}
// BSDACHR6 (stage 5c4): ILightWithId key/type after the floats; a table block after the environment.
static void lights(Bytes& p) {
    u8(p, kEnvExact); u16(p, 1); p.push_back('t'); u8(p, kEnvScale); u8(p, kEnvTubeAlpha | kEnvLightKey | kEnvLightType);
    real(p, 2); real(p, 2); real(p, 2); real(p, 0.5f); u16(p, 300); u8(p, 4);
    u8(p, kEnvExact); u16(p, 1); p.push_back('d'); u8(p, kEnvDuplicate); u8(p, 2); u8(p, kEnvLightKey); u16(p, 7);
}
static void keyed(Bytes& p) { u8(p, 1); u16(p, 2); u16(p, 1); u16(p, 7); u16(p, 2); u16(p, 9); u16(p, 0xFFFF); u16(p, 0); u16(p, 1); u16(p, 5); u16(p, 0); u16(p, 0); }
static Bytes six_chart(void (*table)(Bytes&)) { Bytes p = env_chart("BigMirrorEnvironment", 2, lights); if (table) table(p); else u8(p, 0); return p; }
static void twice(Bytes& p) { u8(p, 1); u16(p, 2); u16(p, 4); u16(p, 0); u16(p, 4); u16(p, 1); for (int k = 0; k < 4; ++k) u16(p, 0); }
static void two_flag(Bytes& p) { u8(p, 2); }
static void big_type(Bytes& p) { u8(p, kEnvExact); u16(p, 1); p.push_back('x'); u8(p, 0); u8(p, kEnvLightType); u8(p, 5); }
static void v6() {
    ChromaChart c; Bytes file = seal(six_chart(keyed), '6');
    assert(decode(file, c) == ChromaLoaded && c.env_count == 2 && c.light_keys == 1 && c.table_pairs == 3);
    const ChromaEnvEntry& t = c.env[0];
    assert(t.ext == (kEnvTubeAlpha | kEnvLightKey | kEnvLightType) && t.tube[0] == 0.5f && t.light_key == 300 && t.light_type == 4 && t.scale[1] == 2);
    assert(c.env[1].duplicate == 2 && c.env[1].ext == kEnvLightKey && c.env[1].light_key == 7 && !c.env[1].light_type);
    assert(c.table_count[0] == 2 && c.table_count[1] == kChromaTableAbsent && c.table_count[2] == 0 && c.table_count[3] == 1 && c.table_count[4] == 0);
    assert(c.table[0] == 1 && c.table[1] == 7 && c.table[2] == 2 && c.table[3] == 9 && c.table[4] == 5 && c.table[5] == 0);
    chroma_free(c, released); assert(live == 0);
    assert(decode(seal(six_chart(NULL), '6'), c) == ChromaLoaded && !c.light_keys && !c.table_pairs); chroma_free(c, released);
    ChromaChart z;
    assert(decode(seal(six_chart(twice), '6'), z) == ChromaInvalid && zeroed(z));         // a key twice in one type
    assert(decode(seal(six_chart(two_flag), '6'), z) == ChromaInvalid && zeroed(z));
    Bytes plain = env_chart("E", 1, big_type); u8(plain, 0); assert(decode(seal(plain, '6'), z) == ChromaInvalid);   // type 0..4 only
    assert(decode(seal(env_chart("BigMirrorEnvironment", 2, lights), '6'), z) == ChromaInvalid);   // table byte missing
    assert(decode(seal(six_chart(keyed), '5'), z) == ChromaInvalid);                       // a v5 reader refuses bits 64/128
    Bytes cut = six_chart(keyed); cut.pop_back(); assert(decode(seal(cut, '6'), z) == ChromaInvalid);
    Bytes eight = file; eight[7] = '8'; assert(decode(eight, z) == ChromaInvalid);
    for (int k = 0; k < 8; ++k) { calls = 0; fail_at = k; assert(decode(file, z) == ChromaInvalid && zeroed(z) && live == 0); }
    fail_at = -1;
}
// The level-8 reference written by tests/chroma_reference.py::reference_sidecar_v6.
static void reference_v6(const char* path) {
    FILE* fp = fopen(path, "rb"); assert(fp); Bytes file(1 << 16); size_t n = fread(file.data(), 1, file.size(), fp); fclose(fp); assert(n && n < file.size()); file.resize(n);
    ChromaChart c; assert(decode(file, c, 0, 4) == ChromaLoaded && !strcmp(c.env_name, "BigMirrorEnvironment") && c.env_count == 2);
    assert(c.env[0].ext == (kEnvLightKey | kEnvLightType) && c.env[0].light_key == 100 && c.env[0].light_type == 2 && !c.env[0].fields);
    assert(c.env[1].fields == kEnvDuplicate && c.env[1].ext == kEnvLightKey && c.env[1].light_key == 7);
    assert(c.light_keys == 1 && c.table_count[1] != kChromaTableAbsent && c.table_count[1] > 0);
    // Type-1 events: keys 1 and 61 as written (not indices), then an event without lights.
    const ChromaEvent* e = chroma_find_event(c, 1, 1); assert(e && e->lights == 2 && c.light_ids[e->lights_at] == 1 && c.light_ids[e->lights_at + 1] == 61);
    assert(chroma_find_event(c, 1, 2) && !chroma_find_event(c, 1, 2)->lights);
    chroma_free(c, released);
}
// The level-7 reference written by tests/chroma_reference.py::reference_sidecar_v5.
static void reference_v5(const char* path) {
    FILE* fp = fopen(path, "rb"); assert(fp); Bytes file(1 << 16); size_t n = fread(file.data(), 1, file.size(), fp); fclose(fp); assert(n && n < file.size()); file.resize(n);
    ChromaChart c; assert(decode(file, c, 0, 4) == ChromaLoaded && !strcmp(c.env_name, "FitBeatEnvironment") && c.env_count == 2 && !c.event_count);
    const ChromaEnvEntry& f = c.env[0];
    assert(f.method == kEnvRegex && f.fields == (kEnvHasActive | kEnvActive) && f.ext == (kEnvFogAttenuation | kEnvFogStartY | kEnvFogHeight));
    assert(f.fog[0] == 0.0005f && f.fog[2] == -100 && f.fog[3] == 50 && !f.fog[1]);
    const ChromaEnvEntry& t = c.env[1];
    assert(t.method == kEnvContains && !t.fields && t.ext == kEnvTube && t.tube[0] == 0.25f && t.tube[1] == 2);
    chroma_free(c, released);
}
// The level-5 reference written by tests/chroma_reference.py::reference_sidecar_v4.
static void reference_v4(const char* path) {
    FILE* f = fopen(path, "rb"); assert(f); Bytes file(1 << 16); size_t n = fread(file.data(), 1, file.size(), f); fclose(f); assert(n && n < file.size()); file.resize(n);
    ChromaChart c; assert(decode(file, c, 0, 4) == ChromaLoaded && !strcmp(c.env_name, "BigMirrorEnvironment") && c.env_count == 2 && !c.event_count);
    const char neon[] = "\\[19\\]FrontLights\\.\\[0\\]NeonTube$";
    assert(c.env[0].method == kEnvRegex && c.env[0].fields == kEnvDuplicate && c.env[0].duplicate == 10 && c.env[0].id_len == strlen(neon) && !memcmp(c.env_ids, neon, strlen(neon)));
    const ChromaEnvEntry& t = c.env[1];
    assert(t.method == kEnvExact && t.fields == (kEnvDuplicate | kEnvScale | kEnvPosition) && t.duplicate == 2 && t.scale[1] == 1 && fabsf(t.position[1] - 6.0f) < 1e-5f);
    chroma_free(c, released);
}
// ── v7 (level 9): bombs, spawn effect, V2 _propID ────────────────────────────
static void note7(Bytes& b, float time, unsigned x, unsigned y, unsigned type, unsigned kind, unsigned flags, float r) {
    real(b, time); u8(b, x); u8(b, y); u8(b, type); u8(b, kind); u8(b, flags); if (flags & 1) color(b, r, 0, 0, 1);
}
// One chart: a propID event [2, 0] and a plain type-1 event; notes `body`; no walls, empty environment, no table.
static Bytes seven_chart(void (*body)(Bytes&), unsigned prop_flags = kChromaColor | kChromaPropId) {
    Bytes p; header(p, 1); u8(p, 0); u8(p, 3); u32(p, 2);
    E2 a = e2(1, 1, 0.5f, 1, prop_flags); E2 b = e2(1, 2, 1.0f, 0, kChromaColor);
    Bytes ev; event2(ev, a); p.insert(p.end(), ev.begin(), ev.end());
    if (prop_flags & kChromaPropId) { u16(p, 2); u16(p, 2); u16(p, 0); }
    event2(p, b);
    Bytes notes; if (body) body(notes); p.insert(p.end(), notes.begin(), notes.end());
    u32(p, 0); u8(p, 0); u32(p, 0); u8(p, 0);
    return p;
}
static void bombs(Bytes& p) {
    u32(p, 4);
    note7(p, 1.0f, 1, 0, 0, 0, 1, 0.1f);          // a red note ...
    note7(p, 1.0f, 1, 0, 255, 3, 1, 0.9f);        // ... and a bomb on the same cell at the same time
    note7(p, 1.5f, 2, 1, 255, 3, 2 | 4, 0);       // bomb: spawn effect on, no colour
    note7(p, 2.0f, 0, 2, 1, 0, 1 | 2, 0.3f);      // note: colour and spawn effect off
}
static void junk_bits(Bytes& p) { u32(p, 1); note7(p, 1.0f, 1, 0, 0, 0, 8 | 1, 0.1f); }
static void lonely_value(Bytes& p) { u32(p, 1); note7(p, 1.0f, 1, 0, 0, 0, 4, 0); }
static void bare_note(Bytes& p) { u32(p, 1); note7(p, 1.0f, 1, 0, 0, 0, 0, 0); }
static void bomb_colour_on_note(Bytes& p) { u32(p, 1); note7(p, 1.0f, 1, 0, 255, 0, 1, 0.1f); }
static void note_colour_on_bomb(Bytes& p) { u32(p, 1); note7(p, 1.0f, 1, 0, 0, 3, 1, 0.1f); }
static void no_notes(Bytes& p) { u32(p, 0); }
static void v7() {
    ChromaChart c; Bytes file = seal(seven_chart(bombs), '7');
    assert(decode(file, c) == ChromaLoaded && c.note_count == 4 && c.event_count == 2);
    assert(c.notes[0].flags == 1 && c.notes[1].color_type == 255 && c.notes[1].kind == 3 && c.notes[1].rgba[0] == 0.9f);
    assert(c.notes[2].flags == 6 && c.notes[2].rgba[0] == 0 && c.notes[2].rgba[3] == 0 && c.notes[3].flags == 3);
    // The bomb claim leaves the note on its cell alone (and vice versa).
    ChromaNote* bomb = chroma_claim_note(c, 1.0f, 1, 0, 255, 3); assert(bomb == &c.notes[1]);
    ChromaNote* note = chroma_claim_note(c, 1.0f, 1, 0, 0, 0); assert(note == &c.notes[0] && c.notes[0].used);
    assert(chroma_find_note(c, 1.5f, 2, 1, 255, 3) == &c.notes[2] && !chroma_find_note(c, 1.5f, 2, 1, 0, 0));
    assert(chroma_note_has_color(c.notes[1]) && !chroma_note_has_color(c.notes[2]));
    const ChromaEvent* e = chroma_find_event(c, 1, 1);
    assert(e && (e->flags & kChromaPropId) && e->props == 2 && c.light_ids[e->props_at] == 2 && c.light_ids[e->props_at + 1] == 0 && !e->lights);
    assert(c.light_id_count == 2 && !chroma_find_event(c, 1, 2)->props);
    chroma_free(c, released); assert(live == 0);
    ChromaChart z;
    assert(decode(seal(seven_chart(junk_bits), '7'), z) == ChromaInvalid && zeroed(z));
    assert(decode(seal(seven_chart(lonely_value), '7'), z) == ChromaInvalid);
    assert(decode(seal(seven_chart(bare_note), '7'), z) == ChromaInvalid);
    assert(decode(seal(seven_chart(bomb_colour_on_note), '7'), z) == ChromaInvalid);
    assert(decode(seal(seven_chart(note_colour_on_bomb), '7'), z) == ChromaInvalid);
    assert(decode(seal(seven_chart(no_notes), '6'), z) == ChromaInvalid);                 // a v6 reader refuses the propID flag
    Bytes cut = seven_chart(bombs); cut.pop_back(); assert(decode(seal(cut, '7'), z) == ChromaInvalid);
    Bytes empty = seven_chart(no_notes); assert(decode(seal(empty, '7'), c) == ChromaLoaded); chroma_free(c, released);
    // An empty propID list is refused.
    { Bytes p; header(p, 1); u8(p, 0); u8(p, 3); u32(p, 1); event2(p, e2(1, 1, 0.5f, 1, kChromaPropId)); u16(p, 0); u32(p, 0); u32(p, 0); u8(p, 0); u32(p, 0); u8(p, 0);
      assert(decode(seal(p, '7'), z) == ChromaInvalid); }
    // v6 notes keep the colour flag implicitly.
    { ChromaChart g; assert(decode(seal(good()), g) == ChromaLoaded && g.notes[0].flags == 1 && chroma_note_has_color(g.notes[0])); chroma_free(g, released); }
    for (int k = 0; k < 8; ++k) { calls = 0; fail_at = k; assert(decode(file, z) == ChromaInvalid && zeroed(z) && live == 0); }
    fail_at = -1;
}
// The level-9 reference written by tests/chroma_reference.py::reference_sidecar_v7.
static void reference_v7(const char* path) {
    FILE* fp = fopen(path, "rb"); assert(fp); Bytes file(1 << 16); size_t n = fread(file.data(), 1, file.size(), fp); fclose(fp); assert(n && n < file.size()); file.resize(n);
    ChromaChart c; assert(decode(file, c, 0, 4) == ChromaLoaded && c.note_count == 3 && c.event_count == 2);
    assert(c.notes[0].time == 0.5f && c.notes[0].color_type == 1 && c.notes[0].kind == 0 && c.notes[0].flags == 3 && c.notes[0].rgba[2] == 1);
    assert(c.notes[1].time == 1.0f && c.notes[1].color_type == 255 && c.notes[1].kind == 3 && c.notes[1].flags == 1 && c.notes[1].rgba[0] == 1);
    assert(c.notes[2].time == 1.5f && c.notes[2].x == 1 && c.notes[2].kind == 3 && c.notes[2].flags == 6);
    const ChromaEvent* e = chroma_find_event(c, 1, 1); assert(e && e->props == 2 && c.light_ids[e->props_at] == 2 && c.light_ids[e->props_at + 1] == 0);
    assert(chroma_find_event(c, 1, 2) && !chroma_find_event(c, 1, 2)->props);
    chroma_free(c, released);
}
// ── level 9: which bombs carry a map colour (pools reuse bombs, also across levels) ──
static void bombs_set() {
    static BombSet s; memset(&s, 0, sizeof(s));
    ChromaNote red; memset(&red, 0, sizeof(red)); red.flags = kNoteColor; red.rgba[0] = 1; red.rgba[3] = 1;
    ChromaNote spawn_only; memset(&spawn_only, 0, sizeof(spawn_only)); spawn_only.flags = kNoteSpawn | kNoteSpawnOn;
    const uintptr_t a = 0x1000, b = 0x2000;
    assert(chroma_bomb_action(s, a, NULL, true) == kBombKeep);              // never painted: the game's colour stays
    assert(chroma_bomb_action(s, a, &spawn_only, true) == kBombKeep);
    BombAction act = chroma_bomb_action(s, a, &red, false); assert(act == kBombPaint); chroma_bomb_done(s, a, act);
    act = chroma_bomb_action(s, a, &red, false); assert(act == kBombPaint); chroma_bomb_done(s, a, act); assert(s.count == 1);   // repainted, kept once
    // The pooled bomb comes back without a colour (same map or the next one): the original returns.
    act = chroma_bomb_action(s, a, NULL, true); assert(act == kBombRestore); chroma_bomb_done(s, a, act); assert(s.count == 0);
    assert(chroma_bomb_action(s, a, NULL, true) == kBombKeep);
    // Painted, original not captured yet: nothing to restore with; the bomb stays marked.
    act = chroma_bomb_action(s, b, &red, false); chroma_bomb_done(s, b, act);
    act = chroma_bomb_action(s, b, &spawn_only, false); assert(act == kBombSkipOriginal); chroma_bomb_done(s, b, act); assert(bomb_find(s, b) >= 0);
    // Full set: a new bomb is not painted (it could never get its colour back); a marked one still is.
    memset(&s, 0, sizeof(s));
    for (int i = 0; i < kBombSlots; ++i) { act = chroma_bomb_action(s, 0x10000 + (uintptr_t)i, &red, true); assert(act == kBombPaint); chroma_bomb_done(s, 0x10000 + (uintptr_t)i, act); }
    act = chroma_bomb_action(s, a, &red, true); assert(act == kBombSkipFull); chroma_bomb_done(s, a, act); assert(s.full == 1 && s.count == kBombSlots);
    assert(chroma_bomb_action(s, 0x10005, &red, true) == kBombPaint);
    act = chroma_bomb_action(s, 0x10005, NULL, true); chroma_bomb_done(s, 0x10005, act); assert(s.count == kBombSlots - 1 && bomb_find(s, 0x10005) < 0);
}
// ── level 9: spawn effect (Chroma BeatEffectSpawnerSkip: hide = !spawnEffect when the map sets it) ──
static void spawn_effect() {
    for (int player = 0; player < 2; ++player) {
        const bool hides = player != 0;
        assert(chroma_hide_spawn(hides, 0) == hides);                          // no key: the player's setting
        assert(chroma_hide_spawn(hides, kNoteColor) == hides);
        assert(chroma_hide_spawn(hides, kNoteSpawn | kNoteSpawnOn) == false);  // spawnEffect true: shown even when the player hides it
        assert(chroma_hide_spawn(hides, kNoteSpawn | kNoteColor) == true);     // spawnEffect false: hidden
    }
}
// ── left-handed: the game mirrors the beatmap data (NoteData/SliderData/ObstacleData.Mirror, 4 lines) ──
static void left_handed() {
    assert(chroma_map_note_x(0, false) == 0 && chroma_map_note_x(0, true) == 3 && chroma_map_note_x(2, true) == 1);
    assert(chroma_map_color(0, true) == 1 && chroma_map_color(1, true) == 0 && chroma_map_color(-1, true) == -1 && chroma_map_color(1, false) == 1);
    assert(chroma_map_wall_x(0, 1, true) == 3 && chroma_map_wall_x(-1, 2, true) == 3 && chroma_map_wall_x(1, 2, true) == 1 && chroma_map_wall_x(1, 2, false) == 1);
    for (int x = -2; x < 6; ++x) { assert(chroma_map_note_x(chroma_map_note_x(x, true), true) == x); assert(chroma_map_wall_x(chroma_map_wall_x(x, 3, true), 3, true) == x); }
    // The mirrored live note finds the map's record (x 1, colour A) from what the game shows (x 2, colour B).
    ChromaChart c; assert(decode(seal(good()), c) == ChromaLoaded);
    assert(chroma_claim_note(c, 1.0f, chroma_map_note_x(2, true), 0, chroma_map_color(1, true), 0)->rgba[0] == 0.1f);
    chroma_free(c, released);
}
// ── v8 (level 10): environment tracks and AnimateTrack keyframes ─────────────
struct Anim8 {
    unsigned tracks = 2, entry0_n = 1, entry0_track = 0, entry1_n = 2, events = 2, track0 = 0, prop0 = 0, flags0 = 0, ease0 = 1, points0 = 2;
    unsigned point_ease1 = 5, track1 = 1, prop1 = 2, flags1 = 1, points1 = 1, repeat0 = 1;
    float time0 = 0.5f, time1 = 1.0f, duration0 = 2.0f, duration1 = 0.0f, t0 = 0.0f, t1 = 1.0f, quat_w = 0.70710678f, x1 = 1.0f;
    bool extra = false;
};
// Entries: 0 Exact "a" scale [0, 0, 0] on track 0; 1 Exact "b" with tracks [1, 0] only (fields 0, ext 0).
static void eight_entries(Bytes& p) {
    u8(p, kEnvExact); u16(p, 1); p.push_back('a'); u8(p, kEnvScale); u8(p, 0); real(p, 0); real(p, 0); real(p, 0);
    u8(p, kEnvExact); u16(p, 1); p.push_back('b'); u8(p, 0); u8(p, 0);
}
static void one_scaled(Bytes& p) { u8(p, kEnvExact); u16(p, 1); p.push_back('a'); u8(p, kEnvScale); u8(p, 0); real(p, 1); real(p, 1); real(p, 1); }
static Bytes eight_chart(const Anim8& k) {
    Bytes p = env_chart("BTSEnvironment", 2, eight_entries); u8(p, 0);   // no light-key table
    u16(p, k.tracks);
    u8(p, k.entry0_n); for (unsigned i = 0; i < k.entry0_n; ++i) u16(p, k.entry0_track);
    u8(p, k.entry1_n); if (k.entry1_n) { u16(p, 1); for (unsigned i = 1; i < k.entry1_n; ++i) u16(p, 0); }
    u32(p, k.events);
    if (k.events >= 1) {   // 0.5 s track 0 position over 2 s, repeat 1: (0, [0, 0, 0]) -> (1, [1, 2, 3], easing 5)
        real(p, k.time0); u16(p, k.track0); u8(p, k.prop0); u8(p, k.flags0); real(p, k.duration0); u32(p, k.repeat0); u8(p, k.ease0); u16(p, k.points0);
        if (k.points0 >= 1) { real(p, k.t0); real(p, 0); real(p, 0); real(p, 0); u8(p, 1); }
        if (k.points0 >= 2) { real(p, k.t1); real(p, k.x1); real(p, 2); real(p, 3); u8(p, k.point_ease1); }
    }
    if (k.events >= 2) {   // 1.0 s track 1 rotation, instant: (0, quaternion (0, 0, 0.7071, w))
        real(p, k.time1); u16(p, k.track1); u8(p, k.prop1); u8(p, k.flags1); real(p, k.duration1); u32(p, 0); u8(p, 1); u16(p, k.points1);
        for (unsigned i = 0; i < k.points1; ++i) { real(p, 0); real(p, 0); real(p, 0); real(p, 0.70710678f); real(p, k.quat_w); u8(p, 1); }
    }
    if (k.extra) u8(p, 0);
    return p;
}
static void refused8(const Anim8& k, const char* why) {
    ChromaChart z; if (decode(seal(eight_chart(k), '8'), z) != ChromaInvalid) { fprintf(stderr, "accepted v8: %s\n", why); abort(); }
    assert(zeroed(z) && live == 0);
}
static void v8() {
    Anim8 good8; ChromaChart c; Bytes file = seal(eight_chart(good8), '8');
    assert(decode(file, c) == ChromaLoaded && c.env_count == 2 && c.track_total == 2 && c.anim_count == 2 && c.point_count == 3);
    assert(c.env[0].track_count == 1 && c.env[0].tracks[0] == 0 && c.env[1].track_count == 2 && c.env[1].tracks[0] == 1 && c.env[1].tracks[1] == 0);
    assert(!c.env[1].fields && !c.env[1].ext);
    const ChromaAnimEvent& a = c.anim[0];
    assert(a.time == 0.5f && a.duration == 2.0f && a.repeat == 1 && a.first_point == 0 && a.point_count == 2 && a.track == 0 && a.prop == 0 && !a.flags && a.easing == 1);
    assert(c.points[1].t == 1.0f && c.points[1].v[0] == 1 && c.points[1].v[2] == 3 && c.points[1].easing == 5 && c.points[0].easing == 1);
    const ChromaAnimEvent& b = c.anim[1];
    assert(b.first_point == 2 && b.point_count == 1 && b.prop == 2 && b.flags == 1 && b.track == 1 && fabsf(c.points[2].v[3] - 0.70710678f) < 1e-6f);
    chroma_free(c, released); assert(live == 0);
    { Anim8 k; k.events = 0; k.tracks = 0; k.entry0_n = 0; k.entry1_n = 0; Bytes p = eight_chart(k);   // no animation: entry "b" changes nothing
      ChromaChart z; assert(decode(seal(p, '8'), z) == ChromaInvalid); }
    { Bytes p = env_chart("BTSEnvironment", 1, one_scaled); u8(p, 0); u16(p, 0); u8(p, 0); u32(p, 0);   // plain v8 chart
      ChromaChart z; assert(decode(seal(p, '8'), z) == ChromaLoaded && !z.anim_count && !z.track_total); chroma_free(z, released); }
    { Anim8 k; k.track0 = 2; refused8(k, "track >= track_total"); }
    { Anim8 k; k.entry0_track = 2; refused8(k, "entry track >= track_total"); }
    { Anim8 k; k.entry0_n = 9; refused8(k, "nine tracks on an entry"); }
    { Anim8 k; k.entry1_n = 0; refused8(k, "entry without fields, ext or tracks"); }
    { Anim8 k; k.tracks = 0; refused8(k, "events without tracks"); }
    { Anim8 k; k.tracks = 4097; refused8(k, "4097 tracks"); }
    { Anim8 k; k.prop0 = 5; refused8(k, "prop 5"); }
    { Anim8 k; k.flags0 = 2; refused8(k, "flags 2"); }
    { Anim8 k; k.t0 = 0.6f; k.t1 = 0.5f; refused8(k, "t decreases"); }
    { Anim8 k; k.t1 = 1.5f; refused8(k, "t > 1"); }
    { Anim8 k; k.ease0 = 0; refused8(k, "easing 0"); }
    { Anim8 k; k.ease0 = 32; refused8(k, "easing 32"); }
    { Anim8 k; k.point_ease1 = 32; refused8(k, "point easing 32"); }
    { Anim8 k; k.point_ease1 = 0; refused8(k, "point easing 0"); }
    { Anim8 k; k.points0 = 0; refused8(k, "no points"); }
    { Anim8 k; k.points1 = 1025; refused8(k, "1025 points"); }
    { Anim8 k; k.extra = true; refused8(k, "extra byte"); }
    { Anim8 k; k.time1 = 0.25f; refused8(k, "events go back in time"); }
    { Anim8 k; k.time0 = -1.0f; refused8(k, "negative time"); }
    { Anim8 k; k.duration0 = 0.0f; refused8(k, "zero duration without instant"); }
    { Anim8 k; k.duration0 = 4000.0f; refused8(k, "duration > 3600"); }
    { Anim8 k; k.quat_w = 0.5f; refused8(k, "not a unit quaternion"); }
    { Anim8 k; k.x1 = NAN; refused8(k, "NaN value"); }
    { Anim8 k; k.x1 = 2e5f; refused8(k, "value out of range"); }
    { Anim8 k; k.events = 20001; refused8(k, "20001 events"); }
    { ChromaChart z; assert(decode(seal(eight_chart(good8), '7'), z) == ChromaInvalid); }   // a v7 reader has no animation block
    { Bytes nine = file; nine[7] = '9'; ChromaChart z; assert(decode(nine, z) == ChromaInvalid); }
    for (int k = 0; k < kChromaCounts; ++k) { calls = 0; fail_at = k; ChromaChart z; assert(decode(file, z) == ChromaInvalid && zeroed(z) && live == 0); }
    fail_at = -1;
}
// The level-10 reference written by tests/chroma_reference.py::reference_sidecar_v8.
static void reference_v8(const char* path) {
    FILE* fp = fopen(path, "rb"); assert(fp); Bytes file(1 << 16); size_t n = fread(file.data(), 1, file.size(), fp); fclose(fp); assert(n && n < file.size()); file.resize(n);
    ChromaChart c; assert(decode(file, c, 0, 4) == ChromaLoaded && !strcmp(c.env_name, "BTSEnvironment") && c.env_count == 2);
    assert(c.env[0].fields == kEnvScale && c.env[0].track_count == 1 && c.env[0].tracks[0] == 0);
    assert(!c.env[1].fields && !c.env[1].ext && c.env[1].track_count == 2 && c.env[1].tracks[0] == 1 && c.env[1].tracks[1] == 0);
    assert(c.event_count == 1 && c.events[0].rgba[3] == 20.0f);   // colour above 16: BSDACHR8 only
    assert(c.track_total == 2 && c.anim_count == 3 && c.point_count == 6);
    const ChromaAnimEvent& p = c.anim[0];   // logo position, instant at 0 (beat -1 clamped)
    assert(p.time == 0 && p.track == 0 && p.prop == 0 && p.flags == 1 && p.point_count == 1 && c.points[p.first_point].v[1] == 1 && c.points[p.first_point].v[2] == 2);
    const ChromaAnimEvent& r = c.anim[1];   // logo rotation over 2 s, easeInQuad
    assert(r.time == 0.5f && r.prop == 2 && fabsf(r.duration - 2.0f) < 1e-4f && r.easing == 5 && r.point_count == 2);
    const ChromaAnimPoint& q = c.points[r.first_point + 1];
    assert(q.t == 1.0f && q.easing == 9 && fabsf(q.v[1] - 0.70710678f) < 1e-6f && fabsf(q.v[3] - 0.70710678f) < 1e-6f && c.points[r.first_point].v[3] == 1.0f);
    const ChromaAnimEvent& s = c.anim[2];   // glow scale over 1 s, repeat 2
    assert(s.time == 1.0f && s.track == 1 && s.prop == 4 && s.repeat == 2 && s.point_count == 3 && c.points[s.first_point + 1].easing == 25 && c.points[s.first_point + 1].v[0] == 2);
    chroma_free(c, released);
}
// ── v9 (level 11): materials, geometry entries, V2 fog track ─────────────────
struct Nine {
    unsigned geo_fields = kEnvScale, geo_ext = 0, geo_type = 3, geo_material = 0, geo_collision = 0, tracks = 2;
    unsigned prop0 = kAnimPosition, track0 = 0, prop1 = kAnimAttenuation, track1 = 1, fog_track = 1, materials = 2;
    unsigned preset1 = 0, flags1 = 1, method = kEnvMethodGeometry;
    float fog_time = 0.25f, fog_value = 0.2f;
    bool extra = false;
};
static Nine nine_k;
// Entries: 0 geometry Cube (material 0) scale [1, 1, 1] on track 0; 1 Exact "a" inactive.
static void nine_entries(Bytes& p) {
    const Nine& k = nine_k;
    u8(p, k.method); if (k.method != kEnvMethodGeometry) { u16(p, 1); p.push_back('g'); }
    u8(p, k.geo_fields); if (k.geo_fields & kEnvDuplicate) u8(p, 2);
    u8(p, k.geo_ext); if (k.geo_ext & kEnvTubeAlpha) real(p, 1);
    if (k.geo_fields & kEnvScale) { real(p, 1); real(p, 1); real(p, 1); }
    if (k.method == kEnvMethodGeometry) { u8(p, k.geo_type); u8(p, k.geo_material); u8(p, k.geo_collision); }
    u8(p, kEnvExact); u16(p, 1); p.push_back('a'); u8(p, kEnvHasActive); u8(p, 0);
}
static Bytes nine_chart(const Nine& k) {
    nine_k = k;
    Bytes p = env_chart("BTSEnvironment", 2, nine_entries); u8(p, 0);   // no light-key table
    u16(p, k.tracks); u8(p, 1); u16(p, 0); u8(p, 0);
    u32(p, 2);
    // 0.0 s track 0 position, instant: (0, [0, 1, 0])
    real(p, 0); u16(p, k.track0); u8(p, k.prop0); u8(p, kAnimInstant); real(p, 0); u32(p, 0); u8(p, 1); u16(p, 1);
    real(p, 0); for (int j = 0; j < (k.prop0 >= kAnimAttenuation ? 1 : 3); ++j) real(p, j == 1 ? 1.0f : 0.0f); u8(p, 1);
    // 0.5 s fog attenuation over 1 s: (0, 0.1) -> (1, fog_value)
    real(p, 0.5f); u16(p, k.track1); u8(p, k.prop1); u8(p, 0); real(p, 1); u32(p, 0); u8(p, 1); u16(p, 2);
    const int size = k.prop1 >= kAnimAttenuation ? 1 : 3;
    real(p, 0); for (int j = 0; j < size; ++j) real(p, 0.1f); u8(p, 1);
    real(p, 1); for (int j = 0; j < size; ++j) real(p, k.fog_value); u8(p, 1);
    u16(p, k.fog_track); real(p, k.fog_time);
    u8(p, k.materials);
    for (unsigned i = 0; i < k.materials; ++i) {
        if (i != 1) { u8(p, 0); u8(p, 0); continue; }
        u8(p, k.preset1); u8(p, k.flags1); if (k.flags1 & 1) color(p, 1, 0, 0, 1);
    }
    if (k.extra) u8(p, 0);
    return p;
}
static void refused9(const Nine& k, const char* why) {
    ChromaChart z; if (decode(seal(nine_chart(k), '9'), z) != ChromaInvalid) { fprintf(stderr, "accepted v9: %s\n", why); abort(); }
    assert(zeroed(z) && live == 0);
}
static void v9() {
    Nine good9; ChromaChart c; Bytes file = seal(nine_chart(good9), '9');
    assert(decode(file, c) == ChromaLoaded && c.env_count == 2 && c.track_total == 2 && c.anim_count == 2 && c.point_count == 3);
    const ChromaEnvEntry& g = c.env[0];
    assert(g.method == kEnvMethodGeometry && !g.id_len && g.geometry_type == 3 && g.material == 0 && !g.collision && g.fields == kEnvScale);
    assert(g.scale[0] == 1 && g.track_count == 1 && g.tracks[0] == 0 && c.env[1].method == kEnvExact && c.env_id_bytes == 1);
    assert(c.material_count == 2 && !c.materials[0].has_color && c.materials[1].has_color && c.materials[1].rgba[0] == 1 && c.materials[1].rgba[3] == 1);
    assert(c.fog_track == 1 && c.fog_time == 0.25f);
    const ChromaAnimEvent& f = c.anim[1];
    assert(f.prop == kAnimAttenuation && chroma_anim_scalar(f.prop) && !chroma_anim_scalar(kAnimScale) && f.point_count == 2);
    assert(c.points[f.first_point + 1].v[0] == 0.2f && c.points[f.first_point + 1].v[1] == 0 && c.points[f.first_point].v[0] == 0.1f);
    chroma_free(c, released); assert(live == 0);
    { Nine k; k.fog_track = kChromaNoFogTrack; k.track1 = 0; k.prop1 = kAnimScale; ChromaChart z;   // no fog: plain v9
      assert(decode(seal(nine_chart(k), '9'), z) == ChromaLoaded && z.fog_track == kChromaNoFogTrack); chroma_free(z, released); }
    { Nine k; k.geo_fields = 0; ChromaChart z;   // a geometry entry with nothing else still creates an object
      assert(decode(seal(nine_chart(k), '9'), z) == ChromaLoaded && !z.env[0].fields); chroma_free(z, released); }
    { Nine k; k.geo_collision = 1; k.geo_material = 1; k.geo_type = 5; ChromaChart z;
      assert(decode(seal(nine_chart(k), '9'), z) == ChromaLoaded && z.env[0].collision == 1 && z.env[0].material == 1 && z.env[0].geometry_type == 5); chroma_free(z, released); }
    { Nine k; k.geo_fields = kEnvScale | kEnvDuplicate; refused9(k, "geometry with duplicate"); }
    { Nine k; k.geo_ext = kEnvTubeAlpha; refused9(k, "geometry with components"); }
    { Nine k; k.geo_type = 6; refused9(k, "type 6"); }
    { Nine k; k.geo_material = 2; refused9(k, "material >= materials"); }
    { Nine k; k.materials = 0; refused9(k, "geometry without materials"); }
    { Nine k; k.geo_collision = 2; refused9(k, "collision 2"); }
    { Nine k; k.flags1 = 2; refused9(k, "material flags 2"); }
    { Nine k; k.preset1 = 1; refused9(k, "preset 1"); }
    { Nine k; k.materials = 65; refused9(k, "65 materials"); }
    { Nine k; k.fog_track = 2; refused9(k, "fog track >= track_total"); }
    { Nine k; k.prop1 = 9; refused9(k, "prop 9"); }
    { Nine k; k.track1 = 0; refused9(k, "fog property on another track"); }
    { Nine k; k.track0 = 1; refused9(k, "position on the fog track"); }
    { Nine k; k.fog_time = -1.0f; refused9(k, "negative fog time"); }
    { Nine k; k.fog_value = 2e5f; refused9(k, "fog value out of range"); }
    { Nine k; k.fog_value = NAN; refused9(k, "fog value NaN"); }
    { Nine k; k.extra = true; refused9(k, "extra byte"); }
    { Nine k; k.method = 5; refused9(k, "method 5"); }
    { ChromaChart z; assert(decode(seal(nine_chart(good9), '8'), z) == ChromaInvalid); }   // a v8 reader knows no geometry
    for (int k = 0; k < kChromaCounts; ++k) { calls = 0; fail_at = k; ChromaChart z; assert(decode(file, z) == ChromaInvalid && zeroed(z) && live == 0); }
    fail_at = -1;
}
// The level-11 reference written by tests/chroma_reference.py::reference_sidecar_v9.
static void reference_v9(const char* path) {
    FILE* fp = fopen(path, "rb"); assert(fp); Bytes file(1 << 16); size_t n = fread(file.data(), 1, file.size(), fp); fclose(fp); assert(n && n < file.size()); file.resize(n);
    ChromaChart c; assert(decode(file, c, 0, 4) == ChromaLoaded && !strcmp(c.env_name, "BTSEnvironment") && c.env_count == 3);
    assert(c.env[0].method == kEnvRegex && c.env[0].fields == kEnvHasActive && !c.env[0].track_count);
    const ChromaEnvEntry& cube = c.env[1];
    assert(cube.method == kEnvMethodGeometry && cube.geometry_type == 3 && cube.material == 0 && !cube.collision);
    assert(cube.fields == (kEnvScale | kEnvPosition) && cube.scale[1] == 2 && fabsf(cube.position[0] - 0.6f) < 1e-6f && cube.track_count == 1 && cube.tracks[0] == 0);
    const ChromaEnvEntry& sphere = c.env[2];
    assert(sphere.method == kEnvMethodGeometry && sphere.geometry_type == 0 && sphere.material == 1 && sphere.collision == 1);
    assert(sphere.fields == kEnvRotation && sphere.rotation[1] == 90 && !sphere.track_count);
    assert(c.material_count == 2 && !c.materials[0].has_color && c.materials[1].has_color && c.materials[1].rgba[0] == 1 && !c.materials[1].rgba[1]);
    assert(c.track_total == 2 && c.fog_track == 1 && c.fog_time == 0.5f && c.anim_count == 3 && c.point_count == 4);
    assert(c.anim[0].prop == kAnimPosition && c.anim[0].track == 0 && fabsf(c.points[0].v[1] - 0.6f) < 1e-6f);
    assert(c.anim[1].prop == kAnimAttenuation && c.anim[1].track == 1 && c.points[c.anim[1].first_point].v[0] == 0.0001f);
    const ChromaAnimEvent& h = c.anim[2];
    assert(h.prop == kAnimHeight && h.time == 1.0f && fabsf(h.duration - 2.0f) < 1e-4f && h.point_count == 2 && c.points[h.first_point + 1].v[0] == 10 && c.points[h.first_point + 1].easing == 5);
    chroma_free(c, released);
}
int main(int argc, char** argv) {
    accepts(); refuses(); v2(); v3(); v4(); v5(); v6(); v7(); v8(); v9(); bombs_set(); spawn_effect(); left_handed(); assert(live == 0);
    if (argc > 1) reference(argv[1]);
    if (argc > 2) reference_v2(argv[2]);
    if (argc > 3) reference_v3(argv[3]);
    if (argc > 4) reference_v4(argv[4]);
    if (argc > 5) reference_v5(argv[5]);
    if (argc > 6) reference_v6(argv[6]);
    if (argc > 7) reference_v7(argv[7]);
    if (argc > 8) reference_v8(argv[8]);
    if (argc > 9) reference_v9(argv[9]);
    puts("chroma sidecar decoder ok");
    return 0;
}

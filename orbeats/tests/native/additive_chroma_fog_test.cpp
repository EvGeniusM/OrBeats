// Chroma C2 V2 fog track (additive_chroma_fog.h) under ASAN/UBSan: when AssignFogTrack values are
// written into the level's own BloomFogEnvironmentParams. No game, no console.
#include "additive_chroma_fog.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
using namespace BsdAdditive;
static int live = 0;
static void* counted(size_t n) { ++live; void* p = malloc(n); if (p) memset(p, 0xab, n); return p; }
static void released(void* p) { if (p) { --live; free(p); } }

// Track 0 objects, track 1 fog (assigned at 1.0 s). Events: 0.0 s fog attenuation instant 0.5;
// 2.0 s fog height over 1 s 0 -> 10; 4.0 s fog attenuation instant 0.5 (same value); 5.0 s offset instant 3.
static ChromaAnimEvent events[4];
static ChromaAnimPoint points[5];
static ChromaChart make_chart(uint16_t fog_track = 1, float fog_time = 1.0f) {
    ChromaChart c; memset(&c, 0, sizeof(c)); memset(events, 0, sizeof(events)); memset(points, 0, sizeof(points));
    c.track_total = 2; c.fog_track = fog_track; c.fog_time = fog_time; c.anim = events; c.points = points; c.anim_count = 4; c.point_count = 5;
    for (int i = 0; i < 5; ++i) points[i].easing = 1;
    events[0] = {0.0f, 0.0f, 0, 0, 1, 1, kAnimAttenuation, kAnimInstant, 1}; points[0].v[0] = 0.5f;
    events[1] = {2.0f, 1.0f, 0, 1, 1, 2, kAnimHeight, 0, 1}; points[1].t = 0; points[1].v[0] = 0; points[2].t = 1; points[2].v[0] = 10;
    events[2] = {4.0f, 0.0f, 0, 3, 1, 1, kAnimAttenuation, kAnimInstant, 1}; points[3].v[0] = 0.5f;
    events[3] = {5.0f, 0.0f, 0, 4, 1, 1, kAnimOffset, kAnimInstant, 1}; points[4].v[0] = 3;
    return c;
}
static ChromaAnim anim;
static void step(ChromaFog& fog, float now) { anim.advance(now); fog.tick(anim, now); anim.clear_dirty(); }

static void no_fog_track() {
    ChromaChart c = make_chart(kChromaNoFogTrack); assert(anim.init(c, counted));
    ChromaFog fog; fog.init(c); assert(!fog.armed);
    step(fog, 3.0f); assert(!fog.has && !fog.dirty);
    anim.free(released);
}
static void fog_waits_for_assign_and_value() {
    ChromaChart c = make_chart(); assert(anim.init(c, counted));
    ChromaFog fog; fog.init(c); assert(fog.armed && fog.track == 1 && fog.time == 1.0f && !fog.has);
    step(fog, 0.5f); assert(!fog.has && !fog.dirty);   // attenuation has a value, but AssignFogTrack is at 1.0 s
    step(fog, 1.0f); assert(fog.dirty && fog.has == (1 << 0) && fog.values[0] == 0.5f);   // assigned: current values
    step(fog, 1.5f); assert(!fog.dirty && fog.has == 1);   // nothing changed
    anim.free(released);
}
static void fog_values_change_and_repeat() {
    ChromaChart c = make_chart(); assert(anim.init(c, counted));
    ChromaFog fog; fog.init(c);
    step(fog, 1.0f); assert(fog.dirty);
    step(fog, 2.5f); assert(fog.dirty && fog.has == ((1 << 0) | (1 << 3)) && fog.values[3] > 4.9f && fog.values[3] < 5.1f);
    step(fog, 3.5f); assert(fog.dirty && fog.values[3] == 10);   // the event ended at its last point
    step(fog, 3.9f); assert(!fog.dirty);
    step(fog, 4.5f); assert(!fog.dirty && fog.values[0] == 0.5f);   // the same attenuation again: no write
    step(fog, 5.5f); assert(fog.dirty && (fog.has & (1 << 1)) && fog.values[1] == 3);
    anim.free(released);
}
static void fog_replay_after_reset() {
    ChromaChart c = make_chart(); assert(anim.init(c, counted));
    ChromaFog fog; fog.init(c);
    step(fog, 3.5f); assert(fog.values[3] == 10 && fog.has == ((1 << 0) | (1 << 3)));
    // Practice restart without a new level: time jumps back, ChromaAnim replays from the start.
    anim.advance(1.2f); fog.tick(anim, 1.2f);
    assert(fog.values[3] == 10 && fog.values[0] == 0.5f);   // height keeps its old value until the replay sets one
    assert(!fog.dirty);   // attenuation replays to the same 0.5
    step(fog, 2.5f); assert(fog.dirty && fog.values[3] > 4.9f && fog.values[3] < 5.1f);
    anim.free(released);
}
static void fog_reset_restores() {
    ChromaChart c = make_chart(); assert(anim.init(c, counted));
    ChromaFog fog; fog.init(c);
    step(fog, 3.5f); assert(fog.has);
    fog.reset(); assert(!fog.has && !fog.dirty && !fog.armed);
    step(fog, 5.5f); assert(!fog.has && !fog.dirty);   // a reset fog writes nothing until init
    anim.free(released);
}
int main() {
    no_fog_track(); fog_waits_for_assign_and_value(); fog_values_change_and_repeat(); fog_replay_after_reset(); fog_reset_restores();
    assert(live == 0);
    puts("chroma fog ok");
    return 0;
}

// Chroma group C, C2: the V2 fog track (Heck FogAnimatorV2). After the chart's AssignFogTrack time,
// every frame the fog track's values (attenuation, offset, heightFogStartY, heightFogHeight; only those
// that have one) go into the level's own BloomFogEnvironmentParams and BloomFogSO._transition is 1.
// Pure part: what changed this frame. No SDK/game dependency; never allocates.
#pragma once
#include <stdint.h>
#include <string.h>
#include "additive_chroma_anim.h"
namespace BsdAdditive {
static const int kChromaFogValues = 4;   // kAnimAttenuation .. kAnimHeight, in this order
struct ChromaFog {
    uint16_t track; float time; bool armed;
    float values[kChromaFogValues]; uint8_t has;   // has: bit k = values[k] was set (Heck GetProperty != null)
    bool dirty;                                    // this tick changed a value: write the params and _transition

    void init(const ChromaChart& c) {
        memset(this, 0, sizeof(*this));
        track = c.fog_track; time = c.fog_time; armed = c.fog_track != kChromaNoFogTrack && c.fog_track < c.track_total;
    }
    // After ChromaAnim::advance(now). A value the track does not have (yet, or after a replay reset)
    // leaves the previous one in place.
    void tick(const ChromaAnim& anim, float now) {
        dirty = false;
        if (!armed || now < time) return;
        for (int k = 0; k < kChromaFogValues; ++k) {
            float v[4];
            if (!anim.value(track, (uint8_t)(kAnimAttenuation + k), v)) continue;
            if ((has & (1 << k)) && values[k] == v[0]) continue;
            values[k] = v[0]; has = (uint8_t)(has | (1 << k)); dirty = true;
        }
    }
    void reset() { memset(this, 0, sizeof(*this)); }
};
}  // namespace BsdAdditive

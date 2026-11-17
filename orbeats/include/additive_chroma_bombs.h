// Chroma level 9 (stage 5d): bomb colours (Chroma BombColorizer). Pure bookkeeping, no
// SDK/game dependency, so it runs under host sanitizers. The plugin's BombNoteController.Init
// hook asks chroma_bomb_action() after the game's Init and reports what it did.
//
// Chroma keeps one colorizer per bomb and paints its MaterialPropertyBlock (_SimpleColor,
// _Color) on every Init: the map's colour, or the material's original one. The game's
// pools reuse bombs, within a level and possibly across levels, so a bomb painted once must
// get the original back when it spawns without a map colour. The set below remembers the
// painted bombs for the whole process; a bomb never painted is left to the game.
#pragma once
#include <stdint.h>
#include <string.h>
#include "additive_chroma.h"
namespace BsdAdditive {
static const int kBombSlots = 256;   // a pool holds a few dozen bombs
struct BombSet { uintptr_t keys[kBombSlots]; uint16_t count; uint32_t full; };
inline int bomb_find(const BombSet& s, uintptr_t key) {
    for (uint16_t i = 0; i < s.count; ++i) if (s.keys[i] == key) return i;
    return -1;
}
enum BombAction {
    kBombKeep,           // never painted, no map colour: the game's colour stays
    kBombPaint,          // the map's colour
    kBombRestore,        // painted before, no map colour now: the original colour
    kBombSkipFull,       // a map colour, but the set is full: not painted (it could not be restored)
    kBombSkipOriginal    // painted before, the original colour is not known yet: left as it is
};
// `record`: this bomb's sidecar record or NULL; a record without a colour (spawn effect only) wants the original.
inline BombAction chroma_bomb_action(const BombSet& s, uintptr_t key, const ChromaNote* record, bool original_known) {
    const bool painted = bomb_find(s, key) >= 0;
    if (record && chroma_note_has_color(*record)) return painted || s.count < kBombSlots ? kBombPaint : kBombSkipFull;
    if (!painted) return kBombKeep;
    return original_known ? kBombRestore : kBombSkipOriginal;
}
// After the plugin carried `action` out (or skipped it).
inline void chroma_bomb_done(BombSet& s, uintptr_t key, BombAction action) {
    if (action == kBombPaint) { if (bomb_find(s, key) < 0 && s.count < kBombSlots) s.keys[s.count++] = key; }
    else if (action == kBombRestore) { const int i = bomb_find(s, key); if (i >= 0) s.keys[i] = s.keys[--s.count]; }
    else if (action == kBombSkipFull) ++s.full;
}
} // namespace

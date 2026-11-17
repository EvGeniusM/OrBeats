// Stage 5.0 environment-dump helpers under ASAN/UBSan.
#include "additive_chroma_env.h"
#include <assert.h>
#include <math.h>
using namespace BsdAdditive;
// C1: objects bound to animation tracks; an entry that finds an object again replaces its tracks (Heck overwrite).
static void anim_targets() {
    static ChromaAnimTargets t; memset(&t, 0, sizeof(t));
    const uint16_t a[2] = {3, 1}, b[1] = {7};
    int x = 0, y = 0, ring = 0, box = 0;
    assert(chroma_anim_bind(t, &x, 0x10, &ring, &x, NULL, NULL, a, 2) && t.count == 1);
    assert(t.items[0].transform == &x && t.items[0].native == 0x10 && t.items[0].ring == &ring && !t.items[0].box);
    assert(t.items[0].n == 2 && t.items[0].tracks[0] == 3 && t.items[0].tracks[1] == 1);
    assert(chroma_anim_bind(t, &y, 0x20, NULL, NULL, &box, &y, a, 2) && t.count == 2 && t.items[1].box == &box);
    assert(chroma_anim_bind(t, &x, 0x10, &ring, &x, NULL, NULL, b, 1) && t.count == 2 && t.items[0].n == 1 && t.items[0].tracks[0] == 7);   // replaced
    assert(!chroma_anim_bind(t, &x, 0x10, NULL, NULL, NULL, NULL, a, 0) && !chroma_anim_bind(t, &x, 0x10, NULL, NULL, NULL, NULL, a, 9) && t.count == 2);
    // A ring/box of a child (the entry animates its parent) is not followed: reading the child's transform back every
    // frame would add the ring's zoom and spin again on each write (review C1).
    int parent = 0, child = 0;
    assert(chroma_anim_bind(t, &parent, 0x30, &ring, &child, &box, &child, a, 2) && t.count == 3);
    assert(t.items[2].transform == &parent && !t.items[2].ring && !t.items[2].box);
    assert(chroma_anim_bind(t, &parent, 0x30, &ring, &parent, &box, &parent, a, 2) && t.items[2].ring == &ring && t.items[2].box == &box);
    static int many[kAnimMaxObjects + 5];
    for (uint32_t i = 3; i < kAnimMaxObjects + 5; ++i) chroma_anim_bind(t, &many[i], 1, NULL, NULL, NULL, NULL, a, 1);
    assert(t.count == kAnimMaxObjects && t.over == 5 && t.objects() == kAnimMaxObjects + 5);
    // Which bindings a frame rewrites: any of their tracks changed.
    uint8_t dirty[8] = {0, 0, 0, 0, 0, 0, 0, 1};
    assert(chroma_anim_touched(t.items[0], dirty, 8) && !chroma_anim_touched(t.items[1], dirty, 8));
    ChromaAnimBinding far; memset(&far, 0, sizeof(far)); far.n = 1; far.tracks[0] = 9; assert(!chroma_anim_touched(far, dirty, 8));
}
// C2: one Standard material per colour (process-wide, at most 64); Chroma's keywords the shader knows.
static void materials() {
    static ChromaMaterialCache cache; memset(&cache, 0, sizeof(cache));
    const float none[4] = {0, 0, 0, 0}, red[4] = {1, 0, 0, 1}, red_half[4] = {1, 0, 0, 0.5f};
    ChromaMaterialCache::Item* evicted = NULL;
    ChromaMaterialCache::Item* a = chroma_material_find(cache, none, 1, evicted);
    assert(a && cache.count == 1 && !a->material && !memcmp(a->rgba, none, sizeof(none)) && !evicted && a->level == 1);
    a->material = (void*)0x10;
    assert(chroma_material_find(cache, none, 1, evicted) == a && cache.count == 1 && !evicted);   // the same colour: the same material
    ChromaMaterialCache::Item* b = chroma_material_find(cache, red, 1, evicted);
    assert(b && b != a && cache.count == 2 && !b->material && b->rgba[0] == 1);
    assert(chroma_material_find(cache, red_half, 1, evicted) != b && cache.count == 3);   // all four floats count
    for (int i = 3; i < kChromaMaxMaterials; ++i) { float c[4] = {(float)i, 0, 0, 1}; assert(chroma_material_find(cache, c, 1, evicted)); }
    assert(cache.count == kChromaMaxMaterials);
    float extra[4] = {99, 0, 0, 1}; assert(!chroma_material_find(cache, extra, 1, evicted) && !evicted);   // full within one level
    assert(chroma_material_find(cache, red, 1, evicted) == b);                                         // known colours still resolve
    // A later level: the oldest entry this level has not used is reused; its material is handed back to destroy.
    assert(chroma_material_find(cache, red, 2, evicted) == b && b->level == 2 && !evicted);           // used again: kept, stamped
    ChromaMaterialCache::Item* c = chroma_material_find(cache, extra, 2, evicted);
    assert(c == a && evicted == a && cache.count == kChromaMaxMaterials);   // `a` (level 1) goes; the caller frees its material first
    assert(!memcmp(c->rgba, extra, sizeof(extra)) && c->level == 2 && c->material == (void*)0x10);   // caller sees the old material
    c->material = NULL;
    assert(chroma_material_find(cache, extra, 2, evicted) == c && !evicted);
    assert(kChromaStandardGiFlags == 1);   // MaterialGlobalIlluminationFlags.RealtimeEmissive (2.04 dump), as Chroma
    assert(kChromaStandardKeywordCount == 24 && !strcmp(kChromaStandardKeywords[0], "DIFFUSE") &&
           !strcmp(kChromaStandardKeywords[7], "MULTIPLY_REFLECTIONS") && !strcmp(kChromaStandardKeywords[23], "_SMOOTHNESS_TEXTURE_NONE"));
    for (int i = 0; i < kChromaStandardKeywordCount; ++i) for (int j = 0; j < i; ++j) assert(strcmp(kChromaStandardKeywords[i], kChromaStandardKeywords[j]));
    assert(!strcmp(kChromaGeometryNames[3], "CubeStandard") && !strcmp(kChromaGeometryNames[0], "SphereStandard") &&
           !strcmp(kChromaGeometryNames[5], "QuadStandard"));
}
int main() {
    anim_targets(); materials();
    // Chroma's scene rule.
    assert(chroma_env_scene_wanted("BillieEnvironment") && chroma_env_scene_wanted("Environment"));
    assert(!chroma_env_scene_wanted("MainMenu") && !chroma_env_scene_wanted("MenuEnvironment") && !chroma_env_scene_wanted("GameCore"));
    assert(!chroma_env_scene_wanted(NULL) && !chroma_env_scene_wanted(""));
    // UTF-16 names: printable ASCII kept, the rest '?', always terminated and bounded.
    const uint16_t name[] = {'N', 'e', 'o', 'n', ' ', '(', '1', ')', 0x00e9, 9};
    char out[16]; assert(chroma_env_ascii(name, 10, out, sizeof(out)) == 10 && !strcmp(out, "Neon (1)??"));
    char small[4]; assert(chroma_env_ascii(name, 10, small, sizeof(small)) == 3 && !strcmp(small, "Neo"));
    assert(chroma_env_ascii(NULL, 5, out, sizeof(out)) == 0 && out[0] == 0);
    // Path segments: "Scene.[i]Name", no separator on an empty path, refusal leaves the path intact.
    char path[40]; strcpy(path, "BTSEnvironment");
    size_t n = chroma_env_push(path, sizeof(path), strlen(path), 0, "Environment");
    assert(n == strlen("BTSEnvironment.[0]Environment") && !strcmp(path, "BTSEnvironment.[0]Environment"));
    assert(chroma_env_push(path, sizeof(path), n, 19, "FrontLights-too-long-for-the-buffer") == 0 && !strcmp(path, "BTSEnvironment.[0]Environment"));
    char empty[16] = ""; assert(chroma_env_push(empty, sizeof(empty), 0, 3, "Root") == 7 && !strcmp(empty, "[3]Root"));
    assert(chroma_env_push(empty, sizeof(empty), 16, 0, "x") == 0 && chroma_env_push(NULL, 4, 0, 0, "x") == 0);
    // Lines sort by the id column only: a parent before its children, other columns ignored.
    ChromaEnvLines lines;
    assert(lines.add("B.[1]b\t1\t-") && lines.add("B.[0]a.[0]x\t1\tL") && lines.add("A\t1\t-") && lines.add("B.[0]a\t0\tR") && !lines.add(NULL));
    lines.full = false; lines.sort();
    assert(!strcmp(lines.items[0], "A\t1\t-") && !strcmp(lines.items[1], "B.[0]a\t0\tR") && !strcmp(lines.items[2], "B.[0]a.[0]x\t1\tL"));
    assert(!strcmp(lines.items[3], "B.[1]b\t1\t-") && lines.count == 4);
    // Shell sort on a large shuffled set (gaps above the count included).
    ChromaEnvLines big; char text[32]; unsigned seed = 12345;
    for (int i = 0; i < 6000; ++i) { seed = seed * 1103515245u + 12345u; snprintf(text, sizeof(text), "E.[%u]n\t%d", (seed >> 8) % 3000, i & 1); assert(big.add(text)); }
    big.sort();
    for (size_t i = 1; i < big.count; ++i) assert(ChromaEnvLines::compare(big.items[i - 1], big.items[i]) <= 0);
    // Refs travel with their lines through the sort.
    ChromaEnvLines tagged; int a = 1, b = 2;
    assert(tagged.add("Z\t1\t-", &a, &b, kEnvRing) && tagged.add("A\t1\t-", &b, &a, kEnvBox));
    tagged.sort(); assert(tagged.refs[0].transform == &b && tagged.refs[0].flags == kEnvBox && tagged.refs[1].object == &b && tagged.refs[1].flags == kEnvRing);
    assert(chroma_env_id_length("A.[0]b\t1\t-") == 6 && chroma_env_id_length("plain") == 5);
    // Chroma's five lookup methods.
    const char* id = "KDAEnvironment.[0]Environment.[3]TentacleLeft"; size_t len = strlen(id);
    assert(chroma_env_match(kEnvContains, "Tentacle", 8, NULL, id, len) && !chroma_env_match(kEnvContains, "tentacle", 8, NULL, id, len));
    assert(chroma_env_match(kEnvExact, id, len, NULL, id, len) && !chroma_env_match(kEnvExact, id, len - 1, NULL, id, len));
    assert(chroma_env_match(kEnvStartsWith, "KDAEnv", 6, NULL, id, len) && !chroma_env_match(kEnvStartsWith, "Environment", 11, NULL, id, len));
    assert(chroma_env_match(kEnvEndsWith, "Left", 4, NULL, id, len) && !chroma_env_match(kEnvEndsWith, "Lef", 3, NULL, id, len));
    assert(!chroma_env_match(kEnvContains, "TentacleLeftX", 13, NULL, "Tentacle", 8) && !chroma_env_match(kEnvEndsWith, "xx", 2, NULL, "x", 1));
    static ChromaRegex re; const char pattern[] = "\\[\\d+\\]Tentacle(Left|Right)$";
    assert(chroma_regex_compile(pattern, strlen(pattern), re) && chroma_env_match(kEnvRegex, pattern, strlen(pattern), &re, id, len));
    assert(!chroma_env_match(kEnvRegex, pattern, strlen(pattern), NULL, id, len) && !chroma_env_match(9, "x", 1, NULL, "x", 1));
    // GradientBackground: a direct child of a scene root named Environment only.
    assert(chroma_regex_compile(kEnvGradientBackground, strlen(kEnvGradientBackground), re));
    const char* on = "MonstercatEnvironment.[0]Environment.[48]GradientBackground";
    const char* deeper = "X.[0]Environment.[1]Other.[2]GradientBackground"; const char* other_root = "X.[0]Stage.[3]GradientBackground";
    assert(chroma_regex_search(re, on, strlen(on)) && !chroma_regex_search(re, deeper, strlen(deeper)) && !chroma_regex_search(re, other_root, strlen(other_root)));
    // Rings and parametric boxes keep the parts the game rewrites every frame.
    const uint8_t all = kEnvHasActive | kEnvScale | kEnvPosition | kEnvLocalPosition | kEnvRotation | kEnvLocalRotation;
    assert(chroma_env_allowed(all, 0) == all && chroma_env_allowed(all, kEnvLight) == all);
    assert(chroma_env_allowed(all, kEnvRing) == (kEnvHasActive | kEnvScale));
    assert(chroma_env_allowed(all, kEnvBox) == (kEnvHasActive | kEnvRotation | kEnvLocalRotation));
    assert(chroma_env_allowed(kEnvHasActive | kEnvActive, kEnvRing | kEnvBox) == (kEnvHasActive | kEnvActive));
    // The bound is enforced.
    ChromaEnvLines many;
    for (size_t i = 0; i < kEnvMaxObjects; ++i) assert(many.add("x"));
    assert(!many.add("x") && many.full && many.count == kEnvMaxObjects);
    // 5b: which MonoBehaviours a copy may carry (exact class names, no prefixes).
    assert(chroma_env_clone_kind("TubeBloomPrePassLight") == kClonePlain && chroma_env_clone_kind("MaterialPropertyBlockController") == kClonePlain);
    assert(chroma_env_clone_kind("Parametric3SliceSpriteController") == kClonePlain && chroma_env_clone_kind("ParametricBoxController") == kClonePlain);
    assert(chroma_env_clone_kind("GraphicSettingsConditionalActivator") == kCloneRefused);   // injected SettingsManager
    assert(chroma_env_clone_kind("TubeBloomPrePassLightWithId") == kCloneLightWithId && chroma_env_clone_kind("SpriteLightWithId") == kCloneLightWithId);
    assert(chroma_env_clone_kind("InstancedMaterialLightWithId") == kCloneLightWithId && chroma_env_clone_kind("BloomPrePassBackgroundLightWithId") == kCloneLightWithId);
    assert(chroma_env_clone_kind("Spectrogram") == kCloneRefused && chroma_env_clone_kind("LightRotationEventEffect") == kCloneRefused);
    assert(chroma_env_clone_kind("TrackLaneRing") == kCloneRefused && chroma_env_clone_kind("TubeBloomPrePassLightWithIdX") == kCloneRefused);
    assert(chroma_env_clone_kind("") == kCloneRefused && chroma_env_clone_kind(NULL) == kCloneRefused);
    // Left-handed mirror (Chroma TransformData.Apply): vectors flip x, Euler rotations flip y and z.
    float v[3] = {1.5f, -2.0f, 3.0f};
    chroma_env_mirror(v, false); assert(v[0] == -1.5f && v[1] == -2.0f && v[2] == 3.0f);
    chroma_env_mirror(v, false); assert(v[0] == 1.5f && v[1] == -2.0f && v[2] == 3.0f);   // twice = unchanged
    float r[3] = {10.0f, 20.0f, -30.0f};
    chroma_env_mirror(r, true); assert(r[0] == 10.0f && r[1] == -20.0f && r[2] == 30.0f);
    // 5c2: own sin/cos against libm over the whole reduced range and far outside it.
    double worst = 0;
    for (int i = -200000; i <= 200000; ++i) {
        const float x = (float)i * 0.001f; float s, c; env_sincos(x, s, c);
        const double ds = fabs((double)s - sin((double)x)), dc = fabs((double)c - cos((double)x));
        if (ds > worst) worst = ds;
        if (dc > worst) worst = dc;
    }
    assert(worst < 2e-6);
    { float s, c; env_sincos(NAN, s, c); assert(s == 0.0f && c == 1.0f); env_sincos(1e9f, s, c); assert(s == 0.0f && c == 1.0f); }
    // Ring pose: without a rotation offset it is exactly the game's LateUpdateRing
    // (euler (0,0,lerp rotZ), position (off.x, off.y, lerp posZ)).
    const EnvQuat identity = {0, 0, 0, 1};
    const EnvVec off = {1.0f, 2.0f, 30.0f};
    RingPose p = chroma_ring_pose(identity, off, 10.0f, 50.0f, 34.0f, 38.0f, 0.5f);
    const EnvQuat z30 = env_quat_z(30.0f);
    assert(fabs(p.rotation.z - z30.z) < 1e-6 && fabs(p.rotation.w - z30.w) < 1e-6 && p.rotation.x == 0 && p.rotation.y == 0);
    assert(fabs(p.position.x - 1.0f) < 1e-6 && fabs(p.position.y - 2.0f) < 1e-6 && fabs(p.position.z - 36.0f) < 1e-5);
    // 90 degrees about Y: the ring's axis (forward) points along +x; z offset along it = posZ - off.z.
    const EnvQuat y90 = {0.0f, 0.70710678f, 0.0f, 0.70710678f};
    p = chroma_ring_pose(y90, off, 0.0f, 0.0f, 35.0f, 35.0f, 1.0f);
    assert(fabs(p.position.x - 6.0f) < 1e-5 && fabs(p.position.y - 2.0f) < 1e-5 && fabs(p.position.z - 30.0f) < 1e-5);
    assert(fabs(p.rotation.y - y90.y) < 1e-6 && fabs(p.rotation.w - y90.w) < 1e-6);
    const EnvVec fwd = {0, 0, 1}; EnvVec rv = env_quat_rotate(y90, fwd);
    assert(fabs(rv.x - 1.0f) < 1e-6 && fabs(rv.y) < 1e-6 && fabs(rv.z) < 1e-6);
    // Offset tables: sorted, overwrite on the same key, bounded, live check against transform and native object.
    static ChromaEnvOffsets t; memset(&t, 0, sizeof(t));
    EnvOffset* ra = env_offset_slot(t.rings, t.ring_count, t.full, 300); ra->transform = 7; ra->native = 8;
    EnvOffset* rb = env_offset_slot(t.rings, t.ring_count, t.full, 100); rb->transform = 5; rb->native = 6;
    assert(t.ring_count == 2 && t.rings[0].key == 100 && t.rings[1].key == 300 && t.rings[1].transform == 7);
    assert(env_offset_slot(t.rings, t.ring_count, t.full, 300) == &t.rings[1] && t.ring_count == 2);
    assert(env_offset_live(t.rings, t.ring_count, 300, 7, 8) == &t.rings[1] && !env_offset_live(t.rings, t.ring_count, 300, 7, 9));
    assert(!env_offset_live(t.rings, t.ring_count, 200, 7, 8) && !env_offset_live(t.rings, 0, 300, 7, 8));
    for (uintptr_t k = 1000; t.ring_count < kEnvMaxOffsets; ++k) assert(env_offset_slot(t.rings, t.ring_count, t.full, k));
    assert(!env_offset_slot(t.rings, t.ring_count, t.full, 5) && t.full == 1 && env_offset_slot(t.rings, t.ring_count, t.full, 100));
    for (uint16_t i = 1; i < t.ring_count; ++i) assert(t.rings[i - 1].key < t.rings[i].key);
    // Comma lists for the dump's classes column: bounded, unchanged when full.
    char list[16] = "";
    assert(chroma_env_list_add(list, sizeof(list), "Mirror") && !strcmp(list, "Mirror"));
    assert(chroma_env_list_add(list, sizeof(list), "TubeBl") && !strcmp(list, "Mirror,TubeBl"));
    assert(!chroma_env_list_add(list, sizeof(list), "ab") && !strcmp(list, "Mirror,TubeBl"));   // 13 + 1 + 2 + 1 > 16
    assert(chroma_env_list_add(list, sizeof(list), "a") && !strcmp(list, "Mirror,TubeBl,a"));
    assert(!chroma_env_list_add(NULL, 4, "a") && !chroma_env_list_add(list, 0, "a") && !chroma_env_list_add(list, sizeof(list), NULL));
    puts("chroma env ok");
    return 0;
}

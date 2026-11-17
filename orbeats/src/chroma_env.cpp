// Chroma stage 5 for CUSA12878 2.04: the loaded environment hierarchy, read
// through public Unity methods (by name via the IL2CPP API, every managed
// exception caught).
//  * 5.0 dump (flag file chroma-env-dump): one text file per level, scene unchanged;
//  * 5a apply: GameObject.SetActive and Transform local scale / position /
//    euler angles for the entries of the level's sidecar, once per level;
//  * 5b copies: Object.Internal_CloneSingleWithParent for "duplicate" entries,
//    lights of the copy registered with the original's LightWithIdManager
//    after every entry (5c4: Chroma registers them in Start);
//  * 5c4 ILightWithId lightID/type: Chroma LightWithIdCustomizer through the
//    manager's UnregisterLight/RegisterLight and List.Remove on the old list.
// Ids follow Chroma's GameObjectInfo; known deviation: a root's index is
// Transform.GetSiblingIndex (0 for scene roots on 2.04, HW8), not the
// position in Scene.GetRootGameObjects. Stock environments have one root.
// NOT hardware-verified until docs/map-hardware-test-matrix.md says so.
#include <fcntl.h>
#include <math.h>
#include <orbis/libkernel.h>
#include "additive_song_packs.h"
#include "additive_probe_level.h"
#include "additive_palette.h"
#include "additive_chroma_env.h"
#include "additive_chroma_lights.h"

namespace BsdAdditive {
namespace {
struct Methods {
    const void *transform, *scene, *active, *parent, *child_count, *child, *sibling, *game_object, *name,
               *scene_name, *root_count, *find_all, *components;
    const void *set_active, *set_scale, *set_local_position, *set_position, *set_local_euler, *set_euler;   // apply only
    const void *clone, *active_in_hierarchy, *destroy, *register_light;                                     // apply only (5b)
    const void *get_local_position, *get_local_rotation, *get_local_scale, *component_transform;           // apply only (5c2)
    const void *clone_single, *mark_dirty, *set_fog_intensity, *update_fog;                                  // apply only (5c3)
    const void *unregister_with, *register_with;                                                             // apply only (5c4) LightWithIdManager
};
struct Mark { void* object; unsigned flags; };
// Shell sort by address and binary search: no libc qsort/bsearch imports.
static void sort_marks(Mark* marks, size_t count) {
    static const size_t gaps[] = {1750, 701, 301, 132, 57, 23, 10, 4, 1};
    for (size_t g = 0; g < sizeof(gaps) / sizeof(gaps[0]); ++g)
        for (size_t gap = gaps[g], i = gap; i < count; ++i) {
            Mark item = marks[i]; size_t j = i;
            for (; j >= gap && (uintptr_t)marks[j - gap].object > (uintptr_t)item.object; j -= gap) marks[j] = marks[j - gap];
            marks[j] = item;
        }
}
static const Mark* find_mark(const Mark* marks, size_t count, void* object) {
    size_t lo = 0, hi = count;
    while (lo < hi) {
        size_t mid = lo + (hi - lo) / 2;
        if ((uintptr_t)marks[mid].object < (uintptr_t)object) lo = mid + 1; else hi = mid;
    }
    return lo < count && marks[lo].object == object ? &marks[lo] : NULL;
}
struct Root { void* transform; int32_t handle, sibling; char scene[64]; };
static const size_t kMaxRoots = 4096, kMaxMarks = 8192;

struct Walk {
    const Api& a; const PaletteApis& c; void (*log)(const char*);
    Methods m; bool failed; const char* what;
    Mark* marks; size_t mark_count;
    ChromaEnvLines lines;
    void* mono_type;   // typeof(MonoBehaviour); the dump lists each object's classes when set
    void* light_manager;   // FieldInfo LightWithIdMonoBehaviour._lightManager (0x28), apply only
    bool with_components;
    ChromaEnvOffsets* offsets;   // 5c2: rings and boxes movable (hooks in, classes and methods checked)
    void *ring_class, *box_class;
    void *tube_class, *fog_class, *fog_params_field, *fog_default_field, *fog_transition_field;   // 5c3; fields: FieldInfo
    bool components_ok;
    void *light_type, *lights_type;   // 5c4: typeof(LightWithIdMonoBehaviour), typeof(LightWithIds)
    bool lights_ok;                   // 5c4: their fields and the manager's methods check out
    const ChromaEnvLightHooks* hooks;
    void** pending; size_t pending_count;   // 5c4: copy lights to register after every entry
    ChromaAnimTargets* anim;                // C1: objects of entries with tracks (offsets armed with anim_calls)
    Walk(const Api& api, const PaletteApis& classes, void (*l)(const char*))
        : a(api), c(classes), log(l), failed(false), what(""), marks(NULL), mark_count(0), mono_type(NULL), light_manager(NULL), with_components(false),
          offsets(NULL), ring_class(NULL), box_class(NULL), tube_class(NULL), fog_class(NULL), fog_params_field(NULL), fog_default_field(NULL),
          fog_transition_field(NULL), components_ok(false), light_type(NULL), lights_type(NULL), lights_ok(false), hooks(NULL), pending(NULL),
          pending_count(0), anim(NULL) { memset(&m, 0, sizeof(m)); }
    ~Walk() { free(marks); free(pending); }

    void* call(const void* method, void* object, void** args, const char* label) {
        if (failed) return NULL;
        void* exception = NULL;
        void* result = a.runtime_invoke(method, object, args, &exception);
        if (exception) {   // "<method> (<exception class>)" for the log
            static char described[160];
            void* klass = a.object_get_class(exception); const char* kind = klass ? a.class_get_name(klass) : NULL;
            snprintf(described, sizeof(described), "%s (%s)", label, kind ? kind : "?");
            failed = true; what = described; return NULL;
        }
        return result;
    }
    // Boxed value types keep their payload after the 16-byte object header.
    template <class T> bool value(void* boxed, T& out) {
        if (!boxed) { failed = true; what = "null boxed value"; return false; }
        memcpy(&out, (char*)boxed + 0x10, sizeof(T)); return true;
    }
    bool text(void* string, char* out, size_t size) {
        if (!string) { out[0] = 0; return false; }
        chroma_env_ascii(a.string_chars(string), a.string_length(string), out, size); return true;
    }
    const void* method(void* klass, const char* name, int args) {
        const void* found = klass ? a.class_get_method_from_name(klass, name, args) : NULL;
        if (!found && !failed) { failed = true; what = name; }
        return found;
    }
    void* type_of(void* klass) {
        const void* type = klass ? c.class_get_type(klass) : NULL;
        return type ? c.type_get_object(type) : NULL;
    }
    // Every object of `klass`, assets and prefabs included (like Chroma).
    void* find_all(void* klass) {
        void* type = type_of(klass);
        if (!type) { failed = true; what = "type object"; return NULL; }
        void* args[1] = {type};
        return call(m.find_all, NULL, args, "Resources.FindObjectsOfTypeAll");
    }
    // MonoBehaviours of a GameObject (GetComponentsInChildren(type, true) when recursive): Component[].
    void* behaviours(void* game_object, bool recursive) { return components_of(game_object, mono_type, recursive); }
    void* components_of(void* game_object, void* type, bool recursive) {
        if (!type || !game_object) { failed = true; what = "component type object"; return NULL; }
        bool typed = false, inactive = true, reverse = false;
        void* args[6] = {type, &typed, &recursive, &inactive, &reverse, NULL};
        return call(m.components, game_object, args, "GameObject.GetComponentsInternal");
    }
    const char* class_of(void* object) {
        void* klass = object ? a.object_get_class(object) : NULL;
        const char* name = klass ? a.class_get_name(klass) : NULL;
        return name ? name : "?";
    }
    unsigned flags_of(void* game_object) {
        if (!mark_count) return 0;
        const Mark* hit = find_mark(marks, mark_count, game_object);
        return hit ? hit->flags : 0;
    }
    void mark(void* klass, unsigned flag) {
        void* found = klass ? find_all(klass) : NULL;
        if (!found) { failed = false; return; }   // optional: no flags of this kind
        uintptr_t n = a.array_length(found);
        for (uintptr_t i = 0; i < n && !failed; ++i) {
            void* component = *(void**)((char*)found + 0x20 + i * 8);
            void* owner = component ? call(m.game_object, component, NULL, "Component.get_gameObject") : NULL;
            if (!owner) continue;
            if (mark_count == kMaxMarks) return;
            if (!marks) { marks = (Mark*)malloc(kMaxMarks * sizeof(Mark)); if (!marks) return; }
            marks[mark_count].object = owner; marks[mark_count++].flags = flag;
        }
    }
    void merge_marks() {
        if (mark_count < 2) return;
        sort_marks(marks, mark_count);
        size_t out = 0;
        for (size_t i = 0; i < mark_count; ++i) {
            if (out && marks[out - 1].object == marks[i].object) marks[out - 1].flags |= marks[i].flags;
            else marks[out++] = marks[i];
        }
        mark_count = out;
    }
    // Writes this object, then its children (sibling index = GetChild index).
    void walk(void* transform, char* path, size_t length, size_t depth) {
        if (failed || lines.full) return;
        void* owner = call(m.game_object, transform, NULL, "Component.get_gameObject");
        bool active = false; value(call(m.active, owner, NULL, "GameObject.get_activeSelf"), active);
        if (failed) return;
        unsigned flags = flags_of(owner);
        static char classes[256];   // dump v2: the object's MonoBehaviour classes
        classes[0] = 0;
        if (with_components) {
            void* list = behaviours(owner, false);
            if (failed) return;
            uintptr_t n = list ? a.array_length(list) : 0;
            for (uintptr_t i = 0; i < n; ++i)
                if (!chroma_env_list_add(classes, sizeof(classes), class_of(*(void**)((char*)list + 0x20 + i * 8)))) { chroma_env_list_add(classes, sizeof(classes), "..."); break; }
        }
        static char line[kEnvMaxPath + 300];   // static: walk() recurses on the game's main thread
        snprintf(line, sizeof(line), "%s\t%d\t%s%s%s%s%s%s", path, active ? 1 : 0, flags & kEnvRing ? "R" : "", flags & kEnvBox ? "B" : "",
                 flags & kEnvLight ? "L" : "", flags ? "" : "-", with_components ? "\t" : "", with_components ? (classes[0] ? classes : "-") : "");
        lines.add(line, transform, owner, flags);
        int32_t count = 0; value(call(m.child_count, transform, NULL, "Transform.get_childCount"), count);
        if (failed || count <= 0) return;
        if (depth >= kEnvMaxDepth || (size_t)count > kEnvMaxChildren) { lines.add("# depth or child limit reached"); return; }
        for (int32_t i = 0; i < count && !failed && !lines.full; ++i) {
            void* args[1] = {&i};
            void* child = call(m.child, transform, args, "Transform.GetChild");
            if (!child) return;
            static char name[160]; text(call(m.name, child, NULL, "Object.get_name"), name, sizeof(name));
            size_t grown = chroma_env_push(path, kEnvMaxPath, length, i, name);
            if (!grown) { lines.add("# path too long"); continue; }
            walk(child, path, grown, depth + 1);
            path[length] = 0;
        }
    }
};
static void write_all(int fd, const char* text) { size_t n = strlen(text); while (n) { int64_t w = sceKernelWrite(fd, text, n); if (w <= 0) return; text += w; n -= (size_t)w; } }

// The whole hierarchy into w.lines (unsorted). False with the reason logged.
struct Collected { char scenes[256]; size_t roots, outside; bool roots_ok; };
static bool collect(Walk& w, Collected& out, bool apply) {
    const Api& a = w.a; const PaletteApis& c = w.c; void (*log)(const char*) = w.log;
    memset(&out, 0, sizeof(out));
    void* go_class = palette_class(a, c, "UnityEngine", "GameObject");
    void* tr_class = palette_class(a, c, "UnityEngine", "Transform");
    void* scene_class = palette_class(a, c, "UnityEngine.SceneManagement", "Scene");
    void* resources = palette_class(a, c, "UnityEngine", "Resources");
    Methods& m = w.m;
    m.transform = w.method(go_class, "get_transform", 0); m.scene = w.method(go_class, "get_scene", 0);
    m.active = w.method(go_class, "get_activeSelf", 0); m.parent = w.method(tr_class, "get_parent", 0);
    m.child_count = w.method(tr_class, "get_childCount", 0); m.child = w.method(tr_class, "GetChild", 1);
    m.sibling = w.method(tr_class, "GetSiblingIndex", 0); m.game_object = w.method(tr_class, "get_gameObject", 0);
    m.name = w.method(tr_class, "get_name", 0); m.scene_name = w.method(scene_class, "GetNameInternal", 1);
    m.root_count = w.method(scene_class, "GetRootCountInternal", 1); m.find_all = w.method(resources, "FindObjectsOfTypeAll", 1);
    // Optional (dump classes column, 5b copies): a missing one only disables that part.
    m.components = go_class ? a.class_get_method_from_name(go_class, "GetComponentsInternal", 6) : NULL;
    w.mono_type = m.components ? w.type_of(palette_class(a, c, "UnityEngine", "MonoBehaviour")) : NULL;
    if (!w.mono_type) w.with_components = false;
    if (apply) {
        void* object_class = palette_class(a, c, "UnityEngine", "Object");
        void* light_class = palette_class(a, c, "", "LightWithIdMonoBehaviour");
        m.clone = object_class ? a.class_get_method_from_name(object_class, "Internal_CloneSingleWithParent", 3) : NULL;
        m.destroy = object_class ? a.class_get_method_from_name(object_class, "Destroy", 1) : NULL;
        m.active_in_hierarchy = go_class ? a.class_get_method_from_name(go_class, "get_activeInHierarchy", 0) : NULL;
        m.register_light = light_class ? a.class_get_method_from_name(light_class, "RegisterLight", 0) : NULL;
        w.light_manager = light_class ? field(a, light_class, "_lightManager", 0x28) : NULL;
        m.set_active = w.method(go_class, "SetActive", 1); m.set_scale = w.method(tr_class, "set_localScale", 1);
        m.set_local_position = w.method(tr_class, "set_localPosition", 1); m.set_position = w.method(tr_class, "set_position", 1);
        m.set_local_euler = w.method(tr_class, "set_localEulerAngles", 1); m.set_euler = w.method(tr_class, "set_eulerAngles", 1);
        // 5c2 (optional): what the ring/box frame hooks need.
        m.get_local_position = tr_class ? a.class_get_method_from_name(tr_class, "get_localPosition", 0) : NULL;
        m.get_local_rotation = tr_class ? a.class_get_method_from_name(tr_class, "get_localRotation", 0) : NULL;
        m.get_local_scale = tr_class ? a.class_get_method_from_name(tr_class, "get_localScale", 0) : NULL;
        m.component_transform = tr_class ? a.class_get_method_from_name(tr_class, "get_transform", 0) : NULL;   // Component.get_transform
        w.ring_class = palette_class(a, c, "", "TrackLaneRing"); w.box_class = palette_class(a, c, "", "ParametricBoxController");
        // 5c3 (optional): TubeBloomPrePassLight and BloomFogEnvironment values; checked as a whole below.
        w.tube_class = palette_class(a, c, "", "TubeBloomPrePassLight"); w.fog_class = palette_class(a, c, "", "BloomFogEnvironment");
        void* fog_so = palette_class(a, c, "", "BloomFogSO"); void* fog_params = palette_class(a, c, "", "BloomFogEnvironmentParams");
        m.clone_single = object_class ? a.class_get_method_from_name(object_class, "Internal_CloneSingle", 1) : NULL;
        m.mark_dirty = w.tube_class ? a.class_get_method_from_name(w.tube_class, "MarkDirty", 0) : NULL;
        m.set_fog_intensity = w.tube_class ? a.class_get_method_from_name(w.tube_class, "set_bloomFogIntensityMultiplier", 1) : NULL;
        m.update_fog = fog_so ? a.class_get_method_from_name(fog_so, "UpdateShaderParams", 0) : NULL;
        w.fog_params_field = w.fog_class ? field(a, w.fog_class, "_fogParams", 0x28) : NULL;
        w.fog_default_field = fog_so ? field(a, fog_so, "_defaultFogParams", 0x28) : NULL;
        w.fog_transition_field = fog_so ? field(a, fog_so, "_transitionFogParams", 0x30) : NULL;
        w.components_ok = w.tube_class && w.fog_class && fog_params && m.clone_single && m.mark_dirty && m.set_fog_intensity && m.update_fog &&
            w.fog_params_field && w.fog_default_field && w.fog_transition_field && w.mono_type && m.components &&
            field(a, w.tube_class, "_colorAlphaMultiplier", 0x60) && field(a, w.tube_class, "_parametricBoxControllerOnceParInitialized", 0xEA) &&
            field(a, w.tube_class, "_bakedGlowOnceParInitialized", 0xEB) && field(a, w.fog_class, "_bloomFog", 0x20) &&
            field(a, fog_params, "attenuation", 0x18) && field(a, fog_params, "offset", 0x1C) && field(a, fog_params, "heightFogStartY", 0x20) &&
            field(a, fog_params, "heightFogHeight", 0x24);
        // 5c4 (optional): ILightWithId lightID/type.
        void* lights_class = palette_class(a, c, "", "LightWithIds");
        void* manager_class = palette_class(a, c, "", "LightWithIdManager");
        m.unregister_with = manager_class ? a.class_get_method_from_name(manager_class, "UnregisterLight", 1) : NULL;
        m.register_with = manager_class ? a.class_get_method_from_name(manager_class, "RegisterLight", 1) : NULL;
        w.light_type = m.components ? w.type_of(light_class) : NULL; w.lights_type = m.components ? w.type_of(lights_class) : NULL;
        w.lights_ok = w.light_type && w.lights_type && m.unregister_with && m.register_with && field(a, manager_class, "_lights", 0x28) &&
            field(a, light_class, "_ID", 0x20) && field(a, light_class, "_lightManager", 0x28) && field(a, light_class, "_isRegistered", 0x30) &&
            field(a, lights_class, "_lightManager", 0x20) && field(a, lights_class, "_lightWithIds", 0x28);
    }
    char line[kEnvMaxPath + 160];
    if (w.failed) { snprintf(line, sizeof(line), "[CHROMA ENV] method %s not found; environment unchanged", w.what); log(line); return false; }

    // Flags: rings, parametric boxes, lights (each optional).
    w.mark(palette_class(a, c, "", "TrackLaneRing"), kEnvRing);
    w.mark(palette_class(a, c, "", "ParametricBoxController"), kEnvBox);
    w.mark(palette_class(a, c, "", "LightWithIdMonoBehaviour"), kEnvLight);
    w.mark(palette_class(a, c, "", "LightWithIds"), kEnvLight);
    w.merge_marks();

    // Roots of the environment scenes.
    void* all = w.find_all(go_class);
    if (!all) { snprintf(line, sizeof(line), "[CHROMA ENV] %s failed; environment unchanged", w.what); log(line); return false; }
    Root* roots = (Root*)malloc(kMaxRoots * sizeof(Root)); size_t root_count = 0;
    if (!roots) return false;
    uintptr_t total = a.array_length(all);
    for (uintptr_t i = 0; i < total && !w.failed && root_count < kMaxRoots; ++i) {
        void* go = *(void**)((char*)all + 0x20 + i * 8);
        if (!go) continue;
        void* tr = w.call(m.transform, go, NULL, "GameObject.get_transform");
        if (!tr || w.call(m.parent, tr, NULL, "Transform.get_parent") || w.failed) continue;
        int32_t handle = 0; if (!w.value(w.call(m.scene, go, NULL, "GameObject.get_scene"), handle)) break;
        if (!handle) continue;   // prefab or asset: no scene
        void* args[1] = {&handle};
        char scene[64];
        if (!w.text(w.call(m.scene_name, NULL, args, "Scene.GetNameInternal"), scene, sizeof(scene)) || !chroma_env_scene_wanted(scene)) continue;
        Root& r = roots[root_count++]; r.transform = tr; r.handle = handle; memcpy(r.scene, scene, sizeof(scene));
        w.value(w.call(m.sibling, tr, NULL, "Transform.GetSiblingIndex"), r.sibling);
    }
    if (w.failed || !root_count) {
        snprintf(line, sizeof(line), "[CHROMA ENV] %s; environment unchanged (objects %lu)", w.failed ? w.what : "no environment scene loaded", (unsigned long)total);
        log(line); free(roots); return false;
    }
    // Self-check: per scene, root sibling indices must be 0..count-1 like GetRootGameObjects.
    char* scenes = out.scenes; bool roots_ok = true;
    for (size_t i = 0; i < root_count; ++i) {
        bool first = true; size_t in_scene = 0;
        for (size_t j = 0; j < root_count; ++j) if (roots[j].handle == roots[i].handle) {
            if (j < i) first = false;
            ++in_scene;
            if (j != i && roots[j].sibling == roots[i].sibling) roots_ok = false;
        }
        if (roots[i].sibling < 0 || (size_t)roots[i].sibling >= in_scene) roots_ok = false;
        if (!first) continue;
        int32_t handle = roots[i].handle, expected = -1; void* args[1] = {&handle};
        w.value(w.call(m.root_count, NULL, args, "Scene.GetRootCountInternal"), expected);
        if (expected != (int32_t)in_scene) roots_ok = false;
        size_t used = strlen(scenes);
        if (used + strlen(roots[i].scene) + 2 < sizeof(out.scenes)) snprintf(scenes + used, sizeof(out.scenes) - used, "%s%s", used ? "+" : "", roots[i].scene);
    }
    char* path = (char*)malloc(kEnvMaxPath);
    for (size_t i = 0; path && i < root_count && !w.failed; ++i) {
        char name[160]; w.text(w.call(m.name, roots[i].transform, NULL, "Object.get_name"), name, sizeof(name));
        size_t length = strlen(roots[i].scene); memcpy(path, roots[i].scene, length + 1);
        length = chroma_env_push(path, kEnvMaxPath, length, roots[i].sibling, name);
        if (length) w.walk(roots[i].transform, path, length, 0);
    }
    // Rings that live outside the environment scenes (Chroma adds those too).
    size_t outside = 0;
    for (size_t k = 0; path && k < w.mark_count && !w.failed; ++k) {
        if (!(w.marks[k].flags & kEnvRing)) continue;
        void* go = w.marks[k].object;
        int32_t handle = 0; if (!w.value(w.call(m.scene, go, NULL, "GameObject.get_scene"), handle)) break;
        if (!handle) continue;
        void* args[1] = {&handle}; char scene[64];
        if (!w.text(w.call(m.scene_name, NULL, args, "Scene.GetNameInternal"), scene, sizeof(scene)) || !scene[0] || chroma_env_scene_wanted(scene)) continue;
        // Build the id from the root down: collect the chain first.
        void* chain[kEnvMaxDepth]; size_t depth = 0;
        void* tr = w.call(m.transform, go, NULL, "GameObject.get_transform");
        while (tr && depth < kEnvMaxDepth && !w.failed) { chain[depth++] = tr; tr = w.call(m.parent, tr, NULL, "Transform.get_parent"); }
        size_t length = strlen(scene); memcpy(path, scene, length + 1);
        for (size_t d = depth; d-- > 0 && length && !w.failed;) {
            int32_t sibling = -1; w.value(w.call(m.sibling, chain[d], NULL, "Transform.GetSiblingIndex"), sibling);
            char name[160]; w.text(w.call(m.name, chain[d], NULL, "Object.get_name"), name, sizeof(name));
            length = chroma_env_push(path, kEnvMaxPath, length, sibling, name);
        }
        if (length && depth) { w.walk(chain[0], path, length, 0); ++outside; }
    }
    free(path); free(roots);
    if (w.failed) { snprintf(line, sizeof(line), "[CHROMA ENV] %s threw; environment unchanged", w.what); log(line); return false; }
    out.roots = root_count; out.outside = outside; out.roots_ok = roots_ok;
    return true;
}
static bool lookup_ready(const ChromaEnvHost& host) {
    if (!host.api || !host.classes || !host.log) return false;
    const PaletteApis& c = *host.classes;
    if (!c.domain_get || !c.domain_get_assemblies || !c.assembly_get_image || !c.class_from_name || !c.class_get_type || !c.type_get_object) {
        host.log("[CHROMA ENV] class lookup APIs not ready; environment unchanged"); return false;
    }
    return true;
}
} // namespace

size_t chroma_env_dump(const ChromaEnvHost& host, const char* folder) {
    if (!folder || !lookup_ready(host)) return 0;
    Walk w(*host.api, *host.classes, host.log); Collected got;
    w.with_components = true;
    if (!collect(w, got, false)) return 0;
    w.lines.sort();
    const char* scenes = got.scenes; const size_t root_count = got.roots, outside = got.outside; const bool roots_ok = got.roots_ok;
    char line[kEnvMaxPath + 160];

    sceKernelMkdir(folder, 0777);
    char file[256]; snprintf(file, sizeof(file), "%s%s.txt", folder, scenes);
    int fd = sceKernelOpen(file, O_WRONLY | O_CREAT | O_TRUNC, 0666);
    if (fd < 0) { snprintf(line, sizeof(line), "[CHROMA ENV] cannot write %s", file); host.log(line); return 0; }
    snprintf(line, sizeof(line), "# OrBeats environment dump v2: scenes=%s objects=%lu roots=%lu root-order=%s outside-rings=%lu%s\n"
             "# columns: Chroma FullID, activeSelf, flags (R ring, B parametric box, L light with id), MonoBehaviour classes\n", scenes,
             (unsigned long)w.lines.count, (unsigned long)root_count, roots_ok ? "ok" : "MISMATCH", (unsigned long)outside, w.lines.full ? " TRUNCATED" : "");
    write_all(fd, line);
    for (size_t i = 0; i < w.lines.count; ++i) { write_all(fd, w.lines.items[i]); write_all(fd, "\n"); }
    sceKernelClose(fd);
    sceKernelChmod(file, 0644);   // the open mode is not applied on the console (HW8: files came out as ----------)
    snprintf(line, sizeof(line), "[CHROMA ENV] dumped %lu objects of %s (roots %lu, root order %s, rings outside %lu) to %s", (unsigned long)w.lines.count,
             scenes, (unsigned long)root_count, roots_ok ? "ok" : "MISMATCH", (unsigned long)outside, file);
    host.log(line);
    return w.lines.count;
}
namespace {
static ChromaRegex g_entry_regex, g_background_regex;
static void* component_at(void* array, uintptr_t i) { return *(void**)((char*)array + 0x20 + i * 8); }
struct ApplyStats { unsigned entries, applied, not_found, objects, active, scale, position, rotation, skipped, background,
                    copies, copied, lights, refused, refusal_lines, rings, boxes, parts_full, tubes, fogs, components_refused,
                    relit, renumbered, lights_refused, pending_full, bound; bool mirror; };
// -- 5c2 rings and boxes --
// Compiled code of a one-argument method, its MethodInfo name checked (methodPointer 0x0, name 0x18, metadata v31).
static bool compiled(const Api& a, void* klass, const char* name, void*& code, const void*& info, int args = 1) {
    info = klass ? a.class_get_method_from_name(klass, name, args) : NULL;
    if (!info) return false;
    const char* actual = *(const char* const*)((const char*)info + 0x18);
    code = *(void* const*)info;
    return code && actual && !strcmp(actual, name);
}
// Rings and boxes become movable only when every class, field and method the frame hooks use checks out.
static bool arm_offsets(Walk& w, ChromaEnvOffsets* o) {
    const Api& a = w.a; const Methods& m = w.m;
    if (!o || !w.ring_class || !w.box_class || !w.mono_type || !m.components || !m.get_local_position || !m.get_local_rotation ||
        !m.get_local_scale || !m.component_transform) return false;
    static const struct { const char* name; size_t offset; } ring_fields[] = {
        {"_prevRotZ", 0x20}, {"_rotZ", 0x24}, {"_prevPosZ", 0x30}, {"_posZ", 0x34}, {"_positionOffset", 0x40}, {"_transform", 0x50}};
    for (size_t i = 0; i < sizeof(ring_fields) / sizeof(ring_fields[0]); ++i) if (!field(a, w.ring_class, ring_fields[i].name, ring_fields[i].offset)) return false;
    if (!field(a, w.box_class, "_transform", 0x68)) return false;
    // 2.04 inlines LateUpdateRing into TrackLaneRingsManager.LateUpdate, which the plugin hooks: _rings 0x40 (TrackLaneRing[]).
    void* manager_class = palette_class(a, w.c, "", "TrackLaneRingsManager");
    if (!manager_class || !field(a, manager_class, "_rings", 0x40)) return false;
    void* object_class = palette_class(a, w.c, "UnityEngine", "Object");
    if (!object_class || !field(a, object_class, "m_CachedPtr", 0x10)) return false;
    if (!o->calls) {
        void* tr_class = palette_class(a, w.c, "UnityEngine", "Transform");
        o->calls = compiled(a, tr_class, "set_localRotation", o->set_rotation, o->set_rotation_mi) &&
                   compiled(a, tr_class, "set_localPosition", o->set_position, o->set_position_mi) &&
                   compiled(a, tr_class, "set_localScale", o->set_scale, o->set_scale_mi) &&
                   compiled(a, palette_class(a, w.c, "", "TimeHelper"), "get_interpolationFactor", o->factor, o->factor_mi, 0);
    }
    if (o->calls && !o->anim_calls) {   // C1: the AnimateTrack frame (Unity Transform, 2.04 il2cpp wrappers)
        void* tr_class = palette_class(a, w.c, "UnityEngine", "Transform");
        o->anim_calls = compiled(a, tr_class, "set_position", o->set_world_position, o->set_world_position_mi) &&
                        compiled(a, tr_class, "set_rotation", o->set_world_rotation, o->set_world_rotation_mi) &&
                        compiled(a, tr_class, "get_localPosition", o->get_local_position, o->get_local_position_mi, 0) &&
                        compiled(a, tr_class, "get_localRotation", o->get_local_rotation, o->get_local_rotation_mi, 0) &&
                        compiled(a, tr_class, "get_localScale", o->get_local_scale, o->get_local_scale_mi, 0);
    }
    return o->calls;
}
template <class T> static T& at(void* object, size_t offset) { return *(T*)((char*)object + offset); }
// Chroma after TransformData.Apply: the first TrackLaneRing and the first ParametricBoxController
// of the object's subtree keep the new placement (TrackLaneRingOffset.SetTransform,
// ParametricBoxControllerTransformOverride.SetTransform). Known deviation: inactive parts count too.
static void place_parts(Walk& w, void* object, uint8_t fields, ApplyStats& s) {
    const Api& a = w.a; const Methods& m = w.m; ChromaEnvOffsets& o = *w.offsets;
    const bool position = (fields & (kEnvPosition | kEnvLocalPosition)) != 0, rotation = (fields & (kEnvRotation | kEnvLocalRotation)) != 0;
    const bool scale = (fields & kEnvScale) != 0;
    if (!position && !rotation && !scale) return;
    void* list = w.behaviours(object, true);
    if (w.failed || !list) return;
    void *ring = NULL, *box = NULL;
    for (uintptr_t i = 0, n = a.array_length(list); i < n && (!ring || !box); ++i) {
        void* part = component_at(list, i); void* klass = part ? a.object_get_class(part) : NULL;
        if (!ring && klass == w.ring_class) ring = part;
        if (!box && klass == w.box_class) box = part;
    }
    if (ring && (position || rotation)) {
        void* tr = at<void*>(ring, 0x50);
        if (!tr) tr = w.call(m.component_transform, ring, NULL, "Component.get_transform");
        if (!tr || w.failed) return;
        if (position) {   // the game's posZ includes the offset's z: start where the object now is
            EnvVec v; if (!w.value(w.call(m.get_local_position, tr, NULL, "Transform.get_localPosition"), v)) return;
            at<EnvVec>(ring, 0x40) = v; at<float>(ring, 0x30) = v.z; at<float>(ring, 0x34) = v.z;
        }
        if (rotation) {
            EnvQuat q; if (!w.value(w.call(m.get_local_rotation, tr, NULL, "Transform.get_localRotation"), q)) return;
            EnvOffset* slot = env_offset_slot(o.rings, o.ring_count, o.full, (uintptr_t)ring);
            if (!slot) ++s.parts_full;
            else { slot->transform = (uintptr_t)tr; slot->native = at<uintptr_t>(ring, 0x10); slot->rotation = q; at<float>(ring, 0x24) = 0.0f; }
        }
        ++s.rings;
    }
    if (box && (position || scale)) {
        void* tr = at<void*>(box, 0x68);
        if (!tr) tr = w.call(m.component_transform, box, NULL, "Component.get_transform");
        if (!tr || w.failed) return;
        EnvVec p = {0, 0, 0}, k = {0, 0, 0};
        if (position && !w.value(w.call(m.get_local_position, tr, NULL, "Transform.get_localPosition"), p)) return;
        if (scale && !w.value(w.call(m.get_local_scale, tr, NULL, "Transform.get_localScale"), k)) return;
        EnvOffset* slot = env_offset_slot(o.boxes, o.box_count, o.full, (uintptr_t)box);
        if (!slot) { ++s.parts_full; return; }
        slot->transform = (uintptr_t)tr; slot->native = at<uintptr_t>(box, 0x10);
        if (position) { slot->position = p; slot->has |= kBoxPosition; }
        if (scale) { slot->scale = k; slot->has |= kBoxScale; }
        ++s.boxes;
    }
}
// The first TrackLaneRing and ParametricBoxController of the object's subtree (place_parts' rule).
static void find_parts(Walk& w, void* object, void*& ring, void*& box) {
    const Api& a = w.a; ring = box = NULL;
    void* list = w.behaviours(object, true);
    if (w.failed || !list) return;
    for (uintptr_t i = 0, n = a.array_length(list); i < n && (!ring || !box); ++i) {
        void* part = component_at(list, i); void* klass = part ? a.object_get_class(part) : NULL;
        if (!ring && klass == w.ring_class) ring = part;
        if (!box && klass == w.box_class) box = part;
    }
}
// C1: the object joins the entry's tracks (after its static transform, as Heck adds the TransformController).
static void bind_tracks(Walk& w, const ChromaEnvEntry& e, const ChromaEnvLines::Ref& ref, ApplyStats& s) {
    if (!w.anim || !w.offsets || !e.track_count) return;
    void *ring = NULL, *box = NULL;
    find_parts(w, ref.object, ring, box);
    if (w.failed) return;
    void* ring_transform = ring ? at<void*>(ring, 0x50) : NULL;   // TrackLaneRing._transform
    void* box_transform = box ? at<void*>(box, 0x68) : NULL;      // ParametricBoxController._transform
    if (chroma_anim_bind(*w.anim, ref.transform, at<uintptr_t>(ref.transform, 0x10), ring, ring_transform, box, box_transform,
                         e.tracks, e.track_count)) ++s.bound;
}
static void apply_components(Walk& w, void* object, const ChromaEnvEntry& e, ApplyStats& s);
// One entry on one object; returns false when a managed call threw.
static void apply_lights(Walk& w, void* object, const ChromaEnvEntry& e, ApplyStats& s);
static bool apply_one(Walk& w, const ChromaEnvEntry& e, const ChromaEnvLines::Ref& ref, ApplyStats& s) {
    const Methods& m = w.m;
    if (!ref.object || !ref.transform) return true;   // a "#" note line of the dump
    const uint8_t fields = w.offsets ? e.fields : chroma_env_allowed(e.fields, ref.flags);   // 5c2 hooks: rings and boxes move too
    if (fields != e.fields) ++s.skipped;
    if (fields & kEnvHasActive) {
        bool value = (fields & kEnvActive) != 0; void* args[1] = {&value};
        w.call(m.set_active, ref.object, args, "GameObject.SetActive"); ++s.active;
    }
    // Chroma TransformData.Apply: scale, then local position or position, then local rotation or rotation;
    // left-handed players get every value mirrored first.
    float vector[3]; void* args[1] = {vector};
    #define ORB_ENV_VALUE(source, rotation) do { memcpy(vector, source, sizeof(vector)); if (s.mirror) chroma_env_mirror(vector, rotation); } while (0)
    if (fields & kEnvScale) { ORB_ENV_VALUE(e.scale, false); w.call(m.set_scale, ref.transform, args, "Transform.set_localScale"); ++s.scale; }
    if (fields & kEnvLocalPosition) { ORB_ENV_VALUE(e.local_position, false); w.call(m.set_local_position, ref.transform, args, "Transform.set_localPosition"); ++s.position; }
    else if (fields & kEnvPosition) { ORB_ENV_VALUE(e.position, false); w.call(m.set_position, ref.transform, args, "Transform.set_position"); ++s.position; }
    if (fields & kEnvLocalRotation) { ORB_ENV_VALUE(e.local_rotation, true); w.call(m.set_local_euler, ref.transform, args, "Transform.set_localEulerAngles"); ++s.rotation; }
    else if (fields & kEnvRotation) { ORB_ENV_VALUE(e.rotation, true); w.call(m.set_euler, ref.transform, args, "Transform.set_eulerAngles"); ++s.rotation; }
    #undef ORB_ENV_VALUE
    if (w.offsets && !w.failed) place_parts(w, ref.object, fields, s);
    if ((e.ext & kEnvExtMask) && !w.failed) apply_components(w, ref.object, e, s);
    if ((e.ext & kEnvLightValues) && !w.failed) apply_lights(w, ref.object, e, s);
    if (e.track_count && !w.failed) bind_tracks(w, e, ref, s);
    return !w.failed;
}
// -- 5c3 components --
// Chroma ComponentCustomizer on every component of the object's subtree (inactive included, like
// its GetAllComponents): TubeBloomLightCustomizer and BloomFogCustomizer. Chroma gives every
// BloomFogEnvironment its own params copy (BloomFogParamsInstantiator); here the copy is made when
// a value is written, and BloomFogSO is moved to it when it showed the old params.
static void apply_components(Walk& w, void* object, const ChromaEnvEntry& e, ApplyStats& s) {
    const Api& a = w.a; const Methods& m = w.m;
    if (!(e.ext & kEnvExtMask)) return;
    if (!w.components_ok) { ++s.components_refused; return; }
    void* list = w.behaviours(object, true);
    if (w.failed || !list) return;
    for (uintptr_t i = 0, n = a.array_length(list); i < n && !w.failed; ++i) {
        void* part = component_at(list, i); void* klass = part ? a.object_get_class(part) : NULL;
        if (klass == w.tube_class && (e.ext & kEnvTube)) {
            if (e.ext & kEnvTubeAlpha) {
                at<float>(part, 0x60) = e.tube[0]; at<uint8_t>(part, 0xEA) = 0; at<uint8_t>(part, 0xEB) = 0;
                w.call(m.mark_dirty, part, NULL, "TubeBloomPrePassLight.MarkDirty");
            }
            if (e.ext & kEnvTubeFog) { float v = e.tube[1]; void* args[1] = {&v}; w.call(m.set_fog_intensity, part, args, "TubeBloomPrePassLight.set_bloomFogIntensityMultiplier"); }
            ++s.tubes;
        } else if (klass == w.fog_class && (e.ext & kEnvFog)) {
            void* old = at<void*>(part, 0x28);
            if (!old) continue;
            void* args[1] = {old};
            void* copy = w.call(m.clone_single, NULL, args, "Object.Internal_CloneSingle");
            if (!copy || w.failed) return;
            float* values = (float*)((char*)copy + 0x18);   // attenuation, offset, heightFogStartY, heightFogHeight
            for (int k = 0; k < 4; ++k) if (e.ext & (kEnvFogAttenuation << k)) values[k] = e.fog[k];
            a.field_set_value(part, w.fog_params_field, copy);   // the object itself for a reference field
            void* so = at<void*>(part, 0x20);
            if (so) {
                if (at<void*>(so, 0x28) == old) a.field_set_value(so, w.fog_default_field, copy);
                if (at<void*>(so, 0x30) == old) a.field_set_value(so, w.fog_transition_field, copy);
                w.call(m.update_fog, so, NULL, "BloomFogSO.UpdateShaderParams");
            }
            ++s.fogs;
        }
    }
}
// -- 5c4 ILightWithId --
// Chroma LightWithIdCustomizer on one light (a LightWithIdMonoBehaviour, or an item of
// LightWithIds when `item`). A registered light leaves its slot (ForceUnregister), is marked,
// takes the new lightsID and registers again: the game's UnregisterLight/RegisterLight, then
// List.Remove of the first copy in the old list (RegisterLight appends without looking, and
// the deferred unregister is cancelled by the registration). An unregistered light (a copy
// before its registration, or a switched-off one) only takes the type and the requested key.
static void relight(Walk& w, void* light, bool item, const ChromaEnvEntry& e, ApplyStats& s) {
    const Api& a = w.a; const Methods& m = w.m;
    void* klass = light ? a.object_get_class(light) : NULL;
    if (item && !(klass && field(a, klass, "_lightId", 0x10) && field(a, klass, "_isRegistered", 0x24) && field(a, klass, "_parentLightWithIds", 0x28))) {
        ++s.lights_refused; return;
    }
    const size_t id_at = item ? 0x10 : 0x20;
    const bool registered = at<uint8_t>(light, item ? 0x24 : 0x30) != 0;
    const int32_t old_id = at<int32_t>(light, id_at);
    const int32_t new_id = (e.ext & kEnvLightType) ? (int32_t)e.light_type + 1 : old_id;   // stock scenes: lightsID = type + 1
    void* manager = NULL;
    if (registered) {
        void* parent = item ? at<void*>(light, 0x28) : NULL;
        manager = item ? (parent ? at<void*>(parent, 0x20) : NULL) : at<void*>(light, 0x28);
    }
    if (!manager) {
        if (e.ext & kEnvLightType) at<int32_t>(light, id_at) = new_id;
        if ((e.ext & kEnvLightKey) && w.hooks) w.hooks->request(light, e.light_key);
        ++s.renumbered; return;
    }
    void* groups = at<void*>(manager, 0x28);
    if (!groups || old_id < 0 || (uintptr_t)old_id >= a.array_length(groups) || (uintptr_t)new_id >= a.array_length(groups)) { ++s.lights_refused; return; }
    if (w.hooks) { w.hooks->release(manager, light, old_id); w.hooks->mark(light); if (e.ext & kEnvLightKey) w.hooks->request(light, e.light_key); }
    void* args[1] = {light};
    w.call(m.unregister_with, manager, args, "LightWithIdManager.UnregisterLight");
    if (w.failed) return;
    at<int32_t>(light, id_at) = new_id;
    w.call(m.register_with, manager, args, "LightWithIdManager.RegisterLight");
    void* list = w.failed ? NULL : *(void**)((char*)groups + 0x20 + (size_t)old_id * 8);
    const void* remove = list ? a.class_get_method_from_name(a.object_get_class(list), "Remove", 1) : NULL;
    if (remove) w.call(remove, list, args, "List.Remove");
    if (!w.failed) ++s.relit;
}
// LightWithIds._lightWithIds: a List<LightWithId> or an array (IEnumerable in the game).
static bool items_of(Walk& w, void* holder, void**& items, uintptr_t& count) {
    void* value = at<void*>(holder, 0x28); items = NULL; count = 0;
    if (!value) return true;
    void* klass = w.a.object_get_class(value); const char* name = klass ? w.a.class_get_name(klass) : NULL;
    if (!name) return false;
    const size_t n = strlen(name);
    if (n > 2 && !strcmp(name + n - 2, "[]")) { count = w.a.array_length(value); items = (void**)((char*)value + 0x20); return true; }
    if (strcmp(name, "List`1")) return false;
    void* array = at<void*>(value, 0x10); const int32_t size = at<int32_t>(value, 0x18);
    if (!array || size < 0 || (uintptr_t)size > w.a.array_length(array)) return false;
    count = (uintptr_t)size; items = (void**)((char*)array + 0x20); return true;
}
// Chroma's order: every LightWithIds item of the subtree, then every LightWithIdMonoBehaviour.
static void apply_lights(Walk& w, void* object, const ChromaEnvEntry& e, ApplyStats& s) {
    const Api& a = w.a;
    if (!w.lights_ok) { ++s.lights_refused; return; }
    void* holders = w.components_of(object, w.lights_type, true);
    for (uintptr_t i = 0, n = holders ? a.array_length(holders) : 0; i < n && !w.failed; ++i) {
        void* holder = component_at(holders, i); void** items; uintptr_t count;
        if (!holder) continue;
        if (!items_of(w, holder, items, count)) { ++s.lights_refused; continue; }
        for (uintptr_t k = 0; k < count && !w.failed; ++k) if (items[k]) relight(w, items[k], true, e, s);
    }
    void* lights = w.failed ? NULL : w.components_of(object, w.light_type, true);
    for (uintptr_t i = 0, n = lights ? a.array_length(lights) : 0; i < n && !w.failed; ++i) {
        void* light = component_at(lights, i);
        if (light) relight(w, light, false, e, s);
    }
}
// -- 5b copies --
static void refuse_copy(Walk& w, ApplyStats& s, const char* id, const char* why) {
    ++s.refused;
    if (s.refusal_lines >= 8) return;   // the summary carries the count
    ++s.refusal_lines;
    char line[kEnvMaxPath + 160]; snprintf(line, sizeof(line), "[CHROMA ENV] duplicate refused (%s): %.*s", why, (int)chroma_env_id_length(id), id);
    w.log(line);
}
// Object.Destroy on a half-made copy, even after a managed call threw (the failure stays recorded).
static void discard(Walk& w, void* clone) {
    if (!clone || !w.m.destroy) return;
    const bool failed = w.failed; const char* what = w.what; w.failed = false;
    void* args[1] = {clone}; w.call(w.m.destroy, NULL, args, "Object.Destroy");
    w.failed = failed || w.failed; if (failed) w.what = what;
}
// RegisterLight() on a copy's light that is on; a switched-off one registers in OnEnable.
static void register_copy_light(Walk& w, void* light, ApplyStats& s) {
    const Methods& m = w.m;
    void* owner = w.call(m.game_object, light, NULL, "Component.get_gameObject");
    bool on = false; w.value(w.call(m.active_in_hierarchy, owner, NULL, "GameObject.get_activeInHierarchy"), on);
    if (on && !w.failed) { w.call(m.register_light, light, NULL, "LightWithIdMonoBehaviour.RegisterLight"); if (!w.failed) ++s.lights; }
}
// Copies one found object `e.duplicate` times next to itself (Chroma DuplicateInitializer for
// the lights subset), adds the copies' ids to w.lines and applies the entry to each copy.
static void duplicate_object(Walk& w, const ChromaEnvEntry& e, size_t line_index, ApplyStats& s) {
    const Api& a = w.a; const Methods& m = w.m;
    const ChromaEnvLines::Ref ref = w.lines.refs[line_index];   // by value: adding lines reallocates
    const char* id = w.lines.items[line_index];                 // the string itself never moves
    if (!m.clone || !m.components || !w.mono_type || !m.destroy) { refuse_copy(w, s, id, "Unity methods missing"); return; }
    void* parent = w.call(m.parent, ref.transform, NULL, "Transform.get_parent");
    if (w.failed) return;
    size_t parent_line = w.lines.count;
    for (size_t i = 0; parent && i < w.lines.count; ++i) if (w.lines.refs[i].transform == parent) { parent_line = i; break; }
    if (!parent || parent_line == w.lines.count) { refuse_copy(w, s, id, parent ? "parent outside the environment" : "scene root"); return; }
    // Every MonoBehaviour of the subtree must be safe to copy (checked before any Awake runs).
    void* originals = w.behaviours(ref.object, true);
    if (w.failed) return;
    const uintptr_t n = originals ? a.array_length(originals) : 0;
    bool lights = false;
    for (uintptr_t i = 0; i < n; ++i) {
        void* component = component_at(originals, i);
        ChromaCloneKind kind = component ? chroma_env_clone_kind(w.class_of(component)) : kCloneRefused;
        if (kind == kCloneRefused) { refuse_copy(w, s, id, component ? w.class_of(component) : "missing script"); return; }
        if (kind == kCloneLightWithId) lights = true;
    }
    if (lights && (!w.light_manager || !m.register_light || !m.active_in_hierarchy)) { refuse_copy(w, s, id, "light registration unavailable"); return; }
    static char path[kEnvMaxPath];
    const char* parent_id = w.lines.items[parent_line];
    const size_t parent_length = chroma_env_id_length(parent_id);
    for (uint8_t copy = 0; copy < e.duplicate && !w.failed; ++copy) {
        if (s.copies >= kEnvMaxClones) { refuse_copy(w, s, id, "512 copies per level"); return; }
        bool world = true; void* args[3] = {ref.object, parent, &world};
        void* clone = w.call(m.clone, NULL, args, "Object.Internal_CloneSingleWithParent");
        if (!clone) { if (!w.failed) refuse_copy(w, s, id, "clone failed"); return; }
        void* copies = w.behaviours(clone, true);
        if (w.failed || (copies ? a.array_length(copies) : 0) != n) {
            discard(w, clone);
            if (!w.failed) refuse_copy(w, s, id, "copy has other components");
            return;
        }
        // Injected light manager: il2cpp_field_set_value takes the object itself for a reference
        // field (0.8090 passed &manager, stored a stack address and crashed in RegisterLight).
        bool wired = true;
        for (uintptr_t i = 0; i < n && wired; ++i) {
            void* original = component_at(originals, i); void* light = component_at(copies, i);
            if (!light || chroma_env_clone_kind(w.class_of(light)) != kCloneLightWithId) continue;
            void* manager = NULL; a.field_get_value(original, w.light_manager, &manager);
            if (!manager) continue;   // the original has no manager either
            a.field_set_value(light, w.light_manager, manager);
            void* check = NULL; a.field_get_value(light, w.light_manager, &check);
            wired = check == manager;
        }
        if (!wired) {
            for (uintptr_t i = 0; i < n; ++i) {   // never leave a copy with a wrong manager
                void* light = component_at(copies, i);
                if (light && chroma_env_clone_kind(w.class_of(light)) == kCloneLightWithId) a.field_set_value(light, w.light_manager, NULL);
            }
            discard(w, clone); refuse_copy(w, s, id, "light manager not written"); return;
        }
        // Chroma DuplicateInitializer marks every light of the copy for the key table; the lights
        // register after the last entry (Chroma: in Start), so later entries may renumber them first.
        const size_t first_pending = w.pending_count;
        for (uintptr_t i = 0; i < n && !w.failed; ++i) {
            void* light = component_at(copies, i);
            if (!light || chroma_env_clone_kind(w.class_of(light)) != kCloneLightWithId) continue;
            void* manager = NULL; a.field_get_value(light, w.light_manager, &manager);
            if (!manager) continue;
            if (w.hooks) w.hooks->mark(light);
            if (!w.pending && !(w.pending = (void**)malloc(kEnvMaxPendingLights * sizeof(void*)))) { register_copy_light(w, light, s); continue; }
            if (w.pending_count < kEnvMaxPendingLights) w.pending[w.pending_count++] = light;
            else { ++s.pending_full; register_copy_light(w, light, s); }
        }
        // Id: parent id + ".[last child]<name>(Clone)"; the copy and its children join the list.
        void* clone_transform = w.call(m.transform, clone, NULL, "GameObject.get_transform");
        int32_t children = 0; w.value(w.call(m.child_count, parent, NULL, "Transform.get_childCount"), children);
        char name[160]; w.text(w.call(m.name, clone, NULL, "Object.get_name"), name, sizeof(name));
        if (w.failed || !clone_transform) { w.pending_count = first_pending; discard(w, clone); return; }   // a destroyed copy registers nothing
        memcpy(path, parent_id, parent_length); path[parent_length] = 0;
        const size_t length = chroma_env_push(path, kEnvMaxPath, parent_length, children - 1, name);
        if (length) w.walk(clone_transform, path, length, 0);
        if (w.failed) return;
        ++s.copies;
        ChromaEnvLines::Ref root = {clone_transform, clone, 0u};   // only lights are allowed: no ring/box flags
        apply_one(w, e, root, s);
    }
    ++s.copied;
}
} // namespace

bool chroma_env_prop_keys(const ChromaEnvHost& host, void* const* lights, uint16_t count, int32_t* keys) {
    if (!host.api || !host.classes || !host.classes->domain_get || !host.log || !lights || !keys) return false;
    Walk w(*host.api, *host.classes, host.log); const Api& a = w.a;
    void* component = palette_class(a, w.c, "UnityEngine", "Component");
    void* tr_class = palette_class(a, w.c, "UnityEngine", "Transform");
    void* manager_class = palette_class(a, w.c, "", "TrackLaneRingsManager");
    const void* get_transform = w.method(component, "get_transform", 0);
    const void* get_position = w.method(tr_class, "get_position", 0);
    const void* get_parent = w.method(tr_class, "get_parent", 0);
    w.m.find_all = w.method(palette_class(a, w.c, "UnityEngine", "Resources"), "FindObjectsOfTypeAll", 1);
    if (!w.failed && (!manager_class || !field(a, manager_class, "_rings", 0x40))) { w.failed = true; w.what = "TrackLaneRingsManager._rings"; }
    // Ring transforms and their index in the first manager listing them (Chroma: managers.FirstOrDefault).
    static const size_t kRings = 1024;
    static void* ring_transform[kRings]; static int32_t ring_index[kRings]; size_t rings = 0;
    void* managers = w.failed ? NULL : w.find_all(manager_class);
    const uintptr_t manager_count = managers ? a.array_length(managers) : 0;
    for (uintptr_t k = 0; k < manager_count && !w.failed; ++k) {
        void* manager = component_at(managers, k);
        void* list = manager ? *(void**)((char*)manager + 0x40) : NULL;   // TrackLaneRing[]
        const uintptr_t n = list ? a.array_length(list) : 0;
        for (uintptr_t i = 0; i < n && i < 0x7fffffff && rings < kRings && !w.failed; ++i) {
            void* ring = component_at(list, i);
            void* transform = ring ? w.call(get_transform, ring, NULL, "Component.get_transform") : NULL;
            bool seen = false;
            for (size_t r = 0; r < rings && !seen; ++r) seen = ring_transform[r] == transform;
            if (transform && !seen) { ring_transform[rings] = transform; ring_index[rings] = (int32_t)i; ++rings; }
        }
    }
    // Lights: a Component (its class resolves Component.get_transform) keys by its ring or its rounded world z.
    void* component_classes[8]; bool is_component[8]; size_t classes = 0;
    for (uint16_t k = 0; k < count && !w.failed; ++k) {
        keys[k] = kPropNone;
        void* light = lights[k]; void* klass = light ? a.object_get_class(light) : NULL;
        if (!klass) continue;
        size_t c = 0; while (c < classes && component_classes[c] != klass) ++c;
        const bool known = c < classes;
        const bool ok = known ? is_component[c] : a.class_get_method_from_name(klass, "get_transform", 0) == get_transform;
        if (!known && classes < 8) { component_classes[classes] = klass; is_component[classes++] = ok; }
        if (!ok) continue;
        void* transform = w.call(get_transform, light, NULL, "Component.get_transform");
        float position[3] = {0, 0, 0};
        if (!transform || !w.value(w.call(get_position, transform, NULL, "Transform.get_position"), position)) break;
        int32_t ring = -1;
        for (void* t = transform; t && ring < 0 && !w.failed; t = w.call(get_parent, t, NULL, "Transform.get_parent"))
            for (size_t r = 0; r < rings; ++r) if (ring_transform[r] == t) { ring = ring_index[r]; break; }
        keys[k] = chroma_prop_key(position[2], ring);
    }
    if (w.failed) {
        char line[224]; snprintf(line, sizeof(line), "[CHROMA ENV] propID groups unavailable: %s; events with _propID colour whole groups", w.what);
        host.log(line); return false;
    }
    return true;
}
// -- C2 geometry (Chroma GeometryFactory, MaterialsManager) --
// 2.04 RVAs of the overloads class_get_method_from_name cannot tell apart by argument count.
static const uintptr_t kMaterialCtorShader = 0x2E1AB80, kMaterialSetFloatName = 0x2E20670;
static ChromaMaterialCache g_materials;   // Standard materials kept across levels (GC handles); see chroma_material_find
static uint32_t g_material_level = 0;     // stamps the levels that build geometry
struct GeometryKit {
    void *shader, *material_class, *string_class, *renderer_type, *collider_type, *metallic, *keywords;
    const void *ctor, *set_keywords, *instancing, *gi, *color, *set_float, *create, *set_name, *set_layer, *shadows, *receive,
               *shared, *move;
    int32_t scene; bool ok; const char* why;
};
static bool overload(const Api& a, const void* info, uintptr_t base, uintptr_t rva) { return info && base && *(void* const*)info == (void*)(base + rva); }
// Custom/SimpleLit among the loaded shaders (Resources.FindObjectsOfTypeAll(Shader), by Object.get_name). Not
// found: up to 6 names containing "SimpleLit" (or the first 6 shaders) go to the log.
static void* loaded_shader(Walk& w) {
    const Api& a = w.a;
    void* all = w.find_all(palette_class(a, w.c, "UnityEngine", "Shader"));
    if (!all || w.failed) return NULL;
    const uintptr_t n = a.array_length(all);
    char names[400], first[400]; names[0] = first[0] = 0; int similar = 0, any = 0;
    for (uintptr_t i = 0; i < n && !w.failed; ++i) {
        void* shader = component_at(all, i); char name[96];
        if (!shader || !w.text(w.call(w.m.name, shader, NULL, "Object.get_name"), name, sizeof(name))) continue;
        if (!strcmp(name, kChromaStandardShader)) return shader;
        if (similar < 6 && strstr(name, "SimpleLit")) { chroma_env_list_add(names, sizeof(names), name); ++similar; }
        if (any < 6) { chroma_env_list_add(first, sizeof(first), name); ++any; }
    }
    if (!names[0]) memcpy(names, first, sizeof(names));
    char line[520]; snprintf(line, sizeof(line), "[CHROMA GEOMETRY] %lu shaders loaded, none named %s; similar: %s", (unsigned long)n, kChromaStandardShader, names[0] ? names : "-");
    w.log(line);
    return NULL;
}
static void geometry_kit(Walk& w, const ChromaEnvHost& host, GeometryKit& k) {
    const Api& a = w.a; const PaletteApis& c = w.c;
    memset(&k, 0, sizeof(k)); k.why = "Unity methods missing";
    void* shader_class = palette_class(a, c, "UnityEngine", "Shader"); k.material_class = palette_class(a, c, "UnityEngine", "Material");
    void* go_class = palette_class(a, c, "UnityEngine", "GameObject"); void* object_class = palette_class(a, c, "UnityEngine", "Object");
    void* renderer_class = palette_class(a, c, "UnityEngine", "Renderer"); void* collider_class = palette_class(a, c, "UnityEngine", "Collider");
    void* scenes = palette_class(a, c, "UnityEngine.SceneManagement", "SceneManager");
    const void* find = shader_class ? a.class_get_method_from_name(shader_class, "Find", 1) : NULL;
    #define ORB_M(klass, name, n) (klass ? a.class_get_method_from_name(klass, name, n) : NULL)
    k.ctor = ORB_M(k.material_class, ".ctor", 1); k.set_keywords = ORB_M(k.material_class, "set_shaderKeywords", 1);
    k.instancing = ORB_M(k.material_class, "set_enableInstancing", 1); k.gi = ORB_M(k.material_class, "set_globalIlluminationFlags", 1);
    k.color = ORB_M(k.material_class, "set_color", 1); k.set_float = ORB_M(k.material_class, "SetFloat", 2);
    k.create = ORB_M(go_class, "CreatePrimitive", 1); k.set_name = ORB_M(object_class, "set_name", 1); k.set_layer = ORB_M(go_class, "set_layer", 1);
    k.shadows = ORB_M(renderer_class, "set_shadowCastingMode", 1); k.receive = ORB_M(renderer_class, "set_receiveShadows", 1);
    k.shared = ORB_M(renderer_class, "set_sharedMaterial", 1); k.move = ORB_M(scenes, "MoveGameObjectToScene", 2);
    #undef ORB_M
    if (!find || !k.ctor || !k.set_keywords || !k.instancing || !k.gi || !k.color || !k.set_float || !k.create || !k.set_name || !k.set_layer ||
        !k.shadows || !k.receive || !k.shared || !k.move || !w.m.destroy || !w.m.components) return;
    if (!overload(a, k.ctor, host.base, kMaterialCtorShader) || !overload(a, k.set_float, host.base, kMaterialSetFloatName)) {
        k.why = "Material overloads differ from 2.04"; return;
    }
    k.renderer_type = w.type_of(renderer_class); k.collider_type = w.type_of(collider_class);
    void* name = a.string_new(kChromaStandardShader); void* args[1] = {name};
    k.shader = name ? w.call(find, NULL, args, "Shader.Find") : NULL;
    w.failed = false;
    if (!k.shader) k.shader = loaded_shader(w);   // HW 0.8101: Shader.Find misses shaders that came from a bundle
    if (w.failed || !k.shader) { k.why = w.failed ? w.what : "shader Custom/SimpleLit not loaded"; w.failed = false; return; }
    k.metallic = a.string_new("_Metallic"); k.string_class = name ? a.object_get_class(name) : NULL;
    k.keywords = k.string_class ? a.array_new(k.string_class, kChromaStandardKeywordCount) : NULL;
    for (int i = 0; k.keywords && i < kChromaStandardKeywordCount; ++i) {
        void* text = a.string_new(kChromaStandardKeywords[i]);
        if (!text) { k.keywords = NULL; break; }
        a.gc_wbarrier_set_field(k.keywords, (void**)((char*)k.keywords + 0x20 + (size_t)i * 8), text);
    }
    if (!k.renderer_type || !k.collider_type || !k.metallic || !k.keywords) { k.why = "type objects or strings unavailable"; return; }
    k.ok = true; k.why = "";
}
// Chroma MaterialsManager for Standard: Custom/SimpleLit, instancing, GI RealtimeEmissive, colour, _Metallic 0, keywords.
static void* geometry_material(Walk& w, GeometryKit& k, const ChromaMaterial& m) {
    const Api& a = w.a;
    const float none[4] = {0, 0, 0, 0};
    ChromaMaterialCache::Item* evicted = NULL;
    ChromaMaterialCache::Item* item = chroma_material_find(g_materials, m.has_color ? m.rgba : none, g_material_level, evicted);
    if (!item) return NULL;
    if (evicted && evicted->material) {   // an earlier level's colour: its objects are gone with their scene
        void* args[1] = {evicted->material};
        w.call(w.m.destroy, NULL, args, "Object.Destroy");
        w.failed = false;   // a leaked material is not fatal
        a.gchandle_free(evicted->handle); evicted->handle = 0; evicted->material = NULL;
    }
    if (item->material && at<uintptr_t>(item->material, 0x10)) return item->material;   // alive (m_CachedPtr)
    if (item->handle) { a.gchandle_free(item->handle); item->handle = 0; item->material = NULL; }
    void* material = a.object_new(k.material_class);
    if (!material) return NULL;
    void* args[2] = {k.shader, NULL};
    w.call(k.ctor, material, args, "Material..ctor(Shader)");
    bool on = true; int32_t gi = kChromaStandardGiFlags; float metallic = 0.0f; float color[4]; memcpy(color, item->rgba, sizeof(color));
    args[0] = k.keywords; w.call(k.set_keywords, material, args, "Material.set_shaderKeywords");
    args[0] = &on; w.call(k.instancing, material, args, "Material.set_enableInstancing");
    args[0] = &gi; w.call(k.gi, material, args, "Material.set_globalIlluminationFlags");
    args[0] = color; w.call(k.color, material, args, "Material.set_color");
    args[0] = k.metallic; args[1] = &metallic; w.call(k.set_float, material, args, "Material.SetFloat");
    if (w.failed) return NULL;
    item->handle = a.gchandle_new(material, true);
    if (!item->handle) return NULL;
    item->material = material;
    return material;
}
static void* first_component(Walk& w, void* game_object, void* type) {
    void* list = w.components_of(game_object, type, false);
    return list && !w.failed && w.a.array_length(list) ? component_at(list, 0) : NULL;
}
// One primitive: created, named, layered, rendered with its material, moved into the map's environment scene
// (it dies with it), then placed like a found object (transform, active, tracks).
static bool create_geometry(Walk& w, const GeometryKit& k, const ChromaEnvEntry& e, void* material, ApplyStats& s, unsigned* types) {
    const Api& a = w.a;
    int32_t type = e.geometry_type; void* args[2] = {&type, NULL};
    void* go = w.call(k.create, NULL, args, "GameObject.CreatePrimitive");
    if (!go || w.failed) return false;
    // First into the map's environment scene: whatever fails next, the object goes with the level.
    int32_t scene = k.scene; args[0] = go; args[1] = &scene;
    w.call(k.move, NULL, args, "SceneManager.MoveGameObjectToScene");
    if (w.failed) {   // stays in the active scene: remove it, keep the reason for the log
        const char* what = w.what; w.failed = false;
        args[0] = go; w.call(w.m.destroy, NULL, args, "Object.Destroy");
        w.failed = true; w.what = what; return false;
    }
    args[0] = a.string_new(kChromaGeometryNames[e.geometry_type]); w.call(k.set_name, go, args, "Object.set_name");
    int32_t layer = 14; args[0] = &layer; w.call(k.set_layer, go, args, "GameObject.set_layer");
    void* renderer = first_component(w, go, k.renderer_type);
    if (renderer && !w.failed) {
        int32_t off = 0; bool receive = false;
        args[0] = &off; w.call(k.shadows, renderer, args, "Renderer.set_shadowCastingMode");
        args[0] = &receive; w.call(k.receive, renderer, args, "Renderer.set_receiveShadows");
        args[0] = material; w.call(k.shared, renderer, args, "Renderer.set_sharedMaterial");
    }
    if (!e.collision && !w.failed) {
        void* collider = first_component(w, go, k.collider_type);
        if (collider && !w.failed) { args[0] = collider; w.call(w.m.destroy, NULL, args, "Object.Destroy"); }
    }
    void* transform = w.failed ? NULL : w.call(w.m.transform, go, NULL, "GameObject.get_transform");
    if (!transform || w.failed) return false;
    ChromaEnvLines::Ref ref = {transform, go, 0};
    ++types[e.geometry_type];
    return apply_one(w, e, ref, s);
}
void chroma_env_fog_release(ChromaFogTarget& t) {
    // _transition stays: the next scene's BloomFogEnvironment.OnEnable sets it to 0 AND updates the shader only
    // when it is not 0 already (2.04 disassembly); writing 0 here would leave this level's fog in the shader.
    if (t.so && t.params && at<void*>(t.so, 0x30) == t.params) at<void*>(t.so, 0x30) = at<void*>(t.so, 0x28);   // _transitionFogParams
}
bool chroma_env_fog(const ChromaEnvHost& host, ChromaFogTarget& t) {
    if (!lookup_ready(host)) return false;
    const Api& a = *host.api; const PaletteApis& c = *host.classes;
    Walk w(a, c, host.log);
    void* resources = palette_class(a, c, "UnityEngine", "Resources"); void* object_class = palette_class(a, c, "UnityEngine", "Object");
    void* so_class = palette_class(a, c, "", "BloomFogSO"); void* params_class = palette_class(a, c, "", "BloomFogEnvironmentParams");
    w.m.find_all = w.method(resources, "FindObjectsOfTypeAll", 1);
    w.m.clone_single = w.method(object_class, "Internal_CloneSingle", 1);
    w.m.destroy = w.method(object_class, "Destroy", 1);
    if (!t.update && so_class) {
        void* code = NULL; const void* info = NULL;
        if (compiled(a, so_class, "UpdateShaderParams", code, info, 0)) { t.update = code; t.update_mi = info; }
    }
    const bool layout = so_class && params_class && field(a, so_class, "_transition", 0x1C) && field(a, so_class, "_defaultFogParams", 0x28) &&
        field(a, so_class, "_transitionFogParams", 0x30) && field(a, params_class, "attenuation", 0x18) && field(a, params_class, "offset", 0x1C) &&
        field(a, params_class, "heightFogStartY", 0x20) && field(a, params_class, "heightFogHeight", 0x24) &&
        field(a, object_class, "m_CachedPtr", 0x10);
    if (w.failed || !layout || !t.update) {
        host.log(w.failed ? "[CHROMA FOG] off: Unity methods missing" : "[CHROMA FOG] off: BloomFogSO / BloomFogEnvironmentParams layout differs");
        return false;
    }
    if (t.params) {   // the previous level's copy: the game's OnEnable no longer shows it; destroy it now (main thread)
        chroma_env_fog_release(t);
        void* old = t.params; t.params = NULL;
        void* args[1] = {old};
        w.call(w.m.destroy, NULL, args, "Object.Destroy");
        a.gchandle_free(t.handle); t.handle = 0;
        if (w.failed) w.failed = false;   // a leaked copy is not fatal
    }
    void* all = w.find_all(so_class);
    const uintptr_t n = all && !w.failed ? a.array_length(all) : 0;
    void* so = NULL;
    for (uintptr_t i = 0; i < n && !so; ++i) { void* item = component_at(all, i); if (item && at<void*>(item, 0x28)) so = item; }
    if (!so) { host.log(w.failed ? "[CHROMA FOG] off: Resources.FindObjectsOfTypeAll threw" : "[CHROMA FOG] off: no BloomFogSO with default params"); return false; }
    void* args[1] = {at<void*>(so, 0x28)};
    void* copy = w.call(w.m.clone_single, NULL, args, "Object.Internal_CloneSingle");
    if (!copy || w.failed) { host.log("[CHROMA FOG] off: copying the default fog params failed"); return false; }
    t.handle = a.gchandle_new(copy, true);
    if (!t.handle) { host.log("[CHROMA FOG] off: no GC handle for the fog params"); return false; }
    t.so = so; t.params = copy;
    at<void*>(so, 0x30) = copy;   // as the game's own OnEnable stores it (plain store)
    char line[160]; snprintf(line, sizeof(line), "[CHROMA FOG] armed: own params on BloomFogSO (%lu found)", (unsigned long)n);
    host.log(line);
    return true;
}
bool chroma_env_apply(const ChromaEnvHost& host, const ChromaChart& chart, bool left_handed) {
    if (!lookup_ready(host)) return false;
    Walk w(*host.api, *host.classes, host.log); Collected got;
    if (!collect(w, got, true)) return false;
    ApplyStats s; memset(&s, 0, sizeof(s)); s.mirror = left_handed;
    w.hooks = host.lights;
    w.offsets = arm_offsets(w, host.offsets) ? host.offsets : NULL;
    if (host.anim) {
        memset(host.anim, 0, sizeof(*host.anim));
        w.anim = w.offsets && w.offsets->anim_calls ? host.anim : NULL;
        if (!w.anim) host.log("[CHROMA ANIM] Transform methods or ring/box hooks unavailable; environment tracks do not animate");
    }
    if (host.offsets && !w.offsets) host.log("[CHROMA ENV] ring/box classes or Transform setters differ; ring and box parts stay where the game puts them");
    char line[kEnvMaxPath + 160];
    // GradientBackground: off for every Chroma level (Chroma EnvironmentEnhancementManager.DelayedStart).
    if (!g_background_regex.size) chroma_regex_compile(kEnvGradientBackground, strlen(kEnvGradientBackground), g_background_regex);
    for (size_t i = 0; g_background_regex.size && i < w.lines.count && !w.failed; ++i) {
        const char* id = w.lines.items[i]; size_t len = chroma_env_id_length(id);
        if (id[0] == '#' || !w.lines.refs[i].object || !chroma_regex_search(g_background_regex, id, len)) continue;
        bool off = false; void* args[1] = {&off};
        w.call(w.m.set_active, w.lines.refs[i].object, args, "GameObject.SetActive"); ++s.background;
    }
    // The map's own environment only (Chroma's EnvironmentOverrideChecker).
    bool loaded = false;
    if (chart.env_count) {
        const char* p = got.scenes; size_t n = strlen(chart.env_name);
        while (*p && !loaded) { const char* q = strchr(p, '+'); size_t k = q ? (size_t)(q - p) : strlen(p); loaded = k == n && !memcmp(p, chart.env_name, n); p += k + (q ? 1 : 0); }
        if (!loaded) {
            snprintf(line, sizeof(line), "[CHROMA ENV] map environment %s is not loaded (%s; player override?): %u entries not applied",
                     chart.env_name, got.scenes, chart.env_count);
            host.log(line);
        }
    }
    // C2: geometry entries create primitives, in entry order (later entries do not find them: the lines are not grown).
    uint32_t geometry_total = 0, geometry_made = 0; unsigned types[kChromaGeometryTypes] = {0, 0, 0, 0, 0, 0};
    for (uint32_t k = 0; k < chart.env_count; ++k) if (chart.env[k].method == kEnvMethodGeometry) ++geometry_total;
    GeometryKit kit; memset(&kit, 0, sizeof(kit)); void* mats[kChromaMaxMaterials]; memset(mats, 0, sizeof(mats));
    const uint64_t geometry_start = sceKernelGetProcessTime(); bool geometry_on = false; unsigned mats_ok = 0;
    if (loaded && geometry_total) {
        ++g_material_level;
        geometry_kit(w, host, kit);
        for (size_t i = 0; kit.ok && i < w.lines.count && !kit.scene && !w.failed; ++i) {   // the map's environment scene
            void* go = w.lines.refs[i].object; int32_t handle = 0; char scene[64];
            if (!go || !w.value(w.call(w.m.scene, go, NULL, "GameObject.get_scene"), handle) || !handle) continue;
            void* args[1] = {&handle};
            if (w.text(w.call(w.m.scene_name, NULL, args, "Scene.GetNameInternal"), scene, sizeof(scene)) && !strcmp(scene, chart.env_name)) kit.scene = handle;
        }
        for (uint8_t i = 0; kit.ok && i < chart.material_count && !w.failed; ++i) { mats[i] = geometry_material(w, kit, chart.materials[i]); if (mats[i]) ++mats_ok; }
        geometry_on = kit.ok && !w.failed && kit.scene && mats_ok == chart.material_count;
        if (!geometry_on) {
            snprintf(line, sizeof(line), "[CHROMA GEOMETRY] off: %s; %u objects not created", !kit.ok ? kit.why : w.failed ? w.what : !kit.scene
                     ? "environment scene handle not found" : "material not built", geometry_total);
            host.log(line); w.failed = false;
        }
    }
    for (uint32_t k = 0; loaded && k < chart.env_count && !w.failed; ++k) {
        const ChromaEnvEntry& e = chart.env[k];
        if (e.method == kEnvMethodGeometry) {
            if (!geometry_on) continue;
            if (create_geometry(w, kit, e, mats[e.material], s, types)) { ++geometry_made; continue; }
            snprintf(line, sizeof(line), "[CHROMA GEOMETRY] %s threw; the remaining objects are not created", w.what);   // once: no retries
            host.log(line); w.failed = false; geometry_on = false;
            continue;
        }
        const char* pattern = chart.env_ids + e.id_at;
        if (e.method == kEnvRegex && !chroma_regex_compile(pattern, e.id_len, g_entry_regex)) { ++s.not_found; continue; }   // decoder checked it
        ++s.entries; unsigned hits = 0;
        const size_t lines = w.lines.count;   // copies made by this entry are not its own targets (Chroma looks up first)
        if (e.fields & kEnvDuplicate) {
            unsigned found = 0;
            for (size_t i = 0; i < lines; ++i) {
                const char* id = w.lines.items[i];
                if (id[0] != '#' && chroma_env_match(e.method, pattern, e.id_len, &g_entry_regex, id, chroma_env_id_length(id))) ++found;
            }
            if (found > kEnvMaxDuplicateFound) {
                snprintf(line, sizeof(line), "[CHROMA ENV] duplicate refused: %u objects found (Chroma stops above %u): %.*s", found, kEnvMaxDuplicateFound,
                         (int)e.id_len, pattern);
                host.log(line); ++s.refused; continue;
            }
        }
        for (size_t i = 0; i < lines && !w.failed; ++i) {
            const char* id = w.lines.items[i];
            if (id[0] == '#' || !chroma_env_match(e.method, pattern, e.id_len, &g_entry_regex, id, chroma_env_id_length(id))) continue;
            ++hits;
            if (e.fields & kEnvDuplicate) duplicate_object(w, e, i, s);
            else apply_one(w, e, w.lines.refs[i], s);
        }
        s.objects += hits;
        if (hits) ++s.applied; else ++s.not_found;
    }
    // Copy lights register after every entry (Chroma: in their Start); if a call threw,
    // their own Start still registers them (the manager is written).
    for (size_t i = 0; i < w.pending_count && !w.failed; ++i) register_copy_light(w, w.pending[i], s);
    if (w.failed) {
        snprintf(line, sizeof(line), "[CHROMA ENV] %s threw after %u entries; the rest of the environment unchanged", w.what, s.entries);
        host.log(line); return false;
    }
    snprintf(line, sizeof(line), "[CHROMA ENV] %s: %u of %u entries applied to %u objects (active %u, scale %u, position %u, rotation %u%s); "
             "found nothing %u; ring/box parts skipped %u; rings placed %u, boxes placed %u (table full %u); GradientBackground off %u; "
             "duplicated %u copies of %u objects (lights registered %u, at once %u), duplicate refused %u; TubeBloom %u, BloomFog %u, components refused %u; "
             "lights renumbered %u (registered again %u), light changes refused %u; bound to tracks %u",
             got.scenes, s.applied, chart.env_count, s.objects, s.active, s.scale, s.position, s.rotation, s.mirror ? ", left-handed mirror" : "",
             s.not_found, s.skipped, s.rings, s.boxes, s.parts_full, s.background, s.copies, s.copied, s.lights, s.pending_full, s.refused, s.tubes, s.fogs,
             s.components_refused, s.relit + s.renumbered, s.relit, s.lights_refused, s.bound);
    host.log(line);
    if (geometry_total) {
        const uint64_t ms = (sceKernelGetProcessTime() - geometry_start) / 1000;
        snprintf(line, sizeof(line), "[CHROMA GEOMETRY] created %u of %u (sphere %u, capsule %u, cylinder %u, cube %u, plane %u, quad %u), "
                 "material %s (%u, cache %d), %lu ms", geometry_made, geometry_total, types[0], types[1], types[2], types[3], types[4], types[5],
                 kit.ok && mats_ok == chart.material_count ? "ok" : "failed", mats_ok, g_materials.count, (unsigned long)ms);
        host.log(line);
    }
    return true;
}
} // namespace BsdAdditive

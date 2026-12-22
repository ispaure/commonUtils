// JNI glue between the Android frontends (android/Ports/src/main/kotlin) and
// the platform-neutral C core (ports/). Built with the core into
// libcu_ports.so by jni/cu_ports.cmake; the Kotlin classes load it through
// CorePorts.load(). Everything here converts arguments and calls the core:
// no behaviour of its own.
#include <jni.h>
#include <stdlib.h>
#include <string.h>

#include "CUDiagnostics.h"
#include "CUDisplayFit.h"
#include "CUMenuNav.h"

#define CU_JNI(cls, name) Java_io_github_ispaure_commonutils_ports_##cls##_##name

// ---------------------------------------------------------------------------
// Menu navigation (input.MenuNavigation)

typedef struct {
    cu_menu_nav_config config;
    cu_menu_nav_state state;
} cu_jni_menu_nav;

JNIEXPORT jlong JNICALL CU_JNI(input_MenuNavigation, nativeCreate)(JNIEnv *env, jclass cls, jfloat threshold,
                                                                  jdouble repeat_delay, jdouble repeat_interval,
                                                                  jint repeat_mask, jint event_mask) {
    (void)env;
    (void)cls;
    cu_jni_menu_nav *nav = calloc(1, sizeof(*nav));
    if (!nav) return 0;
    cu_menu_nav_config_default(&nav->config);
    nav->config.stick_threshold = threshold;
    nav->config.repeat_delay = repeat_delay;
    nav->config.repeat_interval = repeat_interval;
    nav->config.repeat_mask = (uint32_t)repeat_mask;
    nav->config.event_mask = (uint32_t)event_mask;
    cu_menu_nav_reset(&nav->state);
    return (jlong)(intptr_t)nav;
}

JNIEXPORT void JNICALL CU_JNI(input_MenuNavigation, nativeDestroy)(JNIEnv *env, jclass cls, jlong handle) {
    (void)env;
    (void)cls;
    free((void *)(intptr_t)handle);
}

JNIEXPORT void JNICALL CU_JNI(input_MenuNavigation, nativeReset)(JNIEnv *env, jclass cls, jlong handle) {
    (void)env;
    (void)cls;
    cu_jni_menu_nav *nav = (cu_jni_menu_nav *)(intptr_t)handle;
    if (nav) cu_menu_nav_reset(&nav->state);
}

// Returns the events of one frame; bit 31 is set when the device changed.
JNIEXPORT jint JNICALL CU_JNI(input_MenuNavigation, nativeStep)(JNIEnv *env, jclass cls, jlong handle, jlong device,
                                                               jint buttons, jfloat stick_x, jfloat stick_y,
                                                               jdouble now) {
    (void)env;
    (void)cls;
    cu_jni_menu_nav *nav = (cu_jni_menu_nav *)(intptr_t)handle;
    if (!nav) return 0;
    const uint32_t held = cu_menu_nav_held(&nav->config, (uint32_t)buttons, stick_x, stick_y);
    bool changed = false;
    const uint32_t events = cu_menu_nav_step(&nav->state, &nav->config, (uintptr_t)device, held, now, &changed);
    return (jint)(events | (changed ? 0x80000000u : 0u));
}

JNIEXPORT jint JNICALL CU_JNI(input_MenuNavigation, nativeFirst)(JNIEnv *env, jclass cls, jint pressed) {
    (void)env;
    (void)cls;
    return (jint)cu_menu_nav_first((uint32_t)pressed);
}

// ---------------------------------------------------------------------------
// Display fit (display.ExternalDisplay)

JNIEXPORT jdoubleArray JNICALL CU_JNI(display_DisplayFit, nativePictureFrame)(JNIEnv *env, jclass cls, jint width,
                                                                              jint height, jint output_width,
                                                                              jint output_height, jdouble slot_aspect,
                                                                              jint crop_width, jint crop_height) {
    (void)cls;
    const CUExternalPicture p = CUExternalPictureFrame((unsigned)width, (unsigned)height, (unsigned)output_width,
                                                       (unsigned)output_height, slot_aspect, (unsigned)crop_width,
                                                       (unsigned)crop_height);
    const jdouble values[5] = {p.x, p.y, p.width, p.height, p.inset};
    jdoubleArray result = (*env)->NewDoubleArray(env, 5);
    if (result) (*env)->SetDoubleArrayRegion(env, result, 0, 5, values);
    return result;
}

// ---------------------------------------------------------------------------
// Diagnostics (diagnostics.Diagnostics)

static char *cu_jni_copy(JNIEnv *env, jstring text) {
    if (!text) return NULL;
    const char *utf = (*env)->GetStringUTFChars(env, text, NULL);
    if (!utf) return NULL;
    char *copy = strdup(utf);
    (*env)->ReleaseStringUTFChars(env, text, utf);
    return copy;
}

// `literals` holds pairs: text, replacement. Returns the previous session's
// CUDiagPrevious value, or -1 when the journal could not start.
JNIEXPORT jint JNICALL CU_JNI(diagnostics_Diagnostics, nativeStart)(JNIEnv *env, jclass cls, jstring directory,
                                                                   jint format, jlong segment_limit,
                                                                   jstring segment_header, jstring lock_name,
                                                                   jobjectArray literals) {
    (void)cls;
    CUDiagConfig config;
    memset(&config, 0, sizeof(config));
    char *dir = cu_jni_copy(env, directory);
    char *header = cu_jni_copy(env, segment_header);
    char *lock = cu_jni_copy(env, lock_name);
    const jsize literal_values = literals ? (*env)->GetArrayLength(env, literals) : 0;
    const size_t rule_count = (size_t)literal_values / 2;
    CUDiagLiteralRule *rules = rule_count ? calloc(rule_count, sizeof(*rules)) : NULL;
    for (size_t i = 0; rules && i < rule_count; ++i) {
        jstring text = (jstring)(*env)->GetObjectArrayElement(env, literals, (jsize)(2 * i));
        jstring replacement = (jstring)(*env)->GetObjectArrayElement(env, literals, (jsize)(2 * i + 1));
        rules[i].literal = cu_jni_copy(env, text);
        rules[i].replacement = cu_jni_copy(env, replacement);
        (*env)->DeleteLocalRef(env, text);
        (*env)->DeleteLocalRef(env, replacement);
    }
    CUDiagRedaction redaction;
    CUDiagRedactionInitDefaults(&redaction);
    redaction.literals = rules;
    redaction.literal_count = rules ? rule_count : 0;
    config.directory = dir;
    config.lock_name = lock;
    config.format = format == CU_DIAG_FORMAT_TEXT ? CU_DIAG_FORMAT_TEXT : CU_DIAG_FORMAT_JSONL;
    config.segment_limit = segment_limit > 0 ? (size_t)segment_limit : 0;
    config.segment_header = header;
    config.redaction = &redaction;
    CUDiagPrevious previous = CU_DIAG_PREVIOUS_NONE;
    const bool started = dir && CUDiagStart(&config, &previous);   // copies every string it keeps
    for (size_t i = 0; rules && i < rule_count; ++i) {
        free((void *)rules[i].literal);
        free((void *)rules[i].replacement);
    }
    free(rules);
    free(dir);
    free(header);
    free(lock);
    return started ? (jint)previous : -1;
}

JNIEXPORT void JNICALL CU_JNI(diagnostics_Diagnostics, nativeStop)(JNIEnv *env, jclass cls) {
    (void)env;
    (void)cls;
    CUDiagStop();
}

JNIEXPORT void JNICALL CU_JNI(diagnostics_Diagnostics, nativeRecord)(JNIEnv *env, jclass cls, jstring message) {
    (void)cls;
    char *text = cu_jni_copy(env, message);
    if (text) CUDiagRecord("%s", text);
    free(text);
}

JNIEXPORT void JNICALL CU_JNI(diagnostics_Diagnostics, nativeRecordEvent)(JNIEnv *env, jclass cls, jstring event,
                                                                         jlongArray values, jstring message) {
    (void)cls;
    char *name = cu_jni_copy(env, event);
    if (!name) return;
    if (message) {
        char *text = cu_jni_copy(env, message);
        if (text) CUDiagRecordEventMessage(name, "%s", text);
        free(text);
    } else {
        const jsize count = values ? (*env)->GetArrayLength(env, values) : 0;
        jlong *items = count ? (*env)->GetLongArrayElements(env, values, NULL) : NULL;
        int64_t context[16];
        const size_t n = count > 16 ? 16 : (size_t)count;
        for (size_t i = 0; i < n; ++i) context[i] = items[i];
        if (items) (*env)->ReleaseLongArrayElements(env, values, items, JNI_ABORT);
        CUDiagRecordEvent(name, n ? context : NULL, n);
    }
    free(name);
}

JNIEXPORT void JNICALL CU_JNI(diagnostics_Diagnostics, nativeMarkLifecycle)(JNIEnv *env, jclass cls, jint state) {
    (void)env;
    (void)cls;
    if (state >= CU_DIAG_LIFECYCLE_ACTIVE && state <= CU_DIAG_LIFECYCLE_CLEAN_EXIT)
        CUDiagMarkLifecycle((CUDiagLifecycle)state);
}

JNIEXPORT jstring JNICALL CU_JNI(diagnostics_Diagnostics, nativeCopySessions)(JNIEnv *env, jclass cls,
                                                                             jlong segment_limit,
                                                                             jstring previous_title,
                                                                             jstring current_title) {
    (void)cls;
    char *previous = cu_jni_copy(env, previous_title);
    char *current = cu_jni_copy(env, current_title);
    size_t length = 0;
    char *text = CUDiagCopySessions(segment_limit > 0 ? (size_t)segment_limit : 0, previous, current, &length);
    free(previous);
    free(current);
    if (!text) return NULL;
    jstring result = (*env)->NewStringUTF(env, text);
    free(text);
    return result;
}

JNIEXPORT jstring JNICALL CU_JNI(diagnostics_Diagnostics, nativePreviousName)(JNIEnv *env, jclass cls, jint previous) {
    (void)cls;
    return (*env)->NewStringUTF(env, CUDiagPreviousName((CUDiagPrevious)previous));
}

JNIEXPORT jstring JNICALL CU_JNI(diagnostics_Diagnostics, nativePreviousDescription)(JNIEnv *env, jclass cls,
                                                                                    jint previous) {
    (void)cls;
    return (*env)->NewStringUTF(env, CUDiagPreviousDescription((CUDiagPrevious)previous));
}

JNIEXPORT jint JNICALL CU_JNI(diagnostics_Diagnostics, nativePruneLaunchFolders)(JNIEnv *env, jclass cls,
                                                                                jstring directory, jint keep,
                                                                                jstring current) {
    (void)cls;
    char *dir = cu_jni_copy(env, directory);
    char *name = cu_jni_copy(env, current);
    const int removed = dir ? CUDiagPruneLaunchFolders(dir, keep > 0 ? (size_t)keep : 0, name) : -1;
    free(dir);
    free(name);
    return removed;
}

JNIEXPORT jstring JNICALL CU_JNI(diagnostics_Diagnostics, nativeLaunchFolderName)(JNIEnv *env, jclass cls) {
    (void)cls;
    char name[64];
    CUDiagLaunchFolderName(name, sizeof(name));
    return (*env)->NewStringUTF(env, name);
}

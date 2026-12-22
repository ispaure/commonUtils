package io.github.ispaure.commonutils.ports

/**
 * Loads `libcu_ports.so`, the platform-neutral C core (`ports/`) with its JNI glue
 * (`jni/cu_ports_jni.c`). The game's CMake builds it with `cu_ports_android_library`;
 * this module only calls into it.
 *
 * Every class with native methods calls [load] before its first native call, so pure
 * logic (settings, retail import, redaction, key mapping) never touches the library and
 * runs in JVM unit tests without it.
 */
object CorePorts {
    const val LIBRARY = "cu_ports"

    @Volatile
    private var loaded = false

    /** Loads the library once; throws [IllegalStateException] when the app does not ship it. */
    @Synchronized
    fun load() {
        if (loaded) return
        try {
            System.loadLibrary(LIBRARY)
        } catch (error: UnsatisfiedLinkError) {
            throw IllegalStateException(
                "lib$LIBRARY.so is missing: build it with cu_ports_android_library($LIBRARY) " +
                    "from android/Ports/jni/cu_ports.cmake", error)
        }
        loaded = true
    }

    /** Whether [load] succeeded in this process. */
    val isLoaded: Boolean get() = loaded
}

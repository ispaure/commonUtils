package io.github.ispaure.commonutils.ports.diagnostics

import io.github.ispaure.commonutils.ports.CorePorts
import java.io.File

/**
 * The process's private diagnostics journal: the C core's `CUDiagnostics` (one current
 * session file, the previous one beside it, size-bounded rotation, redaction, how the
 * previous session ended) through JNI. Native game code records into the same journal
 * with `CUDiagRecord…`, since `libcu_ports.so` holds one copy of it. Thread safe.
 *
 * The Android counterpart of the journal part of `CUDiagnosticsSession`; the shareable
 * report is [DiagnosticsReport].
 */
object Diagnostics {
    /** Line format of the session files (`CUDiagFormat`). */
    enum class Format { JSON_LINES, TEXT }

    /** How the previous session ended (`CUDiagPrevious`). */
    enum class Previous { NONE, CLEAN, BACKGROUND, UNEXPECTED }

    /** Markers read by the next launch (`CUDiagLifecycle`). */
    enum class Lifecycle { ACTIVE, INACTIVE, BACKGROUND, CLEAN_EXIT }

    /**
     * Starts (or restarts) the journal in [directory] (created with mode 0700). Returns
     * how the previous session ended, or null when the folder or [lockName] lock is
     * unavailable (nothing is recorded then). [segmentLimit] bytes rotate the current
     * file (0: unbounded); [segmentHeader] starts every current file; [redaction]'s
     * literals apply before the C default rules.
     */
    fun start(
        directory: File,
        format: Format = Format.JSON_LINES,
        segmentLimit: Long = 65536,
        segmentHeader: String? = null,
        lockName: String? = "diagnostics.lock",
        redaction: DiagnosticsRedaction = DiagnosticsRedaction(),
    ): Previous? {
        val literals = redaction.literals.flatMap { listOf(it.first, it.second) }.toTypedArray()
        val previous = load {
            nativeStart(directory.path, format.ordinal, segmentLimit, segmentHeader, lockName, literals)
        }
        return Previous.entries.getOrNull(previous)
    }

    fun stop() = load { nativeStop() }

    /** Free text, redacted, one line. */
    fun log(message: String) = load { nativeRecord(message) }

    /** A named event with integer context (`CUDiagRecordEvent`, at most 16 values). */
    fun recordEvent(event: String, vararg values: Long) = load { nativeRecordEvent(event, values, null) }

    /** A named event with redacted text (`CUDiagRecordEventMessage`). */
    fun recordEvent(event: String, message: String) = load { nativeRecordEvent(event, null, message) }

    fun markLifecycle(state: Lifecycle) = load { nativeMarkLifecycle(state.ordinal) }

    /**
     * The previous then the current session, each cut to its last [segmentLimit] bytes
     * (0: whole files), with optional title lines; null when the journal is not running.
     */
    fun copySessions(segmentLimit: Long = 65536, previousTitle: String? = null, currentTitle: String? = null): String? =
        load { nativeCopySessions(segmentLimit, previousTitle, currentTitle) }

    /** "none", "clean", "background", "unexpected". */
    fun previousName(previous: Previous): String = load { nativePreviousName(previous.ordinal) }

    /** English: "quit normally", "closed by Android in the background", … */
    fun previousDescription(previous: Previous): String = load { nativePreviousDescription(previous.ordinal) }

    /**
     * Removes all but the newest [keep] per-launch folders (`<unix seconds>-<pid>`) in
     * [directory], always keeping [current]. Returns how many it removed, or -1.
     */
    fun pruneLaunchFolders(directory: File, keep: Int, current: String?): Int =
        load { nativePruneLaunchFolders(directory.path, keep, current) }

    /** `<unix seconds>-<pid>` for this process. */
    fun launchFolderName(): String = load { nativeLaunchFolderName() }

    // Every call loads the library first (a no-op once loaded); recording before
    // start() is ignored by the core.
    private inline fun <T> load(call: () -> T): T {
        CorePorts.load()
        return call()
    }

    @JvmStatic private external fun nativeStart(directory: String, format: Int, segmentLimit: Long,
                                                 segmentHeader: String?, lockName: String?,
                                                 literals: Array<String>): Int
    @JvmStatic private external fun nativeStop()
    @JvmStatic private external fun nativeRecord(message: String)
    @JvmStatic private external fun nativeRecordEvent(event: String, values: LongArray?, message: String?)
    @JvmStatic private external fun nativeMarkLifecycle(state: Int)
    @JvmStatic private external fun nativeCopySessions(segmentLimit: Long, previousTitle: String?,
                                                       currentTitle: String?): String?
    @JvmStatic private external fun nativePreviousName(previous: Int): String
    @JvmStatic private external fun nativePreviousDescription(previous: Int): String
    @JvmStatic private external fun nativePruneLaunchFolders(directory: String, keep: Int, current: String?): Int
    @JvmStatic private external fun nativeLaunchFolderName(): String
}

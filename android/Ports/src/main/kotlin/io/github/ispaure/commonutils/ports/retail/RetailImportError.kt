package io.github.ispaure.commonutils.ports.retail

/** Why an import failed; the codes are those of `CURetailImportError` (iOS). */
enum class RetailImportError(val code: Int) {
    /** The picked folder can't be opened. */
    SourceUnavailable(1),
    /** Empty manifest, or an unsafe path in it. */
    ManifestUnavailable(2),
    /** Another import holds the store. */
    Busy(3),
    /** Missing, linked or not a regular file. */
    MissingFile(4),
    /** A group folder is missing or linked. */
    MissingFolder(5),
    /** Two sources for one destination, an ambiguous case, or a linked group member. */
    DuplicateFile(6),
    /** A file's digest or size differs. */
    Mismatch(7),
    /** A group folder has the wrong number of files. */
    IncompleteGroup(8),
    /** A group's combined digest differs. */
    IncompatibleGroup(9),
    InsufficientSpace(10),
    /** Reading or writing failed; the [RetailImportException.cause] says how. */
    IO(11),
    Cancelled(12),
}

/**
 * A failed import or manifest. [file] is the manifest-relative path or group folder the
 * error is about, when there is one; the message is the user-facing text from
 * [RetailImportOptions.message].
 */
class RetailImportException(
    val error: RetailImportError,
    val file: String?,
    message: String,
    cause: Throwable? = null,
) : Exception(message, cause)

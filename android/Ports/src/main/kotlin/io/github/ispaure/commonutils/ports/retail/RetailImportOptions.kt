package io.github.ispaure.commonutils.ports.retail

import java.io.IOException

/**
 * Per-port import behaviour; the defaults reproduce NOLF2's import. Mirrors
 * `CURetailImportOptions` (RetailImport.md lists each option).
 *
 * @property destinationForSource On-disk relative name for a source path ("/"-separated);
 *   null keeps it. The result must stay relative and safe.
 * @property caseInsensitiveSourceNames Match source path components ignoring case; two
 *   matches are [RetailImportError.DuplicateFile].
 * @property verifiesStagedCopy Hash the staged copy after writing it (false: while copying).
 * @property synchronizesFiles Flush each copy and the receipt to storage.
 * @property checksFreeSpace Refuse before copying when [RetailImportManifest.knownByteCount]
 *   doesn't fit.
 * @property progressCountsBytes Progress in bytes when the byte count is known, else files.
 * @property bufferSize Copy buffer in bytes (at least 4 KiB is used).
 * @property messageForError Port wording for an error: code, file (may be null) and the
 *   I/O failure behind [RetailImportError.IO] or [RetailImportError.InsufficientSpace].
 *   Null: [message]'s English texts (or the module's strings, see `useResources`).
 * @property progressDescription The progress description while a file or group is checked.
 *   Null: "Copying and checking <name>".
 */
data class RetailImportOptions(
    val destinationForSource: ((String) -> String)? = null,
    val caseInsensitiveSourceNames: Boolean = false,
    val verifiesStagedCopy: Boolean = true,
    val synchronizesFiles: Boolean = false,
    val checksFreeSpace: Boolean = true,
    val progressCountsBytes: Boolean = false,
    val bufferSize: Int = 256 * 1024,
    val messageForError: ((RetailImportError, String?, IOException?) -> String)? = null,
    val progressDescription: ((String) -> String)? = null,
) {
    /** The user-facing text for [error] about [file] (null: "the game files"). */
    fun message(error: RetailImportError, file: String?, failure: IOException?): String =
        messageForError?.invoke(error, file, failure) ?: englishMessage(error, file ?: "the game files", failure)

    /** The progress text for the file or group [name]. */
    fun describe(name: String): String = progressDescription?.invoke(name) ?: "Copying and checking $name"

    internal fun destination(source: String): String? =
        (destinationForSource?.invoke(source) ?: source).takeIf(RetailPaths::isSafeRelative)

    private fun englishMessage(error: RetailImportError, name: String, failure: IOException?): String = when (error) {
        RetailImportError.SourceUnavailable -> "Choose the folder that contains the game files."
        RetailImportError.ManifestUnavailable -> "The build's game file manifest is unavailable."
        RetailImportError.Busy -> "Game file storage is busy. Try importing again."
        RetailImportError.MissingFile -> "Missing or unreadable game file: $name"
        RetailImportError.MissingFolder -> "Missing or linked game folder: $name"
        RetailImportError.DuplicateFile -> "Duplicate or linked game file: $name"
        RetailImportError.Mismatch -> "This file does not match the supported game files: $name"
        RetailImportError.IncompleteGroup -> "Incomplete game files in $name"
        RetailImportError.IncompatibleGroup -> "Incompatible game files in $name"
        RetailImportError.InsufficientSpace ->
            "There is insufficient space for the game files. Free some storage and try again."
        RetailImportError.IO -> "Could not access $name (${failure?.message ?: "I/O error"})."
        RetailImportError.Cancelled -> "Import cancelled."
    }
}

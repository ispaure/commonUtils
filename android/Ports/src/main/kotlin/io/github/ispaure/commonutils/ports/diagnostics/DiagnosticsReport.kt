package io.github.ispaure.commonutils.ports.diagnostics

import java.io.File
import java.io.IOException
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.charset.CharacterCodingException
import java.nio.charset.CodingErrorAction
import java.text.BreakIterator
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/**
 * A shareable text report of the last launches (generalized from FlatOut 2's
 * `FO2ExportDiagnostics`): a title and time, the port's detail lines, the player's note,
 * then the tail of each of the newest [launches] per-launch logs
 * (`<logsDirectory>/<unix seconds>-<pid>/<logName>`), all redacted. Reports go to
 * [exportDirectory] as `<filePrefix><yyyyMMdd-HHmm>.txt`; writing one removes reports
 * left by earlier exports, since Android does not say when sharing is finished.
 * Share the file with [DiagnosticsSharing].
 */
class DiagnosticsReport(
    val logsDirectory: File,
    val exportDirectory: File,
    val title: String,
    val filePrefix: String,
    val logName: String = "session.log",
    val launches: Int = 3,
    val tailBytes: Long = 384 * 1024,
    val noteCharacterLimit: Int = 1000,
    val privacyNote: String = "Saves and game data are not included. Paths and user names are replaced.",
    val redaction: DiagnosticsRedaction = DiagnosticsRedaction(),
    private val clock: () -> Instant = Instant::now,
    private val zone: ZoneId = ZoneId.systemDefault(),
) {
    /** The report text: [details] are lines the port adds (build identity, settings). */
    fun text(details: List<String>, note: String): String = buildString {
        append("$title, ${clock()}\n")
        for (line in details) append(line).append('\n')
        val description = cut(note.trim(), noteCharacterLimit)
        if (description.isNotEmpty()) append("Player description: ${redaction.redact(description)}\n")
        append(privacyNote).append('\n')
        var shown = 0
        for (name in launchFoldersNewestFirst(logsDirectory)) {
            if (shown == launches) break
            val log = readTail(File(File(logsDirectory, name), logName), tailBytes) ?: continue
            val started = Instant.ofEpochSecond(launchSeconds(name)!!)
            append("\n===== Launch $name ($started)${if (log.cut) ", last part only" else ""} =====\n")
            append(redaction.redact(log.text))
            ++shown
        }
        if (shown == 0) append("\nNo launch logs found.\n")
    }

    /** Writes [text] to a new report file; null when it cannot be written. */
    fun write(details: List<String>, note: String): File? {
        val report = text(details, note)
        discardAll()
        val stamp = DateTimeFormatter.ofPattern("yyyyMMdd-HHmm").withZone(zone).format(clock())
        val file = File(exportDirectory, "$filePrefix$stamp.txt")
        return try {
            exportDirectory.mkdirs()
            file.writeText(report)
            file
        } catch (_: IOException) {
            null
        }
    }

    /** Removes a report written by [write]. */
    fun discard(report: File) {
        if (report.parentFile == exportDirectory && report.name.startsWith(filePrefix)) report.delete()
    }

    /** Removes every report left in [exportDirectory]. */
    fun discardAll() {
        exportDirectory.listFiles()?.filter { it.name.startsWith(filePrefix) }?.forEach { it.delete() }
    }

    private class Tail(val text: String, val cut: Boolean)

    companion object {
        /** The seconds of a launch folder name `<unix seconds>-<pid>`, or null for other names. */
        fun launchSeconds(name: String): Long? {
            val dash = name.indexOf('-')
            if (dash <= 0 || dash == name.length - 1) return null
            val seconds = name.substring(0, dash)
            val pid = name.substring(dash + 1)
            if (!seconds.all { it in '0'..'9' } || !pid.all { it in '0'..'9' }) return null
            return seconds.toLongOrNull()
        }

        /** Launch folders in [directory], newest first (the order `CUDiagPruneLaunchFolders` keeps). */
        fun launchFoldersNewestFirst(directory: File): List<String> =
            directory.listFiles()?.filter { it.isDirectory && launchSeconds(it.name) != null }?.map { it.name }
                ?.sortedWith(compareByDescending<String> { launchSeconds(it) }.thenByDescending { it })
                .orEmpty()

        // Grapheme clusters: a cut never splits a composed character or an emoji.
        private fun cut(text: String, limit: Int): String {
            val characters = BreakIterator.getCharacterInstance().apply { setText(text) }
            var end = 0
            repeat(limit) {
                val next = characters.next()
                if (next == BreakIterator.DONE) return text
                end = next
            }
            return text.substring(0, end)
        }

        // The last `limit` bytes of `file`, from the first whole line when cut.
        private fun readTail(file: File, limit: Long): Tail? {
            val (bytes, cut) = try {
                RandomAccessFile(file, "r").use { input ->
                    val size = input.length()
                    val start = maxOf(0, size - limit)
                    input.seek(start)
                    ByteArray((size - start).toInt()).also { input.readFully(it) } to (start > 0)
                }
            } catch (_: IOException) {
                return null
            }
            val from = if (cut) bytes.indexOf('\n'.code.toByte()) + 1 else 0
            return Tail(decode(bytes.copyOfRange(from, bytes.size)), cut)
        }

        // UTF-8, else Latin-1 (FlatOut 2's fallback): never drops a log for one bad byte.
        private fun decode(bytes: ByteArray): String = try {
            Charsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(bytes)).toString()
        } catch (_: CharacterCodingException) {
            String(bytes, Charsets.ISO_8859_1)
        }
    }
}

package io.github.ispaure.commonutils.ports.retail

import io.github.ispaure.commonutils.ports.TaskProgress
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.nio.ByteBuffer
import java.nio.channels.FileChannel
import java.nio.file.StandardOpenOption
import java.security.MessageDigest

/**
 * One import into a staging folder: resolves every manifest file and group in the
 * source, copies it to [tree], checks digests, sizes and counts, and reports progress.
 * Throws [RetailImportException] at the first failure. The transaction around it
 * (lock, Pending, publish) is [RetailStore]'s.
 */
internal class RetailImportRun(
    private val options: RetailImportOptions,
    private val progress: TaskProgress?,
    private val tree: File,
) {
    private val buffer = ByteArray(maxOf(options.bufferSize, 4096))
    private var countsBytes = false

    fun fail(error: RetailImportError, file: String? = null, failure: IOException? = null): Nothing =
        throw RetailImportException(error, file, options.message(error, file, failure), failure)

    fun checkCancelled() {
        if (progress?.isCancelled == true) fail(RetailImportError.Cancelled)
    }

    /** Copies and checks every file and group of [manifest] from [source]. */
    fun stage(source: RetailSource, manifest: RetailImportManifest) {
        val root = source.root() ?: fail(RetailImportError.SourceUnavailable)
        countsBytes = options.progressCountsBytes && manifest.knownByteCount >= 0
        progress?.totalUnits = if (countsBytes) manifest.knownByteCount else manifest.totalFileCount
        for (file in manifest.files) {
            describe(file.sourcePath)
            val destination = options.destination(file.sourcePath)
                ?: fail(RetailImportError.ManifestUnavailable, file.sourcePath)
            val entry = resolve(root, file.sourcePath, file.sourcePath)
                ?: fail(RetailImportError.MissingFile, file.sourcePath)
            val digest = copy(entry, file.sourcePath, File(tree, destination), file.size)
            if (digest != file.sha256) fail(RetailImportError.Mismatch, file.sourcePath)
        }
        for (group in manifest.groups) stageGroup(root, group)
    }

    private fun describe(name: String) {
        progress?.description = options.describe(name)
    }

    // The entry at `path` under `root`, matching names exactly or, with
    // caseInsensitiveSourceNames, ignoring case (two matches are DuplicateFile).
    // Null when a component is missing or is not a folder (a link, a file).
    private fun resolve(root: RetailEntry, path: String, display: String): RetailEntry? {
        var current = root
        for (part in path.split('/')) {
            if (current.kind != RetailEntry.Kind.FOLDER) return null
            val children = list(current, display)
            val matches = if (options.caseInsensitiveSourceNames) children.filter { it.name.equals(part, true) }
                else children.filter { it.name == part }
            if (matches.size > 1) fail(RetailImportError.DuplicateFile, display)
            current = matches.firstOrNull() ?: return null
        }
        return current
    }

    private fun list(folder: RetailEntry, display: String): List<RetailEntry> = try {
        folder.children()
    } catch (error: IOException) {
        fail(RetailImportError.IO, display, error)
    }

    private fun stageGroup(root: RetailEntry, group: RetailImportGroup) {
        describe(group.folder)
        val folder = resolve(root, group.folder, group.folder)?.takeIf { it.kind == RetailEntry.Kind.FOLDER }
            ?: fail(RetailImportError.MissingFolder, group.folder)
        val inputs = HashMap<String, Pair<RetailEntry, String>>()   // destination -> entry, display path
        collect(folder, "", group, inputs)
        if (inputs.size != group.count) fail(RetailImportError.IncompleteGroup, group.folder)
        val digest = MessageDigest.getInstance("SHA-256")
        for (destination in inputs.keys.sorted()) {
            val (entry, display) = inputs.getValue(destination)
            val hash = copy(entry, display, File(tree, destination), -1)
            digest.update(destination.toByteArray(Charsets.UTF_8))
            digest.update(0)
            digest.update(hash.toByteArray(Charsets.US_ASCII))
            digest.update('\n'.code.toByte())
        }
        if (hex(digest.digest()) != group.sha256) fail(RetailImportError.IncompatibleGroup, group.folder)
    }

    // Group members under `folder`: every entry with a listed extension. A linked
    // member, or two members with one destination, is DuplicateFile.
    private fun collect(folder: RetailEntry, prefix: String, group: RetailImportGroup,
                        inputs: MutableMap<String, Pair<RetailEntry, String>>) {
        for (entry in list(folder, if (prefix.isEmpty()) group.folder else "${group.folder}/$prefix")) {
            checkCancelled()
            val relative = if (prefix.isEmpty()) entry.name else "$prefix/${entry.name}"
            if (entry.kind == RetailEntry.Kind.FOLDER) {
                collect(entry, relative, group, inputs)
                continue
            }
            if (extension(entry.name) !in group.extensions) continue
            val display = "${group.folder}/$relative"
            val destination = options.destination(display) ?: fail(RetailImportError.ManifestUnavailable, display)
            if (destination in inputs || entry.kind == RetailEntry.Kind.LINK) fail(RetailImportError.DuplicateFile, display)
            inputs[destination] = entry to display
        }
    }

    /** Copies [entry] to [destination] (created new) and returns its SHA-256 in hex. */
    private fun copy(entry: RetailEntry, display: String, destination: File, expected: Long): String {
        if (entry.kind != RetailEntry.Kind.FILE) fail(RetailImportError.MissingFile, display)
        if (expected >= 0 && entry.size >= 0 && entry.size != expected) fail(RetailImportError.Mismatch, display)
        val input = try {
            entry.open()
        } catch (_: IOException) {
            fail(RetailImportError.MissingFile, display)
        }
        val digest = MessageDigest.getInstance("SHA-256")
        input.use { stream ->
            destination.parentFile?.mkdirs()
            val modes = arrayOf(StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE, StandardOpenOption.READ)
            disk(display) { FileChannel.open(destination.toPath(), *modes) }.use { channel ->
                val bytes = transfer(stream, channel, display, if (options.verifiesStagedCopy) null else digest)
                if (expected >= 0 && bytes != expected) fail(RetailImportError.Mismatch, display)
                // Hash what is on disk: the picked folder may change or disappear right after.
                if (options.verifiesStagedCopy) hashStaged(channel, display, digest)
                if (options.synchronizesFiles) disk(display) { channel.force(true) }
            }
        }
        if (!countsBytes) progress?.advance(1)
        return hex(digest.digest())
    }

    private fun transfer(input: InputStream, output: FileChannel, display: String, digest: MessageDigest?): Long {
        var total = 0L
        while (true) {
            checkCancelled()
            val count = try {
                input.read(buffer)
            } catch (error: IOException) {
                fail(RetailImportError.IO, display, error)
            }
            if (count < 0) return total
            digest?.update(buffer, 0, count)
            val chunk = ByteBuffer.wrap(buffer, 0, count)
            disk(display) { while (chunk.hasRemaining()) output.write(chunk) }
            total += count
            if (countsBytes) progress?.advance(count.toLong())
        }
    }

    private fun hashStaged(channel: FileChannel, display: String, digest: MessageDigest) {
        disk(display) { channel.position(0) }
        val chunk = ByteBuffer.wrap(buffer)
        while (true) {
            checkCancelled()
            chunk.clear()
            val count = disk(display) { channel.read(chunk) }
            if (count < 0) return
            digest.update(buffer, 0, count)
        }
    }

    /** Writes [contract] to [file], created new. */
    fun writeReceipt(contract: ByteArray, file: File) {
        val modes = arrayOf(StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE)
        disk(file.name) {
            FileChannel.open(file.toPath(), *modes).use { channel ->
                val bytes = ByteBuffer.wrap(contract)
                while (bytes.hasRemaining()) channel.write(bytes)
                if (options.synchronizesFiles) channel.force(true)
            }
        }
    }

    /** Runs a write to app storage; a full volume is InsufficientSpace, anything else IO. */
    fun <T> disk(display: String?, block: () -> T): T = try {
        block()
    } catch (error: IOException) {
        fail(if (isOutOfSpace(error)) RetailImportError.InsufficientSpace else RetailImportError.IO, display, error)
    }

    private companion object {
        // Android reports ENOSPC / EDQUOT through the message of the IOException
        // (libcore's ErrnoException.rethrowAsIOException), and the JVM as "No space left".
        fun isOutOfSpace(error: IOException): Boolean = generateSequence(error as Throwable) { it.cause }
            .mapNotNull { it.message }
            .any { "ENOSPC" in it || "EDQUOT" in it || "No space left" in it || "Disk quota exceeded" in it }

        fun extension(name: String): String {
            val dot = name.lastIndexOf('.')
            return if (dot <= 0 || dot == name.length - 1) "" else name.substring(dot).lowercase()
        }

        fun hex(bytes: ByteArray): String = bytes.joinToString("") { "%02x".format(it.toInt() and 0xff) }
    }
}

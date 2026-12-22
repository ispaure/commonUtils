package io.github.ispaure.commonutils.ports.retail

import io.github.ispaure.commonutils.ports.TaskProgress
import java.io.File
import java.io.IOException
import java.nio.channels.FileChannel
import java.nio.channels.FileLock
import java.nio.channels.OverlappingFileLockException
import java.nio.file.Files
import java.nio.file.LinkOption
import java.nio.file.StandardCopyOption
import java.nio.file.StandardOpenOption
import java.nio.file.attribute.BasicFileAttributes
import java.util.concurrent.Executor

/**
 * A dedicated store for imported game files (mirrors `CURetailStore`):
 * `<directory>/<pendingName>` while importing, `<directory>/<activeName>` once verified,
 * with the files under `<activeName>/<payloadName>` and the receipt at
 * `<activeName>/<receiptName>`.
 *
 * Publishing renames Pending to Active. Android has no atomic directory swap, so a
 * re-import first renames the old Active to `<retiredName>`, renames Pending to Active,
 * then deletes the retired tree; [discardInterruptedImport] puts a retired tree back when
 * the process died between the two renames. Either way the game sees the previous
 * verified tree or the new one, never a mix. `<lockName>` holds the import lock. Nothing
 * else in [directory] is touched.
 *
 * @property availableBytes Free space for the free-space check. The default reads the
 *   file system; on Android pass `StorageManager.getAllocatableBytes` to count cache the
 *   system can clear.
 */
class RetailStore(
    val directory: File,
    val pendingName: String = "Pending",
    val activeName: String = "Active",
    val payloadName: String? = "Retail",
    val receiptName: String = "contract.json",
    val retiredName: String = "Previous",
    val lockName: String = ".import.lock",
    private val availableBytes: (File) -> Long = ::usableBytes,
) {
    val activeDirectory: File get() = File(directory, activeName)
    val pendingDirectory: File get() = File(directory, pendingName)
    private val retiredDirectory: File get() = File(directory, retiredName)

    /** Where the game reads its files. */
    val payloadDirectory: File get() = payloadName?.takeIf { it.isNotEmpty() }?.let { File(activeDirectory, it) }
        ?: activeDirectory

    /**
     * The Active receipt equals [RetailImportManifest.contract]; with [checkSizes], every
     * manifest file of known size is also a regular file of that size. Cheap enough for
     * each launch (call [discardInterruptedImport] first).
     */
    fun hasVerifiedImport(manifest: RetailImportManifest, options: RetailImportOptions? = null,
                          checkSizes: Boolean = false): Boolean {
        val receipt = File(activeDirectory, receiptName)
        val bytes = if (regularSize(receipt) >= 0) runCatching { receipt.readBytes() }.getOrNull() else null
        if (!manifest.hasContract(bytes)) return false
        if (!checkSizes) return true
        val settings = options ?: RetailImportOptions()
        return manifest.files.filter { it.size >= 0 }.all { file ->
            val destination = settings.destination(file.sourcePath)
            destination != null && regularSize(File(payloadDirectory, destination)) == file.size
        }
    }

    /**
     * Restores a tree left retired by an interrupted publish and removes Pending, unless
     * an import holds the store. Call at launch, off the main thread.
     */
    fun discardInterruptedImport() {
        if (!directory.isDirectory) return
        val lock = tryLock() ?: return
        lock.use { recover() }
    }

    /**
     * Imports [manifest]'s files from [source], synchronously. Throws
     * [RetailImportException]; a previous verified import stays Active on any failure.
     * Cancelling [progress] stops the import before its next read.
     */
    fun importFrom(source: RetailSource, manifest: RetailImportManifest, options: RetailImportOptions? = null,
                   progress: TaskProgress? = null) {
        val settings = options ?: RetailImportOptions()
        val run = RetailImportRun(settings, progress, payloadTree(pendingDirectory))
        run.checkCancelled()
        if (manifest.totalFileCount == 0L) run.fail(RetailImportError.ManifestUnavailable)
        run.disk(null) { Files.createDirectories(directory.toPath()) }
        val lock = tryLock() ?: run.fail(RetailImportError.Busy)
        lock.use {
            try {
                recover()
                run.disk(null) { Files.createDirectory(pendingDirectory.toPath()) }
                if (settings.checksFreeSpace && manifest.knownByteCount >= 0 &&
                    availableBytes(directory) < manifest.knownByteCount)
                    run.fail(RetailImportError.InsufficientSpace)
                run.stage(source, manifest)
                run.writeReceipt(manifest.contract, File(pendingDirectory, receiptName))
                run.checkCancelled()
                run.disk(null) { publish() }
            } finally {
                pendingDirectory.deleteRecursively()
            }
        }
    }

    /**
     * Runs [importFrom] on a background thread and calls [completion] through
     * [callbackExecutor] (on Android, `context.mainExecutor`) with null on success or the
     * failure.
     */
    fun importInBackground(source: RetailSource, manifest: RetailImportManifest, options: RetailImportOptions?,
                           progress: TaskProgress, callbackExecutor: Executor,
                           completion: (RetailImportException?) -> Unit) {
        Thread({
            val failure = try {
                importFrom(source, manifest, options, progress)
                null
            } catch (error: RetailImportException) {
                error
            }
            callbackExecutor.execute { completion(failure) }
        }, "RetailImport").start()
    }

    private fun payloadTree(root: File): File = payloadName?.takeIf { it.isNotEmpty() }?.let { File(root, it) } ?: root

    // Pending -> Active, retiring the previous Active for the duration of the swap.
    private fun publish() {
        val active = activeDirectory.toPath()
        val pending = pendingDirectory.toPath()
        if (!Files.exists(active, LinkOption.NOFOLLOW_LINKS)) {
            Files.move(pending, active, StandardCopyOption.ATOMIC_MOVE)
            return
        }
        val retired = retiredDirectory.toPath()
        Files.move(active, retired, StandardCopyOption.ATOMIC_MOVE)
        try {
            Files.move(pending, active, StandardCopyOption.ATOMIC_MOVE)
        } catch (error: IOException) {
            Files.move(retired, active, StandardCopyOption.ATOMIC_MOVE)
            throw error
        }
        retiredDirectory.deleteRecursively()
    }

    // Under the lock: finish or roll back an interrupted publish, drop Pending.
    private fun recover() {
        val retired = retiredDirectory
        if (retired.exists()) {
            if (!activeDirectory.exists()) retired.renameTo(activeDirectory)
            else retired.deleteRecursively()
        }
        pendingDirectory.deleteRecursively()
    }

    private fun tryLock(): StoreLock? {
        val channel = try {
            FileChannel.open(File(directory, lockName).toPath(), StandardOpenOption.CREATE, StandardOpenOption.WRITE)
        } catch (_: IOException) {
            return null
        }
        val lock = try {
            channel.tryLock()
        } catch (_: OverlappingFileLockException) {
            null   // held by another import in this process
        } catch (_: IOException) {
            null
        }
        if (lock == null) {
            channel.close()
            return null
        }
        return StoreLock(channel, lock)
    }

    private class StoreLock(private val channel: FileChannel, private val lock: FileLock) : AutoCloseable {
        override fun close() {
            lock.release()
            channel.close()
        }
    }

    private companion object {
        fun usableBytes(directory: File): Long =
            generateSequence(directory.absoluteFile) { it.parentFile }.firstOrNull { it.exists() }?.usableSpace ?: 0

        // The size of a regular file (not a link), or -1.
        fun regularSize(file: File): Long = try {
            val attributes = Files.readAttributes(file.toPath(), BasicFileAttributes::class.java, LinkOption.NOFOLLOW_LINKS)
            if (attributes.isRegularFile) attributes.size() else -1
        } catch (_: IOException) {
            -1
        }
    }
}

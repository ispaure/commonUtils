package io.github.ispaure.commonutils.ports.retail

import io.github.ispaure.commonutils.ports.TaskProgress
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.ByteArrayInputStream
import java.io.File
import java.io.InputStream
import java.nio.channels.FileChannel
import java.nio.file.Files
import java.nio.file.StandardOpenOption
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** The cases of apple/Ports/RetailImport/tests/test_retail_import.m, on java.io.File sources. */
class RetailStoreTest {
    @get:Rule
    val scratch = TemporaryFolder()

    private lateinit var fixture: File
    private lateinit var manifestBytes: ByteArray

    @Before
    fun writeFixture() {
        fixture = scratch.newFolder("fixture")
        manifestBytes = RetailFixture.write(fixture)
    }

    private fun manifest() = RetailImportManifest.parse(manifestBytes, "Game")

    private fun store(name: String) = RetailStore(File(scratch.root, name))

    private fun copy(name: String): File = File(scratch.root, name).also { fixture.copyRecursively(it) }

    /** Imports and returns the error (null on success); Pending never outlives an import. */
    private fun import(store: RetailStore, source: File, manifest: RetailImportManifest = manifest(),
                       options: RetailImportOptions? = RetailFixture.options,
                       progress: TaskProgress? = null): RetailImportException? {
        val failure = try {
            store.importFrom(FolderSource(source), manifest, options, progress)
            null
        } catch (error: RetailImportException) {
            error
        }
        if (failure?.error != RetailImportError.Busy) assertFalse(store.pendingDirectory.exists())
        return failure
    }

    @Test
    fun groupedImportPublishesTheCanonicalTreeAndReceipt() {
        val store = store("grouped")
        val manifest = manifest()
        assertEquals(4, manifest.files.size)
        assertEquals(listOf("Game/Sounds", "Game/Worlds"), manifest.groups.map { it.folder })
        assertEquals(9L, manifest.totalFileCount)
        assertEquals(-1L, manifest.knownByteCount)
        assertFalse(store.hasVerifiedImport(manifest))
        val progress = TaskProgress()
        assertNull(import(store, fixture, progress = progress))
        assertEquals(9L, progress.totalUnits)
        assertEquals(9L, progress.completedUnits)
        val payload = store.payloadDirectory
        assertTrue(payload.path.endsWith("grouped/Active/Retail"))
        val expected = setOf("Defaults/autoexec.cfg", "Defaults/default.prf", "Game/sound.rez", "Game/paths/menu.txt",
            "Game/worlds/a.dtx", "Game/worlds/sub/b.dat", "Game/worlds/sub/c.dat", "Game/sounds/one.wav",
            "Game/sounds/deep/er/two.wav")
        val staged = payload.walkTopDown().filter { it.isFile }.map { it.relativeTo(payload).path }.toSet()
        assertEquals(expected, staged)
        assertArrayEquals(manifestBytes, File(store.activeDirectory, "contract.json").readBytes())
        assertTrue(store.hasVerifiedImport(manifest, RetailFixture.options, checkSizes = true))
    }

    @Test
    fun failedReimportKeepsTheVerifiedCopyAndSuccessfulOneReplacesIt() {
        val store = store("reimport")
        assertNull(import(store, fixture))
        val changed = copy("changed")
        RetailFixture.write(changed, "Game/Paths/Menu.TXT", "changed\n".toByteArray())
        val error = import(store, changed)!!
        assertEquals(RetailImportError.Mismatch, error.error)
        assertEquals("Game/Paths/Menu.TXT", error.file)
        assertEquals("This file does not match the supported game files: Game/Paths/Menu.TXT", error.message)
        assertTrue(store.hasVerifiedImport(manifest()))
        assertEquals("menu\n", File(store.payloadDirectory, "Game/paths/menu.txt").readText())
        val marker = File(store.activeDirectory, "marker").apply { writeText("") }
        assertNull(import(store, fixture))
        assertFalse(marker.exists())
        assertTrue(store.hasVerifiedImport(manifest()))
        assertFalse(File(store.directory, store.retiredName).exists())
        val worded = RetailFixture.options.copy(messageForError = { code, file, _ ->
            if (code == RetailImportError.Mismatch) "This file does not match Sample v1.3: $file" else "other"
        })
        assertEquals("This file does not match Sample v1.3: Game/Paths/Menu.TXT",
            import(store, changed, options = worded)!!.message)
    }

    @Test
    fun groupsCheckCountContentNamesAndFolders() {
        val store = store("groups")
        val extra = copy("extra")
        RetailFixture.write(extra, "Game/Worlds/sub/new.DTX", "x".toByteArray())
        val incomplete = import(store, extra)!!
        assertEquals(RetailImportError.IncompleteGroup, incomplete.error)
        assertEquals("Game/Worlds", incomplete.file)
        val different = copy("different")
        RetailFixture.write(different, "Game/Sounds/deep/er/two.wav", "3".toByteArray())
        assertEquals(RetailImportError.IncompatibleGroup, import(store, different)!!.error)
        val moved = copy("moved")   // same bytes, another relative name: the digest covers names
        File(moved, "Game/Sounds/deep/er/two.wav").renameTo(File(moved, "Game/Sounds/deep/two.wav"))
        assertEquals(RetailImportError.IncompatibleGroup, import(store, moved)!!.error)
        val missing = copy("missing")
        File(missing, "Game/Sounds").deleteRecursively()
        assertEquals(RetailImportError.MissingFolder, import(store, missing)!!.error)
        assertFalse(store.activeDirectory.exists())
    }

    @Test
    fun linksSpecialFilesAndMissingSourcesAreRejected() {
        val store = store("links")
        val linkedFile = copy("linked-file")
        val outside = File(scratch.root, "outside.rez")
        File(linkedFile, "Game/Sound.REZ").renameTo(outside)
        Files.createSymbolicLink(File(linkedFile, "Game/Sound.REZ").toPath(), outside.toPath())
        val linked = import(store, linkedFile)!!
        assertEquals(RetailImportError.MissingFile, linked.error)
        assertEquals("Game/Sound.REZ", linked.file)

        val linkedFolder = copy("linked-folder")
        val elsewhere = File(scratch.root, "elsewhere-paths")
        File(linkedFolder, "Game/Paths").renameTo(elsewhere)
        Files.createSymbolicLink(File(linkedFolder, "Game/Paths").toPath(), elsewhere.toPath())
        assertEquals(RetailImportError.MissingFile, import(store, linkedFolder)!!.error)

        val linkedMember = copy("linked-member")
        File(linkedMember, "Game/Worlds/sub/c.DAT").delete()
        Files.createSymbolicLink(File(linkedMember, "Game/Worlds/sub/c.DAT").toPath(),
            File(fixture, "Game/Worlds/sub/c.DAT").toPath())
        assertEquals(RetailImportError.DuplicateFile, import(store, linkedMember)!!.error)

        val linkedGroup = copy("linked-group")
        File(linkedGroup, "Game/Sounds").deleteRecursively()
        Files.createSymbolicLink(File(linkedGroup, "Game/Sounds").toPath(), File(fixture, "Game/Sounds").toPath())
        assertEquals(RetailImportError.MissingFolder, import(store, linkedGroup)!!.error)

        val fifo = copy("fifo")
        val menu = File(fifo, "Game/Paths/Menu.TXT").apply { delete() }
        assertEquals(0, ProcessBuilder("mkfifo", menu.path).start().waitFor())   // must not hang
        assertEquals(RetailImportError.MissingFile, import(store, fifo)!!.error)

        assertEquals(RetailImportError.SourceUnavailable, import(store, File(scratch.root, "no-such-folder"))!!.error)
    }

    @Test
    fun cancellationAndTheStoreLockKeepTheVerifiedCopy() {
        val store = store("locking")
        assertNull(import(store, fixture))
        val cancelled = TaskProgress().apply { cancel() }
        val error = import(store, fixture, progress = cancelled)!!
        assertEquals(RetailImportError.Cancelled, error.error)
        assertEquals("Import cancelled.", error.message)

        // Cancel mid-import from the progress description hook (called before each file).
        val midway = TaskProgress()
        var seen = 0
        val options = RetailFixture.options.copy(progressDescription = { name ->
            if (++seen == 3) midway.cancel()
            name
        })
        assertEquals(RetailImportError.Cancelled, import(store, fixture, options = options, progress = midway)!!.error)
        assertEquals(3, seen)
        assertTrue(store.hasVerifiedImport(manifest()))

        FileChannel.open(File(store.directory, store.lockName).toPath(), StandardOpenOption.WRITE).use { channel ->
            channel.lock().use {
                assertEquals(RetailImportError.Busy, import(store, fixture)!!.error)
                store.pendingDirectory.mkdir()
                store.discardInterruptedImport()
                assertTrue(store.pendingDirectory.exists())   // held by "another import"
            }
        }
        store.discardInterruptedImport()
        assertFalse(store.pendingDirectory.exists())
        assertTrue(store.hasVerifiedImport(manifest()))
    }

    @Test
    fun interruptedPublishRestoresTheRetiredTree() {
        val store = store("interrupted")
        assertNull(import(store, fixture))
        // The process died after retiring Active and before publishing Pending.
        store.activeDirectory.renameTo(File(store.directory, store.retiredName))
        store.pendingDirectory.mkdir()
        assertFalse(store.hasVerifiedImport(manifest()))
        store.discardInterruptedImport()
        assertTrue(store.hasVerifiedImport(manifest(), RetailFixture.options, checkSizes = true))
        assertFalse(File(store.directory, store.retiredName).exists())
        assertFalse(store.pendingDirectory.exists())
    }

    // A flat layout: a flat list with sizes, case-insensitive names, hashing while
    // copying, a profile string as the receipt, files directly in active/.
    @Test
    fun flatFolderWithSizesAndByteProgress() {
        val source = scratch.newFolder("flat-source")
        RetailFixture.write(source, "DATA.BFS", "0123456789".toByteArray())
        RetailFixture.write(source, "Patch/Extra.Bfs", "abc".toByteArray())
        RetailFixture.write(source, ".hidden", "ignored".toByteArray())
        val profile = "flat-retail-v1".toByteArray()
        val manifest = RetailImportManifest(listOf(
            RetailImportFile("data.bfs", RetailFixture.sha("0123456789".toByteArray()).uppercase(), 10),
            RetailImportFile("patch/extra.bfs", RetailFixture.sha("abc".toByteArray()), 3)), emptyList(), profile)
        assertEquals(13L, manifest.knownByteCount)
        assertEquals(2L, manifest.totalFileCount)
        val store = RetailStore(File(scratch.root, "RetailData"), pendingName = "staging", activeName = "active",
            payloadName = null, receiptName = ".verified")
        val options = RetailImportOptions(caseInsensitiveSourceNames = true, verifiesStagedCopy = false,
            synchronizesFiles = true, progressCountsBytes = true, bufferSize = 4)
        val progress = TaskProgress()
        assertNull(import(store, source, manifest, options, progress))
        assertEquals(13L, progress.totalUnits)
        assertEquals(13L, progress.completedUnits)
        assertEquals(store.activeDirectory, store.payloadDirectory)
        assertEquals("0123456789", File(store.activeDirectory, "data.bfs").readText())
        assertEquals("abc", File(store.activeDirectory, "patch/extra.bfs").readText())
        assertArrayEquals(profile, File(store.activeDirectory, ".verified").readBytes())
        assertTrue(store.hasVerifiedImport(manifest, options, checkSizes = true))
        File(store.activeDirectory, "data.bfs").writeText("01234")
        assertTrue(store.hasVerifiedImport(manifest, options, checkSizes = false))
        assertFalse(store.hasVerifiedImport(manifest, options, checkSizes = true))

        RetailFixture.write(source, "DATA.BFS", "01234567890".toByteArray())   // one byte too long
        assertEquals(RetailImportError.Mismatch, import(store, source, manifest, options)!!.error)
        RetailFixture.write(source, "DATA.BFS", "0123456780".toByteArray())    // right size, wrong bytes
        val mismatch = import(store, source, manifest, options)!!
        assertEquals(RetailImportError.Mismatch, mismatch.error)
        assertEquals("data.bfs", mismatch.file)
        val empty = RetailImportManifest(emptyList(), emptyList(), profile)
        assertEquals(RetailImportError.ManifestUnavailable, import(store, source, empty, options)!!.error)
        val escaping = options.copy(destinationForSource = { "../$it" })
        assertEquals(RetailImportError.ManifestUnavailable, import(store, source, manifest, escaping)!!.error)
        // Without case-insensitive matching, "data.bfs" is not "DATA.BFS".
        assertEquals(RetailImportError.MissingFile,
            import(store, source, manifest, options.copy(caseInsensitiveSourceNames = false))!!.error)
    }

    @Test
    fun ambiguousCaseIsDuplicateAndFreeSpaceIsChecked() {
        val bytes = "0123456789".toByteArray()
        val source = MemorySource(mapOf("DATA.BFS" to bytes, "data.bfs" to bytes))
        val manifest = RetailImportManifest(listOf(RetailImportFile("data.bfs", RetailFixture.sha(bytes), 10)),
            emptyList(), "v1".toByteArray())
        val store = store("case")
        val insensitive = RetailImportOptions(caseInsensitiveSourceNames = true)
        val ambiguous = assertFails { store.importFrom(source, manifest, insensitive) }
        assertEquals(RetailImportError.DuplicateFile, ambiguous.error)
        assertEquals("data.bfs", ambiguous.file)
        store.importFrom(source, manifest, RetailImportOptions())   // exact case still matches one entry
        assertTrue(store.hasVerifiedImport(manifest, checkSizes = true))

        val full = RetailStore(File(scratch.root, "full"), availableBytes = { 9 })
        assertEquals(RetailImportError.InsufficientSpace,
            assertFails { full.importFrom(source, manifest, RetailImportOptions()) }.error)
        full.importFrom(source, manifest, RetailImportOptions(checksFreeSpace = false))
        assertTrue(full.hasVerifiedImport(manifest))
    }

    @Test
    fun backgroundImportCompletesThroughTheCallbackExecutor() {
        val store = store("background")
        val done = CountDownLatch(1)
        var failure: RetailImportException? = RetailImportException(RetailImportError.IO, null, "not called")
        var callbackThread: String? = null
        store.importInBackground(FolderSource(fixture), manifest(), RetailFixture.options, TaskProgress(),
            { task -> Thread({ task.run() }, "callback").start() }) { error ->
            failure = error
            callbackThread = Thread.currentThread().name
            done.countDown()
        }
        assertTrue(done.await(30, TimeUnit.SECONDS))
        assertNull(failure)
        assertEquals("callback", callbackThread)
        assertTrue(store.hasVerifiedImport(manifest()))
    }

    private fun assertFails(block: () -> Unit): RetailImportException {
        try {
            block()
        } catch (error: RetailImportException) {
            return error
        }
        throw AssertionError("expected a RetailImportException")
    }

    /** A flat in-memory folder: names that differ only in case, as on a case-sensitive volume. */
    private class MemorySource(private val files: Map<String, ByteArray>) : RetailSource {
        override fun root(): RetailEntry = object : RetailEntry {
            override val name = ""
            override val kind = RetailEntry.Kind.FOLDER
            override val size = -1L
            override fun children(): List<RetailEntry> = files.map { (name, bytes) -> file(name, bytes) }
            override fun open(): InputStream = throw UnsupportedOperationException()
        }

        private fun file(fileName: String, bytes: ByteArray) = object : RetailEntry {
            override val name = fileName
            override val kind = RetailEntry.Kind.FILE
            override val size = bytes.size.toLong()
            override fun children(): List<RetailEntry> = emptyList()
            override fun open(): InputStream = ByteArrayInputStream(bytes)
        }
    }
}

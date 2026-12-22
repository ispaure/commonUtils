package io.github.ispaure.commonutils.ports.retail

import java.io.File
import java.io.IOException
import java.io.InputStream
import java.nio.file.Files
import java.nio.file.LinkOption
import java.nio.file.Path
import java.nio.file.attribute.BasicFileAttributes

/**
 * The folder a player picked, as the import reads it: [FolderSource] for a plain folder
 * (tests, app storage) and [DocumentTreeSource] for a Storage Access Framework tree.
 * The import walks it from [root] by listing, never by path, so links and special files
 * are seen before anything is opened.
 */
interface RetailSource {
    /** The picked folder itself, or null when it is missing or not a folder. */
    fun root(): RetailEntry?
}

/** One entry of a [RetailSource]. */
interface RetailEntry {
    enum class Kind { FILE, FOLDER, LINK, OTHER }

    val name: String
    val kind: Kind
    /** Bytes, or -1 when the source doesn't report it. */
    val size: Long

    /** The entries of a [Kind.FOLDER]. */
    @Throws(IOException::class)
    fun children(): List<RetailEntry>

    /** The bytes of a [Kind.FILE]. */
    @Throws(IOException::class)
    fun open(): InputStream
}

/** A folder on a local file system. Links are reported as [RetailEntry.Kind.LINK] and never followed. */
class FolderSource(private val folder: File) : RetailSource {
    override fun root(): RetailEntry? = entry(folder.toPath())?.takeIf { it.kind == RetailEntry.Kind.FOLDER }

    private class Entry(val path: Path, override val kind: RetailEntry.Kind, override val size: Long) : RetailEntry {
        override val name: String get() = path.fileName?.toString().orEmpty()

        override fun children(): List<RetailEntry> = Files.newDirectoryStream(path).use { stream ->
            stream.mapNotNull { entry(it) }
        }

        override fun open(): InputStream = Files.newInputStream(path, LinkOption.NOFOLLOW_LINKS)
    }

    private companion object {
        fun entry(path: Path): Entry? {
            val attributes = try {
                Files.readAttributes(path, BasicFileAttributes::class.java, LinkOption.NOFOLLOW_LINKS)
            } catch (_: IOException) {
                return null
            }
            val kind = when {
                attributes.isSymbolicLink -> RetailEntry.Kind.LINK
                attributes.isDirectory -> RetailEntry.Kind.FOLDER
                attributes.isRegularFile -> RetailEntry.Kind.FILE
                else -> RetailEntry.Kind.OTHER
            }
            return Entry(path, kind, if (kind == RetailEntry.Kind.FILE) attributes.size() else -1)
        }
    }
}

package io.github.ispaure.commonutils.ports.retail

import android.content.ContentResolver
import android.net.Uri
import android.provider.DocumentsContract
import android.provider.DocumentsContract.Document
import java.io.FileNotFoundException
import java.io.IOException
import java.io.InputStream

/**
 * A folder picked with `Intent.ACTION_OPEN_DOCUMENT_TREE` (the Android counterpart of the
 * folder from `UIDocumentPickerViewController`). Each folder is listed with one
 * `DocumentsContract` query; providers have no links, so every entry is a file or a folder.
 * Read it off the main thread, while the tree's permission grant lasts.
 */
class DocumentTreeSource(private val resolver: ContentResolver, private val tree: Uri) : RetailSource {
    override fun root(): RetailEntry? {
        val id = try {
            DocumentsContract.getTreeDocumentId(tree)
        } catch (_: IllegalArgumentException) {
            return null
        }
        val uri = DocumentsContract.buildDocumentUriUsingTree(tree, id)
        return try {
            resolver.query(uri, COLUMNS, null, null, null)?.use { row ->
                if (row.moveToFirst()) entry(row.getString(0) ?: id, row.getString(1), row.getString(2), null) else null
            }
        } catch (_: RuntimeException) {   // a revoked grant, a provider that went away
            null
        }?.takeIf { it.kind == RetailEntry.Kind.FOLDER }
    }

    private fun entry(id: String, name: String?, mime: String?, size: Long?): RetailEntry =
        Entry(id, name.orEmpty(), if (mime == Document.MIME_TYPE_DIR) RetailEntry.Kind.FOLDER else RetailEntry.Kind.FILE,
            size ?: -1)

    private inner class Entry(
        private val id: String,
        override val name: String,
        override val kind: RetailEntry.Kind,
        override val size: Long,
    ) : RetailEntry {
        override fun children(): List<RetailEntry> {
            val uri = DocumentsContract.buildChildDocumentsUriUsingTree(tree, id)
            val cursor = try {
                resolver.query(uri, COLUMNS, null, null, null)
            } catch (error: RuntimeException) {
                throw IOException("Cannot list $name", error)
            } ?: throw IOException("Cannot list $name")
            return cursor.use { row ->
                buildList {
                    while (row.moveToNext()) {
                        val child = row.getString(0) ?: continue
                        add(entry(child, row.getString(1), row.getString(2), if (row.isNull(3)) null else row.getLong(3)))
                    }
                }
            }
        }

        override fun open(): InputStream = try {
            resolver.openInputStream(DocumentsContract.buildDocumentUriUsingTree(tree, id))
        } catch (error: SecurityException) {
            throw IOException("Cannot open $name", error)
        } ?: throw FileNotFoundException(name)
    }

    private companion object {
        val COLUMNS = arrayOf(Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME, Document.COLUMN_MIME_TYPE,
            Document.COLUMN_SIZE)
    }
}

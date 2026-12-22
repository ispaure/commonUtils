package io.github.ispaure.commonutils.ports.retail

import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/** One required file: its path relative to the picked folder, its digest and size (-1: not checked). */
class RetailImportFile(val sourcePath: String, sha256: String, size: Long = -1) {
    val sha256: String = sha256.lowercase()
    val size: Long = if (size < 0) -1 else size
}

/**
 * Every file under [folder] (recursive) whose lower-cased extension is in [extensions]
 * (".ltb"); exactly [count] of them, and the SHA-256 of `"<destination>\0<file sha256 hex>\n"`
 * over them, sorted by destination, must equal [sha256]. Mirrors `CURetailImportGroup`.
 */
class RetailImportGroup(val folder: String, extensions: Collection<String>, val count: Int, sha256: String) {
    val extensions: Set<String> = extensions.map { it.lowercase() }.toSet()
    val sha256: String = sha256.lowercase()
}

/**
 * The files a verified import requires, and the receipt ([contract]) it keeps.
 * Mirrors `CURetailImportManifest`; [parse] reads the same JSON.
 */
class RetailImportManifest(
    files: List<RetailImportFile>,
    groups: List<RetailImportGroup>,
    contract: ByteArray,
) {
    val files: List<RetailImportFile> = files.toList()
    val groups: List<RetailImportGroup> = groups.toList()
    private val receipt: ByteArray = contract.copyOf()

    /** The exact bytes a verified import stores as its receipt. */
    val contract: ByteArray get() = receipt.copyOf()

    /** Files plus every group's count. */
    val totalFileCount: Long = this.files.size.toLong() + this.groups.sumOf { it.count.toLong() }

    /** Sum of the file sizes; -1 unless every size is known and there are no groups. */
    val knownByteCount: Long =
        if (this.groups.isNotEmpty() || this.files.any { it.size < 0 }) -1 else this.files.sumOf { it.size }

    internal fun hasContract(bytes: ByteArray?): Boolean =
        receipt.isNotEmpty() && bytes != null && receipt.contentEquals(bytes)

    companion object {
        /**
         * Parses `{"files": {"<path>": "<sha256>" | {"sha256": "...", "size": N}},
         * "loose": {"<group>": {"extensions": [...], "count": N, "sha256": "..."}}}`.
         * Group folders are `<groupRoot>/<group>` (NOLF2: "Game"; "" for none). The exact
         * bytes become [contract]. Throws [RetailImportException] (ManifestUnavailable).
         */
        fun parse(data: ByteArray, groupRoot: String = ""): RetailImportManifest {
            val root = try {
                if (data.isEmpty()) null else JSONObject(String(data, Charsets.UTF_8))
            } catch (error: JSONException) {
                throw invalid("The manifest is not JSON: ${error.message}")
            } ?: throw invalid("The manifest is empty.")
            val files = optObject(root, "files")
            val loose = optObject(root, "loose")
            if (groupRoot.isNotEmpty() && !RetailPaths.isSafeRelative(groupRoot)) throw invalid("Unsafe group root.")
            val entries = files?.keys()?.asSequence()?.sorted()?.map { path ->
                val value = files.get(path)
                val digest = (if (value is JSONObject) value.opt("sha256") else value) as? String
                val size = (value as? JSONObject)?.opt("size")
                if (!RetailPaths.isSafeRelative(path) || !RetailPaths.isDigest(digest?.lowercase()) ||
                    (size != null && !isInteger(size, 0))) throw invalid("Invalid file entry: $path")
                RetailImportFile(path, digest!!, (size as? Number)?.toLong() ?: -1)
            }?.toList().orEmpty()
            val groups = loose?.keys()?.asSequence()?.sorted()?.map { name ->
                val rule = loose.get(name) as? JSONObject
                val extensions = rule?.opt("extensions") as? JSONArray
                val count = rule?.opt("count")
                val digest = rule?.opt("sha256") as? String
                val names = extensions?.let { array -> (0 until array.length()).map { array.get(it) } }.orEmpty()
                val valid = RetailPaths.isSafeRelative(name) && names.isNotEmpty() && count != null &&
                    isInteger(count, 1) && RetailPaths.isDigest(digest?.lowercase()) &&
                    names.all { it is String && it.startsWith(".") && it.length >= 2 }
                if (!valid) throw invalid("Invalid loose group: $name")
                val folder = if (groupRoot.isEmpty()) name else "$groupRoot/$name"
                RetailImportGroup(folder, names.map { it as String }, (count as Number).toInt(), digest!!)
            }?.toList().orEmpty()
            return RetailImportManifest(entries, groups, data)
        }

        private fun optObject(root: JSONObject, key: String): JSONObject? {
            if (!root.has(key)) return null
            return root.get(key) as? JSONObject ?: throw invalid("\"$key\" is not a JSON object.")
        }

        // A JSON integer (not a boolean or a fraction) of at least `minimum`.
        private fun isInteger(value: Any, minimum: Long): Boolean =
            (value is Int || value is Long) && (value as Number).toLong() >= minimum

        private fun invalid(detail: String) = RetailImportException(
            RetailImportError.ManifestUnavailable, null,
            RetailImportOptions().message(RetailImportError.ManifestUnavailable, null, null),
            IllegalArgumentException(detail))
    }
}

/** Path and digest rules shared by the manifest and the import. */
internal object RetailPaths {
    /** A relative, "/"-separated path without empty, "." or ".." components. */
    fun isSafeRelative(path: String?): Boolean =
        !path.isNullOrEmpty() && !path.startsWith("/") && '\u0000' !in path &&
            path.split('/').none { it.isEmpty() || it == "." || it == ".." }

    /** 64 lower-case hexadecimal digits. */
    fun isDigest(value: String?): Boolean =
        value != null && value.length == 64 && value.all { it in '0'..'9' || it in 'a'..'f' }
}

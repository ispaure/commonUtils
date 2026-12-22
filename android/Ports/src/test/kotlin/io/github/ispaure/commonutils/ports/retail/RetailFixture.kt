package io.github.ispaure.commonutils.ports.retail

import java.io.File
import java.security.MessageDigest

/**
 * The NOLF2-shaped installation of apple/Ports/RetailImport/tests/make_fixture.py and its
 * manifest JSON, written to a folder: four files (two seeds moved to Defaults/) and two
 * loose groups, with mixed-case names the destination function lower-cases.
 */
object RetailFixture {
    private val seeds = mapOf("autoexec.cfg" to "Defaults/autoexec.cfg", "Profiles/default.prf" to "Defaults/default.prf")
    private val files = linkedMapOf(
        "autoexec.cfg" to "bind w forward\n".toByteArray(),
        "Profiles/default.prf" to "profile\n".toByteArray(),
        "Game/Sound.REZ" to "rez".repeat(5000).toByteArray(),
        "Game/Paths/Menu.TXT" to "menu\n".toByteArray(),
    )
    private val groups = linkedMapOf(
        "Worlds" to (listOf(".dtx", ".dat") to linkedMapOf(
            "A.DTX" to ByteArray(70000) { 'a'.code.toByte() }, "sub/B.dat" to "b".toByteArray(),
            "sub/c.DAT" to "ccc".toByteArray(), "readme.txt" to "skip".toByteArray())),
        "Sounds" to (listOf(".wav") to linkedMapOf(
            "one.WAV" to ByteArray(300000) { '1'.code.toByte() }, "deep/er/two.wav" to "2".toByteArray())),
    )

    /** NOLF2's `Canonical()`: Game/ lower-cased, two seeds moved to Defaults/. */
    val destination: (String) -> String = { source ->
        when {
            source.startsWith("Game/") -> "Game/" + source.substring(5).lowercase()
            else -> seeds[source] ?: source
        }
    }

    val options = RetailImportOptions(destinationForSource = destination)

    /** Writes the installation into [folder] and returns the manifest JSON bytes. */
    fun write(folder: File): ByteArray {
        for ((name, data) in files) write(folder, name, data)
        val fileEntries = files.entries.joinToString(",\n") { (name, data) -> "    \"$name\": \"${sha(data)}\"" }
        val groupEntries = groups.entries.joinToString(",\n") { (group, rule) ->
            val (extensions, members) = rule
            val lines = mutableListOf<Pair<String, String>>()
            for ((relative, data) in members) {
                write(folder, "Game/$group/$relative", data)
                if (relative.substringAfterLast('.', "").let { ".${it.lowercase()}" } in extensions)
                    lines += destination("Game/$group/$relative") to sha(data)
            }
            val digest = MessageDigest.getInstance("SHA-256")
            for ((dest, checksum) in lines.sortedBy { it.first }) digest.update("$dest\u0000$checksum\n".toByteArray())
            val list = extensions.joinToString(", ") { "\"$it\"" }
            "    \"$group\": {\"extensions\": [$list], \"count\": ${lines.size}, \"sha256\": \"${hex(digest.digest())}\"}"
        }
        return "{\n  \"files\": {\n$fileEntries\n  },\n  \"loose\": {\n$groupEntries\n  }\n}\n".toByteArray()
    }

    fun write(folder: File, path: String, data: ByteArray) {
        val file = File(folder, path)
        file.parentFile?.mkdirs()
        file.writeBytes(data)
    }

    fun sha(data: ByteArray): String = hex(MessageDigest.getInstance("SHA-256").digest(data))

    private fun hex(bytes: ByteArray) = bytes.joinToString("") { "%02x".format(it.toInt() and 0xff) }
}

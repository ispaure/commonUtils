package io.github.ispaure.commonutils.ports.retail

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

/** TestManifestParsing of apple/Ports/RetailImport/tests/test_retail_import.m. */
class RetailImportManifestTest {
    private val digest = "ab".repeat(32)

    @Test
    fun rejectsMalformedManifests() {
        val bad = listOf(
            "[]", """{"files": []}""", """{"files": {"../x": "%s"}}""", """{"files": {"/x": "%s"}}""",
            """{"files": {"a//b": "%s"}}""", """{"files": {"a": "abc"}}""",
            """{"files": {"a": {"sha256": "%s", "size": -1}}}""", """{"files": {"a": {"sha256": "%s", "size": true}}}""",
            """{"loose": {"g": {"extensions": [".x"], "count": true, "sha256": "%s"}}}""",
            """{"loose": {"g": {"extensions": [".x"], "count": 1.5, "sha256": "%s"}}}""",
            """{"loose": {"g": {"extensions": ["x"], "count": 1, "sha256": "%s"}}}""",
            """{"loose": {"g": {"extensions": [], "count": 1, "sha256": "%s"}}}""",
            """{"loose": {"..": {"extensions": [".x"], "count": 1, "sha256": "%s"}}}""",
            "",
        )
        for (format in bad) {
            val text = format.replace("%s", digest)
            try {
                RetailImportManifest.parse(text.toByteArray(), "Game")
                fail("accepted: $text")
            } catch (error: RetailImportException) {
                assertEquals(RetailImportError.ManifestUnavailable, error.error)
                assertEquals(2, error.error.code)
            }
        }
    }

    @Test
    fun parsesFilesSizesAndGroupsInPathOrder() {
        val text = """{"files": {"b": {"sha256": "${digest.uppercase()}", "size": 4}, "a": "$digest"},
            "loose": {"g": {"extensions": [".X"], "count": 1, "sha256": "$digest"}}}"""
        val manifest = RetailImportManifest.parse(text.toByteArray(), "")
        assertEquals(listOf("a", "b"), manifest.files.map { it.sourcePath })
        assertEquals(-1L, manifest.files[0].size)
        assertEquals(digest, manifest.files[1].sha256)
        assertEquals(4L, manifest.files[1].size)
        assertEquals("g", manifest.groups[0].folder)
        assertTrue(".x" in manifest.groups[0].extensions)
        assertEquals(3L, manifest.totalFileCount)
        assertEquals(-1L, manifest.knownByteCount)
        assertArrayEquals(text.toByteArray(), manifest.contract)
    }

    @Test
    fun groupFoldersSitUnderTheGroupRoot() {
        val text = """{"loose": {"Worlds": {"extensions": [".dtx"], "count": 2, "sha256": "$digest"}}}"""
        assertEquals("Game/Worlds", RetailImportManifest.parse(text.toByteArray(), "Game").groups.single().folder)
    }

    @Test
    fun errorCodesMatchTheAppleModule() {
        assertEquals((1..12).toList(), RetailImportError.entries.map { it.code })
    }
}

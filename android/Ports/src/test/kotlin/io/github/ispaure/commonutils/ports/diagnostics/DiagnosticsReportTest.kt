package io.github.ispaure.commonutils.ports.diagnostics

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.time.Instant
import java.time.ZoneOffset

class DiagnosticsReportTest {
    @get:Rule val temporary = TemporaryFolder()

    private val now = Instant.parse("2026-12-21T10:15:30Z")

    private fun report(logs: File, launches: Int = 3, tailBytes: Long = 1024) = DiagnosticsReport(
        logsDirectory = logs, exportDirectory = File(temporary.root, "export"), title = "FlatOut 2 diagnostics",
        filePrefix = "FlatOut2-diagnostics-", launches = launches, tailBytes = tailBytes,
        clock = { now }, zone = ZoneOffset.UTC)

    private fun launch(logs: File, name: String, text: String) {
        File(logs, name).mkdirs()
        File(File(logs, name), "session.log").writeText(text)
    }

    @Test fun launchFolderNames() {
        assertEquals(1766312130L, DiagnosticsReport.launchSeconds("1766312130-412"))
        for (name in listOf("1766312130", "-412", "1766312130-", "17663x2130-412", "1766312130-41a", "current"))
            assertNull(name, DiagnosticsReport.launchSeconds(name))
        val logs = temporary.newFolder("order")
        for (name in listOf("100-9", "300-1", "300-2", "200-5", "notes", "50-1")) File(logs, name).mkdirs()
        File(logs, "400-1").writeText("a file, not a launch")
        assertEquals(listOf("300-2", "300-1", "200-5", "100-9", "50-1"), DiagnosticsReport.launchFoldersNewestFirst(logs))
        assertEquals(emptyList<String>(), DiagnosticsReport.launchFoldersNewestFirst(File(logs, "missing")))
    }

    @Test fun reportText() {
        val logs = temporary.newFolder("logs")
        launch(logs, "100-1", "oldest\n")
        launch(logs, "200-1", "middle /Users/someone/x\n")
        launch(logs, "300-1", "x".repeat(2000) + "\ncut here\nlast line\n")
        File(logs, "400-1").mkdirs()   // a launch without a log is skipped
        val text = report(logs, launches = 2).text(listOf("Build 1.0 (7)", "Renderer Vulkan"),
            "  It crashed, mail me at me@example.com  ")
        assertEquals("""
            FlatOut 2 diagnostics, 2026-12-21T10:15:30Z
            Build 1.0 (7)
            Renderer Vulkan
            Player description: It crashed, mail me at <email>
            Saves and game data are not included. Paths and user names are replaced.

            ===== Launch 300-1 (1970-01-01T00:05:00Z), last part only =====
            cut here
            last line

            ===== Launch 200-1 (1970-01-01T00:03:20Z) =====
            middle /Users/<user>/x

        """.trimIndent(), text)
    }

    @Test fun noteLimitAndNoLogs() {
        val logs = temporary.newFolder("empty")
        val note = "e\u0301".repeat(1200)   // 1200 composed characters, 2400 chars
        val text = report(logs).text(emptyList(), note)
        val line = text.lines().first { it.startsWith("Player description: ") }
        assertEquals("e\u0301".repeat(1000), line.removePrefix("Player description: "))
        assertTrue(text.endsWith("\nNo launch logs found.\n"))
        assertFalse(report(logs).text(emptyList(), "   ").contains("Player description"))
    }

    @Test fun writeAndDiscard() {
        val logs = temporary.newFolder("written")
        launch(logs, "100-1", "hello\n")
        val first = report(logs).write(emptyList(), "")!!
        assertEquals("FlatOut2-diagnostics-20261221-1015.txt", first.name)
        assertTrue(first.readText().contains("===== Launch 100-1"))
        val other = File(first.parentFile, "keep.txt").apply { writeText("not a report") }
        val second = report(logs).write(emptyList(), "again")!!
        assertTrue(second.readText().contains("again"))
        report(logs).discard(second)
        assertFalse(second.exists())
        report(logs).discard(other)
        assertTrue(other.exists())
    }
}

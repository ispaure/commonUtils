package io.github.ispaure.commonutils.ports.launcher

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** The thresholds of `CULauncher` (rail from 620 pt, wide home, column limits). */
class LauncherLayoutRuleTest {
    private val rule = LauncherLayoutRule()

    @Test fun console() {
        assertFalse(rule.usesConsole(411f, 1f))      // phone, portrait
        assertFalse(rule.usesConsole(619f, 1f))
        assertTrue(rule.usesConsole(620f, 1f))
        assertTrue(rule.usesConsole(891f, 1f))       // phone, landscape
        assertFalse(rule.usesConsole(1280f, 1.3f))   // accessibility text: one column
        assertTrue(rule.usesConsole(1280f, 1.15f))
    }

    @Test fun home() {
        assertFalse(rule.homeIsWide(411f, 891f, 1f))
        assertTrue(rule.homeIsWide(620f, 900f, 1f))
        assertTrue(rule.homeIsWide(560f, 400f, 1f))  // short and fairly wide
        assertFalse(rule.homeIsWide(560f, 440f, 1f))
        assertFalse(rule.homeIsWide(530f, 300f, 1f))
        assertFalse(rule.homeIsWide(900f, 400f, 2f))
    }

    @Test fun columnWidth() {
        assertEquals(411f, rule.columnWidth(411f, 780f, rail = false, wideHome = false, fontScale = 1f), 0f)
        assertEquals(552f, rule.columnWidth(900f, 780f, rail = false, wideHome = false, fontScale = 1f), 0f)
        assertEquals(692f, rule.columnWidth(900f, 780f, rail = false, wideHome = false, fontScale = 1.5f), 0f)
        assertEquals(812f, rule.columnWidth(1200f, 780f, rail = false, wideHome = true, fontScale = 1f), 0f)
        assertEquals(1020f, rule.columnWidth(1280f, 780f, rail = true, wideHome = false, fontScale = 1f), 0f)
        assertEquals(891f, rule.columnWidth(891f, 780f, rail = true, wideHome = false, fontScale = 1f), 0f)
    }

    @Test fun backgroundFillsEveryShape() {
        for ((width, height) in listOf(2400 to 1080, 1080 to 2400, 2208 to 1840, 1000 to 1000, 700 to 1600)) {
            val (left, top, right, bottom) = rule.cover(1536, 1024, width, height).toList()
            assertTrue(left <= 0 && top <= 0 && right >= width && bottom >= height)
            assertEquals(1.5f, (right - left).toFloat() / (bottom - top), .01f)
            assertEquals(-left.toFloat(), (right - width).toFloat(), 1f)
            assertEquals(-top.toFloat(), (bottom - height).toFloat(), 1f)
        }
    }

    @Test fun categoriesKeepTheirNamesAndOrder() {
        assertEquals(listOf("Touch", "Controller", "Keyboard & mouse", "Display", "Accessibility", "Saves & Progression"),
            SettingsCategory.entries.map { it.title })
        assertEquals("Sticks, vibration and bindings", SettingsCategory.Controller.summary)
        assertEquals(SettingsCategory.entries.size, SettingsCategory.entries.map { it.titleRes }.toSet().size)
    }
}

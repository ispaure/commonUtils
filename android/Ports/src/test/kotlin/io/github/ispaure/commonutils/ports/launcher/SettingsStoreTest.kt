package io.github.ispaure.commonutils.ports.launcher

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class SettingsStoreTest {
    private class MemoryStorage(val values: MutableMap<String, Any> = mutableMapOf()) : PreferenceStorage {
        var writes = 0
        override fun get(key: String): Any? = values[key]
        override fun put(values: Map<String, Any>) {
            ++writes
            this.values.putAll(values)
        }
    }

    private val defaults = mapOf<String, Any>("DemoVibration" to true, "DemoFrameRate" to 60, "DemoLanguage" to "en",
        "DemoSensitivity" to 1.0, "DemoDeadzone" to 0.15f)

    @Test fun readsValidValuesAndDefaults() {
        val storage = MemoryStorage(mutableMapOf("DemoVibration" to false, "DemoFrameRate" to 30, "DemoSensitivity" to "1.5"))
        val store = SettingsStore("Demo", defaults, storage)
        assertEquals("DemoFrameRate", store.keyFor("FrameRate"))
        assertEquals(false, store.valueFor("DemoVibration"))
        assertEquals(30, store.valueFor("DemoFrameRate"))
        assertEquals(1.5, store.valueFor("DemoSensitivity"))
        assertEquals("en", store.valueFor("DemoLanguage"))
        assertNull(store.valueFor("DemoUnknown"))
        assertFalse(store.hasInvalidValues())
    }

    @Test fun wrongTypesAndRejectedValuesReadAsDefaults() {
        val storage = MemoryStorage(mutableMapOf("DemoFrameRate" to "sixty", "DemoSensitivity" to "fast",
            "DemoDeadzone" to 0.15, "DemoLanguage" to "xx"))
        val store = SettingsStore("Demo", defaults, storage)
        store.validator = { key, value -> key != "DemoLanguage" || value in setOf("en", "fr") }
        assertEquals(60, store.valueFor("DemoFrameRate"))
        assertEquals(1.0, store.valueFor("DemoSensitivity"))
        assertEquals(0.15f, store.valueFor("DemoDeadzone"))
        assertEquals("en", store.valueFor("DemoLanguage"))
        assertTrue(store.isInvalid("DemoLanguage"))
        assertFalse(store.isInvalid("DemoVibration"))
        assertTrue(store.hasInvalidValues())
    }

    @Test fun savesOnlyChangedKeys() {
        val storage = MemoryStorage()
        val store = SettingsStore("Demo", defaults, storage)
        val saved = defaults.keys.associateWith { store.valueFor(it)!! }
        val draft = saved.toMutableMap()
        assertFalse(store.saveDraft(draft, saved))
        assertEquals(0, storage.writes)
        draft["DemoFrameRate"] = 30
        draft["DemoSensitivity"] = 1.25
        draft["NotAnOption"] = 1
        assertTrue(store.saveDraft(draft, saved))
        assertEquals(mapOf<String, Any>("DemoFrameRate" to 30, "DemoSensitivity" to "1.25"), storage.values)
        assertEquals(1.25, store.valueFor("DemoSensitivity"))
        // Without a saved copy every option is written.
        assertTrue(store.saveDraft(draft, null))
        assertEquals(defaults.size, storage.values.size)
    }
}

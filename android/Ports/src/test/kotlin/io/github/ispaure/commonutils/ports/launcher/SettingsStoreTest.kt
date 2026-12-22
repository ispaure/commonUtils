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

    private val defaults = mapOf<String, Any>("FO2Vibration" to true, "FO2FrameRate" to 60, "FO2Language" to "en",
        "FO2Sensitivity" to 1.0, "FO2Deadzone" to 0.15f)

    @Test fun readsValidValuesAndDefaults() {
        val storage = MemoryStorage(mutableMapOf("FO2Vibration" to false, "FO2FrameRate" to 30, "FO2Sensitivity" to "1.5"))
        val store = SettingsStore("FO2", defaults, storage)
        assertEquals("FO2FrameRate", store.keyFor("FrameRate"))
        assertEquals(false, store.valueFor("FO2Vibration"))
        assertEquals(30, store.valueFor("FO2FrameRate"))
        assertEquals(1.5, store.valueFor("FO2Sensitivity"))
        assertEquals("en", store.valueFor("FO2Language"))
        assertNull(store.valueFor("FO2Unknown"))
        assertFalse(store.hasInvalidValues())
    }

    @Test fun wrongTypesAndRejectedValuesReadAsDefaults() {
        val storage = MemoryStorage(mutableMapOf("FO2FrameRate" to "sixty", "FO2Sensitivity" to "fast",
            "FO2Deadzone" to 0.15, "FO2Language" to "xx"))
        val store = SettingsStore("FO2", defaults, storage)
        store.validator = { key, value -> key != "FO2Language" || value in setOf("en", "fr") }
        assertEquals(60, store.valueFor("FO2FrameRate"))
        assertEquals(1.0, store.valueFor("FO2Sensitivity"))
        assertEquals(0.15f, store.valueFor("FO2Deadzone"))
        assertEquals("en", store.valueFor("FO2Language"))
        assertTrue(store.isInvalid("FO2Language"))
        assertFalse(store.isInvalid("FO2Vibration"))
        assertTrue(store.hasInvalidValues())
    }

    @Test fun savesOnlyChangedKeys() {
        val storage = MemoryStorage()
        val store = SettingsStore("FO2", defaults, storage)
        val saved = defaults.keys.associateWith { store.valueFor(it)!! }
        val draft = saved.toMutableMap()
        assertFalse(store.saveDraft(draft, saved))
        assertEquals(0, storage.writes)
        draft["FO2FrameRate"] = 30
        draft["FO2Sensitivity"] = 1.25
        draft["NotAnOption"] = 1
        assertTrue(store.saveDraft(draft, saved))
        assertEquals(mapOf<String, Any>("FO2FrameRate" to 30, "FO2Sensitivity" to "1.25"), storage.values)
        assertEquals(1.25, store.valueFor("FO2Sensitivity"))
        // Without a saved copy every option is written.
        assertTrue(store.saveDraft(draft, null))
        assertEquals(defaults.size, storage.values.size)
    }
}

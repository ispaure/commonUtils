package io.github.ispaure.commonutils.ports.launcher

import android.content.Context
import android.content.SharedPreferences

/** Where [SettingsStore] keeps values: Boolean, String, Int, Long or Float, by key. */
interface PreferenceStorage {
    fun get(key: String): Any?
    fun put(values: Map<String, Any>)
}

/** [PreferenceStorage] in [SharedPreferences] (written with `apply`). */
class SharedPreferencesStorage(private val preferences: SharedPreferences) : PreferenceStorage {
    override fun get(key: String): Any? = preferences.all[key]

    override fun put(values: Map<String, Any>) {
        val editor = preferences.edit()
        for ((key, value) in values) when (value) {
            is Boolean -> editor.putBoolean(key, value)
            is Int -> editor.putInt(key, value)
            is Long -> editor.putLong(key, value)
            is Float -> editor.putFloat(key, value)
            is String -> editor.putString(key, value)
            else -> throw IllegalArgumentException("Unsupported preference value for $key: $value")
        }
        editor.apply()
    }
}

/**
 * The option values the launcher edits (mirrors `CUSettingsStore`). Keys are full keys
 * (the port's prefix included, e.g. "GameFrameRate"); [defaults] holds every option with
 * its default value: Boolean, String, Int, Long, Float or Double (stored as text, since
 * SharedPreferences has no doubles). A stored value of another type, or one [validator]
 * rejects, reads as its default.
 */
class SettingsStore(
    val keyPrefix: String,
    defaults: Map<String, Any>,
    private val storage: PreferenceStorage,
) {
    /** A store in the app's default SharedPreferences file. */
    constructor(context: Context, keyPrefix: String, defaults: Map<String, Any>) : this(keyPrefix, defaults,
        SharedPreferencesStorage(context.getSharedPreferences("${context.packageName}_preferences", Context.MODE_PRIVATE)))

    val defaults: Map<String, Any> = defaults.toMap()

    /** Whether a stored value (already of the default's type) is acceptable. */
    var validator: ((key: String, value: Any) -> Boolean)? = null

    /** [keyPrefix] + [name]. */
    fun keyFor(name: String): String = keyPrefix + name

    /** The stored value when valid, else the default (null for a key without one). */
    fun valueFor(key: String): Any? = stored(key) ?: defaults[key]

    /** Whether [key] holds a stored value that reads as its default instead. */
    fun isInvalid(key: String): Boolean = storage.get(key) != null && stored(key) == null

    fun hasInvalidValues(): Boolean = defaults.keys.any(::isInvalid)

    /** Writes the keys of [draft] whose value differs from [saved]; returns whether any did. */
    fun saveDraft(draft: Map<String, Any>, saved: Map<String, Any>?): Boolean {
        val changed = defaults.keys.mapNotNull { key ->
            draft[key]?.takeIf { it != saved?.get(key) }?.let { key to encode(it) }
        }.toMap()
        if (changed.isNotEmpty()) storage.put(changed)
        return changed.isNotEmpty()
    }

    // The stored value decoded to the default's type and accepted by the validator, else null.
    private fun stored(key: String): Any? {
        val fallback = defaults[key] ?: return null
        val raw = storage.get(key) ?: return null
        val value = when (fallback) {
            is Double -> (raw as? String)?.toDoubleOrNull()
            else -> raw.takeIf { it.javaClass == fallback.javaClass }
        } ?: return null
        return value.takeIf { validator?.invoke(key, it) != false }
    }

    private fun encode(value: Any): Any = if (value is Double) value.toString() else value
}

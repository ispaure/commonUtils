package io.github.ispaure.commonutils.ports.launcher

import androidx.annotation.StringRes
import io.github.ispaure.commonutils.ports.R

/**
 * The settings categories, with the same names and order in every port (mirrors
 * `CUSettingsCategory`), so players always know where to find an option. [title] and
 * [summary] are the English texts; the launcher shows the translatable resources.
 */
enum class SettingsCategory(
    val title: String,
    val summary: String,
    @get:StringRes val titleRes: Int,
    @get:StringRes val summaryRes: Int,
) {
    Touch("Touch", "Layout, movement and aim", R.string.cu_category_touch, R.string.cu_category_touch_summary),
    Controller("Controller", "Sticks, vibration and bindings", R.string.cu_category_controller,
        R.string.cu_category_controller_summary),
    Keyboard("Keyboard & mouse", "Key bindings and mouse sensitivity", R.string.cu_category_keyboard,
        R.string.cu_category_keyboard_summary),
    Display("Display", "Picture and performance", R.string.cu_category_display, R.string.cu_category_display_summary),
    Accessibility("Accessibility", "Text, subtitles and motion", R.string.cu_category_accessibility,
        R.string.cu_category_accessibility_summary),
    Progression("Saves & Progression", "Saves and progress", R.string.cu_category_progression,
        R.string.cu_category_progression_summary),
}

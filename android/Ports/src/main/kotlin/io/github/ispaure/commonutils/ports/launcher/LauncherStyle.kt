package io.github.ispaure.commonutils.ports.launcher

import android.content.Context
import android.content.res.Configuration
import android.graphics.Typeface
import androidx.annotation.ColorInt

/** Colors for one appearance, home or pause (mirrors `CULauncherPalette`). */
data class LauncherPalette(
    @get:ColorInt val background: Int,
    /** A dark palette: light status and navigation bar icons. */
    val dark: Boolean,
    @get:ColorInt val ink: Int,
    @get:ColorInt val secondaryInk: Int,
    /** Sections, rows, the rail. */
    @get:ColorInt val surface: Int,
    val surfaceIsLight: Boolean,
    @get:ColorInt val primaryFill: Int,
    @get:ColorInt val primaryInk: Int,
    val primaryFillIsLight: Boolean,
    /** The selected rail category. */
    @get:ColorInt val selectedFill: Int,
    @get:ColorInt val selectedInk: Int,
    /** Button edges. */
    @get:ColorInt val outline: Int,
    /** The focus ring over light and over dark fills. */
    @get:ColorInt val focusOnLight: Int,
    @get:ColorInt val focusOnDark: Int,
    @get:ColorInt val sectionHeading: Int,
) {
    companion object {
        /** Neutral light colors (the iOS system palette in light mode). */
        fun light() = LauncherPalette(
            background = 0xFFF2F2F7.toInt(), dark = false, ink = 0xFF000000.toInt(), secondaryInk = 0x993C3C43.toInt(),
            surface = 0xFFFFFFFF.toInt(), surfaceIsLight = true, primaryFill = 0xFF0A63D1.toInt(),
            primaryInk = 0xFFFFFFFF.toInt(), primaryFillIsLight = false, selectedFill = 0xFF0A63D1.toInt(),
            selectedInk = 0xFFFFFFFF.toInt(), outline = 0x4A3C3C43, focusOnLight = 0xFF000000.toInt(),
            focusOnDark = 0xFFFFFFFF.toInt(), sectionHeading = 0xFF000000.toInt())

        /** Neutral dark colors (the iOS system palette in dark mode; the pause default). */
        fun dark() = LauncherPalette(
            background = 0xFF000000.toInt(), dark = true, ink = 0xFFFFFFFF.toInt(), secondaryInk = 0x99EBEBF5.toInt(),
            surface = 0xFF1C1C1E.toInt(), surfaceIsLight = false, primaryFill = 0xFF0A84FF.toInt(),
            primaryInk = 0xFFFFFFFF.toInt(), primaryFillIsLight = false, selectedFill = 0xFF0A84FF.toInt(),
            selectedInk = 0xFFFFFFFF.toInt(), outline = 0x99545458.toInt(), focusOnLight = 0xFF000000.toInt(),
            focusOnDark = 0xFFFFFFFF.toInt(), sectionHeading = 0xFFFFFFFF.toInt())
    }
}

/** The launcher's look (mirrors `CULauncherStyle`): home and pause palettes, title font, content width. */
data class LauncherStyle(
    val home: LauncherPalette,
    val pause: LauncherPalette = LauncherPalette.dark(),
    /** The home title's typeface (null: bold system font). */
    val titleTypeface: Typeface? = null,
    /** The widest the page column grows, in dp. */
    val maximumContentWidthDp: Float = 780f,
) {
    companion object {
        /** Neutral colors following the system's dark theme for home, dark for pause. */
        fun system(context: Context): LauncherStyle {
            val night = context.resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK ==
                Configuration.UI_MODE_NIGHT_YES
            return LauncherStyle(home = if (night) LauncherPalette.dark() else LauncherPalette.light())
        }
    }
}

package io.github.ispaure.commonutils.ports.launcher

import kotlin.math.ceil

/**
 * When the launcher shows the settings rail beside the page ("console") and the home
 * title beside its actions, and how wide its column grows: `CULauncherConsoleRule` and
 * `CULauncher`'s layout, in dp of the area inside the system bars and cutouts. Large
 * font scales (accessibility text sizes) always use one column.
 */
data class LauncherLayoutRule(
    /** The rail fits from this width (CULauncherConsoleRuleDefault: 620 pt). */
    val wideWidthDp: Float = 620f,
    /** The home title goes beside the actions from [wideWidthDp], or from this width when shorter than [shortHeightDp]. */
    val wideHomeShortWidthDp: Float = 540f,
    val shortHeightDp: Float = 440f,
    /** The rail's width beside the page. */
    val railWidthDp: Float = 208f,
    /** From this font scale the text counts as an accessibility size. */
    val accessibilityFontScale: Float = 1.3f,
) {
    fun isAccessibilityText(fontScale: Float): Boolean = fontScale >= accessibilityFontScale

    /** Settings show the category rail beside the page. */
    fun usesConsole(widthDp: Float, fontScale: Float): Boolean =
        !isAccessibilityText(fontScale) && widthDp >= wideWidthDp

    /** Home puts its title card beside the actions. */
    fun homeIsWide(widthDp: Float, heightDp: Float, fontScale: Float): Boolean = !isAccessibilityText(fontScale) &&
        (widthDp >= wideWidthDp || (widthDp >= wideHomeShortWidthDp && heightDp < shortHeightDp))

    /**
     * The width of the launcher's column (page, rail and 16 dp margins) in an area
     * [widthDp] wide: [maximumContentWidthDp] (plus the rail), or narrower single
     * columns (520 dp, 660 dp at accessibility sizes) unless home is wide.
     */
    fun columnWidth(widthDp: Float, maximumContentWidthDp: Float, rail: Boolean, wideHome: Boolean,
                    fontScale: Float): Float {
        val limit = when {
            rail -> maximumContentWidthDp + railWidthDp
            wideHome -> maximumContentWidthDp
            else -> minOf(maximumContentWidthDp, if (isAccessibilityText(fontScale)) 660f else 520f)
        }
        return minOf(widthDp, limit + 32f)
    }

    /** Where an image goes to fill the window with its shape kept, centered: left, top, right, bottom. */
    internal fun cover(imageWidth: Int, imageHeight: Int, width: Int, height: Int): IntArray {
        if (imageWidth <= 0 || imageHeight <= 0) return intArrayOf(0, 0, width, height)
        val scale = maxOf(width.toFloat() / imageWidth, height.toFloat() / imageHeight)
        val shownWidth = ceil(imageWidth * scale).toInt()
        val shownHeight = ceil(imageHeight * scale).toInt()
        val left = (width - shownWidth) / 2
        val top = (height - shownHeight) / 2
        return intArrayOf(left, top, left + shownWidth, top + shownHeight)
    }
}

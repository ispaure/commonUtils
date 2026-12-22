package io.github.ispaure.commonutils.ports.launcher

import android.annotation.SuppressLint
import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.util.TypedValue
import android.view.Gravity
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.annotation.DrawableRes
import io.github.ispaure.commonutils.ports.R

/** The type scale of the launcher's text (the iOS text styles it uses), in sp. */
enum class LauncherTextStyle(val sizeSp: Float, val bold: Boolean) {
    LARGE_TITLE(34f, true), HEADLINE(17f, true), BODY(17f, false), SUBHEADLINE(15f, false), FOOTNOTE(13f, false)
}

/**
 * A launcher control: a capsule button or a settings row with an optional icon,
 * subtitle, right-aligned value or chevron (the configured `UIButton` of `CULauncher`).
 * Rows are not Android-focusable: the launcher moves its own focus, drawn as a ring, so
 * controller, keyboard and touch share one focus order. [identifier] names it for
 * refocusing after a rebuild (the title by default).
 */
@SuppressLint("ViewConstructor")
class LauncherRow internal constructor(
    context: Context,
    private val palette: LauncherPalette,
    title: String,
    @DrawableRes icon: Int?,
    val primary: Boolean,
) : LinearLayout(context) {
    private val fill = GradientDrawable()
    private val density = resources.displayMetrics.density
    private var fillIsLight = if (primary) palette.primaryFillIsLight else palette.surfaceIsLight
    private var ink = if (primary) palette.primaryInk else palette.ink
    private val text = LinearLayout(context).apply { orientation = VERTICAL }
    private var iconView: ImageView? = null
    private var subtitleView: TextView? = null

    val titleView: TextView = label(context, title, LauncherTextStyle.BODY, ink).apply {
        typeface = Typeface.create(Typeface.DEFAULT, if (primary) 700 else 600, false)
    }

    var identifier: String
        get() = getTag(R.id.cu_launcher_identifier) as String
        set(value) = setTag(R.id.cu_launcher_identifier, value)

    /** Drawn with the focus ring. */
    var launcherFocused: Boolean = false
        set(value) {
            field = value
            updateStroke()
        }

    init {
        identifier = title
        orientation = HORIZONTAL
        gravity = Gravity.CENTER_VERTICAL
        minimumHeight = dp(48)
        isClickable = true
        isFocusable = false
        contentDescription = title
        fill.cornerRadius = dp(24).toFloat()
        fill.setColor(if (primary) palette.primaryFill else palette.surface)
        background = RippleDrawable(ColorStateList.valueOf(palette.ink and 0x00FFFFFF or 0x33000000), fill, null)
        setPadding(dp(16), dp(12), dp(16), dp(12))
        icon?.let { setIcon(it) }
        text.addView(titleView)
        addView(text, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f))
    }

    override fun setEnabled(enabled: Boolean) {
        super.setEnabled(enabled)
        alpha = if (enabled) 1f else 0.45f
    }

    /** The settings-row look (medium corners, clear fill); [selected] uses the selected fill. */
    fun styleAsRow(selected: Boolean, filled: Boolean = false) {
        fill.cornerRadius = dp(10).toFloat()
        fill.setColor(when {
            selected -> palette.selectedFill
            filled -> palette.surface
            else -> 0
        })
        fillIsLight = !selected && palette.surfaceIsLight
        ink = if (selected) palette.selectedInk else palette.ink
        titleView.setTextColor(ink)
        iconView?.setColorFilter(ink)
        isSelected = selected
        setPadding(dp(12), dp(8), dp(12), dp(8))
        updateStroke()
    }

    /** A second line under the title, in the secondary ink. */
    fun setSubtitle(subtitle: String?) {
        val view = subtitleView ?: label(context, "", LauncherTextStyle.SUBHEADLINE, palette.secondaryInk).also {
            subtitleView = it
            text.addView(it)
        }
        view.text = subtitle
        view.visibility = if (subtitle.isNullOrEmpty()) GONE else VISIBLE
    }

    /** A value on the right of the title line (console layout of a choice). */
    fun setTrailingValue(value: String) {
        addView(label(context, value, LauncherTextStyle.SUBHEADLINE, palette.secondaryInk).apply {
            gravity = Gravity.END
            maxWidth = (resources.displayMetrics.widthPixels * 0.46f).toInt()
            setPaddingRelative(dp(12), 0, 0, 0)
        })
    }

    /** A chevron at the end (a row that opens a page). */
    fun addChevron() {
        addView(ImageView(context).apply {
            setImageResource(R.drawable.cu_ic_forward)
            setColorFilter(palette.secondaryInk)
            importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO
        }, LayoutParams(dp(20), dp(20)).apply { marginStart = dp(8) })
    }

    /** A square 48 dp control showing only its icon (round header buttons, steppers). */
    fun makeCompact() {
        setPadding(0, 0, 0, 0)
        gravity = Gravity.CENTER
        if (iconView != null) text.visibility = GONE
        else titleView.gravity = Gravity.CENTER
        (iconView?.layoutParams as? LayoutParams)?.marginEnd = 0
        layoutParams = LayoutParams(dp(48), dp(48))
    }

    private fun setIcon(@DrawableRes icon: Int) {
        iconView = ImageView(context).apply {
            setImageResource(icon)
            setColorFilter(ink)
            importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO
        }
        addView(iconView, LayoutParams(dp(24), dp(24)).apply { marginEnd = dp(10) })
    }

    private fun updateStroke() {
        val ring = if (fillIsLight) palette.focusOnLight else palette.focusOnDark
        fill.setStroke(if (launcherFocused) dp(3) else 0, ring)
    }

    private fun dp(value: Int) = (value * density).toInt()

    internal companion object {
        /** A wrapping label in [color] at [style]. */
        fun label(context: Context, text: String, style: LauncherTextStyle, color: Int) = TextView(context).apply {
            this.text = text
            setTextColor(color)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, style.sizeSp)
            if (style.bold) setTypeface(typeface, Typeface.BOLD)
        }
    }
}

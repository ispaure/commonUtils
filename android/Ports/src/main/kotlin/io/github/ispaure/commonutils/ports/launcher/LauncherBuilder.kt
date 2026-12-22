package io.github.ispaure.commonutils.ports.launcher

import android.view.View
import android.widget.TextView
import androidx.annotation.DrawableRes
import io.github.ispaure.commonutils.ports.R
import kotlin.math.roundToLong

/**
 * Builds the rows of a launcher page (mirrors `CULauncherBuilder`). Rows go into the
 * current section, or the page itself before the first one. Every control joins the
 * focus order and keeps its identifier (the title by default) so focus survives a
 * rebuild. Labels go through [Launcher.text]. Rows edit [draft]; each change saves it
 * and calls `settingsChanged`.
 */
class LauncherBuilder internal constructor(val launcher: Launcher) {
    /** The options being edited (empty outside settings). */
    val draft: MutableMap<String, Any> get() = launcher.draft ?: mutableMapOf()

    /** Quick settings over a paused game. */
    val pause: Boolean get() = launcher.fromPause

    /** Settings show the category rail beside the page. */
    val console: Boolean get() = launcher.settingsConsole

    fun section(title: String) = launcher.beginSection(launcher.text(title))

    /** Cycles through [values] on each press, shown as "Label · Title". */
    fun choice(label: String, key: String, values: List<Any>, titles: List<String>): LauncherRow {
        require(values.isNotEmpty() && values.size == titles.size) { "choice $key needs one title per value" }
        val name = launcher.text(label)
        val shown = titles.map(launcher::text)
        val index = values.indexOf(draft[key] ?: values.first()).coerceAtLeast(0)
        val row = launcher.row("$name  ·  ${shown[index]}") { owner, _ ->
            val next = (index + 1) % values.size
            owner.draft?.set(key, values[next])
            owner.refreshAt("$name  ·  ${shown[next]}")
        }
        row.contentDescription = "$name, ${shown[index]}"
        launcher.addToPage(row)
        if (launcher.draft == null) return row
        launcher.styleActionRow(row)
        if (launcher.settingsVisible && launcher.settingsConsole && !launcher.accessibilityText) {
            // Label and value on one line, the value at the end.
            row.titleView.text = name
            row.setTrailingValue(shown[index])
        }
        return row
    }

    /** Off / On for a Boolean key. */
    fun toggle(label: String, key: String): LauncherRow = choice(label, key, listOf(false, true),
        listOf(launcher.context.getString(R.string.cu_launcher_off), launcher.context.getString(R.string.cu_launcher_on)))

    /** − and + around "Label · value suffix"; [change] receives the clamped value. */
    fun stepper(label: String, value: Double, step: Double, minimum: Double, maximum: Double, suffix: String,
                change: (Launcher, Double) -> Unit) {
        val name = launcher.text(label)
        val line = launcher.horizontal()
        line.addView(launcher.label("$name  ·  ${value.roundToLong()}$suffix", LauncherTextStyle.BODY),
            android.widget.LinearLayout.LayoutParams(0, android.widget.LinearLayout.LayoutParams.WRAP_CONTENT, 1f))
        for (increase in listOf(false, true)) {
            val verb = launcher.context.getString(if (increase) R.string.cu_launcher_increase else R.string.cu_launcher_decrease)
            val row = launcher.row(if (increase) "+" else "−") { owner, _ ->
                change(owner, (value + if (increase) step else -step).coerceIn(minimum, maximum))
            }
            row.identifier = "$verb $name"
            row.contentDescription = row.identifier
            row.isEnabled = if (increase) value < maximum else value > minimum
            row.makeCompact()
            line.addView(row, android.widget.LinearLayout.LayoutParams(launcher.dp(48), launcher.dp(48))
                .apply { marginStart = launcher.dp(8) })
        }
        launcher.addToPage(line)
    }

    /** A stepper over a fraction key shown as a percentage (default 25–250 %, steps of 10). */
    fun sensitivity(label: String, key: String, minimum: Double = 25.0, maximum: Double = 250.0, step: Double = 10.0) {
        val name = launcher.text(label)
        stepper(label, ((draft[key] as? Number)?.toDouble() ?: 0.0) * 100, step, minimum, maximum, "%") { owner, value ->
            val current = owner.draft?.get(key)
            val previous = ((current as? Number)?.toDouble() ?: 0.0) * 100
            // Keep the option's type: a Float default stays a Float.
            owner.draft?.set(key, if (current is Float) (value / 100).toFloat() else value / 100)
            val verb = owner.context.getString(if (value > previous) R.string.cu_launcher_increase else R.string.cu_launcher_decrease)
            owner.refreshAt("$verb $name")
        }
    }

    /** An action row. */
    fun button(title: String, @DrawableRes icon: Int? = null, action: (Launcher, LauncherRow) -> Unit): LauncherRow {
        val row = launcher.row(launcher.text(title), icon, action = action)
        launcher.styleActionRow(row)
        launcher.addToPage(row)
        return row
    }

    /** A capsule button, not added to the page; [primary] uses the primary fill. */
    fun capsule(title: String, @DrawableRes icon: Int? = null, primary: Boolean = false,
                action: (Launcher, LauncherRow) -> Unit): LauncherRow =
        launcher.row(launcher.text(title), icon, primary, action)

    /** Makes a custom view part of the controller and keyboard focus order (activated with A / Return). */
    fun addFocusable(view: View, identifier: String) = launcher.addFocusable(view, identifier)

    /** A row that opens a nested page with its own Back. */
    fun page(title: String, @DrawableRes icon: Int? = null, build: (LauncherBuilder) -> Unit): LauncherRow {
        val shown = launcher.text(title)
        return button(title, icon) { owner, _ -> owner.pushPage(shown, returnFocus = shown, build = build) }
            .apply { addChevron() }
    }

    /** A footnote. */
    fun note(text: String): TextView = text(text, LauncherTextStyle.FOOTNOTE)

    fun text(text: String, style: LauncherTextStyle): TextView =
        launcher.label(launcher.text(text), style).also(launcher::addToPage)

    /** A large title. */
    fun heading(text: String): TextView = text(text, LauncherTextStyle.LARGE_TITLE).apply { isAccessibilityHeading = true }

    fun addView(view: View) = launcher.addToPage(view)

    /** The live "Keyboard connected · Mouse … · Controller …" line. */
    fun inputStatus(): TextView = launcher.inputStatusLabel().also(launcher::addToPage)
}

package io.github.ispaure.commonutils.ports.launcher

import android.view.InputDevice
import android.view.View

/**
 * What a port supplies to the [Launcher] (mirrors `CULauncherDelegate`): the rows of each
 * category and optional hooks. Every method but [buildCategory] has a default.
 */
interface LauncherDelegate {
    /** The rows of one category page. */
    fun buildCategory(launcher: Launcher, category: SettingsCategory, builder: LauncherBuilder)

    /** Hide a category with nothing to show; never rename or reorder them. */
    fun showsCategory(launcher: Launcher, category: SettingsCategory): Boolean = true

    /** The subtitle under a category in the single-column index. */
    fun summaryForCategory(launcher: Launcher, category: SettingsCategory): String? =
        launcher.context.getString(category.summaryRes)

    /**
     * Before each build of the home page (also on return from a page or the folder
     * picker): update playReady, importAvailable, importMessage, homeNotices.
     */
    fun willShowHome(launcher: Launcher) = Unit

    /** Extra home actions, after Play and Import. */
    fun buildHomeActions(launcher: Launcher, builder: LauncherBuilder) = Unit

    /** After the draft is loaded from the store: add values stored elsewhere. */
    fun didLoadDraft(launcher: Launcher, draft: MutableMap<String, Any>) = Unit

    /** Save values stored elsewhere before the options; return whether something changed. */
    fun saveExtraSettings(launcher: Launcher, draft: MutableMap<String, Any>): Boolean = false

    /** Each navigation frame (live previews), before its input is handled. */
    fun navigationTick(launcher: Launcher) = Unit

    /** The navigating controller changed (rebuild per-controller rows). */
    fun controllerChanged(launcher: Launcher, device: InputDevice?) = Unit

    /** A page is about to be replaced: release page-scoped state (previews, sensors). */
    fun willRebuild(launcher: Launcher) = Unit

    /** Navigation started or stopped (Activity resumed or paused): pause page sensors. */
    fun navigationActive(launcher: Launcher, active: Boolean) = Unit

    /** After the launcher laid out its views (position custom previews). */
    fun didLayout(launcher: Launcher) = Unit

    /** Focus moved to [view]. */
    fun didFocus(launcher: Launcher, view: View?) = Unit
}

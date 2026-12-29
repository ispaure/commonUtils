package io.github.ispaure.commonutils.ports.launcher

import android.annotation.SuppressLint
import android.app.AlertDialog
import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Rect
import android.graphics.drawable.Drawable
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Build
import android.text.InputType
import android.view.Choreographer
import android.view.Gravity
import android.view.KeyEvent
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.view.ViewTreeObserver
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.window.OnBackInvokedCallback
import android.window.OnBackInvokedDispatcher
import androidx.annotation.DrawableRes
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import io.github.ispaure.commonutils.ports.R
import io.github.ispaure.commonutils.ports.TaskProgress
import io.github.ispaure.commonutils.ports.diagnostics.DiagnosticsSharing
import io.github.ispaure.commonutils.ports.input.InputDevices
import io.github.ispaure.commonutils.ports.input.InputStatusStrings
import io.github.ispaure.commonutils.ports.input.MenuEvent
import io.github.ispaure.commonutils.ports.input.MenuNavigation
import java.io.File
import kotlin.math.roundToInt

/**
 * The launcher and settings screens shared by the game ports (the Android counterpart of
 * `CULauncher`): a home screen (title card, Play, Import Game Files with progress and
 * Cancel, Settings, category shortcuts, About & Diagnostics, the connected-input line),
 * settings in the six [SettingsCategory] pages with a category rail beside the page when
 * the window is wide enough ([layoutRule]), nested pages with Back, and quick settings
 * over a paused game.
 *
 * It is operated by touch, a hardware keyboard (arrows, Enter, Escape) and a game
 * controller (D-pad or left stick, A, B) through one focus order. Set it as the
 * Activity's content, give it a [host] for folder picking, call [setNavigationActive]
 * from onResume/onPause and [close] from onDestroy. Main thread only.
 */
@SuppressLint("ViewConstructor")
class Launcher(
    context: Context,
    val store: SettingsStore,
    val style: LauncherStyle = LauncherStyle.system(context),
) : FrameLayout(context), AutoCloseable {
    var delegate: LauncherDelegate? = null
    var host: LauncherHost? = null
    var layoutRule = LauncherLayoutRule()

    // Home content.
    var gameTitle: String = context.applicationInfo.loadLabel(context.packageManager).toString()
    var coverImage: Drawable? = null
    /**
     * Art behind the home page, dimmed behind the settings and other pages and absent from
     * pause settings. It fills the window, insets included: the portrait picture in a window
     * taller than wide, the other one otherwise, or whichever is set. 0: none.
     */
    @DrawableRes var backgroundImage: Int = 0
        set(value) { field = value; invalidate() }
    @DrawableRes var portraitBackgroundImage: Int = 0
        set(value) { field = value; invalidate() }
    var playReady = true
    /** Play is disabled with a relaunch note (an applied option needs a restart). */
    var requiresRelaunch = false
    var importAvailable = false
    var importMessage: String? = null
    /** Footnotes under the home actions. */
    var homeNotices: List<String> = emptyList()
    /** Categories with a home shortcut, and their icons. */
    var homeShortcuts: List<SettingsCategory> = listOf(SettingsCategory.Progression)
    var shortcutIcons: Map<SettingsCategory, Int> = mapOf(SettingsCategory.Progression to R.drawable.cu_ic_saves)
    /** Options left out of the pause quick settings (applied only at Play). */
    var launchOnlyKeys: Set<String> = emptySet()

    /** Turns the port's English labels into shown text (its translations); identity by default. */
    var translate: (String) -> String = { it }

    // Callbacks.
    var play: (() -> Unit)? = null
    /** Leaving pause settings: `true` from Resume game, `false` from Back. */
    var dismissSettings: ((resume: Boolean) -> Unit)? = null
    var settingsChanged: (() -> Unit)? = null
    /**
     * Imports the picked tree. Do the work off the main thread, update the progress and
     * call the completion on the main thread with the message to show.
     */
    var importFolder: ((tree: Uri, progress: TaskProgress, completion: (String?) -> Unit) -> Unit)? = null
    var buildDescription: String? = null
    /** Writes a diagnostics report with the player's note; null when it failed. */
    var exportDiagnostics: ((note: String) -> File?)? = null

    // State.
    var fromPause = false
        private set
    var settingsVisible = false
        private set
    var category = SettingsCategory.entries.first()
        private set
    /** The single-column category index is showing (then [category] is not on screen). */
    var showingCategoryIndex = false
        private set
    var draft: MutableMap<String, Any>? = null
        private set
    var importProgress: TaskProgress? = null
        private set
    var focusedView: View? = null
        private set
    /** The number of pushed pages above the home or settings page. */
    val pageDepth: Int get() = pages.size
    /** The palette of the current appearance (home or pause). */
    val palette: LauncherPalette get() = if (fromPause) style.pause else style.home

    internal var settingsConsole = false
        private set
    internal val accessibilityText: Boolean get() = layoutRule.isAccessibilityText(resources.configuration.fontScale)

    private class Page(val title: String, val returnFocus: String?, val backTitle: String?,
                       val build: (LauncherBuilder) -> Unit, val keys: ((KeyEvent) -> Boolean)?)

    private val builder = LauncherBuilder(this)
    private val pages = mutableListOf<Page>()
    private val focusables = mutableListOf<View>()
    private val statusLabels = mutableListOf<TextView>()
    private val inputDevices = InputDevices(context)
    private val navigation = MenuNavigation()
    private var savedOptions: Map<String, Any>? = null
    private var invalidOptions = false
    private var settingsEntry: String? = null
    private var navigationActive = false
    private var lastFrame = 0L
    private var importLabel: TextView? = null
    private var homeLayout: LinearLayout? = null
    private var homeCover: LinearLayout? = null
    private var homeArt: ImageView? = null
    private var selectedCategoryRow: LauncherRow? = null

    private val chrome = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
    private val columns = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
    private val scroll = ScrollView(context).apply { isFillViewport = true; isFocusable = false }
    private var rail: ScrollView? = null
    private var header: LinearLayout? = null
    private var pageStack = LinearLayout(context)
    private var stack: LinearLayout = pageStack

    private val frame = object : Choreographer.FrameCallback {
        override fun doFrame(frameTimeNanos: Long) {
            if (!navigationActive) return
            // 30 frames a second, like the iOS display link.
            if (frameTimeNanos - lastFrame >= 33_000_000L) {
                lastFrame = frameTimeNanos
                navigationFrame(frameTimeNanos / 1e9)
            }
            Choreographer.getInstance().postFrameCallback(this)
        }
    }

    private val backCallback: Any? = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU)
        OnBackInvokedCallback { goBack() } else null
    private var backRegistered = false
    private var backdrop: Drawable? = null   // decoded for one window shape at a time
    private var backdropImage = 0

    init {
        setWillNotDraw(false)
        isFocusable = true
        isFocusableInTouchMode = true
        descendantFocusability = ViewGroup.FOCUS_AFTER_DESCENDANTS
        columns.addView(scroll, LinearLayout.LayoutParams(0, LayoutParams.MATCH_PARENT, 1f))
        chrome.addView(columns, LinearLayout.LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
        addView(chrome, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT, Gravity.CENTER_HORIZONTAL))
        ViewCompat.setOnApplyWindowInsetsListener(this) { view, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            val ime = insets.getInsets(WindowInsetsCompat.Type.ime())
            view.setPadding(bars.left, bars.top, bars.right, maxOf(bars.bottom, ime.bottom))
            WindowInsetsCompat.CONSUMED
        }
        navigation.shouldDispatch = { hasWindowFocus() }
        navigation.handler = ::menuEvent
        navigation.deviceChanged = { device ->
            device?.let { inputDevices.noteControllerInput(it.id) }
            delegate?.controllerChanged(this, device)
        }
        inputDevices.devicesChanged = { devices, id ->
            if (devices.controllers.none { it.id == id }) navigation.deviceRemoved(id)
            refreshStatusLabels()
        }
    }

    /** Looks up a launcher-provided or port label: [translate]. */
    fun text(english: String): String = translate(english)

    /** A wrapping label in the current palette, not added to any page (for custom rows). */
    fun label(text: String, style: LauncherTextStyle): TextView = LauncherRow.label(context, text, style, palette.ink)

    // ---------------------------------------------------------------------------------
    // Pages

    fun showHome() {
        pages.clear()
        draft = null
        savedOptions = null
        fromPause = false
        buildHome()
    }

    /** Quick settings over a paused game, with Resume game. */
    fun showPauseSettings() {
        fromPause = true
        settingsEntry = null
        openSettings(null)
    }

    /** Opens settings at [category] (null: the index, or the first category beside the rail). */
    fun openSettings(category: SettingsCategory?) {
        pages.clear()
        val loaded = mutableMapOf<String, Any>()
        for (key in store.defaults.keys) {
            if (fromPause && key in launchOnlyKeys) continue
            store.valueFor(key)?.let { loaded[key] = it }
        }
        invalidOptions = store.hasInvalidValues()
        draft = loaded
        delegate?.didLoadDraft(this, loaded)
        savedOptions = loaded.toMap()
        showingCategoryIndex = category == null
        if (category != null) this.category = category
        showSettingsAt(null)
    }

    fun showDiagnostics() {
        val entry = context.getString(R.string.cu_launcher_about)
        pushPage(entry, returnFocus = entry, focus = BACK) { page ->
            val launcher = page.launcher
            page.heading(entry)
            launcher.buildDescription?.let { page.text(it, LauncherTextStyle.BODY) }
            if (launcher.exportDiagnostics == null) return@pushPage
            page.note(context.getString(R.string.cu_launcher_diagnostics_note))
            val description = EditText(context).apply {
                hint = context.getString(R.string.cu_launcher_steps)
                contentDescription = hint
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or
                    InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
                imeOptions = EditorInfo.IME_ACTION_DONE
                setTextColor(launcher.palette.ink)
                setHintTextColor(launcher.palette.secondaryInk)
                background = launcher.rounded(launcher.palette.surface, 10)
                setPadding(dp(12), dp(10), dp(12), dp(10))
            }
            page.addView(description)
            page.addFocusable(description, context.getString(R.string.cu_launcher_steps))
            val share = page.capsule(context.getString(R.string.cu_launcher_export), R.drawable.cu_ic_share, primary = true) { owner, _ ->
                owner.endEditing()
                owner.shareDiagnostics(description.text.toString())
            }
            page.addView(share)
        }
    }

    /**
     * Pushes a page; Back returns to the current one focusing [returnFocus]. It opens on
     * [focus] (null: its first control), with [backTitle] as a text Back button (null:
     * the round Back control).
     */
    fun pushPage(title: String, returnFocus: String? = null, focus: String? = null, backTitle: String? = null,
                 build: (LauncherBuilder) -> Unit) {
        pages += Page(title, returnFocus, backTitle, build, null)
        rebuildFocusing(focus)
    }

    /**
     * Like [pushPage], with hardware key events offered to [keys] first (key capture);
     * return true when handled. Escape and Back still go back unless handled.
     */
    fun pushCapturePage(title: String, returnFocus: String? = null, build: (LauncherBuilder) -> Unit,
                        keys: (KeyEvent) -> Boolean) {
        pages += Page(title, returnFocus, null, build, keys)
        rebuildFocusing(null)
    }

    fun goBack() = goBackFocusing(null)

    /** Leaves the top pushed page focusing [identifier] (null: its returnFocus); otherwise as [goBack]. */
    fun goBackFocusing(identifier: String?) {
        val page = pages.removeLastOrNull()
        when {
            page != null -> rebuildFocusing(identifier ?: page.returnFocus)
            settingsVisible && !settingsConsole && !showingCategoryIndex && !enteredFromShortcut() -> {
                val previous = context.getString(category.titleRes)
                showingCategoryIndex = true
                showSettingsAt(previous)
            }
            fromPause && dismissSettings != null -> dismissSettings?.invoke(false)
            draft != null -> {
                val entry = settingsEntry
                showHome()
                entry?.let(::focusNamed)
            }
        }
    }

    /** Saves the draft and rebuilds the current page, keeping [identifier]'s row where it was on screen. */
    fun refreshAt(identifier: String?) {
        saveSettings()
        val old = focusables.firstOrNull { identifier != null && identifierOf(it) == identifier } ?: focusedView
        val shownAt = old?.let { windowTop(it) - windowTop(scroll) }
        val offset = scroll.scrollY
        rebuildFocusing(identifier)
        afterLayout {
            val moved = focusables.firstOrNull { identifierOf(it) == identifier }
            // Where the row now is in the page, less where it was on screen.
            val target = if (shownAt != null && moved != null)
                windowTop(moved) - windowTop(scroll) + scroll.scrollY - shownAt else offset
            scroll.scrollTo(0, target)
        }
    }

    fun saveSettings() {
        val current = draft ?: return
        var changed = delegate?.saveExtraSettings(this, current) ?: false
        changed = store.saveDraft(current, savedOptions) || changed
        savedOptions = current.toMap()
        invalidOptions = store.hasInvalidValues()
        if (changed) settingsChanged?.invoke()
    }

    /** Rebuilds the current page without saving, focusing [identifier]. */
    fun rebuildFocusing(identifier: String?) {
        val page = pages.lastOrNull()
        when {
            page != null -> {
                beginPage(centered = false)
                val back = page.backTitle?.let(::text)
                    ?: context.getString(if (page.keys != null) R.string.cu_launcher_cancel else R.string.cu_launcher_back)
                addHeader(back, textBack = page.backTitle != null || page.keys != null, about = false)
                page.build(builder)
                if (identifier != null) focusNamed(identifier) else focus(focusables.firstOrNull(), scroll = false)
            }
            draft != null -> showSettingsAt(identifier)
            else -> {
                buildHome()
                identifier?.let(::focusNamed)
            }
        }
    }

    /** Focuses the control named [identifier] (scrolled into view), else the first one. */
    fun focusNamed(identifier: String) {
        var target = focusables.firstOrNull()
        var found = false
        for (view in focusables) {
            if (identifierOf(view) != identifier) continue
            // At a stepper limit keep focus on the row: its other button.
            target = if (view.isEnabled) view else (view.parent as? ViewGroup)?.let { row ->
                (0 until row.childCount).map(row::getChildAt).firstOrNull { it in focusables && it.isEnabled }
            } ?: target
            found = true
            break
        }
        focus(target, scroll = found)
    }

    /**
     * Starts or stops controller and keyboard navigation and the 30 fps frame (status
     * lines, import progress, `navigationTick`). Call from onResume / onPause.
     */
    fun setNavigationActive(active: Boolean) {
        delegate?.navigationActive(this, active)
        if (active == navigationActive) return
        navigationActive = active
        if (active) {
            inputDevices.start()
            refreshStatusLabels()
            requestFocus()
            Choreographer.getInstance().postFrameCallback(frame)
        } else {
            Choreographer.getInstance().removeFrameCallback(frame)
            inputDevices.stop()
            navigation.reset()
        }
    }

    /** A dialog with [title], [message] and OK. */
    fun presentNotice(title: String, message: String?) {
        AlertDialog.Builder(context).setTitle(title).setMessage(message)
            .setPositiveButton(context.getString(R.string.cu_launcher_ok), null).show()
    }

    /** Stops navigation and frees its native state. */
    override fun close() {
        setNavigationActive(false)
        navigation.close()
    }

    // ---------------------------------------------------------------------------------
    // Building blocks (used by LauncherBuilder)

    internal fun row(title: String, @DrawableRes icon: Int? = null, primary: Boolean = false,
                     action: (Launcher, LauncherRow) -> Unit): LauncherRow {
        val row = LauncherRow(context, palette, title, icon, primary)
        row.setOnClickListener {
            focus(row, scroll = false)
            action(this, row)
        }
        focusables += row
        return row
    }

    internal fun addFocusable(view: View, identifier: String) {
        view.setTag(R.id.cu_launcher_identifier, identifier)
        focusables += view
    }

    internal fun addToPage(view: View) {
        stack.addView(view, LinearLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
    }

    internal fun horizontal() = LinearLayout(context).apply {
        orientation = LinearLayout.HORIZONTAL
        gravity = Gravity.CENTER_VERTICAL
    }

    internal fun styleActionRow(row: LauncherRow) = row.styleAsRow(selected = false, filled = stack === pageStack || homeLayout != null)

    internal fun beginSection(title: String) {
        val section = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            background = rounded(palette.surface, 16)
            setPadding(dp(12), dp(14), dp(12), dp(10))
            showDividers = LinearLayout.SHOW_DIVIDER_MIDDLE
            dividerDrawable = spacer(4)
        }
        section.addView(label(title, LauncherTextStyle.HEADLINE).apply {
            setTextColor(palette.sectionHeading)
            isAccessibilityHeading = true
            setPadding(0, 0, 0, dp(4))
        })
        pageStack.addView(section, LinearLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        stack = section
    }

    internal fun inputStatusLabel(): TextView = label(inputDevices.statusLine(statusStrings()), LauncherTextStyle.FOOTNOTE)
        .apply { setTextColor(palette.secondaryInk) }
        .also { statusLabels += it }

    internal fun rounded(color: Int, radiusDp: Int) = GradientDrawable().apply {
        setColor(color)
        cornerRadius = dp(radiusDp).toFloat()
    }

    internal fun dp(value: Int): Int = (value * resources.displayMetrics.density).roundToInt()

    // ---------------------------------------------------------------------------------
    // Page frame

    private fun beginPage(centered: Boolean) {
        delegate?.willRebuild(this)
        setBackgroundColor(palette.background)
        invalidate()
        header?.let(chrome::removeView)
        header = null
        rail?.let(columns::removeView)
        rail = null
        selectedCategoryRow = null
        homeLayout = null
        clipPage(true)
        homeCover = null
        homeArt = null
        importLabel = null
        settingsVisible = false
        focusedView = null
        focusables.clear()
        statusLabels.clear()
        scroll.removeAllViews()
        pageStack = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            gravity = if (centered) Gravity.CENTER_VERTICAL else Gravity.TOP
            showDividers = LinearLayout.SHOW_DIVIDER_MIDDLE
            dividerDrawable = spacer(12)
            setPadding(dp(16), dp(20), dp(16), dp(24))
        }
        stack = pageStack
        scroll.addView(pageStack, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        scroll.scrollTo(0, 0)
        updateBack()
    }

    private fun addHeader(back: String?, textBack: Boolean, about: Boolean) {
        val bar = horizontal().apply { setPadding(dp(16), dp(4), dp(16), dp(4)); minimumHeight = dp(56) }
        if (back != null) {
            val button = row(if (textBack) back else "", if (textBack) null else R.drawable.cu_ic_back) { owner, _ -> owner.goBack() }
            button.identifier = BACK
            button.contentDescription = back
            if (!textBack) button.makeCompact()
            bar.addView(button, if (textBack) wrap() else LinearLayout.LayoutParams(dp(48), dp(48)))
        }
        bar.addView(View(context), LinearLayout.LayoutParams(0, 1, 1f))
        if (fromPause) {
            val resume = row(context.getString(R.string.cu_launcher_resume)) { owner, _ -> owner.dismissSettings?.invoke(true) }
            resume.styleAsRow(selected = false)
            bar.addView(resume, wrap())
        }
        if (about) {
            val info = row("", R.drawable.cu_ic_info) { owner, _ -> owner.showDiagnostics() }
            info.identifier = context.getString(R.string.cu_launcher_about)
            info.contentDescription = info.identifier
            info.makeCompact()
            bar.addView(info, LinearLayout.LayoutParams(dp(48), dp(48)).apply { marginStart = dp(8) })
        }
        header = bar
        chrome.addView(bar, 0, LinearLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
    }

    // ---------------------------------------------------------------------------------
    // Home

    // A home card longer than the window runs off its edge, over the art, instead of ending at the insets.
    private fun clipPage(clip: Boolean) {
        clipToPadding = clip
        for (group in arrayOf(this, chrome, columns)) group.clipChildren = clip
    }

    // Text of the home page outside its cards: a glow in the background's color keeps it apart from the art.
    private fun liftHomeText(actions: LinearLayout) {
        for (index in 0 until actions.childCount) {
            (actions.getChildAt(index) as? TextView)?.setShadowLayer(dp(4).toFloat(), 0f, 0f, palette.background)
        }
    }

    private fun buildHome() {
        delegate?.willShowHome(this)
        beginPage(centered = true)
        val identity = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
        identity.addView(View(context).apply { background = rounded(palette.sectionHeading, 2) },
            LinearLayout.LayoutParams(dp(28), dp(4)).apply { bottomMargin = dp(10) })
        identity.addView(label(gameTitle, LauncherTextStyle.LARGE_TITLE).apply {
            textSize = 38f
            style.titleTypeface?.let { typeface = it }
            isAccessibilityHeading = true
        })
        coverImage?.let { image ->
            homeArt = ImageView(context).apply { setImageDrawable(image); scaleType = ImageView.ScaleType.FIT_START }
            identity.addView(homeArt, LinearLayout.LayoutParams(dp(80), dp(80)).apply { topMargin = dp(10) })
        }
        val cover = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_VERTICAL
            background = rounded(palette.surface, 22)
            addView(identity, LinearLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        }
        homeCover = cover
        val actions = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            showDividers = LinearLayout.SHOW_DIVIDER_MIDDLE
            dividerDrawable = spacer(10)
        }
        val layout = LinearLayout(context).apply {
            addView(cover)
            addView(actions)
        }
        homeLayout = layout
        clipPage(false)
        pageStack.addView(layout, LinearLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        stack = actions
        val progress = importProgress
        if (progress != null) {
            importLabel = label(context.getString(R.string.cu_launcher_preparing_import), LauncherTextStyle.BODY).apply {
                accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
            }.also(::addToPage)
            val cancel = context.getString(R.string.cu_launcher_cancel_import)
            addToPage(row(cancel, R.drawable.cu_ic_close) { owner, button ->
                owner.importProgress?.cancel()
                button.isEnabled = false
            })
            liftHomeText(actions)
            applyLayout()
            focusNamed(cancel)
            return
        }
        val playTitle = context.getString(R.string.cu_launcher_play)
        val importTitle = context.getString(R.string.cu_launcher_import)
        val settingsTitle = context.getString(R.string.cu_launcher_settings)
        val play = row(playTitle, R.drawable.cu_ic_play, primary = playReady) { owner, _ -> owner.play?.invoke() }
        play.minimumHeight = dp(54)
        addToPage(play)
        if (importAvailable && !requiresRelaunch) {
            addToPage(row(importTitle, R.drawable.cu_ic_folder, primary = !playReady) { owner, _ -> owner.chooseGameFolder() })
            importMessage?.let { addToPage(label(it, LauncherTextStyle.BODY)) }
        }
        delegate?.buildHomeActions(this, builder)
        val links = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            background = rounded(palette.surface, 16)
            setPadding(dp(6), dp(4), dp(6), dp(4))
        }
        addToPage(links)
        stack = links
        addToPage(row(settingsTitle, R.drawable.cu_ic_settings) { owner, button ->
            owner.settingsEntry = button.identifier
            owner.openSettings(null)
        }.apply { styleAsRow(selected = false) })
        for (shortcut in homeShortcuts) {
            if (!showsCategory(shortcut)) continue
            val name = context.getString(shortcut.titleRes)
            addToPage(row(name, shortcutIcons[shortcut]) { owner, _ ->
                owner.settingsEntry = name
                owner.openSettings(shortcut)
            }.apply { styleAsRow(selected = false) })
        }
        addToPage(row(context.getString(R.string.cu_launcher_about), R.drawable.cu_ic_info) { owner, _ ->
            owner.showDiagnostics()
        }.apply { styleAsRow(selected = false) })
        stack = actions
        builder.inputStatus()
        for (notice in homeNotices) addToPage(label(notice, LauncherTextStyle.FOOTNOTE))
        play.isEnabled = playReady && !requiresRelaunch
        if (requiresRelaunch) addToPage(label(context.getString(R.string.cu_launcher_relaunch), LauncherTextStyle.FOOTNOTE))
        liftHomeText(actions)
        applyLayout()
        focusNamed(when {
            play.isEnabled -> playTitle
            requiresRelaunch || !importAvailable -> settingsTitle
            else -> importTitle
        })
    }

    private fun chooseGameFolder() {
        val picker = host ?: return
        if (importProgress != null || importFolder == null) return
        picker.pickFolder { tree ->
            val handler = importFolder
            if (tree == null || handler == null) {
                importMessage = context.getString(R.string.cu_launcher_import_cancelled)
                buildHome()
                return@pickFolder
            }
            val progress = TaskProgress().apply { description = context.getString(R.string.cu_launcher_opening_folder) }
            importProgress = progress
            buildHome()
            handler(tree, progress) { message ->
                importProgress = null
                importMessage = message
                showHome()
                // The iOS announcement; Android 16 prefers live regions, but the label is new here.
                @Suppress("DEPRECATION") message?.let(::announceForAccessibility)
            }
        }
    }

    private fun shareDiagnostics(note: String) {
        val report = exportDiagnostics?.invoke(note)
        if (report == null) {
            presentNotice(context.getString(R.string.cu_launcher_export_failed),
                context.getString(R.string.cu_launcher_export_failed_message))
            return
        }
        DiagnosticsSharing.share(context, report)
    }

    // ---------------------------------------------------------------------------------
    // Settings

    private fun showsCategory(category: SettingsCategory) = delegate?.showsCategory(this, category) != false

    private fun visibleCategories() = SettingsCategory.entries.filter(::showsCategory)

    private fun enteredFromShortcut() = settingsEntry != null && settingsEntry != context.getString(R.string.cu_launcher_settings)

    private fun showSettingsAt(requestedFocus: String?) {
        val railOffset = rail?.scrollY ?: 0
        beginPage(centered = false)
        settingsVisible = true
        settingsConsole = usesConsole()
        val visible = visibleCategories()
        if (settingsConsole && showingCategoryIndex) {
            // The rail always has a selected category.
            showingCategoryIndex = false
            category = visible.first()
        }
        if (category !in visible) category = visible.first()
        val index = showingCategoryIndex
        val back = context.getString(when {
            !settingsConsole && !index && !enteredFromShortcut() -> R.string.cu_launcher_settings
            fromPause -> R.string.cu_launcher_back
            else -> R.string.cu_launcher_launcher
        })
        addHeader(back, textBack = false, about = true)
        val settingsTitle = context.getString(if (fromPause) R.string.cu_launcher_quick_settings else R.string.cu_launcher_settings)
        val title = if (index) settingsTitle else context.getString(category.titleRes)
        addToPage(label(title, LauncherTextStyle.LARGE_TITLE).apply { isAccessibilityHeading = true })
        if (invalidOptions) addToPage(label(context.getString(R.string.cu_launcher_invalid_options), LauncherTextStyle.FOOTNOTE))
        if (index || settingsConsole) addCategoryPicker(settingsConsole, visible, settingsTitle)
        applyLayout()
        if (index) {
            focusNamed(requestedFocus ?: context.getString(visible.first().titleRes))
            return
        }
        val categoryStart = focusables.size
        delegate?.buildCategory(this, category, builder)
        val focus = requestedFocus ?: selectedCategoryRow?.identifier ?: focusables.getOrNull(categoryStart)?.let(::identifierOf)
        rail?.let { pane -> afterLayout { pane.scrollTo(0, railOffset) } }
        focus?.let(::focusNamed) ?: focus(focusables.firstOrNull(), scroll = false)
    }

    private fun addCategoryPicker(console: Boolean, visible: List<SettingsCategory>, heading: String) {
        val container = if (console) LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            background = rounded(palette.surface, 16)
            setPadding(dp(8), dp(8), dp(8), dp(8))
            showDividers = LinearLayout.SHOW_DIVIDER_MIDDLE
            dividerDrawable = spacer(4)
        } else pageStack
        if (console) {
            val content = LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(dp(16), dp(20), dp(8), dp(16))
                addView(label(heading, LauncherTextStyle.LARGE_TITLE).apply { isAccessibilityHeading = true },
                    LinearLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply { bottomMargin = dp(12) })
                addView(container)
            }
            rail = ScrollView(context).apply {
                isFocusable = false
                addView(content)
            }
            columns.addView(rail, 0, LinearLayout.LayoutParams(dp(layoutRule.railWidthDp.roundToInt()), LayoutParams.MATCH_PARENT))
        }
        for (item in visible) {
            val title = context.getString(item.titleRes)
            val row = row(title) { owner, _ ->
                owner.category = item
                owner.showingCategoryIndex = false
                owner.showSettingsAt(if (console) title else null)
            }
            val selected = console && item == category
            row.styleAsRow(selected, filled = !console)
            if (selected) selectedCategoryRow = row
            if (!console) {
                val summary = delegate?.summaryForCategory(this, item) ?: context.getString(item.summaryRes)
                row.setSubtitle(summary)
                row.addChevron()
                row.setPadding(dp(14), dp(10), dp(14), dp(10))
            }
            container.addView(row, LinearLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        }
    }

    // ---------------------------------------------------------------------------------
    // Layout

    private fun areaDp(): Pair<Float, Float> {
        val density = resources.displayMetrics.density
        val width = (if (width > 0) width - paddingLeft - paddingRight else resources.displayMetrics.widthPixels) / density
        val height = (if (height > 0) height - paddingTop - paddingBottom else resources.displayMetrics.heightPixels) / density
        return width to height
    }

    private fun usesConsole(): Boolean = layoutRule.usesConsole(areaDp().first, resources.configuration.fontScale)

    // Column width, home orientation and cover size for the current area.
    private fun applyLayout() {
        val (width, height) = areaDp()
        val scale = resources.configuration.fontScale
        val wideHome = homeLayout != null && layoutRule.homeIsWide(width, height, scale)
        homeLayout?.let { layout ->
            layout.orientation = if (wideHome) LinearLayout.HORIZONTAL else LinearLayout.VERTICAL
            layout.gravity = Gravity.CENTER_VERTICAL
            val gap = dp(20)
            for (index in 0 until layout.childCount) {
                layout.getChildAt(index).layoutParams = if (wideHome)
                    LinearLayout.LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { if (index > 0) marginStart = gap }
                else LinearLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply { if (index > 0) topMargin = gap }
            }
        }
        homeCover?.apply {
            minimumHeight = dp(if (wideHome) 232 else 104)
            val margin = if (wideHome) dp(26) else dp(16)
            setPadding(if (wideHome) dp(26) else dp(20), margin, if (wideHome) dp(26) else dp(20), margin)
        }
        homeArt?.visibility = if (accessibilityText) View.GONE else View.VISIBLE
        val column = layoutRule.columnWidth(width, style.maximumContentWidthDp, rail != null, wideHome, scale)
        chrome.layoutParams = (chrome.layoutParams as LayoutParams).apply {
            this.width = (column * resources.displayMetrics.density).roundToInt()
        }
    }

    override fun onSizeChanged(w: Int, h: Int, oldw: Int, oldh: Int) {
        super.onSizeChanged(w, h, oldw, oldh)
        post {
            if (settingsVisible && pages.isEmpty() && usesConsole() != settingsConsole) {
                // The window crossed the rail width: rebuild, keeping the focused row.
                val focus = focusedView?.let(::identifierOf)
                if (showingCategoryIndex) visibleCategories().firstOrNull { context.getString(it.titleRes) == focus }?.let {
                    category = it
                    showingCategoryIndex = false
                }
                showSettingsAt(focus)
            } else {
                applyLayout()
                focusedView?.let { afterLayout { scrollIntoView(it) } }
            }
        }
    }

    // Over the background color and under the pages, which the insets keep inside the window.
    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        val image = if (fromPause) 0 else if (height > width) portraitBackgroundImage.takeIf { it != 0 } ?: backgroundImage
            else backgroundImage.takeIf { it != 0 } ?: portraitBackgroundImage
        if (image != backdropImage) {
            backdropImage = image
            backdrop = if (image == 0) null else context.getDrawable(image)
        }
        val art = backdrop ?: return
        art.bounds = layoutRule.cover(art.intrinsicWidth, art.intrinsicHeight, width, height).let { Rect(it[0], it[1], it[2], it[3]) }
        art.alpha = if (homeLayout != null) 178 else 51   // headings outside the home page stand on it
        art.draw(canvas)
    }

    override fun onLayout(changed: Boolean, left: Int, top: Int, right: Int, bottom: Int) {
        super.onLayout(changed, left, top, right, bottom)
        delegate?.didLayout(this)
    }

    // ---------------------------------------------------------------------------------
    // Focus and input

    private fun focus(view: View?, scroll: Boolean) {
        val previous = focusedView
        focusedView = view
        (previous as? LauncherRow)?.launcherFocused = false
        (view as? LauncherRow)?.launcherFocused = true
        delegate?.didFocus(this, view)
        if (view != null && scroll) afterLayout { scrollIntoView(view) }
    }

    private fun scrollIntoView(view: View) {
        if (!view.isAttachedToWindow) return
        val margin = dp(6)
        view.requestRectangleOnScreen(Rect(0, -margin, view.width, view.height + margin), true)
    }

    private fun stepFocus(direction: Int) {
        val available = focusables.filter { it.isEnabled && it.isShown }
        if (available.isEmpty()) return
        val current = available.indexOf(focusedView)
        val next = if (current < 0) 0 else (current + direction).coerceIn(0, available.size - 1)
        focus(available[next], scroll = true)
    }

    private fun stepHorizontal(direction: Int) {
        val pane = rail
        val focused = focusedView
        if (pane != null && focused != null) {
            if (direction < 0 && isInside(focused, scroll)) return focus(selectedCategoryRow, scroll = true)
            if (direction > 0 && isInside(focused, pane)) {
                focusables.firstOrNull { it.isEnabled && isInside(it, scroll) }?.let { return focus(it, scroll = true) }
            }
        }
        stepFocus(direction)
    }

    private fun activateFocused() {
        val view = focusedView?.takeIf { it.isEnabled } ?: return
        if (view is EditText) {
            view.requestFocus()
            context.getSystemService(InputMethodManager::class.java)?.showSoftInput(view, 0)
        } else {
            view.performClick()
        }
    }

    private fun menuEvent(event: Int) {
        when {
            event and MenuEvent.BACK != 0 -> goBack()
            event and MenuEvent.ACTIVATE != 0 -> activateFocused()
            event and MenuEvent.UP != 0 -> stepFocus(-1)
            event and MenuEvent.DOWN != 0 -> stepFocus(1)
            event and MenuEvent.LEFT != 0 -> stepHorizontal(-1)
            event and MenuEvent.RIGHT != 0 -> stepHorizontal(1)
        }
    }

    // Status lines, import progress, the delegate's previews, then held-input repeats.
    private fun navigationFrame(now: Double) {
        val progress = importProgress
        val status = importLabel
        if (progress != null && status != null) {
            val text = if (progress.isCancelled) context.getString(R.string.cu_launcher_cancelling_import)
                else "${progress.description.orEmpty()} · ${(progress.fraction * 100).roundToInt()}%"
            if (status.text.toString() != text) status.text = text
        }
        delegate?.navigationTick(this)
        navigation.tick(now)
    }

    private fun refreshStatusLabels() {
        if (statusLabels.isEmpty()) return
        val line = inputDevices.statusLine(statusStrings())
        for (label in statusLabels) if (label.text.toString() != line) label.text = line
    }

    private fun statusStrings() = InputStatusStrings.from(resources)

    override fun dispatchKeyEvent(event: KeyEvent): Boolean {
        val page = pages.lastOrNull()
        if (page?.keys?.invoke(event) == true) return true
        val editor = findFocus() as? EditText
        val controller = MenuNavigation.isController(event.device)
        if (editor != null && !controller) {
            if (event.keyCode == KeyEvent.KEYCODE_ESCAPE || event.keyCode == KeyEvent.KEYCODE_BACK) {
                if (event.action == KeyEvent.ACTION_UP) endEditing()
                return true
            }
            return super.dispatchKeyEvent(event)
        }
        if (editor != null) endEditing()
        // System Back leaves the app from home.
        if (event.keyCode == KeyEvent.KEYCODE_BACK && !canGoBack()) return super.dispatchKeyEvent(event)
        return navigation.onKeyEvent(event) || super.dispatchKeyEvent(event)
    }

    override fun dispatchGenericMotionEvent(event: MotionEvent): Boolean =
        navigation.onMotionEvent(event) || super.dispatchGenericMotionEvent(event)

    override fun onAttachedToWindow() {
        super.onAttachedToWindow()
        updateBack()
    }

    override fun onDetachedFromWindow() {
        setBack(false)
        super.onDetachedFromWindow()
    }

    private fun endEditing() {
        val editor = findFocus() as? EditText ?: return
        context.getSystemService(InputMethodManager::class.java)?.hideSoftInputFromWindow(editor.windowToken, 0)
        editor.clearFocus()
        requestFocus()
    }

    private fun canGoBack() = pages.isNotEmpty() || draft != null

    // Predictive back (API 33+, when the app opts in) reaches the launcher only while it can go back.
    private fun updateBack() = setBack(canGoBack())

    private fun setBack(wanted: Boolean) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) return
        val dispatcher = findOnBackInvokedDispatcher() ?: return
        val callback = backCallback as OnBackInvokedCallback
        if (wanted && !backRegistered) dispatcher.registerOnBackInvokedCallback(OnBackInvokedDispatcher.PRIORITY_DEFAULT, callback)
        if (!wanted && backRegistered) dispatcher.unregisterOnBackInvokedCallback(callback)
        backRegistered = wanted
    }

    // ---------------------------------------------------------------------------------
    // Helpers

    private fun identifierOf(view: View): String? = view.getTag(R.id.cu_launcher_identifier) as? String

    private fun isInside(view: View, ancestor: View): Boolean {
        var parent = view.parent
        while (parent is View) {
            if (parent === ancestor) return true
            parent = parent.parent
        }
        return false
    }

    private fun windowTop(view: View): Int = IntArray(2).also(view::getLocationInWindow)[1]

    // Runs `action` once the pending layout pass has finished.
    private fun afterLayout(action: () -> Unit) {
        viewTreeObserver.addOnPreDrawListener(object : ViewTreeObserver.OnPreDrawListener {
            override fun onPreDraw(): Boolean {
                viewTreeObserver.removeOnPreDrawListener(this)
                action()
                return true
            }
        })
        invalidate()
    }

    private fun spacer(heightDp: Int) = GradientDrawable().apply {
        setColor(Color.TRANSPARENT)
        setSize(1, dp(heightDp))
    }

    private fun wrap() = LinearLayout.LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT)

    private companion object {
        /** The Back control's identifier on every page (iOS: "Back"). */
        const val BACK = "Back"
    }
}

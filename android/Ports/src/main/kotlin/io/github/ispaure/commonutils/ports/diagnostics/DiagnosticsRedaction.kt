package io.github.ispaure.commonutils.ports.diagnostics

import android.content.Context
import java.io.File

/**
 * Redaction of diagnostics text: the rules of `CUDiagRedaction` (ports/Diagnostics) in
 * Kotlin, for text the journal does not write itself (session logs, the player's note).
 * Mirrors `CUDiagnosticsRedaction`. Rules apply in this order: [literals] (in order),
 * app containers, Simulator devices, `/Users/<name>`, [digitRules], e-mail addresses; a
 * null replacement turns that rule off.
 *
 * The journal ([Diagnostics.start]) receives [literals] and applies the C defaults for
 * the other rules.
 */
data class DiagnosticsRedaction(
    /** Exact text replaced wherever it occurs (app and home folders). */
    val literals: List<Pair<String, String>> = emptyList(),
    /** A path ending in `/Application/<UUID>` or `/AppGroup/<UUID>`, from its start. */
    val containerReplacement: String? = "<container>",
    /** `Devices/<UUID>` → `Devices/<device>`. */
    val simulatorDeviceReplacement: String? = "<device>",
    /** `/Users/<name>` → `/Users/<user>` (`/Users/Shared` stays). */
    val userNameReplacement: String? = "<user>",
    /** `name@domain.tld` → `<email>`, unless the token ends in one of [fileExtensions]. */
    val emailReplacement: String? = "<email>",
    val fileExtensions: List<String> = DEFAULT_FILE_EXTENSIONS,
    val digitRules: List<DigitRule> = emptyList(),
) {
    /**
     * A run of exactly [length] digits starting with [prefix] and not part of a longer
     * number, e.g. `DigitRule("7656119", 17, "<steam id>")` for 64-bit Steam IDs.
     */
    data class DigitRule(val prefix: String, val length: Int, val replacement: String)

    fun redact(text: String): String {
        var result = text
        for ((literal, replacement) in literals) if (literal.isNotEmpty()) result = result.replace(literal, replacement)
        val out = StringBuilder(result)
        containerReplacement?.let { redactContainers(out, it) }
        simulatorDeviceReplacement?.let { redactDevices(out, it) }
        userNameReplacement?.let { redactUsers(out, it) }
        for (rule in digitRules) redactDigits(out, rule)
        emailReplacement?.let { redactEmails(out, it) }
        return out.toString()
    }

    private fun redactContainers(text: StringBuilder, with: String) {
        for (marker in listOf("/Application/", "/AppGroup/")) {
            var p = text.indexOf(marker)
            while (p >= 0) {
                val uuid = p + marker.length
                if (!uuidAt(text, uuid)) {
                    p = text.indexOf(marker, p + 1)
                    continue
                }
                var start = p
                while (start > 0 && !pathStop(text[start - 1])) --start
                text.replace(start, uuid + 36, with)
                p = text.indexOf(marker, start + maxOf(with.length, 1))
            }
        }
    }

    private fun redactDevices(text: StringBuilder, with: String) {
        var p = text.indexOf("Devices/")
        while (p >= 0) {
            val uuid = p + 8
            if (uuidAt(text, uuid)) {
                text.replace(uuid, uuid + 36, with)
                p = text.indexOf("Devices/", uuid + maxOf(with.length, 1))
            } else {
                p = text.indexOf("Devices/", p + 1)
            }
        }
    }

    private fun redactUsers(text: StringBuilder, with: String) {
        var p = text.indexOf("/Users/")
        while (p >= 0) {
            val name = p + 7
            var end = name
            while (end < text.length && text[end] != '/' && text[end] != ':' && !pathStop(text[end])) ++end
            val user = text.substring(name, end)
            if (user.isEmpty() || user == "Shared" || user == with) {
                p = text.indexOf("/Users/", name)
                continue
            }
            text.replace(name, end, with)
            p = text.indexOf("/Users/", name + with.length)
        }
    }

    private fun redactDigits(text: StringBuilder, rule: DigitRule) {
        if (rule.length <= 0) return
        var p = 0
        while (p < text.length) {
            if (!text.startsWith(rule.prefix, p) || !isDigit(text[p]) || (p > 0 && isDigit(text[p - 1]))) {
                ++p
                continue
            }
            var n = 0
            while (p + n < text.length && isDigit(text[p + n])) ++n
            if (n != rule.length) {
                p += n
                continue
            }
            text.replace(p, p + n, rule.replacement)
            p += maxOf(rule.replacement.length, 1)
        }
    }

    private fun redactEmails(text: StringBuilder, with: String) {
        var at = text.indexOf("@")
        while (at >= 0) {
            var start = at
            while (start > 0 && (isAlnum(text[start - 1]) || text[start - 1] in "._%+-")) --start
            var end = at + 1
            while (end < text.length && (isAlnum(text[end]) || text[end] == '.' || text[end] == '-')) ++end
            while (end > at + 1 && (text[end - 1] == '.' || text[end - 1] == '-')) --end   // sentence punctuation
            val dot = text.indexOf(".", at).takeIf { it in 0 until end } ?: -1
            if (start < at && dot > at + 1 && dot + 1 < end && !isFileName(text.substring(at + 1, end))) {
                text.replace(start, end, with)
                at = text.indexOf("@", start + maxOf(with.length, 1))
            } else {
                at = text.indexOf("@", at + 1)
            }
        }
    }

    private fun isFileName(domain: String): Boolean =
        fileExtensions.any { it.isNotEmpty() && domain.length > it.length && domain.endsWith(it, ignoreCase = true) }

    companion object {
        /** `CUDiagDefaultFileExtensions`. */
        val DEFAULT_FILE_EXTENSIONS = listOf(".png", ".jpg", ".jpeg", ".gif", ".tga", ".txt", ".cfg", ".ini", ".sav",
            ".so", ".dylib", ".plist", ".log", ".json", ".dat", ".pak", ".zip")

        /**
         * The defaults (`+[CUDiagnosticsRedaction defaultRedaction]`): [app] → `<app>`, each
         * of [home] → `<home>`, then the C defaults.
         */
        fun defaults(app: String?, home: List<String>): DiagnosticsRedaction = DiagnosticsRedaction(
            literals = buildList {
                if (app != null && app.length > 1) add(app to "<app>")
                for (folder in home) if (folder.length > 1) add(folder to "<home>")
            })

        /**
         * [defaults] for this app: its installation folder → `<app>`; its data folders
         * (`/data/user/<n>/<package>`, `/data/data/<package>`, external app storage) → `<home>`.
         */
        fun forContext(context: Context): DiagnosticsRedaction {
            val info = context.applicationInfo
            val home = listOfNotNull(info.dataDir, "/data/data/${context.packageName}",
                context.getExternalFilesDir(null)?.parentFile?.path)
            return defaults(info.sourceDir?.let { File(it).parent }, home.distinct())
        }

        // C isspace() in the "C" locale, quotes and "(".
        private fun pathStop(c: Char) = c in " \t\n\u000B\u000C\r\"'("
        private fun isDigit(c: Char) = c in '0'..'9'
        private fun isHex(c: Char) = isDigit(c) || c in 'a'..'f' || c in 'A'..'F'
        private fun isAlnum(c: Char) = isDigit(c) || c in 'a'..'z' || c in 'A'..'Z'

        // 8-4-4-4-12 hexadecimal digits, not followed by another digit or '-'.
        private fun uuidAt(text: CharSequence, at: Int): Boolean {
            var p = at
            for ((group, length) in listOf(8, 4, 4, 4, 12).withIndex()) {
                repeat(length) { if (p >= text.length || !isHex(text[p++])) return false }
                if (group < 4 && (p >= text.length || text[p++] != '-')) return false
            }
            return p >= text.length || (!isHex(text[p]) && text[p] != '-')
        }
    }
}

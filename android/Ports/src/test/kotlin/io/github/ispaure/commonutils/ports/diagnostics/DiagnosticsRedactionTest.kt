package io.github.ispaure.commonutils.ports.diagnostics

import io.github.ispaure.commonutils.ports.diagnostics.DiagnosticsRedaction.DigitRule
import org.junit.Assert.assertEquals
import org.junit.Test

/** The cases of `ports/Diagnostics/tests/test_diagnostics_core.c`, plus the Android rules. */
class DiagnosticsRedactionTest {
    private val uuid = "0A1B2C3D-4E5F-6071-8293-A4B5C6D7E8F9"

    @Test fun defaults() {
        val rules = DiagnosticsRedaction()
        fun check(input: String, expected: String) = assertEquals(expected, rules.redact(input))
        check("open /private/var/mobile/Containers/Data/Application/$uuid/Documents/x.sav failed",
            "open <container>/Documents/x.sav failed")
        check("\"/var/containers/Bundle/Application/${uuid.lowercase()}/App.app\"", "\"<container>/App.app\"")
        check("(/private/var/mobile/Containers/Shared/AppGroup/$uuid/x)", "(<container>/x)")
        check("/Users/marca/Library/Developer/CoreSimulator/Devices/$uuid/data",
            "/Users/<user>/Library/Developer/CoreSimulator/Devices/<device>/data")
        check("/Users/Shared/file and /Users/<user>/x", "/Users/Shared/file and /Users/<user>/x")
        check("mail me at first.last+tag@example.co.uk.", "mail me at <email>.")
        check("loaded Icon@2x.png and Portal2@2x", "loaded Icon@2x.png and Portal2@2x")
        check("not a uuid /Application/1234-5678/", "not a uuid /Application/1234-5678/")
        check("steam 76561197960287930", "steam 76561197960287930")
    }

    @Test fun portal2Rules() {
        val rules = DiagnosticsRedaction(
            literals = listOf("/var/mobile/Containers/Data/Application/$uuid" to "~"),
            containerReplacement = "<app>",
            simulatorDeviceReplacement = null,
            userNameReplacement = "~",
            fileExtensions = listOf(".png", ".vtf", ".bsp"),
            digitRules = listOf(DigitRule("7656119", 17, "<steam id>")),
        )
        fun check(input: String, expected: String) = assertEquals(expected, rules.redact(input))
        check("/var/mobile/Containers/Data/Application/$uuid/Documents/game", "~/Documents/game")
        check("/private/var/containers/Bundle/Application/0A1B2C3D-4E5F-6071-8293-A4B5C6D7E8F0/P.app", "<app>/P.app")
        check("user 76561197960287930 and 176561197960287930 and 7656119796028793",
            "user <steam id> and 176561197960287930 and 7656119796028793")
        check("/Users/marca/x /Users/~/y", "/Users/~/x /Users/~/y")
        check("map@x.bsp a@b.cd", "map@x.bsp <email>")
    }

    @Test fun androidDefaults() {
        val rules = DiagnosticsRedaction.defaults(
            app = "/data/app/~~Xy==/io.example.game-Ab==",
            home = listOf("/data/user/0/io.example.game", "/data/data/io.example.game"),
        )
        assertEquals("load <app>/base.apk and <home>/files/x.sav, <home>/cache",
            rules.redact("load /data/app/~~Xy==/io.example.game-Ab==/base.apk and /data/user/0/io.example.game/files/x.sav, " +
                "/data/data/io.example.game/cache"))
    }
}

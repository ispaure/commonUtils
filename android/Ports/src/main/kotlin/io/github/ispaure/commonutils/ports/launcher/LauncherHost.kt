package io.github.ispaure.commonutils.ports.launcher

import android.app.Activity
import android.content.Intent
import android.net.Uri

/**
 * What the [Launcher] asks of its Activity: picking the installation folder for Import
 * Game Files (`Intent.ACTION_OPEN_DOCUMENT_TREE`; iOS presents its own picker). An
 * AndroidX Activity implements it with `registerForActivityResult(OpenDocumentTree())`;
 * a framework Activity uses [ActivityFolderPicker].
 */
fun interface LauncherHost {
    /** Lets the player pick a folder; [result] gets its tree URI, or null when cancelled. */
    fun pickFolder(result: (Uri?) -> Unit)
}

/**
 * [LauncherHost] for a framework [Activity]: starts the tree picker and expects the
 * Activity to forward `onActivityResult` to [onActivityResult].
 */
class ActivityFolderPicker(private val activity: Activity, private val requestCode: Int = REQUEST_CODE) : LauncherHost {
    private var pending: ((Uri?) -> Unit)? = null

    override fun pickFolder(result: (Uri?) -> Unit) {
        pending = result
        @Suppress("DEPRECATION")   // the framework Activity's only result API
        activity.startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT_TREE), requestCode)
    }

    /** Call from `Activity.onActivityResult`; returns whether the result was the picker's. */
    fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?): Boolean {
        if (requestCode != this.requestCode) return false
        val result = pending
        pending = null
        result?.invoke(data?.data.takeIf { resultCode == Activity.RESULT_OK })
        return true
    }

    companion object {
        const val REQUEST_CODE = 0x4355   // "CU"
    }
}

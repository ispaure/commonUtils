package io.github.ispaure.commonutils.ports.diagnostics

import android.app.Activity
import android.content.ClipData
import android.content.Context
import android.content.Intent
import androidx.core.content.FileProvider
import io.github.ispaure.commonutils.ports.R
import java.io.File

/**
 * Shares a diagnostics report through the system share sheet (the Android counterpart of
 * `+[CUDiagnosticsSession presentShareSheetForFileURL:…]`). Reports must sit in
 * [exportDirectory], which this module's [DiagnosticsFileProvider] serves under the
 * authority `<applicationId>.commonutils.files`.
 */
object DiagnosticsSharing {
    /** Where [DiagnosticsReport] should write reports: `<cacheDir>/commonutils-diagnostics`. */
    fun exportDirectory(context: Context): File = File(context.cacheDir, "commonutils-diagnostics")

    fun authority(context: Context): String = "${context.packageName}.commonutils.files"

    /** Opens the share sheet for [report] (a file in [exportDirectory]) as plain text. */
    fun share(context: Context, report: File, chooserTitle: CharSequence? = null) {
        val uri = FileProvider.getUriForFile(context, authority(context), report)
        val send = Intent(Intent.ACTION_SEND)
            .setType("text/plain")
            .putExtra(Intent.EXTRA_STREAM, uri)
            .putExtra(Intent.EXTRA_SUBJECT, report.name)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        send.clipData = ClipData.newRawUri(report.name, uri)
        val chooser = Intent.createChooser(send, chooserTitle ?: context.getString(R.string.cu_diagnostics_share))
        if (context !is Activity) chooser.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        context.startActivity(chooser)
    }
}

/** The module's FileProvider for [DiagnosticsSharing.exportDirectory] (declared in its manifest). */
class DiagnosticsFileProvider : FileProvider(R.xml.cu_ports_file_paths)

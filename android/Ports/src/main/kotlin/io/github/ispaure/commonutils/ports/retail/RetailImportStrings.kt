package io.github.ispaure.commonutils.ports.retail

import android.content.res.Resources
import io.github.ispaure.commonutils.ports.R

/**
 * These options with their error and progress texts read from the module's string
 * resources (`cu_retail_*`), so the app's translations apply; hooks already set stay.
 * The counterpart of the iOS strings-table lookup (`CURetailImport.Error.*`).
 */
fun RetailImportOptions.withResources(resources: Resources): RetailImportOptions = copy(
    messageForError = messageForError ?: { error, file, failure ->
        val name = file ?: resources.getString(R.string.cu_retail_game_files)
        when (error) {
            RetailImportError.SourceUnavailable -> resources.getString(R.string.cu_retail_error_source_unavailable)
            RetailImportError.ManifestUnavailable -> resources.getString(R.string.cu_retail_error_manifest_unavailable)
            RetailImportError.Busy -> resources.getString(R.string.cu_retail_error_busy)
            RetailImportError.MissingFile -> resources.getString(R.string.cu_retail_error_missing_file, name)
            RetailImportError.MissingFolder -> resources.getString(R.string.cu_retail_error_missing_folder, name)
            RetailImportError.DuplicateFile -> resources.getString(R.string.cu_retail_error_duplicate_file, name)
            RetailImportError.Mismatch -> resources.getString(R.string.cu_retail_error_mismatch, name)
            RetailImportError.IncompleteGroup -> resources.getString(R.string.cu_retail_error_incomplete_group, name)
            RetailImportError.IncompatibleGroup -> resources.getString(R.string.cu_retail_error_incompatible_group, name)
            RetailImportError.InsufficientSpace -> resources.getString(R.string.cu_retail_error_insufficient_space)
            RetailImportError.IO -> resources.getString(R.string.cu_retail_error_io, name, failure?.message.orEmpty())
            RetailImportError.Cancelled -> resources.getString(R.string.cu_retail_error_cancelled)
        }
    },
    progressDescription = progressDescription ?: { resources.getString(R.string.cu_retail_progress, it) },
)

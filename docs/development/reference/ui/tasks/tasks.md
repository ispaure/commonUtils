# Background task presentation

Qt workers, cancellable operation progress, streamed processes and download dialogs. Runtime operations and streams remain outside the UI layer.

Import implementations from `commonUtils.ui.tasks.<module>`.
Import widgets and helpers directly from these modules. Package imports do not
eagerly load their widgets. Former flat `commonUtils.ui.<module>` forwarding
modules have been removed; update imports and mock patch targets to this package.

## Modules

- `operations`
- `operation_progress`
- `process_runner`
- `process_progress`
- `process_host`
- `download`
- `tool_dialog`: `ToolDialog`, a form dialog with an action button, optional
  destructive confirmation and an embedded `OperationProgress`. Subclasses add form
  rows (`_add_directory_field` adds a folder field with Browse…) and implement
  `_execute`; `_run_background(work, completed)` disables the form while the work
  runs, and Cancel or closing the window first requests cancellation of the current
  item. `coerce_initial_path` turns an optional path into field text.
- `archive`: optional progress adapter for the legacy ZIP extraction entry point

[Operation progress](../operation_progress.md) and [runtime operations](../../runtime/operations/operations.md).

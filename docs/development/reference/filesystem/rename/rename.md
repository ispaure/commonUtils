# Filename renaming

Previewable bulk filename transformations and rollback-capable rename batches.

Import from `commonUtils.filesystem.rename`. Implementation and public exports live in
[`__init__.py`](../../../../../filesystem/rename/__init__.py).

Public entry points: `RenameMetadata`, `RenameRules`, `RenameEntry`, `RenamePlan`, `plan_renames`, `plan_named_renames`, `rename_path`, `RenameResult`, `apply_renames`, `undo_renames`

[Library overview](../../../overview.md).

## API behavior

| Entry point | Purpose |
| --- | --- |
| `RenameMetadata` | Filesystem facts supplied to a transformation; no disk access required. |
| `RenameRules` | Rules apply in pipeline order; string modes use the documented lowercase values. |
| `plan_renames` | Plan in natural filename order; no disk changes. See each entry.error before applying. |
| `plan_named_renames` | Validate explicit (source, filename) pairs with the same safety as rule-based plans. |
| `rename_path` | Rename one file, directory or link; refuse replacement unless explicitly requested. |
| `RenameResult` | Successful entries form the undo receipt; unresolved rollback errors retain paths. |
| `apply_renames` | Revalidate, stage cycles safely, and roll the entire batch back on failure/cancel. |
| `undo_renames` | Undo a successful batch if its files and original destinations are still unchanged. |

## Rename engine

`commonUtils.filesystem.rename` provides Qt-independent filename transformations,
rename planning, no-overwrite batch execution, rollback and in-memory undo receipts.
Applications own selection, previews, presets and windows. Logistics owns its
bulk rename UI in `desktop.bulk_rename`.

```python
from pathlib import Path
from commonUtils.filesystem.rename import RenameRules, plan_renames, apply_renames, undo_renames
from commonUtils.filesystem.traversal import scan_directory

paths = scan_directory('/path/to/photos', mask='*.jpg')
plan = plan_renames(paths, RenameRules(prefix='Photo_', number_mode='suffix'))
if plan.valid and plan.changes:
    receipt = apply_renames(plan)
    if receipt.success:
        undo_renames(receipt)
```

Planning collects source metadata once. `RenameRules.transform(path, index=0,
metadata=None, now=None)` performs no filesystem reads. Its default metadata
represents a file; supply `RenameMetadata(is_directory=True)` for a directory.
Modified/created date rules require their respective datetime metadata; Today
uses `now` or the current time. `RenameMetadata.from_stat(info)` adapts an existing
stat result. Transform returns a basename; planning validates it before use.

`transform` retains extension-aware regex handling first, then textual stem rules
in `_transform_stem`, followed by date/parent-folder/number facts in
`_add_context_affixes`, and finally extension policy. These helpers preserve rule
order and operate on the supplied path/metadata/time without disk access. The
public dataclass fields and persisted preset format are unchanged. Planning and
transactional publication remain separate from transformation.

Plans preserve each item's parent directory, reject collisions and parent/child
selections, and default to conservative case/Unicode collision checks.
`case_sensitive=True` permits distinct-case names. Apply rechecks source stamps
and destinations, stages all sources to support cycles and case-only renames,
and never overwrites a racing destination. Cancellation between renames rolls
back the batch. Invalid/stale plans raise before modification; handled execution
failures return `RenameResult` with error/cancellation and any recovery paths.
Do not delete `.bulk-rename-*` entries reported for manual recovery. Transactions
provide rollback for handled errors, not recovery from process or machine crashes.
Undo revalidates changed files and original destinations using the receipt.

Apply/undo accept `cancelled()` and `report(done, total, message)` callbacks.
Cancellation uses the shared `OperationCancelled` exception, also exposed as
`RenameCancelled`. Callbacks must not touch GUI objects from background workers.

`commonUtils.filesystem.traversal.scan_directory()` supports masks/regex, hidden entries,
files/folders, recursion and depth limits without following directory links.
Zero depth means unlimited; one includes immediate subfolder contents. It returns
paths in natural order. Set `include_stat=True` to return `(path, lstat)` pairs
and reuse the directory entry's metadata. Cancellation raises `OperationCancelled`. Unlike
`Directory.list_files()`, it does not resolve file-type classes or follow links.

`rename_path(source, target, overwrite=False)` is the single-item primitive,
which propagates errors and requires an existing parent. `filesystem.files.rename_file`
retains its boolean/logging API and parent creation, but consistently refuses
existing destinations unless `force=True`. Forced replacement uses `os.replace`
without first deleting the destination. Same-path renames are successful no-ops
for existing sources; use batch planning for portable case-only renames.

## Names supplied by an application

Use `plan_named_renames([(source_path, new_filename), ...])` when a CSV or another
application policy supplies the names. It applies the same portable-name,
case/Unicode collision, existing-destination and source-stamp checks as
`plan_renames`. New names must stay in the source folder. Inspect `plan.valid`
and each entry's `error`, then pass the plan to `apply_renames` for rollback and
an undo receipt. A plan never changes files.

Platform no-replace publication is owned by
[`persistence.publication`](../../persistence/persistence.md#verified-publication-and-text-sessions).
The rename planner retains provider access checks, source stamps and rollback
policy. Missing native support raises a filesystem error before mutation; it does
not fall back to a rename that could replace a competing destination.

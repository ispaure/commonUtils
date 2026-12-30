# Virtual resource runtime

Import the specific owner below. `runtime.resources` itself imports no toolkit;
its former flat runtime modules have been removed. Update imports, deferred module
names and test patch targets together. No global module aliases are installed.

| Need | Module |
| --- | --- |
| Directory/archive protocols, capabilities and revision-bearing rows | `runtime.resources.provider` |
| Rooted ordinary local storage | `runtime.resources.local.LocalFiles` |
| Complete verified save, copy, move, rename, folder creation and deletion | `runtime.resources.mutations` |
| Open/Save As selection, provider leases and text baselines | `runtime.resources.selection` |
| Portable slash-delimited identifier validation | `runtime.resources.paths` |
| Recursive provider queries | `search.providers` |
| Local streamed ZIP access | `runtime.resources.archives` |
| Bounded seekable range reads | `runtime.resources.range_reader` |
| Scoped local, iOS and Android document byte access | `runtime.resources.documents` |

## Identifier and storage boundaries

`resource_path(value)` converts to a string and accepts the empty root (`''` or
`'.'`) or slash-separated relative components. It rejects absolute paths,
backslashes, colons, characters below U+0020 and empty, dot or parent components.
`resource_name(value)` further requires one nonempty child component. Neither
function resolves physical paths or grants storage access. Providers retain
root containment, link rules, capabilities, revision and credential validation.
The `provider.resource_path` export refers to the same validator.

```python
from commonUtils.runtime.resources.paths import resource_path, resource_name

assert resource_path('.') == ''
assert resource_path('notes/chapter.md') == 'notes/chapter.md'
assert resource_name('chapter.md') == 'chapter.md'
try:
    resource_path('notes/../private.md')
except ValueError:
    pass
else:
    raise AssertionError('Parent traversal must be rejected')
```

See the [provider contract](../../ui/resource-providers.md) for mutation results,
revision checks, source leases and complete picker/editor integration. Atomic
publication lives in `persistence.publication`; transfer phase helpers live in
`persistence.transfers`. Applications own credentials, user confirmation,
recovery and the lifetime of private sources.

[Runtime guide](../runtime.md)

## Cache-backed local filename search

`LocalFiles.list_names(path, cancelled=...)` returns unsorted immediate child
`name`, `path`, `directory` and filesystem `size` rows without opening content or constructing rich
metadata. Ordinary local storage uses `scandir` with cancellation, raw-storage
access checks, and link/special/hard-link rejection. Subclasses overriding listing,
physical mapping, guards, entry projection or path resolution fall back to their
existing `list` policy. Ordinary `LocalFiles.list()` uses the same guarded snapshot
to return sorted rows with revisions and modification times. Callers own
recursive traversal, filtering, limits and lifetime; results are not cached.
Files removed before their stat are skipped, and replacement of the listed
directory during enumeration fails the snapshot.

`LocalFiles.existing_files(paths, cancelled=...)` returns the relative names of
available regular files without constructing full metadata rows.

`search.indexed.IndexedLocalSearch(database, eligible=...)` composes the directory
index with resource-provider results. The host explicitly admits physical local
adapters and supplies the database location. Private, session-only and remote
providers always use memory-only recursive search, even if admitted by mistake.
The optional `cache=` argument accepts a caller-owned DirectoryCache. If that
cache has a host coordinator, preparation and a cold query use its names-only
receipt rather than opening an independent scan. The caller closes the cache
only after its own workers and snapshots retire.

Call `prepare(provider, directory, cancelled=...)` off the UI thread to reconcile
names, then `search(...)` for cached hits. A persisted hit is revalidated through
`provider.entry`; missing entries are skipped and access errors mark results
incomplete. Provider guards run before scanning and before results return. Cached
metadata never grants access to a file. Close `search.cache` after retiring its
workers. Query rules, symlink exclusion and stale-name behavior match directory
index search; applications own refresh scheduling and provider eligibility.

With `progress=callback`, one ordered SQL query streams saved hits in batches of 50 and
validated before publication. The first accepted page is delivered before later
pages perform provider work; later cumulative snapshots are throttled to 250 ms.
Progress rows/errors are detached lists and remain incomplete until the final
return. The pinned read transaction preserves page order during a concurrent
refresh. Cancellation and the provider guard are checked before each callback
and the final result. Callbacks run on the search worker; hosts retain their
query/session fence when delivering to the UI. A cold query still waits for its
initial index, and the final return still contains all authorized matches.
An unreadable/corrupt SQLite cache falls back to authorized provider traversal;
the read path does not delete or replace a database being used by another writer.

## Streamed mutations

`move_resource` first tries exclusive filesystem rename across ordinary local
roots, so moving a large file between separately rooted folders on one volume
does not stream or duplicate its bytes. `LocalFiles.local_move_path(path)` returns
a guarded physical path only for ordinary, unmapped providers with default rename
policy. Providers overriding rename must explicitly implement this hook to opt in
and enforce their own restrictions. Inventories, capabilities, overlap checks and
cancellation still run before publication. An `EXDEV` result uses the verified
streaming transfer instead; conflicts and other rename errors preserve the source.

The optional `move_resource(..., progress=callback)` receives keyword snapshots:
`phase`, `done`, `total`, `files` and `total_files`. Copy and verification totals
are phase-specific; verification reads both logical byte streams. `total=None`
means indeterminate work, including native encrypted writes which may report
physical output bytes. These must not be presented as a logical-byte percentage.
Callbacks execute on the worker thread; UI callers coalesce them onto their loop
and discard late updates after completion or cancellation. Measured streams retain
native descriptor/rewrap hooks, avoiding plaintext buffers for large crypt moves.

`copy_resource(source, path, destination, target, rows=None, cancelled=...,
progress=None, staging_prefix='.copy-', replace_revision=None)` copies a file or folder tree between any
two providers without touching the source. It stages every entry beside `target`
under `staging_prefix` plus a random suffix, compares each file's streamed SHA-256
with its source, confirms the source inventory is unchanged, and publishes the stage
with one provider rename that refuses an existing destination. To replace a regular
file, pass its reviewed revision as `replace_revision`. The provider must support
replacement and recheck that revision when publishing the stage. Any failure removes
the stage. Callers that must check a selected revision capture `inventory(...)`
under `persistence.publication.mutation_lock` (a re-entrant lock) and pass it as
`rows`; overlap, naming and permission policy stay with the caller. Its progress
callback receives `phase`, `done` and `total`: `Copying` bytes of the current file,
then `Verifying`. `resource_digest(provider, path, cancelled=..., progress=None)`
returns the SHA-256 of a provider file's logical bytes, the same check used by
move, copy and save verification.

Local file creation and mutation verification use the shared bounded stream
helpers. A read returning `None` raises `BlockingIOError` rather than completing
with truncated content. Failed local creation removes its own new file; failed
verification preserves the selected destination and cleans the private stage.

## Leases and worker cancellation

`lifetime.ResourceLeases(validate=..., close=...)` provides idempotent release
callbacks for multiple browser/document owners. Acquisition validates under a
reentrant lock; the last release calls `close` under that lock. Explicit closure,
credential revocation and cache clearing remain with the provider. A release
which raises during cleanup is still consumed and will not call cleanup twice.

`lifetime.WorkerCancellation` composes nested predicates in `scope(cancelled)`
and restores the outer predicate on every exit. Other threads remain independent.
Capture `current` to pass the current predicate to downstream work; reading it
on another thread selects that thread's scope. Neither class imports a UI toolkit
or establishes an application session policy.

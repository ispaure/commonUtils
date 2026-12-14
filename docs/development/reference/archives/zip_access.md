# ZIP access

See the [module index](../../overview.md), [worker/cancellation recipes](../ui/operation_progress.md) and
[file-type wrappers](../formats/formats.md) for related APIs.

`commonUtils.archives.zip_access` owns archive mechanics. It has no application configuration,
password dialogs, session cache or feature dependencies. It reads ordinary ZIP,
legacy ZipCrypto and WinZip AES, and always uses AES-256 for password-protected writes.
Passwords are UTF-8 strings or bytes; `None` means plain output. Empty passwords
are rejected for encrypted writes. ZIP filenames remain public.

```python
from commonUtils.archives.zip_access import open_archive, extract_archive, create_archive

with open_archive('comic.cbz', password=password) as archive:
    data = archive.read('ComicInfo.xml')
extract_archive('comic.cbz', workspace, password=password)
create_archive([folder, other_file], 'separate.zip', password=password)
```

`ZIPFile.open_archive(password=...)`, `ZIPFile.is_encrypted()` and
`ZIPFile.extract(destination, password=...)` expose these basics on the file type.
`ZIPFile.extract` logs a failure and returns `False`;
`extract_archive` raises errors. `write_directory(source, destination, keep_root=..., password=...)`
writes a verified directory ZIP (AES-256 when a password is given). Neither prompts. Plain and encrypted extraction
use the same layout and streaming code. All names are checked before extraction;
traversal, symbolic links and ambiguous/colliding names are rejected, including
case and Unicode-normalization collisions. Directory entries carrying file data
are rejected rather than silently losing their payload. Individual
files are staged before replacement; extraction as a whole is not transactional,
so callers should supply an isolated disposable workspace.

`create_archive` retains each selected folder's root and empty directories,
deduplicates overlapping selections and rejects collisions. It never replaces
sources or existing outputs. A sibling staged ZIP is fully decrypted and verified
against source entry names and SHA-256 hashes, and source identities are checked
again before exclusive publication.

For archive rewrites, use `authenticate(..., all_members=True, for_rewrite=True)`
before work, `copy_member_info` to convert between stdlib and pyzipper ZipInfo
classes, and `archive_manifest` to verify entry names and decrypted hashes before
replacement. Rewrites reject mixed encrypted/plain file entries; directory headers
may be plain. Authentication errors use `ArchivePasswordError` and never include
the supplied password. An authentication failure may also indicate damaged data.

Dependencies: this module imports `pyzipper`, so it is required even for plain
operations. Standard `zipfile` handles ordinary ZIP data.
WinZip AES requires a compatible external reader. No filename/header encryption
or 7z support is provided here. Applications own configuration lookup, interactive
prompts, cache policy and the lifetime of plaintext temporary extraction files.

The output containment check resolves filesystem aliases. Source mutation and
competing destination creation are covered by regression tests. Encrypted CRC
and decompression failures (including a legacy ZipCrypto header false positive) are reported as
password-or-damage errors; neither CRC nor AES authentication failures publish a
replacement. SHA-256 verification covers decrypted content, not ZIP headers or
container bytes. Directory-only ZIPs carry no encrypted file payload.

## Cooperative creation cancellation

`create_archive(..., progress=report, cancelled=is_cancelled)` reports
`report(done, total, message)` across hashing, creation and verification; directory
assessment is indeterminate. Cancellation raises `operations.OperationCancelled`
and cleans up staged output without deleting sources or replacing destinations.
Checks occur between chunks and before final publication. `streams.stream_signature` and
`archive_manifest` also accept optional cancellation callbacks. ZIP access re-exports
`stream_signature` for callers that keep their ZIP imports together. Existing callers
that omit callbacks retain their synchronous, non-cancellable behavior; in
particular, a comic rebuild is allowed to finish and verify its current transaction.


## Create an archive in a managed worker

Pass the worker's progress and cancellation callbacks directly to ZIP creation:

```python
from commonUtils.archives.zip_access import create_archive
from commonUtils.runtime.operations import OperationCancelled

def create_zip_job(sources, destination, password):
    sources = tuple(sources)  # Capture selections before starting work.
    def work(report, cancelled):
        try:
            return create_archive(sources, destination, password=password,
                                  progress=report, cancelled=cancelled)
        except OperationCancelled:
            return None
    return work

# With an OperationProgress widget and already-collected input/password:
# task.start(create_zip_job(paths, output_path, password), message='Assessing…')
```

Handle a `None` result as cancellation and a nonempty worker error as failure.
Ask for passwords on the GUI thread before starting. Cancellation before publication
removes staged work; once publication completes, the output is a success even if a
late request arrives. This policy suits separate ZIP creation. A batch of in-place
rewrites may instead use `run_batch` and let each current archive finish.


## Compression and authentication cancellation

`open_archive` and `create_archive` accept optional `compression` and `compresslevel`
keywords. Defaults remain DEFLATE and the library's default level. Use
`compression=zipfile.ZIP_STORED` for no compression, or DEFLATE with a level from 1
to 9 for speed/size presets. This applies to plain and AES ZIP streams; creation
still verifies the decrypted bytes before publication.

`authenticate(..., cancelled=callback)` checks cooperative cancellation before
reading and between payload chunks. Cancellation raises `OperationCancelled`,
independently of password errors, so a worker can stop during an unlock attempt.


The application-independent [archive API](archives.md) adds validated TAR support,
transactional selected extraction, bounded previews and verified ZIP edits. It
reuses this module's ZIP operations. Existing low-level extraction callers keep
their behavior; opt into `archives.extract` for a new staged destination folder.

## Directory ZIP publication

`write_directory(source, destination, password=None, keep_root=True)` uses the same verified creation plan for plain and encrypted ZIPs, stages beside the destination, and replaces only after verification. On failure it preserves an existing destination and removes private staging. `create_archive` accepts `keep_root=True` by default and retains its exclusive no-overwrite publication contract. Symlink sources/outputs and outputs inside the source are refused.

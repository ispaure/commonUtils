# Diagnostics and error presentation

Import `log`, `Severity`, `DebugException` and `noninteractive_logging` from
`commonUtils.runtime.diagnostics`. This is the established diagnostic API used by
legacy file/platform helpers, not an adapter to Python's standard logging module.

`log(severity, title, message, popup=False)` prints a diagnostic. CRITICAL raises
DebugException after logging; ERROR alone does not imply an exception. A popup can
be requested explicitly, and critical diagnostics normally use the UI facade too.
Callers must distinguish that behavior from newer APIs that propagate OSError or
return an explicit result object.

Use the context manager **inside the worker or headless operation** to suppress
dialogs while preserving logs and exceptions:

```python
from commonUtils.runtime.diagnostics import log, Severity, noninteractive_logging

with noninteractive_logging():
    log(Severity.INFO, 'Example', 'Running without interactive error dialogs')
```

The manager restores the previous policy on exit, including exceptions. It uses
context-local state; enter it in the execution context that runs the operation.
Shared workers capture failures there and let the GUI owner present them after
worker completion. Do not touch widgets or display modal dialogs from workers.

Module configuration such as `verbose_debug`, `write_to_log` and `project_prefix`
serves consumers. When changing it, set the value on the module rather than
copying a setting with `from ... import ...`. There is no universal library-wide error policy: consult each
operation's contract and inspect both worker errors and per-item results.

[Runtime overview](../runtime.md) · [Lifecycle guidance](../../../architecture.md)

`redaction.redact(text)` provides best-effort filtering of URL credentials/query
strings and common token/password/authorization assignments in complete diagnostic
text. Callers choose its use; arbitrary chunks can split credentials. Discard output
for sensitive commands instead of relying on this filter as a security boundary.

`redaction.LineRedactor(secrets=())` filters complete ordered lines, including
explicit secret values, recognizable provider tokens, assignments, HTTP URL
credentials and multiline PEM private keys. Keep one instance per output stream;
it retains PEM state and never reads the environment. Callers choose inherited
secret values and output policy. This preserves the line filter's existing output
format; it does not replace the complete-text query stripping of `redact`.

## Private values

`privacy` keeps private values (names, paths, titles) out of every diagnostic sink.
Redaction removes credentials; privacy removes content a host marks private.

- `Private(value, token=None)` marks one value. It formats only as `[private]`, or as
  `[private:token]` with a caller-chosen safe token, in `str`, `repr`, f-strings and `%`.
  Code reads the real value with `reveal(value)`.
- `private_values` is the process-wide registry; `scrub(text)` applies it.
  - `add(*values, prefixes=())` registers exact values, and prefixes whose remaining text, up
    to the line's end or a quote, is private. That suits `remote:` paths and mount points.
  - `add_path(path, root=None)` registers a path, each component below `root`, and each
    component's stem.
  - Each value is also matched repr-escaped, URL-quoted and with either path separator.
    Values shorter than three characters are ignored.
  - Registrations are counted: `forget` undoes one `add`, and `scope(...)` registers only for
    a block. Registered values stay private until forgotten, so a value that was private stays
    out of later diagnostics.
- `DebugLogger` always scrubs the title and message before any sink, the debug file and a
  CRITICAL's `DebugException`. The presenter still receives the original text, since it is
  shown to the user, not logged.
- `privacy.install()` extends scrubbing to the standard `logging` module and the standard
  streams. It is idempotent; call it once at startup.
  - For `logging`, a record factory renders each record's message, arguments, traceback and
    stack info, scrubbed, before any handler formats them.
  - For the streams, it wraps `sys.stdout` and `sys.stderr` in `ScrubbingStream`, which covers
    `print`, `traceback.print_exc` and Qt messages. On mobile, these streams feed the system log.
- `protect(predicate)` names the host's test for a protected process, such as one holding
  private credentials. A raising test counts as protected. While it holds:
  - With `install(exceptions=True)`, the default, every formatted traceback keeps the exception
    type and the code locations but shows `[message withheld in a protected process]` instead of
    the message. That covers `traceback`, `logging`'s `exc_info`, and uncaught exceptions in any
    thread. Unraisable exceptions name only the object's type.
  - `withhold(text, error=None)` removes the text of the exception being handled (`str`,
    `repr`, arguments and file names, through its causes) from the standard streams, `logging`
    records and diagnostics. So `print('failed:', error)` and an event loop's
    `exception=...` reports show no message.
  - This matters because `str(OSError)` names its file, which nobody registered.
  - With `install(own_loggers=(...))`, records from loggers outside those prefixes (libraries
    that parse documents or archives) keep only their logger, level and exception type. Such
    libraries quote what they parse, such as a document's titles.
  - `warnings` show only their category and location.
- Scrubbing is a net, not the policy. Hosts should still not log private values at all:
  - Log a count-free fixed message, or a `Private` marker.
  - Drop the captured output of child processes that work on private content, rather than
    logging it.
  - Remember that output a child process writes to an inherited descriptor bypasses Python's
    streams entirely.
- Web pages have consoles of their own:
  - The Qt application's message handler drops QtWebEngine's `js` messages. Pages that need
    their console override `javaScriptConsoleMessage` themselves.
  - Qt's other messages go to its native handler, past Python's streams. Once a host has loaded
    this module, they are scrubbed, and a protected process keeps only their category.
  - Private Android WebViews load with their console silenced
    ([native components](../../ui/native/native.md)).

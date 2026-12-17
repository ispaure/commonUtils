# File Types

The `commonUtils.formats` package contains specialized `File` subclasses for common file formats. Each type extends the base `File` abstraction from `commonUtils.filesystem.files` with format-specific behavior while retaining the standard file information and operations provided by `File`.

See [public API contracts](../../public-apis.md) and
[extension points](../../extension-points.md) for integration guidance.

## Available File Types

| Class | Module | Purpose |
| --- | --- | --- |
| `TXTFile` | `txtType.py` | Read, write, and open text files |
| `CSVFile` | `csvType.py` | Read and write CSV data |
| `INIFile` | `iniType.py` | String-valued INI documents, formatting preservation and conflict-checked saves |
| `JSONFile` | `jsonType.py` | Parse JSON and write it atomically |
| `MarkdownFile` | `markdown/file.py` | Text-file operations and activation in the shared Markdown reader |
| `XMLFile` | `xmlType.py` | DOM queries, namespace-aware editing and atomic saving, plus inherited line operations |
| `ArchiveFile` | `archiveType.py` | TAR inspection, staged extraction and passive archive details |
| `ZIPFile` | `zipType.py` | ZIP extraction and root-entry inspection, with inherited archive details |
| `DMGFile` | `dmgType.py` | Mount and extract directories from macOS DMG files |
| `AppImageFile` | `appimageType.py` | AppImage file representation |

## Format helpers without a File class

`formats.unified_diff` parses unified-diff hunk headers (`@@ -3,4 +5,6 @@`).
`parse_hunk_header(line)` returns a `HunkHeader(old_start, old_count, new_start,
new_count)` or `None`; an omitted count means one line and text after the closing
`@@` is ignored. `iter_hunk_headers(patch)` yields the headers found at line starts
of a whole patch, and `HUNK_HEADER` is the multi-line pattern behind both. Callers
own patch validation, context matching and application.

## Modules

### 📄 `txtType.py`

Provides `TXTFile`, a text-file abstraction that stores file contents as a list of lines.

```python
from pathlib import Path
from commonUtils.formats.txtType import TXTFile

file = TXTFile(Path("example.txt"))
file.line_lst = ["First line", "Second line"]
file.write_lines()

lines = file.read_lines()
```

`TXTFile` can also open a file in the platform's default text editor on Windows, macOS, and Linux.

### 📄 `csvType.py`

Provides `CSVFile` for reading and writing standard CSV data.

CSV contents are represented as a list of rows, with each row containing a list of string values.

```python
from pathlib import Path
from commonUtils.formats.csvType import CSVFile

file = CSVFile(Path("example.csv"))

file.write_csv([
    ["Name", "Value"],
    ["Example", "123"]
])

data = file.read_csv()
```

Files are read using UTF-8 with BOM support and written using standard Python CSV formatting.

### 📄 `jsonType.py`

`JSONFile` extends `File` directly, because JSON is structured data rather than
an editable list of text lines. `read_json()` accepts UTF-8 with optional BOM and
returns any JSON value. Missing and malformed files raise standard Python errors
so applications can decide how to recover.

```python
from commonUtils.formats.jsonType import JSONFile

file = JSONFile("settings.json")
file.write_json({"enabled": True, "names": ["Été"]}, compact=True, sort_keys=True)
settings = file.read_json()
```

Writes serialize before touching the destination, create parent directories,
encode UTF-8 with native text newlines, and delegate staging, content verification,
flushing and atomic replacement to `persistence.atomic_write_bytes`. Existing
permissions are preserved; temporary files are cleaned up on failure. Non-finite
numbers are rejected. Formatting is indented by default; `compact=True` removes
extra whitespace. `ensure_ascii` and `sort_keys` are optional serialization settings.
Host provider boundaries are checked before parent creation and publication.

### 📄 `xmlType.py`

`XMLFile` retains inherited TXT line operations and also provides a separate DOM
API for structured editing. Do not mix DOM and `line_lst` edits expecting them to
synchronize automatically.

```python
from commonUtils.formats.xmlType import XMLFile

original = b'<Project><!--keep--><Title>Old</Title><Extension flag="x"/></Project>'
document = XMLFile.from_bytes(original)
assert document.to_bytes() == original  # No-op output retains the original bytes.
assert document.get_text('Title') == 'Old'
document.set_text('Title', 'New')
updated = document.to_bytes()           # Returns bytes; does not write a file.
assert b'<!--keep-->' in updated
```

`XMLFile(path).read_xml()` loads the file and returns `xml_root`;
`from_bytes()` creates an in-memory document. `get_text`/`set_text` address direct
children in the root namespace. Missing fields read as empty text; setting empty
text removes the field. Duplicate matching children and nested element content
raise errors rather than selecting an ambiguous value. Unknown extensions,
comments, processing instructions and namespace declarations survive other edits.

`to_bytes()` validates serialization and returns bytes; `write_xml(path=None)`
adds atomic file saving through `persistence.atomic_write_bytes`, retaining XML
validation and destination policy. Provider guards run before parent creation;
symlink refusal is rechecked before publication. Nested/repeated elements,
namespace-aware attributes and
explicit element creation/removal use the methods in the [XML guide](xmlType.md).
Attribute whitespace survives round-trips. Structured edits can change formatting;
unchanged serialization returns the original bytes. Inherited `read_lines()` and
`write_lines()` continue to operate independently.

### 📄 `zipType.py`

Provides `ZIPFile` for ZIP archive operations.

```python
from pathlib import Path
from commonUtils.formats.zipType import ZIPFile

archive = ZIPFile(Path("archive.zip"))

archive.extract(Path("output"))
root_files = archive.get_root_file_lst()
```

`extract(destination, show_progress=False, *, password=None, progress=None)` extracts through `archives.zip_access.extract_archive`, logs an error and returns `False` on failure, and either shows a Qt progress window (`show_progress=True`, through `ui.tasks.archive`) or reports `(done, total)` to `progress`.

`get_root_file_lst()` returns files located directly at the root of the ZIP archive.

### 📄 `dmgType.py`

Provides `DMGFile` for macOS disk images.

`extract_directory_from_dmg()` mounts a DMG using `hdiutil`, locates a requested directory inside the mounted image, copies it to an output location, and then unmounts the image.

This operation is macOS-specific.

### 📄 `appimageType.py`

Provides `AppImageFile`, a distinct `File` subclass representing Linux AppImage files.

It currently inherits the standard `File` functionality without adding additional operations, allowing AppImages to be represented as their own file type for application and platform-specific workflows.

## Usage examples and UI integration

[Workflow recipes](#read-and-write-application-data) show text, CSV and
JSON together, including their different write guarantees. The
[feature guide](../ui/features/features.md#runnable-example-add-a-menu-action-to-a-browser)
starts with a runnable browser and then adds a custom type, panel and activation.
File-format classes should remain independent of application configuration and UI
windows; browser panel loaders may read metadata asynchronously.

## Base File Functionality

All file types ultimately inherit from `commonUtils.filesystem.files.File`, giving them access to the common file abstraction and operations provided by `commonUtils`.

For example:

```python
file.path
file.file_name
file.ext
file.size
file.delete_file()
file.make_writable()
```

Individual file types add only the behavior specific to their format.

## File Type Resolution

`Directory.list_files()` resolves files through a **process-wide registry**. Built-in
TXT, CSV, JSON, XML, Markdown, ZIP, DMG and AppImage modules register their own classes lazily.
Unknown formats remain `File`. Existing directory ordering, recursive traversal and
extension filters are unchanged; listing does not read file contents.

For new feature integrations, [Adding a feature](../ui/features/features.md) uses one
`Feature(file_types=[FileType(...)], browser=BrowserExtension(...))` declaration for
types and browser capabilities. The direct registration API below remains supported.

Projects own domain-specific types and can register them without changing commonUtils:

```python
from commonUtils.filesystem.files import File
from commonUtils.formats.registry import register_file_type, file_from_path

class ProjectArchive(File):
    pass

register_file_type(ProjectArchive, '.myarchive')
file = file_from_path('example.myarchive')
```

Registration is global within the current Python process. Every subsequent
`Directory.list_files()` call and `file_from_path()` call uses it, including calls
from other project modules and Directory objects created before registration.
Already-created File objects keep their class. Separate processes must register
independently. Direct `File(path)` construction intentionally remains generic.

**Startup guideline:** register built-ins and project-specific types during project
initialization, before the first commonUtils directory listing, resolution or browser
use. This is recommended, not enforced; late registration affects subsequent
resolutions too. Importing commonUtils before registration is fine.

`register_file_type(MyFile, ('foo', 'bar'), detector=rule, priority=10)` supports
case-insensitive extensions, compound suffixes and optional `rule(Path) -> bool`.
An extension plus detector requires both to match; a detector alone can recognize
extensionless files. Higher priority wins, with the most recent registration
breaking ties. Built-ins use priority -100 so project registrations normally win.
Identical registrations are idempotent. Detector failures propagate, allowing
callers to decide how to handle them. Keep detectors cheap and read-only because
they run during listing. `file_types.unregister(registration)` removes a rule;
`FileTypeRegistry` also supports isolated registries for specialized callers/tests.


### Replace an existing type with your subclass

Use **`override_file_type`** to declare replacements separately from extension
registration. The replacement must be a strict subclass of the type it replaces;
an unrelated `File` subclass (or the base class itself) is rejected.

```python
from commonUtils.formats.txtType import TXTFile
from commonUtils.formats.registry import override_file_type, file_from_path, file_types

class ProjectTXTFile(TXTFile):
    def contains_text(self, needle):
        self.read_lines()
        return any(needle in line for line in self.line_lst)

# Declare replacements explicitly during application startup.
text_override = override_file_type(TXTFile, ProjectTXTFile)
text = file_from_path('notes.txt')
assert isinstance(text, ProjectTXTFile)
assert isinstance(text, TXTFile)  # Inherited text/file operations remain available.

# Restore the previous resolution when the integration is no longer needed.
file_types.unregister(text_override)
```

Resolution first chooses a class using the normal suffix/detector rules, then
applies overrides of that **exact class**. Replacing TXTFile does not replace
MarkdownFile, CSVFile, JSONFile or other specialized classes, even if they inherit
from TXTFile. Declare a separate subclass override for each specialized type you
want to replace. This also avoids losing format-specific functionality.

No extension list is required: the replacement follows every rule that resolves
to the overridden class, including later registrations. `priority` chooses between
overrides of the same base; newest wins ties. Identical declarations are idempotent.
Strict subclass chains are supported: TXTFile → ProjectTXTFile → MoreSpecificTXTFile.
This preserves inheritance; overriding inherited methods can still change behavior,
so keep compatible constructors accepting a path and call `super()` when needed.

Overrides apply to future `file_from_path`, `object_from_path`, directory listings
and browser resolutions. Existing instances and direct `TXTFile(path)` construction
retain their original class. `owner=` and `owner_scope` work as with extension rules;
disabling an owner restores the next active replacement or the original class.
Every change updates registry revision. Isolated registries provide the equivalent
`registry.register_override(TXTFile, ProjectTXTFile)` method.

For the feature declaration API, use the separate **`file_type_overrides`** field:

```python
from commonUtils.ui.features import Feature, FileTypeOverride
from commonUtils.formats.txtType import TXTFile

class ProjectTXTFile(TXTFile):
    pass

text_feature = Feature(
    id='project_text',
    file_type_overrides=[FileTypeOverride(TXTFile, ProjectTXTFile)],
)
handles = text_feature.register_types()
# text_feature.set_enabled(False) temporarily disables this feature's override.
```

Declarations may also use `package.module:Class` references, resolved and checked
for inheritance when `register_types()` runs. Ordinary `Feature.file_types` remains
for extension/detector registrations; `file_type_overrides` makes replacements
explicit and keeps their subclass requirement visible.

### Owned, toggleable registrations

Plugin hosts may pass `owner='feature_name'` to `register_file_type` or register
inside `file_types.owner_scope('feature_name')`. `file_types.set_owner_enabled(owner,
False)` removes that owner's rules from resolution without altering other owners or
built-in fallbacks. `True` restores them with their original precedence. Changes
increment `revision`, letting browser models re-resolve cached objects. Registering
new owned rules while disabled does not activate them. The ledger remains intact;
`unregister(handle)` still permanently removes an individual rule. Scope ownership
is restored after exceptions and is local to the calling context. Existing File
instances and running operations are retained; future resolutions use the new state.

`ZIPFile` supports explicit-password reading/extraction and encryption detection;
see [ZIP archive APIs](../archives/zip_access.md). Configuration and prompts belong to the
host application rather than the file-type registry.


### Markdown activation

`file_from_path()` resolves `.md` and `.markdown` (case-insensitively) as
`MarkdownFile`, a `TXTFile` subclass. Double-click activation in FileBrowser opens
the shared [Markdown reader](../ui/markdown/markdown.md). Resolution and text
operations do not import Qt; only activation requires an existing QApplication.
Feature-installed activation handlers still take precedence over the file's hook.

### `iniType.py`

`INIFile` is a generic, string-valued INI document. It preserves key case,
disables interpolation, rejects duplicate keys/sections, supports UTF-8 BOMs and
DEFAULT inheritance, and does not interpret application-specific suffixes.

```python
from commonUtils.formats.iniType import INIFile

file = INIFile(Path("config.ini")).read()
value = file.get("General", "name", fallback="")
file.set("General", "name", "new value")
file.save()
```

`sections()` lists sections (including DEFAULT when populated); `items(section)`
includes inherited defaults. `updated_text(text, {(section, key): value})` is also
available for editors that own their save lifecycle. Field updates preserve
comments, unrelated formatting and multiline values. Ambiguous layouts fail
rather than silently changing unrelated settings. Save delegates staging, content
verification and replacement to `persistence.atomic_write_bytes`, preserves existing
permissions/BOM/newlines, respects host provider boundaries, and refuses external changes
since `read()`. Callers should serialize writes to the same file; the conflict
check is not a cross-process lock. Standard I/O and ConfigParser errors propagate.
INI parsing is independent of `configuration.legacy` and `TXTFile`.

Internally, `_expected_update` validates requests using the class's parser;
`_locate_option` returns a named option/insertion-boundary record from the current
lines, and `_replace_option` preserves delimiters, continuation comments and final
newlines. `updated_text` retains ordered application of all edits and the final
independent semantic comparison. These phases do not write files or replace the
ambiguity guard.

The optional [typed-key schema and visual editor](../configuration/configuration.md)
are separate layers; INIFile itself never interprets suffixes.


## Archive inspection

`ArchiveFile` resolves TAR and compound compressed TAR suffixes without claiming
ordinary gzip/xz files. `ZIPFile` inherits its **Archive Contents** browser panel.
The constructor performs no archive reads; the browser's panel worker loads
counts, unpacked size, protection and a bounded entry-name listing. Encrypted
headers require no password. `archive_entries()` and
`extract_to_new_directory(destination, **options)` delegate to the shared
[archive API](../archives/archives.md). Opening applications and password prompts belong
to installed feature declarations, not these passive file hooks.

## Read and write application data

```python
from pathlib import Path
from commonUtils.formats.jsonType import JSONFile
from commonUtils.formats.csvType import CSVFile
from commonUtils.formats.txtType import TXTFile

settings = JSONFile(Path('state/settings.json'))
settings.write_json({'enabled': True, 'names': ['Été']}, sort_keys=True)
assert settings.read_json()['enabled'] is True

rows = CSVFile(Path('state/report.csv'))
rows.write_csv([['Name', 'Count'], ['Example', '2']])
assert rows.read_csv()[1] == ['Example', '2']

notes = TXTFile(Path('state/notes.txt'))
notes.line_lst = ['First line', 'Second line']
notes.write_lines()
assert notes.read_lines() == notes.line_lst
```

These formats create parent directories on write. Only JSON's writer promises
atomic staging/replacement; text/CSV helpers retain their existing write semantics.
TXT entries must contain valid UTF-8 text without embedded newlines; validation
runs before destination preparation. Text exports with an alternate path
adjust only the destination's write permission,
leaving the source's permissions unchanged. TXT/CSV destinations respect host
provider guards before parent creation or write preparation.
JSON rejects non-finite numbers; use `compact=True` to omit formatting whitespace.
Missing/malformed reads should be
handled at the application boundary. See [file-type details](formats.md).


For nested XML, repeated elements, namespace-aware attributes and atomic XML
saving, see [XML document examples](xmlType.md). Existing simple-field editing remains
compatible with direct-child formats such as ComicInfo.

## Bounded image header inspection

`image_headers.image_header(data, max_bytes=...)` returns an immutable
`ImageHeader(format, width, height, animated=False)` for PNG, JPEG or WebP bytes.
The explicit byte bound limits input; malformed or unsupported headers raise
`ValueError`. WebP extended headers report the animation flag rather than imposing
a caller's animation policy. Header inspection does not validate the complete
pixel stream or certify successful decoding. Consumers choose allowed formats,
dimension/pixel limits and whether to accept animation before their native decoder.

`image_headers.gif_header(data, max_bytes=...)` separately inspects GIF87a/89a
containers and reports whether they contain multiple image frames. It verifies
canvas/frame dimensions, palettes and data sub-block boundaries through a trailer;
truncation raises `ValueError`. It does not decompress or certify LZW pixel data.
The existing `image_header` PNG/JPEG/WebP contract is unchanged.

`markdown.images.image_size(label)` parses image size hints as
`(caption, width, height)`, accepting `Caption|400`, `Caption|400x200` or a numeric
label alone. Dimensions are positive integers of up to six digits; malformed
hints stay literal. Desktop and native Markdown renderers share this parser.

## Raster input

`formats.image_headers.raster_header(data, max_bytes=limit)` probes dimensions without decoding pixels. It accepts PNG, JPEG, WebP, GIF, BMP, TIFF and TGA headers. `formats.image_frames.pillow_frame` loads the first frame, applies orientation and optionally fits it to a target. It imports Pillow when called and returns a Pillow image owned by the caller.

## Local WebP conversion

Use `formats.image_conversion.convert_to_webp(path, max_long_edge=1600)` for a verified WebP beside the source. By default it retains the source, skips animated or multipage input, and publishes only when the output is smaller than 75 percent of the original. Pass `maximum_size_ratio=None` to accept any output size. Pass `replace_source=True` when replacing or discarding the original is part of the caller's workflow. Re-encoding an existing WebP at the same path requires this explicit option. The conversion rejects symbolic-link sources and refuses to overwrite a separate existing WebP destination.

`formats.image_conversion.webp_available()` checks for Pillow and its WebP codec. Applications can use it to offer the conversion command only when available. Install Pillow in the environment that runs the conversion. Header probes and the rest of commonUtils can run without it.

## JPEG EXIF comments

Use `integrations.wrappers.piexifWrapper.jpg_set_exif_comments(path, comments)` for one JPEG or `set_jpg_exif_comments_batch(folder, recursive, comments, report=..., cancelled=...)` for a folder. The writer sets Windows XPComment (tag 40092), preserves the JPEG pixel data, saves a `.before-comments` sibling on the first edit, and reports whether each JPEG changed. A folder run honors cancellation between files and returns a batch result plus the per-file change flags.

Comment editing imports the optional `piexif` package when called. It runs independently of Pillow and the WebP codec.

## Optional Pillow encoding

`image_encoding.encode_image(source, allocate_output=..., extension=..., quality=...,
max_long_edge=None, max_height=None, preserve_alpha=True)` applies EXIF orientation,
ICC conversion when needed, proportional LANCZOS resizing, and JPEG/WebP encoding.
It preserves remaining EXIF and updates existing dimension tags. WebP retains alpha
when requested; JPEG discards alpha. WebP uses method 6; JPEG uses optimization.
Encoding and grayscale detection require Pillow. WebP encoding also requires a Pillow build with WebP support.

`quality` may be an integer or a callback evaluated after source metadata is read.
`image_is_color` provides chroma-based classification, including uniform tints.
The caller chooses quality and dimensions, supplies an exclusive staging allocator,
and owns output verification, failure cleanup, publication and source retention.
The allocator runs after pixel preparation and before encoding; input is closed
before return. Unsupported suffixes raise `UnsupportedImageFormat`.

The implementation keeps three private phases in the same owner: color/alpha
preparation, bounded resizing, and EXIF/ICC metadata preparation. `encode_image`
shows their order and the output allocation boundary directly; applications still
own staging and publication. Changing a phase must preserve lazy quality timing,
metadata dimensions after orientation, and the caller's allocated-stage ownership
on failure.

## Portable Markdown and string tables

[Markdown](markdown/markdown.md) groups properties, image-size syntax, file activation and local wiki catalogs. [String tables](tables.md) documents the lightweight CSV-backed Cell/Row/Spreadsheet API.


## Editor language selection

`code_language.LanguageSelection` owns toolkit-independent automatic/manual syntax
selection. `selected_id=None` means Automatic; `text` means manual Plain Text.
`update(path, text)` refreshes `detected_id` using the existing `code_syntax`
detector and returns whether the effective `language_id` changed. Detection uses
at most 256 source characters and caches unchanged path/prefix input, even while
a manual override is active. `select(alias)` chooses a manual ID; `select(None)`
resumes detection. Invalid non-string, empty or over-100-character IDs raise
`ValueError`; extended aliases remain representable outside the curated catalogue.

`LANGUAGE_CHOICES` is an ordered `runtime.choices.ChoiceSet` of `ChoiceOption`
records, beginning with Automatic and Plain Text. `language_choices(extended=True)`
lazily adds Pygments lexer aliases, retaining curated IDs/labels and sorting the
additional presentation choices. The default catalogue imports neither Pygments
nor a UI toolkit. `language_label(id)` supplies a curated name or the unchanged
extended ID. Hosts choose their catalogue, labels/captions, storage representation
and document lifetimes; the model owns no widgets, worker or persistence policy.

Native CodeInput and desktop consumers share this model. `tests/formats/test_code_language.py`
covers transitions, bounded detection and catalogue identities;
`tests/runtime/test_choices.py` covers collection contracts.

## Provider-backed Markdown images

`formats.markdown.image_sources` owns `folder_image_source(provider, document)`
and `local_image_source(document, root)`. The folder source accepts an optional
positive integer `max_total_bytes` aggregate raster budget (default 16 MiB),
keeping per-image byte and dimension checks in place. These toolkit-free callbacks resolve
relative raster images through a rooted provider, enforce byte/dimension budgets
and recheck revisions and access before returning cached image bytes. Native
Markdown presentation consumes them; portable note libraries can use them without
importing the UI package.

The optional `resolve(target)` callback on `folder_image_source` makes host path
resolution authoritative, including precedence and ambiguity errors. Its result
is a provider-relative path, rechecked against the configured root and hidden-path
policy before reading. Existing revision, byte and dimension checks still apply.
Size and render-budget failures raise `ValueError`; absent or disallowed paths
without a resolver return `None`. `image_failure_reason(error)` maps resource
errors to readable messages and omits OS paths from `OSError` messages.

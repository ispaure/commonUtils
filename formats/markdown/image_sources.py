"""Bounded provider-backed raster images for native Markdown readers/editors."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

def folder_image_source(provider, document, *, root=None, resolve=None, max_total_bytes=16 * 1024 * 1024,
                        raster_transform=None):
    """Resolve relative images, with optional library-root/attachment fallbacks."""
    import posixpath
    from urllib.parse import urlsplit
    from . import link_path_names
    from ...formats.image_headers import raster_header
    MAX_IMAGE = 8 * 1024 * 1024
    browser_formats = ('.png', '.jpg', '.jpeg', '.webp', '.gif')
    extra_formats = ('.bmp', '.tga', '.tif', '.tiff') if raster_transform is not None else ()
    if type(max_total_bytes) is not int or max_total_bytes <= 0:
        raise ValueError('Image preview byte budget must be a positive integer.')
    budget_message = f'Images exceed the {max_total_bytes / (1024 * 1024):g} MiB preview budget.'
    used = 0
    cache = {}
    parent = posixpath.dirname(provider.relative(document))
    library_root = provider.relative(root) if root is not None else None

    def contained(path):
        if path == '..' or path.startswith('../'):
            return False
        if library_root is None:
            return True
        if library_root and path != library_root and not path.startswith(library_root + '/'):
            return False
        relative = posixpath.relpath(path, library_root or '.')
        return not any(part.startswith('.') for part in relative.split('/'))

    def load(target):
        nonlocal used
        if used >= max_total_bytes:
            raise ValueError(budget_message)
        parsed = urlsplit(target)
        if parsed.scheme or parsed.netloc or parsed.query:
            return None
        names = link_path_names(parsed.path)
        if not names[0].lower().endswith(browser_formats + extra_formats):
            return None
        candidates = []
        for path_text in names:
            if (not path_text or path_text.startswith(('/', '\\')) or '\\' in path_text
                    or any(ord(c) < 32 for c in path_text)):
                return None
            path = posixpath.normpath(posixpath.join(parent, path_text))
            if not contained(path):
                return None
            candidates.append(path)
            if library_root is not None and not path_text.startswith(('./', '../')):
                candidates.append(posixpath.normpath(posixpath.join(library_root, path_text)))
                if '/' not in path_text:
                    candidates.extend(posixpath.join(library_root, folder, path_text) for folder in
                                      ('Attachments', 'attachments', 'Assets', 'assets', 'Images', 'images'))
        # A host resolver is authoritative: use the same precedence and
        # ambiguity rules as navigation, then revalidate its result here.
        if resolve is not None:
            candidates = [provider.relative(resolve(target))]
        for candidate in dict.fromkeys(candidates):
            if not contained(candidate):
                continue
            candidate = provider.relative(candidate)
            try:
                before = provider.entry(candidate)
            except (FileNotFoundError, NotADirectoryError):
                continue
            except ValueError:
                return None
            if not before['directory']:
                path = candidate
                break
        else:
            return None
        # Recheck cached entries too: another scene can revoke credentials.
        if before.get('size', 0) > MAX_IMAGE + 64:
            raise ValueError('Image exceeds the 8 MiB size limit.')
        if used + max(0, before.get('size', 0) - 64) > max_total_bytes:
            raise ValueError(budget_message)
        if path in cache:
            revision, image = cache[path]
            if revision != before:
                raise ValueError('Image changed while rendering Markdown.')
            if used + len(image[1]) > max_total_bytes:
                raise ValueError(budget_message)
            used += len(image[1])
            return image
        with provider.open(path) as stream:
            data = stream.read(MAX_IMAGE + 1)
        if provider.entry(path) != before:
            raise ValueError('Image changed while rendering Markdown.')
        header = raster_header(data, max_bytes=MAX_IMAGE)
        if header.animated and header.format != 'gif':
            raise ValueError('Animated WebP images are not supported.')
        if (min(header.width, header.height) < 1 or header.width > 8192 or header.height > 8192
                or header.width * header.height > 16_000_000):
            raise ValueError('Image dimensions exceed the mobile 16-megapixel limit.')
        mime = 'image/' + header.format
        if header.format not in ('gif', 'jpeg', 'png', 'webp'):
            if raster_transform is None:
                return None
            mime, data = raster_transform(data)
            if len(data) > MAX_IMAGE:
                raise ValueError('The rendered image exceeds the 8 MiB size limit.')
        if used + len(data) > max_total_bytes:
            raise ValueError(budget_message)
        used += len(data)
        image = mime, data
        cache[path] = before, image
        return image
    return load



def local_image_source(document, root, *, raster_transform=None):
    """Build a provider-scoped source for a local Markdown wiki page."""
    from pathlib import Path
    from ...runtime.resources.local import LocalFiles
    root, document = Path(root).resolve(), Path(document).resolve()
    return folder_image_source(LocalFiles(root), document.relative_to(root).as_posix(), raster_transform=raster_transform)


def image_failure_reason(error):
    """Readable resource errors without exposing OS paths or exception traces."""
    if isinstance(error, PermissionError):
        return 'Access denied. Unlock or reconnect the storage and try again.'
    if isinstance(error, (FileNotFoundError, NotADirectoryError)):
        return 'File not found. Check the attachment path.'
    if isinstance(error, OSError):
        return 'Storage could not read the attachment. Reconnect and try again.'
    return str(error) or 'The attachment could not be loaded.'

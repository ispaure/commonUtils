"""Verified local JPEG and WebP conversion with an optional Pillow backend."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = "Marc-André Voyer"
__copyright__ = "Copyright (C) 2020-2026, Marc-André Voyer"
__license__ = "MIT License"
__maintainer__ = "Marc-André Voyer"
__email__ = "marcandre.voyer@gmail.com"
__status__ = "Production"

# ----------------------------------------------------------------------------------------------------------------------
# IMPORTS

from contextlib import ExitStack
import os
from pathlib import Path
import stat

from ..filesystem.files import File
from ..filesystem.local_access import check_local_path
from ..persistence.exclusive_copy import link_or_copy_exclusive
from ..runtime.diagnostics import Severity, log

IMAGE_EXTENSIONS = frozenset({'jpg', 'jpeg', 'bmp', 'tif', 'tiff', 'webp', 'png', 'gif'})


def webp_available():
    """Check for a usable optional WebP encoder without affecting other formats."""
    try:
        from PIL import features
        return features.check('webp')
    except (ImportError, OSError):
        return False


def _source_signature(path: Path):
    snapshot = path.stat()
    return (
        snapshot.st_dev,
        snapshot.st_ino,
        snapshot.st_size,
        snapshot.st_mode,
        snapshot.st_mtime_ns,
        snapshot.st_ctime_ns,
    )


class ImageFile(File):
    """Snapshot for inspecting an image and staging a verified encoding."""
    def __init__(self, path: Path):
        check_local_path(path)
        super().__init__(path)
        self._source_signature = _source_signature(self.path)

        # Image-specific properties
        self.width: int = 0
        self.height: int = 0
        self.__set_width_height()
        self.color: bool | None = None

        self.compressed_image: ImageFile | None = (
            None  # Gets updated with an ImageFile class if image gets compressed
        )

    def __set_width_height(self):
        """Safely reads image dimensions without fully decoding the image."""
        from PIL import Image

        try:
            with Image.open(self.path) as img:
                self.width, self.height = img.size
        except Exception as e:
            log(
                Severity.ERROR,
                "formats.image_conversion.ImageFile.__set_width_height",
                f"Failed to read image dimensions for {self.path}: {e}",
            )
            raise

    def source_unchanged(self) -> bool:
        try:
            return _source_signature(self.path) == self._source_signature
        except FileNotFoundError:
            return False

    def __set_color_property(
        self, chroma_std_threshold: float = 2.5, sample_max: int = 512
    ) -> bool:
        """
        Sets and returns self.color:
          - True  => color image
          - False => grayscale image

        Heuristic:
          - Convert to YCbCr and examine variation and mean of Cb/Cr channels.
          - Grayscale chroma is nearly flat and centered on neutral (128).
          - Uniform colors have low variation but non-neutral mean chroma.
          - JPEG artifacts or slight noise tolerated via threshold.

        Params:
          chroma_std_threshold: raise to be more forgiving (treat near-gray as grayscale).
          sample_max: downsize longest edge to this for speed; small color details can be diluted.
        """
        from .image_encoding import image_is_color

        try:
            self.color = image_is_color(
                self.path,
                chroma_std_threshold=chroma_std_threshold,
                sample_max=sample_max,
            )
            return self.color

        except Exception as e:
            log(
                Severity.ERROR,
                "formats.image_conversion.ImageFile.__set_color_property",
                f"Failed to determine if image is color for {self.path}: {e}",
            )
            raise

    def compress(
        self,
        dest_path,
        quality_grayscale: int,
        quality_color: int,
        max_long_edge: int | None = None,
        max_height: int | None = None,
        preserve_alpha: bool = True,
        *,
        defer_replace: bool = False,
    ) -> bool:
        """
        Compresses the image file to a .JPG or .WEBP at the destination path.

        - Preserves alpha for WebP by default, including palette transparency.
        - Set preserve_alpha=False to discard transparency without compositing.
        - JPEG cannot preserve alpha and always discards it.
        - Encodes to a dot-prefixed sibling, then renames to dest_path on success.
        - Overwrites existing file at dest_path only after encoding and verification.
        - defer_replace=True leaves compressed_image pointing at the dot file so
          the caller can compare sizes before publishing or discarding it.
        - 'quality' ranges from 1 (lowest) to 95 (highest).
        - If max_long_edge is set (e.g., 2200), longest side is capped to that size.
        - If max_height is set (e.g., 3200), height is capped to that size.
          Both caps can be used independently or together.
        - Output format is deduced from dest_path extension (.jpg/.jpeg/.webp)
        """
        from PIL import Image
        from .image_encoding import UnsupportedImageFormat, encode_image

        self.compressed_image = None
        dest_path = Path(dest_path)
        check_local_path(self.path)
        check_local_path(dest_path)
        staged_path = dest_path.with_name(f".{dest_path.name}")

        def select_quality():
            if self.color is None:
                self.__set_color_property()
            return quality_color if self.color else quality_grayscale

        with ExitStack() as staging:
            def allocate_output():
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                with staged_path.open("xb"):
                    staging.callback(staged_path.unlink, missing_ok=True)
                return staged_path

            try:
                if not self.source_unchanged():
                    raise RuntimeError(f"Source changed before compression: {self.path}")

                try:
                    encode_image(
                        self.path,
                        allocate_output=allocate_output,
                        extension=dest_path.suffix.lower(),
                        quality=select_quality,
                        max_long_edge=max_long_edge,
                        max_height=max_height,
                        preserve_alpha=preserve_alpha,
                    )
                except UnsupportedImageFormat as error:
                    log(
                        Severity.CRITICAL,
                        "ImageFile.compress",
                        f"Unsupported export format: {error}",
                    )
                    return False

                # Both Pillow handles must be closed before replacement on Windows.
                with Image.open(staged_path) as encoded:
                    encoded.verify()
                if not self.source_unchanged():
                    raise RuntimeError(f"Source changed during compression: {self.path}")

                if defer_replace:
                    self.compressed_image = self.__class__(staged_path)
                    staging.pop_all()  # The caller now owns the candidate.
                else:
                    if dest_path.exists():
                        staged_path.chmod(stat.S_IMODE(dest_path.stat().st_mode))
                    os.replace(staged_path, dest_path)
                    staging.pop_all()  # The staging name is free for another writer.
                    self.compressed_image = self.__class__(dest_path)
                self.compressed_image.color = self.color
                return True

            except Exception as error:
                log(
                    Severity.ERROR,
                    "formats.image_conversion.ImageFile.compress",
                    f"Failed to convert/compress image {self.path}: {error}",
                )
                return False

    def get_description(self):
        if self.color is None:
            color_description = "Undefined"
        elif self.color:
            color_description = "Color"
        else:
            color_description = "Grayscale"
        return (
            f"{self.file_name} - Dimensions: {self.width}x{self.height}, Color: {color_description}, "
            f"Size {self.size} bytes"
        )


def convert_to_webp(
    source,
    *,
    quality_color=80,
    quality_grayscale=45,
    max_long_edge=None,
    max_height=None,
    preserve_multiframe=True,
    maximum_size_ratio=0.75,
    replace_source=False,
):
    """Convert a local path or ImageFile snapshot and return its outcome.

    The original is retained by default. Re-encoding a WebP at its own path
    requires replace_source=True. A None size ratio accepts any output size.
    """
    from PIL import Image

    if maximum_size_ratio is not None and not 0 < maximum_size_ratio <= 1:
        raise ValueError('The maximum size ratio must be greater than zero and at most one.')
    source_path = source.path if isinstance(source, ImageFile) else Path(source)
    check_local_path(source_path)
    if source_path.is_symlink():
        raise ValueError(f"Image links are preserved: {source_path}")
    img_file_cls = source if isinstance(source, ImageFile) else ImageFile(source_path)
    dest_path = source_path if img_file_cls.ext == "webp" else source_path.with_suffix(".webp")
    if dest_path == source_path and not replace_source:
        raise FileExistsError(f'A separate destination is needed to preserve the WebP source: {source_path}')
    check_local_path(dest_path)
    staged_path = None
    owns_staged_file = False
    try:
        if not img_file_cls.source_unchanged():
            raise RuntimeError(f"Source changed before compression: {source_path}")
        if preserve_multiframe:
            with Image.open(source_path) as image:
                if getattr(image, "n_frames", 1) > 1:
                    log(
                        Severity.INFO,
                        "Image compression",
                        f"Keeping animated/multipage original: {source_path}",
                    )
                    return "Kept original (animated/multipage)"
        if dest_path != source_path and (dest_path.exists() or dest_path.is_symlink()):
            raise FileExistsError(f"Output already exists: {dest_path}")
        log(
            Severity.DEBUG,
            "formats.image_conversion.convert_to_webp",
            f"Compressing {img_file_cls.file_name}...",
        )
        result = img_file_cls.compress(
            dest_path=dest_path,
            defer_replace=True,
            quality_grayscale=quality_grayscale,
            quality_color=quality_color,
            max_long_edge=max_long_edge,
            max_height=max_height,
        )
        if not result:
            raise OSError(f"Could not compress {source_path}")
        staged_path = img_file_cls.compressed_image.path
        owns_staged_file = True
        if not img_file_cls.source_unchanged():
            raise RuntimeError(f"Source changed during compression: {source_path}")

        if (
            maximum_size_ratio is None
            or img_file_cls.compressed_image.size < img_file_cls.size * maximum_size_ratio
        ):
            if dest_path == source_path:
                # Same-filesystem replacement keeps a WebP source intact
                # until its complete replacement is ready.
                staged_path.chmod(stat.S_IMODE(source_path.stat().st_mode))
                os.replace(staged_path, dest_path)
            else:
                # Exclusive publication refuses a destination created by
                # another operation while this image was being encoded.
                link_or_copy_exclusive(staged_path, dest_path)
                staged_path.unlink()
                if replace_source:
                    if not img_file_cls.source_unchanged():
                        raise RuntimeError(
                            f"Output created, but source changed before deletion: {source_path}"
                        )
                    if not img_file_cls.delete_file():
                        raise OSError(f"Output created, but could not delete {source_path}")
            return "Converted to WEBP"
        return "Kept original (size threshold)"
    finally:
        if owns_staged_file and staged_path.exists():
            staged_path.unlink()

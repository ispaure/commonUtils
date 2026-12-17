"""Opt-in layer-backed still images for Apple Toga hosts."""

from functools import lru_cache, partial


@lru_cache(maxsize=2)
def apple_picture_class(use_uikit_view=False):
    from rubicon.objc import ObjCClass

    try:
        view = ObjCClass('CommonUtilsRasterView')
    except NameError:
        return ObjCClass('UIImageView')
    view.setUsesUIKitImageView_(use_uikit_view)
    return ObjCClass('UIImageView') if use_uikit_view else view


def apple_picture(image=None, *, use_uikit_view=False):
    picture = apple_picture_class(use_uikit_view).alloc().init()
    if image is not None:
        picture.setImage_(image)
    return picture


def install_apple_views(*, use_uikit_view=False):
    """Use the same still-image surface for Toga image views and native canvases."""
    from toga_iOS.widgets import imageview
    from .image_canvas import ImageCanvas

    ImageCanvas.apple_picture_factory = staticmethod(partial(apple_picture, use_uikit_view=use_uikit_view))
    imageview.UIImageView = apple_picture_class(use_uikit_view)

"""Share a link, read or write the clipboard, and open the app's system settings on iOS and Android.

Every helper takes the running ``toga.App``. They load only the platform bridge
they need; on another platform ``share_link`` shows the text in a dialog and
the clipboard helpers use no system clipboard.
"""

import asyncio

import toga


def _platform():
    return toga.platform.current_platform


def _object(receiver, selector):
    # On some UIKit builds Rubicon exposes Objective-C properties as bound methods.
    from rubicon.objc import ObjCInstance, objc_id, send_message

    return ObjCInstance(send_message(receiver, selector, restype=objc_id))


def _apple_presenter(app, controller):
    if controller is None:
        window = app.main_window._impl.native
        controller = _object(window, "rootViewController")
    view = _object(controller, "view")
    window = _object(view, "window") if view is not None else None
    if window is None:
        raise RuntimeError("The sharing screen is not on screen.")
    root = _object(window, "rootViewController")
    return root, _object(root, "view")


async def share_link(app, url, *, title="Share", controller=None, timeout=1.5):
    """Open the system share sheet for ``url``. Raises RuntimeError or ValueError if it cannot open.

    On iOS, ``controller`` is a view controller on screen (default: the main
    window's root). The sheet is anchored for iPad and presented as a page
    sheet on phones, where automatic presentation can be declined beside a
    vertical tab bar.
    """
    platform = _platform()
    if platform == "iOS":
        from rubicon.objc import Block, NSInteger, ObjCClass, send_message

        link = ObjCClass("NSURL").URLWithString_(url)
        if link is None:
            raise ValueError("The link cannot be shared.")
        presenter, anchor = _apple_presenter(app, controller)
        sheet = ObjCClass("UIActivityViewController").alloc().initWithActivityItems_applicationActivities_(
            [link], None)
        if sheet is None:
            raise RuntimeError("The share sheet is unavailable.")
        traits = _object(presenter, "traitCollection")
        if send_message(traits, "userInterfaceIdiom", restype=NSInteger) == 0:
            sheet.modalPresentationStyle = 1  # UIModalPresentationPageSheet
        popover = _object(sheet, "popoverPresentationController")
        if popover is not None:
            popover.sourceView = anchor
            popover.sourceRect = anchor.bounds
        presented = asyncio.Event()
        presenter.presentViewController_animated_completion_(sheet, True, Block(presented.set, None))
        try:
            await asyncio.wait_for(presented.wait(), timeout=timeout)
        except TimeoutError:
            if _object(sheet, "presentingViewController") is None:
                raise RuntimeError("The share sheet did not open.") from None
    elif platform == "android":
        from android.content import Intent

        intent = Intent(Intent.ACTION_SEND)
        intent.setType("text/plain")
        intent.putExtra(Intent.EXTRA_TEXT, url)
        app._impl.native.startActivity(Intent.createChooser(intent, title))
    else:
        await app.main_window.dialog(toga.InfoDialog(title, url))


_host_clipboard = ""


def clipboard_text(app):
    """The clipboard's plain text, or an empty string."""
    platform = _platform()
    if platform == "iOS":
        from rubicon.objc import ObjCClass

        board = _object(ObjCClass("UIPasteboard"), "generalPasteboard")
        return str(_object(board, "string") or "")
    if platform == "android":
        board = app._impl.native.getSystemService("clipboard")
        clip = board.getPrimaryClip()
        return str(clip.getItemAt(0).getText() or "") if clip and clip.getItemCount() else ""
    return _host_clipboard


def copy_text(app, text, *, label="Link"):
    """Put plain text on the clipboard. ``label`` names it for Android's clipboard preview."""
    global _host_clipboard
    platform = _platform()
    if platform == "iOS":
        from rubicon.objc import ObjCClass

        _object(ObjCClass("UIPasteboard"), "generalPasteboard").string = text
    elif platform == "android":
        from android.content import ClipData

        app._impl.native.getSystemService("clipboard").setPrimaryClip(ClipData.newPlainText(label, text))
    else:
        _host_clipboard = text


def open_app_settings(app):
    """Open this app's page in system settings, for permissions such as local network or camera."""
    platform = _platform()
    if platform == "iOS":
        from rubicon.objc import ObjCClass

        url = ObjCClass("NSURL").URLWithString_("app-settings:")
        app._impl.native.openURL_options_completionHandler_(url, {}, None)
    elif platform == "android":
        from android.content import Intent
        from android.net import Uri
        from android.provider import Settings

        activity = app._impl.native
        activity.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                                      Uri.parse("package:" + str(activity.getPackageName()))))


__all__ = ["clipboard_text", "copy_text", "open_app_settings", "share_link"]

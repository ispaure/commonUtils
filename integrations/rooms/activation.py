"""Deliver invite URLs that the operating system opens the app with to the app's handler.

The native side calls ``receive_url``: the iOS scene delegate in
``activation_ios`` and the Android ``InviteActivity`` from ``native/android``.
The app calls ``listen(handler)`` once its UI can take an invite. A URL that
arrives earlier, as during a cold launch, waits for that call. The handler
runs on the app's event loop; a coroutine result is scheduled as a task.
"""

import asyncio
import inspect

APPLE_INVITE_DELEGATE = "CUInviteAppDelegate"
ANDROID_INVITE_ACTIVITY = "io.github.ispaure.commonutils.InviteActivity"

_handler = None
_pending = None


def listen(handler):
    """Route activations to ``handler(url)``; pass None to stop. A waiting URL is delivered next."""
    global _handler, _pending
    _handler = handler
    if handler is not None and _pending is not None:
        url, _pending = _pending, None
        _schedule(url)


def receive_url(url):
    """Called by native code with the full activation URL."""
    global _pending
    url = str(url)
    if _handler is None or _loop() is None:
        _pending = url
        return
    _schedule(url)


def _loop():
    try:
        import toga
    except ImportError:
        return None
    app = toga.App.app
    return app.loop if app is not None else None


def _deliver(url):
    handler = _handler
    if handler is None:
        global _pending
        _pending = url
        return
    result = handler(url)
    if inspect.isawaitable(result):
        asyncio.ensure_future(result)


def _schedule(url):
    loop = _loop()
    if loop is None:
        global _pending
        _pending = url
        return
    loop.call_soon_threadsafe(_deliver, url)

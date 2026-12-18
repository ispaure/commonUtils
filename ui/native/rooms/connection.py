"""Run one room connection behind a cancellable progress view, and scan an invite QR code."""

import asyncio
from dataclasses import dataclass

from .screens import connecting_view


@dataclass(frozen=True)
class Outcome:
    """How a connection attempt ended: it succeeded, the user cancelled it, or ``error`` was raised."""

    succeeded: bool = False
    cancelled: bool = False
    error: BaseException | None = None


class ConnectionAttempt:
    """Own the single in-flight host or join operation of a room screen.

    ``present(view)`` shows the progress view in place of the current content
    and returns ``restore(succeeded)``, which the attempt calls when it ends; on
    success the app usually leaves the progress in place until it shows the room.
    ``errors`` are the exception types reported as a failed ``Outcome``; other
    exceptions propagate.
    """

    def __init__(self, theme, present, *, errors=(ValueError, OSError), cancel_label="Cancel"):
        self.theme = theme
        self.present = present
        self.errors = errors
        self.cancel_label = cancel_label
        self.busy = False
        self.task = None

    def cancel(self):
        """Cancel the cancellable attempt in progress, if any."""
        if self.task is not None:
            self.task.cancel()

    async def run(self, message, operation, *, cancellable=False, succeeded=None):
        """Await ``operation()``; returns an ``Outcome``, or None if another attempt is in progress.

        ``succeeded()``, when given, runs after a successful operation and before
        ``restore``, for example to show the joined room while the progress view
        still owns the screen.
        """
        if self.busy:
            return None
        self.busy = True
        task = asyncio.create_task(operation()) if cancellable else None
        self.task = task
        view, bar = connecting_view(self.theme, message, (lambda widget: task.cancel()) if task else None,
                                    cancel_label=self.cancel_label)
        restore = self.present(view)
        ok = False
        try:
            await (task if task is not None else operation())
            ok = True
            if succeeded is not None:
                succeeded()
            return Outcome(succeeded=True)
        except asyncio.CancelledError:
            if task is None or asyncio.current_task().cancelling():
                raise
            return Outcome(cancelled=True)
        except self.errors as error:
            return Outcome(error=error)
        finally:
            if bar is not None:
                bar.stop()
            self.task = None
            self.busy = False
            if restore is not None:
                restore(ok)


async def scan_invite(viewfinder, prompt, parse, *, current=lambda: True,
                      denied="Camera access is needed to scan. You can paste the invite instead."):
    """Ask for the camera, scan one QR code and parse it with ``parse(code)``.

    Returns None when the scan is dismissed or ``current()`` turns false while
    the camera prompt or viewfinder is open (the user left the screen).
    """
    if viewfinder is None or not await viewfinder.permission():
        raise ValueError(denied)
    if not current():
        return None
    code = await viewfinder.scan(prompt)
    return None if code is None or not current() else parse(code)

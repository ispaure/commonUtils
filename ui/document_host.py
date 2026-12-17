"""Optional application document host; standalone consumers need no registration."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from enum import Enum
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
import weakref
from . import pyside as qt
from shiboken6 import isValid


def register_document_host(host, *, destination='documents'):
    """Register a weak host for an application-defined document destination."""
    app = qt.QApplication.instance()
    hosts = getattr(app, '_commonutils_document_hosts', None)
    if hosts is None:
        hosts = app._commonutils_document_hosts = {}
    hosts[destination] = weakref.ref(host)
    if destination == 'documents':
        app._commonutils_document_host = weakref.ref(host)


def current_document_host(window=None, *, destination=None):
    """Resolve an explicit destination or the origin document's destination.

    Unregistered destinations remain standalone; they never fall into another host.
    Existing callers without a destination keep the default document host.
    """
    app = qt.QApplication.instance()
    destination = destination or getattr(window, 'document_destination', 'documents')
    reference = getattr(app, '_commonutils_document_hosts', {}).get(destination)
    if destination == 'documents':
        reference = getattr(app, '_commonutils_document_host', reference)
    host = reference() if reference else None
    return host if host is not None and isValid(host) else None


def document_creation_scope(origin):
    """Keep asynchronously created related documents with their originating host.

    Hosts may provide creation_scope(origin); standalone consumers need no hook.
    Resolve the origin at completion, so a moved document follows its live owner.
    """
    host = current_document_host(origin)
    scope = getattr(host, 'creation_scope', None)
    return scope(origin) if scope is not None else nullcontext()


def show_document(window, *, detached=False, allow_new_tabs=True):
    host = current_document_host(window)
    if host is not None and host.window().isVisible() and not host.closing:
        if detached or not allow_new_tabs:
            accepted = host.present(window, detached=detached, allow_new_tabs=allow_new_tabs)
        else:
            accepted = host.present(window)
        if accepted is False:
            return None
    else:
        window.showNormal() if window.isMinimized() else window.show()
        window.raise_()
        window.activateWindow()
    return window


def document_is_open(window):
    if not isValid(window):
        return False
    host = current_document_host(window)
    if host is not None and window in host.records:
        return not host.records[window]['closed']
    return window.isVisible()


def host_keeps_document(window):
    """An origin view may close while the main host retains its document."""
    host = current_document_host(window)
    return bool(host is not None and not host.closing and window in host.records
                and not host.records[window]['closed'])


def document_owner(widget, owner_type):
    """Locate a retained document rather than its outer application window."""
    while widget is not None:
        if isinstance(widget, owner_type):
            return widget
        widget = widget.parentWidget()
    return None


def close_document(window):
    """Dispatch hosted document close locally, without closing its native ancestor.

    Keep document shutdown separate from native window shutdown after embedding.
    Close handlers still own vetoes, worker retirement and unsaved prompts.
    """
    if window.isWindow():
        accepted = window.close()
        _close_finished(window, accepted)
        return accepted
    event = qt.QCloseEvent()
    qt.QApplication.sendEvent(window, event)
    _close_finished(window, event.isAccepted())
    if event.isAccepted():
        window.hide()
        if window.testAttribute(qt.Qt.WidgetAttribute.WA_DeleteOnClose):
            window.deleteLater()
    return event.isAccepted()


def _close_finished(window, accepted):
    host = current_document_host(window)
    callback = getattr(host, "document_close_finished", None)
    if callback is not None:
        callback(window, accepted)


class CloseOutcome(Enum):
    """A close decision, distinct from asynchronous owner retirement."""
    ACCEPTED = 'accepted'
    VETOED = 'vetoed'
    PENDING = 'pending'


_approved_owner = ContextVar('approved_close_owner', default=None)


def close_is_approved(owner):
    """True only during this owner's synchronous commit after preflight."""
    return _approved_owner.get() is owner


@contextmanager
def approved_close(owner):
    token = _approved_owner.set(owner)
    try:
        yield
    finally:
        _approved_owner.reset(token)


def needs_native_close_decision(window):
    """A one-phase third-party close handler can only decide by actually closing."""
    if hasattr(window, 'preflight_close') or getattr(window, 'close_without_veto', False):
        return False
    if hasattr(window, 'request_close') or hasattr(window, 'prepare_close'):
        return True
    if isinstance(window, qt.QDialog) and type(window).reject is not qt.QDialog.reject:
        return True
    return type(window).closeEvent not in (qt.QWidget.closeEvent, qt.QMainWindow.closeEvent, qt.QDialog.closeEvent)


def preflight_document_close(window):
    """An adapter resolves its save decision without closing or unembedding the view."""
    check = getattr(window, 'preflight_close', None)
    return check() if check is not None else CloseOutcome.ACCEPTED


def request_document_close(window):
    """Ask an owner to close without inspecting its workers or private state.

    Custom owners expose request_close() and idle. Plain widgets retain their
    native close veto; legacy prepare_close owners can defer retirement.
    """
    request = getattr(window, 'request_close', None)
    if request is not None:
        return request()
    if not getattr(window, 'prepare_close', lambda: True)():
        return CloseOutcome.PENDING
    accepted = close_document(window)
    if accepted:
        return CloseOutcome.ACCEPTED
    if getattr(window, 'close_without_veto', False):
        # Worker owners can hide and ignore Close while their cancellation drains.
        return CloseOutcome.PENDING
    return CloseOutcome.ACCEPTED if not document_is_open(window) else CloseOutcome.VETOED

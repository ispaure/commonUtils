"""Set UIKit properties through their Objective-C setters.

Rubicon handles ``native.name = value`` as a property only when the class
publishes the property or a getter method called ``name``. UIView's
``hidden``, ``opaque``, ``multipleTouchEnabled`` and ``exclusiveTouch`` have
neither on iOS (their getters are ``isHidden`` and so on): the assignment
silently becomes a Python attribute and UIKit never sees it. Reading the same
name back then returns that Python value, or raises when there is none.
``set_native`` calls ``setName:`` instead, which always reaches UIKit.
"""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------


def set_native(native, name, value):
    """Call ``native.setName:(value)`` for the Objective-C property ``name``."""
    getattr(native, 'set' + name[:1].upper() + name[1:] + '_')(value)
    return native


def set_hidden(native, hidden=True):
    """Hide or show a UIKit view (or any object with ``setHidden:``)."""
    return set_native(native, 'hidden', bool(hidden))


def is_hidden(native):
    """Whether UIKit hides ``native``; read through ``isHidden``, never ``.hidden``."""
    return bool(native.isHidden())


def hide_scroll_edge_effects(scroll_view):
    """Hide the top and bottom scroll-edge effects (iOS 26+) of a UIScrollView.

    Older iOS versions have no edge effects; the view is then left unchanged.
    """
    from rubicon.objc import SEL
    for edge in ('topEdgeEffect', 'bottomEdgeEffect'):
        if scroll_view.respondsToSelector(SEL(edge)):
            set_hidden(getattr(scroll_view, edge))
    return scroll_view

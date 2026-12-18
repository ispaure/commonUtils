"""Final standings order, result titles and the winner celebration."""

import toga


def ranked(scores, winners=()):
    """``(key, score)`` pairs from highest score; at equal scores, winners first, then in the given order."""
    winners = set(winners)
    return sorted(scores.items(), key=lambda pair: (-pair[1], pair[0] not in winners))


def result_title(winners, *, head_to_head=False):
    """"Winner", or "Tied match" / "Shared first place" when more than one player won."""
    if len(winners) > 1:
        return "Tied match" if head_to_head else "Shared first place"
    return "Winner"


DEFAULT_PALETTE = {
    "leaves": ("#B87D3B", "#E0B063", "#F7D69C", "#8F592E"),
    "seals": ("#783645", "#38614D"),
    "highlight": "#F7D68C",
}


class Celebration:
    """A short, noninteractive confetti burst over the whole window for a single winner.

    The app compiles ``native/ios/WinnerConfetti.m`` and ``native/android`` (see
    ``ui.native.rooms.native_build``). iOS skips the burst under Reduce Motion;
    apps with their own motion preference check it before calling ``show``.
    ``palette`` takes ``leaves`` and ``seals`` colour lists and a ``highlight``.
    """

    def __init__(self, app, palette=None):
        self.app = app
        self.palette = palette or DEFAULT_PALETTE
        self.active = None

    def _colors(self):
        return ",".join(self.palette["leaves"]), ",".join(self.palette["seals"]), self.palette["highlight"]

    def show(self):
        self.dismiss()
        platform = toga.platform.current_platform
        leaves, seals, highlight = self._colors()
        if platform == "iOS":
            from rubicon.objc import ObjCClass

            self.active = ObjCClass("CUWinnerConfetti").showIn(self.app.main_window._impl.native, leaves=leaves,
                                                                seals=seals, highlight=highlight)
        elif platform == "android":
            from java import jclass

            self.active = jclass("io.github.ispaure.commonutils.WinnerConfetti").showIn(
                self.app._impl.native, leaves, seals, highlight)
        return self.active

    def dismiss(self):
        if self.active is None:
            return
        if toga.platform.current_platform == "iOS":
            self.active.removeFromSuperview()
        elif toga.platform.current_platform == "android":
            self.active.dismiss()
        self.active = None

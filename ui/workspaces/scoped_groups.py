"""Horizontal Qt tab groups confined to one host-owned splitter."""

from contextlib import contextmanager

from shiboken6 import isValid

from .. import pyside as qt


class ScopedGroups(qt.QObject):
    """Own layout and selection. The host constructs tabs and owns document lifetime."""

    def __init__(self, splitter, make_group, publish, *, movable, transferred=None,
                 duplicate=None, release_duplicate=None, limit=3):
        if (duplicate is None) != (release_duplicate is None):
            raise ValueError('Provide both duplicate-view lookup and release callbacks')
        super().__init__(splitter)
        self.splitter = splitter
        self.make_group = make_group
        self.publish = publish
        self.movable = movable
        self.transferred = transferred
        self.duplicate = duplicate
        self.release_duplicate = release_duplicate
        self.limit = limit
        self.groups = []
        self.active = None
        self.changing = False
        splitter.setChildrenCollapsible(False)
        qt.QApplication.instance().focusChanged.connect(self._focus_changed)

    @contextmanager
    def changing_layout(self):
        """Ignore intermediate Qt focus and selection as pages are reparented."""
        previous = self.changing
        self.changing = True
        try:
            yield
        finally:
            self.changing = previous

    def activate(self, group):
        if not self.changing and group in self.groups and isValid(group):
            self.active = group
            self.publish(group)

    def _focus_changed(self, before, after):
        if after is None or self.changing:
            return
        for group in self.groups:
            if isValid(group) and (after is group or group.isAncestorOf(after)):
                if group is not self.active:
                    self.activate(group)
                break

    def group_for(self, view):
        if view is not None and isValid(view):
            return next((g for g in self.groups if isValid(g) and g.indexOf(view) >= 0), None)
        return None

    def _widths(self):
        return dict(zip(self.groups, self.splitter.sizes()))

    def _resize(self, widths):
        self.splitter.setSizes([widths[g] for g in self.groups])

    def _insert(self, position, anchor):
        widths = self._widths()
        group = self.make_group()
        group.currentChanged.connect(lambda _: self.activate(group))
        self.groups.insert(position, group)
        self.splitter.insertWidget(position, group)
        if self.splitter.isVisible():
            group.show()
        if anchor is not None:
            available = widths[anchor] - self.splitter.handleWidth()
            widths[group] = max(group.minimumWidth(), available // 2)
            widths[anchor] = max(anchor.minimumWidth(), available - widths[group])
            self._resize(widths)
        return group

    def add(self, position=None):
        """Create an empty group, also used to reconstruct saved layouts."""
        if len(self.groups) >= self.limit:
            return None
        position = len(self.groups) if position is None else position
        if not 0 <= position <= len(self.groups):
            return None
        anchor = self.groups[min(position, len(self.groups) - 1)] if self.groups else None
        with self.changing_layout():
            group = self._insert(position, anchor)
        self.activate(group)
        return group

    def _fits_split(self, group):
        width = self.splitter.sizes()[self.groups.index(group)]
        return (len(self.groups) == 1 or not self.splitter.isVisible()
                or width >= 2 * group.minimumWidth() + self.splitter.handleWidth())

    def split(self, group, side, populate=None):
        if (group not in self.groups or side not in ('left', 'right') or len(self.groups) >= self.limit
                or not self._fits_split(group)):
            return None
        with self.changing_layout():
            new_group = self._insert(self.groups.index(group) + (side == 'right'), group)
            if populate is not None:
                populate(new_group)
        self.activate(new_group)
        return new_group

    def can_move(self, view, target, placement='tabs', index=None):
        source = self.group_for(view)
        if (self.changing or source is None or target not in self.groups or not isValid(target)
                or placement not in ('tabs', 'left', 'right') or not self.movable(view)):
            return False
        if placement == 'tabs' or not target.count():
            if index is not None and not 0 <= index <= target.count():
                return False
            return source is not target or source.indexOf(view) != self._tab_index(target, index)
        if source.count() > 1:
            return len(self.groups) < self.limit and self._fits_split(target)
        old = self.groups.index(source)
        boundary = self.groups.index(target) + (placement == 'right')
        return source is not target and old != boundary - (old < boundary)

    @staticmethod
    def _tab_index(group, index):
        return group.count() - 1 if index is None else min(index, group.count() - 1)

    def _transfer(self, view, source, target, index):
        existing = self.duplicate(view, target) if self.duplicate else None
        old = source.indexOf(view)
        if existing is not None:
            if index is not None:
                slot = target.indexOf(existing)
                target.tabBar().moveTab(slot, index - (slot < index))
            source.removeTab(old)
            self.release_duplicate(view, existing)
            return existing
        icon, title, tooltip = source.tabIcon(old), source.tabText(old), source.tabToolTip(old)
        source.removeTab(old)
        slot = target.insertTab(target.count() if index is None else index, view, icon, title)
        target.setTabToolTip(slot, tooltip)
        if self.transferred:
            self.transferred(view, target)
        return view

    def _remove_group(self, group, receiver):
        widths = self._widths()
        widths[receiver] += widths.pop(group) + self.splitter.handleWidth()
        self.groups.remove(group)
        if self.active is group:
            self.active = receiver
        group.hide()
        group.setParent(None)
        group.deleteLater()
        self._resize(widths)

    def prune(self, receiver=None):
        for group in tuple(self.groups):
            if isValid(group) and not group.count() and len(self.groups) > 1:
                target = receiver
                if target not in self.groups or target is group:
                    index = self.groups.index(group)
                    target = self.groups[index - 1 if index else 1]
                self._remove_group(group, target)

    def _side_target(self, source, target, side):
        position = self.groups.index(target) + (side == 'right')
        if source.count() > 1:
            return self._insert(position, target)
        widths = self._widths()
        if self.groups.index(source) < position:
            position -= 1
        self.groups.remove(source)
        self.groups.insert(position, source)
        self.splitter.insertWidget(position, source)
        self._resize(widths)
        return source

    def move(self, view, target, placement='tabs', index=None, *, select=False):
        if not self.can_move(view, target, placement, index):
            return False
        source = self.group_for(view)
        focused = qt.QApplication.focusWidget()
        activation = target
        with self.changing_layout():
            if placement != 'tabs' and target.count():
                target = self._side_target(source, target, placement)
                activation = target
            if source is target:
                if placement == 'tabs':
                    target.tabBar().moveTab(target.indexOf(view), self._tab_index(target, index))
                    if select:
                        target.setCurrentWidget(view)
                    else:
                        activation = self.active
            else:
                slot = index if placement == 'tabs' else None
                view = self._transfer(view, source, target, slot)
                target.setCurrentWidget(view)
                self.prune(target)
            if activation is target and target.currentWidget() is view:
                focus = focused if focused and isValid(focused) and view.isAncestorOf(focused) else view
                focus.setFocus()
        self.activate(activation)
        return True

    def merge(self, group):
        """Close a layout column. Keep the receiving column's selected page."""
        if group not in self.groups or len(self.groups) == 1:
            return False
        views = [group.widget(i) for i in range(group.count())]
        if self.changing or not all(self.movable(view) for view in views):
            return False
        index = self.groups.index(group)
        target = self.groups[index - 1 if index else 1]
        activation = target if self.active is group else self.active
        with self.changing_layout():
            for view in views:
                self._transfer(view, group, target, None)
            self._remove_group(group, target)
            if activation is target and target.currentWidget() is not None:
                target.currentWidget().setFocus()
        self.activate(activation)
        return True

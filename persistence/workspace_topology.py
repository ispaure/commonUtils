"""Versioned workspace topology. Resource admission and payloads belong to the host."""

import re

_TOKEN = re.compile('[0-9a-f]{32}')


def token(value):
    return isinstance(value, str) and _TOKEN.fullmatch(value) is not None


def _require(condition):
    if not condition:
        raise ValueError('Invalid workspace topology')


def _keys(value, *names):
    _require(isinstance(value, dict) and set(value) == set(names))


def _integer(value, low, high):
    return type(value) is int and low <= value <= high


def groups(tree):
    """Yield leaves in split order after validation."""
    if tree is None:
        return
    if 'tabs' in tree:
        yield tree
    else:
        for child in tree['children']:
            yield from groups(child)


def validate(document):
    """Check a complete snapshot before creating containers. Return view-to-resource IDs."""
    _keys(document, 'version', 'windows')
    _require(type(document['version']) is int and document['version'] == 1)
    windows = document['windows']
    _require(isinstance(windows, list) and 1 <= len(windows) <= 256)
    views = {}
    group_ids = set()

    def visit(node, depth):
        _require(depth <= 32 and isinstance(node, dict))
        if 'tabs' in node:
            _keys(node, 'group', 'active', 'tabs')
            identity = node['group']
            _require(token(identity) and identity not in group_ids)
            group_ids.add(identity)
            _require(isinstance(node['tabs'], list))
            members = set()
            for tab in node['tabs']:
                _keys(tab, 'view', 'resource')
                key, resource = tab['view'], tab['resource']
                _require(token(key) and key not in views and token(resource))
                members.add(key)
                views[key] = resource
            _require((token(node['active']) and node['active'] in members) if members else node['active'] is None)
        else:
            _keys(node, 'axis', 'sizes', 'children')
            _require(node['axis'] in ('x', 'y'))
            children, sizes = node['children'], node['sizes']
            _require(isinstance(children, list) and 2 <= len(children) <= 4096)
            _require(isinstance(sizes, list) and len(sizes) == len(children)
                     and all(_integer(n, 0, 2**30) for n in sizes) and any(sizes))
            for child in children:
                visit(child, depth + 1)

    for index, window in enumerate(windows):
        _keys(window, 'tree', 'active_group', 'placement')
        tree = window['tree']
        if tree is None:
            _require(index == 0 and window['active_group'] is None)
        else:
            visit(tree, 0)
            _require(any(group['group'] == window['active_group'] for group in groups(tree)))
        placement = window['placement']
        if index == 0:
            _require(placement is None)
        else:
            _keys(placement, 'screen', 'available', 'frame', 'dpi')
            _require(token(placement['screen']) and _integer(placement['dpi'], 1, 10000))
            for key in ('available', 'frame'):
                rect = placement[key]
                _require(isinstance(rect, list) and len(rect) == 4 and
                         all(_integer(n, -(2**30), 2**30) for n in rect[:2]) and
                         all(_integer(n, 1, 2**30) for n in rect[2:]))
    return views

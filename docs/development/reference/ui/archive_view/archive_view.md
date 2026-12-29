# Archive contents widgets

[User guide](../../../../user/archive_view/archive_view.md) · [Developer API map](../../../public-apis.md)

Passive archive entry lists, folder navigation and previews. Widgets emit requests; the application owns jobs, passwords, mutations and error presentation.

The archive view shares entry-selection mechanics with the file browser. It
indexes members by parent and formats cells when the view requests them.

## Files

| File | Responsibility / public entry points |
| --- | --- |
| [__init__.py](../../../../../ui/archive_view/__init__.py) | Passive ZIP/TAR navigation and previews for Qt applications. |
| [contents.py](../../../../../ui/archive_view/contents.py) | Reusable archive contents view; navigation and presentation only. |
| [entries.py](../../../../../ui/archive_view/entries.py) | Archive folder index and sortable entry table model. |
| [widgets.py](../../../../../ui/archive_view/widgets.py) | Aspect-preserving image display and formatted sizes. |

[Parent guide](../ui.md)


## Passive archive contents

`commonUtils.ui.archive_view.ArchiveContents` provides folder navigation,
filtering, numeric sorting, selection details and text/image presentation. It
accepts entries and decoded previews and emits preview, extraction and removal requests.
Use `selected_paths()` for a multiple selection or `selected_member()` for one
archive path and its directory flag. The owner supplies jobs and credential policy.
See the [archive guide](../../archives/archives.md)
for a runnable integration outline and responsibility boundaries.

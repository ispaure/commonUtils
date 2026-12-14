# Open a web link

```python
from commonUtils.integrations.web import open_url

opened = open_url('https://example.com')
```

The operating system opens the default browser. `open_url` returns `True` when a
browser accepted the link and `False` otherwise. Callers own URL configuration
and validation; opening a browser does not prove the remote page loaded.
[Library overview](../../../overview.md).

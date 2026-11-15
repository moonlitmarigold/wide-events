# Settings

An app builds one [`Settings`][wide_events.settings.Settings] and calls `apply()` once at startup.

```python
from wide_events import DEFAULT_COLLECTORS, Settings

Settings(collectors=(*DEFAULT_COLLECTORS, "MyCollector"), debug=True).apply()
```

!!! note "Demo page"
    This page is a stub. The settings docs (handlers, loggers, routing events elsewhere) are still open.

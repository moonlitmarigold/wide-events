# Getting started

## Install

```bash
pip install "wide-events[log]"
```

The core needs only the standard library. The `log` extra adds the JSON formatter and the rich console
handler that `DEFAULT_LOGGING` uses.

## Your first event

```python
from wide_events import Settings, log_event

Settings(debug_events=True).apply()

@log_event
def import_orders(path):
    return 42

import_orders("orders.csv")
```

`debug_events=True` also prints each event to the console, indented:

```json
{
    "loglevel": "INFO",
    "logger": "wide_events.event",
    "message": "import_orders",
    "event": {
        "event_id": "5c71a5e91dfb4579b47d13e84c0614fb",
        "function": "import_orders",
        "module": "__main__",
        "started_at": "2026-11-12T15:09:26.920178+00:00",
        "result_type": "int",
        "outcome": "success",
        "finished_at": "2026-11-12T15:09:26.920196+00:00",
        "duration_ms": 0.02
    },
    "timestamp": "2026-11-12T15:09:26.920404+00:00"
}
```

The same event lands in `logs/wide_events.log` as a single line.

!!! tip "Nested calls"
    A `log_event` function called inside another one does not log on its own: its fields are merged
    into the outer event under the function's name.

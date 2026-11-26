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

## Add your own fields

Anything your code knows about the work goes into the same event, from anywhere below the decorated function:

```python
from wide_events import LogEvent, log_event

@log_event
def import_orders(path):
    LogEvent.set(path=path, user={"id": 7})
    rows = parse(path)
    LogEvent.set(rows=rows)
```

`set(...)` merges: dicts merge key by key, other values overwrite. To group fields under a key of their own, see
[Event blocks](event-blocks.md).

!!! tip "Nested calls"
    A `log_event` function called inside another one does not log on its own: its fields are merged
    into the outer event under the function's name.

## Where to go next

- [Settings](settings.md): pick collectors, change where events go, turn on debug output
- [Collectors](collectors.md): what each built-in collector writes, and how to write your own
- [Function calls](function-calls.md): record arguments, environment and resources of single calls
- [Results and checks](results.md): count what succeeded and failed in a run

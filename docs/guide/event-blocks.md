# Event blocks

An event block is a named part of the wide event. `LogEvent`, the one used so far, writes fields at the top level
of the event. Blocks of your own group related fields under a key, so the fields of the billing code and those of
the upload code never collide.

## `LogEvent`

```python
from wide_events import LogEvent, log_event

@log_event
def import_orders(path):
    LogEvent.set(path=path, user={"id": 7})
    ...
    LogEvent.set(user={"plan": "pro"})
```

`set(...)` merges into the current event: dicts merge key by key, other values overwrite, and `None` values are
skipped. The event above ends with `user: {id: 7, plan: "pro"}`. The full merge rules are on the
[ContextDict](context/context-dict.md) page.

## Blocks of your own

Subclass `LogEvent`, give the block a `namespace` and write it under that key:

```python
from wide_events import LogEvent

class Billing(LogEvent):
    namespace = "billing"
    use_namespace_on_write = True

class Invoice(LogEvent):
    namespace = "invoice"
    parent = Billing
    use_namespace_on_write = True

Billing.set(amount=12.5, currency="EUR")
Invoice.set(number="2026-0042")
```

```json
{
    "billing": {
        "amount": 12.5,
        "currency": "EUR",
        "invoice": {"number": "2026-0042"}
    }
}
```

| Class attribute | Default | What it does |
|---|---|---|
| `namespace` | required | the block's key; non-empty and without a `.` |
| `parent` | `None` | a block to nest under, so its path is the parent's path plus `namespace` |
| `use_namespace_on_write` | `True` (`False` on `LogEvent`) | write under the path; `False` writes at the top level |
| `append_list` | `False` | extend lists that are already in the event instead of replacing them |
| `drop_none` | `True` | skip `None` values |

A block holds no state: `Billing.set(...)` and `Billing(kwargs={...})` both write straight into the current event.
A block with `abstract=True` (`class Base(LogEvent, abstract=True)`) needs no namespace and serves as a base for
other blocks.

## Timers

A `TimerEventBlock` measures durations and writes them under `timers`, in milliseconds:

```python
from wide_events import LogEvent, TimerEventBlock

class Upload(TimerEventBlock, LogEvent):
    namespace = "upload"
    use_namespace_on_write = True

with Upload().timer("s3"):
    upload_file()
```

```json
{"upload": {"timers": {"s3_ms": 812.4}}}
```

Instead of `with`, use `timer = Upload().timer("s3").start_timer()` and later `timer.stop_timer()`.

## Errors

An exception that the decorated function raises is written by `ExceptionCollector`, see
[Collectors](collectors.md).

!!! warning "StatefulEventBlock is not usable yet"
    `StatefulEventBlock` is meant for blocks that attach to the event, so later code can reach the instance with
    `current()`. `log_event` doesn't open the context it attaches to yet, so creating one inside a decorated
    function raises `ContextNotInitError`.

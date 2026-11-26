# wide-events

**Wide events (canonical log lines) for any Python program.**

Instead of a dozen scattered log lines per unit of work, `wide-events` collects everything that happens while a
function runs and logs it **once**, as one structured JSON line, when the function finishes. The idea comes from
web services (one event per request), but works for any program: CLI tools, batch jobs, pipelines, workers.

```python
from wide_events import LogEvent, Settings, log_event

Settings().apply()

@log_event
def import_orders(path):
    LogEvent.set(path=path, user={"id": 7})
    return 120

import_orders("orders.csv")
```

writes one line to `logs/wide_events.log`:

```json
{"loglevel": "INFO", "logger": "wide_events.event", "message": "import_orders", "event": {"started_at": "2026-11-26T19:33:19.633969+00:00", "event_id": "d7c445bc5c154a0b944bad6afb5c237d", "function": "import_orders", "module": "__main__", "path": "orders.csv", "user": {"id": 7}, "duration_ms": 0.14, "finished_at": "2026-11-26T19:33:19.634107+00:00", "outcome": "success", "result_type": "int"}, "timestamp": "2026-11-26T19:33:19.634404+00:00"}
```

## Features

- **One event per call.** `@log_event` opens an event, your code adds fields from anywhere with `LogEvent.set(...)`,
  and the event is logged when the function returns or raises.
- **Collectors** add timing, timestamps, outcome, identity, the exception and the result type for you. Pick and order
  them in `Settings`, or write your own.
- **Nested calls** merge into the outer event under the function's name instead of logging on their own.
- **Function calls** (`record_function_call`) record arguments (with secrets redacted), environment and resource
  usage, on their own logger or inside the surrounding event.
- **Results and checks** (experimental) count successes and failures of steps, calls and checks into one result.
- **Triggers**: a small, namespaced event system the collectors run on, also usable on its own.
- **Plain stdlib logging.** The setup is a `logging.config.dictConfig` dict, so your own and third-party loggers share
  the same handlers. The core has no dependencies.

## Install

```bash
pip install "wide-events[log]"
```

Python 3.13 or newer. The core needs only the standard library. `DEFAULT_LOGGING` uses the JSON formatter and the
rich console handler, which come with the `log` extra; without it, `Settings().apply()` fails with
`Unable to configure formatter 'json'`. Pass your own `logging` config, or `logging=None`, to go without it.

The `ui` extra adds a live progress display and arrow-key menus that share the console with the log output.

## Documentation

- [Getting started](https://github.com/moonlitmarigold/wide-events/blob/main/docs/guide/getting-started.md)
- [Settings and logging](https://github.com/moonlitmarigold/wide-events/blob/main/docs/guide/settings.md)
- [Collectors](https://github.com/moonlitmarigold/wide-events/blob/main/docs/guide/collectors.md)
- [Design](https://github.com/moonlitmarigold/wide-events/blob/main/docs/DESIGN.md): where the idea comes from

Build the full docs, with the API reference, locally:

```bash
uv run --group docs mkdocs serve
```

## Status

Alpha (0.1.0). The API may still change between minor versions. Result recording is experimental.

## License

GPL-3.0, see [LICENSE](LICENSE).

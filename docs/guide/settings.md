# Settings

An app builds one [`Settings`][wide_events.settings.Settings] and calls `apply()` once at startup. It is the
package's composition root: which collectors run, how logging is configured and whether debug output shows.

```python
from wide_events import DEFAULT_COLLECTORS, Settings

Settings(collectors=(*DEFAULT_COLLECTORS, "MyCollector"), debug=True).apply()
```

`Settings` is a frozen dataclass. To change a setting, build a new one and call `apply()` again; the new
one takes effect on the next decorated call. Without any `apply()`, `Settings.active()` returns the defaults and
leaves logging unconfigured, so a library that only imports `wide_events` never changes the app's logging.

## The fields

| Field | Default | What it does |
|---|---|---|
| `collectors` | `DEFAULT_COLLECTORS` | the collectors `log_event` runs, in this order |
| `func_call_collectors` | `DEFAULT_FUNC_CALL_COLLECTORS` | the same for `record_function_call` |
| `result_collectors` | `()` | the same for `record_result` |
| `logging` | a copy of `DEFAULT_LOGGING` | passed to `logging.config.dictConfig` by `apply()`; `None` leaves logging alone |
| `debug` | `False` | shows the package's debug output on the console |
| `debug_logger_name` | `"wide_events.debug"` | the logger the debug output goes to |
| `debug_events` | `False` | also prints every event to the console, as indented JSON |
| `event_block` | `SampleLogEvent` | the block behind `LogEvent`; **not read yet**, `LogEvent` is fixed at import |

## Choosing collectors

The collector fields name collector classes. Only the listed ones run, in the listed order:

```python
from wide_events import Settings

# only these two, outcome first
Settings(collectors=("OutcomeCollector", "TimingCollector")).apply()
```

A name that is not registered fails right away, with the registered names listed:

```text
ValueError: Unknown collectors ['Nope']. Registered: ['TimingCollector', 'TimestampCollector', ...].
```

The built-in collectors and how to write your own are on the [Collectors](collectors.md) page.

## Logging

`apply()` passes `logging` to the stdlib's
[`dictConfig`](https://docs.python.org/3/library/logging.config.html#logging-config-dictschema), the same format as
Django's `LOGGING` setting. `DEFAULT_LOGGING` sets up:

| Name | Kind | What it is for |
|---|---|---|
| `json` | formatter | one JSON object per line, the event under `"event"` |
| `json_indent` | formatter | the same, indented, for reading on a console |
| `console` | handler | rich console at **WARNING**: your problems, not your events |
| `file` | handler | `logs/wide_events.log` with the `json` formatter; the folder is created on the first event |
| `debug` | handler | rich console at DEBUG, used by `debug=True` |
| `debug_json` | handler | rich console with `json_indent`, used by `debug_events=True` |
| `wide_events.event` | logger | the events of `log_event`, to `file` only (`propagate: False`) |
| `wide_events.func_call` | logger | the events of `record_function_call`, to `file` only |
| root | logger | everything else, to `console` at INFO |

Events are logged at INFO, so they never show on the `console` handler. That is on purpose: the console stays
free for warnings and errors, and the file gets one line per event.

### Changing the defaults

Copy `DEFAULT_LOGGING` and change what differs. Never edit it in place:

```python
from copy import deepcopy

from wide_events import DEFAULT_LOGGING, LoggerNames, Settings

config = deepcopy(DEFAULT_LOGGING)
config["handlers"]["file"]["filename"] = "/var/log/myapp/events.log"
config["loggers"][LoggerNames.EVENT_LOGGER]["level"] = "WARNING"

Settings(logging=config).apply()
```

### Sending events somewhere else

To send events to another output, add a handler **with the `json` formatter** and put it on the event logger:

```python
config = deepcopy(DEFAULT_LOGGING)
config["handlers"]["events_stdout"] = {
    "class": "logging.StreamHandler",
    "stream": "ext://sys.stdout",
    "formatter": "json",
}
config["loggers"][LoggerNames.EVENT_LOGGER]["handlers"] = ["file", "events_stdout"]

Settings(logging=config).apply()
```

!!! warning "Why the console handler shows nothing"
    Putting the event logger on the existing `console` handler shows nothing, for two reasons: `console` is set
    to WARNING while events log at INFO, and the rich handler prints only the message (the function name), not
    the event fields. Use a handler of its own with the `json` formatter, as above.

The fields travel on the log record as `record.event`. A handler or formatter of your own can read them from
there.

### Without the `log` extra

`DEFAULT_LOGGING` needs `python-json-logger` and `rich` from the `log` extra. Without them, `apply()` fails with
`Unable to configure formatter 'json'`. Either install `wide-events[log]`, pass a config that uses only stdlib
classes, or pass `logging=None` and configure logging yourself.

## Debug output

- **`debug=True`** routes the debug logger (`wide_events.debug`) to the `debug` handler at DEBUG. The package
  logs its internals there, e.g. the results that `record_result` builds. Pass `debug_logger_name` to use a logger
  of your own.
- **`debug_events=True`** adds the `debug_json` handler to the event and function-call loggers, so each event also
  shows on the console, indented, next to the file.

```python
Settings(debug_events=True).apply()
```

Both switches are applied on top of `logging`, without changing the dict you passed. A debug logger configured in
`logging` itself wins over `debug=False`.

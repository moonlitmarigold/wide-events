# Collectors

Collectors add fields to an event without the observed code calling them. Each recorder has its own set:
`log_event`, `record_function_call` and `record_result`. Which ones run, and in which order, is set in
[Settings](settings.md#choosing-collectors).

## The built-in collectors

### For `log_event`

All six run by default (`DEFAULT_COLLECTORS`).

| Collector | Writes |
|---|---|
| `ExceptionCollector` | `exception: {result_name, exception, traceback}` when the function raises |
| `TimingCollector` | `duration_ms`, from the start of the call to its end, rounded to 0.01 |
| `TimestampCollector` | `started_at` and `finished_at`, as UTC datetimes |
| `OutcomeCollector` | `outcome: "success"` or `"failed"` |
| `IdentityCollector` | `event_id` (32 hex chars), `function` (the qualified name) and `module` |
| `ResultCollector` | a returned result as `result: {...}`, any other non-None value only as `result_type` |

`ResultCollector` records only the type of a plain return value: the value itself can be huge, not
serializable, or sensitive.

### For `record_function_call`

All four run by default (`DEFAULT_FUNC_CALL_COLLECTORS`).

| Collector | Writes |
|---|---|
| `EnvironmentCollector` | `environment: {host, python, pid}` |
| `ArgumentsCollector` | `args: {param: value}` with defaults, secrets as `"[REDACTED]"`, objects as their type name |
| `ResourceCollector` | `resources: {cpu_ms, max_rss, thread}`; `max_rss` is the process peak (KB on Linux, bytes on macOS) |
| `ExecResultCollector` | an `ExecResult` per call, only inside `ResultRecorder.with_exec()` (see [Results](results.md)) |

`ArgumentsCollector` redacts a parameter when one of its words, singular or plural, is a sensitive one: `password`,
`passwd`, `secret`, `token`, `key`, `auth`, `authorization` or `credential`. So `api_key`, `apiKey` and
`auth_tokens` are redacted, `monkey`, `keyboard` and `author` are not.

### For `record_result`

None ship yet. Fields that a result collector writes land in `meta` of the built result.

## Writing your own

A collector is a [trigger](triggers.md) in its recorder's namespace. Subclass the recorder's base, mark the phases
you need with the namespace, and name the arguments you want with `@require_args`:

```python
from wide_events import DEFAULT_COLLECTORS, Settings
from wide_events.collectors import LoggingCollector
from wide_events.settings import log_event_trigger
from wide_events.triggers import require_args


class ArgCountCollector(LoggingCollector):

    @log_event_trigger
    @require_args("args", "kwargs")
    @classmethod
    def on_create(cls, args, kwargs):
        cls.set(arg_count=len(args) + len(kwargs))


Settings(collectors=(*DEFAULT_COLLECTORS, "ArgCountCollector")).apply()
```

Every event of `log_event` now has `arg_count`.

| Recorder | Base class | Namespace |
|---|---|---|
| `log_event` | `LoggingCollector` | `log_event_trigger` |
| `record_function_call` | `FuncCallCollector` | `func_call_trigger` |
| `record_result` | `RecordResultCollector` | `result_trigger` |

### The phases and their arguments

| Phase | When | Arguments |
|---|---|---|
| `on_create` | before the function runs | `name`, `func`, `args`, `kwargs` |
| `on_finish` | after it returns | the same, plus `result` |
| `on_exception` | when it raises, before the exception goes on | the same, plus `exception` |

A collector takes only the arguments it names with `@require_args`; one without it takes none. `name` is the
function's `__name__`, `args` and `kwargs` are the call's arguments as given.

`cls.set(...)` merges fields into the current event of the recorder, with the same rules as
[`ContextDict`](context/context-dict.md).

### Collectors that need state

The collectors above are classmethods without state. A collector that keeps something for one call, like the
start time of a timer, is created by a `TriggerFactory` for each call:

```python
import time

from wide_events.triggers import TriggerFactory


class SlowCallCollector(LoggingCollector):

    def __init__(self):
        self.start = None

    def on_create(self):
        self.start = time.perf_counter()

    def on_finish(self):
        if time.perf_counter() - self.start > 1:
            self.set(slow=True)


class SlowCallCollectorFactory(TriggerFactory):

    sub_triggers = ("on_create", "on_finish")
    resulting_class = SlowCallCollector
    register = log_event_trigger

    def create(self):
        return SlowCallCollector()
```

In `Settings` the collector is named by its class, `"SlowCallCollector"`, not by the factory. Each call, nested ones
included, gets its own instance.

### Rules

- **Import before the first event.** A recorder's namespace locks when its first event starts. A collector class
  defined after that is ignored, with a `TriggerWarning`. Import your collectors at startup, before `apply()`.
- **Class names are unique** per recorder: they are the names `Settings` refers to.
- **A failing collector never breaks the call.** Its exception is appended to the event as
  `trigger_errors: [{result_name, name, status, exception, traceback}]`, and the other collectors still run.

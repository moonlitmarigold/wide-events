# Triggers

Triggers are functions that run when your code starts them by name, for example "on_start" or "on_error". The
collectors run on them, but they work on their own too: reset a work directory when a job fails, inject a version
number at the start, send an alert on a certain exception.

## A first trigger

Triggers live in a **namespace**. Create one, mark the trigger functions with it, then start them by name inside an
activation:

```python
from wide_events import BaseTrigger, TriggerRegister, activate_trigger, require_args

jobs = TriggerRegister.new_namespace("jobs")


class VersionTrigger(BaseTrigger):

    @jobs
    @require_args("event")
    @classmethod
    def on_start(cls, event):
        event["version"] = "0.1.0"


event = {}
with activate_trigger(jobs):
    TriggerRegister.start_trigger(jobs, "on_start", event=event)

event   # {'version': '0.1.0'}
```

- The **trigger name** is the function's name, here `on_start`. Every class with an `on_start` marked with `jobs`
  runs when `on_start` starts.
- A static trigger is a `staticmethod` or `classmethod`. A trigger that needs an instance comes from a factory (see
  below).
- `start_trigger` returns a `MultiCheckResult`: one entry per trigger, `success` or `failed`.

## Arguments

`start_trigger` takes keyword arguments. Each trigger receives the ones it names with `@require_args`:

- on the trigger itself, or
- on its class, as the default for all its triggers:

```python
@require_args("event")
class AuditTrigger(BaseTrigger):

    @jobs
    @staticmethod
    def on_start(event):
        event["audited"] = True

    @jobs
    @require_args("exception")
    @staticmethod
    def on_error(exception):
        ...
```

A trigger without `@require_args` takes no arguments. A missing argument fails the trigger without calling it. The
names are checked against the function's signature when the decorator runs, so a typo fails at import.

## Conditions

A trigger runs only when its condition is true. The condition is `condition_<trigger name>` on the class, or else
`condition`, the fallback for every trigger of the class. It takes its own `@require_args`, else the arguments of
the trigger it guards:

```python
class AuditTrigger(BaseTrigger):

    @jobs
    @require_args("event")
    @staticmethod
    def on_start(event):
        event["audited"] = True

    @staticmethod
    def condition_on_start(event):
        return "version" in event
```

A false condition counts as `failed` in the result.

### Exception triggers

`ExceptionTrigger` is a trigger class whose condition matches an exception type. Combined with
`activate_trigger(on_exception=...)`, it runs when the block raises:

```python
from wide_events import ExceptionTrigger


class DiskFullAlert(ExceptionTrigger):

    exception = OSError

    @jobs
    @staticmethod
    def on_error(exception):
        send_alert(f"disk problem: {exception}")


@activate_trigger(jobs, on_exception="on_error")
def nightly_job():
    ...
```

When `nightly_job` raises, `on_error` starts with `exception=` the raised exception, and only the triggers whose
`exception` matches it run. The exception is raised again afterwards; pass `exception_raise=False` to swallow it.

## Order

Within a trigger name, triggers run in the order they were registered (their classes defined). Mark a trigger with
`@jobs(try_first=True)` or `@jobs(try_last=True)` to move it to the front or the back.

A namespace can also be given an explicit **order**: a list of trigger class names that run, in that order.
Classes not listed don't run:

```python
jobs = TriggerRegister.new_namespace("jobs", order=("VersionTrigger", "AuditTrigger"))
```

`order` can also be a callable returning the list, read on each start. The collectors use this to read
`Settings.collectors`. `try_first` and `try_last` still hold inside the order.

## Triggers with state: factories

A trigger that needs state for one run comes from a `TriggerFactory`. Its class has plain methods, and the factory
names them and creates the instance:

```python
from wide_events import TriggerFactory


class WorkdirCleaner(ExceptionTrigger):

    def __init__(self, path):
        self.path = path

    def on_error(self, exception):
        for file in self.path.iterdir():
            file.unlink()


class WorkdirCleanerFactory(TriggerFactory):

    sub_triggers = ("on_error",)
    resulting_class = WorkdirCleaner
    register = jobs

    def create(self):
        return WorkdirCleaner(Path("work"))
```

The instance is created on the first start that needs it, and lives for one activation: the next activation, or a
nested one, gets its own.

## Activations

`activate_trigger(namespace)` works as a `with` block and as a decorator. Triggers of a namespace can only start
inside one of its activations; outside, `start_trigger` raises `TriggerNotActive`.

Activations nest. An inner one, even of the same namespace, gets its own factory instances and its own
`on_exception`; the outer namespaces stay active inside it.

## Namespace options

`TriggerRegister.new_namespace(name, ...)` takes these options, set once when the namespace is created:

| Option | Default | What it does |
|---|---|---|
| `order` | `None` (all) | the trigger class names that run, in this order, or a callable returning them |
| `trigger_names` | `()` (any) | the trigger names the namespace accepts, so a typo fails when the class is defined |
| `record_checks` | `True` | write each start's result to the running `record_result` while checks are recorded |

`TriggerRegister.new_uuid_namespace(...)` creates a namespace with a random name, with the same options.

## Rules and errors

- **Define triggers before the first start.** A namespace locks on its first `start_trigger`. A trigger defined
  later is ignored, with a `TriggerWarning`.
- **Class names are unique** in a namespace. They are the trigger's id; two classes with the same name raise
  `DuplicateTriggerClass`.
- **A failing trigger never stops the others.** Its exception is appended as `trigger_errors` to the class's
  `error_context` (the `log_event` event by default), and the trigger counts as failed.
- An unknown trigger name raises `UnknownTriggerError`, with the known ones listed. An unknown name in an order
  raises `UnknownTriggerClassError`.

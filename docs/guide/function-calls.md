# Function calls

`log_event` records what a unit of work did. `record_function_call` records **how a single function was called**:
its arguments, the environment it ran in and the resources it used. It has its own contexts, collectors and logger,
so its fields never mix with a `log_event` around it.

There are three ways to use it.

## On its own logger

```python
from wide_events.recorder import record_function_call

@record_function_call
def send_mail(to, api_key):
    ...

send_mail("ann@example.com", "s3cr3t")
```

logs one event on the `wide_events.func_call` logger, which `DEFAULT_LOGGING` writes to the same file as the events:

```json
{
    "environment": {"host": "build-01", "python": "3.13.5", "pid": 27173},
    "args": {"to": "ann@example.com", "api_key": "[REDACTED]"},
    "resources": {"cpu_ms": 0.02, "max_rss": 45668, "thread": "MainThread"}
}
```

A `record_function_call` function called inside another one merges into the outer call under its name, as nested
`log_event` calls do.

## Inside the surrounding event

`record_function_call_in_event` puts the call into the `log_event` that is running, as an entry of
`function_calls`. Without a running event it logs on its own logger like `record_function_call`:

```python
from wide_events import log_event
from wide_events.recorder import record_function_call_in_event

@record_function_call_in_event
def send_mail(to, api_key):
    ...

@log_event
def signup(user):
    send_mail(user, "s3cr3t")
```

```json
{
    "event_id": "3e6bf93b9b844e4fb3a3301610131820",
    "function": "signup",
    "function_calls": [
        {
            "function": "send_mail",
            "environment": {"host": "build-01", "python": "3.13.5", "pid": 27173},
            "args": {"to": "ann", "api_key": "[REDACTED]"},
            "resources": {"cpu_ms": 0.01, "max_rss": 45668, "thread": "MainThread"}
        }
    ],
    "outcome": "success"
}
```

`function_calls` is a list, so a function called twice in one event shows up twice.

## Both in one

`log_event_with_call` is `log_event` and `record_function_call_in_event` on the same function: one line holds the
event and the call's own arguments, environment and resources.

```python
from wide_events.recorder import log_event_with_call

@log_event_with_call
def checkout(user, token):
    ...
```

## What gets recorded

The fields come from the function-call collectors, set in `Settings.func_call_collectors`. See
[Collectors](collectors.md#for-record_function_call) for what each one writes and which argument names are
redacted.

!!! warning "Nested calls of the same function"
    Nested `record_function_call` calls merge as `{name: fields}`. A function called twice inside one outer call
    keeps only its last call there. `record_function_call_in_event` does not have this problem, as it appends to a
    list.

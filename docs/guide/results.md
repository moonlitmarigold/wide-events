# Results and checks

!!! warning "Experimental"
    Result recording is new in 0.1.0 and its API may still change.

Logs say what happened. Results say **how it went**: how many steps, calls and checks succeeded, failed or were
skipped. `record_result` collects them while a function runs and returns them as one result, ready for the event
or for a summary at the end of a run.

## Checks

A check is a function that returns something truthy when everything is fine. `InlineCheck` wraps one with the
names of the arguments it takes, and `Checks` runs a group:

```python
from wide_events import Checks, InlineCheck

def disk_mounted(path):
    return path == "/mnt/data"

def is_tmp(path):
    return path.startswith("/tmp")

checks = Checks((InlineCheck(["path"], disk_mounted), InlineCheck(["path"], is_tmp)))
result = checks(path="/mnt/data")

result.num, result.success, result.failed   # (2, 1, 1)
result.ok                                   # False: one check failed
result.dump()                               # JSON data, with one entry per check
```

A check fails when it returns something falsy, raises, or misses one of its arguments. It never raises itself: a
raising check becomes a failed result with the exception and traceback. Pass `on_error=` to run a callable only
when the check raises.

## Recording results

`record_result` decorates a function like `log_event` does. While it runs, `ResultRecorder` switches on what gets
recorded:

| Block | Records |
|---|---|
| `ResultRecorder.with_exec()` | every `record_function_call` in the block, as an `ExecResult` |
| `ResultRecorder.with_record_checks()` | every check run in the block |
| `ResultRecorder.new_step("name")` | what the block records, as the step `name` |

```python
from wide_events.recorder import ResultRecorder, record_function_call, record_result

@record_function_call
def build(): ...

@record_function_call
def deploy():
    raise RuntimeError("no target")

@record_result
def release():
    with ResultRecorder.new_step("build"), ResultRecorder.with_exec():
        build()
    with ResultRecorder.new_step("verify"), ResultRecorder.with_record_checks():
        checks(path="/mnt/data")
    with ResultRecorder.with_exec():
        try:
            deploy()
        except RuntimeError:
            pass
    return "v1"

value, result = release()
```

`release()` returns its own value and the result. The result counts everything, its steps included:

```python
value                                        # 'v1'
result.num, result.success, result.failed    # (4, 2, 2)
result.steps["verify"].failed                # 1
result.exec_result[0].name                   # 'deploy'
```

`result.dump()` gives the same as JSON data: the counts, then `checks`, `exec_result`, `sub_result`, `steps` and
`meta`. Fields that [result collectors](collectors.md#for-record_result) write land in `meta`.

## Nested results

A `record_result` function called inside another one adds its result to the outer one as a `sub_result`, whose
counts are part of the outer counts.

!!! warning "The return value differs when nested"
    Only the outermost call returns `(value, result)`. A nested call returns just its value, as its result went to
    the outer one.

!!! warning "Only inside `record_result`"
    `with_exec()` and `with_record_checks()` raise `ContextNotInitError` outside a `record_result` function.

# ContextDict

[`ContextDict`][wide_events.context.dict.ContextDict] holds the wide event: a nested dict that code adds
fields to while it runs. `init()` opens a fresh `{}` for each context.

```python
from wide_events.context import ContextDict

class Event(ContextDict):
    pass

ctx = Event.init()
Event.set(user={"id": 1}, status=None)
Event.get()     # {'user': {'id': 1}}: None values are skipped
ctx.drop()
```

## Three ways to write

| Method | Takes | Without an open context |
|---|---|---|
| `set(**fields)` | keyword fields | raises `ContextNotInitError` |
| `update(payload, drop_none=True, append_lists=False)` | a dict | fails with `TypeError` or `AttributeError` |
| `merge(ctx, payload, drop_none=True, append_lists=False)` | any dict `ctx` and a payload | does not use the context at all |

`set` is what your code normally calls. `update` is for field names that aren't valid Python keywords,
or when you need the options. `merge` is the rule behind both, and it works on any dict.

!!! tip "Why `update` takes a dict"
    `payload` is positional on purpose. As `**kwargs`, a field named `ctx` would raise `TypeError`, and a
    field named `drop_none` would silently change the option instead of being written.

## The merge rules

`merge` changes `ctx` in place and returns it. For each key in `payload`:

1. **A dict merges key by key** into the dict already there, and creates it if needed. Nested dicts never
   replace each other:

    ```python
    Event.set(user={"id": 1})
    Event.update({"user": {"name": "a"}})
    Event.get()     # {'user': {'id': 1, 'name': 'a'}}
    ```

2. **`None` is skipped** unless `drop_none=False`, so an optional field never overwrites a known value with
   nothing:

    ```python
    Event.update({"user": None})                  # user stays {'id': 1, 'name': 'a'}
    Event.update({"status": None}, drop_none=False)
    Event.get()["status"]                         # None
    ```

3. **Any other value overwrites.**

4. **Lists overwrite too**, unless `append_lists=True`. Then a list landing on a list extends it:

    ```python
    Event.update({"tags": ["x"]})
    Event.update({"tags": ["y"]}, append_lists=True)
    Event.get()["tags"]     # ['x', 'y']
    ```

    With `append_lists=True`, a list landing on a scalar still overwrites it, so no value is lost
    without notice. A list landing on nothing is written as a copy, so later appends don't change the
    caller's list.

## How events use it

The event layer builds on `ContextDict`. `LogContext`, `FuncCallContext` and `ResultContext` in
`wide_events.event.contexts` are subclasses, one per recorder, and the event blocks write into them. When
a nested `log_event` call finishes, the recorder merges its whole dict into the outer `LogContext` under
the function's name. That is rule 1 at work.

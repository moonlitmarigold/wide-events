# Your own contexts

## One ContextVar per subclass

`BaseContext.__init_subclass__` gives every subclass its own `ContextVar`, named after the class plus a
random hex suffix. Two subclasses of the same base never share a value:

```python
from wide_events.context import ContextDict

class Event(ContextDict):
    pass

Event._contex_var is ContextDict._contex_var     # False
Event._contex_var.name                           # 'Event-670c9b36c03b49029b0157e1e35fbbfe'
```

To share a var on purpose, set `_contex_var` in the class body. A subclass whose body sets it keeps that
var instead of getting a new one.

## `new()`: a subclass in one line

[`BaseContext.new`][wide_events.context.base.BaseContext.new] builds the same subclass without a `class`
statement. That is handy for a context that is only a name:

```python
Flag = ContextDict.new("Flag")      # <class 'wide_events.context.dict.Flag'>
```

`new(name, default=...)` passes `default` on, as below.

## Defaults

Two class attributes decide what a context holds:

- **`context_default`** is a *factory* that `init()` calls for each opened context. `ContextDict` uses
  `dict` and `ContextList` uses `list`, so every opened context gets its own object.
- **The `ContextVar`'s default** is what `get()` returns when no context is open.

The `default=` class keyword sets `context_default` to return that value, unless the class body defines
its own `context_default`:

```python
from wide_events.context import SingleValueContext

class BoolValue(SingleValueContext, default=False):
    pass

BoolValue.context_default()     # False
```

!!! warning "`default=` is the same object every time"
    `context_default` returns the very object you passed, so a mutable default is shared by every opened
    context:

    ```python
    class Shared(ContextDict, default={}):
        pass

    a = Shared.init(); Shared.set(x=1); a.drop()
    Shared.init()
    Shared.get()    # {'x': 1}: the last context's field is still there
    ```

    For a fresh object per context, define `context_default` as a factory in the class body instead,
    e.g. `context_default = dict`.

!!! bug "Known gap: `get()` ignores `default=` outside a context"
    `default=` is meant to be the `ContextVar`'s default too, so `BoolValue.get()` should return `False`
    with no context open. It returns `None` for now: `ReturnContextVars.with_uuid4` doesn't pass the
    default on yet (see the TODO in `context/base.py`). `tests/test_context.py::test_subclass_default`
    covers it.

## Writing `set()` for a new kind of context

`set` is abstract on `BaseContext`. A new kind of context (not just a subclass of `ContextDict` and
friends) implements it, and calls `super().set()` first. That call is what raises
`ContextNotInitError` when no context is open:

```python
from dataclasses import dataclass
from wide_events.context import BaseContext

@dataclass
class Counter(BaseContext, default=0):

    @classmethod
    def set(cls, step: int = 1):
        super().set()
        cls._contex_var.set(cls.get() + step)
```

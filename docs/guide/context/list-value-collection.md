# Lists, values and collections

## ContextList

[`ContextList`][wide_events.context.list.ContextList] holds a list. `init()` opens a fresh `[]`.
`set()` takes one argument: a list extends the current list, and anything else is appended as one item.

```python
from wide_events.context import ContextList

class Steps(ContextList):
    pass

ctx = Steps.init()
Steps.set(["a", "b"])
Steps.set("c")
ctx.drop()      # ['a', 'b', 'c']
```

The package exports it for your own code. Its own contexts are `ContextDict`s, such as `LogContext`.

## SingleValueContext

[`SingleValueContext`][wide_events.context.value.SingleValueContext] holds one value of any type, and
`set(value)` replaces it. It has no `context_default` of its own, so give it one with the `default=`
keyword. That is the value `init()` opens with:

```python
from wide_events.context import SingleValueContext

class Current(SingleValueContext, default="none-yet"):
    pass

ctx = Current.init()
Current.get()       # 'none-yet'
Current.set("x")
ctx.drop()          # 'x'
Current.get()       # None
```

!!! warning "Without `default=`, `init()` fails"
    A subclass with no `default=` and no `context_default` in its body raises `AttributeError` on
    `init()`.

`set()` on a `SingleValueContext` calls `ContextVar.set` again, but the token `init()` took is still the
one that `drop()` resets. So `drop()` restores the value from before `init()`, however often you called
`set()` in between.

## ContextCollection

[`ContextCollection`][wide_events.context.collection.ContextCollection] opens and drops several contexts
as one. `drop()` returns their values in a dict keyed by class name:

```python
from wide_events.context import ContextCollection

coll = ContextCollection([Event, Steps]).init()
Event.set(a=1)
Steps.set("s1")
coll.drop()     # {'Event': {'a': 1}, 'Steps': ['s1']}
```

This is what `record_event` in `wide_events.recorder` does for every decorated call. It opens a
collection such as `[ResultContext, record_exec_active]`, runs the function and the collector triggers, drops the
collection, and passes the entry of its main context to the handler that logs or merges it.

A collection is not reusable across overlapping calls. `drop()` closes the contexts of the last `init()`
only, so build a new `ContextCollection` for each unit of work, as the recorder does.

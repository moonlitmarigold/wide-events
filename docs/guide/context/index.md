# Contexts

A **context** is a value that code can write to from anywhere while a unit of work runs, without passing
it around. `log_event` opens one when the decorated function starts, collectors and your own code add
fields to it, and `log_event` closes it when the function returns and logs what it holds.

Each context class keeps its value in its own
[`ContextVar`](https://docs.python.org/3/library/contextvars.html), so two calls that run at the same time
in different threads never see each other's value.

## The classes

| Class | Holds | `set(...)` does |
|---|---|---|
| [`ContextDict`](context-dict.md) | a nested dict, the wide event itself | merges keyword fields into the dict |
| [`ContextList`](list-value-collection.md#contextlist) | a list | extends the list, or appends one item |
| [`SingleValueContext`](list-value-collection.md#singlevaluecontext) | any single value | replaces the value |
| [`ContextCollection`](list-value-collection.md#contextcollection) | several contexts | opens and closes them together |

All of them except `ContextCollection` inherit from
[`BaseContext`][wide_events.context.base.BaseContext]. You never use the classes above directly: you
subclass them, and each subclass gets its own `ContextVar` (see [Your own contexts](custom-contexts.md)).

## Lifecycle: `init`, `set`, `drop`

```python
from wide_events.context import ContextDict

class Event(ContextDict):
    pass

Event.get()            # None: no context is open
Event.is_init()        # False

ctx = Event.init()     # open a fresh {} and keep the handle to close it
Event.set(user={"id": 1})
Event.get()            # {'user': {'id': 1}}

ctx.drop()             # close it; returns {'user': {'id': 1}}
Event.get()            # None again
```

- **`init()`** is a classmethod. It puts a fresh value into the `ContextVar` and returns an instance that
  holds the `Token` needed to undo exactly that.
- **`set(...)`** writes to the current value. It raises
  [`ContextNotInitError`][wide_events.context.base.ContextNotInitError] when no context of that class is
  open, so a write never disappears unnoticed.
- **`drop()`** is called on the instance from `init()`. It returns the value and restores the value that
  was current before `init()`.

## Nesting

Because `drop()` restores the previous value, contexts nest like a stack. An inner `init()` hides the
outer value until the inner one drops:

```python
outer = Event.init()
Event.set(user={"id": 1})

inner = Event.init()
Event.set(step="inner")
inner.drop()           # {'step': 'inner'}

Event.get()            # {'user': {'id': 1}}: the outer value is back, untouched
outer.drop()
```

This is how nested `log_event` calls work. The recorder notes which contexts were not open yet before it
calls `init()`. If the context was already open, the call is nested, and its fields are merged into the
outer event under the function's name instead of being logged.

!!! warning "Always drop what you opened"
    Drop in reverse order of `init()`, best in a `finally`. `drop()` resets the `ContextVar` to the token
    from its own `init()`, so dropping an outer context first throws away the inner one too.

## Threads and asyncio

A `ContextVar` belongs to the current *execution context*, and Python copies that in two different ways:

- **A new thread** starts with an empty context. It does not see a value opened in the thread that
  started it: `Event.get()` returns `None` there, and `Event.set(...)` raises `ContextNotInitError`.
- **An asyncio task** starts with a *copy* of the context it was created in. The copy points to the same
  dict, so a task writes into the event of the code that created it:

```python
import asyncio

async def child():
    Event.set(child=True)

async def main():
    await asyncio.create_task(child())
    return Event.get()

ctx = Event.init()
Event.set(main=True)
asyncio.run(main())    # {'main': True, 'child': True}
ctx.drop()
```

To keep a task's fields separate, open a new context inside the task with `init()`, as `log_event`
does for each call.

## Where to go next

- [ContextDict](context-dict.md): the merge rules for the wide event
- [Lists, values and collections](list-value-collection.md): the other context types
- [Your own contexts](custom-contexts.md): subclasses, `new()` and defaults
- API reference: [`wide_events.context`](../../reference/context/index.md)

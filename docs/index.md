# wide-events

**Wide events (canonical log lines) for any Python program.**

Instead of a dozen scattered log lines, `wide-events` collects everything that happens during a unit of
work and logs it **once**, as one structured JSON line, when the work finishes.

```python
from wide_events import Settings, log_event

Settings().apply()

@log_event
def import_orders(path):
    ...
```

Each call of `import_orders` writes one event to `logs/wide_events.log`, with its timing, outcome and
result type collected for you.

<div class="grid cards" markdown>

- [**Getting started**](guide/getting-started.md): your first event in two minutes
- [**Settings**](guide/settings.md): collectors, logging config and debug output
- [**Collectors**](guide/collectors.md): the fields you get for free, and your own
- [**Function calls**](guide/function-calls.md): arguments, environment and resources of single calls
- [**Results and checks**](guide/results.md): count what succeeded and failed (experimental)
- [**Triggers**](guide/triggers.md): run code by name or on an exception
- [**API reference**](reference/index.md): generated from the docstrings
- [**Design**](DESIGN.md): where the idea comes from and how it works

</div>

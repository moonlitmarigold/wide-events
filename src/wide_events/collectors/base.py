from typing import ClassVar

from ..context import ContextDict
from ..event import FuncCallContext, LogContext, ResultContext
from ..triggers import BaseTrigger


class BaseCollector(BaseTrigger, abstract=True):
    """Base for collectors: triggers of a recorder's namespace that add fields to its current event, without the
    observed code calling them. A failing collector lands in `trigger_errors` of that same event."""

    context: ClassVar[type[ContextDict]]

    @classmethod
    def set(cls, **kwargs):
        """Merge `kwargs` into the current event of `context`."""
        cls.context.update(kwargs)


class LoggingCollector(BaseCollector, abstract=True):
    """A collector for `log_event`, registered with `@log_event_trigger`."""

    context = LogContext
    error_context = LogContext


class FuncCallCollector(BaseCollector, abstract=True):
    """A collector for `record_function_call`, registered with `@func_call_trigger`."""

    context = FuncCallContext
    error_context = FuncCallContext


class RecordResultCollector(BaseCollector, abstract=True):
    """A collector for `record_result`, registered with `@result_trigger`. Its fields land in `meta` of the built
    result, e.g. `set(duration_ms=3.2)` -> `meta: {duration_ms: 3.2}`."""

    context = ResultContext
    error_context = ResultContext

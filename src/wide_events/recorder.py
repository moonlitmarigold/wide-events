from functools import wraps
import logging
from typing import Callable, Any
from dataclasses import dataclass, asdict
from pluggy import PluginManager

from .context import BaseContext, ContextCollection, ContextDict
from .event import CollectorState, ContextNames, FuncCallContext, FuncCallState, LogContext, ResultState, ResultContext
from .event import record_exec_active, record_checks_active
from .settings import LoggerNames, Settings
from .results import BaseMultiResult
from .event import Result
from .collectors.hooks import LoggingHooks

from types import TracebackType
from .debug import debug


@dataclass(frozen=True)
class BaseHandler:
    """What `record_event` does with a call's dropped context; the base does nothing and returns None."""

    def handle(self, context_name, _not_init, name, context_result, event_context):
        """Handle `context_result`, the call's entry for `context_name`; a non-None return is passed back to the caller
        next to the function's own result.

        Args:
            _not_init: Names of the contexts that were not open before the call; `context_name` in it means the call
                was not nested.
            name: The decorated function's name.
            event_context: The context class of `context_name`.
        """
        ...

@dataclass(frozen=True)
class LoggingHandler(BaseHandler):
    """Logs a top-level call's fields on `logger`, or merges a nested call's fields into the outer context."""

    logger:Any

    def handle(self, context_name, _not_init, name, context_result, event_context):
        """Log `context_result` at INFO with `name` as the message when the call is top-level, else merge it into
        `event_context` under `name`; return None."""
        if context_name in _not_init:
            # the fields travel as `record.event`, which the `json` formatter of DEFAULT_LOGGING puts into the line
            self.logger.info(name, extra={"event": context_result})
        else:
            event_context.update({name: context_result})
        return None

@dataclass(frozen=True)
class EventInjectingHandler(LoggingHandler):
    """A `LoggingHandler` that appends a top-level call to the open `target` event instead of logging it on its own;
    without an open `target` it logs as usual.

    Input: `@log_event def job(): charge("ann")` with `charge` recorded through this handler ->
    `job` event: `{..., function_calls: [{function: "charge", args: {...}, environment: {...}, resources: {...}}]}`
    """

    target: type[ContextDict] = LogContext
    key: str = "function_calls"

    def handle(self, context_name, _not_init, name, context_result, event_context):
        if context_name in _not_init and self.target.is_init():
            # a list, not `{name: fields}`: merging under the name would overwrite a function called twice per event
            self.target.update({self.key: [{"function": name, **context_result}]}, append_lists=True)
            return None
        return super().handle(context_name, _not_init, name, context_result, event_context)

@dataclass(frozen=True)
class ResultHandler(BaseHandler):
    """Turns a call's `ResultContext` into a `cls.count(...)` result and returns it, or adds it to the outer one."""

    cls:BaseMultiResult

    def handle(self, context_name, _not_init, name, context_result, event_context):
        """Build `cls.count(**context_result)`; return it for a top-level call, else write it to the outer
        `ResultContext` as `sub_result` and return None."""
        res = self.cls.count(**context_result)
        if context_name in _not_init:
            # the fields travel as `record.event`, which the `json` formatter of DEFAULT_LOGGING puts into the line
            debug(context_result)
            return res
        else:
            Result.set(sub_result=res)
            return None


def record_event(_list_ctx:list[BaseContext], _pm:Callable, context_name:str, result_handler:BaseHandler):
    """A `log_event`-style decorator that opens `_list_ctx` per call, runs the hooks of the plugin manager `_pm()`
    returns, and emits the drop's `context_name` entry on `logger` (or merges it into the outer context of that
    name).

    Input: `record_event([LogContext, CollectorState], lambda: Settings.active().plugin_manager,
    ContextNames.log_context, logger)` -> `log_event`.
    """
    contexts = {c.__name__: c for c in _list_ctx}
    if context_name not in contexts:
        raise ValueError(f"context_name {context_name!r} is none of the contexts {list(contexts)}.")
    event_context = contexts[context_name]

    def log_event(func):
        """Run `func` in fresh contexts; afterwards merge its fields into the outer event context under the
        function's name, or, without an outer one, emit them as one record on `logger`."""
        name = func.__name__

        @wraps(func)
        def wrapper(*args, **kwargs):
            _not_init = [c.__name__ for c in _list_ctx if not c.is_init()]
            pm = _pm()

            ctx = ContextCollection(_list_ctx).init()

            pm.hook.on_create(name=name, func=func, args=args, kwargs=kwargs)
            try:
                result = func(*args, **kwargs)
                pm.hook.on_finish(name=name, func=func, args=args, kwargs=kwargs, result=result)
            except Exception as e:
                pm.hook.on_exception(name=name, func=func, args=args, kwargs=kwargs, exception=e)
                raise
            finally:
                context_result = ctx.drop().get(context_name)
                # in `finally`, so a raising call is still handled: its event is the one carrying the exception
                _handler = result_handler.handle(context_name, _not_init, name, context_result, event_context)
            return result if not _handler else (result, _handler)

        return wrapper
    return log_event

@dataclass(frozen=True)
class MaskRecordEvent:

    _list_ctx: list[BaseContext]
    _pm: Callable
    context_name: str
    result_handler: type[BaseHandler]
    result_handler_args: tuple

    def __call__(self, **kwargs):
        args = {**{**asdict(self), **kwargs}}
        args["result_handler"] = args["result_handler"](*args["result_handler_args"])
        del args["result_handler_args"]
        return record_event(**args)

    def with_logger_name(self, logger_name:str):
        return self.__call__(result_handler_args=(logging.getLogger(logger_name)))


# TODO: Custom LoggerName with wrapper
# a lambda, so each call reads the settings active then, not the ones at import
LogEventClass = MaskRecordEvent([LogContext, CollectorState], lambda: Settings.active().plugin_manager,
                         ContextNames.log_context, LoggingHandler, (logging.getLogger(LoggerNames.EVENT_LOGGER),))
log_event = LogEventClass()

# its own contexts, so a function call records apart from any `log_event` around it
FuncCallEventClass = MaskRecordEvent([FuncCallContext, FuncCallState],
                                    lambda: Settings.active().func_call_plugin_manager,
                                    ContextNames.func_call_context, LoggingHandler, (logging.getLogger(LoggerNames.FUNC_CALL_LOGGER),))
record_function_call = FuncCallEventClass()

# `record_function_call` whose calls inside a `log_event` land in that event's `function_calls`
LogEventFuncCallEventClass = MaskRecordEvent([FuncCallContext, FuncCallState],
                                             lambda: Settings.active().func_call_plugin_manager,
                                             ContextNames.func_call_context,
                                             EventInjectingHandler, (logging.getLogger(LoggerNames.FUNC_CALL_LOGGER),))
record_function_call_in_event = LogEventFuncCallEventClass()

def log_event_with_call(func):
    """`log_event` and `record_function_call` in one: the call's own fields (args, environment, resources) land in
    its wide event under `function_calls`, so one line holds both."""
    # log_event outermost: its LogContext must still be open when the function call drops and injects
    return log_event(record_function_call_in_event(func))


@dataclass
class ResultRecorder:
    """Context managers that switch exec or check recording on for a `with` block and off at its end."""

    exec_active:bool = False
    checks_active:bool = False

    @classmethod
    def with_exec(cls):
        """Set `record_exec_active` to True and return a recorder whose exit sets it back to False."""
        record_exec_active.set(True)
        return cls(exec_active=True)

    @classmethod
    def with_record_checks(cls):
        """Set `record_checks_active` to True and return a recorder whose exit sets it back to False."""
        record_checks_active.set(True)
        return cls(checks_active=True)

    @classmethod
    def record_result(cls):
        """Not implemented; does nothing yet."""
        ...

    def __enter__(self):
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: TracebackType | None):
        if self.exec_active:
            record_exec_active.set(False)
        if self.checks_active:
            record_checks_active.set(False)

def stale_plugin_manager():
    """A `PluginManager` with the `LoggingHooks` specs and no collectors, so `record_result` runs no hooks."""
    pm = PluginManager("wide_events")
    pm.add_hookspecs(LoggingHooks)
    return pm

# TODO: Add wrapper for exec
record_result = record_event(
    [ResultContext, ResultState, record_exec_active, record_checks_active],
    stale_plugin_manager, ContextNames.result_context, ResultHandler(BaseMultiResult)
)

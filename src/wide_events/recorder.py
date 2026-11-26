from contextlib import contextmanager
from functools import wraps
import logging
from typing import Any
from dataclasses import dataclass, replace

from .context import BaseContext, ContextCollection, ContextDict, SingleValueContext
from .event import ContextNames, FuncCallContext, LogContext, ResultContext
from .event import record_exec_active, record_checks_active, record_current_active_step
from .settings import LoggerNames, func_call_trigger, log_event_trigger, result_trigger
from .results import BaseMultiResult, MultiResult
from .event import Result
from .triggers import TriggerNamespace, TriggerRegister, activate_trigger

from .debug import debug


# TODO (docstrings): `mkdocs build --strict` fails on griffe warnings for the Args of `handle` without annotations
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

    cls:type[BaseMultiResult]

    def handle(self, context_name, _not_init, name, context_result, event_context):
        """Build `cls.count(**context_result)`; return it for a top-level call, else write it to the outer
        `ResultContext` as `sub_result` and return None."""
        res = self.cls.count(**context_result)
        if context_name in _not_init:
            # the fields travel as `record.event`, which the `json` formatter of DEFAULT_LOGGING puts into the line
            debug(context_result)
            return res
        else:
            Result.set(sub_result=[res])
            return None


def record_event(_list_ctx:list[BaseContext], namespace:TriggerNamespace, context_name:str,
                 result_handler:BaseHandler):
    """A `log_event`-style decorator that opens `_list_ctx` per call, starts the `on_create`, `on_finish` or
    `on_exception` triggers of `namespace`, and hands the drop's `context_name` entry to `result_handler`.

    Input: `record_event([LogContext], log_event_trigger, ContextNames.log_context, LoggingHandler(logger))`
    -> `log_event`. Each phase gets `name, func, args, kwargs`, plus `result` or `exception`.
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
            call = {"name": name, "func": func, "args": args, "kwargs": kwargs}

            ctx = ContextCollection(_list_ctx).init()
            try:
                # an activation per call, so a nested call's factory collectors (its timer) are its own
                with activate_trigger(namespace):
                    TriggerRegister.start_trigger(namespace, "on_create", **call)
                    try:
                        result = func(*args, **kwargs)
                    except Exception as exc:
                        TriggerRegister.start_trigger(namespace, "on_exception", **call, exception=exc)
                        raise
                    TriggerRegister.start_trigger(namespace, "on_finish", **call, result=result)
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
    namespace: TriggerNamespace
    context_name: str
    result_handler: type[BaseHandler]
    result_handler_args: tuple

    def __call__(self, **kwargs):
        # replace, not asdict: asdict would turn the namespace, a dataclass itself, into a plain dict
        mask = replace(self, **kwargs)
        return record_event(mask._list_ctx, mask.namespace, mask.context_name,
                            mask.result_handler(*mask.result_handler_args))

    def with_logger_name(self, logger_name:str):
        return self.__call__(result_handler_args=(logging.getLogger(logger_name),))


# TODO: Custom LoggerName with wrapper
LogEventClass = MaskRecordEvent([LogContext], log_event_trigger, ContextNames.log_context, LoggingHandler,
                                (logging.getLogger(LoggerNames.EVENT_LOGGER),))
log_event = LogEventClass()

# its own contexts, so a function call records apart from any `log_event` around it
FuncCallEventClass = MaskRecordEvent([FuncCallContext], func_call_trigger, ContextNames.func_call_context,
                                     LoggingHandler, (logging.getLogger(LoggerNames.FUNC_CALL_LOGGER),))
record_function_call = FuncCallEventClass()

# `record_function_call` whose calls inside a `log_event` land in that event's `function_calls`
LogEventFuncCallEventClass = MaskRecordEvent([FuncCallContext], func_call_trigger, ContextNames.func_call_context,
                                             EventInjectingHandler, (logging.getLogger(LoggerNames.FUNC_CALL_LOGGER),))
record_function_call_in_event = LogEventFuncCallEventClass()

def log_event_with_call(func):
    """`log_event` and `record_function_call` in one: the call's own fields (args, environment, resources) land in
    its wide event under `function_calls`, so one line holds both."""
    # log_event outermost: its LogContext must still be open when the function call drops and injects
    return log_event(record_function_call_in_event(func))


@contextmanager
def switched_on(flag:type[SingleValueContext], value:Any):
    """Set `flag` to True for the `with` block and back to its previous value after it, also when the block raises;
    the previous value keeps an outer block of the same flag on when an inner one ends."""
    previous = flag.get()
    flag.set(value)
    try:
        yield
    finally:
        flag.set(previous)


class ResultRecorder:
    """Context managers that switch exec or check recording on for a `with` block."""

    @staticmethod
    def with_exec():
        """Record each `record_function_call` in the block as an `ExecResult` (see `ExecResultCollector`)."""
        return switched_on(record_exec_active, True)

    @staticmethod
    def with_record_checks():
        """Write each check run in the block to `checks` of the current `ResultContext`."""
        return switched_on(record_checks_active, True)

    @staticmethod
    def new_step(step:str):
        if not isinstance(step, str) or not step:
            # "" is the flag's "no step" value, so an empty name would record the step's results at the top level
            raise ValueError(f"new_step needs a non-empty step name (got {step!r}).")
        return switched_on(record_current_active_step, step)

record_result = record_event(
    [ResultContext, record_exec_active, record_checks_active, record_current_active_step],
    result_trigger, ContextNames.result_context, ResultHandler(MultiResult)
)

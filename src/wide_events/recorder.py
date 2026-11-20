from functools import wraps
import logging
from typing import Callable, Any
from dataclasses import dataclass
from pluggy import PluginManager

from .context import BaseContext, ContextCollection, ContextDict
from .event import CollectorState, ContextNames, FuncCallContext, FuncCallState, LogContext, ResultState, ResultContext
from .event import record_exec_active, record_checks_active
from .settings import LoggerNames, Settings
from .results import BaseMultiResult
from .event import Result
from .collectors.hooks import LoggingHooks

from types import TracebackType
from .terminal import debug


@dataclass(frozen=True)
class BaseHandler:

    def handle(self, context_name, _not_init, name, context_result, event_context):
        ...

@dataclass(frozen=True)
class LoggingHandler(BaseHandler):

    logger:Any

    def handle(self, context_name, _not_init, name, context_result, event_context):
        if context_name in _not_init:
            # the fields travel as `record.event`, which the `json` formatter of DEFAULT_LOGGING puts into the line
            self.logger.info(name, extra={"event": context_result})
        else:
            event_context.update({name: context_result})
        return None

@dataclass(frozen=True)
class ResultHandler(BaseHandler):

    cls:BaseMultiResult

    def handle(self, context_name, _not_init, name, context_result, event_context):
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
                raise e
            finally:
                _drop = ctx.drop()
                context_result = _drop.get(context_name)

            _handler = result_handler.handle(context_name, _not_init, name, context_result, event_context)
            return result if not _handler else (result, _handler)

        return wrapper
    return log_event

# a lambda, so each call reads the settings active then, not the ones at import
log_event = record_event([LogContext, CollectorState], lambda: Settings.active().plugin_manager,
                         ContextNames.log_context, LoggingHandler(logging.getLogger(LoggerNames.EVENT_LOGGER)))

# its own contexts, so a function call records apart from any `log_event` around it
record_function_call = record_event([FuncCallContext, FuncCallState],
                                    lambda: Settings.active().func_call_plugin_manager,
                                    ContextNames.func_call_context, LoggingHandler(logging.getLogger(LoggerNames.FUNC_CALL_LOGGER)))
# TODO: Combination of FuncCall and LogEvent, that appends the funccall to the Main Event

@dataclass
class ResultRecorder:

    exec_active:bool = False
    checks_active:bool = False

    @classmethod
    def with_exec(cls):
        record_exec_active.set(True)
        return cls(exec_active=True)

    @classmethod
    def with_record_checks(cls):
        record_checks_active.set(True)
        return cls(checks_active=True)

    @classmethod
    def record_result(cls):
        ...

    def __enter__(self):
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: TracebackType | None):
        if self.exec_active:
            record_exec_active.set(False)
        if self.checks_active:
            record_checks_active.set(False)

def stale_plugin_manager():
    pm = PluginManager("wide_events")
    pm.add_hookspecs(LoggingHooks)
    return pm

# TODO: Add wrapper for exec
record_result = record_event(
    [ResultContext, ResultState, record_exec_active, record_checks_active],
    stale_plugin_manager, ContextNames.result_context, ResultHandler(BaseMultiResult)
)

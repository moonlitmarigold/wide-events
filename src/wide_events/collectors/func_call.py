import inspect
import os
import platform
import re
import resource
import socket
import threading
import time
from functools import cache
from typing import ClassVar

from ..event import Result, record_exec_active
from ..results import ExecResult, Status
from ..settings import func_call_trigger
from ..triggers import TriggerFactory, require_args
from .base import FuncCallCollector


class EnvironmentCollector(FuncCallCollector):
    """Writes `environment: {host, python, pid}` on create."""

    @func_call_trigger
    @classmethod
    def on_create(cls):
        # pid is read per call: it changes in a forked worker, the rest does not
        # TODO: service, version and env, once the config library exists
        cls.set(environment={**cls.static_environment(), "pid": os.getpid()})

    @staticmethod
    @cache
    def static_environment():
        """`{host, python}`, computed on the first call and cached for the process."""
        return {"host": socket.gethostname(), "python": platform.python_version()}


class ArgumentsCollector(FuncCallCollector):
    """Writes the call's bound arguments, defaults included, as `args: {param: summarize(param, value)}`, without
    `self` and `cls`.

    Input: `f(user="ann", api_key="s3cr3t", monkey=3, obj=object())` -> `args: {user: "ann",
    api_key: "[REDACTED]", monkey: 3, obj: "object"}`.
    """

    redact: ClassVar[frozenset[str]] = frozenset(
        {"password", "passwd", "secret", "token", "key", "auth", "authorization", "credential"}
    )
    scalar_types: ClassVar[tuple[type, ...]] = (str, int, float, bool)
    skip_params: ClassVar[frozenset[str]] = frozenset({"self", "cls"})

    @func_call_trigger
    @require_args("func", "args", "kwargs")
    @classmethod
    def on_create(cls, func, args, kwargs):
        bound = inspect.signature(func).bind(*args, **kwargs)
        bound.apply_defaults()
        cls.set(args={
            param: cls.summarize(param, value)
            for param, value in bound.arguments.items()
            if param not in cls.skip_params
        })

    @classmethod
    def summarize(cls, param:str, value):
        """The value to record for `param`: `"[REDACTED]"` for a sensitive name, the value itself for a scalar,
        otherwise only its type name."""
        if cls.is_sensitive(param):
            return "[REDACTED]"
        if value is None or isinstance(value, cls.scalar_types):
            return value
        return type(value).__qualname__

    @classmethod
    def is_sensitive(cls, param:str) -> bool:
        """Whether a word of `param`, singular or plural, is in `redact`.

        Input: `api_key`, `apiKey`, `auth_tokens` -> True; `monkey`, `keyboard`, `author` -> False
        """
        # whole words, not substrings: "key" in "monkey" redacted harmless arguments
        words = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", param).lower().split("_")
        return any(word.removesuffix("s") in cls.redact for word in words)


class ResourceCollector(FuncCallCollector):
    """Writes `resources: {cpu_ms, max_rss, thread}` on finish or exception, with `cpu_ms` the thread's CPU time
    since `on_create`. Created by `ResourceCollectorFactory` once per call, so `cpu_start` is its own."""

    def __init__(self):
        self.cpu_start: float | None = None

    def on_create(self):
        # thread_time, not process_time: other threads' CPU would be counted against this call
        self.cpu_start = time.thread_time()

    def on_finish(self):
        self.save_usage()

    def on_exception(self):
        self.save_usage()

    def save_usage(self):
        """Write `resources` from `cpu_start` and the current `getrusage`."""
        self.set(resources={
            "cpu_ms": round((time.thread_time() - self.cpu_start) * 1000, 2),
            # the process's peak so far, not this call's; KB on Linux, bytes on macOS
            "max_rss": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            "thread": threading.current_thread().name,
        })


class ResourceCollectorFactory(TriggerFactory):

    sub_triggers = ("on_create", "on_finish", "on_exception")
    resulting_class = ResourceCollector
    register = func_call_trigger

    def create(self):
        return ResourceCollector()


class ExecResultCollector(FuncCallCollector):
    """While exec recording is on (`ResultRecorder.with_exec()`), appends each call's outcome as an `ExecResult` to
    `exec_result` of the open `ResultContext`, where `BaseMultiResult.count` counts it.

    Input: `with ResultRecorder.with_exec(): step()` -> `exec_result: [ExecResult(name="step", status=success)]`;
    a raising `step` -> `ExecResult.from_exception("step", exc)`, status failed. Outside `with_exec()` it writes
    nothing, so it is safe among the default collectors.
    """

    @func_call_trigger
    @require_args("name")
    @classmethod
    def on_finish(cls, name):
        cls.record(ExecResult(name, Status.success, None, None))

    @func_call_trigger
    @require_args("name", "exception")
    @classmethod
    def on_exception(cls, name, exception):
        cls.record(ExecResult.from_exception(name, exception))

    @staticmethod
    def record(exec_result:ExecResult):
        """Append `exec_result` to `exec_result` of the open `ResultContext`, if exec recording is on."""
        if record_exec_active.is_init() and record_exec_active.get():
            # a list, so `Result` appends to the execs already recorded instead of replacing them
            Result.set(exec_result=[exec_result])

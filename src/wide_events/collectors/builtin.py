from datetime import datetime, UTC

from ..context.ids import uuid4_hex
from ..event import Timer
from ..results import BaseResult, ExceptionResult, Status
from ..settings import log_event_trigger
from ..triggers import TriggerFactory, require_args
from .base import LoggingCollector


class ExceptionCollector(LoggingCollector):
    """Writes the raised exception as `exception: {result_name, exception, traceback: [line, ...]}`."""

    @log_event_trigger
    @require_args("exception")
    @classmethod
    def on_exception(cls, exception):
        cls.set(exception=ExceptionResult.from_exception(exception).dump())


class TimingCollector(LoggingCollector):
    """Writes `duration_ms: float` (rounded to 0.01) from `on_create` to `on_finish` or `on_exception`. Created by
    `TimingCollectorFactory` once per call, so the running `Timer` is its own."""

    def __init__(self):
        self.timer = Timer(lambda duration: self.set(duration_ms=duration))

    def on_create(self):
        self.timer.start_timer()

    def on_finish(self):
        self.timer.stop_timer()

    def on_exception(self):
        self.timer.stop_timer()


class TimingCollectorFactory(TriggerFactory):

    sub_triggers = ("on_create", "on_finish", "on_exception")
    resulting_class = TimingCollector
    register = log_event_trigger

    def create(self):
        return TimingCollector()


class TimestampCollector(LoggingCollector):
    """Writes `started_at` on create and `finished_at` on finish or exception, both as UTC `datetime`."""

    @log_event_trigger
    @classmethod
    def on_create(cls):
        cls.set(started_at=datetime.now(UTC))

    @log_event_trigger
    @classmethod
    def on_finish(cls):
        cls.set(finished_at=datetime.now(UTC))

    @log_event_trigger
    @classmethod
    def on_exception(cls):
        cls.set(finished_at=datetime.now(UTC))


class OutcomeCollector(LoggingCollector):
    """Writes `outcome: Status.success` when the function returns, `Status.failed` when it raises."""

    @log_event_trigger
    @classmethod
    def on_finish(cls):
        cls.set(outcome=Status.success)

    @log_event_trigger
    @classmethod
    def on_exception(cls):
        cls.set(outcome=Status.failed)


class IdentityCollector(LoggingCollector):
    """Writes `event_id` (32 hex chars), `function` (`func.__qualname__`, e.g. `"Job.run"`) and `module` on create."""

    @log_event_trigger
    @require_args("func")
    @classmethod
    def on_create(cls, func):
        cls.set(event_id=uuid4_hex(), function=func.__qualname__, module=func.__module__)


class ResultCollector(LoggingCollector):
    """Writes a returned `BaseResult` as `result: result.dump()`, any other non-None value only as
    `result_type` (e.g. `"int"`)."""

    @log_event_trigger
    @require_args("result")
    @classmethod
    def on_finish(cls, result):
        if isinstance(result, BaseResult):
            cls.set(result=result.dump())
        elif result is not None:
            # only the type: a raw return value can be huge, unserializable or sensitive
            cls.set(result_type=type(result).__qualname__)

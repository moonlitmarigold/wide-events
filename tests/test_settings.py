import logging

import pytest

from wide_events.event import LogEvent
from wide_events.recorder import log_event
from wide_events.results import BaseResult, Status
from wide_events.settings import DEFAULT_COLLECTORS, LoggerNames, Settings


@pytest.fixture(autouse=True)
def no_active_settings(monkeypatch):
    monkeypatch.setattr(Settings, "_active", None)


@pytest.fixture
def dict_configs(monkeypatch):
    calls = []
    monkeypatch.setattr("wide_events.settings.dictConfig", calls.append)
    return calls


class Collect(logging.Handler):
    def __init__(self):
        super().__init__()
        self.events = []

    def emit(self, record):
        self.events.append(record.event)


@pytest.fixture
def events():
    # straight on the event logger: earlier tests leave it configured with propagate=False or level WARNING
    logger = logging.getLogger(LoggerNames.EVENT_LOGGER)
    handler, level = Collect(), logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    yield handler.events
    logger.removeHandler(handler)
    logger.setLevel(level)


@log_event
def job():
    LogEvent.set(step="job")


class BrokenResult(BaseResult):
    def dump(self, _super:bool=True):
        raise RuntimeError("cannot dump")


def test_unknown_collector_lists_the_registered_ones():
    with pytest.raises(ValueError, match="Unknown collectors \\['Nope'\\].*TimingCollector"):
        Settings(collectors=("Nope",))


def test_event_block_must_be_an_event_block():
    with pytest.raises(TypeError, match="EventBlock subclass"):
        Settings(event_block=dict)


def test_apply_configures_logging_and_activates(dict_configs):
    settings = Settings(logging={"version": 1}).apply()

    # the debug logger is always set, so an earlier debug=True doesn't linger
    debug_off = {"handlers": [], "level": "NOTSET", "propagate": True}
    assert (dict_configs, Settings.active()) == (
        [{"version": 1, "loggers": {LoggerNames.DEBUG: debug_off}}], settings
    )


def test_apply_without_logging_leaves_logging_alone(dict_configs):
    Settings(logging=None).apply()

    assert dict_configs == []


def test_active_defaults_without_configuring_logging(dict_configs):
    assert (Settings.active().collectors, dict_configs) == (DEFAULT_COLLECTORS, [])


def test_collectors_run_in_the_listed_order(events):
    # both write on finish, so the event's key order shows which ran first
    Settings(collectors=("TimestampCollector", "OutcomeCollector"), logging=None).apply()
    job()
    Settings(collectors=("OutcomeCollector", "TimestampCollector"), logging=None).apply()
    job()

    assert [list(event) for event in events] == [
        ["started_at", "step", "finished_at", "outcome"], ["started_at", "step", "outcome", "finished_at"]
    ]


def test_nested_events_time_each_call_on_its_own(events):
    Settings(collectors=("TimingCollector",), logging=None).apply()

    @log_event
    def inner():
        ...

    @log_event
    def outer():
        inner()

    outer()

    [event] = events
    assert {"duration_ms"} <= event.keys() and {"duration_ms"} <= event["inner"].keys()
    assert event["inner"]["duration_ms"] <= event["duration_ms"]


def test_failing_collector_lands_in_the_event(events):
    Settings(collectors=("ResultCollector",), logging=None).apply()

    @log_event
    def broken_result():
        return BrokenResult()

    broken_result()

    [event] = events
    assert event["trigger_errors"][0]["name"] == "ResultCollector.on_finish"


def test_only_listed_collectors_run(events):
    Settings(collectors=("OutcomeCollector",), logging=None).apply()

    job()

    assert events == [{"step": "job", "outcome": Status.success}]


def test_default_collectors_run(events):
    job()

    [event] = events
    assert {"event_id", "duration_ms", "started_at", "finished_at", "outcome"} <= event.keys()


def plain_job():
    LogEvent.set(step="job")


def test_with_logger_name_logs_on_that_logger():
    from wide_events.recorder import LogEventClass

    logger = logging.getLogger("app.events")
    handler, level = Collect(), logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        LogEventClass.with_logger_name("app.events")(plain_job)()
    finally:
        logger.removeHandler(handler)
        logger.setLevel(level)

    [event] = handler.events
    assert event["step"] == "job"

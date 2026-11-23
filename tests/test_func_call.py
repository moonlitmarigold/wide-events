import logging

import pytest

from wide_events.collectors import ArgumentsCollector
from wide_events.event import LogEvent
from wide_events.recorder import log_event, log_event_with_call, record_function_call, record_function_call_in_event
from wide_events.settings import LoggerNames, Settings


@pytest.fixture(autouse=True)
def no_active_settings(monkeypatch):
    monkeypatch.setattr(Settings, "_active", None)


class Collect(logging.Handler):
    def __init__(self):
        super().__init__()
        self.events = []

    def emit(self, record):
        self.events.append((record.getMessage(), record.event))


def collect_on(name):
    # straight on the logger: earlier tests leave loggers configured with propagate=False or another level
    logger = logging.getLogger(name)
    handler, level = Collect(), logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    yield handler.events
    logger.removeHandler(handler)
    logger.setLevel(level)


@pytest.fixture
def calls():
    yield from collect_on(LoggerNames.FUNC_CALL_LOGGER)


@pytest.fixture
def events():
    yield from collect_on(LoggerNames.EVENT_LOGGER)


@record_function_call
def charge(user, api_key, monkey=3):
    return 1


@record_function_call
def checkout(user):
    return charge(user, "s3cr3t")


@log_event
def job():
    LogEvent.set(step="job")
    charge("ann", "s3cr3t")


@pytest.mark.parametrize("param, sensitive", [
    ("api_key", True), ("apiKey", True), ("auth_tokens", True), ("passwords", True), ("Authorization", True),
    ("monkey", False), ("keyboard", False), ("author", False), ("user", False),
])
def test_redaction_matches_whole_words(param, sensitive):
    assert ArgumentsCollector().is_sensitive(param) == sensitive


def test_function_call_records_on_its_own_logger(calls):
    charge("ann", "s3cr3t")
    print(calls)
    [(name, event)] = calls
    assert (name, event["args"], {"host", "python", "pid"} <= event["environment"].keys(), "cpu_ms" in event["resources"]) == (
        "charge", {"user": "ann", "api_key": "[REDACTED]", "monkey": 3}, True, True
    )


def test_nested_call_merges_into_the_outer_call(calls):
    checkout("ann")

    [(name, event)] = calls
    assert (name, event["args"], event["charge"]["args"]["user"]) == ("checkout", {"user": "ann"}, "ann")


def test_function_call_stays_out_of_the_wide_event(calls, events):
    job()

    [(_, event)] = events
    assert ("args" in event, "charge" in event, [name for name, _ in calls]) == (False, False, ["charge"])


def test_only_listed_func_call_collectors_run(calls):
    Settings(func_call_collectors=("ArgumentsCollector",), logging=None).apply()

    charge("ann", "s3cr3t")

    [(_, event)] = calls
    assert set(event) == {"args"}


def test_unknown_func_call_collector_lists_the_registered_ones():
    with pytest.raises(ValueError, match="Unknown func_call_collectors \\['Nope'\\].*ArgumentsCollector"):
        Settings(func_call_collectors=("Nope",))


def test_debug_events_also_show_function_calls():
    loggers = Settings(debug_events=True).logging_config()["loggers"]

    assert loggers[LoggerNames.FUNC_CALL_LOGGER]["handlers"] == ["file", "debug_json"]


@record_function_call_in_event
def refund(user, amount):
    return amount


@log_event
def refund_job():
    refund("ann", 3)
    refund("bob", 5)


@log_event_with_call
def pay(user, token):
    return 1


def test_call_in_event_lands_in_the_wide_event_once_per_call(calls, events):
    refund_job()

    [(name, event)] = events
    assert (name, [(c["function"], c["args"]) for c in event["function_calls"]], calls) == (
        "refund_job", [("refund", {"user": "ann", "amount": 3}), ("refund", {"user": "bob", "amount": 5})], []
    )


def test_call_in_event_without_an_event_logs_on_its_own(calls, events):
    refund("ann", 3)

    [(name, event)] = calls
    assert (name, event["args"], events) == ("refund", {"user": "ann", "amount": 3}, [])


def test_log_event_with_call_puts_both_into_one_event(calls, events):
    assert pay("ann", "s3cr3t") == 1

    [(name, event)] = events
    [call] = event["function_calls"]
    assert (name, call["function"], call["args"], "outcome" in event, calls) == (
        "pay", "pay", {"user": "ann", "token": "[REDACTED]"}, True, []
    )


@log_event_with_call
def declined(user):
    raise ValueError("card declined")


def test_raising_call_still_emits_its_event(calls, events):
    with pytest.raises(ValueError, match="card declined"):
        declined("ann")

    [(name, event)] = events
    [call] = event["function_calls"]
    assert (name, event["outcome"], event["exception"]["exception"], call["args"], calls) == (
        "declined", "failed", "ValueError", {"user": "ann"}, []
    )

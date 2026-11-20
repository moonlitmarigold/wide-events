from wide_events.results.base import ExceptionResult, SingleStatus, Status, StatusCount, CountingProbe
from wide_events.recorder import record_result, ResultRecorder
from wide_events.checks import Checks, InlineCheck
from pytest import fixture
from wide_events.settings import Settings
from wide_events.event.contexts import ResultContext

@fixture()
def configure_logging():
    Settings(debug=True).apply()

def test_single_status_repr():
    assert repr(SingleStatus("disk", Status.success)) == "SingleStatus(disk): success"


def test_status_count_repr_lists_every_status():
    results = [SingleStatus("a", Status.success)] * 3 + [SingleStatus("b", Status.failed)]

    assert repr(StatusCount.count([1] * 5, results)) == (
        "StatusCount(5): success=3, failed=1, warning=0, skipped=0, queued=0"
    )


def test_exception_result_repr_is_the_last_traceback_line():
    try:
        raise ValueError("disk gone")
    except ValueError as exc:
        result = ExceptionResult.from_exception(exc)

    assert (repr(result), repr(ExceptionResult(None, None))) == (
        "ExceptionResult: ValueError: disk gone", "ExceptionResult: None"
    )

def test_func():
    print("test_func")
    return 1

def simple_check():
    return True

def test_counting_probe():
    res = Checks(
        tuple([InlineCheck([], simple_check,) for i in range(100)])
    ).__call__()

    probe = CountingProbe(res)
    print(probe)


@record_result
def test(recursion: bool = False):
    with ResultRecorder.with_exec():
        test_func()  # The output of the function is recorded

    with ResultRecorder.with_record_checks():
        Checks((InlineCheck([], simple_check, ),)).__call__()

    ResultContext.set(test=True)

    if not recursion:
        test(True)

    return None

def test_result_concept(configure_logging):
    res, r = test()
    print(res)
    print(r)
    print(r.dump())


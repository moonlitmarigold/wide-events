from wide_events.results.base import ExceptionResult, SingleStatus, Status, StatusCount, CountingProbe
from wide_events.results import BaseMultiResult, ExecResult, MultiResult
from wide_events.recorder import record_function_call, record_result, ResultRecorder
from wide_events.checks import Checks, InlineCheck
import pytest
from pytest import fixture
from wide_events.collectors import RecordResultCollector
from wide_events.settings import Settings, result_trigger
from wide_events.triggers import require_args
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

@record_function_call
def test_func():
    print("test_func")
    return 1

def simple_check():
    return True

def test_counting_probe():
    res = Checks(
        tuple([InlineCheck([], simple_check,) for i in range(100)])
    ).__call__()

    probe = CountingProbe()
    probe.add(res)

    assert (probe.num, probe.success, probe.failed) == (100, 100, 0)


def test_multi_result_count_sums_singles_and_multis():
    checks = Checks((InlineCheck([], simple_check), InlineCheck([], lambda: False)))()
    execs = [ExecResult("a", Status.success, None, None), ExecResult.skipped("b")]
    inner = BaseMultiResult.count(checks=[checks])

    result = BaseMultiResult.count(checks=[checks], exec_result=execs, sub_result=[inner], step="outer")

    assert (result.num, result.success, result.failed, result.warning, result.skipped) == (6, 3, 2, 0, 1)
    assert result.meta == {"step": "outer"}


def test_multi_result_dump_keeps_meta_and_children():
    exec_ok = ExecResult("a", Status.success, None, None)
    inner = BaseMultiResult.count(exec_result=[exec_ok])

    dumped = BaseMultiResult.count(exec_result=[exec_ok], sub_result=[inner], step="outer", inner=inner).dump()

    assert {key: dumped[key] for key in ("result_name", "num", "success", "meta", "checks")} == {
        "result_name": "BaseMultiResult", "num": 2, "success": 2,
        "meta": {"step": "outer", "inner": inner.dump()}, "checks": [],
    }
    assert (dumped["exec_result"], dumped["sub_result"]) == ([exec_ok.dump()], [inner.dump()])
    assert dumped["sub_result"][0]["exec_result"][0]["name"] == "a"


@record_result
def test(recursion: bool = False):
    with ResultRecorder.with_exec():
        test_func()  # The output of the function is recorded

    with ResultRecorder.with_record_checks():
        Checks((InlineCheck([], simple_check, ),)).__call__()

    ResultContext.set(test=True)

    with ResultRecorder.new_step("test_step"):
        if not recursion:
            test(True)

    return None

def test_result_concept(configure_logging):
    res, r = test()
    print(res)
    print(r)
    print(r.dump())


@record_function_call
def step_ok():
    return 1


@record_function_call
def step_fails():
    raise ValueError("disk gone")


@record_result
def run_steps():
    step_ok()  # outside with_exec: not an exec
    with ResultRecorder.with_exec():
        step_ok()
        try:
            step_fails()
        except ValueError:
            pass


def test_with_exec_records_function_calls_as_exec_results():
    _, result = run_steps()

    assert [(e.name, e.status, e.exception) for e in result.exec_result] == [
        ("step_ok", Status.success, None), ("step_fails", Status.failed, "ValueError")
    ]
    assert (result.num, result.success, result.failed) == (2, 1, 1)



@record_result
def nested_exec_blocks():
    with ResultRecorder.with_exec():
        with ResultRecorder.with_exec():
            step_ok()
        step_ok()  # the outer block is still on
    step_ok()  # off again


def test_with_exec_keeps_the_outer_block_on_and_switches_off_after():
    _, result = nested_exec_blocks()

    assert [e.name for e in result.exec_result] == ["step_ok", "step_ok"]


def test_multi_result_counts_steps_given_as_fields_or_results():
    exec_ok = ExecResult("a", Status.success, None, None)

    result = MultiResult.count(
        exec_result=[exec_ok],
        steps={"build": {"exec_result": [exec_ok, ExecResult.skipped("b")]}, "deploy": MultiResult.count([exec_ok])},
    )

    assert (result.num, result.success, result.skipped) == (4, 3, 1)
    assert {name: type(step).__name__ for name, step in result.steps.items()} == {
        "build": "MultiResult", "deploy": "MultiResult"
    }
    assert result.dump()["steps"]["build"]["exec_result"][1]["name"] == "b"


@record_result
def run_in_steps():
    with ResultRecorder.with_exec():
        step_ok()
        with ResultRecorder.new_step("build"):
            step_ok()
            try:
                step_fails()
            except ValueError:
                pass
        step_ok()  # back outside the step


def test_record_result_writes_a_step_block_into_its_step():
    _, result = run_in_steps()

    assert type(result) is MultiResult
    assert [e.name for e in result.exec_result] == ["step_ok", "step_ok"]
    assert [(e.name, e.status) for e in result.steps["build"].exec_result] == [
        ("step_ok", Status.success), ("step_fails", Status.failed)
    ]
    assert (result.num, result.success, result.failed) == (4, 3, 1)


def test_new_step_rejects_an_empty_name():
    with pytest.raises(ValueError, match="non-empty step name \\(got ''\\)"):
        ResultRecorder.new_step("")


class DurationResultCollector(RecordResultCollector):

    @result_trigger
    @require_args("name")
    @classmethod
    def on_finish(cls, name):
        cls.set(recorded_by=name)


def test_result_collectors_write_into_meta(monkeypatch):
    monkeypatch.setattr(Settings, "_active", None)
    Settings(result_collectors=("DurationResultCollector",), logging=None).apply()

    @record_result
    def run():
        return 1

    value, result = run()

    assert (value, result.meta) == (1, {"recorded_by": "run"})


def test_unknown_result_collector_lists_the_registered_ones():
    with pytest.raises(ValueError, match="Unknown result_collectors \\['Nope'\\].*DurationResultCollector"):
        Settings(result_collectors=("Nope",))

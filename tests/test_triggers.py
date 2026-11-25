import json

import pytest

from wide_events import BaseTrigger, ExceptionTrigger, TriggerFactory, TriggerRegister, activate_trigger
from wide_events.event import LogContext
from wide_events.recorder import ResultRecorder, record_result
from wide_events.results import Status
from wide_events.triggers import (ActiveTriggers, DuplicateTriggerClass, TriggerNotActive, TriggerWarning,
                                  UnknownTriggerError)


class SampleError(ValueError):

    def __init__(self, *args: object):
        super().__init__("Sample Exception")


@pytest.fixture
def ns():
    return TriggerRegister.new_uuid_namespace()


def statuses(result):
    return [(check.name, check.status) for check in result.single_checks]


# the show run: `uv run pytest tests/test_triggers.py::test_show_run -s` prints the registry and the results
def test_show_run(tmp_path):
    ns = TriggerRegister.new_namespace("show_run")
    workdir = tmp_path / "workdir"
    workdir.mkdir()

    # registered last-first-middle on purpose: the resolved order is Version, Greet, Audit
    class AuditTrigger(BaseTrigger):
        args = ("event",)

        @ns(try_last=True)
        @staticmethod
        def on_start(event):
            event["audited"] = True

        @staticmethod
        def condition_on_start(event):
            return "version" in event

    class GreetTrigger(BaseTrigger):
        args = ("event",)

        @ns
        @staticmethod
        def on_start(event):
            event["greeting"] = f"hello from {event['version']}"

    class VersionTrigger(BaseTrigger):
        args = ("event",)

        @ns(try_first=True)
        @classmethod
        def on_start(cls, event):
            event["version"] = "0.1.0"

    # state comes from the factory: the cleaner knows its directory
    class WorkdirCleaner(ExceptionTrigger):
        exception = SampleError

        def __init__(self, path):
            self.path = path

        def on_error(self, exception):
            for file in self.path.iterdir():
                file.unlink()

    class WorkdirFactory(TriggerFactory):
        sub_triggers = ("on_error",)
        resulting_class = WorkdirCleaner
        register = ns

        def create(self):
            return WorkdirCleaner(workdir)

    class KeyErrorAlert(ExceptionTrigger):
        exception = KeyError

        @ns
        @staticmethod
        def on_error(exception):
            raise AssertionError("a SampleError is no KeyError, so this never runs")

    event = {}

    @record_result
    def nightly_job():
        with ResultRecorder.with_record_checks(), activate_trigger(ns, on_exception="on_error", exception_raise=False):
            TriggerRegister.start_trigger(ns, "on_start", event=event)
            (workdir / "partial.txt").write_text("half done")
            raise SampleError()

    _, result = nightly_job()

    print("\n--- registry of 'show_run' ---")
    print(json.dumps(TriggerRegister.namespace_triggers("show_run").dump(), indent=2))
    print("--- event after on_start ---")
    print(event)
    print("--- recorded trigger runs ---")
    for check in result.checks:
        print(f"{check.result_name}: {check.success}/{check.num} success, {check.failed} failed")
        for single in check.single_checks:
            print(f"  {single.name}: {single.status}")

    assert event == {"version": "0.1.0", "greeting": "hello from 0.1.0", "audited": True}
    assert list(workdir.iterdir()) == []
    assert [statuses(check) for check in result.checks] == [
        [("VersionTrigger.on_start", Status.success), ("GreetTrigger.on_start", Status.success),
         ("AuditTrigger.on_start", Status.success)],
        [("WorkdirCleaner.on_error", Status.success), ("KeyErrorAlert.on_error", Status.failed)],
    ]


def test_false_condition_fails_the_trigger(ns):
    calls = []

    class Gate(BaseTrigger):
        args = ("open",)

        @ns
        @staticmethod
        def on_tick(open):
            calls.append(open)

        @staticmethod
        def condition_on_tick(open):
            return open

    with activate_trigger(ns):
        closed = TriggerRegister.start_trigger(ns, "on_tick", open=False)
        opened = TriggerRegister.start_trigger(ns, "on_tick", open=True)

    assert (statuses(closed), statuses(opened), calls) == (
        [("Gate.on_tick", Status.failed)], [("Gate.on_tick", Status.success)], [True]
    )


def test_missing_argument_fails_without_calling_the_trigger(ns):
    calls = []

    class NeedsPath(BaseTrigger):
        args = ("path",)

        @ns
        @staticmethod
        def on_tick(path):
            calls.append(path)

    with activate_trigger(ns):
        result = TriggerRegister.start_trigger(ns, "on_tick", other=1)

    assert (statuses(result), calls) == ([("NeedsPath.on_tick", Status.failed)], [])


def test_raising_trigger_lands_in_the_log_event_and_the_rest_still_run(ns):
    calls = []

    class Broken(BaseTrigger):
        @ns(try_first=True)
        @staticmethod
        def on_tick():
            raise RuntimeError("disk gone")

    class Fine(BaseTrigger):
        @ns
        @staticmethod
        def on_tick():
            calls.append("fine")

    log = LogContext.init()
    with activate_trigger(ns):
        result = TriggerRegister.start_trigger(ns, "on_tick")
    event = log.drop()

    assert statuses(result) == [("Broken.on_tick", Status.failed), ("Fine.on_tick", Status.success)]
    assert calls == ["fine"]
    assert event["trigger_errors"][0]["name"] == "Broken.on_tick"
    assert event["trigger_errors"][0]["exception"] == "RuntimeError"


def test_exception_is_raised_after_its_triggers_by_default(ns):
    seen = []

    class Recorder(ExceptionTrigger):
        @ns
        @staticmethod
        def on_error(exception):
            seen.append(type(exception))

    @activate_trigger(ns, on_exception="on_error")
    def job():
        raise SampleError()

    with pytest.raises(SampleError):
        job()
    assert seen == [SampleError]


def test_unknown_trigger_name_raises_with_the_known_names(ns):
    class Known(BaseTrigger):
        @ns
        @staticmethod
        def on_tick():
            ...

    with activate_trigger(ns), pytest.raises(UnknownTriggerError, match=r"'on_tock'.*\['on_tick'\]"):
        TriggerRegister.start_trigger(ns, "on_tock")


def test_start_outside_an_activation_raises(ns):
    with pytest.raises(TriggerNotActive):
        TriggerRegister.start_trigger(ns, "on_tick")


def test_factory_builds_its_trigger_lazily_once_per_activation(ns):
    created = []

    class Counter(BaseTrigger):
        def __init__(self):
            self.count = 0
            created.append(self)

        def on_tick(self):
            self.count += 1

    class CounterFactory(TriggerFactory):
        sub_triggers = ("on_tick",)
        resulting_class = Counter
        register = ns

        def create(self):
            return Counter()

    class Other(BaseTrigger):
        @ns
        @staticmethod
        def on_other():
            ...

    with activate_trigger(ns):
        TriggerRegister.start_trigger(ns, "on_other")
        assert created == []
        TriggerRegister.start_trigger(ns, "on_tick")
        TriggerRegister.start_trigger(ns, "on_tick")
    with activate_trigger(ns):
        TriggerRegister.start_trigger(ns, "on_tick")

    assert [counter.count for counter in created] == [2, 1]
    assert not ActiveTriggers.is_init()


def test_registering_after_the_order_is_resolved_warns_and_is_ignored(ns):
    class Early(BaseTrigger):
        @ns
        @staticmethod
        def on_tick():
            ...

    with activate_trigger(ns):
        TriggerRegister.start_trigger(ns, "on_tick")

    with pytest.warns(TriggerWarning, match="Late.on_tick"):
        class Late(BaseTrigger):
            @ns
            @staticmethod
            def on_tick():
                ...

    with activate_trigger(ns):
        assert statuses(TriggerRegister.start_trigger(ns, "on_tick")) == [("Early.on_tick", Status.success)]


def test_nested_activation_of_the_same_namespace_warns_and_fires_once(ns):
    seen = []

    class Recorder(ExceptionTrigger):
        @ns
        @staticmethod
        def on_error(exception):
            seen.append(exception)

    @activate_trigger(ns, on_exception="on_error")
    def inner():
        raise SampleError()

    @activate_trigger(ns, on_exception="on_error", exception_raise=False)
    def outer():
        inner()

    with pytest.warns(TriggerWarning, match="already active"):
        outer()
    assert len(seen) == 1


def test_inherited_triggers_come_from_abstract_bases(ns):
    class VersionBase(BaseTrigger, abstract=True):
        @ns
        @classmethod
        def on_start(cls):
            ...

    class AppVersion(VersionBase):
        ...

    class LibVersion(VersionBase):
        ...

    with activate_trigger(ns):
        result = TriggerRegister.start_trigger(ns, "on_start")

    assert [name for name, _ in statuses(result)] == ["AppVersion.on_start", "LibVersion.on_start"]


def test_two_classes_with_one_name_raise(ns):
    def define():
        class Twin(BaseTrigger):
            @ns
            @staticmethod
            def on_tick():
                ...

    define()
    with pytest.raises(DuplicateTriggerClass, match="Twin"):
        define()


def test_static_trigger_must_be_a_staticmethod_or_classmethod(ns):
    with pytest.raises(TypeError, match="staticmethod or classmethod"):
        class NeedsSelf(BaseTrigger):
            @ns
            def on_tick(self):
                ...


def test_try_first_and_try_last_together_raise(ns):
    with pytest.raises(ValueError, match="not both"):
        ns(try_first=True, try_last=True)

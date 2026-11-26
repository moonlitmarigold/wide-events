import json

import pytest

from wide_events import (BaseTrigger, ExceptionTrigger, TriggerFactory, TriggerRegister, activate_trigger,
                         require_args)
from wide_events.event import LogContext, ResultContext
from wide_events.recorder import ResultRecorder, record_result
from wide_events.results import Status
from wide_events.triggers import (ActiveTriggers, DuplicateTriggerClass, TriggerNotActive, TriggerWarning,
                                  UnknownTriggerClassError, UnknownTriggerError)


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
    @require_args("event")
    class AuditTrigger(BaseTrigger):

        @ns(try_last=True)
        @staticmethod
        def on_start(event):
            event["audited"] = True

        @staticmethod
        def condition_on_start(event):
            return "version" in event

    @require_args("event")
    class GreetTrigger(BaseTrigger):

        @ns
        @staticmethod
        def on_start(event):
            event["greeting"] = f"hello from {event['version']}"

    @require_args("event")
    class VersionTrigger(BaseTrigger):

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

    @require_args("open")
    class Gate(BaseTrigger):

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

    @require_args("path")
    class NeedsPath(BaseTrigger):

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


def test_nested_activation_of_the_same_namespace_fires_in_each(ns):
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

    outer()
    assert len(seen) == 2


def test_nested_activation_gets_its_own_factory_instances(ns):
    counters = []

    class Counter(BaseTrigger):
        def __init__(self):
            self.count = 0
            counters.append(self)

        def on_tick(self):
            self.count += 1

    class CounterFactory(TriggerFactory):
        sub_triggers = ("on_tick",)
        resulting_class = Counter
        register = ns

        def create(self):
            return Counter()

    other = TriggerRegister.new_uuid_namespace()

    class OtherTick(BaseTrigger):
        @other
        @staticmethod
        def on_tick():
            ...

    with activate_trigger(ns), activate_trigger(other):
        TriggerRegister.start_trigger(ns, "on_tick")
        with activate_trigger(ns):
            TriggerRegister.start_trigger(ns, "on_tick")
            # the outer namespaces stay active inside a nested activation
            TriggerRegister.start_trigger(other, "on_tick")
        TriggerRegister.start_trigger(ns, "on_tick")

    assert [counter.count for counter in counters] == [2, 1]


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


def test_each_trigger_of_a_class_requires_its_own_args(ns):
    seen = []

    @require_args("name")
    class Phases(BaseTrigger):

        # the class default
        @ns
        @staticmethod
        def on_create(name):
            seen.append(("create", name))

        # its own, in both decorator orders
        @require_args("name", "result")
        @ns
        @staticmethod
        def on_finish(name, result):
            seen.append(("finish", name, result))

        @ns
        @require_args("exception")
        @classmethod
        def on_exception(cls, exception):
            seen.append(("exception", type(exception)))

    with activate_trigger(ns):
        results = [
            TriggerRegister.start_trigger(ns, "on_create", name="job"),
            TriggerRegister.start_trigger(ns, "on_finish", name="job", result=3),
            TriggerRegister.start_trigger(ns, "on_exception", exception=SampleError()),
        ]

    assert [status for result in results for _, status in statuses(result)] == [Status.success] * 3
    assert seen == [("create", "job"), ("finish", "job", 3), ("exception", SampleError)]
    assert [entry.dump()["args"] for slot in ns.triggers.slots.values() for entry in slot.triggers] == [
        ["name"], ["name", "result"], ["exception"]
    ]


def test_factory_triggers_require_their_own_args(ns):
    class Timer(BaseTrigger):

        def __init__(self):
            self.started = None

        @require_args("now")
        def on_create(self, now):
            self.started = now

        @require_args("now", "label")
        def on_finish(self, now, label):
            durations.append((label, now - self.started))

    class TimerFactory(TriggerFactory):
        sub_triggers = ("on_create", "on_finish")
        resulting_class = Timer
        register = ns

        def create(self):
            return Timer()

    durations = []
    with activate_trigger(ns):
        TriggerRegister.start_trigger(ns, "on_create", now=10)
        TriggerRegister.start_trigger(ns, "on_finish", now=12, label="job")

    assert durations == [("job", 2)]


def test_class_condition_keeps_its_args_when_a_trigger_requires_more(ns):
    seen = []

    class Alert(ExceptionTrigger):
        exception = SampleError

        @require_args("exception", "name")
        @ns
        @staticmethod
        def on_error(exception, name):
            seen.append(name)

    with activate_trigger(ns):
        matched = TriggerRegister.start_trigger(ns, "on_error", exception=SampleError(), name="job")
        skipped = TriggerRegister.start_trigger(ns, "on_error", exception=KeyError(), name="job")

    assert (statuses(matched), statuses(skipped), seen) == (
        [("Alert.on_error", Status.success)], [("Alert.on_error", Status.failed)], ["job"]
    )


def test_condition_without_own_args_gets_the_triggers_args(ns):
    class Gate(BaseTrigger):

        @require_args("open", "label")
        @ns
        @staticmethod
        def on_tick(open, label):
            ...

        @staticmethod
        def condition_on_tick(open, label):
            return open and label == "go"

    with activate_trigger(ns):
        result = TriggerRegister.start_trigger(ns, "on_tick", open=True, label="go")

    assert statuses(result) == [("Gate.on_tick", Status.success)]


def test_require_args_that_the_function_cannot_take_raise():
    with pytest.raises(TypeError, match=r"on_tick cannot take the required args \('path',\)"):
        class Wrong(BaseTrigger, abstract=True):
            @require_args("path")
            @staticmethod
            def on_tick(file):
                ...


@pytest.mark.parametrize("names, error", [(("event", 3), TypeError), (("no-dash",), TypeError),
                                          (("event", "event"), ValueError)])
def test_require_args_rejects_invalid_names(names, error):
    with pytest.raises(error):
        require_args(*names)


def test_triggers_are_known_in_other_threads(ns):
    import threading

    class Tick(BaseTrigger):
        @ns
        @staticmethod
        def on_tick():
            ...

    results = []

    def worker():
        with activate_trigger(ns):
            results.append(TriggerRegister.start_trigger(ns, "on_tick"))

    thread = threading.Thread(target=worker)
    thread.start()
    thread.join()

    assert [statuses(result) for result in results] == [[("Tick.on_tick", Status.success)]]


def test_order_selects_and_orders_the_trigger_classes():
    order = ["Second"]
    ns = TriggerRegister.new_uuid_namespace(order=lambda: order)

    class First(BaseTrigger):
        @ns
        @staticmethod
        def on_tick():
            ...

    class Second(BaseTrigger):
        @ns
        @staticmethod
        def on_tick():
            ...

    class Last(BaseTrigger):
        @ns(try_last=True)
        @staticmethod
        def on_tick():
            ...

    def run():
        with activate_trigger(ns):
            return [name for name, _ in statuses(TriggerRegister.start_trigger(ns, "on_tick"))]

    only_second = run()
    order[:] = ["Last", "Second", "First"]
    # try_last still holds inside the order
    reordered = run()

    assert (only_second, reordered) == (
        ["Second.on_tick"], ["Second.on_tick", "First.on_tick", "Last.on_tick"]
    )


def test_order_with_an_unknown_class_raises_with_the_known_ones():
    ns = TriggerRegister.new_uuid_namespace(order=("Known", "Nope"))

    class Known(BaseTrigger):
        @ns
        @staticmethod
        def on_tick():
            ...

    with activate_trigger(ns), pytest.raises(UnknownTriggerClassError, match=r"\['Nope'\].*\['Known'\]"):
        TriggerRegister.start_trigger(ns, "on_tick")


def test_order_names_the_trigger_class_of_a_factory():
    ns = TriggerRegister.new_uuid_namespace(order=("Made",))

    class Made(BaseTrigger):
        def on_tick(self):
            ...

    class MadeFactory(TriggerFactory):
        sub_triggers = ("on_tick",)
        resulting_class = Made
        register = ns

        def create(self):
            return Made()

    with activate_trigger(ns):
        assert statuses(TriggerRegister.start_trigger(ns, "on_tick")) == [("Made.on_tick", Status.success)]
    assert ns.triggers.trigger_classes() == ["Made"]


def test_declared_trigger_names_reject_others_and_start_empty():
    ns = TriggerRegister.new_uuid_namespace(trigger_names=("on_create", "on_finish"))

    with pytest.raises(UnknownTriggerError, match=r"'on_finsh'.*\['on_create', 'on_finish'\]"):
        class Typo(BaseTrigger):
            @ns
            @staticmethod
            def on_finsh():
                ...

    with activate_trigger(ns):
        assert TriggerRegister.start_trigger(ns, "on_create").num == 0


def test_existing_namespace_rejects_new_options(ns):
    with pytest.raises(ValueError, match="already exists"):
        TriggerRegister.new_namespace(ns.name, order=("A",))


def test_namespace_without_record_checks_stays_out_of_the_result():
    recorded = TriggerRegister.new_uuid_namespace()
    silent = TriggerRegister.new_uuid_namespace(record_checks=False)

    class Loud(BaseTrigger):
        @recorded
        @staticmethod
        def on_tick():
            ...

    class Quiet(BaseTrigger):
        @silent
        @staticmethod
        def on_tick():
            ...

    @record_result
    def job():
        with ResultRecorder.with_record_checks(), activate_trigger(recorded), activate_trigger(silent):
            TriggerRegister.start_trigger(recorded, "on_tick")
            TriggerRegister.start_trigger(silent, "on_tick")

    _, result = job()

    assert [statuses(check) for check in result.checks] == [[("Loud.on_tick", Status.success)]]


def test_raising_trigger_lands_in_its_error_context(ns):
    class Broken(BaseTrigger):
        error_context = ResultContext

        @ns
        @staticmethod
        def on_tick():
            raise RuntimeError("disk gone")

    log, results = LogContext.init(), ResultContext.init()
    with activate_trigger(ns):
        TriggerRegister.start_trigger(ns, "on_tick")
    result_fields, event = results.drop(), log.drop()

    assert ("trigger_errors" in event, result_fields["trigger_errors"][0]["name"]) == (False, "Broken.on_tick")

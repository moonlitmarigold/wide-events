import io
import logging

import pytest
from rich.console import Console
from rich.style import Style
from rich.text import Text
from wide_events.results import ExecResult, MultiCheckResult, SingleCheckResult, StatusCount
from wide_events.ui import (ActionLine, ByteSize, BytesBar, ChangeList, Count, CountBar, DictTree, Duration,
                            FailureBlock, InfoLine, LiveArea, MultiSpinner, Report, ResultRows, RowHandler, Spinner,
                            SummaryLine, SummaryTimer, Table, Terminal, info_line)


@pytest.fixture
def screen(monkeypatch) -> io.StringIO:
    """The Terminal console as plain text without color, written to a buffer."""
    buffer = io.StringIO()
    monkeypatch.setattr(Terminal, "console", Console(file=buffer, width=100, color_system=None))
    return buffer


@pytest.fixture
def stdout(monkeypatch) -> io.StringIO:
    buffer = io.StringIO()
    monkeypatch.setattr(Terminal, "output", Console(file=buffer, width=100, color_system=None, soft_wrap=True))
    return buffer


@pytest.fixture
def logger():
    """A logger that draws rows, without touching the root."""
    logger = logging.getLogger("test_ui.rows")
    handler = RowHandler(logging.DEBUG)
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    yield logger
    logger.removeHandler(handler)


def raise_runtime_error():
    raise RuntimeError("unit web.service not found")


def runtime_error() -> RuntimeError:
    try:
        raise_runtime_error()
    except RuntimeError as exc:
        return exc


@pytest.mark.parametrize("seconds, shown", [
    (0.00013, "0.13ms"), (0.015, "15ms"), (0.276, "276ms"), (1.2, "1.20s"), (65, "1m 05s"),
])
def test_duration(seconds, shown):
    assert str(Duration(seconds)) == shown


@pytest.mark.parametrize("size, shown", [(0, "0 B"), (512, "512 B"), (15134, "14.78 KiB"), (15718154, "14.99 MiB")])
def test_byte_size(size, shown):
    assert str(ByteSize(size)) == shown


def test_count_agrees_with_its_noun():
    assert [str(Count.from_plural(n, "packages")) for n in (1, 4)] == ["1 package", "4 packages"]
    assert str(Count.from_plural(3, "loaded")) == "3 loaded"


def test_summary_line_bolds_the_count_and_its_noun():
    line = SummaryLine("Resolved {%n} packages in {%t}", n=1, t=Duration(0.015)).text()
    assert line.plain == "Resolved 1 package in 15ms"
    assert line.style == "dim"
    assert [line.plain[span.start:span.end] for span in line.spans if span.style == "bold"] == ["1 package"]


def test_summary_line_without_a_value_names_it():
    with pytest.raises(KeyError, match=r"no value for \['n'\]"):
        SummaryLine("Resolved {%n} packages").text()


def test_summary_timer_prints_on_exit(screen):
    with SummaryTimer("Installed {%n} packages in {%t}", counter=("n",)) as summary:
        summary.n += 2
    assert screen.getvalue().startswith("Installed 2 packages in ")


def test_summary_timer_stays_quiet_when_the_block_raises(screen):
    with pytest.raises(ValueError), SummaryTimer("Installed {%n} packages", counter=("n",)):
        raise ValueError
    assert screen.getvalue() == ""


def test_info_line(screen):
    info_line("Initialized project `{%name}`", name="demo")
    assert screen.getvalue() == "Initialized project `demo`\n"


def test_change_list_is_sorted_by_name_with_its_markers():
    changes = ChangeList(add=("rich==16.0.0", "certifi==2026.10.23"), changed=("demo==0.1.0 (from file:///demo)",),
                         remove=("rich==15.0.0",))
    assert [line.plain for line in changes.lines()] == [
        " + certifi==2026.10.23", " ~ demo==0.1.0 (from file:///demo)", " - rich==15.0.0", " + rich==16.0.0",
    ]


def test_logged_warning_is_a_row(screen, logger):
    logger.warning("host key changed for build-01")
    assert screen.getvalue() == "▲ test_ui.rows    host key changed for build-01\n"


def test_failure_block_shows_the_error_and_own_frames(screen):
    result = ExecResult.from_exception("restart", runtime_error())
    FailureBlock("deploy · restart", result, fields={"host": "build-01"}, event_id="5c71a5e9").print()
    lines = screen.getvalue().splitlines()
    assert lines[0] == "× deploy · restart  evt 5c71a5e9"
    assert lines[1] == "    error   RuntimeError: unit web.service not found"
    assert lines[2] == "    fields  host=build-01"
    trace = lines[3].removeprefix("    trace   ").split(" → ")
    assert [frame.split(" ")[1] for frame in trace] == ["runtime_error", "raise_runtime_error"]
    assert all(frame.startswith("tests/test_ui.py:") for frame in trace)


def test_report_prints_sections_failures_and_totals(screen, logger):
    with Report("deploy") as report:
        with report.section("dependencies", unit="loaded", in_total=False) as section:
            logger.debug("loading SSHConnection")
            with section.timed("SSHConnection"):
                pass
        with report.section("order", unit="workflows", timer=False) as section:
            section.note("build → deploy")
            section.count = 2
        with report.section("checks", unit="checks") as section:
            section.add(SingleCheckResult.success("build"))
            section.add(SingleCheckResult.from_exception("deploy", runtime_error()))
    lines = screen.getvalue().splitlines()
    assert lines[0].startswith("── dependencies ──") and " 1 loaded · " in lines[0]
    assert lines[1] == " · loading SSHConnection"
    assert lines[2].startswith(" ✓ SSHConnection    ")
    assert lines[3].startswith("── order ──") and lines[3].endswith("── 2 workflows")
    assert lines[4] == " · build → deploy"
    assert " 2 checks · " in lines[5]
    assert lines[6] == " ✓ build"
    assert lines[7] == " × deploy    RuntimeError: unit web.service not found"
    assert lines[8] == ""
    assert lines[9] == "× deploy"
    assert lines[-2] == "─" * Report.width
    assert lines[-1].startswith("1 ok · 1 failed · ")


def test_report_reraises_and_says_where_it_stopped(screen):
    with pytest.raises(RuntimeError), Report("deploy") as report:
        with report.section("dependencies") as section, section.timed("SSHConnection"):
            raise_runtime_error()
    output = screen.getvalue()
    # one failure block: the row already shows the exception that left the section
    assert output.count("× SSHConnection") == 2
    assert "stopped in dependencies" in output.splitlines()[-1]
    assert LiveArea.current is None


def test_only_one_report_at_a_time(screen):
    with Report("a"), pytest.raises(RuntimeError, match="report 'a' is running"), Report("b"):
        pass


def test_multi_check_result_shows_only_failed_checks():
    checks = [SingleCheckResult.success("a"), SingleCheckResult.failed("b")]
    rows = ResultRows.of(MultiCheckResult.count(checks, checks)).rows(MultiCheckResult.count(checks, checks))
    assert [row.name for row in rows] == ["b"]


def test_result_without_rows_class_lists_the_registered_ones():
    with pytest.raises(LookupError, match=r"No ResultRows for result kind 'StatusCount'.*'SingleCheckResult'"):
        ResultRows.of(StatusCount(1, 0, 0, 0, 0, 1))


def test_spinner_counts_its_subtasks_and_fails_unfinished_ones(screen):
    finished = []
    with Spinner("Preparing packages...", subtasks=(BytesBar("a", total=10), BytesBar("b", total=10)),
                 on_finish=finished.append) as spinner:
        spinner.subtasks["a"].update(10)
        assert spinner.line().plain.endswith("Preparing packages... (1/2)")
    assert finished == [spinner]
    assert spinner.subtasks["b"].status == "failed"
    assert screen.getvalue() == "× b    not finished\n"
    assert LiveArea.current is None


def test_multi_spinner_finishes_by_name(screen):
    with MultiSpinner(Spinner("a"), Spinner("b")) as spinners:
        spinners.finish("a")
        spinners.finish("b")
    assert screen.getvalue() == ""


def test_bars_draw_their_progress():
    bar = BytesBar("pandas", total=4 * 1024)
    bar.update(1024)
    assert bar.line().plain == "pandas".ljust(20) + " " + "-" * 30 + " 1.00 KiB/4.00 KiB"
    count = CountBar("install", steps=4)
    for item in ("a", "b", "pandas==3.1.1"):
        count.update(item)
    assert count.line().plain == "███████████████░░░░░ [3/4] pandas==3.1.1"


def style_of(line: Text, part: str) -> Style:
    """The style the first character of `part` is drawn in."""
    return line.get_style_at_offset(Console(), line.plain.index(part))


def spinner_line() -> Text:
    return Spinner("Preparing packages...", subtasks=(Spinner("a"),)).line()


def bar_line() -> Text:
    bar = BytesBar("pandas", total=4 * 1024)
    bar.update(1024)
    return bar.line()


# each part keeps its own style; one part's style must not run on into the rest of the line
@pytest.mark.parametrize("line, part, style", [
    (lambda: Report("deploy").section("dependencies", unit="loaded").divider(), "── ", "dim"),
    (lambda: Report("deploy").section("dependencies", unit="loaded").divider(), "dependencies", "bold"),
    (lambda: Report("deploy").section("dependencies", unit="loaded").divider(), "0 loaded", ""),
    (lambda: FailureBlock("restart", runtime_error(), event_id="5c71").lines()[0], "×", "bold red"),
    (lambda: FailureBlock("restart", runtime_error(), event_id="5c71").lines()[0], "restart", ""),
    (lambda: FailureBlock("restart", runtime_error(), event_id="5c71").lines()[0], "evt 5c71", "dim"),
    (lambda: InfoLine("Found {%n} packages", n="many").text(), "many", "cyan"),
    (lambda: InfoLine("Found {%n} packages", n="many").text(), "packages", ""),
    (lambda: ActionLine("Built", "demo", "dist/demo.tar.gz").text(), "Built", "bold green"),
    (lambda: ActionLine("Built", "demo", "dist/demo.tar.gz").text(), "demo", ""),
    (lambda: ActionLine("Built", "demo", "dist/demo.tar.gz").text(), "@ dist", "dim"),
    (spinner_line, "Preparing", "dim"),
    (spinner_line, "(0/1)", ""),
    (bar_line, "pandas", "dim"),
    (bar_line, "1.00 KiB", ""),
], ids=lambda value: value if isinstance(value, str) else "")
def test_styles_stay_on_their_part(line, part, style):
    assert style_of(line(), part) == Style.parse(style)


def test_count_bar_refuses_a_step_too_many(screen):
    with CountBar("install", steps=1) as bar:
        bar.update()
        with pytest.raises(RuntimeError, match="all its 1 steps"):
            bar.update()


def test_tree():
    assert DictTree({"a": "b", "demo v0.1.0": {"rich v15.0.0": {"pygments v2.21.0": None}, "idna v3.20": None}}
                    ).lines() == ["a: b", "demo v0.1.0", "├── rich v15.0.0", "│   └── pygments v2.21.0",
                                  "└── idna v3.20"]


def test_table_and_two_column_list(stdout):
    Table.display([("numpy", "2.5.5")], ("Package", "Version"))
    Table.two_column_list(("cpython-3.14", "/usr/bin/python3 -> python3.14"))
    assert stdout.getvalue().splitlines() == [
        "Package Version", "------- -------", "numpy   2.5.5", "cpython-3.14    /usr/bin/python3 -> python3.14",
    ]

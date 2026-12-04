import logging
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter
from typing import ClassVar, Self

from rich.console import Group, RenderableType
from rich.text import Text

from ..results import BaseResult, Status
from ..settings import LoggerNames
from ..terminal import Terminal
from .formats import Count, Duration
from .live import LiveArea
from .result_rows import ResultRows
from .rows import FailureBlock, Row, RowLayout, RowSink


class Report:
    """A whole command's output: one `Section` per stage, then the failure blocks and a closing line with the totals.

    ```text
    ── workflows ───────────────────────────────────────── 3 workflows · 4.81s
     ✓ build          FileWorkflow   1.20s   4/4 execs
     × deploy         ExecWorkflow   3.58s   2/3 execs · failed at restart

    × deploy · restart
        error   RuntimeError: unit web.service not found
    ────────────────────────────────────────────────────────────────────────────
    1 ok · 1 failed · 4.86s                       full events: logs/wide_events.log
    ```

    An exception that leaves the report is re-raised after the closing line, which then ends with `stopped in <section>`.
    """

    width: ClassVar[int] = 76
    labels: ClassVar[dict[Status, tuple[str, str]]] = {
        Status.success: ("ok", "green"),
        Status.failed: ("failed", "red"),
        Status.warning: ("warning", "yellow"),
        Status.skipped: ("skipped", "dim"),
        Status.queued: ("queued", "dim"),
    }

    active: ClassVar["Report | None"] = None

    def __init__(self, name: str):
        self.name = name
        self.sections: list[Section] = []
        # the exceptions a row already shows, so they don't get a second failure block
        self.reported: list[BaseException] = []
        # failures raised outside a `timed` row; each gets a block, but no row
        self.stray: list[FailureBlock] = []
        self.stopped_in: str | None = None
        self.started: float | None = None

    def __enter__(self) -> Self:
        if Report.active is not None:
            raise RuntimeError(f"report {Report.active.name!r} is running; add a section to it instead of a report")
        Report.active = self
        self.started = perf_counter()
        return self

    def __exit__(self, exc_type, exc, tb):
        Report.active = None
        elapsed = Duration(perf_counter() - self.started)
        if exc is not None:
            self.stopped_in = self.stopped_in or self.name
            self.add_stray(exc, self.name)
        Terminal.console.print(Group(*self.end(elapsed)))
        return False

    def section(self, name: str, unit: str = "", timer: bool = True, in_total: bool = True) -> "Section":
        """A stage of the report, to use as `with report.section("workflows", unit="workflows") as section:`.

        Args:
            unit: The plural noun after the count in the divider, e.g. `workflows` -> `3 workflows`, `1 workflow`.
            timer: Show the section's duration in its divider.
            in_total: Count its rows in the closing line; off e.g. for loading the dependencies.
        """
        return Section(self, name, unit, timer, in_total)

    def add_stray(self, exc: BaseException, name: str):
        """Give `exc` a failure block named `name`, unless a row already shows it."""
        if isinstance(exc, Exception) and not any(exc is reported for reported in self.reported):
            self.reported.append(exc)
            self.stray.append(FailureBlock(name, exc))

    def failures(self) -> list[FailureBlock]:
        """The failure blocks of all rows, in order, then those raised outside a row."""
        return [failure for section in self.sections for row in section.rows for failure in row.failures()] + self.stray

    def end(self, elapsed: Duration) -> list[RenderableType]:
        """The failure blocks, the rule and the closing line."""
        failures = self.failures()
        lines: list[RenderableType] = [Text(""), *failures] if failures else []
        return [*lines, Text("─" * self.width, style="dim"), self.closing(elapsed)]

    def closing(self, elapsed: Duration) -> Text:
        """`1 ok · 1 failed · 1 skipped · 4.86s              full events: logs/wide_events.log`"""
        counts = Counter(row.status for section in self.sections if section.in_total
                         for row in section.rows if row.counted)
        parts = []
        for status, (label, style) in self.labels.items():
            if counts[status]:
                noun = Count(counts[status], label, label + "s" if status is Status.warning else label)
                parts.append(Text(str(noun), style=style))
        parts.append(Text(str(elapsed)))
        if self.stopped_in:
            parts.append(Text(f"stopped in {self.stopped_in}", style="red"))
        left = Text(" · ").join(parts)
        events_file = self.events_file()
        if events_file is None:
            return left
        right = Text(f"full events: {events_file}", style="dim")
        return left + Text(" " * max(self.width - len(left) - len(right), 2)) + right

    @staticmethod
    def events_file() -> Path | None:
        """The file the event logger writes to, relative to the working directory when it is under it."""
        for handler in logging.getLogger(LoggerNames.EVENT_LOGGER).handlers:
            if isinstance(handler, logging.FileHandler):
                path = Path(handler.baseFilename)
                return path.relative_to(Path.cwd()) if path.is_relative_to(Path.cwd()) else path
        return None


class Section(RowSink):
    """One stage of a `Report`. Its divider and rows are live while it runs, with the bars of its spinners under
    them; when it ends, they are printed for good, with the count and duration filled into the divider.

    Rows come from `timed` (a timed step), `add` (a result), `note` and from the `RowHandler` (logged warnings and
    debug lines, which show where they happened but aren't counted).

    Attributes:
        count: Overrides the count in the divider, which is otherwise the number of counted rows.
    """

    def __init__(self, report: Report, name: str, unit: str = "", timer: bool = True, in_total: bool = True):
        self.report = report
        self.name = name
        self.unit = unit
        self.timer = timer
        self.in_total = in_total
        self.rows: list[Row] = []
        self.count: int | None = None
        self.started: float | None = None
        self.elapsed: Duration | None = None

    def __enter__(self) -> Self:
        if Report.active is not self.report:
            raise RuntimeError(f"section {self.name!r} runs inside `with` of its report {self.report.name!r}")
        if RowSink.current is not None:
            raise RuntimeError(f"section {self.name!r} started while another section is running")
        self.started = perf_counter()
        self.report.sections.append(self)
        RowSink.current = self
        LiveArea.attach(self)
        return self

    def __exit__(self, exc_type, exc, tb):
        self.elapsed = Duration(perf_counter() - self.started)
        RowSink.current = None
        LiveArea.detach(self)
        if exc is not None:
            self.report.stopped_in = self.name
            self.report.add_stray(exc, self.name)
        Terminal.console.print(self)
        return False

    def add_row(self, row: Row):
        """Add `row` under the rows so far."""
        self.rows.append(row)

    @contextmanager
    def timed(self, name: str, kind: str = "") -> Iterator[None]:
        """A ✓ row with the duration of the block, or a × row and a failure block if it raises; it re-raises."""
        started = perf_counter()
        try:
            yield
        except Exception as exc:
            self.report.reported.append(exc)
            self.add_row(Row(Status.failed, name, kind, Duration(perf_counter() - started),
                             f"{type(exc).__name__}: {exc}", failure=FailureBlock(name, exc)))
            raise
        self.add_row(Row(Status.success, name, kind, Duration(perf_counter() - started)))

    def note(self, text: str):
        """A gray `·` row, e.g. the order the workflows run in."""
        self.add_row(Row.note(text))

    def add(self, result: BaseResult):
        """The rows of `result`, from the `ResultRows` class of its kind."""
        for row in ResultRows.of(result).rows(result):
            self.add_row(row)

    def total(self) -> int:
        """`count` if set, else the number of counted rows."""
        return self.count if self.count is not None else sum(row.counted for row in self.rows)

    def divider(self) -> Text:
        """`── dependencies ──────────── 3 loaded · 41ms`; the duration only once the section ended."""
        parts = []
        if self.unit:
            parts.append(str(Count.from_plural(self.total(), self.unit)))
        if self.timer and self.elapsed is not None:
            parts.append(str(self.elapsed))
        right = Text(" " + " · ".join(parts)) if parts else Text("")
        left = Text.assemble(("── ", "dim"), (self.name, "bold"), " ")
        return Text.assemble(left, ("─" * max(self.report.width - len(left) - len(right), 3), "dim"), right)

    def __rich__(self) -> RenderableType:
        rows = list(self.rows)
        layout = RowLayout.fit(rows)
        return Group(self.divider(), *[line for row in rows for line in layout.lines(row)])

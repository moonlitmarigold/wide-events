import logging
import re
import sysconfig
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar

from rich.console import Group, RenderableType
from rich.text import Text

from ..results import ExceptionResult, Status
from ..terminal import Terminal
from .formats import Duration

# The marker of each status; new UI elements reuse these, so a status looks the same everywhere.
MARKERS: dict[Status, Text] = {
    Status.success: Text("✓", style="green"),
    Status.failed: Text("×", style="bold red"),
    Status.warning: Text("▲", style="yellow"),
    Status.skipped: Text("-", style="dim"),
    Status.queued: Text("·", style="dim"),
}


@dataclass
class Row:
    """One diagnostic line: a marker, a name, an optional kind and duration, and a detail in gray.

    `Row(Status.failed, "deploy", "ExecWorkflow", Duration(3.58), "2/3 execs")` ->
    ` × deploy         ExecWorkflow   3.58s   2/3 execs`

    Attributes:
        sub_rows: Drawn under the row, 4 columns further in, e.g. the exec a workflow failed at.
        failure: Printed once at the end of a `Report`, or right after the row outside of one.
        counted: Whether the row counts for its section's total; notes, logs and debug lines don't.
        gray: The whole line in gray, for debug lines.
    """

    status: Status
    name: str = ""
    kind: str = ""
    duration: Duration | None = None
    detail: str = ""
    sub_rows: list["Row"] = field(default_factory=list)
    failure: "FailureBlock | None" = None
    counted: bool = True
    gray: bool = False

    @classmethod
    def note(cls, text: str) -> "Row":
        """A gray `·` row that isn't counted, e.g. the order the workflows run in."""
        return cls(Status.queued, detail=text, counted=False)

    def failures(self) -> list["FailureBlock"]:
        """The failure blocks of this row and its sub-rows, in order."""
        own = [self.failure] if self.failure is not None else []
        return own + [failure for row in self.sub_rows for failure in row.failures()]


@dataclass(frozen=True)
class RowLayout:
    """The column widths of a group of rows, so their names, kinds and durations line up.

    Input: the rows of a section. Build: name width = longest name + 4, kind width = longest kind + 3,
    duration width = longest duration. A sub-row starts 4 columns further in, and its name column is 4 narrower,
    so its detail lines up with its parent's kind.
    """

    name_width: int = 0
    kind_width: int = 0
    duration_width: int = 0
    # 1 inside a section (` ✓ build`), 0 for a lone row (`▲ infra.ssh`)
    indent: int = 1

    sub_indent: ClassVar[int] = 4

    @classmethod
    def fit(cls, rows: Sequence[Row], indent: int = 1) -> "RowLayout":
        """The layout that fits `rows` and their sub-rows."""
        named = [row for row in cls.walk(rows) if row.name]
        return cls(
            name_width=max((len(row.name) + 4 for row in named), default=0),
            kind_width=max((len(row.kind) + 3 for row in named if row.kind), default=0),
            duration_width=max((len(str(row.duration)) for row in named if row.duration), default=0),
            indent=indent,
        )

    @staticmethod
    def walk(rows: Sequence[Row]) -> list[Row]:
        """`rows` and all their sub-rows, depth first."""
        return [walked for row in rows for walked in (row, *RowLayout.walk(row.sub_rows))]

    def lines(self, row: Row, depth: int = 0) -> list[Text]:
        """`row` and its sub-rows as lines."""
        indent = self.indent + depth * self.sub_indent
        line = Text(" " * indent) + MARKERS[row.status] + " "
        if row.name:
            line.append(row.name.ljust(max(self.name_width - depth * self.sub_indent, 0)))
            # a sub-row has no kind column: its detail starts where its parent's kind does
            if self.kind_width and depth == 0:
                line.append(row.kind.ljust(self.kind_width), style="dim")
            if self.duration_width and depth == 0:
                line.append(str(row.duration or "").rjust(self.duration_width))
                line.append("   " if row.detail else "")
        line.append(row.detail, style="dim")
        if row.gray:
            line.stylize("dim")
        line.rstrip()
        return [line] + [sub_line for sub_row in row.sub_rows for sub_line in self.lines(sub_row, depth + 1)]


class TracebackView:
    """What a failure block shows of an `ExceptionResult`: the error line and the frames of the user's own code.

    Input: `ExceptionResult.traceback`, the chunks of `traceback.format()`:
    `["Traceback (most recent call last):\\n", '  File "/app/deploy.py", line 41, in restart\\n    run()\\n', ...,
    "RuntimeError: unit web.service not found\\n"]`. With a chain, only the last traceback is read.
    """

    frame_pattern: ClassVar[re.Pattern] = re.compile(r'^  File "(?P<path>[^"]+)", line (?P<line>\d+), in (?P<func>.+)$',
                                                     re.MULTILINE)
    # frames under these folders are not the user's own code
    foreign: ClassVar[tuple[str, ...]] = tuple(
        {sysconfig.get_paths()[key] for key in ("stdlib", "platstdlib", "purelib", "platlib")}
    )

    def __init__(self, result: ExceptionResult):
        self.chunks = result.traceback or []

    def last_traceback(self) -> list[str]:
        """The chunks from the last `Traceback (most recent call last):` on."""
        starts = [index for index, chunk in enumerate(self.chunks) if chunk.startswith("Traceback")]
        return self.chunks[starts[-1]:] if starts else self.chunks

    def error(self) -> str:
        """`RuntimeError: unit web.service not found`, the first line after the last frame."""
        chunks = self.last_traceback()
        frames = [index for index, chunk in enumerate(chunks) if self.frame_pattern.match(chunk)]
        after = chunks[frames[-1] + 1:] if frames else chunks
        lines = [line for chunk in after for line in chunk.splitlines() if line.strip()]
        return lines[0].strip() if lines else ""

    def frames(self) -> list[str]:
        """`["deploy.py:41 restart", "ssh.py:88 run"]`: the user's own frames, outermost first. A path is relative
        to the working directory when it is under it, else only the file name."""
        frames = []
        cwd = Path.cwd()
        for chunk in self.last_traceback():
            match = self.frame_pattern.match(chunk)
            if match is None or self.is_foreign(match["path"]):
                continue
            path = Path(match["path"])
            shown = path.relative_to(cwd) if path.is_relative_to(cwd) else path.name
            frames.append(f"{shown}:{match['line']} {match['func']}")
        return frames

    def is_foreign(self, path: str) -> bool:
        """Whether `path` is the stdlib, an installed package or frozen code."""
        return path.startswith("<") or path.startswith(self.foreign) or "site-packages" in Path(path).parts


@dataclass
class FailureBlock:
    """The expanded block of a failure, printed at the end of a report.

    ```text
    × deploy · restart  evt 5c71a5e91dfb4579b47d13e84c0614fb
        error   RuntimeError: unit web.service not found
        fields  host=build-01  unit=web.service
        trace   deploy.py:41 restart → ssh.py:88 run → ssh.py:120 check_exit
    ```

    Attributes:
        exception: The exception, or a result that holds one (`ExceptionResult`, a failed `ExecResult`).
        fields: The fields your own code set on the event; the collectors' fields stay in the log file.
        event_id: The event the failure was logged in, so it can be found in the log file.
    """

    name: str
    exception: BaseException | ExceptionResult
    fields: Mapping[str, Any] = field(default_factory=dict)
    event_id: str | None = None

    label_width: ClassVar[int] = 8

    def result(self) -> ExceptionResult:
        """The exception as an `ExceptionResult`."""
        if isinstance(self.exception, ExceptionResult):
            return self.exception
        return ExceptionResult.from_exception(self.exception)

    def lines(self) -> list[Text]:
        """The block as lines; `error` and `trace` are left out when the result holds no exception."""
        head = Text.assemble(MARKERS[Status.failed], f" {self.name}")
        if self.event_id:
            head.append(f"  evt {self.event_id}", style="dim")
        lines = [head]
        view = TracebackView(self.result())
        error = view.error()
        if error:
            lines.append(self.labelled("error", Text(error)))
        if self.fields:
            lines.append(self.labelled("fields", Text("  ".join(f"{key}={value}" for key, value in self.fields.items()))))
        frames = view.frames()
        if frames:
            lines.append(self.labelled("trace", Text(" → ".join(frames))))
        return lines

    def labelled(self, label: str, value: Text) -> Text:
        """`    error   RuntimeError: ...`, with the label in gray."""
        return Text("    ") + Text(label.ljust(self.label_width), style="dim") + value

    def __rich__(self) -> RenderableType:
        return Group(*self.lines())

    def print(self):
        """Print the block on `Terminal.console`."""
        Terminal.console.print(self)


class RowSink:
    """Where rows go: the running sink (a report section) collects them, else they print right away, flush left,
    with their failure block under them."""

    # global, not a ContextVar: rows logged from a workflow's thread belong to the section that is running
    current: ClassVar["RowSink | None"] = None

    def add_row(self, row: Row):
        raise NotImplementedError

    @classmethod
    def emit(cls, row: Row):
        """Give `row` to the running sink, or print it."""
        sink = cls.current
        if sink is not None:
            sink.add_row(row)
            return
        layout = RowLayout.fit([row], indent=0)
        failures = row.failures()
        Terminal.console.print(Group(*layout.lines(row), *failures))


class RowHandler(logging.Handler):
    """A logging handler that draws each record as a row, into the running report section if there is one.

    `logger.warning("host key changed")` on `infra.ssh` -> `▲ infra.ssh   host key changed`; a DEBUG record is a
    gray `·` row with only the message. A record with `exc_info` gets a failure block.
    """

    statuses: ClassVar[tuple[tuple[int, Status], ...]] = (
        (logging.ERROR, Status.failed),
        (logging.WARNING, Status.warning),
        (logging.NOTSET, Status.queued),
    )

    def emit(self, record: logging.LogRecord):
        try:
            RowSink.emit(self.row(record))
        except Exception:
            self.handleError(record)

    def row(self, record: logging.LogRecord) -> Row:
        """The row of `record`."""
        message = record.getMessage()
        if record.levelno <= logging.DEBUG:
            return Row(Status.queued, detail=message, counted=False, gray=True)
        status = next(status for level, status in self.statuses if record.levelno >= level)
        failure = FailureBlock(record.name, record.exc_info[1]) if record.exc_info and record.exc_info[1] else None
        return Row(status, record.name, detail=message, counted=False, failure=failure)

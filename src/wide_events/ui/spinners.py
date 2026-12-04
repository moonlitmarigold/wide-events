from abc import ABC, abstractmethod
from collections.abc import Callable
from time import perf_counter
from typing import ClassVar, Self

from rich.console import Group, RenderableType
from rich.spinner import Spinner as RichSpinner
from rich.text import Text

from ..results import Status
from .formats import ByteSize, Duration
from .live import LiveArea
from .rows import Row, RowSink

# called with the finished task, e.g. to print a summary line with its count and elapsed time
OnFinish = Callable[["LiveTask"], object]


class LiveTask(ABC):
    """A transient line in the live area: it runs until `finish()` or `fail()`, then leaves the screen.

    Use it as `with task:` (or `with task.start():`). On exit, a task that still runs fails with the exception that
    left the block, or with "not finished", and each failed task prints a `×` row, so no failure leaves the screen
    unseen. A subtask starts and stops with its parent.

    Attributes:
        on_finish: Called with the task when it finishes, e.g. to print a summary line.
        timer: Show the elapsed time at the end of the line.
    """

    # a spinner is done when its block ends; a bar only once it reached its total
    finishes_on_exit: ClassVar[bool] = False

    def __init__(self, name: str, on_finish: OnFinish | None = None, timer: bool = False):
        self.name = name
        self.on_finish = on_finish
        self.timer = timer
        # None while it runs
        self.status: Status | None = None
        self.reason = ""
        self.parent: "Spinner | None" = None
        self.started: float | None = None
        self.ended: float | None = None

    @abstractmethod
    def line(self) -> Text:
        """The task's own line while it runs."""

    def lines(self) -> list[RenderableType]:
        """What the task draws in the live area."""
        return [self.timed(self.line())]

    def __rich__(self) -> RenderableType:
        return Group(*self.lines())

    @property
    def running(self) -> bool:
        return self.status is None

    def elapsed(self) -> Duration:
        """The time since start, up to the end once it finished or failed."""
        if self.started is None:
            return Duration(0)
        return Duration((self.ended or perf_counter()) - self.started)

    def timed(self, line: Text) -> Text:
        """`line`, with ` (1.20s)` at the end when `timer` is on."""
        if self.timer:
            line.append(f" ({self.elapsed()})", style="dim")
        return line

    def start(self) -> Self:
        """Draw the task in the live area."""
        if self.parent is not None:
            raise RuntimeError(f"{self.name!r} is a subtask of {self.parent.name!r}; it starts with its parent")
        if self.started is not None:
            raise RuntimeError(f"{self.name!r} is already started")
        self.begin()
        LiveArea.attach(self)
        return self

    def begin(self):
        """Start the clock."""
        self.started = perf_counter()

    def __enter__(self) -> Self:
        return self if self.started is not None else self.start()

    def __exit__(self, exc_type, exc, tb):
        self.stop(exc)
        return False

    def stop(self, exc: BaseException | None = None):
        """End the task and take it off the screen; print a `×` row for each task that failed."""
        self.close(f"{type(exc).__name__}: {exc}" if exc is not None else "not finished", exc is None)
        LiveArea.detach(self)
        for task in self.walk():
            # a MultiSpinner has no name; its spinners fail with it and get the rows
            if task.status is Status.failed and task.name:
                RowSink.emit(Row(Status.failed, task.name, detail=task.reason, counted=False))

    def close(self, reason: str, clean: bool):
        """Finish or fail the task if it still runs: finish it if it is done when the block ends cleanly."""
        if not self.running:
            return
        if clean and self.finishes_on_exit:
            self.finish()
        else:
            self.fail(reason)

    def walk(self) -> list["LiveTask"]:
        """The task and its subtasks, depth first."""
        return [self]

    def finish(self):
        """Mark the task done; it leaves the screen and `on_finish` runs."""
        self.end(Status.success)
        if self.on_finish is not None:
            self.on_finish(self)

    def fail(self, reason: str = ""):
        """Mark the task failed; it leaves the screen and prints a `×` row with `reason` when its top task stops."""
        self.end(Status.failed)
        self.reason = reason

    def end(self, status: Status):
        if not self.running:
            raise RuntimeError(f"{self.name!r} already ended as {self.status}")
        self.status = status
        self.ended = perf_counter()


class Spinner(LiveTask):
    """`⠹ Preparing packages... (2/4)`: a spinner with a message, and a counter when it has subtasks.

    Its running subtasks are drawn under it, the newest on top; a finished one leaves and moves the counter.
    `update(message)` replaces the message, e.g. with the item being worked on.
    """

    finishes_on_exit = True

    def __init__(self, name: str, subtasks: tuple[LiveTask, ...] = (), on_finish: OnFinish | None = None,
                 timer: bool = False):
        super().__init__(name, on_finish, timer)
        self.message = name
        self.frames = RichSpinner("dots", style="white")
        self.subtasks: dict[str, LiveTask] = {}
        for task in subtasks:
            self.add(task)

    def add(self, task: LiveTask) -> LiveTask:
        """Add `task` as a subtask; it starts right away when this spinner already runs."""
        if task.name in self.subtasks:
            raise ValueError(f"{self.name!r} already has a subtask {task.name!r}")
        if task.started is not None:
            raise RuntimeError(f"{task.name!r} is already started, so it can't become a subtask of {self.name!r}")
        task.parent = self
        self.subtasks[task.name] = task
        if self.started is not None:
            task.begin()
        return task

    def begin(self):
        super().begin()
        for task in list(self.subtasks.values()):
            task.begin()

    def update(self, message: str):
        """Show `message` instead of the name."""
        self.message = message

    def finish(self, name: str | None = None):
        """Finish the subtask `name`, or this spinner without a name."""
        if name is not None:
            return self.subtask(name).finish()
        super().finish()

    def fail(self, reason: str = "", name: str | None = None):
        """Fail the subtask `name`, or this spinner without a name."""
        if name is not None:
            return self.subtask(name).fail(reason)
        super().fail(reason)

    def subtask(self, name: str) -> LiveTask:
        if name not in self.subtasks:
            raise KeyError(f"{self.name!r} has no subtask {name!r}; it has {list(self.subtasks)}")
        return self.subtasks[name]

    def close(self, reason: str, clean: bool):
        # the subtasks first: one still running when its parent ends didn't finish
        for task in list(self.subtasks.values()):
            task.close(reason if not clean else "not finished", False)
        super().close(reason, clean)

    def walk(self) -> list[LiveTask]:
        return [self] + [walked for task in list(self.subtasks.values()) for walked in task.walk()]

    def counter(self) -> str:
        """` (2/4)`, the finished subtasks of all; empty without subtasks."""
        tasks = list(self.subtasks.values())
        if not tasks:
            return ""
        return f" ({sum(task.status is Status.success for task in tasks)}/{len(tasks)})"

    def line(self) -> Text:
        line = Text.assemble(self.frames.render(perf_counter()), " ", (self.message, "dim"))
        line.append(self.counter())
        return line

    def lines(self) -> list[RenderableType]:
        running = [task for task in list(self.subtasks.values()) if task.running]
        return [*super().lines(), *[line for task in reversed(running) for line in task.lines()]]


class MultiSpinner(Spinner):
    """Several spinners at once, without a line of their own: `MultiSpinner(Spinner("a"), Spinner("b"))`.
    `finish("a")` finishes one; any still running when the block ends fails."""

    def __init__(self, *spinners: LiveTask, on_finish: OnFinish | None = None):
        super().__init__("", spinners, on_finish)

    def lines(self) -> list[RenderableType]:
        return super().lines()[1:]


class BytesBar(LiveTask):
    """`pandas               ------------------------------ 1.07 MiB/11.42 MiB`: a download, finished once
    `update(chunk_size)` reached `total`. Without a total it shows only the bytes so far."""

    bar_width: ClassVar[int] = 30
    name_width: ClassVar[int] = 20

    def __init__(self, name: str, total: int | None = None, on_finish: OnFinish | None = None, timer: bool = False):
        super().__init__(name, on_finish, timer)
        self.total = total
        self.completed = 0

    def update(self, chunk_size: int):
        """Add `chunk_size` bytes; reaching the total finishes the bar."""
        self.completed += chunk_size
        if self.total is not None and self.completed >= self.total and self.running:
            self.finish()

    def line(self) -> Text:
        line = Text.assemble((self.name.ljust(self.name_width), "dim"), " ")
        if self.total is None:
            return line + Text(str(ByteSize(self.completed)))
        done = min(round(self.bar_width * self.completed / self.total), self.bar_width) if self.total else 0
        line.append("-" * done, style="green")
        line.append("-" * (self.bar_width - done), style="dim")
        return line + Text(f" {ByteSize(self.completed)}/{ByteSize(self.total)}")


class CountBar(LiveTask):
    """`███████████████░░░░░ [3/4] pandas==3.1.1`: a known number of steps, finished once `update()` was called
    `steps` times. The item is the last one given to `update(item)`, else the name."""

    bar_width: ClassVar[int] = 20

    def __init__(self, name: str, steps: int, on_finish: OnFinish | None = None, timer: bool = False):
        super().__init__(name, on_finish, timer)
        self.steps = steps
        self.completed = 0
        self.item = name

    def update(self, item: str | None = None):
        """Count one step, working on `item`; the last step finishes the bar."""
        if self.completed >= self.steps:
            raise RuntimeError(f"{self.name!r} already counted all its {self.steps} steps")
        self.completed += 1
        if item is not None:
            self.item = item
        if self.completed == self.steps:
            self.finish()

    def line(self) -> Text:
        done = self.bar_width * self.completed // self.steps if self.steps else self.bar_width
        bar = "█" * done + "░" * (self.bar_width - done)
        return Text(f"{bar} [{self.completed}/{self.steps}] ") + Text(self.item, style="dim")

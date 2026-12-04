import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import ClassVar

from rich.console import Console, ConsoleOptions, RenderableType, RenderResult
from rich.live import Live
from rich.segment import Segment

from ..terminal import Terminal


class LiveArea:
    """The one live region at the bottom of `Terminal.console`. Spinners, bars and the running report section draw
    in it, stacked in the order they attached; anything printed meanwhile goes above it.

    The first region to attach starts it and the last one to detach clears it (it is transient). When the regions
    are taller than the terminal, the lines right under the first line are dropped: a section keeps its divider and
    its newest rows, and the bars under it stay.
    """

    current: ClassVar["LiveArea | None"] = None
    # start / stop only: rendering never takes it, as rich's refresh thread renders while holding its own lock
    lock: ClassVar[threading.RLock] = threading.RLock()

    def __init__(self):
        self.regions: list[RenderableType] = []
        self.live = Live(self, console=Terminal.console, transient=True, refresh_per_second=12.5)

    @classmethod
    def attach(cls, region: RenderableType):
        """Draw `region` under the regions already on screen."""
        with cls.lock:
            if cls.current is None:
                cls.current = LiveArea()
                cls.current.regions.append(region)
                cls.current.live.start()
            else:
                cls.current.regions.append(region)

    @classmethod
    def detach(cls, region: RenderableType):
        """Take `region` off the screen; the last one stops the live area and clears it."""
        with cls.lock:
            area = cls.current
            if area is None or region not in area.regions:
                raise RuntimeError(f"{region!r} is not in the live area, so it cannot be detached")
            area.regions.remove(region)
            if area.regions:
                area.live.refresh()
                return
            cls.current = None
            area.live.stop()

    @classmethod
    @contextmanager
    def paused(cls) -> Iterator[None]:
        """Clear the live area off the screen meanwhile and draw it again after, e.g. around a menu."""
        with cls.lock:
            area = cls.current
            if area is None:
                yield
                return
            area.live.stop()
            try:
                yield
            finally:
                area.live.start()

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        lines = [line for region in list(self.regions) for line in console.render_lines(region, options, pad=False)]
        # one line less than the terminal: a live region as tall as the screen scrolls on each refresh
        overflow = len(lines) - (options.size.height - 1)
        if overflow > 0:
            lines = lines[:1] + lines[1 + overflow:]
        for index, line in enumerate(lines):
            if index:
                yield Segment.line()
            yield from line

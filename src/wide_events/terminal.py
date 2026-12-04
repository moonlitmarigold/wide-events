from typing import ClassVar

from rich.console import Console

from .debug import debug, debug_exec  # noqa: F401  (moved to the core `debug` module)


class Terminal:
    """The single rich Console. The progress display and console logs must share it,
    otherwise log lines overwrite the live progress bar."""

    # stderr keeps stdout free for the CLI's own output (e.g. `infra render > file`)
    console: ClassVar[Console] = Console(stderr=True)
    # the CLI's own output (trees, tables): data a user may pipe; soft_wrap, or rich wraps it at 80 columns in a file
    output: ClassVar[Console] = Console(soft_wrap=True, highlight=False)

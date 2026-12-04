from ..terminal import Terminal
from .formats import ByteSize, Count, Duration
from .lines import (ActionLine, ChangeList, InfoLine, SummaryLine, SummaryTimer, file_operation, info_line,
                    summary_line, summary_line_timer)
from .listing import DictTree, Table, display_tree
from .live import LiveArea
from .progress import ProgressBar, ProgressDisplay
from .report import Report, Section
from .result_rows import RESULT_ROWS, ResultRows
from .rows import MARKERS, FailureBlock, Row, RowHandler, RowLayout, RowSink
from .spinners import BytesBar, CountBar, LiveTask, MultiSpinner, Spinner

__all__ = [
    "ActionLine", "ByteSize", "BytesBar", "ChangeList", "Count", "CountBar", "DictTree", "Duration", "FailureBlock",
    "InfoLine", "LiveArea", "LiveTask", "MARKERS", "Menu", "MultiSpinner", "ProgressBar", "ProgressDisplay",
    "RESULT_ROWS", "Report", "ResultRows", "Row", "RowHandler", "RowLayout", "RowSink", "Section", "Spinner",
    "SummaryLine", "SummaryTimer", "Table", "Terminal", "display_tree", "file_operation", "info_line", "summary_line",
    "summary_line_timer",
]


def __getattr__(name: str):
    # Menu needs questionary (the `ui` extra); the rows and the RowHandler of DEFAULT_LOGGING only need the `log` extra
    if name == "Menu":
        from .menu import Menu
        return Menu
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

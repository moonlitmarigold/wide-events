from abc import ABC, abstractmethod
from typing import ClassVar

from class_registry import ClassRegistry
from class_registry.base import AutoRegister

from ..results import BaseResult, MultiCheckResult, SingleCheckResult, Status
from .rows import FailureBlock, Row, TracebackView

# {result_name: ResultRows subclass}; a subclass registers itself by defining `result_name`
RESULT_ROWS = ClassRegistry["ResultRows"](attr_name="result_name", unique=True)


class ResultRows(AutoRegister(RESULT_ROWS), ABC):
    """How a result kind turns into rows for `Section.add`. One small subclass per kind, keyed by the kind's
    `result_name`; a kind without one raises instead of falling back to a generic row."""

    result_name: ClassVar[str]

    @abstractmethod
    def rows(self, result: BaseResult) -> list[Row]: ...

    @classmethod
    def of(cls, result: BaseResult) -> "ResultRows":
        """The rows class registered for `result.result_name`, as a new instance."""
        name = getattr(result, "result_name", None)
        if name not in RESULT_ROWS:
            raise LookupError(
                f"No ResultRows for result kind {name!r} ({type(result).__qualname__}). "
                f"Registered: {sorted(RESULT_ROWS.keys())}. Subclass ResultRows with result_name = {name!r}."
            )
        return RESULT_ROWS[name]


class CheckRows(ResultRows):
    """One row for the check, with the error as its detail and a failure block when it raised."""

    result_name = "SingleCheckResult"

    def rows(self, result: SingleCheckResult) -> list[Row]:
        if result.exception is None:
            return [Row(result.status, result.name)]
        return [Row(result.status, result.name, detail=TracebackView(result).error(),
                    failure=FailureBlock(result.name, result))]


class ExecRows(CheckRows):
    """The same as a check."""

    result_name = "ExecResult"


class MultiCheckRows(ResultRows):
    """One row per failed or warning check; the checks that passed show no row."""

    result_name = "MultiCheckResult"

    def rows(self, result: MultiCheckResult) -> list[Row]:
        shown = [check for check in result.single_checks if check.status in (Status.failed, Status.warning)]
        return [row for check in shown for row in ResultRows.of(check).rows(check)]

# TODO: no rows for MultiExecResult yet: `results.multi.MultiExecResult` (the one `results` exports) has no
#  result_name of its own, so it reports "BaseMultiResult". Give it one, then add its rows class here.

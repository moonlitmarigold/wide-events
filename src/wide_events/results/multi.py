from . import SingleStatus
from .base import BaseResult, Status, StatusCount, CountingProbe
from .checks import MultiCheckResult, SingleCheckResult
from .exec import ExecResult, MultiExecResult
from dataclasses import dataclass

@dataclass(frozen=True)
class BaseMultiResult(StatusCount):
    """A `StatusCount` that also keeps the check, exec and sub-results it was built from, plus free-form `meta`."""

    result_name = "BaseMultiResult"

    meta:dict
    checks:list[SingleCheckResult | MultiCheckResult]
    exec_result:list[ExecResult | MultiExecResult]
    sub_result:list["BaseMultiResult"]

    def ok(self):
        """Whether nothing was skipped and `StatusCount.ok()` holds."""
        if self.skipped != 0:
            return False
        return super().ok()

    def _count(self, checks:list[SingleCheckResult | MultiCheckResult],
               exec_result: list[ExecResult | MultiExecResult],
               sub_result: list["BaseMultiResult"]):
        probe = CountingProbe()

        for e in (*checks, *exec_result, *sub_result):
            probe.add_status_count(e)
        return e

    @classmethod
    def count(cls, checks:list[SingleCheckResult | MultiCheckResult] = [],
              exec_result: list[ExecResult | MultiExecResult] = [],
              sub_result: list["BaseMultiResult"] = [],
              **meta):
        """Build a result that keeps `checks`, `exec_result` and `sub_result`, with the remaining keyword arguments as
        `meta`.

        The counts are taken from `CountingProbe(checks, exec_result, sub_result)`, which puts the three lists into
        its `success`, `failed` and `warning` fields; they are not summed yet.
        """
        counts = CountingProbe(checks, exec_result, sub_result)

        return cls(
            success=counts.success,
            failed=counts.failed,
            warning=counts.warning,
            skipped=counts.skipped,
            queued=counts.queued,
            num=counts.num,
            meta=meta,
            checks=checks, exec_result=exec_result, sub_result=sub_result
        )


class MultiStepResult(BaseMultiResult):
    """A `BaseMultiResult` for a run split into steps; adds nothing yet."""

    ...

class MultiExecResult(BaseMultiResult):
    """A `BaseMultiResult` for several execs; adds nothing yet."""

    ...
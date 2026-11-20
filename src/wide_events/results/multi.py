from . import SingleStatus
from .base import BaseResult, Status, StatusCount, CountingProbe
from .checks import MultiCheckResult, SingleCheckResult
from .exec import ExecResult, MultiExecResult
from dataclasses import dataclass

@dataclass(frozen=True)
class BaseMultiResult(StatusCount):

    result_name = "BaseMultiResult"

    meta:dict
    checks:list[SingleCheckResult | MultiCheckResult]
    exec_result:list[ExecResult | MultiExecResult]
    sub_result:list["BaseMultiResult"]

    def ok(self):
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

    ...

class MultiExecResult(BaseMultiResult):

    ...
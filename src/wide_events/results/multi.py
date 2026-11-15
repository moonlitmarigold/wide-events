from .base import BaseResult, Status, StatusCount
from .checks import MultiCheckResult, SingleCheckResult
from .exec import ExecResult, MultiExecResult
from dataclasses import dataclass

@dataclass(frozen=True)
class BaseMultiResult(StatusCount):

    meta:dict
    checks:list[SingleCheckResult | MultiCheckResult]
    exec_result:list[ExecResult | MultiExecResult]
    sub_result:list["BaseMultiResult"]

    def ok(self):
        if self.skipped != 0:
            return False
        return super().ok()


class MultiStepResult(BaseMultiResult):

    ...

class MultiExecResult(BaseMultiResult):

    ...
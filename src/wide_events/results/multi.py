from . import SingleStatus
from .base import BaseResult, Status, StatusCount, CountingProbe
from .checks import MultiCheckResult, SingleCheckResult
from .exec import ExecResult, MultiExecResult
from dataclasses import dataclass, field

@dataclass(frozen=True)
class BaseMultiResult(StatusCount):
    """A `StatusCount` that also keeps the check, exec and sub-results it was built from, plus free-form `meta`."""

    result_name = "BaseMultiResult"

    meta:dict
    checks:list[SingleCheckResult | MultiCheckResult]
    exec_result:list[ExecResult | MultiExecResult]
    sub_result:list["BaseMultiResult"]

    @property
    def ok(self):
        """Whether nothing was skipped and `StatusCount.ok()` holds."""
        if self.skipped != 0:
            return False
        return super().ok

    @classmethod
    def count(cls, checks:list[SingleCheckResult | MultiCheckResult] | None = None,
              exec_result: list[ExecResult | MultiExecResult] | None = None,
              sub_result: list["BaseMultiResult"] | None = None,
              **meta):
        """Build a result that keeps `checks`, `exec_result` and `sub_result`, with the remaining keyword arguments as
        `meta`.

        The counts are the sum over all three lists: a single check or exec counts as one, a multi result or
        sub-result adds its own counts.
        """
        checks, exec_result, sub_result = checks or [], exec_result or [], sub_result or []
        counts = CountingProbe()
        for element in (*checks, *exec_result, *sub_result):
            counts.add(element)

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

    def dump(self, _super:bool=True):
        """The counts, `meta` and every check, exec and sub-result as JSON data; results inside `meta` are dumped
        too."""
        return {
            **super().dump(_super),
            "meta": {key: value.dump() if isinstance(value, BaseResult) else value for key, value in self.meta.items()},
            "checks": [check.dump() for check in self.checks],
            "exec_result": [exec_result.dump() for exec_result in self.exec_result],
            "sub_result": [sub_result.dump() for sub_result in self.sub_result],
        }

@dataclass(frozen=True)
class MultiResult(BaseMultiResult):
    """A `BaseMultiResult` that also keeps named steps, each a `MultiResult` of its own; the default result of
    `record_result`."""

    result_name = "MultiResult"

    steps:dict[str, "MultiResult"] = field(default_factory=dict)

    @classmethod
    def count(cls, checks:list[SingleCheckResult | MultiCheckResult] | None = None,
              exec_result: list[ExecResult | MultiExecResult] | None = None,
              sub_result: list["BaseMultiResult"] | None = None,
              steps:dict[str, "MultiResult | dict"] | None = None,
              **meta):
        """Build a result like `BaseMultiResult.count`, plus `steps`, whose counts are added to the totals.

        A step is either a result or the fields `Result` recorded for it, e.g. `{"build": {"exec_result": [...]}}`,
        which become `cls.count(**fields)`.
        """
        steps = {
            name: step if isinstance(step, BaseMultiResult) else cls.count(**step)
            for name, step in (steps or {}).items()
        }
        base = BaseMultiResult.count(checks, exec_result, sub_result, **meta)
        counts = CountingProbe()
        for element in (base, *steps.values()):
            counts.add(element)

        return cls(
            success=counts.success,
            failed=counts.failed,
            warning=counts.warning,
            skipped=counts.skipped,
            queued=counts.queued,
            num=counts.num,
            meta=base.meta,
            checks=base.checks, exec_result=base.exec_result, sub_result=base.sub_result, steps=steps,
        )

    def dump(self, _super:bool=True):
        """`BaseMultiResult.dump()` plus each step's dump under its name."""
        return {**super().dump(_super), "steps": {name: step.dump() for name, step in self.steps.items()}}

class MultiExecResult(BaseMultiResult):
    """A `BaseMultiResult` for several execs; adds nothing yet."""

    ...
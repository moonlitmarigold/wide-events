from enum import StrEnum, auto
from dataclasses import dataclass
from collections import Counter
import traceback
from typing import ClassVar


class Status(StrEnum):
    """How a check ended; a failed check marked `warning` ends as warning."""

    success = auto()
    failed = auto()
    warning = auto()
    skipped = auto()
    queued = auto()

@dataclass
class CountingProbe:
    """Mutable running totals of `num` and each `Status`, summed from `StatusCount`s."""

    success:int = 0
    failed:int = 0
    warning:int = 0
    skipped:int = 0
    queued:int = 0
    num:int = 0

    def add(self, element:"SingleStatus | StatusCount"):
        """Add `element` to these totals, in place: a `StatusCount` adds its counts, a `SingleStatus` counts as one."""
        if isinstance(element, StatusCount):
            for count in ("num", *Status):
                setattr(self, count, getattr(self, count) + getattr(element, count))
        else:
            setattr(self, element.status, getattr(self, element.status) + 1)
            self.num += 1

@dataclass(frozen=True)
class BaseResult:
    """Base for results that dump to JSON data; `result_name` tags each dump with the result's kind."""

    result_name:ClassVar[str]

    def dump(self, _super:bool=True):
        """The result as JSON data; `_super=False` leaves out `result_name`, so the fields fit back into the constructor."""
        if not _super:
            return {}
        return {"result_name":self.result_name}

    def __repr__(self) -> str: return f'{self.result_name}'

@dataclass(frozen=True)
class SingleStatus(BaseResult):
    """The status of one named check or exec."""

    result_name = "SingleStatus"
    
    name:str
    status:Status
    
    def dump(self, _super:bool=True):
        """The name and status as JSON data."""
        return {**super().dump(_super), "name":self.name, "status":str(self.status)}

    def __repr__(self) -> str: return super().__repr__() + f"({self.name}): {self.status.value}"
    
@dataclass(frozen=True)
class StatusCount(BaseResult):
    """How many results succeeded, failed, warned or were skipped, out of `num` planned."""

    result_name = "StatusCount"
    
    success:int
    failed:int
    warning:int
    skipped:int
    queued:int
    num:int
    
    @classmethod
    def count(cls, _execs:list|tuple, results:list[SingleStatus]):
        """Count `results` by status, with `num` set to the number of `_execs`."""
        counts = Counter(r.status for r in results)
        return StatusCount(
            counts[Status.success],
            counts[Status.failed],
            counts[Status.warning],
            counts[Status.skipped],
            counts[Status.queued],
            len(_execs)
        )
    
    def dump(self, _super:bool=True):
        """The counts as JSON data."""
        return {
            **super().dump(_super),
            "success":self.success,
            "failed":self.failed,
            "warning":self.warning,
            "skipped":self.skipped,
            "queued":self.queued,
            "num":self.num
        }

    @property
    def ok(self):
        """True when no result failed."""
        return self.failed == 0 and self.skipped == 0

    def __repr__(self) -> str:
        """`StatusCount(5): success=3, failed=1, warning=0, skipped=1, queued=0`, with `num` in the brackets."""
        counts = ", ".join(f"{status.value}={getattr(self, status.value)}" for status in Status)
        return super().__repr__() + f"({self.num}): {counts}"
    
@dataclass(frozen=True)
class ExceptionResult(BaseResult):
    """The type and formatted traceback of a raised exception, or None for both."""

    result_name = "ExceptionResult"

    exception: str | None
    traceback: list[str] | None

    @classmethod
    def from_exception(cls, exc: Exception):
        """A failed result with the type and traceback of `exc`."""
        snapshot = traceback.TracebackException.from_exception(exc)
        return cls(snapshot.exc_type_str, [l for l in snapshot.format()])

    def dump(self, _super:bool=True):
        """The exception type and traceback as JSON data."""
        return {**super().dump(_super), "exception":self.exception, "traceback":self.traceback}

    def __repr__(self) -> str:
        """`ExceptionResult: ValueError: disk gone`, the traceback's last line; `ExceptionResult: None` without one."""
        last_line = self.traceback[-1].strip() if self.traceback else None
        return super().__repr__() + f": {last_line}"

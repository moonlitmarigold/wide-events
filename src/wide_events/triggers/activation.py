import warnings
from contextlib import contextmanager
from dataclasses import dataclass

from .errors import TriggerWarning
from .registry import ActiveTriggers, TriggerNamespace, TriggerRegister


@dataclass(frozen=True)
class TriggerActivation:

    namespace: TriggerNamespace
    # the trigger name started with `exception=` when the block raises
    on_exception: str | None = None
    exception_raise: bool = True

    # a generator context manager doubles as a decorator and builds a fresh generator per call
    @contextmanager
    def active(self):
        opened = None if ActiveTriggers.is_init() else ActiveTriggers.init()
        active = ActiveTriggers.get()
        if self.namespace.name in active:
            warnings.warn(
                f"Namespace {self.namespace.name!r} is already active; the inner activation is ignored and the "
                f"outer one handles its triggers.",
                TriggerWarning, stacklevel=3,
            )
            yield
            return
        active[self.namespace.name] = {}
        try:
            yield
        except Exception as exc:
            if self.on_exception is not None:
                TriggerRegister.start_trigger(self.namespace, self.on_exception, exception=exc)
            if self.exception_raise:
                raise
        finally:
            del active[self.namespace.name]
            if opened is not None:
                opened.drop()


def activate_trigger(namespace:TriggerNamespace, on_exception:str | None = None, exception_raise:bool = True):
    return TriggerActivation(namespace, on_exception, exception_raise).active()

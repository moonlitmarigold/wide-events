from contextlib import contextmanager
from dataclasses import dataclass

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
        outer = ActiveTriggers.get() or {}
        # a fresh context per run: a nested activation of the same namespace gets its own factory instances, and
        # the outer ones are back once it ends. The other active namespaces stay active inside it
        opened = ActiveTriggers.init()
        ActiveTriggers.get().update({**outer, self.namespace.name: {}})
        try:
            yield
        except Exception as exc:
            if self.on_exception is not None:
                TriggerRegister.start_trigger(self.namespace, self.on_exception, exception=exc)
            if self.exception_raise:
                raise
        finally:
            opened.drop()


def activate_trigger(namespace:TriggerNamespace, on_exception:str | None = None, exception_raise:bool = True):
    return TriggerActivation(namespace, on_exception, exception_raise).active()

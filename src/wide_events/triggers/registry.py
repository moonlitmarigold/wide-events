import logging
import warnings
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any

from ..context import ContextDict
from ..context.ids import uuid4_hex
from ..event import LogContext, Result, ResultContext, record_checks_active
from ..results import MultiCheckResult, SingleCheckResult
from .errors import DuplicateTriggerClass, TriggerNotActive, TriggerWarning, UnknownNamespaceError, UnknownTriggerError

logger = logging.getLogger(__name__)

MARKS_ATTR = "__trigger_marks__"

# {namespace name: NamespaceTriggers}; filled at import time, when the trigger classes are defined
TriggerContext = ContextDict.new("trigger_context")
# {namespace name: {factory class name: created trigger}} for each namespace whose activation is running
ActiveTriggers = ContextDict.new("active_triggers")


class Position(IntEnum):

    try_first = 0
    normal = 1
    try_last = 2

    @classmethod
    def of(cls, try_first:bool, try_last:bool) -> "Position":
        if try_first and try_last:
            raise ValueError("A trigger can be try_first or try_last, not both.")
        if try_first:
            return cls.try_first
        if try_last:
            return cls.try_last
        return cls.normal


@dataclass(frozen=True)
class TriggerMark:

    namespace: "TriggerNamespace"
    position: Position = Position.normal

    def __call__(self, func):
        # on the plain function, so the mark is found under @staticmethod / @classmethod in either decorator order
        target = getattr(func, "__func__", func)
        target.__dict__.setdefault(MARKS_ATTR, []).append(self)
        return func

    @staticmethod
    def of(attr) -> list["TriggerMark"]:
        return getattr(getattr(attr, "__func__", attr), MARKS_ATTR, [])


@dataclass(frozen=True)
class TriggerEntry:

    trigger_cls: type
    func_name: str
    condition_name: str | None
    position: Position
    factory: type | None = None

    @property
    def name(self) -> str:
        return f"{self.trigger_cls.__name__}.{self.func_name}"

    @property
    def is_factory(self) -> bool:
        return self.factory is not None

    def target(self, instances:dict[str, Any]):
        if self.factory is None:
            return self.trigger_cls
        # created on first use, so an activation that never fires the factory's triggers never builds it
        if self.factory.__name__ not in instances:
            created = self.factory().create()
            if not isinstance(created, self.trigger_cls):
                raise TypeError(
                    f"{self.factory.__name__}.create() returned {type(created).__name__}, "
                    f"expected its resulting_class {self.trigger_cls.__name__}."
                )
            instances[self.factory.__name__] = created
        return instances[self.factory.__name__]

    def run(self, kwargs:dict[str, Any], instances:dict[str, Any]) -> SingleCheckResult:
        args = self.trigger_cls.args
        missing = [arg for arg in args if arg not in kwargs]
        if missing:
            logger.warning("Trigger %s: arguments %s are not in kwargs %s", self.name, missing, list(kwargs))
            return SingleCheckResult.failed(self.name)
        call_kwargs = {arg: kwargs[arg] for arg in args}
        try:
            target = self.target(instances)
            if self.condition_name and not getattr(target, self.condition_name)(**call_kwargs):
                return SingleCheckResult.failed(self.name)
            getattr(target, self.func_name)(**call_kwargs)
        except Exception as exc:
            result = SingleCheckResult.from_exception(self.name, exc)
            if LogContext.is_init():
                LogContext.update({"trigger_errors": [result.dump()]}, append_lists=True)
            return result
        return SingleCheckResult.success(self.name)

    def dump(self) -> dict[str, Any]:
        class_name = self.trigger_cls.__name__
        return {
            "condition": f"{class_name}.{self.condition_name}" if self.condition_name else None,
            "func": self.name,
            "class": class_name,
            "factory": self.factory.__name__ if self.factory else None,
            "position": self.position.name,
            "is_factory": self.is_factory,
        }


@dataclass
class TriggerSlot:

    triggers: list[TriggerEntry] = field(default_factory=list)
    factory_classes: dict[str, type] = field(default_factory=dict)
    resolved_order: tuple[int, ...] | None = None

    def add(self, entry:TriggerEntry):
        self.triggers.append(entry)
        if entry.factory is not None:
            self.factory_classes[entry.factory.__name__] = entry.factory

    def resolve(self):
        # sorted() is stable: triggers with the same position keep their registration order
        self.resolved_order = tuple(sorted(range(len(self.triggers)), key=lambda i: self.triggers[i].position))

    def ordered(self) -> list[TriggerEntry]:
        return [self.triggers[i] for i in self.resolved_order]

    def dump(self) -> dict[str, Any]:
        return {
            "triggers": [entry.dump() for entry in self.triggers],
            "factory_classes": {name: f"{cls.__module__}.{cls.__qualname__}" for name, cls in self.factory_classes.items()},
            "resolved_order": list(self.resolved_order) if self.resolved_order is not None else None,
        }


@dataclass
class NamespaceTriggers:

    name: str
    slots: dict[str, TriggerSlot] = field(default_factory=dict)
    classes: dict[str, type] = field(default_factory=dict)
    locked: bool = False

    def add(self, trigger_name:str, entry:TriggerEntry):
        if self.locked:
            # a warning, not an error: a stray import after the first start only adds triggers nobody planned for
            warnings.warn(
                f"{entry.name} registered for {trigger_name!r} after namespace {self.name!r} resolved its order; "
                f"it is ignored. Import trigger classes before the first start_trigger.",
                TriggerWarning, stacklevel=4,
            )
            return
        for cls in (entry.trigger_cls, entry.factory):
            if cls is not None:
                self._claim(cls)
        self.slots.setdefault(trigger_name, TriggerSlot()).add(entry)

    def _claim(self, cls:type):
        registered = self.classes.setdefault(cls.__name__, cls)
        if registered is not cls:
            raise DuplicateTriggerClass(self.name, cls.__name__, registered, cls)

    def resolve(self):
        for slot in self.slots.values():
            slot.resolve()
        self.locked = True

    def slot(self, trigger_name:str) -> TriggerSlot:
        if trigger_name not in self.slots:
            raise UnknownTriggerError(self.name, trigger_name, self.slots)
        return self.slots[trigger_name]

    def dump(self) -> dict[str, Any]:
        return {trigger_name: slot.dump() for trigger_name, slot in self.slots.items()}


@dataclass(frozen=True)
class TriggerNamespace:

    name: str

    def __call__(self, func=None, /, *, try_first:bool=False, try_last:bool=False):
        mark = TriggerMark(self, Position.of(try_first, try_last))
        return mark if func is None else mark(func)

    @property
    def triggers(self) -> NamespaceTriggers:
        return TriggerRegister.namespace_triggers(self.name)


class TriggerRegister:

    @staticmethod
    def registry() -> dict[str, NamespaceTriggers]:
        if not TriggerContext.is_init():
            # never dropped: the registry lives as long as the context it was opened in
            TriggerContext.init()
        return TriggerContext.get()

    @classmethod
    def new_namespace(cls, name:str) -> TriggerNamespace:
        if not isinstance(name, str) or not name:
            raise ValueError(f"A trigger namespace needs a non-empty str name (got {name!r}).")
        cls.registry().setdefault(name, NamespaceTriggers(name))
        return TriggerNamespace(name)

    @classmethod
    def new_uuid_namespace(cls) -> TriggerNamespace:
        return cls.new_namespace(uuid4_hex())

    @classmethod
    def namespace_triggers(cls, name:str) -> NamespaceTriggers:
        registry = cls.registry()
        if name not in registry:
            raise UnknownNamespaceError(name, registry)
        return registry[name]

    @classmethod
    def start_trigger(cls, namespace:TriggerNamespace, trigger_name:str, /, **kwargs) -> MultiCheckResult:
        triggers = namespace.triggers
        active = ActiveTriggers.get()
        if active is None or namespace.name not in active:
            raise TriggerNotActive(namespace.name)
        if not triggers.locked:
            triggers.resolve()
        entries = triggers.slot(trigger_name).ordered()
        results = [entry.run(kwargs, active[namespace.name]) for entry in entries]
        result = MultiCheckResult.count(entries, results)
        if record_checks_active.get() and ResultContext.is_init():
            Result.set(checks=[result])
        return result

    @classmethod
    def dump(cls) -> dict[str, Any]:
        return {name: triggers.dump() for name, triggers in cls.registry().items()}

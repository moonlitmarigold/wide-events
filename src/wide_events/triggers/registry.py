import inspect
import logging
import warnings
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Callable, Sequence

from ..context import ContextDict
from ..context.ids import uuid4_hex
from ..event import Result, ResultContext, record_checks_active
from ..results import MultiCheckResult, SingleCheckResult
from .errors import (DuplicateTriggerClass, TriggerNotActive, TriggerWarning, UnknownNamespaceError,
                     UnknownTriggerClassError, UnknownTriggerError)

logger = logging.getLogger(__name__)

MARKS_ATTR = "__trigger_marks__"
ARGS_ATTR = "__trigger_args__"

# {namespace name: NamespaceTriggers}; filled at import time, when the trigger classes are defined. A plain dict, not
# a context: a ContextVar starts empty in every new thread, so no trigger would be known there
TRIGGER_REGISTRY: dict[str, "NamespaceTriggers"] = {}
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
class RequiredArgs:

    names: tuple[str, ...]

    def __post_init__(self):
        invalid = [name for name in self.names if not (isinstance(name, str) and name.isidentifier())]
        if invalid:
            raise TypeError(f"require_args takes argument names as str identifiers (got {invalid}).")
        if len(set(self.names)) != len(self.names):
            raise ValueError(f"require_args got a name twice: {self.names}.")

    def __call__(self, target):
        # on a class: the default of its triggers, inherited by subclasses
        if isinstance(target, type):
            setattr(target, ARGS_ATTR, self.names)
            return target
        # on the plain function, so it is found under @staticmethod / @classmethod in either decorator order
        func = getattr(target, "__func__", target)
        try:
            inspect.signature(func).bind_partial(**dict.fromkeys(self.names))
        except TypeError as exc:
            raise TypeError(f"{func.__qualname__} cannot take the required args {self.names}: {exc}") from None
        func.__dict__[ARGS_ATTR] = self.names
        return target

    @staticmethod
    def of(attr) -> tuple[str, ...] | None:
        return getattr(getattr(attr, "__func__", attr), ARGS_ATTR, None)


def require_args(*names:str) -> RequiredArgs:
    return RequiredArgs(names)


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

    # read per run, not at registration: a class decorator is applied after __init_subclass__ registered the trigger
    def required_args(self) -> tuple[str, ...]:
        own = RequiredArgs.of(getattr(self.trigger_cls, self.func_name))
        if own is not None:
            return own
        return RequiredArgs.of(self.trigger_cls) or ()

    def condition_args(self, trigger_args:tuple[str, ...]) -> tuple[str, ...]:
        if self.condition_name is None:
            return ()
        own = RequiredArgs.of(getattr(self.trigger_cls, self.condition_name))
        return trigger_args if own is None else own

    def run(self, kwargs:dict[str, Any], instances:dict[str, Any]) -> SingleCheckResult:
        args = self.required_args()
        condition_args = self.condition_args(args)
        missing = [arg for arg in dict.fromkeys((*args, *condition_args)) if arg not in kwargs]
        if missing:
            logger.warning("Trigger %s: arguments %s are not in kwargs %s", self.name, missing, list(kwargs))
            return SingleCheckResult.failed(self.name)
        try:
            target = self.target(instances)
            if self.condition_name and not getattr(target, self.condition_name)(
                    **{arg: kwargs[arg] for arg in condition_args}):
                return SingleCheckResult.failed(self.name)
            getattr(target, self.func_name)(**{arg: kwargs[arg] for arg in args})
        except Exception as exc:
            result = SingleCheckResult.from_exception(self.name, exc)
            error_context = self.trigger_cls.error_context
            if error_context.is_init():
                error_context.update({"trigger_errors": [result.dump()]}, append_lists=True)
            return result
        return SingleCheckResult.success(self.name)

    def dump(self) -> dict[str, Any]:
        class_name = self.trigger_cls.__name__
        return {
            "condition": f"{class_name}.{self.condition_name}" if self.condition_name else None,
            "func": self.name,
            "args": list(self.required_args()),
            "class": class_name,
            "factory": self.factory.__name__ if self.factory else None,
            "position": self.position.name,
            "is_factory": self.is_factory,
        }


# the trigger class names that run, in this order; None runs every trigger class of the namespace
Order = tuple[str, ...] | None


@dataclass
class TriggerSlot:

    triggers: list[TriggerEntry] = field(default_factory=list)
    factory_classes: dict[str, type] = field(default_factory=dict)
    # {order: indices into triggers}, resolved the first time a start uses that order
    resolved: dict[Order, tuple[int, ...]] = field(default_factory=dict)

    def add(self, entry:TriggerEntry):
        self.triggers.append(entry)
        if entry.factory is not None:
            self.factory_classes[entry.factory.__name__] = entry.factory

    def resolve(self, order:Order):
        indices = range(len(self.triggers))
        if order is None:
            # sorted() is stable: triggers with the same position keep their registration order
            self.resolved[order] = tuple(sorted(indices, key=lambda i: self.triggers[i].position))
            return
        rank = {name: index for index, name in enumerate(order)}
        listed = [i for i in indices if self.triggers[i].trigger_cls.__name__ in rank]
        # the position first, so try_first / try_last still hold inside the order
        self.resolved[order] = tuple(
            sorted(listed, key=lambda i: (self.triggers[i].position, rank[self.triggers[i].trigger_cls.__name__]))
        )

    def ordered(self, order:Order) -> list[TriggerEntry]:
        return [self.triggers[i] for i in self.resolved[order]]

    def dump(self) -> dict[str, Any]:
        return {
            "triggers": [entry.dump() for entry in self.triggers],
            "factory_classes": {name: f"{cls.__module__}.{cls.__qualname__}" for name, cls in self.factory_classes.items()},
            "resolved_orders": [
                {"order": list(order) if order is not None else None, "indices": list(indices)}
                for order, indices in self.resolved.items()
            ],
        }


@dataclass
class NamespaceTriggers:

    name: str
    # the trigger class names that run, in this order, or a callable that returns them on each start (e.g. from the
    # active Settings); None runs every trigger class
    order: Sequence[str] | Callable[[], Sequence[str]] | None = None
    # the trigger names the namespace accepts, so a typo fails at registration; empty accepts any
    trigger_names: tuple[str, ...] = ()
    # write each start's MultiCheckResult to `checks` of the ResultContext while check recording is on
    record_checks: bool = True
    slots: dict[str, TriggerSlot] = field(default_factory=dict)
    classes: dict[str, type] = field(default_factory=dict)
    locked: bool = False

    def __post_init__(self):
        for trigger_name in self.trigger_names:
            self.slots.setdefault(trigger_name, TriggerSlot())

    def add(self, trigger_name:str, entry:TriggerEntry):
        if self.trigger_names and trigger_name not in self.trigger_names:
            raise UnknownTriggerError(self.name, trigger_name, self.trigger_names)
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

    # the names an order can list: the trigger classes, not the factories that create them
    def trigger_classes(self) -> list[str]:
        return list(dict.fromkeys(entry.trigger_cls.__name__ for slot in self.slots.values() for entry in slot.triggers))

    def current_order(self) -> Order:
        order = self.order() if callable(self.order) else self.order
        return None if order is None else tuple(order)

    def check_order(self, order:Order):
        if order is None:
            return
        known = self.trigger_classes()
        unknown = [name for name in order if name not in known]
        if unknown:
            raise UnknownTriggerClassError(self.name, unknown, known)

    # the first start locks the namespace; each new order is checked and resolved once
    def entries(self, trigger_name:str) -> list[TriggerEntry]:
        slot = self.slot(trigger_name)
        self.locked = True
        order = self.current_order()
        if order not in slot.resolved:
            self.check_order(order)
            slot.resolve(order)
        return slot.ordered(order)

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
        return TRIGGER_REGISTRY

    @classmethod
    def new_namespace(cls, name:str, *, order:Sequence[str] | Callable[[], Sequence[str]] | None = None,
                      trigger_names:Sequence[str] = (), record_checks:bool = True) -> TriggerNamespace:
        if not isinstance(name, str) or not name:
            raise ValueError(f"A trigger namespace needs a non-empty str name (got {name!r}).")
        if isinstance(order, str) or isinstance(trigger_names, str):
            raise TypeError(f"order and trigger_names of namespace {name!r} must be sequences of names, not a str.")
        registry = cls.registry()
        options = (order, tuple(trigger_names), record_checks)
        if name not in registry:
            registry[name] = NamespaceTriggers(name, *options)
        elif options != (None, (), True):
            raise ValueError(
                f"Namespace {name!r} already exists; its options are set by the new_namespace call that creates it."
            )
        return TriggerNamespace(name)

    @classmethod
    def new_uuid_namespace(cls, **options) -> TriggerNamespace:
        return cls.new_namespace(uuid4_hex(), **options)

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
        entries = triggers.entries(trigger_name)
        results = [entry.run(kwargs, active[namespace.name]) for entry in entries]
        result = MultiCheckResult.count(entries, results)
        if triggers.record_checks and record_checks_active.get() and ResultContext.is_init():
            Result.set(checks=[result])
        return result

    @classmethod
    def dump(cls) -> dict[str, Any]:
        return {name: triggers.dump() for name, triggers in cls.registry().items()}

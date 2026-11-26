import inspect
from abc import ABC, abstractmethod
from typing import Callable, ClassVar, Iterator

from ..context import ContextDict
from ..event import LogContext
from .registry import TriggerEntry, TriggerMark, TriggerNamespace, require_args

_STATIC = (staticmethod, classmethod)


# The keyword arguments of start_trigger a trigger receives come from @require_args: on the trigger itself, else on
# its class, else none. A condition gets its own @require_args, else the ones of the trigger it guards. A missing
# argument fails the trigger.
class BaseTrigger:

    # where a raising trigger is appended as `trigger_errors`, if that context is open
    error_context: ClassVar[type[ContextDict]] = LogContext
    # the fallback condition for every trigger of the class without its own `condition_{trigger_name}`
    condition: ClassVar[Callable | None] = None
    abstract: ClassVar[bool] = True

    def __init_subclass__(cls, abstract:bool=False, **kwargs):
        super().__init_subclass__(**kwargs)
        cls.abstract = abstract
        if abstract:
            return
        for name, marks in cls._marked_triggers():
            cls._check_static(name, "trigger")
            condition = cls.condition_for(name)
            if condition is not None:
                cls._check_static(condition, "condition")
            for mark in marks:
                mark.namespace.triggers.add(name, TriggerEntry(cls, name, condition, mark.position))

    @classmethod
    def _marked_triggers(cls) -> Iterator[tuple[str, list[TriggerMark]]]:
        names = dict.fromkeys(name for klass in cls.__mro__ for name in vars(klass))
        for name in names:
            marks = TriggerMark.of(inspect.getattr_static(cls, name))
            if not marks:
                continue
            owner = next(klass for klass in cls.__mro__ if name in vars(klass))
            # inherited triggers come only from abstract bases; a concrete parent already registered them for itself
            if owner is cls or vars(owner).get("abstract", False):
                yield name, marks

    @classmethod
    def _check_static(cls, name:str, kind:str):
        if not isinstance(inspect.getattr_static(cls, name), _STATIC):
            raise TypeError(
                f"{cls.__name__}.{name} is the {kind} of a static trigger, so it must be a staticmethod or "
                f"classmethod. Triggers that need an instance come from a TriggerFactory."
            )

    @classmethod
    def condition_for(cls, trigger_name:str) -> str | None:
        specific = f"condition_{trigger_name}"
        if hasattr(cls, specific):
            return specific
        if cls.condition is not None:
            return "condition"
        return None


@require_args("exception")
class ExceptionTrigger(BaseTrigger, abstract=True):

    exception: ClassVar[type[BaseException]] = Exception

    # its own args, so a subclass trigger that requires more still gets a working condition
    @require_args("exception")
    @classmethod
    def condition(cls, exception:BaseException) -> bool:
        return isinstance(exception, cls.exception)


class TriggerFactory(ABC):

    # the names of the trigger methods on `resulting_class`
    sub_triggers: ClassVar[tuple[str, ...]]
    resulting_class: ClassVar[type[BaseTrigger]]
    # the namespace, or a positioned mark like `namespace(try_first=True)`
    register: ClassVar[TriggerNamespace | TriggerMark]
    abstract: ClassVar[bool] = True

    def __init_subclass__(cls, abstract:bool=False, **kwargs):
        super().__init_subclass__(**kwargs)
        cls.abstract = abstract
        if abstract:
            return
        mark = cls._mark()
        result_cls = cls.resulting_class
        for name in cls.sub_triggers:
            if not callable(getattr(result_cls, name, None)):
                raise TypeError(
                    f"{cls.__name__}.sub_triggers names {name!r}, which is no method of {result_cls.__name__}."
                )
            entry = TriggerEntry(result_cls, name, result_cls.condition_for(name), mark.position, factory=cls)
            mark.namespace.triggers.add(name, entry)

    @classmethod
    def _mark(cls) -> TriggerMark:
        missing = [attr for attr in ("sub_triggers", "resulting_class", "register") if not hasattr(cls, attr)]
        if missing:
            raise TypeError(f"{cls.__name__} must define {missing} or pass abstract=True.")
        if not (isinstance(cls.resulting_class, type) and issubclass(cls.resulting_class, BaseTrigger)):
            raise TypeError(f"{cls.__name__}.resulting_class must be a BaseTrigger subclass (got {cls.resulting_class!r}).")
        if isinstance(cls.sub_triggers, str):
            raise TypeError(f"{cls.__name__}.sub_triggers must be a tuple of names (got the str {cls.sub_triggers!r}).")
        if isinstance(cls.register, TriggerMark):
            return cls.register
        if isinstance(cls.register, TriggerNamespace):
            return TriggerMark(cls.register)
        raise TypeError(
            f"{cls.__name__}.register must be a namespace from TriggerRegister.new_namespace() or a mark like "
            f"namespace(try_first=True) (got {cls.register!r})."
        )

    @abstractmethod
    def create(self) -> BaseTrigger:
        ...

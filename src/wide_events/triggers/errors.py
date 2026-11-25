from typing import Iterable


class TriggerWarning(UserWarning):
    ...


class UnknownTriggerError(KeyError):

    def __init__(self, namespace:str, trigger_name:str, known:Iterable[str]):
        self.namespace = namespace
        self.trigger_name = trigger_name
        super().__init__(
            f"No trigger {trigger_name!r} in namespace {namespace!r}. Known triggers: {sorted(known)}"
        )

    # KeyError quotes its message; show it as written
    def __str__(self) -> str:
        return self.args[0]


class UnknownNamespaceError(UnknownTriggerError):

    def __init__(self, namespace:str, known:Iterable[str]):
        self.namespace = namespace
        KeyError.__init__(
            self,
            f"No trigger namespace {namespace!r} in this context. Known namespaces: {sorted(known)}. "
            f"Create it with TriggerRegister.new_namespace({namespace!r})."
        )


class TriggerNotActive(RuntimeError):

    def __init__(self, namespace:str):
        self.namespace = namespace
        super().__init__(
            f"Namespace {namespace!r} is not active. Start its triggers inside "
            f"@activate_trigger(namespace) or `with activate_trigger(namespace):`."
        )


class DuplicateTriggerClass(ValueError):

    def __init__(self, namespace:str, name:str, registered:type, incoming:type):
        super().__init__(
            f"Namespace {namespace!r} already has a trigger class named {name!r} "
            f"({registered.__module__}.{registered.__qualname__}); {incoming.__module__}.{incoming.__qualname__} "
            f"needs another class name, as the class name is the trigger's id."
        )

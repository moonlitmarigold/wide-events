# Triggers

Very similar to Hooks/Collectors and might replace them in the future if the concept prevails

```python

from wide_events import trigger

class SampleError(ValueError):
    
    def __init__(self, *args: object):
        super.__init__("Sample Exception")

@trigger
def sample_function():
    raise SampleError()

sample_function()
# Expected: On the SampleError the Trigger gets triggerd and does something, e.g. reset a Directory
```

Importance: Triggers on different queus like Exceptions or plain str names

Features:
- Context based State
- Dynamic registration 
- Triggers saved in context
- de-central (like Plugin Managers) vs central ? (open-question) 

```python
from wide_events import BaseTriggers, TriggerException, register_trigger

class TestTriggers(BaseTriggers):

    @register_trigger
    def on_start(self):
        pass
    
    def condition_on_start(self): # This gets auto added before the on_start is used, Below uses the Exception as a condition
        pass

class TestTriggerException(TriggerException):

    exception:ValueError
    namespace:Any # // wrapper register function like @register_trigger

    def __call__(self, *args, **kwargs):
        pass
```

```python
# Differenciate between Static and Factory
from wide_events import register_trigger
from typing import Callable

class StaticTrigger:
    
    @register_trigger
    def on_start(self):
        ... # Do something repeating, e.g. inject version number
    
class TriggerFactory:
    
    sub_triggers:tuple[str] # Name of the triggers on the class being created
    resulting_class:type
    register:Callable = register_trigger
    
    
    def create(self):
        return StaticTrigger() # With args

    
```

# Conclusion from the fist drafts
1. No Context Based State. Triggers that need state come from factory.
2. Decentral as TriggerFactory needs a starting point, but not all Factories can be used for the same application

```python
# sample use
from wide_events import TriggerRegister, activate_trigger

sample_trigger_register = TriggerRegister.new_namespace("namespace") # -> used to register triggers that listen to "namespace"
sample_trigger_register2 = TriggerRegister.new_uuid_namespace()

@activate_trigger(sample_trigger_register) # Also possible through a "with" statement
def sample_func():
    do_something()
    
    TriggerRegister.start_trigger(sample_trigger_register, "trigger_name")
    
    raise ValueError # -> Caught by Trigger Event
```

# Under the hood
There need to be a few strict guidelines to make this work

Basic Structure of the Main Trigger Context
```json
{
  "namespace1": {
    "trigger_name": {
      "triggers": [
        {
          "condition": "Class.callable",
          "func": "Class.callable",
          "class": "ClassName",
          "position": "try_first",
          "is_factory": false
        },
        {
          "condition": "callable_name",
          "func": "callable_name",
          "class": "ClassName",
          "factory": "FactoryClassName",
          "position": null,
          "is_factory": true
        }
      ],
      "factory_classes": {
        "FactoryClassName": "not_init_class"
      },
      "resolved_order": ["index_1", "index_5", "index_3"]
    }
            
  }
}
```
The structure itself is very clean and straightforward, as it can be easily implemented with our own EventBlocks.
Each trigger class is identified by its unique class name, and its position in the order comes from the register
decorator, so the BaseTrigger itself needs no id or order fields:

```python
class BaseTrigger:
    ... # identified by cls.__name__

class VersionTrigger(BaseTrigger):

    @register_trigger(try_first=True) # runs before the triggers without a position
    @classmethod
    def on_start(cls):
        ...
```
The previous drafts draw the following basic algorithm for the core components:

### TriggerRegistery
- handles creation of new namespaces and triggers
- keeps the registry in a plain module-level dict, not a context, so triggers are known in every thread
- starts triggers based on the namespaces
- `new_namespace(name, order=..., trigger_names=..., record_checks=...)`, options set once at creation:
  - `order`: the trigger class names that run, in that order (a factory's triggers by their class name), or a
    callable returning them, read on each start (e.g. from the active Settings). Each order is checked against the
    namespace's classes and resolved the first time it is used; `try_first` / `try_last` still hold inside it
  - `trigger_names`: the trigger names the namespace accepts, so a typo fails at registration
  - `record_checks`: whether the starts are written to the result's `checks`

### BaseTrigger
- identified by its class name, which has to be unique
- checks and defines args similar to the checks
- What condition and the trigger receive as arguments is defined with `@require_args("name", ...)`: on the trigger
(static or the method of a factory's class), else on its class as the default. A condition takes its own
`@require_args`, else the ones of the trigger it guards. The names are checked against the signature when decorated

### @register_trigger 
- register_trigger is just a sample name, as it can different for each trigger registery
- is depended on the namespace given by the registery (register_signature = TriggerRegister.new_namespace(namespace))
- takes `try_first` / `try_last`: `try_first` triggers run before the ones without a position, `try_last` after them;
  the resolved order follows these positions
- Static:
  - writes the data by collecting the function and then checking the "condition_{trigger_name}" attribute on the class
  - Note: Each trigger from a class is saved seperately, call is saved as "class.func" and should be static or classmethodes
- Factory:
  - looks at the class, that will be created by the factory and insert the triggers into the context using the parent
  class name and follows the same conditions as the static with looking for conditions, but also saves with the according
  tag and the name of the parent class
  - the parent class will be init and placed in its spot inside the context
- ExtraClasses:
  - like the exception sample from earlier, that just has its condition defined by a parent class
- Lock once the order is resolved -> warning (if an error, any accidential imports or similar would made the list of 
trigger/classes bigger without use case and thus only require an warning)

### @activate_trigger
- creates a fresh context of factory instances for each run and restores the outer one after it, so a nested
  activation (even of the same namespace) keeps its own instances; the other active namespaces stay active
- wraps the whole function in an try/expect and raise, similar to the log_event
- Starting a trigger:
  - if not already happend: resolves the order, future uses depend on the now resolved order
  - each gets called, static can be called directly, factory reference classes are only init if the respective trigger needs it
  - whole triggers are saved as a multicheckresult and saved to result (for now placeholder)
  - errors are saved to the log_event as already implement by previous version of the collectors, otherwise just be silent
  - if any error in the trigger, remaining ones may execute as normal
- delete the current context
- Takes arguments like "on_exception" which will run a Trigger by its name, or "exception_raise" that will decide if the
exception actually raises
- from same namespaces: each activation fires its own triggers, `on_exception` included
- unknown trigger_name: error (Custom Error)

### Difference to pluggy based system
- no lifecycle by default, as the system itself should be very versatile, although a BaseWideEventTrigger can define base args
and triggers that are reusable by the Child Classes (abstract system like with event blocks)
 
import logging

from .context import ContextList
from .event import (BlockAlreadyAttached, ContextBlock, EventBlock, StatefulEventBlock, ExceptionEvent,
                    HookErrorEvent, LogContext, LogEvent, TimerEventBlock)
from .checks import Checks, InlineCheck
from .results import MultiCheckResult, SingleCheckResult, Status
from .settings import DEFAULT_COLLECTORS, DEFAULT_LOGGING, LoggerNames, Settings
# registers the built-in collectors in the namespaces of `settings`, before any event starts them
from . import collectors
from .recorder import log_event
from .triggers import BaseTrigger, ExceptionTrigger, TriggerFactory, TriggerRegister, activate_trigger, require_args

__all__ = [
    "BaseTrigger", "BlockAlreadyAttached", "Checks", "ContextBlock", "ContextList", "DEFAULT_COLLECTORS",
    "DEFAULT_LOGGING", "EventBlock", "ExceptionEvent", "ExceptionTrigger", "HookErrorEvent", "InlineCheck",
    "LogContext", "LogEvent", "LoggerNames", "MultiCheckResult", "SingleCheckResult", "Settings",
    "StatefulEventBlock", "Status", "TimerEventBlock", "TriggerFactory", "TriggerRegister", "activate_trigger",
    "log_event", "require_args",
]

# a library stays silent until the app configures logging, e.g. with Settings().apply()
logging.getLogger("wide_events").addHandler(logging.NullHandler())

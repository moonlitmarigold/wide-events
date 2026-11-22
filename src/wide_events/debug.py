import logging
from typing import Any, Callable

DEFAULT_DEBUG_LOGGER = "wide_events.debug"

# `Settings.apply()` hands its `debug_logger_name` down through `use_logger`, so this module needs nothing from the
# package and every layer can import it. Whether debug output shows is left to the logging config, not cached here:
# a cache taken before `apply()` would keep debug off for the rest of the run.
_logger_name = DEFAULT_DEBUG_LOGGER


def use_logger(name:str):
    """Make `debug()` and `debug_exec()` write to the logger `name`."""
    global _logger_name
    _logger_name = name


def debug(data:Any):
    """Log `data` on the debug logger at DEBUG."""
    logging.getLogger(_logger_name).debug(data)


def debug_exec(call:Callable[[], Any]):
    """Log `call()` on the debug logger at DEBUG; `call` only runs when debug output is on."""
    logger = logging.getLogger(_logger_name)
    if logger.isEnabledFor(logging.DEBUG):
        logger.debug(call())

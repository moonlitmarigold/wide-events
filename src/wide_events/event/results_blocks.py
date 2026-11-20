from .blocks import EventBlock
from .contexts import ResultContext

class CheckResultBlock(EventBlock, abstract=False):
    """Block that appends its fields to the `checks` list of the current `ResultContext`."""

    namespace = "checks"
    append_list = True

    _context_event = ResultContext

class ExecResult(EventBlock, abstract=False):
    """Block that appends its fields to the `exec_result` list of the current `ResultContext`."""

    namespace = "exec_result"
    append_list = True

    _context_event = ResultContext

class SubResult(EventBlock, abstract=False):
    """Block that appends its fields to the `sub_result` list of the current `ResultContext`."""

    namespace = "sub_result"
    append_list = True

    _context_event = ResultContext

class Result(EventBlock, abstract=False):
    """Block that writes its fields at the top level of the current `ResultContext`, extending lists already there."""

    namespace = "result"
    append_list = True
    use_namespace_on_write = False

    _context_event = ResultContext
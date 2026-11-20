from .blocks import EventBlock
from .contexts import ResultContext

class CheckResultBlock(EventBlock, abstract=False):

    namespace = "checks"
    append_list = True

    _context_event = ResultContext

class ExecResult(EventBlock, abstract=False):

    namespace = "exec_result"
    append_list = True

    _context_event = ResultContext

class SubResult(EventBlock, abstract=False):

    namespace = "sub_result"
    append_list = True

    _context_event = ResultContext

class Result(EventBlock, abstract=False):

    namespace = "result"
    append_list = True
    use_namespace_on_write = False

    _context_event = ResultContext
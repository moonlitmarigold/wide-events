import re
from collections.abc import Iterable
from dataclasses import dataclass
from time import perf_counter
from typing import Any, ClassVar, Self

from rich.text import Text

from ..terminal import Terminal
from .formats import Count, Duration


class SummaryLine:
    """A finished phase in one dim line: `Resolved 10 packages in 15ms`.

    Input: `SummaryLine("Resolved {%n} packages in {%t}", n=10, t=Duration(0.015))`
    Build: `{%name}` -> `values[name]`. An int is a count: it and the word after it are bold, and that noun agrees
    with it (`{%n} packages` with n=1 -> `1 package`, see `Count.from_plural`). Anything else is written as `str()`.
    """

    placeholder: ClassVar[re.Pattern] = re.compile(r"\{%(?P<name>\w+)\}(?:(?P<space>\s+)(?P<noun>\w+))?")
    style: ClassVar[str] = "dim"

    def __init__(self, template: str, **values: Any):
        self.template = template
        self.values = values

    def names(self) -> list[str]:
        """The placeholder names of the template, in order."""
        return [match["name"] for match in self.placeholder.finditer(self.template)]

    def text(self) -> Text:
        """The line with the values filled in."""
        missing = [name for name in self.names() if name not in self.values]
        if missing:
            raise KeyError(f"{self.template!r} has no value for {missing}; it got {list(self.values)}")
        line = Text(style=self.style)
        end = 0
        for match in self.placeholder.finditer(self.template):
            line.append(self.template[end:match.start()])
            line.append_text(self.value(match))
            end = match.end()
        line.append(self.template[end:])
        return line

    def value(self, match: re.Match) -> Text:
        """The text of one placeholder, with the noun after it when that belongs to the value."""
        value = self.values[match["name"]]
        noun = f"{match['space']}{match['noun']}" if match["noun"] else ""
        if isinstance(value, int) and not isinstance(value, bool) and match["noun"]:
            return Text(str(Count.from_plural(value, match["noun"])), style="bold")
        return Text(str(value)) + Text(noun)

    def print(self):
        """Print the line on `Terminal.console`."""
        Terminal.console.print(self.text())


class SummaryTimer(SummaryLine):
    """A `SummaryLine` that counts and times a block, and prints when the block ends without an exception.

    ```python
    with SummaryTimer("Resolved {%n} packages in {%t}", counter=("n",)) as summary:
        summary.n += 1
    ```
    Build: each counter is an attribute that starts at 0; `timer` names the placeholder of the elapsed time.
    """

    def __init__(self, template: str, counter: Iterable[str] = (), timer: str = "t", **values: Any):
        super().__init__(template, **values)
        self.counters = tuple(counter)
        self.timer = timer
        taken = [name for name in self.counters if hasattr(self, name)]
        if taken:
            raise ValueError(f"counters {taken} would hide attributes of {type(self).__name__}; rename them")
        for name in self.counters:
            setattr(self, name, 0)
        self.started: float | None = None

    def __enter__(self) -> Self:
        self.started = perf_counter()
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc is None:
            self.values[self.timer] = Duration(perf_counter() - self.started)
            self.values.update({name: getattr(self, name) for name in self.counters})
            self.print()
        return False


class InfoLine(SummaryLine):
    """A plain sentence with the values you might copy in cyan: `Using CPython {%version}` ->
    `Using CPython 3.13.5`. `dim=True` dims the whole line, for context the user didn't ask for."""

    def __init__(self, template: str, dim: bool = False, **values: Any):
        super().__init__(template, **values)
        self.dim = dim

    @property
    def style(self) -> str:
        return "dim" if self.dim else ""

    def value(self, match: re.Match) -> Text:
        noun = f"{match['space']}{match['noun']}" if match["noun"] else ""
        return Text.assemble((str(self.values[match["name"]]), "cyan"), noun)


def summary_line(template: str, **values: Any):
    """Print `SummaryLine(template, **values)`: `summary_line("Resolved {%n} packages", n=44)`."""
    SummaryLine(template, **values).print()


def summary_line_timer(template: str, counter: Iterable[str] = (), timer: str = "t", **values: Any) -> SummaryTimer:
    """A `SummaryTimer`, to use as `with summary_line_timer("Resolved {%n} packages in {%t}", counter=("n",)) as s:`."""
    return SummaryTimer(template, counter, timer, **values)


def info_line(template: str, dim: bool = False, **values: Any):
    """Print `InfoLine(template, dim, **values)`: `info_line("Using CPython {%version}", version="3.13.5")`."""
    InfoLine(template, dim, **values).print()


@dataclass(frozen=True)
class ChangeList:
    """What changed, one line per item, sorted by name: ` + certifi==2026.10.23`, ` ~ demo==0.1.0`, ` - rich==15.0.0`.

    The marker's color carries the meaning; the name is bold and the rest of the item (`==version`, `(from …)`) dim.
    """

    add: tuple[str, ...] = ()
    changed: tuple[str, ...] = ()
    remove: tuple[str, ...] = ()

    # in this order for the same name: the old one goes, the new one comes
    markers: ClassVar[tuple[tuple[str, str, str], ...]] = (
        ("remove", "-", "red"), ("add", "+", "green"), ("changed", "~", "yellow"),
    )
    name_pattern: ClassVar[re.Pattern] = re.compile(r"[^\s=<>!~@(\[;]+")

    def items(self) -> list[tuple[str, str, str, str]]:
        """`[(name, rest, marker, style)]`, sorted by name; `certifi==1.0` -> name `certifi`, rest `==1.0`."""
        items = []
        for rank, (field_name, marker, style) in enumerate(self.markers):
            for item in getattr(self, field_name):
                match = self.name_pattern.match(item)
                name = match.group() if match else item
                items.append((name.lower(), rank, name, item[len(name):], marker, style))
        return [(name, rest, marker, style) for _, _, name, rest, marker, style in sorted(items)]

    def lines(self) -> list[Text]:
        return [Text(" ") + Text(marker, style=style) + Text(" ") + Text(name, style="bold") + Text(rest, style="dim")
                for name, rest, marker, style in self.items()]

    def print(self):
        """Print the lines on `Terminal.console`."""
        for line in self.lines():
            Terminal.console.print(line)


@dataclass(frozen=True)
class ActionLine:
    """A slow action on one item, cargo style, with the verb right-aligned in 11 columns:
    `      Built demo @ file:///home/user/demo`. A running verb is bold cyan, a finished one bold green."""

    verb: str
    subject: str
    source: str | None = None
    done: bool = True

    verb_width: ClassVar[int] = 11

    def text(self) -> Text:
        line = Text.assemble((self.verb.rjust(self.verb_width), "bold green" if self.done else "bold cyan"),
                             f" {self.subject}")
        if self.source is not None:
            line.append(f" @ {self.source}", style="dim")
        return line

    def print(self):
        """Print the line on `Terminal.console`; it stays on screen."""
        Terminal.console.print(self.text())


def file_operation(text: str, source: str | None = None, done: bool = True):
    """Print an `ActionLine`; the first word of `text` is the verb: `file_operation("Wrote demo", source="out/")`."""
    verb, _, subject = text.partition(" ")
    ActionLine(verb, subject, source, done).print()

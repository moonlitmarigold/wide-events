from collections.abc import Mapping, Sequence
from typing import Any, ClassVar

from rich.text import Text

from ..terminal import Terminal


class DictTree:
    """A nested dict as a plain tree, for stdout:

    Input: `{"demo v0.1.0": {"requests v2.34.2": {"certifi v2026.10.23": None}}, "python": "3.13"}`
    ```text
    demo v0.1.0
    └── requests v2.34.2
        └── certifi v2026.10.23
    python: 3.13
    ```
    Build: a key with a dict (or list) is a branch; a key with None or an empty dict is a leaf; a key with any other
    value is the leaf `key: value`. A list's items are its children.
    """

    branch: ClassVar[tuple[str, str]] = ("├── ", "│   ")
    last: ClassVar[tuple[str, str]] = ("└── ", "    ")

    def __init__(self, data: Mapping[str, Any]):
        self.data = data

    def lines(self) -> list[str]:
        return [line for key, value in self.data.items() for line in self.node(key, value, "", None)]

    def node(self, key: Any, value: Any, prefix: str, guides: tuple[str, str] | None) -> list[str]:
        """The node `key` and its children; `guides` is None for a root."""
        head, indent = guides or ("", "")
        children = self.children(value)
        if children is None:
            label = str(key) if value is None or value == {} else f"{key}: {value}"
            return [prefix + head + label]
        lines = [prefix + head + str(key)]
        for index, (child_key, child_value) in enumerate(children):
            child_guides = self.last if index == len(children) - 1 else self.branch
            lines += self.node(child_key, child_value, prefix + indent, child_guides)
        return lines

    @staticmethod
    def children(value: Any) -> list[tuple[Any, Any]] | None:
        """`[(key, value)]` of a branch, or None for a leaf; a list item without a key is `(item, None)`."""
        if isinstance(value, Mapping) and value:
            return list(value.items())
        if isinstance(value, Sequence) and not isinstance(value, str) and value:
            return [next(iter(item.items())) if isinstance(item, Mapping) and len(item) == 1 else (item, None)
                    for item in value]
        return None

    def print(self):
        """Print the tree on `Terminal.output` (stdout)."""
        for line in self.lines():
            Terminal.output.print(Text(line))


def display_tree(data: Mapping[str, Any]):
    """Print `data` as a `DictTree` on stdout."""
    DictTree(data).print()


class Table:
    """Listings for stdout: a two-column list and a table without borders."""

    @staticmethod
    def two_column_list(*pairs: tuple[Any, Any]):
        """`key    value` per pair, the key padded to the longest one plus 4, the value in cyan. A value
        `python3 -> python3.14` keeps the arrow plain."""
        width = max((len(str(key)) for key, _ in pairs), default=0) + 4
        for key, value in pairs:
            line = Text(str(key).ljust(width))
            source, arrow, target = str(value).partition(" -> ")
            line.append(source, style="cyan")
            if arrow:
                line.append(arrow)
                line.append(target, style="cyan")
            Terminal.output.print(line)

    @staticmethod
    def display(content: Sequence[Sequence[Any]], labels: Sequence[str]):
        """A header, a rule as wide as each column, and the rows, separated by one space:

        ```text
        Package         Version
        --------------- -------
        numpy           2.5.5
        ```
        """
        rows = [[str(cell) for cell in row] for row in content]
        wrong = [row for row in rows if len(row) != len(labels)]
        if wrong:
            raise ValueError(f"every row needs {len(labels)} cells, one per label {list(labels)}; got {wrong}")
        widths = [max([len(label), *(len(row[index]) for row in rows)]) for index, label in enumerate(labels)]
        for row in [list(labels), ["-" * width for width in widths], *rows]:
            Terminal.output.print(Text(" ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip()))

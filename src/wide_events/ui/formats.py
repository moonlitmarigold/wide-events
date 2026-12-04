from dataclasses import dataclass
from typing import ClassVar


@dataclass(frozen=True)
class Duration:
    """A duration in uv's format: `0.13ms` under 1 ms, `15ms` under 1 s, `1.20s` under 1 min, then `1m 05s`."""

    seconds: float

    def __str__(self) -> str:
        if self.seconds < 0.001:
            return f"{self.seconds * 1000:.2f}ms"
        if self.seconds < 1:
            return f"{self.seconds * 1000:.0f}ms"
        if self.seconds < 60:
            return f"{self.seconds:.2f}s"
        minutes, seconds = divmod(int(self.seconds), 60)
        return f"{minutes}m {seconds:02d}s"


@dataclass(frozen=True)
class ByteSize:
    """A size in binary units: `0 B`, `512 B`, `14.78 KiB`, `14.99 MiB`."""

    size: int

    units: ClassVar[tuple[str, ...]] = ("KiB", "MiB", "GiB", "TiB")

    def __str__(self) -> str:
        if self.size < 1024:
            return f"{self.size} B"
        value = float(self.size)
        for unit in self.units:
            value /= 1024
            if value < 1024:
                break
        return f"{value:.2f} {unit}"


@dataclass(frozen=True)
class Count:
    """A count with a noun that agrees with it: `Count(1, "package")` -> `1 package`, `Count(4, "package")` ->
    `4 packages`."""

    n: int
    noun: str
    plural: str | None = None

    @classmethod
    def from_plural(cls, n: int, plural: str) -> "Count":
        """`Count.from_plural(1, "packages")` -> `1 package`. Only a trailing `s` is dropped, so write irregular
        nouns with `Count(n, noun, plural)`; a word without an `s` stays as it is (`3 loaded`)."""
        return cls(n, plural.removesuffix("s"), plural)

    def __str__(self) -> str:
        if self.n == 1:
            return f"{self.n} {self.noun}"
        return f"{self.n} {self.plural or self.noun + 's'}"

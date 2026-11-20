"""Generate one API reference page per module of `src/wide_events`, and the nav for them.

Run by the mkdocs `gen-files` plugin on every build; the pages exist only in the build, not in `docs/`.
"""
from pathlib import Path

import mkdocs_gen_files

ROOT = Path(__file__).parent.parent
SRC = ROOT / "src"
PACKAGE = SRC / "wide_events"


def module_parts(path: Path) -> tuple[str, ...]:
    """`src/wide_events/context/base.py` -> `("wide_events", "context", "base")`; a package's `__init__.py` -> the
    package."""
    parts = path.relative_to(SRC).with_suffix("").parts
    return parts[:-1] if parts[-1] == "__init__" else parts


def doc_path(path: Path) -> Path:
    """The page of `path`, relative to `reference/`: `context/base.md`, or `context/index.md` for a package."""
    page = path.relative_to(PACKAGE).with_suffix(".md")
    return page.with_name("index.md") if path.name == "__init__.py" else page


def submodule_list(package_dir: Path) -> str:
    """A markdown list linking to the documented modules and subpackages directly in `package_dir`."""
    links = []
    for child in sorted(package_dir.iterdir()):
        if child.is_dir() and (child / "__init__.py").is_file():
            links.append(f"- [`{child.name}`]({child.name}/index.md)")
        elif child.suffix == ".py" and child.name != "__init__.py" and child in modules:
            links.append(f"- [`{child.stem}`]({child.stem}.md)")
    return "## Modules\n\n" + "\n".join(links) + "\n" if links else ""


modules = [
    path for path in sorted(PACKAGE.rglob("*.py"))
    # private modules stay out; so do empty placeholders, which would only give an empty page
    if (path.name == "__init__.py" or not path.name.startswith("_")) and path.read_text().strip()
]

nav = mkdocs_gen_files.Nav()

for path in modules:
    parts = module_parts(path)
    page = doc_path(path)
    identifier = ".".join(parts)

    # the nav drops the `wide_events` level: every page is under it
    nav[parts[1:] or ("Overview",)] = page.as_posix()

    content = f"# `{identifier}`\n\n::: {identifier}\n"
    # a package's __init__ mostly re-exports, so its page also points to the modules that define the names;
    # the root package is left out, the nav lists everything already
    if path.name == "__init__.py" and path.parent != PACKAGE:
        content += "\n" + submodule_list(path.parent)

    full_doc_path = Path("reference", page)
    with mkdocs_gen_files.open(full_doc_path, "w") as file:
        file.write(content)
    mkdocs_gen_files.set_edit_path(full_doc_path, path.relative_to(ROOT))

with mkdocs_gen_files.open("reference/SUMMARY.md", "w") as summary:
    summary.writelines(nav.build_literate_nav())

"""Check source docstrings for the public package, including dataclasses and protocols."""

import ast
import sys
from importlib import import_module
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "src" / "elearnkit_parser"
DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


@cache
def source(module):
    text = (ROOT / f"{module}.py").read_text(encoding="utf-8")
    return ast.parse(text), text.splitlines()


def missing_members(cls):
    seen = set()
    for base in cls.__mro__:
        if not base.__module__.startswith("elearnkit_parser."):
            continue
        tree, _ = source(base.__module__.split(".")[-1])
        definition = next(n for n in tree.body if isinstance(n, ast.ClassDef)
                          and n.name == base.__name__)
        for member in definition.body:
            if not isinstance(member, DEFINITIONS) or member.name.startswith("_"):
                continue
            if member.name not in seen and not ast.get_docstring(member):
                yield f"{cls.__name__}.{member.name}"
            seen.add(member.name)


def undocumented(module, name):
    tree, lines = source(module)
    for node in tree.body:
        if isinstance(node, DEFINITIONS) and node.name == name:
            # Generated dataclass signatures are not documentation.
            if not ast.get_docstring(node):
                yield name
            if isinstance(node, ast.ClassDef):
                owner = import_module(f"elearnkit_parser.{module}")
                yield from missing_members(getattr(owner, name))
            return
        if (isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)
                and node.target.id == name):
            comment = lines[node.lineno - 2] if node.lineno > 1 else ""
            if not comment.startswith("#:") or not comment[2:].strip():
                yield name
            return
    yield f"{module}.{name} (no source declaration found)"


def main():
    sys.path.insert(0, str(ROOT.parent))
    package, _ = source("__init__")
    imports = {
        item.asname or item.name: (node.module, item.name)
        for node in package.body if isinstance(node, ast.ImportFrom) and node.level == 1
        for item in node.names
    }
    exports = next(ast.literal_eval(node.value) for node in package.body
                   if isinstance(node, ast.Assign)
                   and any(isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets))
    if not exports or not ast.get_docstring(package):
        raise SystemExit("Require a package overview and a nonempty __all__")
    missing = [item for name in exports
               for item in undocumented(*imports.get(name, ("__init__", name)))]
    if missing:
        raise SystemExit("Missing public documentation for " + ", ".join(missing))
    print(f"Checked {len(exports)} exports and their public methods")


if __name__ == "__main__":
    main()

"""List every raw string the package uses where a named constant should stand.

    python scripts/raw_strings.py

A string is raw when it is passed to a call, compared, or used as a key. It is not when it
is the value of a constant at the top of a module or of an enum's member, a docstring, or
text for a person to read, which has a space in it. Looking an attribute up by its name
(`getattr`, `hasattr`, `setattr`) is always listed.
"""
import ast
import sys
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "sagerag"
NOT_OURS = {"vendor", "vocab", "templates"}
BY_NAME = {"getattr", "hasattr", "setattr"}


def named(tree: ast.Module) -> set[int]:
    """The strings that a constant at the top of the module, an enum's member or `__all__` names."""
    owners = [n for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign))]
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and any(ast.unparse(b).endswith("Enum") for b in node.bases):
            owners += [n for n in node.body if isinstance(n, ast.Assign)]
    return {id(part) for owner in owners for part in ast.walk(owner)}


def raw_strings(path: Path) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text())
    allowed = named(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            allowed.add(id(node.value))  # a docstring
        if isinstance(node, ast.JoinedStr):
            allowed.update(id(part) for part in node.values)  # the text of an f-string
        if isinstance(node, ast.If) and ast.unparse(node.test).startswith("__name__"):
            allowed.update(id(part) for part in ast.walk(node.test))
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in BY_NAME:
            found.append((node.lineno, ast.unparse(node)))
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in allowed:
            if any(c.isalnum() for c in node.value) and " " not in node.value.strip():
                found.append((node.lineno, repr(node.value)))
    return sorted(set(found))


def main() -> int:
    count = 0
    for path in sorted(PACKAGE.rglob("*.py")):
        if path.relative_to(PACKAGE).parts[0] not in NOT_OURS:
            for line, text in raw_strings(path):
                print(f"{path.relative_to(PACKAGE.parent)}:{line}: {text}")
                count += 1
    print(f"{count} raw strings", file=sys.stderr)
    return 1 if count else 0


if __name__ == "__main__":
    raise SystemExit(main())

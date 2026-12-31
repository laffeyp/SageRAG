"""Compare the package with the target of the first pass of the restructure.

    python scripts/compare_with_target.py

The target, `pass-1-target.json`, says which file each name of the starting commit goes to.
This lists every name that is not there yet, and every function, class or constant whose
code is no longer what it was. Docstrings are not compared, nor where a function imports
from inside this package.
"""
import ast
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "process/planning/2026-12-30-restructure/pass-1-target.json"


def names(source: str) -> dict[str, str]:
    """Each top-level name of a module, and its code without docstrings."""
    found = {}
    for node in ast.parse(source).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound = [node.name]
        elif isinstance(node, ast.Assign):
            bound = [t.id for t in node.targets if isinstance(t, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            bound = [node.target.id]
        else:
            continue
        for part in ast.walk(node):
            if isinstance(part, ast.ImportFrom) and (part.module or "").startswith("sagerag"):
                part.module, part.names = "sagerag", []
            body = getattr(part, "body", None)
            if (isinstance(part, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and body
                    and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)):
                part.body = body[1:] or [ast.Pass()]
        found.update({name: ast.dump(node) for name in bound})
    return found


def at_start(base: str) -> dict[str, dict[str, str]]:
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    files = [f for f in git("ls-tree", "--name-only", base, "sagerag/").split() if f.endswith(".py")]
    return {Path(f).stem: names(git("show", f"{base}:{f}")) for f in files}


def main() -> int:
    target = json.loads(TARGET.read_text())
    start = at_start(target["base"])
    placed, wrong = set(), []
    for file, entries in target["files"].items():
        path = ROOT / "sagerag" / file
        now = names(path.read_text()) if path.is_file() else {}
        for entry in entries:
            module, name = entry.split(".")
            for one in start[module] if name == "*" else [name]:
                placed.add((module, one))
                if one not in now:
                    wrong.append(f"{module}.{one} is not in {file}")
                elif now[one] != start[module][one]:
                    wrong.append(f"{module}.{one} in {file} is not the code it was")
    wrong += [f"{m}.{n} has no place in the target" for m, found in start.items() for n in found if (m, n) not in placed]
    print("\n".join(wrong) or "the same as the target")
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main())

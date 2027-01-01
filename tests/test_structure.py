"""The package is laid out as the plan of the restructure says."""
import ast
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "sagerag"
TREE = {
    "": {"__init__", "__main__", "document", "exceptions", "signals"},
    "inference": {"embedding", "reranking", "pruning", "captioning"},
    "ingestion": {"reader", "text", "docling", "headings", "passages", "chunking", "titles", "pdf",
                  "checking"},
    "packs": {"schema", "store", "registry"},
    "indexing": {"build", "workers", "figures", "corpus"},
    "retrieval": {"search", "candidates", "presentation", "evaluation"},
    "cli": {"parser", "commands", "repl", "display"},
    "server": {"__main__", "app", "state", "tools", "resources"},
}
AS_THEY_COME = {"vendor", "vocab", "templates"}  # code taken whole, and data


def modules():
    return [p for p in PACKAGE.rglob("*.py") if p.relative_to(PACKAGE).parts[0] not in AS_THEY_COME]


def test_the_files_are_those_of_the_plan():
    folders = {p.name for p in PACKAGE.iterdir() if p.is_dir() and p.name != "__pycache__"}
    assert folders == {f for f in TREE if f} | AS_THEY_COME
    for folder, names in TREE.items():
        assert {p.stem for p in (PACKAGE / folder).glob("*.py")} == names | {"__init__"}


def test_every_package_states_its_public_names():
    for folder in TREE:
        assert "__all__" in (PACKAGE / folder / "__init__.py").read_text()


def test_errors_are_defined_in_one_place():
    for path in modules():
        if path.name != "exceptions.py":
            classes = [n for n in ast.walk(ast.parse(path.read_text())) if isinstance(n, ast.ClassDef)]
            assert not [c.name for c in classes if any(ast.unparse(b).endswith(("Exception", "Error")) for b in c.bases)]


def test_docstrings_tell_what_a_module_does_and_not_its_history():
    for path in modules():
        doc = ast.get_docstring(ast.parse(path.read_text())) or ""
        assert doc, path
        assert not [w for w in ("sprint", "BLACKBOARD", "WORKING_AGREEMENT") if w.lower() in doc.lower()], path


def test_the_test_folders_match_the_package():
    folders = {p.name for p in (ROOT / "tests").iterdir() if p.is_dir() and p.name != "__pycache__"}
    assert folders <= {f for f in TREE if f} | {"support", "fixtures"}


def test_packages_import_only_what_they_may():
    done = subprocess.run([Path(sys.executable).with_name("lint-imports")], cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout


def run_on_the_package(tool, *command):
    """Run a checking tool from the root, as it is run by hand; skip where it is not installed."""
    pytest.importorskip(tool)
    done = subprocess.run([sys.executable, "-m", tool, *command, "sagerag"], cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr


def test_the_package_meets_the_rules_for_code():
    run_on_the_package("ruff", "check")


def test_the_package_passes_mypy():
    run_on_the_package("mypy")


def test_every_source_file_is_in_git():
    """`packs/` in .gitignore once hid `sagerag/packs/`, and a commit went out without it."""
    ignored = subprocess.run(["git", "check-ignore", *map(str, PACKAGE.rglob("*.py")), *map(str, (ROOT / "tests").rglob("*.py"))],
                             cwd=ROOT, capture_output=True, text=True)
    assert ignored.stdout == ""


def test_the_tags_are_those_of_the_vocabulary():
    from sagerag.signals import Tag, load_vocabulary
    assert set(Tag) == set(load_vocabulary().tags())


def test_nothing_is_looked_up_by_the_name_of_an_attribute():
    """`getattr(embedder, "model", None)` turns a misspelled name into None."""
    for path in modules():
        calls = [n for n in ast.walk(ast.parse(path.read_text())) if isinstance(n, ast.Call)]
        assert not [c.lineno for c in calls if ast.unparse(c.func) in ("getattr", "hasattr", "setattr")], path


def test_no_raw_strings():
    """A name, key, choice or file name is a constant at the top of its file, or an enum's member."""
    found = subprocess.run([sys.executable, "scripts/raw_strings.py"], cwd=ROOT, capture_output=True, text=True)
    assert found.stdout == ""

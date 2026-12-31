"""Which packs there are, and where each is on disk.

A pack is in `packs/<name>/`. One made by an early version, in `packs/<name>.knowledge/` or
`packs/<name>.style/`, is found and served there until it is built again; a build leaves it
alone.
"""

from __future__ import annotations

import json
from pathlib import Path

_OLD_SUFFIXES = (".knowledge", ".style")


def pack_dir(packs_root, name: str) -> Path:
    """The directory of pack `name`: `<root>/<name>`, or an older build's directory
    when only that one holds a pack.db."""
    root = Path(packs_root)
    new = root / name
    if (new / "pack.db").is_file():
        return new
    for suffix in _OLD_SUFFIXES:
        old = root / f"{name}{suffix}"
        if (old / "pack.db").is_file():
            return old
    return new


def is_built(pack_dir) -> bool:
    return (Path(pack_dir) / "pack.db").is_file() and (Path(pack_dir) / "pack.json").is_file()


def pack_name(pack_dir) -> str:
    meta = json.loads((Path(pack_dir) / "pack.json").read_text(encoding="utf-8"))
    return meta.get("name", Path(pack_dir).name)


def _built(pack_dir: Path) -> bool:
    return (pack_dir / "pack.db").is_file() and (pack_dir / "pack.json").is_file()


REGISTRY_FILE = "registry.json"


def _read_registry() -> dict:
    path = Path(REGISTRY_FILE)
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _write_registry(registry: dict) -> None:
    Path(REGISTRY_FILE).write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")

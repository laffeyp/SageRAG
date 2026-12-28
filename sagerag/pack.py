"""pack.py -- where a pack lives on disk.

A pack builds into `packs/<name>/`. Packs built before sprint 035 sit in
`packs/<name>.knowledge/` or `packs/<name>.style/`; they are found and served where
they are until the pack is built again. A build writes to `packs/<name>/` and leaves the
old one alone.
"""
from __future__ import annotations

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

"""What a pack is on disk, and reading and writing one."""

from sagerag.packs.registry import (
    PackEntry,
    PackInfo,
    is_built,
    pack_dir,
    read_registry,
    write_registry,
)
from sagerag.packs.schema import connect
from sagerag.packs.store import (
    Document,
    FoundPassage,
    IndexedSource,
    PackCounts,
    PackStore,
    Page,
    StoredSource,
    delete_stray_pictures,
    documents,
    open_page,
    remove_source,
)

__all__ = [
    "Document",
    "FoundPassage",
    "IndexedSource",
    "PackCounts",
    "PackEntry",
    "PackInfo",
    "PackStore",
    "Page",
    "StoredSource",
    "connect",
    "delete_stray_pictures",
    "documents",
    "is_built",
    "open_page",
    "pack_dir",
    "read_registry",
    "remove_source",
    "write_registry",
]

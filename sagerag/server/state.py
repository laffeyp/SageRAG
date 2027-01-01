"""What one run of the server knows: its settings, the active packs, and its counts."""

from __future__ import annotations

from pathlib import Path

from sagerag.packs.registry import (
    PACKS_FOLDER,
    PackEntry,
    is_built,
    pack_dir,
    read_registry,
)
from sagerag.packs.store import PAGE_LIMIT, documents
from sagerag.retrieval.search import LAST_TRACE, SearchModels, SearchSettings
from sagerag.signals import Emit

DOCUMENTS_SHOWN = 12  # in a tool description, per pack


class ServerState:
    """What one server run knows: its settings, the active packs, and its counts."""

    def __init__(
        self,
        emit: Emit,
        registry_path: Path,
        models: SearchModels,
        settings: SearchSettings,
        page_limit: int = PAGE_LIMIT,
        trace_path: Path | None = None,
    ) -> None:
        self.emit = emit
        self.registry_path = registry_path
        self.models = models
        self.settings = settings
        self.page_limit = page_limit
        self.pages_opened = 0  # since the last question
        self.active: list[str] = []  # packs chosen through a prompt, this session
        root = self.registry_path.resolve().parent
        self.packs_root = root / PACKS_FOLDER
        self.trace_path = trace_path or root / LAST_TRACE
        self.retrieves_served = 0

    def registry(self) -> dict[str, PackEntry]:
        return read_registry(self.registry_path)

    def pack_dir(self, name: str, registry: dict[str, PackEntry]) -> Path:
        if name not in registry:
            return self.packs_root / name  # unregistered: retrieve reports it as unanswered
        return pack_dir(self.packs_root, name)

    def built_packs(self) -> dict[str, PackEntry]:
        """name -> registry entry, for every pack that can be searched."""
        reg = self.registry()
        return {name: entry for name, entry in reg.items() if is_built(self.pack_dir(name, reg))}

    def built_pack_count(self) -> int:
        return len(self.built_packs())


def _about(state: ServerState, name: str, entry: PackEntry) -> str:
    """One line on what a pack holds: its note, if any, and its documents."""
    titles = [d.title for d in documents(state.pack_dir(name, {name: entry}))]
    listed = "; ".join(titles[:DOCUMENTS_SHOWN])
    if len(titles) > DOCUMENTS_SHOWN:
        listed += f"; and {len(titles) - DOCUMENTS_SHOWN} more"
    note = entry.label
    return f"{note}. Holds: {listed}" if note else f"Holds: {listed}"


def _names(state: ServerState) -> str:
    return ", ".join(state.built_packs()) or "none is built yet"

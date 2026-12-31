"""What one run of the server knows: its settings, the active packs, and its counts."""

from __future__ import annotations

import json
from pathlib import Path

from sagerag.packs.registry import REGISTRY_FILE, is_built, pack_dir
from sagerag.packs.store import documents

PAGE_LIMIT = 5  # pages a model may open per question: about 2,600 tokens, less than one full retrieve
DOCUMENTS_SHOWN = 12  # in a tool description, per pack


class ServerState:
    """What one server run knows: its settings, the active packs, and its counts."""

    def __init__(
        self,
        emit,
        registry_path=REGISTRY_FILE,
        embedder=None,
        trace_path=None,
        reranker=None,
        rerank_min_score=None,
        compress_min_score=None,
        compressor=None,
        template=None,
        max_sentences=None,
        top_m=8,
        page_limit=PAGE_LIMIT,
    ):
        self.emit = emit
        self.registry_path = Path(registry_path)
        self.embedder = embedder
        self.reranker = reranker
        self.rerank_min_score = rerank_min_score
        self.compress_min_score = compress_min_score
        self.compressor = compressor
        self.template = template
        self.max_sentences = max_sentences
        self.top_m = top_m
        self.page_limit = page_limit
        self.pages_opened = 0  # since the last question
        self.active: list[str] = []  # packs chosen through a prompt, this session
        root = self.registry_path.resolve().parent
        self.packs_root = root / "packs"
        self.trace_path = Path(trace_path) if trace_path else root / "last_trace.json"
        self.retrieves_served = 0

    def registry(self) -> dict:
        if not self.registry_path.is_file():
            return {}
        return json.loads(self.registry_path.read_text(encoding="utf-8"))

    def pack_dir(self, name: str, registry: dict) -> Path:
        if name not in registry:
            return self.packs_root / name  # unregistered: retrieve reports it as unanswered
        return pack_dir(self.packs_root, name)

    def built_packs(self) -> dict[str, dict]:
        """name -> registry entry, for every pack that can be searched."""
        reg = self.registry()
        return {name: entry for name, entry in reg.items() if is_built(self.pack_dir(name, reg))}

    def built_pack_count(self) -> int:
        return len(self.built_packs())


def _about(state: ServerState, name: str, entry: dict) -> str:
    """One line on what a pack holds: its note, if any, and its documents."""
    titles = [d.title for d in documents(state.pack_dir(name, {name: entry}))]
    listed = "; ".join(titles[:DOCUMENTS_SHOWN])
    if len(titles) > DOCUMENTS_SHOWN:
        listed += f"; and {len(titles) - DOCUMENTS_SHOWN} more"
    note = entry.get("label")
    return f"{note}. Holds: {listed}" if note else f"Holds: {listed}"


def _names(state: ServerState) -> str:
    return ", ".join(state.built_packs()) or "none is built yet"

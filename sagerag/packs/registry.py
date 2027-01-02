"""Which packs there are, and where each is on disk.

A pack is in `packs/<name>/`. One made by an early version, in `packs/<name>.knowledge/` or
`packs/<name>.style/`, is found and served there until it is built again; a build leaves it
alone.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

from sagerag.document import ENCODING, Structure

NAME = "name"
EMBEDDING = "embedding"
CHUNKING = "chunking"
CAPTIONS = "captions"
STRUCTURE = "structure"
RETRIEVAL = "retrieval"
BUILT_AT = "built_at"
SOURCE_COUNT = "source_count"
CHUNK_COUNT = "chunk_count"
MODEL = "model"
ADAPTER = "adapter"
DIM = "dim"
STRATEGY = "strategy"
PROFILE = "profile"
TARGET_TOKENS = "target_tokens"
OVERLAP = "overlap"
TOKENIZER = "tokenizer"
HEADING_AWARE = "heading_aware"
DENSE_K_KEY = "dense_k"
KEYWORD_K_KEY = "keyword_k"
RRF_K_KEY = "rrf_k"
TOP_M = "top_m"
LABEL = "label"

PACKS_FOLDER = "packs"
PACK_DB = "pack.db"
PACK_JSON = "pack.json"
UNFINISHED_DB = "pack.building.db"  # a new pack, until it is whole
PREVIOUS_DB = "pack.previous.db"  # the pack a rebuild replaced, kept in case it is wanted back
PREVIOUS_JSON = "pack.previous.json"
FIGURES_FOLDER = "figures"
_OLD_SUFFIXES = (".knowledge", ".style")

REGISTRY_FILE = "registry.json"
OTHER = "other"  # the one field of PackEntry that is not written under its own name

# How a search is made unless it is told otherwise. A pack records what these were.
DENSE_K = 30  # candidates by vector
KEYWORD_K = 30  # candidates by keyword
RRF_K = 60  # the constant of reciprocal rank fusion
TOP = 8  # passages returned


def pack_dir(packs_root: Path | str, name: str) -> Path:
    """The directory of pack `name`: `<root>/<name>`, or an older build's directory
    when only that one holds a pack.db."""
    root = Path(packs_root)
    new = root / name
    if (new / PACK_DB).is_file():
        return new
    for suffix in _OLD_SUFFIXES:
        old = root / f"{name}{suffix}"
        if (old / PACK_DB).is_file():
            return old
    return new


def is_built(pack_dir: Path | str) -> bool:
    return (Path(pack_dir) / PACK_DB).is_file() and (Path(pack_dir) / PACK_JSON).is_file()


@dataclass
class PackEntry:
    """One pack in the registry: the folder it is made from, and how to read it."""

    dir: str
    profile: str | None = None
    label: str | None = None
    captions: bool = False
    structure: str | None = None
    left_out: list[str] = field(default_factory=list)  # documents taken out of the pack
    other: dict[str, Any] = field(default_factory=dict)  # what an earlier version wrote, kept as it was

    @classmethod
    def from_json(cls, raw: dict[str, Any]) -> PackEntry:
        known = {f.name for f in fields(cls)} - {OTHER}
        return cls(
            **{k: v for k, v in raw.items() if k in known}, other={k: v for k, v in raw.items() if k not in known}
        )

    def to_json(self) -> dict[str, Any]:
        """What is set, and nothing for what is not."""
        written = {**self.other, **asdict(self)}
        del written[OTHER]
        return {k: v for k, v in written.items() if v not in (None, False, [])}


def read_registry(path: Path = Path(REGISTRY_FILE)) -> dict[str, PackEntry]:
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding=ENCODING))
    return {name: PackEntry.from_json(entry) for name, entry in raw.items()}


def write_registry(registry: dict[str, PackEntry], path: Path = Path(REGISTRY_FILE)) -> None:
    raw = {name: entry.to_json() for name, entry in registry.items()}
    path.write_text(json.dumps(raw, indent=2) + "\n", encoding=ENCODING)


@dataclass
class PackInfo:
    """What `pack.json` says of a pack: how it was made, and how much it holds."""

    name: str
    embedding_model: str = ""
    embedding_adapter: str | None = None
    embedding_dim: int | None = None
    profile: str | None = None
    target_tokens: int | None = None
    overlap: float | None = None  # recorded by an earlier version, whose passages overlapped; never written
    tokenizer: str | None = None
    label: str | None = None
    captions: bool = False
    structure: str = Structure.OWN  # a pack that does not say was made before there was a choice
    built_at: str = "?"
    source_count: int | None = None
    chunk_count: int | None = None

    @classmethod
    def read(cls, pack_dir: Path) -> PackInfo:
        raw = json.loads((pack_dir / PACK_JSON).read_text(encoding=ENCODING))
        embedding, chunking = raw.get(EMBEDDING, {}), raw.get(CHUNKING, {})
        return cls(
            name=raw.get(NAME, pack_dir.name),
            embedding_model=embedding.get(MODEL, ""),
            embedding_adapter=embedding.get(ADAPTER),
            embedding_dim=embedding.get(DIM),
            profile=chunking.get(PROFILE),
            target_tokens=chunking.get(TARGET_TOKENS),
            overlap=chunking.get(OVERLAP),
            tokenizer=chunking.get(TOKENIZER),
            label=raw.get(LABEL),
            captions=bool(raw.get(CAPTIONS)),
            structure=raw.get(STRUCTURE, Structure.OWN),
            built_at=raw.get(BUILT_AT, "?"),
            source_count=raw.get(SOURCE_COUNT),
            chunk_count=raw.get(CHUNK_COUNT),
        )

    def write(self, pack_dir: Path) -> None:
        raw = {
            NAME: self.name,
            **({LABEL: self.label} if self.label else {}),
            EMBEDDING: {
                MODEL: self.embedding_model,
                ADAPTER: self.embedding_adapter,
                DIM: self.embedding_dim,
            },
            CHUNKING: {
                STRATEGY: HEADING_AWARE,
                PROFILE: self.profile,
                TARGET_TOKENS: self.target_tokens,
                TOKENIZER: self.tokenizer,
            },
            CAPTIONS: self.captions,
            STRUCTURE: self.structure,
            RETRIEVAL: {DENSE_K_KEY: DENSE_K, KEYWORD_K_KEY: KEYWORD_K, RRF_K_KEY: RRF_K, TOP_M: TOP},
            BUILT_AT: self.built_at,
            SOURCE_COUNT: self.source_count,
            CHUNK_COUNT: self.chunk_count,
        }
        (pack_dir / PACK_JSON).write_text(json.dumps(raw, indent=2) + "\n", encoding=ENCODING)

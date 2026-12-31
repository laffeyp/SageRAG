"""Which packs there are, and where each is on disk.

A pack is in `packs/<name>/`. One made by an early version, in `packs/<name>.knowledge/` or
`packs/<name>.style/`, is found and served there until it is built again; a build leaves it
alone.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from sagerag.document import ENCODING, Structure

PACKS_FOLDER = "packs"
PACK_DB = "pack.db"
PACK_JSON = "pack.json"
UNFINISHED_DB = "pack.building.db"  # a new pack, until it is whole
FIGURES_FOLDER = "figures"
_OLD_SUFFIXES = (".knowledge", ".style")


def pack_dir(packs_root, name: str) -> Path:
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


def is_built(pack_dir) -> bool:
    return (Path(pack_dir) / PACK_DB).is_file() and (Path(pack_dir) / PACK_JSON).is_file()


REGISTRY_FILE = "registry.json"
OTHER = "other"  # the one field of PackEntry that is not written under its own name

# How a search is made unless it is told otherwise. A pack records what these were.
DENSE_K = 30  # candidates by vector
KEYWORD_K = 30  # candidates by keyword
RRF_K = 60  # the constant of reciprocal rank fusion
TOP = 8  # passages returned


@dataclass
class PackEntry:
    """One pack in the registry: the folder it is made from, and how to read it."""

    dir: str
    profile: str | None = None
    label: str | None = None
    captions: bool = False
    structure: str | None = None
    left_out: list[str] = field(default_factory=list)  # documents taken out of the pack
    other: dict = field(default_factory=dict)  # what an earlier version wrote, kept as it was

    @classmethod
    def from_json(cls, raw: dict) -> PackEntry:
        known = {f.name for f in fields(cls)} - {OTHER}
        return cls(
            **{k: v for k, v in raw.items() if k in known}, other={k: v for k, v in raw.items() if k not in known}
        )

    def to_json(self) -> dict:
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
    overlap: float | None = None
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
        embedding, chunking = raw.get("embedding", {}), raw.get("chunking", {})
        return cls(
            name=raw.get("name", pack_dir.name),
            embedding_model=embedding.get("model", ""),
            embedding_adapter=embedding.get("adapter"),
            embedding_dim=embedding.get("dim"),
            profile=chunking.get("profile"),
            target_tokens=chunking.get("target_tokens"),
            overlap=chunking.get("overlap"),
            tokenizer=chunking.get("tokenizer"),
            label=raw.get("label"),
            captions=bool(raw.get("captions")),
            structure=raw.get("structure", Structure.OWN),
            built_at=raw.get("built_at", "?"),
            source_count=raw.get("source_count"),
            chunk_count=raw.get("chunk_count"),
        )

    def write(self, pack_dir: Path) -> None:
        raw = {
            "name": self.name,
            **({"label": self.label} if self.label else {}),
            "embedding": {
                "model": self.embedding_model,
                "adapter": self.embedding_adapter,
                "dim": self.embedding_dim,
            },
            "chunking": {
                "strategy": "heading_aware",
                "profile": self.profile,
                "target_tokens": self.target_tokens,
                "overlap": self.overlap,
                "tokenizer": self.tokenizer,
            },
            "captions": self.captions,
            "structure": self.structure,
            "retrieval": {"dense_k": DENSE_K, "keyword_k": KEYWORD_K, "rrf_k": RRF_K, "top_m": TOP},
            "built_at": self.built_at,
            "source_count": self.source_count,
            "chunk_count": self.chunk_count,
        }
        (pack_dir / PACK_JSON).write_text(json.dumps(raw, indent=2) + "\n", encoding=ENCODING)

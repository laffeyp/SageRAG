"""Which extractor reads a file, by the file's suffix."""

from __future__ import annotations

from pathlib import Path

from sagerag.document import (
    DOCLING_SUFFIXES,
    TEXT_SUFFIXES,
    Extractor,
    ExtractResult,
    Structure,
)
from sagerag.exceptions import NoExtractor
from sagerag.ingestion.docling import DoclingExtractor
from sagerag.ingestion.text import TextExtractor


class _Dispatcher:
    """default_extractor(): routes by suffix; `engine` is the last adapter chosen."""

    def __init__(self, text: Extractor, docling: Extractor) -> None:
        self._text = text
        self._docling = docling
        self.engine = text.engine

    def _pick(self, path) -> Extractor:
        suffix = Path(path).suffix.lower()
        if suffix in TEXT_SUFFIXES:
            return self._text
        if suffix in DOCLING_SUFFIXES:
            return self._docling
        raise NoExtractor(f"no extractor for suffix {suffix!r}")

    def extract(self, path) -> ExtractResult:
        adapter = self._pick(path)
        self.engine = adapter.engine
        return adapter.extract(path)


def default_extractor(
    structure: Structure = Structure.DOCLING, model: str | None = None, max_tokens: int = 700
) -> _Dispatcher:
    """`model` and `max_tokens` size Docling's passages; see DoclingExtractor."""
    return _Dispatcher(TextExtractor(), DoclingExtractor(structure, model, max_tokens))

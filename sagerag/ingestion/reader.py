"""Which extractor reads a file, by the file's suffix."""

from __future__ import annotations

from pathlib import Path

from sagerag.document import (
    DOCLING_SUFFIXES,
    TEXT_SUFFIXES,
    Extractor,
)
from sagerag.exceptions import NoExtractorError
from sagerag.ingestion.text import TextExtractor


def default_extractor(path: Path, docling: Extractor) -> Extractor:
    """The extractor that reads `path`, by its suffix. The caller makes `docling` once and
    passes it for every file, because loading its models takes seconds."""
    suffix = path.suffix.lower()
    if suffix in TEXT_SUFFIXES:
        return TextExtractor()
    if suffix in DOCLING_SUFFIXES:
        return docling
    raise NoExtractorError(f"no extractor for suffix {suffix!r}")

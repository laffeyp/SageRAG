"""Text and Markdown files, read as they are."""

from __future__ import annotations

import re
from pathlib import Path

from sagerag.document import ENCODING, MARKDOWN_SUFFIX, Engine, ExtractResult

PARAGRAPH_BREAK = "\\n\\s*\\n"
PART_CHARS = 2500  # a source without pages is kept in parts about as long as a printed page


class TextExtractor:
    engine = Engine.TEXT

    def extract(self, path: Path) -> ExtractResult:
        text = path.read_bytes().decode(ENCODING)  # raises UnicodeDecodeError
        elements = sum(1 for line in text.splitlines() if line.strip()) or 1
        markdown = path.suffix.lower() == MARKDOWN_SUFFIX
        return ExtractResult(text, elements, 0, 0, self.engine, markdown_headings=markdown)


def split_parts(text: str) -> list[tuple[int, int, str]]:
    """(number, char_start, text) of a pageless source, cut between paragraphs into
    parts of about PART_CHARS. The parts join back into the whole text."""
    parts: list[tuple[int, int, str]] = []
    start = 0
    while start < len(text):
        end = len(text)
        if end - start > PART_CHARS * 1.5:
            near = [m.end() for m in re.finditer(PARAGRAPH_BREAK, text[start : start + PART_CHARS * 2])]
            end = start + (min(near, key=lambda e: abs(e - PART_CHARS)) if near else PART_CHARS)
        parts.append((len(parts) + 1, start, text[start:end]))
        start = end
    return parts

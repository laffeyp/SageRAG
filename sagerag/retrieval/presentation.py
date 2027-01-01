"""Passages set into a template, each with its citation.

A template is text with a `{{passages}}` marker and, if wanted, a `{{pack}}` marker. What the
passages are for is said in the template and never here.

A citation is `[n] <document> p.<page> > <section>`. A source without pages is cited by its
numbered part, `[n] <document> part 7 > <section>`, and what is not known is left out.
"""

from __future__ import annotations

import re
from importlib.resources import files
from pathlib import Path

from sagerag.document import ENCODING
from sagerag.packs.store import FoundPassage

DEFAULT_TEMPLATE = "commentary.txt"
TEMPLATES_PACKAGE = "sagerag.templates"

BLOCK_KIND = "CONTEXT"
PASSAGES_MARKER = "{{passages}}"
PACK_MARKER = "{{pack}}"
NO_RESULT = "(no relevant passage found in this pack)"
_MARKERS = re.compile(re.escape(PASSAGES_MARKER) + "|" + re.escape(PACK_MARKER))


def load_template(path: str | Path | None = None) -> str:
    """Read a template file, or the default commentary template when `path` is None.

    Raises ValueError when the file cannot be read as text or has no
    `{{passages}}` marker.
    """
    if path is None:
        return (files(TEMPLATES_PACKAGE) / DEFAULT_TEMPLATE).read_text(encoding=ENCODING)
    try:
        template = Path(path).read_text(encoding=ENCODING)
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(f"cannot read template {path}: {exc}") from exc
    if PASSAGES_MARKER not in template:
        raise ValueError(f"template {path} has no {PASSAGES_MARKER} marker")
    return template


def _provenance(passage: FoundPassage) -> str:
    cite = passage.rel_path
    if passage.page is not None:
        cite += f" p.{passage.page}"
    elif passage.part is not None:
        cite += f" part {passage.part}"
    return f"{cite} > {passage.section}" if passage.section else cite


def fill_template(passages: list[FoundPassage], template: str, *, pack_name: str = "") -> str:
    """Return `template` with one pack's passages (best first) in place.

    Both markers are replaced in one pass, so marker text inside a passage is
    left as the source wrote it.
    """
    if PASSAGES_MARKER not in template:
        raise ValueError(f"template has no {PASSAGES_MARKER} marker")
    text = "\n\n".join(f"[{n}] {_provenance(row)}\n{row.text}" for n, row in enumerate(passages, 1)) or NO_RESULT
    values = {PASSAGES_MARKER: text, PACK_MARKER: pack_name}
    return _MARKERS.sub(lambda m: values[m.group()], template)

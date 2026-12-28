"""blocks.py -- one presentation: a pack's passages filled into a template.

A template is text with a `{{passages}}` marker where the passages go and, if
wanted, a `{{pack}}` marker for the pack's name. The default is
`sagerag/templates/commentary.txt`; `--template FILE` puts the user's own file in
its place. What the passages are for -- fact, voice, comment -- is said in the
template, never here.

Each passage is a citation line and the chunk text. Citation format:
`[n] <rel_path> p.<page> > <section>`. `p.<page>` is omitted when the row's page
is None; ` > <section>` is omitted when the row has no section. A text-format
source has no pages, and is cited by its numbered part: `[n] f part 7 > S`. So the four forms are `[n] f p.4 > S`, `[n] f > S`,
`[n] f p.4`, `[n] f`. The page is the page of the chunk's first character.
"""
from __future__ import annotations

import re
from importlib.resources import files
from pathlib import Path

BLOCK_KIND = "CONTEXT"
PASSAGES_MARKER = "{{passages}}"
PACK_MARKER = "{{pack}}"
NO_RESULT = "(no relevant passage found in this pack)"

_MARKERS = re.compile(re.escape(PASSAGES_MARKER) + "|" + re.escape(PACK_MARKER))


def load_template(path=None) -> str:
    """Read a template file, or the default commentary template when `path` is None.

    Raises ValueError when the file cannot be read as text or has no
    `{{passages}}` marker.
    """
    if path is None:
        return (files("sagerag.templates") / "commentary.txt").read_text(encoding="utf-8")
    try:
        template = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(f"cannot read template {path}: {exc}") from exc
    if PASSAGES_MARKER not in template:
        raise ValueError(f"template {path} has no {PASSAGES_MARKER} marker")
    return template


def _provenance(row: dict) -> str:
    section = row.get("section")
    page = row.get("page")
    cite = row["rel_path"]
    if page is not None:
        cite += f" p.{page}"
    elif row.get("part") is not None:
        cite += f" part {row['part']}"
    return f"{cite} > {section}" if section else cite


def fill_template(passages, template: str, *, pack_name: str = "") -> str:
    """Return `template` with one pack's passages (rows in served order) in place.

    Both markers are replaced in one pass, so marker text inside a passage is
    left as the source wrote it.
    """
    if PASSAGES_MARKER not in template:
        raise ValueError(f"template has no {PASSAGES_MARKER} marker")
    text = "\n\n".join(
        f"[{n}] {_provenance(row)}\n{row['text']}" for n, row in enumerate(passages, 1)
    ) or NO_RESULT
    values = {PASSAGES_MARKER: text, PACK_MARKER: pack_name}
    return _MARKERS.sub(lambda m: values[m.group()], template)

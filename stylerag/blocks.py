"""blocks.py -- context-block assembly (spec section 5).

`build_block` turns one pack's fetched rows into the text block the server
returns, in one of two kinds:

- KNOWLEDGE_CONTEXT: header, an instruction line, then a citation line and the
  chunk text per row. Citation format: `[n] <rel_path> p.<page> > <section>`.
  `p.<page>` is omitted when the row's page is None (a text-format source has no
  pages); ` > <section>` is omitted when the row has no section. So the four
  forms are `[n] f p.4 > S`, `[n] f > S`, `[n] f p.4`, `[n] f`. The page is the
  page of the chunk's first character.
- STYLE_CONTEXT: header, an instruction line, the style profile if one exists,
  then `Examples:` with `[n] <chunk text>`.

A style pack has no generated profile yet (spec section 6 profile generation is
a later sprint). When `profile` is None or blank, the profile paragraph is
omitted and the examples are kept. No profile is ever fabricated here.
"""
from __future__ import annotations

KNOWLEDGE_CONTEXT = "KNOWLEDGE_CONTEXT"
STYLE_CONTEXT = "STYLE_CONTEXT"

KNOWLEDGE_INSTRUCTION = "Use these passages as fact. Do not assert beyond them."
STYLE_INSTRUCTION = "Match this voice. Do not use it as fact; do not copy its wording."
NO_RESULT = "(no relevant passage found in this pack)"


def _provenance(row: dict) -> str:
    section = row.get("section")
    page = row.get("page")
    cite = row["rel_path"] if page is None else f"{row['rel_path']} p.{page}"
    return f"{cite} > {section}" if section else cite


def build_block(pack_name, pack_type, rows, *, profile=None):
    """Return `(block_kind, text)` for one pack's rows (rows are dicts in fused order)."""
    if pack_type == "knowledge":
        parts = [f"{KNOWLEDGE_CONTEXT} (pack: {pack_name})", KNOWLEDGE_INSTRUCTION, ""]
        if not rows:
            parts.append(NO_RESULT)
        for n, row in enumerate(rows, 1):
            parts += [f"[{n}] {_provenance(row)}", row["text"], ""]
        return KNOWLEDGE_CONTEXT, "\n".join(parts).rstrip("\n") + "\n"
    if pack_type == "style":
        parts = [f"{STYLE_CONTEXT} (pack: {pack_name})", STYLE_INSTRUCTION, ""]
        if profile and profile.strip():
            parts += [profile.strip(), ""]
        parts.append("Examples:")
        for n, row in enumerate(rows, 1):
            parts.append(f"[{n}] {row['text']}")
        return STYLE_CONTEXT, "\n".join(parts).rstrip("\n") + "\n"
    raise ValueError(f"pack_type must be 'knowledge' or 'style', got {pack_type!r}")

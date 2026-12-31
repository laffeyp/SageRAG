"""A document divided into the passages that are stored.

`divide` puts together everything a pack stores of one document as passages. With
`structure="docling"` the document comes to it already cut by `docling_passages`, which uses
Docling's chunker and joins short sections.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, cast

import tiktoken

from sagerag.document import ChunkTokenizer, ExtractResult, Passage, PassageKind, page_at
from sagerag.ingestion.chunking import CL100K, chunk_document
from sagerag.ingestion.text import split_parts
from sagerag.ingestion.titles import (
    TitlePaths,
    _is_front_or_back,
    _page_start,
    _table_offset,
    is_contents,
    path_at,
    title_paths,
)

if TYPE_CHECKING:
    from docling_core.transforms.chunker.tokenizer.base import BaseTokenizer
    from docling_core.types.doc.document import DoclingDocument

Parts = list[tuple[int, int, str]]  # (number, char_start, text), as `split_parts` gives them

SHORT_PASSAGE = 25  # tokens; below this a passage says too little to be found or used alone
# Names of fields of Docling's serializer settings.
PARAMS_FIELD = "params"
LABELS = "labels"
TRAVERSE_PICTURES = "traverse_pictures"
INCLUDE_PICTURE_CLASSIFICATION = "include_picture_classification"


@dataclass
class Divided:
    """What one document gives a pack to store."""

    passages: list[Passage]
    pages: list[tuple[int, str]]  # pages, or numbered parts for a source without pages
    left_out: int  # contents and index passages that were dropped


def divide(
    document: ExtractResult,
    captions: list[Passage],
    *,
    target_tokens: int,
    overlap: float,
    tokenizer: ChunkTokenizer | None,
) -> Divided:
    """Divide `document`: the passages Docling cut, then the chunks of the text it did not
    cut, then `captions`, then the tables. Contents pages and back indexes are left out."""
    paths = title_paths(document.markdown, document.page_map, document.outline) if document.page_map else []
    last_page = document.pages[-1][0] if document.pages else None
    parts = [] if document.pages else split_parts(document.markdown)
    chunks = _cut_chunks(document, target_tokens=target_tokens, overlap=overlap, tokenizer=tokenizer)
    body_chunks = _body_chunks(chunks, document.page_map, paths, last_page)
    body_tables = _body_tables(document, paths, last_page)
    passages = [
        *(document.passages or []),
        *_place_chunks(body_chunks, document.page_map, paths, parts),
        *_place_captions(captions, document, paths),
        *_place_tables(body_tables, document, paths),
    ]
    pages = document.pages or [(number, text) for number, _, text in parts]
    left_out = len(chunks) - len(body_chunks) + len(document.tables) - len(body_tables) + document.left_out
    return Divided(passages, pages, left_out)


def _cut_chunks(
    document: ExtractResult, *, target_tokens: int, overlap: float, tokenizer: ChunkTokenizer | None
) -> list[Passage]:
    """The chunks of the Markdown; none when Docling has already cut the document."""
    if document.passages is not None:
        return []
    return chunk_document(
        document.markdown, target_tokens=target_tokens, overlap=overlap, markdown=True, tokenizer=tokenizer
    )


def _body_chunks(
    chunks: list[Passage], page_map: list[tuple[int, int]] | None, paths: TitlePaths, last_page: int | None
) -> list[Passage]:
    """The chunks that are neither a contents page nor a back index."""
    return [
        chunk
        for chunk in chunks
        if not _is_front_or_back(
            chunk.text, path_at(paths, chunk.char_start), page_at(page_map, chunk.char_start), last_page
        )
    ]


def _body_tables(document: ExtractResult, paths: TitlePaths, last_page: int | None) -> list[Passage]:
    """The tables that are neither a contents page nor a back index."""
    return [
        table
        for table in document.tables
        if not _is_front_or_back(table.text, path_at(paths, _table_offset(document, table)), table.page, last_page)
    ]


def _place_chunks(
    chunks: list[Passage], page_map: list[tuple[int, int]] | None, paths: TitlePaths, parts: Parts
) -> list[Passage]:
    """Each chunk with its headings, its page, and its part when there is more than one.

    Docling's headings are nearly all one level, so a source with a page map takes its
    headings from the title path. Without one, Markdown's own levels are real and are kept."""
    return [
        replace(
            chunk,
            headings=path_at(paths, chunk.char_start) if paths else chunk.headings,
            page=page_at(page_map, chunk.char_start),
            part=_part_at(parts, chunk.char_start) if len(parts) > 1 else None,
        )
        for chunk in chunks
    ]


def _part_at(parts: Parts, offset: int) -> int | None:
    return next((number for number, start, _ in reversed(parts) if start <= offset), None)


def _place_captions(captions: list[Passage], document: ExtractResult, paths: TitlePaths) -> list[Passage]:
    """Each caption under the headings of its page."""
    return [replace(caption, headings=_headings_of_page(document, paths, caption.page)) for caption in captions]


def _headings_of_page(document: ExtractResult, paths: TitlePaths, page: int | None) -> tuple[str, ...]:
    """The title path where `page` begins, or the headings of the last passage Docling cut at
    or before it."""
    if document.passages is None:
        return path_at(paths, _page_start(document, page))
    here = [p for p in document.passages if p.page is not None and p.page <= (page or 0)]
    return here[-1].headings if here else ()


def _place_tables(tables: list[Passage], document: ExtractResult, paths: TitlePaths) -> list[Passage]:
    """Each table under the title path of where it stood."""
    return [replace(table, headings=path_at(paths, _table_offset(document, table))) for table in tables]


def _chunk_tokenizer(model: str | None, max_tokens: int) -> BaseTokenizer:
    """Docling's tokenizer for the embedding model, so a passage is measured in the tokens
    that will be embedded; cl100k_base when the model has no Hugging Face tokenizer."""
    if model:
        try:
            from docling_core.transforms.chunker.tokenizer.huggingface import (
                HuggingFaceTokenizer,
            )

            return HuggingFaceTokenizer.from_pretrained(model_name=model, max_tokens=max_tokens)
        except (ImportError, OSError, RuntimeError, ValueError):
            pass  # not a Hugging Face model (an Ollama name, a stub), or its files cannot be read
    from docling_core.transforms.chunker.tokenizer.openai import OpenAITokenizer

    return OpenAITokenizer(tokenizer=tiktoken.get_encoding(CL100K), max_tokens=max_tokens)


def join_short(passages: list[Passage], tokenizer: BaseTokenizer) -> list[Passage]:
    """Join each short passage to the one before or after it, where the two belong together.

    Docling's chunker joins neighbors only under the same headings, so a one-line section
    ("Also Known As": "Policy") always stands alone. Two passages belong together when they
    share a parent heading, or when one is the text of the other's parent section. The
    joined passage falls under what they share, and each part keeps its own heading in its
    text."""
    limit = tokenizer.get_max_tokens()
    out = list(passages)
    sizes = [tokenizer.count_tokens(p.text) for p in out]

    def joined(short: int, other: int) -> Passage | None:
        mine, theirs = out[short].headings, out[other].headings
        shared = 0
        while shared < min(len(mine), len(theirs)) and mine[shared] == theirs[shared]:
            shared += 1
        belong = shared and len(mine) - shared <= 1 and (len(theirs) - shared <= 1 or shared == len(mine))
        if not belong:
            return None
        a, b = out[min(short, other)], out[max(short, other)]
        text = "\n".join("\n".join((*p.headings[shared:], p.text)) for p in (a, b))
        if tokenizer.count_tokens("\n".join((*mine[:shared], text))) > limit:
            return None
        page = a.page if a.page is not None else b.page
        return Passage(text, mine[:shared], page, a.kind if a.kind == b.kind else PassageKind.PARAGRAPH)

    i = 0
    while i < len(out):
        if sizes[i] < SHORT_PASSAGE:
            for j in sorted((j for j in (i - 1, i + 1) if 0 <= j < len(out)), key=lambda j: sizes[j]):
                both = joined(i, j)
                if both is not None:
                    i = min(i, j)
                    out[i : i + 2], sizes[i : i + 2] = [both], [tokenizer.count_tokens(both.text)]
                    break
            else:
                i += 1
        else:
            i += 1
    return out


def docling_passages(
    doc: DoclingDocument, tokenizer: BaseTokenizer, skip_pages: frozenset[int] = frozenset()
) -> tuple[list[Passage], int]:
    """Cut `doc` with Docling's HybridChunker. Returns the passages, and how many contents or
    index items were left out: what Docling labels `document_index`, what stands directly
    under a Contents heading, and what lies on `skip_pages`."""
    from docling_core.transforms.chunker.doc_chunk import DocMeta
    from docling_core.transforms.chunker.hierarchical_chunker import (
        ChunkingDocSerializer,
        ChunkingSerializerProvider,
    )
    from docling_core.transforms.chunker.hybrid_chunker import HybridChunker
    from docling_core.transforms.serializer.markdown import MarkdownTableSerializer
    from docling_core.types.doc.items.node import DocItem
    from docling_core.types.doc.labels import DocItemLabel

    # traverse_pictures keeps the words inside a picture. In a book laid out as pictures
    # (Head First Design Patterns) they are a third of the text.
    # include_picture_classification would write what kind of picture it is ("Flow chart")
    # into the text, as if the book said so.
    params = ChunkingDocSerializer.model_fields[PARAMS_FIELD].default
    labels = params.labels - {DocItemLabel.DOCUMENT_INDEX}

    class Provider(ChunkingSerializerProvider):
        def get_serializer(self, doc: DoclingDocument) -> ChunkingDocSerializer:
            return ChunkingDocSerializer(
                doc=doc,
                table_serializer=MarkdownTableSerializer(),
                params=params.model_copy(
                    update={LABELS: labels, TRAVERSE_PICTURES: True, INCLUDE_PICTURE_CLASSIFICATION: False}
                ),
            )

    # A passage of one kind of item takes its kind; a mixed one is a paragraph.
    kind_of = {
        frozenset({DocItemLabel.TABLE}): PassageKind.TABLE,
        frozenset({DocItemLabel.CODE}): PassageKind.CODE,
    }
    left_out = sum(
        isinstance(i, DocItem) and i.label == DocItemLabel.DOCUMENT_INDEX for i, _ in doc.iterate_items()
    )
    out = []
    for chunk in HybridChunker(tokenizer=tokenizer, serializer_provider=Provider()).chunk(doc):
        meta = cast(DocMeta, chunk.meta)
        items = meta.doc_items
        page = next((p.page_no for i in items for p in i.prov), None)
        headings = tuple(meta.headings or ())
        if page in skip_pages or (headings and is_contents(headings[-1])):
            left_out += 1
            continue
        kinds = {i.label for i in items}
        kind = kind_of.get(frozenset(kinds), PassageKind.PARAGRAPH)
        out.append(Passage(chunk.text, headings, page, kind))
    return join_short(out, tokenizer), left_out

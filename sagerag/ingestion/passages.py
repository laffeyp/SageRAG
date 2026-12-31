"""A Docling document cut into passages by Docling's chunker, with short sections joined."""

from __future__ import annotations

from sagerag.document import Passage, PassageKind
from sagerag.ingestion.chunking import CL100K

PARAMS_FIELD = "params"
LABELS = "labels"
TRAVERSE_PICTURES = "traverse_pictures"
INCLUDE_PICTURE_CLASSIFICATION = "include_picture_classification"


def _chunk_tokenizer(model: str | None, max_tokens: int):
    """Docling's tokenizer for the embedding model, so a passage is measured in the tokens
    that will be embedded; cl100k_base when the model has no Hugging Face tokenizer."""
    if model:
        try:
            from docling_core.transforms.chunker.tokenizer.huggingface import (
                HuggingFaceTokenizer,
            )

            return HuggingFaceTokenizer.from_pretrained(model_name=model, max_tokens=max_tokens)
        except Exception:  # not a Hugging Face model (an Ollama name, a stub)
            pass
    import tiktoken
    from docling_core.transforms.chunker.tokenizer.openai import OpenAITokenizer

    return OpenAITokenizer(tokenizer=tiktoken.get_encoding(CL100K), max_tokens=max_tokens)


SHORT_PASSAGE = 25  # tokens; below this a passage says too little to be found or used alone


def join_short(passages: list[Passage], tokenizer) -> list[Passage]:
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


def docling_passages(doc, tokenizer, skip_pages=frozenset()) -> tuple[list[Passage], int]:
    """Cut `doc` with Docling's HybridChunker. Returns the passages, and how many contents or
    index items were left out: what Docling labels `document_index`, what stands directly
    under a Contents heading, and what lies on `skip_pages`."""
    from docling_core.transforms.chunker.hierarchical_chunker import (
        ChunkingDocSerializer,
        ChunkingSerializerProvider,
    )
    from docling_core.transforms.chunker.hybrid_chunker import HybridChunker
    from docling_core.transforms.serializer.markdown import MarkdownTableSerializer
    from docling_core.types.doc import DocItemLabel

    from sagerag.ingestion.titles import is_contents

    # traverse_pictures keeps the words inside a picture. In a book laid out as pictures
    # (Head First Design Patterns) they are a third of the text.
    # include_picture_classification would write what kind of picture it is ("Flow chart")
    # into the text, as if the book said so.
    params = ChunkingDocSerializer.model_fields[PARAMS_FIELD].default
    labels = params.labels - {DocItemLabel.DOCUMENT_INDEX}

    class Provider(ChunkingSerializerProvider):
        def get_serializer(self, doc):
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
    left_out = sum(i.label == DocItemLabel.DOCUMENT_INDEX for i, _ in doc.iterate_items())
    out = []
    for chunk in HybridChunker(tokenizer=tokenizer, serializer_provider=Provider()).chunk(doc):
        items = chunk.meta.doc_items
        page = next((p.page_no for i in items for p in i.prov), None)
        headings = tuple(chunk.meta.headings or ())
        if page in skip_pages or (headings and is_contents(headings[-1])):
            left_out += 1
            continue
        kinds = {i.label for i in items}
        kind = kind_of.get(frozenset(kinds), PassageKind.PARAGRAPH)
        out.append(Passage(chunk.text, headings, page, kind))
    return join_short(out, tokenizer), left_out

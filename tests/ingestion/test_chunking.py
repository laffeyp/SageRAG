"""Tests for sagerag.ingestion.chunking (sprint 003): observation contract over returned chunks."""
from __future__ import annotations

import tiktoken

from sagerag.document import Passage
from sagerag.ingestion.chunking import chunk_document

ENC = tiktoken.get_encoding("cl100k_base")


def ntok(s: str) -> int:
    return len(ENC.encode(s))


def para(tag: str, n: int) -> str:
    """One paragraph of n short sentences, unique words per tag."""
    return " ".join(f"{tag} sentence number {i} says something plain." for i in range(n))


MD = (
    "# Architecture\n\n"
    + para("intro-a", 3) + "\n\n" + para("intro-b", 3) + "\n\n"
    + "## Principles\n\n"
    + para("prin-a", 4) + "\n\n" + para("prin-b", 4) + "\n\n" + para("prin-c", 4) + "\n"
)

PLAIN = "\n\n".join(para(f"p{i}", 4) for i in range(6))


def assert_offsets(text: str, chunks: list[Passage]) -> None:
    prev = -1
    for c in chunks:
        assert 0 <= c.char_start < c.char_end <= len(text)
        assert c.char_start >= prev
        assert text[c.char_start:c.char_end] == c.text
        prev = c.char_start


def test_heading_path_becomes_section():
    chunks = chunk_document(MD, target_tokens=60)
    sections = {c.section for c in chunks}
    assert sections == {"Architecture", "Architecture > Principles"}
    for c in chunks:
        if "prin-" in c.text:
            assert c.section == "Architecture > Principles"
        if "intro-" in c.text:
            assert c.section == "Architecture"
    # heading lines are carried in `section`, not in the text
    assert not any(c.text.lstrip().startswith("#") for c in chunks)


def test_sibling_heading_pops_stack_and_fences_hide_headings():
    md = "# A\n\n## B\n\nbody b\n\n## C\n\nbody c\n\n```\n# not a heading\n```\n"
    chunks = chunk_document(md, target_tokens=200)
    assert [c.section for c in chunks] == ["A > B", "A > C"]
    assert "# not a heading" in chunks[-1].text


def test_text_before_first_heading_has_no_section():
    chunks = chunk_document("preamble text\n\n# H\n\nbody\n", target_tokens=50)
    assert [c.section for c in chunks] == [None, "H"]


def test_no_chunk_exceeds_target_tokens():
    for target in (40, 60, 100):
        chunks = chunk_document(MD, target_tokens=target)
        assert len(chunks) > 1
        assert all(ntok(c.text) <= target for c in chunks), target


def test_overlap_between_consecutive_same_section_chunks():
    target, overlap = 100, 0.15
    chunks = chunk_document(PLAIN, target_tokens=target, overlap=overlap, markdown=False)
    assert len(chunks) >= 3
    expected = round(overlap * target)  # 15 tokens
    for a, b in zip(chunks, chunks[1:]):
        shared_chars = a.char_end - b.char_start
        assert shared_chars > 0, "chunks must overlap"
        shared_tokens = ntok(a.text[len(a.text) - shared_chars:])
        assert abs(shared_tokens - expected) <= 4, shared_tokens
        assert b.text.startswith(a.text[len(a.text) - shared_chars:])


def test_zero_overlap_chunks_do_not_overlap():
    chunks = chunk_document(PLAIN, target_tokens=100, overlap=0.0, markdown=False)
    for a, b in zip(chunks, chunks[1:]):
        assert b.char_start >= a.char_end


def test_no_overlap_across_sections():
    chunks = chunk_document(MD, target_tokens=60)
    for a, b in zip(chunks, chunks[1:]):
        if a.section != b.section:
            assert b.char_start >= a.char_end


def test_oversized_paragraph_splits_on_sentence_boundaries():
    big = para("big", 12)
    assert ntok(big) > 80
    md = f"# T\n\n{big}\n"
    chunks = chunk_document(md, target_tokens=60, overlap=0.0)
    assert len(chunks) > 1
    assert all(ntok(c.text) <= 60 for c in chunks)
    assert all(c.section == "T" for c in chunks)
    for c in chunks:
        assert c.text.startswith("big sentence number")
        assert c.text.endswith("plain.")  # cut after a full stop, never mid-sentence
    assert_offsets(md, chunks)


def test_single_overlong_sentence_splits_on_token_window():
    sentence = "word " * 300 + "end."
    chunks = chunk_document(sentence, target_tokens=50, markdown=False)
    assert len(chunks) >= 6
    assert all(ntok(c.text) <= 50 for c in chunks)
    assert_offsets(sentence, chunks)
    assert chunks[0].char_start == 0 and chunks[-1].char_end == len(sentence)


def test_plain_text_has_no_section():
    chunks = chunk_document(PLAIN, target_tokens=100, markdown=False)
    assert len(chunks) > 1
    assert all(c.section is None for c in chunks)
    assert all(ntok(c.text) <= 100 for c in chunks)


def test_markdown_false_ignores_headings():
    chunks = chunk_document("# Title\n\nbody text\n", target_tokens=50, markdown=False)
    assert len(chunks) == 1
    assert chunks[0].section is None
    assert chunks[0].text.startswith("# Title")


def test_offsets_valid_markdown_and_plain():
    for text, md in ((MD, True), (PLAIN, False)):
        assert_offsets(text, chunk_document(text, target_tokens=60, markdown=md))


def test_empty_and_whitespace_input():
    assert chunk_document("", target_tokens=50) == []
    assert chunk_document("  \n\n\t\n", target_tokens=50) == []
    assert chunk_document("# only heading\n", target_tokens=50) == []


def test_special_token_text_does_not_raise():
    chunks = chunk_document("literal <|endoftext|> inside", target_tokens=50, markdown=False)
    assert len(chunks) == 1

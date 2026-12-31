"""test_content_profiles.py (sprint 026): the chunker counts in an injected
tokenizer, and the default stays cl100k_base.

A fake tokenizer that counts one token per character forces a known character
budget, proving the injected tokenizer -- not a hard-coded cl100k -- drives the
chunk boundaries. The default path (no tokenizer) is covered for non-regression
by test_chunking.py, which calls chunk_document without a tokenizer.
"""
from sagerag.indexing.build import DEFAULT_PROFILE, PROFILES
from sagerag.ingestion.chunking import chunk_document


class CharTokenizer:
    """One token per character; char_starts is every character offset."""

    name = "one-char"

    def count(self, text: str) -> int:
        return len(text)

    def char_starts(self, text: str) -> list[int]:
        return list(range(len(text)))


def test_injected_tokenizer_drives_boundaries():
    text = "# Heading\n\n" + "word " * 60  # one long paragraph, no sentence breaks
    chunks = chunk_document(text, target_tokens=20, overlap=0.0, tokenizer=CharTokenizer())
    assert chunks
    # counted one-token-per-char, so no chunk exceeds the 20-char budget
    assert all(len(c.text) <= 20 for c in chunks)


def test_smaller_budget_makes_more_chunks():
    text = "# Heading\n\n" + "word " * 60
    few = chunk_document(text, target_tokens=60, overlap=0.0, tokenizer=CharTokenizer())
    many = chunk_document(text, target_tokens=20, overlap=0.0, tokenizer=CharTokenizer())
    assert len(many) > len(few)


def test_profiles_table_is_well_formed():
    assert DEFAULT_PROFILE in PROFILES
    for name, p in PROFILES.items():
        assert p["target"] >= 1 and 0 <= p["overlap"] < 1

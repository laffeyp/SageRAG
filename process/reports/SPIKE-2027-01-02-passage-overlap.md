# Overlap between passages

*2027-01-02. Code at `23f3ae3`. Script: `eval/passage_sizes.py`. Results: `eval/passage_sizes-books.json`, `eval/passage_sizes-code.json`.*

**Question.** Passages of text files repeated the last 15% of the one before. Does that help a search find the answer?

**Method.** The same text was cut with and without overlap, built into a pack, and asked the same questions by the real search (30 candidates from each index, reranked). Two counts: the answer is in the first five passages, and the answer is in the first 2,500 tokens returned. A sign test compares the two ways question by question.

- `sw-arch`: ten software books, 176 questions, cut by SageRAG's own chunker so that overlap could apply
- `writing-focus`: three books on writing, 25 questions
- code: 298,459 tokens of Python's standard library, 300 questions

**Result.**

| Text, passage size | First five: 15% / none | First 2,500 tokens: 15% / none | Gained and lost without overlap | p |
|---|---|---|---|---|
| `sw-arch`, 700 | 47.7% / 50.0% | 51.7% / 54.0% | 5 and 1 | 0.22 |
| `sw-arch`, 400 | 44.9% / 44.9% | 52.8% / 55.1% | 5 and 5 | 1.00 |
| `writing-focus`, 400 | 64.0% / 64.0% | 68.0% / 64.0% | 1 and 1 | 1.00 |
| code, 200 | 71.3% / 72.7% | 88.0% / 89.0% | 24 and 20 | 0.65 |

Gained, lost and p are for the first five. Overlap also stored more passages: 1% more on `sw-arch` at 700, 18% more on `writing-focus`, 14% more on code.

**Conclusion.** No difference in any of the four. Overlap was removed (sprint 075). This agrees with Bennani and Moslonka, 2026 (arXiv 2601.14123), who found the same with a different retriever.

**Limits.** `sw-arch` hardly overlapped at 700 tokens, because most sections are shorter than that; it is a weak test there. PDFs never had overlap in normal use, since Docling cuts them.

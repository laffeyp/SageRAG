# The core against best practice

*2027-01-01. Third of the directions of 2026-12-30. No code is changed by this document.*

Each choice in how SageRAG cuts a book and searches a pack was looked up in the original paper or the official documentation, and compared with the code. Nothing was tuned. The project's own numbers below were measured earlier, other than the word counts and search times, which are read from the packs as they stand.

## Result

The design is the settled one: vector and keyword search together, merged by rank, then reranked. The parts are used as their documentation says, with one exception (item 3). Four things should change.

| | Choice | Verdict |
|---|---|---|
| 1 | Keyword search matches exact word forms only | **Change:** add stemming |
| 2 | In a source file, a comment is taken for a heading | **Change:** a fault |
| 3 | Through Ollama, a query gets no instruction | **Change:** a fault |
| 4 | Passages overlap by 15% | **Remove:** does nothing for PDFs, no good evidence for it |
| 5 | Passage size: 700, 400 and 200 tokens | Keep 700 and 400; 200 has no sound source |
| 6 | Rank merging with the constant 60 | Keep |
| 7 | 30 candidates from each search, 30 reranked, 8 returned | Keep |
| 8 | Common words dropped from a keyword query | Keep; correct the comment |
| 9 | Qwen3-Embedding-0.6B | Keep; one newer model is worth a trial |
| 10 | bge-reranker-v2-m3 | Keep |
| 11 | XProvence for `--compress` | Keep; two small points |
| 12 | `--sentences` | Keep as a length cap; no source found |
| 13 | SQLite and sqlite-vec | Keep |
| 14 | Docling's chunker, with the title path before each passage | Keep |

## To change

**1. Stemming.** `fts_chunks` uses FTS5's default tokenizer, which matches a word only in the form it is typed. In the `pdfs` pack, `dependency` finds 514 passages and misses 524 that have only `dependencies`; `refactor` finds 300 and misses 1,103. Stemming is the usual treatment for English text. FTS5 has it built in, as `porter`. Over the 15 BEIR collections it raised BM25's nDCG@10 from 38.4 to 39.7 on average, and lowered it on 2 [1]. That is a small gain, and smaller still behind a vector search and a reranker. It costs one option in `schema.py`. The index can be made again from the text already in the pack, with no book read and nothing embedded; the schema version must not force a full rebuild for it. Porter is for English only [2].

**2. Comments as headings.** `.py`, `.sh` and `.rb` files are read as Markdown, so `# open the file first` becomes a section title and leaves the passage's text. `chunk_document` already takes `markdown=False`; the build never passes it. It should, for every text file but `.md`.

**3. The query instruction through Ollama.** Qwen's card says every query must come with an instruction and documents must not [3]. `SentenceTransformerEmbedder` does this. `OllamaEmbedder` sends the bare query, so a pack built with `--embed ollama:qwen3-embedding` is searched against the model card's advice. Qwen puts the loss at 1% to 5%. The default setup is not affected.

**4. Overlap.** Docling's chunker has no overlap, so for a PDF, EPUB, Word or HTML file the 15% is never applied, though `pack.json` says it is. It reaches only text files. The figure comes from an NVIDIA test, where 15% did best of 10, 15 and 20 on one set of questions at one passage size; the post gives no margin and calls it "not a full-grid search" [4]. A study made to test overlap found no measurable gain from 10% to 20%, and up to a quarter more passages to store [5]. That study used a sparse retriever, so it is good evidence and not proof. Remove the setting and the code for it.

## To keep

**5. Passage size.** No size is best everywhere. NVIDIA found 256 to 1,024 tokens close together, and 128 and 2,048 worse [4]; a large study of eight methods found that the best depends on the model, the text and the measure, and that costly methods rarely beat simple ones [6]. Our 700 is a ceiling: Docling cuts at headings first, and half the passages of `sw-arch` have 256 tokens or fewer. 400 for prose is inside the range. (Tested on 2027-01-02, and 200 is right: see `process/reports/SPIKE-2027-01-02-passage-size-code.md`. What follows was written before that.) **The 200 for code is not sound.** Its source was a vendor's blog, and the record of 2026-12-10 says that code is "split on definition boundaries", which was never built. Until someone packs source code, leave it and say in the help what it does.

**6. The constant 60.** From the paper that introduced the method: 60 was "near-optimal, but … the choice was not critical" [7]. It was found by merging 30 systems, not two. A later paper on exactly our case, one keyword and one vector list, found the constant does matter: 5 beat 60 on 8 of 9 collections, 7 of them significantly, by 0.008 nDCG on average, and a weighted sum of scores beat both [8]. In SageRAG the reranker then reorders what was merged, so the constant only decides which passages are cut before it. Scoring the whole merged list instead left recall at five unchanged in December (`eval/sweep.json`). Not worth changing. It would matter to someone who runs with no reranker.

**7. The numbers of candidates.** December's sweep of 30, 60 and 100 gave the same recall at five on `sw-arch`. Rerankers, bge-reranker-v2-m3 among them, get worse when given very many passages [9]. 30 is on the safe side.

**8. Common words.** Dropping them changed the BEIR average by 0.1 [1]. It is harmless and shortens the query. The comment in `candidates.py` says they pull in unrelated passages, which overstates it: BM25 already gives a word found everywhere almost no weight.

**9. The embedding model.** It is used as the card says: the instruction before a query, none before a document, vectors of length one. The instruction earns its place: with vectors alone, the answer was in the first ten for 49% of questions with it and 38% without. One newer model of the same size, vector length and context is Microsoft's `harrier-oss-v1-0.6b`, MIT licensed. Its model card reports 69.0 on multilingual MTEB [10]; Qwen reports 64.3 for ours [11]. Both are self-reported, for many languages, on a public test that models are trained towards. That is a reason to try it on the 201 questions, and no reason to switch.

**10. The reranker.** On English BEIR, Jina's paper puts bge-reranker-v2-m3 at 56.5 and Qwen3-Reranker-0.6B at 56.3 [12]. Qwen's own paper puts Qwen's far ahead. There is no case for a change. I read Jina's figures in a search summary, not in the paper.

**11. The sentence pruner.** Used as intended, with the title path so that it knows what the passage is about. Two points. Its card says a title is used only with `always_select_title=True`; its code uses one either way, and can return it as part of the shortened passage, where a reader could take it for the book's text. The model card gives a floor of 0.3 for light pruning and 0.7 for heavy. Its license is non-commercial, as SageRAG's is.

**12. `--sentences`.** It keeps the sentences the reranker scores highest. The reranker was trained on passages, and `pruning.py` itself says that its scores follow the wording of the query and not the answer. I found no source for using it so. As a length cap it does what it says. `--compress` is the sound way to keep what matters.

**13. Storage.** sqlite-vec compares the query with every vector. Its author means it for thousands to hundreds of thousands of vectors, and measured 87 ms on 500,000 [13]. The largest pack here has 47,066 and takes 35 ms. An approximate index would add a part to maintain and lose accuracy, for nothing. It is before version 1 and its author warns of breaking changes, so its version should stay pinned, as it is.

**14. Cutting and titles.** `HybridChunker` with the embedding model's own tokenizer is what Docling recommends, and it offers the headings as text to embed with the passage [14]. SageRAG adds the book's title.

## Not checked

Docling's own reading of pages, tables and scans. The vision model's captions, which are off by default. The MCP server's wording to a model.

## Sources

Papers and official documents, read directly unless said otherwise. Two are a vendor writing about its own trade, marked *vendor*.

1. Lù, *BM25S*, 2024, table 2. https://arxiv.org/abs/2407.03618
2. SQLite, *FTS5*, sections 4.3.3 and 5.1.1. https://www.sqlite.org/fts5.html
3. Qwen, model card of Qwen3-Embedding-0.6B. https://huggingface.co/Qwen/Qwen3-Embedding-0.6B
4. NVIDIA, *Finding the best chunking strategy*, 2025, *vendor*. https://developer.nvidia.com/blog/finding-the-best-chunking-strategy-for-accurate-ai-responses/
5. Bennani and Moslonka, 2026. https://arxiv.org/abs/2601.14123
6. Caspari et al., *When Is Complex Chunking Worth It?*, 2026, abstract. https://arxiv.org/abs/2608.16586
7. Cormack, Clarke and Büttcher, *Reciprocal Rank Fusion*, SIGIR 2009. https://plg.uwaterloo.ca/~gvcormac/cormacksigir09-rrf.pdf
8. Bruch, Gai and Ingber, *An Analysis of Fusion Functions for Hybrid Retrieval*, 2023, table 3. https://arxiv.org/abs/2210.11934 (the authors worked at Pinecone, which sells vector search)
9. Jacob et al., *Drowning in Documents*, 2025, abstract and introduction. https://arxiv.org/abs/2411.11767
10. Microsoft, model card of harrier-oss-v1-0.6b, *vendor*. https://huggingface.co/microsoft/harrier-oss-v1-0.6b
11. Zhang et al., *Qwen3 Embedding*, 2025. https://arxiv.org/abs/2506.05176
12. Jina AI, *jina-reranker-v3*, 2025, from a search summary. https://arxiv.org/abs/2509.25085
13. Garcia, *sqlite-vec v0.1.0*, 2024. https://alexgarcia.xyz/blog/2024/sqlite-vec-stable-release/index.html
14. Docling, *Chunking*. https://docling-project.github.io/docling/concepts/chunking/

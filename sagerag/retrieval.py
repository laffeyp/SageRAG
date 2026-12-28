"""retrieval.py -- the `retrieve` operation (spec section 5).

For each pack dir: embed the query with the pack's own model, dense KNN over
`vec_chunks`, bm25 keyword search over `fts_chunks`, Reciprocal Rank Fusion of
the two ranked lists, fetch the kept chunks, fill them into the template, one
block per pack (sagerag/blocks.py), and overwrite `last_trace.json`.

Verified query forms (WORKING_AGREEMENT.md): dense is `WHERE embedding MATCH ?
ORDER BY distance LIMIT ?`; keyword is `WHERE fts_chunks MATCH ? ORDER BY
bm25(fts_chunks) LIMIT ?` over a query rewritten by `fts_query` (each token
quoted, joined with OR) so hyphens, quotes, and FTS operators cannot raise.

Signals (all in vocabulary 0.6): QUERY_RECEIVED; per pack QUERY_EMBEDDED (or
QUERY_EMBED_FAILED), DENSE_RANKED, KEYWORD_RANKED, RESULTS_FUSED,
CONTEXT_BLOCK_BUILT; QUERY_UNANSWERED when no named pack is built (the run's
terminal, no RETRIEVE_COMPLETE); otherwise RETRIEVE_COMPLETE.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

import sqlite_vec

from sagerag.blocks import BLOCK_KIND, fill_template, load_template
from sagerag.compression import cap_sentences
from sagerag.embedding import OllamaEmbedder, SentenceTransformerEmbedder
from sagerag.schema import connect

_TOKEN_RE = re.compile(r"\w+", re.UNICODE)

# Common English words carry no retrieval signal; ORing them into the FTS match
# pulls in any chunk that happens to share one, which RRF then floats. Dropped
# before building the match. (unicode61, the FTS5 default tokenizer on
# fts_chunks, removes no stopwords of its own.)
_STOPWORDS = frozenset(
    "a an and or but the this that these those of to in on at for with by as from "
    "into out up down over under is are was were be been being am it its it's they "
    "them their he she we you your i me my our us do does did done how what when "
    "where which who whom why whose can could should would will shall may might "
    "must not no so if then than there here about then also more most some any each "
    "between within without".split()
)


@dataclass
class PackResult:
    pack_name: str
    block_kind: str
    rows: list[dict] = field(default_factory=list)  # fused order; each row carries `score`


@dataclass
class RetrieveResult:
    blocks: list[str] = field(default_factory=list)
    packs: list[PackResult] = field(default_factory=list)
    trace_path: str = ""


def fts_query(query: str) -> str:
    """Rewrite a raw query as a safe FTS5 MATCH string: `"tok1" OR "tok2" ...`.

    Tokens are the `\\w+` runs of the query, so hyphens, quotes, parentheses,
    and the operators AND/OR/NOT/NEAR become plain quoted terms. Stopwords are
    dropped so the match rides on content terms; if every token is a stopword,
    all tokens are kept (better a noisy match than none). OR makes any content
    token match; bm25 ranks multi-token hits higher. Empty string if the query
    has no word tokens.
    """
    toks = _TOKEN_RE.findall(query)
    content = [t for t in toks if t.lower() not in _STOPWORDS]
    use = content or toks
    return " OR ".join(f'"{t}"' for t in use)


def _embedder_for(meta: dict):
    emb = meta.get("embedding", {})
    adapter, model = emb.get("adapter"), emb.get("model")
    if adapter == "ollama":
        return OllamaEmbedder(model=model)
    if adapter == "sentence-transformers":
        return SentenceTransformerEmbedder(model)
    raise ValueError(f"cannot build an embedder for adapter {adapter!r} (model {model!r})")


def _dense(conn, qvec, k):
    rows = conn.execute(
        "SELECT rowid, distance FROM vec_chunks WHERE embedding MATCH ? "
        "ORDER BY distance LIMIT ?",
        (sqlite_vec.serialize_float32(qvec), k),
    ).fetchall()
    return [{"id": r[0], "rank": i, "distance": r[1]} for i, r in enumerate(rows, 1)]


def _keyword(conn, query, k):
    match = fts_query(query)
    if not match:
        return []
    rows = conn.execute(
        "SELECT rowid, bm25(fts_chunks) AS s FROM fts_chunks WHERE fts_chunks MATCH ? "
        "ORDER BY s LIMIT ?",
        (match, k),
    ).fetchall()
    return [{"id": r[0], "rank": i, "bm25": r[1]} for i, r in enumerate(rows, 1)]


def _fuse(dense, keyword, rrf_k, top_m):
    scores: dict[int, float] = {}
    for lst in (dense, keyword):
        for item in lst:
            scores[item["id"]] = scores.get(item["id"], 0.0) + 1.0 / (rrf_k + item["rank"])
    ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    return [{"id": cid, "score": sc} for cid, sc in ordered[:top_m]]


def _fetch(conn, fused):
    if not fused:
        return []
    ids = [f["id"] for f in fused]
    marks = ",".join("?" * len(ids))
    # A pack built before schema 3 has neither column; it is searched without them.
    has = {r[1] for r in conn.execute("PRAGMA table_info(chunks)")}
    title, part = (c if c in has else "NULL" for c in ("title", "part"))
    found = {
        r[0]: r
        for r in conn.execute(
            f"SELECT c.id, c.text, c.section, c.kind, s.rel_path, c.page, {title}, {part} FROM chunks c "
            f"JOIN sources s ON c.source_id = s.id WHERE c.id IN ({marks})",
            ids,
        )
    }
    out = []
    for f in fused:
        cid, text, section, kind, rel_path, page, title, part = found[f["id"]]
        out.append(
            {"id": cid, "text": text, "section": section, "kind": kind,
             "rel_path": rel_path, "page": page, "title": title, "part": part,
             "score": f["score"]}
        )
    return out


def _built(pack_dir: Path) -> bool:
    return (pack_dir / "pack.db").is_file() and (pack_dir / "pack.json").is_file()


def retrieve(
    pack_dirs, query, *, emit, embedder=None, reranker=None, compressor=None,
    max_sentences=None, template=None, trace_path="last_trace.json",
    dense_k=30, keyword_k=30, rrf_k=60, rerank_k=30, rerank_min_score=None,
    compress_min_score=None, top_m=8,
) -> RetrieveResult:
    """Search each pack by the query and return one filled template per pack.

    `template` is template text (see blocks.load_template); None means the
    default commentary template.
    """
    if template is None:
        template = load_template()
    started = time.monotonic()
    dirs = [Path(d) for d in pack_dirs]
    result = RetrieveResult(trace_path=str(trace_path))
    names = []
    for d in dirs:
        name = d.name
        if _built(d):
            try:
                name = json.loads((d / "pack.json").read_text(encoding="utf-8")).get("name", name)
            except (OSError, ValueError):
                pass
        names.append(name)
    emit("QUERY_RECEIVED", query_chars=len(query), packs=names)

    trace = {"query": query, "packs": []}
    built = [d for d in dirs if _built(d)]

    for d in built:
        meta = json.loads((d / "pack.json").read_text(encoding="utf-8"))
        pack_name = meta.get("name", d.name)
        emb_meta = meta.get("embedding", {})
        pack_dim = emb_meta.get("dim")
        model = getattr(embedder, "model", None) or emb_meta.get("model", "")
        try:
            emb = embedder if embedder is not None else _embedder_for(meta)
            model = emb.model
            # embed_query applies the model's query prompt (asymmetric retrieval).
            # An embedder without it (a minimal stub) embeds the query like a
            # document, which is the correct symmetric fallback.
            qvec = emb.embed_query(query) if hasattr(emb, "embed_query") else emb([query])[0]
            if pack_dim is not None and len(qvec) != pack_dim:
                raise ValueError(f"query dim {len(qvec)} != pack dim {pack_dim}")
        except Exception as exc:  # embedder is injected or remote; any failure skips this pack
            emit("QUERY_EMBED_FAILED", pack_name=pack_name, reason=f"{type(exc).__name__}: {exc}"[:300], model=str(model))
            continue
        emit("QUERY_EMBEDDED", dim=len(qvec), model=model)

        conn = connect(d / "pack.db")
        try:
            dense = _dense(conn, qvec, dense_k)
            emit("DENSE_RANKED", pack_name=pack_name, candidate_count=len(dense))
            keyword = _keyword(conn, query, keyword_k)
            emit("KEYWORD_RANKED", pack_name=pack_name, candidate_count=len(keyword))
            fused_all = _fuse(dense, keyword, rrf_k, len(dense) + len(keyword))
            # With a reranker, fetch a wider candidate pool (rerank_k) and let the
            # cross-encoder pick the final top_m; without one, RRF's top_m stands.
            cut = rerank_k if reranker is not None else top_m
            fused = fused_all[:cut]
            emit("RESULTS_FUSED", pack_name=pack_name, fused_count=len(fused_all), top_m=top_m)
            rows = _fetch(conn, fused)
            if reranker is not None and rows:
                # The reranker reads what was indexed: the title path, then the passage.
                scores = reranker(query, [f"{r['title']}\n{r['text']}" if r["title"] else r["text"] for r in rows])
                ranked = sorted(zip(scores, rows), key=lambda sr: -sr[0])
                kept = [
                    {**r, "rerank_score": float(s)}
                    for s, r in ranked
                    if rerank_min_score is None or s >= rerank_min_score
                ]
                rows = kept[:top_m]
            else:
                rows = rows[:top_m]
        finally:
            conn.close()

        # Compression (Provence): prune each chunk to the sentences
        # that support the answer, using the trained keep/drop head. Off unless a
        # floor is set and a compressor is loaded. It never falls back to the
        # plain reranker, which scores query-echo and drops answers.
        if compress_min_score is not None and compressor is not None:
            rows = [
                {**r, "text": compressor.prune(query, r["text"], compress_min_score, title=r["title"])}
                for r in rows
            ]

        # A plain length cap: keep each passage's N most relevant sentences. Works
        # on any text, prose included, since it ranks by relevance, not answer-support.
        if max_sentences is not None and reranker is not None:
            rows = [
                {**r, "text": cap_sentences(reranker, query, r["text"], max_sentences)}
                for r in rows
            ]

        text = fill_template(rows, template, pack_name=pack_name)
        emit(
            "CONTEXT_BLOCK_BUILT", pack_name=pack_name, block_kind=BLOCK_KIND,
            chunk_count=len(rows),
        )
        result.blocks.append(text)
        result.packs.append(PackResult(pack_name, BLOCK_KIND, rows))
        trace["packs"].append(
            {"pack_name": pack_name, "dense": dense, "keyword": keyword, "fused": fused,
             "returned": [r["id"] for r in rows]}
        )

    Path(trace_path).write_text(json.dumps(trace, indent=2) + "\n", encoding="utf-8")

    if not built:
        reason = "no pack named" if not dirs else "no named pack is built (missing pack.db or pack.json)"
        emit("QUERY_UNANSWERED", reason=reason)
        return result

    emit(
        "RETRIEVE_COMPLETE", block_count=len(result.blocks), trace_path=str(trace_path),
        elapsed_seconds=round(time.monotonic() - started, 4),
    )
    return result

"""Embedding models, behind one interface.

Documents are embedded by calling an Embedder, and a query by `embed_query`: some models,
Qwen3-Embedding among them, put an instruction before a query and none before a document.
Heavy libraries are imported when an adapter is made, so the command line starts quickly.
"""

from __future__ import annotations

import json
import os
import urllib.request
from typing import Protocol

DEFAULT_MODEL = "Qwen/Qwen3-Embedding-0.6B"
DEFAULT_OLLAMA_URL = "http://localhost:11434"


class Embedder(Protocol):
    """Maps texts to vectors; `model` and `adapter` are recorded in pack.json."""

    model: str
    adapter: str

    def __call__(self, texts: list[str]) -> list[list[float]]: ...

    # Document embedding is __call__ (no prompt). Query embedding is separate
    # because Qwen3-Embedding is asymmetric: the query carries an instruction
    # prompt, the document does not (config_sentence_transformers.json).
    def embed_query(self, text: str) -> list[float]: ...


class OllamaEmbedder:
    adapter = "ollama"

    def __init__(self, model: str, base_url: str | None = None, timeout: float = 300.0):
        self.model = model
        self.base_url = (base_url or os.environ.get("OLLAMA_BASE_URL") or DEFAULT_OLLAMA_URL).rstrip("/")
        self.timeout = timeout

    def _post(self, body: dict) -> dict:
        req = urllib.request.Request(
            f"{self.base_url}/api/embed",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        # urlopen raises HTTPError (non-2xx) and URLError (connection); both propagate.
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def __call__(self, texts: list[str]) -> list[list[float]]:
        data = self._post({"model": self.model, "input": list(texts)})
        return [[float(x) for x in vec] for vec in data["embeddings"]]

    def embed_query(self, text: str) -> list[float]:
        # Ollama's /api/embed exposes no prompt-name mechanism; a model that
        # needs a query instruction must have it prepended by the caller. Plain
        # embed here, which matches the document path for Ollama-served models.
        return self([text])[0]


class SentenceTransformerEmbedder:
    adapter = "sentence-transformers"

    def __init__(self, model: str = DEFAULT_MODEL):
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise ImportError(
                "SentenceTransformerEmbedder needs the 'sentence-transformers' package "
                "(and torch). Install it with: pip install sentence-transformers"
            ) from exc
        self.model = model
        self._st = SentenceTransformer(model)

    def __call__(self, texts: list[str]) -> list[list[float]]:
        # Documents: no prompt. Qwen3-Embedding's document prompt is empty, so a
        # bare encode is the correct document path.
        return self._st.encode(list(texts), convert_to_numpy=True).tolist()

    def embed_query(self, text: str) -> list[float]:
        # Queries: apply the model's own "query" prompt when it ships one
        # (Qwen3-Embedding's config_sentence_transformers.json defines
        # prompts.query = "Instruct: ...\nQuery:"). Fall back to a bare encode
        # for a model that ships no query prompt.
        kwargs = {"convert_to_numpy": True}
        if "query" in getattr(self._st, "prompts", {}):
            kwargs["prompt_name"] = "query"
        return self._st.encode([text], **kwargs)[0].tolist()

    def chunk_tokenizer(self) -> "_SentenceTransformerChunkTokenizer":
        # The chunker counts a chunk's token budget in this model's own tokens,
        # not OpenAI's cl100k_base, so the budget is the tokens that will be
        # embedded. Backed by the model's HF fast tokenizer's offset mapping.
        return _SentenceTransformerChunkTokenizer(self._st.tokenizer, self.model)


class _SentenceTransformerChunkTokenizer:
    """Chunk tokenizer over an embedding model's own HF fast tokenizer.

    `count` is the token count; `char_starts` is the char offset at which each
    token begins, read from the tokenizer's offset mapping (a fast tokenizer).
    Special tokens are excluded so the count is the content's own.
    """

    def __init__(self, hf_tokenizer, name: str):
        self._hf = hf_tokenizer
        self.name = name

    def count(self, text: str) -> int:
        return len(self._hf(text, add_special_tokens=False)["input_ids"])

    def char_starts(self, text: str) -> list[int]:
        mapping = self._hf(text, add_special_tokens=False, return_offsets_mapping=True)["offset_mapping"]
        return [start for start, _end in mapping]


def default_embedder() -> Embedder:
    return SentenceTransformerEmbedder(DEFAULT_MODEL)


def resolve_embedder(spec: str | None):
    """Map an `--embed` spec to an Embedder. Raises ValueError on a malformed spec."""
    if spec is None:
        return default_embedder()
    adapter, sep, model = spec.partition(":")
    if not sep or not model:
        raise ValueError(f"--embed must be <adapter:model>, got {spec!r}")
    if adapter == "ollama":
        return OllamaEmbedder(model=model)
    if adapter == "st":
        return SentenceTransformerEmbedder(model)
    raise ValueError(f"unknown embed adapter {adapter!r}; expected 'ollama' or 'st'")


def _embedder_for(meta: dict):
    emb = meta.get("embedding", {})
    adapter, model = emb.get("adapter"), emb.get("model")
    if adapter == "ollama":
        return OllamaEmbedder(model=model)
    if adapter == "sentence-transformers":
        return SentenceTransformerEmbedder(model)
    raise ValueError(f"cannot build an embedder for adapter {adapter!r} (model {model!r})")

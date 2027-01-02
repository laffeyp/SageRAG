"""Embedding models, behind one interface.

Documents are embedded by calling an Embedder, and a query by `embed_query`: some models,
Qwen3-Embedding among them, put an instruction before a query and none before a document.
Heavy libraries are imported when an adapter is made, so the command line starts quickly.
"""

from __future__ import annotations

import json
import os
import urllib.request
from collections.abc import Mapping
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Protocol

from sagerag.document import ENCODING, ChunkTokenizer

if TYPE_CHECKING:
    from transformers import PreTrainedTokenizerFast

POST = "POST"
OFFSET_MAPPING = "offset_mapping"
MODEL = "model"
INPUT = "input"
INPUT_IDS = "input_ids"
EMBEDDINGS = "embeddings"

DEFAULT_MODEL = "Qwen/Qwen3-Embedding-0.6B"
DEFAULT_OLLAMA_URL = "http://localhost:11434"
OLLAMA_URL_VARIABLE = "OLLAMA_BASE_URL"
EMBED_ROUTE = "/api/embed"
JSON_HEADERS = {"Content-Type": "application/json"}
SENTENCE_TRANSFORMERS_SHORT = "st"  # what `--embed` calls that adapter
QUERY_PROMPT = "query"  # the name a sentence-transformers model gives its instruction for queries
QWEN_OLLAMA_NAME = "qwen3-embedding"  # its name in Ollama, without owner or tag
# What Qwen3-Embedding's card says goes before a query. The text is `prompts["query"]` in the
# model's config_sentence_transformers.json. Ollama adds none.
QWEN_QUERY_INSTRUCTION = (
    "Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery:"
)


class Adapter(StrEnum):
    """How a model is run. `pack.json` records it."""

    OLLAMA = "ollama"
    SENTENCE_TRANSFORMERS = "sentence-transformers"


class Embedder(Protocol):
    """Maps texts to vectors; `model` and `adapter` are recorded in pack.json."""

    model: str
    adapter: str

    def __call__(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]:
        """A query is embedded as a document is, unless the model wants an instruction before it."""
        return self([text])[0]

    def chunk_tokenizer(self) -> ChunkTokenizer | None:
        """The model's own tokenizer, or None when it cannot be had."""
        return None


def ollama_url(given: str | None) -> str:
    return (given or os.environ.get(OLLAMA_URL_VARIABLE) or DEFAULT_OLLAMA_URL).rstrip("/")


def ask_ollama(base_url: str, route: str, body: Mapping[str, object], timeout: float) -> dict[str, Any]:
    """One request to a running Ollama. An HTTP or connection error is the caller's."""
    request = urllib.request.Request(
        base_url + route, data=json.dumps(body).encode(ENCODING), headers=JSON_HEADERS, method=POST
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        reply: dict[str, Any] = json.loads(response.read().decode(ENCODING))
        return reply


class OllamaEmbedder(Embedder):
    adapter = Adapter.OLLAMA

    def __init__(self, model: str, base_url: str | None = None, timeout: float = 300.0) -> None:
        self.model = model
        self.base_url = ollama_url(base_url)
        self.timeout = timeout

    def __call__(self, texts: list[str]) -> list[list[float]]:
        data = ask_ollama(self.base_url, EMBED_ROUTE, {MODEL: self.model, INPUT: list(texts)}, self.timeout)
        return [[float(x) for x in vec] for vec in data[EMBEDDINGS]]

    def embed_query(self, text: str) -> list[float]:
        name = self.model.rsplit("/", 1)[-1].partition(":")[0]
        instruction = QWEN_QUERY_INSTRUCTION if name == QWEN_OLLAMA_NAME else ""
        return self([instruction + text])[0]


class SentenceTransformerEmbedder(Embedder):
    adapter = Adapter.SENTENCE_TRANSFORMERS

    def __init__(self, model: str = DEFAULT_MODEL) -> None:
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
        vectors: list[list[float]] = self._st.encode(list(texts), convert_to_numpy=True).tolist()
        return vectors

    def embed_query(self, text: str) -> list[float]:
        # The model's own instruction for queries, when it ships one. Documents get none.
        prompt = QUERY_PROMPT if QUERY_PROMPT in self._st.prompts else None
        vector: list[float] = self._st.encode([text], prompt_name=prompt, convert_to_numpy=True)[0].tolist()
        return vector

    def chunk_tokenizer(self) -> ChunkTokenizer:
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

    def __init__(self, hf_tokenizer: PreTrainedTokenizerFast, name: str) -> None:
        self._hf = hf_tokenizer
        self.name = name

    def count(self, text: str) -> int:
        return len(self._hf(text, add_special_tokens=False)[INPUT_IDS])

    def char_starts(self, text: str) -> list[int]:
        mapping = self._hf(text, add_special_tokens=False, return_offsets_mapping=True)[OFFSET_MAPPING]
        return [start for start, _end in mapping]


def default_embedder() -> Embedder:
    return SentenceTransformerEmbedder(DEFAULT_MODEL)


def resolve_embedder(spec: str | None) -> Embedder:
    """Map an `--embed` spec to an Embedder. Raises ValueError on a malformed spec."""
    if spec is None:
        return default_embedder()
    adapter, sep, model = spec.partition(":")
    if not sep or not model:
        raise ValueError(f"--embed must be <adapter:model>, got {spec!r}")
    if adapter == Adapter.OLLAMA:
        return OllamaEmbedder(model=model)
    if adapter == SENTENCE_TRANSFORMERS_SHORT:
        return SentenceTransformerEmbedder(model)
    raise ValueError(f"unknown embed adapter {adapter!r}; expected 'ollama' or 'st'")


def embedder_for(adapter: str | None, model: str) -> Embedder:
    """The embedder a pack was made with."""
    if adapter == Adapter.OLLAMA:
        return OllamaEmbedder(model=model)
    if adapter == Adapter.SENTENCE_TRANSFORMERS:
        return SentenceTransformerEmbedder(model)
    raise ValueError(f"cannot build an embedder for adapter {adapter!r} (model {model!r})")

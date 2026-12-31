# Pass 3: the signatures

*2026-12-31. The target of the third pass of `PLAN-2026-12-30-restructure.md`. A builder writes to these names and signatures. If one cannot be met, the builder stops and says why; the skeleton is changed here, by the supervisor, and not in the code.*

## Rules that hold on every card

- The rules for code are `/Users/peterlaffey/Documents/Claude/Projects/Agent Orchestration/standards/python-form.md`, 11 to 21, with the departures in the plan: dataclasses are used, and Docling, torch, sentence-transformers and `mcp` are imported where they are needed.
- **No raw strings.** `scripts/raw_strings.py` must print nothing.
- **No indirection.** No function or class that only passes a call along.
- **No `getattr`, `hasattr` or `setattr`.**
- Behavior does not change: the list is section 3 of the plan. Signals keep their fields, number and order.
- A test's assertion about behavior is not changed. How a test calls a function may be, where the signature changed.
- SQL stands in `sagerag/packs/` only.
- A function is a list of named steps or the detail of one step, and seldom over 40 lines.
- Docstrings and comments say what is so, in plain words, with no history.

## packs/store.py

```python
@dataclass(frozen=True)
class StoredSource:
    id: int
    content_hash: str

@dataclass
class IndexedSource:
    """A document ready to be saved: `titles` and `vectors` go with `passages`, one for each."""
    path: str
    rel_path: str
    content_hash: str
    pages: list[tuple[int, str]]
    passages: list[Passage]
    titles: list[str]
    vectors: list[list[float]]
    figures: list[Figure]

class PackCounts(NamedTuple):
    sources: int
    passages: int

class PackStore:
    """One pack's database: the only code that knows its tables. Used in a `with`."""
    @classmethod
    def open(cls, path: Path) -> PackStore: ...            # writes nothing: old packs are searched as they are
    @classmethod
    def open_to_update(cls, path: Path) -> PackStore: ...  # adds the chunks_source index if it is missing
    @classmethod
    def create(cls, path: Path, dim: int, recipe: str) -> PackStore: ...
    def __enter__(self) -> PackStore: ...
    def __exit__(self, *exc: object) -> None: ...          # closes; an unfinished transaction is dropped
    def close(self) -> None: ...

    def meta(self) -> dict[str, str]: ...
    def sources(self) -> dict[str, StoredSource]: ...      # by rel_path
    def counts(self) -> PackCounts: ...
    def documents(self) -> list[Document]: ...
    def page_text(self, rel_path: str, number: int) -> str | None: ...

    def save(self, source: IndexedSource, *, replaces: int | None = None) -> None: ...  # one transaction
    def remove(self, source_ids: Iterable[int]) -> None: ...                            # one transaction
    def finish(self, meta: Mapping[MetaKey, str]) -> None: ...  # optimize the keyword index, write meta, commit

    def nearest(self, vector: Sequence[float], limit: int) -> list[Candidate]: ...
    def matching(self, terms: str, limit: int) -> list[Candidate]: ...   # terms: an FTS5 MATCH string; "" finds nothing
    def passages(self, candidates: Sequence[Candidate]) -> list[FoundPassage]: ...
```

`book_title`, `documents(pack_dir)`, `open_page` and `remove_source` stay as functions and use `PackStore`.

## ingestion/passages.py

```python
@dataclass
class Divided:
    passages: list[Passage]
    pages: list[tuple[int, str]]   # pages, or numbered parts for a source without pages
    left_out: int                  # contents and index passages that were dropped

def divide(document: ExtractResult, captions: list[Passage], *, target_tokens: int, overlap: float,
           tokenizer: ChunkTokenizer | None) -> Divided: ...
```

`ChunkTokenizer` moves from `inference/embedding.py` to `sagerag/document.py`, since ingestion may not import inference.

## retrieval/search.py

```python
@dataclass(frozen=True)
class SearchSettings:
    top: int = TOP
    sentences: int | None = None        # keep this many of each passage's best sentences
    compress: float | None = None       # drop sentences the pruner scores below this
    min_score: float | None = None      # leave out passages the reranker scores below this
    template: str | None = None         # template text; None is the default
    dense_k: int = DENSE_K
    keyword_k: int = KEYWORD_K
    rrf_k: int = RRF_K
    rerank_k: int = 30

@dataclass(frozen=True)
class SearchModels:
    embedder: Embedder | None = None    # None: the one each pack was made with
    reranker: Reranker | None = None
    pruner: Compressor | None = None

def retrieve(pack_dirs: Sequence[Path], query: str, settings: SearchSettings, models: SearchModels, *,
             emit: Emit, trace_path: Path = Path(LAST_TRACE)) -> RetrieveResult: ...
```

`Emit` is `Callable[..., object]`, in `sagerag/signals.py`.

## indexing/build.py

```python
@dataclass(frozen=True)
class BuildSettings:
    profile: Profile = DEFAULT_PROFILE
    structure: Structure = Structure.DOCLING
    captions: bool = False
    label: str | None = None
    leave_out: frozenset[str] = frozenset()
    workers: int | None = None

@dataclass(frozen=True)
class BuildTools:
    embedder: Embedder
    extractor: Extractor | None = None   # None: Docling and the text reader, in worker processes
    captioner: Captioner | None = None   # None: the default one, when settings.captions

def build_pack(name: str, source_dir: Path, pack_path: Path, settings: BuildSettings, tools: BuildTools,
               emit: Emit) -> int: ...
```

A build has state: the open store, the counts, the last figure number. It is a private class, `_Build`, whose `run` reads as the list of its steps.

## server/state.py

```python
class ServerState:
    def __init__(self, emit: Emit, registry_path: Path, models: SearchModels, settings: SearchSettings,
                 page_limit: int = PAGE_LIMIT, trace_path: Path | None = None) -> None: ...
```

## cli/repl.py

```python
class Repl:
    """The read loop's state: the packs, the settings, the passages last shown, the page last opened."""
    def run(self) -> int: ...
```

The commands are a table from what is typed to a method. An unknown word that names a built pack switches to it.

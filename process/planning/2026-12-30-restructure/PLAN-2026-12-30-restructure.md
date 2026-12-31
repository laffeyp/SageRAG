# Plan: restructure SageRAG

*2026-12-30. The method is `PAPER-2026-12-18-refactoring-code-toward-a-target.md`: four passes, each changing one level of the design, with programs checking the code between them. The rules for code are `standards/python-form.md`, cited here by number. The target comes from the specifications in `process/planning/`, not from the present files.*

**Approved 2026-12-30:** the target (section 2) and the list of what does not change (section 3), with one rule added to the target: **no indirection.** A class, function or file that only passes a call along is not written, and one that exists is taken out. An interface is kept only where there are two or more things behind it, or a stub stands in for it in the tests.

## 1. What the program is

A search engine over a person's own documents. It has two pipelines and one stored thing between them.

- **Indexing**, ahead of time: read a document, cut it into passages, embed them, store them.
- **Retrieval**, for each question: embed it, find candidates by meaning and by keyword, fuse, rerank, trim, and set the passages into a template.
- **A pack** is the index: one SQLite file and its `pack.json`.

The architecture is **pipes and filters** (each step takes what the last one made) with **ports and adapters** at the edges (each outside tool stands behind an interface of ours). The code already works this way and does not say so.

## 2. The target

**No raw strings** (2026-12-31). A name, a key, a choice or a file name is never passed, compared or looked up as a bare string. It is a constant at the top of its file, or a member of an enum when it is one of a fixed set or several files use it. Nothing is looked up by the name of an attribute: `getattr(embedder, "model", None)` turns a misspelled name into `None`. Text for a person to read, and SQL, stay where they are used. `scripts/raw_strings.py` lists what breaks this, and a test runs it.

### 2.1 Packages

Each package hides one decision (rule 11).

| Package | The decision it hides |
|---|---|
| `inference/` | Which embedding model, reranker, sentence pruner and vision model run, and how they are called |
| `ingestion/` | How a file becomes passages and pages: Docling, plain text, or our earlier rules |
| `packs/` | How a pack is stored: the only package with SQL in it |
| `indexing/` | The order of a build, its worker processes, and how it goes on after a stop |
| `retrieval/` | How candidates are found, joined, ordered and trimmed |
| `cli/` | What a person types and sees |
| `server/` | What an MCP client sees |

### 2.2 Files

```
sagerag/
  __init__.py          public names
  __main__.py
  document.py          Passage, Figure, and what is read from a file: shared by all that reads,
                       builds and stores
  exceptions.py        SageRagError, and every error the package raises
  signals.py           the vocabulary, the emitter, the test assertions
  vendor/  vocab/  templates/        as now

  inference/
    embedding.py       Embedder; OllamaEmbedder, SentenceTransformerEmbedder
    reranking.py       Reranker; CrossEncoderReranker
    pruning.py         Pruner; XProvencePruner; the best sentences of a passage   (was compression.py)
    captioning.py      Captioner; OllamaCaptioner

  ingestion/
    reader.py          which of the two reads a file
    text.py            text and Markdown files
    docling.py         PDF, Word, HTML and EPUB, through Docling
    headings.py        what Docling's heading step does not do   (was docling_headings.py)
    passages.py        Docling's chunker, and joining short sections
    chunking.py        the heading-aware chunker, for text files and --structure own
    titles.py          title paths and contents pages, for --structure own
    pdf.py             bookmarks, and whether a PDF is a scan
    checking.py        sagerag check

  packs/
    schema.py          tables, and opening a database
    store.py           PackStore: saving, removing, searching and reading a pack
    registry.py        registry.json, pack.json, and where a pack is on disk   (was pack.py)

  indexing/
    build.py           BuildSettings, and build_pack: the steps, by name
    workers.py         reading documents in a pool of processes
    figures.py         storing and captioning figures
    corpus.py          corpus.json and fetch

  retrieval/
    search.py          SearchSettings, and retrieve: the steps, by name
    candidates.py      the keyword query, and rank fusion
    presentation.py    templates and citations             (was blocks.py)
    evaluation.py      scoring against a set of questions  (was evalharness.py)

  cli/
    parser.py          commands, options, help
    commands.py        one function for each command
    repl.py            the read loop
    display.py         passages, tables, pager, build progress, downloads

  server/
    app.py             the stdio server and its life
    state.py           settings, active packs, the page count
    tools.py           retrieve and open_page
    resources.py       resources and prompts
```

`tests/` gets the same folders (rule 10), and `tests/support/` for the stubs that several share.

### 2.3 Which package may import which

| | May import |
|---|---|
| `cli`, `server` | everything below; `cli` starts `server` |
| `indexing`, `retrieval` | `inference`, `packs`, and for `indexing` also `ingestion`; not each other |
| `inference`, `ingestion`, `packs` | only `signals`, `document` and `exceptions`; not each other |

### 2.4 The main functions

```python
def build_pack(source: Path, pack: Path, settings: BuildSettings,
               embedder: Embedder, emit: Emit, *, captioner: Captioner | None = None) -> BuildResult: ...

def retrieve(packs: Sequence[Path], query: str, settings: SearchSettings,
             models: SearchModels, emit: Emit) -> RetrieveResult: ...

class PackStore:
    def save(self, document: IndexedDocument) -> None: ...
    def remove(self, rel_path: str) -> None: ...
    def nearest(self, vector: Sequence[float], limit: int) -> list[Candidate]: ...
    def matching(self, terms: str, limit: int) -> list[Candidate]: ...
    def passages(self, ids: Sequence[int]) -> list[StoredPassage]: ...
    def documents(self) -> list[Document]: ...
    def page(self, rel_path: str, number: int) -> Page: ...
```

The target of pass 1 is a table of every present name and the file it goes to. The skeleton, every public name with its signature, is the target of pass 3 and is written when pass 2 has settled the types.

## 3. What does not change

1. **Every command,** its options, exit codes, and what it prints to a pipe.
2. **The MCP surface:** the `retrieve` and `open_page` tools, their arguments and descriptions, the prompts, the resources, the page limit.
3. **Packs on disk.** `pack.db` at schema 4, `pack.json`, `pack.building.db`, `pack.previous.db`. No pack is rebuilt because of this work. Packs of the old layout are still served.
4. **`registry.json`, `corpus.json`, `last_trace.json`** and template files.
5. **Signals:** vocabulary 0.7, each tag's fields, and their order.
6. **Search results.** The same question returns the same passages in the same order with the same scores.
7. **What a build stores:** the same passages, titles, pages and figures from the same file.
8. **Both ways of dividing a PDF,** `docling` and `own`.
9. **How it starts:** `sagerag`, `python -m sagerag`, `python -m sagerag.server`. The REPL's prompt in about half a second.
10. **Limits:** one worker for each 24 GB, one document in memory at a time, workers that end with the build.
11. **Environment variables:** `OLLAMA_BASE_URL`, `SAGERAG_VLM`, `SAGERAG_CAPTION_TIMEOUT`.

Module paths do change. Nothing outside this repository imports the package except older copies of it. The scripts in `eval/` do, and move with it.

## 4. Where the code is now

Measured on 2026-12-30.

| | Now | At the end |
|---|---|---|
| Modules in one flat folder | 22 | none but the four shared ones |
| Longest function | 310 lines, `build_pack` | steps with names |
| Most arguments | 16, `retrieve` | 6 or fewer |
| Modules with SQL | 3, besides the schema | 1 package |
| ruff, with the form's rules and type annotations | 357 findings | 0 |
| mypy, strict | 254 errors | 0 |
| Lines run by the quick tests | 83% | not lower in any module |

The least tested code is `reranking` 46%, `extraction` 69%, `compression` 72%, `display` 75%, `embedding`, `cli` and `corpus` 77%. The real-pack and whole-book tests cover more of it and are slower. Where a change touches lines no test runs, a test that records what they do now comes first.

**The same thing held in more than one form (pass 2):**

- A passage is a `Chunk`, a `Passage`, a `TableData`, an `_Item`, and in retrieval a dictionary.
- `pack.json` and a registry entry are dictionaries, read by key in five modules.
- The page limit is written in `cli.py` and `server.py`; the retrieval defaults in `retrieve` and in `build_pack`; the Ollama address in two adapters, one of which will take it from the other; "is this pack built" in two modules.

## 5. The passes

**First, sprint 060: the tools.** The table for pass 1 and the program that compares the code with it; ruff, mypy, import-linter and coverage in the project; and saved outputs to compare with: every help text, the MCP tool list, one search on each pack with its scores, and the stored rows of one small PDF and one text file.

| Pass | What it does | It ends when |
|---|---|---|
| **1. Files and packages** | Moves each function to its place, unchanged. Splits `cli`, `server`, `build` and `extraction`. Errors to `exceptions.py`. Tests to matching folders. Docstrings say what a module does and lose their sprint numbers | Every file is where the tree has it, imports follow the table, and each moved function has the same syntax tree |
| **2. Data** | One type for a passage as it is ingested, one as it is stored and found. Types for `pack.json`, a registry entry and the settings. Each default in one place | No dictionary with known fields crosses a module; the text search for old forms finds none |
| **3. Classes and functions** | SQL into `PackStore`. `build_pack` and `retrieve` become short functions that name their steps. The REPL's commands become a table. Broad `except` narrowed or given its reason | Public signatures match the skeleton; ruff and mypy are clean |
| **4. Removal** | Old names left while callers moved. `prune_text`, which only tests call | No old name is left |

Each card changes one thing, names its refactoring, and is one commit. Modules that import nothing of ours go first. After each: the quick tests, ruff and mypy on the files it touched, and the saved outputs. After each pass: the real-pack tests, the whole-book tests, and the 201 questions, whose scores must be equal.

## 6. Where this departs from the standard

- **Rule 9, imports at the top.** Docling, torch and sentence-transformers take three to four seconds to import. They stay inside the constructors of their adapters, so that `sagerag --help` and the REPL's prompt stay quick. Each such file is named in ruff's exceptions with that reason.
- **Rule 15, no `@dataclass`.** The package has 14, and they stay, frozen where the values do not change.
- **Hard rule 12, no deletions.** Moving a file and removing a function that nothing calls are taken as allowed; git keeps both.

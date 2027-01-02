"""Measure passage size: the same text cut to different sizes, the same questions asked.

The result files also hold 15% overlap, measured on 2027-01-02 before overlap was removed.

Books: `sw-arch` is read once by Docling, `writing-focus` as text. Each way of cutting is built
into a pack by the real build and asked the held-out questions by the real search.

Code: modules of Python's standard library with their docstrings taken out. The first sentence of
a docstring is the question and its function the answer, as in CodeSearchNet (Husain et al., 2019).

A bigger passage is likelier to hold the answer and costs the reader more, so beside the first five
passages it counts what is found in the first 2,500 tokens returned, whatever the size.

Usage: `python eval/passage_sizes.py books|code`. Writes eval/passage_sizes-<which>.json after each
way of cutting, and passes over those the file already has.
"""
import ast
import json
import multiprocessing
import sys
import sysconfig
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sagerag.indexing.build import PROFILES, BuildSettings, BuildTools, Profile, build_pack  # noqa: E402
from sagerag.inference.embedding import default_embedder  # noqa: E402
from sagerag.inference.reranking import default_reranker  # noqa: E402
from sagerag.ingestion.docling import DoclingExtractor  # noqa: E402
from sagerag.ingestion.pdf import pdf_outline  # noqa: E402
from sagerag.ingestion.text import TextExtractor  # noqa: E402
from sagerag.retrieval.search import SearchModels, SearchSettings, retrieve  # noqa: E402
from sagerag.signals import new_emitter  # noqa: E402

DOCLING_SIZES = (700, 400, 200)
OWN = "own"
READER_TOKENS = 2500
CODE_TOKENS = 300_000  # of standard library
CODE_QUESTIONS = 300


def read_book(path):
    """One book, read once: as Markdown, and as Docling cuts it at each size."""
    extractor = DoclingExtractor(model="Qwen/Qwen3-Embedding-0.6B")
    doc, outline = extractor._converter_for(do_ocr=False).convert(str(path)).document, pdf_outline(path)
    cut = {OWN: replace(extractor._as_markdown(doc), outline=outline)}
    for size in DOCLING_SIZES:
        extractor._max_tokens = size
        cut[size] = replace(extractor._cut_by_docling(doc, outline), outline=outline)
    return path.name, cut


class Read:
    """An extractor that hands back what was read before."""

    def __init__(self, books, way):
        self.books, self.way = books, way

    def extract(self, path):
        return self.books[path.name][self.way]


def ask(folder, extractor, tokens, questions, embedder, reranker):
    """Build a pack of `folder` cut this way and ask it the questions."""
    PROFILES[Profile.TECHNICAL] = tokens
    count = embedder.chunk_tokenizer().count
    with tempfile.TemporaryDirectory() as place:
        pack = Path(place) / "pack"
        started = time.monotonic()
        code = build_pack("p", folder, pack / "pack.db", BuildSettings(), BuildTools(embedder, extractor), new_emitter().emit)
        assert code == 0, code
        built = time.monotonic() - started
        found = []
        for question, answer in questions:
            rows = retrieve([pack], question, SearchSettings(top=30), SearchModels(embedder, reranker),
                            emit=new_emitter().emit, trace_path=Path(place) / "trace.json").packs[0].rows
            rank = next((i for i, r in enumerate(rows, 1) if answer.lower() in r.text.lower()), None)
            before = sum(count(r.text) for r in rows[:rank]) if rank else None  # tokens read to have the answer
            found.append((rank, before))
        passages = json.loads((pack / "pack.json").read_text())["chunk_count"]
    return {"passages": passages, "build_seconds": round(built), "found": found}


def share(found, hit):
    return round(100 * sum(1 for rank, before in found if rank and hit(rank, before)) / len(found), 1)


class Results:
    """What was found, by way of cutting; written after each, and read back to go on from."""

    def __init__(self, which):
        self.path = ROOT / "eval" / f"passage_sizes-{which}.json"
        self.found = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}

    def add(self, name, ask_it):
        if name not in self.found:
            result = ask_it()
            result["first_5"] = share(result["found"], lambda rank, _: rank <= 5)
            result["first_2500_tokens"] = share(result["found"], lambda _, before: before <= READER_TOKENS)
            self.found[name] = result
            self.path.write_text(json.dumps(self.found) + "\n", encoding="utf-8")
        result = self.found[name]
        print(f"{name:34} {result['passages']:6} passages  first five {result['first_5']:5}%  "
              f"first 2,500 tokens {result['first_2500_tokens']:5}%", flush=True)


def held_out(pack):
    questions = json.loads((ROOT / "eval" / f"questions-{pack}.json").read_text(encoding="utf-8"))["questions"]
    return [(q["question"], q["answer_phrase"]) for q in questions if q["in_corpus"]]


def books(results, embedder, reranker):
    folder, asked = ROOT / "corpora" / "sw-arch", held_out("sw-arch")
    with ProcessPoolExecutor(3, mp_context=multiprocessing.get_context("spawn")) as pool:
        read = dict(pool.map(read_book, sorted(folder.glob("*.pdf"))))
    print("books read", flush=True)
    for tokens in (700, 400):
        results.add(f"sw-arch {tokens}, overlap 0%", partial(
            ask, folder, Read(read, OWN), tokens, asked, embedder, reranker))
    writing, asked_writing = ROOT / "corpora" / "writing-focus", held_out("writing-focus")
    for tokens in (400, 700, 200):
        results.add(f"writing-focus {tokens}, overlap 0%", partial(
            ask, writing, TextExtractor(), tokens, asked_writing, embedder, reranker))
    for tokens in DOCLING_SIZES:
        results.add(f"sw-arch {tokens}, cut by Docling", partial(
            ask, folder, Read(read, tokens), tokens, asked, embedder, reranker))


def without_docstrings(source):
    """The source with its docstrings cut out, and (first sentence, def line) of each function that had one."""
    lines, drop, pairs = source.splitlines(keepends=True), set(), []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.Module)) or ast.get_docstring(node) is None:
            continue
        text = node.body[0]
        if len(node.body) > 1:  # a body of only a docstring would be left empty
            drop.update(range(text.lineno - 1, text.end_lineno))
            first = ast.get_docstring(node).split("\n\n")[0].replace("\n", " ").split(". ")[0]
            if isinstance(node, ast.FunctionDef) and len(first.split()) >= 5:
                pairs.append((first, lines[node.lineno - 1].strip()))
    return "".join(line for i, line in enumerate(lines) if i not in drop), pairs


def code(results, embedder, reranker):
    count = embedder.chunk_tokenizer().count
    with tempfile.TemporaryDirectory() as place:
        total, pairs, everything = 0, [], ""
        for path in sorted(Path(sysconfig.get_path("stdlib")).glob("*.py"))[::3]:
            text, found = without_docstrings(path.read_text(encoding="utf-8"))
            if total + count(text) > CODE_TOKENS:
                continue
            total, everything = total + count(text), everything + text
            pairs += found
            (Path(place) / path.name).write_text(text, encoding="utf-8")
        pairs = [(q, a) for q, a in pairs if everything.count(a) == 1]  # one right place for each answer
        pairs = pairs[:: max(1, len(pairs) // CODE_QUESTIONS)][:CODE_QUESTIONS]
        print(f"{total} tokens of code, {len(pairs)} questions", flush=True)
        for tokens in (200, 400, 700):
            results.add(f"code {tokens}, overlap 0%", partial(
                ask, Path(place), TextExtractor(), tokens, pairs, embedder, reranker))


if __name__ == "__main__":
    which = sys.argv[1]
    {"books": books, "code": code}[which](Results(which), default_embedder(), default_reranker())

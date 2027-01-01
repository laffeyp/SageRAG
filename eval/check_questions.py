"""Anti-circularity gate for the held-out question set (sprint 022).

For every eval/questions-*.json, and every in-corpus item, confirm two things
with no model in the loop:

  1. the answer_phrase occurs (case-insensitively) in at least one single passage
     of the book's own words in its answer_doc in that pack, so a label can never
     be unreachable. A figure caption does not count: a vision model may have
     written it; and
  2. the answer_phrase does NOT occur in its own question, so a retrieval hit is
     retrieval, not a keyword echo.

Also reports the per-pack in-corpus and out-of-corpus counts and the grand
total. Exits non-zero, listing every offender, if any check fails or the total
in-corpus count is below 200. run.py, sweep.py and depth.py call faults() first
and score nothing when it returns any. Run: python eval/check_questions.py
"""
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sagerag.document import PassageKind  # noqa: E402
from sagerag.packs.registry import pack_dir as find_pack  # noqa: E402

MIN_IN_CORPUS = 200


def chunk_texts_by_doc(pack_dir: Path) -> dict[str, list[str]]:
    """The book's own words, by document: every passage but the figure captions."""
    con = sqlite3.connect(pack_dir / "pack.db")
    rows = con.execute(
        "select s.rel_path, ch.text from sources s left join chunks ch on ch.source_id = s.id and ch.kind is not ?",
        (PassageKind.FIGURE_CAPTION,),
    ).fetchall()
    con.close()
    by_doc: dict[str, list[str]] = {}
    for rel_path, text in rows:
        by_doc.setdefault(rel_path, []).append((text or "").lower())
    return by_doc


def counts(questions: list[dict]) -> tuple[int, int]:
    """How many questions are in corpus, and how many out of it."""
    in_n = sum(1 for q in questions if q.get("in_corpus"))
    return in_n, len(questions) - in_n


def faults(root: Path = ROOT) -> list[str]:
    """What is wrong with the question files under `root`, checked against the packs under it."""
    files = sorted(root.glob("eval/questions-*.json"))
    if not files:
        return ["no eval/questions-*.json files found"]

    failures: list[str] = []
    total_in = 0

    for f in files:
        doc = json.loads(f.read_text(encoding="utf-8"))
        pack = doc["pack"]
        pack_dir = find_pack(root / "packs", pack)
        if not (pack_dir / "pack.db").exists():
            failures.append(f"{f.name}: pack {pack} is not built at {pack_dir}")
            continue
        by_doc = chunk_texts_by_doc(pack_dir)
        for i, q in enumerate(doc["questions"]):
            if not q.get("in_corpus"):
                continue
            phrase = (q.get("answer_phrase") or "").lower().strip()
            question = (q.get("question") or "").lower()
            adoc = q.get("answer_doc")
            tag = f"{f.name}#{i} {adoc!r} phrase={phrase!r}"
            if not phrase:
                failures.append(f"{tag}: empty answer_phrase")
                continue
            if adoc not in by_doc:
                failures.append(f"{tag}: answer_doc not a source in pack {pack}")
                continue
            if not any(phrase in t for t in by_doc[adoc]):
                failures.append(f"{tag}: phrase not found in any single passage of the book's own words in {adoc}")
            if phrase in question:
                failures.append(f"{tag}: phrase appears in its own question (keyword echo)")
        in_n, out_n = counts(doc["questions"])
        if out_n < 5:
            failures.append(f"{f.name}: only {out_n} out-of-corpus items (need >= 5)")
        total_in += in_n

    if total_in < MIN_IN_CORPUS:
        failures.append(f"total in_corpus {total_in} is below the required {MIN_IN_CORPUS}")
    return failures


def report(found: list[str]) -> None:
    print(f"\nFAILED ({len(found)}):")
    for line in found:
        print("  -", line)


def main() -> int:
    found = faults()
    total_in = 0
    total_out = 0
    for f in sorted(ROOT.glob("eval/questions-*.json")):
        doc = json.loads(f.read_text(encoding="utf-8"))
        in_n, out_n = counts(doc["questions"])
        print(f"{f.name}: pack={doc['pack']}  in_corpus={in_n}  out_of_corpus={out_n}")
        total_in += in_n
        total_out += out_n
    print(f"TOTAL in_corpus={total_in}  out_of_corpus={total_out}")

    if found:
        report(found)
        return 1
    print("\nOK: every phrase is in its document and absent from its question.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Anti-circularity gate for the held-out question set (sprint 022).

For every eval/questions-*.json, and every in-corpus item, confirm two things
with no model in the loop:

  1. the answer_phrase occurs (case-insensitively) in at least one single chunk
     of its answer_doc in that pack -- exactly the condition retrieval/evaluation.py uses to
     score a hit, so a label can never be unreachable; and
  2. the answer_phrase does NOT occur in its own question, so a retrieval hit is
     retrieval, not a keyword echo.

Also reports the per-pack in-corpus and out-of-corpus counts and the grand
total. Exits non-zero, listing every offender, if any check fails or the total
in-corpus count is below 200. Run: python eval/check_questions.py
"""
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sagerag.packs.registry import pack_dir as find_pack  # noqa: E402

MIN_IN_CORPUS = 200


def chunk_texts_by_doc(pack_dir: Path) -> dict[str, list[str]]:
    con = sqlite3.connect(pack_dir / "pack.db")
    rows = con.execute(
        "select s.rel_path, ch.text from chunks ch join sources s on ch.source_id = s.id"
    ).fetchall()
    con.close()
    by_doc: dict[str, list[str]] = {}
    for rel_path, text in rows:
        by_doc.setdefault(rel_path, []).append((text or "").lower())
    return by_doc


def main() -> int:
    files = sorted(ROOT.glob("eval/questions-*.json"))
    if not files:
        print("no eval/questions-*.json files found", file=sys.stderr)
        return 1

    failures: list[str] = []
    total_in = 0
    total_out = 0

    for f in files:
        doc = json.loads(f.read_text(encoding="utf-8"))
        pack = doc["pack"]
        pack_dir = find_pack(ROOT / "packs", pack)
        if not (pack_dir / "pack.db").exists():
            failures.append(f"{f.name}: pack {pack} is not built at {pack_dir}")
            continue
        by_doc = chunk_texts_by_doc(pack_dir)
        in_n = out_n = 0
        for i, q in enumerate(doc["questions"]):
            if not q.get("in_corpus"):
                out_n += 1
                continue
            in_n += 1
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
                failures.append(f"{tag}: phrase not found in any single chunk of {adoc}")
            if phrase in question:
                failures.append(f"{tag}: phrase appears in its own question (keyword echo)")
        print(f"{f.name}: pack={pack}  in_corpus={in_n}  out_of_corpus={out_n}")
        if out_n < 5:
            failures.append(f"{f.name}: only {out_n} out-of-corpus items (need >= 5)")
        total_in += in_n
        total_out += out_n

    print(f"TOTAL in_corpus={total_in}  out_of_corpus={total_out}")
    if total_in < MIN_IN_CORPUS:
        failures.append(f"total in_corpus {total_in} is below the required {MIN_IN_CORPUS}")

    if failures:
        print(f"\nFAILED ({len(failures)}):")
        for line in failures:
            print("  -", line)
        return 1
    print("\nOK: every phrase is in its document and absent from its question.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Does a passage cut to its best sentences still hold the answer?

Over MCP each passage is cut to four sentences, and the full page is a second call. For each
held-out question whose answer passage is among the first eight, this counts how often the answer
phrase is still there at each number of sentences, and how many words come back.

Usage: `python eval/short_results.py`. Writes eval/short_results.json.
"""
import json
import statistics
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from check_questions import faults, report  # noqa: E402

from sagerag.inference.embedding import default_embedder  # noqa: E402
from sagerag.inference.pruning import cap_sentences  # noqa: E402
from sagerag.inference.reranking import default_reranker  # noqa: E402
from sagerag.packs.registry import pack_dir  # noqa: E402
from sagerag.retrieval.search import SearchModels, SearchSettings, retrieve  # noqa: E402
from sagerag.signals import new_emitter  # noqa: E402

SENTENCES = (1, 2, 3, 4, 6, 0)  # 0: the whole passage

found = faults()
if found:
    report(found)
    raise SystemExit(1)

embedder, reranker = default_embedder(), default_reranker()
out = {}
for file in sorted(ROOT.glob("eval/questions-*.json")):
    asked = json.loads(file.read_text(encoding="utf-8"))
    held, words, listed = {n: 0 for n in SENTENCES}, {n: [] for n in SENTENCES}, 0
    questions = [q for q in asked["questions"] if q["in_corpus"]]
    for q in questions:
        with tempfile.TemporaryDirectory() as place:
            rows = retrieve([pack_dir(ROOT / "packs", asked["pack"])], q["question"], SearchSettings(),
                            SearchModels(embedder, reranker), emit=new_emitter().emit,
                            trace_path=Path(place) / "trace.json").packs[0].rows
        answer = q["answer_phrase"].lower()
        right = next((r for r in rows if answer in r.text.lower()), None)
        listed += right is not None
        for n in SENTENCES:
            short = [cap_sentences(reranker, q["question"], r.text, n) for r in rows]
            words[n].append(sum(len(t.split()) for t in short))
            held[n] += right is not None and answer in short[rows.index(right)].lower()
    out[asked["pack"]] = {
        "questions": len(questions),
        "answer_passage_in_first_8": listed,
        "still_holds_the_answer": {n: held[n] for n in SENTENCES},
        "median_words_returned": {n: statistics.median(words[n]) for n in SENTENCES},
    }
    print(asked["pack"], f"answer passage listed for {listed} of {len(questions)}")
    for n in SENTENCES:
        print(f"  {n or 'all'} sentences: answer kept in {100 * held[n] / listed:.0f}%, median {statistics.median(words[n]):.0f} words", flush=True)
(ROOT / "eval" / "short_results.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")

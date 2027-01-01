"""style_trial.py -- try style transfer and look at it.

Not a test and not a scored eval: style transfer is stochastic, so there is no
honest pass/fail. This builds a real pack in a sharply marked voice, fills a
voice template with the passages SageRAG serves, and generates the same task
through a local model twice -- once plain, once with the block as the voice
instruction -- then prints both so a person can read whether the voice landed.

Run: python eval/style_trial.py   (needs Ollama with a text model, and the
in-process Qwen3 embedder for the build).
"""
from __future__ import annotations

import json
import sys
import tempfile
import urllib.request
from pathlib import Path

from sagerag.indexing.build import BuildSettings, BuildTools, Profile, build_pack
from sagerag.inference.embedding import default_embedder
from sagerag.retrieval.search import SearchModels, SearchSettings, retrieve
from sagerag.signals import new_emitter

MODELS = [
    ("small", "llama3.2:1b"),
    ("medium", "qwen2.5:7b-instruct"),
    ("large", "deepseek-v4-pro:cloud"),
]
TASK = "Write four sentences about a man coming home from work to an empty apartment."

# A deliberately strong, recognizable voice so transfer is visible to the eye:
# very short declarative sentences, concrete nouns, flat affect, no subordination.
EXEMPLARS = {
    "a.md": (
        "The dog died. We buried it behind the shed. The ground was hard. "
        "Nobody spoke. The rain came later. It always does.\n"
    ),
    "b.md": (
        "He drank the coffee. It was bad. He drank it anyway. The light was gray. "
        "The street was empty. A car passed. Then nothing.\n"
    ),
    "c.md": (
        "She packed one bag. She left the key on the table. She did not look back. "
        "The bus was late. She waited. The cold got into her hands.\n"
    ),
}
DESCRIPTION = (
    "Very short declarative sentences. Concrete nouns, plain words. Flat affect. "
    "No subordinate clauses. No adjectives of feeling."
)

TEMPLATE = (
    "Match this voice. Do not use it as fact; do not copy its wording.\n\n"
    f"{DESCRIPTION}\n\n{{{{passages}}}}\n"
)


def generate(model: str, prompt: str, num_predict: int = 160) -> str:
    body = json.dumps({
        "model": model, "prompt": prompt, "stream": False,
        "options": {"num_predict": num_predict, "temperature": 0.7, "seed": 7},
    }).encode("utf-8")
    req = urllib.request.Request(
        "http://localhost:11434/api/generate", data=body,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read())["response"].strip()


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        src = tmp / "voice"
        src.mkdir()
        for name, text in EXEMPLARS.items():
            (src / name).write_text(text, encoding="utf-8")
        pack = tmp / "packs" / "demo-voice" / "pack.db"
        settings, tools = BuildSettings(profile=Profile.PROSE), BuildTools(default_embedder())
        code = build_pack("demo-voice", src, pack, settings, tools, new_emitter().emit)
        if code != 0:
            print(f"build failed (exit {code})", file=sys.stderr)
            return 1
        res = retrieve([pack.parent], TASK, SearchSettings(template=TEMPLATE), SearchModels(),
                       emit=new_emitter().emit, trace_path=tmp / "t.json")
        block = res.blocks[0]

    plain_prompt = f"Task: {TASK}\nWrite only the paragraph."
    styled_prompt = (
        "You must write in a required voice, described and shown below.\n\n"
        f"{block}\n\nTask: {TASK}\nWrite only the paragraph, in that voice."
    )

    def run(model: str, prompt: str) -> str:
        try:
            return generate(model, prompt)
        except Exception as exc:  # one model down must not sink the trial
            return f"[generation failed: {type(exc).__name__}: {exc}]"

    print("=" * 70)
    print(f"TASK:  {TASK}")
    print("=" * 70)
    print("\n--- block served to the model ---\n")
    print(block)

    for size, model in MODELS:
        print("\n" + "#" * 70)
        print(f"{size.upper()}  --  {model}")
        print("#" * 70)
        print("\nBASELINE (no block):\n")
        print(run(model, plain_prompt))
        print("\nWITH THE BLOCK:\n")
        print(run(model, styled_prompt))
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

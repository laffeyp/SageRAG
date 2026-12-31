"""Record what SageRAG does now, or compare it with what was recorded.

    python scripts/saved_outputs.py record
    python scripts/saved_outputs.py compare

It runs the installed command and talks to the server as a client does, so it does not
depend on where any function lives. It covers the help texts, the MCP surface, one search
and one page of each pack, and what a build stores from a short PDF and a text file, by
both ways of dividing a PDF. A document's text is kept as a hash, never as text.
"""
import asyncio
import hashlib
import json
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import sqlite_vec
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
SAVED = ROOT / "scripts" / "saved_outputs.json"
COMMAND = str(Path(sys.executable).with_name("sagerag"))
COMMANDS = ["add", "check", "remove", "build", "packs", "fetch", "inspect", "query", "open", "repl", "serve"]
QUESTION = "how should a long piece of work be divided into parts"
SOURCES = [ROOT / "corpora/writing/elements-of-style.txt",
           Path.home() / "pdfs/Software Architecture Patterns.pdf"]


def digest(value) -> str:
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def run(*args: str, cwd: Path = ROOT) -> dict:
    done = subprocess.run([COMMAND, *args], cwd=cwd, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return {"exit": done.returncode, "out": digest(done.stdout)}


def built_packs() -> list[str]:
    registry = json.loads((ROOT / "registry.json").read_text())
    return [n for n in registry if (ROOT / "packs" / n / "pack.db").is_file()]


async def served() -> dict:
    server = StdioServerParameters(command=COMMAND, args=["serve", "--dir", str(ROOT)])
    found = {}
    async with stdio_client(server) as (read, write), ClientSession(read, write) as client:
        await client.initialize()
        found["tools"] = {t.name: digest([t.description, t.inputSchema]) for t in (await client.list_tools()).tools}
        found["prompts"] = digest([p.model_dump(mode="json") for p in (await client.list_prompts()).prompts])
        found["resources"] = digest([r.model_dump(mode="json") for r in (await client.list_resources()).resources])
        for pack in built_packs():
            answer = await client.call_tool("retrieve", {"query": QUESTION, "packs": [pack], "sentences": 2})
            trace = json.loads((ROOT / "last_trace.json").read_text())["packs"][0]
            found[f"search {pack}"] = {
                "text": digest(answer.content[0].text), "returned": trace["returned"],
                "fused": [round(f["score"], 6) for f in trace["fused"]],
                "distances": [round(d["distance"], 3) for d in trace["dense"][:8]]}
            document = json.loads((await client.read_resource(f"sagerag://pack/{pack}")).contents[0].text)["documents"][0]
            page = await client.call_tool("open_page", {"pack": pack, "document": document["document"], "page": 3})
            found[f"page {pack}"] = digest(page.content[0].text)
        refused = await client.call_tool("retrieve", {"query": QUESTION, "packs": ["no-such-pack"]})
        found["unknown pack"] = digest(refused.content[0].text)
    return found


def stored(db: Path) -> dict:
    conn = sqlite3.connect(db)
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)

    def rows(query: str) -> list:
        return [list(r) for r in conn.execute(query)]
    vectors = {i: [round(x, 2) for x in struct.unpack(f"{len(v) // 4}f", v)[:16]]
               for i, v in rows("SELECT rowid, embedding FROM vec_chunks")}
    chunks = rows("SELECT s.rel_path, c.text, c.section, c.kind, c.page, c.title, c.part, c.id "
                  "FROM chunks c JOIN sources s ON s.id = c.source_id ORDER BY s.rel_path, c.id")
    return {
        "passages": len(chunks), "passage rows": digest([c[:-1] for c in chunks]),
        "vectors": digest([vectors[c[-1]] for c in chunks]),
        "pages": digest(rows("SELECT s.rel_path, p.number, p.text FROM pages p "
                             "JOIN sources s ON s.id = p.source_id ORDER BY 1, 2")),
        "figures": digest(rows("SELECT page, bbox, caption FROM figures ORDER BY id")),
        "schema": digest(rows("SELECT name, sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY name")),
    }


def built() -> dict:
    found = {}
    with tempfile.TemporaryDirectory() as made:
        here = Path(made)
        (here / "docs").mkdir()
        for source in SOURCES:
            shutil.copy2(source, here / "docs")
        for structure in ("docling", "own"):
            run("add", "docs", "--name", structure, "--structure", structure, cwd=here)
            done = run("build", structure, "--signals-out", f"{structure}.jsonl", cwd=here)
            pack = here / "packs" / structure
            meta = json.loads((pack / "pack.json").read_text())
            meta.pop("built_at")
            tags = [json.loads(line)["tag"] for line in (here / f"{structure}.jsonl").read_text().splitlines()]
            found[structure] = {"exit": done["exit"], "pack.json": meta, "signals": sorted(tags), **stored(pack / "pack.db")}
        found["registry"] = digest((here / "registry.json").read_text().replace(str(here.resolve()), ""))
        found["check"] = run("check", "docs", cwd=here)
        found["query"] = run("query", "docling", QUESTION, "--top", "3", cwd=here)
        found["remove refused"] = run("remove", "docling", SOURCES[0].name, cwd=here)
        found["removed"] = run("remove", "docling", SOURCES[0].name, "--yes", cwd=here)
        found["after"] = stored(here / "packs/docling/pack.db")["passages"]
    return found


def now() -> dict:
    with ThreadPoolExecutor() as pool:  # the server and the builds do not touch each other
        from_server, from_builds = pool.submit(lambda: asyncio.run(served())), pool.submit(built)
        return {"help": {"main": run(), **{c: run(c, "--help") for c in COMMANDS}},
                "errors": {"unknown pack": run("query", "nope", "x"), "bad file": run("add", "nope", "--name", "x")},
                "packs": run("packs"), "served": from_server.result(), "built": from_builds.result()}


def differences(old, new, at: str = "") -> list[str]:
    if isinstance(old, dict) and isinstance(new, dict):
        return [d for k in sorted({*old, *new}) for d in differences(old.get(k), new.get(k), f"{at}/{k}")]
    return [] if old == new else [f"{at}: was {str(old)[:90]}, is {str(new)[:90]}"]


def main() -> int:
    if sys.argv[1:] == ["record"]:
        SAVED.write_text(json.dumps(now(), indent=1, sort_keys=True) + "\n")
        print(f"recorded {SAVED.relative_to(ROOT)}")
        return 0
    if sys.argv[1:] == ["compare"]:
        found = differences(json.loads(SAVED.read_text()), json.loads(json.dumps(now())))
        print("\n".join(found) or "the same")
        return 1 if found else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

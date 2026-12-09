"""corpus.py -- the corpus manifest and `stylerag fetch` (spec: productionization §1.1-1.2).

`corpus.json` at the project root is the source of truth for every pack's
documents. `corpora/` is git-ignored and rebuilt from the manifest by
`fetch_corpus`, so the source documents are reproducible, not hoarded bytes.

Each document pins a `sha256`; after a download, `fetch_corpus` verifies it and
flags a mismatch rather than trusting the transfer. A document whose `source` is
`{"kind": "local"}` has no redistributable URL (e.g. a copyrighted book): it is
never fetched, and its absence is reported, not an error that fails the run.

This module provisions inputs; it is not part of the build or retrieve behavior
the signal vocabulary describes, so it emits no signal (an agent-resolved
decision recorded at sprint 016 close). Its contract is the files on disk and
the exit code.
"""
from __future__ import annotations

import hashlib
import json
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

_USER_AGENT = "stylerag-corpus-fetch"  # generic; never carries the user's identity
_CHUNK = 1 << 16


def load_manifest(path: Path) -> dict:
    """Load and minimally validate corpus.json."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if "packs" not in data or not isinstance(data["packs"], dict):
        raise ValueError(f"{path}: manifest has no 'packs' object")
    return data


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(_CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def _download(url: str, dest: Path) -> None:
    """Stream `url` to `dest` (atomic via a .part temp), following redirects."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as resp, tmp.open("wb") as out:
        for block in iter(lambda: resp.read(_CHUNK), b""):
            out.write(block)
    tmp.replace(dest)


@dataclass
class FetchResult:
    present: list[str] = field(default_factory=list)       # already on disk, hash matched
    fetched: list[str] = field(default_factory=list)       # downloaded, hash matched
    mismatch: list[str] = field(default_factory=list)      # on disk or downloaded, hash differs
    missing_local: list[str] = field(default_factory=list)  # local-source, not on disk, cannot fetch
    failed: list[tuple[str, str]] = field(default_factory=list)  # (ref, error) network/IO failure

    def exit_code(self) -> int:
        if self.failed:
            return 1
        if self.mismatch or self.missing_local:
            return 2
        return 0


def fetch_corpus(manifest: dict, corpora_dir: Path, report=lambda s: None) -> FetchResult:
    """Restore `corpora/` from the manifest; verify each file's sha256.

    `report` is called with one human-readable line per document (for stderr).
    A URL document on disk with a matching hash is skipped; a missing or changed
    one is (re)downloaded and re-verified. A local-source document is only
    checked for presence. Returns a FetchResult; callers derive the exit code.
    """
    corpora_dir = Path(corpora_dir)
    res = FetchResult()
    for pack_name, pack in manifest["packs"].items():
        for doc in pack.get("documents", []):
            ref = f"{pack_name}/{doc['path']}"
            dest = corpora_dir / pack_name / doc["path"]
            want = doc["sha256"]
            source = doc.get("source", {})
            kind = source.get("kind")

            if dest.exists() and sha256_file(dest) == want:
                res.present.append(ref)
                report(f"present  {ref}")
                continue

            if kind == "local":
                if dest.exists():
                    res.mismatch.append(ref)
                    report(f"MISMATCH {ref} (local copy; sha256 differs from manifest)")
                else:
                    res.missing_local.append(ref)
                    report(f"MISSING  {ref} (local source: {source.get('reason', 'no url')}; provide it by hand)")
                continue

            if kind != "url":
                res.failed.append((ref, f"unknown source kind {kind!r}"))
                report(f"FAILED   {ref} (unknown source kind {kind!r})")
                continue

            try:
                report(f"fetching {ref} <- {source['url']}")
                _download(source["url"], dest)
            except Exception as exc:  # network / IO / HTTP
                res.failed.append((ref, str(exc)))
                report(f"FAILED   {ref} ({exc})")
                continue

            got = sha256_file(dest)
            if got == want:
                res.fetched.append(ref)
                report(f"fetched  {ref} (sha256 ok)")
            else:
                res.mismatch.append(ref)
                report(f"MISMATCH {ref} (downloaded sha256 {got[:12]} != manifest {want[:12]})")
    return res

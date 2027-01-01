"""The books the tests and the test questions are made from, and fetching those that have an address.

`corpus.json` pins each document by its SHA-256. A document that was downloaded is checked
against it. One marked `local` has no address: it is never fetched, and is reported when it
is not there.

    python eval/corpus.py [--manifest PATH] [--corpora-dir DIR]

Exit codes: 0 every document present or fetched with a matching hash; 2 a hash mismatch or a
missing local document (reported, not fatal); 1 a network or IO failure or a missing manifest.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sagerag.document import ENCODING

PACKS_KEY = "packs"
READ_BYTES = "rb"
PARTIAL_SUFFIX = ".part"
WRITE_BYTES = "wb"
DOCUMENTS = "documents"
USER_AGENT = "User-Agent"
SHA256 = "sha256"
SOURCE = "source"
KIND = "kind"
LOCAL_KIND = "local"
URL_KIND = "url"
PATH = "path"
REASON = "reason"

CORPORA_FOLDER = "corpora"
MANIFEST = "corpus.json"
_USER_AGENT = "sagerag-corpus-fetch"  # generic; never carries the user's identity
_CHUNK = 1 << 16

LineReport = Callable[[str], object]  # is handed one line about each document, for a person


def load_manifest(path: Path) -> dict[str, Any]:
    """Load and minimally validate corpus.json."""
    data: dict[str, Any] = json.loads(Path(path).read_text(encoding=ENCODING))
    if PACKS_KEY not in data or not isinstance(data[PACKS_KEY], dict):
        raise ValueError(f"{path}: manifest has no 'packs' object")
    return data


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open(READ_BYTES) as f:
        for block in iter(lambda: f.read(_CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def _download(url: str, dest: Path) -> None:
    """Stream `url` to `dest` (atomic via a .part temp), following redirects."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + PARTIAL_SUFFIX)
    req = urllib.request.Request(url, headers={USER_AGENT: _USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as resp, tmp.open(WRITE_BYTES) as out:
        for block in iter(lambda: resp.read(_CHUNK), b""):
            out.write(block)
    tmp.replace(dest)


@dataclass
class FetchResult:
    present: list[str] = field(default_factory=list)  # already on disk, hash matched
    fetched: list[str] = field(default_factory=list)  # downloaded, hash matched
    mismatch: list[str] = field(default_factory=list)  # on disk or downloaded, hash differs
    missing_local: list[str] = field(default_factory=list)  # local-source, not on disk, cannot fetch
    failed: list[tuple[str, str]] = field(default_factory=list)  # (ref, error) network/IO failure

    def exit_code(self) -> int:
        if self.failed:
            return 1
        if self.mismatch or self.missing_local:
            return 2
        return 0


def _check_local(ref: str, dest: Path, source: Mapping[str, str], res: FetchResult, report: LineReport) -> None:
    """A document with no address: say whether it differs from the manifest or is not there."""
    if dest.exists():
        res.mismatch.append(ref)
        report(f"MISMATCH {ref} (local copy; sha256 differs from manifest)")
    else:
        res.missing_local.append(ref)
        report(f"MISSING  {ref} (local source: {source.get(REASON, 'no url')}; provide it by hand)")


def _fetch(
    ref: str, source: Mapping[str, str], dest: Path, want: str, res: FetchResult, report: LineReport
) -> None:
    """Download one document and check what arrived."""
    try:
        report(f"fetching {ref} <- {source[URL_KIND]}")
        _download(source[URL_KIND], dest)
    except Exception as exc:  # noqa: BLE001 - network, IO or HTTP: reported, and the others go on
        res.failed.append((ref, str(exc)))
        report(f"FAILED   {ref} ({exc})")
        return
    got = sha256_file(dest)
    if got == want:
        res.fetched.append(ref)
        report(f"fetched  {ref} (sha256 ok)")
    else:
        res.mismatch.append(ref)
        report(f"MISMATCH {ref} (downloaded sha256 {got[:12]} != manifest {want[:12]})")


def _restore(ref: str, doc: Mapping[str, Any], dest: Path, res: FetchResult, report: LineReport) -> None:
    """Make one document of the manifest be at `dest`, or record why it is not."""
    want = doc[SHA256]
    source = doc.get(SOURCE, {})
    kind = source.get(KIND)
    if dest.exists() and sha256_file(dest) == want:
        res.present.append(ref)
        report(f"present  {ref}")
    elif kind == LOCAL_KIND:
        _check_local(ref, dest, source, res, report)
    elif kind != URL_KIND:
        res.failed.append((ref, f"unknown source kind {kind!r}"))
        report(f"FAILED   {ref} (unknown source kind {kind!r})")
    else:
        _fetch(ref, source, dest, want, res, report)


def fetch_corpus(manifest: dict[str, Any], corpora_dir: Path, report: LineReport = lambda s: None) -> FetchResult:
    """Restore `corpora/` from the manifest; verify each file's sha256.

    `report` is called with one human-readable line per document (for stderr).
    A URL document on disk with a matching hash is skipped; a missing or changed
    one is (re)downloaded and re-verified. A local-source document is only
    checked for presence. Returns a FetchResult; callers derive the exit code.
    """
    corpora_dir = Path(corpora_dir)
    res = FetchResult()
    for pack_name, pack in manifest[PACKS_KEY].items():
        for doc in pack.get(DOCUMENTS, []):
            ref = f"{pack_name}/{doc[PATH]}"
            _restore(ref, doc, corpora_dir / pack_name / doc[PATH], res, report)
    return res


def main() -> int:
    parser = argparse.ArgumentParser(description="Download the free books of corpus.json and check the rest.")
    parser.add_argument("--manifest", default=MANIFEST, metavar="PATH")
    parser.add_argument("--corpora-dir", default=CORPORA_FOLDER, metavar="DIR")
    args = parser.parse_args()
    if not Path(args.manifest).is_file():
        print(f"error: manifest not found: {args.manifest}", file=sys.stderr)
        return 1
    res = fetch_corpus(load_manifest(args.manifest), args.corpora_dir, report=lambda s: print(s, file=sys.stderr))
    print(
        f"present {len(res.present)}  fetched {len(res.fetched)}  "
        f"mismatch {len(res.mismatch)}  missing-local {len(res.missing_local)}  "
        f"failed {len(res.failed)}"
    )
    return res.exit_code()


if __name__ == "__main__":
    raise SystemExit(main())

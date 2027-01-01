"""The signals the program emits: their locked vocabulary, the emitter, and test assertions.

A payload field that a tag does not declare raises ValueError. The vocabulary is read from
`signals/` in the repository, or from the copy inside the installed package.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from enum import StrEnum
from importlib.resources import files
from pathlib import Path
from typing import Any, Union

from sagerag.document import ENCODING
from sagerag.vendor.sdd import Signal, SignalEmitter, SignalVocabulary

TAGS = "tags"
CATEGORY = "category"
PAYLOAD = "payload"
OPTIONAL_PAYLOAD = "optional_payload"
NOTE = "note"
WRITE = "w"
NAME = "name"
VOCABULARY_PACKAGE = "sagerag.vocab"

DEFAULT_VOCABULARY_PATH = "signals/0.7.json"
VOCAB_VERSION = "0.7"
_PROJECT_ROOT = Path(__file__).resolve().parent.parent

Emit = Callable[..., object]  # what a step is handed to signal with: a tag, then its payload fields
SignalSource = Union[SignalEmitter, Iterable[Signal]]  # what the assertions read


class Tag(StrEnum):
    """Every signal in the locked vocabulary. A test holds the two together."""

    SOURCE_REGISTERED = "SOURCE_REGISTERED"
    BUILD_STARTED = "BUILD_STARTED"
    SOURCE_READ = "SOURCE_READ"
    SOURCE_EXTRACTED = "SOURCE_EXTRACTED"
    OCR_RAN = "OCR_RAN"
    FIGURE_CAPTIONED = "FIGURE_CAPTIONED"
    FIGURE_UNCAPTIONED = "FIGURE_UNCAPTIONED"
    FIGURE_SKIPPED = "FIGURE_SKIPPED"
    SOURCE_UNCHANGED = "SOURCE_UNCHANGED"
    SOURCE_REMOVED = "SOURCE_REMOVED"
    SOURCE_SKIPPED = "SOURCE_SKIPPED"
    SOURCE_CHUNKED = "SOURCE_CHUNKED"
    PACK_WRITTEN = "PACK_WRITTEN"
    BUILD_COMPLETE = "BUILD_COMPLETE"
    EMBED_BATCH_REQUESTED = "EMBED_BATCH_REQUESTED"
    EMBED_BATCH_RETURNED = "EMBED_BATCH_RETURNED"
    EMBED_FAILED = "EMBED_FAILED"
    QUERY_RECEIVED = "QUERY_RECEIVED"
    QUERY_EMBEDDED = "QUERY_EMBEDDED"
    QUERY_EMBED_FAILED = "QUERY_EMBED_FAILED"
    DENSE_RANKED = "DENSE_RANKED"
    KEYWORD_RANKED = "KEYWORD_RANKED"
    RESULTS_FUSED = "RESULTS_FUSED"
    CONTEXT_BLOCK_BUILT = "CONTEXT_BLOCK_BUILT"
    RETRIEVE_COMPLETE = "RETRIEVE_COMPLETE"
    QUERY_UNANSWERED = "QUERY_UNANSWERED"
    PAGE_OPENED = "PAGE_OPENED"
    PAGE_REFUSED = "PAGE_REFUSED"
    SERVER_STARTED = "SERVER_STARTED"
    TOOLS_LISTED = "TOOLS_LISTED"
    TOOL_CALLED = "TOOL_CALLED"
    PROMPT_LISTED = "PROMPT_LISTED"
    PROMPT_ACTIVATED = "PROMPT_ACTIVATED"
    SESSION_PACKS_CHANGED = "SESSION_PACKS_CHANGED"
    RESOURCE_LISTED = "RESOURCE_LISTED"
    RESOURCE_READ = "RESOURCE_READ"
    SERVER_STOPPED = "SERVER_STOPPED"
    TRACE_READ = "TRACE_READ"
    PACKS_LISTED = "PACKS_LISTED"


class StrictSignalVocabulary(SignalVocabulary):
    """SignalVocabulary that also rejects payload fields the tag does not declare.

    The kit's validate() checks unknown tags and missing required fields. This
    subclass adds the project's strict posture on top: any field not listed in
    the tag's `payload` or `optional_payload` raises ValueError.
    """

    def validate(self, tag: str, payload: dict[str, Any]) -> None:
        super().validate(tag, payload)
        spec = self._schema[tag]
        allowed = set(spec.get(PAYLOAD, [])) | set(spec.get(OPTIONAL_PAYLOAD, []))
        extras = sorted(f for f in payload if f not in allowed)
        if extras:
            raise ValueError(f"Signal '{tag}' has payload fields not in its vocabulary entry: {extras}")


def _resolve(path: Union[str, Path]) -> Path:
    """Resolve a vocabulary path: as given if it exists, else at the repo root
    (development), else the copy shipped inside the package (installed command)."""
    p = Path(path)
    if p.is_absolute() or p.exists():
        return p
    root = _PROJECT_ROOT / p
    if root.exists():
        return root
    # Installed outside the repo: load the locked vocabulary shipped as package data.
    return Path(str(files(VOCABULARY_PACKAGE) / Path(path).name))


def load_vocabulary(path: Union[str, Path] = DEFAULT_VOCABULARY_PATH) -> StrictSignalVocabulary:
    """Load a locked vocabulary JSON file into a strict SignalVocabulary."""
    raw = json.loads(_resolve(path).read_text(encoding=ENCODING))
    schema: dict[str, dict[str, Any]] = {}
    for tag in raw[TAGS]:
        schema[tag[NAME]] = {
            CATEGORY: tag[CATEGORY],
            PAYLOAD: list(tag.get(PAYLOAD, [])),
            OPTIONAL_PAYLOAD: list(tag.get(OPTIONAL_PAYLOAD, [])),
            NOTE: tag.get(NOTE, ""),
        }
    return StrictSignalVocabulary(schema)


def new_emitter(
    path: Union[str, Path] = DEFAULT_VOCABULARY_PATH,
    max_buffer: int | None = None,
) -> SignalEmitter:
    """Return a fresh SignalEmitter bound to the strict locked vocabulary.

    max_buffer is None (unbounded) by default: a one-shot CLI run is an audit
    log and must keep its whole trace, including BUILD_STARTED, however many
    signals a large build emits. A long-lived process (the MCP server) passes a
    finite bound so its buffer does not grow without limit.
    """
    return SignalEmitter(load_vocabulary(path), max_buffer=max_buffer)  # type: ignore[arg-type]  # None: unbounded



def _signals(source: SignalSource) -> list[Signal]:
    if isinstance(source, SignalEmitter):
        return source.snapshot()
    return list(source)


def dump_jsonl(emitter: SignalEmitter, path: Union[str, Path]) -> None:
    """Write the emitter's current snapshot to `path`, one JSON object per line."""
    with open(path, WRITE, encoding=ENCODING) as fh:
        for sig in emitter.snapshot():
            fh.write(json.dumps(sig.to_dict()) + "\n")


def assert_signal(source: SignalSource, tag: str, **partial: object) -> Signal:
    """Assert some captured signal has `tag` and a payload matching every key in `partial`.

    `source` is a SignalEmitter or a list of Signals (a snapshot). Returns the
    first matching signal.
    """
    candidates = [s for s in _signals(source) if s.tag == tag]
    if not candidates:
        raise AssertionError(f"No signal with tag '{tag}' captured")
    for sig in candidates:
        if all(k in sig.payload and sig.payload[k] == v for k, v in partial.items()):
            return sig
    raise AssertionError(
        f"Signal '{tag}' captured {len(candidates)}x but none matched {partial}; "
        f"payloads: {[s.payload for s in candidates]}"
    )


def assert_no_signal(source: SignalSource, tag: str) -> None:
    """Assert no captured signal has `tag`."""
    found = [s for s in _signals(source) if s.tag == tag]
    if found:
        raise AssertionError(f"Unexpected signal '{tag}' captured {len(found)}x")

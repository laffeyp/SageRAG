"""Signal spine: the sole home of StyleRAG's signal machinery.

Loads the locked vocabulary (signals/0.1.json) into a SignalEmitter from the
vendored kit library, enforces the strict validator-extras posture (a payload
field outside a tag's `payload` + `optional_payload` raises ValueError), writes
captured signals to JSONL, and provides the assert_signal / assert_no_signal
test primitives.

This module emits no vocabulary tags itself.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable, Union

from stylerag.vendor.sdd import Signal, SignalEmitter, SignalVocabulary

DEFAULT_VOCABULARY_PATH = "signals/0.5.json"

_PROJECT_ROOT = Path(__file__).resolve().parent.parent


class StrictSignalVocabulary(SignalVocabulary):
    """SignalVocabulary that also rejects payload fields the tag does not declare.

    The kit's validate() checks unknown tags and missing required fields. This
    subclass adds the project's strict posture on top: any field not listed in
    the tag's `payload` or `optional_payload` raises ValueError.
    """

    def validate(self, tag: str, payload: dict) -> None:
        super().validate(tag, payload)
        spec = self._schema[tag]
        allowed = set(spec.get("payload", [])) | set(spec.get("optional_payload", []))
        extras = sorted(f for f in payload if f not in allowed)
        if extras:
            raise ValueError(
                f"Signal '{tag}' has payload fields not in its vocabulary entry: {extras}"
            )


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
    from importlib.resources import files
    return Path(str(files("stylerag.vocab") / Path(path).name))


def load_vocabulary(path: Union[str, Path] = DEFAULT_VOCABULARY_PATH) -> StrictSignalVocabulary:
    """Load a locked vocabulary JSON file into a strict SignalVocabulary."""
    raw = json.loads(_resolve(path).read_text(encoding="utf-8"))
    schema: dict[str, dict] = {}
    for tag in raw["tags"]:
        schema[tag["name"]] = {
            "category": tag["category"],
            "payload": list(tag.get("payload", [])),
            "optional_payload": list(tag.get("optional_payload", [])),
            "note": tag.get("note", ""),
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
    return SignalEmitter(load_vocabulary(path), max_buffer=max_buffer)


SignalSource = Union[SignalEmitter, Iterable[Signal]]


def _signals(source: SignalSource) -> list[Signal]:
    if isinstance(source, SignalEmitter):
        return source.snapshot()
    return list(source)


def dump_jsonl(emitter: SignalEmitter, path: Union[str, Path]) -> None:
    """Write the emitter's current snapshot to `path`, one JSON object per line."""
    with open(path, "w", encoding="utf-8") as fh:
        for sig in emitter.snapshot():
            fh.write(json.dumps(sig.to_dict()) + "\n")


def assert_signal(source: SignalSource, tag: str, **partial: Any) -> Signal:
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

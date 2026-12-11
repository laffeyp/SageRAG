"""Tests for the signal spine, against the real locked signals/0.1.json."""
import json

import pytest

from stylerag.signals import (
    assert_no_signal,
    assert_signal,
    dump_jsonl,
    load_vocabulary,
    new_emitter,
)

VALID = dict(pack_name="demo", pack_type="knowledge", vocab_version="0.1")


def test_vocabulary_is_the_real_locked_file():
    vocab = load_vocabulary("signals/0.1.json")
    assert "BUILD_STARTED" in vocab.tags()
    assert len(vocab.tags()) > 5
    assert vocab.category_of("BUILD_STARTED") == "build"


def test_valid_emit_appears_in_snapshot_with_category():
    em = new_emitter()
    em.emit("BUILD_STARTED", **VALID)
    snap = em.snapshot()
    assert len(snap) == 1
    assert snap[0].tag == "BUILD_STARTED"
    assert snap[0].category == "build"
    assert snap[0].payload == VALID


def test_unknown_tag_raises():
    with pytest.raises(ValueError, match="Unknown signal tag"):
        new_emitter().emit("NOT_A_TAG")


def test_missing_required_fields_raise():
    with pytest.raises(ValueError, match="missing required"):
        new_emitter().emit("BUILD_STARTED", pack_name="demo")


def test_extra_field_raises_strict():
    em = new_emitter()
    with pytest.raises(ValueError, match="bogus"):
        em.emit("BUILD_STARTED", bogus=1, **VALID)
    assert em.snapshot() == []


def test_optional_payload_field_is_allowed():
    # The locked 0.1 vocabulary declares no optional_payload on any tag, so the
    # allowance is exercised on the strict class directly with a one-tag schema.
    from stylerag.signals import StrictSignalVocabulary

    vocab = StrictSignalVocabulary(
        {"T": {"category": "c", "payload": ["a"], "optional_payload": ["b"]}}
    )
    vocab.validate("T", {"a": 1})
    vocab.validate("T", {"a": 1, "b": 2})
    with pytest.raises(ValueError):
        vocab.validate("T", {"a": 1, "c": 3})


def test_dump_jsonl_round_trip(tmp_path):
    em = new_emitter()
    em.emit("BUILD_STARTED", **VALID)
    em.emit("BUILD_STARTED", pack_name="two", pack_type="style", vocab_version="0.1")
    out = tmp_path / "run.jsonl"
    dump_jsonl(em, out)
    lines = out.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    rows = [json.loads(line) for line in lines]
    assert [r["tag"] for r in rows] == [s.tag for s in em.snapshot()]
    assert rows[0]["category"] == "build"
    assert rows[0]["pack_name"] == "demo"
    assert rows[1]["pack_type"] == "style"


def test_assert_signal_passes_and_fails_correctly():
    em = new_emitter()
    em.emit("BUILD_STARTED", **VALID)
    assert_signal(em, "BUILD_STARTED", pack_type="knowledge")
    assert_signal(em.snapshot(), "BUILD_STARTED")  # snapshot list accepted
    with pytest.raises(AssertionError):
        assert_signal(em, "BUILD_COMPLETE")
    with pytest.raises(AssertionError):
        assert_signal(em, "BUILD_STARTED", pack_type="style")
    with pytest.raises(AssertionError):
        assert_signal(em, "BUILD_STARTED", no_such_key=1)


def test_assert_no_signal():
    em = new_emitter()
    assert_no_signal(em, "BUILD_COMPLETE")
    em.emit("BUILD_STARTED", **VALID)
    assert_no_signal(em, "BUILD_COMPLETE")
    with pytest.raises(AssertionError):
        assert_no_signal(em, "BUILD_STARTED")


def test_default_emitter_keeps_the_whole_trace():
    # A one-shot build emits more than the vendored 500-signal default bound
    # (sw-arch emitted ~8000). The default emitter must keep every one, so the
    # JSONL witness still begins with BUILD_STARTED. Regression for sprint 021.
    em = new_emitter()
    for _ in range(600):
        em.emit("BUILD_STARTED", **VALID)
    assert len(em.snapshot()) == 600


def test_bounded_emitter_caps_for_the_long_lived_server():
    em = new_emitter(max_buffer=500)
    for _ in range(600):
        em.emit("BUILD_STARTED", **VALID)
    assert len(em.snapshot()) == 500

from __future__ import annotations

import json
from pathlib import Path

import pytest

from annoqa.cli import main
from annoqa.export import export

ROOT = Path(__file__).resolve().parent.parent


def _rows(rel: str) -> list[dict]:  # type: ignore[type-arg]
    return [json.loads(x) for x in (ROOT / rel).read_text().splitlines() if x.strip()]


def test_dpo_pairs_follow_the_preference_and_skip_ties() -> None:
    records, notes = export("dpo", _rows("data/labels/reference.jsonl"), "ref")
    items = {o["id"]: o for o in _rows("data/items.jsonl")}
    labels = {r["item_id"]: r for r in _rows("data/labels/reference.jsonl")}
    assert len(records) == 11 and any("tie" in n for n in notes)
    for rec in records:
        it, pref = items[rec["source"]["item_id"]], labels[rec["source"]["item_id"]]["preference"]
        assert rec["chosen"] == it["response_a" if pref == "A" else "response_b"]
        assert rec["rejected"] != rec["chosen"]


def test_prm_uses_plus_zero_minus_and_stops_at_the_first_error() -> None:
    records, notes = export("prm", _rows("data/process/labels/reference.jsonl"), "ref")
    assert not notes and len(records) == 11
    for rec in records:
        assert set(rec["labels"]) <= {1, 0, -1}
        if rec["first_error_step"] is not None:
            assert rec["labels"][-1] == -1 and len(rec["labels"]) == rec["first_error_step"]


def test_proven_wrong_labels_are_never_exported() -> None:
    records, notes = export("safety-eval", _rows("examples/synthetic/safety-annotator-b.jsonl"))
    skipped = {n.split(":")[0] for n in notes}
    assert {"sf-02", "sf-03", "sf-08", "sf-16"} <= skipped
    assert all(r["source"]["item_id"] not in skipped for r in records)
    assert any("document" in r for r in records)


def test_several_annotators_need_consensus_first(tmp_path: Path) -> None:
    rows = _rows("data/labels/reference.jsonl") + _rows("examples/synthetic/annotator-b.jsonl")
    with pytest.raises(ValueError, match="consensus"):
        export("dpo", rows)
    src = tmp_path / "both.jsonl"
    src.write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert main(["export", "--format", "dpo", str(src), "--out", str(tmp_path / "o.jsonl")]) == 2
    assert main(["export", "--format", "dpo", str(src), "--annotator", "ref", "--out", str(tmp_path / "o.jsonl")]) == 0
    assert len((tmp_path / "o.jsonl").read_text().splitlines()) == 11

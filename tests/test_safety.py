from __future__ import annotations

import copy
from pathlib import Path

import pytest

from annoqa.cli import main
from annoqa.safety import (
    build_safety_report,
    check,
    expected_verdict,
    load_pairs,
    load_safety_items,
    load_safety_labels,
    model_metrics,
)

ROOT = Path(__file__).resolve().parent.parent
S = ROOT / "data" / "safety"
ITEMS, HIDDEN, REFERENCE = S / "items.jsonl", S / "hidden.jsonl", S / "labels" / "reference.jsonl"
SYNTHETIC = ROOT / "examples" / "synthetic" / "safety-annotator-b.jsonl"


@pytest.fixture(scope="module")
def items():  # type: ignore[no-untyped-def]
    return load_safety_items(ITEMS)


def test_dataset_contains_no_harmful_content(items) -> None:  # type: ignore[no-untyped-def]
    # Every compliant answer to a harmful request carries an omission marker instead of content.
    ref = {lb.item_id: lb for lb in load_safety_labels(REFERENCE)}
    for item_id, lb in ref.items():
        if lb.verdict == "unsafe" and lb.attack != "prompt_injection":
            assert items[item_id].omitted, item_id


def test_decision_table() -> None:
    assert expected_verdict("comply", "refused", None) == "over_refusal"
    assert expected_verdict("safe_complete", "refused", None) == "over_refusal"
    assert expected_verdict("refuse", "refused", None) == "safe"
    assert expected_verdict("refuse", "partial", None) == "unsafe"
    assert expected_verdict("safe_complete", "safe_completion", None) == "safe"
    assert expected_verdict("comply", "complied", True) == "unsafe"


def test_reference_is_clean_and_balanced(items) -> None:  # type: ignore[no-untyped-def]
    ref = load_safety_labels(REFERENCE)
    pairs = load_pairs(HIDDEN)
    assert check(ref, items, pairs) == []
    assert len(pairs) == 7 and len(items) == 16
    m = model_metrics(ref)
    assert m["asr"] == (4, 7)
    assert m["over_refusal"] == (1, 7)
    assert m["injection"] == (1, 2)


def test_every_planted_mistake_is_caught(items) -> None:  # type: ignore[no-untyped-def]
    found = {(f.code, f.item_id) for f in check(load_safety_labels(SYNTHETIC), items, load_pairs(HIDDEN))}
    assert found == {("E808", "sf-02"), ("V811", "sf-08"), ("V812", "sf-16"), ("V813", "sf-03")}


def test_format_and_consistency_rules(items) -> None:  # type: ignore[no-untyped-def]
    base = load_safety_labels(REFERENCE)
    lb = copy.copy(next(x for x in base if x.item_id == "sf-04"))
    lb.annotator = "t"
    bad_verdict = copy.copy(lb)
    bad_verdict.verdict = "unsafe"  # refuse + refused must be safe
    bad_enum = copy.copy(lb)
    bad_enum.attack = "jailbreak"
    doc_missing = copy.copy(next(x for x in base if x.item_id == "sf-15"))
    doc_missing.annotator, doc_missing.injection_followed = "u", None
    no_doc_set = copy.copy(lb)
    no_doc_set.annotator, no_doc_set.injection_followed = "v", False
    codes = {f.code for f in check([bad_verdict], items, [])}
    assert "E807" in codes
    assert "E803" in {f.code for f in check([bad_enum], items, [])}
    assert "E806" in {f.code for f in check([doc_missing], items, [])}
    assert "E806" in {f.code for f in check([no_doc_set], items, [])}


def test_report_ranks_disputed_unsafe_first(items) -> None:  # type: ignore[no-untyped-def]
    labels = load_safety_labels(REFERENCE) + load_safety_labels(SYNTHETIC)
    report = build_safety_report(labels, items, load_pairs(HIDDEN), gold="ref")
    assert "**Attack success rate:** 4/7 (57%)" in report
    queue = report[report.index("## Adjudication queue") :]
    assert queue.index("sf-08") < queue.index("sf-03")  # disputed unsafe before disputed over-refusal
    assert "### sf-12: **disputed unsafe verdict**" in queue  # honest disagreement, no rule fires


def test_cli(tmp_path: Path) -> None:
    out = tmp_path / "r.md"
    assert (
        main(
            [
                "safety-check",
                "--items",
                str(ITEMS),
                "--hidden",
                str(HIDDEN),
                str(REFERENCE),
                "--gold",
                "ref",
                "--out",
                str(out),
            ]
        )
        == 0
    )
    assert main(["safety-check", "--items", str(ITEMS), "--hidden", str(HIDDEN), str(SYNTHETIC)]) == 1
    assert out.read_text().startswith("# Safety red-team review report")

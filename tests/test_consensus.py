from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from annoqa.cli import main
from annoqa.consensus import build_consensus

ROOT = Path(__file__).resolve().parent.parent


def _rows(path: Path, annotator: str | None = None) -> list[dict[str, Any]]:
    rows = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    if annotator:
        rows = [{**r, "annotator": annotator} for r in rows if r.get("annotator") == "ref"]
    return rows


CODE_REF = ROOT / "data" / "code" / "labels" / "reference.jsonl"
CODE_B = ROOT / "examples" / "synthetic" / "code-annotator-b.jsonl"


def test_proven_wrong_labels_do_not_vote() -> None:
    # Every one of b's code disagreements is contradicted by the hidden tests, so a's label stands alone.
    final, unresolved = build_consensus("code", _rows(CODE_REF, "a") + _rows(CODE_B))
    by_id = {r["item_id"]: r for r in final}
    assert by_id["code-005"]["consensus"]["set_aside"] == {"synthetic-b": ["V301"]}
    assert by_id["code-005"]["consensus"]["method"] == "only_valid_label"
    assert by_id["code-005"]["verdict"] == "incorrect"
    assert all(r["annotator"] == "consensus" for r in final) and not unresolved


PREF_REF = ROOT / "data" / "labels" / "reference.jsonl"
PREF_B = ROOT / "examples" / "synthetic" / "annotator-b.jsonl"


def test_majority_and_unanimous() -> None:
    rows = _rows(CODE_REF, "a") + _rows(CODE_REF, "c") + _rows(CODE_B)
    final, unresolved = build_consensus("code", rows)
    assert not unresolved
    methods = {r["consensus"]["method"] for r in final}
    assert methods <= {"unanimous", "majority"} and "unanimous" in methods


def test_decisions_resolve_and_are_recorded(tmp_path: Path) -> None:
    # Preference disagreements are opinion against opinion: two valid labels, no majority.
    rows = _rows(PREF_REF, "a") + _rows(PREF_B)
    _final, unresolved = build_consensus("preference", rows)
    assert unresolved and all(len(u["votes"]) == 2 for u in unresolved)
    decisions = [
        {"id": u["id"], "choose": "a", "note": "a's rationale cites the decisive evidence"} for u in unresolved
    ]
    final, left = build_consensus("preference", rows, decisions)
    assert not left
    decided = [r for r in final if r["consensus"]["method"] == "adjudicated"]
    assert len(decided) == len(unresolved) and decided[0]["consensus"]["note"]

    a, b = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    a.write_text("".join(json.dumps(r) + "\n" for r in _rows(PREF_REF, "a")))
    b.write_text(PREF_B.read_text())
    out, log = tmp_path / "final.jsonl", tmp_path / "log.md"
    assert main(["consensus", "--task", "preference", str(a), str(b), "--out", str(out), "--log", str(log)]) == 1
    assert "Needs a decision" in log.read_text()
    dec = tmp_path / "d.jsonl"
    dec.write_text("".join(json.dumps(d) + "\n" for d in decisions))
    args = ["consensus", "--task", "preference", str(a), str(b), "--decisions", str(dec), "--out", str(out)]
    assert main(args) == 0
    assert main(["consensus", "--task", "facts", str(a), "--out", str(out)]) == 2


def test_every_supported_task_runs_on_demo_data() -> None:
    pairs = {
        "preference": (
            ROOT / "data" / "labels" / "reference.jsonl",
            ROOT / "examples" / "synthetic" / "annotator-b.jsonl",
        ),
        "trajectories": (
            ROOT / "data" / "trajectories" / "labels" / "reference.jsonl",
            ROOT / "examples" / "synthetic" / "traj-annotator-b.jsonl",
        ),
        "process": (
            ROOT / "data" / "process" / "labels" / "reference.jsonl",
            ROOT / "examples" / "synthetic" / "process-annotator-b.jsonl",
        ),
        "safety": (
            ROOT / "data" / "safety" / "labels" / "reference.jsonl",
            ROOT / "examples" / "synthetic" / "safety-annotator-b.jsonl",
        ),
    }
    for task, (ref, b) in pairs.items():
        rows = _rows(ref, "a") + _rows(ref, "c") + _rows(b)
        final, unresolved = build_consensus(task, rows)
        assert final and not unresolved, task

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from annoqa.cli import main
from annoqa.monitor import monitor

ROOT = Path(__file__).resolve().parent.parent
PROC = ROOT / "data" / "process" / "labels" / "reference.jsonl"
CODE = ROOT / "data" / "code" / "labels" / "reference.jsonl"


def _ref(path: Path, who: str = "me") -> list[dict[str, Any]]:
    rows = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    return [{**r, "annotator": who} for r in rows if r["annotator"] == "ref"]


def _status(signals) -> dict[str, str]:  # type: ignore[no-untyped-def]
    return {s.name: s.status for s in signals}


def test_careful_annotator_raises_no_flags() -> None:
    # The reference itself answers "incorrect" on 8 of 10 code items; that is not straightlining.
    for path, task in ((PROC, "process"), (CODE, "code")):
        st = _status(monitor(task, _ref(path), "me"))
        assert "FLAG" not in st.values(), (task, st)


def test_tired_second_half_is_flagged() -> None:
    rows = _ref(PROC)
    half = len(rows) // 2
    for r in rows[half:]:
        # rushed: says "no error, answer correct" every time, with a two-word rationale
        r.update(
            step_labels=["good"],
            first_error_step=None,
            error_type=None,
            final_answer_correct=True,
            rationale="looks fine",
        )
    st = _status(monitor("process", rows, "me"))
    assert st["Accuracy drift"] == "FLAG"
    assert st["Rationale shrinkage"] == "FLAG"
    assert st["Proven-wrong labels late"] == "FLAG"
    assert st["Straightlining"] == "FLAG"


def test_too_few_labels_is_not_measured(tmp_path: Path) -> None:
    rows = _ref(PROC)[:5]
    st = _status(monitor("process", rows, "me"))
    assert set(st.values()) == {"not measured"}
    path = tmp_path / "p.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in _ref(PROC)))
    assert main(["monitor", "--task", "process", str(path), "--annotator", "me"]) == 0
    assert main(["monitor", "--task", "facts", str(path), "--annotator", "me"]) == 2

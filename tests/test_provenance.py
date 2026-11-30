from __future__ import annotations

import json
from pathlib import Path

import pytest

from annoqa import __version__
from annoqa.cli import main
from annoqa.monitor import monitor
from annoqa.practice import REFERENCES, TASKS
from annoqa.provenance import FORMAT, make_meta, migrate, require

ROOT = Path(__file__).resolve().parent.parent
SHIPPED = sorted([*REFERENCES.values(), *(ROOT / "examples" / "synthetic").glob("*.jsonl")])


@pytest.mark.parametrize("path", SHIPPED, ids=lambda p: p.name)
def test_every_shipped_label_file_carries_provenance(path: Path) -> None:
    rows = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    assert rows and all(r["meta"]["format"] == FORMAT for r in rows), f"run annoqa migrate on {path}"


def test_migrate_marks_rows_and_is_idempotent() -> None:
    old = [{"item_id": "x", "annotator": "a"}]
    new, changed = migrate("code", old)
    assert changed == 1 and new[0]["meta"]["migrated"] is True
    assert new[0]["meta"]["tool"] == f"annoqa {__version__}" and new[0]["meta"]["seconds"] is None
    again, changed = migrate("code", new)
    assert changed == 0 and again == new
    with pytest.raises(ValueError, match="unknown label format"):
        migrate("code", [{"meta": {"format": 9}}])


def test_format_one_files_are_rejected_with_a_migration_hint(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="annoqa migrate --task code"):
        require("code", [{"item_id": "x"}], "old.jsonl")
    old = tmp_path / "code.jsonl"
    old.write_text(json.dumps({"item_id": "code-001", "annotator": "me", "verdict": "correct"}) + "\n")
    assert main(["score", "--annotator", "me", "--dir", str(tmp_path)]) == 2
    assert main(["consensus", "--task", "code", str(old), "--out", str(tmp_path / "f.jsonl")]) == 2
    assert main(["migrate", "--task", "code", str(old), "--in-place"]) == 0
    assert json.loads(old.read_text())["meta"]["migrated"] is True
    assert main(["migrate", "--task", "code", str(old)]) == 2  # needs --in-place or --out


def test_blank_files_and_workbench_pages_carry_meta(tmp_path: Path) -> None:
    from annoqa.workbench import page_data

    assert main(["blank", "--annotator", "me", "--dir", str(tmp_path), "--task", "safety"]) == 0
    row = json.loads((tmp_path / "safety.jsonl").read_text().splitlines()[0])
    assert row["meta"] == make_meta("safety")
    assert all(it["blank"]["meta"]["format"] == FORMAT for it in page_data("process", "me")["items"])
    assert set(TASKS) == set(make_meta.__globals__["GUIDELINES"])


def test_monitor_flags_rushed_labels_when_times_exist() -> None:
    rows = [json.loads(x) for x in REFERENCES["process"].read_text().splitlines()]
    rows = [{**r, "annotator": "me"} for r in rows]
    status = {s.name: s.status for s in monitor("process", rows, "me")}
    assert status["Rushed labels"] == "not measured"  # migrated rows have no times
    for i, r in enumerate(rows):
        r["meta"] = {**r["meta"], "seconds": 6 if i % 2 else 120}
    status = {s.name: s.status for s in monitor("process", rows, "me")}
    assert status["Rushed labels"] == "FLAG"

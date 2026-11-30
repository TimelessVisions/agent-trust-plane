from __future__ import annotations

import json
from pathlib import Path

import pytest

from annoqa.cli import main
from annoqa.consensus import build_consensus
from annoqa.practice import REFERENCES, TASKS
from annoqa.provenance import make_meta
from annoqa.schemas import build_schemas, schemas_current, validate, validate_file

ROOT = Path(__file__).resolve().parent.parent


def test_committed_schemas_match_the_code() -> None:
    assert schemas_current() == []
    assert main(["schema", "--check"]) == 0
    assert set(build_schemas()) == set(TASKS)


@pytest.mark.parametrize("task", list(TASKS))
def test_reference_labels_match_their_schema(task: str) -> None:
    assert validate_file(task, REFERENCES[task]) == []


def test_validator_catches_what_it_should() -> None:
    schema = build_schemas()["safety"]
    good = json.loads(REFERENCES["safety"].read_text().splitlines()[0])
    assert validate(good, schema) == []
    assert any("not one of" in p for p in validate({**good, "verdict": "fine"}, schema))
    assert any("missing 'severity'" in p for p in validate({k: v for k, v in good.items() if k != "severity"}, schema))
    assert any("above 3" in p for p in validate({**good, "severity": 4}, schema))
    assert any("expected integer" in p for p in validate({**good, "severity": True}, schema))  # bool is not an int
    assert validate({**good, "consensus": {"method": "majority"}}, schema) == []  # extra blocks are allowed
    marks = build_schemas()["rubrics"]
    row = {"grader": "g", "task_id": "t", "version": "v1", "response_id": "a", "marks": {"r1": True}}
    row["meta"] = make_meta("rubrics")
    assert validate(row, marks) == []
    assert validate({**row, "marks": {"r1": "yes"}}, marks)


def test_consensus_output_is_still_a_valid_label() -> None:
    rows = [json.loads(x) for x in REFERENCES["code"].read_text().splitlines()]
    final, _ = build_consensus("code", rows)
    assert all(validate(r, build_schemas()["code"]) == [] for r in final)


def test_cli_validates_files(tmp_path: Path) -> None:
    bad = tmp_path / "bad.jsonl"
    bad.write_text(json.dumps({"item_id": "sf-01", "annotator": "me"}) + "\n")
    assert main(["schema", "--task", "safety", str(bad)]) == 1
    assert main(["schema", "--task", "safety", str(REFERENCES["safety"])]) == 0
    assert main(["schema", "--task", "nope"]) == 2

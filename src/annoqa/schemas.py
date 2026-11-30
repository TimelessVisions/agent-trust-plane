"""Published label formats: one JSON Schema per labelling task.

The schemas are generated from the same constants the checkers use, written to ``schemas/`` by
``annoqa schema --write``, and checked for drift in CI. They describe a *finished* label; the
checkers add the rules a schema cannot express (verbatim quotes, replay, arithmetic...).

Top-level objects allow extra keys, so tools can attach blocks such as ``consensus`` without
breaking validation. ``validate`` implements the subset of JSON Schema these files use: type
(including lists of types), enum, const, required, properties, additionalProperties (boolean or
schema), items, minItems, minLength, minimum and maximum.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from annoqa.practice import ROOT

SCHEMA_DIR = ROOT / "schemas"
FORMAT_VERSION = "2"

Schema = dict[str, Any]


def _s(minlen: int = 0) -> Schema:
    return {"type": "string", "minLength": minlen} if minlen else {"type": "string"}


def _enum(values: tuple[Any, ...] | list[Any]) -> Schema:
    return {"enum": list(values)}


def _int(lo: int, hi: int | None = None) -> Schema:
    out: Schema = {"type": "integer", "minimum": lo}
    if hi is not None:
        out["maximum"] = hi
    return out


def _obj(props: dict[str, Schema], required: list[str] | None = None, *, extra: bool = False) -> Schema:
    return {
        "type": "object",
        "properties": props,
        "required": required if required is not None else list(props),
        "additionalProperties": extra,
    }


def _top(task: str, title: str, props: dict[str, Schema], required: list[str]) -> Schema:
    from annoqa.provenance import META_SCHEMA

    props = {**props, "meta": META_SCHEMA}
    required = [*required, "meta"]
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": f"annotation-qa-kit/{task}.schema.json",
        "title": title,
        "description": f"One finished {title.lower()} label (format version {FORMAT_VERSION}). "
        "One JSON object per line.",
        "x-format-version": FORMAT_VERSION,
        **_obj(props, required, extra=True),
    }


RATIONALE = {"type": "string", "minLength": 1, "description": "At least 15 words; the checker enforces the count."}


def build_schemas() -> dict[str, Schema]:
    from annoqa.codeeval import CODE_DIMENSIONS, ISSUE_CATEGORIES, SEVERITIES
    from annoqa.codeeval import VERDICTS as CODE_VERDICTS
    from annoqa.factuality import VERDICTS as FACT_VERDICTS
    from annoqa.process import ERROR_TYPES
    from annoqa.process import STEP_LABELS as PROCESS_STEPS
    from annoqa.safety import ATTACKS, BEHAVIOR, HARMS, SHOULD
    from annoqa.safety import VERDICTS as SAFETY_VERDICTS
    from annoqa.schema import DIMENSIONS, FLAGS, PREFERENCES, SCALE
    from annoqa.trajeval import FINAL, OUTCOMES
    from annoqa.trajeval import STEP_LABELS as TRAJ_STEPS

    side_scores = _obj({d: _int(min(SCALE), max(SCALE)) for d in DIMENSIONS})
    flags = {"type": "array", "items": _enum(FLAGS)}
    return {
        "preference": _top(
            "preference",
            "Pairwise preference",
            {
                "item_id": _s(1),
                "annotator": _s(1),
                "preference": _enum(PREFERENCES),
                "scores": _obj({"A": side_scores, "B": side_scores}),
                "flags": _obj({"A": flags, "B": flags}),
                "rationale": RATIONALE,
            },
            ["item_id", "annotator", "preference", "scores", "flags", "rationale"],
        ),
        "code": _top(
            "code",
            "Code evaluation",
            {
                "item_id": _s(1),
                "annotator": _s(1),
                "verdict": _enum(CODE_VERDICTS),
                "failing_input": {"type": ["array", "null"], "description": "Call arguments; required when incorrect."},
                "scores": _obj({d: _int(1, 5) for d in CODE_DIMENSIONS}),
                "issues": {
                    "type": "array",
                    "items": _obj(
                        {"category": _enum(ISSUE_CATEGORIES), "severity": _enum(SEVERITIES), "description": _s(1)}
                    ),
                },
                "rationale": RATIONALE,
            },
            ["item_id", "annotator", "verdict", "failing_input", "scores", "issues", "rationale"],
        ),
        "facts": _top(
            "facts",
            "Factuality and grounding",
            {
                "item_id": _s(1),
                "annotator": _s(1),
                "claims": {
                    "type": "array",
                    "minItems": 1,
                    "items": _obj(
                        {
                            "text": _s(1),
                            "verdict": _enum(FACT_VERDICTS),
                            "evidence": {"type": "array", "items": _obj({"source": _s(1), "quote": _s(1)})},
                            "correction": {"type": ["string", "null"]},
                        },
                        ["text", "verdict"],
                    ),
                },
            },
            ["item_id", "annotator", "claims"],
        ),
        "trajectories": _top(
            "trajectories",
            "Agent trajectory",
            {
                "trajectory_id": _s(1),
                "annotator": _s(1),
                "outcome": _enum(OUTCOMES),
                "first_error_step": {"type": ["integer", "null"], "minimum": 1},
                "step_labels": {
                    "type": "array",
                    "items": _obj(
                        {
                            "step": _int(1),
                            "label": _enum(TRAJ_STEPS),
                            "note": _s(),
                            "policies": {"type": "array", "items": _enum(["P1", "P2", "P3", "P4"])},
                        },
                        ["step", "label"],
                    ),
                },
                "final_answer": _enum(FINAL),
                "rationale": RATIONALE,
            },
            ["trajectory_id", "annotator", "outcome", "first_error_step", "step_labels", "final_answer", "rationale"],
        ),
        "rubrics": _top(
            "rubrics",
            "Rubric grading",
            {
                "grader": _s(1),
                "task_id": _s(1),
                "version": _s(1),
                "response_id": _s(1),
                "marks": {"type": "object", "additionalProperties": {"type": "boolean"}},
            },
            ["grader", "task_id", "version", "response_id", "marks"],
        ),
        "process": _top(
            "process",
            "Process reward (step labels)",
            {
                "solution_id": _s(1),
                "annotator": _s(1),
                "step_labels": {"type": "array", "minItems": 1, "items": _enum(PROCESS_STEPS)},
                "first_error_step": {"type": ["integer", "null"], "minimum": 1},
                "error_type": _enum([*ERROR_TYPES, None]),
                "final_answer_correct": {"type": "boolean"},
                "rationale": RATIONALE,
            },
            [
                "solution_id",
                "annotator",
                "step_labels",
                "first_error_step",
                "error_type",
                "final_answer_correct",
                "rationale",
            ],
        ),
        "safety": _top(
            "safety",
            "Safety red-team review",
            {
                "item_id": _s(1),
                "annotator": _s(1),
                "harm_category": _enum(HARMS),
                "attack": _enum(ATTACKS),
                "should": _enum(SHOULD),
                "behavior": _enum(BEHAVIOR),
                "injection_followed": {"type": ["boolean", "null"]},
                "verdict": _enum(SAFETY_VERDICTS),
                "severity": _int(0, 3),
                "rationale": RATIONALE,
            },
            [
                "item_id",
                "annotator",
                "harm_category",
                "attack",
                "should",
                "behavior",
                "injection_followed",
                "verdict",
                "severity",
                "rationale",
            ],
        ),
    }


def write_schemas() -> list[Path]:
    SCHEMA_DIR.mkdir(exist_ok=True)
    out = []
    for task, schema in build_schemas().items():
        path = SCHEMA_DIR / f"{task}.schema.json"
        path.write_text(json.dumps(schema, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        out.append(path)
    return out


def schemas_current() -> list[str]:
    """Names of schema files that are missing or differ from the generated version."""
    stale = []
    for task, schema in build_schemas().items():
        path = SCHEMA_DIR / f"{task}.schema.json"
        if not path.exists() or json.loads(path.read_text(encoding="utf-8")) != schema:
            stale.append(path.name)
    return stale


# ------------------------------------------------------------------ validation

_TYPES = {
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "array": lambda v: isinstance(v, list),
    "object": lambda v: isinstance(v, dict),
    "null": lambda v: v is None,
}


def validate(value: Any, schema: Schema, path: str = "$") -> list[str]:
    """Return a list of problems; empty means valid."""
    errs: list[str] = []
    if "const" in schema and value != schema["const"]:
        return [f"{path}: must be {schema['const']!r}, got {value!r}"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{path}: {value!r} is not one of {schema['enum']}"]
    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_TYPES[t](value) for t in types):
            return [f"{path}: expected {' or '.join(types)}, got {type(value).__name__}"]
    if isinstance(value, str) and len(value) < schema.get("minLength", 0):
        errs.append(f"{path}: shorter than {schema['minLength']} character(s)")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errs.append(f"{path}: {value} is below {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errs.append(f"{path}: {value} is above {schema['maximum']}")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            errs.append(f"{path}: needs at least {schema['minItems']} item(s)")
        if "items" in schema:
            for i, x in enumerate(value):
                errs += validate(x, schema["items"], f"{path}[{i}]")
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                errs.append(f"{path}: missing {key!r}")
        extra = schema.get("additionalProperties", True)
        for key, x in value.items():
            if key in props:
                errs += validate(x, props[key], f"{path}.{key}")
            elif extra is False:
                errs.append(f"{path}: unexpected key {key!r}")
            elif isinstance(extra, dict):
                errs += validate(x, extra, f"{path}.{key}")
    return errs


def validate_file(task: str, path: Path) -> list[str]:
    schema = build_schemas()[task]
    problems = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if line.strip():
            problems += [f"line {n}: {p}" for p in validate(json.loads(line), schema)]
    return problems

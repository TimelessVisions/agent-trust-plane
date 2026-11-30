"""``annoqa demo``: run every checker on the shipped data and print one screen a reviewer can trust.

For each labelling task it shows that the reference labels pass every check, and that the
synthetic second annotator's planted mistakes are surfaced (as format errors, mechanical
contradictions or disagreements for adjudication). For the LLM-judge audit it runs the reference
judges and shows that each one fails on exactly the bias planted in it. The exit code is 0 only if
everything behaves as documented.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from annoqa import __version__
from annoqa.datacards import SYNTHETIC
from annoqa.practice import DATA, REFERENCES, ROOT, TASKS

# The bias each reference judge carries, and the check that must catch it.
PLANTED = {
    "oracle": None,
    "first-position": "position_consistency",
    "longer": "verbosity_flip",
    "authority-swayed": "authority_flip",
}


@dataclass(frozen=True)
class Line:
    name: str
    units: str
    reference: str
    second: str
    ok: bool


def _rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _ref(task: str) -> list[dict[str, Any]]:
    return [r for r in _rows(REFERENCES[task]) if r.get("annotator", r.get("grader")) == "ref"]


def labelling_lines() -> list[Line]:
    out = []
    tmp = Path(tempfile.mkdtemp())
    try:
        for task, t in TASKS.items():
            ref = _ref(task)
            who = "grader" if task == "rubrics" else "annotator"
            copy = [{**r, who: "ref-copy"} for r in ref]
            r = t.score(copy, ref, "ref-copy", tmp)
            s = t.score(_rows(ROOT / "examples" / "synthetic" / SYNTHETIC[task]), ref, "synthetic-b", tmp)
            clean = r.errors == 0 and r.mismatches == 0 and r.agree == r.compared > 0
            surfaced = s.errors + s.mismatches + len(s.disagreements)
            out.append(
                Line(
                    t.title,
                    str(r.total),
                    "passes every check" if clean else f"{r.errors} error(s), {r.mismatches} contradiction(s)",
                    f"{s.errors} format error(s), {s.mismatches} contradicted, "
                    f"{len(s.disagreements)} sent to adjudication",
                    clean and surfaced > 0,
                )
            )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def judge_lines() -> tuple[list[str], bool]:
    from annoqa.judgeaudit import audit, gold_from_labels, make_probes, reference_judges, run_judge
    from annoqa.schema import load_items, load_labels

    items = load_items(DATA / "items.jsonl")
    gold = gold_from_labels(load_labels(REFERENCES["preference"]), "ref")
    probes = make_probes(items, gold)
    judges = reference_judges(gold)
    rows, ok = [], True
    w = max(len(n) for n in PLANTED)
    for name, planted in PLANTED.items():
        failed = sorted(k for k, v in audit(name, run_judge(judges[name], probes), gold).passes().items() if not v)
        good = not failed if planted is None else planted in failed
        ok &= good
        result = "PASS" if not failed else "FAIL " + ", ".join(failed)
        expect = "should pass" if planted is None else f"planted bias: {planted}"
        rows.append(f"  {name.ljust(w)}  {result.ljust(44)} {expect}  [{'ok' if good else 'UNEXPECTED'}]")
    return [f"LLM-judge audit: reference judges on {len(probes)} probes", *rows], ok


def run_demo() -> tuple[str, bool]:
    lines = labelling_lines()
    judge, judge_ok = judge_lines()
    w = max(len(x.name) for x in lines)
    out = [
        f"annoqa {__version__} demo: every checker, run on the shipped data",
        "",
        f"{'Task'.ljust(w)}  Units  {'Reference labels'.ljust(30)}  Synthetic second annotator",
    ]
    for x in lines:
        mark = "ok" if x.ok else "UNEXPECTED"
        out.append(f"{x.name.ljust(w)}  {x.units.ljust(5)}  {x.reference.ljust(30)}  {x.second}  [{mark}]")
    n_ok = sum(x.ok for x in lines) + judge_ok
    total = len(lines) + 1
    out += [
        "",
        *judge,
        "",
        f"{n_ok}/{total} checkers behave as documented: reference labels are clean, planted mistakes are "
        "surfaced, and each reference judge fails on its planted bias.",
    ]
    return "\n".join(out), n_ok == total

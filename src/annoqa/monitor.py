"""Annotator monitoring: catch the quiet ways quality drops during a session.

``annoqa monitor --task code mywork/code.jsonl --annotator me`` reads labels in the order they
were made and checks four signals that labelling platforms watch:

- **Accuracy drift**: agreement with the reference on the task's key field, first half against
  second half. A drop of 25 points or more is flagged.
- **Straightlining**: giving the same answer far more often than the reference does on the same
  items (20 points or more above the reference's share of that answer).
- **Rationale shrinkage**: second-half rationales averaging under 60% of the first half's length.
- **Proven-wrong labels late in the session**: more mechanically contradicted labels in the second
  half than in the first.
- **Rushed labels** (label format 2 with time records): 30% or more of labels made in under 15 seconds.

Each signal needs at least 4 labels per half; with fewer, it is reported as not measured.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from annoqa.consensus import KEYS, flagged
from annoqa.practice import REFERENCES

MIN_PER_HALF = 4
DRIFT = 0.25
STRAIGHT = 0.20
SHRINK = 0.60
RUSHED_SECONDS = 15
RUSHED_SHARE = 0.30


@dataclass(frozen=True)
class Signal:
    name: str
    status: str  # "ok", "FLAG" or "not measured"
    detail: str


def _words(text: Any) -> int:
    return len(str(text or "").split())


def monitor(task: str, rows: list[dict[str, Any]], annotator: str) -> list[Signal]:
    id_key, key_of = KEYS[task]
    mine = [r for r in rows if r.get("annotator") == annotator and key_of(r) not in (None, (None, None))]
    ref_rows = [json.loads(x) for x in REFERENCES[task].read_text(encoding="utf-8").splitlines() if x.strip()]
    ref = {str(r[id_key]): r for r in ref_rows if r.get("annotator") == "ref"}
    half = len(mine) // 2
    first, second = mine[:half], mine[half:]
    enough = half >= MIN_PER_HALF and len(second) >= MIN_PER_HALF
    signals: list[Signal] = []

    def acc(part: list[dict[str, Any]]) -> float | None:
        scored = [r for r in part if str(r.get(id_key)) in ref]
        if not scored:
            return None
        hits = sum(1 for r in scored if key_of(r) == key_of(ref[str(r[id_key])]))
        return hits / len(scored)

    a1, a2 = acc(first), acc(second)
    if not enough or a1 is None or a2 is None:
        signals.append(Signal("Accuracy drift", "not measured", f"needs {MIN_PER_HALF}+ labels per half"))
    else:
        drop = a1 - a2
        status = "FLAG" if drop >= DRIFT else "ok"
        signals.append(Signal("Accuracy drift", status, f"first half {a1:.0%}, second half {a2:.0%}"))

    if len(mine) < 2 * MIN_PER_HALF:
        signals.append(Signal("Straightlining", "not measured", f"needs {2 * MIN_PER_HALF}+ labels"))
    else:
        counts = Counter(json.dumps(key_of(r)) for r in mine)
        top, n = counts.most_common(1)[0]
        share = n / len(mine)
        on_ref = [ref[str(r[id_key])] for r in mine if str(r.get(id_key)) in ref]
        ref_share = sum(json.dumps(key_of(r)) == top for r in on_ref) / len(on_ref) if on_ref else 0.0
        status = "FLAG" if share - ref_share >= STRAIGHT else "ok"
        signals.append(
            Signal(
                "Straightlining",
                status,
                f"answered {json.loads(top)!r} on {share:.0%} of items; reference {ref_share:.0%}",
            )
        )

    if not enough:
        signals.append(Signal("Rationale shrinkage", "not measured", f"needs {MIN_PER_HALF}+ labels per half"))
    else:
        w1 = sum(_words(r.get("rationale")) for r in first) / len(first)
        w2 = sum(_words(r.get("rationale")) for r in second) / len(second)
        status = "FLAG" if w1 > 0 and w2 < SHRINK * w1 else "ok"
        signals.append(Signal("Rationale shrinkage", status, f"average {w1:.0f} words, then {w2:.0f}"))

    timed = [
        r["meta"]["seconds"]
        for r in mine
        if isinstance(r.get("meta"), dict) and isinstance(r["meta"].get("seconds"), (int, float))
    ]
    if len(timed) < 2 * MIN_PER_HALF:
        signals.append(Signal("Rushed labels", "not measured", "needs time records (the workbench saves them)"))
    else:
        quick = sum(sec < RUSHED_SECONDS for sec in timed)
        status = "FLAG" if quick / len(timed) >= RUSHED_SHARE else "ok"
        signals.append(
            Signal("Rushed labels", status, f"{quick} of {len(timed)} timed labels took under {RUSHED_SECONDS} s")
        )

    bad = flagged(task, mine)
    n1 = sum((str(r.get(id_key)), annotator) in bad for r in first)
    n2 = sum((str(r.get(id_key)), annotator) in bad for r in second)
    if not enough:
        signals.append(Signal("Proven-wrong labels late", "not measured", f"needs {MIN_PER_HALF}+ labels per half"))
    else:
        status = "FLAG" if n2 > n1 else "ok"
        signals.append(Signal("Proven-wrong labels late", status, f"{n1} in the first half, {n2} in the second"))
    return signals


def monitor_report(task: str, annotator: str, signals: list[Signal], n_labels: int) -> str:
    lines = [
        f"# Annotator monitor: {annotator} on {task}",
        "",
        f"{n_labels} finished label(s), read in file order (the order they were made).",
        "",
        "| Signal | Status | Detail |",
        "|---|---|---|",
    ]
    lines += [f"| {s.name} | {s.status} | {s.detail} |" for s in signals]
    flags = [s for s in signals if s.status == "FLAG"]
    lines += [
        "",
        "A flag is a reason to review, not a verdict: re-check the flagged half against the guideline, "
        "or take a break and re-label a sample."
        if flags
        else "No signals flagged.",
        "",
    ]
    return "\n".join(lines)


def load_rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]

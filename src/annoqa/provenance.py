"""Label provenance (label format 2).

Every label carries a ``meta`` block saying how it was made::

    "meta": {"format": 2, "guideline": "guidelines/code-evaluation-v1.md", "tool": "annoqa 2.0.0",
             "labelled_at": "2026-12-01T14:03:22Z", "seconds": 95}

``guideline`` and ``tool`` make a label auditable after guidelines or checks change; ``labelled_at``
and ``seconds`` (null when unknown) let ``annoqa monitor`` spot rushed work. ``annoqa blank`` and the
workbench write the block for you; the workbench also records time spent per item.

Format 1 labels have no ``meta``. The pipeline commands (``score``, ``consensus``, ``export``,
``schema``) reject them with a pointer to ``annoqa migrate``, which adds a block marked
``"migrated": true`` with unknown time fields.
"""

from __future__ import annotations

from typing import Any

from annoqa import __version__

FORMAT = 2
GUIDELINES = {
    "preference": "guidelines/pairwise-preference-v1.md",
    "code": "guidelines/code-evaluation-v1.md",
    "facts": "guidelines/factuality-v1.md",
    "trajectories": "guidelines/agent-trajectory-v1.md",
    "rubrics": "guidelines/rubric-authoring-v1.md",
    "process": "guidelines/process-reward-v1.md",
    "safety": "guidelines/safety-redteam-v1.md",
}

META_SCHEMA: dict[str, Any] = {
    "type": "object",
    "description": "How the label was made (label format 2).",
    "properties": {
        "format": {"const": FORMAT},
        "guideline": {"type": "string", "minLength": 1},
        "tool": {"type": "string", "minLength": 1},
        "labelled_at": {"type": ["string", "null"]},
        "seconds": {"type": ["number", "null"], "minimum": 0},
        "migrated": {"type": "boolean"},
    },
    "required": ["format", "guideline", "tool", "labelled_at", "seconds"],
    "additionalProperties": False,
}


def make_meta(
    task: str, *, labelled_at: str | None = None, seconds: float | None = None, migrated: bool = False
) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "format": FORMAT,
        "guideline": GUIDELINES[task],
        "tool": f"annoqa {__version__}",
        "labelled_at": labelled_at,
        "seconds": seconds,
    }
    if migrated:
        meta["migrated"] = True
    return meta


def migrate(task: str, rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Add a migrated meta block to format-1 rows. Returns (rows, number changed)."""
    out, changed = [], 0
    for r in rows:
        meta = r.get("meta")
        if meta is None:
            out.append({**r, "meta": make_meta(task, migrated=True)})
            changed += 1
        elif isinstance(meta, dict) and meta.get("format") == FORMAT:
            out.append(r)
        else:
            raise ValueError(f"unknown label format {meta.get('format') if isinstance(meta, dict) else meta!r}")
    return out, changed


def require(task: str, rows: list[dict[str, Any]], source: str = "labels") -> None:
    """Raise ValueError if any row lacks a format-2 meta block."""
    missing = sum(not (isinstance(r.get("meta"), dict) and r["meta"].get("format") == FORMAT) for r in rows)
    if missing:
        raise ValueError(
            f"{missing} label(s) in {source} use label format 1 (no 'meta' block). "
            f"Run: annoqa migrate --task {task} {source} --in-place"
        )

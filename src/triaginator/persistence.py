"""Decisions taken in the TUI, kept in <results>/round0_decisions.json."""

from __future__ import annotations

import json
from pathlib import Path


def decisions_path(outdir: Path) -> Path:
    """Where the TUI decisions of a results folder are kept."""
    return outdir / "round0_decisions.json"


def load_decisions(outdir: Path) -> dict:
    """Manual decisions taken in the TUI: {paper id: {"decision", "notes", "criteria", "refs"}}."""
    f = decisions_path(outdir)
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {}


def save_decisions(outdir: Path, decisions: dict) -> None:
    """Write the decisions atomically (tmp file, then rename)."""
    f = decisions_path(outdir)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(decisions, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)

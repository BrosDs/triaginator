"""State shared by the screens: papers, cached results, decisions, activity log."""

from __future__ import annotations

import json
import threading
import time
from collections import Counter
from pathlib import Path

from .. import checks, config, document, persistence, processing
from .theme import DIM, YELLOW


class Paper:
    """A paper in the queue: its PDF, its row once analysed, and its status."""

    def __init__(self, pdf: Path, order: int):
        self.pdf, self.order = pdf, order
        self.pid = str(document.paper_id(pdf))
        self.row: dict | None = None
        self.status = "Queued"  # Queued / Cached / Analysing / hallucinator / Done / Failed
        self.error = ""

    @property
    def title(self) -> str:
        """Title, or the file name until the paper is analysed."""
        return (self.row or {}).get("title") or self.pdf.name

    def counts(self) -> Counter:
        """How many criteria per outcome."""
        return Counter(v.get("status") for v in (self.row or {}).get("results", {}).values())

    def auto(self) -> str:
        """Worst automatic outcome."""
        return checks.overall(self.row) if self.row else ""

    def refs(self) -> list[dict]:
        """References flagged by hallucinator."""
        return (self.row or {}).get("refs", [])


class State:
    """What the screens share: papers, settings, decisions and the activity log."""

    def __init__(self, args):
        if not hasattr(args, "config_sources"):
            config.resolve_settings(args)  # defaults < config file < env < CLI
        self.args = args
        self.pdfs, self.pdf_dir, self.outdir = processing.find_papers(args)
        self.papers = [Paper(p, i) for i, p in enumerate(self.pdfs, 1)]
        self.by_pid = {p.pid: p for p in self.papers}
        self.decisions = persistence.load_decisions(self.outdir)
        self.messages: list[tuple[str, str]] = []
        self.running = False
        self.unexported = False  # decisions changed since the last xlsx export
        self.stop = threading.Event()
        self.t0: float | None = None
        self.elapsed = 0.0
        self.lock = threading.Lock()
        self._load_cache()

    def _load_cache(self):
        """Show the results of a previous run right away (they are refreshed when the run starts)."""
        for p in self.papers:
            f = self.outdir / "cache" / f"{p.pdf.stem}.json"
            if f.exists():
                try:
                    row = json.loads(f.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    continue
                if row.get("version") == checks.VERSION and row.get("fingerprint") == checks.fingerprint():
                    p.row, p.status = row, "Cached"

    # --- decisions ---
    def dec(self, pid: str) -> dict:
        """Decisions of a paper (created empty on first use)."""
        return self.decisions.setdefault(pid, {})

    def save(self):
        """Write the decisions to disk; the xlsx is updated on the next export."""
        self.unexported = True
        clean = {k: v for k, v in self.decisions.items() if any(v.values())}
        persistence.save_decisions(self.outdir, clean)

    def log(self, msg: str, warn: bool = False):
        """Add a line to the activity panel."""
        self.messages.append((time.strftime("%H:%M:%S ") + msg, YELLOW if warn else DIM))
        self.messages = self.messages[-200:]

    def done(self) -> int:
        """Papers that are finished (analysed, cached or failed)."""
        return sum(p.status in ("Done", "Cached", "Failed") for p in self.papers)

    def rows(self) -> list[dict]:
        """Rows of the analysed papers, for the report."""
        return [p.row for p in self.papers if p.row]

"""Colours and styles ("hacker" theme, as in hallucinator-tui) and small text helpers."""

from __future__ import annotations

from rich.text import Text

GREEN, RED, YELLOW, MAGENTA, CYAN = "rgb(0,210,0)", "red", "yellow", "magenta", "cyan"
DIM, TEXT, SKIP = "grey50", "white", "rgb(160,160,160)"
STATUS_STYLE = {
    "OK": f"bold {GREEN}",
    "CHECK": f"bold {YELLOW}",
    "FLAG": f"bold {RED}",
    "MANUAL": f"bold {CYAN}",
    "N/A": DIM,
    "ERROR": f"bold {MAGENTA}",
}


STATUS_GLYPH = {
    "OK": "✓ OK",
    "CHECK": "⚠ CHECK",
    "FLAG": "✗ FLAG",
    "MANUAL": "✎ MANUAL",
    "N/A": "— N/A",
    "ERROR": "☠ ERROR",
}


REF_STYLE = {
    "not_found": ("✗ Not Found", f"bold {RED}"),
    "author_mismatch": ("⚠ Mismatch", f"bold {YELLOW}"),
    "retracted": ("☠ RETRACTED", MAGENTA),
    "inconclusive": ("? Inconclusive", CYAN),
}


SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
RAINBOW = ["red", "orange1", "yellow", "green", "cyan", "blue", "magenta"]
DECISIONS = ["", "Pass", "Desk reject", "Discuss"]
DECISION_BADGE = {
    "Pass": ("[PASS] ", GREEN),
    "Desk reject": ("[REJECT] ", RED),
    "Discuss": ("[DISCUSS] ", YELLOW),
}
MANUAL = ["", "OK", "Violation", "Doubtful"]
MANUAL_STYLE = {"OK": GREEN, "Violation": RED, "Doubtful": YELLOW}
REF_VERDICTS = ["", "Real", "Hallucinated", "Parsing error", "Doubtful"]
REF_VERDICT_STYLE = {"Real": GREEN, "Hallucinated": RED, "Parsing error": DIM, "Doubtful": YELLOW}
CSS = f"""
Screen {{ background: black; color: white; }}
#logobar {{ height: 5; }}
#logo {{ width: 74; }}
#tips {{ width: 1fr; border: solid grey; border-title-style: bold; color: grey; padding: 0 1; }}
#body {{ height: 1fr; }}
#main {{ width: 1fr; min-width: 40; }}
#activity {{ width: 45; height: 100%; border: solid grey; padding: 0 1; }}
#activity.hidden {{ display: none; }}
#footer {{ height: 1; }}
.crumb {{ height: 1; }}
.line {{ height: 1; }}
#search {{ height: 1; border: none; padding: 0; background: black; color: white; display: none; }}
#search.on {{ display: block; }}
DataTable {{ height: 1fr; border: solid grey; background: black; scrollbar-size-vertical: 1; overflow-x: hidden; }}
DataTable > .datatable--header {{ text-style: bold; background: black; color: white; }}
DataTable > .datatable--cursor {{ background: rgb(30,50,30); text-style: bold; }}
DataTable > .datatable--hover {{ background: rgb(20,30,20); }}
#preview {{ height: 8; border: solid grey; color: grey; padding: 0 1; }}
#detail {{ height: 1fr; border: solid grey; padding: 0 1; }}
ModalScreen {{ align: center middle; background: rgba(0,0,0,0.6); }}
.modal {{ background: black; border: solid {CYAN}; padding: 0 1; }}
#help {{ width: 90; height: 44; }}
#quit {{ width: 40; height: 6; border: solid red; }}
#export {{ width: 80; height: 9; }}
#note {{ width: 80; height: 7; }}
#note Input {{ border: solid grey; background: black; }}
#unsaved {{ width: 52; height: 7; border: solid {YELLOW}; }}
#cfg-box {{ height: 1fr; border: solid grey; }}
#cfg-edit {{ height: 3; border: solid {CYAN}; background: black; }}
#cfg-help {{ height: 1; }}
#splash {{ width: 64; height: 9; border: solid {CYAN}; content-align: center middle; }}
"""


def badge(label: str, bg: str = GREEN, fg: str = "black") -> Text:
    """Text with a coloured background, as the labels of hallucinator-tui."""
    t = Text()
    t.append(f" {label} ", style=f"bold {fg} on {bg}")
    return t


def trunc(s: str, n: int) -> str:
    """Collapse whitespace and cut to `n` characters."""
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[: max(0, n - 1)] + "…"

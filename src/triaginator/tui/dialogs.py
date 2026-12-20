"""Modal dialogs: help, quit, export, notes."""

from __future__ import annotations

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Input, Static

from .theme import CYAN, DIM, RED, TEXT, badge

HELP = [
    (
        "Navigation",
        [
            ("j / ↓", "Move down"),
            ("k / ↑", "Move up"),
            ("Ctrl+d / PgDn", "Page down"),
            ("Ctrl+u / PgUp", "Page up"),
            ("g / Home", "Go to top"),
            ("G / End", "Go to bottom"),
            ("Enter", "Drill in (open paper / criterion / reference)"),
            ("Esc", "Go back / cancel search"),
        ],
    ),
    (
        "Sorting & Filtering",
        [
            ("s", "Cycle sort order"),
            ("S", "Reverse sort direction"),
            ("f", "Cycle filter"),
            ("/", "Search (id, title, file name)"),
        ],
    ),
    (
        "Decisions",
        [
            ("Space (Queue)", "Paper decision: Pass / Desk reject / Discuss"),
            ("D (Paper)", "Paper decision, from the paper view"),
            ("Space (Paper)", "Criterion: manual outcome OK / Violation / Doubtful"),
            ("", "Reference: Real / Hallucinated / Parsing error / Doubtful"),
            ("n", "Edit the note of the paper / criterion"),
        ],
    ),
    (
        "Actions",
        [
            ("r", "Start / stop the analysis"),
            ("e", "Export xlsx + CSV (with your decisions)"),
            (", / c", "Configuration (saved with Ctrl+S)"),
            ("p", "Open the PDF in the local viewer"),
            ("Tab", "Toggle activity panel"),
        ],
    ),
    ("Global", [("?", "Toggle this help"), ("q", "Quit"), ("Ctrl+c", "Force quit")]),
]


class Help(ModalScreen):
    """Key bindings, by screen."""

    BINDINGS = [
        Binding("escape", "dismiss", show=False),
        Binding("question_mark", "dismiss", show=False),
        Binding("q", "dismiss", show=False),
    ]

    def compose(self) -> ComposeResult:
        t = badge("Keyboard Shortcuts") + Text("\n")
        for title, rows in HELP:
            t.append(f"\n  {title}\n", style=f"bold {CYAN}")
            for k, v in rows:
                t.append(f"    {k:<16}", style=TEXT)
                t.append(f"{v}\n", style=DIM)
        t.append(
            "\n  Decisions are saved at once in round0_decisions.json; the xlsx gets them\n"
            "  on export (e) and at the end of every run.\n",
            style=DIM,
        )
        w = Static(t, id="help", classes="modal")
        w.border_title = " Help "
        yield w


class QuitConfirm(ModalScreen):
    """Confirm quitting; exports first if there are unexported decisions."""

    BINDINGS = [Binding("q", "yes", show=False), Binding("escape", "dismiss", show=False)]

    def compose(self) -> ComposeResult:
        t = Text("\n  Quit triaginator?\n", style=f"bold {TEXT}")
        t.append("  q", style=f"bold {RED}")
        t.append(": quit   ", style=DIM)
        t.append("Esc", style=f"bold {CYAN}")
        t.append(": cancel", style=DIM)
        w = Static(t, id="quit", classes="modal")
        w.border_title = " Confirm Quit "
        yield w

    def action_yes(self):
        if self.app.state.unexported:
            self.app.export()  # so that the xlsx has the latest decisions
        self.app.exit()


class Export(ModalScreen):
    """Where the report goes and what it contains."""

    BINDINGS = [Binding("enter", "go", show=False), Binding("escape", "dismiss", show=False)]

    def compose(self) -> ComposeResult:
        st = self.app.state
        t = Text("\n")
        t.append("  Output:    ", style=DIM)
        t.append(f"{st.outdir}/round0_<date>.xlsx (+ .csv, _references.csv)\n", style=TEXT)
        t.append("  Scope:     ", style=DIM)
        t.append(
            f"{len(st.rows())} analysed papers, decisions in the 'Chair {st.args.chair} decision' column\n",
            style=TEXT,
        )
        t.append("\n  > ", style=CYAN)
        t.append(" Export ", style=f"bold black on {CYAN}")
        t.append("\n\n  Enter:export  Esc:cancel", style=DIM)
        w = Static(t, id="export", classes="modal")
        w.border_title = " Export Results "
        yield w

    def action_go(self):
        self.app.export()
        self.dismiss()


class NoteModal(ModalScreen):
    """Edit a free-text note."""

    BINDINGS = [Binding("escape", "cancel", show=False)]

    def __init__(self, label: str, value: str):
        super().__init__()
        self.label, self.value = label, value

    def compose(self) -> ComposeResult:
        with Vertical(id="note", classes="modal"):
            yield Static(Text(self.label, style=DIM))
            yield Input(value=self.value, id="note-input")
            yield Static(Text("Enter:save  Esc:cancel", style=DIM))

    def on_mount(self):
        self.query_one("#note").border_title = " Note "
        self.query_one(Input).focus()

    def on_input_submitted(self, event: Input.Submitted):
        self.dismiss(event.value)

    def action_cancel(self):
        self.dismiss(None)

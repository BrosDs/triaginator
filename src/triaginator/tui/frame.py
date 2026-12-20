"""Base screen: logo bar, pro-tips, activity panel and footer shared by every screen."""

from __future__ import annotations

import shutil
import subprocess
from collections import Counter
from importlib.resources import files
from pathlib import Path

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import DataTable, Static

from .banner import ICON, LOGO
from .dialogs import Export, Help, NoteModal, QuitConfirm
from .state import State
from .theme import CYAN, DECISION_BADGE, DIM, GREEN, RED, TEXT, YELLOW, trunc

TIPS = (files("triaginator.tui") / "tips.txt").read_text(encoding="utf-8").splitlines()


class Frame(Screen):
    """Base of the main screens: chrome, global key bindings and table helpers."""

    BINDINGS = [
        Binding("q", "quit_confirm", show=False),
        Binding("question_mark", "help", show=False),
        Binding("tab", "toggle_activity", show=False, priority=True),
        Binding("e", "export", show=False),
        Binding("r", "run", show=False),
        Binding("comma", "config", show=False),
        Binding("c", "config", show=False),
        Binding("j", "down", show=False),
        Binding("k", "up", show=False),
        Binding("g", "top", show=False),
        Binding("G", "bottom", show=False),
        Binding("ctrl+d", "pgdn", show=False),
        Binding("ctrl+u", "pgup", show=False),
    ]

    @property
    def st(self) -> State:
        """The shared state."""
        return self.app.state

    def compose(self) -> ComposeResult:
        with Horizontal(id="logobar"):
            yield Static(id="logo")
            yield Static(id="tips")
        with Horizontal(id="body"):
            with Vertical(id="main"):
                yield from self.compose_main()
            yield Static(id="activity", classes="" if self.app.show_activity else "hidden")
        yield Static(id="footer")

    def compose_main(self) -> ComposeResult:
        yield from ()

    def on_mount(self):
        self.query_one("#tips", Static).border_title = " Pro-tips "
        self.query_one("#activity", Static).border_title = " Activity (Tab to hide) "
        self.refresh_view(full=True)

    def on_screen_resume(self):
        self.query_one("#activity").set_class(not self.app.show_activity, "hidden")
        self.refresh_view(full=True)

    # --- chrome ---
    def refresh_chrome(self):
        """Redraw logo, counters, pro-tip, activity panel and footer."""
        st, tick = self.st, self.app.tick
        logo = Text()
        for i in range(3):
            logo.append(LOGO[i], style=f"bold {CYAN}")
            logo.append(ICON[i] + "\n", style=TEXT)
        c = Counter(p.auto() for p in st.papers if p.row)
        decided = sum(1 for p in st.papers if st.decisions.get(p.pid, {}).get("decision"))
        logo.append(f"{st.done()}/{len(st.papers)} papers ", style=TEXT)
        logo.append(f"FLAG:{c['FLAG']} ", style=RED)
        logo.append(f"CHECK:{c['CHECK']} ", style=YELLOW)
        logo.append(f"OK:{c['OK']} ", style=GREEN)
        logo.append(f"Decided:{decided}", style=CYAN)
        self.query_one("#logo", Static).update(logo)
        self.query_one("#tips", Static).update(Text(TIPS[(tick // 80) % len(TIPS)], style=DIM))
        if self.app.show_activity:
            self.query_one("#activity", Static).update(self.activity_text())
        hints = self.hints()
        right = Text("offline" if not st.args.hallucinator_enabled else "net: hallucinator only", style=DIM)
        pad = max(1, self.size.width - hints.cell_len - right.cell_len)
        self.query_one("#footer", Static).update(hints + Text(" " * pad) + right)

    def activity_text(self) -> Text:
        """Content of the activity panel."""
        st, t = self.st, Text()
        t.append(" Summary\n", style=f"bold {CYAN}")
        running = [p for p in st.papers if p.status in ("Analysing", "hallucinator")]
        t.append(
            f" Workers: {st.args.jobs}   hallucinator: {'on' if st.args.hallucinator_enabled else 'off'}\n",
            style=DIM,
        )
        t.append(f" In-flight: {len(running)} | Completed: {st.done()}/{len(st.papers)}\n", style=DIM)
        t.append(f" Results: {st.outdir}\n\n", style=DIM)
        t.append(f" Checking ({len(running)})\n", style=f"bold {CYAN}")
        for p in running[:8]:
            t.append(f" {p.status[:12]:<12}", style=CYAN)
            t.append(f" #{p.pid} {trunc(p.pdf.name, 22)}\n", style=DIM)
        if len(running) > 8:
            t.append(f" +{len(running) - 8} more...\n", style=DIM)
        if not running:
            t.append(" (none)\n", style=DIM)
        t.append("\n Decisions\n", style=f"bold {CYAN}")
        dc = Counter(st.decisions.get(p.pid, {}).get("decision") or "undecided" for p in st.papers)
        for k in ("Pass", "Desk reject", "Discuss", "undecided"):
            t.append(f" {k:<12} {dc[k]}\n", style=DECISION_BADGE.get(k, ("", DIM))[1])
        t.append("\n Messages\n", style=f"bold {CYAN}")
        for msg, style in st.messages[-12:]:
            t.append(f" {msg}\n", style=style)
        return t

    def hints(self) -> Text:
        """Footer key hints; each screen has its own."""
        return Text("")

    def refresh_view(self, full: bool = False):
        """Redraw the screen; `full` rebuilds the table too."""
        self.refresh_chrome()

    # --- table helpers ---
    COLUMNS: list[tuple[str, int | None]] = []  # (label, width); None = takes the remaining width
    _cols_for = -1

    def setup_columns(self, t: DataTable) -> int:
        """(Re)create the columns when the width changes; return the width of the flexible column."""
        avail = (t.size.width or self.size.width or 120) - 3
        pad = 2 * t.cell_padding
        fixed = sum(w + pad for _, w in self.COLUMNS if w)
        flex = max(12, avail - fixed - pad)
        if self._cols_for != avail:
            self._cols_for = avail
            t.clear(columns=True)
            for label, w in self.COLUMNS:
                t.add_column(label, width=w or flex, key=label)
        return flex

    def on_resize(self, event):
        self.call_after_refresh(self.refresh_view, True)

    def table(self) -> DataTable | None:
        """The DataTable of the screen, if any."""
        q = self.query(DataTable)
        return q.first() if q else None

    def action_down(self):
        if t := self.table():
            t.action_cursor_down()

    def action_up(self):
        if t := self.table():
            t.action_cursor_up()

    def action_top(self):
        if (t := self.table()) and t.row_count:
            t.move_cursor(row=0)

    def action_bottom(self):
        if (t := self.table()) and t.row_count:
            t.move_cursor(row=t.row_count - 1)

    def action_pgdn(self):
        if t := self.table():
            t.action_page_down()

    def action_pgup(self):
        if t := self.table():
            t.action_page_up()

    # --- global actions ---
    def action_quit_confirm(self):
        self.app.push_screen(QuitConfirm())

    def action_help(self):
        self.app.push_screen(Help())

    def action_toggle_activity(self):
        self.app.show_activity = not self.app.show_activity
        self.query_one("#activity").set_class(not self.app.show_activity, "hidden")
        self.refresh_chrome()

    def action_export(self):
        self.app.push_screen(Export())

    def action_run(self):
        self.app.toggle_run()

    def action_config(self):
        from .config import ConfigScreen  # config.py subclasses Frame

        if not isinstance(self, ConfigScreen):
            self.app.push_screen(ConfigScreen())

    def open_pdf(self, pdf: Path):
        """Open a PDF in the desktop viewer."""
        opener = shutil.which("xdg-open") or shutil.which("open")
        if not opener:
            self.st.log("no PDF viewer (xdg-open) found", warn=True)
            return
        subprocess.Popen(
            [opener, str(pdf)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True
        )
        self.st.log(f"opened {pdf.name}")

    def edit_note(self, label: str, current: str, save):
        """Ask for a note and pass it to `save`."""

        def done(value):
            if value is not None:
                save(value)
                self.st.save()
                self.refresh_view(full=True)

        self.app.push_screen(NoteModal(label, current), done)

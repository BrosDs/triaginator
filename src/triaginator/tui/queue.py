"""Queue screen: one row per paper, with sorting, filters and search."""

from __future__ import annotations

import time

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.widgets import DataTable, Input, Static

from .frame import Frame
from .paper import PaperScreen
from .state import Paper
from .theme import (
    CYAN,
    DECISION_BADGE,
    DECISIONS,
    DIM,
    GREEN,
    RED,
    SPINNER,
    STATUS_GLYPH,
    STATUS_STYLE,
    TEXT,
    YELLOW,
    badge,
    trunc,
)

QUEUE_SORTS = ["order", "auto outcome", "FLAG count", "decision", "title", "status"]
QUEUE_FILTERS = ["all", "problems", "FLAG", "undecided", "decided"]
_AUTO_RANK = {"FLAG": 0, "CHECK": 1, "OK": 2, "": 3}
_DEC_RANK = {"Desk reject": 0, "Discuss": 1, "Pass": 2, "": 3}


class QueueScreen(Frame):
    """All the papers, with their outcome, counters and decision."""

    BINDINGS = Frame.BINDINGS + [
        Binding("space", "cycle_decision", show=False),
        Binding("n", "note", show=False),
        Binding("p", "pdf", show=False),
        Binding("s", "sort", show=False),
        Binding("S", "reverse", show=False),
        Binding("f", "filter", show=False),
        Binding("slash", "search", show=False),
        Binding("escape", "clear_search", show=False),
    ]
    sort_i, reverse, filter_i, search_q = 0, False, 0, ""

    def compose_main(self) -> ComposeResult:
        yield Static(classes="crumb", id="crumb")
        yield Static(classes="line", id="progress")
        yield Input(id="search", placeholder="search…")
        yield DataTable(cursor_type="row", zebra_stripes=False, id="queue")

    COLUMNS = [
        ("#", 4),
        ("Paper", None),
        ("Cat", 8),
        ("Pg", 3),
        ("OK", 3),
        ("CHK", 3),
        ("FLAG", 4),
        ("Refs?", 5),
        ("Auto", 8),
        ("Status", 15),
    ]

    def on_mount(self):
        super().on_mount()
        self.query_one(DataTable).focus()

    def visible(self) -> list[Paper]:
        """Papers that pass the filter and the search, in the current order."""
        st, f = self.st, QUEUE_FILTERS[self.filter_i]
        ps = []
        for p in st.papers:
            dec = st.decisions.get(p.pid, {}).get("decision", "")
            if f == "problems" and p.auto() not in ("FLAG", "CHECK"):
                continue
            if f == "FLAG" and p.auto() != "FLAG":
                continue
            if f == "undecided" and dec:
                continue
            if f == "decided" and not dec:
                continue
            if self.search_q and self.search_q.lower() not in f"{p.pid} {p.title} {p.pdf.name}".lower():
                continue
            ps.append(p)
        key = QUEUE_SORTS[self.sort_i]
        keyf = {
            "order": lambda p: p.order,
            "auto outcome": lambda p: (_AUTO_RANK.get(p.auto(), 3), -p.counts()["FLAG"]),
            "FLAG count": lambda p: -p.counts()["FLAG"],
            "decision": lambda p: _DEC_RANK[st.decisions.get(p.pid, {}).get("decision", "")],
            "title": lambda p: p.title.lower(),
            "status": lambda p: p.status,
        }[key]
        return sorted(ps, key=keyf, reverse=self.reverse)

    def status_cell(self, p: Paper) -> Text:
        """Status column, with a spinner while a paper is being analysed."""
        spin = SPINNER[self.app.tick % len(SPINNER)]
        return {
            "Queued": Text("Queued", style=DIM),
            "Cached": Text("Cached", style=f"dim {GREEN}"),
            "Analysing": Text(f"{spin} Analysing...", style=CYAN),
            "hallucinator": Text(f"{spin} hallucinator", style=CYAN),
            "Done": Text("Done", style=GREEN),
            "Failed": Text("Failed", style=RED),
        }.get(p.status, Text(p.status))

    def refresh_view(self, full: bool = False):
        """Redraw header and table."""
        st = self.st
        crumb = badge("Queue") + Text(" Queue", style=f"bold {TEXT}")
        crumb.append(f"  {st.pdf_dir}", style=DIM)
        if self.filter_i:
            crumb.append(f" [filter: {QUEUE_FILTERS[self.filter_i]}]", style=CYAN)
        if self.search_q:
            crumb.append(f" [search: {self.search_q}]", style=CYAN)
        self.query_one("#crumb", Static).update(crumb)
        n, done = len(st.papers), st.done()
        width = 30
        fill = int(width * done / n) if n else 0
        el = st.elapsed + (time.time() - st.t0 if st.t0 else 0)
        prog = Text(" " + "█" * fill + "░" * (width - fill), style=CYAN)
        prog.append(f" {done}/{n} ", style=TEXT)
        prog.append(f"{int(el // 60)}:{int(el % 60):02d}", style=DIM)
        self.query_one("#progress", Static).update(prog)

        t = self.query_one(DataTable)
        t.border_title = f" Sort: {QUEUE_SORTS[self.sort_i]} {'↑' if self.reverse else '↓'} (s) "
        cur = None
        if t.row_count:
            try:
                cur = t.coordinate_to_cell_key(t.cursor_coordinate).row_key.value
            except Exception:  # noqa: BLE001
                cur = None
        flex = self.setup_columns(t)
        t.clear()
        for p in self.visible():
            c = p.counts()
            dec = st.decisions.get(p.pid, {}).get("decision", "")
            name = Text()
            if dec in DECISION_BADGE:
                name.append(DECISION_BADGE[dec][0], style=f"bold {DECISION_BADGE[dec][1]}")
            name.append(trunc(p.title, flex - len(name.plain)), style=TEXT)
            refs = p.refs()
            row = p.row or {}
            t.add_row(
                Text(p.pid, style=DIM),
                name,
                Text(row.get("category", "—"), style=DIM),
                Text(str(row.get("pages", "—"))),
                Text(str(c["OK"]), style=GREEN),
                Text(str(c["CHECK"]), style=YELLOW if c["CHECK"] else DIM),
                Text(str(c["FLAG"]), style=RED if c["FLAG"] else DIM),
                Text(str(len(refs)) if p.row else "—", style=RED if refs else DIM),
                Text(STATUS_GLYPH.get(p.auto(), "—"), style=STATUS_STYLE.get(p.auto(), DIM)),
                self.status_cell(p),
                key=p.pid,
            )
        if cur is not None and cur in t.rows:
            t.move_cursor(row=t.get_row_index(cur), animate=False)
        self.refresh_chrome()

    def hints(self) -> Text:
        """Footer key hints."""
        run = badge("[r] Stop", RED, "white") if self.st.running else badge("[r] Start", CYAN)
        return run + Text(
            " Space:decision  Enter:open  n:note  p:pdf  s/S:sort  f:filter  /:search  c:config  "
            "e:export  ?:help  q:quit",
            style=DIM,
        )

    def current(self) -> Paper | None:
        """The selected paper."""
        t = self.query_one(DataTable)
        if not t.row_count:
            return None
        return self.st.by_pid.get(t.coordinate_to_cell_key(t.cursor_coordinate).row_key.value)

    def on_data_table_row_selected(self, event: DataTable.RowSelected):
        p = self.st.by_pid.get(event.row_key.value)
        if p is None:
            return
        if not p.row:
            self.st.log(f"#{p.pid} not analysed yet (press r)", warn=True)
            self.refresh_chrome()
            return
        self.app.push_screen(PaperScreen(p))

    def action_cycle_decision(self):
        if p := self.current():
            d = self.st.dec(p.pid)
            d["decision"] = DECISIONS[(DECISIONS.index(d.get("decision", "")) + 1) % len(DECISIONS)]
            self.st.save()
            self.refresh_view()

    def action_note(self):
        if p := self.current():
            d = self.st.dec(p.pid)
            self.edit_note(f"Note on paper #{p.pid}", d.get("notes", ""), lambda v: d.__setitem__("notes", v))

    def action_pdf(self):
        if p := self.current():
            self.open_pdf(p.pdf)

    def action_sort(self):
        self.sort_i = (self.sort_i + 1) % len(QUEUE_SORTS)
        self.refresh_view()

    def action_reverse(self):
        self.reverse = not self.reverse
        self.refresh_view()

    def action_filter(self):
        self.filter_i = (self.filter_i + 1) % len(QUEUE_FILTERS)
        self.refresh_view()

    def action_search(self):
        inp = self.query_one("#search", Input)
        inp.add_class("on")
        inp.value = self.search_q
        inp.focus()

    def action_clear_search(self):
        self.search_q = ""
        self.refresh_view()

    def on_input_changed(self, event: Input.Changed):
        self.search_q = event.value
        self.refresh_view()

    def on_input_submitted(self, event: Input.Submitted):
        event.input.remove_class("on")
        self.query_one(DataTable).focus()

    def on_key(self, event):
        inp = self.query_one("#search", Input)
        if event.key == "escape" and inp.has_class("on"):
            inp.remove_class("on")
            self.search_q = ""
            self.refresh_view()
            self.query_one(DataTable).focus()
            event.stop()

"""Paper screen: the criteria of one paper plus its flagged references."""

from __future__ import annotations

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.widgets import DataTable, Static

from .. import profile
from .detail import DetailScreen
from .frame import Frame
from .state import Paper
from .theme import (
    CYAN,
    DECISION_BADGE,
    DECISIONS,
    DIM,
    MANUAL,
    MANUAL_STYLE,
    REF_STYLE,
    REF_VERDICT_STYLE,
    REF_VERDICTS,
    SKIP,
    STATUS_GLYPH,
    STATUS_STYLE,
    TEXT,
    badge,
    trunc,
)


class PaperScreen(Frame):
    """One paper: a row per criterion, then a row per flagged reference."""

    BINDINGS = Frame.BINDINGS + [
        Binding("escape", "back", show=False),
        Binding("space", "cycle", show=False),
        Binding("D", "cycle_decision", show=False),
        Binding("n", "note", show=False),
        Binding("p", "pdf", show=False),
        Binding("f", "filter", show=False),
    ]
    problems_only = False

    def __init__(self, paper: Paper):
        super().__init__()
        self.paper = paper

    def compose_main(self) -> ComposeResult:
        yield Static(classes="crumb", id="crumb")
        yield Static(classes="line", id="summary")
        yield DataTable(cursor_type="row", id="criteria")
        yield Static(id="preview")

    COLUMNS = [("#", 4), ("Criterion / reference", 32), ("Auto", 15), ("Manual", 13), ("Evidence", None)]

    def on_mount(self):
        self.query_one("#preview", Static).border_title = " Evidence "
        super().on_mount()
        self.query_one(DataTable).focus()

    def items(self) -> list[tuple[str, str]]:
        """("c", key) for criteria, ("r", n) for flagged references."""
        R = self.paper.row.get("results", {})
        out = [
            ("c", k)
            for k, _ in profile.CRITERIA
            if not self.problems_only or R.get(k, {}).get("status") not in ("OK", "N/A")
        ]
        out += [("r", str(f["n"])) for f in self.paper.refs()]
        return out

    def crit_name(self, k: str) -> str:
        """Display name of a criterion."""
        return dict(profile.CRITERIA).get(k, k)

    def ref(self, n: str) -> dict:
        """Flagged reference number `n` of the paper."""
        return next((f for f in self.paper.refs() if str(f["n"]) == n), {})

    def refresh_view(self, full: bool = False):
        """Redraw header, table and preview."""
        st, p = self.st, self.paper
        row = p.row or {}
        d = st.decisions.get(p.pid, {})
        crumb = badge("Paper") + Text(" > ", style=DIM) + Text(f"#{p.pid} {trunc(p.title, 90)}", style="bold")
        self.query_one("#crumb", Static).update(crumb)
        dec = d.get("decision", "")
        s = Text(
            f" {row.get('category', '?')} · {row.get('pages', '?')} pages "
            f"(body {row.get('body_pages', '?')}) · {p.pdf.name} · auto ",
            style=DIM,
        )
        s.append(STATUS_GLYPH.get(p.auto(), "—"), style=STATUS_STYLE.get(p.auto(), DIM))
        s.append(" · decision ", style=DIM)
        s.append(dec or "—", style=f"bold {DECISION_BADGE[dec][1]}" if dec in DECISION_BADGE else DIM)
        self.query_one("#summary", Static).update(s)

        t = self.query_one(DataTable)
        t.border_title = (
            f" Criteria ({len(profile.CRITERIA)}) + flagged references ({len(p.refs())})"
            f"{' | filter: problems' if self.problems_only else ''} (f) "
        )
        cur = t.cursor_row if t.row_count else 0
        flex = self.setup_columns(t)
        t.clear()
        R = row.get("results", {})
        cd, rd = d.get("criteria", {}), d.get("refs", {})
        for i, (kind, key) in enumerate(self.items(), 1):
            if kind == "c":
                x = R.get(key, {})
                stt = x.get("status", "")
                man = cd.get(key, {}).get("manual", "")
                t.add_row(
                    Text(str(i), style=DIM),
                    Text(self.crit_name(key), style=TEXT),
                    Text(STATUS_GLYPH.get(stt, stt), style=STATUS_STYLE.get(stt, DIM)),
                    Text(man or "—", style=MANUAL_STYLE.get(man, DIM)),
                    Text(trunc(x.get("evidence", ""), flex), style=DIM),
                    key=f"c:{key}",
                )
            else:
                f = self.ref(key)
                lab, sty = REF_STYLE.get(f.get("status"), (f.get("status", ""), DIM))
                man = rd.get(key, "")
                t.add_row(
                    Text(f"R{key}", style=DIM),
                    Text(trunc(f.get("title") or f.get("raw", ""), 32), style=SKIP),
                    Text(lab, style=sty),
                    Text(man or "—", style=REF_VERDICT_STYLE.get(man, DIM)),
                    Text(trunc(f.get("raw", ""), flex), style=DIM),
                    key=f"r:{key}",
                )
        if t.row_count:
            t.move_cursor(row=min(cur, t.row_count - 1), animate=False)
        self.update_preview()
        self.refresh_chrome()

    def current(self) -> tuple[str, str] | None:
        """(kind, key) of the selected row: ('c', criterion) or ('r', reference number)."""
        t = self.query_one(DataTable)
        if not t.row_count:
            return None
        kind, key = t.coordinate_to_cell_key(t.cursor_coordinate).row_key.value.split(":", 1)
        return kind, key

    def update_preview(self):
        """Show the evidence of the selected row below the table."""
        cur = self.current()
        txt = ""
        if cur and cur[0] == "c":
            txt = self.paper.row["results"].get(cur[1], {}).get("evidence", "")
            txt = "\n".join(x.strip() for x in txt.split(" | "))
        elif cur:
            txt = self.ref(cur[1]).get("raw", "")
        self.query_one("#preview", Static).update(Text(txt or "—", style=DIM))

    def on_data_table_row_highlighted(self, event):
        self.update_preview()

    def on_data_table_row_selected(self, event: DataTable.RowSelected):
        kind, key = event.row_key.value.split(":", 1)
        self.app.push_screen(DetailScreen(self.paper, kind, key))

    def hints(self) -> Text:
        """Footer key hints."""
        h = Text()
        if self.problems_only:
            h.append(" [filter: problems] ", style=CYAN)
        return h + Text(
            " Space:manual outcome  D:paper decision  Enter:detail  n:note  p:pdf  f:filter  "
            "c:config  e:export  Esc:back",
            style=DIM,
        )

    def action_back(self):
        self.app.pop_screen()

    def action_cycle(self):
        cur = self.current()
        if not cur:
            return
        d = self.st.dec(self.paper.pid)
        if cur[0] == "c":
            m = d.setdefault("criteria", {}).setdefault(cur[1], {})
            m["manual"] = MANUAL[(MANUAL.index(m.get("manual", "")) + 1) % len(MANUAL)]
        else:
            refs = d.setdefault("refs", {})
            refs[cur[1]] = REF_VERDICTS[(REF_VERDICTS.index(refs.get(cur[1], "")) + 1) % len(REF_VERDICTS)]
        self.st.save()
        self.refresh_view()

    def action_cycle_decision(self):
        d = self.st.dec(self.paper.pid)
        d["decision"] = DECISIONS[(DECISIONS.index(d.get("decision", "")) + 1) % len(DECISIONS)]
        self.st.save()
        self.refresh_view()

    def action_note(self):
        cur = self.current()
        if not cur:
            return
        d = self.st.dec(self.paper.pid)
        if cur[0] == "c":
            m = d.setdefault("criteria", {}).setdefault(cur[1], {})
            self.edit_note(
                f"Note on '{self.crit_name(cur[1])}' (#{self.paper.pid})",
                m.get("notes", ""),
                lambda v: m.__setitem__("notes", v),
            )
        else:
            self.edit_note(
                f"Note on paper #{self.paper.pid}", d.get("notes", ""), lambda v: d.__setitem__("notes", v)
            )

    def action_pdf(self):
        self.open_pdf(self.paper.pdf)

    def action_filter(self):
        self.problems_only = not self.problems_only
        self.refresh_view()

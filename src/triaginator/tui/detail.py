"""Detail screen: the evidence of one criterion, or the validation of one reference."""

from __future__ import annotations

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.widgets import Static

from .. import profile
from .frame import Frame
from .state import Paper
from .theme import (
    CYAN,
    DIM,
    MANUAL,
    MANUAL_STYLE,
    RED,
    REF_STYLE,
    REF_VERDICT_STYLE,
    REF_VERDICTS,
    STATUS_GLYPH,
    STATUS_STYLE,
    TEXT,
    badge,
    trunc,
)


class DetailScreen(Frame):
    """Full evidence of a criterion, or the details of a flagged reference."""

    BINDINGS = Frame.BINDINGS + [
        Binding("escape", "back", show=False),
        Binding("space", "cycle", show=False),
        Binding("n", "note", show=False),
        Binding("p", "pdf", show=False),
    ]

    def __init__(self, paper: Paper, kind: str, key: str):
        super().__init__()
        self.paper, self.kind, self.key = paper, kind, key

    def compose_main(self) -> ComposeResult:
        yield Static(classes="crumb", id="crumb")
        with VerticalScroll(id="detail"):
            yield Static(id="detail-text")

    def on_mount(self):
        super().on_mount()
        self.query_one("#detail").focus()

    @staticmethod
    def section(t: Text, title: str):
        """Append a section title."""
        t.append(f"\n  {title.upper()}\n", style=f"bold {CYAN}")

    @staticmethod
    def field(t: Text, label: str, value, style: str = TEXT):
        """Append a label: value line."""
        t.append(f"  {label:<16}", style=DIM)
        t.append(f"{value}\n", style=style)

    def refresh_view(self, full: bool = False):
        """Redraw the detail text."""
        p, d = self.paper, self.st.decisions.get(self.paper.pid, {})
        t = Text()
        if self.kind == "c":
            name = dict(profile.CRITERIA).get(self.key, self.key)
            x = p.row["results"].get(self.key, {})
            m = d.get("criteria", {}).get(self.key, {})
            crumb = (
                badge("Criterion")
                + Text(" > ", style=DIM)
                + Text(f"#{p.pid} {trunc(p.title, 50)}", style="bold")
                + Text(" > ", style=DIM)
                + Text(name)
            )
            self.section(t, "Criterion")
            self.field(t, "Name", name)
            self.field(t, "Paper", f"#{p.pid} {p.title}")
            self.field(t, "File", p.pdf.name)
            self.section(t, "Result")
            stt = x.get("status", "")
            self.field(t, "Auto outcome", STATUS_GLYPH.get(stt, stt), STATUS_STYLE.get(stt, DIM))
            self.field(
                t,
                "Manual outcome",
                m.get("manual") or "— (Space to set)",
                MANUAL_STYLE.get(m.get("manual", ""), DIM),
            )
            self.field(t, "Notes", m.get("notes") or "— (n to edit)", TEXT if m.get("notes") else DIM)
            self.section(t, "Evidence")
            ev = [e.strip() for e in (x.get("evidence") or "").split(" | ") if e.strip()]
            for e in ev or ["(none)"]:
                t.append(f"  • {e}\n", style=TEXT)
        else:
            f = next((f for f in p.refs() if str(f["n"]) == self.key), {})
            v = d.get("refs", {}).get(self.key, "")
            crumb = (
                badge("Reference")
                + Text(" > ", style=DIM)
                + Text(f"#{p.pid} {trunc(p.title, 50)}", style="bold")
                + Text(" > ", style=DIM)
                + Text(f"#{self.key} {trunc(f.get('title', ''), 40)}")
            )
            if v:
                t.append(f"  ✓ Marked as {v.upper()}\n", style=f"bold {REF_VERDICT_STYLE.get(v, DIM)}")
            self.section(t, "Citation")
            self.field(t, "Title", f.get("title") or "—")
            self.field(t, "Raw Citation", f.get("raw") or "—")
            self.field(t, "Authors", f.get("ref_authors") or "—")
            self.section(t, "Validation")
            lab, sty = REF_STYLE.get(f.get("status"), (f.get("status", ""), DIM))
            self.field(t, "Status", lab, sty)
            self.field(t, "Source", f.get("source") or "—")
            self.field(t, "DB Authors", f.get("found_authors") or "—")
            self.field(t, "Found URL", f.get("url") or "—", CYAN if f.get("url") else DIM)
            if f.get("fp_reason"):
                self.field(t, "FP reason", f["fp_reason"])
            if f.get("failed_dbs"):
                self.section(t, "Failed databases")
                for db in f["failed_dbs"].split(", "):
                    t.append(f"  - {db}\n", style=RED)
            self.section(t, "Manual validation")
            self.field(t, "Verdict", v or "— (Space to set)", REF_VERDICT_STYLE.get(v, DIM))
            t.append(
                "\n  Full hallucinator results: hallucinator-tui --load "
                f"{self.st.outdir / 'hallucinator' / (p.pdf.stem + '.json')}\n",
                style=DIM,
            )
        self.query_one("#crumb", Static).update(crumb)
        self.query_one("#detail-text", Static).update(t)
        self.refresh_chrome()

    def hints(self) -> Text:
        """Footer key hints."""
        what = "manual outcome" if self.kind == "c" else "validation"
        return Text(f" j/k:scroll  Space:{what}  n:note  p:pdf  e:export  Esc:back  ?:help", style=DIM)

    def action_down(self):
        self.query_one("#detail").scroll_down(animate=False)

    def action_up(self):
        self.query_one("#detail").scroll_up(animate=False)

    def action_top(self):
        self.query_one("#detail").scroll_home(animate=False)

    def action_bottom(self):
        self.query_one("#detail").scroll_end(animate=False)

    def action_back(self):
        self.app.pop_screen()

    def action_cycle(self):
        d = self.st.dec(self.paper.pid)
        if self.kind == "c":
            m = d.setdefault("criteria", {}).setdefault(self.key, {})
            m["manual"] = MANUAL[(MANUAL.index(m.get("manual", "")) + 1) % len(MANUAL)]
        else:
            refs = d.setdefault("refs", {})
            refs[self.key] = REF_VERDICTS[
                (REF_VERDICTS.index(refs.get(self.key, "")) + 1) % len(REF_VERDICTS)
            ]
        self.st.save()
        self.refresh_view()

    def action_note(self):
        d = self.st.dec(self.paper.pid)
        if self.kind == "c":
            m = d.setdefault("criteria", {}).setdefault(self.key, {})
            self.edit_note("Note on this criterion", m.get("notes", ""), lambda v: m.__setitem__("notes", v))
        else:
            self.edit_note(
                f"Note on paper #{self.paper.pid}", d.get("notes", ""), lambda v: d.__setitem__("notes", v)
            )

    def action_pdf(self):
        self.open_pdf(self.paper.pdf)

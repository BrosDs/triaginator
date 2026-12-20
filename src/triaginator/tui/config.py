"""Config screen: one tab per section, Enter edits, Space toggles, Ctrl+S saves."""

from __future__ import annotations

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Input, Static

from .. import config
from .frame import Frame
from .theme import CYAN, DIM, GREEN, RED, TEXT, YELLOW, badge


class ConfigScreen(Frame):
    """Settings of the config file, one tab per section."""

    BINDINGS = Frame.BINDINGS + [
        Binding("escape", "back", show=False),
        Binding("enter", "edit", show=False),
        Binding("space", "toggle", show=False),
        Binding("ctrl+s", "save", show=False, priority=True),
    ]
    sec_i, cur = 0, 0
    editing: tuple | None = None

    def compose_main(self) -> ComposeResult:
        yield Static(classes="crumb", id="cfg-head")
        yield Static(classes="line", id="cfg-path")
        with VerticalScroll(id="cfg-box"):
            yield Static(id="cfg-body")
        yield Input(id="cfg-edit")
        yield Static(id="cfg-help")

    def on_mount(self):
        super().on_mount()
        self.query_one("#cfg-box").focus()

    def items(self) -> list[tuple]:
        """Settings of the current tab."""
        sec = config.CONFIG_SECTIONS[self.sec_i][0]
        return [x for x in config.SETTINGS if x[0] == sec]

    def value_text(self, item) -> Text:
        """How a setting is shown: [✓]/[ ] for booleans, (not set) for empty paths."""
        _sec, _key, dest, kind, *_ = item
        v = config.from_arg(kind, getattr(self.st.args, dest))
        if kind == "bool":
            return Text("[✓] on", style=GREEN) if v else Text("[ ] off", style=DIM)
        if kind.startswith("choice:"):
            return Text(str(v), style=CYAN) + Text("  (Enter to cycle)", style=DIM)
        if kind == "path":
            if not v:
                return Text("(not set)", style=DIM)
            return Text(v if len(v) <= 60 else "..." + v[-57:], style=DIM)
        return Text(str(v) if v != "" else "(empty)", style=DIM)

    def refresh_view(self, full: bool = False):
        """Redraw tabs, settings and help line."""
        st = self.st
        head = badge("Config") + Text(" > Config  ", style=f"bold {TEXT}")
        for i, (_sec, title) in enumerate(config.CONFIG_SECTIONS):
            if i == self.sec_i:
                head.append(f" [{title}] ", style=f"bold black on {CYAN}")
            else:
                head.append(f"  {title}  ", style=DIM)
        self.query_one("#cfg-head", Static).update(head)
        path = st.args.config_file
        self.query_one("#cfg-path", Static).update(
            Text(f"  Config: {path}{'' if path.exists() else '  (not saved yet)'}", style=DIM)
        )
        items = self.items()
        self.cur = min(self.cur, len(items) - 1)
        body = Text("\n")
        for i, item in enumerate(items):
            dest, label = item[2], item[5]
            body.append("  " + ("> " if i == self.cur else "  "), style=CYAN)
            body.append(f"{label:<26}", style=TEXT)
            if self.editing and self.editing[0] == dest:
                body.append("✎ editing below", style=CYAN)
            else:
                body.append_text(self.value_text(item))
            src = st.args.config_sources.get(dest)
            if src in ("cli", "env"):
                body.append(f"  [{src}]", style=YELLOW)
            body.append("\n")
        self.query_one("#cfg-body", Static).update(body)
        hlp = items[self.cur][6] if items else ""
        src = st.args.config_sources.get(items[self.cur][2]) if items else ""
        note = {
            "cli": " — set on the command line",
            "env": " — set by an environment variable",
            "tui": " — changed here",
            "file": " — from the config file",
            "default": " — default",
        }.get(src, "")
        self.query_one("#cfg-help", Static).update(Text(f"  {hlp}{note}", style=DIM))
        self.query_one("#cfg-edit").display = bool(self.editing)
        self.refresh_chrome()

    def hints(self) -> Text:
        """Footer: key hints, plus the unsaved and next-batch warnings."""
        if self.editing:
            return Text(" Type value, Enter:confirm, Esc:cancel", style=DIM)
        sec = config.CONFIG_SECTIONS[self.sec_i][0]
        hint = "Space/Enter:toggle" if sec == "display" else "Enter:edit value  Space:toggle"
        t = Text(f" j/k:navigate  Tab:section  {hint}  Ctrl+S:save  Esc:back", style=DIM)
        if self.app.config_dirty:
            t.append("  ● unsaved", style=YELLOW)
        if self.st.running:
            t.append("  ⚠ changes apply to next batch", style=YELLOW)
        return t

    # --- navigation ---
    def action_down(self):
        if not self.editing:
            self.cur = min(self.cur + 1, len(self.items()) - 1)
            self.refresh_view()

    def action_up(self):
        if not self.editing:
            self.cur = max(self.cur - 1, 0)
            self.refresh_view()

    def action_top(self):
        self.cur = 0
        self.refresh_view()

    def action_bottom(self):
        self.cur = len(self.items()) - 1
        self.refresh_view()

    def action_toggle_activity(self):  # Tab = next section here, as in hallucinator-tui
        if self.editing:
            return
        self.sec_i = (self.sec_i + 1) % len(config.CONFIG_SECTIONS)
        self.cur = 0
        self.refresh_view()

    # --- editing ---
    def set_value(self, item, value):
        """Apply a setting to this session; it is written only on save."""
        _sec, key, dest, kind, *_ = item
        setattr(self.st.args, dest, config.to_arg(kind, value))
        self.st.args.config_sources[dest] = "tui"
        self.app.config_dirty = True
        if dest in ("chair", "chairs"):  # keep chair within 1..chairs
            a = self.st.args
            a.chairs = max(1, a.chairs)
            a.chair = min(max(1, a.chair), a.chairs)
        if dest == "show_activity":
            self.app.show_activity = bool(value)
            self.query_one("#activity").set_class(not self.app.show_activity, "hidden")
        self.st.log(f"config: {item[0]}.{key} = {value}")
        self.refresh_view()

    def action_toggle(self):
        if self.editing:
            return
        item = self.items()[self.cur]
        kind, dest = item[3], item[2]
        cur = config.from_arg(kind, getattr(self.st.args, dest))
        if kind == "bool":
            self.set_value(item, not cur)
        elif kind.startswith("choice:"):
            opts = kind[7:].split(",")
            nxt = opts[(opts.index(str(cur)) + 1) % len(opts)]
            self.set_value(item, config.parse_setting(kind, nxt))

    def action_edit(self):
        if self.editing:
            return
        item = self.items()[self.cur]
        kind, dest = item[3], item[2]
        if kind == "bool" or kind.startswith("choice:"):
            self.action_toggle()
            return
        self.editing = item and (dest, item)
        inp = self.query_one("#cfg-edit", Input)
        inp.value = str(config.from_arg(kind, getattr(self.st.args, dest)))
        self.refresh_view()
        inp.focus()
        inp.cursor_position = len(inp.value)

    def on_input_submitted(self, event: Input.Submitted):
        if not self.editing:
            return
        item = self.editing[1]
        self.editing = None
        try:
            value = config.parse_setting(item[3], event.value.strip())
        except ValueError as e:
            self.st.log(f"config: invalid value for {item[1]}: {e}", warn=True)
            value = None
        self.query_one("#cfg-box").focus()
        if value is not None:
            self.set_value(item, value)
        else:
            self.refresh_view()

    # --- save / leave ---
    def action_save(self):
        try:
            path = config.save_config(self.st.args)
        except OSError as e:
            self.st.log(f"Config save failed: {e}", warn=True)
            self.refresh_view()
            return
        self.app.config_dirty = False
        for d, src in self.st.args.config_sources.items():
            if src == "tui":
                self.st.args.config_sources[d] = "file"
        self.st.log(f"Config saved to {path}")
        self.app.pop_screen()

    def action_back(self):
        if self.editing:
            self.editing = None
            self.query_one("#cfg-box").focus()
            self.refresh_view()
            return
        if self.app.config_dirty:

            def answer(choice):
                if choice == "save":
                    self.action_save()
                elif choice == "discard":
                    self.app.config_dirty = False  # values stay for this session, not written
                    self.app.pop_screen()

            self.app.push_screen(UnsavedConfig(), answer)
            return
        self.app.pop_screen()


class UnsavedConfig(ModalScreen):
    """Asked when leaving the Config screen with unsaved changes."""

    BINDINGS = [
        Binding("y", "choose('save')", show=False),
        Binding("n", "choose('discard')", show=False),
        Binding("escape", "choose('stay')", show=False),
        Binding("q", "quit_app", show=False),
    ]

    def compose(self) -> ComposeResult:
        t = Text("\n  Unsaved config changes. Save before leaving?\n\n", style=f"bold {TEXT}")
        t.append("  y", style=f"bold {GREEN}")
        t.append(": save   ", style=DIM)
        t.append("n", style=f"bold {RED}")
        t.append(": discard   ", style=DIM)
        t.append("Esc", style=f"bold {CYAN}")
        t.append(": cancel", style=DIM)
        w = Static(t, id="unsaved", classes="modal")
        w.border_title = " Unsaved Changes "
        yield w

    def action_choose(self, choice: str):
        self.dismiss(choice)

    def action_quit_app(self):
        self.app.exit()

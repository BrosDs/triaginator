"""Logo and start-up splash."""

from __future__ import annotations

from rich.text import Text
from textual.app import ComposeResult
from textual.screen import ModalScreen
from textual.widgets import Static

from .. import profile
from .theme import DIM, RAINBOW

# "TRIAGINATOR" in the same 3-row block font as the hallucinator logo
_GLYPHS = {
    "I": ("▀█▀", "░█░", "▀▀▀"),
    "N": ("█▀█", "█░█", "▀░▀"),
    "A": ("█▀█", "█▀█", "▀░▀"),
    "G": ("█▀▀", "█░█", "▀▀▀"),
    "T": ("▀█▀", "░█░", "░▀░"),
    "O": ("█▀█", "█░█", "▀▀▀"),
    "R": ("█▀▄", "█▀▄", "▀░▀"),
}


LOGO = ["░" + "░".join(_GLYPHS[c][i] for c in "TRIAGINATOR") + "░" for i in range(3)]
ICON = ["  ╭─────╮ ", "  │ ✓✗? │ ", "  ╰─────╯ "]


class Splash(ModalScreen):
    """Rainbow logo shown for two seconds at start-up."""

    def compose(self) -> ComposeResult:
        yield Static(id="splash", classes="modal")

    def on_mount(self):
        self.i = 0
        self.animate_logo()
        self.set_interval(0.1, self.animate_logo)
        self.set_timer(2.0, self.close)

    def close(self) -> None:
        """Dismiss, unless the user already did."""
        if self.is_current:
            self.dismiss()

    def animate_logo(self):
        """Shift the rainbow by one step."""
        self.i += 1
        t = Text()
        for line in LOGO:
            for j, ch in enumerate(line):
                t.append(ch, style=f"bold {RAINBOW[(j // 4 + self.i) % len(RAINBOW)]}")
            t.append("\n")
        t.append(f"\n{profile.CONF.name} — desk-rejection checks, all local", style=DIM)
        self.query_one("#splash", Static).update(t)

    def on_key(self, event):
        event.stop()
        if event.key == "q":
            self.app.exit()
        else:
            self.close()

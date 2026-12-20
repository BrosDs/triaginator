"""triaginator-tui: the Textual app, the analysis worker and the entry point."""

from __future__ import annotations

import concurrent.futures as cf
import copy
import shutil
import time
from pathlib import Path

from textual.app import App
from textual.binding import Binding

from .. import checks, cli, export, hallucinator, processing, profile
from .banner import Splash
from .frame import Frame
from .queue import QueueScreen
from .state import Paper, State
from .theme import CSS


class TriaginatorApp(App):
    """The terminal UI. Screens read and change the shared `State`."""

    CSS = CSS
    TITLE = "triaginator"
    BINDINGS = [Binding("ctrl+c", "quit", show=False, priority=True)]

    def __init__(self, state: State, autostart: bool):
        super().__init__()
        self.state = state
        self.autostart = autostart
        self.show_activity = bool(state.args.show_activity)
        self.config_dirty = False
        self.tick = 0
        self.dirty = False

    def on_mount(self):
        args = self.state.args
        if args.config_file.exists():
            self.state.log(f"Config loaded from {args.config_file}")
        for w in args.config_warnings:
            self.state.log(f"config: {w}", warn=True)
        self.state.log(f"{len(self.state.papers)} PDFs from {self.state.pdf_dir}")
        cached = sum(p.status == "Cached" for p in self.state.papers)
        if cached:
            self.state.log(f"{cached} papers loaded from the cache of a previous run")
        self.push_screen(QueueScreen())
        if args.splash:
            self.push_screen(Splash())
        self.set_interval(0.1, self.on_tick)
        if self.autostart:
            self.toggle_run()

    def on_tick(self):
        self.tick += 1
        scr = self.screen
        if not isinstance(scr, Frame):
            return
        if self.dirty or (self.state.running and isinstance(scr, QueueScreen) and self.tick % 2 == 0):
            self.dirty = False
            scr.refresh_view()
        elif self.tick % 5 == 0:
            scr.refresh_chrome()

    # --- processing ---
    def toggle_run(self):
        """Start the analysis, or ask the running one to stop."""
        st = self.state
        if st.running:
            st.stop.set()
            st.log("stopping: running papers will finish", warn=True)
            self.dirty = True
            return
        if not st.papers:
            st.log("no PDFs to analyse", warn=True)
            return
        a = st.args
        if a.hallucinator_enabled and not shutil.which(a.hallucinator) and not Path(a.hallucinator).exists():
            st.log(
                f"'{a.hallucinator}' not found: fix it in the config (c) or disable hallucinator", warn=True
            )
            self.dirty = True
            return
        st.running = True
        st.stop.clear()
        st.t0 = time.time()
        for p in st.papers:
            p.status = "Queued"
        st.log("analysis started")
        self.dirty = True
        self.run_worker(self.process, thread=True, exclusive=True)

    def process(self):
        """Worker thread: analyse the queued papers, a few at a time."""
        st = self.state
        args = copy.copy(st.args)  # settings changed in Config apply to the next batch
        try:
            profile.load_profile(args.profile)
            checks.apply_thresholds(args)
        except SystemExit as e:
            self.call_from_thread(self.finish, f"keyword file error: {e}")
            return

        def one(p: Paper):
            if st.stop.is_set():
                return p, None, "stopped"
            p.status = "Analysing"
            self.dirty = True

            def log(msg, p=p):
                if "hallucinator" in msg:
                    p.status = "hallucinator"
                    self.dirty = True

            try:
                return p, processing.analyse(p.pdf, st.outdir, args, log=log), ""
            except Exception as e:  # noqa: BLE001
                return p, None, f"{type(e).__name__}: {e}"

        with cf.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
            futs = [ex.submit(one, p) for p in st.papers]
            for f in cf.as_completed(futs):
                p, row, err = f.result()
                if err == "stopped":
                    p.status = "Queued" if not p.row else "Cached"
                    continue
                with st.lock:
                    if row is not None:
                        p.row, p.status = row, "Done"
                        flags = [
                            n
                            for k, n in profile.CRITERIA
                            if row["results"].get(k, {}).get("status") == "FLAG"
                        ]
                        st.log(
                            f"#{p.pid} {checks.overall(row)} {', '.join(flags)}".rstrip(),
                            warn=checks.overall(row) == "FLAG",
                        )
                    else:
                        p.status, p.error = "Failed", err
                        st.log(f"#{p.pid} failed: {err}", warn=True)
                self.dirty = True
        self.call_from_thread(self.finish, "")

    def finish(self, err: str):
        """Called when the worker ends: export and ring the bell."""
        st = self.state
        st.running = False
        if st.t0:
            st.elapsed += time.time() - st.t0
            st.t0 = None
        if err:
            st.log(err, warn=True)
        else:
            st.log("analysis finished" + (" (stopped)" if st.stop.is_set() else ""))
            self.export()
            self.bell()
        self.dirty = True

    def export(self):
        """Write the xlsx/CSV with the current decisions."""
        st = self.state
        rows = st.rows()
        if not rows:
            st.log("nothing to export yet", warn=True)
            return
        try:
            xlsx = export.write_outputs(rows, st.outdir, st.pdf_dir, st.args.chair, st.args.chairs)
            st.unexported = False
            st.log(f"exported {xlsx.name}")
        except Exception as e:  # noqa: BLE001
            st.log(f"export failed: {e}", warn=True)
        self.dirty = True


def main():
    """Entry point of triaginator-tui."""
    ap = cli.build_parser(
        "triaginator — desk-rejection helper for program chairs, terminal UI (it flags, the chairs decide)"
    )
    ap.add_argument("--start", action="store_true", help="start the analysis right away (otherwise press r)")
    args = ap.parse_args()
    cli.handle_config_args(ap, args)
    hallucinator.check_hallucinator(args)
    state = State(args)
    TriaginatorApp(state, args.start).run()

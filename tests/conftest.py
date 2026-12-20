"""Shared fixtures: an isolated configuration and synthetic PDFs (no real submission is needed)."""

from __future__ import annotations

from pathlib import Path

import pymupdf as fitz
import pytest

from triaginator import cli, config, profile

LOREM = (
    "We study the security of the system and evaluate the attack in a controlled setting. "
    "Results show a success rate of 93.5% over 1200 runs, with a median latency of 12 ms. "
)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """No user config, no env settings: every test starts from the defaults."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    for name in list(__import__("os").environ):
        if name.startswith("TRIAGINATOR_"):
            monkeypatch.delenv(name)


@pytest.fixture
def args_for():
    """Resolved settings for a command line, as the CLI builds them."""

    def build(*argv: str):
        args = cli.build_parser().parse_args(list(argv))
        config.resolve_settings(args)
        profile.load_profile(args.profile)
        return args

    return build


@pytest.fixture
def make_pdf(tmp_path):
    """Write a synthetic paper: `body_pages` pages of text, then References.

    `size` is the page size in points, `title` goes on top of page 1 in a large font, and `extra`
    is appended to the body (e.g. an unresolved reference).
    """

    def build(name="paper1.pdf", title="A Study of Things", body_pages=3, size=(612, 792), extra=""):
        doc = fitz.open()
        w, h = size
        for i in range(body_pages + 1):
            page = doc.new_page(width=w, height=h)
            y = 72
            if i == 0:
                page.insert_text((72, y), title, fontsize=17)
                y += 40
                page.insert_text((72, y), "Abstract", fontsize=10)
                y += 14
            if i == body_pages:
                page.insert_text((72, y), "References", fontsize=12)
                page.insert_text((72, y + 16), "[1] A. Author. A paper. In Proc. Conf., 2024.", fontsize=10)
                continue
            text = LOREM * 18 + (extra if i == body_pages - 1 else "")
            box = fitz.Rect(54, y, w - 54, h - 72)
            # insert_textbox writes nothing at all if the text does not fit
            assert page.insert_textbox(box, text, fontsize=10) >= 0
        path = Path(tmp_path) / name
        doc.save(path)
        return path

    return build

"""PDF text extraction (PyMuPDF) and the structural parsing shared by the checks:
title, abstract, where the References and the appendices start, body font, text block.
"""

from __future__ import annotations

import hashlib
import re
import statistics
from collections import Counter
from pathlib import Path

import pymupdf as fitz  # PyMuPDF

# Structural regexes (not keywords): they stay here
REFS_HEAD_RE = re.compile(r"^\s*(?:\d+\.?\s*)?(References|Bibliography|REFERENCES|BIBLIOGRAPHY)\s*$")
APPX_HEAD_RE = re.compile(r"^\s*(?:Appendix|APPENDIX|Appendices|APPENDICES)\b")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
FIG_RE = re.compile(r"^\s*(?:Figure|Fig\.)\s*\d+[:.]", re.I | re.M)
TAB_RE = re.compile(r"^\s*Table\s*(?:\d+|[IVX]+)[:.]?", re.I | re.M)
CAPTION_RE = re.compile(r"^\s*(?:Figure|Fig\.|Table)\s*(?:\d+|[IVX]+)\b", re.I)
NUM_RESULT_RE = re.compile(r"\b\d+(?:\.\d+)?\s?(?:%|ms|µs|us|s\b|seconds|Mbps|kbps|Hz|dB|x\b|×)")


def sha1(path: Path) -> str:
    """SHA-1 of a file, used as the cache key."""
    h = hashlib.sha1()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def paper_id(path: Path) -> str:
    """Paper ID from the file name (HotCRP: <conf>-paper<N>.pdf)."""
    m = re.search(r"paper[-_]?(\d+)", path.stem, re.I) or re.search(r"(\d+)", path.stem)
    return m.group(1) if m else path.stem


def snippet(text: str, m: re.Match, width: int = 60) -> str:
    """Text around a match, on one line."""
    a, b = max(0, m.start() - width), min(len(text), m.end() + width)
    return "…" + re.sub(r"\s+", " ", text[a:b]).strip() + "…"


def find_all(rx: re.Pattern, text: str, limit: int = 3) -> list[str]:
    """Snippets of the first `limit` matches."""
    out = []
    for m in rx.finditer(text):
        out.append(snippet(text, m))
        if len(out) >= limit:
            break
    return out


class Doc:
    """A submission PDF: text per page, spans, and where the main parts start."""

    def __init__(self, path: Path):
        self.path = path
        self.doc = fitz.open(path)
        self.n_pages = self.doc.page_count
        self.meta = self.doc.metadata or {}
        self.pages_text = [p.get_text("text") for p in self.doc]
        self.pages_dict = [p.get_text("dict") for p in self.doc]
        self.full = "\n".join(self.pages_text)
        self.refs_page, self.refs_y = self._find_heading(REFS_HEAD_RE)
        self.appx_page, _ = self._find_heading(APPX_HEAD_RE, after=self.refs_page or 0)
        end = self.refs_page if self.refs_page is not None else self.n_pages
        self.body_text = "\n".join(self.pages_text[: end + 1])
        if self.refs_page is not None:
            # cut the body at the "References" line
            last = self.pages_text[self.refs_page]
            m = re.search(r"^\s*(?:\d+\.?\s*)?(References|Bibliography)\s*$", last, re.I | re.M)
            if m:
                self.body_text = "\n".join(self.pages_text[: self.refs_page] + [last[: m.start()]])

    def body_pages(self) -> list[int]:
        """Indexes of the pages up to the one where the References start."""
        last_body = self.refs_page if self.refs_page is not None else self.n_pages - 1
        return list(range(0, max(1, last_body + 1)))

    def body_font(self) -> tuple[float, str] | None:
        """Size (mode weighted by characters) and name of the body font."""
        cnt: Counter = Counter()
        fonts: Counter = Counter()
        for i in self.body_pages():
            for s in self.spans(i):
                cnt[round(s["size"] * 2) / 2] += len(s["text"])
                fonts[s["font"].split("+")[-1]] += len(s["text"])
        if not cnt:
            return None
        return cnt.most_common(1)[0][0], fonts.most_common(1)[0][0]

    def text_block(self) -> dict | None:
        """Text block (medians) and columns, on the full body pages (the first one excluded)."""
        if hasattr(self, "_tb"):
            return self._tb
        pages = self.body_pages()
        xs0, xs1, ys0, ys1, two_col = [], [], [], [], 0
        for i in [i for i in pages if i > 0] or pages:
            pw = self.doc[i].rect.width
            lines = [
                l
                for b in self.pages_dict[i].get("blocks", [])
                if b.get("type") == 0
                for l in b.get("lines", [])
                if sum(len(s["text"].strip()) for s in l["spans"]) > 20
            ]
            if len(lines) < 10:
                continue
            xs0.append(min(l["bbox"][0] for l in lines))
            xs1.append(max(l["bbox"][2] for l in lines))
            ys0.append(min(l["bbox"][1] for l in lines))
            ys1.append(max(l["bbox"][3] for l in lines))
            left = sum(1 for l in lines if l["bbox"][2] < pw / 2 + 5)
            right = sum(1 for l in lines if l["bbox"][0] > pw / 2 - 5)
            if left > 5 and right > 5:
                two_col += 1
        self._tb = (
            None
            if not xs0
            else {
                "x0": statistics.median(xs0),
                "x1": statistics.median(xs1),
                "y0": statistics.median(ys0),
                "y1": statistics.median(ys1),
                "w": statistics.median(x1 - x0 for x0, x1 in zip(xs0, xs1, strict=True)),
                "h": statistics.median(y1 - y0 for y0, y1 in zip(ys0, ys1, strict=True)),
                "pages": len(xs0),
                "two_col": two_col,
            }
        )
        return self._tb

    def spans(self, page_idx: int):
        """Text spans of a page, with font and size."""
        for b in self.pages_dict[page_idx].get("blocks", []):
            for line in b.get("lines", []):
                for s in line.get("spans", []):
                    if s.get("text", "").strip():
                        yield s

    def _find_heading(self, rx: re.Pattern, after: int = 0):
        """First line (after p. 1) matching rx."""
        for i in range(max(after, 1) if self.n_pages > 1 else 0, self.n_pages):
            for b in self.pages_dict[i].get("blocks", []):
                for line in b.get("lines", []):
                    t = "".join(s.get("text", "") for s in line.get("spans", [])).strip()
                    if t and rx.match(t):
                        return i, line["bbox"][1]
        return None, None

    def title(self) -> str:
        """Title = lines in the largest font in the top half of p. 1."""
        if not self.n_pages:
            return ""
        page_h = self.doc[0].rect.height
        cands = [s for s in self.spans(0) if s["bbox"][1] < page_h * 0.45 and len(s["text"].strip()) > 1]
        if cands:
            mx = max(s["size"] for s in cands)
            parts = [s["text"].strip() for s in cands if abs(s["size"] - mx) < 0.6]
            t = re.sub(r"\s+", " ", " ".join(parts)).strip()
            if len(t) > 8:
                return t
        return (self.meta.get("title") or "").strip()

    def abstract(self, n: int = 1500) -> str:
        """Abstract text, from the first pages."""
        t = self.pages_text[0] if self.n_pages else ""
        if self.n_pages > 1:
            t += "\n" + self.pages_text[1]
        m = re.search(r"\bAbstract\b[\s.:—-]*", t, re.I)
        if not m:
            return re.sub(r"\s+", " ", t[:n]).strip()
        body = t[m.end() :]
        stop = re.search(r"\n\s*(?:1\.?|I\.)?\s*Introduction\b|\n\s*Keywords|\n\s*Index Terms", body, re.I)
        body = body[: stop.start()] if stop else body[:n]
        return re.sub(r"(\w)-\s+(\w)", r"\1\2", re.sub(r"\s+", " ", body)).strip()[:n]


def body_pages_of(d: Doc) -> float | None:
    """Pages before the References, with the fraction of the page where they start."""
    if d.refs_page is None:
        return None
    # full pages before References + fraction of the page where they start
    page_h = d.doc[d.refs_page].rect.height
    frac = 0.0 if d.refs_y is None else max(0.0, min(1.0, (d.refs_y - 54) / (page_h - 108)))
    return round(d.refs_page + frac, 2)

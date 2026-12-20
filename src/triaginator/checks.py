"""Desk-rejection checks.

Every check takes a parsed `Doc` (plus what it needs from the profile) and returns a result dict
`{"status": OK|CHECK|FLAG|MANUAL|N/A|ERROR, "evidence": str}`. The thresholds of the Overall quality
check are module globals, set from the configuration by `apply_thresholds`.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import importlib.resources
import json
import re
import statistics
from collections import Counter

import pymupdf as fitz  # PyMuPDF

from . import profile
from .document import (
    CAPTION_RE,
    EMAIL_RE,
    FIG_RE,
    NUM_RESULT_RE,
    TAB_RE,
    Doc,
    find_all,
    snippet,
)
from .profile import CATEGORIES, CONF, CRITERIA, KW, LAYOUT, allowed_prefixes

VERSION = "1.6"


try:
    PKG_VERSION = importlib.metadata.version("triaginator")
except importlib.metadata.PackageNotFoundError:
    PKG_VERSION = "dev"


MAX_ITEMS = 40  # evidence items per criterion (an Excel cell holds at most 32767 characters)
# Overall quality: thresholds (defaults: the effective values come from the configuration, [thresholds])
# Unresolved references can give FLAG; disproportionate figures at most CHECK.
BROKEN_REFS_FLAG = 3  # "??" or "[?]" references/citations: from 1 -> CHECK, from this number -> FLAG
FIG_MIN_SIDE = 36.0  # pt: smaller regions (images/vector drawings) are not figures
FIG_ASPECT_TOL = 0.15  # raster image distorted if its aspect ratio deviates by more than 15%
FIG_MARGIN_TOL = 14.0  # pt beyond the text block, into the left/right margin
FIG_PAGE_FRAC = 0.85  # figure filling more than 85% of the page's text block
FIG_TEXT_MIN = 4.5  # pt: smaller text in figures -> unreadable (\tiny = 5pt)
FIG_TEXT_MAX_RATIO = 1.6  # text in figures larger than 1.6x the body -> oversized
FIG_LOW_DPI = 75  # rasters at least 2 in wide below this resolution -> pixelated
STATUSES = ["OK", "CHECK", "FLAG", "MANUAL", "N/A", "ERROR"]


def res(status: str, evidence: str = "") -> dict:
    """Build a check result."""
    return {"status": status, "evidence": evidence.strip()}


def check_prefix(title: str, body_pages: float | None) -> dict:
    """Title prefix vs the categories of the profile."""
    if not title:
        return res("CHECK", "title not extracted: check manually")
    m = profile.VALID_PREFIX_RE.match(title)
    if m:
        exact = re.match(
            r"^(" + "|".join(re.escape(c["prefix"]) for c in CATEGORIES.values() if c["prefix"]) + "):",
            title.strip(),
        )
        if not exact:
            return res("CHECK", f"prefix '{m.group(0).strip()}' with non-standard capitalization/spacing")
        return res("OK", f"prefix '{exact.group(1)}:'")
    w = KW.prefix_wrong_prefixes.match(title)
    if w:
        return res("FLAG", f"invalid/wrong prefix: '{w.group(0).strip()}' (allowed: {allowed_prefixes()})")
    if body_pages is not None and body_pages <= profile.SHORT_NO_PREFIX:
        short = [
            f"'{c['prefix']}:'"
            for c in CATEGORIES.values()
            if c["prefix"] and c["count"] == "body" and c["pages"] < CATEGORIES[profile.DEFAULT_CAT]["pages"]
        ]
        return res("CHECK", f"no prefix but only {body_pages:g} body pages: missing {' / '.join(short)}?")
    return res("OK", f"no prefix → {profile.DEFAULT_CAT}")


def check_page_limit(d: Doc, cat: str, body: float | None) -> dict:
    """Page limit of the paper's category, on the body or on all pages."""
    rule = CATEGORIES[cat]
    limit = rule["pages"]
    if rule["count"] == "total":
        if d.n_pages > limit:
            return res(
                rule["over_limit"],
                f"{cat}: {d.n_pages} total pages > {limit} (references and appendices included)",
            )
        return res("OK", f"{cat}: {d.n_pages}/{limit} total pages")
    if body is None:
        return res(
            "CHECK",
            f"'References' heading not found; {d.n_pages} total pages ({cat} limit: {limit} excluding refs/appendices)",
        )
    used = int(body) + (1 if body % 1 > 0.02 else 0)  # pages taken by the body
    ev = f"{cat}: body on {used} pages (References on p. {d.refs_page + 1}), limit {limit}; total {d.n_pages}"
    if d.appx_page is not None:
        ev += f"; appendix from p. {d.appx_page + 1}"
    if used > limit:
        return res(rule["over_limit"], ev)
    return res("OK", ev)


def check_layout(d: Doc, body: float | None) -> dict:
    """Page size, body font, text block and number of columns against [layout]."""
    issues, info = [], []
    sizes = {(round(p.rect.width), round(p.rect.height)) for p in d.doc}
    pw, ph = LAYOUT.page
    if any(abs(w - pw) > 3 or abs(h - ph) > 3 for w, h in sizes):
        issues.append(f"page size {sorted(sizes)} pt ≠ {LAYOUT.page_name} {pw:g}×{ph:g} (A4 = 595×842)")
    bf = d.body_font()
    if bf:
        body_size, font = bf
        info.append(f"body font {body_size:g}pt ({font})")
        lo, hi = LAYOUT.font
        if body_size < lo or body_size > hi:
            issues.append(f"body font {body_size:g}pt (expected {lo:g}–{hi:g}pt)")
    tb = d.text_block()
    if tb:
        w, h = tb["w"], tb["h"]
        info.append(f"text block ~{w / 72:.2f}×{h / 72:.2f} in, left margin {tb['x0'] / 72:.2f} in")
        if w > LAYOUT.text_w + LAYOUT.tol:
            issues.append(f"text block {w / 72:.2f} in wide (> {LAYOUT.text_w / 72:g} in): reduced margins?")
        if h > LAYOUT.text_h + LAYOUT.tol:
            issues.append(f"text block {h / 72:.2f} in tall (> {LAYOUT.text_h / 72:g} in): reduced margins?")
        if LAYOUT.columns == 2 and tb["two_col"] < tb["pages"] * 0.6:
            issues.append(f"2 columns on only {tb['two_col']}/{tb['pages']} pages: single-column layout?")
    else:
        issues.append("text not extractable (scanned or image-only PDF?)")
    if issues:
        return res("FLAG" if len(issues) > 1 else "CHECK", "; ".join(issues + info))
    return res("OK", "; ".join(info))


def check_blind(d: Doc) -> dict:
    """Signs of de-anonymisation: emails/affiliations before the abstract, PDF metadata,
    first-person self-references, non-anonymous repositories, acknowledgments."""
    ev, strong = [], False
    p0 = d.pages_text[0] if d.n_pages else ""
    head = p0.split("Abstract")[0] if "Abstract" in p0 else p0[:1200]
    emails = EMAIL_RE.findall(head)
    if emails:
        ev.append("emails on p. 1: " + ", ".join(dict.fromkeys(emails)))
        strong = True
    if not KW.blind_anonymous_markers.search(head):
        af = KW.blind_affiliations.findall(head)
        if af:
            ev.append("possible affiliations in header: " + ", ".join(sorted(set(af))))
            strong = True
    au = (d.meta.get("author") or "").strip()
    if au and not KW.blind_anonymous_markers.search(au):
        ev.append(f"PDF Author metadata='{au}'")
    for s in find_all(KW.blind_self_references, d.body_text, MAX_ITEMS):
        ev.append("self-reference: " + s)
    repos = [
        m.group(0)
        for m in KW.blind_code_hosts.finditer(d.full)
        if not KW.blind_anonymous_repos.search(d.full[max(0, m.start() - 30) : m.end() + 5])
    ]
    if repos:
        ev.append("non-anonymous repos: " + ", ".join(sorted(set(repos))))
    m = KW.blind_acknowledgments_headings.search(d.full)
    if m:
        ack = d.full[m.end() : m.end() + 800]
        f = KW.blind_funding.search(ack)
        ev.append("Acknowledgments section present" + (f" (funding: '{f.group(0)}')" if f else ""))
    if not ev:
        return res("OK", "no evidence found")
    return res("FLAG" if strong else "CHECK", " | ".join(ev))


def check_scope(d: Doc, title: str, abstract: str) -> dict:
    """Density of the profile's topic terms in title, abstract and body."""
    words = max(1, len(d.body_text.split()))
    hits = len(KW.scope_topic_terms.findall(d.body_text))
    in_ta = KW.scope_topic_terms.findall(title + " " + abstract)
    dens = hits / words * 1000
    top = Counter(h.lower() for h in KW.scope_topic_terms.findall(d.body_text)).most_common(5)
    ev = (
        f"{hits} {CONF.topic} terms ({dens:.1f}/1000 words); title+abstract: {len(in_ta)}; top: "
        + ", ".join(f"{k}×{v}" for k, v in top)
    )
    if not in_ta and dens < 2:
        return res("FLAG", ev)
    if not in_ta or dens < 4:
        return res("CHECK", ev)
    return res("OK", ev)


def check_residue(d: Doc) -> dict:
    """Generative-AI leftovers, instructions aimed at LLM reviewers, hidden text."""
    ev, strong = [], False
    for m in KW.residue_injection.finditer(d.full):
        ev.append("PROMPT INJECTION: " + snippet(d.full, m))
        strong = True
        if len(ev) >= MAX_ITEMS:
            break
    for m in KW.residue_strong.finditer(d.full):
        ev.append("residue: " + snippet(d.full, m))
        strong = True
        if len(ev) >= 2 * MAX_ITEMS:
            break
    weak = len(KW.residue_weak.findall(d.full))
    # invisible text: white, microscopic or off-page
    hidden = []
    for i in range(d.n_pages):
        rect = d.doc[i].rect
        for s in d.spans(i):
            txt = s["text"].strip()
            if len(txt) < 4:
                continue
            white = s.get("color", 0) == 0xFFFFFF
            tiny = s["size"] < 2.5
            x0, y0, x1, y1 = s["bbox"]
            outside = x1 < 0 or y1 < 0 or x0 > rect.width or y0 > rect.height
            if white or tiny or outside:
                why = "white" if white else "font <2.5pt" if tiny else "off-page"
                hidden.append(f"p.{i + 1} ({why}): '{txt[:80]}'")
    if hidden:
        # white text can be legitimate (figures): report it, but FLAG only if it contains instructions
        joined = " ".join(hidden)
        if KW.residue_injection.search(joined) or KW.residue_hidden_suspicious.search(joined):
            strong = True
        more = f" | … +{len(hidden) - MAX_ITEMS} more" if len(hidden) > MAX_ITEMS else ""
        ev.append(f"hidden text ({len(hidden)} spans): " + " | ".join(hidden[:MAX_ITEMS]) + more)
    if weak >= 4:
        found = Counter(m.group(0).lower() for m in KW.residue_weak.finditer(d.full))
        ev.append(
            f"{weak} typical LLM expressions: " + ", ".join(f"'{k}'×{v}" for k, v in found.most_common())
        )
    if not ev:
        return res("OK", "no residue found")
    return res("FLAG" if strong else "CHECK", " | ".join(ev))


def check_contrib(d: Doc, cat: str) -> dict:
    """Blatant lack of a technical contribution (no evaluation, few figures, numbers, words)."""
    heads = sorted({m.group(1).title() for m in KW.contrib_eval_headings.finditer(d.body_text)})
    figs = len(set(FIG_RE.findall(d.full)))
    tabs = len(set(TAB_RE.findall(d.full)))
    nums = len(NUM_RESULT_RE.findall(d.body_text))
    words = len(d.body_text.split())
    ev = (
        f"sections: {', '.join(heads) or 'no evaluation/results'}; figures {figs}, tables {tabs}, "
        f"numeric values {nums}, body words {words}"
    )
    kind = CATEGORIES[cat]["contrib"]
    if kind == "none":
        return res("N/A", ev)
    weak = sum([not heads, figs + tabs < 2, nums < 5, words < (1500 if kind == "short" else 3500)])
    if kind == "full" and weak >= 3:
        return res("FLAG", "SUSPICIOUS (clear-cut case) — " + ev)
    if weak >= 2:
        return res("CHECK", ev)
    return res("OK", ev)


def check_section(d: Doc, sec: dict) -> dict:
    """Required section (from the TOML): present, and in the body if where = "body"."""
    m = sec["re"].search(d.full)
    if not m:
        return res(sec["missing"], f"section not found (accepted titles: {' | '.join(sec['headings'])})")
    title = re.sub(r"\s+", " ", m.group(1)).strip()
    in_body = m.start() < len(d.body_text)
    if sec["where"] == "body" and not in_body:
        return res("CHECK", f"section '{title}' found after the References: it must be in the body")
    return res(
        "OK", f"section '{title}' " + ("in the body" if in_body else "after the References (appendix)")
    )


def _merge_rects(rects: list, tol: float = 4.0) -> list:
    """Merge rectangles that touch (within tol points) until nothing changes."""
    rects = [fitz.Rect(r) for r in rects]
    changed = True
    while changed:
        changed, out = False, []
        for r in rects:
            grown = fitz.Rect(r.x0 - tol, r.y0 - tol, r.x1 + tol, r.y1 + tol)
            for o in out:
                if o.intersects(grown):
                    o.include_rect(r)
                    changed = True
                    break
            else:
                out.append(fitz.Rect(r))
        rects = out
    return rects


def visible_drawings(page) -> list:
    """Boxes of the paths that are really visible: cut to the clip paths (path bboxes ignore them),
    without transparent fills or white fills without a stroke."""
    out, clips = [], []  # clips: [(level, scissor)]
    for dr in page.get_drawings(extended=True):
        lvl = dr.get("level", 0)
        while clips and clips[-1][0] >= lvl:
            clips.pop()
        t = dr.get("type")
        if t == "clip":
            sc = fitz.Rect(dr["scissor"])
            if clips:
                sc &= clips[-1][1]
            clips.append((lvl, sc))
            continue
        if t not in ("f", "s", "fs"):
            continue
        fill = (
            "f" in t and (dr.get("fill_opacity") or 0) > 0 and dr.get("fill") not in (None, (1.0, 1.0, 1.0))
        )
        stroke = "s" in t and (dr.get("stroke_opacity") or 0) > 0 and dr.get("color") is not None
        if not (fill or stroke):
            continue
        r = fitz.Rect(dr["rect"])
        m = max(0.5, (dr.get("width") or 0) / 2)  # lines have zero-thickness bboxes
        r = fitz.Rect(r.x0 - m, r.y0 - m, r.x1 + m, r.y1 + m)
        if clips:
            r &= clips[-1][1]
        if r.is_empty or r.width * r.height > 0.9 * page.rect.width * page.rect.height:
            continue  # clipped away, or page background
        out.append(r)
    return out


_INK = bytes(1 if v < 215 else 0 for v in range(256))  # "non-white" pixel (ignores antialiasing)


def ink_fraction(page, rect, mask: list = (), dpi: int = 30) -> float:
    """Fraction of non-white pixels in rect, after whitening the rectangles in mask (the text)."""
    pix = page.get_pixmap(clip=rect, dpi=dpi, colorspace=fitz.csGRAY, alpha=False)
    mat = fitz.Matrix(dpi / 72, dpi / 72)
    for m in mask:
        m = fitz.Rect(m) + (-1.5, -1.5, 1.5, 1.5)  # antialiased glyphs spill over a little
        if m.intersects(rect):
            ir = (m * mat).irect & pix.irect
            if not ir.is_empty:
                pix.set_rect(ir, (255,))
    w, h, st = pix.width, pix.height, pix.stride
    if not w or not h:
        return 0.0
    data = pix.samples.translate(_INK)
    return sum(data[y * st : y * st + w].count(1) for y in range(h)) / (w * h)


def figure_regions(d: Doc, i: int) -> tuple[list, list, list]:
    """Figure regions of page i: raster images + groups of visible vector drawings, merged.
    Returns (regions, raster image info, graphic elements)."""
    page = d.doc[i]
    prect = page.rect
    imgs = []
    text_boxes = None
    for info in page.get_image_info():
        r = fitz.Rect(info["bbox"]) & prect
        if r.width >= FIG_MIN_SIDE and r.height >= FIG_MIN_SIDE:
            if text_boxes is None:
                text_boxes = [s["bbox"] for s in d.spans(i)]
            if ink_fraction(page, r, text_boxes) < 0.01:
                continue  # invisible image (transparent/white or covered)
            imgs.append({**info, "rect": r})
    elems = [r & prect for r in visible_drawings(page)] + [im["rect"] for im in imgs]
    elems = [r for r in elems if not r.is_empty]
    regs = [
        r
        for r in _merge_rects(elems, tol=3)
        if r.width >= FIG_MIN_SIDE and r.height >= FIG_MIN_SIDE and r.width < 0.9 * prect.width
    ]  # full-page elements: banners/decorations
    for im in imgs:
        # raster inside a vector plot (heatmap/imshow with axes): its aspect ratio is free
        g = im["rect"]
        im["in_plot"] = any(
            c.intersects(g) and (c.width > g.width + 10 or c.height > g.height + 10) for c in regs
        )
    return regs, imgs, elems


def check_quality(d: Doc) -> dict:
    """Overall quality: unresolved citations/references (??, [?]) and disproportionate figures."""
    ev = []
    # 1) unresolved references
    broken, snips = 0, []
    for i, t in enumerate(d.pages_text):
        last_end = -1000
        for m in KW.quality_broken_refs.finditer(t):
            broken += 1
            if m.start() - last_end > 60:  # one snippet for nearby matches
                snips.append(f"p.{i + 1}: {snippet(t, m, 50)}")
            last_end = m.end()
    if broken:
        more = f" | … +{len(snips) - MAX_ITEMS} more" if len(snips) > MAX_ITEMS else ""
        ev.append(
            f"{broken} unresolved citations/references (?? or [?]): " + " | ".join(snips[:MAX_ITEMS]) + more
        )
    # 2) figures
    tb = d.text_block()
    bf = d.body_font()
    body_size = bf[0] if bf else 10.0
    fig_issues, n_regs = [], 0
    for i in range(d.n_pages):
        regs, imgs, elems = figure_regions(d, i)
        n_regs += len(regs)
        prect = d.doc[i].rect
        for im in imgs:
            r, (a, b, c, dd, _, _) = im["rect"], im["transform"]
            if (
                abs(b) > 1e-3
                or abs(c) > 1e-3
                or not im["width"]
                or not im["height"]
                or r.width >= 0.9 * prect.width
            ):
                continue  # rotated/skewed or full-page: not comparable
            shown = abs(a) / abs(dd)  # aspect ratio as shown (before clipping)
            native = im["width"] / im["height"]  # aspect ratio in pixels
            dist = shown / native
            if abs(dist - 1) > FIG_ASPECT_TOL and not im["in_plot"] and min(im["width"], im["height"]) >= 64:
                how = "stretched horizontally" if dist > 1 else "stretched vertically"
                fig_issues.append(
                    f"p.{i + 1}: raster image {im['width']}×{im['height']} px {how} "
                    f"(aspect ratio ×{dist:.2f})"
                )
            dpi = im["width"] / (abs(a) / 72) if a else 0
            if r.width >= 144 and 0 < dpi < FIG_LOW_DPI:
                fig_issues.append(
                    f"p.{i + 1}: low-resolution raster image (~{dpi:.0f} dpi, {r.width / 72:.1f} in wide)"
                )
        spans = list(d.spans(i))
        body_lines = [
            ln["bbox"]
            for b in d.pages_dict[i].get("blocks", [])
            if b.get("type") == 0
            for ln in b.get("lines", [])
            if sum(len(x["text"].strip()) for x in ln["spans"]) > 30
            and abs(statistics.median(x["size"] for x in ln["spans"]) - body_size) < 0.6
        ]
        for r in regs:
            where = f"p.{i + 1}: figure at y={r.y0 / 72:.1f} in ({r.width / 72:.1f}×{r.height / 72:.1f} in)"
            if tb:
                # horizontal only: vertically the estimated text block is unreliable (floats at the top)
                out_l, out_r = tb["x0"] - r.x0, r.x1 - tb["x1"]
                if max(out_l, out_r) > FIG_MARGIN_TOL:
                    side = "left" if out_l > out_r else "right"
                    fig_issues.append(
                        f"{where} extends {max(out_l, out_r) / 72:.2f} in into the {side} margin"
                    )
                frac = r.width * r.height / max(1.0, tb["w"] * tb["h"])
                if frac > FIG_PAGE_FRAC:
                    fig_issues.append(f"{where} fills {frac:.0%} of the text block")
            # graphics over the body text (e.g. a column figure wider than the column): lines that the
            # region covers only partly (lines fully inside are the figure's own text: boxes, tables) and
            # that really touch a graphic element
            grown = fitz.Rect(r.x0 - 3, r.y0 - 3, r.x1 + 3, r.y1 + 3)
            mine = [e for e in elems if r.contains(e)]
            hit = []
            for ln in body_lines:
                L = fitz.Rect(ln)
                if not L.intersects(r) or grown.contains(L):
                    continue
                core = fitz.Rect(L.x0, L.y0 + 2, L.x1, L.y1 - 2)
                if any(e.intersects(core) for e in mine):
                    hit.append(ln)
            if len(hit) >= 2:
                fig_issues.append(f"{where} overlaps {len(hit)} lines of body text")
            # text inside the figure (captions excluded)
            inner = fitz.Rect(r.x0 - 1, r.y0 - 1, r.x1 + 1, r.y1 + 1)
            sizes = [
                s["size"]
                for s in spans
                if fitz.Rect(s["bbox"]).width > 0
                and inner.contains(fitz.Rect(s["bbox"]))
                and len(s["text"].strip()) <= 30  # labels, not body text lines
                and not CAPTION_RE.match(s["text"])
                and s.get("color", 0) != 0xFFFFFF
                and s["size"] >= 2.5
            ]
            if len(sizes) >= 3:
                # half of the labels out of scale is enough (the region may include nearby text)
                tiny = [x for x in sizes if x < FIG_TEXT_MIN]
                big = [x for x in sizes if x > body_size * FIG_TEXT_MAX_RATIO]
                if len(tiny) * 2 >= len(sizes):
                    fig_issues.append(
                        f"{where}: text {statistics.median(tiny):.1f}pt (unreadable; body {body_size:g}pt)"
                    )
                elif len(big) * 2 >= len(sizes):
                    fig_issues.append(
                        f"{where}: text {statistics.median(big):.1f}pt (oversized; body {body_size:g}pt)"
                    )
    fig_issues = list(dict.fromkeys(fig_issues))  # identical subfigures -> one line
    if fig_issues:
        more = f" | … +{len(fig_issues) - MAX_ITEMS} more" if len(fig_issues) > MAX_ITEMS else ""
        ev.append(f"{len(fig_issues)} disproportionate figures: " + " | ".join(fig_issues[:MAX_ITEMS]) + more)
    summary = f"{n_regs} figure regions analysed"
    if not ev:
        return res("OK", f"no unresolved references; {summary}, none disproportionate")
    status = "FLAG" if broken >= BROKEN_REFS_FLAG else "CHECK"
    return res(status, " | ".join(ev) + f" ({summary})")


def apply_thresholds(args) -> None:
    """Thresholds of the Overall quality check, from the configuration."""
    global BROKEN_REFS_FLAG, FIG_ASPECT_TOL, FIG_MARGIN_TOL, FIG_PAGE_FRAC, FIG_TEXT_MIN, FIG_TEXT_MAX_RATIO
    global FIG_LOW_DPI
    BROKEN_REFS_FLAG = max(1, int(args.broken_refs_flag))
    FIG_ASPECT_TOL, FIG_MARGIN_TOL = float(args.fig_aspect_tol), float(args.fig_margin_tol)
    FIG_PAGE_FRAC, FIG_TEXT_MIN = float(args.fig_page_frac), float(args.fig_text_min)
    FIG_TEXT_MAX_RATIO, FIG_LOW_DPI = float(args.fig_text_max_ratio), int(args.fig_low_dpi)


def fingerprint() -> str:
    """Keyword lists + thresholds: when they change, the cached analyses are stale."""
    th = [
        BROKEN_REFS_FLAG,
        FIG_ASPECT_TOL,
        FIG_MARGIN_TOL,
        FIG_PAGE_FRAC,
        FIG_TEXT_MIN,
        FIG_TEXT_MAX_RATIO,
        FIG_LOW_DPI,
    ]
    return hashlib.sha1((profile.KW_SHA1 + json.dumps(th)).encode()).hexdigest()


def overall(row: dict) -> str:
    """Worst outcome over the criteria of a row."""
    sts = [row["results"].get(k, {}).get("status") for k, _ in CRITERIA]
    if "FLAG" in sts:
        return "FLAG"
    if "ERROR" in sts or "CHECK" in sts:
        return "CHECK"
    return "OK"

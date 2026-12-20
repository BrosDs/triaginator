"""Per-paper analysis (with its cache) and discovery of the PDFs to analyse."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from .checks import (
    VERSION,
    apply_thresholds,
    check_blind,
    check_contrib,
    check_layout,
    check_page_limit,
    check_prefix,
    check_quality,
    check_residue,
    check_scope,
    check_section,
    fingerprint,
    res,
)
from .document import Doc, body_pages_of, paper_id, sha1
from .hallucinator import parse_hallucinator, refs_result, run_hallucinator
from .profile import CATEGORIES, CRITERIA, REQUIRED, category_of, load_profile


def analyse(pdf: Path, outdir: Path, args, log=print) -> dict:
    """Analyse one paper, or reuse its cached result. Returns the row for the report."""
    pid = paper_id(pdf)
    digest = sha1(pdf)
    cache = outdir / "cache" / f"{pdf.stem}.json"
    hjson = outdir / "hallucinator" / f"{pdf.stem}.json"
    if cache.exists() and not args.force:
        old = json.loads(cache.read_text(encoding="utf-8"))
        need_h = args.hallucinator_enabled and (
            old.get("results", {}).get("refs", {}).get("status") in ("ERROR", "N/A")
            or (args.retry_inconclusive and old.get("ref_stats", {}).get("inconclusive", 0) > 0)
        )
        if (
            old.get("sha1") == digest
            and old.get("version") == VERSION
            and old.get("fingerprint") == fingerprint()
            and not need_h
        ):
            return old

    row: dict = {
        "id": pid,
        "file": pdf.name,
        "sha1": digest,
        "version": VERSION,
        "fingerprint": fingerprint(),
        "results": {},
        "refs": [],
    }
    R = row["results"]
    try:
        d = Doc(pdf)
    except Exception as e:  # noqa: BLE001
        for k, _ in CRITERIA:
            R[k] = res("ERROR", f"unreadable PDF: {e}")
        return row
    title = d.title()
    cat = category_of(title)
    body = body_pages_of(d)
    abstract = d.abstract()
    row.update(
        title=title,
        category=cat,
        pages=d.n_pages,
        body_pages=body,
        abstract=abstract,
        words=len(d.body_text.split()),
    )
    checks = {
        "page_limit": lambda: check_page_limit(d, cat, body),
        "layout": lambda: check_layout(d, body),
        "prefix": lambda: check_prefix(title, body),
        "blind": lambda: (
            check_blind(d) if CATEGORIES[cat]["blind"] else res("N/A", f"anonymity not required for {cat}")
        ),
        "originality": lambda: res("MANUAL", "to be checked manually (HotCRP, DBLP, arXiv, Google Scholar)"),
        "scope": lambda: check_scope(d, title, abstract),
        "residue": lambda: check_residue(d),
        "contrib": lambda: check_contrib(d, cat),
        "quality": lambda: check_quality(d),
    }
    for sec in REQUIRED:
        checks[sec["key"]] = lambda sec=sec: check_section(d, sec)
    for k, fn in checks.items():
        try:
            R[k] = fn()
        except Exception as e:  # noqa: BLE001
            R[k] = res("ERROR", f"{type(e).__name__}: {e}")

    if not args.hallucinator_enabled:
        R["refs"] = res("N/A", "hallucinator disabled (--no-hallucinator)")
    else:
        stale = (
            args.retry_inconclusive
            and hjson.exists()
            and json.loads(hjson.read_text(encoding="utf-8") or "[{}]")[0]
            .get("stats", {})
            .get("inconclusive", 0)
            > 0
        )
        if args.force or stale or not hjson.exists():
            hjson.parent.mkdir(parents=True, exist_ok=True)
            log(f"  [{pid}] hallucinator…")
            ok, err = run_hallucinator(pdf, hjson, outdir / "hallucinator" / f"{pdf.stem}.log", args)
            if not ok:
                R["refs"] = res("ERROR", err)
        if hjson.exists():
            try:
                st, flagged = parse_hallucinator(hjson)
                R["refs"] = refs_result(st, flagged)
                row["refs"] = flagged
                row["ref_stats"] = st
            except Exception as e:  # noqa: BLE001
                R["refs"] = res("ERROR", f"unreadable hallucinator JSON: {e}")

    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(row, ensure_ascii=False, indent=1), encoding="utf-8")
    return row


def collect_pdfs(src: Path, outdir: Path) -> tuple[list[Path], Path]:
    """PDFs of a folder (subfolders included) or of the HotCRP zip, extracted into outdir."""
    if src.is_file() and src.suffix.lower() == ".zip":
        dest = outdir / "pdf"
        dest.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(src) as z:
            for info in z.infolist():
                name = Path(info.filename).name
                if name.lower().endswith(".pdf") and not name.startswith("."):
                    target = dest / name
                    if not target.exists() or target.stat().st_size != info.file_size:
                        target.write_bytes(z.read(info))
        src = dest
    if src.is_file():
        return [src], src.parent
    pdfs = sorted(p for p in src.rglob("*.pdf") if outdir not in p.parents and not p.name.startswith("."))
    return pdfs, src


def find_papers(args) -> tuple[list[Path], Path, Path]:
    """Load the keywords and return (PDFs to analyse, PDF folder, results folder)."""
    load_profile(args.profile)  # re-read at every --watch round
    apply_thresholds(args)
    src = args.source.expanduser().resolve()
    outdir = (args.output or (src.parent if src.is_file() else src) / "round0_results").expanduser().resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    pdfs, pdf_dir = collect_pdfs(src, outdir)
    if args.only:
        wanted = set(args.only.split(","))
        pdfs = [p for p in pdfs if paper_id(p) in wanted]
    return pdfs, pdf_dir, outdir

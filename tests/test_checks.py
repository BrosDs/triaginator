"""Checks on synthetic PDFs."""

from __future__ import annotations

from triaginator import checks, document, profile
from triaginator.processing import analyse


def test_broken_references_patterns():
    profile.load_profile("example")
    rx = profile.KW.quality_broken_refs
    assert rx.search("as shown in Figure ?? the")
    assert rx.search("prior work [?] and [3, ?]")
    assert rx.search("Smith et al. (?) show")
    assert not rx.search("what??? no")  # three marks: residue, not a reference
    assert not rx.search("see [3, 4] and Figure 2")


def test_page_limit(args_for, make_pdf):
    args_for("pdfs")
    ok = document.Doc(make_pdf("ok.pdf", body_pages=3))
    assert checks.check_page_limit(ok, "Regular", document.body_pages_of(ok))["status"] == "OK"

    short = document.Doc(make_pdf("short.pdf", title="Short: Too Long", body_pages=8))
    result = checks.check_page_limit(short, "Short", document.body_pages_of(short))
    assert result["status"] == "FLAG"
    assert "limit 6" in result["evidence"]


def test_poster_counts_all_pages(args_for, make_pdf):
    args_for("pdfs")
    d = document.Doc(make_pdf("poster.pdf", title="Poster: Big", body_pages=2))
    assert checks.check_page_limit(d, "Poster", document.body_pages_of(d))["status"] == "FLAG"


def test_a4_page_is_reported(args_for, make_pdf):
    args_for("pdfs")
    d = document.Doc(make_pdf("a4.pdf", size=(595, 842)))
    result = checks.check_layout(d, document.body_pages_of(d))
    assert result["status"] in ("CHECK", "FLAG")
    assert "page size" in result["evidence"]


def test_prefix(args_for):
    args_for("pdfs")
    assert checks.check_prefix("Short: A Note", 5)["status"] == "OK"
    assert checks.check_prefix("Position Paper: Opinions", 10)["status"] == "FLAG"
    assert checks.check_prefix("A Regular Title", 4)["status"] == "CHECK"  # short, without "Short:"


def test_unresolved_reference_in_a_paper(args_for, make_pdf, tmp_path):
    args = args_for("pdfs", "--no-hallucinator")
    row = analyse(
        make_pdf(extra=" as discussed in Section ?? and in [?]. "), tmp_path / "out", args, log=print
    )
    quality = row["results"]["quality"]
    assert quality["status"] == "CHECK"
    assert "2 unresolved" in quality["evidence"]
    assert row["results"]["refs"]["status"] == "N/A"


def test_thresholds_change_fingerprint(args_for):
    args = args_for("pdfs")
    before = checks.fingerprint()
    args.broken_refs_flag = 1
    checks.apply_thresholds(args)
    assert checks.fingerprint() != before


def test_cache_is_reused(args_for, make_pdf, tmp_path):
    args = args_for("pdfs", "--no-hallucinator")
    pdf, out = make_pdf(), tmp_path / "out"
    first = analyse(pdf, out, args, log=print)
    cached = out / "cache" / f"{pdf.stem}.json"
    stamp = cached.stat().st_mtime_ns
    second = analyse(pdf, out, args, log=print)
    assert second["results"] == first["results"]
    assert cached.stat().st_mtime_ns == stamp  # not analysed again

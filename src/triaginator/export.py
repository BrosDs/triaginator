"""Report: the xlsx to share among the chairs, plus the CSVs."""

from __future__ import annotations

import csv
import shutil
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from . import profile
from .checks import PKG_VERSION, VERSION, overall
from .persistence import load_decisions
from .profile import CATEGORIES, CONF, CRITERIA, LAYOUT, REQUIRED, allowed_prefixes

FILLS = {
    "OK": PatternFill("solid", fgColor="C6EFCE"),
    "CHECK": PatternFill("solid", fgColor="FFEB9C"),
    "FLAG": PatternFill("solid", fgColor="FFC7CE"),
    "ERROR": PatternFill("solid", fgColor="D9D9D9"),
    "MANUAL": PatternFill("solid", fgColor="DDEBF7"),
    "N/A": PatternFill("solid", fgColor="F2F2F2"),
}


HEAD_FONT = Font(bold=True, color="FFFFFF")
HEAD_FILL = PatternFill("solid", fgColor="1F4E78")
DECISIONS = '"Pass,Desk reject,Discuss"'
REF_VERDICTS = '"Real,Hallucinated,Parsing error,Doubtful"'


def _header(ws, cols, widths):
    ws.append(cols)
    for i, w in enumerate(widths, 1):
        c = ws.cell(1, i)
        c.font, c.fill = HEAD_FONT, HEAD_FILL
        c.alignment = Alignment(wrap_text=True, vertical="center")
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}1"


def _status_colors(ws, rng):
    for st, fill in FILLS.items():
        ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=[f'"{st}"'], fill=fill))


def _sortkey(r):
    return (int(r["id"]) if str(r["id"]).isdigit() else 10**9, r["file"])


def write_xlsx(
    rows: list[dict],
    path: Path,
    pdf_dir: Path,
    decisions: dict | None = None,
    chair: int = 1,
    chairs: int = 2,
):
    """Write the xlsx report: Summary, Details, References and Legend sheets.

    `decisions` are those taken in the TUI by chair number `chair` (out of `chairs`)."""
    decisions = decisions or {}
    wb = Workbook()
    # --- Summary ---
    ws = wb.active
    ws.title = "Summary"
    crit_cols = [name for _, name in CRITERIA]
    cols = (
        ["ID", "Title", "Category", "Total pages", "Body pages", "Auto (outcome)"]
        + crit_cols
        + ["Abstract (10' read)"]
        + [f"Chair {i} decision" for i in range(1, chairs + 1)]
        + ["Final decision", "Rationale / notes", "File"]
    )
    _header(ws, cols, [6, 45, 10, 8, 9, 11] + [12] * len(crit_cols) + [80] + [16] * (chairs + 1) + [40, 30])
    for r in sorted(rows, key=_sortkey):
        R = r["results"]
        dec = decisions.get(str(r["id"]), {})
        votes = [dec.get("decision", "") if i == chair else "" for i in range(1, chairs + 1)]
        ws.append(
            [
                int(r["id"]) if str(r["id"]).isdigit() else r["id"],
                r.get("title", ""),
                r.get("category", ""),
                r.get("pages"),
                r.get("body_pages"),
                overall(r),
            ]
            + [R.get(k, {}).get("status", "") for k, _ in CRITERIA]
            + [r.get("abstract", "")]
            + votes
            + ["", dec.get("notes", ""), r["file"]]
        )
    n = ws.max_row
    first_c, last_c = get_column_letter(6), get_column_letter(6 + len(CRITERIA))
    _status_colors(ws, f"{first_c}2:{last_c}{max(2, n)}")
    dec_col0 = 7 + len(CRITERIA) + 1
    dv = DataValidation(type="list", formula1=DECISIONS, allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"{get_column_letter(dec_col0)}2:{get_column_letter(dec_col0 + chairs)}{max(2, n) + 200}")
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(
                vertical="top", wrap_text=c.column in (2, dec_col0 - 1, dec_col0 + chairs + 1)
            )
        ws.row_dimensions[row[0].row].height = 60

    # --- Details (one row per paper x criterion) ---
    wd = wb.create_sheet("Details")
    _header(
        wd,
        ["ID", "Title", "Criterion", "Auto outcome", "Evidence", "Manual outcome", "Notes"],
        [6, 35, 22, 11, 110, 16, 40],
    )
    for r in sorted(rows, key=_sortkey):
        crit_dec = decisions.get(str(r["id"]), {}).get("criteria", {})
        for k, name in CRITERIA:
            x = r["results"].get(k, {})
            m = crit_dec.get(k, {})
            wd.append(
                [
                    int(r["id"]) if str(r["id"]).isdigit() else r["id"],
                    r.get("title", ""),
                    name,
                    x.get("status", ""),
                    x.get("evidence", ""),
                    m.get("manual", ""),
                    m.get("notes", ""),
                ]
            )
    _status_colors(wd, f"D2:D{max(2, wd.max_row)}")
    _status_colors(wd, f"F2:F{max(2, wd.max_row)}")
    dv2 = DataValidation(type="list", formula1='"OK,Violation,Doubtful"', allow_blank=True)
    wd.add_data_validation(dv2)
    dv2.add(f"F2:F{wd.max_row + 500}")
    for row in wd.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(vertical="top", wrap_text=c.column in (2, 5, 7))

    # --- References (to be validated manually) ---
    wr = wb.create_sheet("References")
    _header(
        wr,
        [
            "ID",
            "Paper title",
            "#Ref",
            "Hallucinator status",
            "Reference title",
            "Raw citation",
            "Cited authors",
            "Found authors",
            "Found URL",
            "Failed DBs",
            "Manual validation",
            "Notes",
        ],
        [6, 30, 6, 16, 45, 80, 30, 30, 30, 20, 18, 35],
    )
    for r in sorted(rows, key=_sortkey):
        ref_dec = decisions.get(str(r["id"]), {}).get("refs", {})
        for f in r.get("refs", []):
            wr.append(
                [
                    int(r["id"]) if str(r["id"]).isdigit() else r["id"],
                    r.get("title", ""),
                    f["n"],
                    f["status"],
                    f["title"],
                    f["raw"],
                    f["ref_authors"],
                    f["found_authors"],
                    f["url"],
                    f["failed_dbs"],
                    ref_dec.get(str(f["n"]), ""),
                    "",
                ]
            )
    dv3 = DataValidation(type="list", formula1=REF_VERDICTS, allow_blank=True)
    wr.add_data_validation(dv3)
    dv3.add(f"K2:K{wr.max_row + 1000}")
    for row in wr.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(vertical="top", wrap_text=c.column in (2, 5, 6))

    # --- Legend ---
    wl = wb.create_sheet("Legend")
    for line in [
        [
            f"{CONF.name} — Round 0 (triaginator)",
            f"generated {datetime.now():%Y-%m-%d %H:%M} by triaginator {PKG_VERSION} (checks v{VERSION}), "
            f"profile {profile.PROFILE_NAME}",
        ],
        ["PDF folder", str(pdf_dir)],
        ["Papers analysed", len(rows)],
        [],
        ["Outcome", "Meaning"],
        ["OK", "no evidence found by the automatic check"],
        ["CHECK", "weak evidence or inconclusive check: look manually"],
        ["FLAG", "likely violation: verify and decide"],
        ["MANUAL", "criterion cannot be automated"],
        ["N/A", "not applicable to the category (or check disabled)"],
        ["ERROR", "the check failed (see Details)"],
        [],
        ["Criteria", CONF.criteria],
        [
            "CFP limits",
            "; ".join(
                f"{n} {c['pages']} pages "
                + ("excluding refs/appendices" if c["count"] == "body" else "total")
                + (" (over → CHECK)" if c["over_limit"] == "CHECK" else "")
                for n, c in CATEGORIES.items()
            ),
        ],
        ["CFP layout", LAYOUT.description],
        [
            "Required sections",
            "; ".join(
                f"{r['name']}: {'in the body' if r['where'] == 'body' else 'anywhere'}, "
                f"missing → {r['missing']}"
                for r in REQUIRED
            )
            + " (titles in the profile)",
        ],
        ["Prefixes", f"{allowed_prefixes()} ({profile.DEFAULT_CAT} without prefix)"],
        [
            "Overall quality",
            "unresolved citations/cross-references rendered as ?? or [?]; disproportionate figures "
            "(stretched or low-resolution raster images, figures in the margins or filling the page, "
            "text inside figures unreadably small or oversized compared with the body)",
        ],
        [
            "References",
            "hallucinator: not_found / author_mismatch / retracted / inconclusive must be validated manually "
            "in the References sheet (inconclusive = some DB, often DBLP, did not respond)",
        ],
        ["Note", "The checks are heuristic: no desk reject based solely on the automatic outcome."],
    ]:
        wl.append(line)
    wl.column_dimensions["A"].width = 18
    wl.column_dimensions["B"].width = 110
    for st, fill in FILLS.items():
        for row in wl.iter_rows():
            if row[0].value == st:
                row[0].fill = fill
    wl["A1"].font = Font(bold=True, size=13)
    wb.save(path)


def write_csv(rows: list[dict], path: Path):
    """Summary as CSV (;-separated, UTF-8 with BOM for Excel), with the full evidence."""
    with path.open("w", newline="", encoding="utf-8-sig") as fh:  # BOM: so that Excel reads UTF-8 correctly
        w = csv.writer(fh, delimiter=";")
        w.writerow(
            ["ID", "Title", "Category", "Total pages", "Body pages", "Auto (outcome)"]
            + [x for _, n in CRITERIA for x in (n, f"{n} — evidence")]
            + ["Abstract", "File"]
        )
        for r in sorted(rows, key=_sortkey):
            R = r["results"]
            w.writerow(
                [
                    r["id"],
                    r.get("title", ""),
                    r.get("category", ""),
                    r.get("pages"),
                    r.get("body_pages"),
                    overall(r),
                ]
                + [
                    x
                    for k, _ in CRITERIA
                    for x in (R.get(k, {}).get("status", ""), R.get(k, {}).get("evidence", ""))
                ]
                + [r.get("abstract", ""), r["file"]]
            )


def write_refs_csv(rows: list[dict], path: Path):
    """References flagged by hallucinator (like the References sheet of the xlsx)."""
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(
            [
                "ID",
                "Paper title",
                "#Ref",
                "Hallucinator status",
                "Reference title",
                "Raw citation",
                "Cited authors",
                "Found authors",
                "Found URL",
                "Source",
                "Failed DBs",
                "FP reason",
            ]
        )
        for r in sorted(rows, key=_sortkey):
            for f in r.get("refs", []):
                w.writerow(
                    [
                        r["id"],
                        r.get("title", ""),
                        f["n"],
                        f["status"],
                        f["title"],
                        f["raw"],
                        f["ref_authors"],
                        f["found_authors"],
                        f["url"],
                        f["source"],
                        f["failed_dbs"],
                        f["fp_reason"],
                    ]
                )


def write_outputs(rows: list[dict], outdir: Path, pdf_dir: Path, chair: int = 1, chairs: int = 2) -> Path:
    """Write xlsx + CSVs (with the manual decisions, if any) and refresh round0_latest.xlsx."""
    decisions = load_decisions(outdir)
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    xlsx = outdir / f"round0_{stamp}.xlsx"
    write_xlsx(rows, xlsx, pdf_dir, decisions, chair, chairs)
    write_csv(rows, outdir / f"round0_{stamp}.csv")
    write_refs_csv(rows, outdir / f"round0_{stamp}_references.csv")
    shutil.copyfile(xlsx, outdir / "round0_latest.xlsx")
    return xlsx

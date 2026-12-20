"""hallucinator-cli integration: run it on a paper and turn its JSON into a result.

The reference check is not reimplemented here: triaginator calls the hallucinator binary.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from .checks import res

DEFAULT_DBLP = Path.home() / ".local/share/hallucinator/dblp.db"  # hallucinator-cli update-dblp <path>


def run_hallucinator(pdf: Path, out_json: Path, log: Path, args) -> tuple[bool, str]:
    """Run hallucinator-cli on a PDF. Returns (ok, error message)."""
    exe = shutil.which(args.hallucinator) or args.hallucinator
    cmd = [exe, "check", str(pdf), "--no-color", "--json", str(out_json), "-o", str(log)]
    if args.num_workers:
        cmd += ["--num-workers", str(args.num_workers)]
    for opt in ("dblp_offline", "acl_offline", "arxiv_offline", "openalex_offline"):
        v = getattr(args, opt)
        if not v and opt == "dblp_offline" and DEFAULT_DBLP.exists():
            v = DEFAULT_DBLP  # online DBLP is behind an anti-bot (Anubis): the local index is better
        if v:
            cmd += [f"--{opt.replace('_', '-')}", str(v)]
    if args.disable_dbs:
        cmd += ["--disable-dbs", args.disable_dbs]
    if args.url_match:
        cmd.append("--url-match")
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=args.hallucinator_timeout)
    except FileNotFoundError:
        return False, f"hallucinator not found ({args.hallucinator})"
    except subprocess.TimeoutExpired:
        return False, f"timeout after {args.hallucinator_timeout}s"
    if not out_json.exists():
        return False, f"exit {p.returncode}: {(p.stderr or p.stdout).strip()[-300:]}"
    return True, ""


def parse_hallucinator(js_path: Path) -> tuple[dict, list[dict]]:
    """Statistics and flagged references from a hallucinator JSON."""
    data = json.loads(js_path.read_text(encoding="utf-8"))
    entry = data[0] if isinstance(data, list) and data else data
    st = entry.get("stats", {})
    flagged = []
    for r in entry.get("references", []):
        status = r.get("effective_status") or r.get("status")
        if status in ("verified", "skipped", None):
            continue
        flagged.append(
            {
                "n": r.get("original_number", r.get("index")),
                "status": status,
                "title": r.get("title") or "",
                "raw": re.sub(r"\s+", " ", r.get("raw_citation") or ""),
                "ref_authors": "; ".join(r.get("ref_authors") or []),
                "found_authors": "; ".join(r.get("found_authors") or []),
                "url": r.get("paper_url") or "",
                "source": r.get("source") or "",
                "failed_dbs": ", ".join(map(str, r.get("failed_dbs") or [])),
                "fp_reason": r.get("fp_reason") or "",
            }
        )
    return st, flagged


def refs_result(st: dict, flagged: list[dict]) -> dict:
    """Outcome of the Hallucinated refs criterion from hallucinator's statistics."""
    nf = st.get("not_found", 0)
    am = st.get("author_mismatch", 0)
    rt = st.get("retracted", 0)
    inc = st.get("inconclusive", 0)
    ev = (
        f"{st.get('total', 0)} refs: verified {st.get('verified', 0)}, not found {nf}, author mismatch {am}, "
        f"retracted {rt}, inconclusive {inc} (DBs unreachable), skipped {st.get('skipped', 0)} "
        f"({st.get('problematic_pct', 0)}% problematic) "
        "→ validate in the 'References' sheet"
    )
    if st.get("total", 0) == 0:
        return res("CHECK", "hallucinator extracted no references: " + ev)
    if nf >= 3 or rt or st.get("problematic_pct", 0) >= 15:
        return res("FLAG", ev)
    if nf or am or inc:
        return res("CHECK", ev)
    return res("OK", ev)


def check_hallucinator(args) -> None:
    """Exit early if hallucinator is enabled but its executable is missing."""
    if (
        args.hallucinator_enabled
        and not shutil.which(args.hallucinator)
        and not Path(args.hallucinator).exists()
    ):
        sys.exit(f"'{args.hallucinator}' not found: install it or use --no-hallucinator")

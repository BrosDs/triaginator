"""triaginator-cli: batch run, writes the xlsx/CSV report.

    triaginator-cli <pdf-folder-or-zip> [-o OUTDIR] [--jobs 2] [--no-hallucinator]
    triaginator-cli ~/conf/pdf --watch 600     # re-run every 10' on new PDFs

The run is incremental: per-paper results live in OUTDIR/cache and OUTDIR/hallucinator, and a PDF
already analysed (same hash, same profile and thresholds) is not analysed again unless --force.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import sys
import time
from collections import Counter
from pathlib import Path

from .checks import PKG_VERSION, overall
from .config import (
    SETTING_DEST,
    current_settings,
    resolve_settings,
    save_config,
    toml_value,
)
from .export import write_outputs
from .hallucinator import check_hallucinator
from .processing import analyse, find_papers
from .profile import CRITERIA, builtin_profiles, profile_path


def build_parser(
    description: str = "triaginator — desk-rejection helper for program chairs (it flags, the chairs decide)",
) -> argparse.ArgumentParser:
    """Command-line options shared by triaginator-cli and triaginator-tui. Options left out take their
    value from the environment / config file / defaults (see resolve_settings)."""
    ap = argparse.ArgumentParser(
        description=description,
        epilog=(
            "Settings not given on the command line come from TRIAGINATOR_<SECTION>_<KEY> environment variables, "
            "then from the config file (./.triaginator.toml or ~/.config/triaginator/config.toml), then from the defaults "
            "(--show-config prints them). [section.key] is the name of the setting in the config file."
        ),
    )
    ap.add_argument(
        "source",
        type=Path,
        nargs="?",
        help="folder with the PDFs (subfolders included), a single PDF or the HotCRP zip",
    )
    ap.add_argument("-o", "--output", type=Path, help="results folder (default: <source>/round0_results)")
    ap.add_argument(
        "--config",
        type=Path,
        help="config file (default: ./.triaginator.toml, else ~/.config/triaginator/config.toml)",
    )
    ap.add_argument("--show-config", action="store_true", help="print the effective configuration and exit")
    ap.add_argument(
        "--init-config",
        action="store_true",
        help="write the effective configuration to the config file and exit",
    )
    ap.add_argument("-j", "--jobs", type=int, help="papers analysed in parallel [general.jobs]")
    ap.add_argument("--only", help="only these IDs, comma-separated (e.g. 3,10,17)")
    ap.add_argument("--force", action="store_true", help="re-analyse everything, hallucinator included")
    ap.add_argument(
        "--watch", type=int, metavar="SEC", help="repeat every SEC seconds (new/changed PDFs only)"
    )
    ap.add_argument("--profile", help="conference profile: built-in name or TOML file [general.profile]")
    ap.add_argument("--list-profiles", action="store_true", help="list the built-in profiles and exit")
    ap.add_argument(
        "--dump-profile",
        metavar="NAME",
        nargs="?",
        const="",
        help="print a profile (default: the configured one) to copy and customise, and exit",
    )
    ap.add_argument("-V", "--version", action="version", version=f"triaginator {PKG_VERSION}")
    ap.add_argument(
        "--chairs", type=int, help="number of chairs, one xlsx decision column each [general.chairs]"
    )
    ap.add_argument(
        "--chair", type=int, help="your 'Chair N decision' column for the TUI decisions [general.chair]"
    )
    h = ap.add_argument_group("hallucinator")
    h.add_argument(
        "--no-hallucinator",
        dest="hallucinator_enabled",
        action="store_false",
        default=None,
        help="do not run hallucinator: nothing leaves the machine [hallucinator.enabled]",
    )
    h.add_argument("--hallucinator", help="hallucinator-cli executable [hallucinator.executable]")
    h.add_argument(
        "--num-workers", type=int, help="hallucinator workers per paper [hallucinator.num_workers]"
    )
    h.add_argument("--hallucinator-timeout", type=int, help="per-paper timeout in s [hallucinator.timeout]")
    h.add_argument(
        "--disable-dbs", help="DBs to disable, comma-separated ('' = none) [hallucinator.disable_dbs]"
    )
    h.add_argument(
        "--retry-inconclusive",
        action="store_true",
        default=None,
        help="re-run hallucinator where some DBs did not answer [hallucinator.retry_inconclusive]",
    )
    h.add_argument(
        "--url-match",
        action="store_true",
        default=None,
        help="also check URL/Wayback of references not found [hallucinator.url_match]",
    )
    for opt in ("dblp", "acl", "arxiv", "openalex"):
        h.add_argument(f"--{opt}-offline", type=Path, help=f"offline {opt} DB [hallucinator.{opt}_offline]")
    return ap


def handle_config_args(ap: argparse.ArgumentParser, args) -> None:
    """Resolve the settings and handle --show-config / --init-config (both exit)."""
    resolve_settings(args)
    for w in args.config_warnings:
        print(f"config: {w}", file=sys.stderr)
    if args.show_config:
        print(f"# config file: {args.config_file}{'' if args.config_file.exists() else ' (not present)'}")
        for (sec, key), v in current_settings(args).items():
            print(f"{sec}.{key} = {toml_value(v)}    # from {args.config_sources[SETTING_DEST[(sec, key)]]}")
        sys.exit(0)
    if args.init_config:
        print(f"configuration written to {save_config(args)}")
        sys.exit(0)
    if args.list_profiles:
        for name, p in sorted(builtin_profiles().items()):
            print(f"{name:<16} {p}")
        sys.exit(0)
    if args.dump_profile is not None:
        sys.stdout.write(profile_path(args.dump_profile or args.profile).read_text(encoding="utf-8"))
        sys.exit(0)
    if args.source is None:
        ap.error("the source folder/zip is required")


def run_once(args) -> Path | None:
    """Analyse the papers once and write the report. Returns the xlsx path."""
    pdfs, pdf_dir, outdir = find_papers(args)
    if not pdfs:
        print(f"No PDFs in {args.source}")
        return None
    print(f"{len(pdfs)} PDFs from {pdf_dir} → {outdir}")
    rows = []
    with cf.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
        futs = {ex.submit(analyse, p, outdir, args): p for p in pdfs}
        for i, f in enumerate(cf.as_completed(futs), 1):
            p = futs[f]
            try:
                r = f.result()
            except Exception as e:  # noqa: BLE001
                print(f"  [{i}/{len(pdfs)}] {p.name}: ERROR {e}")
                continue
            rows.append(r)
            flags = [n for k, n in CRITERIA if r["results"].get(k, {}).get("status") == "FLAG"]
            print(f"  [{i}/{len(pdfs)}] #{r['id']} {overall(r):5s} {', '.join(flags)}", flush=True)
    xlsx = write_outputs(rows, outdir, pdf_dir, args.chair, args.chairs)
    c = Counter(overall(r) for r in rows)
    print(f"\nFLAG {c['FLAG']} · CHECK {c['CHECK']} · OK {c['OK']}  →  {xlsx}")
    return xlsx


def main():
    """Entry point of triaginator-cli."""
    ap = build_parser()
    args = ap.parse_args()
    handle_config_args(ap, args)
    check_hallucinator(args)
    while True:
        run_once(args)
        if not args.watch:
            break
        print(f"… next run in {args.watch}s (Ctrl-C to quit)")
        time.sleep(args.watch)

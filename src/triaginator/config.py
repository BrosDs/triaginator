"""Configuration, handled as in hallucinator.

Precedence: defaults < config file < TRIAGINATOR_<SECTION>_<KEY> env vars < CLI options.
The file is --config FILE, else ./.triaginator.toml, else ~/.config/triaginator/config.toml
($XDG_CONFIG_HOME). Saving rewrites the whole file, as hallucinator does.
"""

from __future__ import annotations

import json
import os
import tomllib
from pathlib import Path

from .checks import apply_thresholds
from .hallucinator import DEFAULT_DBLP
from .profile import DEFAULT_PROFILE

CONFIG_SECTIONS = [
    ("general", "General"),
    ("hallucinator", "Hallucinator"),
    ("thresholds", "Thresholds"),
    ("display", "Display"),
]


# kind: str, path, int, float, bool, or "choice:a,b,c"
SETTINGS = [
    # section, key, args dest, kind, default, label, help
    (
        "general",
        "profile",
        "profile",
        "str",
        DEFAULT_PROFILE,
        "Conference profile",
        "built-in profile name (--list-profiles) or path of a profile TOML: conference rules + keyword lists",
    ),
    ("general", "jobs", "jobs", "int", 2, "Papers in parallel", "papers analysed in parallel"),
    (
        "general",
        "chairs",
        "chairs",
        "int",
        2,
        "Number of chairs",
        "one 'Chair N decision' column each in the xlsx",
    ),
    (
        "general",
        "chair",
        "chair",
        "int",
        1,
        "I am chair",
        "which 'Chair N decision' column of the xlsx gets the decisions taken in the TUI (1..chairs)",
    ),
    (
        "hallucinator",
        "enabled",
        "hallucinator_enabled",
        "bool",
        True,
        "Run hallucinator",
        "check the references with hallucinator-cli (sends reference titles over the network)",
    ),
    (
        "hallucinator",
        "executable",
        "hallucinator",
        "str",
        "hallucinator-cli",
        "Executable",
        "hallucinator-cli executable",
    ),
    ("hallucinator", "num_workers", "num_workers", "int", 4, "Ref workers", "hallucinator workers per paper"),
    (
        "hallucinator",
        "timeout",
        "hallucinator_timeout",
        "int",
        1800,
        "Timeout per paper (s)",
        "per-paper hallucinator timeout (s)",
    ),
    (
        "hallucinator",
        "disable_dbs",
        "disable_dbs",
        "str",
        "Europe PMC",
        "Disabled DBs",
        "DBs to disable, comma-separated ('' = none); Europe PMC is biomedical and times out",
    ),
    (
        "hallucinator",
        "retry_inconclusive",
        "retry_inconclusive",
        "bool",
        False,
        "Retry inconclusive",
        "re-run hallucinator on papers with 'inconclusive' references (DBs unreachable)",
    ),
    (
        "hallucinator",
        "url_match",
        "url_match",
        "bool",
        False,
        "URL match",
        "also check URL/Wayback of references not found",
    ),
    (
        "hallucinator",
        "dblp_offline",
        "dblp_offline",
        "path",
        "",
        "DBLP offline path",
        f"offline DBLP DB (empty = {DEFAULT_DBLP} if it exists)",
    ),
    (
        "hallucinator",
        "acl_offline",
        "acl_offline",
        "path",
        "",
        "ACL offline path",
        "offline ACL Anthology DB",
    ),
    ("hallucinator", "arxiv_offline", "arxiv_offline", "path", "", "arXiv offline path", "offline arXiv DB"),
    (
        "hallucinator",
        "openalex_offline",
        "openalex_offline",
        "path",
        "",
        "OpenAlex offline path",
        "offline OpenAlex index",
    ),
    (
        "thresholds",
        "broken_refs_flag",
        "broken_refs_flag",
        "int",
        3,
        "?? refs for FLAG",
        "unresolved references/citations: from 1 → CHECK, from this number → FLAG",
    ),
    (
        "thresholds",
        "fig_aspect_tol",
        "fig_aspect_tol",
        "float",
        0.15,
        "Max raster distortion",
        "raster image distorted if its aspect ratio deviates by more than this fraction",
    ),
    (
        "thresholds",
        "fig_margin_tol",
        "fig_margin_tol",
        "float",
        14.0,
        "Margin tolerance (pt)",
        "a figure may extend this many points beyond the text block",
    ),
    (
        "thresholds",
        "fig_page_frac",
        "fig_page_frac",
        "float",
        0.85,
        "Max page fraction",
        "figure filling more than this fraction of the text block",
    ),
    (
        "thresholds",
        "fig_text_min",
        "fig_text_min",
        "float",
        4.5,
        "Min figure text (pt)",
        "smaller text in figures is unreadable",
    ),
    (
        "thresholds",
        "fig_text_max_ratio",
        "fig_text_max_ratio",
        "float",
        1.6,
        "Max figure text (x body)",
        "text in figures larger than this multiple of the body font is oversized",
    ),
    (
        "thresholds",
        "fig_low_dpi",
        "fig_low_dpi",
        "int",
        75,
        "Min raster dpi",
        "rasters at least 2 in wide below this resolution are pixelated",
    ),
    (
        "display",
        "show_activity",
        "show_activity",
        "bool",
        True,
        "Activity panel",
        "TUI: show the activity panel",
    ),
    ("display", "splash", "splash", "bool", True, "Splash screen", "TUI: show the logo at start-up"),
]


SETTING_DEST = {(x[0], x[1]): x[2] for x in SETTINGS}


def config_path(explicit: Path | None = None) -> Path:
    """The config file in use: --config, ./.triaginator.toml, or the user config dir (even if missing)."""
    if explicit:
        return explicit.expanduser().resolve()
    local = Path.cwd() / ".triaginator.toml"
    if local.exists():
        return local
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "triaginator" / "config.toml"


def parse_setting(kind: str, raw):
    """Value from the file/env/TUI (str or TOML value) → stored value; ValueError if invalid."""
    if kind == "bool":
        if isinstance(raw, bool):
            return raw
        v = str(raw).strip().lower()
        if v in ("1", "true", "yes", "on"):
            return True
        if v in ("0", "false", "no", "off"):
            return False
        raise ValueError(f"not a boolean: {raw!r}")
    if kind == "int":
        return max(0, int(raw))
    if kind == "float":
        return max(0.0, float(raw))
    if kind.startswith("choice:"):
        opts = kind[7:].split(",")
        v = str(raw)
        if v not in opts:
            raise ValueError(f"must be one of {kind[7:]}")
        return int(v) if all(o.isdigit() for o in opts) else v
    return str(raw)


def to_arg(kind: str, value):
    """Stored value → the type the code uses in args."""
    if kind == "path":
        return Path(value).expanduser() if value else None
    return value


def from_arg(kind: str, value):
    """args value → stored value (the one written in the config file)."""
    if kind == "path":
        return str(value) if value else ""
    return value


def load_config_file(path: Path) -> tuple[dict, list[str]]:
    """{(section, key): value} from the file, plus warnings (unknown keys, invalid values)."""
    if not path.exists():
        return {}, []
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as e:
        return {}, [f"{path}: unreadable config ({e}); using defaults"]
    known = {(x[0], x[1]): x for x in SETTINGS}
    out, warns = {}, []
    for sec, items in data.items():
        if not isinstance(items, dict):
            warns.append(f"{path}: [{sec}] is not a section")
            continue
        for key, raw in items.items():
            st = known.get((sec, key))
            if not st:
                warns.append(f"{path}: unknown setting {sec}.{key}")
                continue
            if raw == "" and st[3] not in ("path", "str"):
                continue  # empty values never overwrite (as in hallucinator)
            try:
                out[(sec, key)] = parse_setting(st[3], raw)
            except ValueError as e:
                warns.append(f"{path}: {sec}.{key}: {e}")
    return out, warns


def resolve_settings(args) -> None:
    """Fill args: defaults < config file < TRIAGINATOR_<SECTION>_<KEY> env vars < CLI options.
    Also sets args.config_file, args.config_sources ({dest: default|file|env|cli}), args.config_warnings."""
    path = config_path(getattr(args, "config", None))
    file_vals, warns = load_config_file(path)
    sources = {}
    for sec, key, dest, kind, default, _label, _help in SETTINGS:
        cli = getattr(args, dest, None)
        env_name = f"TRIAGINATOR_{sec}_{key}".upper()
        env = os.environ.get(env_name)
        val, src = (file_vals[(sec, key)], "file") if (sec, key) in file_vals else (default, "default")
        if cli is not None:
            val, src = from_arg(kind, cli), "cli"
        elif env not in (None, ""):
            try:
                val, src = parse_setting(kind, env), "env"
            except ValueError as e:
                warns.append(f"{env_name}: {e}")
        if key == "profile" and not val:
            val = DEFAULT_PROFILE
        setattr(args, dest, to_arg(kind, val))
        sources[dest] = src
    args.chairs = max(1, args.chairs)
    if not 1 <= args.chair <= args.chairs:
        warns.append(f"chair {args.chair} is not between 1 and {args.chairs}: using 1")
        args.chair = 1
    if str(args.profile) == "example":
        warns.append(
            "using the built-in 'example' profile, which only shows the format: make your own "
            "(--dump-profile > myconf.toml) and select it with --profile or general.profile"
        )
    args.config_file, args.config_sources, args.config_warnings = path, sources, warns
    apply_thresholds(args)


def current_settings(args) -> dict:
    """{(section, key): value} of every setting, as written in the config file."""
    return {(sec, key): from_arg(kind, getattr(args, dest)) for sec, key, dest, kind, *_ in SETTINGS}


def toml_value(v) -> str:
    """Python value -> TOML literal."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    return json.dumps(str(v), ensure_ascii=False)  # a JSON string is a valid TOML basic string


def save_config(args, path: Path | None = None) -> Path:
    """Write every setting, atomically (the whole file is rewritten, as hallucinator does)."""
    path = path or args.config_file
    vals = current_settings(args)
    lines = [
        "# triaginator — configuration (written by triaginator)",
        "# Precedence: defaults < this file < TRIAGINATOR_<SECTION>_<KEY> env vars < command-line options",
        "",
    ]
    for sec, _title in CONFIG_SECTIONS:
        lines.append(f"[{sec}]")
        for s_sec, key, _dest, _kind, _default, _label, hlp in SETTINGS:
            if s_sec == sec:
                lines.append(f"{key} = {toml_value(vals[(sec, key)])}  # {hlp}")
        lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text("\n".join(lines), encoding="utf-8")
    tmp.replace(path)
    return path

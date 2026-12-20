"""Conference profiles: CFP rules ([conference], [layout], [[categories]]) and the keyword
lists the filters are built from.

`load_profile` fills the module state below. Names that are rebound on load (DEFAULT_CAT,
VALID_PREFIX_RE, SHORT_NO_PREFIX, KW_SHA1, PROFILE_NAME) must be read as `profile.NAME`, never
imported by value.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import importlib.resources
import re
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace

CONF = SimpleNamespace(name="", criteria="", topic="")


CATEGORIES: dict[str, dict] = {}  # name -> {prefix, pages, count, over_limit, blind, contrib}


DEFAULT_CAT = "Regular"  # the category without prefix
VALID_PREFIX_RE = re.compile(r"(?!)")
SHORT_NO_PREFIX = 6.5  # body pages at most this, without prefix -> maybe a short paper
LAYOUT = SimpleNamespace(
    page=(612.0, 792.0),
    text_w=504.0,
    text_h=648.0,
    tol=12.0,
    font=(9.5, 11.0),
    columns=2,
    description="",
    page_name="",
)


DEFAULT_PROFILE = "example"


BASE_CRITERIA = [
    ("page_limit", "Page limit"),
    ("layout", "Layout"),
    ("prefix", "Category prefix"),
    ("blind", "Double-blind"),
    ("originality", "Originality / dual sub."),
    ("scope", "Out of scope"),
    ("refs", "Hallucinated refs"),
    ("residue", "Prompt residue"),
    ("contrib", "Technical contribution"),
]


# BASE_CRITERIA + one column per [[required_sections]] of the TOML + "Overall quality" (load_profile)
CRITERIA: list[tuple[str, str]] = []


REQUIRED: list[dict] = []


# Regexes built from the keyword lists of the profile (--profile): see load_profile()
KW = SimpleNamespace()
KW_SHA1 = ""
PROFILE_NAME = DEFAULT_PROFILE


# section -> {list: kind}; kind: "any" = OR of the entries, "any_cs" = like "any" but case-sensitive,
# "heading" = section title on its own line, "heading_prefix" = title that may continue,
# "host" = domain followed by /path, "prefix" = prefix of the paper title
KEYWORD_SCHEMA = {
    "prefix": {"wrong_prefixes": "prefix"},
    "scope": {"topic_terms": "any"},
    "blind": {
        "affiliations": "any_cs",
        "anonymous_markers": "any",
        "self_references": "any",
        "code_hosts": "host",
        "anonymous_repos": "any",
        "acknowledgments_headings": "heading",
        "funding": "any",
    },
    "contrib": {"eval_headings": "heading_prefix"},
    "residue": {"strong": "any", "weak": "any", "injection": "any", "hidden_suspicious": "any"},
    "quality": {"broken_refs": "any"},
}


SECNUM = r"^\s*(?:\d+(?:\.\d+)*\.?|[A-Z]\.?)?\s*"


def _build(kind: str, pats: list[str]) -> re.Pattern:
    alt = "|".join(f"(?:{p})" for p in pats)
    if kind == "any":
        return re.compile(alt, re.I)
    if kind == "any_cs":
        return re.compile(alt)
    if kind == "heading":
        return re.compile(SECNUM + f"({alt})" + r"\s*$", re.I | re.M)
    if kind == "section":  # title on its own line or run-in ("Ethics considerations. We ...")
        return re.compile(SECNUM + f"({alt})" + r"(?:\s*[.:]?\s*$|\s*[.:]\s)", re.I | re.M)
    if kind == "heading_prefix":  # decimal numbering only: "C. Experimental..." is not a section title
        return re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?)?\s*" + f"({alt})" + r"\b", re.I | re.M)
    if kind == "host":  # host followed by the path: github.com/<user>
        return re.compile(f"(?:{alt})" + r"/[\w.-]+", re.I)
    if kind == "prefix":
        return re.compile(rf"^\s*({alt})\s*(?:[-–—:|]|\b)", re.I)
    raise ValueError(kind)


def builtin_profiles() -> dict[str, Path]:
    """Profiles shipped with the package, by name."""
    d = importlib.resources.files("triaginator") / "profiles"
    return {Path(p.name).stem: Path(str(p)) for p in d.iterdir() if p.name.endswith(".toml")}


def profile_path(value) -> Path:
    """A built-in profile name (e.g. example) or the path of a profile TOML."""
    v = str(value or DEFAULT_PROFILE)
    if "/" not in v and not v.endswith(".toml"):
        built = builtin_profiles()
        if v not in built:
            sys.exit(
                f"unknown profile '{v}': built-in profiles are {', '.join(sorted(built))}, "
                "or give the path of a .toml file"
            )
        return built[v]
    return Path(v).expanduser().resolve()


def _load_rules(cfg: dict, errors: list[str]) -> None:
    """[conference], [layout] and [[categories]] → CONF, LAYOUT, CATEGORIES, VALID_PREFIX_RE."""
    global DEFAULT_CAT, VALID_PREFIX_RE, SHORT_NO_PREFIX
    conf, lay = cfg.get("conference", {}), cfg.get("layout", {})
    CONF.name = str(conf.get("name", "")) or "?"
    CONF.criteria = str(conf.get("criteria", ""))
    CONF.topic = str(conf.get("topic", "topic"))

    def pair(key, default):
        v = lay.get(key, default)
        if not (isinstance(v, list) and len(v) == 2 and all(isinstance(x, (int, float)) for x in v)):
            errors.append(f"[layout] {key}: must be a list of two numbers")
            return default
        return (float(v[0]), float(v[1]))

    LAYOUT.page = pair("page_size", [612, 792])
    LAYOUT.text_w, LAYOUT.text_h = pair("text_block", [504, 648])
    LAYOUT.font = pair("body_font", [9.5, 11])
    LAYOUT.tol = float(lay.get("tolerance", 12))
    LAYOUT.columns = int(lay.get("columns", 2))
    LAYOUT.description = str(lay.get("description", ""))
    LAYOUT.page_name = str(lay.get("page_name", "expected"))
    cats, default = {}, []
    for n, c in enumerate(cfg.get("categories", []), 1):
        where = f"[[categories]] #{n}"
        name, prefix = c.get("name"), c.get("prefix", "")
        if not isinstance(name, str) or not name.strip() or name in cats:
            errors.append(f"{where}: 'name' missing or repeated")
            continue
        rule = {
            "prefix": prefix,
            "pages": c.get("pages"),
            "count": c.get("count", "body"),
            "over_limit": c.get("over_limit", "FLAG"),
            "blind": c.get("blind", True),
            "contrib": c.get("contrib", "full"),
        }
        if not isinstance(prefix, str) or not re.fullmatch(r"[\w-]*", prefix):
            errors.append(f"{where}: 'prefix' must be a word (\"\" = no prefix)")
        if not isinstance(rule["pages"], int) or rule["pages"] < 1:
            errors.append(f"{where}: 'pages' must be a positive integer")
        if rule["count"] not in ("body", "total"):
            errors.append(f'{where}: \'count\' must be "body" or "total"')
        if rule["over_limit"] not in ("CHECK", "FLAG"):
            errors.append(f'{where}: \'over_limit\' must be "CHECK" or "FLAG"')
        if not isinstance(rule["blind"], bool):
            errors.append(f"{where}: 'blind' must be true or false")
        if rule["contrib"] not in ("full", "short", "none"):
            errors.append(f'{where}: \'contrib\' must be "full", "short" or "none"')
        cats[name] = rule
        if not prefix:
            default.append(name)
    if len(default) != 1:
        errors.append('[[categories]]: exactly one category must have no prefix (prefix = "")')
    if errors:
        return
    CATEGORIES.clear()
    CATEGORIES.update(cats)
    DEFAULT_CAT = default[0]
    prefixes = [re.escape(c["prefix"]) for c in cats.values() if c["prefix"]]
    VALID_PREFIX_RE = re.compile(r"^\s*(" + "|".join(prefixes) + r")\s*:" if prefixes else r"(?!)", re.I)
    shorter = [
        c["pages"]
        for c in cats.values()
        if c["prefix"] and c["count"] == "body" and c["pages"] < cats[DEFAULT_CAT]["pages"]
    ]
    SHORT_NO_PREFIX = max(shorter) + 0.5 if shorter else 0


def load_profile(value) -> Path:
    """Read the profile (conference rules + keyword lists) and compile the regexes into KW
    (KW.<section>_<list>). Returns the path that was read."""
    global KW_SHA1
    global PROFILE_NAME
    path = profile_path(value)
    PROFILE_NAME = str(value or DEFAULT_PROFILE)
    try:
        raw = path.read_bytes()
        cfg = tomllib.loads(raw.decode("utf-8"))
    except FileNotFoundError:
        sys.exit(f"profile not found: {path}")
    except tomllib.TOMLDecodeError as e:
        sys.exit(f"{path}: invalid TOML: {e}")
    errors: list[str] = []
    _load_rules(cfg, errors)
    for sec, lists in KEYWORD_SCHEMA.items():
        for name, kind in lists.items():
            pats = cfg.get(sec, {}).get(name)
            if not isinstance(pats, list) or not pats or not all(isinstance(p, str) for p in pats):
                errors.append(f"[{sec}] {name}: missing or not a non-empty list of strings")
                continue
            for p in pats:
                try:
                    re.compile(p)
                except re.error as e:
                    errors.append(f"[{sec}] {name}: bad regex {p!r}: {e}")
            if not errors:
                setattr(KW, f"{sec}_{name}", _build(kind, pats))
    # required sections
    req = []
    used = {k for k, _ in BASE_CRITERIA} | {"quality"}
    for n, sec in enumerate(cfg.get("required_sections", []), 1):
        where = f"[[required_sections]] #{n}"
        key, name, heads = sec.get("key"), sec.get("name"), sec.get("headings")
        loc, missing = sec.get("where", "anywhere"), sec.get("missing", "CHECK")
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z]\w*", key) or key in used:
            errors.append(f"{where}: 'key' missing, not an identifier or already used: {key!r}")
        if not isinstance(name, str) or not name.strip():
            errors.append(f"{where}: 'name' missing")
        if not isinstance(heads, list) or not heads or not all(isinstance(h, str) for h in heads):
            errors.append(f"{where}: 'headings' missing or not a non-empty list of strings")
            heads = []
        for h in heads:
            try:
                re.compile(h)
            except re.error as e:
                errors.append(f"{where}: bad regex {h!r}: {e}")
        if loc not in ("body", "anywhere"):
            errors.append(f'{where}: \'where\' must be "body" or "anywhere"')
        if missing not in ("CHECK", "FLAG"):
            errors.append(f'{where}: \'missing\' must be "CHECK" or "FLAG"')
        if not errors:
            used.add(key)
            req.append(
                {
                    "key": key,
                    "name": name.strip(),
                    "headings": heads,
                    "where": loc,
                    "missing": missing,
                    "re": _build("section", heads),
                }
            )
    if errors:
        sys.exit(f"{path}:\n  " + "\n  ".join(errors))
    REQUIRED[:] = req
    CRITERIA[:] = BASE_CRITERIA + [(r["key"], r["name"]) for r in req] + [("quality", "Overall quality")]
    KW_SHA1 = hashlib.sha1(raw).hexdigest()
    return path


def category_of(title: str) -> str:
    """Category of a paper from its title prefix."""
    m = VALID_PREFIX_RE.match(title)
    if not m:
        return DEFAULT_CAT
    p = m.group(1).lower()
    return next(n for n, c in CATEGORIES.items() if c["prefix"].lower() == p)


def allowed_prefixes() -> str:
    """The valid title prefixes, for the messages."""
    return " ".join(f"{c['prefix']}:" for c in CATEGORIES.values() if c["prefix"])

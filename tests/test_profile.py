"""Profiles: the built-in example, custom files, validation."""

from __future__ import annotations

import pytest

from triaginator import profile

EXAMPLE = profile.builtin_profiles()["example"].read_text(encoding="utf-8")


def test_example_profile_loads():
    profile.load_profile("example")
    assert profile.DEFAULT_CAT == "Regular"
    assert set(profile.CATEGORIES) == {"Regular", "Short", "Poster"}
    assert profile.allowed_prefixes() == "Short: Poster:"
    assert ("ethics", "Ethics section") in profile.CRITERIA
    assert profile.CRITERIA[-1] == ("quality", "Overall quality")


def test_category_from_title_prefix():
    profile.load_profile("example")
    assert profile.category_of("Short: Something Small") == "Short"
    assert profile.category_of("poster : lowercase still counts") == "Poster"
    assert profile.category_of("A Regular Paper") == "Regular"


def test_custom_profile_from_file(tmp_path):
    path = tmp_path / "conf.toml"
    path.write_text(EXAMPLE.replace('name = "Example Conference"', 'name = "My Conf"'))
    assert profile.load_profile(str(path)) == path
    assert profile.CONF.name == "My Conf"


def test_profile_change_changes_fingerprint(tmp_path):
    profile.load_profile("example")
    before = profile.KW_SHA1
    path = tmp_path / "conf.toml"
    path.write_text(EXAMPLE.replace("topic_terms = ['security'", "topic_terms = ['vision'"))
    profile.load_profile(str(path))
    assert profile.KW_SHA1 != before


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (('prefix = "Short"', 'prefix = ""'), "exactly one category must have no prefix"),
        (('count = "total"', 'count = "all"'), "'count' must be"),
        (("wrong_prefixes = ['Position Paper', 'Extended Abstract']", "wrong_prefixes = ['(']"), "bad regex"),
        (('missing = "CHECK"', 'missing = "MAYBE"'), "'missing' must be"),
    ],
)
def test_invalid_profile_is_rejected(tmp_path, change, message):
    path = tmp_path / "bad.toml"
    path.write_text(EXAMPLE.replace(*change))
    with pytest.raises(SystemExit) as err:
        profile.load_profile(str(path))
    assert message in str(err.value)


def test_unknown_builtin_profile():
    with pytest.raises(SystemExit, match="unknown profile"):
        profile.load_profile("nope")

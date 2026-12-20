"""Configuration: precedence, file round-trip, bad values."""

from __future__ import annotations

from triaginator import cli, config


def resolve(*argv: str):
    args = cli.build_parser().parse_args(list(argv))
    config.resolve_settings(args)
    return args


def test_defaults():
    args = resolve("pdfs")
    assert args.jobs == 2
    assert args.chairs == 2 and args.chair == 1
    assert args.hallucinator_enabled is True
    assert args.config_sources["jobs"] == "default"


def test_precedence_file_env_cli(tmp_path, monkeypatch):
    (tmp_path / ".triaginator.toml").write_text("[general]\njobs = 3\nchairs = 4\n")
    args = resolve("pdfs")
    assert (args.jobs, args.config_sources["jobs"]) == (3, "file")

    monkeypatch.setenv("TRIAGINATOR_GENERAL_JOBS", "5")
    args = resolve("pdfs")
    assert (args.jobs, args.config_sources["jobs"]) == (5, "env")

    args = resolve("pdfs", "--jobs", "7")
    assert (args.jobs, args.config_sources["jobs"]) == (7, "cli")
    # untouched settings still come from the file
    assert (args.chairs, args.config_sources["chairs"]) == (4, "file")


def test_save_round_trip(tmp_path):
    path = tmp_path / "conf.toml"
    args = resolve(
        "pdfs",
        "--config",
        str(path),
        "--chairs",
        "3",
        "--chair",
        "2",
        "--no-hallucinator",
        "--disable-dbs",
        "",
    )
    args.fig_text_min = 5.5
    config.save_config(args)

    again = resolve("pdfs", "--config", str(path))
    assert config.current_settings(again) == config.current_settings(args)
    assert again.config_sources["chairs"] == "file"
    # an empty string is a value for text settings, not "unset"
    assert again.disable_dbs == ""


def test_unknown_and_invalid_values_warn(tmp_path):
    (tmp_path / ".triaginator.toml").write_text(
        "[general]\njobs = 'many'\n[thresholds]\nfig_low_dpi = 90\nnope = 1\n"
    )
    args = resolve("pdfs")
    assert args.jobs == 2  # invalid: the default stays
    assert args.fig_low_dpi == 90
    warnings = " ".join(args.config_warnings)
    assert "general.jobs" in warnings and "thresholds.nope" in warnings


def test_chair_out_of_range_falls_back_to_one():
    args = resolve("pdfs", "--chairs", "2", "--chair", "3")
    assert args.chair == 1
    assert any("chair 3" in w for w in args.config_warnings)


def test_example_profile_warns():
    assert any("example" in w for w in resolve("pdfs").config_warnings)
    assert not any("example" in w for w in resolve("pdfs", "--profile", "x.toml").config_warnings)

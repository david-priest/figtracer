"""What figtracer prints to a new user names no lab: the help, the init prompt and the
`.gitignore` a scaffold writes."""
import argparse
import builtins

from figtracer import cli as figtracer_cli
from labkit import cli as labkit_cli
from labkit import init_cmd, scaffold

LAB_TERMS = ("f2 render", "LabNotes", "Wing Lab", "plot_spill")


def _no_lab_terms(text: str) -> None:
    for term in LAB_TERMS:
        assert term not in text, term


def test_the_usage_names_no_lab():
    _no_lab_terms(figtracer_cli._usage())


def test_the_init_help_and_prompt_name_no_lab(tmp_path, monkeypatch, capsys):
    subparsers = next(a for a in labkit_cli.build_parser()._actions
                      if isinstance(a, argparse._SubParsersAction))
    _no_lab_terms(subparsers.choices["init"].format_help())
    monkeypatch.setattr(init_cmd.config, "_USER_CONFIG", str(tmp_path / "config.yaml"))
    asked = []
    monkeypatch.setattr(builtins, "input", lambda prompt: asked.append(prompt) or "")

    class Args:
        vault_root = None
        data_root = None
        force = False

    assert init_cmd.run(Args()) == 1
    assert asked and asked[0].startswith("Notes folder")
    _no_lab_terms(asked[0])


def test_the_scaffold_gitignore_names_no_lab(tmp_path):
    scaffold._ensure_render_gitignored(str(tmp_path))
    _no_lab_terms((tmp_path / ".gitignore").read_text())


def test_figtracer_new_help_names_figtracer_and_says_what_the_title_does(capsys):
    """`figtracer new -h` printed `usage: labkit new`, and said the title "becomes two
    folder names", which is not so with --id. Since --id is required (#220) the title is only
    the note's heading."""
    import pytest
    with pytest.raises(SystemExit):
        figtracer_cli.main(["new", "-h"])
    out = capsys.readouterr().out
    assert out.startswith("usage: figtracer new") and "two folder names" not in out
    assert "named by --id" in " ".join(out.split())


def test_the_usage_lists_every_figsync_subcommand():
    usage = figtracer_cli._usage()
    line = usage[usage.index("    figsync "):usage.index("    figrun ")]
    for sub in ("place", "sync", "drift", "index", "register", "prune"):
        assert sub in line, sub


def test_the_here_marker_names_no_lab_package(tmp_path):
    scaffold._ensure_here_marker(str(tmp_path), "EXP1")
    text = (tmp_path / ".here").read_text()
    assert "set_project_root" not in text and "seekit" not in text

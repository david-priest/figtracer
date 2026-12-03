"""The journal a figure spec or `fig check` uses when it names none can be set per machine."""
import pytest
import yaml

from figtools import cli as figtools_cli
from figtools import journals
from labkit import config as lkconfig


def _config(tmp_path, monkeypatch, body):
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(body), encoding="utf-8")
    monkeypatch.setattr(lkconfig, "_USER_CONFIG", str(path))


def test_the_shipped_default_is_unchanged(tmp_path, monkeypatch):
    monkeypatch.delenv(journals.ENV_DEFAULT, raising=False)
    monkeypatch.setattr(lkconfig, "_USER_CONFIG", str(tmp_path / "absent.yaml"))
    assert journals.default_journal() == "sci_immunol"


def test_config_sets_the_default(tmp_path, monkeypatch):
    monkeypatch.delenv(journals.ENV_DEFAULT, raising=False)
    _config(tmp_path, monkeypatch, {"figtools": {"journal": "generic"}})
    assert journals.default_journal() == "generic"
    assert journals.get_journal(journals.default_journal()).key == "generic"


def test_the_environment_wins_over_config(tmp_path, monkeypatch):
    _config(tmp_path, monkeypatch, {"figtools": {"journal": "generic"}})
    monkeypatch.setenv(journals.ENV_DEFAULT, "sci_immunol")
    assert journals.default_journal() == "sci_immunol"


class _Chosen(Exception):
    pass


def _record_choice(monkeypatch):
    def fake(key):
        raise _Chosen(key)
    monkeypatch.setattr(journals, "get_journal", fake)


def test_check_without_journal_takes_the_machine_default(monkeypatch):
    from figtools import check
    monkeypatch.setenv(journals.ENV_DEFAULT, "generic")
    args = figtools_cli.build_parser().parse_args(["check", "fig.svg"])
    assert args.journal is None
    _record_choice(monkeypatch)
    with pytest.raises(_Chosen, match="generic"):
        check.run(args)


def test_a_spec_without_journal_takes_the_machine_default(tmp_path, monkeypatch):
    from figtools import assemble
    monkeypatch.setenv(journals.ENV_DEFAULT, "generic")
    _record_choice(monkeypatch)
    with pytest.raises(_Chosen, match="generic"):
        assemble.assemble({"panels": []}, str(tmp_path / "out.svg"))
    with pytest.raises(_Chosen, match="sci_immunol"):
        assemble.assemble({"journal": "sci_immunol", "panels": []}, str(tmp_path / "out.svg"))

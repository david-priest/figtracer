"""`figtracer -h` lists the core commands first and the ones for particular setups under an
optional heading: `merge-table` always, `protocol` only where protokit is installed, and
`repos` only where its module is present (it is held out of the public snapshot)."""
import importlib.util
import shutil
from pathlib import Path

import pytest

from figtracer import cli

ROOT = Path(__file__).parents[1]
EXCLUDES = ROOT / "dev" / "public-excludes.txt"
# Both are held out of the public snapshot, so the tests that need them skip there.
HAS_REPOS = importlib.util.find_spec("figtracer.repos") is not None


def _optional_section(usage: str) -> str:
    return usage.split("  optional (for particular setups)\n", 1)[1].split("\n\n", 1)[0]


def test_merge_table_is_listed_under_the_optional_heading():
    usage = cli._usage()
    assert "merge-table" in _optional_section(usage)
    assert usage.count("merge-table") == 1


def test_protocol_is_listed_only_where_protokit_is_installed(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert "protocol " not in cli._usage()
    monkeypatch.setattr(shutil, "which",
                        lambda name: "/opt/bin/protokit" if name == "protokit" else None)
    assert "protocol " in _optional_section(cli._usage())


@pytest.mark.skipif(not HAS_REPOS, reason="figtracer.repos is held out of the public snapshot")
def test_repos_is_listed_and_run_only_where_its_module_is_present(monkeypatch, capsys):
    real = importlib.util.find_spec

    def without_repos(name, *a, **k):
        return None if name == "figtracer.repos" else real(name, *a, **k)

    assert "repos " in _optional_section(cli._usage())
    monkeypatch.setattr(importlib.util, "find_spec", without_repos)
    assert "repos " not in cli._usage()
    assert cli.main(["repos"]) == 2
    assert "unknown command 'repos'" in capsys.readouterr().err


@pytest.mark.skipif(not EXCLUDES.exists(), reason="dev/ is held out of the public snapshot")
def test_the_public_snapshot_leaves_repos_out():
    excludes = EXCLUDES.read_text(encoding="utf-8").splitlines()
    assert "figtracer/repos.py" in excludes and "tests/test_repos.py" in excludes

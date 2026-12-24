"""labkit/config.py:read_frontmatter — YAML frontmatter parsing.

Contract worth pinning: it returns the parsed dict, or `{}` for *anything* it
can't read (missing file, no frontmatter block, malformed YAML, block not at the
top of the file). A lot of callers (sync's experiment resolution, the Mission
Control index) rely on it never raising, so these tests guard that.

`tmp_path` is a pytest fixture: a fresh temp directory per test, auto-cleaned.
"""
import pytest

from labkit import config


def _write(tmp_path, text):
    p = tmp_path / "note.md"
    p.write_text(text, encoding="utf-8")
    return str(p)


def test_valid_frontmatter_parsed(tmp_path):
    md = _write(tmp_path, "---\nexperiment_id: ABC-1\nstatus: analysing\n---\n\n# Body\n")
    fm = config.read_frontmatter(md)
    assert fm["experiment_id"] == "ABC-1"
    assert fm["status"] == "analysing"


def test_no_frontmatter_returns_empty(tmp_path):
    md = _write(tmp_path, "# Just a heading\n\nno yaml here\n")
    assert config.read_frontmatter(md) == {}


def test_malformed_yaml_returns_empty(tmp_path):
    md = _write(tmp_path, "---\nfoo: [unclosed\nbar: 1\n---\n")
    assert config.read_frontmatter(md) == {}


def test_missing_file_returns_empty(tmp_path):
    assert config.read_frontmatter(str(tmp_path / "does-not-exist.md")) == {}


def test_frontmatter_must_be_at_file_start(tmp_path):
    # A leading blank line means the `^---` anchor won't match -> {}.
    md = _write(tmp_path, "\n---\nexperiment_id: ABC-1\n---\n")
    assert config.read_frontmatter(md) == {}


@pytest.mark.parametrize("block", [b"Reading list", b"- one\n- two", b"foo: [unclosed", b"title: caf\xe9"])
def test_a_note_without_usable_properties_is_named_once_and_skipped(tmp_path, capsys, block):
    p = tmp_path / "note.md"
    p.write_bytes(b"---\n" + block + b"\n---\n")
    assert config.read_frontmatter(str(p)) == config.read_frontmatter(str(p)) == {}
    assert capsys.readouterr().err.count(str(p)) == 1


# ── note_dirs: a project's notes need not live under one folder ──────────────

def test_note_dirs_accepts_a_string():
    p = {"_vault_root": "/vault", "vault_dir": "Proj/Experiments"}
    assert config.note_dirs(p) == ["/vault/Proj/Experiments"]


def test_note_dirs_accepts_a_list_and_keeps_order():
    """The FIRST entry is the primary — `labkit new` scaffolds there."""
    p = {"_vault_root": "/vault",
         "vault_dir": ["Proj/Experiments", "Proj/Dataset comparisons"]}
    assert config.note_dirs(p) == ["/vault/Proj/Experiments",
                                   "/vault/Proj/Dataset comparisons"]


def test_note_dirs_explicit_root_wins_over_embedded():
    """vault.py iterates raw projects dicts, which carry no _vault_root."""
    assert config.note_dirs({"vault_dir": "A"}, "/other") == ["/other/A"]


def test_note_dirs_missing_or_empty_is_empty_not_an_error():
    assert config.note_dirs({"_vault_root": "/v"}) == []
    assert config.note_dirs({"_vault_root": "/v", "vault_dir": []}) == []


# ── a folder-local registry: figtracer-projects.yaml, found by walking up ─────

import os

import pytest


@pytest.fixture
def no_machine_registry(tmp_path, monkeypatch):
    """No user config, no bundled registry, no env vault root."""
    monkeypatch.setattr(config, "_USER_CONFIG", str(tmp_path / "absent" / "config.yaml"))
    monkeypatch.setattr(config, "_BUNDLED_PROJECTS", str(tmp_path / "absent" / "projects.yaml"))
    monkeypatch.delenv("LABKIT_VAULT_ROOT", raising=False)


def _local_registry(folder):
    reg = folder / config.LOCAL_REGISTRY
    reg.write_text('vault_root: "Lab notes"\nprojects:\n  P:\n    vault_dir: "."\n'
                   '    data_root: "Analysis"\n', encoding="utf-8")
    return reg


def test_a_local_registry_is_found_from_a_subfolder(tmp_path, monkeypatch, no_machine_registry):
    reg = _local_registry(tmp_path)
    sub = tmp_path / "Analysis" / "deep"
    sub.mkdir(parents=True)
    monkeypatch.chdir(sub)

    assert config.find_local_registry() == str(reg)
    cfg = config.load()
    assert cfg["_registry_path"] == str(reg)
    assert cfg["vault_root"] == str(tmp_path / "Lab notes")
    assert cfg["projects"]["P"]["data_root"] == str(tmp_path / "Analysis")


def test_a_local_registry_names_its_own_vault_root(tmp_path, monkeypatch, no_machine_registry):
    """The folder's registry describes the folder: a machine-wide vault root, from the
    user config or the environment, does not move its notes elsewhere."""
    user = tmp_path / "user.yaml"
    user.write_text(f"vault_root: {tmp_path / 'elsewhere'}\n", encoding="utf-8")
    monkeypatch.setattr(config, "_USER_CONFIG", str(user))
    monkeypatch.setenv("LABKIT_VAULT_ROOT", str(tmp_path / "env-vault"))
    _local_registry(tmp_path)
    monkeypatch.chdir(tmp_path)

    assert config.load()["vault_root"] == str(tmp_path / "Lab notes")
    # Passed by path, it is read the same way.
    os.chdir(os.path.dirname(str(tmp_path)))
    assert config.load(str(tmp_path / config.LOCAL_REGISTRY))["vault_root"] == \
        str(tmp_path / "Lab notes")


@pytest.fixture
def home(tmp_path, monkeypatch, no_machine_registry):
    """A home folder holding the user config and, beside it, a registry written with ~."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    (home / "config.yaml").write_text("vault_root: ~/notes\n", encoding="utf-8")
    (home / "projects.yaml").write_text(
        "projects:\n  DEMO:\n    vault_dir: Experiments\n    data_root: ~/data/demo\n"
        "    dashboard: ~/notes/Mission Control.md\n", encoding="utf-8")
    monkeypatch.setattr(config, "_USER_CONFIG", str(home / "config.yaml"))
    (tmp_path / "work").mkdir()
    monkeypatch.chdir(tmp_path / "work")
    return home


def test_a_home_path_in_the_machine_registry_is_expanded(tmp_path, home):
    """`data_root: "~/data/demo"`, as the setup guide has it, was joined as typed, and the
    scaffold made a folder named ~ in the working directory."""
    from labkit import scaffold
    res = scaffold.new("DEMO", "Pilot", exp_id="DEMO-pilot")
    assert os.listdir(tmp_path / "work") == []
    assert res["data_dir"] == str(home / "data" / "demo" / "DEMO-pilot" / "data")
    assert config.load()["projects"]["DEMO"]["dashboard"] == str(home / "notes" / "Mission Control.md")


def test_projects_file_may_start_with_a_tilde(home):
    (home / "projects.yaml").rename(home / "registry.yaml")
    (home / "config.yaml").write_text("vault_root: ~/notes\nprojects_file: ~/registry.yaml\n", encoding="utf-8")
    assert config.load()["_registry_path"] == str(home / "registry.yaml")


def test_an_explicit_registry_still_wins(tmp_path, monkeypatch, no_machine_registry):
    _local_registry(tmp_path)
    other = tmp_path / "other.yaml"
    other.write_text(f"vault_root: {tmp_path}\nprojects: {{}}\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert config.load(str(other))["_registry_path"] == str(other)


def test_no_registry_names_the_commands_that_make_one(tmp_path, monkeypatch,
                                                      no_machine_registry):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as err:
        config.load()
    said = str(err.value)
    assert "figtracer init" in said and config.LOCAL_REGISTRY in said
    assert "labkit init" not in said

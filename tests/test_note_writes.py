"""Every rewrite of a note goes through `figtools.notefile.edit_note`.

A note used to be opened for writing and filled in place, with no lock. Two commands at once on
one note lost each other's text, or, when one read it while the other had just emptied it, the
frontmatter and all the prose. The processes below are real ones, started together on one note.
"""
from __future__ import annotations

import json
import os
import re
import signal
import stat
import subprocess
import sys
import unicodedata
from pathlib import Path

import pytest

from figtracer import sync
from labkit import config, index_cmd, runs
from labkit.cli import main as labkit_main

ROOT = Path(__file__).resolve().parents[1]
NOTE = """---
experiment_id: EXP01
data_dir: {data_dir}
status: analysing
---

# EXP01

A sentence typed by hand.

# Log
"""


@pytest.fixture
def exp(tmp_path, monkeypatch):
    """A synthetic experiment EXP01: its note, its root and a projects.yaml, with the state
    folder and the user config in tmp_path for this process and those it starts."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("LABKIT_CONFIG", str(tmp_path / "config" / "config.yaml"))
    monkeypatch.setattr(config, "_USER_CONFIG", str(tmp_path / "config" / "config.yaml"))     # read at import
    monkeypatch.delenv("LABKIT_VAULT_ROOT", raising=False)
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    root = tmp_path / "data" / "EXP01"
    for sub in ("analysis", "data", "outputs"):
        (root / sub).mkdir(parents=True)
    note = tmp_path / "vault" / "Experiments" / "EXP01" / "EXP01.md"
    note.parent.mkdir(parents=True)
    note.write_text(NOTE.format(data_dir=root / "data"), encoding="utf-8")
    projects = tmp_path / "projects.yaml"
    projects.write_text(f"vault_root: {tmp_path / 'vault'}\nprojects:\n  SYN:\n"
                        f"    vault_dir: Experiments\n    data_root: {tmp_path / 'data'}\n", encoding="utf-8")
    return note, root, projects


def _at_once(*workers: tuple[str, str]) -> None:
    """Run each (imports, loop) in its own process, the loops started together; all must succeed."""
    procs = [subprocess.Popen([sys.executable, "-c", f"{imports}\nprint('ready', flush=True)\ninput()\n{loop}"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True) for imports, loop in workers]
    assert [p.stdout.readline() for p in procs] == ["ready\n"] * len(procs)
    for p in procs:
        p.stdin.write("\n")
        p.stdin.flush()
    errors = [p.communicate(timeout=120)[1] for p in procs]
    assert [p.returncode for p in procs] == [0] * len(procs), "\n".join(e[-600:] for e in errors)


def _intact(note: Path) -> str:
    """The note's text, its hand-written part checked and nothing left beside it."""
    text = note.read_text(encoding="utf-8")
    assert text.startswith("---\nexperiment_id: EXP01\n"), text[:200]
    assert text.count("A sentence typed by hand.") == 1
    assert [p.name for p in note.parent.iterdir()] == [note.name]
    return text


def test_two_place_commands_at_once_keep_every_figure(exp):
    note, _, projects = exp
    _at_once(*[("from figtracer import figsync",
                f"for i in range(30):\n    assert figsync.main(['place', '{who}_%d' % i, '--exp', 'EXP01',"
                f" '--note', 'EXP01.md', '--config', {str(projects)!r}, '-y']) == 0")
               for who in ("treated", "control")])
    want = {f"{who}_{i}" for who in ("treated", "control") for i in range(30)}
    assert set(re.findall(r"EXP01_(\w+)\.png", _intact(note))) == want


def test_the_three_packages_writing_one_note_at_once(exp):
    note, _, _ = exp
    _at_once(("from figtracer import sync\nfrom labkit import runs",
              f"for i in range(100):\n    sync.append_log({str(note)!r}, 'entry %d.' % i, None, None, [])\n"
              f"    runs.sync_note({str(note)!r}, [{{'run': 'R%d' % i}}])"),
             ("from figtools import embed",
              f"for i in range(100):\n"
              f"    embed.upsert_section({str(note)!r}, 'fig%d' % i, 'section %d.' % i)"))
    text = _intact(note)
    assert sorted(map(int, re.findall(r"entry (\d+)\.", text))) == list(range(100))
    assert sorted(map(int, re.findall(r"section (\d+)\.", text))) == list(range(100))
    assert re.findall(r"^\| (R\d+) ", text, re.M) == ["R99"]


def _while_waiting(monkeypatch, module, other):
    """OTHER happens after MODULE's command has started and before it holds the note's lock."""
    real = module.edit_note

    def late(*args, **kw):
        monkeypatch.setattr(module, "edit_note", real)
        other()
        return real(*args, **kw)
    monkeypatch.setattr(module, "edit_note", late)


def test_run_new_lists_a_run_made_while_it_waited(exp, monkeypatch, capsys):
    note, _, projects = exp

    def new(run):
        assert labkit_main(["run", "new", "--run", run, "--exp", "EXP01", "--config", str(projects)]) == 0
    _while_waiting(monkeypatch, runs, lambda: new("RUN2"))
    new("RUN1")
    text = _intact(note)
    assert "| RUN1 |" in text and "| RUN2 |" in text and "runs: 2\n" in text


def test_the_dashboard_lists_an_experiment_made_while_it_waited(exp, monkeypatch):
    note, _, projects = exp
    cfg = config.load(str(projects))
    cfg["projects"]["SYN"]["dashboard"] = "Dashboard.md"

    def other():
        folder = note.parent.parent / "EXP02"
        folder.mkdir()
        (folder / "EXP02.md").write_text(NOTE.replace("EXP01", "EXP02"), encoding="utf-8")
        index_cmd.rebuild("SYN", cfg)
    _while_waiting(monkeypatch, index_cmd, other)
    res = index_cmd.rebuild("SYN", cfg)
    assert res["n_experiments"] == 2
    assert "[[EXP02]]" in Path(res["dashboard"]).read_text(encoding="utf-8")


def test_a_full_disk_leaves_the_note_as_it_was(exp):
    """RLIMIT_FSIZE stands in for the full disk: a write past it fails."""
    note, _, _ = exp
    note.write_text(note.read_text(encoding="utf-8") + "a line of prose\n" * 2000, encoding="utf-8")
    before = note.read_bytes()
    code = ("import resource, signal\nfrom figtracer import sync\n"
            "signal.signal(signal.SIGXFSZ, signal.SIG_IGN)\n"
            "resource.setrlimit(resource.RLIMIT_FSIZE, (4096, resource.RLIM_INFINITY))\n"
            f"sync.append_log({str(note)!r}, 'now', None, None, [])")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert "File too large" in r.stderr
    assert note.read_bytes() == before
    _intact(note)


def test_a_link_newlines_and_mode_are_kept(exp, tmp_path):
    note, _, _ = exp
    note.write_bytes(note.read_bytes().replace(b"\n", b"\r\n"))
    note.chmod(0o640)
    link = tmp_path / "link.md"
    link.symlink_to(note)
    sync.append_log(str(link), "2026-01-02", None, "CD4⁺ counted", [])
    assert link.is_symlink()
    raw = note.read_bytes()
    assert raw.endswith("- CD4⁺ counted\r\n".encode())
    assert raw.count(b"\n") == raw.count(b"\r\n")
    assert stat.S_IMODE(note.stat().st_mode) == 0o640


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS file metadata")
def test_the_creation_date_and_finder_tags_are_kept(exp):
    note, _, _ = exp
    os.utime(note, (1.6e9, 1.6e9))               # moves the creation date back as well
    subprocess.run(["xattr", "-w", "com.apple.metadata:_kMDItemUserTags", "tag", str(note)], check=True)
    sync.append_log(str(note), "2026-01-02", None, None, [])
    assert note.stat().st_birthtime == 1.6e9
    assert note.stat().st_mtime > 1.7e9
    assert "_kMDItemUserTags" in subprocess.run(["xattr", str(note)], capture_output=True, text=True).stdout


def test_what_a_killed_command_left_goes_with_the_next_write(exp):
    note, _, _ = exp
    before = note.read_bytes()
    code = ("import os, signal\nfrom figtools import notefile\nfrom figtracer import sync\n"
            "notefile.os.fsync = lambda fd: os.kill(os.getpid(), signal.SIGKILL)\n"
            f"sync.append_log({str(note)!r}, 'now', None, None, [])")
    for _ in range(2):
        assert subprocess.run([sys.executable, "-c", code]).returncode == -signal.SIGKILL
        assert note.read_bytes() == before
    sync.append_log(str(note), "2026-01-02", None, None, [])
    _intact(note)


def test_one_note_has_one_lock_however_its_path_is_spelled(exp, tmp_path):
    """A Mac's disk finds a note under another letter case or Unicode form of its name."""
    from figtools.notefile import edit_note
    note, _, _ = exp
    for name in ("EXP01 データ.md", "exp01 データ.md", unicodedata.normalize("NFD", "EXP01 データ.md")):
        edit_note(str(note.with_name(name)), lambda text: text + "added\n", create=True)
    assert len(list((tmp_path / "state" / "figtracer" / "note-locks").iterdir())) == 1


def test_without_a_lock_the_note_is_left_alone_and_new_carries_on(exp, tmp_path, capsys):
    note, _, projects = exp
    before = note.read_bytes()
    (tmp_path / "state").write_text("not a folder", encoding="utf-8")
    with pytest.raises(SystemExit, match=r"EXP01\.md was not written: no lock could be taken in .*note-locks"):
        sync.append_log(str(note), "2026-01-02", None, None, [])
    assert note.read_bytes() == before
    # The dashboard comes last in `new`: the experiment is there, so its failure is reported.
    projects.write_text(projects.read_text(encoding="utf-8") + "    dashboard: Dashboard.md\n", encoding="utf-8")
    assert labkit_main(["new", "--project", "SYN", "--id", "EXP02", "--config", str(projects), "treated"]) == 0
    out, err = capsys.readouterr()
    assert Path(json.loads(out)["note"]).is_file()
    assert "the project dashboard was not rebuilt: NotWritten: " in err


def test_an_edit_made_in_another_program_meanwhile_is_kept(exp):
    """The lock does not hold Obsidian back: a note that changed since it was read is read again."""
    from figtools.notefile import edit_note
    note, _, _ = exp
    typed = []

    def edit(text):
        if not typed:
            typed.append(1)
            note.write_text(text + "typed meanwhile\n", encoding="utf-8")
        return text + "added\n"
    edit_note(str(note), edit)
    assert _intact(note).endswith("# Log\ntyped meanwhile\nadded\n")


def test_a_note_that_reads_as_empty_but_is_not_is_never_written(exp, monkeypatch):
    from figtools import notefile
    note, _, _ = exp
    before = note.read_bytes()
    monkeypatch.setattr(notefile, "_read", lambda path: b"")
    monkeypatch.setattr(notefile.time, "sleep", lambda s: None)
    with pytest.raises(SystemExit, match="could not be read"):
        runs.sync_note(str(note), [])
    assert note.read_bytes() == before


def test_a_write_protected_note_is_refused(exp):
    note, _, _ = exp
    note.chmod(0o444)
    if os.access(note, os.W_OK):
        pytest.skip("running as a user no mode bit holds back")
    with pytest.raises(PermissionError):
        sync.append_log(str(note), "2026-01-02", None, None, [])
    _intact(note)

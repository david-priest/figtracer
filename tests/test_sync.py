"""Core close-the-loop behavior for ``figtracer sync``.

A single experiment spans several notes sharing one `experiment_id` (the hub + per-lineage
notes like `<eid> — Tube 1 (T cell).md`). `_canonical` must always return the hub, whatever
order the notes arrive in, so `sync` and Mission Control act on the right file. (This is the
dedup that kept per-lineage notes from showing up as extra Mission Control rows.)

Three hub signals, in preference order — pinned here because BOTH the current scaffold
(folder note + `role: hub`) and every pre-existing experiment (legacy `<eid>.md`) must resolve:
  1. `role: hub` frontmatter   2. folder note (stem == folder)   3. legacy `<eid>.md`

The commit takes the experiment's own files and no others, and is held back when notecheck
reported a number or could not run.
"""
import os
import subprocess

import pytest

from figtracer import sync
from labkit import config as lkconfig


def _note(eid, path, role=None):
    # _canonical looks at experiment_id + _note (+ optional role); stand-in for a real note.
    fm = {"experiment_id": eid, "_note": path}
    if role:
        fm["role"] = role
    return fm


def test_prefers_hub_note_regardless_of_input_order():
    hub = _note("DEMO-1", "/vault/DEMO-1/DEMO-1.md")
    lineage = _note("DEMO-1", "/vault/DEMO-1/DEMO-1 — Tube 1 (T cell).md")
    assert sync._canonical([lineage, hub], "DEMO-1") is hub
    assert sync._canonical([hub, lineage], "DEMO-1") is hub


def test_filters_to_the_requested_experiment():
    a = _note("DEMO-1", "/vault/DEMO-1/DEMO-1.md")
    b = _note("DEMO-2", "/vault/DEMO-2/DEMO-2.md")
    assert sync._canonical([a, b], "DEMO-2") is b


def test_falls_back_to_first_note_when_no_hub_present():
    l1 = _note("DEMO-1", "/vault/DEMO-1/DEMO-1 — Tube 1.md")
    l2 = _note("DEMO-1", "/vault/DEMO-1/DEMO-1 — Tube 2.md")
    # No hub signal at all, so the stable sort leaves original order -> first wins.
    assert sync._canonical([l1, l2], "DEMO-1") is l1


# ── the folder-note scaffold (what `figtracer new` writes now) ───────────────────
def test_prefers_the_folder_note_as_hub():
    # hub stem == its folder, so Obsidian opens it when you click the folder
    hub = _note("DEMO-1", "/vault/DEMO-1 my-experiment/DEMO-1 my-experiment.md")
    lineage = _note("DEMO-1", "/vault/DEMO-1 my-experiment/DEMO-1 — Tube 1 (T cell).md")
    assert sync._canonical([lineage, hub], "DEMO-1") is hub
    assert sync._canonical([hub, lineage], "DEMO-1") is hub


def test_role_hub_frontmatter_wins_regardless_of_filename():
    # the point of the marker: the hub can be renamed to anything and still resolve
    hub = _note("DEMO-1", "/vault/DEMO-1 my-experiment/Some Readable Title.md", role="hub")
    folder_note = _note("DEMO-1", "/vault/DEMO-1 my-experiment/DEMO-1 my-experiment.md")
    legacy = _note("DEMO-1", "/vault/DEMO-1 my-experiment/DEMO-1.md")
    assert sync._canonical([folder_note, legacy, hub], "DEMO-1") is hub


def test_legacy_eid_hub_still_resolves():
    # pre-existing experiments (hub == <eid>.md, no marker, folder has a slug) must keep working
    hub = _note("DEMO-1", "/vault/DEMO-1 my-experiment/DEMO-1.md")
    lineage = _note("DEMO-1", "/vault/DEMO-1 my-experiment/DEMO-1 — Tube 2 (B cell).md")
    assert sync._canonical([lineage, hub], "DEMO-1") is hub


def _git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def _repo(tmp_path):
    repo = tmp_path / "experiment"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "figtracer-tests@example.invalid")
    _git(repo, "config", "user.name", "figtracer tests")
    (repo / "analysis.qmd").write_text("initial\n")
    _git(repo, "add", "analysis.qmd")
    _git(repo, "commit", "-m", "initial")
    return repo


def test_commit_data_dir_commits_staged_work(tmp_path):
    repo = _repo(tmp_path)
    old_head = _git(repo, "rev-parse", "--short", "HEAD")
    (repo / "analysis.qmd").write_text("updated\n")

    head, committed = sync.commit_data_dir(str(repo), "sync DEMO-1")

    assert committed is True
    assert head != old_head
    assert _git(repo, "status", "--porcelain") == ""


def test_commit_data_dir_clean_tree_uses_current_head(tmp_path):
    repo = _repo(tmp_path)
    old_head = _git(repo, "rev-parse", "--short", "HEAD")

    head, committed = sync.commit_data_dir(str(repo), "sync DEMO-1")

    assert committed is False
    assert head == old_head


def test_commit_data_dir_rejected_commit_never_returns_stale_head(tmp_path):
    repo = _repo(tmp_path)
    old_head = _git(repo, "rev-parse", "--short", "HEAD")
    (repo / "analysis.qmd").write_text("updated\n")
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\necho 'test rejection' >&2\nexit 1\n")
    hook.chmod(hook.stat().st_mode | 0o111)

    with pytest.raises(sync.GitSyncError, match="git commit failed: test rejection"):
        sync.commit_data_dir(str(repo), "sync DEMO-1")

    assert _git(repo, "rev-parse", "--short", "HEAD") == old_head
    assert _git(repo, "diff", "--cached", "--name-only") == "analysis.qmd"


# --- one experiment's commit in a repository several experiments share ----------------

def _committed(repo):
    return set(_git(repo, "show", "--name-only", "--format=", "HEAD").splitlines())


def _shared(tmp_path, monkeypatch, note="Treated cells were 12.5 percent.", keys=""):
    """EXP01 and EXP02 in one repository, laid out as `figtracer new` does, with unfinished
    work in both; EXP01's note in a vault outside it. The registry is known only by --config."""
    monkeypatch.setattr(lkconfig, "_USER_CONFIG", str(tmp_path / "absent" / "config.yaml"))
    monkeypatch.setattr(lkconfig, "_BUNDLED_PROJECTS", str(tmp_path / "absent" / "projects.yaml"))
    monkeypatch.delenv("LABKIT_VAULT_ROOT", raising=False)
    monkeypatch.chdir(tmp_path)
    repo = _repo(tmp_path)
    for exp in ("EXP01", "EXP02"):
        for sub in ("data", "analysis", "outputs"):
            (repo / exp / sub).mkdir(parents=True)
        (repo / exp / "analysis" / f"{exp}.qmd").write_text("first draft\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "two experiments")
    (repo / "EXP01" / "data" / "counts.csv").write_text("D1,3\n")
    (repo / "EXP01" / "outputs" / "fractions.csv").write_text("group,percent\ntreated,12.5\n")
    (repo / "EXP01" / "analysis" / "EXP01.qmd").write_text("```{r}\n#| label: a\n```\n")
    (repo / "EXP02" / "analysis" / "EXP02.qmd").write_text("half an edit\n")
    (repo / "EXP02" / "notes.txt").write_text("not added yet\n")
    hub = tmp_path / "vault" / "Experiments" / "EXP01" / "EXP01.md"
    hub.parent.mkdir(parents=True)
    hub.write_text(f"---\nexperiment_id: EXP01\nrole: hub\ndata_dir: {repo}/EXP01/data\n"
                   f"analysis_qmd: {repo}/EXP01/analysis/EXP01.qmd\nexports_dir: {repo}/EXP01/outputs\n"
                   f"{keys}---\n\n# Results\n\n{note}\n")
    (tmp_path / "alt.yaml").write_text(f"vault_root: {tmp_path}/vault\nprojects:\n  SYN:\n"
                                       f"    vault_dir: Experiments\n    data_root: {repo}\n")
    return repo, hub


def _sync(tmp_path, *flags):
    return sync.main(["--exp", "EXP01", "--config", str(tmp_path / "alt.yaml"), "--no-index", *flags])


def test_commit_data_dir_leaves_the_rest_of_the_repository_alone(tmp_path, monkeypatch):
    repo, _hub = _shared(tmp_path, monkeypatch)
    _git(repo, "add", "EXP02/notes.txt")          # staged by another session

    sync.commit_data_dir(str(repo / "EXP01" / "data"), "sync EXP01")

    assert _committed(repo) == {"EXP01/data/counts.csv"}
    assert _git(repo, "diff", "--cached", "--name-only") == "EXP02/notes.txt"


def test_sync_commits_the_experiment_and_counts_the_changes_elsewhere(tmp_path, monkeypatch, capsys):
    repo, hub = _shared(tmp_path, monkeypatch)
    before = _git(repo, "rev-parse", "HEAD")

    assert _sync(tmp_path) == 0
    out = capsys.readouterr().out
    assert "3 changed file(s) in:" in out and f"          {repo}/EXP01\n" in out
    assert "2 other change(s) in the repository left alone: outside EXP01's paths" in out
    assert _git(repo, "rev-parse", "HEAD") == before

    assert _sync(tmp_path, "-y") == 0
    assert "2 other change(s) in the repository left alone: outside EXP01's paths" in capsys.readouterr().out
    assert _committed(repo) == {"EXP01/data/counts.csv", "EXP01/outputs/fractions.csv",
                                "EXP01/analysis/EXP01.qmd"}
    assert _git(repo, "status", "--porcelain", "-uall").split() == [
        "M", "EXP02/analysis/EXP02.qmd", "??", "EXP02/notes.txt"]
    assert f"git_commit: {_git(repo, 'rev-parse', '--short', 'HEAD')}" in hub.read_text()


def test_commit_paths_takes_what_lies_outside_the_folder_in_the_same_repository(tmp_path):
    """data_dir is the experiment's folder itself; its notebook, outputs and note are elsewhere
    in the repository. A folder git ignores and one outside the repository are left out, and an
    empty data folder is no error."""
    repo = _repo(tmp_path)
    for sub in ("EXP01", "analysis", "renders", "notes/EXP01", "ignored"):
        (repo / sub).mkdir(parents=True)
    (repo / ".git" / "info" / "exclude").write_text("ignored/\n")
    for name in ("analysis/EXP01 [v2].qmd", "analysis/EXP02.qmd", "notes/EXP01/EXP01.md",
                 "renders/a.csv", "ignored/b.csv"):
        (repo / name).write_text("text\n")
    elsewhere = [repo / "analysis" / "EXP01 [v2].qmd", repo / "notes" / "EXP01", repo / "ignored", tmp_path]

    paths = sync.commit_paths(str(repo / "EXP01"), str(repo / "renders"),
                              [*map(str, elsewhere), "(no qmd yet)", None])
    assert paths == [str(repo / p) for p in ("EXP01", "renders", "analysis/EXP01 [v2].qmd", "notes/EXP01")]
    assert sync.commit_data_dir(str(repo / "EXP01"), "sync EXP01", paths)[1] is True
    assert _committed(repo) == {"analysis/EXP01 [v2].qmd", "notes/EXP01/EXP01.md", "renders/a.csv"}

    assert sync.commit_paths(str(repo), None, []) == [str(repo)]


@pytest.mark.parametrize("spelled_otherwise", ["in the note", "in git"])
def test_sync_commits_a_folder_whose_letter_case_differs(tmp_path, monkeypatch, capsys, spelled_otherwise):
    """A folder renamed only in letter case, on a disk that ignores case: the note or git's index
    keeps the old spelling."""
    repo, hub = _shared(tmp_path, monkeypatch)
    if not (repo / "exp01").exists():
        pytest.skip("the disk tells upper from lower case")
    if spelled_otherwise == "in git":
        _git(repo, "mv", "EXP01", "moving")
        _git(repo, "mv", "moving", "exp01")
        _git(repo, "commit", "-m", "renamed")
        (repo / "exp01").rename(repo / "EXP01")
    else:
        hub.write_text(hub.read_text().replace(f"{repo}/EXP01/", f"{repo.parent}/Experiment/exp01/"))

    assert _sync(tmp_path, "-y") == 0
    assert "2 other change(s) in the repository left alone" in capsys.readouterr().out
    assert {p.lower() for p in _committed(repo)} == {
        "exp01/data/counts.csv", "exp01/outputs/fractions.csv", "exp01/analysis/exp01.qmd"}


def test_commit_paths_takes_the_folder_above_data(tmp_path):
    repo = _repo(tmp_path)
    for sub in ("EXP01/data", "EXP01/analysis/outputs", "EXP02/data", "EXP02/outputs"):
        (repo / sub).mkdir(parents=True)
    one, two = repo / "EXP01", repo / "EXP02"

    assert sync.commit_paths(str(one / "data"), str(one / "analysis" / "outputs"), []) == [str(one)]
    assert sync.commit_paths(str(two / "data"), None, []) == [str(two)]       # the note names no exports_dir
    assert sync.commit_paths(str(one / "data"), str(repo / "outputs" / "EXP01"), []) == [str(one / "data")]


def test_sync_leaves_the_notebook_of_an_experiment_in_the_same_folder(tmp_path, monkeypatch, capsys):
    repo, hub = _shared(tmp_path, monkeypatch)
    (repo / "EXP01" / "session.log").write_text("── [a] ──\n")
    (repo / "EXP01" / "analysis" / "EXP03.qmd").write_text("half an edit\n")
    other = hub.parent.parent / "EXP03" / "EXP03.md"
    other.parent.mkdir()
    other.write_text(f"---\nexperiment_id: EXP03\nanalysis_qmd: {repo}/EXP01/analysis/EXP03.qmd\n---\n")

    assert _sync(tmp_path, "-y") == 0
    out = capsys.readouterr().out
    assert "3 other change(s) in the repository left alone: outside EXP01's paths" in out
    assert "          EXP01/analysis/EXP03.qmd\n" in out
    assert {p for p in _committed(repo) if "console" not in p} == {
        "EXP01/data/counts.csv", "EXP01/outputs/fractions.csv", "EXP01/analysis/EXP01.qmd", "EXP01/session.log"}


def test_sync_commits_the_session_log_and_the_object_registry(tmp_path, monkeypatch, capsys):
    """A data folder of another name: only it, the outputs and the notebook went in, and the log that notecheck reads
    the numbers from stayed uncommitted. `data scan` writes the registry at the top of the repository."""
    repo, hub = _shared(tmp_path, monkeypatch)
    hub.write_text(hub.read_text().replace("EXP01/data", "EXP01/raw"))
    for path in ("EXP01/raw/counts.csv", "EXP01/session.log", "EXP01/protocol/protocol.yaml",
                 "figtracer-objects.yml", ".figtracer/OBJECTS.jsonl"):
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text("a: 1\n")

    assert _sync(tmp_path, "-y") == 0
    assert {p for p in _committed(repo) if "console" not in p} == {
        "EXP01/raw/counts.csv", "EXP01/outputs/fractions.csv", "EXP01/analysis/EXP01.qmd", "EXP01/session.log",
        "figtracer-objects.yml", ".figtracer/OBJECTS.jsonl"}
    assert "          EXP01/protocol/protocol.yaml\n" in capsys.readouterr().out         # named, for the owner to commit


@pytest.mark.parametrize("keys, reason", [
    ("notecheck_also: [EXP01-old]\n", "no experiment note with experiment_id 'EXP01-old'"),
    ("analysis_qmd: /absent/EXP01.qmd\n", "analysis_qmd in its note's frontmatter names a path"),
])
def test_sync_does_not_commit_when_notecheck_cannot_run(tmp_path, monkeypatch, capsys, keys, reason):
    repo, hub = _shared(tmp_path, monkeypatch, keys=keys)
    before = _git(repo, "rev-parse", "HEAD")

    assert _sync(tmp_path, "-y") == 1
    out, err = capsys.readouterr()
    assert reason in out and "BLOCKED — notecheck could not run" in out
    assert "the commit is blocked (step 3) — exit 1" in err
    assert _git(repo, "rev-parse", "HEAD") == before and "git_commit" not in hub.read_text()

    assert _sync(tmp_path, "-y", "--allow-note-drift") == 0
    assert _git(repo, "rev-parse", "HEAD") != before


def test_sync_exits_1_when_an_unsourced_number_blocks_the_commit(tmp_path, monkeypatch, capsys):
    """The registry given with --config is the one notecheck reads, so the number is looked up."""
    repo, _hub = _shared(tmp_path, monkeypatch, note="Treated cells were 41.7 percent.")
    before = _git(repo, "rev-parse", "HEAD")

    assert _sync(tmp_path, "-y") == 1
    assert "BLOCKED — 1 unsourced number(s) in the note" in capsys.readouterr().out
    assert _git(repo, "rev-parse", "HEAD") == before

    (repo / ".git").rename(repo / "no repository")        # no commit to hold back
    assert _sync(tmp_path, "-y") == 0
    out = capsys.readouterr().out
    assert "1 number(s) not in the current outputs" in out and "not a git repo" in out and "BLOCKED" not in out


def test_sync_stops_when_git_cannot_read_the_repository(tmp_path, monkeypatch, capsys):
    """Unread changes must not pass for no changes, with the old commit stamped into the note."""
    repo, hub = _shared(tmp_path, monkeypatch)
    (repo / ".git" / "index").write_bytes(b"not an index")

    assert _sync(tmp_path, "-y") == 1
    assert "git status failed" in capsys.readouterr().out and "git_commit" not in hub.read_text()


# --- console log snapshot ---------------------------------------------------------

def test_console_snapshot_writes_a_stable_and_a_dated_copy(tmp_path):
    """The stable copy is what tooling reads; it cannot be out of date.

    The dated copies accumulate and go stale exactly the way session.log's older
    blocks do, which is why they live in their own subfolder and nothing sources
    numbers from them.
    """
    root = tmp_path / "EXP01"
    out = root / "outputs"
    out.mkdir(parents=True)
    (root / "session.log").write_text(
        "# ── Session log 2026-01-01 10:00:00 ── #\nold 910\n"
        "# ── Session log 2026-02-02 11:00:00 ── #\n── [a] ──\nnew 650\n",
        encoding="utf-8")

    snap = sync.snapshot_console_log(str(out), "EXP01", "2026-02-02")
    assert snap["stamp"] == "2026-02-02 11:00:00" and snap["chunks"] == 1
    body = open(snap["current"], encoding="utf-8").read()
    assert "650" in body and "910" not in body, "only the CURRENT run is snapshotted"
    assert os.path.basename(snap["current"]) == "EXP01_console.log"
    assert "console-logs" in snap["dated"] and os.path.isfile(snap["dated"])
    assert "OVERWRITTEN" in body, "the file must say which copy is authoritative"


def test_console_snapshot_is_a_noop_without_a_session_log(tmp_path):
    out = tmp_path / "EXP01" / "outputs"
    out.mkdir(parents=True)
    assert sync.snapshot_console_log(str(out), "EXP01", "2026-02-02") is None


def test_console_snapshot_plans_without_writing_when_not_executing(tmp_path):
    root = tmp_path / "EXP01"
    out = root / "outputs"
    out.mkdir(parents=True)
    (root / "session.log").write_text(
        "# ── Session log 2026-02-02 11:00:00 ── #\nx 1\n", encoding="utf-8")
    snap = sync.snapshot_console_log(str(out), "EXP01", "2026-02-02", execute=False)
    assert snap is not None and not os.path.exists(snap["current"])

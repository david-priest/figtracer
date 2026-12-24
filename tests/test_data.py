"""figtracer/data.py — the scan/status/bless/trash shell.

Exercises the dry-run-by-default contract, lockfile round-trip, and — most importantly —
that ``trash`` moves a file to the Trash / renames it aside and NEVER calls ``rm`` and
NEVER touches a canonical object.
"""
import os

import pytest

from figtracer import data
from figtracer import objects as O


def _obj(d, name, data_bytes):
    p = os.path.join(d, name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as fh:
        fh.write(data_bytes)
    return p


def _lock_path(d):
    return os.path.join(d, O.LOCKFILE_NAME)


# ── scan ────────────────────────────────────────────────────────────────────────
def test_scan_dry_run_writes_nothing(tmp_path, capsys):
    d = str(tmp_path)
    _obj(d, "sceHI1_tube1.RData", b"aaa")
    rc = data.main(["scan", "--dir", d])
    assert rc == 0
    out = capsys.readouterr().out
    assert "DRY RUN" in out
    assert not os.path.exists(_lock_path(d))


def test_scan_execute_writes_lockfile(tmp_path):
    d = str(tmp_path)
    _obj(d, "sceHI1_tube1.RData", b"aaa")
    _obj(d, "sub/sceHI1_CD4.rds", b"bbbb")
    rc = data.main(["scan", "--dir", d, "-y"])
    assert rc == 0
    assert os.path.isfile(_lock_path(d))
    lock = O.load_lockfile(_lock_path(d))
    assert set(lock["objects"]) == {"sceHI1_tube1", "sceHI1_CD4"}
    # hash cache persisted
    assert os.path.isfile(os.path.join(d, O.HASH_CACHE))


def test_scan_is_idempotent(tmp_path):
    d = str(tmp_path)
    _obj(d, "obj.qs2", b"zzz")
    data.main(["scan", "--dir", d, "-y"])
    first = open(_lock_path(d)).read()
    data.main(["scan", "--dir", d, "-y"])
    second = open(_lock_path(d)).read()
    assert first == second


def test_scan_flags_near_dups_on_disk(tmp_path, capsys):
    d = str(tmp_path)
    _obj(d, "sceHI2_clustered.RData", b"x" * 1000)
    _obj(d, "sceHI2_clustered all Ig.RData", b"y" * 1001)
    data.main(["scan", "--dir", d])
    out = capsys.readouterr().out
    assert "NEAR (review)" in out


# ── one lockfile, several experiments ─────────────────────────────────────────────
@pytest.fixture
def project(tmp_path, monkeypatch):
    """A repository with two experiments. EXP01 is scanned; one object of its near-duplicate
    pair is blessed and noted, and an older copy of the other is trashed."""
    monkeypatch.setattr(data, "_git_toplevel", lambda path: str(tmp_path))
    monkeypatch.setattr(data.shutil, "which", lambda name: None)
    a, b = tmp_path / "EXP01", tmp_path / "EXP02"
    _obj(str(a), "sce_treated.qs2", b"x" * 1000)
    _obj(str(a), "sce_treated all.qs2", b"y" * 1001)
    _obj(str(a), "sce_control.qs2", b"c" * 500)
    _obj(str(a), "sce_control old.qs2", b"d" * 501)
    _obj(str(b), "sce_treated.qs2", b"z" * 1000)            # the same name and size as EXP01's
    assert data.main(["scan", "--dir", str(a), "-y"]) == 0
    assert data.main(["bless", "sce_treated all", "--dir", str(a), "-y"]) == 0
    assert data.main(["trash", "sce_control old", "--dir", str(a), "-y"]) == 0
    lock = O.load_lockfile(_lock_path(str(tmp_path)))
    lock["experiment_id"] = "EXP01"
    lock["objects"]["sce_treated all"]["notes"] = "final"
    O.dump_lockfile(lock, _lock_path(str(tmp_path)))
    return tmp_path


def _read(project):
    return O.load_lockfile(_lock_path(str(project)))


def test_scan_leaves_the_other_experiments_entries(project, capsys):
    """The lockfile sits at the top of the repository, and a scan wrote it from its own folder
    alone: the other experiments' objects, blessings, notes and resolutions were gone."""
    before = _read(project)
    capsys.readouterr()
    assert data.main(["scan", "--dir", str(project / "EXP02"), "-y"]) == 0
    after = _read(project)
    assert {n: after["objects"].get(n) for n in before["objects"]} == before["objects"]
    assert (after["duplicates"], after["experiment_id"]) == (before["duplicates"], "EXP01")
    assert [r["path"] for n, r in after["objects"].items() if n not in before["objects"]] == \
        [os.path.join("EXP02", "sce_treated.qs2")]
    assert "(3 outside the scan root, kept as recorded)" in capsys.readouterr().out

    for name in ("EXP01", "EXP02"):                          # scanning either again changes no object
        assert data.main(["scan", "--dir", str(project / name), "-y"]) == 0
        assert _read(project)["objects"] == after["objects"]


def test_scan_drops_what_is_gone_from_its_own_folder(project):
    data.main(["scan", "--dir", str(project / "EXP02"), "-y"])
    os.remove(project / "EXP01" / "sce_control.qs2")
    os.symlink(project / "EXP01", project / "link")          # the same folder under another name
    data.main(["scan", "--dir", str(project / "link"), "-y"])
    objects = _read(project)["objects"].values()
    assert len(objects) == 3 and not any(r["path"].endswith("sce_control.qs2") for r in objects)


def test_an_object_moved_between_experiments_keeps_its_blessing_and_a_copy_does_not(project):
    source, target = project / "EXP01" / "sce_treated all.qs2", project / "EXP02" / "sce_treated all.qs2"
    target.write_bytes(source.read_bytes())
    data.main(["scan", "--dir", str(project / "EXP02"), "-y"])
    blessed = {r["path"]: r["canonical"] for r in _read(project)["objects"].values()}
    assert blessed[os.path.join("EXP01", source.name)] and not blessed[os.path.join("EXP02", source.name)]

    os.remove(target)
    data.main(["scan", "--dir", str(project / "EXP02"), "-y"])
    os.rename(source, target)
    data.main(["scan", "--dir", str(project / "EXP02"), "-y"])
    blessed = {r["path"]: r["canonical"] for r in _read(project)["objects"].values()}
    assert blessed[os.path.join("EXP02", source.name)] and os.path.join("EXP01", source.name) not in blessed


def test_bless_and_trash_look_only_in_the_folder_asked_for(project, capsys):
    """Both experiments have an sce_treated.qs2, and EXP01's holds the plain name."""
    data.main(["scan", "--dir", str(project / "EXP02"), "-y"])
    before = _read(project)
    name = next(n for n, r in before["objects"].items() if r["path"].startswith("EXP02"))
    assert name != "sce_treated" and "sce_treated" in before["objects"]
    capsys.readouterr()
    for command in ("bless", "trash"):
        assert data.main([command, "sce_treated", "--dir", str(project / "EXP02"), "-y"]) == 1
        assert f"objects there: {name} (" in capsys.readouterr().err
    assert _read(project) == before and (project / "EXP01" / "sce_treated.qs2").is_file()

    assert data.main(["bless", name, "--dir", str(project / "EXP02"), "-y"]) == 0
    assert data.main(["trash", "sce_treated", "--dir", str(project / "EXP01"), "-y"]) == 0
    objects = _read(project)["objects"]
    assert objects[name]["canonical"] and "sce_treated" not in objects
    assert (project / "EXP02" / "sce_treated.qs2").is_file()


def test_an_exact_copy_is_reported_beside_a_near_group_across_experiments(project, capsys):
    """The near group held the same hash, and the exact group was taken for a part of it."""
    data.main(["scan", "--dir", str(project), "-y"])
    source = project / "EXP02" / "sce_treated.qs2"
    source.with_name("sce_treated copy.qs2").write_bytes(source.read_bytes())
    capsys.readouterr()
    data.main(["scan", "--dir", str(project / "EXP02"), "-y"])
    assert "EXACT (identical bytes)" in capsys.readouterr().out
    exact = [g for g in _read(project)["duplicates"] if g["kind"] == "exact"]
    assert [sorted(os.path.basename(p) for p in g["paths"]) for g in exact] == [["sce_treated copy.qs2", "sce_treated.qs2"]]


def test_bless_by_experiment_finds_an_object_beside_its_data_folder(project, monkeypatch, capsys):
    """`figtracer new` names EXP03/data as the data_dir, for inputs; derived objects are saved in EXP03/analysis."""
    _obj(str(project / "EXP03" / "analysis"), "sce_merged.qs2", b"m" * 700)
    (project / "EXP03" / "data").mkdir()
    data.main(["scan", "--dir", str(project), "-y"])
    monkeypatch.setattr("figtracer.sync.resolve", lambda cfg, exp: {"experiment_id": exp, "data_dir": str(project / exp / "data")})
    monkeypatch.setattr("labkit.config.load", lambda path=None: {})
    assert data.main(["bless", "sce_merged", "--exp", "EXP03", "-y"]) == 0, capsys.readouterr().err
    assert _read(project)["objects"]["sce_merged"]["canonical"]
    assert data.main(["bless", "sce_control", "--exp", "EXP03", "-y"]) == 1            # EXP01's


def test_an_object_blessed_while_a_scan_hashes_stays_blessed(project, monkeypatch):
    """Hashing takes minutes on large objects, and the lockfile is written after it."""
    real = data.build_fs_records

    def hashing(*args, **kwargs):
        monkeypatch.setattr(data, "build_fs_records", real)
        assert data.main(["bless", "sce_control", "--dir", str(project), "-y"]) == 0
        return real(*args, **kwargs)
    monkeypatch.setattr(data, "build_fs_records", hashing)
    data.main(["scan", "--dir", str(project / "EXP01"), "-y"])
    assert _read(project)["objects"]["sce_control"]["canonical"]


def test_a_group_across_experiments_loses_the_member_that_was_saved_again(project):
    data.main(["scan", "--dir", str(project), "-y"])                       # finds the group across both
    group = next(g for g in _read(project)["duplicates"] if "sce_treated all" in g["names"])
    assert os.path.join("EXP02", "sce_treated.qs2") in group["paths"] and len(group["paths"]) == 3
    data.main(["bless", "sce_treated all", "--dir", str(project), "-y"])
    _obj(str(project / "EXP02"), "sce_treated.qs2", b"z" * 5000)
    data.main(["scan", "--dir", str(project / "EXP02"), "-y"])
    lock = _read(project)
    after = next(g for g in lock["duplicates"] if "sce_treated all" in g["names"])
    assert after["paths"] == [p for p in group["paths"] if p.startswith("EXP01")]
    assert after["resolution"] == lock["objects"]["sce_treated all"]["hash"]


@pytest.mark.parametrize("broken", ["notes: final: IgM merge", "<<<<<<< HEAD", "saved_at: 2026-11-31"])
@pytest.mark.parametrize("command", [["scan"], ["status"], ["bless", "obj"], ["trash", "obj"]])
def test_a_lockfile_that_cannot_be_read_stops_the_command(tmp_path, capsys, command, broken):
    """A colon in a note typed by hand, or conflict markers, made the registry read as empty,
    and the next scan wrote it so."""
    d = str(tmp_path)
    _obj(d, "obj.qs2", b"x" * 10)
    data.main(["scan", "--dir", d, "-y"])
    text = open(_lock_path(d)).read().replace("    canonical: false\n", f"    canonical: true\n    {broken}\n")
    with open(_lock_path(d), "w") as fh:
        fh.write(text)
    with pytest.raises(SystemExit) as stop:
        data.main([*command, "--dir", d, *([] if command == ["status"] else ["-y"])])
    assert _lock_path(d) in str(stop.value) and "nothing was written" in str(stop.value)
    assert open(_lock_path(d)).read() == text and os.path.isfile(os.path.join(d, "obj.qs2"))


# ── status ────────────────────────────────────────────────────────────────────
def test_status_requires_lockfile(tmp_path, capsys):
    rc = data.main(["status", "--dir", str(tmp_path)])
    assert rc == 1


def test_status_renders_objects(tmp_path, capsys):
    d = str(tmp_path)
    _obj(d, "sceHI1_tube1.RData", b"aaa")
    data.main(["scan", "--dir", d, "-y"])
    capsys.readouterr()
    rc = data.main(["status", "--dir", d])
    assert rc == 0
    out = capsys.readouterr().out
    assert "sceHI1_tube1" in out
    assert "Duplicate groups" in out


# ── bless ───────────────────────────────────────────────────────────────────────
def test_bless_marks_canonical_and_resolves_group(tmp_path):
    d = str(tmp_path)
    _obj(d, "sceHI2_clustered.RData", b"x" * 1000)
    _obj(d, "sceHI2_clustered all Ig.RData", b"y" * 1001)
    data.main(["scan", "--dir", d, "-y"])
    rc = data.main(["bless", "sceHI2_clustered all Ig", "--dir", d, "-y"])
    assert rc == 0
    lock = O.load_lockfile(_lock_path(d))
    blessed = lock["objects"]["sceHI2_clustered all Ig"]
    other = lock["objects"]["sceHI2_clustered"]
    assert blessed["canonical"] is True
    assert other["canonical"] is False
    assert lock["duplicates"][0]["resolution"] == blessed["hash"]


# ── trash (safety is the whole point) ─────────────────────────────────────────────
def test_trash_dry_run_keeps_file_and_says_never_rm(tmp_path, capsys):
    d = str(tmp_path)
    p = _obj(d, "sceHI2_clustered.RData", b"x" * 1000)
    _obj(d, "sceHI2_clustered all Ig.RData", b"y" * 1001)
    data.main(["scan", "--dir", d, "-y"])
    capsys.readouterr()
    rc = data.main(["trash", "sceHI2_clustered", "--dir", d])
    assert rc == 0
    out = capsys.readouterr().out
    assert "never rm" in out
    assert os.path.isfile(p)            # untouched


def test_trash_refuses_canonical(tmp_path, capsys):
    d = str(tmp_path)
    _obj(d, "obj.qs2", b"x" * 10)
    data.main(["scan", "--dir", d, "-y"])
    data.main(["bless", "obj", "--dir", d, "-y"])
    rc = data.main(["trash", "obj", "--dir", d, "-y"])
    assert rc == 1
    err = capsys.readouterr().err
    assert "canonical" in err


def test_trash_execute_renames_aside_when_no_trash_cli(tmp_path, monkeypatch):
    # force the rename-aside path (no `trash` CLI), so the test is deterministic + offline
    monkeypatch.setattr(data.shutil, "which", lambda name: None)
    d = str(tmp_path)
    p = _obj(d, "sceHI2_clustered.RData", b"x" * 1000)
    _obj(d, "sceHI2_clustered all Ig.RData", b"y" * 1001)
    data.main(["scan", "--dir", d, "-y"])
    rc = data.main(["trash", "sceHI2_clustered", "--dir", d, "-y"])
    assert rc == 0
    assert not os.path.exists(p)                                  # moved
    aside = [f for f in os.listdir(d) if f.startswith("sceHI2_clustered.RData.dup-")]
    assert aside                                                  # renamed aside, not deleted
    lock = O.load_lockfile(_lock_path(d))
    assert "sceHI2_clustered" not in lock["objects"]             # dropped from registry


def test_hash_prefix_must_be_unique():
    objs = {
        "a": {"hash": "sha256:abc111"},
        "b": {"hash": "sha256:abc222"},
    }
    with pytest.raises(data.AmbiguousObjectError, match="ambiguous"):
        data._find_object(objs, hash_="abc")


def test_trash_refuses_file_changed_since_scan(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(data.shutil, "which", lambda name: None)
    d = str(tmp_path)
    p = _obj(d, "obj.qs2", b"original")
    data.main(["scan", "--dir", d, "-y"])
    with open(p, "wb") as fh:
        fh.write(b"changed!")

    rc = data.main(["trash", "obj", "--dir", d, "-y"])

    assert rc == 1
    assert os.path.isfile(p)
    assert "no longer matches" in capsys.readouterr().err
    assert "obj" in O.load_lockfile(_lock_path(d))["objects"]


def test_trash_refuses_lockfile_path_outside_registry(tmp_path, capsys):
    base = tmp_path / "registry"
    base.mkdir()
    outside = tmp_path / "outside.qs2"
    outside.write_bytes(b"outside")
    O.dump_lockfile({
        "version": 1,
        "objects": {"outside": {
            "hash": "sha256:not-used", "path": os.path.join("..", "outside.qs2"),
            "canonical": False, "public": False,
        }},
        "duplicates": [],
    }, str(base / O.LOCKFILE_NAME))

    rc = data.main(["trash", "outside", "--dir", str(base), "-y"])

    assert rc == 1
    assert outside.is_file()
    assert "outside the registry root" in capsys.readouterr().err


def test_rename_aside_never_overwrites_existing_backup(tmp_path, monkeypatch):
    monkeypatch.setattr(data.shutil, "which", lambda name: None)
    source = tmp_path / "obj.qs2"
    source.write_bytes(b"current")
    first_aside = tmp_path / f"obj.qs2.dup-{data.date.today().strftime('%Y%m%d')}"
    first_aside.write_bytes(b"older backup")

    assert data._do_trash(str(source), "rename") is True

    assert first_aside.read_bytes() == b"older backup"
    second_aside = tmp_path / f"{first_aside.name}.2"
    assert second_aside.read_bytes() == b"current"

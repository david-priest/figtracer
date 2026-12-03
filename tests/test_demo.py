"""`figtracer demo` runs the real figure loop: figrun, figsync place and sync, notecheck.

Each test runs the demo in a temporary folder, with the user config pointed at a file in
that folder, so nothing on the machine running the tests is read or written. The commands
run as subprocesses of this interpreter, which must have figtracer installed.
"""
import json
import os
import struct
import zlib
from pathlib import Path

import pytest
import yaml

from figtracer import demo
from figtracer.cli import main as cli_main


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """No user config but one that runs the Python engine directly, not through rlog,
    and a working directory outside any registry."""
    config = tmp_path / "user-config.yaml"
    config.write_text(yaml.safe_dump({"figrun": {"runner": "Rscript"}}), encoding="utf-8")
    monkeypatch.setenv("LABKIT_CONFIG", str(config))
    monkeypatch.setenv("FIGRUN_SCRATCH", str(tmp_path / "scratch"))
    monkeypatch.delenv("LABKIT_VAULT_ROOT", raising=False)
    for k in ("FIGTRACER_RUN", "FIGTRACER_NOTEBOOK", "FIGTRACER_CHUNK", "FIGTRACER_OUTPUTS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.chdir(tmp_path)


def _records(outputs: Path) -> list[dict]:
    return [json.loads(line) for line in (outputs / "MANIFEST.jsonl").read_text().splitlines()
            if line.strip()]


def _first_bar_colour(png: Path) -> tuple:
    """The colour of the first bar, read from the PNG the chart wrote (8-bit RGB, filter 0)."""
    data = png.read_bytes()
    width, height = struct.unpack(">II", data[16:24])
    idat, pos = b"", 8
    while pos < len(data):
        n = struct.unpack(">I", data[pos:pos + 4])[0]
        if data[pos + 4:pos + 8] == b"IDAT":
            idat += data[pos + 8:pos + 8 + n]
        pos += 12 + n
    raw = zlib.decompress(idat)
    y = height - 100                               # inside every bar, above the axis
    row = raw[y * (3 * width + 1) + 1:(y + 1) * (3 * width + 1)]
    x = 200                                        # inside the first bar
    return tuple(row[3 * x:3 * x + 3])


def test_the_demo_runs_the_whole_loop(tmp_path):
    r = demo.run_demo(tmp_path / "demo")
    p = r["paths"]
    assert r["fresh"] and r["steps"] == ["render", "place", "rerender"]

    # 1. A folder-local registry and an experiment scaffolded from it.
    assert p["registry"].read_text().startswith(demo.MARKER)
    assert "#| label: count-figure" in p["qmd"].read_text()

    # 2-5. Two renders of each, recorded by the savers with the notebook and chunk.
    recs = _records(p["outputs"])
    figs = [x for x in recs if x["title"] == demo.FIGURE]
    tables = [x for x in recs if x["title"] == demo.TABLE]
    assert len(figs) == 2 and len(tables) == 2
    assert {x["qmd_path"] for x in recs} == {str(p["qmd"])}
    assert {x["chunk_label"] for x in figs} == {"count-figure"}

    # The note was placed before the edit and synced after it, in place.
    assert "| Treatment | 19 |" in r["first_note"]
    note = r["note"]
    assert note.count(f"attachments/{demo.EXP_ID}_{demo.FIGURE}.png") == 1
    assert note.count(f"{demo.EXP_ID}:{demo.TABLE}:begin") == 1
    assert "| Treatment | 23 |" in note and "| Treatment | 19 |" not in note
    attachment = p["note_dir"] / "attachments" / f"{demo.EXP_ID}_{demo.FIGURE}.png"
    assert _first_bar_colour(attachment) == (0xEA, 0x58, 0x0C)

    # 6. notecheck names the hand-typed number the edit made stale.
    assert [(f["check"], f["value"]) for f in r["findings"]] == [("stale-number", "19")]


def test_a_second_run_keeps_the_edits_made_in_the_folder(tmp_path):
    root = tmp_path / "demo"
    first = demo.run_demo(root)
    p = first["paths"]
    p["qmd"].write_text(p["qmd"].read_text().replace('"Treatment": 23', '"Treatment": 31'))
    p["note"].write_text(p["note"].read_text()
                         .replace("Treatment recovered 19 cells", "Treatment recovered 31 cells")
                         + "\nMy interpretation stays here.\n")

    second = demo.run_demo(root)

    assert not second["fresh"] and second["steps"] == []
    assert '"Treatment": 31' in p["qmd"].read_text()
    assert "| Treatment | 31 |" in second["note"]
    assert "My interpretation stays here." in second["note"]
    assert second["note"].count(f"attachments/{demo.EXP_ID}_{demo.FIGURE}.png") == 1
    assert second["findings"] == []


def test_demo_run_inside_a_demo_folder_updates_it(tmp_path, monkeypatch, capsys):
    root = tmp_path / "demo"
    demo.run_demo(root)
    monkeypatch.chdir(root / "Analysis")

    assert demo.main([]) == 0

    assert "re-rendered, synced and checked" in capsys.readouterr().out
    assert not (root / "Analysis" / "figtracer-demo").exists()


def test_the_report_says_what_happened_and_what_to_try(tmp_path, capsys):
    assert cli_main(["demo", "--out", str(tmp_path / "from-cli")]) == 0
    out = capsys.readouterr().out
    for said in ("1. experiment", "2. render", "3. place", "4. change", "5. re-render",
                 "6. sync", "7. check", "the note says 19", "Try next",
                 f"figtracer notecheck --exp {demo.EXP_ID}",
                 f"figtracer figsync sync --exp {demo.EXP_ID} -y"):
        assert said in out, said


def test_demo_refuses_a_folder_that_is_not_a_demo(tmp_path):
    root = tmp_path / "mine"
    root.mkdir()
    (root / "analysis.py").write_text("raise RuntimeError('must not run')\n")

    assert demo.main(["--out", str(root)]) == 1
    assert sorted(os.listdir(root)) == ["analysis.py"]


def test_demo_help(capsys):
    assert cli_main([]) == 0
    assert "demo" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="0"):
        cli_main(["demo", "--help"])
    assert "No configuration needed" in capsys.readouterr().out


def test_committed_minimal_example_matches_the_generated_notebook():
    """examples/minimal holds the notebook as the demo leaves it: after its edit."""
    example = Path(__file__).parents[1] / "examples" / "minimal" / "analysis" / \
        f"{demo.EXP_ID}.qmd"
    edited = demo.NOTEBOOK
    for old, new in demo.EDITS:
        edited = edited.replace(old, new, 1)
    assert example.read_text() == edited


def test_new_works_in_a_folder_with_a_copy_of_the_demo_registry(tmp_path, monkeypatch, capsys):
    """GETTING_STARTED says to copy the demo's registry into a project folder. Its project
    has no `dashboard:`, and `figtracer new` raised KeyError rebuilding one after it had
    already written the note."""
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / "figtracer-projects.yaml").write_text(demo.REGISTRY, encoding="utf-8")
    monkeypatch.chdir(mine)

    assert cli_main(["new", "--project", demo.PROJECT, "--id", "DEMO-growth", "growth"]) == 0

    out = json.loads(capsys.readouterr().out)
    assert out["dashboard"] is None
    assert (mine / "Lab notes" / "DEMO-growth" / "DEMO-growth.md").is_file()
    assert (mine / "Analysis" / "DEMO-growth" / "analysis" / "DEMO-growth.qmd").is_file()


def test_new_writes_a_python_notebook_on_request(tmp_path, monkeypatch, capsys):
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / "figtracer-projects.yaml").write_text(demo.REGISTRY, encoding="utf-8")
    monkeypatch.chdir(mine)

    assert cli_main(["new", "--project", demo.PROJECT, "--id", "DEMO-py",
                     "--analysis-template", "python", "py"]) == 0

    out = json.loads(capsys.readouterr().out)
    assert "/./" not in out["note"]
    qmd = Path(out["analysis_qmd"]).read_text()
    assert "```{python}" in qmd and "from figtracer import savefig, savetable" in qmd
    assert "```{r}" not in qmd


def test_version(capsys):
    assert cli_main(["--version"]) == 0
    assert capsys.readouterr().out.startswith("figtracer ")


def test_a_dashboard_failure_does_not_fail_new(tmp_path, monkeypatch, capsys):
    from labkit import index_cmd
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / "figtracer-projects.yaml").write_text(demo.REGISTRY, encoding="utf-8")
    monkeypatch.chdir(mine)
    monkeypatch.setattr(index_cmd, "rebuild",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))

    assert cli_main(["new", "--project", demo.PROJECT, "--id", "DEMO-dash", "dash"]) == 0
    assert "experiment created; the project dashboard was not rebuilt" in \
        capsys.readouterr().err


REGISTRY_WITHOUT_TEMPLATE = """vault_root: "Lab notes"
projects:
  DEMO:
    vault_dir: "."
    data_root: "Analysis"
"""


def test_new_without_a_template_key_writes_the_default_note(tmp_path, monkeypatch, capsys):
    """A registry entry with no `template:` raised KeyError after the experiment's folders
    were made, and a re-run then refused the half-made experiment's id."""
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / "figtracer-projects.yaml").write_text(REGISTRY_WITHOUT_TEMPLATE, encoding="utf-8")
    monkeypatch.chdir(mine)

    assert cli_main(["new", "--project", "DEMO", "--id", "DEMO-plain", "plain"]) == 0

    out = json.loads(capsys.readouterr().out)
    note = Path(out["note"]).read_text()
    assert "experiment_id: DEMO-plain" in note and "## Results" in note


def test_an_unknown_note_template_is_refused_before_anything_is_written(tmp_path, monkeypatch,
                                                                          capsys):
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / "figtracer-projects.yaml").write_text(
        REGISTRY_WITHOUT_TEMPLATE + "    template: no_such_note\n", encoding="utf-8")
    monkeypatch.chdir(mine)

    assert cli_main(["new", "--project", "DEMO", "--id", "DEMO-none", "none"]) == 2

    err = capsys.readouterr().err
    assert "no note template no_such_note.md" in err and "analysis_note" in err
    assert sorted(p.name for p in mine.iterdir()) == ["figtracer-projects.yaml"]


def test_a_refusal_unrelated_to_the_template_does_not_blame_the_config(tmp_path, monkeypatch,
                                                                      capsys):
    """With `analysis_template` configured, an id already in use was reported as
    "analysis_template in config.yaml: --id ... already exists"."""
    config = tmp_path / "user-config.yaml"
    config.write_text(yaml.safe_dump({"figrun": {"runner": "Rscript"},
                                      "analysis_template": "python"}), encoding="utf-8")
    monkeypatch.setenv("LABKIT_CONFIG", str(config))
    from labkit import config as lkconfig
    monkeypatch.setattr(lkconfig, "_USER_CONFIG", str(config))
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / "figtracer-projects.yaml").write_text(demo.REGISTRY, encoding="utf-8")
    monkeypatch.chdir(mine)
    assert cli_main(["new", "--project", demo.PROJECT, "--id", "DEMO-twice", "twice"]) == 0
    capsys.readouterr()

    assert cli_main(["new", "--project", demo.PROJECT, "--id", "DEMO-twice", "twice"]) == 2

    err = capsys.readouterr().err
    assert "already exists" in err and "analysis_template in" not in err


def test_a_configured_template_that_is_missing_still_names_the_config(tmp_path, monkeypatch,
                                                                     capsys):
    config = tmp_path / "user-config.yaml"
    config.write_text(yaml.safe_dump({"analysis_template": "no_such_notebook"}),
                      encoding="utf-8")
    from labkit import config as lkconfig
    monkeypatch.setattr(lkconfig, "_USER_CONFIG", str(config))
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / "figtracer-projects.yaml").write_text(demo.REGISTRY, encoding="utf-8")
    monkeypatch.chdir(mine)

    assert cli_main(["new", "--project", demo.PROJECT, "--id", "DEMO-cfg", "cfg"]) == 2
    assert f"analysis_template in {config}: " in capsys.readouterr().err


def test_the_log_says_figruns_exit_3_is_not_a_failure(tmp_path):
    """A reader of demo-log.txt took figrun's `[exit 3 ...]` for a failure."""
    r = demo.run_demo(tmp_path / "demo")
    log = (r["paths"]["registry"].parent / "demo-log.txt").read_text()
    assert "[exit 3: renders ok, some outputs await placement in the note" in log


def test_notebooks_md_names_the_folder_local_registry():
    text = (Path(__file__).parents[1] / "docs" / "NOTEBOOKS.md").read_text()
    assert "figtracer-projects.yaml" in text

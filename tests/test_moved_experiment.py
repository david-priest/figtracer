"""An experiment folder moved after its note was written leaves the note's data_dir,
exports_dir and analysis_qmd pointing at nothing. figsync sync, drift and notecheck
reported an empty MANIFEST, orphaned embeds and every number unsourced, each with exit 0;
they now stop, naming the keys and the note to edit."""
import pytest

from figtracer import figsync, notecheck, sync


def _experiment(tmp_path, moved: bool) -> dict:
    root = tmp_path / "Analysis" / "EXP1"
    (root / "analysis").mkdir(parents=True)
    (root / "data").mkdir()
    (root / "analysis" / "EXP1.qmd").write_text("```{r}\n#| label: a\n```\n")
    note = tmp_path / "notes" / "EXP1" / "EXP1.md"
    note.parent.mkdir(parents=True)
    note.write_text("---\nexperiment_id: EXP1\n---\n\nThe count is 12.\n")
    fm = {"experiment_id": "EXP1", "_note": str(note), "data_dir": str(root / "data"),
          "exports_dir": str(root / "outputs"),
          "analysis_qmd": str(root / "analysis" / "EXP1.qmd")}
    if moved:
        root.rename(tmp_path / "Analysis" / "EXP1-moved")
    return fm


def test_present_paths_and_a_not_yet_made_outputs_are_fine(tmp_path):
    assert sync.missing_paths(_experiment(tmp_path, moved=False)) == []


def test_a_placeholder_notebook_is_not_a_path(tmp_path):
    fm = _experiment(tmp_path, moved=False)
    fm["analysis_qmd"] = "(no qmd yet — create in analysis/)"
    assert sync.missing_paths(fm) == []


def test_a_moved_experiment_names_every_key(tmp_path):
    fm = _experiment(tmp_path, moved=True)
    assert [k for k, _ in sync.missing_paths(fm)] == ["data_dir", "exports_dir", "analysis_qmd"]
    message = sync.missing_paths_message("figsync", fm, sync.missing_paths(fm))
    assert "experiment EXP1: data_dir, exports_dir, analysis_qmd" in message
    assert fm["_note"] in message and "moved" in message


@pytest.mark.parametrize("command", [["sync", "--exp", "EXP1", "-y"], ["drift", "--exp", "EXP1"]])
def test_figsync_stops_on_a_moved_experiment(tmp_path, monkeypatch, command):
    fm = _experiment(tmp_path, moved=True)
    monkeypatch.setattr(figsync.lkconfig, "load", lambda *a, **k: {})
    monkeypatch.setattr(figsync, "resolve", lambda cfg, exp=None, cwd=None: fm)
    with pytest.raises(SystemExit) as stopped:
        figsync.main(command)
    assert stopped.value.code not in (0, None)
    assert "data_dir, exports_dir, analysis_qmd in its note's frontmatter" in str(stopped.value)


def test_notecheck_stops_on_a_moved_experiment(tmp_path, monkeypatch, capsys):
    fm = _experiment(tmp_path, moved=True)
    monkeypatch.setattr(notecheck, "_experiment", lambda exp, cwd=None: fm)
    assert notecheck.main(["--exp", "EXP1"]) == 2
    err = capsys.readouterr().err
    assert "notecheck: experiment EXP1: data_dir, exports_dir, analysis_qmd" in err

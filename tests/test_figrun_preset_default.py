"""The `cytof` preset is opt-in (David, 2026-11-05): a fresh install guards no CyTOF or
seekit call, a chunk calling one is reported every run, and the lab's templates turn the
preset on in their own front matter."""
from pathlib import Path

import pytest

from figtracer import figrun

TEMPLATES = Path(__file__).parents[1] / "labkit" / "templates"


@pytest.fixture
def shipped_default():
    figrun.apply_config({})
    yield
    figrun.apply_config({})


def test_no_preset_is_on_by_default(shipped_default):
    assert figrun.DEFAULT_PRESETS == ()
    assert figrun.ACTIVE_PRESETS == () and figrun.EXPENSIVE_CALLS == ()
    chunk = figrun.Chunk("cluster", "sce <- cluster(sce, features = 'type')", {}, False, 1)
    assert not chunk.is_expensive


def test_a_chunk_the_preset_would_guard_is_reported(shipped_default):
    chunk = figrun.Chunk("cluster", "sce <- cluster(sce, features = 'type')", {}, False, 1)
    lines = figrun.unguarded_calls([chunk], ["cluster"])
    assert lines and "cluster" in "\n".join(lines) and "not in force" in "\n".join(lines)


def test_presets_cytof_turns_the_lists_on(shipped_default):
    figrun.apply_config({"presets": ["cytof"]})
    assert figrun.EXPENSIVE_CALLS == figrun.DEFAULT_EXPENSIVE_CALLS
    assert figrun.Chunk("cluster", "sce <- cluster(sce)", {}, False, 1).is_expensive


@pytest.mark.parametrize("template", ["seekit.qmd", "cytof_clustering.qmd"])
def test_the_lab_templates_turn_the_preset_on(tmp_path, template, shipped_default):
    qmd = tmp_path / template
    qmd.write_text((TEMPLATES / template).read_text(encoding="utf-8"), encoding="utf-8")
    fc, where = figrun.config_for(str(qmd), {})
    assert fc["presets"] == ["cytof"] and "front matter" in where["presets"]
    figrun.apply_config(fc, where)
    assert "cluster" in figrun.EXPENSIVE_CALLS


@pytest.mark.parametrize("doc", ["README.md", "docs/FIGRUN.md", "docs/NOTEBOOKS.md"])
def test_the_docs_say_the_preset_is_opt_in(doc):
    """The README restructure moved the preset's description to docs/FIGRUN.md, which still
    said `cytof` was on by default after the code made it opt-in."""
    text = (Path(__file__).parents[1] / doc).read_text(encoding="utf-8")
    assert "cytof" in text and "opt-in" in text
    assert "default [cytof]" not in text and "is on by default" not in text

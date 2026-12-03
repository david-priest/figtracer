"""Each published document that names seekit links to its repository, so a reader can
install it, and no published example loads it from a path on one machine."""
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
SEEKIT = "https://github.com/david-priest/seekit"
DOCS = ["README.md", "docs/ANALYSIS_DOCTOR.md", "docs/EXECUTION_CONTEXT.md",
        "docs/FULL_SYSTEM.md", "docs/MANIFEST.md", "docs/NOTEBOOKS.md", "docs/SESSION_LOG.md",
        "examples/cytof/README.md", "examples/cytof/DATASETS.md"]


@pytest.mark.parametrize("doc", DOCS)
def test_a_document_naming_seekit_links_it(doc):
    text = (ROOT / doc).read_text(encoding="utf-8")
    assert "seekit" in text and SEEKIT in text


def test_the_cytof_example_installs_seekit_rather_than_sourcing_a_checkout():
    example = ROOT / "examples" / "cytof"
    qmd = (example / "mpn_seekit.qmd").read_text(encoding="utf-8")
    assert "library(seekit)" in qmd and "~/code" not in qmd
    assert 'remotes::install_github("david-priest/seekit' in \
        (example / "README.md").read_text(encoding="utf-8")


def test_the_cytof_example_clusters_with_catalyst_not_unreleased_seekit():
    """The released seekit (v0.0.0.9000) has no cluster2(); the example clusters with
    CATALYST's cluster() and names CATALYST among its requirements."""
    example = ROOT / "examples" / "cytof"
    qmd = (example / "mpn_seekit.qmd").read_text(encoding="utf-8")
    assert "cluster2(" not in qmd and "CATALYST::cluster(sce" in qmd
    assert "library(CATALYST)" in qmd
    for doc in ("README.md", "DATASETS.md"):
        text = (example / doc).read_text(encoding="utf-8")
        assert "CATALYST" in text and "cluster2" not in text, doc


def test_the_cytof_readme_installs_as_the_guide_does_and_says_how_to_run_it():
    """It said `pip install -e .`, called seekit optional while the notebook loads it, and
    gave no way to run figrun or figsync on the folder."""
    text = (ROOT / "examples" / "cytof" / "README.md").read_text(encoding="utf-8")
    assert "pip install -e ." not in text and "uv tool install" in text
    assert "not a requirement" not in text and "Ghostscript" in text
    assert "is not an experiment" in text and "analysis/" in text

"""End-to-end integration of the figure loop: savefig -> MANIFEST -> assemble -> note section.

Exercises the whole living-document loop in one test — a Python figure saved with
`figtracer.savefig` is resolved by title through the manifest, assembled into a multipanel,
and written into a Markdown note as an idempotent, provenance-tracked block. The only step
not covered is the Chrome raster (`figtools.render`), which is orthogonal and unavailable in
CI; everything up to and including the note block is asserted here.
"""
import pytest

matplotlib = pytest.importorskip("matplotlib")
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

import figtracer  # noqa: E402
from figtools import assemble as _assemble  # noqa: E402
from figtools import embed as _embed  # noqa: E402
from figtools import manifest as _manifest  # noqa: E402


def _fig(color):
    fig, ax = plt.subplots(figsize=(3, 3))
    ax.plot([0, 1], [0, 1], color=color)
    ax.set_title(color)
    return fig


def test_savefig_through_to_note_block(tmp_path):
    out = tmp_path / "outputs"

    # 1. save two figures from Python -> one MANIFEST line each
    figtracer.savefig(_fig("red"), title="panel_a", outputs=str(out), format="svg")
    figtracer.savefig(_fig("blue"), title="panel_b", outputs=str(out), format="svg")
    mf = out / "MANIFEST.jsonl"
    assert mf.exists()

    # 2. the manifest seam resolves each title to its latest render
    idx = _manifest.load_index(str(mf))
    assert {"panel_a", "panel_b"} <= set(idx)

    # 3. assemble a multipanel by title (resolves via the manifest; no Chrome)
    spec = {
        "figure": "Fig1",
        "journal": "sci_immunol",
        "manifest": str(mf),
        "panels": [
            {"label": "A", "src": "panel_a", "cell": [0, 0]},
            {"label": "B", "src": "panel_b", "cell": [0, 1]},
        ],
    }
    out_svg = tmp_path / "Fig1.compiled.svg"
    report = _assemble.assemble(spec, str(out_svg))
    assert out_svg.exists()
    assert report["n_panels"] == 2

    # 4. build the note section and upsert it into a fresh note
    section = _embed.build_section(report, preview_name="Fig1.png", figure="Fig1",
                                   width=700, spec_path="Fig1.yaml", stamp="2026-01-01 00:00")
    note = tmp_path / "note.md"
    assert _embed.upsert_section(str(note), "Fig1", section) == "appended"
    txt = note.read_text()
    assert "<!-- figtools:Fig1 START -->" in txt
    assert "<!-- figtools:Fig1 END -->" in txt
    assert "Provenance" in txt                       # the panel->source->commit table

    # 5. re-embed: replaced in place, still exactly one block (the living-document property)
    assert _embed.upsert_section(str(note), "Fig1", section) == "updated"
    assert note.read_text().count("<!-- figtools:Fig1 START -->") == 1


def _section(*panels, enlarge=False):
    report = {"journal": "generic", "artboard_cm": [18, 9], "data_safe": True, "panels": [
        {"label": label, "src": src, "font_ok": not enlarge, "enlarge_r_fonts_x": 1.4, "min_eff_font_pt": 4.1}
        for label, src in panels]}
    return _embed.build_section(report, preview_name="Fig1.png", figure="Fig1", width=700,
                                spec_path="Fig1.yaml", stamp="2026-01-01 00:00")


def test_a_finished_legend_survives_a_rebuild(tmp_path):
    """The section asks its author to fill in the legend, and the next `figtracer sync` wrote
    the empty skeleton over it."""
    note = tmp_path / "note.md"
    _embed.upsert_section(str(note), "Fig1", _section(("A", "UMAP_merged"), ("B", "panels/01_counts.svg")))
    text = note.read_text()
    assert "- **(B)** plot of counts — _describe what's shown; n; statistics_." in text
    done = "- **(B)** Cells per well. Three wells; paired t test.\n\nTreated and control, day 3."
    note.write_text(text.replace("- **(B)** plot of counts — _describe what's shown; n; statistics_.", done)
                    + "\nText below the section.\n")

    for enlarge in (True, False):          # with and without the font notes below the legend
        new = _section(("A", "UMAP_merged"), ("B", "panels/01_counts.svg"), ("C", "heatmap"), enlarge=enlarge)
        _embed.upsert_section(str(note), "Fig1", new)
        text = note.read_text()
        assert text.count(done) == 1 and text.count("Figure legend") == 1
        assert "| C | `heatmap` |" in text and text.endswith("\nText below the section.\n")
        assert ("Needs attention" in text) == enlarge


_PROVENANCE = "**Provenance** (each panel → source / generator / commit):"


@pytest.mark.parametrize("edit", [
    lambda t: t.replace("\n<!-- figtools:Fig1 END", "\nThree wells.\n<!-- figtools:Fig1 END"),
    lambda t: t.replace("\n\n_Assembled", "\n\nThree wells.\n\n_Assembled"),
    lambda t: t[:t.index(_PROVENANCE)] + "Three wells.\n\n" + t[t.index("**Figure legend"):],
    lambda t: t.replace(_PROVENANCE + "\n", "### Sources").replace("**Needs", "Three wells.\n\n**Needs"),
    lambda t: t.replace("**Needs", "| Group | n |\n|---|---|\n| treated | Three wells. |\n\n![[own.png]]\n\n**Needs"),
], ids=["below the font notes", "under the picture", "provenance removed", "provenance reworded", "table and picture"])
def test_text_anywhere_in_the_section_survives_a_rebuild(tmp_path, edit):
    note = tmp_path / "note.md"
    _embed.upsert_section(str(note), "Fig1", _section(("A", "UMAP_merged"), enlarge=True))
    note.write_text(edit(note.read_text()))
    own_picture = "![[own.png]]" in note.read_text()
    for _ in range(2):
        _embed.upsert_section(str(note), "Fig1", _section(("A", "UMAP_merged"), ("B", "counts"), enlarge=True))
        text = note.read_text()
        assert text.count("Three wells.") == 1 and ("![[own.png]]" in text) == own_picture
        for once in ("Fig1.png", "| Panel | Source title |", "**Needs attention:**", "**Figure legend", "| B | `counts` |"):
            assert text.count(once) == 1, once


@pytest.mark.parametrize("src, edit", [
    ("counts", lambda t: t),
    ("../umap/01_counts.svg", lambda t: t),                    # the folder gives the plot type, and the table lacks it
    ("counts", lambda t: t.replace("| A | `UMAP_merged` |", "| A     | `UMAP_merged`   |")),            # a formatter
])
def test_an_untouched_legend_follows_the_panels(tmp_path, src, edit):
    note = tmp_path / "note.md"
    _embed.upsert_section(str(note), "Fig1", _section(("A", "UMAP_merged"), (None, src)))
    note.write_text(edit(note.read_text()))
    new = _section(("A", "UMAP_merged"), ("C", "heatmap"))
    _embed.upsert_section(str(note), "Fig1", new)
    assert note.read_text() == new + "\n"


def test_manifest_resolves_newest_render_per_title(tmp_path):
    # saving the same title twice -> the loop follows the newer render (re-run transparency)
    out = tmp_path / "outputs"
    figtracer.savefig(_fig("red"), title="umap", outputs=str(out), format="svg")
    rec2 = figtracer.savefig(_fig("green"), title="umap", outputs=str(out), format="svg")
    idx = _manifest.load_index(str(out / "MANIFEST.jsonl"))
    assert idx["umap"].path.endswith(rec2["rel_path"].split("/")[-1])


# ── panel resolution: format beats recency, and a non-SVG panel says so ───────

def test_resolve_prefers_the_svg_even_when_a_pdf_is_newer(tmp_path):
    """An experiment has several manifests. Picking purely by recency across them hands
    back a PDF whenever the PDF is the newer render of that title, and assemble cannot
    read one."""
    import json
    from figtools import manifest as mf

    def write(dirname, fmt, when):
        d = tmp_path / dirname
        d.mkdir(parents=True, exist_ok=True)
        fig = d / f"panel.{fmt}"
        fig.write_text("<svg xmlns='http://www.w3.org/2000/svg'/>" if fmt == "svg" else "%PDF-1.4")
        (d / "MANIFEST.jsonl").write_text(json.dumps({
            "title": "panel", "rel_path": fig.name, "fig_format": fmt, "saved_at": when,
        }) + "\n")

    write("a", "svg", "2026-01-01T00:00:00+09:00")
    write("b", "pdf", "2026-06-01T00:00:00+09:00")     # newer, wrong format
    path, _ = mf.resolve_panel_full("panel", str(tmp_path))
    assert path.endswith(".svg")

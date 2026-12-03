"""figtracer/export.py:strip_for_collaborator — vault note -> shareable markdown.

This is the pure transform behind `figtracer export`: it decides exactly what a
collaborator sees. The PDF step (pandoc + Chrome) is a thin shell exercised on the
Mac, but this transform is pinned here so the "drop Log / flatten Obsidian syntax"
contract can't silently regress.
"""
from pathlib import Path
import re
import subprocess

import pytest

from figtracer import export

PDF = b"%PDF-1.4\n1 0 obj << >> endobj\ntrailer << >>\n%%EOF\n"

NOTE = """---
experiment_id: ABC-1
status: analysing
---

# ABC-1 — Tube 1

**Hub:** [[ABC-1]]

![[ABC-1_heatmap.png|720]]
_meta20 heatmap._

See [[ABC-1 — Tube 2 (B cell)|the B-cell note]] for B cells.

> [!caution] small n; exploratory.

# Log

## Mon 260624
- internal scratch note, do not share.
"""


def test_drops_frontmatter():
    out = export.strip_for_collaborator(NOTE)
    assert "experiment_id" not in out
    assert out.startswith("# ABC-1 — Tube 1")


def test_drops_log_section_by_default():
    out = export.strip_for_collaborator(NOTE)
    assert "# Log" not in out
    assert "internal scratch note" not in out
    assert "Mon 260624" not in out


def test_keeps_log_when_asked():
    out = export.strip_for_collaborator(NOTE, drop_log=False)
    assert "# Log" in out
    assert "internal scratch note" in out


def test_image_embed_becomes_standard_link():
    out = export.strip_for_collaborator(NOTE)
    assert "![](attachments/ABC-1_heatmap.png)" in out
    assert "![[" not in out


def test_wikilinks_flattened():
    out = export.strip_for_collaborator(NOTE)
    assert "**Hub:** ABC-1" in out        # bare wikilink -> its text
    assert "the B-cell note" in out        # aliased wikilink -> the alias
    assert "[[" not in out                 # no raw wiki-syntax left


def test_callout_rendered_as_plain_blockquote():
    out = export.strip_for_collaborator(NOTE)
    assert "> **Caution:** small n; exploratory." in out
    assert "[!caution]" not in out


def test_figure_caption_preserved():
    out = export.strip_for_collaborator(NOTE)
    assert "_meta20 heatmap._" in out


def test_render_pdf_uses_shared_chrome_discovery_and_portable_uri(tmp_path, monkeypatch):
    seen = {"calls": []}

    def fake_run(cmd, **_kwargs):
        seen["calls"].append(cmd)
        if cmd[0] == "/portable/pandoc":
            seen["markdown"] = Path(cmd[1]).read_bytes()
            html_path = Path(cmd[cmd.index("-o") + 1])
            html_path.write_text("<p>rendered</p>", encoding="utf-8")
        else:
            Path(cmd[-2].split("=", 1)[1]).write_bytes(PDF)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(export, "_find", lambda name: "/portable/pandoc" if name == "pandoc" else None)
    monkeypatch.setattr(export, "find_chrome", lambda: "/portable/chromium")
    monkeypatch.setattr(export.subprocess, "run", fake_run)

    export.render_pdf("café\n", str(tmp_path / "out.pdf"), str(tmp_path), "Title")

    chrome_cmd = seen["calls"][1]
    assert chrome_cmd[0] == "/portable/chromium"
    assert chrome_cmd[-1].startswith("file://")
    assert "\\" not in chrome_cmd[-1]
    assert seen["markdown"] == "café\n".encode()


def test_print_css_fits_wide_tables_to_the_page():
    """pandoc's own stylesheet makes a table a block that clips what is wider than the page; a
    table may not exceed the page, its text is smaller than the body's, and a cell may break
    anywhere, which lowers a column's minimum width so the table can shrink."""
    rules = dict(re.findall(r"^([^{}\n]+?)\s*\{([^}]*)\}", export._PRINT_CSS, re.M))
    table, cells = rules["table"], rules["th, td"]
    assert "max-width: 100%" in table
    size = float(re.search(r"font-size:\s*([\d.]+)pt", table).group(1))
    body = float(re.search(r"font-size:\s*([\d.]+)pt", rules["body"]).group(1))
    assert size < 9 and size < body
    assert "overflow-wrap: anywhere" in cells


def test_last_heading_skips_code_fences_and_markup():
    md = "# Title\n\n## 2. **Results** for [the B cells](x.md)\n\n```r\n# a comment, not a heading\n```\n"
    assert export.last_heading(md) == "2. Results for the B cells"
    assert export.last_heading("no headings here\n") is None


def test_pdf_problem(tmp_path, monkeypatch):
    pdf = tmp_path / "a.pdf"
    assert export.pdf_problem(str(pdf), None) == "no PDF was written"
    pdf.write_bytes(b"<html>")
    assert "not a PDF" in export.pdf_problem(str(pdf), None)
    pdf.write_bytes(PDF[:-7])                                       # cut before the trailer
    assert "ends early" in export.pdf_problem(str(pdf), None)
    pdf.write_bytes(PDF)
    assert export.pdf_problem(str(pdf), None) is None
    monkeypatch.setattr(export, "_pdf_text", lambda _p: "Intro\n6. Files in the\nshared folder\n")
    assert export.pdf_problem(str(pdf), "6. Files in the shared folder") is None
    assert "last heading" in export.pdf_problem(str(pdf), "7. Appendix")


def _fake_tools(monkeypatch, chrome_status, chrome_writes):
    def fake_run(cmd, **_kwargs):
        if cmd[0] == "/portable/pandoc":
            Path(cmd[cmd.index("-o") + 1]).write_text("<p>rendered</p>", encoding="utf-8")
            return subprocess.CompletedProcess(cmd, 0)
        if chrome_writes is not None:
            Path(cmd[-2].split("=", 1)[1]).write_bytes(chrome_writes)
        return subprocess.CompletedProcess(cmd, chrome_status)

    monkeypatch.setattr(export, "_find", lambda name: "/portable/pandoc" if name == "pandoc" else None)
    monkeypatch.setattr(export, "find_chrome", lambda: "/portable/chromium")
    monkeypatch.setattr(export.subprocess, "run", fake_run)
    monkeypatch.setattr(export, "_pdf_text", lambda _p: "Intro ... Last section End.")


def test_complete_pdf_kept_when_chrome_exits_non_zero(tmp_path, monkeypatch, capsys):
    _fake_tools(monkeypatch, chrome_status=2, chrome_writes=PDF)
    out = tmp_path / "out.pdf"
    export.render_pdf("# Note\n\n## Last section\n\nEnd.\n", str(out), str(tmp_path), "Title")
    assert out.read_bytes() == PDF
    assert "status 2; the PDF is complete" in capsys.readouterr().err


@pytest.mark.parametrize("written", [None, PDF[:-7]])
def test_incomplete_pdf_raises_and_an_earlier_pdf_is_not_taken_for_it(tmp_path, monkeypatch, capsys, written):
    """No PDF, or one cut short: CalledProcessError as before, and the PDF already at the output
    path from an earlier export is left as it was rather than accepted."""
    _fake_tools(monkeypatch, chrome_status=2, chrome_writes=written)
    out = tmp_path / "out.pdf"
    out.write_bytes(b"%PDF-1.4 earlier export\n%%EOF\n")
    with pytest.raises(subprocess.CalledProcessError):
        export.render_pdf("# Note\n\n## Last section\n", str(out), str(tmp_path), "Title")
    assert out.read_bytes() == b"%PDF-1.4 earlier export\n%%EOF\n"
    assert "Chrome exited with status 2 and" in capsys.readouterr().err


def test_pdf_lacking_the_last_heading_is_refused(tmp_path, monkeypatch):
    _fake_tools(monkeypatch, chrome_status=2, chrome_writes=PDF)
    monkeypatch.setattr(export, "_pdf_text", lambda _p: "Intro only")
    with pytest.raises(subprocess.CalledProcessError):
        export.render_pdf("# Note\n\n## Last section\n", str(tmp_path / "out.pdf"), str(tmp_path), "Title")
    assert not (tmp_path / "out.pdf").exists()

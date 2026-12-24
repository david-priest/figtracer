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


@pytest.mark.parametrize("line", ["## Log fold change, treated vs control", "### Log-normalised counts",
                                  "```r\n# Log transform the counts\nx <- log(y)\n```"])
def test_only_a_heading_that_is_the_word_log_cuts_the_note(line):
    """Any heading that began with the word, and an R comment, ended the note without a message."""
    out = export.strip_for_collaborator(f"# EXP01\n\n{line}\n\n## 4. Conclusions\n\nTreated > control.\n\n# Log\n\nprivate\n")
    assert line in out and "Treated > control." in out
    assert "private" not in out


@pytest.mark.parametrize("line", ["# Log", "## 7. Log", "## **Log**", "# log (2026)", "# Log %% mine %%", "# Log ^log"])
def test_the_log_heading_as_it_is_written(line):
    out = export.strip_for_collaborator(f"# EXP01\n\n```r\nx <- 1\n\n{line}\n\nprivate\n")
    assert "private" not in out and "x <- 1" in out         # the block above it never closes


@pytest.mark.parametrize("line", ["# Log — December 2026", "# Log: 2026-12-01 to 12-20", "# Log entries", "# Log / notes",
                                  "# Log #todo", "# Log 日誌", "## 7. Log of changes"])
def test_a_longer_log_heading_cuts_the_note(line):
    """`Log\\b.*` cut all of these; read as the bare word only, the Log would go into the PDF."""
    out = export.strip_for_collaborator(f"# EXP01\n\nResults\n\n{line}\n\nprivate\n")
    assert "Results" in out and "private" not in out


@pytest.mark.parametrize("opening", ["> ```r\n> x <- 1\n", "> [!note]\n> ```\n> x <- 1\n", "- ```r\n  x <- 1\n", "1. a\n2. ```\n   x\n"])
def test_a_code_block_left_open_in_a_quote_or_list_ends_with_it(opening):
    """The next block's fence closed it, so the Log heading between them read as code and the Log was exported."""
    out = export.strip_for_collaborator(f"# EXP01\n\n{opening}\nText.\n\n# Log\n\nprivate\n\n```r\ny <- 2\n```\n\nprivate too\n")
    assert "Text." in out and "private" not in out


def test_a_log_heading_inside_a_code_block_is_refused():
    """The block above the Log was never closed, and Markdown reads the Log as code up to the next fence."""
    md = "# EXP01\n\n```r\nx <- 1\n\n# Log\n\nprivate\n\n```r\ny <- 2\n```\n"
    with pytest.raises(ValueError, match="inside a code block"):
        export.strip_for_collaborator(md)
    assert "private" in export.strip_for_collaborator(md, drop_log=False)


def test_a_closed_code_block_in_a_quote_or_list_is_left_alone():
    md = "# EXP01\n\n> ```r\n> # Log the counts\n> x %% 2 %% 1\n> ```\n\n- ```r\n  # Log\n  y\n  ```\n\nEnd.\n"
    assert export.strip_for_collaborator(md) == md


def test_comments_are_dropped_outside_code():
    """Obsidian does not show %% text %%, so remarks are kept there; the PDF printed them."""
    out = export.strip_for_collaborator(
        "# EXP01\n\nTreated %% PRIVATE1 %% rose, `x %% 2` and `<!-- a -->` stay.\n\n"
        "%%\nPRIVATE2\n\n```r\nPRIVATE3\n```\n%%\n\n<!-- PRIVATE4\n\n# Log -->\n\n"
        "- ```r\n  odd <- n %% 2; m <- n %% 3   # <!-- kept -->\n  ```\n\n> %% PRIVATE5\n> PRIVATE6 %%\n\nEnd.\n")
    assert "PRIVATE" not in out
    for kept in ("Treated  rose", "`x %% 2` and `<!-- a -->` stay.",
                 "odd <- n %% 2; m <- n %% 3   # <!-- kept -->", "End."):
        assert kept in out


@pytest.mark.parametrize("text", [
    "Treated rose. %% private\n\nprivate too %% End.",             # a comment over a blank line
    "- i %% 2 is odd\n- treated\n- j %% 3 is not",                 # code that is not marked as code
    "Text.\n\n    odd <- n %% 2; m <- n %% 3", "Text.\n\n\t<!-- private -->"])
def test_what_may_be_code_or_a_comment_is_refused(text):
    """Read as text, the first would put a remark into the PDF; read as comments, the others would lose code."""
    with pytest.raises(ValueError, match="in its paragraph|indented like code"):
        export.strip_for_collaborator(f"# EXP01\n\n{text}\n")


def test_a_comment_in_a_wrapped_line_or_a_nested_list_is_dropped():
    out = export.strip_for_collaborator("Treated %% private\nprivate %% rose.\n\n- a\n\n    - b %% private %% c\n")
    assert out == "Treated  rose.\n\n- a\n\n    - b  c\n"


@pytest.mark.parametrize("opening", ["%% private", "Treated <!-- private"])
def test_a_comment_that_never_closes_is_refused(opening):
    with pytest.raises(ValueError, match="never closes"):
        export.strip_for_collaborator(f"# EXP01\n\n{opening}\n\nprivate too\n")
    assert "private" not in export.strip_for_collaborator(f"# EXP01\n\n# Log\n\n{opening}\n")


@pytest.fixture
def exp01(tmp_path, monkeypatch):
    """An experiment with a hub, a per-lineage note, a run record and a plan."""
    folder = tmp_path / "vault" / "Experiments" / "EXP01"
    folder.mkdir(parents=True)
    for name, role, text in (("EXP01", "hub", "Results\n\n## Log fold change\n\n```r\n# Log of the counts\n```"),
                             ("EXP01 — B cells", "", "Lineage\n\n## 3. Log (dated)\n\nprivate"),
                             ("EXP01 — run record", "run", "Bench"), ("EXP01 — next", "Planning", "Plan")):
        (folder / f"{name}.md").write_text(
            f"---\nexperiment_id: EXP01\nrole: {role}\n---\n\n# {name}\n\n{text}\n", encoding="utf-8")
    cfg = {"vault_root": str(tmp_path / "vault"), "projects": {"DEMO": {"vault_dir": "Experiments"}}}
    monkeypatch.setattr(export.lkconfig, "load", lambda: cfg)
    rendered = []
    monkeypatch.setattr(export, "render_pdf", lambda md, *_a: rendered.append(md))
    return rendered


def test_the_run_record_and_plans_are_left_out(exp01, capsys):
    """Every note with the experiment's id was merged into the PDF, the bench record included."""
    assert export.main(["--exp", "EXP01", "-y"]) == 0
    assert "Results" in exp01[0] and "Lineage" in exp01[0]
    assert "Bench" not in exp01[0] and "Plan" not in exp01[0]
    said = capsys.readouterr().out
    assert "left out   : EXP01 — run record.md (role: run" in said
    assert "left out   : EXP01 — next.md (role: planning" in said
    assert "kept       : 'Log fold change' and what follows, in EXP01.md" in said
    assert "cut        : '3. Log (dated)' and what follows, in EXP01 — B cells.md" in said
    assert "Log of the counts" in exp01[0] and "Log of the counts" not in said      # code is not a heading


def test_include_internal_exports_them(exp01, capsys):
    assert export.main(["--exp", "EXP01", "-y", "--include-internal"]) == 0
    assert "Bench" in exp01[0] and "Plan" in exp01[0]
    assert "left out" not in capsys.readouterr().out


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

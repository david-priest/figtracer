"""figtracer/canvas.py: `merge-layout` lines a merge canvas's table up with its heatmap.

The heatmap PNG and the canvas are drawn here: a white image with pale row labels on the left,
a cluster colour strip, and a heatmap body; a vault folder with `.obsidian/`, and a canvas whose
merging table carries more columns than the three that stay beside the heatmap.
"""
import json

import pytest
from PIL import Image, ImageDraw

from figtracer import canvas

N = 5
STRIP_X = (60, 84)
ROW_TOP, ROW_H = 40, 30
STRIP = [(228, 26, 28), (55, 126, 184), (77, 175, 74), (152, 78, 163), (255, 127, 0)]
TABLE = """| old_cluster | id_guess              | new_cluster  | %    | contributors |
| ----------- | --------------------- | ------------ | ---- | ------------ |
| 3           | CD3+ CD4+ CD8-        | CD4_positive | 31.2 | D1, D2       |
| **1**       | CD3+ CD4- CD8+        | CD8_positive | 22.5 | D2           |
| 5           | CD19+ CD20+           | B_cell       | 18.0 | D1, D2, D3   |
| 2           | CD14+ CD11c+          | monocyte     | 20.1 | D3           |
| 4           | CD3-lo, no CD4 or CD8 | other        | 8.2  | D1           |"""


def draw_heatmap(path, gap=2, rows=N):
    """A heatmap PNG: labels, a colour strip whose rows are `gap` px apart, and a body."""
    im = Image.new("RGB", (420, 320), "white")
    d = ImageDraw.Draw(im)
    for i in range(rows):
        top = ROW_TOP + i * ROW_H
        d.rectangle((10, top + 12, 40, top + 15), fill=(120, 120, 120))          # a row label
        d.rectangle((STRIP_X[0], top, STRIP_X[1], top + ROW_H - 1 - gap), fill=STRIP[i % len(STRIP)])
        for k in range(8):                                                      # heatmap cells
            v = (37 * i + 53 * k) % 200
            d.rectangle((90 + 25 * k, top, 90 + 25 * k + 24, top + ROW_H - 1), fill=(v, 40, 200 - v))
    d.rectangle((90, ROW_TOP + rows * ROW_H + 10, 280, ROW_TOP + rows * ROW_H + 14), fill=(90, 90, 90))
    im.save(path)


def make_canvas(tmp_path, table=TABLE, gap=2, rows=N):
    vault = tmp_path / "vault"
    (vault / ".obsidian").mkdir(parents=True)
    exp = vault / "Project" / "Experiments" / "EXP-1"
    (exp / "attachments").mkdir(parents=True)
    draw_heatmap(exp / "attachments" / "EXP-1_heatmap.png", gap=gap, rows=rows)
    doc = {"nodes": [
        {"id": "header", "type": "text", "text": "## EXP-1 merging table", "x": -40, "y": -300,
         "width": 900, "height": 200},
        {"id": "heatmap", "type": "file", "file": "Project/Experiments/EXP-1/attachments/EXP-1_heatmap.png",
         "x": 2400, "y": 0, "width": 800, "height": 600, "color": "4"},
        {"id": "merging-table", "type": "text", "text": table, "x": -40, "y": 0, "width": 1400, "height": 300},
        {"id": "notes", "type": "text", "text": "Observations\n- ", "x": -40, "y": 900, "width": 600, "height": 200},
    ], "edges": [], "metadata": {"version": "1.0-1.0", "frontmatter": {}}}
    path = exp / "EXP-1 — Lineage merging (advanced canvas).canvas"
    path.write_text(json.dumps(doc, ensure_ascii=False, indent="\t"), encoding="utf-8")
    return vault, path


@pytest.mark.parametrize("gap", [2, 0])
def test_heatmap_rows_read_from_the_colour_strip(tmp_path, gap):
    """Rows are found whether a white rule separates them (gap 2) or only their colour (gap 0)."""
    png = tmp_path / "h.png"
    draw_heatmap(png, gap=gap)
    W, H, runs = canvas.heatmap_rows(str(png))
    assert (W, H) == (420, 320)
    assert [t for t, _ in runs] == [ROW_TOP + i * ROW_H for i in range(N)]
    assert all(b - t + 1 in (ROW_H - gap, ROW_H - gap - 1, ROW_H - gap + 1) for t, b in runs)


def test_layout_keeps_three_columns_and_moves_the_rest(tmp_path):
    vault, path = make_canvas(tmp_path)
    assert canvas.find_vault(str(path)) == str(vault)
    before = canvas.parse_canvas_table(str(path))
    assert canvas.layout_main([str(path), "-y"]) == 0

    header, rows = canvas.parse_canvas_table(str(path))
    assert header == ["old_cluster", "new_cluster", "%"]
    # merge-table reads the same clusters, names and order as before
    old = {h: i for i, h in enumerate(before[0])}
    assert [[r[0], r[1]] for r in rows] == [[r[old["old_cluster"]], r[old["new_cluster"]]] for r in before[1]]
    assert [r[2] for r in rows] == ["31.2", "22.5", "18.0", "20.1", "8.2"]

    doc = json.loads(path.read_text(encoding="utf-8"))
    by = {n["id"]: n for n in doc["nodes"]}
    d_header, d_rows = canvas._read_table(by["details"]["text"], "cluster")
    assert d_header == ["cluster", "id_guess", "contributors"]
    assert [r[0] for r in d_rows] == ["3", "**1**", "5", "2", "4"]
    assert d_rows[2] == ["5", "CD19+ CD20+", "D1, D2, D3"]
    # node order: details after the table, heatmap last (drawn on top)
    assert [n["id"] for n in doc["nodes"]] == ["header", "merging-table", "details", "notes", "heatmap"]


def test_heatmap_scaled_and_placed_on_the_table_rows(tmp_path):
    _vault, path = make_canvas(tmp_path)
    canvas.layout_main([str(path), "-y"])
    by = {n["id"]: n for n in json.loads(path.read_text(encoding="utf-8"))["nodes"]}
    t, h, d = by["merging-table"], by["heatmap"], by["details"]
    scale = h["width"] / 420
    assert scale == pytest.approx(canvas.ROW_PX / ROW_H, rel=0.01)
    assert h["height"] == round(h["width"] * 320 / 420)
    assert h["x"] == t["x"] + t["width"] + canvas.HEATMAP_GAP_PX
    assert t["width"] == canvas.TABLE_MIN_WIDTH
    # the centre of every heatmap row sits on the centre of its table row
    first_centre = ROW_TOP + (ROW_H - 2 - 1) / 2
    for i in range(N):
        on_canvas = h["y"] + (first_centre + i * ROW_H) * scale
        assert on_canvas == pytest.approx(t["y"] + canvas.FIRST_ROW_CENTRE_PX + i * canvas.ROW_PX, abs=1.0)
    assert d["x"] == h["x"] + h["width"] + canvas.DETAILS_GAP_PX and d["y"] == t["y"]
    assert d["height"] == t["height"]


def test_second_run_keeps_edits_made_in_obsidian(tmp_path):
    """A name edited in the table, a reason edited in details and two rows swapped all survive,
    and details follows the table's new order."""
    _vault, path = make_canvas(tmp_path)
    canvas.layout_main([str(path), "-y"])
    once = path.read_text(encoding="utf-8")
    canvas.layout_main([str(path), "-y"])
    assert path.read_text(encoding="utf-8") == once           # idempotent

    doc = json.loads(once)
    by = {n["id"]: n for n in doc["nodes"]}
    h, rows = canvas._read_table(by["merging-table"]["text"], "old_cluster")
    rows[0][1] = "CD4_naive"
    rows[0], rows[1] = rows[1], rows[0]
    by["merging-table"]["text"] = canvas._format_table(h, rows)
    by["details"]["text"] = by["details"]["text"].replace("CD19+ CD20+", "CD19+ CD20+ CD27-")
    path.write_text(json.dumps(doc, ensure_ascii=False, indent="\t"), encoding="utf-8")

    canvas.layout_main([str(path), "-y"])
    by = {n["id"]: n for n in json.loads(path.read_text(encoding="utf-8"))["nodes"]}
    _h, rows = canvas._read_table(by["merging-table"]["text"], "old_cluster")
    assert [r[:2] for r in rows[:2]] == [["**1**", "CD8_positive"], ["3", "CD4_naive"]]
    _dh, d_rows = canvas._read_table(by["details"]["text"], "cluster")
    assert [r[0] for r in d_rows] == ["**1**", "3", "5", "2", "4"]
    assert d_rows[2][1] == "CD19+ CD20+ CD27-"


def test_dry_run_writes_nothing(tmp_path, capsys):
    _vault, path = make_canvas(tmp_path)
    before = path.read_text(encoding="utf-8")
    assert canvas.layout_main([str(path)]) == 0
    assert path.read_text(encoding="utf-8") == before
    assert "dry run" in capsys.readouterr().out


def test_a_table_of_three_columns_gets_no_details_node(tmp_path):
    table = "\n".join("| " + " | ".join(c for i, c in enumerate(canvas._split_row(l)) if i in (0, 2, 3)) + " |"
                      for l in TABLE.split("\n"))
    _vault, path = make_canvas(tmp_path, table=table)
    canvas.layout_main([str(path), "-y"])
    ids = [n["id"] for n in json.loads(path.read_text(encoding="utf-8"))["nodes"]]
    assert "details" not in ids and ids[-1] == "heatmap"


def test_row_count_mismatch_leaves_the_canvas_alone(tmp_path):
    _vault, path = make_canvas(tmp_path, rows=N - 1)
    before = path.read_text(encoding="utf-8")
    with pytest.raises(SystemExit, match="has 4 rows and the merging table 5"):
        canvas.layout_main([str(path), "-y"])
    assert path.read_text(encoding="utf-8") == before


def test_text_above_the_table_is_refused(tmp_path):
    _vault, path = make_canvas(tmp_path, table="Proposed names\n\n" + TABLE)
    with pytest.raises(SystemExit, match="text above the table"):
        canvas.layout_main([str(path), "-y"])


def test_details_naming_another_cluster_is_refused(tmp_path):
    _vault, path = make_canvas(tmp_path)
    canvas.layout_main([str(path), "-y"])
    doc = json.loads(path.read_text(encoding="utf-8"))
    by = {n["id"]: n for n in doc["nodes"]}
    by["details"]["text"] += "\n| 9 | stray | D1 |"
    path.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(SystemExit, match=r"clusters the merging table does not: \['9'\]"):
        canvas.layout_main([str(path), "-y"])


def test_missing_heatmap_node_names_the_file_nodes(tmp_path):
    _vault, path = make_canvas(tmp_path)
    with pytest.raises(SystemExit, match=r"no file node 'heatmap-k20'.*\['heatmap'\]"):
        canvas.layout_main([str(path), "--heatmap", "heatmap-k20"])

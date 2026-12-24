"""figtracer canvas — extract tabular data from Obsidian `.canvas` files, and lay one out.

`figtracer merge-table <canvas> [-o out.csv] [--cols old_cluster,new_cluster|all]`
`figtracer merge-layout <canvas> [--vault DIR] [--heatmap NODE] [-y]`  (see below)

Parses the markdown merge table embedded in an Obsidian "advanced canvas" and
emits it as CSV (stdout by default). This makes the canvas the single source of
truth for cluster->label merges: the analysis (R qmd) shells out to this rather
than maintaining a separate xlsx that can drift out of sync with the canvas.

The canvas stores a node whose text is a GitHub-flavoured pipe table beginning
with an `old_cluster` column; we locate that node, parse the table, and return
the requested columns.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys

from figtools.notefile import edit_note


def _split_row(s: str) -> list[str]:
    s = re.sub(r"^\s*\|", "", s)
    s = re.sub(r"\|\s*$", "", s)
    return [c.strip() for c in s.split("|")]


def _parse_pipe_table(block: list[str]):
    if len(block) < 2:
        return None
    header = _split_row(block[0])
    sep = _split_row(block[1])
    is_sep = bool(sep) and all(re.fullmatch(r":?-+:?", c or "") for c in sep)
    data = block[2:] if is_sep else block[1:]
    rows = []
    for line in data:
        r = _split_row(line)
        r = (r + [""] * len(header))[: len(header)]
        rows.append(r)
    return header, rows


def parse_canvas_table(path: str):
    """Return (header, rows) for the first old_cluster pipe table in a canvas."""
    with open(path, encoding="utf-8") as f:
        j = json.load(f)
    for n in j.get("nodes", []):
        if n.get("type") != "text" or not n.get("text"):
            continue
        lines = n["text"].split("\n")
        hdr_i = next((i for i, l in enumerate(lines)
                      if "old_cluster" in l and "|" in l), None)
        if hdr_i is None:
            continue
        block, i = [], hdr_i
        while i < len(lines) and "|" in lines[i]:
            block.append(lines[i])
            i += 1
        parsed = _parse_pipe_table(block)
        if parsed:
            header, rows = parsed
            header = [h.strip() for h in header]
            rows = [r for r in rows if any(c.strip() for c in r)]
            return header, rows
    raise SystemExit(f"merge-table: no 'old_cluster | ...' table found in {path}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="figtracer merge-table")
    ap.add_argument("canvas", help="path to the .canvas file")
    ap.add_argument("-o", "--out", help="write CSV here (default: stdout)")
    ap.add_argument("--cols", default="old_cluster,new_cluster",
                    help="comma-separated columns to emit, or 'all' (default: old_cluster,new_cluster)")
    args = ap.parse_args(argv)

    header, rows = parse_canvas_table(args.canvas)
    if args.cols == "all":
        cols = header
    else:
        cols = [c.strip() for c in args.cols.split(",")]
        miss = [c for c in cols if c not in header]
        if miss:
            raise SystemExit(
                f"merge-table: column(s) {miss} not in canvas table {header}")
    idx = [header.index(c) for c in cols]

    out = open(args.out, "w", newline="", encoding="utf-8") if args.out else sys.stdout
    try:
        w = csv.writer(out)
        w.writerow(cols)
        for r in rows:
            w.writerow([r[i] for i in idx])
    finally:
        if args.out:
            out.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())


# ── merge-layout: the merging table and its heatmap, row for row ─────────────
#
# `figtracer merge-layout <canvas> [-y]` lays out an existing merge canvas so that each row of the
# merging table sits level with its row of the heatmap: the table keeps old_cluster, new_cluster
# and the % column(s); the heatmap node is scaled so that one heatmap row is one table row tall
# and placed against the table's right edge; every other column moves, row for row, to a `details`
# node right of the heatmap, whose first column is `cluster` so that `merge-table` still finds one
# old_cluster table. The cells are read from the canvas as it is, so edits made in Obsidian stay.
#
# Measured on a canvas laid out by hand in Obsidian with the default theme font: a row of a pipe
# table in a text node is 29.8 canvas px tall (16 px text, line height 1.3, 4 px padding above and
# below, a 1 px rule) and the centre of the first data row is 62.5 px below the top of the node.
# Neither was checked against another theme or font size; correct them here if rows drift.
ROW_PX = 29.8
FIRST_ROW_CENTRE_PX = 62.5
TABLE_MIN_WIDTH = 500       # the three-column table node
HEATMAP_GAP_PX = 5          # from the table node's right edge to the heatmap's left edge
DETAILS_GAP_PX = 20         # from the heatmap's right edge to the details node
# A node is made wide enough that no cell wraps, since a wrapped row is taller than ROW_PX: each
# column as wide as its longest cell at CHAR_PX a character plus CELL_PAD_PX, plus NODE_PAD_PX.
# With these, the three-column tables of the hand-laid canvas come to 460-485 px, within the 500 px
# it was given.
CHAR_PX = 8.2
CELL_PAD_PX = 24
NODE_PAD_PX = 60
TABLE_FOOT_PX = 45          # below the last row, so that the node does not scroll
KEEP = ("old_cluster", "new_cluster")   # and every column whose name starts with "%"
DETAILS_ID = "details"


def _table_lines(text: str, first_col: str):
    """(lines, start, end): the text's lines and the span of the pipe table whose header starts
    with `first_col`; start and end are None when there is none."""
    lines = text.split("\n")
    for i, l in enumerate(lines):
        if "|" in l and _split_row(l)[:1] == [first_col]:
            j = i
            while j < len(lines) and "|" in lines[j]:
                j += 1
            return lines, i, j
    return lines, None, None


def _read_table(text: str, first_col: str):
    lines, i, j = _table_lines(text, first_col)
    if i is None:
        return None
    parsed = _parse_pipe_table(lines[i:j])
    if parsed is None:
        return None
    header, rows = parsed
    return [h.strip() for h in header], [r for r in rows if any(c.strip() for c in r)]


def _format_table(header: list[str], rows: list[list[str]]) -> str:
    w = [max([len(header[i])] + [len(r[i]) for r in rows]) for i in range(len(header))]
    line = lambda r: "| " + " | ".join(c.ljust(w[i]) for i, c in enumerate(r)) + " |"
    return "\n".join([line(header), "| " + " | ".join("-" * x for x in w) + " |"]
                     + [line(r) for r in rows])


def _key(cell: str) -> str:
    """A cluster id as a key: bold (`**12**`) is cosmetic in these tables."""
    return cell.replace("*", "").strip()


def _node_width(header: list[str], rows: list[list[str]], minimum: int) -> int:
    chars = sum(max(len(r[i]) for r in [header] + rows) for i in range(len(header)))
    return max(minimum, int(round(CHAR_PX * chars + CELL_PAD_PX * len(header) + NODE_PAD_PX)))


def heatmap_rows(png: str):
    """(width, height, rows) of a heatmap PNG; rows are the (top, bottom) pixel rows of each
    heatmap row, top to bottom, read from the cluster colour strip.

    The strip is the leftmost band, at least 3 px wide, of columns that are at least half as inked
    as the most inked column; labels and a frame line are thinner or paler. Down the middle of the
    strip a row is a run of one colour; a white rule or a change of colour ends it, and runs less
    than half the median height (anti-aliased edges) are dropped.
    """
    from PIL import Image, ImageChops

    im = Image.open(png).convert("RGB")
    W, H = im.size
    r, g, b = im.split()
    ink = ImageChops.darker(ImageChops.darker(r, g), b).point(lambda v: 255 if v < 235 else 0)
    frac = list(ink.resize((W, 1), Image.BOX).tobytes())
    top = max(frac)
    if top == 0:
        raise SystemExit(f"merge-layout: {png} is blank")
    x, band = 0, None
    while x < W:
        if frac[x] >= top / 2:
            x0 = x
            while x < W and frac[x] >= top / 2:
                x += 1
            if x - x0 >= 3:
                band = (x0, x - 1)
                break
        x += 1
    if band is None:
        raise SystemExit(f"merge-layout: no cluster colour strip found in {png}")
    xs = band[0] + min((band[1] - band[0]) // 2, 4)
    raw = im.crop((xs, 0, xs + 1, H)).tobytes()
    col = [tuple(raw[k:k + 3]) for k in range(0, len(raw), 3)]

    runs, start = [], None
    for y, px in enumerate(col + [(255, 255, 255)]):
        inked = min(px) < 235
        same = start is not None and inked and sum(abs(a - c) for a, c in zip(px, col[start])) <= 30
        if start is not None and not same:
            runs.append((start, y - 1))
            start = None
        if inked and start is None:
            start = y
    if not runs:
        raise SystemExit(f"merge-layout: the colour strip of {png} has no rows")
    heights = sorted(b - t + 1 for t, b in runs)
    median = heights[len(heights) // 2]
    return W, H, [(t, b) for t, b in runs if b - t + 1 > median / 2]


def find_vault(canvas: str) -> str | None:
    """The nearest folder above a canvas that holds `.obsidian/`: file nodes are relative to it."""
    d = os.path.dirname(os.path.abspath(canvas))
    while True:
        if os.path.isdir(os.path.join(d, ".obsidian")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def layout_canvas(doc: dict, vault: str, heatmap_id: str = "heatmap") -> dict:
    """Lay out a merge canvas (parsed JSON) in place; return what was done.

    Raises SystemExit when the canvas cannot be aligned: no old_cluster table, text above the
    table, no heatmap node, a details table that names other clusters or repeats a column, or a
    heatmap whose colour strip has a different number of rows from the table.
    """
    nodes = doc.get("nodes", [])
    by = {n.get("id"): n for n in nodes}
    table = next((n for n in nodes if n.get("type") == "text"
                  and _table_lines(n.get("text", ""), "old_cluster")[1] is not None), None)
    if table is None:
        raise SystemExit("merge-layout: no 'old_cluster | ...' table in the canvas")
    lines, i, j = _table_lines(table["text"], "old_cluster")
    if any(l.strip() for l in lines[:i]):
        raise SystemExit("merge-layout: the merging-table node has text above the table, so its rows "
                         "cannot be placed; move that text to another node")
    header, rows = _read_table(table["text"], "old_cluster")
    if "new_cluster" not in header:
        raise SystemExit(f"merge-layout: the merging table has no new_cluster column: {header}")
    heat = by.get(heatmap_id)
    if heat is None or heat.get("type") != "file":
        files = [n.get("id") for n in nodes if n.get("type") == "file"]
        raise SystemExit(f"merge-layout: no file node {heatmap_id!r} in the canvas "
                         f"(file nodes: {files}); name the heatmap node with --heatmap")

    keep = [k for k, h in enumerate(header) if h in KEEP or h.startswith("%")]
    move = [k for k in range(len(header)) if k not in keep]
    main_header = [header[k] for k in keep]
    main_rows = [[r[k] for k in keep] for r in rows]
    ids = [_key(r[0]) for r in rows]
    if len(set(ids)) != len(ids):
        raise SystemExit("merge-layout: a cluster appears twice in the merging table")

    details = by.get(DETAILS_ID)
    d_header, d_by = ["cluster"], {c: [] for c in ids}
    if details is not None:
        parsed = _read_table(details.get("text", ""), "cluster")
        if parsed is None:
            raise SystemExit(f"merge-layout: the {DETAILS_ID!r} node holds no 'cluster | ...' table")
        d_header, d_rows = parsed
        stray = [_key(r[0]) for r in d_rows if _key(r[0]) not in d_by]
        if stray:
            raise SystemExit(f"merge-layout: the {DETAILS_ID!r} table has clusters the merging table "
                             f"does not: {stray}")
        width = len(d_header) - 1
        d_by = {c: [""] * width for c in ids}
        for r in d_rows:
            d_by[_key(r[0])] = r[1:]
    both = [header[k] for k in move if header[k] in d_header[1:]]
    if both:
        raise SystemExit(f"merge-layout: column(s) {both} are in both the merging table and the "
                         f"{DETAILS_ID!r} table")
    d_header = d_header + [header[k] for k in move]
    d_rows = [[r[0]] + d_by[c] + [r[k] for k in move] for r, c in zip(rows, ids)]
    has_details = details is not None or len(d_header) > 1

    path = os.path.join(vault, heat["file"])
    if not os.path.exists(path):
        raise SystemExit(f"merge-layout: the heatmap file is not in the vault: {path}")
    W, H, runs = heatmap_rows(path)
    n = len(rows)
    if len(runs) != n:
        raise SystemExit(f"merge-layout: the colour strip of {heat['file']} has {len(runs)} rows and "
                         f"the merging table {n}; the canvas is left as it was")
    pitch = (runs[-1][0] - runs[0][0]) / (n - 1) if n > 1 else runs[0][1] - runs[0][0] + 1
    scale = ROW_PX / pitch
    first_centre = (runs[0][0] + runs[0][1]) / 2

    node_h = int(round(FIRST_ROW_CENTRE_PX + (n - 0.5) * ROW_PX + TABLE_FOOT_PX))
    x, y = table.get("x", 0), table.get("y", 0)
    table["text"] = "\n".join([_format_table(main_header, main_rows)] + lines[j:]).rstrip("\n")
    table["width"] = _node_width(main_header, main_rows, TABLE_MIN_WIDTH)
    table["height"] = node_h
    hw = int(round(W * scale))
    heat.update(x=x + table["width"] + HEATMAP_GAP_PX,
                y=int(round(y + FIRST_ROW_CENTRE_PX - first_centre * scale)),
                width=hw, height=int(round(hw * H / W)))
    if has_details:
        if details is None:
            details = {"id": DETAILS_ID, "type": "text"}
        details.update(text=_format_table(d_header, d_rows), x=heat["x"] + hw + DETAILS_GAP_PX, y=y,
                       width=_node_width(d_header, d_rows, TABLE_MIN_WIDTH), height=node_h)

    # The details node follows the table, and the heatmap is listed last so it is drawn on top.
    order = [m for m in nodes if m is not heat and m is not details]
    if has_details:
        order.insert(order.index(table) + 1, details)
    doc["nodes"] = order + [heat]
    return {"rows": n, "image": (W, H), "pitch": pitch, "scale": scale,
            "table": table, "heatmap": heat, "details": details if has_details else None}


def layout_main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="figtracer merge-layout",
        description="Line up a merge canvas's table with its heatmap, row for row; columns other "
                    "than old_cluster, new_cluster and % move to a 'details' node. Dry run unless -y.")
    ap.add_argument("canvas", help="path to the .canvas file")
    ap.add_argument("--vault", help="vault root the file nodes are relative to "
                                    "(default: the nearest folder above the canvas with .obsidian/)")
    ap.add_argument("--heatmap", default="heatmap", help="id of the heatmap file node (default: heatmap)")
    ap.add_argument("-y", "--yes", action="store_true", help="write the canvas (default: dry run)")
    args = ap.parse_args(argv)

    vault = args.vault or find_vault(args.canvas)
    if vault is None:
        raise SystemExit("merge-layout: no .obsidian folder above the canvas; pass --vault")
    res = {}

    def layout(text: str) -> str:
        doc = json.loads(text)
        res.update(layout_canvas(doc, vault, args.heatmap))
        return json.dumps(doc, ensure_ascii=False, indent="\t")
    if args.yes:
        edit_note(args.canvas, layout)
    else:
        with open(args.canvas, encoding="utf-8") as f:
            layout(f.read())

    geo = lambda m: f"{m['x']},{m['y']} {m['width']}x{m['height']}"
    W, H = res["image"]
    print(f"{os.path.basename(args.canvas)}\n"
          f"  rows {res['rows']}, image {W}x{H} px, row pitch {res['pitch']:.2f} px, scale {res['scale']:.5f}\n"
          f"  table   {geo(res['table'])}\n  heatmap {geo(res['heatmap'])}")
    if res["details"]:
        print(f"  details {geo(res['details'])}")
    if args.yes:
        print("  written")
    else:
        print("  dry run: add -y to write the canvas")
    return 0

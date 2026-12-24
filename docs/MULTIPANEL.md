# Multipanel figures: the figure spec

`figtracer fig assemble <spec.yaml>` composes single-panel SVGs into one labelled figure at a journal's width, and `figtracer fig embed <spec.yaml> --note <note.md>` also renders it to PNG and writes it into a note. Re-running either after a panel is re-saved rebuilds the figure from the panels' newest renders; `figtracer fig watch <spec.yaml>` re-runs it when a panel changes. `embed` rebuilds the heading, the picture, the provenance table and the font notes of its section of the note. Whatever else has been written in the section is kept, below the provenance table; the legend it belongs to is then left as it is, also when the panels change. A legend that is still the skeleton follows the panels.

## A spec

```yaml
figure: Fig2                        # name of the figure; default: the spec's file name
journal: generic                    # a profile in figtools/config/journals.yaml
artboard: {width: full, height: auto}
manifest: "../outputs"              # where to look up panel titles
panels:
  - {label: A, src: "example_scatter",   cell: [0, 0]}
  - {label: B, src: "example_heatmap",   cell: [0, 1]}
  - {label: C, src: "panels/legend.svg", cell: [1, 0], colspan: 2}
```

## Keys

| key | default | meaning |
|---|---|---|
| `figure` | the spec's file name, without extension | The figure's name. `embed` names the note section and the preview `attachments/<figure>_figtools.png` after it. |
| `journal` | `sci_immunol` | A journal profile from `figtools/config/journals.yaml`: column widths, maximum height, minimum font size, hairline stroke width, and panel-label style. The shipped profiles are `sci_immunol` (Science Immunology) and `generic`. Name one explicitly; the default is the profile of the journal figtracer was first written for. A machine sets another default once, for every spec without `journal:`: `figtools: {journal: generic}` in `~/.config/labkit/config.yaml`, or `FIGTRACER_JOURNAL=generic`, which wins over the file. |
| `artboard.width` | `full` | A width of the profile (`single`, `oneandhalf`, `full`) or a number of cm. |
| `artboard.height` | `auto` | `auto` (the height of the content plus the margin) or a number of cm. |
| `manifest` | none | A folder searched for `MANIFEST.jsonl` files, or one `MANIFEST.jsonl`, used to resolve a panel `src` that is a title. `--manifest` on the command line replaces it. |
| `margin_pt` | 4 | Margin around the figure, in pt. |
| `gap_pt` | 6 | Gap between grid cells, in pt. |
| `labels` | the profile's `default_label` | Panel-label style: `font`, `weight`, `size_pt`. Keys given here override the profile's. |
| `clip_clean` | `canvas` | Clip paths removed from each panel: `canvas` drops clips that cover the whole panel, `all` also drops plot-area clips (check the render), `none` keeps them. `--clip-clean` overrides it. |
| `white_clean` | `chrome` | White removed from each panel: `chrome` removes white backgrounds and white frames, `backgrounds` white fills only, `off` nothing. Coloured fills are never touched. |
| `enforce_hairline` | `true` | Raise strokes thinner than the profile's hairline width to it. `--no-hairline` turns it off. |
| `fix_fonts` | `false` | Raise text below the profile's minimum font size to it after assembly. Making the text larger where the panel is drawn is preferred; `--fix-fonts` turns this on. |
| `panels` | required | The panels, below. |

## Panels

| key | meaning |
|---|---|
| `src` | A path to an SVG file, or a figure title resolved through `manifest` to the newest SVG render of that title. Assembly reads SVG only. |
| `label` | The letter drawn at the panel's top left. Optional. |
| `cell: [row, col]` | Grid placement, counted from 0. Columns are of equal width across the figure; each panel is scaled to the width of its cell, keeping its aspect ratio, and each row is as tall as its tallest panel. |
| `colspan` | Number of columns a grid panel spans. Default 1. |
| `at_cm: [x, y]` | Free placement instead of `cell`: the panel's top left, in cm from the figure's top left. |
| `width_cm` or `scale` | With `at_cm`: the panel's width in cm, or a scale factor. Default scale 1. |

Every panel needs `cell` or `at_cm`.

## What it reports

`assemble` prints a JSON report: the artboard size in cm, and for each panel its source, the smallest font size after scaling, and whether that size is below the profile's minimum. It exits 2 when the figure is not `data_safe`: the assembled figure does not hold the same number of each kind of geometry element as its panels together, so something was dropped or added on the way. `figtracer fig check <compiled.svg> --journal <key>` checks a compiled figure against a profile on its own.

## Requirements

`assemble` needs only the Python package. `embed` and `watch --note` also render the compiled SVG to PNG with headless Chrome or Chromium, found on the usual paths or named with `FIGTRACER_CHROME`.

## A new journal

The profiles ship inside the package, in `figtools/config/journals.yaml`. A new journal is a block copied there under a new key, with that journal's widths and limits, in a clone or as a contribution; `journal: <key>` in a spec then uses it.

# Cross-language CyTOF example (R + Python → one lab note)

A worked example of the figtracer figure-provenance loop on **two public CyTOF datasets**, one analysed in **R** and one in **Python** (with `scanpy`). Both save their figures through a figtracer saver, so both land in **one `outputs/MANIFEST.jsonl`**, and figtracer pulls figures from both languages into a single, provenance-tracked lab note. This is the core figtracer claim, end to end, on data anyone can download.

figtracer does **not** ship the data: see [`DATASETS.md`](DATASETS.md) for the sources, citations and licences, and the download instructions below.

## What it produces

| Arm | Dataset | Saver | Figures |
|---|---|---|---|
| R ([`mpn_seekit.qmd`](mpn_seekit.qmd)) | MPN PBMC (Zenodo 7982165) | `f2()`: the bundled saver's alias, or seekit's | heatmap · UMAP · abundance-by-condition |
| Python / scanpy ([`hiv_scanpy.py`](hiv_scanpy.py)) | HIV PBMC (Zenodo 7986013) | `figtracer.savefig()` | UMAP · marker heatmap · abundance-by-timepoint |

## Prerequisites

- **figtracer:** `uv tool install "git+https://github.com/david-priest/figtracer.git"` for the `figtracer` command. The Python arm imports figtracer, so install it into the environment that runs `hiv_scanpy.py` as well: `python -m pip install "git+https://github.com/david-priest/figtracer.git"`.
- **R arm:** the notebook needs [CATALYST](https://bioconductor.org/packages/CATALYST/) and [seekit](https://github.com/david-priest/seekit), installed in R with `BiocManager::install("CATALYST")` and `remotes::install_github("david-priest/seekit@v0.0.0.9000")`. It clusters with CATALYST's `cluster()` (FlowSOM, then ConsensusClusterPlus metaclustering to 20), plots with seekit's `plotExprHeatmap1()` and `plotDR2()`, and saves with seekit's `f2()`, which writes the same MANIFEST lines as the saver figtracer ships. A PDF (`format = "pdf"`) is written with Arial embedded, which needs the Arial font and Ghostscript installed.
- **Python arm:** `pip install scanpy anndata matplotlib`.

## 1. Get the data

Download each dataset from its Zenodo record into `./data/` (or point `FIGTRACER_EXAMPLE_DATA` at wherever you keep it):

- MPN: `MPN_sce.RData` from <https://doi.org/10.5281/zenodo.7982165>
- HIV: `A5248_subsample.h5ad` from <https://doi.org/10.5281/zenodo.7986013>

## 2. Run both arms

```bash
# R arm — render the qmd (Quarto/RStudio), or run its chunks. Writes 3 figures + MANIFEST lines.
quarto render mpn_seekit.qmd

# Python arm — appends 3 more figures to the SAME outputs/MANIFEST.jsonl.
python hiv_scanpy.py
```

Both write under `outputs/` (git-ignored; regenerated on each run). The `.here` marker in this folder makes either saver resolve `outputs/` here rather than at the repo root.

## 3. Check the manifest

```bash
figtracer fig doctor outputs            # integrity-check the shared manifest (should be 0 errors)
```

`outputs/MANIFEST.jsonl` now holds six figures, three from R and three from Python, each with its title, source file and git commit. `vault/` shows the note those figures make, a section per arm and a provenance table; it was written once, by hand, from an earlier run.

This folder is not an experiment, so `figtracer figrun` and `figtracer figsync` cannot run on it as it stands: there is no project registry, and figrun runs only a notebook in an experiment's `analysis/` folder. To have figrun render the R arm and figsync keep a note current, make an experiment ([docs/GETTING_STARTED.md](../../docs/GETTING_STARTED.md), "Your own analysis") and copy `mpn_seekit.qmd` into its `analysis/` folder as `<experiment id>.qmd`. The `cluster` chunk calls `cluster()`, which figrun treats as processing when the `cytof` preset is on: run that chunk once yourself, or name it with `--allow-expensive`.

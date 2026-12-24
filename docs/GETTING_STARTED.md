# Getting started: the figure loop on a small analysis

`figtracer demo` runs the whole loop on a small Python analysis in a folder of its own: it renders a figure and a table, places them in a lab note, changes the analysis, renders again, updates the note in place, and checks the note's numbers. It needs Python only: no R, plotting library, Chrome, configuration or data. It writes into the demo folder, apart from figrun's timing records and the note locks in `~/.local/state/figtracer/`.

## 1. Install and run

```bash
uv tool install "git+https://github.com/david-priest/figtracer.git"
figtracer demo
```

The demo prints what it did:

```text
  1. experiment  registered project DEMO in figtracer-projects.yaml and
                 scaffolded experiment DEMO-cell-counts: a note, a notebook, outputs/
  2. render      figrun ran chunks count-table and count-figure of the notebook,
                 saving figure cell_counts_bar and table cell_counts with a MANIFEST record each
  3. place       figsync put both in the note's Results section, below a sentence
                 typed by hand: "Treatment recovered 19 cells"
  4. change      the demo edited the notebook: Treatment 19 -> 23 cells, blue -> orange bars
  5. re-render   figrun ran the two chunks again
  6. sync        figsync replaced the figure and the table in the note, in place
  7. check       notecheck: the note says 19: a run before the edit printed it; the current outputs do not hold it
```

Each step is a figtracer command run in the demo folder; `figtracer-demo/demo-log.txt` holds the full output of every one. [`examples/minimal`](../examples/minimal) holds a copy of the note, notebook, chart and output.

## 2. What the steps were

1. **A registry and an experiment.** figtracer finds an experiment's notebook, outputs and note through a project registry. The demo writes one into its own folder, `figtracer-projects.yaml`, which every command run in that folder or below it finds, the way git finds `.git`. It then scaffolds experiment `DEMO-cell-counts` with the code behind `figtracer new`: a note under `Lab notes/` and an experiment folder under `Analysis/`.
2. **Render.** The notebook, `Analysis/DEMO-cell-counts/analysis/DEMO-cell-counts.qmd`, has labelled Python chunks. `figtracer figrun` ran the two target chunks headlessly, with the chunk they depend on. `savetable()` wrote `outputs/cell_counts.csv`, `savefig()` wrote a PNG, and each appended a record to `outputs/MANIFEST.jsonl` naming the notebook and chunk.
3. **Place.** `figtracer figsync place` wrote an image embed and a table block into the note, under a sentence the demo wrote as a person would.
4. **Change.** The demo edited two values in the notebook.
5. **Re-render.** `figrun` ran the same chunks again. The MANIFEST now holds two records for each title.
6. **Sync.** `figtracer figsync sync` copied the newest render to the note's attachment and rewrote the table block from the newest CSV. The note still holds one figure and one table, and the sentence around them is unchanged.
7. **Check.** `figtracer notecheck` read every number in the note's Results section and looked for it in the current outputs. It found 12, 23 and 15 in the table, and reported 19, which only the run before the edit printed.

## 3. Try it yourself

From the demo folder:

```bash
cd figtracer-demo
```

Correct the sentence in `Lab notes/DEMO-cell-counts/DEMO-cell-counts.md` to say 23, then check the note again; it reports no findings. `--check` makes it exit 1 while it reports any:

```bash
figtracer notecheck --exp DEMO-cell-counts --check
```

Change `COUNTS` or `BAR_COLOR` in the notebook, then render and sync:

```bash
figtracer figrun --exp DEMO-cell-counts count-table count-figure
figtracer figsync sync --exp DEMO-cell-counts -y
```

If figrun stops on `ModuleNotFoundError: No module named 'figtracer'`, the `python3` on your `PATH` does not have figtracer installed (a `uv tool` install keeps it in its own environment). Pass the interpreter the demo printed, `--python <path>`, or install figtracer into the environment that runs your notebooks.

See what the note embeds and whether each embed is current:

```bash
figtracer figsync drift --exp DEMO-cell-counts
```

`figtracer demo` run again in the folder re-renders, syncs and checks, and keeps your edits.

## 4. The demo folder

```text
figtracer-demo/
├── figtracer-projects.yaml        the project registry for this folder
├── README.md
├── demo-log.txt                   output of every command the demo ran
├── Lab notes/
│   └── DEMO-cell-counts/
│       ├── DEMO-cell-counts.md                         the note
│       ├── DEMO-cell-counts — Figure provenance (auto).md
│       └── attachments/DEMO-cell-counts_cell_counts_bar.png
└── Analysis/
    └── DEMO-cell-counts/
        ├── analysis/DEMO-cell-counts.qmd               the notebook
        ├── outputs/
        │   ├── MANIFEST.jsonl                          one record per save
        │   ├── cell_counts.csv                         the table, overwritten each run
        │   └── YYYY-MM-DD_DEMO-cell-counts/            every figure render, kept
        ├── session.log                                 what each figrun run printed
        └── data/  protocol/  scripts/  deck/  runs/    empty; part of the scaffold
```

## 5. Your own analysis

**Saving.** Anywhere, with no registry, a saver writes the file and its MANIFEST record:

```python
from figtracer import savefig, savetable
savefig(fig, title="example_scatter", embed=True)   # a matplotlib or plotly figure
savetable(df, "example_counts")
```

```r
source(system2("figtracer", "r-saver", stdout = TRUE))
saveFig(p, title = "example_scatter", embed = TRUE)
saveTable(counts, title = "example_counts")
```

A Python analysis needs `figtracer` installed in its own environment (`python -m pip install "git+https://github.com/david-priest/figtracer.git"`); the `uv tool` install provides only the command.

**The note and the checks.** `figsync`, `figrun` and `notecheck` work on an experiment: an analysis folder whose note the registry can find. Two ways to have a registry:

- **One per project folder.** Copy the demo's `figtracer-projects.yaml` into your project folder and edit it: `vault_root` is where notes live, and each project's `data_root` is where its experiment folders live, both relative to the file.
- **One per machine.** `figtracer init --vault-root <notes folder>` writes `~/.config/labkit/config.yaml` and seeds a `projects.yaml` beside it to edit. [FULL_SYSTEM.md](FULL_SYSTEM.md) describes this setup.

Then make the experiment:

```bash
figtracer new --project <NAME> --id <NAME>-<short-name> "<short title>"
```

It writes the note under `vault_root` and the experiment folder `<data_root>/<id>/`, with `analysis/<id>.qmd`, `outputs/` and `data/`. Without `--id` the id is `<NAME>-<date>-A`. The notebook it writes is an R stub; `--analysis-template python` writes one of `{python}` chunks instead. figrun runs only a notebook inside the experiment's `analysis/` folder, so bring an existing analysis into that layout rather than pointing the note at another folder.

Records carry a git commit only when the experiment folder is in a git repository; the demo's is not, so its provenance shows `-`.

`notecheck` reports findings and exits 0; `notecheck --check` exits 1 when it finds any, for a script or CI. `figrun --changed` re-renders the figure and table chunks saved before the notebook's last edit.

**Further.** [NOTEBOOKS.md](NOTEBOOKS.md) is the notebook contract figrun relies on (labelled chunks, chunk roles, savers), with a minimal R and Python notebook. [MANIFEST.md](MANIFEST.md) is the record a saver writes. The [CyTOF example](../examples/cytof) analyses public data in R and in Python into one note.

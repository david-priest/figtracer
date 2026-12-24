<h1 align="center">
  <img src="docs/assets/figtracer-logo.png" alt="figtracer" width="320">
</h1>

<p align="center"><b>Keep your lab notes in step with your analysis.</b></p>

<p align="center">Sync figures and tables from R or Python into Markdown notes, trace them to their source, and check the numbers in your write-up.</p>

<p align="center">
  <a href="https://doi.org/10.5281/zenodo.21288979"><img src="https://img.shields.io/badge/DOI-10.5281%2Fzenodo.21288979-08264c" alt="DOI: 10.5281/zenodo.21288979"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-08264c" alt="License: MIT"></a>
  <a href="https://github.com/david-priest/figtracer/actions/workflows/ci.yml"><img src="https://github.com/david-priest/figtracer/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="#the-figure-loop"><img src="https://img.shields.io/badge/analysis-R_%C2%B7_Python-08264c" alt="Analysis in R and Python"></a>
  <a href="#how-it-works"><img src="https://img.shields.io/badge/notes-Markdown_%C2%B7_Obsidian-08264c" alt="Markdown and Obsidian notes"></a>
  <a href="#optional-let-a-coding-agent-operate-it"><img src="https://img.shields.io/badge/coding_agents-supported-08264c" alt="Coding agents supported"></a>
</p>

<p align="center">
  <a href="docs/GETTING_STARTED.md"><img src="https://img.shields.io/badge/Try_the_demo-getting_started_%E2%86%92-0866ff?style=for-the-badge&amp;labelColor=0866ff" alt="Try the demo: getting started"></a>
</p>

<p align="center">
  <a href="docs/GETTING_STARTED.md"><b>Get started</b></a> · <a href="#how-it-works">How it works</a> · <a href="#optional-let-a-coding-agent-operate-it">Use with a coding agent</a>
</p>

figtracer keeps saved figures and tables connected to the notebooks that made them and to the Markdown notes that show them. It works through a documented manifest contract and labelled notebook chunks, so it does not depend on the analysis or plotting library: notebooks may be written in R or Python, and no lab-specific package is needed. It does three things.

Figures and tables reach the note through a manifest. Each save appends one line recording the title, the notebook and chunk, and the git commit when the analysis is in a git repository. The note embeds by title, and `figtracer figsync sync` replaces every embedded figure and table with its newest version and writes a provenance index beside the note.

Figures are re-rendered from the notebook. `figtracer figrun` executes a notebook's figure and table chunks headlessly, by label, in R or Python, so a changed colour, threshold or axis label is drawn again without reopening the session. It runs chunk bodies verbatim, so it cannot draw anything the notebook does not define.

Numbers in the note are checked against the outputs. `figtracer notecheck` reports every number in a note that no current chunk, saved table or ledger produced, and names the chunk that last produced it.

It exists because the write-up usually lives in a different document from the analysis. A lab note, an Obsidian vault or a manuscript draft is not rebuilt when the notebook is re-run, so its figures go stale and its numbers drift, and nothing reports either. figtracer is the render step and the check for that document.

![figtracer workflow: R or Python analysis saves figures and tables with a source record; sync updates them in a Markdown or Obsidian lab note. Results remain traceable to the notebook, chunk and git commit. A person defines the analysis, and an agent can render, sync and check it.](docs/figtracer-map.svg)

## Try it

```bash
uv tool install "git+https://github.com/david-priest/figtracer.git"
figtracer demo
```

`figtracer demo` runs the whole loop on a small Python analysis, in a folder of its own: it scaffolds an experiment, renders a figure and a table with `figrun`, places them in a lab note with `figsync`, edits the analysis and renders again, updates the note in place, and has `notecheck` report the number in the note's prose that the new run no longer produced. It needs Python only: no R, plotting library, Chrome, configuration or data. It ends by saying what to try next.

The [getting-started guide](docs/GETTING_STARTED.md) explains each step and how to set up your own analysis, and
[`examples/minimal`](examples/minimal) holds a copy of the demo's note and output.

## How it works

Every figure or table save, from R, Python or a file registered from another renderer, appends one line to `MANIFEST.jsonl` in the analysis's `outputs/` folder: the title, the notebook and chunk that made it, the git commit at that moment (empty outside a git repository), and for a figure its size. The manifest is append-only, so it also holds each artefact's history. The contract is written down in [docs/MANIFEST.md](docs/MANIFEST.md).

A note embeds a figure by title. `figtracer figsync sync` resolves each embedded title to its newest render, rasterises it to a stable filename beside the note, regenerates every placed table from its CSV, and writes a provenance index listing the source and commit of everything in the note. After the analysis is re-run, the same command brings the note up to date without touching its prose, and `figsync drift` reports any embed whose attachment is older than the newest render.

Two commands run the loop in the other direction. `figrun` takes an edit to the notebook back to a render, and `notecheck` takes a number in the note back to the chunk that produced it. Both rely on labelled chunks and on savers that write the manifest line, and figrun also reads a role a chunk declares; [docs/NOTEBOOKS.md](docs/NOTEBOOKS.md) states the notebook contract for R and Python.


Saving a figure or table with its record is one function call in an analysis you already have, with any directory layout and no setup. `figsync`, `figrun` and `notecheck` work on an experiment: they find the notebook, its outputs and its note through a project registry. The registry can be one file, `figtracer-projects.yaml`, in the project folder, which every command run in that folder or below it finds; `figtracer demo` writes one, and [docs/GETTING_STARTED.md](docs/GETTING_STARTED.md) shows how to set one up for your own analysis. A project dashboard and the end-of-session `sync` are a separate layer on top, described below.

## The figure loop

Notes can be in any Markdown editor, and notebooks in R or Python.

```r
# R: the saver that ships with the installed figtracer CLI
source(system2("figtracer", "r-saver", stdout = TRUE))
saveFig(p, title = "example_scatter", embed = TRUE)   # -> a figure + a MANIFEST line
saveTable(counts, title = "example_counts")    # -> outputs/example_counts.csv + a MANIFEST line
```

```python
# Python or Jupyter: the same layout and MANIFEST contract, no R
from figtracer import savefig, savetable
savefig(fig, title="example_scatter", embed=True)     # -> a figure + a MANIFEST line
savetable(counts, "example_counts")            # -> outputs/example_counts.csv + a MANIFEST line
```

```bash
# Existing SVG/PDF/PNG — preserve its source and generator in the same contract:
figtracer fig register method_flow.svg --title fixation_method_flow \
  --source-kind generated-svg --generator "python render_method_flow.py"
```

`embed = TRUE` marks a figure for the note. Figure savers default to FALSE, so a figure saved without it is recorded but not placed, synced or reported unplaced; table savers default to TRUE. The figure is then in the manifest, and the note can follow its latest render:

- `figtracer figsync place <title> --note <note> -y` — write the embed into a note, in Markdown,
  HTML or Obsidian wikilink form.
- `figtracer figsync sync` — rasterise the newest render of every embedded title to its stable
  attachment, and rewrite the provenance index.
- `figtracer figsync drift` — report embeds that are stale, not yet materialised, have no
  registered source, or were saved by a chunk or under a title that is no longer in the notebook.
- `figtracer fig embed <spec.yaml>` — compose panels into a multipanel figure ([spec format](docs/MULTIPANEL.md)) and write it into a
  note; `figtracer fig watch` keeps it live. `figtracer fig doctor` integrity-checks the manifest.

Embeds are standard Markdown or HTML by default, so they render anywhere. `--link-style obsidian`
writes Obsidian wikilinks instead, which carry the native resize handle. A Python analysis
must have `figtracer` installed in its own environment; command-line tools installed by `uv tool`
are intentionally isolated.

Figure tools for PDF renders (`fig rasterise`) and VectorCraft documents (`fig superscript`), and the Arial policy of the bundled R saver, are in [docs/FIGURE_TOOLS.md](docs/FIGURE_TOOLS.md).

## Re-rendering from the notebook

Change an axis label, a threshold or a colour, and the figure has to be made again. `figrun` does that from the command line, from the `.qmd` itself, for R and Python chunks.

![A blue response plot is redrawn in orange after a notebook edit: figrun loads the saved analysis, runs prerequisites and the selected plot chunk, skips configured expensive chunks and verifies the new render; figsync then replaces the note's embedded figure in place, without reopening the analysis session](docs/figtracer-figrun.svg)

```bash
figtracer figrun --exp EXP01 --list          # what the notebook holds, and how each chunk is classified
figtracer figrun --exp EXP01 example_scatter # re-render named chunks
figtracer figrun --exp EXP01 --changed       # every figure and table chunk whose newest save predates the notebook's last edit
figtracer figrun --exp EXP01 --awaiting      # chunks whose figures or tables are flagged for a note and have no record
```

figrun runs a notebook in the experiment's `analysis/` folder whose chunks carry unique `#| label:` options and save through a compatible saver. [docs/NOTEBOOKS.md](docs/NOTEBOOKS.md) states that contract in one place, with what figrun guarantees and refuses and a minimal R and Python notebook.

It executes chunk bodies taken verbatim from the `.qmd`, by label, so it cannot draw anything that is not already in the notebook. The notebook remains the definition of what the figure is, and `figrun` only runs it. Prerequisites are worked out by dataflow analysis of the parse tree, so there is no chunk graph to maintain by hand, and figure calls in prerequisite chunks are muted, so nothing re-renders by accident.

Chunks that rebuild the analysis object itself, such as clustering, embedding, merging and saving the checkpoint, are skipped unless you name them with `--allow-expensive`, once figrun knows them as processing: a chunk that declares `#| figrun-role: processing`, or one that calls a function on the expensive list in force. No list is in force until you set one; the opt-in `cytof` preset holds one lab's ([docs/FIGRUN.md](docs/FIGRUN.md)). Re-running those invalidates every figure drawn at a level applied afterwards, and can destroy state that no chunk can reproduce, such as gates drawn by hand in an interactive app. The chunk that reloads the saved object is run even when the notebook marks it `eval: false`, because headlessly it is the only source of the object.

Each render is verified before success is reported: the new manifest line must sit under this experiment's `outputs/`, point at this notebook, carry the chunk label, and refer to a file that is not a blank device. The chunk label is stamped into the manifest line, which is what makes `--changed` exact for figures whose titles are built at run time.

R chunks need `jsonlite`, `codetools`, `here` and `knitr`; Python chunks need only `figtracer` in the notebook's environment. Interpreters, chunk roles (`#| figrun-role:`), the call-list presets and the `figrun:` configuration are in [docs/FIGRUN.md](docs/FIGRUN.md).

## Numbers and tables

A figure in a note has a manifest line behind it. A number typed into the prose, or a table typed in by hand, has nothing, and it is the number that goes wrong: a value copied from an earlier run, a confidence bound hand-computed and off by one unit, two table rows transposed. `notecheck` and `saveTable()` close that gap.

A table is saved like a figure and becomes a first-class artefact. `saveTable(df, "cluster_medians")` in R or `savetable(df, "cluster_medians")` in Python writes `outputs/cluster_medians.csv`, overwritten in place, and a manifest line with `kind: table`. `figtracer figsync place cluster_medians --table --note <note> -y` writes the table into the note between markers, and `figsync sync` regenerates the block whenever the CSV changes, leaving the prose around it alone.

`figtracer notecheck --exp EXP01` then checks every number in the experiment's notes against what the analysis currently produces: the saved tables, each chunk's console output from the newest run that ran it, and the experiment's protocol and run ledgers. A number nothing current produced is reported as unsourced; one that an earlier run produced and the current one does not is reported as stale, with the run that last produced it. Years, clock times (`12:49`), ISO dates, compound durations (`2 h 10 min`), identifiers such as PMIDs and catalogue numbers, a note's dated `# Log` and planning notes are exempt. A single number with a unit (`6 h`, `10 min`, `5 µm`) is checked, because it can be a result, such as a median time or a size. A protocol value in a caption or a methods paragraph is kept out of the check by `notecheck_sections:` in the note's frontmatter, which names the headings that make claims, or by a `<!-- notecheck: off -->` ... `<!-- notecheck: on -->` block around it. A dilution written `1:N` (`1:50`, `1:100`, `1:2,000`) is bench notation and is not checked at any length; any other ratio (`3:1`) is read as two numbers unless it parses as a clock time. `figtracer sync` runs the check before it commits and stops on findings.

```bash
figtracer notecheck --exp EXP01                 # report, notes and recorded decks or documents alike
figtracer notecheck --exp EXP01 --where 0.954   # which chunk, table or ledger produced this value
figtracer notecheck --exp EXP01 --json --attribute   # every sourced number with its source, for an agent or CI
figtracer notecheck --project PAPER --also EXP01 --also EXP02   # a manuscript recorded at the project
```

Section scoping (`notecheck_sections:`), exemptions, decks and Word documents, and the console log notecheck reads are in [docs/NOTECHECK.md](docs/NOTECHECK.md).

## Decks and Word documents

A deck and a manuscript carry the same figures and numbers as the note and leave the lab, so they are kept honest the same way ([docs/DOCUMENTS.md](docs/DOCUMENTS.md)). A deck built with `figtracer.deck.DeckBuild` places each figure from its newest render and tags the picture with the render it came from; a Word document has each of its figures tagged once by position (`figtracer document tag paper.docx --fig 2 --title gating_strategy --exp EXP01`) and is never rebuilt. Either file is recorded in the MANIFEST with its hash (`kind: deck` or `document`), `figsync drift` says which slide or paragraph is behind the outputs, `figsync sync` replaces a stale picture's pixels in place, and `notecheck` reads the numbers on every slide and in every paragraph.

```bash
figtracer deck inspect "deck/results (full).pptx"               # what it embeds, its properties and record
figtracer deck check --exp EXP01                                 # every recorded deck against the newest renders
figtracer document tag paper.docx --fig 2 --title gating_strategy --exp EXP01
figtracer document swap paper.docx --title gating_strategy --exp EXP01 -y   # the newest render, in place
figtracer document record paper.docx --project PAPER --title manuscript
```

## The full experiment system (optional)

figtracer can also scaffold experiments, track the acquisitions inside one, maintain a project dashboard and close out a session. None of this is needed for the demo or the figure loop.

```text
figtracer new       scaffold a fully cross-linked experiment: note + protocol/data/analysis/outputs dirs
figtracer run       one acquisition inside an experiment: run.yaml ledger + a Runs table in the note
figtracer index     rebuild a project's Mission Control dashboard (every experiment by status)
figtracer data      a content-addressed registry of analysis objects (.qs2/.rds/.RData)
figtracer doctor    profile-aware QMD checks for internal, collaborator, and publication views
figtracer sync      end-of-session roundup: figures and tables -> note -> notecheck -> dashboard -> git commit
figtracer export    a clean collaborator-facing PDF of an experiment's notes
```

Follow the [full experiment-system setup](docs/FULL_SYSTEM.md) when you want that layer, and
[docs/RUNS.md](docs/RUNS.md) for experiments with more than one acquisition.
Two commands serve particular setups and sit under "optional" in `figtracer -h`:
`figtracer merge-table` reads a merge table drawn on an Obsidian canvas into a CSV, and
`figtracer protocol` forwards to protokit, the separate tool bench protocols moved to on
2026-09-02, and is listed only where protokit is installed.
`labkit` (scaffolding + Mission Control) and `figtools` (figure assembly) also ship as standalone
console scripts; `figtracer` is a convenience front door over them. The
[analysis doctor](docs/ANALYSIS_DOCTOR.md) gives humans, agents, and CI a named, suppressible
checklist while keeping one detailed internal QMD as the source of truth.

## Optional: seekit and other compatible producers

figtracer defines the contracts, and any code that follows them can produce what figtracer reads. A saver with another name is listed in `figure_savers` or `table_savers` (above), writes the line [docs/MANIFEST.md](docs/MANIFEST.md) specifies, and records the notebook, chunk and outputs root as [docs/EXECUTION_CONTEXT.md](docs/EXECUTION_CONTEXT.md) describes; nothing in figtracer changes for it. A logger that writes the format of [docs/SESSION_LOG.md](docs/SESSION_LOG.md) records interactive runs for `slog` and `notecheck`.

[seekit](https://github.com/david-priest/seekit), the Wing Lab's R package for single-cell and CyTOF analysis, is one such producer, and figtracer carries three optional pieces for notebooks written with it. It is installed in R with `remotes::install_github("david-priest/seekit@v0.0.0.9000")`, the release it was frozen at. The three pieces:

- seekit's `f2()`, `saveFig()` and `saveTable()` write the same manifest lines, and its figure savers follow the same Arial policy. Under figrun they take the chunk from knitr's current label and the notebook from `get_this_rmd_file()`, both of which figrun sets. A notebook that calls seekit's `start_session_log()` continues figrun's run block through an adapter in figrun's R engine that is active only when the notebook loads seekit.
- The analysis templates `seekit` (the lab's notebook setup, which loads seekit, CATALYST, SingleCellExperiment and qs2) and `cytof_clustering` (a CyTOF clustering analysis with its run plan) are chosen with `figtracer new --analysis-template <name>`, or for every new experiment with `analysis_template: seekit` in `~/.config/labkit/config.yaml`. Without either, `figtracer new` writes a generic notebook that needs only the installed saver and ggplot2.
- figrun's call-list preset `cytof`, described in [docs/FIGRUN.md](docs/FIGRUN.md), classes chunks that call that lab's CyTOF processing functions as processing. It is opt-in: `figrun: {presets: [cytof]}` in `config.yaml` or in the notebook's front matter, which the two templates write.

[`examples/cytof`](examples/cytof) runs the loop on two public CyTOF datasets, one analysed in R with `seekit` and one in Python with `scanpy`, and places figures from both in one lab note.

## When figtracer fits

figtracer is a good fit when:

- the write-up lives in a different document from the analysis, such as a Markdown note, an
  Obsidian vault or a manuscript, so no render step keeps its figures current;
- analysis happens in R or Python and figures change as the code changes;
- the durable record should be readable Markdown, YAML, SVG, and JSONL in git;
- figures from multiple scripts or languages need to converge on one note;
- the numbers quoted in a note need to be traceable to the run that produced them;
- you want to add provenance without moving the analysis into a new notebook platform; or
- stale pasted figures and unclear source files are the recurring problem to solve.

It is not the right primary tool when:

- your figures are generated inline by the document that displays them (a knitted Quarto,
  R Markdown or Jupyter render), which already keeps the figure matched to the code;
- you need regulated ELN controls, electronic signatures, audit certification, or validated
  compliance workflows;
- you need a LIMS for sample inventory, freezer locations, instruments, or chain of custody;
- your team requires a GUI-only, no-code workflow; or
- the analysis and its notes should not live in files or git.

figtracer can sit beside an ELN or LIMS and does not replace them. Its job is to keep
code-generated figures, their provenance and Markdown notes connected.

## Optional: let a coding agent operate it

Everything figtracer touches is plain text, a documented CLI, and git, so a coding agent can run
the same workflow on your behalf. The repository ships [`AGENTS.md`](AGENTS.md) instructions for
that use. Agent operation is optional: every command and artifact remains directly inspectable
and usable by a person at the terminal.

## Install notes

The quick start installs the CLI with `uv tool`. Update it later with:

```bash
uv tool upgrade figtracer
```

For `from figtracer import savefig, savetable`, install the package into the environment that runs your Python analysis too; figrun runs Python chunks in that environment. See the [getting-started guide](docs/GETTING_STARTED.md).

R needs no package from figtracer. A notebook sources the saver from the installed CLI with `source(system2("figtracer", "r-saver", stdout = TRUE))`; `figtracer r-saver` prints the file's path. The saver draws SVG with svglite and PNG with ragg.

## Development

```bash
git clone https://github.com/david-priest/figtracer.git
cd figtracer
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

## Layout

```text
figtracer/      umbrella package (CLI, figsync, figrun, notecheck, sync, savefig, savetable, data, export)
labkit/         experiment scaffolding + Mission Control + ingest (+ templates, config)
figtools/       figure assembly, embed, and integrity checks
r/              a copy of the R saver, saveFig() and saveTable() (figtracer r-saver prints the installed one's path)
examples/       the demo's output + public-data CyTOF example
docs/           getting started, optional full setup, and subsystem guides
```

## License

MIT — see [`LICENSE`](LICENSE).

## Acknowledgements

Developed in the Wing Lab at the Center for Infectious Disease Education and Research
(CIDER), Osaka University.

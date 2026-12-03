# figrun: languages, chunk roles and configuration

The README's [Re-rendering from the notebook](../README.md#re-rendering-from-the-notebook) says what figrun does; [NOTEBOOKS.md](NOTEBOOKS.md) is the notebook contract it relies on. This page covers the interpreters, chunk roles, the call-list presets and the configuration.

`figrun` runs R chunks (`{r}`) and Python chunks (`{python}`), and resolves the notebook through the experiment's note (`--qmd` picks among several). The R side needs `jsonlite`, `codetools`, `here` and `knitr`. Python chunks run in the experiment's own interpreter, the first of `--python PATH`, the experiment's `.venv/bin/python`, `figrun.python` in `config.yaml` and `python3` on `PATH`; figrun's Python engine needs only the standard library, and the notebook imports `figtracer` for `savefig()` and `savetable()`. One call runs one language: a call whose targets are R and Python chunks is refused, naming each language's targets, and so is a `#| figrun-after:` that names a chunk of the other language. `--jobs` splits Python targets across workers as it splits R ones.

A chunk can declare what it is with a chunk option, `#| figrun-role: <role>`, beside `#| label:`. `setup` always runs, as a chunk that attaches packages does; `reload` loads a saved checkpoint and is run even under `eval: false`; `processing` rebuilds or reclusters the object and is skipped unless named with `--allow-expensive`; `figure` and `table` are the chunks you target. A declared role decides the chunk's class, except that a chunk calling a function on the expensive list in force is processing whatever it declares, and the run says so; an unknown role stops the run, naming the chunk and the roles. `--list` marks declared roles with `^`.

A chunk without the option is classified by the calls it makes. Which calls count as "rebuilds the object" or "reloads the checkpoint" come from named presets; the one shipped, `cytof`, holds one lab's CyTOF idioms (CATALYST's `prepData`, `computeSpillmat`, `compCytof`, `cluster` and `runDR`, that lab's wrappers `prepData2`, `compCytof2`, `cluster2` and `runDR2`, `mergeClusters`, `read.flowSet`, `read.FCS` and `qs_save`; `qs_read` for the reload) and is opt-in: `presets: [cytof]` in `config.yaml`, or in a notebook's own front matter as the `seekit` and `cytof_clustering` templates write it; `--explain` says which preset classed each chunk, and every run warns, naming the chunk, of a call a known preset guards that no list in force does. A name counts when the chunk calls it, with or without a namespace prefix, so `cluster(` and `CATALYST::cluster(` both do; the same word in a comment, in a string, as a column or argument, or inside a longer name such as `cluster_ids(` does not. `expensive_calls_extra` adds names to the list in force. `expensive_calls` and `reload_calls` replace the presets' lists, and when that leaves a preset's call out `figrun` says so in one line, before `--list` and at the start of a run, naming the calls that are no longer guarded.

Figure and table chunks are recognised by their savers, `f2()` and `saveFig()` for figures and `saveTable()` for tables in R, `savefig()` and `savetable()` (or `figtracer.savefig()`) in Python, and the same names drive title scanning, `--awaiting`, `--changed`, the muting of figures in prerequisites and `figsync drift`'s list of figures awaiting a render. A compatible saver with another name is listed in `figure_savers` or `table_savers`, which replace the defaults: a list names R's savers, and a mapping `{r: [...], python: [...]}` names either language's. A notebook may set these keys and the call-list keys in a `figrun:` block of its own front matter, which wins over `config.yaml` key by key for that notebook, so a notebook written against its own package names its savers and processing calls itself ([docs/NOTEBOOKS.md](NOTEBOOKS.md)). How R is launched is set in `config.yaml` only:

```yaml
figrun:
  runner: Rscript                      # default: rlog if it is on PATH, else Rscript
  presets: [cytof]                     # opt in to a preset's call lists; default none
  expensive_calls_extra: [saveRDS]     # added to the list in force
  expensive_calls: [runPCA, RunUMAP, FindClusters]   # replaces the presets' list
  reload_calls: [readRDS]              # replaces the presets' list
  figure_savers: [f2, saveFig, savePanel]   # replaces the default list (R)
  table_savers: {r: [saveTable], python: [savetable, save_summary]}   # per language
  python: ~/venvs/lab/bin/python       # Python interpreter after --python and <exp>/.venv
```

A run's first line names the program that launched the engine, for example `(via Rscript)` or `(via python3)`. `(via rlog)` means figrun found a command named `rlog` on `PATH`, a separate run viewer that figtracer does not ship, and launched the run through it so that it can be watched while it runs; without it, the interpreter is run directly, and `runner:` above chooses explicitly.

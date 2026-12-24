# Operating figtracer (for AI coding assistants)

If you are an AI coding assistant helping a lab scientist, this file tells you how to run
figtracer for them. The scientist describes an experiment or an analysis in plain language;
you run the machinery and keep their lab notes in sync. Everything figtracer touches is plain
text, a CLI, and git — so you can drive all of it.

Read [`README.md`](README.md) and [`docs/GETTING_STARTED.md`](docs/GETTING_STARTED.md) first.

## The one thing that matters: the figure → note loop

figtracer's job is to keep the **figures** an analysis produces in sync with the **lab note**
that describes them, with provenance. When you save a figure, also write its manifest line:

- **R:** `saveFig(plot, title = "…", embed = TRUE)`, from the saver that ships with figtracer: `source(system2("figtracer", "r-saver", stdout = TRUE))`. A compatible package's savers with the same names write the same records.
- **Python:** `figtracer.savefig(fig, title = "…", embed=True)`. `embed` marks a figure for the note and defaults to FALSE in both; table savers (`saveTable()`, `savetable()`) default to TRUE.

The notebook contract figrun relies on, for R and Python, is [`docs/NOTEBOOKS.md`](docs/NOTEBOOKS.md).

Each call writes the figure **and** one line to `outputs/MANIFEST.jsonl` (title, size, source
file, git commit). Then:

- `figtracer fig embed <spec.yaml> --note <note.md> --manifest <outputs>` — assemble figures and
  write them into a Markdown note with a provenance table.
- `figtracer figsync sync` — keep a note's figures pointing at the latest render.
- `figtracer fig doctor <outputs>` — **run this after saving figures**: it verifies every title
  resolves to a real, current file. Fix anything it reports before telling the user the note is done.

Prefer this loop over pasting images anywhere. A pasted screenshot goes stale the next time the
analysis runs; a manifest-tracked figure re-syncs.

## Common jobs

- **Start an experiment:** `figtracer new "<title>" --project <PROJECT> --id <PROJECT>-<short-descriptor>` — scaffolds the note +
  data/analysis/outputs directories, cross-linked. Don't hand-create these folders.
- **Start a CyTOF clustering analysis:** add `--analysis-template cytof_clustering` to `figtracer new`. It writes the standard notebook and its run plan (`analysis/<ID>.runplan.json`). Fill in the constants marked `TODO` and keep the chunk labels, which the run plan and `figrun` address; do not write the notebook from scratch.
- **Save a figure with provenance:** use `saveFig()` / `savefig()` as above — never `ggsave()` /
  `plt.savefig()` directly if the figure belongs in the note.
- **Re-render a figure after editing its chunk:** `figtracer figrun --exp <ID> <chunk-label>` (or
  `--changed` for every chunk whose render is older than the notebook). It runs chunk bodies
  verbatim from the `.qmd` and skips chunks that rebuild the analysis object; never pass
  `--allow-expensive` on your own initiative, and never run the notebook by hand instead.
- **Save a table a note will quote:** `saveTable(df, "<title>")` / `savetable(df, "<title>")`, then
  `figtracer figsync place <title> --table --note <note> -y`. Never type a results table into a
  note.
- **Check the numbers in a note:** `figtracer notecheck --exp <ID>`; `--where <value>` says which
  chunk or table produced one. Fix the note or the chunk; do not add numbers to the ignore list to
  make the check pass. The experiment's recorded decks and Word documents are checked with the
  notes, by slide or paragraph; a number on a slide that no output produces is wrong on the slide.
- **Bench numbers in a note are declared, not overridden:** `notecheck_sections:` in the note's frontmatter limits the check to the listed headings (the wet-lab template sets `[Analysis, Conclusions]`), and `<!-- notecheck:off -->` / `<!-- notecheck:on -->` exempt a paragraph that quotes an external source. Neither is for a number the analysis should have produced.
- **Build a deck from the experiment's figures:** write the generator with `figtracer.deck.DeckBuild`
  (`build.add_figure(slide, "<title>", ...)`, `build.table("<title>")`, `build.target(...)`,
  `build.record(out)`); it resolves each title to its newest render, tags the picture with it and
  records the deck in the MANIFEST (`docs/DOCUMENTS.md`). Never resolve or rasterise figures in
  the generator yourself, and never type a result number onto a slide.
- **Keep a manuscript's figures current:** `figtracer document tag <file.docx> --fig N --title <t>
  --exp <ID>` once per figure, `figtracer document record <file> --project <P> --title <t>`, then
  `figtracer document check` to see which figure is behind and `figtracer document swap ... -y` to
  refresh one in place. Never rebuild or copy the document, and never write it while it is open in
  Word.
- **Close out a session:** `figtracer sync` — re-embeds figures and tables into the note, updates
  its status/log, runs notecheck, git-commits the experiment's files (never pushes), and
  rebuilds the project dashboard. It does not commit, and exits 1, when notecheck reports a
  number or cannot run.
  It is **dry-run by default**; pass `-y` only once the user has confirmed.
- **Share notes with a collaborator:** `figtracer export` (a clean PDF; drops the internal log, comments, the run record and planning notes).

## Rules of thumb

- **Dry-run first.** `sync`, `data`, `export`, and `figsync` default to a dry run — show the
  user the plan, act (`-y`) only on confirmation.
- **Never push git or delete data on your own.** figtracer commits locally; pushing and deleting
  are the user's call. `figtracer data trash` moves to the Trash, never `rm`.
- **The manifest is the source of truth** for what figure a title refers to — resolve through it,
  don't guess file paths.
- **Start with the figure loop.** A user does not need the full experiment system to benefit —
  dropping `saveFig()`/`savefig()` into their existing analysis is the smallest useful step.

## Repo hygiene (the basics — don't wreck the user's work)

figtracer is git-native: an experiment's data folder is a git repo and `figtracer sync` commits it
**locally**, leaving other changes in the repository alone. That makes their work recoverable — but only if you don't do something rash. The user
may not be git-fluent, so these are on you:

- **Never rewrite history.** No force-push, no `reset --hard`, no rebasing or amending commits the
  user might already depend on. If history looks tangled, **stop and ask** — don't "tidy" it.
- **Keep raw data out of git.** FCS / `.qs2` / `.rds` objects run to hundreds of MB or GB. The shipped
  `.gitignore` excludes them (and `outputs/`). Never `git add -f` a big binary "just this once" — it
  bloats the repo permanently and can't be cleanly removed later.
- **Commit locally; don't push unless asked.** `sync` commits and deliberately never pushes. Pushing,
  and anything that makes work public, is the user's decision.
- **Don't hand-edit generated files.** The `— Figure provenance (auto)` note and Mission Control
  dashboards are rewritten on the next sync — edits are silently lost. Fix the source instead.
- **Fix forward, don't patch sideways.** If a figure is wrong, correct the analysis and re-run so the
  note re-syncs. Don't hand-place figures or edit the manifest to paper over it.
- **When unsure, do nothing destructive.** git is the safety net, not a licence to be careless.

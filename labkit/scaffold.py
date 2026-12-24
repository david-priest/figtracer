"""`labkit new --project DEMO --id DEMO-pilot "title"` — scaffold a fully cross-linked experiment object."""
from __future__ import annotations

import glob
import json
import os
import re
import sys
from datetime import datetime

import yaml

from . import config


def glob_qmds(folder: str) -> list[str]:
    return glob.glob(os.path.join(folder, "**", "*.qmd"), recursive=True)


def _check_id(exp_id: str, *note_dirs: str) -> str:
    """Validate a hand-supplied experiment id.

    The id becomes a folder name in two roots and a filename stem, so it has to be safe as a
    path component and unique. Rejecting here gives a clear error instead of a half-scaffolded
    tree spread across the vault and the data root. Case does not make an id different: on a
    case-insensitive volume `demo-x` is the folder, and the note, of `DEMO-x`.
    """
    exp_id = exp_id.strip()
    if not exp_id:
        raise ValueError("--id cannot be empty")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", exp_id):
        raise ValueError(
            f"--id {exp_id!r} is not usable as a folder name: use letters, digits, dot, dash "
            "and underscore only, starting with a letter or digit.")
    for note_dir in filter(os.path.isdir, note_dirs):
        for name in os.listdir(note_dir):
            if (name.casefold() + " ").startswith(exp_id.casefold() + " "):
                raise ValueError(
                    f"--id {exp_id!r} already exists in {note_dir} (as {name!r}). "
                    "Pick another id or remove the existing experiment first.")
    return exp_id


def _fill(template: str, mapping: dict) -> str:
    for k, v in mapping.items():
        template = template.replace("{{" + k + "}}", str(v))
    return template


def _fill_document(template: str, mapping: dict) -> str:
    """`_fill`, with each value written into the YAML block at the top so that it reads back
    unchanged: escaped where the template quotes it, else quoted when YAML would read it
    otherwise (`Pilot: day 3`, `Titration #2`, `[draft]`). `samples` is YAML already, and
    `date` stays a date."""
    m = config._FM.match(template)
    block = template[:m.end()] if m else ""

    def value(m):
        if m[1] not in mapping:
            return m[0]
        text = str(mapping[m[1]])
        before = block[block.rfind("\n", 0, m.start()) + 1:m.start()]
        if before.count('"') % 2:
            return json.dumps(text, ensure_ascii=False)[1:-1]
        whole = re.search(r"(:|^ *-) +$|[\[,] *$", before) and re.match(r" *[,\]#\n]", block[m.end():])
        if m[1] in ("samples", "date") or not whole:
            return text
        try:
            plain = yaml.safe_load(f"- {text}\n- [{text}]") == [text, [text]]
        except yaml.YAMLError:
            plain = False
        return text if plain else json.dumps(text, ensure_ascii=False)
    return re.sub(r"\{\{(\w+)\}\}", value, block) + _fill(template[len(block):], mapping)


# ⚠ CHUNK LABELS USE THE `#| label:` FORM, NOT `` ```{r name} ``. This is not a style choice.
# Positron's Outline panel gets .qmd symbols from the Quarto extension's LSP, and that code reads
# ONLY the magic comment:
#     let g = f.data.match(/(?:#|\/\/|)\| label:\s+(.+)/), v = g ? g[1] : "(code cell)";
# The legacy inline info-string is never consulted, so every chunk renders as a useless
# "(code cell)" row. Upstream has declined to support the inline form (quarto-dev/quarto#167,
# closed "out of scope"; posit-dev/positron#6977, closed "expected"), so `#| label:` is the only
# route and always will be. knitr treats the two forms identically — both land in params$label —
# so opts_current$get("label") and f2()'s title fallback are unaffected.
#
# The default notebook names no lab package: the savers come from the installed figtracer, and
# ggplot2 is the only library it loads. A lab's own setup is an analysis template, as the shipped
# `seekit` one is, chosen per experiment or by `analysis_template` in the user config.
def _qmd_stub(exp_id: str, title: str, data_dir: str, platform: str = "other",
              r_dir: str | None = None) -> str:
    # The experiment's R/ folder, beside data/: functions kept there as .R files are
    # sourced by the setup chunk, which figrun then reads as the notebook's own.
    if r_dir is None:
        r_dir = os.path.join(os.path.dirname(data_dir), "R")
    return f'''---
title: {json.dumps(f"{exp_id} — {title}", ensure_ascii=False)}
analysis:
  modality: {json.dumps(str(platform), ensure_ascii=False)}
  role: mixed
  # Opt into collaborator/publication only after reviewing the derived view.
  share: [internal]
---

```{{r}}
#| label: setup
# saveFig() and saveTable() from the installed figtracer: each save appends a record to
# outputs/MANIFEST.jsonl naming this notebook and the chunk that made it.
source(system2("figtracer", "r-saver", stdout = TRUE))
library(ggplot2)
set.seed(1234)
data_dir <- "{data_dir}"
# Functions kept as .R files in the experiment's R/ folder, sourced when it exists.
r_dir <- "{r_dir}"
if (dir.exists(r_dir)) for (f in list.files(r_dir, pattern = "[.][Rr]$", full.names = TRUE)) source(f)
```

# Load

```{{r}}
#| label: load
# df <- read.csv(file.path(data_dir, "<file>.csv"))
```

# Figures

```{{r}}
#| label: first-figure
# p <- ggplot(df, aes(x = <x>, y = <y>)) + geom_point()
# saveFig(p, title = "first_figure", w = 6, h = 4, format = "svg", embed = TRUE)
```

# Tables

```{{r}}
#| label: first-table
# saveTable(df, title = "first_table", digits = 2)
```
'''



class AnalysisTemplateError(ValueError):
    """A refusal about the analysis template itself: its name, its file, or a notebook it
    would replace. `run` names `analysis_template` in config.yaml as the source only for
    these, since any other refusal (an id in use, a bad --id) has nothing to do with it."""


# The lab note a project writes when its registry entry names no `template:`.
DEFAULT_NOTE_TEMPLATE = "analysis_note"


def _note_template(p: dict) -> tuple[str, str]:
    """(name, path) of the lab-note template a project writes, resolved before anything is
    created. A registry entry without `template:` raised KeyError after the experiment's
    folders were made, so a re-run refused the half-made experiment's id."""
    name = p.get("template") or DEFAULT_NOTE_TEMPLATE
    dirs = [d for d in dict.fromkeys([p.get("_templates_dir"), config._BUNDLED_TEMPLATES]) if d]
    for d in dirs:
        path = os.path.join(d, f"{name}.md")
        if os.path.isfile(path):
            return name, path
    known = sorted({os.path.basename(f)[:-len(".md")]
                    for d in dirs for f in glob.glob(os.path.join(d, "*.md"))})
    raise ValueError(
        f"project {p.get('_name')}: no note template {name}.md in {' or '.join(dirs)}. Set "
        f"`template:` in the project's registry entry to one of: "
        f"{', '.join(known) if known else '(none)'}.")


def _analysis_template(name: str, templates_dirs: list) -> tuple[str, str | None]:
    """Resolve an opt-in analysis template to `<name>.qmd` and, if it ships one, its run plan.

    Selected by name from a templates dir, the same `<templates_dir>/<name>.<ext>` rule the lab
    note template follows. The configured dir is searched first and the bundled one second, so a
    lab that keeps its own note templates still gets the notebooks that ship with the package.

    A template is a pair: the notebook, and `<name>.runplan.json` naming the chunk sequences
    that build, cluster and merge the object. The plan is optional; a template without one
    scaffolds the notebook alone.
    """
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", name or ""):
        raise AnalysisTemplateError(
            f"--analysis-template {name!r} is not a template name: use letters, digits, dash "
            "and underscore only (the file is looked up as <name>.qmd).")
    dirs = [d for d in dict.fromkeys(templates_dirs) if d]
    for d in dirs:
        qmd = os.path.join(d, name + ".qmd")
        if os.path.isfile(qmd):
            plan = os.path.join(d, name + ".runplan.json")
            return qmd, (plan if os.path.isfile(plan) else None)
    known = sorted({os.path.basename(f)[:-len(".qmd")]
                    for d in dirs for f in glob.glob(os.path.join(d, "*.qmd"))})
    # The template that loads seekit was renamed `seekit` in 0.5.0. Its old name is not
    # written here (the public tree may not hold it), so every unknown name is told the new one;
    # a configured old name is refused, never replaced by the generic stub.
    raise AnalysisTemplateError(
        f"--analysis-template {name!r}: no {name}.qmd in {' or '.join(dirs)}. "
        f"Available: {', '.join(known) if known else '(none)'}. The notebook setup that loads "
        f"seekit is the template `seekit`, its name since 0.5.0 (`analysis_template: seekit` "
        f"in config.yaml)")


def _r_path(path: str) -> str:
    """A path as it can sit inside a double-quoted R string: backslashes are escapes there."""
    return path.replace("\\", "/")


def _fill_runplan(template: str, mapping: dict) -> str:
    """Fill a run-plan template and return it as JSON text.

    Parsed before it is filled, not after: the plan is read by the Run Plan button, and a
    placeholder value that needed escaping would otherwise produce a file it cannot open.
    """
    def fill(value):
        if isinstance(value, str):
            return _fill(value, mapping)
        if isinstance(value, list):
            return [fill(v) for v in value]
        if isinstance(value, dict):
            return {k: fill(v) for k, v in value.items()}
        return value
    return json.dumps(fill(json.loads(template)), indent=2, ensure_ascii=False) + "\n"


def _ensure_here_marker(data_base, exp_id):
    """Write the `.here` file that anchors here::here() to THIS experiment.

    Without it, here::here() (and any project-root helper that works the same way) walks up
    past the experiment folder to the first ancestor that looks like a project root — which is the PROJECT directory, because it holds
    .git — and here::i_am("analysis/<exp>.qmd") then fails with "Could not find associated
    project in working directory or any parent directory".

Three experiments in a series each had one and the fourth did not, so the fourth hit
    this on the first chunk of its analysis (2026-08-25). It is a recurring failure precisely
    because the file is invisible in Finder and nothing references it, so nobody notices it is
    missing until R stops. Creating it at scaffold time is the only fix that does not rely on
    remembering.
    """
    marker = os.path.join(data_base, ".here")
    if os.path.exists(marker):
        return
    with open(marker, "w", encoding="utf-8") as handle:
        handle.write(
            f"{exp_id} — experiment root. Anchors here::here() to THIS folder. Without it,\n"
            f"here::here() walks up to the project root (which has .git) and\n"
            f'here::i_am("analysis/{exp_id}.qmd") fails with "Could not find associated project".\n')


def _ensure_render_gitignored(exp_root: str) -> None:
    """Keep the figtracer render layer out of git. f2/figtracer write per-render snapshot
    qmds, ``sessioninfo.txt``, and image renders (svg/png/pdf, some of them large) into
    ``outputs/<dated>/``; only ``outputs/MANIFEST.jsonl`` is durable figure
    provenance and stays tracked. Without this, ``figtracer sync``'s ``git add -A`` sweeps the
    whole regenerable render layer into the repo. Appends an idempotent managed block when a
    project already has its own ``.gitignore``; user-written rules are never replaced."""
    gi = os.path.join(exp_root, ".gitignore")
    os.makedirs(exp_root, exist_ok=True)
    existing = ""
    if os.path.exists(gi):
        with open(gi) as fh:
            existing = fh.read()
    rules = {line.strip() for line in existing.splitlines()}
    if "outputs/*/" in rules and "!outputs/MANIFEST.jsonl" in rules:
        return

    block = (
        "# figtracer render layer: per-render snapshot qmds, sessioninfo, and image\n"
        "# renders under outputs/<dated>/ are regenerable. MANIFEST.jsonl is the committed\n"
        "# figure provenance and stays tracked; this keeps `figtracer sync`'s `git add -A`\n"
        "# from sweeping large renders into the repo.\n"
        "outputs/*/\n"
        "!outputs/MANIFEST.jsonl\n"
    )
    if not existing or existing.endswith("\n\n"):
        separator = ""
    else:
        separator = "\n" if existing.endswith("\n") else "\n\n"
    with open(gi, "a") as fh:
        fh.write(separator + block)


def _ensure_checkpoints_gitignored(exp_root: str) -> None:
    """Keep a template notebook's checkpoints out of git. The notebook saves the object as
    ``.qs2`` under ``analysis/`` at each stage boundary; the files are large binaries, and
    ``figtracer sync``'s ``git add -A`` would otherwise commit them. Its own idempotent block,
    appended after the render-layer one and only when an analysis template is scaffolded, so a
    plain scaffold's ``.gitignore`` is what it always was. Existing rules are never replaced."""
    gi = os.path.join(exp_root, ".gitignore")
    existing = ""
    if os.path.exists(gi):
        with open(gi) as fh:
            existing = fh.read()
    if "analysis/*.qs2" in {line.strip() for line in existing.splitlines()}:
        return

    block = (
        "# analysis checkpoints: the object the notebook saves under analysis/ at each stage\n"
        "# boundary. Large binaries, kept out of git.\n"
        "analysis/*.qs2\n"
    )
    if not existing or existing.endswith("\n\n"):
        separator = ""
    else:
        separator = "\n" if existing.endswith("\n") else "\n\n"
    with open(gi, "a") as fh:
        fh.write(separator + block)


def _ensure_deck_gitignored(exp_root: str) -> None:
    """Keep a built deck and its PNG cache out of git. A deck is 3 to 40 MB and is rebuilt
    from its generator and the MANIFEST; `figtracer.deck.DeckBuild.record()` adds this block
    on the first build, so a plain scaffold's ``.gitignore`` is what it always was. The
    generator and the deck's MANIFEST record stay tracked. Existing rules are never
    replaced."""
    gi = os.path.join(exp_root, ".gitignore")
    existing = ""
    if os.path.exists(gi):
        with open(gi) as fh:
            existing = fh.read()
    rules = {line.strip() for line in existing.splitlines()}
    if "deck/*.pptx" in rules and "deck/png/" in rules:
        return

    block = (
        "# figtracer decks: the built .pptx and its PNG cache are regenerable from the\n"
        "# generator and the MANIFEST; the generator and the deck's record stay tracked.\n"
        "deck/*.pptx\n"
        "deck/png/\n"
    )
    if not existing or existing.endswith("\n\n"):
        separator = ""
    else:
        separator = "\n" if existing.endswith("\n") else "\n\n"
    with open(gi, "a") as fh:
        fh.write(separator + block)


def new(project: str, title: str, platform: str | None = None,
        cfg: dict | None = None, stamp: str | None = None,
        existing_data: str | None = None, exp_id: str | None = None,
        analysis_template: str | None = None, protocol_from: str | None = None,
        protocol_library: str | None = None) -> dict:
    p = config.project(project, cfg)
    # The id is the experiment's name: the folder in both roots and the hub note's filename.
    # It is required, and checked before anything is created. A generated
    # `<PROJECT>-<date>-<letter> <title slug>` was renamed by hand after every scaffold, to
    # `<PROJECT>-<short descriptor>` with the folder named by the id alone.
    if not exp_id or not exp_id.strip():
        raise ValueError(
            "--id is required: name the experiment <PROJECT>-<short descriptor> "
            f"(e.g. {project}-pilot). The folder in both roots and the note are named by the id "
            "alone; the title is the note's heading.")
    # A protocol copied from the library goes into the new protocol/ folder, which --data-dir
    # does not create; it is refused before anything is written.
    if protocol_from is not None:
        if existing_data:
            raise ValueError(
                "--protocol-from writes protocol/ in a fresh experiment and cannot be combined "
                "with --data-dir, which keeps the folder the run already has.")
        if not protocol_library:
            raise ValueError(
                "--protocol-from needs the protocol library folder (the one holding index.json): "
                f"set protocol_library in {config._USER_CONFIG}.")
    # An analysis template is opt-in and is resolved before anything is created, so a mistyped
    # name is a clear error and not a half-scaffolded tree spread across the vault and the data
    # root. Without it the notebook is the generic stub, `_qmd_stub`.
    template_qmd = template_plan = None
    if analysis_template is not None:
        if existing_data:
            raise ValueError(
                "--analysis-template writes a fresh notebook into analysis/ and cannot be "
                "combined with --data-dir, which keeps the notebook the run folder already has.")
        template_qmd, template_plan = _analysis_template(
            analysis_template, [p.get("_templates_dir"), config._BUNDLED_TEMPLATES])
    note_template, tmpl_path = _note_template(p)
    now = datetime.strptime(stamp, "%Y-%m-%d") if stamp else datetime.now()
    date = now.strftime("%Y-%m-%d")
    day = now.strftime("%a %y%m%d")
    platform = platform or p.get("default_platform", "other")

    vault_root = p["_vault_root"]
    note_dirs = config.note_dirs(p, vault_root)
    vault_exp_dir = note_dirs[0]   # primary = first entry
    os.makedirs(vault_exp_dir, exist_ok=True)
    exp_id = _check_id(exp_id, *note_dirs)
    # The id alone names the folder. Appending the title slug to it produces
    # `PROJ-cell-assay cell-assay-across-runs`, where the second half only repeats the first.
    folder_name = exp_id

    # The library entry is read and checked here, before the note folder is made, for the same
    # reason the template name is checked early; the files are written with the tree below.
    protocol_plan = None
    if protocol_from is not None:
        from . import protocol_library as plib
        protocol_plan = plib.plan(protocol_library, protocol_from, exp_id, date)

    # A template never replaces a notebook or a run plan that is already there. Checked here,
    # before the note folder is made, for the same reason the template name is checked early.
    if template_qmd:
        target = os.path.join(p["data_root"], folder_name, "analysis")
        clash = [f for f in (f"{exp_id}.qmd", f"{exp_id}.runplan.json")
                 if os.path.exists(os.path.join(target, f))]
        if clash:
            raise AnalysisTemplateError(
                f"--analysis-template: {target} already holds {' and '.join(clash)}; "
                "the template is only written into an experiment that has no notebook yet.")

    # vault note folder + attachments. The hub is named as a **folder note** (stem == its
    # folder) so Obsidian folder-note plugins open it when you click the folder — the note's
    # "I am this experiment's front page" signal. Its frontmatter also carries `role: hub`, so
    # resolution never depends on the filename (see sync._canonical); rename it freely.
    note_folder = os.path.join(vault_exp_dir, folder_name)
    os.makedirs(os.path.join(note_folder, "attachments"), exist_ok=True)
    note_path = os.path.join(note_folder, os.path.basename(note_folder) + ".md")

    # --- experiment tree: backfill an existing run, or scaffold fresh ---
    #
    # The tree is split by ROLE in the pipeline, not by which tool writes each folder:
    #
    #   protocol/   protocol.yaml + its rendered workbook / pdf / shadow
    #   data/       INPUTS ONLY — raw acquisition, panels, gates. Nothing derived.
    #   analysis/   the qmd and its small companions
    #   scripts/    per-experiment builders and renderers
    #   outputs/    ALL derived figures, with ONE MANIFEST.jsonl beside them
    #   deck/       a results presentation and its generator, if there is one
    #   runs/       one folder per acquisition, each with its own run.yaml + protocol/ + data/
    #
    # Most experiments have a single run and leave `runs/` empty. An assay that accumulates
    # over months does not, and `figtracer run new` fills it. Runs hold INPUTS only -- figures
    # stay in the experiment's single outputs/ for the same reason as below.
    #
    # `outputs/` is deliberately the single figure destination. Splitting figures by the tool
    # that produced them (an `exports/` for one renderer, a `data/outputs/` for another) gives
    # two MANIFESTs for figsync to reconcile, two .gitignore patterns to keep in step, and no
    # way for a reader to know which folder to open.
    #
    # `exports_dir` keeps its historical name in the config and note frontmatter — sync.py and
    # every existing note read that key — but it now points at outputs/.
    backfill = bool(existing_data)
    if backfill:
        data_dir = existing_data                       # point at the real folder
        analysis_dir = existing_data
        exports_dir = os.path.join(existing_data, "outputs")
        _ensure_render_gitignored(existing_data)
        from . import ingest
        panels = ingest.read_panels(existing_data)
        sample_info = ingest.read_samples(existing_data)
        panel_block = ingest.panel_block(panels)
        sample_block = ingest.sample_block(sample_info)
        samples_yaml = json.dumps([str(x["id"]) for x in sample_info["samples"]], ensure_ascii=False)
        existing_qmd = sorted(glob_qmds(existing_data))
        qmd_path = existing_qmd[0] if existing_qmd else "(no qmd yet — create in analysis/)"
    else:
        data_base = os.path.join(p["data_root"], folder_name)
        data_dir = os.path.join(data_base, "data")
        analysis_dir = os.path.join(data_base, "analysis")
        exports_dir = os.path.join(data_base, "outputs")      # the single figure destination
        for d in (data_dir, analysis_dir, exports_dir,
                  os.path.join(data_base, "protocol"),
                  os.path.join(data_base, "scripts"),
                  os.path.join(data_base, "deck"),
                  os.path.join(data_base, "runs")):
            os.makedirs(d, exist_ok=True)
        _ensure_here_marker(data_base, exp_id)
        _ensure_render_gitignored(data_base)
        protocol_path = plib.write(protocol_plan, data_base) if protocol_plan else None
        qmd_path = os.path.join(analysis_dir, f"{exp_id}.qmd")
        panel_block = "_Antibody/metal panel, sample list, conditions. Lives in the protocol sheet; summarise here._"
        sample_block = ""
        samples_yaml = "[]"

    # fill + write the lab note
    with open(tmpl_path, encoding="utf-8") as fh:
        tmpl = fh.read()
    note = _fill_document(tmpl, {
        "exp_id": exp_id, "project": project, "title": title, "platform": platform,
        "panel_ref": f"{exp_id} panel", "data_dir": data_dir, "analysis_qmd": qmd_path,
        "exports_dir": exports_dir, "date": date, "day": day, "template": note_template,
        "context": p.get("context", "").strip(), "related": " · ".join(p.get("related", [])),
        "samples": samples_yaml, "panel_block": panel_block, "sample_block": sample_block,
    })
    with open(note_path, "w", encoding="utf-8") as fh:
        fh.write(note)
    # A note template may ship a run record beside it, `<template>.run_record.md`; the wet-lab
    # one does. The bench record is its own note, `<id> — run record.md` (`role: run`), next to
    # the hub, which links it from its section 2 rather than holding it.
    # Its numbers come from the bench, so it carries `<!-- notecheck:off -->`.
    run_record_path = None
    # Beside the note template actually used: a project with no `template:` key gets the
    # default note template (#199), which may come from the bundled templates.
    run_tmpl = os.path.splitext(tmpl_path)[0] + ".run_record.md"
    if os.path.isfile(run_tmpl):
        run_record_path = os.path.join(note_folder, f"{exp_id} — run record.md")
        with open(run_tmpl, encoding="utf-8") as fh:
            record = _fill_document(fh.read(), {
                "exp_id": exp_id, "project": project, "title": title, "platform": platform,
                "hub": os.path.splitext(os.path.basename(note_path))[0], "date": date})
        with open(run_record_path, "w", encoding="utf-8") as fh:
            fh.write(record)
    # A note with a carry-forward section receives its predecessor's: the experiment the
    # --protocol-from entry came from, else the project's newest earlier one.
    from figtools.notefile import NotWritten
    from . import carry_forward
    try:
        received_from = carry_forward.add(
            note_path, cfg if cfg is not None else config.load(), project, exp_id, date,
            protocol_plan["source_protocol"] if protocol_plan else None)
    except NotWritten as err:          # reported, as for the dashboard: the rest is still to be made
        received_from = None
        print(f"figtracer new: the carry-forward was not received: {err}", file=sys.stderr)
    runplan_path = None
    if template_qmd:
        # The notebook and its run plan are filled from the same mapping, so the plan's `qmd`
        # names the notebook it sits beside. Paths go in as R strings: the experiment root for
        # setwd() / here::i_am(), the vault folder the merge canvas is read from, and data/.
        mapping = {"exp_id": exp_id, "title": title, "platform": platform,
                   "exp_root": _r_path(data_base), "note_dir": _r_path(note_folder),
                   "data_dir": _r_path(data_dir)}
        with open(template_qmd, encoding="utf-8") as fh:
            body = _fill_document(fh.read(), mapping)
        with open(qmd_path, "w", encoding="utf-8") as fh:
            fh.write(body)
        if template_plan:
            runplan_path = os.path.join(analysis_dir, f"{exp_id}.runplan.json")
            with open(template_plan, encoding="utf-8") as fh:
                plan = _fill_runplan(fh.read(), mapping)
            with open(runplan_path, "w", encoding="utf-8") as fh:
                fh.write(plan)
        _ensure_checkpoints_gitignored(data_base)
    elif not backfill and not os.path.exists(qmd_path):
        with open(qmd_path, "w") as fh:
            fh.write(_qmd_stub(exp_id, title, data_dir, platform))

    res = {"experiment_id": exp_id, "note": note_path, "data_dir": data_dir,
           "analysis_qmd": qmd_path, "exports_dir": exports_dir}
    # Reported only for a template that has a run record, so other scaffolds print as before.
    if run_record_path:
        res["run_record"] = run_record_path
    # Reported only when asked for or written, so a plain scaffold prints what it always did.
    if received_from:
        res["carry_forward_received"] = received_from
    if protocol_plan:
        res["protocol"] = protocol_path
        res["protocol_from"] = protocol_plan["entry"]
    # Reported only when a template was asked for, so a plain scaffold prints what it always did.
    if template_qmd:
        res["analysis_template"] = analysis_template
        if runplan_path:
            res["runplan"] = runplan_path
    return res


def run(args) -> int:
    cfg = config.load(args.config) if args.config else None
    existing_data = getattr(args, "data_dir", None)
    analysis_template = getattr(args, "analysis_template", None)
    # A lab whose every notebook starts from its own template names it once, as
    # `analysis_template` in the user config. --data-dir keeps the notebook the run folder
    # already has, so the configured default does not apply there.
    configured = analysis_template is None and not existing_data
    if configured:
        analysis_template = config.user_config().get("analysis_template") or None
    protocol_from = getattr(args, "protocol_from", None)
    try:
        res = new(args.project, args.title, platform=args.platform, cfg=cfg, stamp=args.stamp,
                  existing_data=existing_data,
                  exp_id=getattr(args, "exp_id", None),
                  analysis_template=analysis_template, protocol_from=protocol_from,
                  protocol_library=config.user_config().get("protocol_library")
                  if protocol_from is not None else None)
    except ValueError as err:
        # A refusal, not a crash: an unknown template (a configured one renamed since, a
        # typo), a bad --id, a template with --data-dir. Nothing has been written yet.
        where = f"analysis_template in {config._USER_CONFIG}: " \
            if configured and analysis_template and isinstance(err, AnalysisTemplateError) \
            else ""
        print(f"figtracer new: {where}{err}", file=sys.stderr)
        return 2
    from . import index_cmd
    # The experiment is complete at this point; the dashboard is a view of every experiment.
    # Its failure is reported, not raised, so it never leaves an experiment that a re-run
    # refuses as existing.
    try:
        res["dashboard"] = index_cmd.rebuild(args.project, cfg=cfg).get("dashboard")
    except Exception as err:                       # noqa: BLE001 - reported, then carried on
        res["dashboard"] = None
        print(f"figtracer new: experiment created; the project dashboard was not rebuilt: "
              f"{type(err).__name__}: {err}", file=sys.stderr)
    print(json.dumps(res, indent=2))
    return 0

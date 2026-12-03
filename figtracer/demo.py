"""`figtracer demo` — the figure loop, run end to end in a folder of its own.

It registers a project in a folder-local registry (`figtracer-projects.yaml`), scaffolds one
experiment with `figtracer new`'s own code, writes a Python notebook into it, and then runs
the real commands a user runs, each as a subprocess so the output is theirs:

  1. figrun          renders the notebook's figure and table chunks
  2. figsync place   puts both in the note, under a sentence written by hand
  3. (the demo edits the notebook: a count and a colour change)
  4. figrun          renders them again
  5. figsync sync    replaces the figure and the table in the note, in place
  6. notecheck       reports the number in the sentence that the new run no longer produced

Everything is written into the demo folder, apart from figrun's timing records in
~/.local/state/figtracer/, and no configuration is needed: the commands find the folder's
registry from their working directory. Run again in an existing demo
folder, it keeps the edits made there, re-renders, syncs and checks, and changes nothing
itself. Python only: the notebook's chart is drawn to PNG by `figtracer.demo_chart`, so no
R, plotting library, Chrome or poppler is involved.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT = "DEMO"
EXP_ID = "DEMO-cell-counts"
FIGURE = "cell_counts_bar"
TABLE = "cell_counts"
CHUNKS = ("count-table", "count-figure")
MARKER = "# figtracer-demo registry: v1"

REGISTRY = f"""{MARKER}
# A project registry for this folder only. figtracer finds it by walking up from the
# working directory, the way git finds .git, so every command run in this folder uses it.
# Its relative paths are read against this folder.
vault_root: "Lab notes"              # where notes live (an Obsidian vault, or any folder)
projects:
  {PROJECT}:
    title: "figtracer demo"
    vault_dir: "."                   # experiment notes, relative to vault_root
    data_root: "Analysis"            # experiment folders: notebook, outputs/, data/
    template: analysis_note          # the note template shipped with figtracer
"""

NOTEBOOK = f'''---
title: "{EXP_ID}"
---

Each chunk has a `#| label:`, so `figtracer figrun` can run it by name, and saves through
`savefig()` or `savetable()`, which append a record to `outputs/MANIFEST.jsonl`.

```{{python}}
#| label: setup
#| figrun-role: setup
from figtracer import savefig, savetable
from figtracer.demo_chart import BarChart   # draws a PNG with the standard library; use matplotlib in real work

COUNTS = {{"Control": 12, "Treatment": 19, "Recovery": 15}}
BAR_COLOR = "#2563eb"
```

```{{python}}
#| label: count-table
rows = [{{"condition": name, "cells": n}} for name, n in COUNTS.items()]
savetable(rows, "{TABLE}")
for name, n in COUNTS.items():
    print(f"{{name}}: {{n}} cells")
```

```{{python}}
#| label: count-figure
chart = BarChart(COUNTS, color=BAR_COLOR, title="Cells recovered by condition")
savefig(chart, title="{FIGURE}", format="png", embed=True)
```
'''

# What the demo changes in the notebook between the two runs.
EDITS = (('"Treatment": 19', '"Treatment": 23'), ('"#2563eb"', '"#ea580c"'))

SENTENCE = ("Treatment recovered 19 cells, the most of the three conditions. "
            "(This sentence was typed by hand; figtracer did not write it.)")

README = f"""# figtracer demo

Made by `figtracer demo`. Everything here is ordinary files.

- `figtracer-projects.yaml` — the project registry for this folder.
- `Lab notes/{EXP_ID}/{EXP_ID}.md` — the experiment's note. Open it in any Markdown editor.
- `Analysis/{EXP_ID}/analysis/{EXP_ID}.qmd` — the notebook that makes the figure and table.
- `Analysis/{EXP_ID}/outputs/` — the renders, with `MANIFEST.jsonl` recording each save.
- `demo-log.txt` — the full output of every command the demo ran.

From this folder:

    figtracer figrun --exp {EXP_ID} {' '.join(CHUNKS)}   # re-render after editing the notebook
    figtracer figsync sync --exp {EXP_ID} -y                 # bring the note up to date
    figtracer notecheck --exp {EXP_ID}                       # check the note's numbers
    figtracer figsync drift --exp {EXP_ID}                   # what the note embeds, and whether it is current

`figtracer demo` run again here does the first three.
"""


class DemoError(RuntimeError):
    pass


def _paths(root: Path) -> dict:
    exp = root / "Analysis" / EXP_ID
    note_dir = root / "Lab notes" / EXP_ID
    return {"registry": root / "figtracer-projects.yaml", "exp": exp,
            "qmd": exp / "analysis" / f"{EXP_ID}.qmd", "outputs": exp / "outputs",
            "note": note_dir / f"{EXP_ID}.md", "note_dir": note_dir,
            "log": root / "demo-log.txt", "readme": root / "README.md"}


def _python_flag() -> list[str]:
    """`--python <this interpreter>` when `python3` on PATH cannot import figtracer.

    figrun runs a Python notebook in the experiment's interpreter, falling back to `python3`
    on PATH. A `uv tool` install keeps figtracer out of that interpreter, and the notebook
    imports figtracer for its savers, so the demo names the interpreter it runs in."""
    found = shutil.which("python3")
    if found:
        probe = subprocess.run([found, "-c", "import figtracer.demo_chart"],
                               capture_output=True)
        if probe.returncode == 0:
            return []
    return ["--python", sys.executable]


class _Runner:
    """Runs `figtracer <args>` in the demo folder and keeps every command's output."""

    def __init__(self, root: Path, log: Path):
        self.root, self.log = root, log

    def __call__(self, *args: str, ok=(0,)) -> subprocess.CompletedProcess:
        cmd = [sys.executable, "-m", "figtracer", *args]
        proc = subprocess.run(cmd, cwd=self.root, capture_output=True, text=True,
                              errors="replace")
        note = ""
        if args[0] == "figrun" and proc.returncode == 3:
            note = (": renders ok, some outputs await placement in the note; figsync "
                    "places and syncs them next")
        with open(self.log, "a", encoding="utf-8") as fh:
            fh.write(f"$ figtracer {' '.join(args)}\n{proc.stdout}{proc.stderr}"
                     f"[exit {proc.returncode}{note}]\n\n")
        if proc.returncode not in ok:
            tail = "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-12:])
            raise DemoError(f"`figtracer {' '.join(args)}` exited {proc.returncode}:\n{tail}\n"
                            f"(full output in {self.log})")
        return proc


def _scaffold(root: Path, p: dict) -> None:
    from labkit import config, scaffold
    p["registry"].write_text(REGISTRY, encoding="utf-8")
    cfg = config.load(str(p["registry"]))
    scaffold.new(PROJECT, "cell counts", cfg=cfg, exp_id=EXP_ID)
    # The scaffold's notebook is an R stub; the demo's is Python.
    p["qmd"].write_text(NOTEBOOK, encoding="utf-8")
    note = p["note"].read_text(encoding="utf-8")
    note = note.replace("## Results\n", f"## Results\n\n{SENTENCE}\n", 1)
    p["note"].write_text(note, encoding="utf-8")
    p["readme"].write_text(README, encoding="utf-8")


def _edit_notebook(qmd: Path) -> None:
    text = qmd.read_text(encoding="utf-8")
    for old, new in EDITS:
        if old not in text:
            raise DemoError(f"the demo notebook no longer contains {old}; cannot make its edit")
        text = text.replace(old, new, 1)
    qmd.write_text(text, encoding="utf-8")


def _notecheck(run: _Runner) -> list[dict]:
    proc = run("notecheck", "--exp", EXP_ID, "--json")
    return json.loads(proc.stdout).get("findings", [])


def _is_demo_folder(root: Path) -> bool:
    reg = root / "figtracer-projects.yaml"
    return reg.is_file() and reg.read_text(encoding="utf-8").startswith(MARKER)


def _enclosing_demo() -> Path | None:
    """The demo folder at or above the working directory, so that `figtracer demo` run
    inside one updates it instead of making another inside it."""
    from labkit import config
    reg = config.find_local_registry()
    return Path(reg).parent if reg and _is_demo_folder(Path(reg).parent) else None


def run_demo(out_dir: str | Path = "figtracer-demo") -> dict:
    """Create (and tour) or update one demo folder. Returns what happened."""
    root = Path(out_dir).expanduser().resolve()
    p = _paths(root)
    if root.exists() and not root.is_dir():
        raise DemoError(f"{root} exists and is not a folder")
    fresh = not _is_demo_folder(root)
    if fresh and root.exists() and any(root.iterdir()):
        raise DemoError(f"{root} is not empty and is not a figtracer demo folder; "
                        "pass --out <new folder>")
    root.mkdir(parents=True, exist_ok=True)
    if fresh:
        p["log"].write_text("", encoding="utf-8")
        _scaffold(root, p)

    run = _Runner(root, p["log"])
    python = _python_flag()
    render = ("figrun", "--exp", EXP_ID, *CHUNKS, *python)
    note_name = p["note"].name
    result = {"root": root, "fresh": fresh, "paths": p, "python_flag": python, "steps": []}

    # figrun exits 3 while the note is behind its renders (a title not placed, or an
    # attachment older than its render): placing and syncing are the next steps.
    run(*render, ok=(0, 3))
    if fresh:
        result["steps"].append("render")
        run("figsync", "place", FIGURE, "--exp", EXP_ID, "--note", note_name, "--after", "Results",
            "--caption", "Cells recovered per condition.", "-y")
        run("figsync", "place", TABLE, "--table", "--exp", EXP_ID, "--note", note_name, "--after", "Results",
            "-y")
        run("figsync", "sync", "--exp", EXP_ID, "-y")
        result["steps"].append("place")
        result["first_note"] = p["note"].read_text(encoding="utf-8")
        _edit_notebook(p["qmd"])
        run(*render, ok=(0, 3))
        result["steps"].append("rerender")
    sync = run("figsync", "sync", "--exp", EXP_ID, "-y")
    result["sync_output"] = sync.stdout
    result["findings"] = _notecheck(run)
    result["note"] = p["note"].read_text(encoding="utf-8")
    return result


def _rel(path: Path, root: Path) -> str:
    return str(path.relative_to(root))


def _report(r: dict) -> None:
    root, p = r["root"], r["paths"]
    stale = r["findings"]
    py = (" " + " ".join(r["python_flag"])) if r["python_flag"] else ""
    say = print
    if r["fresh"]:
        say(f"figtracer demo: the figure loop, end to end, in {root}\n")
        say(f"  1. experiment  registered project {PROJECT} in figtracer-projects.yaml and")
        say(f"                 scaffolded experiment {EXP_ID}: a note, a notebook, outputs/")
        say(f"  2. render      figrun ran chunks {' and '.join(CHUNKS)} of the notebook,")
        say(f"                 saving figure {FIGURE} and table {TABLE} with a MANIFEST record each")
        say("  3. place       figsync put both in the note's Results section, below a sentence")
        say('                 typed by hand: "Treatment recovered 19 cells"')
        say("  4. change      the demo edited the notebook: Treatment 19 -> 23 cells, blue -> orange bars")
        say("  5. re-render   figrun ran the two chunks again")
        say("  6. sync        figsync replaced the figure and the table in the note, in place")
    else:
        say(f"figtracer demo: re-rendered, synced and checked {root}\n")
    if stale:
        values = ", ".join(sorted({str(f.get("value", "?")) for f in stale}))
        why = ("a run before the edit printed it; the current outputs do not hold it"
               if all(f.get("check") == "stale-number" for f in stale)
               else "no current output holds it")
        say(f"  {'7. check       ' if r['fresh'] else 'check: '}notecheck: the note says {values}: {why}")
    else:
        say(f"  {'7. check       ' if r['fresh'] else 'check: '}notecheck: every number the note's "
            "Results section states comes from a current output")
    say("")
    say(f"Open the note:   {_rel(p['note'], root)}")
    say(f"Every command's output: {_rel(p['log'], root)}")
    say("")
    say(f"Try next, from {root.name}/:")
    if stale:
        say("  - Correct the sentence in the note, then check again (--check makes it exit 1")
        say("    while it reports anything, for a script or CI):")
        say(f"      figtracer notecheck --exp {EXP_ID} --check")
    say(f"  - Change COUNTS or BAR_COLOR in {_rel(p['qmd'], root)}, then:")
    say(f"      figtracer figrun --exp {EXP_ID} {' '.join(CHUNKS)}{py}")
    say(f"      figtracer figsync sync --exp {EXP_ID} -y")
    say(f"  - See what the note embeds and whether each is current:  figtracer figsync drift --exp {EXP_ID}")
    say("  - Or run `figtracer demo` here again: it re-renders, syncs and checks.")
    say("  - To use this with your own analysis, see")
    say("    https://github.com/david-priest/figtracer/blob/main/docs/GETTING_STARTED.md")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="figtracer demo",
        description="Run the whole figure loop (render, place, change, re-render, sync, "
                    "check) on a small Python analysis, in a folder of its own. "
                    "No configuration needed.",
    )
    parser.add_argument(
        "-o", "--out", default=None,
        help="demo folder to create, or a demo folder to update (default: the demo folder "
             "this command is run in, else ./figtracer-demo)",
    )
    args = parser.parse_args(argv)
    try:
        result = run_demo(args.out or _enclosing_demo() or "figtracer-demo")
    except (OSError, DemoError, ValueError, SystemExit) as exc:
        print(f"figtracer demo: {exc}", file=sys.stderr)
        return 1
    _report(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

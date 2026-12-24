"""Carry-forward received: a new experiment note starts with its predecessor's carry-forward.

Each run's note ends its conclusions with `### Carry-forward to the next run`: the flags the next
run must act on. They were read back only when someone remembered to, so at scaffold time the
new note gets a copy of ONE predecessor's section, under `### Carry-forward received` just above
its own:

- with `--protocol-from`, the experiment the library entry's protocol came from (its root holds
  the source protocol, a run under `runs/` included);
- otherwise, or when that experiment is not registered, the newest earlier experiment of the
  same project, by the `created:` date in its hub's frontmatter.

The section is copied as written: flags carry no open or done marker, so the person running the
next experiment prunes what is done. The template's own placeholder lines and notecheck markers
are left out, and the copy is wrapped in `<!-- notecheck:off -->`, because its numbers are another
run's bench values, not claims about this one's analysis.
"""
from __future__ import annotations

import os
import re

from figtools.notefile import edit_note

from . import runs

HEADING = "### Carry-forward to the next run"
RECEIVED = "### Carry-forward received"
_MARKERS = {"<!-- notecheck:off -->", "<!-- notecheck:on -->"}


def section(text: str, heading: str = HEADING) -> list[str] | None:
    """The lines under HEADING up to the next heading of level 1-3, outside code fences; None
    when the note has no such heading."""
    lines = text.splitlines()
    fence = False
    start = None
    for i, line in enumerate(lines):
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
            continue
        if fence:
            continue
        if start is None:
            if line.rstrip() == heading:
                start = i + 1
        elif re.match(r"#{1,3} ", line):
            return lines[start:i]
    return lines[start:] if start is not None else None


def _root(fm: dict) -> str | None:
    """An experiment's root from its note: the parent of `data_dir`, or `data_dir` itself for a
    backfilled experiment, whose folder predates the standard tree (as `runs.resolve` reads it)."""
    dd = fm.get("data_dir")
    if not dd:
        return None
    dd = os.path.abspath(os.path.expanduser(str(dd)))
    parent = os.path.dirname(dd)
    return parent if os.path.isdir(os.path.join(parent, "analysis")) else dd


def predecessor(cfg: dict, project: str, exp_id: str, date: str,
                source_protocol: str | None = None) -> dict | None:
    """The hub note whose carry-forward the new experiment receives, or None."""
    notes = [fm for fm in runs._all_notes(cfg) if str(fm.get("experiment_id")) != exp_id]
    if source_protocol:
        src = os.path.abspath(os.path.expanduser(source_protocol))
        best, best_len = None, -1
        for fm in notes:
            root = _root(fm)
            if root and src.startswith(root + os.sep) and len(root) > best_len:
                best, best_len = fm, len(root)
        if best is not None:
            return runs._hub_first(notes, str(best.get("experiment_id")))
    ids = {str(fm.get("experiment_id")) for fm in notes if fm.get("_project") == project}
    hubs = [runs._hub_first(notes, eid) for eid in ids]
    # `created:` parses as a date; only its YYYY-MM-DD part is compared.
    earlier = [fm for fm in hubs if fm.get("created") and str(fm["created"])[:10] <= date]
    if not earlier:
        return None
    return max(earlier, key=lambda fm: (str(fm["created"])[:10], os.path.getmtime(fm["_note"])))


def received(pred_note: str, own_section: list[str], date: str) -> str | None:
    """The `### Carry-forward received` block for PRED_NOTE, or None when its section holds
    nothing but the template's placeholder lines."""
    with open(pred_note, encoding="utf-8") as fh:
        body = section(fh.read())
    if not body:
        return None
    skip = {line.strip() for line in own_section if line.strip()} | _MARKERS
    kept = [line.rstrip() for line in body if line.strip() not in skip]
    while kept and (not kept[-1].strip() or re.fullmatch(r"-{3,}|\*{3,}|_{3,}", kept[-1].strip())):
        kept.pop()
    while kept and not kept[0].strip():
        kept.pop(0)
    if not kept:
        return None
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(kept))
    stem = os.path.splitext(os.path.basename(pred_note))[0]
    return (f"{RECEIVED}\n\n"
            f"From [[{stem}#Carry-forward to the next run]], copied when this experiment was "
            f"scaffolded ({date}). Fold each flag into this run's design or say why not, and delete "
            f"it once acted on.\n\n"
            f"<!-- notecheck:off -->\n\n{text}\n\n<!-- notecheck:on -->\n\n")


def add(note_path: str, cfg: dict, project: str, exp_id: str, date: str,
        source_protocol: str | None = None) -> str | None:
    """Insert the received block above the new note's own carry-forward heading. Returns the
    predecessor note it came from, or None when nothing was added."""
    with open(note_path, encoding="utf-8") as fh:
        text = fh.read()
    own = section(text)
    if own is None:
        return None
    pred = predecessor(cfg, project, exp_id, date, source_protocol)
    if pred is None:
        return None
    block = received(pred["_note"], own, date)
    if block is None:
        return None

    def insert(text: str) -> str:
        at = re.search(r"^" + re.escape(HEADING) + r"[ \t]*$", text, re.M).start()
        return text[:at] + block + text[at:]
    edit_note(note_path, insert)
    return pred["_note"]

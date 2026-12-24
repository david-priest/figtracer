"""figtracer sync — the close-the-loop, end-of-session roundup.

The "update most things" command for the EDA workflow. Run it from inside an experiment's
data folder (or pass --exp); in one shot it:

  1. figures  — (re)assemble + embed any figure specs in the data folder into the note
  2. status   — update the note's frontmatter (status / updated) + append a log entry
  3. commit   — git-commit this experiment's files, not the rest of the repository (never
                pushes); stamp the commit into frontmatter
  4. index    — rebuild the project's Mission Control dashboard

Dry-run by DEFAULT: it prints the plan and changes nothing. Add `-y/--yes` to execute.

  figtracer sync --status analysing --note "first-pass UMAPs; B-cell clustering clean" --yes
"""
from __future__ import annotations

import argparse
import glob
import os
import re
import subprocess
import sys
from datetime import datetime

from figtools.notefile import edit_note
from labkit import config as lkconfig

STATUSES = ["planning", "staining", "acquired", "analysing", "done", "blocked"]


# ── experiment resolution ────────────────────────────────────────────────────
def _all_experiment_notes(cfg) -> list[dict]:
    notes = []
    for name in cfg.get("projects", {}):
        p = lkconfig.project(name, cfg)
        for exp_dir in lkconfig.note_dirs(p):
            for note in glob.glob(os.path.join(exp_dir, "*", "*.md")):
                fm = lkconfig.read_frontmatter(note)
                if fm.get("experiment_id"):
                    fm["_note"] = note
                    fm["_project"] = name
                    notes.append(fm)
    return notes


def _canonical(notes: list[dict], eid: str) -> dict:
    """Of all notes sharing an experiment_id, pick the experiment's hub note.

    Three signals, first match wins — so both the current and the legacy scaffold resolve:
      1. `role: hub` in frontmatter — explicit and naming-independent; written by `figtracer new`.
         This is what decouples the hub from its filename: rename the note freely in Obsidian.
      2. the **folder note** — stem == its parent folder. That's the Obsidian folder-note
         convention (clicking the folder opens the hub), which is how `new` now names it.
      3. legacy `<eid>.md` — the pre-folder-note scaffold; keeps existing experiments working.
    """
    same = [fm for fm in notes if str(fm.get("experiment_id")) == eid]

    def rank(fm: dict) -> tuple:
        path = fm["_note"]
        stem = os.path.splitext(os.path.basename(path))[0]
        folder = os.path.basename(os.path.dirname(path))
        return (
            str(fm.get("role", "")).strip().lower() != "hub",   # 1. explicit marker
            stem != folder,                                     # 2. folder note
            stem != eid,                                        # 3. legacy <eid>.md
        )

    same.sort(key=rank)
    return same[0]


# The frontmatter keys that place an experiment's files. A moved experiment folder leaves
# them pointing at nothing, and figsync, drift and notecheck then reported an empty
# MANIFEST, orphaned embeds and every number unsourced, each with exit 0.
PATH_KEYS = ("data_dir", "exports_dir", "analysis_qmd")


def missing_paths(fm: dict) -> list[tuple[str, str]]:
    """(key, path) for each of PATH_KEYS in an experiment note's frontmatter whose path does
    not exist. `exports_dir` counts as present while its parent exists, since outputs/ is
    made by the first save; a placeholder such as "(no qmd yet ...)" is not a path."""
    out = []
    for key in PATH_KEYS:
        value = fm.get(key)
        if not isinstance(value, str) or not value.strip() or value.lstrip().startswith("("):
            continue
        path = os.path.abspath(os.path.expanduser(value.strip()))
        if not os.path.exists(os.path.dirname(path) if key == "exports_dir" else path):
            out.append((key, path))
    return out


def missing_paths_message(command: str, fm: dict, missing: list[tuple[str, str]]) -> str:
    """The error for `missing_paths`: which keys, their paths, the note to edit."""
    keys = ", ".join(k for k, _ in missing)
    eid = fm.get("experiment_id") or "?"
    lines = [f"{command}: experiment {eid}: {keys} in its note's frontmatter "
             f"{'names a path' if len(missing) == 1 else 'name paths'} that do"
             f"{'es' if len(missing) == 1 else ''} not exist:"]
    lines += [f"  {k}: {p}" for k, p in missing]
    lines += [f"  note: {fm.get('_note', '?')}",
              "  If the experiment folder moved, set these keys to its new location."]
    return "\n".join(lines)


def resolve(cfg, exp: str | None = None, cwd: str | None = None) -> dict:
    notes = _all_experiment_notes(cfg)
    if not notes:
        raise SystemExit("figtracer sync: no experiment notes found in any registered project.")

    if exp:
        if not any(str(fm.get("experiment_id")) == exp for fm in notes):
            raise SystemExit(f"figtracer sync: no experiment note with experiment_id '{exp}'.")
        return _canonical(notes, exp)

    # resolve from the current directory by longest matching data_dir
    cwd = os.path.abspath(cwd or os.getcwd())
    best, best_len = None, -1
    for fm in notes:
        dd = fm.get("data_dir")
        if not dd:
            continue
        dd = os.path.abspath(os.path.expanduser(dd))
        if (cwd == dd or cwd.startswith(dd + os.sep)) and len(dd) > best_len:
            best, best_len = fm, len(dd)
    if best is None:
        raise SystemExit(
            "figtracer sync: couldn't resolve an experiment from the current directory.\n"
            "  Run from inside the experiment's data_dir, or pass --exp <ID>.")
    return _canonical(notes, str(best.get("experiment_id")))


# ── figure specs ─────────────────────────────────────────────────────────────
def find_specs(data_dir: str) -> list[str]:
    specs: list[str] = []
    for sub in ("figures", "specs"):
        for ext in ("*.yaml", "*.yml"):
            specs += glob.glob(os.path.join(data_dir, sub, ext))
    return sorted(set(specs))


def _spec_figure_name(spec_path: str) -> str:
    try:
        import yaml
        with open(spec_path) as fh:
            return (yaml.safe_load(fh) or {}).get("figure") or os.path.splitext(
                os.path.basename(spec_path))[0]
    except Exception:
        return os.path.splitext(os.path.basename(spec_path))[0]


def embed_spec(spec_path: str, note: str, exports_dir: str | None, dpi: int) -> int:
    from figtools.cli import main as figtools_main
    argv = ["embed", spec_path, "--note", note, "--dpi", str(dpi)]
    if exports_dir and os.path.isdir(exports_dir):
        argv += ["--manifest", exports_dir]
    return figtools_main(argv)


# ── frontmatter / log editing (line-wise; preserves comments + body) ──────────
_FM_BLOCK = re.compile(r"^(---\n)(.*?\n)(---\n)", re.DOTALL)
_KEYLINE = re.compile(r"^(\s*)([A-Za-z0-9_]+):(.*)$")


def update_frontmatter(note: str, updates: dict) -> bool:
    return edit_note(note, lambda text: _set_keys(text, updates)) is not None


def _set_keys(text: str, updates: dict) -> str | None:
    m = _FM_BLOCK.match(text)
    if not m:
        return None
    head, body, tail = m.group(1), m.group(2), m.group(3)
    lines = body.rstrip("\n").split("\n")
    seen = set()
    for i, line in enumerate(lines):
        km = _KEYLINE.match(line)
        if not km or km.group(2) not in updates:
            continue
        key = km.group(2)
        cmatch = re.search(r"(\s+#.*)$", km.group(3))   # keep any inline comment
        comment = cmatch.group(1) if cmatch else ""
        lines[i] = f"{km.group(1)}{key}: {updates[key]}{comment}"
        seen.add(key)
    for key, val in updates.items():
        if key not in seen:
            lines.append(f"{key}: {val}")
    return head + "\n".join(lines) + "\n" + tail + text[m.end():]


def append_log(note: str, when: str, status: str | None, note_text: str | None,
               figures: list[str]) -> None:
    lines = [f"### EDA sync · {when}"]
    if status:
        lines.append(f"- status → `{status}`")
    if note_text:
        lines.append(f"- {note_text}")
    if figures:
        lines.append("- figures updated: " + ", ".join(figures))
    block = "\n".join(lines) + "\n"
    edit_note(note, lambda text: text + ("" if text.endswith("\n") else "\n") + "\n" + block)


# ── git ──────────────────────────────────────────────────────────────────────
def _git(data_dir: str, *args) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", data_dir, *args], capture_output=True, text=True)


def is_git_repo(data_dir: str) -> bool:
    return _git(data_dir, "rev-parse", "--is-inside-work-tree").returncode == 0


def git_head(data_dir: str) -> str | None:
    r = _git(data_dir, "rev-parse", "--short", "HEAD")
    return r.stdout.strip() if r.returncode == 0 else None


def _pathspecs(data_dir: str, paths: list[str]) -> list[str]:
    """``paths`` for git: read literally, and in any letter case where the repository ignores case
    (macOS), since the index keeps the old spelling of a folder renamed only in case."""
    icase = _git(data_dir, "config", "--bool", "core.ignorecase").stdout.strip() == "true"
    return [f":({'icase,' if icase else ''}literal){path}" for path in paths]


def changed_files(data_dir: str, paths: list[str] | None = None) -> int:
    """Changed and untracked files in the repository of ``data_dir``, or only under ``paths``."""
    return len(_changes(data_dir, paths))


def _changes(data_dir: str, paths: list[str] | None = None) -> list[str]:
    """`git status`, one line for each of `changed_files`."""
    r = _git(data_dir, "status", "--porcelain", "--untracked-files=all",
             *(["--", *_pathspecs(data_dir, paths)] if paths else []))
    if r.returncode != 0:
        raise GitSyncError(f"git status failed: {_git_error(r)}")
    return r.stdout.splitlines()


def commit_paths(data_dir: str, exports_dir: str | None, others: list[str | None],
                 theirs: list[str] = ()) -> list[str]:
    """The paths a sync of one experiment commits. Several experiments share a repository, and
    another one's unfinished work must not go into this one's commit.

    The experiment's folder is `data_dir`, or the folder above it when `data_dir` is a `data/`
    with the outputs beside it, as `figtracer new` makes it, or in `analysis/`, unless another
    experiment's notebook or outputs (`theirs`) lie there too. `exports_dir` and `others` (the
    notebook, the note's folder, a document sync refreshed) are added where they lie elsewhere
    in the same repository; a path in another one (a vault), or that git ignores, is left out.

    The session log beside the outputs always goes in, since notecheck reads the note's numbers
    from it, and so does the object registry at the top of the repository.
    """
    def located(path):
        """The repository of a path, and the path with its folder spelled as on the disk."""
        path = os.path.realpath(os.path.expanduser(str(path)))
        folder, name = (path, "") if os.path.isdir(path) else os.path.split(path)
        r = _git(folder, "rev-parse", "--show-toplevel", "--show-prefix")
        if r.returncode != 0:
            return None, path
        top, prefix = r.stdout.split("\n")[:2]
        return top, os.path.join(top, prefix + name).rstrip(os.sep)

    repo, data_dir = located(data_dir)
    above = os.path.dirname(data_dir)
    outputs = located(exports_dir or os.path.join(above, "outputs"))[1]
    beside = os.path.dirname(outputs) in (above, os.path.join(above, "analysis"))
    shared = any(os.path.exists(p) and os.path.realpath(p).startswith(above + os.sep) for p in theirs)
    scaffolded = (os.path.basename(data_dir) == "data" and (exports_dir or os.path.isdir(outputs))
                  and beside and not shared)
    records = [os.path.join(above, p) for p in ("session.log", "analysis/session.log") if exports_dir and beside]
    records += [os.path.join(repo, p) for p in ("figtracer-objects.yml", ".figtracer/OBJECTS.jsonl") if repo]
    out = []
    for path in [above if scaffolded else None, data_dir, exports_dir, *others, *filter(os.path.exists, records)]:
        if not path:
            continue
        top, path = located(path)
        if (os.path.exists(path) and top == repo
                and not any(path == p or path.startswith(p + os.sep) for p in out)
                and _git(data_dir, "check-ignore", "-q", "--", path).returncode != 0):
            out.append(path)
    return out


class GitSyncError(RuntimeError):
    """A git operation failed while closing the experiment loop."""


def _git_error(result: subprocess.CompletedProcess) -> str:
    return (result.stderr or result.stdout or "unknown git error").strip()


def commit_data_dir(data_dir: str, message: str, paths: list[str] | None = None) -> tuple[str, bool]:
    """Stage and commit ``data_dir``, or ``paths`` (`commit_paths`), and nothing else in the
    repository, without mistaking failures for a clean tree.

    Returns ``(head, committed)``.  A clean index is a successful no-op and uses
    the existing HEAD; every real git failure raises ``GitSyncError`` so callers
    cannot stamp stale provenance or continue to Mission Control.
    """
    # git add refuses an empty folder, and with no path at all it takes the whole tree.
    paths = [p for p in ([data_dir] if paths is None else paths) if changed_files(data_dir, [p])]
    if paths:
        added = _git(data_dir, "add", "-A", "--", *_pathspecs(data_dir, paths))
        if added.returncode != 0:
            raise GitSyncError(f"git add failed: {_git_error(added)}")

    # git commit refuses a path it knows no file under, so only the paths with a change are named.
    # Naming them also leaves what is already staged elsewhere out of the commit, and staged.
    changed = []
    for path in paths:
        staged = _git(data_dir, "diff", "--cached", "--quiet", "--exit-code",
                      "--", *_pathspecs(data_dir, [path]))
        if staged.returncode == 1:
            changed.append(path)
        elif staged.returncode != 0:
            raise GitSyncError(f"could not inspect staged changes: {_git_error(staged)}")
    if changed:
        committed = _git(data_dir, "commit", "-m", message, "--", *_pathspecs(data_dir, changed))
        if committed.returncode != 0:
            raise GitSyncError(f"git commit failed: {_git_error(committed)}")
    made_commit = bool(changed)

    head = git_head(data_dir)
    if not head:
        raise GitSyncError("git did not provide a HEAD commit")
    return head, made_commit


# ── plan printing ────────────────────────────────────────────────────────────
def _hdr(execute: bool) -> None:
    mode = "EXECUTE" if execute else "DRY RUN — nothing will change (add -y to run)"
    print(f"\n  figtracer sync · {mode}\n  " + "─" * 58)


def _step(n: int, title: str) -> None:
    print(f"\n  [{n}] {title}")


def _do(execute: bool, msg: str) -> None:
    print(f"      {'✓' if execute else '·'} {msg}")


# ── main ─────────────────────────────────────────────────────────────────────
def snapshot_console_log(exports_dir: str, eid: str, when: str,
                         execute: bool = True) -> dict | None:
    """Write the CURRENT session.log run beside the renders it produced.

    Returns what was (or would be) written, or None when there is no log.

    The stable filename is the whole point. `outputs/<eid>_console.log` is
    overwritten every time, so like the `outputs/*.csv` it cannot be out of date;
    the dated copies under `console-logs/` accumulate and go stale exactly the way
    session.log's older blocks do, so they are an archive to read by hand and not a
    thing tooling should source numbers from.
    """
    from figtracer import sessionlog
    log_path = os.path.join(os.path.dirname(exports_dir), "session.log")
    run = sessionlog.current(log_path) if os.path.isfile(log_path) else None
    if run is None:
        return None
    stamp = re.sub(r"[^0-9]", "", run.stamp)[:14] or when.replace("-", "")
    out = {
        "stamp": run.stamp, "chunks": run.n_chunks, "lines": len(run.lines),
        "current": os.path.join(exports_dir, f"{eid}_console.log"),
        "dated": os.path.join(exports_dir, "console-logs", f"{stamp}_{eid}_console.log"),
    }
    if execute:
        os.makedirs(os.path.dirname(out["dated"]), exist_ok=True)
        header = (f"# console log for {eid}\n"
                  f"# run {run.stamp} — {run.n_chunks} chunk(s), {len(run.lines)} lines\n"
                  f"# snapshotted by figtracer sync {when}\n"
                  f"# THIS FILE IS OVERWRITTEN each sync; it is the CURRENT run.\n"
                  f"# Older runs are under console-logs/ and are historical.\n\n")
        for p in (out["current"], out["dated"]):
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(header + run.text)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="figtracer sync",
        description="End-of-session roundup: figures -> note -> Mission Control -> commit.")
    ap.add_argument("--exp", help="experiment_id (default: resolve from current directory)")
    ap.add_argument("--status", choices=STATUSES, help="set the experiment's lifecycle status")
    ap.add_argument("--note", dest="note_text",
                    help="free-text line appended to the experiment's log")
    ap.add_argument("--no-figures", action="store_true", help="skip figure (re)assembly + embed")
    ap.add_argument("--no-figsync", action="store_true",
                    help="skip refreshing lab-note figures from their latest render (figsync)")
    ap.add_argument("--no-documents", action="store_true",
                    help="skip refreshing recorded decks and Word documents in place")
    ap.add_argument("--committed-only", action="store_true",
                    help="figsync: resolve 'latest' to the newest git-committed render")
    ap.add_argument("--no-index", action="store_true", help="skip Mission Control rebuild")
    ap.add_argument("--no-commit", action="store_true", help="don't git-commit the experiment's files")
    ap.add_argument("--no-notecheck", action="store_true",
                    help="skip the note number-provenance check")
    ap.add_argument("--allow-note-drift", action="store_true",
                    help="commit even when a note carries numbers absent from outputs, or "
                         "notecheck could not run")
    ap.add_argument("--strict-documents", action="store_true",
                    help="a number on a slide or in a Word document absent from outputs blocks the "
                         "commit too (reported either way)")
    ap.add_argument("--dpi", type=int, default=300, help="figure preview DPI (default 300)")
    ap.add_argument("-y", "--yes", action="store_true", help="execute (default is a dry run)")
    ap.add_argument("--config", help="path to projects.yaml")
    args = ap.parse_args(argv)

    execute = args.yes
    cfg = lkconfig.load(args.config) if args.config else lkconfig.load()
    exp = resolve(cfg, exp=args.exp)

    eid = str(exp.get("experiment_id"))
    note = exp["_note"]
    project = exp.get("project") or exp.get("_project")
    data_dir = os.path.abspath(os.path.expanduser(exp["data_dir"])) if exp.get("data_dir") else None
    exports_dir = exp.get("exports_dir")
    exports_dir = os.path.abspath(os.path.expanduser(exports_dir)) if exports_dir else None
    when = datetime.now().strftime("%Y-%m-%d %H:%M")

    _hdr(execute)
    print(f"  experiment : {eid}  ({exp.get('title', '')})")
    print(f"  project    : {project}")
    print(f"  note       : {note}")
    print(f"  data_dir   : {data_dir}")

    figures_done: list[str] = []
    documents_done: list[str] = []
    placement_left = 0

    # 1 — figures
    _step(1, "Figures")
    if args.no_figures:
        _do(execute, "skipped (--no-figures)")
    elif not data_dir or not os.path.isdir(data_dir):
        _do(execute, "no data_dir on disk — skipping")
    else:
        specs = find_specs(data_dir)
        if not specs:
            _do(execute, "no figure specs in figures/ or specs/ — nothing to assemble (EDA)")
        for spec in specs:
            fig = _spec_figure_name(spec)
            _do(execute, f"embed {fig}  ({os.path.relpath(spec, data_dir)})")
            if execute:
                rc = embed_spec(spec, note, exports_dir, args.dpi)
                if rc == 0:
                    figures_done.append(fig)
                else:
                    print(f"      ! figtools embed failed for {fig} (rc={rc})")

        # 1b — lab-note figures: refresh embeds from the latest render (figsync)
        if args.no_figsync:
            _do(execute, "figsync: skipped (--no-figsync)")
        else:
            from figtracer import figsync
            note_dir = os.path.dirname(note)
            fs_notes = [p for p in glob.glob(os.path.join(note_dir, "*.md"))
                        if "Figure provenance" not in os.path.basename(p)]
            fs_attach = os.path.join(note_dir, "attachments")
            figs = figsync.resolve_figures(data_dir, committed_only=args.committed_only)
            tables = figsync.resolve_tables(data_dir)
            tres = figsync.materialize_tables(tables, eid, fs_notes, execute=execute)
            placed = {t: tables[t] for t in tres["synced"] + tres["current"]}
            # 1b' — decks and Word documents (docs/DOCUMENTS.md): a stale picture gets the
            # newest render in place and the file is recorded again; the rest is reported.
            docs = {} if args.no_documents else figsync.resolve_documents(data_dir)
            dres = None
            if docs:
                dres = figsync.materialize_documents(
                    docs, figsync.vault_resolver(eid, data_dir, True, args.config), eid,
                    figsync._outputs_dir(data_dir), execute=execute, dpi=args.dpi)
            res = figsync.materialize(figs, eid, note_dir, fs_attach, fs_notes,
                                      dpi=args.dpi, execute=execute,
                                      tables=placed, tref=figsync._note_tables(eid, fs_notes),
                                      documents=docs, doc_refs=figsync.document_refs(docs, eid) if docs else None)
            if tres["synced"]:
                _do(execute, f"figsync: {len(tres['synced'])} table block(s) → "
                             f"{', '.join(tres['synced'])}")
                figures_done.extend(f"table:{t}" for t in tres["synced"])
            if res["synced"]:
                _do(execute, f"figsync: {len(res['synced'])} note figure(s) → "
                             f"{', '.join(res['synced'])}")
                figures_done.extend(res["synced"])
            elif res.get("current"):
                _do(execute, f"figsync: {len(res['current'])} note figure(s) already current")
            else:
                _do(execute, "figsync: no embed=TRUE figures referenced in a note (nothing to refresh)")
            if res["missing"]:
                print(f"      ! figsync: {len(res['missing'])} flagged figure(s) not yet rendered "
                      f"(re-run chunks): {', '.join(res['missing'])}")
            # The notes against the renders, after the writes above (figsync.placement_status):
            # what is left is what sync cannot do itself, which is placing a title. A dry run
            # has written nothing, so its STALE titles are the ones -y writes, listed above.
            pst = figsync.placement_status(figs, eid, fs_notes, fs_attach, tables)
            if not execute:
                pst.update(stale=[], stale_tables=[], not_materialised=[])
            placement_left = figsync.placement_blocking(pst)
            for line in figsync.placement_lines(pst, eid, os.path.basename(note)):
                for sub in line.split("\n"):
                    print(f"      {sub}" if sub else "")
            if args.no_documents:
                _do(execute, "documents: skipped (--no-documents)")
            elif dres is not None:
                for t, done in dres["synced"]:
                    _do(execute, f"documents: {t}: {len(done)} figure(s) refreshed in place "
                                 f"({', '.join(w for w, _ in done)})")
                    figures_done.append(f"document:{t}")
                    documents_done.append(docs[t]["_path"])
                if dres["current"]:
                    _do(execute, f"documents: {len(dres['current'])} deck(s)/document(s) current")
                for t in dres["locked"]:
                    print(f"      ! documents: {t} is open in its application; not written")
                for t in dres["missing"]:
                    print(f"      ! documents: {t}: recorded file is missing")
                for t, where, kind, state, title in dres["reported"]:
                    print(f"      · documents: {t} {where}: {state} {kind} {title or ''} "
                          f"(rebuild the deck or edit the document)")
                for t, where, err in dres["failed"]:
                    print(f"      ! documents: {t} {where}: {err}")

    # 1c — snapshot what the run PRINTED, beside what it plotted.
    #
    # f2() already saves the qmd and sessioninfo.txt next to every render, so a figure
    # carries its code and its environment but not its console output. For a chunk
    # whose result is a printed table rather than a plot, that output was the only
    # copy of the numbers, and session.log supersedes it on the next run — which is
    # how an in-band donor count reached a note as 46 when the run had said 48.
    #
    # The stable filename is the point. Dated copies accumulate and go stale exactly
    # like session.log's older blocks, so the archive copy is for reading by hand and
    # the OVERWRITTEN one is what tooling reads: it cannot be out of date, for the
    # same reason the outputs/*.csv cannot.
    if exports_dir:
        snap = snapshot_console_log(exports_dir, eid, when, execute=execute)
        if snap is None:
            _do(execute, "console log: no session.log to snapshot")
        else:
            _do(execute, f"console log: {snap['stamp']} ({snap['chunks']} chunk(s), "
                         f"{snap['lines']} lines) → {os.path.basename(snap['current'])}")

    # 2 — status + log
    _step(2, "Note status + log")
    fm_updates = {"updated": datetime.now().strftime("%Y-%m-%d")}
    if args.status:
        fm_updates["status"] = args.status
        _do(execute, f"frontmatter status → {args.status}")
    _do(execute, f"frontmatter updated → {fm_updates['updated']}")
    log_bits = []
    if args.note_text:
        log_bits.append(f'note: "{args.note_text}"')
    if figures_done or (not args.no_figures and execute):
        log_bits.append(f"figures: {', '.join(figures_done) or 'none'}")
    _do(execute, "append log entry" + (f" ({'; '.join(log_bits)})" if log_bits else ""))
    if execute:
        update_frontmatter(note, fm_updates)
        append_log(note, when, args.status, args.note_text, figures_done)

    # 2b — every number in the note must exist in this experiment's current outputs.
    # Placed before the commit deliberately: a number that was never computed is
    # cheapest to fix while it is still uncommitted, and committing it is what turns
    # a typo into provenance. See figtracer/notecheck.py for why re-reading does not
    # substitute for this.
    note_drift = 0
    unchecked = blocked = False
    if args.no_notecheck:
        _do(execute, "notecheck: skipped (--no-notecheck)")
    else:
        from figtracer import notecheck as ntc
        try:
            nres = ntc.diagnose(exp=eid, config=args.config)
        except ValueError as exc:
            print(f"      ! notecheck could not run: {exc}")
            nres = None
            unchecked = True
        if nres is not None:
            # Every finding, not just the unsourced ones: a STALE number - true in an
            # earlier run, not in this one - is the more dangerous of the two, because
            # it reads as if it had been checked. A finding in a recorded deck or Word
            # document is reported the same way but blocks the commit only with
            # --strict-documents: a deck is rebuilt less often than a note is synced.
            note_findings, doc_findings = ntc.partition(nres["findings"])
            note_drift = len(note_findings) + (len(doc_findings) if args.strict_documents else 0)
            corpus = nres["corpus"]
            if not note_findings:
                _do(execute, f"notecheck: clean ({corpus['values']} value(s) in the corpus)")
            else:
                n_stale = sum(1 for f in note_findings if f["check"] == "stale-number")
                print(f"      ! notecheck: {len(note_findings)} number(s) not in the current outputs"
                      + (f" ({n_stale} stale — produced by a superseded run)" if n_stale else ""))
                shown = note_findings if len(note_findings) <= 15 else note_findings[:5]
                for item in shown:
                    print(f"          {item['note']}:{ntc.location(item)}  {item['value']}")
                if len(note_findings) > len(shown):
                    print(f"          ... and {len(note_findings) - len(shown)} more "
                          f"(figtracer notecheck --exp {eid} --all)")
            if doc_findings:
                mark = "!" if args.strict_documents else "·"
                print(f"      {mark} notecheck: {len(doc_findings)} number(s) on slides or in documents "
                      f"not in the current outputs"
                      + ("" if args.strict_documents else " (reported; --strict-documents blocks the commit)"))
                for item in doc_findings[:5]:
                    print(f"          {item['note']}:{ntc.location(item)}  {item['value']}")
                if len(doc_findings) > 5:
                    print(f"          ... and {len(doc_findings) - 5} more (figtracer notecheck --exp {eid} --all)")
                # What the corpus is built from, so an absence can be read correctly.
                if corpus["session_log_chunks"] is not None:
                    print(f"          corpus: {corpus['values']} value(s); "
                          f"{corpus['session_log_chunks']} chunk(s) with a current output across "
                          f"{corpus.get('session_log_runs', '?')} run(s) of session.log")

    # 3 — commit
    _step(3, "Commit the experiment's files")
    commit_hash = None
    if args.no_commit:
        _do(execute, "skipped (--no-commit)")
    elif not data_dir or not is_git_repo(data_dir):
        _do(execute, "data_dir is not a git repo — skipping commit")
    elif unchecked and not args.allow_note_drift:
        # Committing would put unchecked numbers on record as if they had been checked.
        blocked = True
        _do(execute, "BLOCKED — notecheck could not run (step 2)")
        print("      ! not committing. Correct what notecheck names above, then sync again.")
    elif note_drift and not args.allow_note_drift:
        # Refusing is the whole point: committing an unsourced number is what makes it
        # look checked. A number that was never meant to come from the analysis is
        # declared in the note itself, which is auditable, rather than with this flag:
        # `notecheck_sections:` for bench sections, a notecheck:off block for a paragraph
        # quoting an external source, `notecheck_ignore:` for a standing non-result.
        blocked = True
        _do(execute, f"BLOCKED — {note_drift} unsourced number(s) in the note")
        print("      ! not committing. Fix the numbers. One that is not from the analysis is")
        print("        declared in the note: `notecheck_sections:` in its frontmatter (check only")
        print("        these headings), <!-- notecheck:off --> and <!-- notecheck:on --> around a")
        print("        paragraph, or `notecheck_ignore:` for one value. --allow-note-drift overrides.")
    else:
        theirs = [os.path.expanduser(str(fm.get(key) or "")) for fm in _all_experiment_notes(cfg)
                  if str(fm["experiment_id"]) != eid for key in ("exports_dir", "analysis_qmd")]
        paths = commit_paths(data_dir, exports_dir,
                             [exp.get("analysis_qmd"), os.path.dirname(note), *documents_done], theirs)
        msg = f"sync {eid}: {when}" + (f" — {args.note_text}" if args.note_text else "")
        try:
            mine = _changes(data_dir, paths) if paths else []
            changed, elsewhere = len(mine), [c for c in _changes(data_dir) if c not in mine]
            if not changed and not execute:
                _do(execute, "(the experiment's files are currently clean — figure embed may dirty them)")
            else:
                _do(execute, f'git commit -m "{msg}"  (no push), {changed} changed file(s) in:')
                for path in paths:
                    print(f"          {path}")
            if elsewhere:
                _do(execute, f"{len(elsewhere)} other change(s) in the repository left alone: outside {eid}'s paths")
                for c in elsewhere[:5]:
                    print(f"          {c[3:]}")
                if len(elsewhere) > 5:
                    print(f"          and {len(elsewhere) - 5} more")
            if execute:
                commit_hash, made_commit = commit_data_dir(data_dir, msg, paths)
        except GitSyncError as exc:
            print(f"      ! {exc}")
            print("\n  Sync stopped: git provenance was not updated.\n")
            return 1
        if execute:
            if made_commit:
                print(f"      ✓ committed {commit_hash}")
            else:
                print(f"      · nothing to commit; using current HEAD {commit_hash}")
        if execute and commit_hash:
            update_frontmatter(note, {"git_commit": commit_hash})
            _do(execute, f"frontmatter git_commit → {commit_hash}")

    # 4 — Mission Control
    _step(4, "Mission Control")
    if args.no_index:
        _do(execute, "skipped (--no-index)")
    elif not project:
        _do(execute, "no project on the note — skipping index")
    else:
        _do(execute, f"labkit index --project {project}")
        if execute:
            from labkit import index_cmd
            res = index_cmd.rebuild(project, cfg=cfg)
            print(f"      ✓ {res['n_experiments']} experiments → {os.path.basename(res['dashboard'])}")

    print()
    if not execute:
        print("  Dry run complete. Re-run with -y / --yes to apply.\n")
    else:
        print("  Sync complete.\n")
    if blocked:
        sys.stdout.flush()
        print("  ! the commit is blocked (step 3) — exit 1\n", file=sys.stderr)
    if placement_left:
        # Not a reason to hold the commit, as unsourced numbers are: a figure missing from
        # the note puts nothing false on record. It is a reason not to read this as done.
        from figtracer import figsync
        rc = 1 if blocked else figsync.PLACEMENT_EXIT
        sys.stdout.flush()
        print(f"  ! {placement_left} figure(s)/table(s) not shown in the notes (step 1) — "
              f"exit {rc}\n", file=sys.stderr)
        return rc
    return 1 if blocked else 0


if __name__ == "__main__":
    sys.exit(main())

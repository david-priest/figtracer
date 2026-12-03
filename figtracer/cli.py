"""figtracer CLI — a thin front door.

`figtracer <command> [args]` forwards to the right tool:

  demo                   -> figtracer.demo      (zero-config figure-to-note tour)
  new / run / index / init -> labkit
  fig <sub>              -> figtools
  protocol               -> figtracer.protocol  (shim: forwards to protokit)
  sync                   -> figtracer.sync       (the close-the-loop roundup)
  vault <sub>            -> figtracer.vault      (whole-vault health checks)
  notecheck              -> figtracer.notecheck  (numbers in notes exist in outputs)
  slog                   -> figtracer.slog       (the CURRENT run of a session.log)
  r-saver                -> figtracer.resources  (path of the installed R saver)

It deliberately stays a dispatcher: each sub-tool owns its own argument parsing, so the
machinery has one entry point without re-implementing anything. The old `labkit`/`figtools`
scripts still exist for muscle memory.
"""
from __future__ import annotations

import importlib.util
import sys

USAGE = """figtracer — reproducible-analysis machinery, one front door

usage: figtracer <command> [args]       figtracer --version

  start here
    demo          build a zero-config analysis -> figure -> living Markdown note

  experiment lifecycle (labkit)
    new           scaffold a fully cross-linked experiment
    run <sub>     new | list | sync — runs (one acquisition each) nested in an experiment
    index         rebuild a project's Mission Control dashboard
    init          write the per-machine user config

  figures (figtools)
    fig <sub>     register | inspect | normalize | assemble | check | render | rasterise | superscript | verify | embed | watch | optimise | doctor

  figures <-> notes
    figsync       place figures and tables in a note and keep them current
                  (place | sync | drift | index | register | prune)
    figrun        render a qmd's figure chunks headlessly (--list | --changed | --awaiting)
    slog          the CURRENT run of an append-only session.log (a chunk, --history, --runs,
                  --errors, --notebook)
    r-saver       path of the installed R saver (saveFig, saveTable, f2), to source() it

  decks and Word documents (provenanced like the note)
    deck <sub>    inspect | record | check — a deck built with figtracer.deck.DeckBuild
    document <sub>  inspect | tag | swap | record | check — a Word document, or any hand-made deck

  whole-vault health
    vault lint    broken links, ambiguous filenames, orphaned attachments (read-only)
    notecheck     every number in a note exists in the experiment's outputs (read-only)

  close the loop
    sync          end-of-session roundup: figures -> note -> Mission Control -> commit

  data objects
    data <sub>    scan | status | bless | trash — content-addressed object registry

  analysis quality
    doctor <sub>  analysis — profile-aware QMD checks for agents and CI

  share
    export        clean collaborator PDF of an experiment's notes (drops Log + frontmatter)

  optional (for particular setups)
    merge-layout  line a merge canvas's table up with its heatmap, row for row
    merge-table   extract an Obsidian advanced-canvas merge table -> CSV (the
                  single source of truth a qmd reads instead of an xlsx)

Run `figtracer <command> -h` for command-specific help.
"""


OPTIONAL_ANCHOR = "single source of truth a qmd reads instead of an xlsx)\n"
PROTOCOL_LINE = "    protocol      forwards to `protokit`, the bench-protocol tool, installed here\n"
REPOS_LINE = ("    repos         uncommitted or unpushed work, worktrees to retire, old PRs, a missing\n"
              "                  core.hooksPath, the live checkout (read-only; exit 1 on a finding)\n")


def _usage() -> str:
    """USAGE, plus the commands this install can run beyond the core. `manuscript` and
    `repos` are held out of the public snapshot (dev/public-excludes.txt), and a command that
    cannot import is not listed; `protocol` is listed only where protokit is on PATH."""
    import shutil
    usage = USAGE
    if importlib.util.find_spec("figtracer.manuscript") is not None:
        anchor = "a Word document, or any hand-made deck\n"
        usage = usage.replace(anchor, anchor + "    manuscript <sub>  text | stale | version | map | callouts | handoff | check | figrun — a paper's text "
                              "against its figures and its versions\n", 1)
    extra = ""
    if shutil.which("protokit"):
        extra += PROTOCOL_LINE
    if importlib.util.find_spec("figtracer.repos") is not None:
        extra += REPOS_LINE
    return usage.replace(OPTIONAL_ANCHOR, OPTIONAL_ANCHOR + extra, 1)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(_usage())
        return 0

    if argv[0] in ("-V", "--version"):
        from importlib.metadata import PackageNotFoundError, version
        try:
            print(f"figtracer {version('figtracer')}")
        except PackageNotFoundError:
            print("figtracer (not installed as a package)")
        return 0

    cmd, rest = argv[0], argv[1:]

    if cmd == "demo":
        from figtracer import demo
        return demo.main(rest)

    if cmd in ("new", "run", "index", "init"):
        from labkit.cli import main as labkit_main
        return labkit_main([cmd] + rest, prog="figtracer")

    if cmd == "fig":
        from figtools.cli import main as figtools_main
        if not rest or rest[0] in ("-h", "--help"):
            return figtools_main(["-h"])
        return figtools_main(rest)

    if cmd == "protocol":
        from figtracer import protocol
        return protocol.main(rest)

    if cmd == "merge-table":
        from figtracer import canvas
        return canvas.main(rest)

    if cmd == "merge-layout":
        from figtracer import canvas
        return canvas.layout_main(rest)

    if cmd == "figsync":
        from figtracer import figsync
        return figsync.main(rest)

    if cmd == "figrun":
        from figtracer import figrun
        return figrun.main(rest)

    if cmd == "deck":
        from figtracer import deck
        if not rest or rest[0] in ("-h", "--help"):
            return deck.main(["-h"])
        return deck.main(rest)

    if cmd == "document":
        from figtracer import document
        if not rest or rest[0] in ("-h", "--help"):
            return document.main(["-h"])
        return document.main(rest)

    if cmd == "manuscript":
        from figtracer import manuscript
        if not rest or rest[0] in ("-h", "--help"):
            return manuscript.main(["-h"])
        return manuscript.main(rest)

    if cmd == "vault":
        from figtracer import vault
        if not rest or rest[0] in ("-h", "--help"):
            return vault.main(["-h"])
        return vault.main(rest)

    if cmd == "notecheck":
        from figtracer import notecheck
        return notecheck.main(rest)

    if cmd == "slog":
        from figtracer import slog
        return slog.main(rest)

    if cmd == "repos" and importlib.util.find_spec("figtracer.repos") is not None:
        from figtracer import repos
        return repos.main(rest)

    if cmd == "r-saver":
        from figtracer import resources
        return resources.main(rest)

    if cmd == "export":
        from figtracer import export
        return export.main(rest)

    if cmd == "sync":
        from figtracer import sync
        return sync.main(rest)

    if cmd == "data":
        from figtracer import data
        if not rest or rest[0] in ("-h", "--help"):
            return data.main(["-h"])
        return data.main(rest)

    if cmd == "doctor":
        from figtracer import analysis_doctor
        if not rest or rest[0] in ("-h", "--help"):
            return analysis_doctor.main(["-h"])
        return analysis_doctor.main(rest)

    print(f"figtracer: unknown command '{cmd}'\n", file=sys.stderr)
    print(_usage())
    return 2


if __name__ == "__main__":
    sys.exit(main())

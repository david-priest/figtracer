"""labkit CLI: new (scaffold an experiment), run (runs inside one), index (Mission Control)."""
from __future__ import annotations

import argparse
import sys


def build_parser(prog: str = "labkit") -> argparse.ArgumentParser:
    """`prog` is the command the user typed: `figtracer new -h` printed `usage: labkit new`."""
    p = argparse.ArgumentParser(prog=prog, description="Programmatise the experimental workflow")
    sub = p.add_subparsers(dest="cmd", required=True)

    pn = sub.add_parser("new", help="scaffold a fully cross-linked experiment")
    pn.add_argument("title", help="experiment title, the heading of the note; the folders "
                                  "and the note file are named by --id")
    pn.add_argument("--project", required=True)
    pn.add_argument("--platform", help="override the project default platform")
    pn.add_argument("--config", help="path to projects.yaml")
    pn.add_argument("--id", dest="exp_id",
                    help="required: the experiment id, <PROJECT>-<short descriptor> (e.g. "
                         "DEMO-pilot). It names the folder in both roots and the note, alone.")
    pn.add_argument("--analysis-template", metavar="NAME",
                    help="start the analysis notebook from a shipped template instead of the "
                         "generic stub. `cytof_clustering` writes the CyTOF clustering "
                         "notebook (build, compensate, cluster, embed, merge from the canvas) "
                         "and its run plan, analysis/<id>.runplan.json; `python` writes a "
                         "notebook of Python chunks; `seekit` writes a "
                         "setup that loads seekit and CATALYST. Without it, `analysis_template` in "
                         "the user config, if set. Not with --data-dir.")
    pn.add_argument("--protocol-from", metavar="ENTRY",
                    help="start protocol/ from this protocol-library entry: its protocol, baseline "
                         "snapshot and declared assets, a verbatim snapshot of the protocol as "
                         "protocol/<ENTRY> (library copy, <date>).yaml.bak, and carry_forward_from "
                         "naming it for the carry-forward audit. The library folder is "
                         "protocol_library in the user config. Not with --data-dir.")
    pn.add_argument("--stamp", help="override date (YYYY-MM-DD) for reproducible tests")
    pn.add_argument("--data-dir", help="backfill: point at an existing run folder + ingest its "
                                       "panel/sample sheets (instead of scaffolding fresh folders)")

    pi = sub.add_parser("index", help="rebuild a project's Mission Control dashboard")
    pi.add_argument("--project", required=True)
    pi.add_argument("--config")

    from . import runs as _runs
    _runs.add_parser(sub)

    pini = sub.add_parser("init", help="write the per-machine user config (vault root, etc.)")
    pini.add_argument("--vault-root", help="the folder that holds your notes, such as an Obsidian vault (prompted if omitted)")
    pini.add_argument("--data-root", help="optional base directory for experiment data")
    pini.add_argument("--force", action="store_true", help="overwrite an existing user config")

    return p


def main(argv=None, prog: str = "labkit") -> int:
    args = build_parser(prog).parse_args(argv)
    if args.cmd == "new":
        from . import scaffold
        return scaffold.run(args)
    if args.cmd == "run":
        from . import runs
        return runs.run(args)
    if args.cmd == "index":
        from . import index_cmd
        return index_cmd.run(args)
    if args.cmd == "init":
        from . import init_cmd
        return init_cmd.run(args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
